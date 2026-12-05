"""Standalone HTML ticket transcripts."""

from __future__ import annotations

import html
import json
from collections.abc import Iterable
from datetime import UTC

import discord

from modules.tickets.repository import Ticket

STYLE = """
:root { color-scheme: dark; }
* { box-sizing: border-box; }
body { margin: 0; background: #0b0d17; color: #e6e8f0; font: 15px/1.55 system-ui, sans-serif; }
header { padding: 28px 32px; background: linear-gradient(135deg, #5865f2, #7c3aed); }
h1 { margin: 0 0 8px; font-size: 24px; }
.meta { color: #dfe3ff; font-size: 13px; }
main { max-width: 980px; margin: 0 auto; padding: 24px; }
.form {
    background: #15182b;
    border: 1px solid #2b3050;
    border-radius: 12px;
    padding: 18px;
    margin-bottom: 24px;
}
.form h2 { margin: 0 0 12px; font-size: 16px; }
.form dl {
    display: grid;
    grid-template-columns: minmax(140px, 30%) 1fr;
    gap: 8px 16px;
    margin: 0;
}
.form dt { color: #9aa3c7; }
.form dd { margin: 0; white-space: pre-wrap; }
.message {
    display: grid;
    grid-template-columns: 44px 1fr;
    gap: 12px;
    padding: 14px 0;
    border-bottom: 1px solid #20243c;
}
.avatar { width: 40px; height: 40px; border-radius: 50%; background: #2b3050; }
.author { font-weight: 650; }
.time { color: #7f89ad; font-size: 12px; margin-left: 8px; }
.content { white-space: pre-wrap; overflow-wrap: anywhere; }
.attachments { margin-top: 8px; display: flex; flex-wrap: wrap; gap: 8px; }
.attachments a { color: #8ea0ff; }
.embed {
    margin-top: 8px;
    padding: 10px 12px;
    border-left: 3px solid #5865f2;
    background: #15182b;
    border-radius: 4px;
}
.embed-title { font-weight: 650; margin-bottom: 4px; }
.embed-field { margin-top: 6px; font-size: 13px; }
.embed-field strong { color: #c7cdf0; }
.empty { color: #7f89ad; font-style: italic; }
"""


def _clean(value: str | None) -> str:
    if not value:
        return ""
    return html.escape(value).replace("\n", "<br>")


def _timestamp(message: discord.Message) -> str:
    return message.created_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def _render_embed(embed: discord.Embed) -> str:
    parts = ['<div class="embed">']
    if embed.title:
        parts.append(f'<div class="embed-title">{_clean(embed.title)}</div>')
    if embed.description:
        parts.append(f"<div>{_clean(embed.description)}</div>")
    for field in embed.fields:
        parts.append(
            '<div class="embed-field">'
            f"<strong>{_clean(field.name)}</strong><br>{_clean(field.value)}"
            "</div>"
        )
    if embed.image and embed.image.url:
        parts.append(f'<div><a href="{html.escape(embed.image.url)}">Embed image</a></div>')
    parts.append("</div>")
    return "".join(parts)


def _render_message(message: discord.Message) -> str:
    avatar = message.author.display_avatar.url
    attachments = "".join(
        f'<a href="{html.escape(attachment.url)}" rel="noreferrer">'
        f"{html.escape(attachment.filename)}</a>"
        for attachment in message.attachments
    )
    attachment_html = f'<div class="attachments">{attachments}</div>' if attachments else ""
    embeds = "".join(_render_embed(embed) for embed in message.embeds)
    content = _clean(message.content) or '<span class="empty">(no text)</span>'
    return (
        '<article class="message">'
        f'<img class="avatar" src="{html.escape(avatar)}" alt="">'
        "<div>"
        f'<span class="author">{html.escape(message.author.display_name)}</span>'
        f'<span class="time">{_timestamp(message)}</span>'
        f'<div class="content">{content}</div>'
        f"{attachment_html}{embeds}"
        "</div>"
        "</article>"
    )


def render_html(
    guild: discord.Guild,
    ticket: Ticket,
    messages: Iterable[discord.Message],
) -> str:
    answers: list[tuple[str, str]] = []
    if ticket.form_data:
        try:
            raw = json.loads(ticket.form_data)
            if isinstance(raw, list):
                answers = [
                    (str(item[0]), str(item[1]))
                    for item in raw
                    if isinstance(item, (list, tuple)) and len(item) >= 2
                ]
        except (TypeError, ValueError):
            answers = []

    form_html = ""
    if answers:
        rows = "".join(
            f"<dt>{_clean(question)}</dt><dd>{_clean(answer)}</dd>" for question, answer in answers
        )
        form_html = f'<section class="form"><h2>Ticket form</h2><dl>{rows}</dl></section>'

    body = "".join(_render_message(message) for message in messages)
    if not body:
        body = '<p class="empty">No messages in this ticket.</p>'

    return (
        "<!doctype html>"
        '<html lang="en"><head><meta charset="utf-8">'
        f"<title>Ticket #{ticket.number:04d} — {html.escape(guild.name)}</title>"
        f"<style>{STYLE}</style></head><body>"
        f"<header><h1>Ticket #{ticket.number:04d}</h1>"
        f'<div class="meta">{html.escape(guild.name)} · '
        f"Author: {ticket.user_id} · Opened: {html.escape(ticket.created_at)}</div>"
        "</header><main>"
        f"{form_html}{body}"
        "</main></body></html>"
    )
