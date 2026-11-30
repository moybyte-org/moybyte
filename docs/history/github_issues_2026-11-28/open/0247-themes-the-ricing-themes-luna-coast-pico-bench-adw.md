# #247 — Themes: the ricing themes (Luna, Coast, Pico, Bench, Adw) as packages in moybyte-org/carts

- **State:** OPEN
- **Labels:** maturity:spec, area:launcher
- **Author:** nikola-j
- **Created:** 2026-11-01
- **Updated:** 2026-11-21
- **URL:** https://github.com/moybyte-org/moybyte/issues/247

## Description

The ricing themes ship as installable theme packages in moybyte-org/carts, not in the firmware (owner, 2026-10-15; `docs/theme_and_shell_2026-11.md` §1.3). They are not built yet.

**What:** Luna, Coast, Pico, Bench and Adw, each a theme package (format 2, `docs/theme_and_shell_2026-11.md` §2) carrying its own font files. Their mockups are in `docs/media/look_2026-10/` (`THEMES.md` has each theme's fields; GAPS 27-30 list what the engine lacks for them: frosted glass, vibrancy, the dock).

**Done when:**
- each package passes the loader and the readability check (`docs/theme_and_shell_2026-11.md` §6);
- it installs from the store and draws its PNG target;
- the store-install perf scenario (`--store`) is run on the T-Deck and a P4, with the numbers in #66 / #58.

The window strip fields `win.ink`, `win.ink_back`, `win.tshadow` and `win.h` are reserved for these themes (`docs/history/look_2026-10.md` step 13).

Build plan: `docs/history/look_2026-10.md` step 29.

## Comments (1)

### nikola-j — 2026-11-21

Owner decisions, 2026-11-21 (made while the UI tree work moved the window strip and the desk bar onto the C engine; that work is not on dev yet):

- **Pico is redesigned before it is built.** The mockup in `docs/media/look_2026-10/` is out ("the pico theme looks bad, it needs a redesign"). The direction is a theme in Picotron's spirit: one crisp pixel font, a small bold palette, flat 1 px chrome, everything on the pixel grid. An original theme in that style, not a copy of Picotron's artwork or branding. Mockups for the owner first.
- **Adw is the first theme built**, as the proof of the structure work: per-control window buttons, a centred title, the bar's centre slot. It needs no gradients.
- **The five stay store packages** (owner, 2026-10-15, restated).
- **The old frame styles' theme keys go.** `frame` and `surfaces` are removed from the format without a migration step, because there are no users yet. Their title and button drawing is already deleted on the UI tree branch: every frame style draws the one engine strip.
- **Window controls:** a theme may put close on the left (Coast, Bench). Whether Adw and Bench may drop minimise and maximise, as their mockups do, is not decided.
- **The dock is the cheap version:** a dragged window passes in front of the dock during the drag, and the dock draws over it again on release. Nothing is recomposed per frame.
- **Glass is the cheap version:** the backdrop region under the bar or dock is blurred once when the theme or wallpaper loads, and kept. There is no live blur.
- **Coast's large, light Calc result is in.**

A read-only inventory of each theme's fields against what the theme format and toolkit draw today found:
- the toolkit already has gradient, stepped and dithered fills;
- Mint (colours only) and Blocks need no work;
- Storybook is the Storybook app presenting a slide, not a theme.

What is missing, in order:
1. window buttons with their own look, a per-theme button order and a centred title, for all five (M);
2. a centre slot and text cells on the bar page (M);
3. gradient fills on buttons and keys, for Luna (M);
4. the bar's plates and start-button variants (M);
5. the dock (L, sized by the cheap version above).

About a dozen S-sized fields come on top of these, including pill tabs, a title text shadow and the Files list looks.
