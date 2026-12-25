"""Cloud account schemas."""

from datetime import date, datetime
from typing import Any

from pydantic import (
    BaseModel,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
)

from src.services.connectors.registry import REGISTRY
from src.types.models import Provider


def validate_provider_credentials(provider: str, value: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize credentials.

    Raises ValueError naming the bad fields but never their values: they may be secrets.
    """
    try:
        return REGISTRY[provider].credentials.model_validate(value).model_dump(exclude_none=True)
    except ValidationError as exc:
        problems = []
        for err in exc.errors():
            field = ".".join(str(part) for part in err["loc"]).replace("_", " ")
            field = field[:1].upper() + field[1:]
            reason = "is not in the expected format"
            if err["type"] == "missing":
                reason = "is required"
            elif err["type"] == "extra_forbidden":
                reason = "is not a known field"
            elif err["type"] == "value_error":
                reason = str(err["msg"]).removeprefix("Value error, ")
            problems.append(f"{field} {reason}".strip())
        raise ValueError("; ".join(problems)) from None


class ConnectionTestRequest(BaseModel):
    provider: Provider
    credentials: dict[str, Any]

    @field_validator("credentials")
    @classmethod
    def validate_credentials(cls, v: dict[str, Any], info: ValidationInfo) -> dict[str, Any]:
        provider = info.data.get("provider")
        return validate_provider_credentials(provider, v) if provider else v


class AccountCreateRequest(ConnectionTestRequest):
    display_name: str = Field(min_length=1, max_length=200)
    scope: str = Field(min_length=1, max_length=200)


class AccountUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    credentials: dict[str, Any] | None = None


class AccountResponse(BaseModel):
    id: str
    provider: str
    account_id: str
    display_name: str
    scope: str
    last_sync: datetime | None
    last_sync_status: str
    last_sync_error: str | None
    data_as_of: date | None
    is_active: bool
    created_at: str


class AccountCreatedResponse(BaseModel):
    id: str
    provider: str
    account_id: str
    display_name: str
    last_sync_status: str
    created_at: str


class PermissionCheckResponse(BaseModel):
    name: str
    purpose: str
    ok: bool
    error: str | None = None


class HealthCheckResponse(BaseModel):
    ok: bool
    error: str | None = None
    checks: list[PermissionCheckResponse] = []


class SyncTriggerResponse(BaseModel):
    message: str
    task_id: str


class SyncLogResponse(BaseModel):
    id: str
    status: str
    started_at: str
    finished_at: str | None
    records_synced: int | None
    error: str | None
