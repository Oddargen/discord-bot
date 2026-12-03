"""Global error handling for slash commands."""

from __future__ import annotations

import logging

import discord
from discord import app_commands

from discord_bot.errors import UserError
from discord_bot.ui import embeds

logger = logging.getLogger(__name__)


async def _reply(interaction: discord.Interaction, message: str) -> None:
    payload = embeds.error("Error", message)
    try:
        if interaction.response.is_done():
            await interaction.followup.send(embed=payload, ephemeral=True)
        else:
            await interaction.response.send_message(embed=payload, ephemeral=True)
    except discord.HTTPException:
        logger.warning("Could not deliver an error message to the user", exc_info=True)


async def handle_app_command_error(
    interaction: discord.Interaction, error: app_commands.AppCommandError
) -> None:
    """Send a friendly message for expected failures and log the rest."""
    if isinstance(error, app_commands.CommandInvokeError):
        error = error.original  # type: ignore[assignment]

    if isinstance(error, UserError):
        await _reply(interaction, str(error))
    elif isinstance(error, app_commands.MissingPermissions):
        permissions = ", ".join(f"`{name}`" for name in error.missing_permissions)
        await _reply(interaction, f"You are missing the permission: {permissions}.")
    elif isinstance(error, app_commands.BotMissingPermissions):
        permissions = ", ".join(f"`{name}`" for name in error.missing_permissions)
        await _reply(interaction, f"I am missing the permission: {permissions}.")
    elif isinstance(error, app_commands.CommandOnCooldown):
        await _reply(interaction, f"Slow down! Try again in {error.retry_after:.1f} second(s).")
    elif isinstance(error, app_commands.CheckFailure):
        await _reply(interaction, "You do not have permission to use this command.")
    elif isinstance(error, discord.Forbidden):
        logger.warning("Missing Discord permissions", exc_info=error)
        await _reply(interaction, "I do not have the permissions required to do that.")
    elif isinstance(error, discord.HTTPException):
        logger.error("Discord API error", exc_info=error)
        await _reply(interaction, "Discord rejected the request. Try again later.")
    else:
        command = interaction.command.qualified_name if interaction.command else "unknown"
        logger.error("Unhandled error in /%s", command, exc_info=error)
        await _reply(interaction, "An unexpected error occurred. It has been logged.")
