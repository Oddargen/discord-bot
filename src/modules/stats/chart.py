"""Small dependency-light PNG charts for the stats module."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from modules.stats.repository import Snapshot

BACKGROUND = "#0b0d17"
PANEL = "#12162a"
GRID = "#252b49"
TEXT = "#e6e8f0"
MUTED = "#8993b8"
ACCENT = "#7c8cff"
ACCENT_SOFT = "#5865f2"

_FONT_DIRS = (
    Path("/usr/share/fonts/truetype/dejavu"),
    Path("/usr/share/fonts/dejavu"),
    Path("/usr/share/fonts/TTF"),
)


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


def _text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    *,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: str,
    anchor: str | None = None,
) -> None:
    try:
        draw.text(xy, text, font=font, fill=fill, anchor=anchor)
    except (TypeError, ValueError):
        draw.text(xy, text, font=font, fill=fill)


def _date(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return value[:10]
    return parsed.strftime("%d %b")


def render_growth(snapshots: Sequence[Snapshot], guild_name: str) -> bytes:
    if len(snapshots) < 2:
        raise ValueError("At least two snapshots are required")

    width, height = 900, 420
    left, right, top, bottom = 76, 34, 92, 54
    plot_width = width - left - right
    plot_height = height - top - bottom
    values = [snapshot.members for snapshot in snapshots]
    low = min(values)
    high = max(values)
    if low == high:
        high += 1
        low = max(0, low - 1)
    padding = max(1, int((high - low) * 0.12))
    low = max(0, low - padding)
    high += padding

    image = Image.new("RGB", (width, height), BACKGROUND)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        (left - 14, top - 14, width - right + 14, height - bottom + 14),
        radius=18,
        fill=PANEL,
    )

    title_font = _font(24, bold=True)
    subtitle_font = _font(13)
    small_font = _font(11)
    value_font = _font(13, bold=True)

    _text(draw, (left, 22), "Member growth", font=title_font, fill=TEXT)
    subtitle = f"{guild_name[:64]} · {len(snapshots)} snapshots"
    _text(draw, (left, 56), subtitle, font=subtitle_font, fill=MUTED)

    for index in range(5):
        ratio = index / 4
        value = int(low + (high - low) * ratio)
        y = top + plot_height - int(plot_height * ratio)
        draw.line((left, y, width - right, y), fill=GRID, width=1)
        _text(draw, (left - 12, y), f"{value:,}", font=small_font, fill=MUTED, anchor="rm")

    points: list[tuple[int, int]] = []
    for index, snapshot in enumerate(snapshots):
        x = left + int(plot_width * index / (len(snapshots) - 1))
        y = top + plot_height - int(plot_height * (snapshot.members - low) / (high - low))
        points.append((x, y))

    area = [*points, (points[-1][0], top + plot_height), (points[0][0], top + plot_height)]
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    overlay_draw = ImageDraw.Draw(overlay)
    overlay_draw.polygon(area, fill=(88, 101, 242, 55))
    image = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(image)
    draw.line(points, fill=ACCENT, width=3, joint="curve")
    for x, y in points:
        draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill=ACCENT_SOFT, outline=TEXT, width=1)

    label_indexes = sorted({0, len(snapshots) // 2, len(snapshots) - 1})
    for index in label_indexes:
        x = points[index][0]
        label = _date(snapshots[index].captured_at)
        _text(draw, (x, height - bottom + 18), label, font=small_font, fill=MUTED, anchor="mm")

    badge = f"{values[-1]:,} members"
    box = draw.textbbox((0, 0), badge, font=value_font)
    badge_width = box[2] - box[0] + 22
    badge_height = box[3] - box[1] + 14
    badge_x = width - right - badge_width
    draw.rounded_rectangle(
        (badge_x, 22, width - right, 22 + badge_height),
        radius=10,
        fill=ACCENT_SOFT,
    )
    _text(
        draw,
        (badge_x + 11, 22 + badge_height / 2),
        badge,
        font=value_font,
        fill=TEXT,
        anchor="lm",
    )

    buffer = BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()
