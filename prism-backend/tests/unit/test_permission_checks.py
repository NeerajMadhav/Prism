"""The connection test names every permission that is missing, and nothing else."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

import httpx
import pytest
from botocore.exceptions import ClientError, NoCredentialsError
from google.api_core.exceptions import Forbidden

from src.services.connectors import permissions
from src.services.connectors.aws import AWSConnector, _permission_probes
from src.services.connectors.azure import AzureConnector
from src.services.connectors.gcp import GCPConnector
from src.types.models import HealthCheckResult

ROLE = {"role_arn": "arn:aws:iam::111122223333:role/Prism", "external_id": "ext"}


def _aws_error(code: str, message: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": message}}, "Operation")


def _aws(monkeypatch: pytest.MonkeyPatch, ce: MagicMock, ec2: MagicMock) -> AWSConnector:
    connector = AWSConnector(ROLE, "111122223333")
    monkeypatch.setattr(
        connector, "_client", lambda service, *_a: {"ce": ce, "ec2": ec2}[service]
    )
    return connector


def _ec2(**overrides: Any) -> MagicMock:
    ec2 = MagicMock()
    for name in ("describe_instances", "describe_regions", "describe_volumes"):
        getattr(ec2, name).side_effect = overrides.get(
            name, _aws_error("DryRunOperation", "Request would have succeeded")
        )
    return ec2


def _missing(result: HealthCheckResult) -> list[str]:
    return [check.name for check in result.checks if not check.ok]


def test_every_action_in_the_aws_policy_is_tried() -> None:
    tried = [probe.permission for probe in _permission_probes(MagicMock(), MagicMock())]
    assert sorted(tried) == sorted(permissions._AWS_ACTIONS)


async def test_aws_passes_with_the_full_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    ce = MagicMock()
    # Neither "no data" nor a feature that is switched off is a missing permission.
    ce.get_reservation_utilization.side_effect = _aws_error("DataUnavailableException", "none")
    ce.get_rightsizing_recommendation.side_effect = _aws_error(
        "AccessDeniedException", "Rightsizing is an opt-in only feature"
    )
    result = await _aws(monkeypatch, ce, _ec2()).health_check()
    assert result.ok
    assert len(result.checks) == len(permissions._AWS_ACTIONS)


async def test_aws_names_each_missing_action(monkeypatch: pytest.MonkeyPatch) -> None:
    ce = MagicMock()
    ce.get_savings_plans_utilization_details.side_effect = _aws_error(
        "AccessDeniedException", "User: x is not authorized to perform: ce:GetSavings..."
    )
    ec2 = _ec2(describe_volumes=_aws_error("UnauthorizedOperation", "You are not authorized"))
    result = await _aws(monkeypatch, ce, ec2).health_check()
    assert not result.ok
    assert _missing(result) == ["ce:GetSavingsPlansUtilizationDetails", "ec2:DescribeVolumes"]
    assert "ec2:DescribeVolumes" in (result.error or "")


async def test_aws_without_cost_access_never_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    ce = MagicMock()
    ce.get_cost_and_usage.side_effect = _aws_error(
        "AccessDeniedException", "User not enabled for cost explorer access"
    )
    result = await _aws(monkeypatch, ce, _ec2()).health_check()
    assert _missing(result) == ["ce:GetCostAndUsage"]
    assert "not enabled for cost explorer" in (result.error or "")


@pytest.mark.parametrize(
    ("error", "text"),
    [
        (NoCredentialsError(), "server has no AWS identity"),
        (_aws_error("AccessDenied", "not authorized to perform: sts:AssumeRole"), "trust policy"),
    ],
)
async def test_aws_role_that_cannot_be_used(
    monkeypatch: pytest.MonkeyPatch, error: Exception, text: str
) -> None:
    connector = AWSConnector(ROLE, "111122223333")
    monkeypatch.setattr(connector, "_client", MagicMock(side_effect=error))
    result = await connector.health_check()
    assert (result.ok, result.checks) == (False, [])
    assert text in (result.error or "")


def _http_error(status: int) -> httpx.HTTPStatusError:
    response = httpx.Response(status, json={"error": {"message": "No access"}})
    return httpx.HTTPStatusError("x", request=httpx.Request("GET", "https://x"), response=response)


@pytest.mark.parametrize(("status", "missing"), [(403, True), (409, False)])
async def test_azure_separates_costs_from_advice(
    monkeypatch: pytest.MonkeyPatch, status: int, missing: bool
) -> None:
    creds = {"tenant_id": "t", "client_id": "c", "client_secret": "s", "subscription_id": "sub"}
    connector = AzureConnector(creds, "sub")

    async def costs(*_a: Any) -> list[Any]:
        return []

    async def advice() -> list[Any]:
        raise _http_error(status)

    monkeypatch.setattr(connector, "_query_window", costs)
    monkeypatch.setattr(connector, "get_recommendations", advice)
    result = await connector.health_check()
    assert _missing(result) == (["Microsoft.Advisor/recommendations/read"] if missing else [])


def _gcp(tables: list[str]) -> GCPConnector:
    connector = GCPConnector.__new__(GCPConnector)
    connector.project_id, connector.dataset_id = "p", "billing"
    connector.table_prefix, connector.account_id = "gcp_billing_export_v1_", "p.billing"
    connector._client = MagicMock()
    connector._client.list_tables.return_value = [MagicMock(table_id=name) for name in tables]
    return connector


async def test_gcp_tells_the_two_roles_apart() -> None:
    connector = _gcp(["gcp_billing_export_v1_01"])
    assert (await connector.health_check()).ok

    connector._client.query.side_effect = Forbidden("needs bigquery.jobs.create")
    assert _missing(await connector.health_check()) == ["BigQuery Job User"]

    connector._client.query.side_effect = None
    connector._client.list_tables.side_effect = Forbidden("needs bigquery.tables.list")
    assert _missing(await connector.health_check()) == ["BigQuery Data Viewer"]


async def test_gcp_says_when_the_export_is_not_there_yet() -> None:
    result = await _gcp(["other_table"]).health_check()
    assert "billing export is turned on" in (result.error or "")


async def test_same_answer_everywhere_is_one_sign_in_error() -> None:
    connector = _gcp([])
    connector._client.query.side_effect = connector._client.list_tables.side_effect = RuntimeError(
        "Invalid JWT signature"
    )
    result = await connector.health_check()
    assert (result.error, result.checks) == ("Invalid JWT signature", [])


@pytest.mark.parametrize("provider", ["aws", *permissions._STEPS])
def test_every_provider_has_console_links(provider: str) -> None:
    links = permissions.setup_blocks(provider, uuid4())["links"]
    assert links and all(link["url"].startswith("https://") for link in links)
    assert json.dumps(links)
