"""Run the bot with ``python -m main``."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import signal
import sys
import threading

import discord
from pydantic import ValidationError

from bot import DiscordBot
from config import Settings
from errors import ModuleError
from intents import build_intents, fetch_intent_status
from log_setup import configure_logging

logger = logging.getLogger(__name__)

SHUTDOWN_GRACE = 15

_shutdown_tasks: set[asyncio.Task[None]] = set()
_force_exit_timer: threading.Timer | None = None


def _force_exit() -> None:
    """Last resort: discord.py's close can hang on a dead gateway connection."""
    logger.warning("Shutdown did not finish within %ss, forcing exit", SHUTDOWN_GRACE)
    logging.shutdown()
    os._exit(0)


def _arm_force_exit() -> None:
    """Run the watchdog on its own thread so a blocked event loop cannot stall it."""
    global _force_exit_timer
    if _force_exit_timer is not None:
        return
    _force_exit_timer = threading.Timer(SHUTDOWN_GRACE, _force_exit)
    _force_exit_timer.daemon = True
    _force_exit_timer.start()


async def run_bot(settings: Settings) -> None:
    status = await fetch_intent_status(settings.token_value)
    bot = DiscordBot(settings, intents=build_intents(status))

    loop = asyncio.get_running_loop()
    shutdown_requested = False
    shutdown_task: asyncio.Task[None] | None = None

    def request_shutdown() -> None:
        nonlocal shutdown_requested, shutdown_task
        if shutdown_requested:
            return
        shutdown_requested = True
        logger.info("Shutdown requested, closing the bot")
        _arm_force_exit()
        shutdown_task = asyncio.create_task(bot.close())
        _shutdown_tasks.add(shutdown_task)
        shutdown_task.add_done_callback(_shutdown_tasks.discard)

    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):  # Windows event loop
            loop.add_signal_handler(sig, request_shutdown)

    try:
        await bot.start(settings.token_value)
    finally:
        _arm_force_exit()
        if shutdown_task is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(shutdown_task, timeout=SHUTDOWN_GRACE)
        elif not bot.is_closed():
            await bot.close()
        with contextlib.suppress(Exception):
            await bot.db.close()


def main() -> int:
    try:
        settings = Settings()
    except ValidationError as exc:
        print("Invalid configuration:", file=sys.stderr)
        print(exc, file=sys.stderr)
        return 2

    configure_logging(settings.log_level, settings.log_file, settings.log_webhook_url_value)
    logger.info(
        "Starting bot database=%s log_file=%s webhook=%s sync=%s guild_ids=%s",
        settings.database_path,
        settings.log_file or "disabled",
        "enabled" if settings.log_webhook_url_value else "disabled",
        settings.sync_commands,
        settings.guild_ids or "global",
    )
    logger.info(
        "Module filter enabled=%s disabled=%s",
        settings.enabled_modules or "all",
        settings.disabled_modules or "none",
    )

    try:
        asyncio.run(run_bot(settings))
    except discord.LoginFailure:
        logger.error("Discord refused the token, check DISCORD_TOKEN")
        code = 1
    except ModuleError as exc:
        logger.error("Module error: %s", exc)
        code = 1
    except KeyboardInterrupt:
        code = 0

    logging.shutdown()
    # aiosqlite keeps a non-daemon thread; a hard exit avoids hanging the panel
    # when a close task was cancelled before it could stop that thread.
    os._exit(code)


if __name__ == "__main__":
    raise SystemExit(main())
