"""Application settings, read from environment variables and `backend/.env`."""

from enum import StrEnum
from functools import lru_cache
from typing import Annotated, Literal

from fastapi import Depends
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from starlette.requests import HTTPConnection


class LogFormat(StrEnum):
    TEXT = "text"
    JSON = "json"


type LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class Settings(BaseSettings):
    """API settings. Each field can be overridden by an env var of the same name, in any case.

    Settings that differ per environment have no default: they only ever come from the environment
    or `backend/.env`, and the app refuses to start without them. `DATABASE_URL` and `VALKEY_URL`
    carry passwords, so they are `SecretStr`, shown as `**********` when printed. Validation errors never show
    the values given, since a startup error for one missing setting would otherwise print the others.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    web_origin: str
    database_url: SecretStr
    valkey_url: SecretStr
    log_format: LogFormat = LogFormat.TEXT
    log_level: LogLevel = "INFO"
    session_cookie_secure: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()


async def get_app_settings(connection: HTTPConnection) -> Settings:
    """The settings the app was built with (see `main.py`), so tests can run it with their own."""
    return connection.app.state.settings


AppSettings = Annotated[Settings, Depends(get_app_settings)]
