"""Discovery and selection of independent bot modules.

A module is a package under :mod:`discord_bot.modules` that exports:

* ``MODULE``: a :class:`ModuleMetadata` instance;
* ``async def setup(bot)``: the discord.py extension entry point.

Nothing else is required, which keeps modules free to organise their own
cogs, services, migrations and tests.
"""

from __future__ import annotations

import importlib
import logging
import pkgutil
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from discord_bot.errors import ModuleDefinitionError

logger = logging.getLogger(__name__)

MODULES_PACKAGE = "discord_bot.modules"


@dataclass(frozen=True, slots=True)
class ModuleMetadata:
    """Static description of a module."""

    name: str
    description: str
    version: str = "1.0.0"
    default_enabled: bool = True
    requires_database: bool = False


@dataclass(frozen=True, slots=True)
class ModuleInfo:
    """A discovered module and the extension path used to load it."""

    metadata: ModuleMetadata
    extension: str

    @property
    def name(self) -> str:
        return self.metadata.name


def discover_modules(package: str = MODULES_PACKAGE) -> list[ModuleInfo]:
    """Import every module package and return them sorted by name.

    Import errors and contract violations are raised instead of silently
    skipping a module, so a broken module is noticed at startup.
    """
    package_module = importlib.import_module(package)
    discovered: list[ModuleInfo] = []

    for entry in pkgutil.iter_modules(package_module.__path__, prefix=f"{package}."):
        short_name = entry.name.rsplit(".", 1)[-1]
        if not entry.ispkg or short_name.startswith("_"):
            continue
        try:
            module = importlib.import_module(entry.name)
        except Exception as exc:
            raise ModuleDefinitionError(f"Cannot import module '{entry.name}'") from exc

        metadata = getattr(module, "MODULE", None)
        if not isinstance(metadata, ModuleMetadata):
            raise ModuleDefinitionError(
                f"Module '{entry.name}' must export a ModuleMetadata instance named MODULE"
            )
        if metadata.name != short_name:
            raise ModuleDefinitionError(
                f"Module '{entry.name}' declares name '{metadata.name}', expected '{short_name}'"
            )
        if not hasattr(module, "setup"):
            raise ModuleDefinitionError(f"Module '{entry.name}' must define an async setup(bot)")
        discovered.append(ModuleInfo(metadata=metadata, extension=entry.name))

    return sorted(discovered, key=lambda info: info.name)


def select_modules(
    modules: Sequence[ModuleInfo],
    *,
    enabled: Iterable[str] = (),
    disabled: Iterable[str] = (),
) -> list[ModuleInfo]:
    """Filter discovered modules using the allowlist and denylist from settings."""
    known = {info.name for info in modules}
    enabled_set = {name.lower() for name in enabled}
    disabled_set = {name.lower() for name in disabled}

    unknown = (enabled_set | disabled_set) - known
    if unknown:
        raise ModuleDefinitionError(
            f"Unknown module(s): {', '.join(sorted(unknown))}. "
            f"Available: {', '.join(sorted(known))}"
        )

    selected: list[ModuleInfo] = []
    for info in modules:
        if info.name in disabled_set:
            continue
        if enabled_set:
            if info.name in enabled_set:
                selected.append(info)
        elif info.metadata.default_enabled:
            selected.append(info)
    return selected
