# Welcome and leave card editor

## Intent

Make welcome, leave and boost messages approachable for server managers. Today
they type raw text through `/welcome set`, `/welcome leave set` and
`/welcome boost set`; the result is plain text and the preview appears only
after saving. Other bots send image cards, which are easier to recognise and
more pleasant for members.

## Goals

- Generate a 900×300 PNG card for arrival, departure and boost events.
- Ship four built-in templates: Aurora, Sunset, Minimal and Neon.
- Let managers choose the event, template, channel and text from one
  `/welcome panel` without remembering placeholders.
- Show a real preview before saving.
- Keep the existing text commands working.
- Fall back to initials when the member avatar cannot be downloaded.

## Non-goals

- User-uploaded background images or a full image editor.
- Animated cards, GIFs or external image services.
- Per-member custom fonts or per-template font uploads.

## Approaches considered

1. **Modal editor only** — `/welcome set` opens a modal with channel and text.
   Cheaper, but managers still edit one event at a time and cannot browse
   templates visually.
2. **Interactive `/welcome panel`** — one ephemeral panel with event, template
   and channel selects, a text modal, a preview button and a save button.
   Slightly more code, but it matches the “easy to pick up” goal.
3. **Separate commands per template** — `/welcome template aurora`, etc.
   Simple, but the choice is invisible and does not provide a preview.

Approach 2 was chosen. The existing commands remain as a fallback.

## Design

### Data

Add `card_template TEXT NOT NULL DEFAULT 'aurora'` to `welcome_config`,
`welcome_leave_config` and `welcome_boost_config` (migration v3). Repositories
return and update the template name alongside the existing channel, message and
enabled fields.

### Rendering

`src/modules/welcome/card.py` renders a PNG with Pillow:

- 900×300 RGB canvas, rounded card, template-specific background and accent.
- Circular avatar at the left, member display name and tag, optional message,
  guild name and member count.
- Event label (“Arrivée”, “Départ”, “Boost”) and a small icon drawn with shapes.
- DejaVu fonts from the existing system font directories; Pillow default font
  as fallback.
- Initials fallback if avatar bytes are missing or invalid.

Templates differ only by palette and decoration, so one renderer covers all
four. Unknown template names fall back to Aurora.

### Panel

`/welcome panel` sends an ephemeral `WelcomePanelView` with:

- a select for Arrivée / Départ / Boost;
- a select for the four templates;
- a channel select limited to text channels;
- “Modifier le texte” opening a modal pre-filled with the current message;
- “Aperçu” sending the current card;
- “Enregistrer” persisting event, template, channel and message;
- “Désactiver” disabling the selected event.

The panel keeps unsaved selections in memory and refreshes its embed after each
change. Preview uses the interaction user as the sample member. Saving shows a
success embed with the card preview.

### Events

`_send_message` fetches the member avatar with
`await member.display_avatar.replace(size=256, format="png").read()`, renders
the card in a worker thread (`asyncio.to_thread`) to keep the event loop
responsive, and sends it as a `discord.File` attached to an embed. If rendering
or avatar fetching fails, it logs the error and falls back to the existing text
message.

### Tests

- Render every template and assert PNG signature and 900×300 size.
- Test initials fallback and unknown template fallback.
- Test repository template defaults and updates for all three configs.
- Test placeholder rendering remains unchanged.
- Keep the full suite and Ruff clean.

## Files

- `src/modules/welcome/card.py` (new)
- `src/modules/welcome/views.py` (new)
- `src/modules/welcome/cog.py`
- `src/modules/welcome/migrations.py`
- `src/modules/welcome/repository.py`
- `tests/test_welcome.py` (new or existing)
- `README.md`

## Risks

- Fonts may be absent in a minimal container; the existing fallback pattern
  handles that.
- Avatar downloads add latency; rendering runs off the event loop and failures
  fall back to text.
- Discord may rate-limit image uploads; cards are only sent on member events.
