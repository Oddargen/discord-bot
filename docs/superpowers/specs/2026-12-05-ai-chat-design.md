# AI chat module design

## Intent

Add a self-contained `ai_chat` module that reproduces the useful behaviour of
the MP2I AI bot on the current modular bot, without the heavy dependencies that
would not fit on the SillyDev free tier (256 MB RAM, 1 GB disk).

The module lets a server administrator enable AI chat in a channel. Members
then mention the bot and receive an answer from Pollinations. Conversations
have persistent memory, optional semantic retrieval, extracted user facts,
model selection and lightweight tools.

## Goals

- Mention-based chat in channels enabled by an administrator.
- `normal` mode: answer in the channel, with channel-scoped memory.
- `thread` mode: each mention starts a thread, with thread-scoped memory.
- Per-server persona, model override and channel configuration.
- SQLite-backed conversation memory and extracted user facts.
- Semantic retrieval through Pollinations embeddings when an API key is set;
  keyword fallback when it is not.
- Native tool calling for safe maths, Discord search and Pillow/xy image
  rendering.
- No `openai`, `fastembed`, `sqlite-vec`, `matplotlib`, `pint` or Tesseract
  dependency. Use `aiohttp`, `aiosqlite`, Pillow and xy already in the project.
- Commands, docs, migrations and tests in the same style as the existing
  modules.

## Non-goals

- Replacing the existing `custom` autoresponder or moderation modules.
- Image OCR, MCP tools, voice, or a web dashboard for the AI.
- Global Discord message search. Search is limited to the current guild and,
  for message history, to a channel the bot can read.
- Cross-server memory. Facts and turns are scoped to the guild that produced
  them.

## Constraints

- The bot must keep running when Pollinations is unavailable or the API key is
  missing. Chat failures must produce a short user-facing error, not a crash.
- A single response must fit Discord's 2,000-character message limit; long
  answers are split into chunks.
- Tool execution must be bounded: at most four tool rounds and one in-flight
  answer per user.
- `POLLINATIONS_API_KEY` is supplied by the operator through the panel or
  `.env`; it is never committed.
- `gen.pollinations.ai/v1` is the primary API and requires a key. Without a key
  the module falls back to the public `text.pollinations.ai/openai` endpoint,
  which supports chat but not the keyed embedding/model-catalogue features.

## Approaches considered

1. **Port MP2I directly.** Reuse its `openai`, `fastembed`, `sqlite-vec`,
   `pint`, `pytesseract` and `matplotlib` stack. Closest to the reference, but
   too large for the host and likely to cause OOM or disk pressure.
2. **Lightweight port (chosen).** Keep the same behaviour and command surface,
   but implement the client with `aiohttp`, memory with `aiosqlite`, semantic
   search with Pollinations embeddings and in-process cosine similarity, maths
   with `ast`, Discord search with discord.py, and visuals with Pillow/xy.
3. **Minimal chat.** Mention + short memory only. Rejected because the user
   explicitly asked to keep the full MP2I behaviour.

## Architecture

```
src/modules/ai_chat/
├── __init__.py          # MODULE metadata and setup()
├── cog.py               # slash commands + on_message listener
├── processor.py         # gate checks, thread routing, prompt/response flow
├── client.py            # Pollinations chat, embeddings, model catalogue
├── memory.py            # SQLite turns, facts, embeddings and retrieval
├── migrations.py        # ai_chat_* tables
├── tools.py             # tool registry and tool-call loop helpers
├── tools_math.py        # safe AST maths evaluator
├── tools_discord.py     # guild/channel/member/role search
├── render.py            # Pillow/xy chart and table rendering
└── config.py            # module defaults and prompt assembly
```

The module is discovered automatically by `registry.discover_modules()`.
`setup()` runs migrations and adds `AIChatCog`. It is enabled by default but
does nothing until an administrator enables a channel.

## Configuration

New environment settings in `src/config.py`:

