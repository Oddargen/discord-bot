"""PNG welcome cards rendered with Pillow."""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

CARD_WIDTH = 900
CARD_HEIGHT = 300
_SCALE = 2

TEMPLATES = ("aurora", "sunset", "minimal", "neon")
TEMPLATE_LABELS = {
    "aurora": "Aurora",
    "sunset": "Sunset",
    "minimal": "Minimal",
    "neon": "Neon",
}

_FONT_DIRS = (
    Path("/usr/share/fonts/truetype/dejavu"),
    Path("/usr/share/fonts/dejavu"),
    Path("/usr/share/fonts/TTF"),
)

_PALETTES = {
    "aurora": {
        "top": "#070b18",
        "bottom": "#18224a",
        "card": "#0e1530",
        "edge": "#26325b",
        "text": "#f4f7ff",
        "muted": "#9aa8ca",
        "accent": "#8ea2ff",
        "accent2": "#67e8f9",
        "badge_text": "#0a0f1e",
    },
    "sunset": {
        "top": "#1c0b16",
        "bottom": "#4a1b2e",
        "card": "#24101d",
        "edge": "#5a2b3d",
        "text": "#fff6f8",
        "muted": "#d5a8b7",
        "accent": "#ffb86b",
        "accent2": "#ff6b9d",
        "badge_text": "#24101d",
    },
    "minimal": {
        "top": "#f7f8fc",
        "bottom": "#e8edf7",
        "card": "#ffffff",
        "edge": "#dbe2ef",
        "text": "#172033",
        "muted": "#687089",
        "accent": "#4f46e5",
        "accent2": "#0ea5e9",
        "badge_text": "#ffffff",
    },
    "neon": {
        "top": "#05070f",
        "bottom": "#0d1224",
        "card": "#0b1020",
        "edge": "#1e2a45",
        "text": "#f3f7ff",
        "muted": "#8d9ab8",
        "accent": "#22d3ee",
        "accent2": "#a78bfa",
        "badge_text": "#061018",
    },
}

_EVENT_LABELS = {
    "welcome": "WELCOME",
    "leave": "GOODBYE",
    "boost": "BOOST",
}

_MENTION_RE = re.compile(r"<@!?\d+>")
_ROLE_RE = re.compile(r"<@&\d+>")
_CHANNEL_RE = re.compile(r"<#\d+>")
_CUSTOM_EMOJI_RE = re.compile(r"<a?:([^:>]+):\d+>")
_MARKDOWN_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")


def _p(value: float) -> int:
    return round(value * _SCALE)


def _box(x0: float, y0: float, x1: float, y1: float) -> tuple[int, int, int, int]:
    return (_p(x0), _p(y0), _p(x1), _p(y1))


def _font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    filename = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for directory in _FONT_DIRS:
        path = directory / filename
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size)
            except OSError:
                continue
    return ImageFont.load_default()


def _rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return tuple(int(value[index : index + 2], 16) for index in (0, 2, 4))


def _gradient(top: str, bottom: str) -> Image.Image:
    width, height = CARD_WIDTH * _SCALE, CARD_HEIGHT * _SCALE
    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)
    top_rgb, bottom_rgb = _rgb(top), _rgb(bottom)
    for y in range(height):
        ratio = y / (height - 1)
        color = tuple(
            round(top_rgb[index] + (bottom_rgb[index] - top_rgb[index]) * ratio)
            for index in range(3)
        )
        draw.line((0, y, width, y), fill=color)
    return image


def _fit_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> str:
    if not text:
        return ""
    if draw.textlength(text, font=font) <= max_width:
        return text
    ellipsis = "…"
    while text and draw.textlength(text + ellipsis, font=font) > max_width:
        text = text[:-1]
    return text.rstrip() + ellipsis


def _plain(text: str) -> str:
    return re.sub(r"[*_`~]", "", text).strip()


def _clean_message(text: str, member_name: str) -> str:
    text = _MARKDOWN_LINK_RE.sub(r"\1", text)
    text = _MENTION_RE.sub(lambda _: f"@{member_name}", text)
    text = _ROLE_RE.sub("@role", text)
    text = _CHANNEL_RE.sub("#channel", text)
    text = _CUSTOM_EMOJI_RE.sub(lambda match: f":{match.group(1)}:", text)
    return _plain(text)


