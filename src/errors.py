"""Errors shared by the bot, its modules and its command handlers."""

from __future__ import annotations


class BotError(Exception):
    """Base class for expected errors."""


class UserError(BotError):
    """An error whose message is safe and useful to show to the user."""


class ModuleError(BotError):
    """A module could not be discovered, loaded or unloaded."""


class ModuleDefinitionError(ModuleError):
    """A module package does not follow the module contract."""
