"""Oracle, Databricks, OpenAI and Anthropic connectors against simulated API replies.

The reply shapes are copied from each provider's API reference.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from datetime import UTC, date, datetime
from functools import partial
from typing import Any, get_args

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from src.schemas.accounts import validate_provider_credentials
from src.services.connectors.registry import REGISTRY, get_connector
from src.types.models import Provider

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = KEY.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
).decode()
UUID_A = "11111111-2222-3333-4444-555555555555"
CREDENTIALS: dict[str, dict[str, Any]] = {
    "oracle": {
        "tenancy_ocid": "ocid1.tenancy.oc1..aaaaaaaatenancy",
        "user_ocid": "ocid1.user.oc1..aaaaaaaauser",
        "home_region": "us-ashburn-1",
        "private_key": PEM,
    },
    "databricks": {
        "account_id": UUID_A,
        "workspace_host": "https://dbc-a1b2.cloud.databricks.com/?o=1",
        "warehouse_id": "abcdef0123456789",
        "client_id": UUID_A,
        "client_secret": "s",
        "discount_percent": 10,
    },
    "openai": {"organization_id": "org-abcdef123", "admin_key": "sk-admin-0123456789abcdef"},
    "anthropic": {"organization_id": UUID_A, "admin_key": "sk-ant-admin01-0123456789abcdef"},
}


def _connector(provider: str) -> Any:
    creds = validate_provider_credentials(provider, CREDENTIALS[provider])
    return get_connector(provider, json.dumps(creds), REGISTRY[provider].identity(creds))


@pytest.fixture
def serve(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Answer every HTTP call with `handler`; returns the list of requests made."""

    async def no_sleep(_s: float) -> None:
        return None

    monkeypatch.setattr("asyncio.sleep", no_sleep)

    def install(handler: Any) -> list[httpx.Request]:
        seen: list[httpx.Request] = []

        def record(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return handler(request, len(seen))

        client = partial(httpx.AsyncClient, transport=httpx.MockTransport(record))
        monkeypatch.setattr(httpx, "AsyncClient", client)
        return seen

    return install


def test_every_provider_is_registered() -> None:
    assert set(REGISTRY) == set(get_args(Provider))


async def test_oracle_signs_pages_and_skips_forecasts(serve: Any) -> None:
    def item(amount: float, **extra: Any) -> dict[str, Any]:
        return {
            "timeUsageStarted": "2026-11-01T00:00:00.000Z", "service": "COMPUTE",
            "region": "us-ashburn-1", "currency": "EUR", "computedAmount": amount, **extra,
        }

    def handler(_r: httpx.Request, call: int) -> httpx.Response:
        if call == 1:
            return httpx.Response(200, json={"items": [item(5)]}, headers={"opc-next-page": "p 2"})
        return httpx.Response(200, json={"items": [item(7), item(99, isForecast=True)]})

    seen = serve(handler)
    rows = await _connector("oracle").get_cost_and_usage(date(2026, 11, 1), date(2026, 11, 3))
    assert [r.cost_usd for r in rows] == [5, 7]
    assert (rows[0].service, rows[0].currency) == ("Oracle Compute", "EUR")

    # Verify the signature of the second (paged) request the way Oracle does.
    req = seen[1]
    assert req.url.host == "usageapi.us-ashburn-1.oci.oraclecloud.com"
    auth = dict(re.findall(r'(\w+)="([^"]*)"', req.headers["authorization"]))
    target = f"post {req.url.raw_path.decode()}"
    text = "\n".join(
        f"{h}: {target if h == '(request-target)' else req.headers[h]}"
        for h in auth["headers"].split(" ")
    )
    KEY.public_key().verify(
        base64.b64decode(auth["signature"]), text.encode(), padding.PKCS1v15(), hashes.SHA256()
    )
    digest = base64.b64encode(hashlib.sha256(req.content).digest()).decode()
    assert req.headers["x-content-sha256"] == digest
    assert auth["keyId"].startswith("ocid1.tenancy.oc1..aaaaaaaatenancy/ocid1.user.oc1..")
    assert re.fullmatch(r"([0-9a-f]{2}:){15}[0-9a-f]{2}", auth["keyId"].split("/")[2])


async def test_databricks_waits_for_the_warehouse_and_applies_discount(serve: Any) -> None:
    row = ["2026-11-01", "ALL_PURPOSE", "AWS", "USD", "DBU", "100.0", "50.0"]

    def handler(request: httpx.Request, _call: int) -> httpx.Response:
        path = request.url.path
        if path == "/oidc/v1/token":
            return httpx.Response(200, json={"access_token": "tok"})
        assert request.headers["authorization"] == "Bearer tok"
        if request.method == "POST":
            return httpx.Response(200, json={"statement_id": "s1", "status": {"state": "PENDING"}})
        if path.endswith("/chunks/1"):
            return httpx.Response(200, json={"data_array": [["2026-11-02", *row[1:]]]})
        return httpx.Response(200, json={
            "statement_id": "s1", "status": {"state": "SUCCEEDED"},
            "result": {"data_array": [row], "next_chunk_index": 1},
        })

    seen = serve(handler)
    rows = await _connector("databricks").get_cost_and_usage(date(2026, 11, 1), date(2026, 11, 3))
    assert seen[0].url.host == "dbc-a1b2.cloud.databricks.com"
    assert [r.time.day for r in rows] == [1, 2]
    assert rows[0].cost_usd == pytest.approx(45)  # 10% off the list price
    assert (rows[0].service, rows[0].usage_unit) == ("Databricks All Purpose", "DBU")
    names = {p["name"]: p["value"] for p in json.loads(seen[1].content)["parameters"]}
    assert names["account_id"] == UUID_A


async def test_databricks_reports_missing_grants(serve: Any) -> None:
    def handler(request: httpx.Request, _call: int) -> httpx.Response:
        if request.url.path == "/oidc/v1/token":
            return httpx.Response(200, json={"access_token": "tok"})
        error = {"message": "User does not have USE SCHEMA on system.billing"}
        return httpx.Response(200, json={
            "statement_id": "s", "status": {"state": "FAILED", "error": error}})

    serve(handler)
    result = await _connector("databricks").health_check()
    assert not result.ok
    assert "USE SCHEMA" in (result.error or "")


async def test_openai_groups_line_items_and_pages(serve: Any) -> None:
    start = int(datetime(2026, 11, 1, tzinfo=UTC).timestamp())

    def item(name: str | None, value: float) -> dict[str, Any]:
        return {"amount": {"value": value, "currency": "usd"}, "line_item": name,
                "quantity": 10, "quantity_unit": "tokens"}

    def handler(_r: httpx.Request, call: int) -> httpx.Response:
        results = [item("gpt-x, input_tokens", 1.5), item("gpt-x, output_tokens", 2.5)]
        if call == 2:
            results = [item(None, 1)]
        return httpx.Response(200, json={
            "data": [{"start_time": start, "results": results}],
            "has_more": call == 1, "next_page": "p2" if call == 1 else None,
        })

    seen = serve(handler)
    rows = await _connector("openai").get_cost_and_usage(date(2026, 11, 1), date(2026, 11, 2))
    assert [(r.service, r.cost_usd) for r in rows] == [
        ("OpenAI gpt-x", 1.5), ("OpenAI gpt-x", 2.5), ("OpenAI other", 1),
    ]
    assert seen[0].headers["openai-organization"] == "org-abcdef123"
    assert seen[1].url.params["page"] == "p2"


async def test_anthropic_converts_cents_and_restarts_on_expired_cursor(serve: Any) -> None:
    def page(amount: str, model: str | None, more: bool) -> httpx.Response:
        return httpx.Response(200, json={
            "data": [{"starting_at": "2026-11-01T00:00:00Z", "group": {"model": model},
                      "cost": {"amount": amount, "currency": "USD", "requests": 3}}],
            "has_more": more, "next_page": "n" if more else None,
        })

    def handler(_r: httpx.Request, call: int) -> httpx.Response:
        if call in (1, 3):
            return page("12345.5", "claude-opus-5-5", True)
        return httpx.Response(410, json={}) if call == 2 else page("100", None, False)

    seen = serve(handler)
    rows = await _connector("anthropic").get_cost_and_usage(date(2025, 12, 1), date(2026, 1, 20))
    # Nothing is counted twice after the restart, and dates before 2026 are not requested.
    assert [(r.service, r.cost_usd) for r in rows] == [("Claude opus-5-5", 123.455), ("Claude other", 1)]
    assert seen[0].url.params["starting_at"] == "2026-01-01T00:00:00Z"
    assert len(seen) == 4


async def test_anthropic_refuses_another_organizations_key(serve: Any) -> None:
    serve(lambda _r, _c: httpx.Response(
        200, json={"data": [], "has_more": False}, headers={"anthropic-organization-id": "other"}))
    result = await _connector("anthropic").health_check()
    assert not result.ok
    assert "different Anthropic organization" in (result.error or "")


async def test_rejected_key_shows_the_providers_reason(serve: Any) -> None:
    serve(lambda _r, _c: httpx.Response(401, json={"error": {"message": "Invalid admin key"}}))
    for provider in ("openai", "anthropic"):
        result = await _connector(provider).health_check()
        assert result.error == "HTTP 401: Invalid admin key"


@pytest.mark.parametrize(
    ("provider", "field", "bad"),
    [
        ("databricks", "workspace_host", "evil.example.com"),
        ("databricks", "workspace_host", "evil.example.com#.cloud.databricks.com"),
        ("oracle", "home_region", "x.evil.com/"),
        ("openai", "admin_key", "sk-bad\r\nHost: evil"),
        ("anthropic", "organization_id", "not-a-uuid"),
    ],
)
def test_values_that_reach_a_url_or_header_are_strict(provider: str, field: str, bad: str) -> None:
    with pytest.raises(ValueError) as err:
        validate_provider_credentials(provider, {**CREDENTIALS[provider], field: bad})
    assert bad not in str(err.value)


def test_aws_can_exclude_member_accounts() -> None:
    creds = {"role_arn": "arn:aws:iam::111122223333:role/P", "external_id": "ext"}
    connect = partial(get_connector, "aws", cloud_account_id="111122223333")
    assert "And" not in connect(json.dumps(creds))._cost_filter()
    alone = connect(json.dumps({**creds, "include_member_accounts": False}))._cost_filter()
    assert alone["And"][1]["Dimensions"]["Values"] == ["111122223333"]
