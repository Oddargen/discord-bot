# Welcome Card Editor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Send welcome, leave and boost messages as selectable PNG cards and provide a `/welcome panel` editor with a live preview.

**Architecture:** Add a `card_template` field to the three welcome configs, a Pillow renderer with four palettes, and an ephemeral panel that edits event, template, channel and message. Existing text commands remain as fallbacks.

**Tech Stack:** Python 3.11+, discord.py 2.4+, Pillow 10/11, aiosqlite, pytest, Ruff.

**Spec:** `docs/superpowers/specs/2026-12-05-welcome-card-editor-design.md`

## Global Constraints

- No new dependency; Pillow is already in `requirements.txt`.
- Card size is exactly 900×300 PNG.
- Template names are exactly `aurora`, `sunset`, `minimal`, `neon`; unknown names fall back to `aurora`.
- Existing `/welcome set`, `/welcome leave set` and `/welcome boost set` must keep working.
- Avatar/render failures must fall back to the existing text message.
- All user-facing text is English, matching the rest of the bot.

## Review Focus

- A member with no reachable avatar: the card must still render with initials.
- A very long message or display name: it must be wrapped/truncated inside the 900×300 canvas, never crash or draw outside the card.
- An unknown or corrupted template name: must render Aurora rather than raise.
- A Discord HTTP error while reading the avatar or sending the image: the text fallback must still post.
- Switching event/template in the panel without saving: the preview must reflect the unsaved selection; only “Enregistrer” persists it.

---

### Task 1: Persist the card template

**Files:**
- Modify: `src/modules/welcome/migrations.py`
- Modify: `src/modules/welcome/repository.py`
- Test: `tests/test_repositories.py`

**Interfaces:**
- Consumes: existing `Migration`, `Database`, `WelcomeRepository`.
- Produces: `WelcomeConfig(channel_id: int, message: str, enabled: bool, template: str)`; `WelcomeRepository.set(guild_id, channel_id, message, template="aurora")`, `set_leave(...)`, `set_boost(...)`.

- [ ] **Step 1: Write the failing repository test**

Add to `test_welcome_config`:

```python
assert config.template == "aurora"
await repo.set(1, 44, "hello", template="sunset")
assert (await repo.get(1)).template == "sunset"
await repo.set_leave(1, 45, "bye", template="minimal")
assert (await repo.get_leave(1)).template == "minimal"
await repo.set_boost(1, 46, "thanks", template="neon")
assert (await repo.get_boost(1)).template == "neon"
```

- [ ] **Step 2: Run the test and verify it fails**

Run: `pytest tests/test_repositories.py::test_welcome_config -q`
Expected: FAIL because `WelcomeConfig` has no `template` and `set` has no `template` keyword.

- [ ] **Step 3: Add migration v3 and repository support**

Add a `Migration(version=3, statements=...)` with three statements:

```sql
ALTER TABLE welcome_config ADD COLUMN card_template TEXT NOT NULL DEFAULT 'aurora';
ALTER TABLE welcome_leave_config ADD COLUMN card_template TEXT NOT NULL DEFAULT 'aurora';
ALTER TABLE welcome_boost_config ADD COLUMN card_template TEXT NOT NULL DEFAULT 'aurora';
```

Add `template: str` to `WelcomeConfig`; select `card_template` in `_get`; accept `template: str = "aurora"` in the three public setters; pass it through `_set` and include `card_template` in the insert/update.

- [ ] **Step 4: Run the test and the welcome migration tests**

Run: `pytest tests/test_repositories.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/modules/welcome/migrations.py src/modules/welcome/repository.py tests/test_repositories.py
git commit -m "feat: store welcome card template"
```

---

### Task 2: Render the card templates

**Files:**
- Create: `src/modules/welcome/card.py`
- Test: `tests/test_welcome_cards.py`

**Interfaces:**
- Consumes: Pillow only.
- Produces: `TEMPLATES: tuple[str, ...]`, `TEMPLATE_LABELS: dict[str, str]`, `render_card(*, template: str, kind: str, member_name: str, member_tag: str, guild_name: str, member_count: int, message: str, avatar: bytes | None = None) -> bytes`.

- [ ] **Step 1: Write the failing renderer test**

```python
from modules.welcome.card import TEMPLATES, render_card


def test_each_template_renders_a_900x300_png():
    for template in TEMPLATES:
        data = render_card(
            template=template,
            kind="welcome",
            member_name="Alice",
            member_tag="alice",
            guild_name="Test Guild",
            member_count=1234,
            message="Welcome {member} to **{guild}**!",
            avatar=None,
        )
        assert data.startswith(b"\x89PNG\r\n\x1a\n")
        image = Image.open(BytesIO(data))
        assert image.size == (900, 300)


def test_unknown_template_and_long_text_do_not_crash():
    data = render_card(
        template="does-not-exist",
        kind="leave",
        member_name="A" * 100,
        member_tag="tag",
        guild_name="Guild",
        member_count=1,
        message="word " * 500,
        avatar=b"not an image",
    )
    assert data.startswith(b"\x89PNG")
```

- [ ] **Step 2: Run the test and verify it fails**

Run: `pytest tests/test_welcome_cards.py -q`
Expected: FAIL because `modules.welcome.card` does not exist.

- [ ] **Step 3: Implement `render_card`**

Use a `BytesIO` output. Build a 900×300 RGB image, a rounded card, a template palette, a circular avatar (or initials), the member name/tag, wrapped message, guild/count footer and event badge. Use the same DejaVu font directories and fallback as `modules.stats.chart._font`. Strip simple Markdown (`**`, `__`, `*`, `_`, backticks) before drawing. Wrap to at most 3 lines and truncate with an ellipsis.

- [ ] **Step 4: Run the renderer test**

