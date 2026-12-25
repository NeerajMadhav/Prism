"""Notification channel settings."""

import asyncio
from uuid import UUID

import asyncpg
import httpx
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from src.config.database import get_db
from src.middleware.org_scope import get_org_access
from src.middleware.rate_limit import limiter
from src.middleware.rbac import require_role
from src.services import audit_service as audit
from src.services.alert_service import THRESHOLDS
from src.services.email_service import EmailService
from src.types.models import UserContext
from src.utils.encrypt import aes_encrypt
from src.utils.errors import AppError
from src.utils.logger import get_logger
from src.utils.validate_webhook_url import validate_webhook_url, verify_dispatch_url

logger = get_logger(__name__)

router = APIRouter(prefix="/v1/orgs/{org_id}/notifications", tags=["notifications"])
email_service = EmailService()


class NotificationSettingsUpdate(BaseModel):
    alert_emails: list[EmailStr] | None = Field(default=None, max_length=50)
    teams_webhook_url: str | None = None
    slack_webhook_url: str | None = None
    alert_threshold_75: bool | None = None
    alert_threshold_90: bool | None = None
    alert_threshold_100: bool | None = None
    alert_threshold_125: bool | None = None
    alert_threshold_150: bool | None = None


def _mask_url(url: str | None) -> str | None:
    if not url:
        return None
    return f"{url[:5]}***"


def _serialize(row: asyncpg.Record, email_configured: bool) -> dict:
    return {
        "alert_emails": row["alert_emails"] or [],
        "teams_webhook_url": _mask_url(row["teams_webhook_url"]),
        "slack_webhook_url": _mask_url(row["slack_webhook_url"]),
        "email_configured": email_configured,
        **{f"alert_threshold_{t}": row[f"alert_threshold_{t}"] for t in THRESHOLDS},
    }


