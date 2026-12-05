"""Pillow/xy image rendering for the AI chat tools."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

BACKGROUND = "#0b0f1a"
CARD = "#111827"
EDGE = "#27324a"
TEXT = "#f3f6ff"
MUTED = "#9aa6c3"
ACCENT = "#8da2ff"
FONT_DIRS = (
    Path("/usr/share/fonts/truetype/dejavu"),
    Path("/usr/share/fonts/dejavu"),
    Path("/usr/share/fonts/TTF"),
)


def _font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for directory in FONT_DIRS:
        path = directory / name
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size)
            except OSError:
                continue
    return ImageFont.load_default()


def _path() -> Path:
    fd, name = tempfile.mkstemp(prefix="ai-chat-", suffix=".png")
    Path(name).unlink(missing_ok=True)
    import os

    os.close(fd)
    return Path(name)


def _title(draw: ImageDraw.ImageDraw, title: str, width: int) -> None:
    draw.text((30, 24), title[:100], font=_font(24, bold=True), fill=TEXT)
    draw.line((30, 60, width - 30, 60), fill=EDGE, width=1)


def _line_xy(labels: list[Any], values: list[float], title: str, path: Path) -> None:
    import xy

    chart = xy.line_chart(
        xy.line(labels, values, color=ACCENT, width=3, curve="smooth"),
        xy.scatter(labels, values, color=TEXT, size=7, stroke=ACCENT, stroke_width=2),
        xy.x_axis(tick_count=min(6, max(2, len(labels))), grid=False),
        xy.y_axis(tick_count=4, format=",.2f", grid=True),
        xy.theme(
            background=CARD,
            plot_background=CARD,
            grid_color=EDGE,
            axis_color=EDGE,
            text_color=MUTED,
        ),
        width=900,
        height=460,
        padding=(90, 30, 42, 60),
    )
    path.write_bytes(chart.to_png(scale=2))


def _line_pillow(labels: list[Any], values: list[float], title: str, path: Path) -> None:
    width, height = 900, 460
    image = Image.new("RGB", (width, height), BACKGROUND)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((20, 20, width - 20, height - 20), radius=20, fill=CARD, outline=EDGE)
    _title(draw, title, width)
    if not values:
        image.save(path)
        return
    left, right, top, bottom = 90, width - 50, 100, height - 70
    low, high = min(values), max(values)
    if low == high:
        low, high = low - 1, high + 1
    points = []
    for index, value in enumerate(values):
        x = left + (right - left) * index / max(1, len(values) - 1)
        y = bottom - (bottom - top) * (value - low) / (high - low)
        points.append((x, y))
    for step in range(5):
        y = top + (bottom - top) * step / 4
        draw.line((left, y, right, y), fill=EDGE)
    if len(points) > 1:
        draw.line(points, fill=ACCENT, width=3)
    for x, y in points:
        draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill=TEXT, outline=ACCENT)
    image.save(path)


def _bar(labels: list[Any], values: list[float], title: str, path: Path) -> None:
    width, height = 900, 460
    image = Image.new("RGB", (width, height), BACKGROUND)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((20, 20, width - 20, height - 20), radius=20, fill=CARD, outline=EDGE)
    _title(draw, title, width)
    if not values:
        image.save(path)
        return
    left, right, top, bottom = 90, width - 50, 100, height - 70
    high = max(values) or 1
    width_bar = (right - left) / max(1, len(values))
    for index, value in enumerate(values):
        x0 = left + index * width_bar + width_bar * 0.15
        x1 = left + (index + 1) * width_bar - width_bar * 0.15
        y0 = bottom - (bottom - top) * value / high
        draw.rectangle((x0, y0, x1, bottom), fill=ACCENT)
        draw.text((x0, bottom + 8), str(labels[index])[:12], font=_font(11), fill=MUTED)
    image.save(path)


def _pie(labels: list[Any], values: list[float], title: str, path: Path) -> None:
    width, height = 900, 460
    image = Image.new("RGB", (width, height), BACKGROUND)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((20, 20, width - 20, height - 20), radius=20, fill=CARD, outline=EDGE)
    _title(draw, title, width)
    total = sum(value for value in values if value > 0)
    if total <= 0:
        image.save(path)
        return
    colors = [ACCENT, "#5ee0b0", "#ffb86b", "#ff7b8a", "#c79bff", "#74d4ff"]
    start = -90.0
    box = (250, 110, 650, 410)
    for index, value in enumerate(values):
        if value <= 0:
            continue
        end = start + 360.0 * value / total
        draw.pieslice(box, start=start, end=end, fill=colors[index % len(colors)])
        start = end
    for index, label in enumerate(labels[:6]):
        draw.text(
            (680, 120 + index * 26), f"■ {label}", font=_font(13), fill=colors[index % len(colors)]
        )
    image.save(path)


def _table(headers: list[str], rows: list[list[Any]], title: str, path: Path) -> None:
    columns = max(1, len(headers))
    row_height = 34
    width = 900
    height = max(180, 90 + row_height * (len(rows) + 1))
    image = Image.new("RGB", (width, height), BACKGROUND)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((20, 20, width - 20, height - 20), radius=20, fill=CARD, outline=EDGE)
    _title(draw, title, width)
    column_width = (width - 60) / columns
    for index, header in enumerate(headers):
        draw.text(
            (30 + index * column_width, 78),
            str(header)[:24],
            font=_font(12, bold=True),
            fill=ACCENT,
        )
    for row_index, row in enumerate(rows):
        y = 108 + row_index * row_height
        draw.line((30, y + row_height - 6, width - 30, y + row_height - 6), fill=EDGE)
        for index in range(columns):
            value = str(row[index])[:32] if index < len(row) else ""
            draw.text((30 + index * column_width, y), value, font=_font(11), fill=TEXT)
    image.save(path)


async def render_visual(type: str, title: str, data: dict, options: dict | None = None) -> str:
    kind = (type or "").strip().lower()
    path = _path()
    try:
        labels = list(data.get("labels") or [])
        if kind == "line":
            datasets = data.get("datasets") or []
            values = [
                float(value)
                for value in (datasets[0].get("values") if datasets else data.get("values") or [])
            ]
            labels = labels or list(range(len(values)))
            try:
                _line_xy(labels, values, title, path)
            except Exception:
                _line_pillow(labels, values, title, path)
        elif kind == "bar":
            datasets = data.get("datasets") or []
            values = [
                float(value)
                for value in (datasets[0].get("values") if datasets else data.get("values") or [])
            ]
            labels = labels or list(range(len(values)))
            _bar(labels, values, title, path)
        elif kind == "pie":
            values = [float(value) for value in (data.get("values") or [])]
            labels = labels or list(range(len(values)))
            _pie(labels, values, title, path)
        elif kind == "table":
            headers = [str(value) for value in (data.get("headers") or [])]
            rows = [list(row) for row in (data.get("rows") or [])]
            if not headers:
                raise ValueError("table needs headers")
            _table(headers, rows, title, path)
        else:
            path.unlink(missing_ok=True)
            return json.dumps({"error": f"unknown visual type: {kind}"})
        return json.dumps({"success": True, "type": kind, "image_path": str(path), "title": title})
    except Exception as exc:
        path.unlink(missing_ok=True)
        return json.dumps({"error": str(exc)})
