# Discord Bot

<p align="center">
  <a href="https://sillydev.co.uk/?ref=badge"><img src="https://sillydev.co.uk/badge/NuAqAqjABkKhWXq97MSTgrqexRB0gVV7VR1cbXKh.svg" alt="bot status"></a>
  <a href="https://github.com/Oddargen/discord-bot/actions/workflows/ci.yml"><img src="https://github.com/Oddargen/discord-bot/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-3776AB?logo=python&amp;logoColor=white" alt="Python 3.11–3.13"></a>
  <a href="https://github.com/Rapptz/discord.py"><img src="https://img.shields.io/badge/discord.py-2.4%2B-5865F2?logo=discord&amp;logoColor=white" alt="discord.py 2.4+"></a>
  <a href="https://github.com/astral-sh/ruff"><img src="https://img.shields.io/badge/lint-ruff-261230" alt="Lint: Ruff"></a>
  <a href="https://github.com/Oddargen/discord-bot/actions/workflows/ci.yml"><img src="https://img.shields.io/badge/tests-235%20passed-3fb950" alt="Tests: 235 passed"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="License: MIT"></a>
  <a href="Dockerfile"><img src="https://img.shields.io/badge/docker-ready-2496ED?logo=docker&amp;logoColor=white" alt="Docker ready"></a>
</p>

<p align="center">
  <a href="https://sillydev.co.uk/deploy?repository=https://github.com/Oddargen/discord-bot&amp;runtime=python"><img src="https://sillydev.co.uk/deploy/button.svg" alt="Deploy to Silly Development" height="24"></a>
</p>

