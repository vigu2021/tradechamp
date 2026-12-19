"""Application settings, read from environment variables and `backend/.env`."""

from enum import StrEnum
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class LogFormat(StrEnum):
    TEXT = "text"
    JSON = "json"


type LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class Settings(BaseSettings):
    """API settings. Each field can be overridden by an env var of the same name, in any case.

    The defaults match `compose.yaml`, so local development needs no `.env`. The two URLs are
    `SecretStr` (shown as `**********` when printed) because deployed ones carry real passwords.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    web_origin: str = "http://localhost:3000"
    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://tradechamp:tradechamp@127.0.0.1:5432/tradechamp"
    )
    valkey_url: SecretStr = SecretStr("redis://127.0.0.1:6381/0")
    log_format: LogFormat = LogFormat.TEXT
    log_level: LogLevel = "INFO"

    @field_validator("web_origin")
    @classmethod
    def web_origin_must_be_exact_origin(cls, web_origin: str) -> str:
        """Accept only `scheme://host[:port]`, exactly as browsers send it in the `Origin` header.

        Rejects `*`, `null`, paths (a trailing `/` too), queries and credentials: each would either
        open CORS and the Origin check to any site or never match the real web app.
        """
        url_parts = urlsplit(web_origin)
        is_exact_origin = (
            url_parts.scheme in {"http", "https"}
            and bool(url_parts.hostname)
            and "@" not in url_parts.netloc
            and web_origin == f"{url_parts.scheme}://{url_parts.netloc}"
        )
        if not is_exact_origin:
            message = (
                f"WEB_ORIGIN must look like https://tradechamp.app, got {web_origin!r}"
            )
            raise ValueError(message)
        return web_origin


@lru_cache
def get_settings() -> Settings:
    """Return the settings, loaded once per process."""
    return Settings()
