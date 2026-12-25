"""Budget cap routes."""

from uuid import UUID

import asyncpg
from fastapi import APIRouter, BackgroundTasks, Depends

from src.config.database import get_db
from src.middleware.org_scope import get_org_access
from src.middleware.rbac import require_role
from src.services import audit_service as audit
from src.schemas.caps import CapCreateRequest, CapUpdateRequest
from src.services.alert_service import cap_spend
from src.services.refresh import refresh_org
from src.types.models import PROVIDERS, UserContext
from src.utils.date_utils import utc_now
from src.utils.errors import AppError

router = APIRouter(prefix="/v1/orgs/{org_id}/caps", tags=["caps"])


async def _check_scope(db: asyncpg.Connection, org_id: UUID, body: CapCreateRequest) -> None:
    """Reject a cap that could never match any spend."""
    if body.scope == "platform" and body.scope_value not in PROVIDERS:
        raise AppError("Unknown cloud provider", status_code=400)
    if body.scope == "account":
        found = await db.fetchval(
            "SELECT 1 FROM cloud_accounts WHERE org_id = $1 AND id::text = $2 AND is_active = TRUE",
            org_id,
            body.scope_value,
        )
        if not found:
            raise AppError("Cloud account not found", status_code=400)


def _serialize(cap: asyncpg.Record, spend: float | None = None) -> dict:
    pct = None
    if spend is not None and cap["cap_amount"]:
        pct = spend / float(cap["cap_amount"]) * 100
    return {
        "id": str(cap["id"]),
        "name": cap["name"],
        "scope": cap["scope"],
        "scope_value": cap["scope_value"],
        "cap_amount": float(cap["cap_amount"]),
        "period": cap["period"],
        "is_active": cap["is_active"],
        "created_at": cap["created_at"].isoformat(),
        "updated_at": cap["updated_at"].isoformat(),
        "current_month_spend": spend,
        "pct_used": pct,
    }


@router.get("/")
async def list_caps(
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> list[dict]:
    caps = await db.fetch(
        """
        SELECT * FROM budget_caps
        WHERE org_id = $1 AND is_active = TRUE AND deleted_at IS NULL
        ORDER BY created_at DESC
        """,
        org["id"],
    )
    result = []
    for cap in caps:
        spend = await cap_spend(db, org["id"], cap)
        result.append(_serialize(cap, spend))
    return result


@router.post("/", status_code=201)
async def create_cap(
    body: CapCreateRequest,
    background: BackgroundTasks,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("editor")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    await _check_scope(db, org["id"], body)
    row = await db.fetchrow(
        """
        INSERT INTO budget_caps (org_id, name, scope, scope_value, cap_amount, period)
        VALUES ($1, $2, $3, $4, $5, $6)
        RETURNING *
        """,
        org["id"],
        body.name,
        body.scope,
        body.scope_value,
        body.cap_amount,
        body.period,
    )
    # Forecast breach flags and threshold alerts both depend on the cap amount.
    background.add_task(refresh_org, org["id"])
    await audit.record(db, org["id"], "budget.created", target=body.name, detail=f"${body.cap_amount:,.2f}", user=user)
    return _serialize(row, await cap_spend(db, org["id"], row))


@router.get("/{cap_id}")
async def get_cap(
    cap_id: UUID,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    cap = await db.fetchrow(
        """
        SELECT * FROM budget_caps
        WHERE id = $1 AND org_id = $2 AND deleted_at IS NULL
        """,
        cap_id,
        org["id"],
    )
    if cap is None:
        raise AppError("Cap not found", status_code=404)
    spend = await cap_spend(db, org["id"], cap)
    history = await db.fetch(
        """
        SELECT id, type, severity, threshold_percent, triggered_at
        FROM alerts WHERE cap_id = $1 ORDER BY triggered_at DESC LIMIT 20
        """,
        cap_id,
    )
    data = _serialize(cap, spend)
    data["alert_history"] = [
        {
            "id": str(h["id"]),
            "type": h["type"],
            "severity": h["severity"],
            "threshold_percent": float(h["threshold_percent"])
            if h["threshold_percent"] is not None
            else None,
            "triggered_at": h["triggered_at"].isoformat(),
        }
        for h in history
    ]
    return data


@router.put("/{cap_id}")
async def update_cap(
    cap_id: UUID,
    body: CapUpdateRequest,
    background: BackgroundTasks,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("editor")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    cap = await db.fetchrow(
        """
        UPDATE budget_caps
        SET name = COALESCE($3, name),
            cap_amount = COALESCE($4, cap_amount),
            is_active = COALESCE($5, is_active),
            updated_at = NOW()
        WHERE id = $1 AND org_id = $2 AND deleted_at IS NULL
        RETURNING *
        """,
        cap_id,
        org["id"],
        body.name,
        body.cap_amount,
        body.is_active,
    )
    if cap is None:
        raise AppError("Cap not found", status_code=404)
    background.add_task(refresh_org, org["id"])
    spend = await cap_spend(db, org["id"], cap)
    await audit.record(db, org["id"], "budget.updated", target=cap["name"], detail=f"${cap['cap_amount']:,.2f}", user=user)
    return _serialize(cap, spend)


@router.delete("/{cap_id}")
async def delete_cap(
    cap_id: UUID,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    name = await db.fetchval(
        """
        UPDATE budget_caps
        SET is_active = FALSE, deleted_at = $3
        WHERE id = $1 AND org_id = $2 AND deleted_at IS NULL
        RETURNING name
        """,
        cap_id,
        org["id"],
        utc_now(),
    )
    if name is None:
        raise AppError("Cap not found", status_code=404)
    # Nobody can act on an alert of a budget that is gone.
    await db.execute(
        """
        UPDATE alerts SET acknowledged_at = NOW(), acknowledged_by = $3
        WHERE org_id = $1 AND cap_id = $2 AND acknowledged_at IS NULL
        """,
        org["id"],
        cap_id,
        user.user_id,
    )
    await audit.record(db, org["id"], "budget.deleted", target=name, user=user)
    return {"message": "Cap deleted"}
