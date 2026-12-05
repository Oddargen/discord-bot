"""Console/file/webhook logging and Discord webhook safety."""

from __future__ import annotations

import logging
import threading

from log_setup import (
    DiscordWebhookHandler,
    configure_logging,
    get_webhook_url,
    mask_webhook_url,
    set_webhook_url,
    validate_webhook_url,
)

WEBHOOK = "https://discord.com/api/webhooks/123456789012345678/abcdefghijklmnopqrstuvwxyz"


def test_webhook_url_validation_and_masking() -> None:
    assert validate_webhook_url(WEBHOOK) is True
    assert validate_webhook_url("https://example.com/not-a-webhook") is False
    masked = mask_webhook_url(WEBHOOK)
    assert "123456789012345678" in masked
    assert "abcdefghijklmnopqrstuvwxyz" not in masked


def test_webhook_handler_batches_records() -> None:
    sent: list[dict] = []
    delivered = threading.Event()

    def transport(payload: dict) -> None:
        sent.append(payload)
        delivered.set()

    handler = DiscordWebhookHandler(WEBHOOK, transport=transport, batch_size=2, flush_interval=0.01)
    try:
        handler.emit(logging.LogRecord("bot", logging.INFO, __file__, 1, "first", (), None))
        handler.emit(logging.LogRecord("bot", logging.WARNING, __file__, 2, "second", (), None))
        assert delivered.wait(1.0)
        assert len(sent) == 1
        assert len(sent[0]["embeds"]) == 2
        assert sent[0]["allowed_mentions"] == {"parse": []}
    finally:
        handler.close()


def test_webhook_handler_redacts_webhook_urls() -> None:
    sent: list[dict] = []
    delivered = threading.Event()

    def transport(payload: dict) -> None:
        sent.append(payload)
        delivered.set()

    handler = DiscordWebhookHandler(WEBHOOK, transport=transport, batch_size=1, flush_interval=0.01)
    try:
        handler.emit(
            logging.LogRecord(
                "bot", logging.INFO, __file__, 1, "request failed: %s", (WEBHOOK,), None
            )
        )
        assert delivered.wait(1.0)
        description = sent[0]["embeds"][0]["description"]
        assert "abcdefghijklmnopqrstuvwxyz" not in description
        assert "<redacted>" in description
    finally:
        handler.close()


def test_set_webhook_url_can_be_enabled_and_disabled() -> None:
    set_webhook_url(WEBHOOK)
    try:
        assert get_webhook_url() == WEBHOOK
    finally:
        set_webhook_url(None)
    assert get_webhook_url() is None


def test_configure_logging_writes_to_file(tmp_path) -> None:
    log_file = tmp_path / "bot.log"
    configure_logging("DEBUG", log_file, None)
    try:
        logging.getLogger("test.logging").info("hello from the file handler")
        for handler in logging.getLogger().handlers:
            handler.flush()
        assert "hello from the file handler" in log_file.read_text()
    finally:
        configure_logging("INFO", None, None)


def test_webhook_handler_rejects_non_discord_url() -> None:
    try:
        DiscordWebhookHandler("https://example.com/hook", transport=lambda _: None)
    except ValueError:
        pass
    else:
        raise AssertionError("invalid webhook URL was accepted")
