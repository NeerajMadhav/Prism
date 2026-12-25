"""Audit trail: who changed what, for admins to review.

Call `record()` right after a change succeeds. `detail` is shown in the UI, so never put
credentials, tokens or webhook addresses in it.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from structlog.contextvars import get_contextvars

from src.types.models import UserContext

RETENTION_DAYS = 400


async def record(
    db: Any,
    org_id: UUID,
    action: str,
    *,
    user: UserContext | None = None,
    user_id: UUID | None = None,
    actor: str | None = None,
    target: str | None = None,
    detail: str | None = None,
) -> None:
    """Store one entry. `action` is `area.verb`, for example `account.connected`."""
    await db.execute(
        """
        INSERT INTO audit_log (org_id, user_id, actor, action, target, detail, ip)
        VALUES ($1, $2, $3, $4, $5, $6, $7)
        """,
        org_id,
        user.user_id if user else user_id,
        user.email if user else actor or "system",
        action,
        target,
        detail,
        get_contextvars().get("client_ip"),
    )
