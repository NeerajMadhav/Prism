"""Cloud account CRUD and sync triggers."""

import asyncio
import json
from dataclasses import asdict
from datetime import UTC
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, Request

from src.config.database import get_db
from src.config.redis_client import redis_incr
from src.middleware.org_scope import get_org_access
from src.middleware.rate_limit import limiter
from src.middleware.rbac import require_role
from src.schemas.accounts import (
    AccountCreateRequest,
    AccountUpdateRequest,
    ConnectionTestRequest,
    HealthCheckResponse,
    Provider,
    SyncTriggerResponse,
    validate_provider_credentials,
)
from src.schemas.auth import MessageResponse
from src.services import audit_service as audit
from src.services.alert_service import AlertService
from src.services.connectors.permissions import setup_blocks
from src.services.connectors.registry import REGISTRY, get_connector
from src.services.freshness import complete_through, delay_of
from src.services.fx_service import get_usd_rate
from src.types.models import UserContext
from src.utils.cache import invalidate_dashboard_cache
from src.utils.encrypt import aes_decrypt, aes_encrypt
from src.utils.errors import AppError
from src.utils.logger import get_logger
from src.utils.pagination import get_pagination, paginated_response
from src.workers.sync_worker import schedule_sync_or_inline

logger = get_logger(__name__)

router = APIRouter(prefix="/v1/orgs/{org_id}/accounts", tags=["accounts"])

# Shorter than the browser's own limit (120 s), so people get a reason instead of a dead request.
_TEST_TIMEOUT_S = 100

_ALREADY_CONNECTED = (
    "This account is already connected. You can connect more accounts of the same provider, "
    "as long as each has its own account ID."
)


def _serialize_account(row: asyncpg.Record) -> dict:
    synced_on = row["last_sync"].astimezone(UTC).date() if row["last_sync"] else None
    through = complete_through(row["provider"], synced_on, row["data_as_of"])
    return {
        "id": str(row["id"]),
        "provider": row["provider"],
        "account_id": row["account_id"],
        "display_name": row["display_name"],
        "scope": row["scope"],
        "last_sync": row["last_sync"].isoformat() if row["last_sync"] else None,
        "last_sync_status": row["last_sync_status"],
        "last_sync_error": row["last_sync_error"],
        "last_sync_records": row["last_sync_records"],
        "data_as_of": row["data_as_of"].isoformat() if row["data_as_of"] else None,
        "complete_through": through.isoformat() if through else None,
        "delay": delay_of(row["provider"]).text,
        "is_active": row["is_active"],
        "created_at": row["created_at"].isoformat(),
    }


def _provider_account_id(provider: str, credentials: dict) -> str:
    return REGISTRY[provider].identity(credentials)


async def _ensure_account_group(
    db: asyncpg.Connection, org_id: UUID, provider: str, scope: str
) -> UUID:
    existing = await db.fetchrow(
        """
        SELECT id FROM account_groups
        WHERE org_id = $1 AND provider = $2 AND scope = $3
        LIMIT 1
        """,
        org_id,
        provider,
        scope,
    )
    if existing:
        return existing["id"]
    created = await db.fetchrow(
        """
        INSERT INTO account_groups (org_id, provider, name, scope)
        VALUES ($1, $2, $3, $4)
        RETURNING id
        """,
        org_id,
        provider,
        f"{provider}-{scope}",
        scope,
    )
    return created["id"]


@router.get("")
async def list_accounts(
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> list[dict]:
    rows = await db.fetch(
        """
        SELECT * FROM cloud_accounts
        WHERE org_id = $1 AND is_active = TRUE
        ORDER BY created_at DESC
        """,
        org["id"],
    )
    return [_serialize_account(r) for r in rows]


async def _test_connection(
    provider: str, credentials: dict, cloud_account_id: str, currency: str
) -> HealthCheckResponse:
    """Check that credentials work and that every permission PRISM uses is there."""
    await get_usd_rate(currency)
    connector = get_connector(
        provider, json.dumps(credentials), cloud_account_id, default_currency=currency
    )
    try:
        result = await asyncio.wait_for(connector.health_check(), _TEST_TIMEOUT_S)
    except TimeoutError:
        return HealthCheckResponse(
            ok=False,
            error="The provider did not answer in time. A data warehouse that was asleep can need "
            "a few minutes to start, so try again.",
        )
    return HealthCheckResponse.model_validate(asdict(result))


async def _require_connection(
    provider: str, credentials: dict, cloud_account_id: str, currency: str
) -> None:
    """Refuse credentials that do not work yet. Checked here because a browser can be bypassed."""
    result = await _test_connection(provider, credentials, cloud_account_id, currency)
    if not result.ok:
        raise AppError(
            result.error or "The connection does not work.",
            status_code=400,
            code="connection_failed",
            data={"checks": [check.model_dump() for check in result.checks]},
        )


@router.get("/setup/{provider}")
async def connection_setup(
    provider: Provider,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("admin")),
) -> dict:
    """Permission policies and scripts to copy into the cloud provider."""
    return setup_blocks(provider, org["id"])


