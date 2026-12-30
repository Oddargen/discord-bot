"""Panel that lists repositories with checkboxes and registers many at once."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import discord

from errors import UserError
from modules.github.browse import RepoInfo
from ui import embeds

PAGE_SIZE = 25  # Discord's option limit for one select
MAX_SELECTION = 50
NAME_LIMIT = 100
DESCRIPTION_LIMIT = 100


class RepoPicker(discord.ui.View):
    """One select per page, the selection kept while paging, then one Register press.

    Discord has no checkboxes, so a multi-select is used: its options carry
    ``default=True`` for the picks made earlier, which Discord renders as
    selected, and each submit only rewrites the current page's picks.
    """

    def __init__(
        self,
        *,
        owner: str,
        repos: list[RepoInfo],
        tracked: set[str],
        invoker_id: int,
        on_register: Callable[[discord.Interaction, list[str]], Awaitable[discord.Embed]],
        receiver_ready: bool = True,
    ) -> None:
        super().__init__(timeout=300)
        self.owner = owner
        self.repos = [repo for repo in repos if len(repo.full_name) <= NAME_LIMIT]
        self.tracked = {name.lower() for name in tracked}
        self.invoker_id = invoker_id
        self.on_register = on_register
        self.receiver_ready = receiver_ready
        self.selected: set[str] = set()
        self.page = 0
        self.message: discord.Message | None = None
        self._sync()

    @property
    def pages(self) -> int:
        return max(1, -(-len(self.repos) // PAGE_SIZE))

    @property
    def page_repos(self) -> list[RepoInfo]:
        start = self.page * PAGE_SIZE
        return self.repos[start : start + PAGE_SIZE]

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.invoker_id:
            await interaction.response.send_message(
                "This panel belongs to someone else: run the command yourself.", ephemeral=True
            )
            return False
        return True

    def embed(self) -> discord.Embed:
        chosen = sorted(self.selected)
        lines = [
            f"**{self.owner}** — {len(self.repos)} repositories, page {self.page + 1}/{self.pages}",
        ]
        if chosen:
            shown = ", ".join(f"`{name}`" for name in chosen[:10])
            extra = f" and {len(chosen) - 10} more" if len(chosen) > 10 else ""
            lines.append(f"**Selected ({len(chosen)}):** {shown}{extra}")
        else:
            lines.append("**Selected:** none yet")
        skipped = sum(1 for repo in self.repos if repo.full_name.lower() in self.tracked)
        if skipped:
            lines.append(f"{skipped} already tracked in this server, marked below.")
        if not self.receiver_ready:
            lines.append(
                "The receiver is off: set `GITHUB_WEBHOOK_PORT` and restart, or GitHub "
                "will have nowhere to deliver."
            )
        lines.append("Pick repositories, then press **Register**.")
        return embeds.info("Choose repositories", "\n".join(lines))

    def _sync(self) -> None:
        self.clear_items()
        options = [
            discord.SelectOption(
                label=repo.full_name,
                value=repo.full_name,
                description=self._describe(repo),
                default=repo.full_name in self.selected,
            )
            for repo in self.page_repos
        ]
        if options:
            select: discord.ui.Select = discord.ui.Select(
                placeholder=f"Repositories ({len(self.selected)} selected)",
                min_values=0,
                max_values=min(len(options), PAGE_SIZE),
                options=options,
                row=0,
            )
            select.callback = self.choose
            self.add_item(select)

        self.add_item(self._button("◀", self.previous, disabled=self.page == 0, row=1))
        self.add_item(self._button("▶", self.next, disabled=self.page >= self.pages - 1, row=1))
        label = f"Register {len(self.selected)}" if self.selected else "Register"
        self.add_item(
            self._button(
                label, self.submit, disabled=not self.selected, style=discord.ButtonStyle.success
            )
        )
        self.add_item(self._button("Close", self.close, row=1))

    def _button(
        self,
        label: str,
        handler: Callable[[discord.Interaction], Awaitable[None]],
        *,
        disabled: bool = False,
        row: int = 1,
        style: discord.ButtonStyle = discord.ButtonStyle.secondary,
    ) -> discord.ui.Button:
        button: discord.ui.Button = discord.ui.Button(
            label=label, style=style, disabled=disabled, row=row
        )
        button.callback = handler
        return button

    def _describe(self, repo: RepoInfo) -> str:
        tags = []
        if repo.full_name.lower() in self.tracked:
            tags.append("tracked")
        if repo.private:
            tags.append("private")
        if repo.archived:
            tags.append("archived")
        return " · ".join(tags)[:DESCRIPTION_LIMIT]

    async def choose(self, interaction: discord.Interaction) -> None:
        values = set(interaction.data.get("values", [])) if interaction.data else set()
        previous = set(self.selected)
        page = {repo.full_name for repo in self.page_repos}
        self.selected -= page
        self.selected |= values & page
        if len(self.selected) > MAX_SELECTION:
            self.selected = previous
            await interaction.response.send_message(
                f"At most {MAX_SELECTION} repositories at once, please register these first.",
                ephemeral=True,
            )
            return
        self._sync()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    async def previous(self, interaction: discord.Interaction) -> None:
        self.page = max(0, self.page - 1)
        self._sync()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    async def next(self, interaction: discord.Interaction) -> None:
        self.page = min(self.pages - 1, self.page + 1)
        self._sync()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    async def close(self, interaction: discord.Interaction) -> None:
        self.stop()
        await interaction.response.edit_message(
            embed=embeds.info("Cancelled", "No webhook was registered."), view=None
        )

    async def submit(self, interaction: discord.Interaction) -> None:
        if not self.selected:
            return
        for child in self.children:
            child.disabled = True  # type: ignore[attr-defined]
        await interaction.response.defer()
        try:
            embed = await self.on_register(interaction, sorted(self.selected))
        except UserError as exc:
            embed = embeds.error("Nothing registered", str(exc))
        finally:
            self.stop()
        await interaction.edit_original_response(embed=embed, view=None)

    async def on_timeout(self) -> None:
        if self.message is not None:
            await self.message.edit(view=None)
