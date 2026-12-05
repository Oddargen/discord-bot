"""Small dependency-light PNG charts for the stats module."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import datetime
from io import BytesIO
from math import ceil, floor, log10
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from modules.stats.repository import Snapshot

logger = logging.getLogger(__name__)

BACKGROUND = "#090c14"
CARD = "#101422"
CARD_EDGE = "#1d2438"
GRID = "#202840"
TEXT = "#f2f5ff"
MUTED = "#8d96b8"
ACCENT = "#93a4ff"
ACCENT_RGB = (147, 164, 255)
GREEN = "#3ddc97"
RED = "#ff6b81"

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


def _parse(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed


def _date(value: str) -> str:
    parsed = _parse(value)
    return parsed.strftime("%d %b") if parsed is not None else value[:10]


def _nice_axis(low: int, high: int, target: int = 4) -> tuple[int, int, int]:
    if low == high:
        low, high = low - 1, high + 1
    raw = max(1, high - low) / max(1, target)
    magnitude = 10 ** floor(log10(raw))
    residual = raw / magnitude
    if residual <= 1:
        step = magnitude
    elif residual <= 2:
        step = 2 * magnitude
    elif residual <= 2.5:
        step = 2.5 * magnitude
    elif residual <= 5:
        step = 5 * magnitude
    else:
        step = 10 * magnitude
    step = max(1, round(step))
    axis_low = max(0, floor(low / step) * step)
    axis_high = ceil(high / step) * step
    while (axis_high - axis_low) // step > 6:
        step *= 2
        axis_low = max(0, floor(low / step) * step)
        axis_high = ceil(high / step) * step
    if axis_high <= axis_low:
        axis_high = axis_low + step
    return axis_low, axis_high, step


def _series(snapshots: Sequence[Snapshot], limit: int = 84) -> list[tuple[datetime | None, int]]:
    if len(snapshots) <= limit:
        return [(_parse(snapshot.captured_at), snapshot.members) for snapshot in snapshots]

    bucket = len(snapshots) / limit
    result: list[tuple[datetime | None, int]] = []
    for index in range(limit):
        start = int(index * bucket)
        end = max(start + 1, int((index + 1) * bucket))
        chunk = snapshots[start:end]
        average = round(sum(snapshot.members for snapshot in chunk) / len(chunk))
        result.append((_parse(chunk[-1].captured_at), average))
    result[-1] = (_parse(snapshots[-1].captured_at), snapshots[-1].members)
    return result


def _smooth_values(values: Sequence[int], window: int = 5) -> list[int]:
    if window <= 1 or len(values) < window:
        return list(values)
    half = window // 2
    result = []
    for index in range(len(values)):
        chunk = values[max(0, index - half) : min(len(values), index + half + 1)]
        result.append(round(sum(chunk) / len(chunk)))
    result[0] = values[0]
    result[-1] = values[-1]
    return result


def _smooth(points: Sequence[tuple[float, float]], steps: int = 7) -> list[tuple[float, float]]:
    if len(points) < 3:
        return list(points)
    result = [points[0]]
    for index in range(len(points) - 1):
        p0 = points[max(0, index - 1)]
        p1 = points[index]
        p2 = points[index + 1]
        p3 = points[min(len(points) - 1, index + 2)]
        for step in range(1, steps + 1):
            t = step / steps
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (
                2 * p1[0]
                + (-p0[0] + p2[0]) * t
                + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3
            )
            y = 0.5 * (
                2 * p1[1]
                + (-p0[1] + p2[1]) * t
                + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3
            )
            result.append((x, y))
    result.append(points[-1])
    return result


def _draw_header(
    draw: ImageDraw.ImageDraw,
    *,
    left: float,
    right: float,
    current: int,
    first: int,
    guild_name: str,
    days: int | None,
    snapshot_count: int,
    scale: float = 1.0,
) -> None:
    kicker_font = _font(round(10 * scale), bold=True)
    title_font = _font(round(30 * scale), bold=True)
    subtitle_font = _font(round(13 * scale))
    big_font = _font(round(38 * scale), bold=True)
    pill_font = _font(round(12 * scale), bold=True)

    _text(draw, (left, 34 * scale), "SERVER ANALYTICS", font=kicker_font, fill=ACCENT)
    _text(draw, (left, 50 * scale), "Member growth", font=title_font, fill=TEXT)
    window = f"last {days} days" if days is not None else f"{snapshot_count:,} snapshots"
    subtitle = f"{guild_name[:48]} · {window} · {snapshot_count:,} snapshots"
    _text(draw, (left, 88 * scale), subtitle, font=subtitle_font, fill=MUTED)

    _text(draw, (right, 32 * scale), f"{current:,}", font=big_font, fill=TEXT, anchor="ra")
    _text(draw, (right, 76 * scale), "members", font=subtitle_font, fill=MUTED, anchor="ra")

    change = current - first
    percent = (change / first * 100) if first else 0.0
    change_text = f"{change:+,}  {percent:+.1f}%"
    change_color = GREEN if change >= 0 else RED
    box = draw.textbbox((0, 0), change_text, font=pill_font)
    pill_width = box[2] - box[0] + 24 * scale
    pill_height = box[3] - box[1] + 14 * scale
    pill_x = right - pill_width
    pill_y = 90 * scale
    draw.rounded_rectangle(
        (pill_x, pill_y, right, pill_y + pill_height),
        radius=pill_height / 2,
        fill="#16243a" if change >= 0 else "#2a1822",
        outline=change_color,
        width=max(1, round(scale)),
    )
    _text(
        draw,
        (pill_x + 12 * scale, pill_y + pill_height / 2),
        change_text,
        font=pill_font,
        fill=change_color,
        anchor="lm",
    )


def _render_growth_pillow(
    snapshots: Sequence[Snapshot],
    guild_name: str,
    days: int | None = None,
) -> bytes:
    if len(snapshots) < 2:
        raise ValueError("At least two snapshots are required")

    width, height = 900, 440
    margin = 22
    left, right = 70, width - 52
    plot_top, plot_bottom = 140, 378
    plot_width = right - left
    plot_height = plot_bottom - plot_top

    series = _series(snapshots)
    raw_values = [value for _, value in series]
    values = _smooth_values(raw_values, window=5 if len(series) > 30 else 1)
    low = min(raw_values)
    high = max(raw_values)
    padding = max(1, int((high - low) * 0.08))
    axis_low, axis_high, step = _nice_axis(max(0, low - padding), high + padding)

    times = [stamp for stamp, _ in series]
    timed = all(stamp is not None for stamp in times) and times[-1] > times[0]  # type: ignore[operator]
    if timed:
        span = (times[-1] - times[0]).total_seconds()  # type: ignore[operator]
        positions = [
            left + plot_width * ((stamp - times[0]).total_seconds() / span)  # type: ignore[operator]
            for stamp in times
        ]
    else:
        positions = [left + plot_width * index / (len(series) - 1) for index in range(len(series))]

    points = [
        (
            positions[index],
            plot_bottom - plot_height * (value - axis_low) / (axis_high - axis_low),
        )
        for index, value in enumerate(values)
    ]

    image = Image.new("RGBA", (width, height), BACKGROUND)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        (margin, margin, width - margin, height - margin),
        radius=24,
        fill=CARD,
        outline=CARD_EDGE,
        width=1,
    )

    label_font = _font(12)
    _draw_header(
        draw,
        left=left,
        right=right,
        current=raw_values[-1],
        first=raw_values[0],
        guild_name=guild_name,
        days=days,
        snapshot_count=len(snapshots),
    )

    for value in range(axis_low, axis_high + 1, step):
        ratio = (value - axis_low) / (axis_high - axis_low)
        y = plot_bottom - plot_height * ratio
        draw.line((left, y, right, y), fill=GRID, width=1)
        _text(draw, (left - 12, y), f"{value:,}", font=label_font, fill=MUTED, anchor="rm")

    tick_count = 4
    tick_indexes = sorted(
        {round(index * (len(series) - 1) / (tick_count - 1)) for index in range(tick_count)}
    )
    for index in tick_indexes:
        x = positions[index]
        draw.line((x, plot_top, x, plot_bottom), fill="#1a2135", width=1)
        anchor = "lm" if index == 0 else "rm" if index == len(series) - 1 else "mm"
        label = _date(series[index][0].isoformat()) if series[index][0] else "—"
        _text(draw, (x, plot_bottom + 22), label, font=label_font, fill=MUTED, anchor=anchor)

    smooth_points = _smooth(points)
    area = [
        (smooth_points[0][0], plot_bottom),
        *smooth_points,
        (smooth_points[-1][0], plot_bottom),
    ]

    mask = Image.new("L", (width, height), 0)
    ImageDraw.Draw(mask).polygon(area, fill=255)
    gradient = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gradient_draw = ImageDraw.Draw(gradient)
    for y in range(plot_top, plot_bottom + 1):
        ratio = (y - plot_top) / max(1, plot_height)
        alpha = int(70 * (1 - ratio) ** 1.6)
        gradient_draw.line((left, y, right, y), fill=(*ACCENT_RGB, alpha))
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    overlay.paste(gradient, (0, 0), mask)
    image = Image.alpha_composite(image, overlay)

    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(glow).line(smooth_points, fill=(*ACCENT_RGB, 40), width=12, joint="curve")
    image = Image.alpha_composite(image, glow)
    draw = ImageDraw.Draw(image)
    draw.line(smooth_points, fill=ACCENT, width=3, joint="curve")

    last_x, last_y = points[-1]
    marker = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(marker).ellipse(
        (last_x - 10, last_y - 10, last_x + 10, last_y + 10),
        fill=(*ACCENT_RGB, 35),
    )
    image = Image.alpha_composite(image, marker)
    draw = ImageDraw.Draw(image)
    draw.ellipse(
        (last_x - 5, last_y - 5, last_x + 5, last_y + 5), fill=ACCENT, outline=TEXT, width=2
    )
    draw.ellipse((last_x - 2, last_y - 2, last_x + 2, last_y + 2), fill=TEXT)

    buffer = BytesIO()
    image.convert("RGB").save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def _render_growth_xy(
    snapshots: Sequence[Snapshot],
    guild_name: str,
    days: int | None = None,
) -> bytes:
    import xy

    values = [snapshot.members for snapshot in snapshots]
    parsed = [_parse(snapshot.captured_at) for snapshot in snapshots]
    if all(stamp is not None for stamp in parsed):
        xs: list[datetime | int] = parsed  # type: ignore[assignment]
        axis_type = "time"
        x_format = "%d %b"
    else:
        xs = list(range(len(snapshots)))
        axis_type = "linear"
        x_format = ",.0f"

    axis_style = {
        "axis_color": CARD_EDGE,
        "tick_label_color": MUTED,
        "tick_label_size": 12,
        "label_color": MUTED,
        "label_size": 12,
        "grid_color": GRID,
        "grid_width": 1,
    }
    chart = xy.line_chart(
        xy.area(
            xs,
            values,
            base=min(values),
            color=ACCENT,
            opacity=0.14,
            line_color="transparent",
            curve="smooth",
        ),
        xy.line(xs, values, color=ACCENT, width=3, curve="smooth"),
        xy.scatter(
            [xs[-1]],
            [values[-1]],
            color=TEXT,
            size=10,
            stroke=ACCENT,
            stroke_width=2,
        ),
        xy.x_axis(
            type_=axis_type,
            format=x_format,
            tick_count=4,
            grid=False,
            style=axis_style,
        ),
        xy.y_axis(tick_count=4, format=",.0f", grid=True, style=axis_style),
        xy.theme(
            background=CARD,
            plot_background=CARD,
            grid_color=GRID,
            axis_color=CARD_EDGE,
            text_color=MUTED,
        ),
        width=900,
        height=440,
        padding=(120, 30, 42, 60),
    )

    body = Image.open(BytesIO(chart.to_png(scale=2))).convert("RGBA")
    width, height = body.size
    scale = width / 900
    image = Image.new("RGBA", (width, height), BACKGROUND)
    mask = Image.new("L", (width, height), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (22 * scale, 22 * scale, width - 22 * scale, height - 22 * scale),
        radius=24 * scale,
        fill=255,
    )
    image.paste(body, (0, 0), mask)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        (22 * scale, 22 * scale, width - 22 * scale, height - 22 * scale),
        radius=24 * scale,
        outline=CARD_EDGE,
        width=max(1, round(scale)),
    )
    _draw_header(
        draw,
        left=70 * scale,
        right=width - 52 * scale,
        current=values[-1],
        first=values[0],
        guild_name=guild_name,
        days=days,
        snapshot_count=len(snapshots),
        scale=scale,
    )

    buffer = BytesIO()
    image.resize((900, 440), Image.LANCZOS).convert("RGB").save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def render_growth(
    snapshots: Sequence[Snapshot],
    guild_name: str,
    days: int | None = None,
) -> bytes:
    try:
        return _render_growth_xy(snapshots, guild_name, days)
    except Exception as exc:
        logger.warning("xy growth chart failed; using Pillow fallback: %s", exc)
        return _render_growth_pillow(snapshots, guild_name, days)