def _wrap(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
    max_lines: int,
) -> list[str]:
    words = _plain(text).split()
    if not words:
        return []
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if draw.textlength(candidate, font=font) <= max_width:
            current = candidate
            continue
        if current:
            lines.append(current)
            current = word
        else:
            lines.append(_fit_text(draw, word, font, max_width))
        if len(lines) == max_lines:
            break
    if len(lines) < max_lines and current:
        lines.append(current)
    if len(lines) == max_lines and (current or len(lines[-1]) > 0):
        consumed = sum(len(line.split()) for line in lines[:-1])
        remaining = " ".join(words[consumed:])
        if remaining:
            lines[-1] = _fit_text(draw, remaining, font, max_width)
    return lines[:max_lines]


def _initials(name: str) -> str:
    parts = [part for part in name.split() if part]
    if not parts:
        return "?"
    return "".join(part[0] for part in parts[:2]).upper()


def _avatar(
    avatar: bytes | None, name: str, accent: tuple[int, int, int], size: int
) -> Image.Image:
    if avatar:
        try:
            source = Image.open(BytesIO(avatar)).convert("RGBA")
            source = ImageOps.fit(source, (size, size), method=Image.Resampling.LANCZOS)
            mask = Image.new("L", (size, size), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
            source.putalpha(mask)
            return source
        except (OSError, ValueError):
            pass

    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((0, 0, size - 1, size - 1), fill=(*accent, 255))
    font = _font(size // 3, bold=True)
    label = _initials(name)
    try:
        draw.text(
            (size / 2, size / 2),
            label,
            font=font,
            fill=(255, 255, 255, 255),
            anchor="mm",
        )
    except (TypeError, ValueError):
        draw.text((size / 3, size / 3), label, font=font, fill=(255, 255, 255, 255))
    return image


def render_card(
    *,
    template: str,
    kind: str,
    member_name: str,
    member_tag: str,
    guild_name: str,
    member_count: int,
    message: str,
    avatar: bytes | None = None,
) -> bytes:
    palette = _PALETTES.get(template, _PALETTES["aurora"])
    template = template if template in _PALETTES else "aurora"

    image = _gradient(str(palette["top"]), str(palette["bottom"])).convert("RGBA")
    draw = ImageDraw.Draw(image)

    accent_rgb = _rgb(str(palette["accent"]))
    avatar_size = _p(120)
    avatar_image = _avatar(avatar, member_name, accent_rgb, avatar_size)
    image.paste(avatar_image, (_p(52), _p(90)), avatar_image)
    draw.ellipse(
        _box(50, 88, 50 + 120 + 4, 88 + 120 + 4),
        outline=str(palette["accent"]),
        width=_p(2),
    )

    name_font = _font(_p(34), bold=True)
    tag_font = _font(_p(16))
    message_font = _font(_p(19))
    footer_font = _font(_p(15))
    event_font = _font(_p(12), bold=True)

    name = _fit_text(draw, member_name, name_font, _p(600))
    draw.text((_p(210), _p(68)), name, font=name_font, fill=str(palette["text"]))
    draw.text(
        (_p(212), _p(110)),
        _fit_text(draw, f"@{member_tag}", tag_font, _p(600)),
        font=tag_font,
        fill=str(palette["muted"]),
    )

    draw.rounded_rectangle(_box(212, 148, 254, 151), radius=_p(1), fill=str(palette["accent"]))
    lines = _wrap(draw, _clean_message(message, member_name), message_font, _p(610), 3)
    y = _p(160)
    for line in lines:
        draw.text((_p(212), y), line, font=message_font, fill=str(palette["text"]))
        y += _p(28)

    draw.line(_box(52, 248, 848, 248), fill=str(palette["edge"]), width=_p(1))
    footer = f"{guild_name}  ·  {member_count:,} members"
    draw.text(
        (_p(52), _p(262)),
        _fit_text(draw, footer, footer_font, _p(700)),
        font=footer_font,
        fill=str(palette["muted"]),
    )

    label = _EVENT_LABELS.get(kind, "WELCOME")
    label_width = draw.textlength(label, font=event_font)
    draw.text(
        (_p(848) - int(label_width), _p(36)),
        label,
        font=event_font,
        fill=str(palette["accent"]),
    )

    output = BytesIO()
    image.convert("RGB").resize((CARD_WIDTH, CARD_HEIGHT), Image.Resampling.LANCZOS).save(
        output, format="PNG"
    )
    return output.getvalue()
