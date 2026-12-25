"""An account is saved only when its connection works, whoever calls the API."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

from httpx import AsyncClient

from src.types.models import HealthCheckResult, PermissionCheck

BODY = {
    "provider": "aws",
    "display_name": "Prod",
    "scope": "production",
    "credentials": {"role_arn": "arn:aws:iam::111122223333:role/Prism", "external_id": "ext"},
}
MISSING = HealthCheckResult(
    ok=False,
    error="ec2:DescribeVolumes: Not allowed.",
    checks=[
        PermissionCheck("ce:GetCostAndUsage", "Daily costs", True),
        PermissionCheck("ec2:DescribeVolumes", "Find unattached disks", False, "Not allowed."),
    ],
)


async def test_missing_permission_blocks_saving(
    client: AsyncClient,
    auth_headers: dict,
    owner: dict,
    clean_db: Any,
    working_connections: AsyncMock,
) -> None:
    base = f"/v1/orgs/{owner['org_id']}/accounts"
    working_connections.health_check.return_value = MISSING
    with patch("src.routers.accounts.schedule_sync_or_inline", return_value=("t", "inline")) as run:
        refused = await client.post(base, headers=auth_headers, json=BODY)
        assert refused.status_code == 400
        body = refused.json()
        assert body["code"] == "connection_failed"
        assert [c["name"] for c in body["checks"] if not c["ok"]] == ["ec2:DescribeVolumes"]
        assert await clean_db.fetchval("SELECT COUNT(*) FROM cloud_accounts") == 0
        assert not run.called

        working_connections.health_check.return_value = HealthCheckResult(ok=True)
        assert (await client.post(base, headers=auth_headers, json=BODY)).status_code == 201


async def test_credentials_are_only_replaced_when_they_work(
    client: AsyncClient,
    auth_headers: dict,
    owner: dict,
    clean_db: Any,
    working_connections: AsyncMock,
) -> None:
    base = f"/v1/orgs/{owner['org_id']}/accounts"
    with patch("src.routers.accounts.schedule_sync_or_inline", return_value=("t", "inline")):
        account = (await client.post(base, headers=auth_headers, json=BODY)).json()["id"]
    before = await clean_db.fetchval("SELECT credentials_enc FROM cloud_accounts")

    working_connections.health_check.return_value = MISSING
    refused = await client.put(
        f"{base}/{account}", headers=auth_headers, json={"credentials": BODY["credentials"]}
    )
    assert refused.status_code == 400
    assert await clean_db.fetchval("SELECT credentials_enc FROM cloud_accounts") == before
    # A new name alone does not call the provider.
    renamed = await client.put(
        f"{base}/{account}", headers=auth_headers, json={"display_name": "New name"}
    )
    assert renamed.json()["display_name"] == "New name"


async def test_provider_that_never_answers_gives_a_reason(
    client: AsyncClient, auth_headers: dict, owner: dict, working_connections: AsyncMock
) -> None:
    working_connections.health_check.side_effect = TimeoutError
    res = await client.post(
        f"/v1/orgs/{owner['org_id']}/accounts", headers=auth_headers, json=BODY
    )
    assert res.status_code == 400
    assert "did not answer in time" in res.json()["error"]