A modular Discord bot built on [discord.py](https://github.com/Rapptz/discord.py).

Every feature is an independent module: one folder with its own slash commands,
its own database tables, its own migrations and its own tests. The core does not
know anything about features, so adding one never means editing the core.

## Highlights

- **Slash commands only**, with guild-scoped sync for instant updates while developing.
- **Auto-discovered modules**: drop a package in `src/modules/` and it loads.
- **Enable, disable and hot-swap modules** from Discord (`/module load|unload|reload`).
- **SQLite persistence** with per-module migrations applied at load time.
- **Consistent UX**: shared embeds, centralized error handling, English-only code and docs.
- **Support desk**: ticket forms, private channels, claims, HTML transcripts and staff stats.
- **Automod**: anti-spam, invite, link, mention and caps filters with role/channel exemptions.
- **Lockdown**: `/lock-channel` and `/lock-server` restrict talking to administrators.
- **Growth tracking**: periodic member snapshots, PNG charts and invite attribution.
- **Voice utilities**: join-to-create temporary voice channels with automatic cleanup.
- **Custom replies**: per-server custom commands and message autoresponders.
- **Production ready**: Docker image, structured logging, graceful shutdown on SIGTERM.
- **Tooling included**: pytest suite, Ruff, GitHub Actions CI and a module scaffolder.

## Included modules

| Module | Commands | Description |
| --- | --- | --- |
| `meta` | `/ping` `/uptime` `/about` `/help` | Bot information and help grouped by module |
| `moderation` | `/purge` `/kick` `/ban` `/unban` `/timeout` `/untimeout` `/warn` `/warnings` `/clearwarnings` `/modlog` `/case view\|history\|reason` `/lock-channel` `/unlock-channel` `/lock-server` `/unlock-server` `/slowmode` `/nick` | Moderation with warnings, case history, channel controls and restorable lockdowns |
| `automod` | `/automod status\|enable\|disable\|config\|raid\|log` `/automod exempt channel\|role` | Spam, invite, link, mention and caps filters with per-channel/role exemptions |
| `tags` | `/tag create` `/tag get` `/tag list` `/tag info` `/tag delete` | Reusable snippets stored per server |
| `welcome` | `/welcome setup` `/welcome panel` `/welcome set\|disable\|show` `/welcome leave set\|disable\|show` `/welcome boost set\|disable\|show` | Welcome, leave and boost image cards with a guided editor |
| `admin` | `/module list` `/module load` `/module unload` `/module reload` `/sync` | Owner-only runtime module management |
| `monitor` | `/monitor` | Live CPU, RAM, disk and network dashboard from the SillyDev console websocket |
| `ai_chat` | `/ai channel` `/ai model` `/ai persona` `/ai status` `/ai summary` `/ai reset` `/ai tools` `/ai memory list\|facts\|clear\|forget\|forgetfact` `/ai knowledge scan\|add\|list\|forget\|clear` | Pollinations chat with normal/thread channels, streamed replies, summaries, reminders, facts, semantic memory, knowledge and 16 tools |
| `config` | `/config show` `/config logs` `/config tickets` `/config github` `/config stats` | Guided panel for logs, tickets, GitHub and stats settings |
| `logs` | `/logs channel` `/logs disable` `/logs status` `/logs webhook set\|disable\|status\|test` | Private activity log plus optional console webhook (owner only) |
| `stats` | `/stats server` `/stats growth` `/stats user` `/stats channel` `/stats invites` `/stats topinvites` `/stats voice` | Server, member and channel information, growth charts, invite attribution and live voice activity |
| `tickets` | `/ticket panel` `/ticket close` `/ticket claim` `/ticket add` `/ticket remove` `/ticket stats` `/ticket form add\|remove\|list\|clear` | Ticket forms, private channels, claims, HTML transcripts and staff statistics |
| `tempvoice` | `/tempvoice setup` `/tempvoice disable` `/tempvoice status` `/tempvoice rename` | Join-to-create temporary voice channels, deleted when empty |
| `custom` | `/customcommand add\|remove\|list\|prefix` `/autoresponder add\|remove\|list` | Per-server custom commands and automatic message replies |
| `github` | `/github channel` `/github add` `/github remove` `/github list` `/github status` `/github webhook register\|browse\|list\|remove` | Webhook-driven feed for releases, issues, comments, pull requests and commits |
| `extras` | `/autorole` `/leveling` `/utility` `/embed create` `/suggestion` `/reminder` `/reactionrole` `/giveaway` | Autorole, XP levels, information commands, embeds, suggestions, reminders, reaction roles and giveaways |

## Welcome cards

The fastest setup is `/welcome setup`: it uses the current channel, the
default message and the Aurora theme, then shows a preview. All four options
are optional, so `/welcome setup` alone is enough to turn welcome cards on.

`/welcome panel` opens the full editor for arrival, departure and boost
messages. Pick the event, one of four colour themes, and the destination
channel, then edit the message and press **Aperçu** before **Enregistrer**.
The panel is limited to members with **Manage Server**.

| Template | Style |
| --- | --- |
| `Aurora` | Deep blue/violet gradient |
| `Sunset` | Warm orange/pink gradient |
| `Minimal` | Light background, dark text |
| `Neon` | Near-black background, cyan/violet accents |

Cards are 900×300 PNGs generated locally with Pillow. They use one clean
full-bleed layout: circular avatar, display name, message, a small event label
and a discreet footer with the server name and member count. If the avatar
cannot be downloaded, the card uses the member's initials. If rendering or
upload fails, the bot falls back to the previous text message.

Messages support `{member}`, `{user}`, `{guild}` and `{count}`. The older
`/welcome set`, `/welcome leave set` and `/welcome boost set` commands still
work and keep the selected card template.

## Project layout

```text
.
├── src/
│   ├── main.py              # python -m main
│   ├── bot.py               # Bot subclass: module loading, command sync, lifecycle
│   ├── config.py            # Typed settings from environment / .env
│   ├── database.py          # aiosqlite wrapper + per-module migrations
│   ├── registry.py          # Module discovery and selection
│   ├── handlers.py          # Global slash-command error handling
│   ├── cog.py               # ModuleCog base class
│   ├── scaffold.py          # Module generator
│   ├── log_setup.py         # Logging configuration
│   ├── version.py           # Package version
│   ├── ui/embeds.py         # Shared embed styles
│   ├── utils/               # Duration parsing, templates, truncation
│   └── modules/
│       ├── meta/
│       ├── moderation/
│       ├── automod/
│       ├── tags/
│       ├── welcome/
│       ├── monitor/
│       ├── config/
│       ├── extras/
│       ├── logs/
│       ├── stats/
│       ├── tickets/
│       ├── github/
│       └── admin/
├── tests/
├── scripts/new_module.py    # Thin wrapper around scaffold
├── Dockerfile
└── pyproject.toml
```

## Quick start

### 1. Create the Discord application

1. Open <https://discord.com/developers/applications> and create an application.
2. In **Bot**, copy the token and reset it if it was ever shared.
3. Still in **Bot**, enable **Message Content Intent** (needed for mention prefix commands).
   **Server Members Intent** is optional: enable it if you want the `welcome` module's
   join/leave/boost messages, invite attribution and raid watch. The bot reads the
   application flags and requests only the intents you have enabled, so no extra
   configuration is needed.
4. In **OAuth2 > URL Generator**, select the `bot` and `applications.commands` scopes and
   grant at least: View Channels, Send Messages, Embed Links, Read Message History,
   Manage Messages, Manage Channels, Manage Nicknames, Kick Members, Ban Members,
   Moderate Members and Manage Server.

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
python -m main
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
| `LOG_FILE` | `logs/bot.log` | Rotating log file; set empty to disable |
| `LOG_WEBHOOK_URL` | empty | Discord webhook that receives console logs |
| `ENABLED_MODULES` | empty | Allowlist; empty enables every module that is enabled by default |
| `DISABLED_MODULES` | empty | Denylist; always wins over the allowlist |
| `BOT_ACTIVITY` | empty | Custom status text |
| `SYNC_COMMANDS` | `true` | Synchronise slash commands on startup |

`ENABLED_MODULES` and `DISABLED_MODULES` accept names separated by commas or semicolons.

### Bot logs

Logging has three outputs:

- **Console** — always on, using `LOG_LEVEL`.
- **File** — `logs/bot.log` by default, rotating at 5 MB with three backups.
- **Discord webhook** — optional. Set `LOG_WEBHOOK_URL` at startup, or run
  `/logs webhook set` as the bot owner and paste the webhook URL into the modal.
  `/logs webhook status`, `/logs webhook test` and `/logs webhook disable` manage it.

The webhook handler batches records and runs on a background thread, so a slow
or rate-limited webhook never blocks the event loop. Webhook tokens are redacted
from log messages and the status command only shows the webhook id.

Useful lines to look for when troubleshooting:

- `Command start /...` and `Command ok /... duration=...` for every slash command,
  including the user, guild and channel IDs.
- `Command rejected`, `Command missing bot permissions` and `Unhandled error in /...`
  when a command fails, with the same context and a duration.
- `Loaded module`, `Startup complete`, `Joined guild` and `Guilds:` during startup.
- `Pollinations chat ok`, `AI chat done` and `AI tool` for AI requests and tools.
- `Ticket opened`, `Ticket closed`, `Sent welcome card`, `Automod action` and
  `Moderation case` for feature activity.
- `Slow SQL read/write` above 100 ms and `SQLite transaction rolled back` for
  database problems.

Set `LOG_LEVEL=DEBUG` to add command options, component/modal custom IDs, GitHub
poll cycles, stats snapshots, AI candidates and card render timings. Debug lines
can be verbose, so keep `INFO` on the production server unless you are investigating
a specific issue.

### Discord activity log

The `logs` module sends server events to the channel set with `/logs channel`.
It covers message edits/deletes and bulk deletes, joins/leaves, nicknames, roles,
timeouts, bans/unbans with audit-log moderator and reason, channel/thread/role
changes, voice joins/moves/mute states, server updates, invites, emojis, stickers,
scheduled events, webhook changes, and selected audit-log actions. The activity
log channel is excluded from its own message and channel events.


## Monitoring

The `monitor` module serves a small live dashboard for the host's resources:
CPU, memory, disk, network and uptime, with charts updated through SSE.

- Open `http://<server-ip>:<port>/` where `<port>` is `MONITOR_PORT`, else the
  panel's `SERVER_PORT`, else `6624` (the server allocation).
- `/monitor` posts the link and the current values in Discord.

### Data sources

1. **SillyDev console websocket (preferred).** Set `SILLYDEV_API_KEY` (a panel
   API key with access to this server) and `SILLYDEV_SERVER` (the 8-character
   server id). The bot calls `GET /servers/{id}/websocket`, authenticates with
   the short-lived token, polls `send stats` and refreshes the token when the
   node announces it is expiring.
2. **Local fallback.** Without a key, or if the panel rejects it, the module
   reads the container's cgroup and `/proc` files. The dashboard shows the
   source and any panel error in a banner.

### Protecting the page

Set `MONITOR_TOKEN` to require `?token=<value>` on every URL except
`/healthz`. The dashboard's own links keep the token automatically.

### Settings

| Variable | Default | Description |
| --- | --- | --- |
| `SILLYDEV_API_KEY` | empty | Panel API key; enables the websocket source |
| `SILLYDEV_SERVER` | empty | Server id for the websocket source |
| `SILLYDEV_PANEL_URL` | `https://sillydev.co.uk/panel/api/client` | Panel API base |
| `MONITOR_ENABLED` | `true` | Start the dashboard |
| `MONITOR_HOST` | `0.0.0.0` | Bind address |
| `MONITOR_PORT` | `SERVER_PORT` or `6624` | Dashboard port |
| `MONITOR_INTERVAL` | `5` | Seconds between stats polls |
| `MONITOR_HISTORY` | `720` | Samples kept in memory |
| `MONITOR_TOKEN` | empty | Optional URL token |
| `MONITOR_PUBLIC_URL` | empty | Link shown by `/monitor` |
| `MONITOR_CPU_LIMIT` | `25` | CPU limit drawn on the chart |

Never commit `SILLYDEV_API_KEY`; keep it in `.env` or the panel's environment.

## AI chat

Enable a channel with `/ai channel normal` (reply in the channel) or
`/ai channel thread` (one thread per mention). Members then mention the bot.
`/ai persona` sets the server prompt; `/ai model` opens a dropdown of the
free, healthy chat models currently offered by Pollinations, while
`/ai model <id>` sets one directly. `/ai status` shows the active configuration
and `/ai reset` clears the current
conversation. The module keeps recent turns and extracted user facts in SQLite;
with `POLLINATIONS_API_KEY` it also stores embeddings for semantic retrieval.
`/ai memory list` shows recent turns and `/ai memory forget <id>` deletes one.
`/ai memory facts` lists remembered facts and `/ai memory forgetfact <id>`
deletes one. `/ai summary` saves a compact summary that is injected into later
prompts. `/ai knowledge scan` indexes pinned messages and the channel topic;
`/ai knowledge add` stores a FAQ or rule; `/ai knowledge list` and
`/ai knowledge clear` manage the index. Knowledge entries are retrieved with
embeddings when a Pollinations key is configured, or with keyword matching
otherwise.

Replies are streamed and the bot edits its message as tokens arrive. A
per-user cooldown (`AI_CHAT_COOLDOWN`, default five seconds) protects the free
SillyDev allocation from bursts.

The tools available to the model are:

- `safe_eval_math` and `render_visual` (line, bar, pie and table PNGs)
- `discord_search` (members, channels, roles, threads and channel history)
- `web_search` when `TAVILY_API_KEY` or `BRAVE_SEARCH_API_KEY` is set
- `time_now`, `weather` (Open-Meteo) and `wikipedia`
- `read_url` for public pages, with private-network and redirect protections
- `reminder` to create, list or cancel personal reminders in the current channel
- `server_stats`, `ticket_lookup`, `member_info`, `tag_lookup` and
  `custom_command_lookup` for read-only server data
- `github_lookup` for public repositories, issues, pull requests and files;
  `GITHUB_TOKEN` raises the API rate limit
- `thread_summary`

Reminders are stored in `ai_chat_reminders` and delivered by a background task
every 30 seconds, even after a restart. The model should call `time_now` before
creating one so the ISO timestamp includes the right timezone.

| Variable | Default | Description |
| --- | --- | --- |
| `POLLINATIONS_API_KEY` | empty | Key for the keyed Pollinations API; enables catalogue, tools and embeddings |
| `POLLINATIONS_API_URL` | `https://gen.pollinations.ai/v1` | OpenAI-compatible base URL |
| `POLLINATIONS_MODEL` | `openai` | Fallback model |
| `POLLINATIONS_EMBEDDING_MODEL` | `openai/text-embedding-3-small` | Embedding model |
| `AI_CHAT_ENABLED` | `true` | Enable the module |
| `AI_CHAT_MAX_HISTORY` | `15` | Recent turns in the prompt |
| `AI_CHAT_SEMANTIC_MEMORY` | `true` | Use embeddings when a key exists |
| `AI_CHAT_EXTRACT_FACTS` | `true` | Extract durable user facts |
| `AI_CHAT_TOOLS` | `true` | Offer native tools |
| `AI_CHAT_STREAMING` | `true` | Edit the reply as tokens arrive |
| `AI_CHAT_COOLDOWN` | `5` | Per-user cooldown in seconds |
| `AI_CHAT_TIMEOUT` | `60` | Pollinations request timeout |
| `AI_CHAT_TEMPERATURE` | `0.7` | Sampling temperature |
| `TAVILY_API_KEY` | empty | Enables the `web_search` tool through Tavily |
| `BRAVE_SEARCH_API_KEY` | empty | Enables `web_search` through Brave |

Never commit `POLLINATIONS_API_KEY`; keep it in `.env` or the panel's environment.


## Server settings

`/config` opens an ephemeral panel (Manage Server required). Pick a section,
then the channel or role; every change is saved immediately in the shared
`guild_settings` table and read by the other modules.

| Section | Keys | Used by |
| --- | --- | --- |
| Logs | `log_channel_id` | `logs` |
| Tickets | `ticket_category_id`, `ticket_support_role_id`, `ticket_log_channel_id` | `tickets` |
| GitHub | `github_channel_id`, `github_repos` | `github` |
| Stats | `stats_channel_id` | `stats` counter |

The `logs` module needs the **Server Members Intent** for join and leave
events; enable it in the Discord developer portal if you want them. Message,
channel, role, thread and voice events work without it.

## Automod and raid mode

`/automod` is disabled per server until `/automod enable`. It can delete spam,
Discord invites, other links, mass mentions and excessive caps. Configure the
filters and limits with `/automod config`; `/automod log #channel` records every
action. Channels and roles can be exempted with `/automod exempt channel` and
`/automod exempt role`; members with Manage Messages or Administrator are always
exempt.

`/automod raid on` enables automod, tightens spam/mention/caps limits and logs
joins from accounts younger than seven days. It does not auto-kick: review the
raid-watch alerts and use `/lock-server` if the server needs to be silenced.

## Moderation cases and lockdowns

Every kick, ban, timeout, warning and channel action gets a per-server case
number. `/case view` shows one case, `/case history` lists recent cases and
`/case reason` edits the reason (and the linked warning). Warnings display their
case number.

`/lock-channel` denies Send Messages to everyone except administrators in one
channel; `/unlock-channel` restores the previous overwrites. `/lock-server` does
the same for every text channel and `/unlock-server` restores the snapshots.
The snapshots are stored in SQLite, so an unlock still works after a restart.

## Tickets

1. Run `/ticket panel` in the support channel (Manage Server required).
2. In `/config` → Tickets, set the category, the support role and the
   transcript channel.
3. Members click **Open a ticket** and get a private channel; a member can
   only have one open ticket at a time.
4. Staff use **Claim** or `/ticket claim`, and `/ticket add` /
   `/ticket remove` to invite or remove someone.
5. **Close** (or `/ticket close`) writes `ticket-0001.txt` to the transcript
   channel and deletes the ticket channel after 5 seconds.

## GitHub feed

The feed posts releases, new issues, comments on issues and pull requests, pull
request activity, reviews and pushes. Two steps set it up.

1. In `/config` → GitHub, pick a notification channel and list repositories as
   `owner/repo`, separated by commas (or use `/github add`).
2. Let GitHub push events (instant, no API quota) with `/github webhook
   register`, or let the bot poll (works anywhere, up to five minutes late).
   `/github status` shows which mode is active.

### Webhooks

Three variables, then the bot can register the webhook for you:

```dotenv
GITHUB_WEBHOOK_PORT=8080
GITHUB_WEBHOOK_PUBLIC_URL=https://bot.example.com
GITHUB_TOKEN=<a token that can manage webhooks>
```

The token must be allowed to write webhooks: on a classic token add the
`admin:repo_hook` scope; on a fine-grained token set **Repository permissions →
Webhooks: Read and write** and make sure the repository is in the token's
*Selected repositories* list.

A fine-grained token created under an organisation also needs that organisation
to approve it. While its page says *waiting admin approval*, the token reads
nothing and GitHub answers `403 Resource not accessible by personal access
token`, permission boxes ticked or not. `/github webhook register` checks whether
the token can read the repository before blaming a permission, so the error says
which of the two it is.

`GITHUB_WEBHOOK_PUBLIC_URL` is the address GitHub can reach, without the path:
the receiver listens on `POST /github/webhook`, so the URL handed to GitHub is
`https://bot.example.com/github/webhook`. `GITHUB_WEBHOOK_HOST` defaults to
`0.0.0.0`; use `127.0.0.1` behind a reverse proxy. Behind Docker, publish the
port (see [Docker](#docker)).

Then, in the server:

```
/github webhook register owner/repo
```

The bot generates a 32-byte secret, creates the hook through the GitHub API with
every event it understands — releases, issues, issue comments, pull requests,
pull request reviews and pushes — stores the secret next to the repository and
starts accepting deliveries signed with it. Nothing is copied by hand: the
secret never leaves the bot and GitHub.

To register several repositories at once, list them first:

```
/github webhook browse Oddargen
```

The panel shows that owner's repositories, most recently pushed first, marking the
ones already tracked, private or archived. Tick as many as you want, page through
with ◀ ▶ (25 per page) and press **Register**: each ticked repository gets its own
secret and hook in one go, up to 50 at a time. A repository whose hook already
points at the current URL is left untouched, so pressing Register twice rotates
nothing, and a repository that already has a hook is added to the tracked list
without being disturbed. Per-repository failures are listed together, so one
repository the token cannot reach does not undo the others.

The owner defaults to the owner of the first tracked repository, so `browse` on its
own usually suffices. Listing private repositories needs a token that can read
them, and the panel only offers what the token can see.

- `/github webhook list` shows every registered hook and flags the ones whose URL
  no longer matches `GITHUB_WEBHOOK_PUBLIC_URL` (after a domain change, register
  them again).
- `/github webhook remove owner/repo` deletes the hook on GitHub and forgets its
  secret. Without a token it only forgets it locally and asks you to delete the
  hook by hand.
- Registering an already registered repository updates the hook in place with a
  fresh secret, so the old secret stops working immediately. A hook deleted on
  GitHub is recreated on the next registration.

Registering also adds the repository to the server's tracked list. A hook is per
repository, not per server: several servers tracking the same repository share
one hook, and each receives the events for the repositories it tracks,
`/github remove` only stops the local notifications and leaves the hook alone.

A delivery is accepted only if its `X-Hub-Signature-256` matches one of the
registered secrets, so anything unsigned or wrongly signed gets 401. Every secret
is compared, so the response time does not say which one matched. If you cannot
give the token those permissions, set `GITHUB_WEBHOOK_SECRET` and add the webhook
by hand instead: that secret is accepted in addition to the registered ones.

Without `GITHUB_WEBHOOK_PORT` the receiver stays off and the bot polls instead.
GitHub does not redeliver a failed delivery, and a delivery that takes more than
ten seconds counts as failed, so the handler only writes the event to SQLite and
answers at once.

A single worker posts the queue every five seconds, grouping events per channel
into messages of up to ten embeds. That keeps a busy repository from hitting
Discord's per-channel rate limit, and a redelivery of the same event is ignored
because `X-GitHub-Delivery` is part of the primary key.

### Polling

Without `GITHUB_WEBHOOK_PORT` the bot polls `/repos/{owner}/{repo}/events` every
five minutes and sends `If-None-Match`, so an unchanged repository does not
count against the API quota. The first poll records the existing events
silently, so the channel is not flooded.

That endpoint is not real-time (30 seconds to 6 hours of latency) and truncates
some payloads, which is why webhooks are the default choice. Set `GITHUB_TOKEN`
in `.env` to raise the API limit; public repositories work without it.

## How modules work

A module is a Python package under `src/modules/` that exports two things:

```python
# src/modules/example/__init__.py
from registry import ModuleMetadata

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

The registry imports every package in `src/modules/`, validates the
metadata and loads it. A broken module raises at startup instead of being skipped
silently, so mistakes are visible immediately.

Modules can do anything a discord.py extension can do: cogs, command groups,
listeners, tasks and their own services. The only shared pieces are the optional
`ModuleCog` base class (for help grouping) and `bot.db`.

### Module-owned database schema

A module that needs storage declares its own migrations and applies them in `setup`:

```python
# migrations.py
from database import Migration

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

To add one manually, create `src/modules/<name>/` with the two exports
shown above; no registration step is needed.

## Docker

```bash
cp .env.example .env   # fill DISCORD_TOKEN
docker compose up -d --build
```

The compose file stores the SQLite database in the `bot-data` volume and restarts the
bot unless it is stopped. The image runs as an unprivileged user and stops cleanly on
SIGTERM. To receive GitHub webhooks, uncomment the `ports` entry so the published
port matches `GITHUB_WEBHOOK_PORT`.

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
