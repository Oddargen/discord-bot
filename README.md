# Discord Bot

A modular Discord bot built on [discord.py](https://github.com/Rapptz/discord.py).

Every feature is an independent module: one folder with its own slash commands,
its own database tables, its own migrations and its own tests. The core does not
know anything about features, so adding one never means editing the core.

## Highlights

- **Slash commands only**, with guild-scoped sync for instant updates while developing.
- **Auto-discovered modules**: drop a package in `src/discord_bot/modules/` and it loads.
- **Enable, disable and hot-swap modules** from Discord (`/module load|unload|reload`).
- **SQLite persistence** with per-module migrations applied at load time.
- **Consistent UX**: shared embeds, centralized error handling, English-only code and docs.
- **Production ready**: Docker image, structured logging, graceful shutdown on SIGTERM.
- **Tooling included**: pytest suite, Ruff, GitHub Actions CI and a module scaffolder.

## Included modules

| Module | Commands | Description |
| --- | --- | --- |
| `meta` | `/ping` `/uptime` `/about` `/help` | Bot information and help grouped by module |
| `moderation` | `/purge` `/kick` `/ban` `/unban` `/timeout` `/untimeout` `/warn` `/warnings` `/clearwarnings` `/modlog` | Moderation with per-guild warnings and an optional mod log |
| `tags` | `/tag create` `/tag get` `/tag list` `/tag info` `/tag delete` | Reusable snippets stored per server |
| `welcome` | `/welcome set` `/welcome disable` `/welcome show` | Welcome message on member join |
| `admin` | `/module list` `/module load` `/module unload` `/module reload` `/sync` | Owner-only runtime module management |

## Project layout

```text
.
├── src/discord_bot/
│   ├── __main__.py          # python -m discord_bot
│   ├── bot.py               # Bot subclass: module loading, command sync, lifecycle
│   ├── config.py            # Typed settings from environment / .env
│   ├── database.py          # aiosqlite wrapper + per-module migrations
│   ├── registry.py          # Module discovery and selection
│   ├── handlers.py          # Global slash-command error handling
│   ├── cog.py               # ModuleCog base class
│   ├── scaffold.py          # Module generator
│   ├── ui/embeds.py         # Shared embed styles
│   ├── utils/               # Duration parsing, templates, truncation
│   └── modules/
│       ├── meta/
│       ├── moderation/
│       ├── tags/
│       ├── welcome/
│       └── admin/
├── tests/
├── scripts/new_module.py    # Thin wrapper around discord_bot.scaffold
├── Dockerfile
└── pyproject.toml
```

## Quick start

### 1. Create the Discord application

1. Open <https://discord.com/developers/applications> and create an application.
2. In **Bot**, copy the token and reset it if it was ever shared.
3. Still in **Bot**, enable **Message Content Intent** (needed for mention prefix commands).
   **Server Members Intent** is optional: it is only needed for the `welcome` module's
   join messages, and the bot starts without it. If you enable it, also set
   `DISCORD_MEMBERS_INTENT=true`.
4. In **OAuth2 > URL Generator**, select the `bot` and `applications.commands` scopes and
   grant at least: View Channels, Send Messages, Embed Links, Read Message History,
   Manage Messages, Kick Members, Ban Members, Moderate Members and Manage Server.

Invite the bot with the generated URL.

### 2. Configure

```bash
cp .env.example .env
# edit .env and set DISCORD_TOKEN
```

### 3. Run

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
python -m discord_bot
```

On first start, set `DISCORD_GUILD_IDS` to your test server ID. Guild commands are
available immediately; global commands can take up to an hour to propagate.

## Configuration

All settings are read from environment variables, or from `.env` in the working directory.

| Variable | Default | Description |
| --- | --- | --- |
| `DISCORD_TOKEN` | required | Bot token |
| `DISCORD_GUILD_IDS` | empty | Comma-separated guild IDs for instant command sync (development) |
| `OWNER_IDS` | empty | Extra user IDs allowed to run owner-only commands |
| `DATABASE_PATH` | `data/bot.db` | SQLite file, created with its parent directory |
| `LOG_LEVEL` | `INFO` | `CRITICAL`, `ERROR`, `WARNING`, `INFO` or `DEBUG` |
| `LOG_FILE` | empty | Optional rotating log file |
| `ENABLED_MODULES` | empty | Allowlist; empty enables every module that is enabled by default |
| `DISABLED_MODULES` | empty | Denylist; always wins over the allowlist |
| `BOT_ACTIVITY` | empty | Custom status text |
| `SYNC_COMMANDS` | `true` | Synchronise slash commands on startup |
| `DISCORD_MEMBERS_INTENT` | `false` | Request the privileged Server Members intent (needed for welcome join messages) |

`ENABLED_MODULES` and `DISABLED_MODULES` accept names separated by commas or semicolons.

## How modules work

A module is a Python package under `src/discord_bot/modules/` that exports two things:

```python
# src/discord_bot/modules/example/__init__.py
from discord_bot.registry import ModuleMetadata

MODULE = ModuleMetadata(
    name="example",  # must match the package name
    description="What the module does",
    version="1.0.0",
    default_enabled=True,
    requires_database=False,
)


async def setup(bot) -> None:  # discord.py extension entry point
    await bot.add_cog(ExampleCog(bot))
```

The registry imports every package in `src/discord_bot/modules/`, validates the
metadata and loads it. A broken module raises at startup instead of being skipped
silently, so mistakes are visible immediately.

Modules can do anything a discord.py extension can do: cogs, command groups,
listeners, tasks and their own services. The only shared pieces are the optional
`ModuleCog` base class (for help grouping) and `bot.db`.

### Module-owned database schema

A module that needs storage declares its own migrations and applies them in `setup`:

```python
# migrations.py
from discord_bot.database import Migration

MIGRATIONS = [
    Migration(1, "CREATE TABLE IF NOT EXISTS example_config (guild_id INTEGER PRIMARY KEY);"),
]
```

```python
async def setup(bot) -> None:
    await bot.db.migrate(MODULE.name, MIGRATIONS)
    await bot.add_cog(ExampleCog(bot))
```

Migrations are recorded per module in `schema_migrations`, applied in version order and
never re-applied. Reloading a module is therefore safe.

### Enable, disable and hot-swap

- At startup: `ENABLED_MODULES` / `DISABLED_MODULES`.
- At runtime: `/module list`, `/module load <name>`, `/module unload <name>`,
  `/module reload <name>` (bot owner only). Commands are re-synced for the current
  guild automatically.

## Add a module

Use the generator:

```bash
python scripts/new_module.py alerts --description "Sends alerts to a channel"
# or, with a migrations.py file:
python scripts/new_module.py alerts --description "Sends alerts" --database
```

Then restart the bot (or run `/module load alerts`) and the module is live.
The generator validates the name, creates `__init__.py`, `cog.py` and optionally
`migrations.py`, and produces code that passes Ruff and the test suite.

To add one manually, create `src/discord_bot/modules/<name>/` with the two exports
shown above; no registration step is needed.

## Docker

```bash
cp .env.example .env   # fill DISCORD_TOKEN
docker compose up -d --build
```

The compose file stores the SQLite database in the `bot-data` volume and restarts the
bot unless it is stopped. The image runs as an unprivileged user and stops cleanly on
SIGTERM.

## Development

```bash
pip install -e ".[dev]"
ruff format .
ruff check .
pytest -q
```

Tests cover settings, module discovery and selection, migrations, repositories,
utilities, the scaffolder and loading every shipped module into a real `commands.Bot`.
CI runs the same checks on Python 3.11, 3.12 and 3.13.

## Security notes

- Never commit `.env`; it is ignored by Git and Docker.
- Allowed mentions are restricted globally: `@everyone` and roles are never pinged.
- Tag content is sent with all mentions disabled.
- Moderation commands check both the invoker's permissions and the role hierarchy,
  including the bot's own highest role.
- Slash commands are guild-only, so nothing leaks into DMs.

## License

MIT
