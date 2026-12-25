"""Cost optimization recommendation routes."""

from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from src.config.database import get_db
from src.middleware.org_scope import get_org_access
from src.middleware.rate_limit import limiter
from src.middleware.rbac import require_role
from src.services import audit_service as audit
from src.services.recommendation_service import RecommendationService
from src.types.models import UserContext
from src.utils.errors import AppError
from src.utils.pagination import get_pagination, paginated_response

router = APIRouter(prefix="/v1/orgs/{org_id}/recommendations", tags=["recommendations"])


class RecommendationStatusUpdate(BaseModel):
    status: str = Field(pattern="^(open|implemented|rejected|archived)$")


@router.get("/")
async def list_recommendations(
    request: Request,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    params = get_pagination(request)
    filters = ["org_id = $1"]
    args: list = [org["id"]]
    if request.query_params.get("type"):
        args.append(request.query_params["type"])
        filters.append(f"type = ${len(args)}")
    if request.query_params.get("status"):
        args.append(request.query_params["status"])
        filters.append(f"status = ${len(args)}")
    else:
        args.append("open")
        filters.append(f"status = ${len(args)}")
    if request.query_params.get("provider"):
        args.append(request.query_params["provider"])
        filters.append(f"metadata->>'provider' = ${len(args)}")
    where = " AND ".join(filters)
    total = await db.fetchval(f"SELECT COUNT(*) FROM recommendations WHERE {where}", *args)
    rows = await db.fetch(
        f"""
        SELECT *, metadata->>'provider' AS provider,
          (SELECT display_name FROM cloud_accounts ca WHERE ca.id = recommendations.account_id)
            AS account_name
        FROM recommendations WHERE {where}
        ORDER BY savings_usd DESC NULLS LAST
        LIMIT ${len(args) + 1} OFFSET ${len(args) + 2}
        """,
        *args,
        params["limit"],
        params["offset"],
    )
    open_savings = await db.fetchval(
        "SELECT COALESCE(SUM(savings_usd), 0) FROM recommendations WHERE org_id = $1 AND status = 'open'",
        org["id"],
    )
    data = [
        {
            "id": str(r["id"]),
            "type": r["type"],
            "title": r["title"],
            "description": r["description"],
            "savings_usd": float(r["savings_usd"] or 0),
            "confidence": r["confidence"],
            "status": r["status"],
            "provider": r["provider"],
            "account_name": r["account_name"],
            "created_at": r["created_at"].isoformat(),
        }
        for r in rows
    ]
    result = paginated_response(data, int(total or 0), params["page"], params["limit"])
    return {**result, "open_savings_usd": float(open_savings)}


@router.post("/refresh")
@limiter.limit("10/minute")
async def refresh_recommendations(
    request: Request,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("editor")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    """Recompute from stored data now. Provider advice refreshes daily (AWS bills each call)."""
    created = await RecommendationService.generate_for_org(db, org["id"], provider_advice=False)
    return {"created": created}


@router.put("/{rec_id}/status")
async def update_status(
    rec_id: UUID,
    body: RecommendationStatusUpdate,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("editor")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    row = await db.fetchrow(
        """
        UPDATE recommendations
        SET status = $3, updated_at = NOW()
        WHERE id = $1 AND org_id = $2
        RETURNING *
        """,
        rec_id,
        org["id"],
        body.status,
    )
    if row is None:
        raise AppError("Recommendation not found", status_code=404)
    await audit.record(db, org["id"], "recommendation.updated", target=row["title"], detail=row["status"], user=user)
    return {
        "id": str(row["id"]),
        "status": row["status"],
        "title": row["title"],
    }
