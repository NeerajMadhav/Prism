"""Allocation rules (stored as virtual tags). Every change re-tags all history in the background."""

import json
from typing import Annotated, Any
from uuid import UUID

import asyncpg
from fastapi import APIRouter, BackgroundTasks, Depends, Request
from pydantic import BaseModel, Field, StringConstraints

from src.config.database import get_db, get_pool
from src.middleware.org_scope import get_org_access
from src.middleware.rbac import require_role
from src.services import audit_service as audit
from src.services.virtual_tag_service import VirtualTagService
from src.types.models import UserContext
from src.utils.cache import invalidate_dashboard_cache
from src.ws.ws_manager import emit_event
from src.utils.errors import AppError
from src.utils.regex_utils import validate_regex_pattern

router = APIRouter(prefix="/v1/orgs/{org_id}/virtual-tags", tags=["virtual-tags"])


TagText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
TagKey = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, pattern=r"^[A-Za-z0-9][\w .:/-]{0,63}$")]
Conditions = Annotated[list[dict], Field(max_length=20)]


class VirtualTagRuleCreate(BaseModel):
    name: TagText
    tag_key: TagKey
    tag_value: TagText
    conditions: Conditions
    split_config: dict | None = None
    priority: int | None = Field(default=None, ge=0, le=100_000)


class VirtualTagRuleUpdate(BaseModel):
    name: TagText | None = None
    tag_key: TagKey | None = None
    tag_value: TagText | None = None
    conditions: Conditions | None = None
    split_config: dict | None = None
    is_active: bool | None = None


class RulePriority(BaseModel):
    rule_id: UUID
    priority: int = Field(ge=0, le=100_000)


class ReorderRequest(BaseModel):
    order: list[RulePriority] = Field(min_length=1, max_length=500)


_OPERATORS = {
    "equals", "contains", "starts_with", "regex",
    "greater_than", "less_than", "tag_exists", "tag_equals",
}
_FIELDS = {"service", "provider", "account_id", "region", "cost_usd"}


def _validate_conditions(conditions: list[dict]) -> None:
    if not conditions:
        raise AppError("Add at least one condition", status_code=400)
    for cond in conditions:
        op = cond.get("op") or cond.get("operator")
        field = str(cond.get("field", "service"))
        value = str(cond.get("value", ""))
        if op not in _OPERATORS:
            raise AppError("Unknown condition operator", status_code=400)
        if field not in _FIELDS and not field.startswith("tag:"):
            raise AppError("Unknown condition field", status_code=400)
        # An empty "contains" would match everything.
        if op != "tag_equals" and not value.strip() or len(value) > 256:
            raise AppError("Each condition needs a value of up to 256 characters", status_code=400)
        if op == "regex":
            validate_regex_pattern(value)
        if op in ("greater_than", "less_than"):
            try:
                float(value)
            except ValueError as exc:
                raise AppError("Enter a number to compare with", status_code=400) from exc


def _validate_split(split_config: dict | None) -> None:
    if not split_config:
        return
    targets = split_config.get("targets") or []
    total = sum(float(t.get("pct", 0)) for t in targets)
    if abs(total - 100.0) > 0.01:
        raise AppError("split_config targets must sum to 100", status_code=400)


