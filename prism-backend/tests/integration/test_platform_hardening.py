"""Security headers, limits, audit trail, multi-account costs, allocation and workspace mail."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from src.config.settings import Settings
from tests.conftest import STRONG_PASSWORD


async def test_headers_and_body_limit(client: AsyncClient, auth_headers: dict) -> None:
    res = await client.get("/v1/auth/me", headers={**auth_headers, "X-Request-Id": "bad id\t!"})
    assert res.headers["cache-control"] == "no-store"
    assert res.headers["x-frame-options"] == "DENY"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-request-id"] != "bad id\t!"
    big = await client.post("/v1/auth/login", content=b"x" * 1_100_000)
    assert big.status_code == 413


async def test_limits_follow_the_user_and_say_when_to_retry(
    client: AsyncClient, auth_headers: dict, other_auth_headers: dict, enable_rate_limit: None
) -> None:
    body = {"current_password": "wrong", "new_password": STRONG_PASSWORD}
    codes = [
        (await client.post("/v1/auth/change-password", headers=auth_headers, json=body)).status_code
        for _ in range(10)
    ]
    assert set(codes) == {400}
    blocked = await client.post("/v1/auth/change-password", headers=auth_headers, json=body)
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0
    assert "Try again in" in blocked.json()["error"]
    other = await client.post("/v1/auth/change-password", headers=other_auth_headers, json=body)
    assert other.status_code == 400, "one user's limit must not affect another on the same address"


async def test_repeated_failures_pause_sign_in_for_that_email(
    client: AsyncClient, owner: dict, monkeypatch: pytest.MonkeyPatch, enable_rate_limit: None
) -> None:
    from src.middleware.rate_limit import SignInGuard

    for _ in range(10):
        SignInGuard.failed(owner["email"])
    res = await client.post(
        "/v1/auth/login", json={"email": owner["email"], "password": owner["password"]}
    )
    assert res.status_code == 429
    SignInGuard.succeeded(owner["email"])
    assert not SignInGuard.blocked(owner["email"])


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"JWT_ACCESS_SECRET": "change-me-access-secret-min-32-chars!!"}, "JWT_ACCESS_SECRET"),
        ({"ENCRYPTION_KEY": "0123456789abcdef" * 4}, "ENCRYPTION_KEY"),
        ({"FRONTEND_URL": "http://prism.example.com"}, "https"),
        ({"SSO_AUTO_JOIN_ORG_ID": "11111111-2222-3333-4444-555555555555"}, "SSO_ALLOWED_DOMAINS"),
        ({"PASSWORD_LOGIN_ENABLED": "false"}, "single sign-on"),
    ],
)
def test_production_refuses_unsafe_settings(changes: dict[str, str], reason: str) -> None:
    good = {
        "ENVIRONMENT": "production", "DATABASE_URL": "x", "FRONTEND_URL": "https://p.example.com",
        "JWT_ACCESS_SECRET": "a" * 40, "JWT_REFRESH_SECRET": "b" * 40,
        "PRISM_INTERNAL_SECRET": "c" * 40, "ENCRYPTION_KEY": "ab" * 32,
    }
    Settings(_env_file=None, **good)
    with pytest.raises(ValidationError, match=reason):
        Settings(_env_file=None, **{**good, **changes})


async def _second_account(db: Any, org_id: Any) -> Any:
    """Another AWS account with $500 of spend today."""
    async with db.acquire() as conn:
        account = await conn.fetchval(
            """
            INSERT INTO cloud_accounts
              (org_id, provider, account_id, display_name, scope, credentials_enc)
            VALUES ($1, 'aws', '444455556666', 'Dev AWS', 'dev', 'x') RETURNING id
            """,
            org_id,
        )
        today = datetime.now(tz=UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        await conn.execute(
            """
            INSERT INTO cost_records (org_id, account_id, provider, time, service, region,
              cost_usd, cost_unblended_usd, cost_amortized_usd, tags)
            VALUES ($1, $2, 'aws', $3, '=Amazon RDS', 'us-east-1', 500, 500, 500, '{"team": "data"}')
            """,
            org_id,
            account,
            today,
        )
    return account


async def test_two_accounts_of_one_provider_filter_and_export(
    client: AsyncClient, auth_headers: dict, owner: dict, seeded_costs: dict, clean_db: Any
) -> None:
    dev = await _second_account(clean_db, owner["org_id"])
    base = f"/v1/orgs/{owner['org_id']}/costs"

    async def get(path: str, **params: Any) -> Any:
        res = await client.get(f"{base}{path}", headers=auth_headers, params=params)
        assert res.status_code == 200, res.text
        return res

    accounts = (await get("/by-account")).json()
    assert {a["name"] for a in accounts} == {"Prod AWS", "Dev AWS"}
    everything = (await get("")).json()["total_usd"]
    assert everything == pytest.approx(sum(a["total_usd"] for a in accounts))

    assert (await get("", account_id=dev)).json()["total_usd"] == 500
    days = (await get("/by-day", account_id=dev)).json()["days"]
    assert sum(d["total_usd"] for d in days) == 500
    assert (await get("/by-day", provider="gcp")).json()["providers"] == []
    assert (await get("/by-service", account_id=dev)).json()["pagination"]["total"] == 1

    rows = list(csv.DictReader(io.StringIO((await get("/export.csv", account_id=dev)).text)))
    assert (rows[0]["BillingAccountName"], float(rows[0]["BilledCost"])) == ("Dev AWS", 500)
    assert rows[0]["ServiceName"] == "'=Amazon RDS", "formulas must not run in a spreadsheet"


async def test_costs_of_another_org_stay_hidden(
    client: AsyncClient, other_auth_headers: dict, other_org_owner: dict, owner: dict,
    seeded_costs: dict,
) -> None:
    res = await client.get(
        f"/v1/orgs/{other_org_owner['org_id']}/costs",
        headers=other_auth_headers,
        params={"account_id": str(seeded_costs["account_id"])},
    )
    assert res.json()["total_usd"] == 0
    res = await client.get(f"/v1/orgs/{owner['org_id']}/costs/export.csv", headers=other_auth_headers)
    assert res.status_code == 403


async def test_allocation_follows_rules_and_undoes_deleted_ones(
    client: AsyncClient, auth_headers: dict, owner: dict, seeded_costs: dict, clean_db: Any
) -> None:
    await _second_account(clean_db, owner["org_id"])
    org = f"/v1/orgs/{owner['org_id']}"

    async def shares() -> dict[str | None, float]:
        res = await client.get(
            f"{org}/costs/by-tag", headers=auth_headers, params={"tag_key": "team"}
        )
        return {r["tag_value"]: r["total_usd"] for r in res.json()}

    before = await shares()
    assert before["data"] == 500
    assert before[None] > 0
    rule = {
        "name": "Prod is Platform", "tag_key": "Team", "tag_value": "platform",
        "conditions": [
            {"field": "account_id", "operator": "equals", "value": str(seeded_costs["account_id"])}
        ],
    }
    created = await client.post(f"{org}/virtual-tags/", headers=auth_headers, json=rule)
    assert created.status_code == 201, created.text
    listed = await client.get(f"{org}/virtual-tags/", headers=auth_headers)
    assert listed.json()[0]["conditions"] == rule["conditions"]
    assert await shares() == {"platform": before[None], "data": 500}
    keys = await client.get(f"{org}/costs/tag-keys", headers=auth_headers)
    assert keys.json() == ["team"]

    order = {"order": [{"rule_id": created.json()["id"], "priority": 5}]}
    res = await client.put(f"{org}/virtual-tags/reorder", headers=auth_headers, json=order)
    assert res.status_code == 200, res.text
    await client.delete(f"{org}/virtual-tags/{created.json()['id']}", headers=auth_headers)
    assert await shares() == before

    empty = {**rule, "conditions": [{"field": "service", "operator": "contains", "value": " "}]}
    res = await client.post(f"{org}/virtual-tags/", headers=auth_headers, json=empty)
    assert res.status_code == 400, "an empty condition would match every row"


async def test_audit_trail_records_changes_for_admins_only(
    client: AsyncClient, auth_headers: dict, owner: dict, clean_db: Any
) -> None:
    org = f"/v1/orgs/{owner['org_id']}"
    cap = {"name": "All spend", "scope": "platform", "scope_value": "aws",
           "cap_amount": 1000}
    created = await client.post(f"{org}/caps/", headers=auth_headers, json=cap)
    assert created.status_code == 201, created.text
    entry = (await client.get(f"{org}/audit-log", headers=auth_headers)).json()["data"][0]
    assert (entry["action"], entry["target"]) == ("budget.created", "All spend")
    assert entry["actor"] == owner["email"]
    async with clean_db.acquire() as conn:
        await conn.execute("UPDATE team_members SET role = 'viewer'")
    assert (await client.get(f"{org}/audit-log", headers=auth_headers)).status_code == 403


async def test_workspace_mailbox(
    client: AsyncClient, auth_headers: dict, owner: dict, clean_db: Any
) -> None:
    url = f"/v1/orgs/{owner['org_id']}/notifications/mail"
    body = {
        "tenant_id": "acme.onmicrosoft.com",
        "client_id": "11111111-2222-3333-4444-555555555555",
        "client_secret": "graph-secret",
        "sender": "Billing@acme.com",
    }
    bad = await client.put(url, headers=auth_headers, json={**body, "tenant_id": "x/../y?z"})
    assert bad.status_code == 400
    saved = await client.put(url, headers=auth_headers, json=body)
    assert saved.json()["configured"] is True
    assert "graph-secret" not in saved.text
    async with clean_db.acquire() as conn:
        stored = await conn.fetchval("SELECT client_secret_enc FROM org_mail_settings")
    assert "graph-secret" not in stored

    used: list[dict] = []

    def send(self: Any, to: list[str], *_a: Any, **_k: Any) -> bool:
        used.append({**self._graph, "to": to})
        return True

    with patch("src.services.email_service.EmailService._send_graph", send):
        res = await client.post(f"{url}/test", headers=auth_headers)
    assert res.json() == {"ok": True, "error": None}
    assert used[0]["sender"] == "billing@acme.com"
    assert used[0]["to"] == [owner["email"]]

    # Changing the tenant without the secret would send the stored one somewhere new.
    del body["client_secret"]
    moved = await client.put(url, headers=auth_headers, json={**body, "tenant_id": "evil.com"})
    assert moved.status_code == 400
    kept = await client.put(url, headers=auth_headers, json=body)
    assert kept.status_code == 200
    gone = await client.delete(url, headers=auth_headers)
    assert gone.json()["configured"] is False
