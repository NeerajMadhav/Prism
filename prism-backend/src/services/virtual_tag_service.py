"""Allocation rules: assign spend to a team, product or any other tag.

What: each active rule sets one tag on the cost rows its conditions match. For each tag, the
first matching rule by priority wins.
Why a separate `rule_tags` column: rows are recomputed from scratch, so editing or deleting a
rule never leaves an old assignment behind, and the provider's own tags stay untouched.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any
from uuid import UUID

from src.utils.logger import get_logger

logger = get_logger(__name__)

_BATCH = 5000


def _as_dict(value: Any) -> dict[str, str]:
    return json.loads(value) if isinstance(value, str) else dict(value or {})


def _matches(record: dict[str, Any], condition: dict[str, Any]) -> bool:
    op = condition.get("op") or condition.get("operator")
    field = str(condition.get("field", "service"))
    value = str(condition.get("value", ""))
    if op in ("tag_exists", "tag_equals"):
        key = condition.get("key") or condition.get("tag_key") or value
        if op == "tag_exists":
            return key in record["tags"]
        return record["tags"].get(key) == (condition.get("tag_value") or condition.get("expected"))
    if op in ("greater_than", "less_than"):
        cost = float(record["cost_usd"] or 0)
        return cost > float(value) if op == "greater_than" else cost < float(value)
    current = record["tags"].get(field[4:], "") if field.startswith("tag:") else record.get(field)
    # Names differ in case between providers and people, so matching ignores it.
    have, want = str(current or "").lower(), value.lower()
    if op == "equals":
        return have == want
    if op == "contains":
        return want in have
    if op == "starts_with":
        return have.startswith(want)
    if op == "regex":
        return bool(re.search(value, str(current or "")))
    return False


def assigned_tags(record: dict[str, Any], rules: list[dict[str, Any]]) -> dict[str, str]:
    """Tags the rules give this row. `rules` must be in priority order."""
    out: dict[str, str] = {}
    for rule in rules:
        if rule["tag_key"] in out or not rule["conditions"]:
            continue
        if all(_matches(record, condition) for condition in rule["conditions"]):
            out[rule["tag_key"]] = rule["tag_value"]
    return out


class VirtualTagService:
    @staticmethod
    async def apply_after_sync(conn: Any, org_id: UUID, since: datetime) -> None:
        """Tag freshly synced rows, so new costs follow the rules without a manual re-run."""
        has_rules = await conn.fetchval(
            "SELECT 1 FROM virtual_tag_rules WHERE org_id = $1 AND is_active = TRUE LIMIT 1", org_id
        )
        if has_rules:
            await VirtualTagService.apply_rules(conn, org_id, since=since)

    @staticmethod
    async def apply_rules(
        conn: Any, org_id: UUID, rule_id: UUID | None = None, since: datetime | None = None
    ) -> dict[str, int]:
        """Recompute rule tags for the org's rows (all of them, or from `since` on)."""
        # Two edits in a row must not interleave, or the older rule set could win.
        async with conn.transaction():
            await conn.execute(
                "SELECT pg_advisory_xact_lock(hashtext('tags:' || $1::text))", str(org_id)
            )
            return await VirtualTagService._apply(conn, org_id, rule_id, since)

    @staticmethod
    async def _apply(
        conn: Any, org_id: UUID, rule_id: UUID | None, since: datetime | None
    ) -> dict[str, int]:
        started = await conn.fetchval("SELECT clock_timestamp()")
        rules = [
            {
                "tag_key": rule["tag_key"].lower(),
                "tag_value": rule["tag_value"],
                "conditions": json.loads(rule["conditions"])
                if isinstance(rule["conditions"], str)
                else rule["conditions"] or [],
            }
            for rule in await conn.fetch(
                """
                SELECT tag_key, tag_value, conditions FROM virtual_tag_rules
                WHERE org_id = $1 AND is_active = TRUE ORDER BY priority, created_at
                """,
                org_id,
            )
        ]
        processed = updated = 0
        last_id: Any = None
        while True:
            rows = await conn.fetch(
                """
                SELECT id, time, provider, account_id::text AS account_id, service, region,
                       cost_usd, tags, rule_tags
                FROM cost_records
                WHERE org_id = $1 AND ($2::timestamptz IS NULL OR time >= $2)
                  AND ($3::uuid IS NULL OR id > $3)
                ORDER BY id LIMIT $4
                """,
                org_id,
                since,
                last_id,
                _BATCH,
            )
            if not rows:
                break
            last_id = rows[-1]["id"]
            changes: list[tuple[Any, ...]] = []
            for row in rows:
                wanted = assigned_tags({**dict(row), "tags": _as_dict(row["tags"])}, rules)
                if wanted != _as_dict(row["rule_tags"]):
                    changes.append((org_id, row["time"], row["id"], json.dumps(wanted)))
            # org_id and time let the update use an index; id alone has none.
            await conn.executemany(
                """
                UPDATE cost_records SET rule_tags = $4::jsonb
                WHERE org_id = $1 AND time = $2 AND id = $3
                """,
                changes,
            )
            processed += len(rows)
            updated += len(changes)
        await conn.execute(
            """
            INSERT INTO virtual_tag_audit_log
              (org_id, rule_id, status, started_at, finished_at, rows_processed, rows_updated)
            VALUES ($1, $2, 'completed', $3, clock_timestamp(), $4, $5)
            """,
            org_id,
            rule_id,
            started,
            processed,
            updated,
        )
        return {"processed": processed, "updated": updated}
