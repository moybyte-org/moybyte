# #174 — Desk icon labels overflow their pill and vanish on a black-field wallpaper

- **State:** CLOSED
- **Labels:** maturity:prototype, area:wm
- **Author:** nikola-j
- **Created:** 2026-07-29
- **Updated:** 2026-09-18
- **Closed:** 2026-09-18
- **URL:** https://github.com/moybyte-org/moybyte/issues/174

## Description

Found while recording the README GIFs on the **Open Machine** wallpaper.

The desk icon column truncates its labels: **PROJECTS renders as PROJECT**,
**STORYBOOK as STORYBO**. Not a recording artifact — it will do this on real
hardware the moment anyone picks that wallpaper, and the P4 boots to the desk.

## Cause

Two independent things line up:

1. `wm_windowed._icon_rects` gives each label a **56px pill**, and `ui.chip`
   centres the text with `max(2, …)` — so a label wider than its pill
   **overflows rather than clipping**. This is true on every wallpaper; it has
   just been invisible.
2. The overflowing characters are drawn in `title_ink` = MOY64 index 0 =
   **pure black**. Open Machine`s default `field` is `"black"`, also index 0.
   Contrast for the overflow is **1.00 — identical colour**.

On `moy_night` the overflow landed on the night sky at 1.52:1: poor, but legible
enough that nobody noticed the labels were overflowing at all.

## Options, cheapest first

- widen the desk pill in `_icon_rects` (`cell_w`, currently `66·fs`)
- **clip or ellipsize in `ui.chip`** — text escaping its container is a bug on
  its own terms, independent of any wallpaper, so this is the one that fixes the
  class rather than the instance
- ship Open Machine with `"field": "dark_blue"` (its manifest already offers the
  choice) — restores the status quo without touching the shell, and fixes
  nothing

Deliberately not fixed while recording the GIFs: picking the option that most
flatters the footage is the wrong way to decide a shell behaviour that affects
both boards.

## Reproduce

```
.venv/bin/python tools/simulate_desktop.py --size 1024x600 --windowed
```

then Appearance → wallpaper → Open Machine. Or:
`tools/make_site_gifs.py --windowed --wallpaper open_machine --scene paint`

## Comments (1)

### nikola-j — 2026-09-18

Fixed on `dev`, and by the option the body called the one that fixes the class: **`ui.chip` clips**. A label wider than its rect is truncated to what fits (`CHIP_CLIP` in the metrics table) instead of escaping the chip — text leaving its container was a bug on its own terms, independent of any wallpaper. The desk column is label-wide as well, so PROJECTS and STORYBOOK are not truncated in the first place.

Guards: `tests/test_ui_toolkit.py` pins draw-what-fits for both the chip and the long-label row; `tests/test_wm_windowed.py` pins the label-wide desk column.
