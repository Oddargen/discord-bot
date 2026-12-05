"""Global error handling for slash commands."""

from __future__ import annotations

import logging
import time

import discord
from discord import app_commands

from errors import UserError
from ui import embeds

logger = logging.getLogger(__name__)


def _command_name(interaction: discord.Interaction) -> str:
    if interaction.command is not None:
        return interaction.command.qualified_name
    return str((interaction.data or {}).get("name") or "unknown")


def _context(interaction: discord.Interaction) -> str:
    guild = interaction.guild
    channel = interaction.channel
    return (
        f"user={interaction.user} ({interaction.user.id}) "
        f"guild={guild.id if guild else 'dm'} "
        f"channel={channel.id if channel else 'none'}"
    )


async def _reply(interaction: discord.Interaction, message: str) -> None:
    payload = embeds.error("Error", message)
    try:
        if interaction.response.is_done():
            await interaction.followup.send(embed=payload, ephemeral=True)
        else:
            await interaction.response.send_message(embed=payload, ephemeral=True)
    except discord.HTTPException:
        logger.warning(
            "Could not deliver an error message for /%s (%s)",
            _command_name(interaction),
            _context(interaction),
            exc_info=True,
        )


async def handle_app_command_error(
    interaction: discord.Interaction, error: app_commands.AppCommandError
) -> None:
    """Send a friendly message for expected failures and log the rest."""
    if isinstance(error, app_commands.CommandInvokeError):
        error = error.original  # type: ignore[assignment]

    command = _command_name(interaction)
    context = _context(interaction)
    started = getattr(interaction.client, "_command_starts", {}).pop(interaction.id, None)
    elapsed = ""
    if started is not None:
        elapsed = f" duration={(time.monotonic() - started) * 1000:.0f}ms"

    if isinstance(error, UserError):
        logger.info("Command rejected /%s: %s%s %s", command, error, elapsed, context)
        await _reply(interaction, str(error))
    elif isinstance(error, app_commands.MissingPermissions):
        permissions = ", ".join(f"`{name}`" for name in error.missing_permissions)
        logger.warning(
            "Command missing user permissions /%s: %s%s %s",
            command,
            permissions,
            elapsed,
            context,
        )
        await _reply(interaction, f"You are missing the permission: {permissions}.")
    elif isinstance(error, app_commands.BotMissingPermissions):
        permissions = ", ".join(f"`{name}`" for name in error.missing_permissions)
        logger.warning(
            "Command missing bot permissions /%s: %s%s %s",
            command,
            permissions,
            elapsed,
            context,
        )
        await _reply(interaction, f"I am missing the permission: {permissions}.")
    elif isinstance(error, app_commands.CommandOnCooldown):
        logger.info(
            "Command cooldown /%s: retry in %.1fs%s %s",
            command,
            error.retry_after,
            elapsed,
            context,
        )
        await _reply(interaction, f"Slow down! Try again in {error.retry_after:.1f} second(s).")
    elif isinstance(error, app_commands.CheckFailure):
        logger.warning("Command check failed /%s%s %s", command, elapsed, context)
        await _reply(interaction, "You do not have permission to use this command.")
    elif isinstance(error, discord.Forbidden):
        logger.warning(
            "Missing Discord permissions /%s%s %s", command, elapsed, context, exc_info=error
        )
        await _reply(interaction, "I do not have the permissions required to do that.")
    elif isinstance(error, discord.HTTPException):
        logger.error("Discord API error /%s%s %s", command, elapsed, context, exc_info=error)
        await _reply(interaction, "Discord rejected the request. Try again later.")
    else:
        logger.error("Unhandled error in /%s%s %s", command, elapsed, context, exc_info=error)
        await _reply(interaction, "An unexpected error occurred. It has been logged.")
