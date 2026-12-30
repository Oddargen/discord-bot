"""Settings are read from environment variables with forgiving CSV parsing."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from config import Settings


def make_settings(**env: str) -> Settings:
    return Settings(_env_file=None, **env)


def test_defaults() -> None:
    settings = make_settings(DISCORD_TOKEN="abc")
    assert settings.token_value == "abc"
    assert settings.guild_ids == []
    assert settings.log_level == "INFO"
    assert settings.log_file is not None and settings.log_file.name == "bot.log"
    assert settings.log_webhook_url_value is None
    assert settings.sync_commands is True
    assert settings.database_path.name == "bot.db"
    assert settings.monitor_enabled is True
    assert settings.monitor_host == "0.0.0.0"
    assert settings.monitor_interval == 5.0
    assert settings.sillydev_key_value is None
    assert settings.monitor_token_value is None


def test_empty_optional_secrets_become_none() -> None:
    settings = make_settings(
        DISCORD_TOKEN="abc", SILLYDEV_API_KEY="", MONITOR_TOKEN="", LOG_WEBHOOK_URL=""
    )
    assert settings.sillydev_key_value is None
    assert settings.monitor_token_value is None
    assert settings.log_webhook_url_value is None


def test_github_webhook_defaults_to_off() -> None:
    settings = make_settings(DISCORD_TOKEN="abc")
    assert settings.github_webhook_secret_value is None
    assert settings.github_webhook_port == 0
    assert settings.github_webhook_host == "0.0.0.0"
    assert settings.github_webhook_public_url is None


def test_github_webhook_settings() -> None:
    settings = make_settings(
        DISCORD_TOKEN="abc",
        GITHUB_WEBHOOK_SECRET="s3cret",
        GITHUB_WEBHOOK_PORT="8080",
        GITHUB_WEBHOOK_HOST="127.0.0.1",
        GITHUB_WEBHOOK_PUBLIC_URL="https://bot.example.com:8080/",
    )
    assert settings.github_webhook_secret_value == "s3cret"
    assert settings.github_webhook_port == 8080
    assert settings.github_webhook_host == "127.0.0.1"
    assert settings.github_webhook_public_url == "https://bot.example.com:8080"


def test_github_webhook_port_is_validated() -> None:
    with pytest.raises(ValidationError):
        make_settings(DISCORD_TOKEN="abc", GITHUB_WEBHOOK_PORT="70000")


def test_github_webhook_public_url_must_be_absolute() -> None:
    with pytest.raises(ValidationError):
        make_settings(DISCORD_TOKEN="abc", GITHUB_WEBHOOK_PUBLIC_URL="bot.example.com")


def test_csv_ids_and_modules() -> None:
    settings = make_settings(
        DISCORD_TOKEN="abc",
        DISCORD_GUILD_IDS="1, 2,3",
        OWNER_IDS="42",
        DISABLED_MODULES=" Tags , Welcome ",
    )
    assert settings.guild_ids == [1, 2, 3]
    assert settings.owner_ids == [42]
    assert settings.disabled_modules == ["tags", "welcome"]


def test_semicolon_separator() -> None:
    settings = make_settings(DISCORD_TOKEN="abc", DISCORD_GUILD_IDS="1;2")
    assert settings.guild_ids == [1, 2]


def test_invalid_id_raises() -> None:
    with pytest.raises(ValidationError):
        make_settings(DISCORD_TOKEN="abc", DISCORD_GUILD_IDS="not-an-id")


def test_invalid_log_level_raises() -> None:
    with pytest.raises(ValidationError):
        make_settings(DISCORD_TOKEN="abc", LOG_LEVEL="verbose")


def test_log_level_is_normalised() -> None:
    assert make_settings(DISCORD_TOKEN="abc", LOG_LEVEL="debug").log_level == "DEBUG"


def test_token_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_empty_optional_values_become_none() -> None:
    settings = make_settings(DISCORD_TOKEN="abc", LOG_FILE="", BOT_ACTIVITY="  ")
    assert settings.log_file is None
    assert settings.bot_activity is None


def test_token_is_hidden_in_repr() -> None:
    settings = make_settings(DISCORD_TOKEN="super-secret")
    assert "super-secret" not in repr(settings)
