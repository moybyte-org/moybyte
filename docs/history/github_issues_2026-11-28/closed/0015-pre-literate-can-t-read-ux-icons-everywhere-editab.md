# #15 — Pre-literate (can't-read) UX: icons everywhere + editable/selectable sprites & backgrounds in the cards view

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-24
- **Updated:** 2026-06-25
- **Closed:** 2026-06-25
- **URL:** https://github.com/moybyte-org/moybyte/issues/15

## Description

## Goal: a pre-literate kid (can't read yet) can use the console end to end

The whole v0.4 console should be operable by a kid who cannot read. Today the
UI leans on words in a lot of places, and the "make a game your own" surface
(the **cards / blocks view**, `runtime/console.py` `_draw_cards` →
`Workstation.card_text`) is almost entirely text. Three threads, all the same
theme — replace *reading* with *seeing*.

### 1. Icons everywhere a label exists today

Replace (or pair) text labels with self-describing pictograms. We already have
the infra — the code editor toolbar uses `_draw_icon("run"/"save", ...)`
(`runtime/console.py:717`); extend that vocabulary and use it across the cards
view and desktop buttons too.

Places that are text-only right now:
- Desktop buttons `EDIT` / `CODE` / `PAINT` / `HOME` (`_draw_desktop_buttons`,
  `console.py:679`) — should be glyphs (pencil, paint bucket, house…).
- Cards view chrome: `MAKE IT MINE`, and the `RUN` / `CODE` / `CLOSE` buttons
  (`_draw_cards`, `console.py:691`).
- **The card values themselves.** A card today reads `"STARS FALL AT {value}"`
  / `"DROP {value} STARS"` / `"CATCHER IS A {value}"` (the `card` strings in
  each cart's `manifest.json` `edit` block, e.g.
  `system_carts/star_catcher.kcart/manifest.json`). "Faster stars" should be
  shown as something a kid reads at a glance — e.g. a speed value drawn as a
  turtle→rabbit gauge, a count drawn as N repeated star icons, and the `-`/`+`
  steppers (`console.py:700-703`) as clear minus/plus glyphs. Numbers/labels
  can stay as a secondary cue for early readers.

Idea: extend the manifest `edit` schema with an optional `icon` and/or a
`display: "gauge" | "count" | "choice-icons"` hint per field, and give `choice`
fields an icon per choice (so `CATCHER IS A frog/robot` becomes two tappable
sprites, not words). The renderer falls back to today's text when no icon is
given, so existing carts keep working.

### 2. Make sprites editable / selectable instead of hand-coded

Right now every default cart hard-codes its sprites as ASCII-art in `main.py`
(`FROG` / `ROBOT` in `system_carts/star_catcher.kcart/main.py` and
`wallpaper_space.kcart/main.py`). A kid can't change the frog without editing
Python. Two asks, pick one or do both:
- Make the sprites used by the default carts **editable** in the paint editor
  (so the frog/robot are real sprite-sheet tiles, not string literals), and
- Make the sprites a kid paints **selectable from the cards/blocks view** — e.g.
  the `CATCHER IS A {value}` card becomes a picker over the cart's sprite sheet
  (and over new sprites the kid made), not a fixed `frog`/`robot` choice list.

This depends on / extends the sprite-sheet storage in #4 (`SpriteSheet` /
`PaintEditor` already exist in `runtime/editors.py`). The new piece is letting a
`choice`-style card resolve to **sprite tiles** so picking art needs no reading.

### 3. Make backgrounds editable / selectable instead of coded

Backgrounds are coded too — `cls(col("black"))` in star_catcher, the starfield
loop in `wallpaper_space`. A kid can't pick a different sky without writing
code. Options (don't need all):
- A background **picker card** (choose from a few preset backgrounds — solid
  color, starfield, stripes — by tapping a thumbnail).
- A paintable full-screen background tile, edited like a sprite.
- Or, minimally, leave backgrounds as a documented code example and just ship a
  couple of selectable presets.

### Acceptance / done-when
- A kid who can't read can: open a cart, change "how fast" / "how many" /
  "which character" / "which background", and run it — using only icons.
- Default carts' frog/robot/background are editable through the paint editor or
  selectable through cards, not buried in `main.py` strings.
- The manifest `edit` schema supports icon/visual cards with text fallback, so
  old carts still render.

Related: #4 (sprite/paint editor + storage), #3 (on-device code editor).
Both the host (`runtime/console.py`) and device port (`kid_runtime.py`) need
the same treatment, per the v0.4 portability contract.

## Comments (1)

### nikola-j — 2026-06-25

Resolved on the `fleet-integration` branch (not yet merged to `master` / no PR).

All three threads landed:
1. **Icons everywhere** — extended the `_glyph`/`_draw_icon` vocabulary and used it across the desktop buttons (EDIT/CODE/PAINT/HOME), the cards chrome (RUN/CODE/CLOSE + `-`/`+` steppers). New per-field `display` card types render the *value* visually with a text fallback: `gauge` (turtle→rabbit), `count` (N icons), `choice-icons`, `sprite-tiles`, `bg-thumbs`. Carts with no `display` render exactly as before (back-compat).
2. **Sprites editable/selectable** — the default carts' characters (frog/robot/pet/hero) are now real editable sprite-sheet tiles instead of `main.py` ASCII literals, and a `sprite-tiles` card lets a kid pick the character by tapping a tile (no reading).
3. **Backgrounds selectable** — a `bg-thumbs` picker card (solid/starfield/stripes presets).

Review fixes: guarded malformed `tiles` input + wrapped the cards draw so a bad cart can't hang the device; added cards-menu scroll/clamp so tall picker cards don't overlap the action buttons; fixed a choice-icon hit-test dead-zone.

Both host (`runtime/console.py`) and device get this via the shared console. Covered by `tests/test_preliterate_ux.py`. Built on #18.
