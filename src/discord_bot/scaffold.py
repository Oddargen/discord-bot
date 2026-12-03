"""Scaffold a new module package.

Used by ``python -m discord_bot.scaffold`` (or ``scripts/new_module.py``) to
create a module that already follows the module contract.
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Sequence
from pathlib import Path

NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,31}$")

INIT_TEMPLATE = '''"""{description}."""

from __future__ import annotations

from typing import TYPE_CHECKING

from discord_bot.modules.{name}.cog import {class_name}
{migrations_import}from discord_bot.registry import ModuleMetadata

if TYPE_CHECKING:
    from discord_bot.bot import DiscordBot

MODULE = ModuleMetadata(
    name="{name}",
    description={description_literal},
    requires_database={requires_database},
)


async def setup(bot: DiscordBot) -> None:
{migrate_call}    await bot.add_cog({class_name}(bot))
'''

COG_TEMPLATE = '''"""{description}."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands

from discord_bot.cog import ModuleCog

if TYPE_CHECKING:
    from discord_bot.bot import DiscordBot


class {class_name}(ModuleCog):
    """{description}."""

    module_name = "{name}"

    @app_commands.command(name="{name}", description={description_literal})
    @app_commands.guild_only()
    async def {name}(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message("TODO", ephemeral=True)


async def setup(bot: DiscordBot) -> None:
    await bot.add_cog({class_name}(bot))
'''

MIGRATIONS_TEMPLATE = '''"""Database schema owned by the {name} module."""

from __future__ import annotations

from discord_bot.database import Migration

MIGRATIONS = [
    Migration(
        version=1,
        statements="""
        CREATE TABLE IF NOT EXISTS {name}_config (
            guild_id INTEGER PRIMARY KEY,
            created_at TEXT NOT NULL
        );
        """,
    ),
]
'''


def class_name_for(name: str) -> str:
    return "".join(part.capitalize() for part in name.split("_")) + "Cog"


def validate(name: str, description: str) -> None:
    if not NAME_PATTERN.fullmatch(name):
        raise ValueError(
            "Module name must be 2-32 characters: lowercase letters, digits or underscores, "
            "starting with a letter."
        )
    if not description.strip():
        raise ValueError("Module description cannot be empty.")
    if "\n" in description or '"""' in description:
        raise ValueError("Module description must be a single line without triple quotes.")


def module_files(name: str, description: str, *, with_database: bool = False) -> dict[str, str]:
    """Return the files of a new module, keyed by relative file name."""
    validate(name, description)
    description = description.strip()
    class_name = class_name_for(name)

    if with_database:
        init = INIT_TEMPLATE.format(
            description=description,
            name=name,
            class_name=class_name,
            migrations_import="from discord_bot.modules."
            + name
            + ".migrations import MIGRATIONS\n",
            description_literal=json.dumps(description),
            requires_database=True,
            migrate_call="    await bot.db.migrate(MODULE.name, MIGRATIONS)\n",
        )
        files = {"migrations.py": MIGRATIONS_TEMPLATE.format(name=name)}
    else:
        init = INIT_TEMPLATE.format(
            description=description,
            name=name,
            class_name=class_name,
            migrations_import="",
            description_literal=json.dumps(description),
            requires_database=False,
            migrate_call="",
        )
        files = {}

    files["__init__.py"] = init
    files["cog.py"] = COG_TEMPLATE.format(
        description=description,
        name=name,
        class_name=class_name,
        description_literal=json.dumps(description),
    )
    return files


def create_module(
    root: Path,
    name: str,
    description: str,
    *,
    with_database: bool = False,
    force: bool = False,
) -> Path:
    files = module_files(name, description, with_database=with_database)
    directory = root / "src" / "discord_bot" / "modules" / name
    if directory.exists() and not force:
        raise FileExistsError(f"{directory} already exists (use --force to overwrite).")

    directory.mkdir(parents=True, exist_ok=True)
    for filename, content in files.items():
        (directory / filename).write_text(content, encoding="utf-8")
    return directory


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="discord-bot-new-module",
        description="Create a new bot module from the standard template.",
    )
    parser.add_argument("name", help="module name, e.g. alerts (lowercase, digits, underscores)")
    parser.add_argument("--description", required=True, help="short module description")
    parser.add_argument("--database", action="store_true", help="include a migrations.py file")
    parser.add_argument(
        "--root", type=Path, default=Path.cwd(), help="project root (default: current directory)"
    )
    parser.add_argument("--force", action="store_true", help="overwrite an existing module")
    args = parser.parse_args(argv)

    try:
        directory = create_module(
            args.root,
            args.name,
            args.description,
            with_database=args.database,
            force=args.force,
        )
    except (ValueError, FileExistsError) as exc:
        parser.error(str(exc))

    print(f"Module created in {directory}")
    print("It will be discovered automatically the next time the bot starts.")
    print(
        f"Test it in-game with /{args.name} after restarting or running /module reload {args.name}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
