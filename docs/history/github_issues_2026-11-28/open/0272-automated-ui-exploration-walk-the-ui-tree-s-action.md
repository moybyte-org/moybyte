# #272 — Automated UI exploration: walk the UI tree's actions, check every screen, seeded monkey

- **State:** OPEN
- **Labels:** maturity:idea, area:tooling, build:host
- **Author:** nikola-j
- **Created:** 2026-11-22
- **Updated:** 2026-11-22
- **URL:** https://github.com/moybyte-org/moybyte/issues/272

## Description

Automated UI exploration, to replace manual testing of the shell and apps. It runs on the host first (one canvas class and one UI engine on every tier), then a short pass on glass through `tools/board.py`.

Three parts: a **walker** that takes every action the UI offers and records the graph, **checks** run on every screen the walker or the monkey reaches, and a **seeded monkey** for what needs volume. No model is in the loop; the measurements behind that are in the first comment.

## What it stands on

Every page built on the UI tree engine (`runtime/uitree/`, `native/moy_uitree`) can already say what a walker and a checker need:

- the tree as text: each node's kind, key and props, its named action and whether that action can run now (`uitree.snapshot`, the C engine's `dump`)
- the focus stops and their kinds, the focused one, the hints the band shows and whether a dialog is up (`stop_kinds`, `focus_key`, `hints`, `dialog_shown` on an app's engine), and where each stop was placed (`page_host().box(key)`)
- on the host, a trace of state changes and actions

Read on the Files app on both tiers (2026-11-22): the dump is 131 lines and names every dialog with the state that shows it and its buttons; reading the dump, the stops and the hints costs about half a millisecond a screen on the host.

So targets and edges come from the engine, never from pixels. A surface is walked once it is on the engine; one still drawn by hand is reached by the monkey's raw input only, and the walker lists it as unwalked so the gap has a number.

Nets that exist and stay: the pixel goldens (`tests/test_shell_goldens.py`), the toolkit twin's fuzz over widgets (`tests/test_ui_twin.py`), the frame-allocation pin (`tests/test_frame_alloc.py`). None of them walks the console's pages.

## 1. Walker: the interaction graph

- **Node**: an app's page stack plus any dialog, menu or popover over it, identified by the tree's structure (kinds and keys), not its values. A list with other rows is the same node; an empty list is a different one.
- **Edge**: an action that can run, Back, or a pick of one row of a list. The walker takes each through the input path (focus the stop and confirm, or tap inside its rect), so an edge tests what a user does. Breadth first, from each app's opening page.
- **Output**, generated and never hand-written: the graph, and per node its tree dump and a screenshot per tier (320×240 and a desk size).
- **Coverage** is edges taken over edges that exist.
- **The diff between two builds is the review of a UI change**: edges added, edges gone (a removed or broken feature), and per node what moved in the tree: a string that changed, a node placed elsewhere, a hint that went.

## 2. Checks on every settled screen

From the engine's placement, not from pixels. They are plain functions over what the engine reports after a frame, and run in three places: a fixture runs them after every frame of the existing host suite, so every screen a test already reaches is checked from the first day; the walker runs them at each node; the monkey after each action. A failure names the app, the page and the node.

- A node's text fits its rect by the one text path's measure (`text_width`), or is shortened with an ellipsis.
- Siblings do not overlap, and nothing is placed outside its parent or the screen.
- A dialog, menu, popover or toast does not cover the hint band or the bar.
- Every page has a way back, and the hint band names it where the tier shows hints.
- Focus is on a visible stop; every stop can be reached by keys, and its rect is at least the minimum tap size.
- Across the graph, one action has one label, one key and one icon, and pages of one kind title themselves the same way.

Each rule has a list of exceptions kept in the repo, so a finding is a new violation and a decision ("a toast may cover the hints", "a handheld's rows are 20 px") is made once. A stop's rect in a desk window is relative to the window, so the screen-bounds rule takes the window's origin. The text rule is the one that needs the engine's help: its walk has to report each text's measured width against the box it drew in; the rest read what the engine reports today.

## 3. Seeded monkey

Random taps, drags, keys, trackball steps and app open/close churn through the host's input driver, with time injected so a seed replays exactly.

- Weighted toward the engine's stops, plus uniformly random taps for hit-testing.
- It stops on: an exception or the stop card, a frame over budget (a hang), heap growth across open/close cycles, a store `sweep_store` does not accept at the end, and any check of section 2.
- A failure is a seed and its action log, cut down to the shortest replay, and lands as a test.
- It can start from any node the walker reached.

## 4. Pixels

The tree says what should be on screen, and the pixel goldens pin what the raster draws. Judging how a screen looks stays a review; the walker's per-node screenshots are the sheet for it, for every state, on both tiers.

Optional and last: read the text back from each screenshot with a small local vision model and compare it with the strings the tree drew. That catches a label the raster clipped or covered where the placement was right. The first comment has what such a reader can and cannot do.

## On glass

Screenshots over serial are slow, so a board gets the walker's smoke path (each node once, checks only) and failing monkey seeds replayed.

## Open questions

- What a board's engine can report over serial (the dump, the rects): to read in `native/moy_uitree` before the on-glass step.
- Node identity: which values belong to the structure.
- Fields: a small table of sample inputs per field kind.
- States that depend on timing (a tap mid-transition, a toast) are the monkey's, not the walker's.

## Order

1. The checks as a fixture over the existing host suite; what they find on the first run is the first list to triage.
2. Walker over one app, emitting the graph, the dumps, the screenshots and the coverage number.
3. The tree diff between two builds.
4. The monkey, with its stops and the checks.
5. The whole console walked, the graph regenerated like a ledger.
6. On-glass smoke and seed replay.
7. Optional: screenshot text read back against the tree.

## Comments (1)

### nikola-j — 2026-11-22

## Can a local vision model review screens? Measured 2026-11-22

Not as the reviewer. Up to 32B it flags every screen, flags none, or catches only the loud defects. A small one is usable as a sensor: it reads a screen's text well and spots garbage. The body's design follows from this.

**Setup.** RTX 4070 (12 GB), 32 GB RAM, llama.cpp with CUDA. Qwen3-VL 8B and 32B, both Q4_K_M. The 8B sits in VRAM: 1–3 s a screenshot. The 32B gets 26 of its 65 layers on the GPU: about 10 s for a screen it passes, 35–60 s for one it flags, and about 11 GB of RAM beside the VRAM.

**Test set.** 24 real screenshots (My Art and its two pages after their move to the engine: 12 states on 320×240 and on 1024×600), plus 15 copies of two of them with one defect injected each: a clipped label ×2, a missing label ×2, a noise block ×2, a doubled label, a misplaced card, a button over a button, a caption cut at the screen edge, a missing thumbnail, a stray coloured block, a card over a card, colliding key hints, colliding caption text. The prompts' defect classes were written from the same list, so the set favours the model.

| Model, approach | Injected caught (of 15) | Real screens flagged |
|---|---|---|
| 8B, open "find defects" prompt | 2 | 24 of 24 |
| 8B, strict prompt (what is normal, six defect classes, JSON out) | 0 | 0 of 24 |
| 8B, one yes/no question per call | 3 | 0 of 12 |
| 8B, its text listing compared in code with the clean screen's | 7 | misreads, below |
| 32B, strict prompt | 3 | 0 of 24 |
| 32B, the same rules without "most screens are fine, never guess" | 5 | 0 of 24 |
| 32B, one yes/no question per call | 3 | 1 of 12 |

- **8B as judge**: no usable setting; the wording moves it between always and never. Asked to list the text first, it wrote "Fish !" for a clipped "Fish tank" and "Wallpaper: Ro" for the cut caption, then reported no defects.
- **8B as reader**: its listing caught every clipped, covered or missing text but two (the doubled label and the colliding caption), and none of the six defects that leave the text alone. It dropped the clock from about half the 320×240 reads, so a naive comparison raises false alarms.
- **32B**: what it flags is right (no false alarm in 48 reviews of real screens), but it sees only the loud defects: both noise blocks, the stray block, the doubled label, the colliding caption. In no mode did it catch a clipped label, a missing label, the misplaced card, the button over a button, the caption cut at the edge, the missing thumbnail or the colliding key hints.
- **Yes/no questions**: reliable for noise and the stray block on both models, and for nothing else. One question ("are the cards lined up?") got the same answer from the 32B on all 27 screens and is not counted. The 32B answered a bare yes or no, the 8B in JSON.
- **Both models passed two real screens** where a menu and a toast cover the 320×240 hint band, with a defect class written for exactly that.
- Seen while building the set: on the desk, "Put in a game" opened from My Art titles its window "My Art", while the same kind of page from Paint is titled "Paint · Put in a story".

**Before/after pairs (8B).** Given the 24 before/after pairs of the same rewrite, whose review had found three differences (a slide count added to story cards, the desk content about 10 px higher, the handheld's menu covering the Close hint), it named the first, half-saw the third (the hint changed, not that the menu covers it) and missed the shift on whole screenshots. It also reported changes that were not there (recoloured buttons, a new icon) and one real one the review had not listed (the Menu hint gone while New drawing is focused). Feeding it only the crops a pixel diff marks removed its repetition loops and changed little else.

**What follows.** The defects the models miss are facts of placement: a string wider than its rect, two rects overlapping, an overlay over the hint band. The engine knows those exactly, so they are checks (section 2), not a model's job. Judging how a screen looks stays a review of the walker's screenshots.

<details><summary>The prompt that did best (32B: 5 of 15, no false alarm)</summary>

System:

> You review screenshots of Moybyte, a small handheld game console, for rendering defects. Check every label, card, button and bar in turn before you answer.

User, after the image (the first paragraph is the 1024×600 one; the handheld's names its top bar, caption line, key-hint bar and scroll bar, and says the image is enlarged 3×):

> This is the 1024x600 tablet. Normal on this screen: a top bar with the mascot, the running app's chip, wifi and battery icons and a clock; a dock of app icons with names down the left edge, and slivers of a second dock column showing from behind the app window; the app in a window with a title bar and minimise, maximise and close buttons; a caption line under the title bar; a status line and a row of action buttons along the bottom of the window.
>
> Also normal, never report these:
> - A grid of cards: each card is a thumbnail with a one-line label centred under it. The selected card has a blue outline. A small round badge on a card's corner marks the current wallpaper.
> - Lists and grids scroll, so the last row can be cut off or fade out at the bottom edge.
> - Menus, dialogs and toasts are drawn on top of dimmed content and hide the content behind them.
> - Text ending in '...' is shortened on purpose.
>
> Report a defect ONLY when you can see one of these on the screen:
> - clipped_text: a word chopped off mid-letter, or a label that stops short without '...'.
> - overlap: text drawn over other text, or one control drawn partly on top of another so that one of them is hard to read.
> - misplaced: one item clearly out of line with the others in its row or column.
> - missing: an item lacks something all its siblings have, such as a card with no label or a label with no thumbnail.
> - garbage: noise, a stray coloured block, or doubled or smeared text that belongs to no element.
> - covered_bar: a menu, dialog or toast drawn over the key-hint bar or the top bar, hiding part of it.
>
> For each defect give the exact text or element involved and where it is on the screen. If you see none, return an empty list.

The answer was held to a JSON list of `{type, element, where}` by the server's schema, at temperature 0. The strict variant's system prompt added: "Most screenshots you are shown are correct, so an empty defect list is the expected answer. Never guess: a defect you cannot point at on the screen is worse than a missed one."

</details>