| Variable | Default | Purpose |
| --- | --- | --- |
| `POLLINATIONS_API_KEY` | empty | Key for `gen.pollinations.ai`; enables catalogue, tools and embeddings |
| `POLLINATIONS_API_URL` | `https://gen.pollinations.ai/v1` | Primary OpenAI-compatible base URL |
| `POLLINATIONS_MODEL` | `openai` | Fallback model when the catalogue is unavailable |
| `POLLINATIONS_EMBEDDING_MODEL` | `openai/text-embedding-3-small` | Embedding model for semantic memory |
| `AI_CHAT_ENABLED` | `true` | Load the module |
| `AI_CHAT_MAX_HISTORY` | `15` | Recent turns kept in context |
| `AI_CHAT_SEMANTIC_MEMORY` | `true` | Use embeddings when a key is present |
| `AI_CHAT_EXTRACT_FACTS` | `true` | Extract durable user facts after a turn |
| `AI_CHAT_TOOLS` | `true` | Offer native tools to the model |
| `AI_CHAT_TIMEOUT` | `60` | Pollinations request timeout in seconds |

Per-guild settings live in the existing `guild_settings` table:

- `ai_chat_persona`: custom system prompt; empty uses the module default.
- `ai_chat_model`: manual model override.

Channel modes live in `ai_chat_channels`:

| Column | Type | Notes |
| --- | --- | --- |
| `guild_id` | INTEGER | Guild scope |
| `channel_id` | INTEGER | Parent text channel |
| `mode` | TEXT | `normal` or `thread` |

## Commands

Top-level group `/ai`:

| Command | Who | Behaviour |
| --- | --- | --- |
| `/ai channel <action> [channel]` | Manage Server | `normal`, `thread`, `off`, `list` |
| `/ai model [model]` | Manage Server | Show or set the guild model override; autocomplete from the catalogue |
| `/ai persona [text]` | Manage Server | Show or set the guild persona; max 1,500 characters |
| `/ai status` | Everyone | Current mode, model, memory count and tool availability |
| `/ai reset` | Manage Server | Clear turns and facts for the current channel/thread scope |
| `/ai tools` | Everyone | List available tools |
| `/ai memory list [limit] [user]` | Everyone | Show recent turns in the current scope |
| `/ai memory clear` | Manage Server | Clear the current scope |
| `/ai memory forget <turn_id>` | Manage Server | Delete one turn |

Commands are guild-only. Configuration commands use
`@app_commands.default_permissions(manage_guild=True)` and raise `UserError`
for expected validation failures.

## Message flow

`on_message` ignores bots, DMs, empty messages and messages without a bot
mention. It then:

1. Resolves the scope:
   - a thread whose parent is in `thread` mode uses `thread:<id>`;
   - a channel in `normal` mode uses `channel:<id>`;
   - a channel in `thread` mode creates a thread and uses `thread:<new id>`.
2. Rejects a second concurrent request from the same user.
3. Shows typing, builds the prompt and retrieves memory.
4. Calls Pollinations, optionally runs tool rounds, and sends the answer.
5. Records the turn and schedules fact extraction and embedding off the hot
   path.

The system prompt is assembled from the guild persona, server context
(name, description, member count, emojis), user facts and tool instructions.
The current user message is prefixed with the display name so multi-user
channels stay readable.

## Pollinations client

`client.py` uses one `aiohttp.ClientSession` per request (the bot is low
volume). It sends:

```json
{
  "model": "...",
  "messages": [...],
  "temperature": 0.7,
  "max_tokens": 1200
}
```

- `Authorization: Bearer <POLLINATIONS_API_KEY>` when a key exists.
- Primary URL: `{POLLINATIONS_API_URL}/chat/completions`.
- Fallback URL: `https://text.pollinations.ai/openai` when no key exists.
- The response content is read from `choices[0].message.content`; `reasoning`
  is ignored.
- Timeout, 401, 429, 5xx and empty answers try the next model in the rotation.
- Errors are logged with the model name; users see a short message such as
  "The AI is unavailable right now. Try again in a moment."

### Model catalogue

When a key is present, `GET {base}/models` is fetched and cached for five
minutes. Models are filtered exactly like the reference:

- `category == "text"` and `/v1/chat/completions` supported;
- not `agent` or `paid_only`;
- pricing has no positive prompt or completion rate;
- health is `healthy`, or `success_rate > 80`;
- tool-capable models sort first, then success rate, request count and id.

The catalogue is capped at six models. A failed refresh keeps the previous
catalogue. A per-guild `/ai model` override wins; otherwise the first
catalogue model is used; with no catalogue, `POLLINATIONS_MODEL` is used.

