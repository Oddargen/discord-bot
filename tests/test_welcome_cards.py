"""Image cards for welcome, leave and boost events."""

from __future__ import annotations

from io import BytesIO

from PIL import Image

from modules.welcome.card import TEMPLATES, render_card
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
