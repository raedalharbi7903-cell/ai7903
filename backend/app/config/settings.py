from functools import lru_cache
from typing import Literal

from pydantic import AnyHttpUrl, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.security.origin import validate_private_origin


class Settings(BaseSettings):
    """Settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )
    app_name: str = Field(validation_alias="APP_NAME")
    environment: Literal["development", "testing", "staging", "production"] = Field(
        validation_alias="APP_ENVIRONMENT"
    )
    log_level: Literal["INFO", "WARNING", "ERROR"] = Field(validation_alias="LOG_LEVEL")
    database_url: str = Field(validation_alias="DATABASE_URL")
    api_v1_prefix: str = Field(default="/api/v1", validation_alias="API_V1_PREFIX")
    history_enabled: bool = Field(default=False, validation_alias="HISTORY_ENABLED")
    watchlist_enabled: bool = Field(default=False, validation_alias="WATCHLIST_ENABLED")
    billing_enabled: bool = Field(default=False, validation_alias="BILLING_ENABLED")
    support_enabled: bool = Field(default=False, validation_alias="SUPPORT_ENABLED")
    board_enabled: bool = Field(default=False, validation_alias="BOARD_ENABLED")
    board_retention_seconds: int | None = Field(
        default=None, gt=0, validation_alias="BOARD_RETENTION_SECONDS"
    )
    board_policy_reference: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"\S",
        validation_alias="BOARD_POLICY_REFERENCE",
    )
    board_allowed_origin: AnyHttpUrl | None = Field(
        default=None, validation_alias="BOARD_ALLOWED_ORIGIN"
    )
    board_audit_retention_seconds: int | None = Field(
        default=None, gt=0, validation_alias="BOARD_AUDIT_RETENTION_SECONDS"
    )
    board_audit_policy_reference: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"\S",
        validation_alias="BOARD_AUDIT_POLICY_REFERENCE",
    )
    evolution_enabled: bool = Field(default=False, validation_alias="EVOLUTION_ENABLED")
    evolution_retention_seconds: int | None = Field(
        default=None, gt=0, validation_alias="EVOLUTION_RETENTION_SECONDS"
    )
    evolution_policy_reference: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"\S",
        validation_alias="EVOLUTION_POLICY_REFERENCE",
    )
    evolution_allowed_origin: AnyHttpUrl | None = Field(
        default=None, validation_alias="EVOLUTION_ALLOWED_ORIGIN"
    )
    evolution_audit_retention_seconds: int | None = Field(
        default=None, gt=0, validation_alias="EVOLUTION_AUDIT_RETENTION_SECONDS"
    )
    evolution_audit_policy_reference: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"\S",
        validation_alias="EVOLUTION_AUDIT_POLICY_REFERENCE",
    )
    governance_enabled: bool = Field(
        default=False, validation_alias="GOVERNANCE_ENABLED"
    )
    governance_actions_enabled: bool = Field(
        default=False, validation_alias="GOVERNANCE_ACTIONS_ENABLED"
    )
    financial_overview_enabled: bool = Field(
        default=False, validation_alias="FINANCIAL_OVERVIEW_ENABLED"
    )
    financial_overview_policy_reference: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"\S",
        validation_alias="FINANCIAL_OVERVIEW_POLICY_REFERENCE",
    )
    governance_retention_seconds: int | None = Field(
        default=None, gt=0, validation_alias="GOVERNANCE_RETENTION_SECONDS"
    )
    governance_policy_reference: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"\S",
        validation_alias="GOVERNANCE_POLICY_REFERENCE",
    )
    governance_allowed_origin: AnyHttpUrl | None = Field(
        default=None, validation_alias="GOVERNANCE_ALLOWED_ORIGIN"
    )
    governance_audit_retention_seconds: int | None = Field(
        default=None, gt=0, validation_alias="GOVERNANCE_AUDIT_RETENTION_SECONDS"
    )
    governance_audit_policy_reference: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"\S",
        validation_alias="GOVERNANCE_AUDIT_POLICY_REFERENCE",
    )
    support_retention_seconds: int | None = Field(
        default=None, gt=0, validation_alias="SUPPORT_RETENTION_SECONDS"
    )
    support_policy_reference: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"\S",
        validation_alias="SUPPORT_POLICY_REFERENCE",
    )
    support_allowed_origin: AnyHttpUrl | None = Field(
        default=None, validation_alias="SUPPORT_ALLOWED_ORIGIN"
    )
    support_audit_retention_seconds: int | None = Field(
        default=None, gt=0, validation_alias="SUPPORT_AUDIT_RETENTION_SECONDS"
    )
    support_audit_policy_reference: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"\S",
        validation_alias="SUPPORT_AUDIT_POLICY_REFERENCE",
    )
    billing_retention_seconds: int | None = Field(
        default=None, gt=0, validation_alias="BILLING_RETENTION_SECONDS"
    )
    billing_policy_reference: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"\S",
        validation_alias="BILLING_POLICY_REFERENCE",
    )
    billing_allowed_origin: AnyHttpUrl | None = Field(
        default=None, validation_alias="BILLING_ALLOWED_ORIGIN"
    )
    billing_audit_retention_seconds: int | None = Field(
        default=None, gt=0, validation_alias="BILLING_AUDIT_RETENTION_SECONDS"
    )
    billing_audit_policy_reference: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"\S",
        validation_alias="BILLING_AUDIT_POLICY_REFERENCE",
    )
    billing_provider_id: str | None = Field(
        default=None,
        pattern=r"^[a-z0-9_-]{1,64}$",
        validation_alias="BILLING_PROVIDER_ID",
    )
    billing_provider_approval_reference: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"\S",
        validation_alias="BILLING_PROVIDER_APPROVAL_REFERENCE",
    )
    watchlist_retention_seconds: int | None = Field(
        default=None, gt=0, validation_alias="WATCHLIST_RETENTION_SECONDS"
    )
    watchlist_policy_reference: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"\S",
        validation_alias="WATCHLIST_POLICY_REFERENCE",
    )
    watchlist_allowed_origin: AnyHttpUrl | None = Field(
        default=None, validation_alias="WATCHLIST_ALLOWED_ORIGIN"
    )
    watchlist_audit_retention_seconds: int | None = Field(
        default=None, gt=0, validation_alias="WATCHLIST_AUDIT_RETENTION_SECONDS"
    )
    watchlist_audit_policy_reference: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"\S",
        validation_alias="WATCHLIST_AUDIT_POLICY_REFERENCE",
    )
    history_mutations_enabled: bool = Field(
        default=False, validation_alias="HISTORY_MUTATIONS_ENABLED"
    )
    history_allowed_origin: AnyHttpUrl | None = Field(
        default=None, validation_alias="HISTORY_ALLOWED_ORIGIN"
    )
    history_audit_retention_seconds: int | None = Field(
        default=None, gt=0, validation_alias="HISTORY_AUDIT_RETENTION_SECONDS"
    )
    history_audit_policy_reference: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"\S",
        validation_alias="HISTORY_AUDIT_POLICY_REFERENCE",
    )
    history_retention_seconds: int | None = Field(
        default=None, gt=0, validation_alias="HISTORY_RETENTION_SECONDS"
    )
    history_policy_reference: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        pattern=r"\S",
        validation_alias="HISTORY_POLICY_REFERENCE",
    )
    founder_identity_issuer: str | None = Field(
        default=None, validation_alias="FOUNDER_IDENTITY_ISSUER"
    )
    founder_identity_subject: str | None = Field(
        default=None, validation_alias="FOUNDER_IDENTITY_SUBJECT"
    )
    market_data_provider: str | None = Field(
        default=None, validation_alias="MARKET_DATA_PROVIDER"
    )
    market_data_api_key: str | None = Field(
        default=None, validation_alias="MARKET_DATA_API_KEY"
    )
    market_data_base_url: str | None = Field(
        default=None, validation_alias="MARKET_DATA_BASE_URL"
    )

    @model_validator(mode="after")
    def safe_history_origin(self) -> "Settings":
        validate_private_origin(
            self.history_allowed_origin, self.environment, "History"
        )
        validate_private_origin(
            self.watchlist_allowed_origin, self.environment, "Watchlist"
        )
        validate_private_origin(
            self.billing_allowed_origin, self.environment, "Billing"
        )
        validate_private_origin(
            self.support_allowed_origin, self.environment, "Support"
        )
        validate_private_origin(
            self.governance_allowed_origin, self.environment, "Governance"
        )
        validate_private_origin(self.board_allowed_origin, self.environment, "Board")
        validate_private_origin(
            self.evolution_allowed_origin, self.environment, "Evolution"
        )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
