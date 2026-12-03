"""Run the bot with ``python -m discord_bot``."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
import sys

import discord
from pydantic import ValidationError

from discord_bot.bot import DiscordBot
from discord_bot.config import Settings
from discord_bot.errors import ModuleError
from discord_bot.logging import configure_logging

logger = logging.getLogger(__name__)

_shutdown_tasks: set[asyncio.Task[None]] = set()


async def run_bot(bot: DiscordBot, token: str) -> None:
    loop = asyncio.get_running_loop()
    shutdown_requested = False

    def request_shutdown() -> None:
        nonlocal shutdown_requested
        if shutdown_requested:
            return
        shutdown_requested = True
        logger.info("Shutdown requested, closing the bot")
        task = asyncio.create_task(bot.close())
        _shutdown_tasks.add(task)
        task.add_done_callback(_shutdown_tasks.discard)

    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):  # Windows event loop
            loop.add_signal_handler(sig, request_shutdown)

    try:
        await bot.start(token)
    finally:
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
        asyncio.run(run_bot(DiscordBot(settings), settings.token_value))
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