@router.get("/")
async def list_rules(
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> list[dict]:
    rows = await db.fetch(
        """
        SELECT * FROM virtual_tag_rules
        WHERE org_id = $1 AND is_active = TRUE
        ORDER BY priority ASC
        """,
        org["id"],
    )
    return [_serialize(r) for r in rows]


@router.post("/", status_code=201)
async def create_rule(
    body: VirtualTagRuleCreate,
    background: BackgroundTasks,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("editor")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    _validate_conditions(body.conditions)
    _validate_split(body.split_config)
    priority = body.priority
    if priority is None:
        priority = await db.fetchval(
            "SELECT COALESCE(MAX(priority), 0) + 1 FROM virtual_tag_rules WHERE org_id = $1",
            org["id"],
        )
    row = await db.fetchrow(
        """
        INSERT INTO virtual_tag_rules (
          org_id, name, tag_key, tag_value, conditions, split_config, priority
        ) VALUES ($1,$2,$3,$4,$5::jsonb,$6::jsonb,$7)
        RETURNING *
        """,
        org["id"],
        body.name,
        body.tag_key,
        body.tag_value,
        json.dumps(body.conditions),
        json.dumps(body.split_config) if body.split_config else None,
        priority,
    )
    background.add_task(_apply_in_background, org["id"], row["id"])
    await audit.record(
        db, org["id"], "allocation.created", user=user, target=row["name"],
        detail=f"{row['tag_key']} = {row['tag_value']}",
    )
    return _serialize(row)  # type: ignore[arg-type]


@router.put("/reorder")
async def reorder_rules(
    body: ReorderRequest,
    background: BackgroundTasks,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("editor")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    async with db.transaction():
        for item in body.order:
            await db.execute(
                """
                UPDATE virtual_tag_rules SET priority = $3
                WHERE id = $1 AND org_id = $2
                """,
                item.rule_id,
                org["id"],
                item.priority,
            )
    background.add_task(_apply_in_background, org["id"])
    return {"message": "Priorities updated"}


@router.put("/{rule_id}")
async def update_rule(
    rule_id: UUID,
    body: VirtualTagRuleUpdate,
    background: BackgroundTasks,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("editor")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    if body.conditions is not None:
        _validate_conditions(body.conditions)
    if body.split_config is not None:
        _validate_split(body.split_config)
    row = await db.fetchrow(
        """
        UPDATE virtual_tag_rules
        SET name = COALESCE($3, name),
            tag_key = COALESCE($4, tag_key),
            tag_value = COALESCE($5, tag_value),
            conditions = COALESCE($6::jsonb, conditions),
            split_config = COALESCE($7::jsonb, split_config),
            is_active = COALESCE($8, is_active),
            updated_at = NOW()
        WHERE id = $1 AND org_id = $2
        RETURNING *
        """,
        rule_id,
        org["id"],
        body.name,
        body.tag_key,
        body.tag_value,
        json.dumps(body.conditions) if body.conditions is not None else None,
        json.dumps(body.split_config) if body.split_config is not None else None,
        body.is_active,
    )
    if row is None:
        raise AppError("Rule not found", status_code=404)
    background.add_task(_apply_in_background, org["id"], row["id"])
    await audit.record(
        db, org["id"], "allocation.updated", user=user, target=row["name"],
        detail=f"{row['tag_key']} = {row['tag_value']}",
    )
    return _serialize(row)


@router.delete("/{rule_id}")
async def delete_rule(
    rule_id: UUID,
    background: BackgroundTasks,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("editor")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    name = await db.fetchval(
        """
        UPDATE virtual_tag_rules SET is_active = FALSE
        WHERE id = $1 AND org_id = $2 AND is_active = TRUE RETURNING name
        """,
        rule_id,
        org["id"],
    )
    if name is None:
        raise AppError("Rule not found", status_code=404)
    background.add_task(_apply_in_background, org["id"])
    await audit.record(db, org["id"], "allocation.deleted", user=user, target=name)
    return {"message": "Rule deleted"}


@router.post("/{rule_id}/apply")
async def apply_rule(
    rule_id: UUID,
    background: BackgroundTasks,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("editor")),
) -> dict:
    background.add_task(_apply_in_background, org["id"], rule_id)
    return {"message": "Retroactive apply started"}


async def _apply_in_background(org_id: UUID, rule_id: UUID | None = None) -> None:
    async with get_pool().acquire() as db:
        result = await VirtualTagService.apply_rules(db, org_id, rule_id)
    # Browsers refetch on this event, so the stale cache has to be gone first.
    await invalidate_dashboard_cache(str(org_id))
    await emit_event(str(org_id), "virtual_tags.progress", result)


@router.get("/audit-log")
async def audit_log(
    request: Request,
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> list[dict]:
    from src.utils.pagination import get_pagination

    params = get_pagination(request)
    rows = await db.fetch(
        """
        SELECT * FROM virtual_tag_audit_log
        WHERE org_id = $1
        ORDER BY started_at DESC
        LIMIT $2 OFFSET $3
        """,
        org["id"],
        params["limit"],
        params["offset"],
    )
    return [
        {
            "id": str(r["id"]),
            "rule_id": str(r["rule_id"]) if r["rule_id"] else None,
            "status": r["status"],
            "started_at": r["started_at"].isoformat(),
            "finished_at": r["finished_at"].isoformat() if r["finished_at"] else None,
            "rows_processed": r["rows_processed"],
            "rows_updated": r["rows_updated"],
        }
        for r in rows
    ]


def _decoded(value: Any) -> Any:
    """The driver returns JSONB as text."""
    return json.loads(value) if isinstance(value, str) else value


def _serialize(row: asyncpg.Record) -> dict:
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "tag_key": row["tag_key"],
        "tag_value": row["tag_value"],
        "conditions": _decoded(row["conditions"]) or [],
        "split_config": _decoded(row["split_config"]),
        "priority": row["priority"],
        "is_active": row["is_active"],
    }
