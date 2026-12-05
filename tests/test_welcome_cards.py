"""Image cards for welcome, leave and boost events."""

from __future__ import annotations

from io import BytesIO

from PIL import Image

from modules.welcome.card import TEMPLATES, render_card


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
