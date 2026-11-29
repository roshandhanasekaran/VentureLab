"""Runtime settings. Defaults keep paid calls off and the server on loopback."""

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class Settings(BaseSettings):
    """Environment-backed configuration.

    Secret fields use the provider's own variable name and are never given a
    default other than empty. Empty means the integration is off.
    """

    model_config = SettingsConfigDict(
        env_prefix="VENTURELAB_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    execution_mode: str = "assisted"
    receipt_ledger: str = ""
    assessor_id: str = ""
    fixture_mode: bool = False
    paid_api_enabled: bool = False
    api_run_budget_usd: Decimal = Decimal("0")
    api_month_budget_usd: Decimal = Decimal("0")
    max_concurrent_tasks: int = 3
    max_concurrent_provider_requests: int = 2
    max_review_rounds: int = 2
    max_source_pages_per_task: int = 15
    max_model_calls_per_task: int = 8
    request_timeout_seconds: int = 60
    app_db: str = "./data/venturelab-app.sqlite"
    data_root: str = "./data"
    bind_host: str = "127.0.0.1"
    bind_port: int = 8000
    cors_origins: str = (
        "http://127.0.0.1:5173,http://localhost:5173,http://127.0.0.1:8000,http://localhost:8000"
    )
    embedded_worker: bool = True
    research_live: bool = False
    allow_non_loopback: bool = False
    session_secret_file: str = "./data/session.secret"

    xai_base_url: str = Field(default="https://api.x.ai/v1", validation_alias="XAI_BASE_URL")
    xai_model: str = Field(default="", validation_alias="XAI_MODEL")
    xai_api_key: str = Field(default="", validation_alias="XAI_API_KEY", repr=False)
    xai_limits_verified: bool = False
    xai_context_tokens: int = 0
    xai_output_tokens: int = 0
    xai_input_usd_per_million: Decimal = Decimal("0")
    xai_output_usd_per_million: Decimal = Decimal("0")
    grok_routine_webhook_url: str = Field(default="", validation_alias="GROK_ROUTINE_WEBHOOK_URL", repr=False)
    grok_routine_webhook_secret: str = Field(
        default="", validation_alias="GROK_ROUTINE_WEBHOOK_SECRET", repr=False
    )
    grok_routine_verified_url_sha256: str = ""
    grok_routine_manual_return_verified: bool = False
    github_token: str = Field(default="", validation_alias="GITHUB_TOKEN")
    openalex_api_key: str = Field(default="", validation_alias="OPENALEX_API_KEY")
    crossref_mailto: str = Field(default="", validation_alias="CROSSREF_MAILTO")
    reddit_client_id: str = Field(default="", validation_alias="REDDIT_CLIENT_ID")
    reddit_client_secret: str = Field(default="", validation_alias="REDDIT_CLIENT_SECRET")
    reddit_user_agent: str = Field(default="", validation_alias="REDDIT_USER_AGENT")
    linkedin_access_token: str = Field(default="", validation_alias="LINKEDIN_ACCESS_TOKEN")
    youtube_api_key: str = Field(default="", validation_alias="YOUTUBE_API_KEY")

    @field_validator(
        "api_run_budget_usd",
        "api_month_budget_usd",
        mode="before",
    )
    @classmethod
    def _decimal(cls, value: object) -> Decimal:
        if isinstance(value, Decimal):
            return value
        return Decimal(str(value))

    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    def assert_safe_bind(self) -> None:
        if self.bind_host not in LOOPBACK_HOSTS:
            raise ValueError(
                f"Refusing bind host {self.bind_host}. The single-user service requires a loopback bind."
            )

    def secret_values(self) -> list[str]:
        """Configured secret strings, used only by the leak scanner and redaction."""
        values = [
            self.xai_api_key,
            self.grok_routine_webhook_url,
            self.grok_routine_webhook_secret,
            self.github_token,
            self.openalex_api_key,
            self.crossref_mailto,
            self.reddit_client_secret,
            self.linkedin_access_token,
            self.youtube_api_key,
        ]
        return [item for item in values if item]


@lru_cache
def get_settings() -> Settings:
    return Settings()
