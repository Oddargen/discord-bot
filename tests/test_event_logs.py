"""Discord gateway event logging details."""

from __future__ import annotations

from types import SimpleNamespace

import discord

from modules.logs.cog import LogsCog


def make_cog() -> tuple[LogsCog, list[discord.Embed]]:
    cog = LogsCog.__new__(LogsCog)
    sent: list[discord.Embed] = []

    async def channel(_guild: object) -> object:
        return SimpleNamespace(id=99)

    async def send(_channel: object, embed: discord.Embed) -> None:
        sent.append(embed)

    cog._channel = channel  # type: ignore[method-assign]
    cog._send = send  # type: ignore[method-assign]
    return cog, sent


async def test_member_update_logs_nickname_and_roles() -> None:
    cog, sent = make_cog()
    role_a = SimpleNamespace(mention="@role-a")
    role_b = SimpleNamespace(mention="@role-b")
    avatar = SimpleNamespace(url="https://example.com/avatar.png")
    before = SimpleNamespace(
        guild=object(),
        mention="@user",
        id=1,
        nick="old",
        roles=[role_a],
        timed_out_until=None,
        guild_avatar=None,
        display_avatar=avatar,
    )
    after = SimpleNamespace(
        guild=before.guild,
        mention="@user",
        id=1,
        nick="new",
        roles=[role_b],
        timed_out_until=None,
        guild_avatar=None,
        display_avatar=avatar,
    )

    await cog.on_member_update(before, after)  # type: ignore[arg-type]

    assert sent
    description = sent[0].description or ""
    assert "Nickname" in description
    assert "Roles added: @role-b" in description
    assert "Roles removed: @role-a" in description


async def test_role_update_logs_changed_permissions() -> None:
    cog, sent = make_cog()
    before = SimpleNamespace(
        guild=object(),
        mention="@role",
        id=2,
        name="role",
        color=discord.Color.blue(),
        hoist=False,
        mentionable=False,
        permissions=discord.Permissions(send_messages=True),
    )
    after = SimpleNamespace(
        guild=before.guild,
        mention="@role",
        id=2,
        name="role",
        color=discord.Color.red(),
        hoist=True,
        mentionable=True,
        permissions=discord.Permissions(send_messages=True, manage_messages=True),
    )

    await cog.on_guild_role_update(before, after)  # type: ignore[arg-type]

    assert sent
    description = sent[0].description or ""
    assert "Permissions:" in description
    assert "manage_messages" in description


async def test_voice_state_logs_mute_changes_in_same_channel() -> None:
    cog, sent = make_cog()
    voice = SimpleNamespace(mention="#voice")
    member = SimpleNamespace(guild=object(), mention="@user")
    before = SimpleNamespace(
        channel=voice,
        self_mute=False,
        self_deaf=False,
        self_stream=False,
        self_video=False,
        mute=False,
        deaf=False,
    )
    after = SimpleNamespace(
        channel=voice,
        self_mute=True,
        self_deaf=False,
        self_stream=True,
        self_video=False,
        mute=True,
        deaf=False,
    )

    await cog.on_voice_state_update(member, before, after)  # type: ignore[arg-type]

    assert sent
    description = sent[0].description or ""
    assert "self mute: `False` → `True`" in description
    assert "stream: `False` → `True`" in description
    assert "server mute: `False` → `True`" in description
