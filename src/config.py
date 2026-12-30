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
    log_file: Path | None = Field(default=Path("logs/bot.log"), validation_alias="LOG_FILE")
    log_webhook_url: SecretStr | None = Field(default=None, validation_alias="LOG_WEBHOOK_URL")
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
    github_webhook_secret: SecretStr | None = Field(
        default=None, validation_alias="GITHUB_WEBHOOK_SECRET"
    )
    github_webhook_port: int = Field(default=0, validation_alias="GITHUB_WEBHOOK_PORT")
    github_webhook_host: str = Field(default="0.0.0.0", validation_alias="GITHUB_WEBHOOK_HOST")
    github_webhook_public_url: str | None = Field(
        default=None, validation_alias="GITHUB_WEBHOOK_PUBLIC_URL"
    )

    pollinations_api_key: SecretStr | None = Field(
        default=None, validation_alias="POLLINATIONS_API_KEY"
    )
    pollinations_api_url: str = Field(
        default="https://gen.pollinations.ai/v1", validation_alias="POLLINATIONS_API_URL"
    )
    pollinations_model: str = Field(default="openai", validation_alias="POLLINATIONS_MODEL")
    pollinations_embedding_model: str = Field(
        default="openai/text-embedding-3-small",
        validation_alias="POLLINATIONS_EMBEDDING_MODEL",
    )
    ai_chat_enabled: bool = Field(default=True, validation_alias="AI_CHAT_ENABLED")
    ai_chat_max_history: int = Field(default=15, validation_alias="AI_CHAT_MAX_HISTORY")
    ai_chat_semantic_memory: bool = Field(default=True, validation_alias="AI_CHAT_SEMANTIC_MEMORY")
    ai_chat_extract_facts: bool = Field(default=True, validation_alias="AI_CHAT_EXTRACT_FACTS")
    ai_chat_tools: bool = Field(default=True, validation_alias="AI_CHAT_TOOLS")
    ai_chat_streaming: bool = Field(default=True, validation_alias="AI_CHAT_STREAMING")
    ai_chat_cooldown: float = Field(default=5.0, validation_alias="AI_CHAT_COOLDOWN")
    ai_chat_timeout: float = Field(default=60.0, validation_alias="AI_CHAT_TIMEOUT")
    ai_chat_temperature: float = Field(default=0.7, validation_alias="AI_CHAT_TEMPERATURE")
    tavily_api_key: SecretStr | None = Field(default=None, validation_alias="TAVILY_API_KEY")
    brave_search_api_key: SecretStr | None = Field(
        default=None, validation_alias="BRAVE_SEARCH_API_KEY"
    )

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

    @field_validator("github_webhook_port")
    @classmethod
    def _valid_webhook_port(cls, value: int) -> int:
        if not 0 <= value <= 65535:
            raise ValueError("GITHUB_WEBHOOK_PORT must be between 0 and 65535")
        return value

    @field_validator("github_webhook_public_url")
    @classmethod
    def _valid_public_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        url = value.strip().rstrip("/")
        if not url.lower().startswith(("http://", "https://")):
            raise ValueError("GITHUB_WEBHOOK_PUBLIC_URL must start with http:// or https://")
        return url

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        level = value.strip().upper()
        if level not in LOG_LEVELS:
            raise ValueError(f"LOG_LEVEL must be one of {', '.join(LOG_LEVELS)}")
        return level

    @field_validator(
        "log_file",
        "log_webhook_url",
        "bot_activity",
        "sillydev_api_key",
        "sillydev_server",
        "monitor_token",
        "monitor_public_url",
        "github_token",
        "github_webhook_secret",
        "github_webhook_public_url",
        "pollinations_api_key",
        "tavily_api_key",
        "brave_search_api_key",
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

    @field_validator("ai_chat_max_history")
    @classmethod
    def _positive_ai_history(cls, value: int) -> int:
        if value < 1:
            raise ValueError("AI_CHAT_MAX_HISTORY must be at least 1")
        return value

    @field_validator("ai_chat_cooldown")
    @classmethod
    def _non_negative_ai_cooldown(cls, value: float) -> float:
        if value < 0:
            raise ValueError("AI_CHAT_COOLDOWN must be zero or greater")
        return value

    @field_validator("ai_chat_timeout")
    @classmethod
    def _positive_ai_timeout(cls, value: float) -> float:
        if value < 5:
            raise ValueError("AI_CHAT_TIMEOUT must be at least 5 seconds")
        return value

    @field_validator("ai_chat_temperature")
    @classmethod
    def _valid_ai_temperature(cls, value: float) -> float:
        if not 0 <= value <= 2:
            raise ValueError("AI_CHAT_TEMPERATURE must be between 0 and 2")
        return value

    @property
    def token_value(self) -> str:
        return self.token.get_secret_value()

    @property
    def log_webhook_url_value(self) -> str | None:
        return self.log_webhook_url.get_secret_value() if self.log_webhook_url else None

    @property
    def sillydev_key_value(self) -> str | None:
        return self.sillydev_api_key.get_secret_value() if self.sillydev_api_key else None

    @property
    def monitor_token_value(self) -> str | None:
        return self.monitor_token.get_secret_value() if self.monitor_token else None

    @property
    def github_token_value(self) -> str | None:
        return self.github_token.get_secret_value() if self.github_token else None

    @property
    def github_webhook_secret_value(self) -> str | None:
        return self.github_webhook_secret.get_secret_value() if self.github_webhook_secret else None

    @property
    def pollinations_key_value(self) -> str | None:
        return self.pollinations_api_key.get_secret_value() if self.pollinations_api_key else None

    @property
    def tavily_key_value(self) -> str | None:
        return self.tavily_api_key.get_secret_value() if self.tavily_api_key else None

    @property
    def brave_search_key_value(self) -> str | None:
        return self.brave_search_api_key.get_secret_value() if self.brave_search_api_key else None
