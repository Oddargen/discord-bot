"""Application settings loaded from environment variables and ``.env``."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

LOG_LEVELS = ("CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG")


def _split_csv(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [item.strip() for item in value.replace(";", ",").split(",") if item.strip()]
    if isinstance(value, (list, tuple, set, frozenset)):
        return [str(item).strip() for item in value if str(item).strip()]
    return [str(value).strip()]


class Settings(BaseSettings):
    """Typed configuration. Every field maps to an environment variable."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
        case_sensitive=False,
    )

    token: SecretStr = Field(validation_alias="DISCORD_TOKEN")
    guild_ids: Annotated[list[int], NoDecode] = Field(
        default_factory=list, validation_alias="DISCORD_GUILD_IDS"
    )
    owner_ids: Annotated[list[int], NoDecode] = Field(
        default_factory=list, validation_alias="OWNER_IDS"
    )
    enabled_modules: Annotated[list[str], NoDecode] = Field(
        default_factory=list, validation_alias="ENABLED_MODULES"
    )
    disabled_modules: Annotated[list[str], NoDecode] = Field(
        default_factory=list, validation_alias="DISABLED_MODULES"
    )
    database_path: Path = Field(default=Path("data/bot.db"), validation_alias="DATABASE_PATH")
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")
    log_file: Path | None = Field(default=None, validation_alias="LOG_FILE")
    bot_activity: str | None = Field(default=None, validation_alias="BOT_ACTIVITY")
    sync_commands: bool = Field(default=True, validation_alias="SYNC_COMMANDS")
    members_intent: bool = Field(default=False, validation_alias="DISCORD_MEMBERS_INTENT")

    @field_validator("guild_ids", "owner_ids", mode="before")
    @classmethod
    def _parse_ids(cls, value: Any) -> list[int]:
        try:
            return [int(item) for item in _split_csv(value)]
        except ValueError as exc:
            raise ValueError("IDs must be integers separated by commas") from exc

    @field_validator("enabled_modules", "disabled_modules", mode="before")
    @classmethod
    def _parse_module_names(cls, value: Any) -> list[str]:
        return [name.lower() for name in _split_csv(value)]

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        level = value.strip().upper()
        if level not in LOG_LEVELS:
            raise ValueError(f"LOG_LEVEL must be one of {', '.join(LOG_LEVELS)}")
        return level

    @field_validator("log_file", "bot_activity", mode="before")
    @classmethod
    def _empty_string_to_none(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def token_value(self) -> str:
        return self.token.get_secret_value()
