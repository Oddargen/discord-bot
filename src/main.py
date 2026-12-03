"""Run the bot with ``python -m main``."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import signal
import sys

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


def _force_exit() -> None:
    """Last resort: discord.py's close can hang on a dead gateway connection."""
    logger.warning("Shutdown did not finish within %ss, forcing exit", SHUTDOWN_GRACE)
    logging.shutdown()
    os._exit(0)


async def run_bot(settings: Settings) -> None:
    status = await fetch_intent_status(settings.token_value)
    bot = DiscordBot(settings, intents=build_intents(status))

    loop = asyncio.get_running_loop()
    shutdown_requested = False

    def request_shutdown() -> None:
        nonlocal shutdown_requested
        if shutdown_requested:
            return
        shutdown_requested = True
        logger.info("Shutdown requested, closing the bot")
        loop.call_later(SHUTDOWN_GRACE, _force_exit)
        task = asyncio.create_task(bot.close())
        _shutdown_tasks.add(task)
        task.add_done_callback(_shutdown_tasks.discard)

    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):  # Windows event loop
            loop.add_signal_handler(sig, request_shutdown)

    try:
        await bot.start(settings.token_value)
    finally:
        loop.call_later(SHUTDOWN_GRACE, _force_exit)
        if not bot.is_closed():
            await bot.close()


def main() -> int:
    try:
        settings = Settings()
    except ValidationError as exc:
        print("Invalid configuration:", file=sys.stderr)
        print(exc, file=sys.stderr)
        return 2

    configure_logging(settings.log_level, settings.log_file)

    try:
        asyncio.run(run_bot(settings))
    except discord.LoginFailure:
        logger.error("Discord refused the token, check DISCORD_TOKEN")
        return 1
    except ModuleError as exc:
        logger.error("Module error: %s", exc)
        return 1
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
