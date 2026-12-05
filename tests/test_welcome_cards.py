"""Image cards for welcome, leave and boost events."""

from __future__ import annotations

from io import BytesIO

from PIL import Image

from modules.welcome.card import TEMPLATES, _clean_message, render_card
from modules.welcome.cog import WelcomeCog
from modules.welcome.migrations import MIGRATIONS
from modules.welcome.repository import WelcomeConfig, WelcomeRepository
from modules.welcome.views import WelcomePanelView


def test_each_template_renders_a_900x300_png() -> None:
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


def test_unknown_template_and_long_text_do_not_crash() -> None:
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


class _Guild:
    id = 1
    member_count = 42


def test_panel_builds_with_saved_template_and_channel() -> None:
    panel = WelcomePanelView(
        None,  # type: ignore[arg-type]
        _Guild(),  # type: ignore[arg-type]
        99,
        {"welcome": "hello", "leave": "bye", "boost": "thanks"},
        template="neon",
        channel_id=123,
        message="hello",
        enabled=True,
    )
    assert panel.template == "neon"
    assert panel.channel_id == 123
    assert "Neon" in panel.build_embed().fields[1].value


class _BrokenAvatar:
    def replace(self, **kwargs):
        return self

    async def read(self) -> bytes:
        raise OSError("avatar unavailable")


class _FakeChannel:
    id = 10
    mention = "#welcome"

    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send(self, content=None, **kwargs) -> None:
        self.sent.append({"content": content, **kwargs})


class _FakeGuild:
    id = 1
    name = "Test Guild"
    member_count = 42

    def __init__(self, channel: _FakeChannel) -> None:
        self.channel = channel

    def get_channel(self, channel_id: int) -> _FakeChannel:
        return self.channel


class _FakeMember:
    id = 7
    name = "Alice"
    display_name = "Alice"
    mention = "@Alice"
    display_avatar = _BrokenAvatar()

    def __init__(self, guild: _FakeGuild) -> None:
        self.guild = guild


async def test_avatar_failure_renders_initials_card() -> None:
    channel = _FakeChannel()
    member = _FakeMember(_FakeGuild(channel))
    config = WelcomeConfig(10, "Welcome {member}!", True, "aurora")
    cog = WelcomeCog.__new__(WelcomeCog)
    await cog._send_message(member, config, "welcome")
    assert channel.sent[0]["file"] is not None
    assert channel.sent[0]["content"] is None


async def test_render_failure_falls_back_to_text(monkeypatch) -> None:
    def broken(**kwargs):
        raise RuntimeError("render failed")

    monkeypatch.setitem(WelcomeCog._send_message.__globals__, "render_card", broken)
    channel = _FakeChannel()
    member = _FakeMember(_FakeGuild(channel))
    config = WelcomeConfig(10, "Welcome {member}!", True, "aurora")
    cog = WelcomeCog.__new__(WelcomeCog)
    await cog._send_message(member, config, "welcome")
    assert channel.sent[0]["content"] == "Welcome @Alice!"
    assert "file" not in channel.sent[0]


def test_raw_discord_mentions_are_cleaned_for_cards() -> None:
    assert _clean_message("Welcome <@1123534156626939945>!", "Yerminator") == "Welcome @Yerminator!"
    assert _clean_message("Ping <@&42> in <#7>", "Yerminator") == "Ping @role in #channel"


class _FakeResponse:
    def __init__(self) -> None:
        self.sent: dict = {}

    async def send_message(self, **kwargs) -> None:
        self.sent = kwargs


class _FakeInteraction:
    def __init__(self, channel: _FakeChannel) -> None:
        self.guild = _FakeGuild(channel)
        self.guild_id = 1
        self.user = _FakeMember(self.guild)
        self.channel = channel
        self.response = _FakeResponse()


async def test_setup_configures_a_card_in_one_step(database) -> None:
    channel = _FakeChannel()
    interaction = _FakeInteraction(channel)
    await database.migrate("welcome", MIGRATIONS)
    cog = WelcomeCog.__new__(WelcomeCog)
    cog.repo = WelcomeRepository(database)
    await WelcomeCog.setup.callback(cog, interaction, "welcome", None, "minimal", None)
    config = await cog.repo.get(1)
    assert config is not None
    assert config.channel_id == 10
    assert config.template == "minimal"
    assert config.enabled is True
    assert interaction.response.sent["file"].filename == "welcome.png"
