"""Monitor cog: starts the dashboard and exposes a small status command."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from cog import ModuleCog
from modules.monitor.service import MonitorService
from ui import embeds

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)


class MonitorCog(ModuleCog):
    """Live resource dashboard fed by the SillyDev console websocket."""

    module_name = "monitor"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.service = MonitorService(bot.settings)
        self._task: asyncio.Task[None] | None = None

    async def cog_load(self) -> None:
        self._task = asyncio.create_task(self._run(), name="monitor-service")

    async def _run(self) -> None:
        try:
            await self.service.start()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Monitor service crashed")

    async def cog_unload(self) -> None:
        await self.service.stop()
        if self._task is None:
            return
        try:
            await asyncio.wait_for(self._task, timeout=5)
        except (TimeoutError, asyncio.CancelledError):
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        self._task = None

    @app_commands.command(
        name="monitor",
        description="Show the resource dashboard and current usage.",
    )
    @app_commands.guild_only()
    async def monitor(self, interaction: discord.Interaction) -> None:
        sample = self.service.store.latest()
        lines: list[str] = []
        url = self.service.public_url()
        if url:
            lines.append(f"[Open the dashboard]({url})")
            lines.append(f"Use **HTTP**, not HTTPS: `{url}`")
            lines.append(
                "If Discord's in-app browser blocks it, copy the address into Chrome or Safari."
            )
        else:
            lines.append(f"Dashboard on port **{self.service.port}** of the server allocation.")
        if sample is not None:
            lines.append(
                f"CPU **{sample.cpu:.1f} %** · RAM **{sample.memory / 1048576:.0f} MB** "
                f"· Disk **{sample.disk / 1048576:.0f} MB**"
            )
            lines.append(f"Source: **{self.service.store.source}** · State: **{sample.state}**")
        else:
            lines.append("Waiting for the first samples…")
        if self.service.store.error:
            lines.append(f"⚠️ {self.service.store.error}")
        await interaction.response.send_message(
            embed=embeds.info("Monitor", "\n".join(lines)), ephemeral=True
        )
