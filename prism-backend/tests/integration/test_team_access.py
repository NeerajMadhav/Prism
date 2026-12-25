"""Invites, view-only access, and people who belong to several organizations."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from httpx import AsyncClient

from tests.conftest import STRONG_PASSWORD


async def _invite(client: AsyncClient, owner: dict, headers: dict, email: str) -> dict:
    res = await client.post(
        f"/v1/orgs/{owner['org_id']}/team/invite",
        headers=headers,
        json={"email": email, "role": "viewer"},
    )
    assert res.status_code == 201, res.text
    return res.json()


def _token(invite: dict) -> str:
    return parse_qs(urlparse(invite["invite_url"]).query)["token"][0]


async def _login(client: AsyncClient, email: str) -> dict:
    res = await client.post(
        "/v1/auth/login", json={"email": email, "password": STRONG_PASSWORD}
    )
    assert res.status_code == 200, res.text
    return res.json()


async def test_admin_adds_viewer_who_can_only_look(
    client: AsyncClient, auth_headers: dict, owner: dict, seeded_costs: dict, clean_db: Any
) -> None:
    org = owner["org_id"]
    invite = await _invite(client, owner, auth_headers, "viewer@example.com")
    assert invite["email_sent"] is False
    lookup = {"token": _token(invite), "org_id": str(org)}
    details = await client.post(f"/v1/orgs/{org}/team/invite-details", json=lookup)
    assert details.json() == {
        "email": "viewer@example.com",
        "org_name": "Acme Corp",
        "role": "viewer",
        "has_account": False,
    }
    accepted = await client.post(
        f"/v1/orgs/{org}/team/accept-invite",
        json={**lookup, "name": "Vi", "password": STRONG_PASSWORD},
    )
    assert accepted.status_code == 200, accepted.text
    session = await _login(client, "viewer@example.com")
    headers = {"Authorization": f"Bearer {session['access_token']}"}

    for path in ("costs", "accounts", "alerts/", "recommendations/", "caps/", "reports/archive"):
        seen = await client.get(f"/v1/orgs/{org}/{path}", headers=headers)
        assert seen.status_code == 200, path

    alert = await clean_db.fetchval(
        """
        INSERT INTO alerts (org_id, type, severity, message)
        VALUES ($1, 'sync_failure', 'warning', 'x') RETURNING id
        """,
        org,
    )
    account = seeded_costs["account_id"]
    denied = [
        ("post", f"alerts/{alert}/acknowledge", None),
        ("post", f"alerts/{alert}/snooze", {"snooze_until": "2030-01-01T00:00:00Z"}),
        ("post", f"accounts/{account}/sync", None),
        ("delete", f"accounts/{account}", None),
        ("get", "accounts/setup/aws", None),
        ("post", "team/invite", {"email": "x@example.com", "role": "viewer"}),
        ("get", "team/invites", None),
        ("put", "reports/", {"send_day": 2}),
        ("post", "reports/send-now", None),
        ("put", "notifications/", {"alert_emails": []}),
        ("post", "recommendations/refresh", None),
    ]
    for method, path, body in denied:
        res = await client.request(
            method.upper(), f"/v1/orgs/{org}/{path}", headers=headers, json=body
        )
        assert res.status_code == 403, f"{method} {path} -> {res.status_code}"


async def test_expired_invite_can_be_sent_again(
    client: AsyncClient, auth_headers: dict, owner: dict, clean_db: Any
) -> None:
    base = f"/v1/orgs/{owner['org_id']}/team"
    first = await _invite(client, owner, auth_headers, "late@example.com")
    await clean_db.execute("UPDATE invites SET expires_at = NOW() - INTERVAL '1 day'")
    second = await _invite(client, owner, auth_headers, "late@example.com")
    assert second["invite_id"] == first["invite_id"]
    renewed = (
        await client.post(f"{base}/invites/{first['invite_id']}/resend", headers=auth_headers)
    ).json()
    old = {"token": _token(second), "org_id": str(owner["org_id"])}
    assert (await client.post(f"{base}/invite-details", json=old)).status_code == 400
    old["token"] = _token(renewed)
    assert (await client.post(f"{base}/invite-details", json=old)).status_code == 200
    gone = await client.delete(f"{base}/invites/{first['invite_id']}", headers=auth_headers)
    assert gone.status_code == 200
    assert (await client.get(f"{base}/invites", headers=auth_headers)).json() == []


async def test_link_stays_private_when_the_email_was_sent(
    client: AsyncClient, auth_headers: dict, owner: dict
) -> None:
    with patch("src.routers.team.email_service._send", return_value=True):
        invite = await _invite(client, owner, auth_headers, "mail@example.com")
    assert invite["email_sent"] is True
    assert invite["invite_url"] is None


async def test_existing_user_lands_in_invited_org_and_can_switch_back(
    client: AsyncClient,
    auth_headers: dict,
    owner: dict,
    other_org_owner: dict,
    other_auth_headers: dict,
) -> None:
    invite = await _invite(client, owner, auth_headers, other_org_owner["email"])
    accepted = await client.post(
        f"/v1/orgs/{owner['org_id']}/team/accept-invite",
        json={"token": _token(invite), "org_id": str(owner["org_id"])},
    )
    assert accepted.status_code == 200, accepted.text
    session = await _login(client, other_org_owner["email"])
    assert session["user"]["org_id"] == str(owner["org_id"])
    headers = {"Authorization": f"Bearer {session['access_token']}"}
    orgs = (await client.get("/v1/auth/orgs", headers=headers)).json()
    assert [(o["name"], o["role"]) for o in orgs] == [
        ("Acme Corp", "viewer"),
        ("Other Corp", "owner"),
    ]
    switched = await client.post(
        "/v1/auth/switch-org", headers=headers, json={"org_id": str(other_org_owner["org_id"])}
    )
    refreshed = await client.post(
        "/v1/auth/refresh", json={"refresh_token": switched.json()["refresh_token"]}
    )
    me = await client.get(
        "/v1/auth/me", headers={"Authorization": f"Bearer {refreshed.json()['access_token']}"}
    )
    assert me.json()["org_name"] == "Other Corp"
    outsider = await client.post(
        "/v1/auth/switch-org",
        headers=auth_headers,
        json={"org_id": str(other_org_owner["org_id"])},
    )
    assert outsider.status_code == 403