## Memory

New tables:

```sql
CREATE TABLE ai_chat_turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    turn_id TEXT NOT NULL UNIQUE,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    thread_id INTEGER,
    scope_key TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    user_name TEXT NOT NULL,
    user_content TEXT NOT NULL,
    assistant_content TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_ai_chat_turns_scope ON ai_chat_turns (guild_id, scope_key, id);

CREATE TABLE ai_chat_facts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    fact TEXT NOT NULL,
    source_turn_id TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (guild_id, user_id, fact)
);

CREATE TABLE ai_chat_embeddings (
    turn_id TEXT PRIMARY KEY,
    model TEXT NOT NULL,
    vector TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
```

- `scope_key` is `channel:<id>` or `thread:<id>`.
- Context order: persona/server context, user facts, semantically relevant
  past turns, recent turns, current message.
- `AI_CHAT_MAX_HISTORY` limits recent turns; a character budget keeps the
  payload below 12,000 characters.
- Semantic search embeds the current query through
  `POST {base}/embeddings` using `POLLINATIONS_EMBEDDING_MODEL` (default
  `openai/text-embedding-3-small`). Vectors are stored as JSON and compared
  with cosine similarity in Python. If embeddings fail, keyword search over
  turn text is used.
- Facts are extracted after the reply with a small JSON-only LLM prompt. Only
  durable statements between 10 and 300 characters are stored, at most three
  per turn and ten per user/guild in context.
- Embeddings and facts run in background tasks; a failure never prevents the
  answer from being sent.

## Tools

Native OpenAI tool definitions are sent only when `AI_CHAT_TOOLS` is true and
the selected model advertises tool support. The loop is bounded to four
rounds. Unknown tools return a short error string to the model.

### `safe_eval_math`

AST-based evaluator with numeric constants, `+ - * / // % **`, unary signs and
`abs`, `round`, `sqrt`, `sin`, `cos`, `tan`, `asin`, `acos`, `atan`, `log`,
`log10`, `exp`, `pow`, `floor`, `ceil`. No `eval`, no attribute access, no
imports. Returns a formatted number.

### `discord_search`

Actions:

- `members`: query cached/queried members by name, id or role;
- `channels`: name/type search;
- `roles`: name search, optionally with member counts;
- `threads`: active/archived thread search;
- `history`: last N messages in a specified channel, optionally filtered by a
  query string.

Returns compact JSON. The tool never leaves the current guild.

### `render_visual`

Creates a PNG for `line`, `bar`, `pie` or `table` data:

- line charts use `xy` with a Pillow fallback;
- bar/pie/table use Pillow;
- the result is a temporary file path;
- the processor attaches up to three generated images to the final Discord
  message and removes the files afterwards.

## Error handling and limits

- Missing mention, disabled channel, bot author, DM: silent return.
- Missing API key: public fallback endpoint; catalogue, embeddings and
  tool-calling features that need a key are skipped.
- Pollinations errors: try next model, then send a short error.
- Thread creation failure: log and fall back to the parent channel.
- Discord send failure: log; never retry in a loop.
- One in-flight answer per user; at most four tool rounds; at most three
  attachments.
- All user-visible expected failures use `UserError`.

## Tests

- Migration and repository tests: channel modes, turns, facts, embeddings,
  scope isolation, clearing and forgetting.
- Model filter tests with a small synthetic catalogue (free/paid, healthy,
  agent, non-chat).
- Prompt assembly and mention/thread routing tests.
- Maths evaluator tests (allowed and rejected syntax).
- Fact JSON parsing tests.
- Chunking tests for answers over 2,000 characters.
- Module registration test updates: `ai_chat` in loaded modules, `/ai` group
  children, and `ai_chat_*` tables.
- Tool loop tests with a fake client response, no network.

## Rollout

1. Add the module, migrations, config, docs and tests.
2. Run `ruff`, `pytest` and the project's existing checks.
3. Deploy through the existing SillyDev auto-deploy.
4. Set `POLLINATIONS_API_KEY` in the panel, then use `/ai channel normal` in a
   test channel and mention the bot.

## Open decisions

None. The operator supplies the Pollinations key; without it the module still
works in degraded mode.