@router.post("/test-connection", response_model=HealthCheckResponse)
@limiter.limit("20/15minutes")
async def test_connection(
    request: Request,
    body: ConnectionTestRequest,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("admin")),
) -> HealthCheckResponse:
    """Try credentials without saving them."""
    return await _test_connection(
        body.provider,
        body.credentials,
        _provider_account_id(body.provider, body.credentials),
        org["currency"],
    )


@router.post("", status_code=201)
@limiter.limit("20/15minutes")  # each try calls the provider
async def create_account(
    request: Request,
    body: AccountCreateRequest,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    cloud_account_id = _provider_account_id(body.provider, body.credentials)
    taken_ids = [cloud_account_id]
    if body.provider == "gcp":
        # Accounts connected before datasets were part of the ID have the project only.
        taken_ids.append(body.credentials["project_id"])
    if await db.fetchval(
        """
        SELECT 1 FROM cloud_accounts
        WHERE org_id = $1 AND provider = $2 AND account_id = ANY($3) AND is_active = TRUE
        """,
        org["id"],
        body.provider,
        taken_ids,
    ):
        raise AppError(_ALREADY_CONNECTED, status_code=409, code="conflict")
    await _require_connection(body.provider, body.credentials, cloud_account_id, org["currency"])
    group_id = await _ensure_account_group(db, org["id"], body.provider, body.scope)
    async with db.transaction():
        # A removed account keeps its row and cost history, so connecting it again revives it.
        row = await db.fetchrow(
            """
            INSERT INTO cloud_accounts (
              org_id, group_id, provider, account_id, display_name, scope, credentials_enc
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7)
            ON CONFLICT (org_id, provider, account_id) DO UPDATE SET
              group_id = EXCLUDED.group_id, display_name = EXCLUDED.display_name,
              scope = EXCLUDED.scope, credentials_enc = EXCLUDED.credentials_enc,
              is_active = TRUE, last_sync_status = 'never', last_sync_error = NULL
            WHERE cloud_accounts.is_active = FALSE
            RETURNING *
            """,
            org["id"],
            group_id,
            body.provider,
            cloud_account_id,
            body.display_name,
            body.scope,
            aes_encrypt(json.dumps(body.credentials)),
        )
        if row is None:
            raise AppError(_ALREADY_CONNECTED, status_code=409, code="conflict")
        await db.execute(
            "INSERT INTO notification_settings (org_id) VALUES ($1) ON CONFLICT DO NOTHING",
            org["id"],
        )

    task_id, sync_mode = schedule_sync_or_inline(
        account_id=row["id"],
        org_id=org["id"],
        backfill=True,
    )
    logger.info(
        "account_connected",
        account_id=str(row["id"]),
        org_id=str(org["id"]),
        provider=row["provider"],
        cloud_account_id=row["account_id"],
        sync_mode=sync_mode,
        sync_task_id=task_id,
    )
    await audit.record(db, org["id"], "account.connected", target=body.display_name, detail=body.provider, user=user)
    return {
        "id": str(row["id"]),
        "provider": row["provider"],
        "account_id": row["account_id"],
        "display_name": row["display_name"],
        "last_sync_status": row["last_sync_status"],
        "created_at": row["created_at"].isoformat(),
        "sync_task_id": task_id,
        "sync_mode": sync_mode,
    }


@router.post("/sync-all")
@limiter.limit("10/hour")
async def sync_all(
    request: Request,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    """Start a sync for every connected account that is not already syncing."""
    rows = await db.fetch(
        """
        SELECT id FROM cloud_accounts
        WHERE org_id = $1 AND is_active = TRUE AND last_sync_status <> 'running'
        """,
        org["id"],
    )
    for row in rows:
        schedule_sync_or_inline(account_id=row["id"], org_id=org["id"], backfill=False)
    return {"started": len(rows)}


@router.get("/{account_id}")
async def get_account(
    account_id: UUID,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    row = await db.fetchrow(
        "SELECT * FROM cloud_accounts WHERE id = $1 AND org_id = $2 AND is_active = TRUE",
        account_id,
        org["id"],
    )
    if not row:
        raise AppError("Account not found", status_code=404)
    return _serialize_account(row)


@router.put("/{account_id}")
@limiter.limit("60/hour")
async def update_account(
    request: Request,
    account_id: UUID,
    body: AccountUpdateRequest,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    existing = await db.fetchrow(
        "SELECT * FROM cloud_accounts WHERE id = $1 AND org_id = $2 AND is_active = TRUE",
        account_id,
        org["id"],
    )
    if not existing:
        raise AppError("Account not found", status_code=404)

    credentials_enc = existing["credentials_enc"]
    last_sync_status = existing["last_sync_status"]
    if body.credentials is not None:
        try:
            credentials = validate_provider_credentials(existing["provider"], body.credentials)
        except ValueError as exc:
            raise AppError(str(exc), status_code=400) from exc
        # New credentials for a different cloud account would mix two accounts' history.
        # Google Cloud accounts connected before datasets were part of the ID have the project only.
        same = {_provider_account_id(existing["provider"], credentials), credentials.get("project_id")}
        if existing["account_id"] not in same:
            raise AppError(
                "These credentials belong to a different cloud account. "
                "Connect it as a new account instead.",
                status_code=400,
            )
        await _require_connection(
            existing["provider"], credentials, existing["account_id"], org["currency"]
        )
        credentials_enc = aes_encrypt(json.dumps(credentials))
        last_sync_status = "never"

    row = await db.fetchrow(
        """
        UPDATE cloud_accounts
        SET display_name = COALESCE($1, display_name),
            credentials_enc = $2,
            last_sync_status = $3
        WHERE id = $4 AND org_id = $5
        RETURNING *
        """,
        body.display_name,
        credentials_enc,
        last_sync_status,
        account_id,
        org["id"],
    )
    await audit.record(db, org["id"], "account.updated", target=row["display_name"], detail="credentials replaced" if body.credentials else None, user=user)
    return _serialize_account(row)  # type: ignore[arg-type]


@router.delete("/{account_id}", response_model=MessageResponse)
async def delete_account(
    account_id: UUID,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> MessageResponse:
    # Keep the cost history but not the secret: a removed account must not hold live access.
    name = await db.fetchval(
        """
        UPDATE cloud_accounts SET is_active = FALSE, credentials_enc = ''
        WHERE id = $1 AND org_id = $2 AND is_active = TRUE
        RETURNING display_name
        """,
        account_id,
        org["id"],
    )
    if name is None:
        raise AppError("Account not found", status_code=404)
    # It never syncs again, so nothing else would close its "sync keeps failing" alert.
    await AlertService().sync_recovered(org["id"], account_id)
    await audit.record(db, org["id"], "account.removed", target=name, user=user)
    await invalidate_dashboard_cache(str(org["id"]))
    return MessageResponse(message="Account deactivated")


@router.post("/{account_id}/test", response_model=HealthCheckResponse)
@limiter.limit("20/15minutes")
async def test_account(
    request: Request,
    account_id: UUID,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> HealthCheckResponse:
    row = await db.fetchrow(
        "SELECT * FROM cloud_accounts WHERE id = $1 AND org_id = $2 AND is_active = TRUE",
        account_id,
        org["id"],
    )
    if not row:
        raise AppError("Account not found", status_code=404)
    return await _test_connection(
        row["provider"],
        json.loads(aes_decrypt(row["credentials_enc"])),
        row["account_id"],
        org["currency"],
    )


@router.post("/{account_id}/sync", response_model=SyncTriggerResponse)
@limiter.limit("60/hour")
async def trigger_sync(
    request: Request,
    account_id: UUID,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> SyncTriggerResponse:
    row = await db.fetchrow(
        "SELECT id FROM cloud_accounts WHERE id = $1 AND org_id = $2 AND is_active = TRUE",
        account_id,
        org["id"],
    )
    if not row:
        raise AppError("Account not found", status_code=404)

    rl_key = f"rl:sync:{account_id}"
    count = await redis_incr(rl_key, expire_seconds=3600)
    if count is not None and count > 5:
        raise AppError("Sync rate limit exceeded for this account", status_code=429)

    task_id, sync_mode = schedule_sync_or_inline(
        account_id=account_id,
        org_id=org["id"],
        backfill=False,
    )
    message = "Sync queued" if sync_mode == "queued" else "Sync started inline (no Celery)"
    return SyncTriggerResponse(message=message, task_id=task_id)


@router.get("/{account_id}/sync-logs")
async def list_sync_logs(
    account_id: UUID,
    request: Request,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    exists = await db.fetchval(
        "SELECT 1 FROM cloud_accounts WHERE id = $1 AND org_id = $2",
        account_id,
        org["id"],
    )
    if not exists:
        raise AppError("Account not found", status_code=404)

    pg = get_pagination(request)
    total = await db.fetchval(
        "SELECT COUNT(*) FROM sync_logs WHERE account_id = $1 AND org_id = $2",
        account_id,
        org["id"],
    )
    rows = await db.fetch(
        """
        SELECT id, status, started_at, finished_at, records_synced, error
        FROM sync_logs
        WHERE account_id = $1 AND org_id = $2
        ORDER BY started_at DESC
        LIMIT $3 OFFSET $4
        """,
        account_id,
        org["id"],
        pg["limit"],
        pg["offset"],
    )
    data = [
        {
            "id": str(r["id"]),
            "status": r["status"],
            "started_at": r["started_at"].isoformat(),
            "finished_at": r["finished_at"].isoformat() if r["finished_at"] else None,
            "records_synced": r["records_synced"],
            "error": r["error"],
        }
        for r in rows
    ]
    return paginated_response(data, int(total or 0), pg["page"], pg["limit"])
