"""Settings are read from environment variables with forgiving CSV parsing."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from config import Settings
from modules.github.endpoints import WebhookEndpoint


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
    assert settings.github_webhook_secrets == []
    assert settings.github_webhook_host == "0.0.0.0"


def test_github_webhook_secrets_carry_their_port() -> None:
    settings = make_settings(
        DISCORD_TOKEN="abc",
        GITHUB_WEBHOOK_SECRETS="s3cret:@:8080; other:@:8081",
        GITHUB_WEBHOOK_HOST="127.0.0.1",
    )
    assert settings.github_webhook_secrets == [
        WebhookEndpoint(secret="s3cret", port=8080),
        WebhookEndpoint(secret="other", port=8081),
    ]
    assert settings.github_webhook_host == "127.0.0.1"


def test_github_webhook_secrets_are_validated() -> None:
    with pytest.raises(ValidationError):
        make_settings(DISCORD_TOKEN="abc", GITHUB_WEBHOOK_SECRETS="no-port-here")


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