Run: `pytest tests/test_welcome_cards.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/modules/welcome/card.py tests/test_welcome_cards.py
git commit -m "feat: render welcome card templates"
```

---

### Task 3: Build the interactive panel

**Files:**
- Create: `src/modules/welcome/views.py`
- Modify: `src/modules/welcome/cog.py`
- Test: `tests/test_modules.py`

**Interfaces:**
- Consumes: `WelcomeRepository`, `render_card`, `TEMPLATE_LABELS`, `embeds`.
- Produces: `WelcomePanelView(cog, guild, kind="welcome", template="aurora", channel_id=None, message=..., enabled=False)` with `refresh_embed()`, `preview()`, `save()`, `disable()`; `WelcomeMessageModal(panel)`.

- [ ] **Step 1: Add a failing command-registration assertion**

In `test_new_command_groups_are_registered`, add:

```python
welcome = groups["welcome"]
assert {"set", "disable", "show", "leave", "boost", "panel"} <= {
    child.name for child in welcome.commands
}
```

- [ ] **Step 2: Run the test and verify it fails**

Run: `pytest tests/test_modules.py::test_new_command_groups_are_registered -q`
Expected: FAIL because `panel` is missing.

- [ ] **Step 3: Implement the view and modal**

`WelcomePanelView` is an ephemeral `discord.ui.View(timeout=300)`. It has:
- a `kind` select (`welcome`, `leave`, `boost`);
- a `template` select (`TEMPLATES`);
- a `channel` select (text channels);
- buttons `Modifier le texte` (opens `WelcomeMessageModal`), `Aperçu`, `Enregistrer`, `Désactiver`.

On kind change, load the matching config from the repository and rebuild. The preview calls `cog.render_preview(...)` and sends the PNG as an ephemeral follow-up. Saving calls `cog.save_panel(...)`. The embed shows event, template label, channel, enabled state and current message.

- [ ] **Step 4: Add `/welcome panel` and the cog helpers**

Add a `panel` command to the `welcome` group with Manage Server checks. It loads the current welcome config and sends the panel ephemerally. Add `render_preview`, `save_panel`, `preview_file` helpers using `asyncio.to_thread(render_card, ...)`.

- [ ] **Step 5: Run the module test**

Run: `pytest tests/test_modules.py -q`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add src/modules/welcome/views.py src/modules/welcome/cog.py tests/test_modules.py
git commit -m "feat: add welcome card panel"
```

---

### Task 4: Send cards on member events

**Files:**
- Modify: `src/modules/welcome/cog.py`
- Test: `tests/test_welcome_cards.py`

**Interfaces:**
- Consumes: `render_card`, `WelcomeConfig`.
- Produces: `_send_message(member, config, kind)` sends `discord.File` + embed, or falls back to text.

- [ ] **Step 1: Write the failing fallback test**

Add a fake channel/member test that forces the avatar read to raise `OSError`:

```python
class BrokenAvatar:
    def replace(self, **kwargs):
        return self

    async def read(self) -> bytes:
        raise OSError("avatar unavailable")


class FakeChannel:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send(self, content=None, **kwargs) -> None:
        self.sent.append({"content": content, **kwargs})


class FakeGuild:
    member_count = 42

    def __init__(self, channel: FakeChannel) -> None:
        self.channel = channel

    def get_channel(self, channel_id: int) -> FakeChannel:
        return self.channel


class FakeMember:
    name = "Alice"
    display_name = "Alice"
    mention = "@Alice"
    display_avatar = BrokenAvatar()

    def __init__(self, guild: FakeGuild) -> None:
        self.guild = guild


async def test_avatar_failure_falls_back_to_text():
    channel = FakeChannel()
    member = FakeMember(FakeGuild(channel))
    config = WelcomeConfig(10, "Welcome {member}!", True, "aurora")
    cog = WelcomeCog.__new__(WelcomeCog)
    await cog._send_message(member, config, "welcome")
    assert channel.sent[0]["content"] == "Welcome @Alice!"
    assert "file" not in channel.sent[0]
```

- [ ] **Step 2: Run the test and verify it fails**

Run: `pytest tests/test_welcome_cards.py::test_avatar_failure_falls_back_to_text -q`
Expected: FAIL because `_send_message` tries to build a card without a fallback.

- [ ] **Step 3: Implement card sending**

In `_send_message`, read `config.template`; try `await member.display_avatar.replace(size=256, format="png").read()`; call `await asyncio.to_thread(render_card, ...)`; send `discord.File(BytesIO(data), filename=f"{kind}.png")` with an embed image. On any `discord.HTTPException`, `OSError` or rendering error, log and send the existing rendered text.

- [ ] **Step 4: Run the full test suite**

Run: `pytest -q`
Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add src/modules/welcome/cog.py tests/test_welcome_cards.py
git commit -m "feat: send welcome cards on member events"
```

---

### Task 5: Documentation and deployment

**Files:**
- Modify: `README.md`
- Modify: `docs/superpowers/specs/2026-12-05-welcome-card-editor-design.md` only if the implementation changed a decision.
- Test: full suite.

- [ ] **Step 1: Update the README module table and add a card section**

Document `/welcome panel`, the four templates, the preview and the text fallback. Update the test badge count after the final run.

- [ ] **Step 2: Run verification**

```bash
.venv/bin/pytest -q
.venv/bin/ruff check src tests
.venv/bin/ruff format --check src tests
```

Expected: all green.

- [ ] **Step 3: Commit, push and watch CI**

```bash
git add README.md src/modules/welcome tests/test_welcome_cards.py docs/superpowers
git commit -m "feat: add welcome image cards and editor"
git push origin main
```

Poll the GitHub Actions run and the SillyDev deployment; verify the console loads the welcome module and the panel command is registered.
