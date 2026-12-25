"""Deleting something also closes its alerts, and the activity list names it."""

from __future__ import annotations

import asyncpg
from httpx import AsyncClient


async def test_deleting_a_budget_closes_only_its_alerts(
    client: AsyncClient, auth_headers: dict, owner: dict, clean_db: asyncpg.Pool
) -> None:
    org = owner["org_id"]
    caps = []
    for name in ("Gone", "Kept"):
        cap = await clean_db.fetchval(
            """
            INSERT INTO budget_caps (org_id, name, scope, scope_value, cap_amount)
            VALUES ($1, $2, 'platform', 'aws', 10) RETURNING id
            """,
            org,
            name,
        )
        await clean_db.execute(
            """
            INSERT INTO alerts (org_id, cap_id, type, severity, threshold_percent, message)
            VALUES ($1, $2, 'cap_threshold', 'critical', 100, $3)
            """,
            org,
            cap,
            name,
        )
        caps.append(cap)
    url = f"/v1/orgs/{org}/caps/{caps[0]}"
    assert (await client.delete(url, headers=auth_headers)).status_code == 200
    open_alerts = await clean_db.fetch(
        "SELECT message FROM alerts WHERE org_id = $1 AND acknowledged_at IS NULL", org
    )
    assert [a["message"] for a in open_alerts] == ["Kept"]


async def test_deleted_key_is_named_and_cannot_be_deleted_twice(
    client: AsyncClient, auth_headers: dict, owner: dict, clean_db: asyncpg.Pool
) -> None:
    org = owner["org_id"]
    key = await clean_db.fetchval(
        """
        INSERT INTO api_keys (org_id, name, key_hash, key_prefix, scopes, user_id)
        VALUES ($1, 'Finance', 'h', 'prism_x', '{read:costs}', $2) RETURNING id
        """,
        org,
        owner["user_id"],
    )
    url = f"/v1/orgs/{org}/api-keys/{key}"
    assert (await client.delete(url, headers=auth_headers)).status_code == 200
    assert (await client.delete(url, headers=auth_headers)).status_code == 404
    target = await clean_db.fetchval(
        "SELECT target FROM audit_log WHERE org_id = $1 AND action = 'api_key.revoked'", org
    )
    assert target == "Finance"
