"""Audit trail for admins."""

import asyncpg
from fastapi import APIRouter, Depends, Request

from src.config.database import get_db
from src.middleware.org_scope import get_org_access
from src.middleware.rbac import require_role
from src.types.models import UserContext
from src.utils.pagination import get_pagination, paginated_response

router = APIRouter(prefix="/v1/orgs/{org_id}/audit-log", tags=["audit"])


@router.get("")
async def list_entries(
    request: Request,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    pg = get_pagination(request)
    total = await db.fetchval("SELECT COUNT(*) FROM audit_log WHERE org_id = $1", org["id"])
    rows = await db.fetch(
        """
        SELECT id, actor, action, target, detail, ip, created_at FROM audit_log
        WHERE org_id = $1 ORDER BY id DESC LIMIT $2 OFFSET $3
        """,
        org["id"],
        pg["limit"],
        pg["offset"],
    )
    data = [
        {**dict(row), "id": str(row["id"]), "created_at": row["created_at"].isoformat()}
        for row in rows
    ]
    return paginated_response(data, int(total or 0), pg["page"], pg["limit"])