@router.get("/")
async def get_notifications(
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    await db.execute(
        "INSERT INTO notification_settings (org_id) VALUES ($1) ON CONFLICT DO NOTHING", org["id"]
    )
    row = await db.fetchrow("SELECT * FROM notification_settings WHERE org_id = $1", org["id"])
    mail = await email_service.for_org(db, org["id"])
    return _serialize(row, mail.configured)  # type: ignore[arg-type]


@router.put("/")
async def update_notifications(
    body: NotificationSettingsUpdate,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    changes = body.model_dump(exclude_unset=True)
    for field in ("teams_webhook_url", "slack_webhook_url"):
        if changes.get(field):
            await asyncio.to_thread(validate_webhook_url, changes[field])
        elif field in changes:
            changes[field] = None  # an empty value disconnects the channel
    # Only the webhook URLs may be null; null for anything else means "leave as is".
    changes = {k: v for k, v in changes.items() if v is not None or k.endswith("_url")}
    if "alert_emails" in changes:
        changes["alert_emails"] = sorted({str(e).lower() for e in changes["alert_emails"]})
    await db.execute(
        "INSERT INTO notification_settings (org_id) VALUES ($1) ON CONFLICT DO NOTHING", org["id"]
    )
    if changes:
        # Column names come from the request model's own fields, never from user input.
        assignments = ", ".join(f"{col} = ${i}" for i, col in enumerate(changes, start=2))
        await db.execute(
            f"UPDATE notification_settings SET {assignments} WHERE org_id = $1",
            org["id"],
            *changes.values(),
        )
    await audit.record(db, org["id"], "notifications.updated", detail=", ".join(sorted(changes)), user=user)
    row = await db.fetchrow("SELECT * FROM notification_settings WHERE org_id = $1", org["id"])
    mail = await email_service.for_org(db, org["id"])
    return _serialize(row, mail.configured)  # type: ignore[arg-type]


@router.post("/test/email")
@limiter.limit("10/hour")
async def test_email(
    request: Request,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    emails = await db.fetchval(
        "SELECT alert_emails FROM notification_settings WHERE org_id = $1", org["id"]
    )
    if not emails:
        return {"ok": False, "error": "Add at least one alert email first"}
    mail = await email_service.for_org(db, org["id"])
    if not mail.configured:
        return {"ok": False, "error": "Email is not set up yet"}
    text = "This is a test from PRISM. Alerts will arrive at this address."
    ok = await asyncio.to_thread(
        mail.send_alert_email, list(emails), org["name"], "PRISM test", f"<p>{text}</p>", text
    )
    return {"ok": ok, "error": None if ok else mail.last_error or "The mail service rejected the message"}


class MailSettingsUpdate(BaseModel):
    """A Microsoft Entra app with the Mail.Send application permission."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    # Placed in the sign-in address, so only a tenant ID or domain is accepted.
    tenant_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9.-]{2,252}$")
    client_id: str = Field(pattern=r"^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")
    client_secret: str | None = Field(default=None, min_length=1, max_length=500)
    sender: EmailStr


@router.get("/mail")
async def get_mail(
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    """The workspace's mailbox, and whether the server's own mail covers for it."""
    row = await db.fetchrow("SELECT * FROM org_mail_settings WHERE org_id = $1", org["id"])
    return {
        "configured": row is not None,
        "server_mail": email_service.configured,
        "tenant_id": row["tenant_id"] if row else None,
        "client_id": row["client_id"] if row else None,
        "sender": row["sender"] if row else None,
    }


@router.put("/mail")
async def update_mail(
    body: MailSettingsUpdate,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    saved = await db.fetchrow("SELECT * FROM org_mail_settings WHERE org_id = $1", org["id"])
    if body.client_secret:
        secret = aes_encrypt(body.client_secret)
    elif saved and (saved["tenant_id"], saved["client_id"]) == (body.tenant_id, body.client_id):
        secret = saved["client_secret_enc"]
    else:
        # A stored secret must not be sent to a tenant it was not entered for.
        raise AppError("Enter the client secret", status_code=400)
    await db.execute(
        """
        INSERT INTO org_mail_settings (org_id, tenant_id, client_id, client_secret_enc, sender)
        VALUES ($1, $2, $3, $4, $5)
        ON CONFLICT (org_id) DO UPDATE SET
          tenant_id = EXCLUDED.tenant_id, client_id = EXCLUDED.client_id,
          client_secret_enc = EXCLUDED.client_secret_enc, sender = EXCLUDED.sender,
          updated_at = NOW()
        """,
        org["id"],
        body.tenant_id,
        body.client_id,
        secret,
        str(body.sender).lower(),
    )
    await audit.record(db, org["id"], "mail.updated", user=user, target=str(body.sender).lower())
    return await get_mail(org, user, db)


@router.delete("/mail")
async def delete_mail(
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    await db.execute("DELETE FROM org_mail_settings WHERE org_id = $1", org["id"])
    await audit.record(db, org["id"], "mail.removed", user=user)
    return await get_mail(org, user, db)


@router.post("/mail/test")
@limiter.limit("10/hour")
async def test_mail(
    request: Request,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    """Send a test message to the admin who asked for it."""
    mail = await email_service.for_org(db, org["id"])
    if not mail.configured:
        return {"ok": False, "error": "Email is not set up yet"}
    text = "This is a test from PRISM. Reports, alerts and invites will come from this address."
    ok = await asyncio.to_thread(
        mail.send_alert_email, [user.email], org["name"], "PRISM test", f"<p>{text}</p>", text
    )
    return {"ok": ok, "error": None if ok else mail.last_error or "The message was rejected"}


async def _test_webhook(db: asyncpg.Connection, org_id: UUID, column: str, name: str) -> dict:
    row = await db.fetchrow(
        "SELECT teams_webhook_url, slack_webhook_url FROM notification_settings WHERE org_id = $1",
        org_id,
    )
    url = row[column] if row else None
    if not url:
        return {"ok": False, "error": f"{name} webhook not configured"}
    if not await asyncio.to_thread(verify_dispatch_url, url):
        return {"ok": False, "error": "Webhook URL failed safety checks"}
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
            resp = await client.post(url, json={"text": "PRISM test"})
    except httpx.HTTPError as exc:
        logger.warning("webhook_test_failed", channel=name, org_id=str(org_id), error=str(exc))
        return {"ok": False, "error": "Webhook test failed"}
    if not resp.is_success:
        return {"ok": False, "error": f"{name} answered with HTTP {resp.status_code}"}
    return {"ok": True}


@router.post("/test/teams")
@limiter.limit("20/hour")
async def test_teams(
    request: Request,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    return await _test_webhook(db, org["id"], "teams_webhook_url", "Teams")


@router.post("/test/slack")
@limiter.limit("20/hour")
async def test_slack(
    request: Request,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    return await _test_webhook(db, org["id"], "slack_webhook_url", "Slack")
