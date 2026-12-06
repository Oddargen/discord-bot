"""XP, levels, ranks and a leaderboard."""

from __future__ import annotations

import logging
import random
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from cog import ModuleCog
from errors import UserError
from modules.extras.repository import LevelingRepository
from ui import embeds

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)

XP_MIN = 15
XP_MAX = 25
XP_COOLDOWN_SECONDS = 60


class LevelingCog(ModuleCog):
    module_name = "extras"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.repo = LevelingRepository(bot.db)

    leveling = app_commands.Group(
        name="leveling",
        description="XP and levels.",
        guild_only=True,
    )

    @leveling.command(name="enable", description="Enable XP gain.")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def enable(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        await self.repo.set_config(interaction.guild_id, enabled=True)
        await interaction.response.send_message(
            embed=embeds.success("Leveling enabled", "Members now earn XP by chatting."),
            ephemeral=True,
        )

    @leveling.command(name="disable", description="Disable XP gain.")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def disable(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        await self.repo.set_config(interaction.guild_id, enabled=False)
        await interaction.response.send_message(
            embed=embeds.success("Leveling disabled", "Members no longer earn XP."),
            ephemeral=True,
        )

    @leveling.command(name="channel", description="Set the level-up announcement channel.")
    @app_commands.describe(channel="Channel for level-up messages")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def channel(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        await self.repo.set_config(interaction.guild_id, channel_id=channel.id)
        await interaction.response.send_message(
            embed=embeds.success("Level-up channel set", f"Announcements go to {channel.mention}."),
            ephemeral=True,
        )

    @leveling.command(name="reward", description="Set the role given when a member levels up.")
    @app_commands.describe(role="Role given at each level-up")
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.checks.has_permissions(manage_roles=True)
    async def reward(self, interaction: discord.Interaction, role: discord.Role) -> None:
        guild = interaction.guild
        if guild is None:
            raise UserError("This command can only be used in a server.")
        if guild.me is None or role.position >= guild.me.top_role.position:
            raise UserError("I cannot assign a role at or above my highest role.")
        await self.repo.set_config(guild.id, reward_role_id=role.id)
        await interaction.response.send_message(
            embed=embeds.success("Level reward set", f"{role.mention} is given on level-up."),
            ephemeral=True,
        )

    @leveling.command(name="rank", description="Show your level or another member's level.")
    @app_commands.describe(member="Member to inspect (defaults to you)")
    async def rank(
        self, interaction: discord.Interaction, member: discord.Member | None = None
    ) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        target = member or interaction.user
        data = await self.repo.get(interaction.guild_id, target.id)
        level = int(data["level"])
        xp = int(data["xp"])
        next_xp = self.repo.xp_for_level(level + 1)
        position = await self.repo.rank(interaction.guild_id, target.id)
        text = f"Level **{level}** · **{xp}** XP\nNext level: **{next_xp}** XP"
        if position:
            text += f"\nRank: **#{position}**"
        await interaction.response.send_message(embed=embeds.info(f"Level — {target}", text))

    @leveling.command(name="leaderboard", description="Show the XP leaderboard.")
    async def leaderboard(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        rows = await self.repo.leaderboard(interaction.guild_id, 10)
        text = (
            "\n".join(
                f"**{index}.** <@{row['user_id']}> — level {row['level']} ({row['xp']} XP)"
                for index, row in enumerate(rows, start=1)
            )
            or "No one has earned XP yet."
        )
        await interaction.response.send_message(embed=embeds.info("XP leaderboard", text))

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot:
            return
        config = await self.repo.config(message.guild.id)
        if not config["enabled"]:
            return

        if role_name:
            role = discord.utils.get(message.guild.roles, name=role_name)
            if role:
                await message.author.add_roles(role, reason=f"Reached level {new_level}")

        now = datetime.now(UTC)
        current = await self.repo.get(message.guild.id, message.author.id)
        last = current["last_xp_at"]
        if last:
            try:
                last_at = datetime.fromisoformat(str(last))
            except ValueError:
                last_at = None
            if last_at is not None and (now - last_at).total_seconds() < XP_COOLDOWN_SECONDS:
                return

        amount = random.randint(XP_MIN, XP_MAX)
        old_level, new_level, _ = await self.repo.add_xp(
            message.guild.id, message.author.id, amount, now.isoformat()
        )
        if new_level <= old_level:
            return
        if isinstance(message.author, discord.Member):
            role_name = {
                5: "Bronze",
                10: "Copper",
                20: "Silver",
                30: "Gold",
                50: "Diamond",
                70: "Obsidian",
            }.get(new_level)

        if role_name:
            role = discord.utils.get(message.guild.roles, name=role_name)
            if role:
                try:
                    await message.author.add_roles(
                        role,
                        reason=f"Reached level {new_level}",
                    )
                except discord.HTTPException:
                    logger.warning("Could not assign level reward role.")
            channel_id = config["channel_id"]
            channel = message.guild.get_channel(int(channel_id)) if channel_id else message.channel
        if isinstance(channel, discord.TextChannel):
            try:
                await channel.send(f"""
                🎉 **LEVEL UP!** 🎉
                ╭・⭐ **Congratulations!**
                │
                │ 👤 Player: {message.author.mention}
                │ 🏆 New Level: **{new_level}**
                │ 🚀 Keep grinding and reach the next milestone!
                ╰・✨ Your journey continues...
                """)
            except discord.HTTPException:
                logger.debug("Cannot send level-up message in %s", channel.id, exc_info=True)

        reward_id = config["reward_role_id"]
        if reward_id and isinstance(message.author, discord.Member):
            role = message.guild.get_role(int(reward_id))
            if role is not None:
                try:
                    await message.author.add_roles(role, reason="Level reward")
                except discord.HTTPException:
                    logger.warning(
                        "Cannot give level reward %s to %s",
                        role.id,
                        message.author.id,
                        exc_info=True,
                    )
