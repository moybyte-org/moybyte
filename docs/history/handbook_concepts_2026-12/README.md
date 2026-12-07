# Moybyte Handbook — Design Concepts

Three clickable HTML prototypes exploring how the Moybyte OS teaches game-making
directly on the console—for 6–8-year-olds, their parents, and tinkerers with no
PC and no paper manual.

Open `docs/history/handbook_concepts_2026-12/index.html` in any browser (works directly from disk
or via `python3 -m http.server` inside `docs/history/handbook_concepts_2026-12/`). Every prototype
uses Moybyte's actual theme tokens (`native/moy_ui/themes/moy.json`, with live
**Moy Day**, **Moy Night**, and **Blocks** switches), toggles between
**1024×600 P4 Desk** and **320×240 T-Deck**, and demonstrates all five required
entry points:

1. **Desk entry** (including Kids Desk parity on the desk)
2. **First-game chapter mid-way** (Chapter 3, *Make Your Hero Move*, showing
   Blocks first and the same logic in Code with an interactive MOY64 preview)
3. **Tricks library** (#87) — short offline game-making recipes a maker would
   otherwise look up online: **AABB collision** (with an interactive live box
   overlap test), **damage & invincibility frames**, **particles**, **juice &
   dynamism** (screen shake, easing, squash and stretch), and **music &
   sounds**, each with a runnable snippet and result picture
4. **Verb reference** (generated from `docs/moy_cart_api.md`, example and
   rendered output picture first, prose second)
5. **In-editor `?` and Code caret lookup** (contextual help for the active
   Editor tab and for the verb under the caret in `main.py`)

All handbook prose, examples, and trick recipes are written from scratch for
Moybyte.

## The Three Directions

| Prototype | Direction | Desk (1024×600) | T-Deck (320×240) | Where Tricks Sit |
|---|---|---|---|---|
| `docs/history/handbook_concepts_2026-12/01_split_book.html` | **01 · Companion Book** | Chaptered window from the desk; docks as a 344 px companion pane beside the Editor (`docs/media/look_2026-10/EDITOR_LAYOUT.md`) | Full-screen sheet on the `wm` back stack (`← Back to Editor`) | Dedicated **Tricks Library** tab beside *Make Your First Game* and *Verb Reference* |
| `docs/history/handbook_concepts_2026-12/02_quest_guide.html` | **02 · Guided Overlay** | Stepping-stone Quest Map on the desk that jumps into the real Editor with a live spotlight ring and Moy callout bubble; caret lookup opens an anchored inline popover | 34 px pinned quest banner + pulsing highlight ring; `?` opens a half-height peek drawer | Picture-first **Tricks Library** shelf linked from the Quest Board, with live preview and *Drop into Code* |
| `docs/history/handbook_concepts_2026-12/03_recipe_deck.html` | **03 · Recipe Cards** | Two-sided flippable cards (Front: picture & goal; Back: 3 steps or 4-line code); `?` deals a pinned Pocket Card in the Editor corner | One card fills the 320×240 screen with zero scrolling; left/right switches cards and tap/A flips Front ↔ Back | Third physical deck on the desk: **Tricks Deck** (5 flippable recipe cards) |

## Trade-Offs

- **01 · Companion Book**
  - *Strengths:* Calm, predictable, never covers your code, sprite grid, or map;
    live caret tracking in the docked pane makes reference lookup effortless;
    lowest runtime complexity because it builds directly on `runtime/uitree/`
    pages and the Editor's existing pane layout.
  - *Trade-offs:* Feels slightly more like a manual than a toy; on 320×240, a
    traditional scrolling chapter page can feel cramped unless steps are broken
    into fixed pages.

- **02 · Guided Overlay**
  - *Strengths:* Best onboarding for pre-literate 6–8-year-olds because it
    literally points at the real button or block to tap next; the visual
    thumbnail reference grid lets kids find a verb by what it draws; the
    anchored caret popover leaves the Code pane's column width untouched (and
    matches D-01's no-scrim rule for anchored popovers in
    `docs/theme_and_shell_2026-11.md`).
  - *Trade-offs:* Highest engineering and maintenance cost—spotlights must
    resolve live widget rectangles across every Editor tab, Editor Junior, and
    both screen sizes, and can drift whenever an editor layout changes.

- **03 · Recipe Cards**
  - *Strengths:* Most inviting visual rhythm; naturally solves 320×240 (one
    card = one screen, no scrolling) and forces every lesson and verb to stay
    short and picture-first; color-coded category stripes make scanning fast.
  - *Trade-offs:* A floating Pocket Card can partially obscure the Editor on
    1024×600 unless the user moves or collapses it, and flipping back and forth
    adds one extra tap when checking a parameter while typing.

## Recommendation

Adopt **01 · Companion Book** as the primary architecture, and pull in two
focused pieces from the other concepts:

1. **Use Companion Book's docked 344 px pane on 1024×600** (and its clean
   chapter rail + generated verb reference from `docs/moy_cart_api.md`). It fits
   the shared `runtime/uitree/` model and `docs/media/look_2026-10/EDITOR_LAYOUT.md`
   without fragile cross-tab widget coordinate hooks.
2. **Use Recipe Cards' one-card-per-screen pagination on 320×240** so every
   T-Deck chapter step and verb reference fits cleanly in 320×240 with zero
   scrolling and D-pad left/right flipping.
3. **Use Guided Overlay's anchored caret popover** for quick `F1` / `?` peeks
   on a verb in the Code tab, with a one-click "Dock in Handbook" button when
   the user wants to keep the reference open beside their code.
