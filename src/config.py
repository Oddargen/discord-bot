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

    sillydev_api_key: SecretStr | None = Field(default=None, validation_alias="SILLYDEV_API_KEY")
    sillydev_server: str | None = Field(default=None, validation_alias="SILLYDEV_SERVER")
    sillydev_panel_url: str = Field(
        default="https://sillydev.co.uk/panel/api/client",
        validation_alias="SILLYDEV_PANEL_URL",
    )
    monitor_enabled: bool = Field(default=True, validation_alias="MONITOR_ENABLED")
    monitor_host: str = Field(default="0.0.0.0", validation_alias="MONITOR_HOST")
    monitor_port: int = Field(default=0, validation_alias="MONITOR_PORT")
    monitor_interval: float = Field(default=5.0, validation_alias="MONITOR_INTERVAL")
    monitor_history: int = Field(default=720, validation_alias="MONITOR_HISTORY")
    monitor_token: SecretStr | None = Field(default=None, validation_alias="MONITOR_TOKEN")
    monitor_public_url: str | None = Field(default=None, validation_alias="MONITOR_PUBLIC_URL")
    monitor_cpu_limit: float = Field(default=25.0, validation_alias="MONITOR_CPU_LIMIT")
    github_token: SecretStr | None = Field(default=None, validation_alias="GITHUB_TOKEN")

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

    @field_validator(
        "log_file",
        "bot_activity",
        "sillydev_api_key",
        "sillydev_server",
        "monitor_token",
        "monitor_public_url",
        "github_token",
        mode="before",
    )
    @classmethod
    def _empty_string_to_none(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("monitor_interval")
    @classmethod
    def _positive_interval(cls, value: float) -> float:
        if value < 1:
            raise ValueError("MONITOR_INTERVAL must be at least 1 second")
        return value

    @field_validator("monitor_history")
    @classmethod
    def _positive_history(cls, value: int) -> int:
        if value < 10:
            raise ValueError("MONITOR_HISTORY must be at least 10 samples")
        return value

    @property
    def token_value(self) -> str:
        return self.token.get_secret_value()

    @property
    def sillydev_key_value(self) -> str | None:
        return self.sillydev_api_key.get_secret_value() if self.sillydev_api_key else None

    @property
    def monitor_token_value(self) -> str | None:
        return self.monitor_token.get_secret_value() if self.monitor_token else None

    @property
    def github_token_value(self) -> str | None:
        return self.github_token.get_secret_value() if self.github_token else None
