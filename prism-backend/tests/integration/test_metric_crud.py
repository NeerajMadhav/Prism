"""Business metrics: edit, delete, reuse of names, and isolation between workspaces."""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient


async def test_metric_life_cycle(client: AsyncClient, auth_headers: dict, owner: dict) -> None:
    base = f"/v1/orgs/{owner['org_id']}/metrics"
    new = {"name": "Orders", "unit": "order"}
    metric = (await client.post(f"{base}/", headers=auth_headers, json=new)).json()["id"]
    renamed = await client.put(
        f"{base}/{metric}", headers=auth_headers, json={"name": "Paid orders", "unit": "order"}
    )
    assert renamed.json()["name"] == "Paid orders"

    day = "2026-11-05"
    values = {"values": [{"date": day, "value": 10}]}
    assert (
        await client.post(f"{base}/{metric}/values", headers=auth_headers, json=values)
    ).status_code == 200
    # Entered numbers count at once, and can be taken back.
    url = f"{base}/unit-economics?month=2026-11"
    assert (await client.get(url, headers=auth_headers)).json()[0]["metric_total"] == 10
    await client.delete(f"{base}/{metric}/values/{day}", headers=auth_headers)
    assert (await client.get(url, headers=auth_headers)).json()[0]["metric_total"] == 0

    assert (await client.delete(f"{base}/{metric}", headers=auth_headers)).status_code == 200
    assert (await client.get(f"{base}/", headers=auth_headers)).json() == []
    again = {"name": "Paid orders", "unit": "order"}
    assert (await client.post(f"{base}/", headers=auth_headers, json=again)).status_code == 201
    assert (await client.post(f"{base}/", headers=auth_headers, json=again)).status_code == 409


async def test_metric_of_another_workspace_is_out_of_reach(
    client: AsyncClient,
    auth_headers: dict,
    owner: dict,
    other_auth_headers: dict,
    other_org_owner: dict,
    clean_db: Any,
) -> None:
    mine = f"/v1/orgs/{owner['org_id']}/metrics"
    theirs = f"/v1/orgs/{other_org_owner['org_id']}/metrics"
    metric = (
        await client.post(f"{mine}/", headers=auth_headers, json={"name": "A", "unit": "a"})
    ).json()["id"]
    body = {"values": [{"date": "2026-11-05", "value": 5}]}
    await client.post(f"{mine}/{metric}/values", headers=auth_headers, json=body)

    body["values"][0]["value"] = 999
    attacks = [
        await client.post(f"{theirs}/{metric}/values", headers=other_auth_headers, json=body),
        await client.delete(f"{theirs}/{metric}/values/2026-11-05", headers=other_auth_headers),
        await client.put(
            f"{theirs}/{metric}", headers=other_auth_headers, json={"name": "x", "unit": "x"}
        ),
        await client.delete(f"{theirs}/{metric}", headers=other_auth_headers),
    ]
    assert [res.status_code for res in attacks] == [404] * 4
    assert await clean_db.fetchval("SELECT value FROM business_metric_values") == 5


async def test_bad_metric_value_is_explained(
    client: AsyncClient, auth_headers: dict, owner: dict
) -> None:
    base = f"/v1/orgs/{owner['org_id']}/metrics"
    metric = (
        await client.post(f"{base}/", headers=auth_headers, json={"name": "A", "unit": "a"})
    ).json()["id"]
    for bad in ({"value": 1}, {"date": "soon", "value": 1}, {"date": "2026-11-05", "value": -1}):
        res = await client.post(
            f"{base}/{metric}/values", headers=auth_headers, json={"values": [bad]}
        )
        assert res.status_code == 400
