"""Connector parsing and protocol details, against fake provider responses."""

from __future__ import annotations

import json
from datetime import date
from functools import partial
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jose import jwt

from src.schemas.accounts import validate_provider_credentials
from src.services import fx_service
from src.services.connectors import azure as azure_module
from src.services.connectors.aws import _parse_rightsizing
from src.services.connectors.azure import AzureConnector, _parse_advisor
from src.services.connectors.snowflake import SnowflakeConnector

_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = _KEY.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
).decode()


def _fake_http(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    client = partial(httpx.AsyncClient, transport=httpx.MockTransport(handler))
    monkeypatch.setattr(httpx, "AsyncClient", client)


def _snowflake(**extra: Any) -> SnowflakeConnector:
    creds = {
        "account_identifier": "my_org-acct",
        "username": "prism_user",
        "private_key": PEM,
        "role": "PRISM_ROLE",
        "warehouse": "PRISM_WH",
        **extra,
    }
    return SnowflakeConnector(creds, "MY_ORG-ACCT")


async def test_snowflake_signs_polls_and_reads_every_partition(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("src.services.connectors.snowflake._POLL_INTERVAL_S", 0)
    seen: list[httpx.Request] = []
    row = ["2026-11-01", "WAREHOUSE_METERING", "AWS_US_EAST_1", "EUR", "12.5"]

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "POST":
            return httpx.Response(202, json={"statementHandle": "h1"})
        if "partition" in request.url.params:
            return httpx.Response(200, json={"data": [["2026-11-02", *row[1:]]]})
        meta = {"partitionInfo": [{"rowCount": 1}, {"rowCount": 1}]}
        return httpx.Response(
            200, json={"statementHandle": "h1", "data": [row], "resultSetMetaData": meta}
        )

    _fake_http(monkeypatch, handler)
    rows = await _snowflake().get_cost_and_usage(date(2026, 11, 1), date(2026, 11, 3))

    assert [r.time.day for r in rows] == [1, 2]
    assert (rows[0].service, rows[0].currency) == ("Snowflake Warehouse Metering", "EUR")
    assert seen[0].url.host == "my-org-acct.snowflakecomputing.com"
    public = _KEY.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    token = seen[0].headers["authorization"].removeprefix("Bearer ")
    claims = jwt.decode(token, public.decode(), algorithms=["RS256"])
    assert claims["sub"] == "MY_ORG-ACCT.PRISM_USER"
    assert claims["iss"].startswith("MY_ORG-ACCT.PRISM_USER.SHA256:")


async def test_snowflake_uses_credit_price_when_given(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "METERING_DAILY_HISTORY" in json.loads(request.content)["statement"]
        return httpx.Response(200, json={"data": [["2026-11-01", "PIPE", "R", "10"]]})

    _fake_http(monkeypatch, handler)
    rows = await _snowflake(credit_price_usd=3).get_cost_and_usage(
        date(2026, 11, 1), date(2026, 11, 2)
    )
    assert (rows[0].cost_usd, rows[0].usage_quantity) == (30, 10)


async def test_snowflake_health_check_shows_snowflake_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("asyncio.sleep", _no_sleep)
    _fake_http(monkeypatch, lambda _r: httpx.Response(422, json={"message": "Object not found"}))
    result = await _snowflake().health_check()
    assert not result.ok
    assert "Object not found" in (result.error or "")
    assert "price per credit" in (result.error or "")


async def _no_sleep(_seconds: float) -> None:
    return None


async def test_azure_pages_with_post_and_keeps_currency_and_refunds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    columns = [
        {"name": n} for n in ("Cost", "UsageDate", "ServiceName", "ResourceLocation", "Currency")
    ]
    pages = [
        {
            "rows": [[100, 20261101, "VM", "eastus", "INR"]],
            "columns": columns,
            "nextLink": "https://management.azure.com/next",
        },
        {"rows": [[-40, 20261102, "VM", "eastus", "INR"]], "columns": columns},
    ]
    methods: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        methods.append(request.method)
        return httpx.Response(200, json={"properties": pages[len(methods) - 1]})

    _fake_http(monkeypatch, handler)
    connector = AzureConnector.__new__(AzureConnector)
    connector.subscription_id = connector.account_id = "sub"
    connector.default_currency = "USD"

    async def _token() -> str:
        return "t"

    connector._token = _token  # type: ignore[method-assign]
    rows = await connector.get_cost_and_usage(date(2026, 11, 1), date(2026, 11, 3))
    assert methods == ["POST", "POST"]
    assert [r.cost_usd for r in rows] == [100, -40]
    assert {r.currency for r in rows} == {"INR"}
    assert azure_module._ARM == "https://management.azure.com"


def test_advisor_annual_savings_become_monthly() -> None:
    rec = _parse_advisor(
        {
            "name": "r1",
            "properties": {
                "impact": "High",
                "impactedValue": "vm-1",
                "shortDescription": {"problem": "Buy reserved instances", "solution": "Buy"},
                "extendedProperties": {"annualSavingsAmount": "1200", "savingsCurrency": "EUR"},
            },
        }
    )
    assert (rec["savings"], rec["currency"], rec["type"]) == (100, "EUR", "commitment")


def test_rightsizing_picks_the_biggest_saving() -> None:
    def target(kind: str, saving: str) -> dict[str, Any]:
        return {
            "EstimatedMonthlySavings": saving,
            "ResourceDetails": {"EC2ResourceDetails": {"InstanceType": kind}},
        }

    rec = _parse_rightsizing(
        {
            "RightsizingType": "Modify",
            "CurrentInstance": {"ResourceId": "i-1", "InstanceName": "api"},
            "ModifyRecommendationDetail": {
                "TargetInstances": [target("m5.large", "10"), target("t3.large", "25.5")]
            },
        }
    )
    assert rec is not None
    assert rec["savings"] == 25.5
    assert "t3.large" in rec["title"]


@pytest.mark.parametrize(
    ("provider", "field", "bad"),
    [
        ("gcp", "dataset_id", "x`; DROP TABLE y"),
        ("azure", "subscription_id", "sub/../../other"),
        ("snowflake", "account_identifier", "evil.example.com/path"),
        ("snowflake", "private_key", "super-secret-not-a-key"),
    ],
)
def test_unsafe_credentials_rejected_without_echoing_them(
    provider: str, field: str, bad: str
) -> None:
    good: dict[str, dict[str, Any]] = {
        "gcp": {
            "project_id": "my-proj",
            "dataset_id": "billing",
            "table_prefix": "gcp_billing_export_v1_",
            "service_account_json": {},
        },
        "azure": {
            "tenant_id": "t",
            "client_id": "c",
            "client_secret": "s",
            "subscription_id": "s",
        },
        "snowflake": {"account_identifier": "o-a", "username": "u", "private_key": PEM},
    }
    validate_provider_credentials(provider, good[provider])
    with pytest.raises(ValueError) as err:
        validate_provider_credentials(provider, {**good[provider], field: bad})
    assert bad not in str(err.value)


async def test_fx_failure_raises_instead_of_assuming_parity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fx_service._local_rates.clear()

    async def _no_cache(_key: str) -> None:
        return None

    monkeypatch.setattr(fx_service, "redis_get", _no_cache)
    _fake_http(monkeypatch, lambda _r: httpx.Response(500))
    with pytest.raises(RuntimeError, match="INR"):
        await fx_service.get_usd_rate("INR")
