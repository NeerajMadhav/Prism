"""The one place that knows every provider.

To add a provider:
1. write a connector (subclass `Connector` in `base.py`) and its credential model in
   `src/schemas/credentials.py`;
2. add it to `Provider` in `src/types/models.py` and to `REGISTRY` below;
3. add how late its costs arrive in `src/services/freshness.py`;
4. add its setup steps in `permissions.py`, and its form fields, label and color in the
   frontend (`src/lib/utils/providers.ts`, `src/lib/utils/credentials.ts`, `globals.css`).
Nothing changes in the database.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from src.schemas import credentials as shapes
from src.services.connectors.anthropic import AnthropicConnector
from src.services.connectors.aws import AWSConnector
from src.services.connectors.azure import AzureConnector
from src.services.connectors.databricks import DatabricksConnector
from src.services.connectors.gcp import GCPConnector
from src.services.connectors.openai import OpenAIConnector
from src.services.connectors.oracle import OracleConnector
from src.services.connectors.snowflake import SnowflakeConnector, normalize_account_identifier


@dataclass(frozen=True)
class ProviderSpec:
    label: str
    credentials: type[shapes.Credentials]
    connect: Callable[..., Any]
    # Identifies what the credentials pay for. Two accounts with the same identity would count
    # the same spend twice, so it is unique per workspace.
    identity: Callable[[dict[str, Any]], str]


REGISTRY: dict[str, ProviderSpec] = {
    "aws": ProviderSpec(
        "AWS", shapes.AWSCredentials, AWSConnector, lambda c: c["role_arn"].split(":")[4]
    ),
    "azure": ProviderSpec(
        "Azure", shapes.AzureCredentials, AzureConnector, lambda c: c["subscription_id"].lower()
    ),
    "gcp": ProviderSpec(
        "Google Cloud",
        shapes.GCPCredentials,
        GCPConnector,
        # One project often holds the exports of several billing accounts, one per dataset.
        lambda c: f"{c['project_id']}/{c['dataset_id']}",
    ),
    "oracle": ProviderSpec(
        "Oracle Cloud", shapes.OracleCredentials, OracleConnector, lambda c: c["tenancy_ocid"]
    ),
    "snowflake": ProviderSpec(
        "Snowflake",
        shapes.SnowflakeCredentials,
        SnowflakeConnector,
        lambda c: normalize_account_identifier(c["account_identifier"]),
    ),
    "databricks": ProviderSpec(
        "Databricks",
        shapes.DatabricksCredentials,
        DatabricksConnector,
        lambda c: c["account_id"].lower(),
    ),
    "openai": ProviderSpec(
        "OpenAI", shapes.OpenAICredentials, OpenAIConnector, lambda c: c["organization_id"]
    ),
    "anthropic": ProviderSpec(
        "Anthropic",
        shapes.AnthropicCredentials,
        AnthropicConnector,
        lambda c: c["organization_id"].lower(),
    ),
}


def provider_label(provider: str) -> str:
    spec = REGISTRY.get(provider)
    return spec.label if spec else provider


def get_connector(
    provider: str, credentials_json: str, cloud_account_id: str, default_currency: str = "USD"
) -> Any:
    """Instantiate the connector for a provider."""
    credentials: dict[str, Any] = json.loads(credentials_json)
    spec = REGISTRY.get(provider)
    if spec is None:
        raise ValueError(f"Unsupported provider: {provider}")
    if provider == "azure":
        # Azure omits the currency on empty results, so it needs the workspace's.
        return spec.connect(credentials, cloud_account_id, default_currency=default_currency)
    return spec.connect(credentials, cloud_account_id)
