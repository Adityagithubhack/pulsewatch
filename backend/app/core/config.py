from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_database_url(value: str) -> tuple[str, bool]:
    """Accept provider URLs (Neon/Render) and return an asyncpg URL + SSL flag."""
    use_ssl = "sslmode=require" in value or "sslmode=verify" in value
    if value.startswith("postgres://"):
        value = "postgresql://" + value[len("postgres://") :]
    if value.startswith("postgresql://"):
        value = "postgresql+asyncpg://" + value[len("postgresql://") :]
    parts = urlsplit(value)
    if parts.hostname and parts.hostname.endswith(".neon.tech"):
        use_ssl = True
    query = [
        (key, val)
        for key, val in parse_qsl(parts.query)
        if key not in {"sslmode", "channel_binding"}
    ]
    return urlunsplit(parts._replace(query=urlencode(query))), use_ssl


class Settings(BaseSettings):
    app_name: str = "PulseWatch API"
    database_url: str = (
        "postgresql+asyncpg://pulsewatch:pulsewatch@postgres:5432/pulsewatch"
    )
    database_ssl: bool = False
    # Optional: without Redis the API still runs (embedded scheduler mode),
    # which is what makes free single-service hosting possible.
    redis_url: str | None = "redis://redis:6379/0"
    embedded_scheduler: bool = False
    frontend_origin: str = "http://localhost:3001"
    public_base_url: str = "http://localhost:3001"
    probe_region: str = "local"
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    alert_webhook_url: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    alert_email_from: str | None = None
    alert_email_to: str | None = None
    auth_enabled: bool = False
    admin_email: str | None = None
    admin_password: str | None = None
    session_ttl_hours: int = 24

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("redis_url", mode="before")
    @classmethod
    def empty_redis_is_none(cls, value: object) -> object:
        return None if value == "" else value

    @model_validator(mode="after")
    def normalize_database(self) -> "Settings":
        url, use_ssl = normalize_database_url(self.database_url)
        self.database_url = url
        self.database_ssl = self.database_ssl or use_ssl
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
