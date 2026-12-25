"""Load and validate all environment variables. Fail fast if required ones are missing."""

import hashlib
from functools import lru_cache
from typing import Any, Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_EXAMPLE_ENCRYPTION_KEY = "0123456789abcdef" * 4  # the value in .env.example


class Settings(BaseSettings):
    """Typed application settings from environment."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = Field(default="development", alias="ENVIRONMENT")
    port: int = Field(default=8000, alias="PORT")

    database_url: str = Field(alias="DATABASE_URL")
    database_pool_min: int = Field(default=5, alias="DATABASE_POOL_MIN")
    database_pool_max: int = Field(default=20, alias="DATABASE_POOL_MAX")

    # Redis/Celery are optional for core API — degrade when unset or unreachable.
    redis_url: str = Field(default="", alias="REDIS_URL")
    celery_broker_url: str = Field(default="", alias="CELERY_BROKER_URL")
    celery_result_backend: str = Field(default="", alias="CELERY_RESULT_BACKEND")

    jwt_access_secret: str = Field(min_length=32, alias="JWT_ACCESS_SECRET")
    jwt_refresh_secret: str = Field(min_length=32, alias="JWT_REFRESH_SECRET")
    # Short-lived access tokens limit blast radius of stolen JWTs / stale roles.
    jwt_access_expiry_minutes: int = Field(default=15, alias="JWT_ACCESS_EXPIRY_MINUTES")
    jwt_refresh_expiry_days: int = Field(default=30, alias="JWT_REFRESH_EXPIRY_DAYS")
    # Dedicated secret for /internal/* — never reuse JWT access secret.
    prism_internal_secret: str = Field(default="", alias="PRISM_INTERNAL_SECRET")

    google_client_id: str = Field(default="", alias="GOOGLE_CLIENT_ID")
    google_client_secret: str = Field(default="", alias="GOOGLE_CLIENT_SECRET")
    google_redirect_uri: str = Field(default="", alias="GOOGLE_REDIRECT_URI")

    microsoft_client_id: str = Field(default="", alias="MICROSOFT_CLIENT_ID")
    microsoft_client_secret: str = Field(default="", alias="MICROSOFT_CLIENT_SECRET")
    microsoft_tenant_id: str = Field(default="common", alias="MICROSOFT_TENANT_ID")
    microsoft_redirect_uri: str = Field(default="", alias="MICROSOFT_REDIRECT_URI")

    # Any OpenID Connect provider: Okta, Auth0, Ping, Keycloak, OneLogin and others.
    oidc_name: str = Field(default="SSO", max_length=40, alias="OIDC_NAME")
    oidc_issuer: str = Field(default="", alias="OIDC_ISSUER")
    oidc_client_id: str = Field(default="", alias="OIDC_CLIENT_ID")
    oidc_client_secret: str = Field(default="", alias="OIDC_CLIENT_SECRET")
    oidc_redirect_uri: str = Field(default="", alias="OIDC_REDIRECT_URI")
    # Only for a company provider that never sends the email_verified claim.
    oidc_trust_email: bool = Field(default=False, alias="OIDC_TRUST_EMAIL")

    # Who may use single sign-on, and where people without an invite land.
    sso_allowed_domains: str = Field(default="", alias="SSO_ALLOWED_DOMAINS")
    sso_auto_join_org_id: UUID | None = Field(default=None, alias="SSO_AUTO_JOIN_ORG_ID")
    sso_auto_join_role: Literal["viewer", "editor"] = Field(
        default="viewer", alias="SSO_AUTO_JOIN_ROLE"
    )
    password_login_enabled: bool = Field(default=True, alias="PASSWORD_LOGIN_ENABLED")
    signup_enabled: bool = Field(default=True, alias="SIGNUP_ENABLED")

    ms_graph_tenant_id: str = Field(default="", alias="MS_GRAPH_TENANT_ID")
    ms_graph_client_id: str = Field(default="", alias="MS_GRAPH_CLIENT_ID")
    ms_graph_client_secret: str = Field(default="", alias="MS_GRAPH_CLIENT_SECRET")
    ms_graph_sender: str = Field(default="", alias="MS_GRAPH_SENDER")

    aws_ses_region: str = Field(default="us-east-1", alias="AWS_SES_REGION")
    aws_ses_from: str = Field(default="noreply@prism.io", alias="AWS_SES_FROM")
    aws_access_key_id: str = Field(default="", alias="AWS_ACCESS_KEY_ID")
    aws_secret_access_key: str = Field(default="", alias="AWS_SECRET_ACCESS_KEY")

    encryption_key: str = Field(min_length=64, alias="ENCRYPTION_KEY")
    prism_aws_account_id: str = Field(default="", alias="PRISM_AWS_ACCOUNT_ID")

    teams_signing_secret: str = Field(default="", alias="TEAMS_SIGNING_SECRET")
    slack_signing_secret: str = Field(default="", alias="SLACK_SIGNING_SECRET")

    frontend_url: str = Field(alias="FRONTEND_URL")
    # In-process scheduler: syncs, reports and alerts run without Celery beat.
    scheduler_enabled: bool = Field(default=True, alias="SCHEDULER_ENABLED")
    sync_interval_hours: int = Field(default=6, ge=1, le=24, alias="SYNC_INTERVAL_HOURS")
    # Apply the idempotent schema at startup. Unset = on outside production.
    db_auto_migrate: bool | None = Field(default=None, alias="DB_AUTO_MIGRATE")

    worker_concurrency: int = Field(default=8, alias="WORKER_CONCURRENCY")

    @field_validator("sso_auto_join_org_id", "db_auto_migrate", mode="before")
    @classmethod
    def blank_is_unset(cls, value: Any) -> Any:
        return value or None

    @model_validator(mode="after")
    def refuse_unsafe_setup(self) -> "Settings":
        """Stop at startup rather than run with settings that open the door."""
        if self.sso_auto_join_org_id and not self.allowed_domains:
            raise ValueError("SSO_AUTO_JOIN_ORG_ID needs SSO_ALLOWED_DOMAINS, or anyone could join")
        if not self.password_login_enabled and not (
            self.google_client_id or self.microsoft_client_id or self.oidc_issuer
        ):
            raise ValueError("PASSWORD_LOGIN_ENABLED=false needs a single sign-on provider")
        if not self.is_production:
            return self
        secrets = {
            "JWT_ACCESS_SECRET": self.jwt_access_secret,
            "JWT_REFRESH_SECRET": self.jwt_refresh_secret,
            "PRISM_INTERNAL_SECRET": self.prism_internal_secret,
            "ENCRYPTION_KEY": self.encryption_key,
        }
        unsafe = [
            name
            for name, value in secrets.items()
            if "change-me" in value or value == _EXAMPLE_ENCRYPTION_KEY
        ]
        if unsafe:
            raise ValueError(f"Replace the example value of: {', '.join(unsafe)}")
        if self.jwt_access_secret == self.jwt_refresh_secret:
            raise ValueError("JWT_ACCESS_SECRET and JWT_REFRESH_SECRET must differ")
        if not self.frontend_url.startswith("https://"):
            raise ValueError("FRONTEND_URL must use https:// in production")
        return self

    @property
    def allowed_domains(self) -> set[str]:
        parts = self.sso_allowed_domains.lower().replace("@", "").split(",")
        return {part.strip() for part in parts if part.strip()}

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def auto_migrate(self) -> bool:
        return self.db_auto_migrate if self.db_auto_migrate is not None else not self.is_production

    @property
    def internal_api_secret(self) -> str:
        """Secret for worker→API internal calls.

        Production requires dedicated PRISM_INTERNAL_SECRET (fail closed).
        Development may derive a local-only fallback from ENCRYPTION_KEY.
        """
        if self.prism_internal_secret:
            return self.prism_internal_secret
        if self.is_production:
            raise RuntimeError(
                "PRISM_INTERNAL_SECRET must be set in production "
                "(do not derive from ENCRYPTION_KEY)"
            )
        return hashlib.sha256(f"prism-internal:{self.encryption_key}".encode()).hexdigest()


@lru_cache
def get_settings() -> Settings:
    """Return cached settings singleton."""
    return Settings()  # type: ignore[call-arg]
