from enum import StrEnum
from functools import lru_cache
from typing import Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

MIN_PRODUCTION_PASSWORD_LENGTH = 16


class Environment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    PRODUCTION = "production"


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class LLMProvider(StrEnum):
    GEMINI = "gemini"
    # A free model on the owner's own server, so mail never leaves it
    LOCAL = "local"
    # Canned answers, so the engine can be tried without a key
    SAMPLE = "sample"


class Settings(BaseSettings):
    """Settings from environment variables, or from .env in the project root or backend/."""

    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        extra="ignore",
        # A validation error would otherwise print the values it was given, secrets included
        hide_input_in_errors=True,
    )

    app_env: Environment = Environment.LOCAL
    debug: bool = False
    log_level: LogLevel = LogLevel.INFO

    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_user: str = "jarvis"
    postgres_password: SecretStr = Field(min_length=1)
    postgres_db: str = "jarvis"

    llm_provider: LLMProvider = LLMProvider.GEMINI
    llm_model: str = "gemini-3.8-flash"
    llm_timeout_seconds: float = Field(default=60, gt=0)
    llm_max_output_tokens: int = Field(default=4096, gt=0)
    # Input and output together, over any 24 hours
    llm_daily_token_limit: int = Field(default=500_000, gt=0)
    # Text beyond this is cut. A model on a small server needs minutes for long mail.
    llm_max_content_chars: int = Field(default=20_000, ge=500)
    # The llama.cpp server. It must be the owner's own, because it gets real mail.
    local_llm_url: str = "http://127.0.0.1:8080"
    gemini_api_key: SecretStr | None = None
    # Set to true only when the key belongs to a project with billing. On the unpaid
    # tier Google may use prompts for training and human review.
    gemini_paid_tier: bool = False

    # Where the browser opens the application. Requests that change data must come from here.
    app_origin: str = "http://localhost:8000"

    # The first mailbox. The owner adds others on the Integrations screen. Signing in with an
    # account that is in neither place is refused.
    gmail_address: str = ""
    google_client_id: str = ""
    google_client_secret: SecretStr | None = None
    google_redirect_uri: str = "http://localhost:8000/api/v1/gmail/callback"
    # "1:<key>" or "1:<old key>,2:<new key>". The highest number encrypts, all can decrypt.
    token_encryption_keys: SecretStr | None = None
    gmail_first_sync_days: int = Field(default=7, ge=1, le=30)
    gmail_sync_minutes: int = Field(default=10, ge=1)

    worker_concurrency: int = Field(default=2, ge=1, le=20)
    job_lease_seconds: float = Field(default=60, gt=0)

    # On a server, see operations.py. Both addresses contain a key, so they are secrets.
    backup_upload_url: SecretStr | None = None
    monitor_ping_url: SecretStr | None = None

    @property
    def is_production(self) -> bool:
        return self.app_env is Environment.PRODUCTION

    @property
    def outlook_redirect_uri(self) -> str:
        return f"{self.app_origin}/api/v1/outlook/callback"

    @property
    def may_send_real_messages_to_llm(self) -> bool:
        """Only Gemini sends text to someone else."""
        return self.llm_provider is not LLMProvider.GEMINI or self.gemini_paid_tier

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    @field_validator("gmail_address")
    @classmethod
    def lower_case(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator(
        "gemini_api_key",
        "google_client_secret",
        "token_encryption_keys",
        "backup_upload_url",
        "monitor_ping_url",
    )
    @classmethod
    def blank_means_none(cls, value: SecretStr | None) -> SecretStr | None:
        return value if value and value.get_secret_value().strip() else None

    @model_validator(mode="after")
    def check_production_is_safe(self) -> Self:
        if not self.is_production:
            return self
        if self.llm_provider is LLMProvider.SAMPLE:
            raise ValueError("LLM_PROVIDER=sample is for local use only")
        if self.debug:
            raise ValueError("DEBUG must be false in production")
        if len(self.postgres_password.get_secret_value()) < MIN_PRODUCTION_PASSWORD_LENGTH:
            raise ValueError(
                "POSTGRES_PASSWORD must have at least "
                f"{MIN_PRODUCTION_PASSWORD_LENGTH} characters in production"
            )
        if not self.app_origin.startswith("https://"):
            raise ValueError("APP_ORIGIN must start with https:// in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
