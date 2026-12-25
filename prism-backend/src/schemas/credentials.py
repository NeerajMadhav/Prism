"""Credential shapes per provider.

These values end up in URLs, hostnames and SQL identifiers, so each is a strict allowlist.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.services.connectors.keys import load_private_key

_ID = r"^[A-Za-z0-9][A-Za-z0-9-]{0,99}$"
_UUID = r"^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$"


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AWSCredentials(Credentials):
    role_arn: str = Field(pattern=r"^arn:aws:iam::\d{12}:role/[\w+=,.@/-]+$")
    external_id: str = Field(min_length=2, max_length=1224)
    region: str = Field(default="us-east-1", pattern=r"^[a-z]{2}(-[a-z]+)+-\d$")
    include_member_accounts: bool = True


class AzureCredentials(Credentials):
    tenant_id: str = Field(pattern=_ID)
    client_id: str = Field(pattern=_ID)
    client_secret: str = Field(min_length=1, max_length=500)
    subscription_id: str = Field(pattern=_ID)


class GCPCredentials(Credentials):
    project_id: str = Field(pattern=r"^[a-z][a-z0-9.:-]{1,99}$")
    dataset_id: str = Field(pattern=r"^\w+$", max_length=1024)
    table_prefix: str = Field(pattern=r"^[\w-]+$", max_length=1024)
    service_account_json: dict[str, Any]


class SnowflakeCredentials(Credentials):
    account_identifier: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{1,250}$")
    username: str = Field(min_length=1, max_length=255)
    private_key: str = Field(min_length=1, max_length=20_000)
    private_key_passphrase: str | None = None
    role: str = Field(default="PRISM_ROLE", min_length=1, max_length=255)
    warehouse: str = Field(default="PRISM_WH", min_length=1, max_length=255)
    credit_price_usd: float | None = Field(default=None, gt=0, le=1000)

    @model_validator(mode="after")
    def key_is_usable(self) -> "SnowflakeCredentials":
        load_private_key(self.private_key, self.private_key_passphrase)
        return self


class OracleCredentials(Credentials):
    tenancy_ocid: str = Field(pattern=r"^ocid1\.tenancy\.oc1\.\.[a-z0-9]{10,100}$")
    user_ocid: str = Field(pattern=r"^ocid1\.user\.oc1\.\.[a-z0-9]{10,100}$")
    home_region: str = Field(pattern=r"^[a-z]{2}(-[a-z]+)+-\d$", max_length=40)
    private_key: str = Field(min_length=1, max_length=20_000)

    @model_validator(mode="after")
    def key_is_usable(self) -> "OracleCredentials":
        load_private_key(self.private_key)
        return self


class DatabricksCredentials(Credentials):
    account_id: str = Field(pattern=_UUID)
    # Only Databricks' own domains: the host receives the client secret.
    workspace_host: str = Field(
        pattern=r"^[a-z0-9][a-z0-9.-]{0,100}\.(cloud\.databricks\.com|gcp\.databricks\.com|azuredatabricks\.net)$"
    )
    warehouse_id: str = Field(pattern=r"^[A-Za-z0-9]{8,64}$")
    client_id: str = Field(pattern=_UUID)
    client_secret: str = Field(min_length=1, max_length=500)
    discount_percent: float | None = Field(default=None, ge=0, lt=100)

    @field_validator("workspace_host", mode="before")
    @classmethod
    def accept_pasted_url(cls, value: Any) -> Any:
        """People paste the address bar, not the bare host."""
        if not isinstance(value, str):
            return value
        return value.strip().lower().removeprefix("https://").split("/")[0]


class OpenAICredentials(Credentials):
    organization_id: str = Field(pattern=r"^org-[A-Za-z0-9_-]{6,80}$")
    admin_key: str = Field(pattern=r"^sk-[A-Za-z0-9_-]{16,300}$")


class AnthropicCredentials(Credentials):
    organization_id: str = Field(pattern=_UUID)
    admin_key: str = Field(pattern=r"^sk-ant-[A-Za-z0-9_-]{16,300}$")
