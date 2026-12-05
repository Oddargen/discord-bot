"""PNG welcome cards rendered with Pillow."""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

CARD_WIDTH = 900
CARD_HEIGHT = 300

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
        "top": "#0b1026",
        "bottom": "#202a58",
        "card": "#101731",
        "edge": "#2a3765",
        "text": "#f3f6ff",
        "muted": "#9aa6c8",
        "accent": "#93a4ff",
        "accent2": "#67e8f9",
        "badge_text": "#10131d",
    },
    "sunset": {
        "top": "#2a1024",
        "bottom": "#5a2338",
        "card": "#2b1524",
        "edge": "#6b3045",
        "text": "#fff5f7",
        "muted": "#d3a4b3",
        "accent": "#ffb86b",
        "accent2": "#ff6b9d",
        "badge_text": "#2a1024",
    },
    "minimal": {
        "top": "#eef1f8",
        "bottom": "#dde3f0",
        "card": "#ffffff",
        "edge": "#d5dbea",
        "text": "#1b2233",
        "muted": "#687089",
        "accent": "#4f46e5",
        "accent2": "#0ea5e9",
        "badge_text": "#ffffff",
    },
    "neon": {
        "top": "#080a12",
        "bottom": "#101526",
        "card": "#0d1220",
        "edge": "#24324d",
        "text": "#f3f7ff",
        "muted": "#8d9ab8",
        "accent": "#22d3ee",
        "accent2": "#a78bfa",
        "badge_text": "#071018",
    },
}

_EVENT_LABELS = {
    "welcome": "WELCOME",
    "leave": "GOODBYE",
    "boost": "BOOST",
}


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
    image = Image.new("RGB", (CARD_WIDTH, CARD_HEIGHT))
    draw = ImageDraw.Draw(image)
    top_rgb, bottom_rgb = _rgb(top), _rgb(bottom)
    for y in range(CARD_HEIGHT):
        ratio = y / (CARD_HEIGHT - 1)
        color = tuple(
            round(top_rgb[index] + (bottom_rgb[index] - top_rgb[index]) * ratio)
            for index in range(3)
        )
        draw.line((0, y, CARD_WIDTH, y), fill=color)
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


def _decorate(
    draw: ImageDraw.ImageDraw,
    template: str,
    palette: dict[str, str | bool],
) -> None:
    accent = str(palette["accent"])
    accent2 = str(palette["accent2"])
    if template == "aurora":
        draw.ellipse((640, -120, 1000, 240), fill=accent)
        draw.ellipse((740, -40, 980, 200), fill=accent2)
        draw.arc((560, 10, 920, 370), 190, 330, fill=accent2, width=3)
    elif template == "sunset":
        draw.ellipse((690, -80, 940, 170), fill=accent)
        draw.arc((620, 20, 1000, 400), 200, 340, fill=accent2, width=4)
        draw.arc((650, 60, 960, 370), 200, 340, fill=accent2, width=2)
    elif template == "minimal":
        for x in range(610, 900, 34):
            draw.line((x, 24, x, 276), fill=str(palette["edge"]), width=1)
        draw.ellipse((760, 70, 840, 150), outline=accent, width=3)
    else:
        for x in range(600, 900, 28):
            draw.line((x, 24, x, 276), fill=str(palette["edge"]), width=1)
        for y in range(30, 280, 28):
            draw.line((600, y, 876, y), fill=str(palette["edge"]), width=1)
        draw.line((620, 220, 860, 60), fill=accent, width=3)
        draw.line((650, 250, 890, 90), fill=accent2, width=2)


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

    image = _gradient(str(palette["top"]), str(palette["bottom"]))
    draw = ImageDraw.Draw(image)
    _decorate(draw, template, palette)

    card = (24, 24, CARD_WIDTH - 24, CARD_HEIGHT - 24)
    draw.rounded_rectangle(
        card,
        radius=30,
        fill=str(palette["card"]),
        outline=str(palette["edge"]),
        width=2,
    )

    accent_rgb = _rgb(str(palette["accent"]))
    avatar_size = 144
    avatar_image = _avatar(avatar, member_name, accent_rgb, avatar_size)
    image.paste(avatar_image, (66, 78), avatar_image)
    draw.ellipse(
        (64, 76, 64 + avatar_size + 4, 76 + avatar_size + 4),
        outline=str(palette["accent"]),
        width=4,
    )

    name_font = _font(34, bold=True)
    tag_font = _font(18)
    message_font = _font(20)
    footer_font = _font(17)
    badge_font = _font(15, bold=True)

    name = _fit_text(draw, member_name, name_font, 500)
    draw.text((246, 66), name, font=name_font, fill=str(palette["text"]))
    draw.text(
        (248, 112),
        _fit_text(draw, f"@{member_tag}", tag_font, 480),
        font=tag_font,
        fill=str(palette["muted"]),
    )

    draw.rounded_rectangle((246, 154, 251, 236), radius=3, fill=str(palette["accent"]))
    lines = _wrap(draw, message, message_font, 560, 3)
    y = 152
    for line in lines:
        draw.text((266, y), line, font=message_font, fill=str(palette["text"]))
        y += 28

    footer = f"{guild_name}  ·  {member_count:,} members"
    draw.text(
        (66, 252),
        _fit_text(draw, footer, footer_font, 650),
        font=footer_font,
        fill=str(palette["muted"]),
    )

    label = _EVENT_LABELS.get(kind, "WELCOME")
    badge_width = int(draw.textlength(label, font=badge_font)) + 30
    badge_left = CARD_WIDTH - 54 - badge_width
    draw.rounded_rectangle(
        (badge_left, 52, CARD_WIDTH - 54, 86),
        radius=17,
        fill=str(palette["accent"]),
    )
    draw.text(
        (badge_left + 15, 61),
        label,
        font=badge_font,
        fill=str(palette["badge_text"]),
    )

    output = BytesIO()
    image.convert("RGB").save(output, format="PNG")
    return output.getvalue()
