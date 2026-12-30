"""The SHELL pixel goldens (#UI refactor 2026-08, Phase 0).

What this is, and what it is NOT
--------------------------------
This hashes the rendered SYSTEM canvas of every shell surface against bytes
STORED in the repo (`tests/shell_goldens/hashes.json`). That is the whole
point, and it is what makes it different in kind from the checks it must not
be confused with:

  * `tests/spec_conformance/hashes.json` pins the CART raster (320x240,
    the spec's recorded verb traces). It says nothing about a single shell pixel.
  * `tests/test_responsive_editors.py` builds TWO workstations *now* and
    compares them -- a live-vs-live A/B. A refactor that moves both arms
    passes green. It also asserts layout attributes against the constants in
    the module it is guarding (`lay.pg_span == P._PG_SPAN`), which is an
    oracle derived from the thing under test.
  * `tests/test_wm_windowed.py` compares two code paths in the same commit.

Only a hash of committed bytes can catch "the whole shell moved one pixel",
which is exactly the risk of transcribing hand-rolled widgets onto a toolkit.

The matrix, and why it is this one
----------------------------------
Eleven configurations, each ONE axis away from the T-Deck row or from
the windowed row, so a red golden names the axis by itself. A row that names
no theme draws the default seed, Moy (docs/history/look_2026-10.md step 27), in its
variant: Night where it is dark, Day where it is light. Every configuration renders the SAME surface
list (plus the two desk surfaces that only exist on the windowed tier), which
keeps the matrix a clean product instead of a pile of special cases.

  tdeck_320x240_fs1_dark   the T-Deck: shared canvas (sys IS game), font
                           scale 1, dark -- the smallest canvas the layout
                           formulas meet, so this is the reference row.
  tdeck_320x240_fs1_light  the SAME geometry, `variant="light"`. The variant
                           axis in isolation: any difference from the row
                           above is purely the token set. Before this file,
                           `variant="light"` appeared five times in the suite
                           and was NEVER followed by a draw -- a light panel
                           could render black-on-black and the suite stayed
                           green.
  guition_480x320_fs1_dark the Guition tier (#202): a fullscreen board whose
                           system canvas is NOT the game canvas. Zero host
                           coverage before this file; asserted only in
                           the on-glass suite, which runs only
                           with the board.
  guition_tapfloor_dark    the SAME Guition tier with its panel DIAGONAL
                           declared (3.5"), which is how a board opts in to
                           the #203 tap-target floor. One axis from the row
                           above: chrome_scale 2 against font_scale 1, so
                           these two rows together are the proof the mechanism
                           was built for -- the bar, the ≡ menu and the
                           Settings rows grew, and not one glyph did.
  guition_320x480_tapfloor_dark, guition_320x480_tapfloor_touchpad,
  guition_320x480_tapfloor_osk
                           the Guition S3 as it ships, held upright: the
                           tap-floor row's surfaces on its portrait glass,
                           then its touch pad under the game in the glass's
                           top half and the on-screen keyboard docked in the
                           lower half. One axis (the glass's orientation)
                           from guition_tapfloor_dark and its plans.
  big_960x720_fs3_dark     font_scale 3. fs=2 renders elsewhere but is never a
                           pinned reference and fs=3 never drew a shell frame
                           at all (`ui_widgets_2026-08.md` A-m6). 960x720 is
                           the smallest glass that offers fs=3: its room at
                           the scale is the T-Deck's 320x240
                           (layout_base.font_scales).
  p4_1024x600_fs2_dark the P4's declared 7.0" glass at font_scale 2 (so
                           the fs=2 rung is pinned here rather than in a
                           config of its own): its 512x300 over the scale is
                           under the desk's smallest glass
                           (layout_base.DESK_MIN_WH), so it is no desk and the
                           windowed tier the board asks for stands down to the
                           full-screen one on the handheld's metric class.
  p4_1024x600_cs2_fs1_windowed  the P4 AS SHIPPED: the desktop tier,
                           WindowedWM, plus the desk and a desk-with-one-window,
                           at font scale 1 and chrome size 1, whose layouts
                           run at the desk's unit of 2 (the `cs2` of every P4
                           row's name), on the desk's metric class
                           (layout_base.CLASSES).
  p4_1024x600_fs2_light  the fs2 row in the light variant. One axis
                           from that row (variant).
  p4_1024x600_cs2_fs1_contrast_light  the same, under the high-contrast seed
                           `contrast` (docs/history/look_2026-10.md step 26c): black
                           on white in the light variant, 2 px outlines, a
                           yellow focus outlined in black, Atkinson. One axis
                           (theme) from the as-shipped row in the light
                           variant.
  tdeck_320x240_fs1_moy_day, tdeck_320x240_fs1_moy_night,
  p4_1024x600_cs2_fs1_moy_day, p4_1024x600_cs2_fs1_moy_night
                           the `moy` seed (docs/history/look_2026-10.md step 5) in
                           its Day (light) and Night (dark) modes, the
                           T-Deck row and the P4 as shipped: RGB roles in the
                           block at indices 64..127 on every surface. One axis
                           (theme) from each row in its variant. The T-Deck's
                           Moy Day row is the browser's page besides
                           (`radio=False`): no radio and no gauge, so its bar's
                           cluster is the control center's icon.
  tdeck_320x240_fs1_blocks, p4_1024x600_cs2_fs1_blocks
                           the `blocks` seed (docs/history/look_2026-10.md step 26b),
                           one mode (light), the T-Deck row and the P4 as
                           shipped: Atkinson, the sunflower home, the Bauhaus
                           desk and its per-app tiles. One axis (theme) from
                           each row in the light variant.
  tdeck_320x240_fs1_moy_menus, p4_1024x600_cs2_fs1_moy_menus
                           the system menu and the pause menu
                           (docs/history/look_2026-10.md step 25a) in the `moy` seed's
                           Day, and only those surfaces (a config's `plan`):
                           the system menu over the home (the T-Deck) or the
                           desk (the P4), and the pause menu, the same with a
                           row of the game's own, and its Options
                           page over Star Catcher, held after a fixed run of
                           frames from a seeded `rnd` (the P4's in console
                           mode, where a game plays fullscreen).
  guition_p4_1280x800_windowed  the Guition P4's desk as shipped: the second
                           desk glass, on the same desk metrics as the P4.
                           One axis (the glass) from the as-shipped P4 row.
  guition_p4_800x1280_upright, p4_600x1024_upright  the two desk glasses held
                           upright (board.toml [panel] orientations).
  guition_p4_800x1280_upright_pages, p4_600x1024_upright_pages  the pages laid
                           out by a glass taller than wide, full screen: Paint,
                           its Shape and My Art; words on the wide one's
                           buttons, icons alone on the other's.
  p4_1024x600_render2_moy_day  the Moy Day row with `render.scale: 2`
                           (docs/history/look_2026-10.md step 9): the desk drawn on a
                           512x300 surface at the desk's metrics halved and
                           doubled onto the glass, which is what is hashed.
                           One axis (the render scale) from the Moy Day row.
  p4_1024x600_cs2_fs1_console  the P4 as shipped in CONSOLE mode
                           (docs/theme_and_shell_2026-11.md §8.1): the desk's PLAY,
                           then the T-Deck row's surfaces, every one
                           fullscreen at the P4's size. One axis (the mode)
                           from the as-shipped row.
  p4_1024x600_cs2_fs1_win95bar, p4_1024x600_cs2_fs1_gnomebar,
  p4_1024x600_cs2_fs1_twobars, tdeck_320x240_fs1_bottombar
                           the worked examples of docs/theme_and_shell_2026-11.md
                           §8.4 (2, 3, 4 and 6), each a package whose `layout`
                           the console picks (`layout_theme`): a bottom
                           taskbar with the chips beside the ≡, a top bar with
                           the clock centred, a top bar over a bottom verb
                           strip, and the T-Deck's bottom strip. One axis (the
                           layout) from the as-shipped P4 row and the T-Deck
                           row.
  p4_1024x600_cs2_fs1_popovers, tdeck_320x240_fs1_widget_pages
                           the bar widgets' components (§8), and only those
                           surfaces (a config's `plan`): over the as-shipped
                           P4 desk with a window, each widget's popover open
                           -- the calendar, the WIFI panel, the power rows, the
                           system menu; on the T-Deck, the same over console
                           mode's home.
  p4_1024x600_cs2_fs1_desk_popovers
                           every desk popover over the desk with a window,
                           each also at its fullest: the calendar (a
                           five-week month, then a six-week one), Wi-Fi
                           (the host's networks, then ten), the battery's
                           rows, a compiled program's status menu (four
                           rows, then eight) and Music's.
  tdeck_320x240_fs1_pages, p4_1024x600_cs2_fs1_pages
                           the pages a console shows only with a device, a
                           record or a moment the other plans have none of
                           (a config's `plan`, PAGES_HANDHELD and PAGES_DESK):
                           Settings' Time zone, Paired browsers, Bluetooth,
                           Last crash, USB drive, Console password and
                           Services over stand-ins, the update screen,
                           Paint's Put in a game and Put in a story, the
                           Editor's Files, the theme mode's Config, the
                           loading pill, and the screen saver (the T-Deck)
                           or the chevron's tooltip under a mouse (the P4).
  tdeck_320x240_fs1_sidebar, p4_1024x600_cs2_fs1_sidebar
                           §8.4's fifth example, a thin left bar beside the
                           top bar, over the home and Settings on the T-Deck
                           and the desk, a window and the home on the P4. One
                           axis (the layout) from the T-Deck row and the
                           as-shipped P4 row.
  p4_1024x600_cs2_fs1_large, guition_p4_1280x800_large
                           a full-screen game under Settings' Game picture,
                           Large: beside the touch pad, under its stick,
                           alone and paused, and Settings with that row.
  p4_1024x600_wide_*, guition_p4_1280x800_wide_*
                           Settings and Appearance over the whole of a wide
                           glass, their rows in a column, in every theme.
  tdeck_320x240_fs1_homegrid, p4_1024x600_cs2_fs1_homegrid
                           the home in its GRID arrangement (the layout's
                           `home`, docs/theme_and_shell_2026-11.md §8.10), one
                           surface a tab -- Games, Mine, Apps, Make -- on the
                           T-Deck and on the as-shipped P4 in console mode.
                           One axis (the arrangement) from those rows.
  tdeck_320x240_fs1_homeicons, p4_1024x600_cs2_fs1_homeicons
                           the home in its ICONS arrangement, the same four
                           surfaces on the same two configs: one axis (the
                           arrangement) from the grid's rows.

The last two were added before theming's first phase
(`docs/history/theming_2026-09.md` §9), so the phases that hold the goldens hold
them on the tier and the variant every restyle reaches.

Determinism
-----------
Everything time-dependent is pinned rather than tolerated (the repo rule:
dt is INJECTED, never read from a clock -- `ScrollRegion` is the precedent):

  * dt is the fixed `_DT`; no surface reads a clock for its own animation.
  * the wall clock is a constant: `capture` pins `wallclock`'s instant
    (`_NOW`) for the whole config, from its console's boot on, and every
    workstation `_build` makes has `bar_layer.clock_text` and `today` bound
    to constants from its first frame (`_pin_clock`). The OS bar prints a
    live HH:MM, and a minute boundary between two renders is a real flake
    that has taken CI down before (see `test_responsive_editors._quiesce`).
  * what a config's plan leaves in a process-wide app (Music's `STREAM`,
    the status items) is put back as `_build` starts, so a surface hashes
    the same whatever ran on the worker before it.
  * every transient overlay is cleared each frame (`_quiesce`): the toast, the
    confetti/egg timers, the achievements list, the system menu, About, the
    notice banner, the FPS/perf HUDs, the cursor.
  * `cover_cache._COVER_SLICE_MS` is raised so every home and home-window cover builds
    within its frame: tests/conftest.py's `_cover_budget_unbounded` does it for
    every test of the suite, tools/look_shots.py with `_COVER_SLICE_UNBOUNDED`.
    This is load-bearing, not belt-and-braces: the cover build is a per-frame
    TIME budget, and the launcher home hashes differently at a 1ms slice than
    at 5ms. Left alone, these goldens would be a function of how fast the
    machine is.
  * the tick clock stands still while a config is captured (`stopped_clock`):
    a cart's ticks and `time()`, a flash or a banner that expires, and every
    per-frame time slice would otherwise follow how busy the machine is --
    under a loaded preflight the paused game under the status bar and the
    junior map's undo flash drew other pixels than on a quiet one.
  * each surface is rendered until two consecutive frames are byte-identical
    and took the same draws
    (cap `_MAX_FRAMES`); a surface that never settles FAILS by name rather
    than silently baking in whichever frame it was caught on.

Deliberately NOT covered
------------------------
  * A RUNNING cart. That is the game domain -- pinned by
    `tests/test_spec_conformance.py` against the spec's own goldens -- and
    seed carts are free to use `rnd()`, so it is not deterministic here.
  * The OTA update screen's live phases (checking, downloading, flashing):
    a network state machine. The `pages` plan draws its two still ones, an
    image on the card and one that goes on by cable, over a stand-in
    updater.

The draw budgets
----------------
Beside each hash, `tests/shell_goldens/counts.json` pins two pairs of (fills,
texts) through the canvases' native gates (`gate_counts`), the glass's, the
run's and each desk window's together: `whole`, the most of each any frame of
the surface's render drew, and `rest`, the settled frame's. Pixels can hold
while the work to draw them grows, and a page that rests at nothing says
nothing of what its whole draw costs. A pair that moves fails by name, and is
re-pinned by the same command as the hashes. Not in the numbers: a Lua app's
draws (its run draws through a row of its own, native/moy_ui/moy_ui_run.c, so
Moy Mesh reads 0), a picture blitted, and what a plan's own frames drew before
the render began.

No frame of a surface's render draws more than one focus mark (the
engine's count, `ui_draw.marks`): a screen shows one, and a window behind draws none
(docs/media/look_2026-10/DESIGN.md, the marks). The window manager clears
the marks while a window behind draws, so a second mark is an app's.

What moves these goldens (so a red one is diagnosable)
-----------------------------------------------------
Three things, in descending order of likelihood: a shell DRAW change; a
`system_carts/` edit (the surfaces show real seeded content -- the shelf, the
home window and every Editor tab render the seeded store, and the Editor tabs
render `Star Catcher` specifically); and a font/palette change.

Every row draws through the toolkit and the `*Layout` formulas, the T-Deck's
320x240 included: the frozen 320x240 branches (`_base`) retired with theming
phase 3 step 4 (docs/history/theming_2026-09.md §9), so a widget or a layout formula
change moves the T-Deck rows as it moves the others.

Re-baselining is a DELIBERATE act
---------------------------------
    MOYBYTE_UPDATE_GOLDENS=1 .venv/bin/python -m pytest tests/test_shell_goldens.py -p no:xdist
or  .venv/bin/python -m pytest tests/test_shell_goldens.py --update-goldens -p no:xdist

Nothing re-baselines automatically. If a golden moves and you cannot say in
one sentence which pixel moved and why, the change is a revert, not an update
(`docs/history/ui_refactor_2026-08.md` Section 8). A failure writes each
moved surface as a PNG and prints the command that shows it against a ref:
`tools/golden_diff.py REF` (before, after and a marked diff, with an index
page; `tests/pixel_goldens.py`).
"""

import hashlib
import json
import os
import shutil
from pathlib import Path

import pytest

import pixel_goldens
from cart_store_fixtures import INDEX_URL, MemNet, snapshot
from ws_helpers import open_cart, select_on_home, settle_badges, ship_shelf, stopped_clock
from runtime import crash_guard

ROOT = Path(__file__).resolve().parent.parent
_CRASH_NATIVE = crash_guard._native     # the kernel's crash record as the host has it
GOLDEN_DIR = Path(__file__).resolve().parent / "shell_goldens"
GOLDEN_FILE = GOLDEN_DIR / "hashes.json"
# The draw budgets, config -> surface -> [whole, rest] (the header's section).
COUNTS_FILE = GOLDEN_DIR / "counts.json"
_PAIRS = ("whole", "rest")

UPDATE_ENV = "MOYBYTE_UPDATE_GOLDENS"
REBASELINE_CMD = (
    "MOYBYTE_UPDATE_GOLDENS=1 .venv/bin/python -m pytest "
    "tests/test_shell_goldens.py -p no:xdist")

_DT = 1.0 / 30.0          # the injected frame delta; never a clock
_MAX_FRAMES = 10          # settle cap: Appearance draws a theme card's preview a frame
_CLOCK = "00:00"          # the pinned OS-bar clock text
_NOW = 1791936000         # the pinned wall clock: _DATE's midnight, UTC
_TICKS = 100000           # the tick clock, stopped there (`stopped_clock`)
_COVER_SLICE_UNBOUNDED = 10 ** 9   # ms: build every cover in its own frame

# The cart whose Editor tabs are rendered: a seeded GAME with a sprite sheet
# and cards. It has no tilemap, scene or sound bank, so those tabs render
# their empty state.
_EDITOR_CART = "Star Catcher"

# Seed carts the golden matrix deliberately does NOT show.
#
# The home, the home window and the desk icon column render REAL
# seeded content (see "What moves these goldens" above), so without this list
# these 116 goldens are a function of `system_carts/` and merely ADDING a cart
# turns six configurations red for a reason that is not a pixel. That is the
# worst kind of red: it trains the reader to re-baseline, which is precisely the
# laundering this file exists to prevent.
#
# So a content addition is either EXCLUDED here -- one line, with a `why`, the
# `board.toml` deny convention -- or deliberately re-baselined. Both are
# decisions; neither is a shrug. Excluding a cart costs nothing this file
# measures: no golden here renders a cart's own pixels (a running cart is the
# game domain, pinned by tests/test_spec_conformance.py), only the tile the
# shelf draws for it, and the seed set's tiles already exercise every shelf
# branch there is. Empty today, and deliberately kept: the mechanism is what
# makes the choice above a decision rather than a shrug.
#
# The test fixtures (`"moybyte": {"fixture": true}`) are left out by rule, not
# listed (ws_helpers.ship_shelf): the host seeds them, but no console image
# carries one, so the shelf these goldens draw is a board's. Notes lived here as "the #181 demo
# cart" until step 3 of docs/theme_and_shell_2026-11.md §10 made it the console's ONE
# text app -- a shipped surface with a golden of its own (`app_notes`), which
# is exactly the case an exclusion must not cover.
GOLDEN_EXCLUDE = {}

# The Editor tab ladder and the system-app roster. Both are pinned against the
# live registries below (test_tab_ladder_is_fully_covered /
# test_every_registered_app_is_covered), so adding a tab or an app without
# adding its golden is a red test rather than a silent coverage hole.
TABS = ("cards", "blocks", "code", "paint", "map", "scene", "music")
APPS = ("artwork", "myart", "appearance", "storybook", "files", "handbook", "getcarts", "jukebox",
        "terminal")

# Apps that are CARTS, not registered layers (#181): rendered by RUNNING them,
# so what these hash is the app bar over a cart's own 320x240 raster, composited
# and scaled by the tier. `APPS` above is pinned against `ws._apps_by_id`; these
# deliberately are not in it, and are pinned against the STORE instead
# (test_every_app_cart_is_covered), which is where a cart's identity lives.
#
# The "a running cart is not covered here" note above still holds for GAMES: a
# game is the spec's domain and free to use rnd(). An app cart draws a settled
# surface out of stored content, which is what every other row here does.
APP_CARTS = (("calc", "Calc"), ("notes", "Notes"))


def _close_run_window(ws):
    if "desktop" in getattr(ws.wm, "windows", {}):
        ws.wm.close_window_kind("desktop")


def _open_calc(ws):
    """Calc, a cart: opened as the desk's icon and the home's Apps tab open it."""
    ws.open(next(c for c in ws.carts.all if c["title"] == "Calc"))

# Moy Mesh, an installable app (moybyte-org/carts' carts/moymesh/, its copy the
# fixture): a Lua window over a Lua service, installed into the store last,
# so every surface before it draws the seed set alone.
MESH_APP = str(Path(__file__).resolve().parent / "fixtures" / "apps" / "moymesh.moy")

# The WEB CONSOLE connection screen (#197) is rendered LAST, and with a fake
# service, for two reasons that are both about not moving the other 87 hashes:
# injecting `ws.webhost` makes the Settings row appear, and parking the glass
# calls go_home. Every other surface is already captured by then.
#
# Both the pin and the address are FIXED here. They are not decoration -- they
# are the QR's input, and a minted pin would re-encode a different matrix on
# every run, which is the one way this surface could be non-deterministic.
GOLDEN_LINK = "#t=q1w2e3r4t5y6u7i8o9p0aa&b=zxcvbnmasdf"
GOLDEN_URL = "http://192.168.1.151/"

# The TEXT CONSOLE (docs/history/text_editing_2026-09.md step 6), rendered as a real
# SCRIPT RUN. It is the one running cart in this matrix, and the exception is
# principled: a script has no `_draw`, so every pixel on it is the SHELL's --
# the scrollback, the prompt and the symbol palette -- and none of it reads a
# clock or `rnd()`. The script prints two fixed lines and then waits on
# `input()`, which is the state the surface is interesting in.
GOLDEN_SCRIPT_NAME = "say_hello.py"
GOLDEN_SCRIPT = (
    "print('a script is a cart with no folder')\n"
    "print('RUN wraps it on the fly')\n"
    "def _update(dt):\n"
    "    name = input('your name? ')\n"
    "    if name is not None:\n"
    "        print('hello ' + name)\n")


class _GoldenWebHost:
    """The `serving`/`start`/`stop`/`url`/`paired_url` contract the console's
    webhost verbs use, over a fixed address."""

    serving = False
    browsing = False
    error = None

    def start(self):
        self.serving = True

    def stop(self):
        self.serving = False

    def url(self):
        return GOLDEN_URL

    def paired_url(self):
        return GOLDEN_URL + GOLDEN_LINK


# `diagonal_in` is the board fact behind the #203 tap-target floor; None is
# every tier that does not declare one, i.e. chrome on the font scale.
# The default seed's bar, for a config that changes only the home's
# arrangement (a layout is set whole, its bars with it).
_DEFAULT_BARS = [{"edge": "top", "size": 18, "left": ["menu", "chips", "zone"],
                  "right": ["close", "wifi", "battery", "clock"]}]

# docs/theme_and_shell_2026-11.md §8.4's fifth example: a thin left bar beside
# a top bar that keeps the zone.
_SIDE_BARS = [{"edge": "top", "size": 18, "left": ["zone"], "right": ["close", "wifi"]},
              {"edge": "left", "size": 24, "left": ["menu", "separator"],
               "right": ["clock", "battery"]}]

# The inputs a T-Deck config's console declares (Workstation.use_inputs), as
# its board does: the hints draw its keyboard's keys.
TDECK_INPUTS = (("local", "tdeck"),)

CONFIGS = {
    "tdeck_320x240_fs1_dark": dict(
        sys_size=None, font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, appearance=True, card=True),
    "tdeck_320x240_fs1_light": dict(
        sys_size=None, font_scale=1, windowed=False, variant="light",
        diagonal_in=None, appearance=True),
    "guition_480x320_fs1_dark": dict(
        sys_size=(480, 320), font_scale=1, windowed=False, variant="dark",
        diagonal_in=None),
    "guition_tapfloor_dark": dict(
        sys_size=(480, 320), font_scale=1, windowed=False, variant="dark",
        diagonal_in=3.5),
    "guition_320x480_tapfloor_dark": dict(
        sys_size=(320, 480), font_scale=1, windowed=False, variant="dark",
        diagonal_in=3.5),
    "big_960x720_fs3_dark": dict(
        sys_size=(960, 720), font_scale=3, windowed=False, variant="dark",
        diagonal_in=None),
    "p4_1024x600_fs2_dark": dict(
        sys_size=(1024, 600), font_scale=2, windowed=False, variant="dark",
        diagonal_in=7.0),
    "p4_1024x600_cs2_fs1_windowed": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, appearance=True, card=True),
    "p4_1024x600_fs2_light": dict(
        sys_size=(1024, 600), font_scale=2, windowed=False, variant="light",
        diagonal_in=7.0),
    "p4_1024x600_cs2_fs1_contrast_light": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="light",
        diagonal_in=7.0, theme="contrast"),
    "p4_1024x600_cs2_fs1_console": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, console=True),
    "p4_1024x600_cs2_fs1_win95bar": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, layout=[
            {"edge": "bottom", "size": 22,
             "left": ["menu", "separator", "chips", "zone"],
             "right": ["close", "wifi", "battery", "clock"]}]),
    "p4_1024x600_cs2_fs1_gnomebar": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, layout=[
            {"edge": "top", "size": 18, "left": ["zone"], "center": ["clock"],
             "right": ["wifi", "battery", "close", "menu"]}]),
    "p4_1024x600_cs2_fs1_twobars": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, layout=[
            {"edge": "top", "size": 18, "left": ["title"],
             "right": ["clock", "close", "menu", "wifi", "battery"]},
            {"edge": "bottom", "size": 18, "left": ["zone"]}]),
    "tdeck_320x240_fs1_bottombar": dict(
        sys_size=None, font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, layout=[
            {"edge": "bottom", "size": 18, "left": ["menu", "zone"],
             "right": ["clock", "close", "battery"]}]),
    "tdeck_320x240_fs1_homegrid": dict(
        sys_size=None, font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, layout=_DEFAULT_BARS, home="grid", plan="home"),
    "p4_1024x600_cs2_fs1_homegrid": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, layout=_DEFAULT_BARS, home="grid", plan="home"),
    "tdeck_320x240_fs1_homeicons": dict(
        sys_size=None, font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, layout=_DEFAULT_BARS, home="icons", plan="home"),
    "p4_1024x600_cs2_fs1_homeicons": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, layout=_DEFAULT_BARS, home="icons", plan="home"),
    "p4_1024x600_cs2_fs1_popovers": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, plan="popovers"),
    "p4_1024x600_cs2_fs1_desk_popovers": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, plan="desk_popovers"),
    # Editor Junior on the P4's desk (docs/media/editor_2026-12/README.md):
    # its frame, the pickers, the keys' ring, the words, a bump rule and the
    # full Editor's band after Grow
    "p4_1024x600_cs2_fs1_junior": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, plan="junior"),
    # Editor Junior in a desk window, not maximised: the game beside the
    # work area, the Play column in its place, and each page at the window's
    # least size
    "p4_1024x600_cs2_fs1_junior_window": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, plan="junior_window"),
    # Editor Junior with more than fits, slid, and what is drawn over its page
    "p4_1024x600_cs2_fs1_junior_over": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, plan="junior_over"),
    # Editor Junior on a handheld (docs/media/junior_small_2026-12.md)
    "tdeck_320x240_fs1_junior": dict(
        sys_size=None, font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, plan="junior_small"),
    "tdeck_320x240_fs1_junior_light": dict(
        sys_size=None, font_scale=1, windowed=False, variant="light",
        diagonal_in=None, plan="junior_small"),
    "guition_320x480_tapfloor_junior": dict(
        sys_size=(320, 480), font_scale=1, windowed=False, variant="dark",
        diagonal_in=3.5, plan="junior_small"),
    "tdeck_320x240_fs1_widget_pages": dict(
        sys_size=None, font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, plan="widget_pages"),
    "tdeck_320x240_fs1_moy_day": dict(radio=False,
        sys_size=None, font_scale=1, windowed=False, variant="light",
        diagonal_in=None, theme="moy"),
    "tdeck_320x240_fs1_moy_night": dict(
        sys_size=None, font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, theme="moy"),
    "p4_1024x600_cs2_fs1_moy_day": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="light",
        diagonal_in=7.0, theme="moy"),
    "p4_1024x600_cs2_fs1_moy_night": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, theme="moy"),
    "tdeck_320x240_fs1_status": dict(
        sys_size=None, font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, plan="status"),
    "p4_1024x600_cs2_fs1_status": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, plan="status"),
    "tdeck_320x240_fs1_net": dict(
        sys_size=None, font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, plan="net"),
    "p4_1024x600_cs2_fs1_net": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, plan="net"),
    "p4_1024x600_cs2_fs1_net_console": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, console=True, plan="net"),
    "tdeck_320x240_fs1_music": dict(
        sys_size=None, font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, plan="music"),
    "p4_1024x600_cs2_fs1_music": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, plan="music"),
    "guition_480x320_fs1_music": dict(
        sys_size=(480, 320), font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, plan="music_noaudio"),
    "p4_1024x600_cs2_fs1_procs": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, plan="procs"),
    "tdeck_320x240_fs1_tasks": dict(
        sys_size=None, font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, plan="tasks"),
    "guition_480x320_fs1_tasks": dict(
        sys_size=(480, 320), font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, plan="tasks"),
    "p4_1024x600_cs2_fs1_tasks": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, plan="tasks"),
    "guition_p4_1280x800_tasks": dict(
        sys_size=(1280, 800), font_scale=1, windowed=True, variant="dark",
        diagonal_in=10.1, plan="tasks"),
    "tdeck_320x240_fs1_moy_menus": dict(
        sys_size=None, font_scale=1, windowed=False, variant="light",
        diagonal_in=None, theme="moy", plan="menus"),
    "p4_1024x600_cs2_fs1_moy_menus": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="light",
        diagonal_in=7.0, theme="moy", plan="menus"),
    "tdeck_320x240_fs1_blocks": dict(
        sys_size=None, font_scale=1, windowed=False, variant="light",
        diagonal_in=None, theme="blocks"),
    "p4_1024x600_cs2_fs1_blocks": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="light",
        diagonal_in=7.0, theme="blocks"),
    "guition_p4_1280x800_windowed": dict(
        sys_size=(1280, 800), font_scale=1, windowed=True, variant="dark",
        diagonal_in=10.1),
    "guition_p4_800x1280_upright": dict(
        sys_size=(800, 1280), font_scale=1, windowed=True, variant="dark",
        diagonal_in=10.1),
    "p4_600x1024_upright": dict(
        sys_size=(600, 1024), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0),
    "guition_p4_800x1280_upright_pages": dict(
        sys_size=(800, 1280), font_scale=1, windowed=True, variant="light",
        diagonal_in=10.1, plan="upright"),
    "p4_600x1024_upright_pages": dict(
        sys_size=(600, 1024), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, plan="upright"),
    # The touch pad beside a game (runtime/shell/touch_pad.py) on a console
    # played by touch: the P4's full-screen play, its stick held, a desk
    # game window and Junior's row; the Guition's bands at its tap floor
    "p4_1024x600_cs2_fs1_touchpad": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, plan="touchpad"),
    # Settings' Game picture, Large, on a P4 held sideways: a full-screen game
    # by sixteenths beside the touch pad, under its stick, alone, and paused
    "p4_1024x600_cs2_fs1_large": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, plan="large"),
    "guition_p4_1280x800_large": dict(
        sys_size=(1280, 800), font_scale=1, windowed=True, variant="dark",
        diagonal_in=10.1, plan="large"),
    "guition_tapfloor_touchpad": dict(
        sys_size=(480, 320), font_scale=1, windowed=False, variant="dark",
        diagonal_in=3.5, plan="touchpad"),
    # The Guition S3 held upright: the game in the glass's top half and the
    # pad under it, the on-screen keyboard docked in the lower half
    "guition_320x480_tapfloor_touchpad": dict(
        sys_size=(320, 480), font_scale=1, windowed=False, variant="dark",
        diagonal_in=3.5, plan="touchpad"),
    "guition_320x480_tapfloor_osk": dict(
        sys_size=(320, 480), font_scale=1, windowed=False, variant="dark",
        diagonal_in=3.5, plan="osk", touch=True),
    "cores3_320x240_fs1_osk": dict(
        sys_size=None, font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, plan="osk"),
    # The CoreS3's menu button (input review 2026-12, change 9): its pad
    # reaches a thing's menu only by Select+A, so the focused card and row
    # draw that chord's twin
    "cores3_320x240_fs1_twin": dict(
        sys_size=None, font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, plan="twin", twin=True),
    "p4_1024x600_cs2_fs1_osk": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, plan="osk"),
    # A gamepad the input in use (#242): the surfaces a first-time user
    # meets, their bands in the pad's keys, on the T-Deck's canvas and the
    # P4's desk
    "tdeck_320x240_fs1_pad": dict(
        sys_size=None, font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, plan="pad"),
    "p4_1024x600_cs2_fs1_pad": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, plan="pad"),
    # The first-run setup (runtime/system/setup_ui.py), one surface a step,
    # over the T-Deck's home and the P4's desk
    "tdeck_320x240_fs1_setup": dict(
        sys_size=None, font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, plan="setup"),
    "p4_1024x600_cs2_fs1_setup": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, plan="setup"),
    # The kids desk (#354 step 3): its home's tabs, the desk's column and
    # Projects (the P4's), and its Settings
    "tdeck_320x240_fs1_kids": dict(
        sys_size=None, font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, plan="kids"),
    "p4_1024x600_cs2_fs1_kids": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, plan="kids"),
    # Settings over the whole of a wide glass, its rows in a column (`_wide_plan`)
    **{"%s_wide_%s" % (glass, theme): dict(
        sys_size=size, font_scale=1, windowed=True, variant="light",
        diagonal_in=inch, theme=theme, plan="wide")
       for glass, size, inch in (("p4_1024x600", (1024, 600), 7.0), ("guition_p4_1280x800", (1280, 800), 10.1))
       for theme in ("moy", "blocks", "contrast", "window", "printed")},
    # The pages only a device, a record or a moment shows (`PAGES_*`)
    "tdeck_320x240_fs1_pages": dict(
        sys_size=None, font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, plan="pages"),
    "p4_1024x600_cs2_fs1_pages": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, plan="pages"),
    # A side bar beside the top bar (`SIDEBAR_*`)
    "tdeck_320x240_fs1_sidebar": dict(
        sys_size=None, font_scale=1, windowed=False, variant="dark",
        diagonal_in=None, layout=_SIDE_BARS, plan="sidebar"),
    "p4_1024x600_cs2_fs1_sidebar": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="dark",
        diagonal_in=7.0, layout=_SIDE_BARS, plan="sidebar"),
    "p4_1024x600_render2_moy_day": dict(
        sys_size=(1024, 600), font_scale=1, windowed=True, variant="light",
        diagonal_in=7.0, theme="moy", render=2),
}

# The bar widgets that open a component (docs/theme_and_shell_2026-11.md §8.6), in
# the order the two `plan` configs render them: a popover each over the desk
# (`popovers`) and over console mode's home (`widget_pages`).
WIDGETS = ("clock", "wifi", "control", "menu")
HOME_TAB_IDS = ("games", "mine", "apps", "make")
_DATE = (2026, 10, 14)    # the pinned calendar day

# The config test_editor_tabs_render_independently sweeps: the largest handheld,
# where #216 showed.
_INDEPENDENCE_CONFIG = "big_960x720_fs3_dark"


def _axes(cfg):
    """The one-line axis description quoted in a failure message."""
    w, h = cfg["sys_size"] or (320, 240)
    return "size=%dx%d font_scale=%d variant=%s tier=%s diagonal=%s theme=%s layout=%s" % (
        w, h, cfg["font_scale"], cfg["variant"],
        ("console" if cfg.get("console") else "windowed") if cfg["windowed"]
        else "fullscreen",
        cfg["diagonal_in"] or "-", cfg.get("theme", "moy"),
        _layout_name(cfg) or "the theme's")


def _layout_name(cfg):
    """The package a config's `layout` is installed as (its `layout_name`,
    else its row's name's last word), or None."""
    if "layout" not in cfg:
        return None
    if "layout_name" in cfg:
        return cfg["layout_name"]
    return [k for k, v in CONFIGS.items() if v is cfg][0].rsplit("_", 1)[-1]


# ---------------------------------------------------------------------------
# capture
# ---------------------------------------------------------------------------

def _quiesce(ws):
    """Strip every transient + clock-driven thing off the frame.

    Called before EVERY frame, not once per surface: opening a cart or an app
    notes achievements, which can re-arm the unlock banner mid-sequence. A
    surface that IS the banner or About sets `_golden_toast` or
    `_golden_about` to keep it."""
    if ws.pointer is not None:
        # A mouse parked at the centre, hidden: live on every frame. A touch
        # lingers only POINTER_LINGER_MS of wall clock after the pointer's
        # init, so its hover would last as long as the machine is fast.
        ws.pointer.visible = False
        ws.pointer.hovers = True
    if not getattr(ws, "_golden_toast", False):
        settle_badges(ws)
        ws.toast_until = 0
    ws.show_fps = False
    ws.perf_hud = False
    ws.perf_capture = False
    if not getattr(ws, "_golden_popover", False):
        ws.sysmenu.open = False
    if not getattr(ws, "_golden_about", False):
        ws.about = False
    ws.notice_up = None
    ws._notice_until = 0
    _pin_clock(ws)


def _pin_clock(ws):
    """The bar's HH:MM and day as constants. Bind the accessors -- pinning
    the clock's cache does NOT work (bar_layer reads the clock again once its
    hold runs out, so a sentinel only forces a recompute)."""
    ws.bar_layer.clock_text = lambda: _CLOCK
    ws.bar_layer.today = lambda: _DATE


_DRAWN = {}             # (config, surface) -> [whole, rest], a [fills, texts] each
_MARKED = {}            # (config, surface) -> the most focus marks one frame drew


def _canvases(ws):
    """Every canvas the console draws on: the glass's, the run's and each
    desk window's."""
    wins = getattr(ws.wm, "windows", None) or {}
    every = [ws.sys_canvas, ws.run.canvas] + [w.buf for w in wins.values()]
    return list({id(cv): cv for cv in every if hasattr(cv, "gate_counts")}.values())


def _render(ws, surface, config_name):
    """Draw until two consecutive frames are byte-identical and took the same
    draws; hash that frame. The two pairs of the draw budgets go to `_DRAWN`."""
    prev = None
    whole = [0, 0]
    marked = 0
    for _ in range(_MAX_FRAMES):
        _quiesce(ws)
        ws.mark_dirty()                 # defeat the #44 redraw gate
        for cv in _canvases(ws):
            cv.gate_counts_reset()
        _ui().marks(None, True)
        ws.frame(_DT)
        marked = max(marked, _ui().marks()[1])
        rest = [sum(n) for n in zip(*(cv.gate_counts()[:2] for cv in _canvases(ws)))]
        whole = [max(w, n) for w, n in zip(whole, rest)]
        cur = bytes(ws.glass_canvas._buf), rest
        if cur == prev:
            _DRAWN[(config_name, surface)] = [whole, rest]
            _MARKED[(config_name, surface)] = marked
            return hashlib.sha256(cur[0]).hexdigest()
        prev = cur
    raise AssertionError(
        "shell golden surface %r (config %r) never settled: %d frames drawn "
        "and the last two still differ, in pixels or in draws. Something on it is animating or "
        "time-dependent; pin it (inject dt) or exclude it with a comment "
        "naming what and why." % (surface, config_name, _MAX_FRAMES))


def _editor_tab_hash(ws, tab):
    """Open the Editor on the pinned cart at `tab` and hash the settled frame --
    the same two calls `_surface_plan`'s per-tab `enter` makes."""
    ws.open_in_editor(_cart_by_title(ws, _EDITOR_CART))
    ws.text.set_menu_view(tab)
    return _render(ws, "editor_" + tab, _INDEPENDENCE_CONFIG)


def _cart_by_title(ws, title):
    for cart in ws.carts.all:
        if cart.get("title") == title:
            return cart
    raise AssertionError("seed cart not found: " + title)


def _network_off():
    """No SSH server, and no status item of the console's services."""
    from runtime import ssh_service, net_item
    ssh_service._N = None
    ssh_service._state["serving"] = False
    ssh_service._state["name"] = None
    net_item.NET.attach(None)


def _build(cfg, carts_dir):
    from runtime import host_app
    from runtime.status_items import ITEMS
    from runtime import music_app
    music_app.STREAM._end()             # nor what Music played
    music_app.STREAM.face = None
    music_app.STREAM.stations = music_app.STATIONS
    music_app.STREAM.section = None     # nor the last console's section and app
    music_app.STREAM.on_change = None
    music_app.STREAM.tick = 0           # nor how far a connecting pulse had run
    for it in ITEMS.slots:              # no app's status item outlives its config
        if it.pid:
            ITEMS._free(it)
    _network_off()                      # nor the SSH server a net config faked
    ws = host_app.build_workstation(
        str(carts_dir), sys_size=cfg["sys_size"],
        font_scale=cfg["font_scale"], windowed=cfg["windowed"],
        panel_diagonal_in=cfg["diagonal_in"])
    _pin_clock(ws)
    if cfg["sys_size"] in _GAUGED and cfg.get("radio", True):
        ws.battery = _Gauge()
    if not cfg.get("radio", True):
        ws.wifi = None
    if cfg["sys_size"] is None:
        ws.use_inputs(TDECK_INPUTS)     # the T-Deck's canvas, its keyboard's keys
    pick_layout(ws, cfg)
    from runtime import ui_draw
    ui_draw.menu_twin(bool(cfg.get("twin")))      # a board's define, the CoreS3's (`_leave`)
    theme = cfg.get("theme", ws.look.theme_name)
    if cfg.get("render", 1) != 1:
        # A package of the config's theme asking for its render scale.
        import moy_ui                  # registered by the runtime package
        name = theme + "-x%d" % cfg["render"]
        rc, _notes = moy_ui.theme_install(json.dumps(
            {"format": 2, "name": name, "inherits": theme,
             "look": {"render": {"scale": cfg["render"]}}}).encode())
        assert rc == 0, name
        theme = name
    # persist=False: the two tdeck rows must differ by the token set ALONE, so
    # neither may leave a theme_variant behind in its store.
    ws.look.set_theme(theme, persist=False, variant=cfg["variant"])
    ship_shelf(ws, "device")            # a board's shelf: no test fixture
    keep = [c for c in ws.carts.all if c.get("title") not in GOLDEN_EXCLUDE]
    if len(keep) != len(ws.carts.all):
        ws.carts.apply(keep)            # pin the roster -- see GOLDEN_EXCLUDE
    return ws


class _Gauge:
    """A battery gauge reading `lvl` percent and charging `chg` (None: its
    board cannot tell): the T-Deck's and the Waveshare P4's."""

    def __init__(self, lvl=80, chg=None):
        self.lvl, self.chg = lvl, chg

    def level(self):
        return self.lvl

    def charging(self):
        return self.chg


# The glasses whose board reads a cell: the T-Deck's and the Waveshare P4's.
# The rest (the Guitions, the larger handheld) have no gauge and draw no
# battery, and a config with `radio=False` is the browser's page, which has
# no radio either: their bar's cluster is the control center's icon.
_GAUGED = (None, (1024, 600))


def _bar_ui():
    from runtime import bar_ui
    return bar_ui


def pick_layout(ws, cfg):
    """A config's `layout` is a package beside the seeds that the console
    picks, the way a kid would (docs/theme_and_shell_2026-11.md §8.9); it takes
    effect at the next theme set."""
    name = _layout_name(cfg)
    if name is None:
        return
    import moy_ui                      # registered by the runtime package
    rc, _notes = moy_ui.theme_install(json.dumps(
        {"format": 2, "name": name, "layout": dict(
            {"bars": cfg["layout"]}, **({"home": cfg["home"]} if "home" in cfg else {}))}
         ).encode())
    assert rc == 0, name
    ws.system.set("layout_theme", name)


def _surface_plan(ws, cfg):
    """(name, enter) pairs in the fixed order they are rendered.

    ONE workstation renders them all, in this order, so the captured state is
    a pure function of the list -- a fresh workstation per surface would be
    ~35 seed copies each and buy nothing a fixed order does not."""
    plan = []
    if cfg.get("plan") == "popovers":
        return _popover_plan(ws)
    if cfg.get("plan") == "desk_popovers":
        return _desk_popover_plan(ws)
    if cfg.get("plan") == "widget_pages":
        return _widget_page_plan(ws)
    if cfg.get("plan") == "home":
        return _home_plan(ws, cfg)
    if cfg.get("plan") == "menus":
        return _menus_plan(ws, cfg)
    if cfg.get("plan") == "procs":
        return _procs_plan(ws)
    if cfg.get("plan") == "tasks":
        return _tasks_plan(ws, cfg)
    if cfg.get("plan") in ("music", "music_noaudio"):
        return _music_plan(ws, cfg)
    if cfg.get("plan") == "status":
        return _status_plan(ws, cfg)
    if cfg.get("plan") == "net":
        return _net_plan(ws, cfg)
    if cfg.get("plan") == "osk":
        return _osk_plan(ws, cfg)
    if cfg.get("plan") == "pad":
        return _pad_plan(ws, cfg)
    if cfg.get("plan") == "twin":
        return _twin_plan(ws)
    if cfg.get("plan") == "junior":
        return _junior_plan(ws)
    if cfg.get("plan") == "junior_window":
        return _junior_window_plan(ws)
    if cfg.get("plan") == "junior_over":
        return _junior_over_plan(ws)
    if cfg.get("plan") == "junior_small":
        return _junior_small_plan(ws)
    if cfg.get("plan") == "touchpad":
        return _touchpad_plan(ws, cfg)
    if cfg.get("plan") == "large":
        return _large_plan(ws)
    if cfg.get("plan") == "upright":
        return _upright_plan(ws)
    if cfg.get("plan") == "wide":
        return _wide_plan(ws, cfg)
    if cfg.get("plan") == "setup":
        return _setup_plan(ws, cfg)
    if cfg.get("plan") == "kids":
        return _kids_plan(ws, cfg)
    if cfg.get("plan") == "pages":
        return _pages_plan(ws, cfg)
    if cfg.get("plan") == "sidebar":
        return _sidebar_plan(ws, cfg)
    desktop = cfg["windowed"] and not cfg.get("console")
    if desktop:
        # The desk (desktop mode's floor), the desk with ONE app window, and
        # the desk's PROJECTS: the home in a window, on Make, alone on the desk.
        plan.append(("desk", lambda: ws.home.open_desk()))
        plan.append(("desk_window_calc",
                     lambda: _open_calc(ws)))

        def projects():
            ws.home.open_desk()
            ws.home.open_projects()
        plan.append(("desk_window_projects", projects))

    def home():
        # The home, with nothing parked beneath it: go_home closes the desk's
        # windows, and on the windowed tier PLAY then enters console mode.
        ws.home.go_home()
        if cfg["windowed"]:
            ws.home.open_library()

    plan.append(("launcher", home))
    plan.append(("settings", lambda: ws.open_settings()))

    # About's pages and cards (docs/history/look_2026-10.md step 32): nine badges
    # found, two on the targets' days, and the system menu's About over the
    # home; then the unlock banner over the home, a secret's with its confetti
    # out whole.
    def achievements():
        ws.ach.seed(dict(GOLDEN_BADGES))
        ws.ach.rows().set(ws.ach.key, dict(ws.ach.rows().get(ws.ach.key), **{
            "moybyte.harpoon_pop": {"name": "Harpoon Pop", "value": {"high_tide": 3},
                                    "found": {"first_clear": [20261020, "Bubble Buster",
                                                              "star", "Clear level 1"]}}}))
        ws.open_settings()
        ws.settings_layer.open_page("achievements")

    def licences():
        ws.settings_layer.open_page("licences")

    def licence():
        ws.settings_layer.licences.read("MicroPython")

    def syslog():
        # The ring as a board's first minute leaves it, on a pinned clock:
        # the shell, a game's start, its log calls and its crash.
        import moy_log
        moy_log.init(16384)
        pids = {"kernel": moy_log.KERNEL, "shell": moy_log.SHELL}
        for t, level, who, text in GOLDEN_LOG:
            if who not in pids:
                pids[who] = moy_log.spawn(who)
            moy_log.pin_clock(t)
            moy_log.write(level, pids[who], text)
        moy_log.pin_clock(0)
        ws.settings_layer.open_page("log")

    def about():
        home()
        ws._golden_about = True
        ws.menu_ui._menu_about()

    def unlock():
        ws._golden_about = False
        ws.about = False
        ws.ach.seed({k: d for k, d in GOLDEN_BADGES if k != "konami"})
        ws._golden_toast = True
        ws.ach.award("konami")
        settle_badges(ws)
        ws.toast_at -= 10000

    plan.append(("settings_achievements", achievements))
    plan.append(("settings_licences", licences))
    plan.append(("settings_licence", licence))
    plan.append(("settings_log", syslog))
    plan.append(("settings_permissions",
                 lambda: ws.settings_layer.open_page("permissions")))
    plan.append(("about", about))
    plan.append(("unlock_banner", unlock))
    cart = _cart_by_title(ws, _EDITOR_CART)
    for tab in TABS:
        def enter(tab=tab):
            ws._golden_toast = False
            settle_badges(ws)
            ws.toast_until = 0
            # Re-open per tab. That alone does NOT buy independence -- the layouts
            # are ws singletons another tab can bind (#216); what pins it is
            # test_editor_tabs_render_independently. The desktop rows draw the
            # Editor as a window, so they come back to the desk first.
            if desktop:
                ws.wm.leave_console()
            ws.open_in_editor(cart)
            ws.text.set_menu_view(tab)
        plan.append(("editor_" + tab, enter))
    pages = False
    for app in APPS:
        if app == "terminal":
            continue                     # last: its session's lines are its own
        enter = (lambda app=app: ws.spine.open_app(ws.app(app)))
        if app == "getcarts":
            enter = _open_get_carts(ws)
        if pages:
            enter = _after_appearance(ws, enter)
            pages = False
        plan.append(("app_" + app, enter))
        if app == "getcarts":
            plan.append(("app_getcarts_consent", _get_carts_consent(ws)))
        if app == "appearance" and cfg.get("appearance"):
            plan.append(("app_appearance_walls", _walls_page(ws)))
            plan.append(("app_appearance_name",
                         _after_appearance(ws, _name_page(ws))))
            pages = True
    for surface, title in APP_CARTS:
        # each app cart opens as itself: on a desk the run window the one
        # before stood in goes first, or the next would open in its size
        enter = (lambda title=title: (_close_run_window(ws), open_cart(ws, title)))
        if surface == "notes":
            enter = _notes_vault(ws, enter)
        plan.append(("app_" + surface, enter))
        if surface == "notes":
            # Notes with a note open: its page of tools, the note in the look
            plan.append(("app_notes_note",
                         lambda: ws.run.player.tree.act("open_name", NOTES_VAULT[0][0])))
            # ...and a program open: the same tools and Run
            plan.append(("app_notes_script",
                         lambda: ws.run.player.tree.act("open_name", NOTES_VAULT[1][0])))

    def park():
        if ws.webhost is None:
            ws.webhost = _GoldenWebHost()
        if not ws.web.serving():
            ws.web.toggle()          # the real funnel: start, then the screen

    def run_script():
        # From HOME, so the windowed tier runs it in console mode (where a
        # script takes the whole responsive surface) rather than cascaded under
        # the six app windows every surface before this one left open.
        home()
        # Written through the store the workstation was built on: the script
        # lives in the vault like any note, and RUN synthesizes its manifest.
        ws.carts_store.save_file("docs", GOLDEN_SCRIPT_NAME, GOLDEN_SCRIPT,
                                 ws.carts_root)
        ok, why = ws.run_script("docs", GOLDEN_SCRIPT_NAME)
        assert ok, "the golden script did not run: " + why

    plan.append(("script_console", run_script))
    plan.append(("web_console", park))
    from runtime import ui_draw
    kind = ui_draw.input_kind(), ui_draw.hint_kind()
    plan += _terminal_plan(ws, cfg)
    plan += _code_plan(ws, cfg, cart)
    plan.append(("open_with", lambda: (_input_as_built(kind), _open_with(ws, home))))
    plan.append(("pick", lambda: _pick(ws, home)))
    plan.append(("app_files_document", lambda: _files_document(ws)))
    plan.append(("app_moymesh", _mesh_installed(ws, desktop)))
    plan += [(name, _mesh_page(ws, lua)) for name, lua in MESH_PAGES]
    if desktop:
        plan.append(("desk_two_windows", _two_windows(ws)))
    plan.append(("launcher_make_broken", _broken_cart(ws, cfg)))
    if cfg.get("card"):
        plan += [("card_" + kind, _card_trouble(ws, kind, desktop)) for kind in CARD_TROUBLE]
    return plan


CODE_SURFACES = ("editor_code_complete", "editor_code_fill", "editor_code_menu", "editor_code_tools")


def _code_plan(ws, cfg, cart):
    """The Code tab's completion and tools on a handheld under its own
    keys (#263): the list with the words about its row, a call's fill-in
    with the status naming its argument, the tools as the menu a key
    opens, and a touch's tool row."""
    if not cfg.get("appearance") or cfg["windowed"]:
        return []
    from runtime import ui_draw

    def code(text, kind="tdeck", menu=False):
        ws.sysmenu.close()
        ws._golden_popover = menu
        ws._golden_toast = False
        settle_badges(ws)
        ws.toast_until = 0
        ui_draw.input_kind(kind)
        ui_draw.hint_kind(kind)
        ws.open_in_editor(cart)
        ws.text.set_menu_view("code")
        ed = ws.editor
        ed.set_text(text)
        ed.row, ed.col = len(ed.lines) - 1, len(ed.lines[-1])
        for _ in range(3):              # the Editor's opening settles: it closes any menu
            ws.frame(1 / 30)
        return ws.code_layer

    def complete():
        code("def _draw():\n    cls(1)\n    sp").run("complete_open")

    def fill():
        cl = code("def _draw():\n    cls(1)\n    sp")
        cl.run("complete_open")
        cl.run("complete_cur")

    def menu():
        code("def _draw():\n    cls(1)\n    spr(1, 8, 8)", menu=True).tools_menu()

    def tools():
        code("def _draw():\n    cls(1)\n    spr(1, 8, 8)", "touch").run("tools")

    return list(zip(CODE_SURFACES, (complete, fill, menu, tools)))


# The store's verdicts the desk is told at boot (`Notices.card_trouble`),
# rendered last on the rows marked `card`: the T-Deck's and the P4's as shipped,
# each with a cause exact of the kind its boot keeps (`BootCarts.card_why`).
CARD_TROUBLE = ("errors", "format", "builtins")
CARD_WHY = {"errors": "SD carts: OSError: [Errno 5] EIO",
            "format": "no card interface: OSError(19,)",
            "builtins": "flash carts: OSError: [Errno 5] EIO"}


def _card_trouble(ws, kind, desktop):
    """Over the floor a boot lands on: the desk on the desktop tier, else the
    home."""
    def enter():
        ws.confirm.cancel()
        if desktop:
            ws.home.open_desk()
        else:
            ws.home.go_home()
        assert ws.notices.card_trouble(kind, CARD_WHY[kind]) and ws.confirm.open
    return enter


BROKEN_APP = {"title": "Boomy", "canvas": "320x240", "moybyte": {"type": "app"}}


def _broken_cart(ws, cfg):
    """A user app the crash guard turned off (#160), selected on the home's
    Make tab, where its card wears the guard's mark. Last in the plan: it
    adds a cart to the roster."""
    def run():
        ws.home.go_home()
        if cfg["windowed"]:
            ws.home.open_library()
        d = os.path.join(str(ws.carts_root), "boomy.moy")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "manifest.json"), "w") as f:
            json.dump(BROKEN_APP, f)
        with open(os.path.join(d, "main.py"), "w") as f:
            f.write("def _draw():\n    cls(0)\n")
        ws.carts.rescan()
        cart = next(c for c in ws.carts.all if c.get("title") == "Boomy")
        guard = ws.app_guard
        ws.system.set(crash_guard.KEY, {"strikes": {ws.spine.app_cart_id(cart): guard.STRIKES}})
        ws.home.set_home_tab("make")
        items = ws.launcher.items
        ws.launcher.sel = next(i for i, c in enumerate(items) if c.get("title") == "Boomy")
    return run


def _two_windows(ws):
    """Two windows on the desk: Notes on a note, the Terminal over it with a
    line typed. Each strip names its own window, and Notes, drawn under the
    Terminal every frame, leaves the Terminal's strip as it drew it."""
    def run():
        ws.home.go_home()                     # the desk's windows close
        ws.home.open_desk()
        open_cart(ws, "Notes")
        ws.run.player.tree.act("open_name", NOTES_VAULT[0][0])
        app = ws.app("terminal")
        ws.spine.open_app(app)
        f = app.face
        f.clear_cands()
        f.set_line("clear")
        f.submit()
        f.set_line("ls")
        app._damage.all()
        # apart enough that Notes' strip shows and its page lies under the
        # Terminal's strip
        wm = ws.wm
        wm.sync_windows()
        fs = wm._fs()
        dx, dy, dw, dh = wm.desk_rect()
        wm._move_window(wm.windows["desktop"], dx + dw // 8, dy + 8 * fs)
        term = wm.windows["terminal"]
        wm.resize_window(term, dw * 3 // 5, dh * 3 // 5)
        wm._move_window(term, dx + dw // 3, dy + dh // 3)
    return run


def _input_as_built(kind):
    """The input the config's console was built under, back after the
    Terminal's rows left touch in use: under touch no focus mark and no hint
    strip draws, so the surfaces after them would show none."""
    from runtime import ui_draw
    ui_draw.input_kind(kind[0])
    ui_draw.hint_kind(kind[1])


def _open_with(ws, home):
    """The intents' "open with" menu (runtime/system/intents.py) over the
    home: a note two apps open, a user app beside Notes, none chosen yet."""
    import moybyte
    from runtime import host_app, intents
    from ws_helpers import shelf
    if ws.web.serving():
        ws.web.toggle()              # the web console's page goes with it
    home()
    root = str(ws.carts_root)
    cart = host_app.moy_carts.create("Jot", root, src="def _draw():\n    cls(1)\n",
                                     type="app")
    path = os.path.join(cart["path"], "manifest.json")
    with open(path) as f:
        man = json.load(f)
    man["moybyte"]["handles"] = ["text/markdown"]
    with open(path, "w") as f:
        json.dump(man, f)
    ws.carts.apply(shelf(root))
    ws.carts_store.save_file("docs", "todo", "# milk\n", root)
    intents.INTENTS.reset()
    assert moybyte.open_with("Documents/todo.md", True)


def _pin_file_times(ws):
    """Every user file at one mtime, so a listing's newest-first order is
    its names' and no second boundary a plan's saves straddle moves it."""
    top = ws.carts_store.files_root(str(ws.carts_root))
    for d, dirs, files in os.walk(top):
        for n in dirs + files:
            os.utime(os.path.join(d, n), (1_000_000, 1_000_000))


def _pick(ws, home):
    """The picker (runtime/system/intents.py): a running app asks for a
    picture, and the drawings and sprite sheets the user has are the rows,
    more than the card holds."""
    from runtime import intents
    ws.confirm.cancel()
    home()
    root = str(ws.carts_root)
    for i in range(9):
        ws.carts_store.save_file("drawings", "sky_%d" % i, "0,", root)
    ws.carts_store.save_file("sprites", "hero", "0,", root)
    _pin_file_times(ws)
    ws.open(_cart_by_title(ws, "Jot"))
    intents.INTENTS.reset()
    assert intents.INTENTS.pick(ws.run.player.pid, "image/*")


def _files_document(ws):
    """Files on Documents, a note current: its verbs at the foot, Open
    with among them."""
    from runtime import files_app
    ws.confirm.cancel()
    _pin_file_times(ws)
    ws.spine.open_app(ws.app("files"))
    app = ws.app("files")
    app._refresh_counts()
    app.open_place(files_app.DOCUMENTS, keep="todo", show=True)
    app.level = "files"


def _terminal_plan(ws, cfg):
    """The Terminal (runtime/apps/terminal_app.py): its prompt on a fresh
    session, and where a config pins an app's pages, a long listing at the
    log's foot, a completion's candidates and the key row. The T-Deck's
    configs run under its keyboard (its row: Tab and the symbols it has no
    key for), and add the touch-only handheld's rows; the desk's draws no
    row, under touch either."""
    from runtime import ui_draw
    app = ws.app("terminal")
    tdeck = bool(cfg.get("appearance")) and not cfg["windowed"]

    def typed(text, tab=False):
        def enter():
            app.face.set_line(text)
            if tab:
                app.face.complete()
            else:
                app.face.submit()
        return enter

    def open_it():
        # on the desk, a window on the desk alone (the plan before left
        # console mode and its windows behind)
        if cfg["windowed"] and not cfg.get("console"):
            ws.home.open_desk()
        if tdeck:
            ui_draw.input_kind("tdeck")
            ui_draw.hint_kind("tdeck")
        ws.spine.open_app(app)

    def line(kind, in_row=False):
        def enter():
            if kind is not None:
                ui_draw.input_kind(kind)
                ui_draw.hint_kind(kind)
            app.face.clear_cands()
            app.face.set_in_row(in_row)
            app.face.set_line("ls /c")
            app._damage.all()
        return enter

    def text_app(cmd, keys=(), still=False):
        # a text app over a known file, under the board's own keys; `still`
        # empties the process-wide scheduler (what tests before this one in
        # the process left), so top's rows are the console's own
        def enter():
            if still:
                from runtime import scheduler
                scheduler.SCHED.reset()
            if tdeck:
                ui_draw.input_kind("tdeck")
                ui_draw.hint_kind("tdeck")
            f = app.face
            if f.app() is not None:
                for k in (b"\x18n" if f.app() == "edit" else b"q"):
                    f.key(k)
            f.clear_cands()
            f.set_in_row(False)
            for ln in ("mkdir -p /sd/moybyte/system",
                       "printf 'theme = \"dusk\"\\nvolume = 3\\n' > /sd/moybyte/system/settings",
                       cmd):
                f.set_line(ln)
                f.submit()
            for k in keys:
                f.key(k)
            app._damage.all()
        return enter

    def neofetch():
        # the store's figures are the host disk's: fixed here, so the page
        # is the same on every machine
        from runtime import sh_door
        f = app.face
        if f.app() is not None:
            for k in (b"\x18n" if f.app() == "edit" else b"q"):
                f.key(k)
        f.clear_cands()
        f.set_in_row(False)
        was = sh_door.ShellDoor.v_df
        sh_door.ShellDoor.v_df = lambda self, path: "%d %d" % (31 << 30, 19 << 30)
        try:
            f.set_line("clear; neofetch")
            f.submit()
        finally:
            sh_door.ShellDoor.v_df = was
        app._damage.all()

    def colours():
        # the grounds and the half blocks neofetch's logo and palette draw
        # with: the sixteen base colours in two rows (48;5), then Moy's
        # colours as RGB inks and grounds over the upper, lower and whole
        # blocks (38;2 and 48;2)
        f = app.face
        f.clear_cands()
        f.set_in_row(False)
        f.set_line("clear; for r in 0 8; do for i in 0 1 2 3 4 5 6 7; do "
                   "printf '\\033[48;5;%dm   ' $((r + i)); done; printf '\\033[0m\\n'; done; "
                   "printf '\\033[38;2;131;118;156;48;2;0;0;0m\\342\\226\\200\\342\\226\\204"
                   "\\033[49m\\342\\226\\210 \\033[38;2;126;37;83mlegs\\033[0m\\n'")
        f.submit()
        app._damage.all()

    def ansi():
        # a program's ANSI inks, 30-37 then 90-97, which the view draws in
        # the theme's tones, never a terminal's own colours
        f = app.face
        f.clear_cands()
        f.set_in_row(False)
        f.set_line("clear; for b in 3 9; do for i in 0 1 2 3 4 5 6 7; do "
                   "printf '\\033[%d%dmink%d ' $b $i $i; done; printf '\\033[0m\\n'; done")
        f.submit()
        app._damage.all()

    plan = [("app_terminal", open_it)]
    if cfg.get("appearance"):
        plan.append(("app_terminal_listing", typed("help")))
        plan.append(("app_terminal_completion", typed("e", tab=True)))
        plan.append(("app_terminal_keys", line(None, True) if tdeck else line("touch")))
        if tdeck:
            plan.append(("app_terminal_touch", line("touch")))
        plan.append(("app_terminal_edit", text_app("edit /sd/moybyte/system/settings",
                                                   b"font_scale = 2\r")))
        plan.append(("app_terminal_top", text_app("top", still=True)))
        plan.append(("app_terminal_neofetch", neofetch))
        plan.append(("app_terminal_colours", colours))
        plan.append(("app_terminal_ansi", ansi))
    return plan


# The vault the Notes surfaces show: a note with each kind of line a note
# draws (a heading, a checkbox done and one not, a link), and a script.
NOTES_VAULT = (("story_ideas", "# Story ideas\n\n- [x] A dragon\n- [ ] A map\n\n"
                               "Read [[Dragon facts]] first.\n"),
               ("hello.py", "print('hi')\n"))


def _notes_vault(ws, enter):
    def run():
        for name, body in NOTES_VAULT:
            ws.carts_store.save_file("docs", name, body, ws.carts_root)
        enter()
    return run


# Moy Mesh's node, pinned: its service draws one at random where prefs hold none.
MESH_NODE = "!0a1b2c3d"
# The window's clock, pinned (2026-11-10 12:00 UTC, the zone UTC): its ages
# and day heads read against it.
MESH_NOW = 1794312000
# What it heard and sent, oldest first as its service keeps them.
MESH_LOG = [
    {"from": "!5e6f7a8b", "text": "Anyone on the hill tonight?", "rssi": -98, "snr": 6.5,
     "t": MESH_NOW - 900},
    {"from": "", "text": "On my way up", "t": MESH_NOW - 800},
    {"from": "", "text": "Bring the blue tent", "failed": True, "t": MESH_NOW - 700},
    {"from": "!9c0d1e2f", "text": "Clear skies up here, wind from the north. Bring a warm layer.",
     "rssi": -112, "snr": -3.5, "t": MESH_NOW - 600},
    {"from": "!5e6f7a8b", "text": "See you at the top", "rssi": -104, "snr": 2.0,
     "t": MESH_NOW - 400},
    {"from": "!5e6f7a8b", "dm": "!5e6f7a8b", "text": "Bring the spare headlamp",
     "rssi": -104, "snr": 2.0, "t": MESH_NOW - 300},
]
MESH_NODES = {
    "!5e6f7a8b": {"long": "Ana Ridge", "short": "ANA", "key": "cd" * 32, "rssi": -104,
                  "snr": 2.0, "heard": MESH_NOW - 300, "ch": 0},
    "!9c0d1e2f": {"rssi": -112, "snr": -3.5, "heard": MESH_NOW - 600, "ch": 0},
}
# The window's pages over its home, as its page stack holds them, and the Lua
# that opens each: the surfaces after the home.
MESH_PAGES = (
    ("app_moymesh_thread", 'ui._fire("open", {k = "ch0"})'),
    ("app_moymesh_details", 'ui._fire("details", {n = 3, i = "m3"})'),
    ("app_moymesh_radio", 'ui._fire("close_details"); ui._fire("back"); ui._fire("radio")'),
)


def _mesh_installed(ws, desktop):
    """Moy Mesh installed and open on the stand-in radio (it requires `lora`),
    its node and its messages pinned: from the home, or alone on the desk."""
    def run():
        from runtime.host import lora_sim
        ws.home.go_home()                     # the desk's windows close
        if desktop:
            ws.home.open_desk()
        shutil.copytree(MESH_APP, os.path.join(str(ws.carts_root), "moymesh.moy"))
        ws.carts.rescan()
        lora_sim.install()
        open_cart(ws, "Moy Mesh")
        pl = ws.run.player
        assert pl.ns is not None, pl.cart_error
        pl.app_ctx.prefs.set("node", MESH_NODE)
        pl.app_ctx.prefs.set("log", MESH_LOG)
        pl.app_ctx.prefs.set("nodes", MESH_NODES)
        wall = "wall = function() return %d, 0, true end; ui._fire(\"tick\")" % MESH_NOW
        assert pl.lua.exec(wall, "golden") is None
    return run


def _mesh_page(ws, lua):
    def run():
        pl = ws.run.player
        assert pl.lua.exec(lua, "golden") is None
    return run


def _walls_page(ws):
    """The Appearance page's wallpapers (docs/history/look_2026-10.md step 20): the
    tabs over the cards, on the tab of the wallpaper in use."""
    def enter():
        ws.app("appearance").open_walls()
    return enter


def _name_page(ws):
    """The Appearance page on a `custom` made from Moy with one accent, its
    NAME dialog open with a name typed (§9 phase 6 step 8)."""
    def enter():
        app = ws.app("appearance")
        ws.look.change("accent", _ui().theme_accents()[9][1])
        ws.look.tick(0.0)
        assert ws.look.theme_name == "custom"
        app.open_name()
        app.name_text = "bubble"
    return enter


def _after_appearance(ws, enter):
    """`enter`, after the surface before it is put back: the page on its rows,
    no dialog, and a `custom` the page made gone, the page on Moy with the
    theme in use focused, as it opens."""
    def go():
        app = ws.app("appearance")
        if ws.look.theme_name == "custom":
            ws.look.set_theme("moy")
            ws.carts_store.delete({"path": os.path.join(ws.carts_root,
                                                        "custom.moy")})
            ws.carts.rescan()
        app.open()
        enter()
    return go


# The game the pause menu holds, and the frames it plays first.
_PAUSE_CART, _PAUSE_FRAMES = "Star Catcher", 30
MENU_SURFACES = ("sysmenu", "pause", "pause_rows", "pause_options")
# Options is the desk's card's alone: a handheld's bar shows over its game.
# ...and the game's rows it cannot hold stand behind Game menu, a page of
# their own.
HAND_MENU_SURFACES = ("sysmenu", "pause", "pause_rows", "pause_game_menu")
# The badges the About surfaces show found, with the targets' two days.
# The System log page's ring: (t_us, level, process, text), levels syslog's.
GOLDEN_LOG = (
    (412000, 2, "kernel", "crash kind=abort task=mp_task app=- pc=4037a1c2 reset=panic what=heap"),
    (1830500, 6, "shell", "STAGE desktop int_free=61k big=31k int_tot=180k ps_free=5120k"),
    (2264100, 6, "shell", "wifi autoconnected: home"),
    (9001250, 6, "moybyte.brick_siege", "start moybyte.brick_siege"),
    (9420000, 7, "moybyte.brick_siege", "score: level 1 bricks=48"),
    (12880400, 4, "kernel", "HITCH ms=96 inputs=0.4 present=12.1 frame=81.3"),
    (15102900, 3, "moybyte.brick_siege", "score: lives ran out"),
    (15103300, 2, "moybyte.brick_siege",
     "Traceback (most recent call last):\n  File \"<cart>\", line 88, in _update\n"
     "TypeError: unsupported types for +: 'int', 'NoneType'"),
    (15103900, 5, "shell", "the run stopped: Brick Siege"),
)

GOLDEN_BADGES = (("first_open", 20261001), ("first_run", 20261001), ("first_paint", 20261001),
                 ("first_map", 20261012), ("first_code", 20261001), ("play_five", 20261009),
                 ("toolbox", 20261001), ("konami", 20261001), ("clock_tinker", 20261001))


_OWN_ROWS = ("Choose another game", "Swap sides", "Fast forward", "Save the state",
             "Load the state")


def _menus_plan(ws, cfg):
    """The system menu over the home (or the desk), then the pause menu and
    its Options page over a game held after a fixed run: the seed's `rnd`
    is seeded, the frames' dt injected, so the held frame is the same."""
    import random

    def sysmenu():
        ws.home.go_home()
        if cfg["windowed"]:
            ws.home.open_desk()
        ws._golden_popover = True
        ws.system_key()
        assert ws.sysmenu.open and ws.menu_ui.looked()

    def pause(options, own=0):
        def enter():
            ws._golden_popover = False
            ws.sysmenu.close()
            ws.pause.close()
            ws.home.go_home()
            if cfg["windowed"]:
                ws.home.open_library()
            random.seed(25)
            ws.open_workspace(_cart_by_title(ws, _PAUSE_CART))
            ws.spine.play(ws.launcher_layer)
            for _ in range(_PAUSE_FRAMES):
                _quiesce(ws)
                ws.frame(_DT)
            for i in range(own):     # rows of the game's own (`moybyte.menuitem`)
                ws.run.player.menu_item(i + 1, _OWN_ROWS[i])
            ws.system_key()
            assert ws.pause.open
            if options:
                ws.pause.choose(ws.pause.rows.index("Options"))
            if ws.pause.GAME_MENU in ws.pause.rows:     # its page, where the card cannot hold the five
                ws.pause.choose(ws.pause.rows.index(ws.pause.GAME_MENU))
                assert ws.pause.rows == _OWN_ROWS
        return enter

    plan = [("sysmenu", sysmenu), ("pause", pause(False)), ("pause_rows", pause(False, 1))]
    return plan + [("pause_options", pause(True)) if cfg["windowed"]
                   else ("pause_game_menu", pause(False, 5))]


PROCS_SURFACES = ("desk_two_games", "desk_close_refusal")
_PROCS_CARTS = ("Star Catcher", "Brick Siege")


def _procs_plan(ws):
    """Several games at once (runtime/shell/procs.py): two games in windows
    on the desk -- Brick Siege the focused front, Star Catcher throttled
    beside it -- each held after a fixed run of frames from a seeded `rnd`;
    then the admission's refusal over them, naming what to close."""
    import random

    def two():
        ws.home.open_desk()
        for i, title in enumerate(_PROCS_CARTS):
            random.seed(25 + i)
            cart = _cart_by_title(ws, title)
            assert ws.procs.launch(cart)       # the first game joins the running set
            ws.open_workspace(cart)
            ws.spine.play(ws.launcher_layer)
            ws.frame(_DT)
            win = ws.wm.windows["desktop"]
            if win.saved is not None:
                ws.wm.toggle_max(win)
            ws.wm.resize_window(win, 344, 289)   # the game at 1x
            ws.wm._move_window(win, 150 + 360 * i, 90 + 120 * i)
            for _ in range(_PAUSE_FRAMES):
                _quiesce(ws)
                ws.frame(_DT)
        assert [p.title() for p in ws.procs.list] == [_PROCS_CARTS[0]]
        assert ws.wm.focus_key == "desktop" and ws.procs.list[0].state == "throttled"
        ws.run.player.paused_at = 1               # both held where they are
        ws.procs.list[0].player.paused_at = 1

    def refusal():
        ws.procs.refuse(_cart_by_title(ws, "Coin Quest"), ["run:1"])
        assert ws.confirm.open

    return [("desk_two_games", two), ("desk_close_refusal", refusal)]


STATUS_HANDHELD = ("status_bar_music", "status_bar_focus", "status_cc", "status_cc_scrolled",
                   "status_vmstop", "status_paused_bar", "status_battery_low",
                   "status_battery_charging", "status_wifi_joining", "status_wifi_failed",
                   "status_cc_panel")
STATUS_DESK = ("status_desk_bar", "status_desk_menu", "status_desk_panel")

# A compiled program's described panel (status_items.Panel): every kind of row.
_PANEL = ("text Now playing\tGroove Salad\n"
          "button skip Skip\n"
          "toggle shuffle Shuffle 1\n"
          "slider vol Volume 0 10 6")


class _StatusSection:
    """A status item's section as an app writes one (`moybyte.status`): what
    plays, then two verbs."""

    def __init__(self, ns="music"):
        pass

    def panel(self):
        return "text Dayvan Cowboy\tGroove Salad\nbutton pause Pause\nbutton stop Stop"

    def press(self, rid, v):
        pass


def _status_item(ws, state=0):
    """Music's item, on a pid the kernel handed out: a made-up one is a real
    process's by the count of spawns before it, and that process's end sweeps
    the item."""
    from runtime import moy_log
    from runtime.status_items import ITEMS
    for it in ITEMS.slots:
        if it.pid:
            ITEMS._free(it)
    it = ITEMS.add(moy_log.spawn("Music"), "music", _StatusSection(), 0)
    it.app = "Music"
    it.show(state)
    return it


def _panel_item(ws):
    """A compiled program's item alone in the bar, its panel `_PANEL`, as
    `moybyte.status_show` and `status_panel` make it."""
    from runtime import moy_log
    from runtime.status_items import ITEMS, parse
    for it in ITEMS.slots:
        if it.pid:
            ITEMS._free(it)
    h = ITEMS.show_compiled(moy_log.spawn("Radio"), "music", 0, 0)
    it = ITEMS.slots[h - 1]
    it.app = "Radio"
    it.section.set(parse(_PANEL))
    it.changed()
    return it


# The on-screen keyboard (#239, runtime/shell/console_osk.py): on a handheld
# with a pad and touch (the CoreS3's inputs), the letters under Settings'
# Name with the pad's key ringed, the 123 page, the Wi-Fi password as dots
# and shown, and Notes' New note; on the desk under touch, the Settings
# window moved above it, the Wi-Fi password, and the Editor's Code pane.
OSK_HANDHELD = ("osk_name", "osk_numbers", "osk_wifi", "osk_wifi_shown", "osk_notes_new")
OSK_DESK = ("osk_desk_name", "osk_desk_wifi", "osk_desk_code")
OSK_PAD = (("pad", "pad"), ("touch", "touch"), ("ble", "keys"))
OSK_TOUCH = (("touch", "touch"), ("ble", "keys"))


def _osk_plan(ws, cfg):
    from runtime import host_app
    from runtime.console_osk import ABC, K_CHAR, K_SHOW, NUM
    drv = host_app.ConsoleDriver(ws)
    ws.use_inputs(list(OSK_TOUCH if cfg["windowed"] or cfg.get("touch") else OSK_PAD))

    def frames(n=3):
        for _ in range(n):
            _quiesce(ws)
            ws.mark_dirty()
            drv.frame(_DT)

    def typed(text):
        osk = ws.osk
        assert osk.shown
        for c in text:
            osk.press([i for i, k in enumerate(osk.keys) if k[4] == K_CHAR and k[5] == c][0])
            frames(2)

    def name():
        if cfg["windowed"]:
            ws.home.open_desk()
        ws.system.set("name", "")
        ws.open_settings()
        ws.settings_layer.show_row("name")
        frames()
        drv.press("a")
        frames(4)
        typed("moy")

    def wifi():
        ws.open_settings()
        sl = ws.settings_layer
        sl.open_page("wifi")
        sl.wifi_pick = "Cafe"
        frames(4)
        ws.osk.turn(ABC)
        typed("secret")

    def shown():
        osk = ws.osk
        osk.press([i for i, k in enumerate(osk.keys) if k[4] == K_SHOW][0])
        frames(2)

    def numbers():
        ws.osk.turn(NUM)

    def notes():
        ws.settings_layer.wifi_pick = None
        frames(2)
        ws.home.go_home()
        open_cart(ws, "Notes")
        frames(4)
        ws.run.player.tree.act("new")
        frames(4)
        typed("idea")

    def code():
        ws.settings_layer.wifi_pick = None
        frames(2)
        ws.home.open_desk()
        ws.open_in_editor(_cart_by_title(ws, _EDITOR_CART))
        ws.text.set_menu_view("code")
        frames(4)
        assert ws.osk.shown

    if cfg["windowed"]:
        return [("osk_desk_name", name), ("osk_desk_wifi", wifi), ("osk_desk_code", code)]
    return [("osk_name", name), ("osk_numbers", numbers), ("osk_wifi", wifi),
            ("osk_wifi_shown", shown), ("osk_notes_new", notes)]


# A gamepad joined beside touch (#242): each surface a first-time user meets
# with the pad the input in use, so its band names the pad's keys (A, B, X
# Menu, Y More, L R) and no keyboard's letter.
PAD_HANDHELD = ("pad_home", "pad_sysmenu", "pad_settings", "pad_getcarts", "pad_files",
                "pad_notes", "pad_paint", "pad_paint_more", "pad_music", "pad_editor_code",
                "pad_play_sheet")
PAD_DESK = ("pad_desk", "pad_desk_sysmenu", "pad_desk_paint", "pad_desk_files", "pad_desk_notes",
            "pad_desk_music")
PAD_INPUTS = (("gamepad", "pad"), ("touch", "touch"))


UPRIGHT_SURFACES = ("upright_paint", "upright_paint_shape", "upright_myart")


def _upright_plan(ws):
    from runtime import host_app
    drv = host_app.ConsoleDriver(ws)

    def frames(n=4):
        for _ in range(n):
            _quiesce(ws)
            ws.mark_dirty()
            drv.frame(_DT)

    def full(kind):
        def enter():
            ws.home.open_desk()
            ws.spine.open_app(ws.app(kind))
            frames(2)
            ws.wm.toggle_max(ws.wm.windows[kind])
            frames()
        return enter

    def shape():
        from runtime.paint_app import SHAPE
        ws.app("artwork")._pick_tool(SHAPE)
        frames()

    return [("upright_paint", full("artwork")), ("upright_paint_shape", shape),
            ("upright_myart", full("myart"))]


WIDE_PAGES = ("wifi", "tz", "achievements", "licences", "permissions", "password")


def _wide_plan(ws, cfg):
    """Settings and Appearance over the whole of a wide glass
    (moy_ui.h's MOY_UI_COLUMN): the rows at the page's top and at its foot,
    and Appearance; in one theme the pages the rows open too."""
    from runtime import host_app
    drv = host_app.ConsoleDriver(ws)

    def frames(n=4):
        for _ in range(n):
            _quiesce(ws)
            ws.mark_dirty()
            drv.frame(_DT)

    def full(name, start):
        def enter():
            ws.home.open_desk()
            start()
            frames(2)
            ws.wm.toggle_max(ws.wm.windows[name])
            frames()
        return enter

    def foot():
        ws.settings_layer._want = "setup"       # the page's last rows
        frames(30)

    def page(name):
        def enter():
            sl = ws.settings_layer
            while sl.page is not None:
                sl.close_page()
            sl.open_page(name)
            frames()
        return enter

    plan = [("wide_settings", full("settings", ws.open_settings)), ("wide_settings_foot", foot)]
    if cfg.get("theme") == "window":
        plan += [("wide_" + p, page(p)) for p in WIDE_PAGES]
    return plan + [("wide_appearance", full("appearance", lambda: ws.spine.open_app(ws.app("appearance"))))]


def _pad_plan(ws, cfg):
    from runtime import host_app
    drv = host_app.ConsoleDriver(ws)
    ws.use_inputs(list(PAD_INPUTS))

    def frames(n=3):
        for _ in range(n):
            _quiesce(ws)
            ws.mark_dirty()
            drv.frame(_DT)

    def fresh():
        ws._golden_popover = False
        ws.close_popover()
        if ws.sysmenu.open:
            ws.sysmenu.close()
        if cfg["windowed"]:
            ws.home.open_desk()
        else:
            ws.home.go_home()
        frames(2)

    def home():
        fresh()

    def sysmenu():
        fresh()
        ws._golden_popover = True
        ws.system_key()
        assert ws.sysmenu.open

    def settings():
        fresh()
        ws.open_settings()

    def app(kind):
        def enter():
            fresh()
            ws.spine.open_app(ws.app(kind))
            frames(4)
        return enter

    def notes():
        fresh()
        open_cart(ws, "Notes")
        frames(4)

    def paint_more():
        ws.app("artwork")._verb("more")

    def code():
        fresh()
        ws.open_in_editor(_cart_by_title(ws, _EDITOR_CART))
        ws.text.set_menu_view("code")
        frames(4)

    def play_sheet():
        fresh()
        ws.play_sheet.open_lobby(_cart_by_title(ws, _EDITOR_CART))
        frames(2)

    if cfg["windowed"]:
        return [("pad_desk", home), ("pad_desk_sysmenu", sysmenu), ("pad_desk_paint", app("artwork")),
                ("pad_desk_files", app("files")), ("pad_desk_notes", notes),
                ("pad_desk_music", app("jukebox"))]
    return [("pad_home", home), ("pad_sysmenu", sysmenu), ("pad_settings", settings),
            ("pad_getcarts", app("getcarts")), ("pad_files", app("files")), ("pad_notes", notes),
            ("pad_paint", app("artwork")), ("pad_paint_more", paint_more),
            ("pad_music", app("jukebox")), ("pad_editor_code", code),
            ("pad_play_sheet", play_sheet)]


# The menu button (moy_ui_twin): under the CoreS3's pad the home's centre card
# and Files' focused row draw it, the twin of the pad's Select+A.
TWIN_SURFACES = ("twin_home", "twin_files")


def _twin_plan(ws):
    from runtime import host_app
    drv = host_app.ConsoleDriver(ws)
    ws.use_inputs(list(OSK_PAD))

    def frames(n=3):
        for _ in range(n):
            _quiesce(ws)
            ws.mark_dirty()
            drv.frame(_DT)

    def press(name):
        drv.press(name)
        frames(2)

    def home():
        ws.home.go_home()
        frames(2)

    def files():
        ws.spine.open_app(ws.app("files"))
        frames(4)
        press("a")              # Projects
        press("down")
    return [("twin_home", home), ("twin_files", files)]


def _status_plan(ws, cfg):
    """The apps' status items (docs/theme_and_shell_2026-11.md §8.6): on the
    desk, Music's item in the bar's right zone and its menu open; on a
    handheld, the bar with its icon, the status cluster focused, the control
    center at rest and scrolled, the Stop & play question, the bar over a
    paused game, and the battery low and charging."""
    from runtime import host_app
    drv = host_app.ConsoleDriver(ws)

    def press(name, n=1):
        for _ in range(n):
            drv.press(name)
            drv.frame(_DT)
            drv.frame(_DT)

    if cfg["windowed"]:
        def desk_bar():
            ws.home.open_desk()
            _status_item(ws)

        def desk_menu():
            from runtime.status_items import ITEMS
            ws._golden_popover = True
            ws.notices.open_status_menu(ITEMS.at(0))
            assert ws.sysmenu.open and ws.sysmenu.widget == "status"

        def desk_panel():
            ws.close_popover()
            it = _panel_item(ws)
            ws.notices.open_status_menu(it)
            assert ws.sysmenu.open and ws.status_open is it
        return [("status_desk_bar", desk_bar), ("status_desk_menu", desk_menu),
                ("status_desk_panel", desk_panel)]

    def music():
        ws.home.go_home()
        _status_item(ws)

    def focus():
        bl = ws.bar_layer
        items = bl.focus_items("home")
        k = [j for j, it in enumerate(items) if it[2] == "cluster"]
        if not k:
            # a bar too narrow for the cluster beside the home's tabs (the
            # S3 held upright) gave its room to the zone (bar_layer._YIELD)
            assert ws.sys_canvas.w < 480, items
            return
        assert bl.focus_enter("home", k=k[0])

    def cc():
        ws.bar_layer.focus_leave()
        ws._golden_popover = True
        ws.widget_tap("control")
        assert ws.sysmenu.open and ws.sysmenu.widget == "control"

    def scrolled():
        from runtime import moy_log
        from runtime.status_items import ITEMS
        it = ITEMS.add(moy_log.spawn("Radio"), "pulse", _StatusSection("radio"), 1)
        it.app = "Radio"
        it.show()
        press("down", 10)

    def vmstop():
        ws.close_popover()
        ws._golden_popover = False
        ws.notices.ask_stop_music({"title": "Doom"})
        assert ws.confirm.open

    def paused():
        ws.confirm.cancel()
        open_cart(ws, "Star Catcher")
        for _ in range(3):
            ws.frame(_DT)
        ws.pause.show()
        ws.run.player.paused_at = 1

    def low():
        ws.pause.close()
        ws.home.go_home()
        if ws.battery is None:
            ws.battery = _Gauge()       # (a glass whose board reads no cell: one for the glyph)
        ws.battery.lvl = 9
        ws.bar_layer.invalidate()

    def charging():
        ws.battery.chg = True
        ws.bar_layer.invalidate()

    def joining():
        ws.battery.chg = None
        ws.battery.lvl = 80
        ws.wifi.link = lambda: _bar_ui().WIFI_JOINING
        drv.frame(_DT)                  # the glyph comes: the bar lays it out

    def failed():
        ws.wifi.link = lambda: _bar_ui().WIFI_FAILED
        ws.bar_layer.invalidate()

    def cc_panel():
        del ws.wifi.link
        drv.frame(_DT)
        _panel_item(ws)
        ws._golden_popover = True
        ws.widget_tap("control")
        assert ws.sysmenu.open and ws.sysmenu.widget == "control"

    return [("status_bar_music", music), ("status_bar_focus", focus), ("status_cc", cc),
            ("status_cc_scrolled", scrolled), ("status_vmstop", vmstop),
            ("status_paused_bar", paused), ("status_battery_low", low),
            ("status_battery_charging", charging), ("status_wifi_joining", joining),
            ("status_wifi_failed", failed), ("status_cc_panel", cc_panel)]


# SSH's and the browser console's status item (runtime/system/net_item.py):
# the browser console serving with no page (the icon dim), a page with it
# (lit), and the item's rows with SSH serving too, a session in it.
NET_HANDHELD = ("net_bar_waiting", "net_bar_lit", "net_panel")
NET_DESK = ("net_desk_waiting", "net_desk_lit", "net_desk_menu")


class _NetServer:
    """moy_ssh as ssh_service reads it: a connection served or not."""

    session = False

    def in_session(self):
        return self.session

    signed_in = in_session

    def who(self):
        return ""


def _net_plan(ws, cfg):
    """The browser console turned on through its funnel (its webhost the
    golden one, no page with it), then a page with it, then SSH serving with
    a session too and the item's rows open: on a handheld the control
    center, on a P4 (the desk, console mode) the item's menu."""
    from runtime import net_item, ssh_service
    from runtime.status_items import ITEMS
    drv_frame = lambda: (ws.frame(_DT), ws.frame(_DT))
    desk = cfg["windowed"] and not cfg.get("console")

    def waiting():
        if desk:
            ws.home.open_desk()
        else:
            ws.home.go_home()
        ws.webhost = _GoldenWebHost()
        ws.web.turn(True, show=False)
        net_item.NET.attach(ws)
        drv_frame()
        assert ITEMS.count() == 1 and ITEMS.at(0).state == net_item.WAITING_STATE

    def lit():
        ws.webhost.browsing = True
        drv_frame()

    def panel():
        srv = _NetServer()
        srv.session = True
        ssh_service._N = srv
        ssh_service._state["serving"] = True
        ssh_service._state["name"] = "moybyte-beef"
        drv_frame()
        assert ITEMS.at(0).state == net_item.LIT_STATE
        ws._golden_popover = True
        if cfg["windowed"]:
            ws.notices.open_status_menu(ITEMS.at(0))
            assert ws.sysmenu.open and ws.sysmenu.widget == "status"
        else:
            ws.widget_tap("control")
            assert ws.sysmenu.open and ws.sysmenu.widget == "control"

    names = NET_DESK if desk else NET_HANDHELD
    return list(zip(names, (waiting, lit, panel)))


MUSIC_HANDHELD = ("music_radio", "music_radio_connecting", "music_files", "music_files_empty",
                  "music_files_nosd", "music_nowifi", "music_now_radio", "music_now_list",
                  "music_now_failed", "music_add", "music_add_https", "music_cc",
                  "music_bar_paused")
MUSIC_DESK = ("music_desk", "music_desk_files", "music_desk_now", "music_desk_menu",
              "music_desk_failed")


class _MusicFace:
    """The media face as Music reads it, faked: one moment's answers."""

    def __init__(self, n):
        self.n = dict(n) if n else None

    def now(self):
        return self.n

    def play(self, src):
        pass

    def pause(self):
        self.n["paused"] = True

    def resume(self):
        self.n["paused"] = False

    def stop(self):
        self.n = None

    def next(self):
        return True

    prev = next

    def volume(self, v=None):
        return self.n["volume"]


_MUSIC_RADIO = {"state": "playing", "paused": False, "src": "http://ice1.somafm.com/x",
                "station": "", "title": "Boards of Canada - Dayvan Cowboy", "entry": 0,
                "entries": 1, "volume": 60}
_MUSIC_LIST = {"state": "playing", "paused": True, "src": "/m/a.mp3", "station": "",
               "title": "Sunny day drive", "entry": 2, "entries": 12, "volume": 40,
               "at": 72, "len": 221}
_MUSIC_FILES = ((("Beach trip", "/m/Beach trip.mp3", "3:41"), ("Birthday song", "/m/b.mp3", "2:05"),
                 ("Dragon theme", "/m/d.mp3", "4:12"), ("Grandma's piano", "/m/g.mp3", "1:58"),
                 ("Space walk", "/m/s.mp3", "5:20")),
                (("Road trip mix", "/m/r.m3u", "12 songs"), ("Sleepy time", "/m/s.m3u", "8 songs")))


def _music(ws, now, what, page="list", tab=0, cur=None, files=None, put=None):
    """Music open on `page` while the faked face answers `now` for `what`
    (kind, name, src); the stream's wake cancelled, so the frame is still.
    `put` runs last as the page's handler (a field's text, Wi-Fi off)."""
    from runtime import music_app as M
    import moybyte
    s = M.STREAM
    s._end()
    app = ws.app("jukebox")
    s.face = _MusicFace(now)
    if what is not None:
        s.what = what
        s.poll()
        if s.wake is not None:
            moybyte.cancel(s.wake)
            s.wake = None
    ws.spine.open_app(app)
    if files is not None:
        app.files = files
        app.folder_owed = False

    def show():
        M.fill(app)
        M.s.tab = ("radio", "files")[tab]
        M.tab_moved()
        if cur is not None:
            # the cur's row focused, over the playing row opened() asked for this frame
            setattr(M.s, ("scur", "fcur")[tab], app.rows[tab][cur]["id"])
            M._focus_list()
        if page == "now":
            M.now()
        elif page == "add":
            M.add_open()
        if put is not None:
            put(M.s)
    app.do(show)
    return app


def _music_plan(ws, cfg):
    """Music (#110, docs/media/music_2026-11/README.md) over a faked media
    face: on the T-Deck its Radio, My music (a list, empty, no SD card),
    Radio without Wi-Fi, Now playing (a station, a paused list, a station
    that failed), Add a station (and an https address it refuses), the
    control center with Music's card and the bar with it paused; on the
    desk its window on Radio, My music and Now playing, Music's status menu
    and a station that failed; on the Guition S3, which has no audio, its
    no-audio page."""
    from runtime import music_app as M
    groove = ("radio", "Groove Salad", M.STATIONS[0][2])
    road = ("list", "Road trip mix", "/m/r.m3u")
    if cfg.get("plan") == "music_noaudio":
        def noaudio():
            M.STREAM.face = False           # the Guition S3's: no media service
            ws.spine.open_app(ws.app("jukebox"))
        return [("music_noaudio", noaudio)]
    if cfg["windowed"]:
        def desk():
            ws.home.open_desk()
            _music(ws, _MUSIC_RADIO, groove, cur=3)

        def desk_files():
            _music(ws, _MUSIC_LIST, road, tab=1, files=_MUSIC_FILES)

        def desk_now():
            _music(ws, _MUSIC_LIST, road, tab=1, files=_MUSIC_FILES, page="now")

        def desk_menu():
            from runtime.status_items import ITEMS
            ws.home.open_desk()
            ws.spine.open_app(ws.app("files"))
            _music_wake_off()
            ws._golden_popover = True
            ws.notices.open_status_menu(ITEMS.at(0))
            assert ws.sysmenu.open and ws.sysmenu.widget == "status"

        def desk_failed():
            ws.close_popover()
            _music(ws, dict(_MUSIC_RADIO, state="failed", title=""),
                   ("radio", "Secret Agent", M.STATIONS[5][2]))
            ws.notices.open_status_menu(ws.status_open)
        return [("music_desk", desk), ("music_desk_files", desk_files),
                ("music_desk_now", desk_now), ("music_desk_menu", desk_menu),
                ("music_desk_failed", desk_failed)]

    def connecting():
        _music(ws, dict(_MUSIC_RADIO, state="opening", title=""),
               ("radio", "Drone Zone", M.STATIONS[1][2]), cur=2)

    def nowifi():
        _music(ws, None, None, put=lambda s: setattr(s, "online", False))

    def cc():
        _music(ws, _MUSIC_RADIO, groove)
        ws.home.go_home()
        ws._golden_popover = True
        ws.widget_tap("control")
        assert ws.sysmenu.open and ws.sysmenu.widget == "control"

    def paused():
        ws.close_popover()
        ws._golden_popover = False
        _music(ws, dict(_MUSIC_RADIO, paused=True), groove)
        ws.home.go_home()

    def typed(url):
        def put(s):
            s.url = url
            M.url_moved()
        return put

    def add_https():
        _music(ws, None, None, page="add", put=typed("https://stream.example.org/live.mp3"))

    def add():
        _music(ws, None, None, page="add", put=typed("http://ice1.somafm.com/lush-128-mp3"))
    return [("music_radio", lambda: _music(ws, _MUSIC_RADIO, groove, cur=3)),
            ("music_radio_connecting", connecting),
            ("music_files", lambda: _music(ws, _MUSIC_LIST, road, tab=1, cur=2,
                                           files=_MUSIC_FILES)),
            ("music_files_empty", lambda: _music(ws, None, None, tab=1, files=((), ()))),
            ("music_files_nosd", lambda: _music(ws, None, None, tab=1, files=False)),
            ("music_nowifi", nowifi),
            ("music_now_radio", lambda: _music(ws, _MUSIC_RADIO, groove, page="now")),
            ("music_now_list", lambda: _music(ws, _MUSIC_LIST, road, page="now")),
            ("music_now_failed", lambda: _music(ws, dict(_MUSIC_RADIO, state="failed", title=""),
                                                ("radio", "Secret Agent", M.STATIONS[5][2]),
                                                page="now")),
            ("music_add", add), ("music_add_https", add_https), ("music_cc", cc),
            ("music_bar_paused", paused)]


def _music_wake_off():
    from runtime import music_app as M
    import moybyte
    s = M.STREAM
    if s.wake is not None:
        moybyte.cancel(s.wake)
        s.wake = None


TASKS_SURFACES = ("tasks_empty", "tasks_two_games", "tasks_crashed_service",
                  "note_banner", "tasks_notes", "rec_indicator")


def _tasks_plan(ws, cfg):
    """The task manager (runtime/system/tasks_ui.py): with nothing running;
    with two games -- on a handheld Star Catcher minimised from its pause
    card and Brick Siege in front, held under it, on the desk both in
    windows -- their CPU and memory figures fixed; then a crashed service's
    row current, its Details and Close."""
    import random
    from runtime import scheduler as S
    windowed = cfg["windowed"]
    ws.procs.account = lambda now: None        # the figures below stay

    def empty():
        if windowed:
            ws.home.open_desk()
        ws.open_tasks()

    def two():
        ws.close_tasks()
        if windowed:
            ws.home.open_desk()
        for i, title in enumerate(_PROCS_CARTS):
            random.seed(25 + i)
            cart = _cart_by_title(ws, title)
            if windowed:
                assert ws.procs.launch(cart)
            ws.open_workspace(cart)
            ws.spine.play(ws.launcher_layer)
            ws.frame(_DT)
            if windowed:
                win = ws.wm.windows["desktop"]
                if win.saved is not None:
                    ws.wm.toggle_max(win)
                ws.wm.resize_window(win, 344, 289)
                ws.wm._move_window(win, 60 + 120 * i, 60 + 60 * i)
            for _ in range(_PAUSE_FRAMES):
                _quiesce(ws)
                ws.frame(_DT)
            if not windowed and i == 0:
                ws.system_key()
                ws.pause.choose(ws.pause.rows.index(ws.pause.MINIMISE))
        assert [p.title() for p in ws.procs.list] == [_PROCS_CARTS[0]]
        for pl, cpu, mem in ((ws.run.player, 412, 431 << 10),
                             (ws.procs.list[0].player, 38, 287 << 10)):
            pl.cpu, pl.mem = cpu, mem
        ws.procs.gen += 1
        ws.open_tasks()
        if windowed:
            ws.run.player.paused_at = 1           # the games held where they are
            ws.procs.list[0].player.paused_at = 1
            ws.wm.sync_windows()
            win = ws.wm.windows["tasks"]
            ws.wm._move_window(win, 420, 120)

    def crashed():
        S.SCHED.reset()
        S.SCHED.start({"id": "moybyte.weather", "title": "Weather", "permissions": [],
                       "src": "raise ValueError('no network')\n"})
        ws.procs.gen += 1
        ws.tasks_layer.select(2)

    def banner():
        # A service's notification over the game in front, its banner held
        # up through the render (a deadline far off the test's clock).
        from runtime import notifications as N
        from runtime import moybyte
        import moy_log
        ws.close_tasks()
        # The game in front draws every frame and moves nothing: the banner
        # over it is over a frame drawn anew, as a playing game's is.
        ws.run.player.paused_at = 0
        ws.run.player.update = lambda *a: None
        N.NOTES.reset()
        pid = S.SCHED.start({"id": "moybyte.mesh", "title": "Mesh",
                             "permissions": ["notifications"],
                             "src": "import moybyte\nmoybyte.every(60000, lambda: None)\n"})
        was = moy_log.current()
        moy_log.current(pid)
        try:
            moybyte.notify("Weather", "Rain from 4 pm", "warn", (), N.LOW)
            moybyte.notify("Ana: are you coming?", "We start at eight, by the lake.",
                           "heart", ("default", "Open", "reply", "Reply"))
        finally:
            moy_log.current(was)
        N.NOTES.until = N.NOTES.banner.at + 3600 * 1000
        if windowed:
            ws.wm.bring_forward("desktop")

    def notes():
        # The console's key held over it: the task manager on its
        # Notifications tab, the banner's notification current.
        ws.open_tasks()
        if windowed:
            ws.wm.sync_windows()
            ws.wm._move_window(ws.wm.windows["tasks"], 420, 120)

    def rec():
        # A process holds the microphone: the recording indicator, kernel
        # chrome at the glass's top right, over the game in front and the
        # banner still up.
        from runtime import devices
        ws.close_tasks()
        if windowed:
            ws.wm.bring_forward("desktop")
        devices.MIC[0] = ws.run.player.pid or 2

    return [("tasks_empty", empty), ("tasks_two_games", two),
            ("tasks_crashed_service", crashed), ("note_banner", banner),
            ("tasks_notes", notes), ("rec_indicator", rec)]


def _popover_plan(ws):
    """The desk with a Calc window, then each widget's popover over it. The
    popover stays open through the render (`_golden_popover`)."""
    def desk():
        ws.home.open_desk()
        _open_calc(ws)

    def popover(widget):
        def enter():
            ws.sysmenu.close()
            ws._golden_popover = True
            ws.widget_tap(widget)
            assert ws.sysmenu.open and ws.sysmenu.widget == widget, widget
        return enter

    plan = [("desk_window_calc", desk)]
    for w in WIDGETS:
        plan.append(("popover_" + w, popover(w)))
    return plan


DESK_POPOVERS = ("popover_clock", "popover_clock_six", "popover_wifi", "popover_wifi_many",
                 "popover_control", "status_desk_panel", "status_desk_panel_full",
                 "music_desk_menu")

# A compiled program's panel at its most rows (status_items.ROWS_MAX).
_PANEL_FULL = _PANEL + "".join("\nbutton b%d Preset %d" % (k, k) for k in range(1, 5))

# A day of November 2026, whose six weeks the calendar's card opens at.
_NOVEMBER = (_DATE[0], _DATE[1] + 1, _DATE[2])

# More networks than a card holds on the P4's glass.
_NETS_MANY = [("Network %d" % k, -40 - k, k % 2 == 0) for k in range(1, 11)]


JUNIOR_SURFACES = ("junior_rules", "junior_picker", "junior_number", "junior_keys",
                   "junior_words", "junior_bumps", "junior_map", "junior_map_undo",
                   "junior_map_keys", "junior_map_backdrop", "junior_map_things",
                   "junior_map_show", "junior_paint", "junior_music", "junior_sounds",
                   "junior_counters", "junior_grown")


SETUP_STEPS = ("hello", "look", "wifi", "name", "password", "kids", "make")
KIDS_HANDHELD = ("launcher", "launcher_mine", "launcher_apps", "settings")
KIDS_DESK = ("desk", "desk_window_projects", "launcher", "launcher_mine", "launcher_apps",
             "launcher_make", "settings")


def _setup_plan(ws, cfg):
    """The setup a new store's boot makes due, opened by the console's
    first-frame check, then each of its steps as `_go` shows it."""
    from runtime import setup_ui
    from runtime import uitree as ui

    def opened():
        if cfg["windowed"]:
            ws.home.open_desk()
        ws.system.set("setup", "due")
        ws.setup_if_due()

    def step(name):
        def enter():
            sl = ws.settings_layer
            eng = sl.setup.engine
            eng.run(lambda: setup_ui._go(name))
            ui.commit(eng)
            sl._damage.all()
        return enter

    return [("setup_hello", opened)] + [("setup_" + s, step(s)) for s in SETUP_STEPS[1:]]


def _kids_plan(ws, cfg):
    """The kids desk on: the desk's column and its Projects (on the P4),
    the home's tabs, and Settings' kids rows."""
    plan = []
    if cfg["windowed"]:
        def desk():
            ws.toggles.set_kids_desk(True)
            ws.home.open_desk()
        plan.append(("desk", desk))

        def projects():
            ws.home.open_desk()
            ws.home.open_projects()
        plan.append(("desk_window_projects", projects))

    def tab(t):
        def enter():
            ws.toggles.set_kids_desk(True)
            ws.home.go_home()
            if cfg["windowed"]:
                ws.home.open_library()
            ws.home.set_home_tab(t)
        return enter
    tabs = ("games", "mine", "apps", "make") if cfg["windowed"] else ("games", "mine", "apps")
    plan.extend(("launcher" if t == "games" else "launcher_" + t, tab(t)) for t in tabs)
    plan.append(("settings", lambda: ws.open_settings()))
    return plan


# The pages a console shows only with a device, a record or a moment the
# other plans have none of (the `pages` plan): Settings' pages over a
# stand-in Bluetooth keyboard service, two paired browsers and an SSH host
# key, a crash record with its core dump and a USB drive a computer holds;
# the console password and Moy Mesh's service; the update screen over an image on
# the card and over one that goes on by cable; Paint's two ways to send a
# drawing; the Editor's Files and the theme mode's Config; the loading pill
# a transition holds; and the screen saver on a handheld, the chevron's
# tooltip under a mouse on the desk.
PAGES_COMMON = ("settings_tz", "settings_paired", "settings_bluetooth", "settings_crash",
                "settings_usb", "settings_password", "settings_services", "update_sd",
                "update_cable", "paint_game", "paint_story", "editor_files", "theme_config",
                "loading")
PAGES_HANDHELD = PAGES_COMMON + ("saver",)
PAGES_DESK = PAGES_COMMON + ("tip",)

GOLDEN_BROWSERS = (("k1", "School laptop"), ("k2", ""))
# A host key in Dropbear's file shape (ssh_service.fingerprint): fixed bytes,
# so its fingerprint is.
GOLDEN_HOST_KEY = (len(b"ssh-ed25519").to_bytes(4, "big") + b"ssh-ed25519"
                   + (64).to_bytes(4, "big") + bytes(range(64)))
GOLDEN_BT = (("a1", "Keys-To-Go", -48, True, True), ("a2", "Pad Zero", -63, True, False),
             ("a3", "Mini Keyboard", -71, False, False), ("a4", "", -90, False, False))
GOLDEN_CRASH = {"kind": "panic", "task": "moy_app", "id": "moybyte.star_catcher", "role": "game",
                "pc": 0x4200A1C4, "cause": 28, "addr": 0x0000001C, "reset": "panic", "boot": 7,
                "uptime_ms": 81234, "what": "LoadProhibited"}


class _PairedWebHost(_GoldenWebHost):
    """The golden web host with two browsers paired a day before `_NOW`."""

    def browsers(self):
        return [(kid, _NOW - 172800, _NOW - 86400, name) for kid, name in GOLDEN_BROWSERS]


class _GoldenBt:
    """The Bluetooth role's keyboard service (`settings_status`,
    `settings_devices`): input on, a keyboard linked, a pad saved, two found."""

    def keyboard(self):
        return self

    def start(self):
        pass

    def pairing_page(self, on):
        pass

    def settings_status(self):
        return (True, "ready", "Keys-To-Go", "a1", None)

    def settings_devices(self):
        return list(GOLDEN_BT)


class _GoldenCrash:
    """The kernel's crash record (`crash_guard._native`): one panic, a dump."""

    def last(self):
        return dict(GOLDEN_CRASH)

    def dump(self):
        return 262144


class _GoldenLever:
    """A USB drive's lever with a computer holding the card."""

    def state(self):
        from runtime import usb_drive
        return usb_drive.MOUNTED


class _GoldenUpdater:
    """The updater the update screen asks: an image on the card, a board
    whose next image goes on by cable."""

    cable = "fresh"
    error = None

    def available(self):
        return True

    def slot(self):
        return "ota_0"

    def version_label(self):
        return "v0.16"

    def find_bin(self):
        return ("/sd/update/moybyte-p4-v0.17.bin", 1835008)

    def cancel(self):
        pass

    def download_cancel(self):
        pass


def _pages_plan(ws, cfg):
    """The `pages` plan's surfaces (PAGES_HANDHELD, PAGES_DESK), each from
    the console's own door."""
    from runtime import crash_guard as cg
    from runtime import ssh_service, usb_drive
    desktop = cfg["windowed"]
    sl = ws.settings_layer

    def page(name, before=None):
        def enter():
            if before is not None:
                before()
            ws.open_settings()
            sl.open_page(name)
        return enter

    def paired():
        ws.webhost = _PairedWebHost()
        path = ssh_service._path(ws, ssh_service.HOST_KEY)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(GOLDEN_HOST_KEY)

    def bt():
        sl._bt = _GoldenBt()

    def crash():
        cg._native = _GoldenCrash()

    def usb():
        cg._native = _CRASH_NATIVE
        d = ws.usb_drive = usb_drive.UsbDrive(_GoldenLever(), lambda: None, lambda: None,
                                              lambda: True, dev_channel=True)
        d.on = d._had = True

    def password():
        d = ws.usb_drive
        d.on = False

    def services():
        # Moy Mesh's service, on the stand-in radio it requires (the host
        # carries no SSH server, whose row stands above it on a board)
        from runtime.host import lora_sim
        shutil.copytree(MESH_APP, os.path.join(str(ws.carts_root), "moymesh.moy"))
        ws.carts.rescan()
        lora_sim.install()

    def update_sd():
        ws.home.go_home()
        ws.updater = _GoldenUpdater()
        ws.open_settings()
        ws.update_ui.open_update()

    def update_cable():
        u = ws.update_ui
        u._online_manifest = {"label": "v0.17", "version": "0.17", "channel": "stable"}
        u._upd_phase = "cable"

    def paint(verb):
        def enter():
            if verb == "game":
                ws.update_ui._exit_update()
                ws.home.go_home()
                if desktop:
                    ws.home.open_desk()
                app = ws.app("artwork")
                ws.spine.open_app(app)
                app._verb("new_game")
            else:
                app = ws.app("artwork")
                app.game.close()
                app.game, app.page = None, None
            app._verb(verb)
        return enter

    def files():
        ws.home.go_home()
        if desktop:
            ws.home.open_desk()
        ws.open_in_editor(_cart_by_title(ws, _EDITOR_CART))
        ws.text.set_menu_view("cards")
        ws.cards_layer.run("files")

    def theme():
        ws.home.go_home()
        if desktop:
            ws.home.open_desk()
        ws.spine.open_app(ws.app("appearance"))
        assert ws.look.edit_file()

    def loading():
        ws.editor_app.close_theme()
        ws.home.go_home()
        if desktop:
            ws.home.open_library()
        select_on_home(ws, _EDITOR_CART)

        def held():                       # a transition that never lands: the pill held
            ws.defer(held)
        ws.defer(held)

    plan = [("settings_tz", page("tz")),
            ("settings_paired", page("paired", paired)),
            ("settings_bluetooth", page("bt", bt)),
            ("settings_crash", page("crash", crash)),
            ("settings_usb", page("usb", usb)),
            ("settings_password", page("password", password)),
            ("settings_services", page("services", services)),
            ("update_sd", update_sd),
            ("update_cable", update_cable),
            ("paint_game", paint("game")),
            ("paint_story", paint("story")),
            ("editor_files", files),
            ("theme_config", theme),
            ("loading", loading)]
    if desktop:
        def tip():
            from runtime import ui_draw
            del ws.deferred[:]
            ui_draw.input_kind("keys")
            r = ws.bar_layer.back_rect("home")
            ws.launcher_layer.handle_pointer(r[0] + r[2] // 2, r[1] + r[3] // 2, False)
        plan.append(("tip", tip))
    else:
        def saver():
            del ws.deferred[:]
            ws.saver_state(True)
        plan.append(("saver", saver))
    return plan


# The side bar of docs/theme_and_shell_2026-11.md §8.4's fifth example, beside a
# top bar (the `sidebar` plan): over the desk and a window on the desk's
# tier, the home and Settings on a handheld's.
SIDEBAR_DESK = ("desk", "desk_window_calc", "launcher")
SIDEBAR_HANDHELD = ("launcher", "settings")


def _sidebar_plan(ws, cfg):
    def home():
        ws.home.go_home()
        if cfg["windowed"]:
            ws.home.open_library()
    if cfg["windowed"]:
        return [("desk", lambda: ws.home.open_desk()),
                ("desk_window_calc", lambda: _open_calc(ws)),
                ("launcher", home)]
    return [("launcher", home), ("settings", lambda: ws.open_settings())]


def _junior_plan(ws):
    """Editor Junior over Moy's Jump, its game held on one frame (a running
    cart never settles): the Rules page, a strip's picker, the number picker,
    the focus ring after a key, Words on the level's page and on the
    spikes' (their bump rule), the Map with the keys' cell, its Backdrop and
    Things drawers and "show me", the Paint and Music pages, a sound tile's
    picker, the level's page with a second counter and its "reaches" rule,
    and the full Editor's band once a block Junior has no tile for
    is in the cart."""
    from runtime import host_app
    from runtime import junior_rules as R
    drv = host_app.ConsoleDriver(ws)

    def j():
        return ws.editor_desk.junior_view()

    def rules():
        ws.home.open_desk()
        ws.open_in_editor(_cart_by_title(ws, "Moy's Jump"))
        for _ in range(3):
            drv.frame(_DT)
        pl = ws.run.player
        pl.update = None                 # the frame's game held where it is
        assert ws.editor_app.junior

    def picker():
        j().pick = {"kind": "add", "strip": 0, "tile": -1}

    def number():
        jr = j()
        jr.pick = None
        jr.tap(("tile", 1, 0))
        assert jr.pick["kind"] == "num"

    def keys():
        jr = j()
        jr.pick = None
        jr.keys = True
        jr.focus = (3, 1)

    def words():
        jr = j()
        jr.keys = False
        ws.editor_app.open_zone_tab("words")
        jr.page = R.LEVEL

    def bumps():
        j().page = "spikes"

    def held():
        for _ in range(3):
            drv.frame(_DT)
        ws.run.player.update = None
        j().restarted = 0

    def map_page():
        jr = j()
        ws.editor_app.open_zone_tab("words")
        jr.tab = "map"
        jr.play_level(1)
        held()

    def map_undo():
        jr = j()
        m = jr.mapview()
        m.stamp = "coin"
        jr.stamp_at((2, 3))
        jr.tab = "rules"
        jr.undo()
        held()

    def map_keys():
        jr = j()
        jr.mapview().flash = None
        jr.keys = True
        jr.focus = (2, 0)
        held()

    def map_drawer(kind):
        jr = j()
        jr.keys = False
        jr.mapview().drawer = kind
        held()

    def map_show():
        j().mapview().show_me = True
        held()

    def paint():
        jr = j()
        jr.keys = False
        jr.tab = "paint"
        held()

    def music():
        j().tab = "music"
        held()

    def sounds():
        import junior_rules as R
        jr = j()
        jr.tab = "rules"
        jr.page = "coin"
        jr.edit(lambda p: R.strips(p, "coin")[0].acts.insert(1, R.make_action(p, "sfx")))
        jr.tap(("tile", 0, 1))      # Level 4's fix: a sound on the coin's bump
        assert jr.pick["kind"] == "snd"
        held()

    def counters():
        jr = j()
        jr.pick = None
        jr.page = R.LEVEL
        var = jr.edit(R.add_counter, jr.kinds().tile_of("moy"))
        jr.edit(R.set_counter, var, 3, R.EACH)
        jr.edit(R.add_rule, R.LEVEL, "reach:" + var, [R.make_action(jr.program(), "again")])
        held()

    def grown():
        j().pick = None
        ws.editor_app.grow_junior()
        be = ws.block_ui.blocks_ed
        be._record()
        R.strips(be.program, "coin")[0].where.append({"t": "repeat", "p": {"times": 3},
                                                       "c": []})
        be.reflow()

    return [("junior_rules", rules), ("junior_picker", picker), ("junior_number", number),
            ("junior_keys", keys), ("junior_words", words), ("junior_bumps", bumps),
            ("junior_map", map_page), ("junior_map_undo", map_undo), ("junior_map_keys", map_keys),
            ("junior_map_backdrop", lambda: map_drawer("backdrop")),
            ("junior_map_things", lambda: map_drawer("things")), ("junior_map_show", map_show),
            ("junior_paint", paint), ("junior_music", music), ("junior_sounds", sounds),
            ("junior_counters", counters), ("junior_grown", grown)]


JUNIOR_WINDOW_SURFACES = ("junior_win_wide", "junior_win_narrow", "junior_win_min_rules",
                          "junior_win_min_picker", "junior_win_min_paint", "junior_win_min_map",
                          "junior_win_min_music")


def _junior_window_plan(ws):
    """Editor Junior over Moy's Jump in a desk window, its game held on one
    frame: wide enough for the game beside the work area, narrower (the
    Play column in the game's place), and at the window's least size with
    each page and a picker."""
    from runtime import host_app
    drv = host_app.ConsoleDriver(ws)

    def j():
        return ws.editor_desk.junior_view()

    def size(w, h):
        win = ws.wm.windows["menu"]
        if win.saved is not None:
            ws.wm.toggle_max(win)
        ws.wm.resize_window(win, w, h)
        ws.wm._move_window(win, 0, ws.wm.desk_rect()[1])
        for _ in range(3):
            drv.frame(_DT)
        ws.run.player.update = None      # the frame's game held where it is

    def wide():
        ws.home.open_desk()
        ws.open_in_editor(_cart_by_title(ws, "Moy's Jump"))
        for _ in range(3):
            drv.frame(_DT)
        assert ws.editor_app.junior
        size(1010, 540)
        assert j().full

    def narrow():
        size(860, 500)
        assert not j().full

    def least():
        size(1, 1)

    def picker():
        j().pick = {"kind": "add", "strip": 0, "tile": -1}

    def paint():
        j().pick = None
        j().tab = "paint"

    def map_page():
        j().tab = "map"

    def music():
        j().tab = "music"

    return [("junior_win_wide", wide), ("junior_win_narrow", narrow),
            ("junior_win_min_rules", least), ("junior_win_min_picker", picker),
            ("junior_win_min_paint", paint), ("junior_win_min_map", map_page),
            ("junior_win_min_music", music)]


JUNIOR_OVER_SURFACES = ("junior_o_strips", "junior_o_strips_end", "junior_o_strips_keys",
                        "junior_o_strip_words", "junior_o_hand", "junior_o_hand_picker",
                        "junior_o_carried", "junior_o_move", "junior_o_word", "junior_o_rule",
                        "junior_o_tabs", "junior_o_counters", "junior_o_picker",
                        "junior_o_picker_end")


def _junior_over_plan(ws):
    """Editor Junior over Moy's Jump, its game held on one frame, with more
    than its page holds: more rules than show, slid part of the way, to the
    end and by the keys; the hand on the page and in a picker; a stamp a
    drag carries and one's move panel; a held tile's word; and at the
    window's least size a long rule, the tabs, the counters and a picker's
    cards slid."""
    from runtime import host_app
    from runtime import junior_rules as R
    drv = host_app.ConsoleDriver(ws)

    def j():
        return ws.editor_desk.junior_view()

    def held():
        for _ in range(3):
            drv.frame(_DT)
        ws.run.player.update = None      # the frame's game held where it is
        j().restarted = 0
        j().flash = None
        ws.mark_dirty()
        drv.frame(_DT)

    def middle(t):
        ox, oy = ws.editor_desk._origin()
        x, y, w, h = [r for r, got in j()._targets if got == t][0]
        return ox + x + w // 2, oy + y + h // 2

    def drag(t, dx, dy, let_go=True):
        x, y = middle(t)
        drv.touch(x, y)
        drv.frame(_DT)
        for k in (1, 2, 3, 4, 4, 4, 4):     # at rest where it is let go
            drv.touch_drag(x + dx * k // 4, y + dy * k // 4)
            drv.frame(_DT)
        if let_go:
            drv.touch_up()
        for _ in range(3):
            drv.frame(_DT)

    def strips():
        ws.home.open_desk()
        ws.open_in_editor(_cart_by_title(ws, "Moy's Jump"))
        held()
        jr = j()
        assert ws.editor_app.junior
        jr.page = "moy"
        for when in ("press:a", "press:b", "held:up", "held:down", "held:left", "held:right"):
            jr.edit(R.add_rule, "moy", when, [R.make_action(jr.program(), "jump")])
        held()
        drag(("tile", 1, -1), 0, -100)

    def strips_end():
        drag(("tile", 5, -1), 0, -300)

    def strips_keys():
        jr = j()
        jr.keys = True
        jr.focus = (2, 0)
        jr.ws.mark_dirty()
        for _ in range(3):
            drv.press("down")
            drv.frame(_DT)

    def strip_words():
        j().keys = False
        ws.editor_app.open_zone_tab("words")
        held()

    def hand():
        jr = j()
        ws.editor_app.open_zone_tab("words")
        jr.play_level(1)
        held()
        jr.hints.stuck()
        jr.follow_hint()
        assert jr.hints.pointed() is not None

    def hand_picker():
        jr = j()
        jr.tap([t for r, t in jr._targets if r == jr.hints.pointed()[0]][0])
        held()
        assert jr.pick is not None and jr.hints.pointed() is not None

    def carried():
        jr = j()
        jr.hints.dismiss()
        jr.pick = None
        jr.tab = "map"
        held()
        t = [t for _r, t in jr._targets if t[0] == "stamp" and t[1] not in (-1, "moy")][0]
        drag(t, 200, -60, False)
        assert jr.carry is not None

    def move():
        jr = j()
        drv.touch_up()
        drv.frame(_DT)
        r, t = [(r, t) for r, t in jr._targets
                if t[0] == "stamp" and t[1] not in (-1, "moy")][0]
        jr.pick = {"kind": "move", "key": t[1], "strip": -1, "tile": -1, "at": r}
        held()

    def word():
        jr = j()
        jr.pick = None
        jr.tab = "rules"
        jr.page = "coin"
        held()
        x, y = middle(("tile", 0, -1))
        drv.touch(x, y)
        drv.frame(_DT)
        with stopped_clock(jr._press[2] + 1000):     # held a second, whatever clock the caller runs
            drv.frame(_DT)
        assert jr.held is not None

    def least():
        drv.touch_up()
        drv.frame(_DT)
        win = ws.wm.windows["menu"]
        if win.saved is not None:
            ws.wm.toggle_max(win)
        ws.wm.resize_window(win, 1, 1)
        ws.wm._move_window(win, 0, ws.wm.desk_rect()[1])
        jr = j()
        for name in ("jump", "again", "jump", "again", "jump", "again", "jump"):
            jr.edit(lambda p: R.strips(p, "coin")[0].acts.append(R.make_action(p, name)))
        held()

    def rule():
        least()
        drag(("tile", 0, 0), -90, 0)

    def tabs():
        jr = j()
        jr.tab = "map"
        m = jr.mapview()
        m.drawer = "things"
        held()
        for n, key in enumerate([t[1] for _r, t in jr._targets if t[0] == "stamp" and t[1] != -1]):
            m.stamp = key
            jr.stamp_at((4 + n, 2))
        jr.tab = "rules"
        ws.editor_app.open_zone_tab("words")
        held()
        drag(("page", "coin"), -60, 0)
        assert jr._pans["pages"].offset

    def counters():
        jr = j()
        ws.editor_app.open_zone_tab("words")
        jr.page = R.LEVEL
        for _ in range(5):
            jr.edit(R.add_counter, jr.counter_pictures()[0])
        held()
        t = [t for _r, t in jr._targets if t[0] == "counter"][1]
        drag(t, -70, 0)

    def picker():
        jr = j()
        for _ in range(10):
            jr.edit(R.add_counter, jr.counter_pictures()[0])
        jr.page = "moy"
        held()
        jr.tap(("rule", -1, -1))
        held()
        drag([t for _r, t in jr._targets if t[0] == "pick"][0], 0, -90)

    def picker_end():
        drag([t for _r, t in j()._targets if t[0] == "pick"][-1], 0, -200)

    return [("junior_o_strips", strips), ("junior_o_strips_end", strips_end),
            ("junior_o_strips_keys", strips_keys), ("junior_o_strip_words", strip_words),
            ("junior_o_hand", hand), ("junior_o_hand_picker", hand_picker),
            ("junior_o_carried", carried), ("junior_o_move", move), ("junior_o_word", word),
            ("junior_o_rule", rule), ("junior_o_tabs", tabs), ("junior_o_counters", counters),
            ("junior_o_picker", picker), ("junior_o_picker_end", picker_end)]


JUNIOR_SMALL_SURFACES = ("junior_s_rules", "junior_s_picker", "junior_s_number", "junior_s_level",
                         "junior_s_keys", "junior_s_words", "junior_s_paint", "junior_s_pictures",
                         "junior_s_map", "junior_s_levels", "junior_s_music", "junior_s_sheet",
                         "junior_s_grow")


def _junior_small_plan(ws):
    """Editor Junior on a handheld over Moy's Jump's second level: each page,
    a tile's, a number's, the pictures' and the levels' sheet, the keys' ring
    and strip, the words, and the sheet of the rest with Grow's question."""
    from runtime import host_app
    from runtime import junior_rules as R
    drv = host_app.ConsoleDriver(ws)

    def take(*targets):
        L = ws.junior_layer
        for t in targets:
            L.take(t)
        for _ in range(12):                 # its pictures, drawn over frames
            drv.frame(_DT)

    def rules():
        ws.open_in_editor(_cart_by_title(ws, "Moy's Jump"))
        for _ in range(3):
            drv.frame(_DT)
        ws.junior_layer.junior.play_level(1)
        take()

    def keys():
        j = ws.junior_layer.junior
        take(("page", "moy"))
        j.keys = True
        ws.junior_layer.run("focus_to", "r0/strip")
        take()

    def words():
        ws.junior_layer.junior.keys = False
        ws.junior_layer.words()
        take()

    def sheet(name):
        ws.junior_layer.sheet(name)
        take()

    def closed(*targets):
        ws.junior_layer.back()
        take(*targets)

    def paint():
        ws.junior_layer.words()
        take(("tab", "paint"))

    return [("junior_s_rules", rules), ("junior_s_picker", lambda: take(("rule", -1, -1))),
            ("junior_s_number", lambda: closed(("tile", 0, 0))),
            ("junior_s_level", lambda: closed(("page", R.LEVEL))),
            ("junior_s_keys", keys), ("junior_s_words", words), ("junior_s_paint", paint),
            ("junior_s_pictures", lambda: take(("pics",))),
            ("junior_s_map", lambda: closed(("tab", "map"))),
            ("junior_s_levels", lambda: take(("levels",))),
            ("junior_s_music", lambda: closed(("tab", "music"))),
            ("junior_s_sheet", lambda: sheet("more")), ("junior_s_grow", lambda: sheet("grow"))]


TOUCHPAD_DESK = ("touchpad_console", "touchpad_console_stick", "touchpad_window",
                 "touchpad_junior", "touchpad_shelf_needs", "touchpad_pause_only")
TOUCHPAD_HANDHELD = ("touchpad_handheld", "touchpad_handheld_stick",
                     "touchpad_handheld_shelf_needs", "touchpad_handheld_pause_only")
TWO_PADDLES = ROOT / "system_carts" / "moybyte.two_paddles.moy"


LARGE_SURFACES = ("large_beside", "large_top", "large_alone", "large_paused", "large_settings")


def _large_plan(ws):
    """Star Catcher, held on one frame, on a canvas that takes sixteenths as
    a P4's does (here by the nearest pixel), and the row that chose it."""
    from runtime import glass_binding, host_app
    drv = host_app.ConsoleDriver(ws)
    ws.use_inputs([("touch", "touch"), ("ble", "keys")])
    sc = ws.sys_canvas
    sc.SCALE_16THS = True

    def blit_game(gc, ox, oy, scale, defer=None, src=None):
        gc.flush_batch()
        glass_binding.game_composite(sc._buf, sc.w, sc.h, ox, oy, gc._buf, gc.w, gc.h, scale, False)
    sc.blit_game = blit_game
    sc.set_crisp_scale = lambda on: None
    ws.toggles.set_game_picture("large")

    def frames(n=3):
        for _ in range(n):
            ws.mark_dirty()
            drv.frame(_DT)

    def pad(top):
        def enter():
            ws.toggles.set_pad_top(top)
            frames()
            assert ws.tpad.shows() and ws.wm.viewport()[2] % 1
        return enter

    def beside():
        import random
        ws.wm.enter_console()
        random.seed(25)                 # where its first star falls from
        open_cart(ws, "Star Catcher")
        frames()
        ws.run.player.update = None
        pad(False)()

    def alone():
        ws.input_used("ble")
        frames()
        assert not ws.tpad.shows() and ws.wm.viewport()[2] % 1

    def paused():
        ws.pause.show()
        frames()
        assert ws.pause.open

    def settings():
        ws.pause.close()
        ws.spine.exit()
        ws.wm.leave_console()
        ws.home.open_desk()
        ws.open_settings()
        frames(2)
        ws.wm.toggle_max(ws.wm.windows["settings"])
        frames()
        ws.settings_layer._want = "game_picture"
        frames(30)

    return [("large_beside", beside), ("large_top", pad(True)), ("large_alone", alone),
            ("large_paused", paused), ("large_settings", settings)]


def _touchpad_plan(ws, cfg):
    """Moy's Jump on a console played by touch, its game held on one
    frame: the touch pad beside it full screen, then with the stick held up
    and right, and on the desk in a game window and in Junior's row. Then
    Two Paddles (needs two fingers, input touch alone) on the shelf of this
    console, which reads one, its card saying so; and played on one that
    reads five, the pad its pause alone."""
    from runtime import host_app
    drv = host_app.ConsoleDriver(ws)
    ws.use_inputs([("touch", "touch"), ("ble", "keys")])
    desk = cfg["windowed"]

    def held():
        for _ in range(3):
            drv.frame(_DT)
        ws.run.player.update = None

    def console():
        if desk:
            ws.wm.enter_console()
        open_cart(ws, "Moy's Jump")
        held()
        assert ws.tpad.shows()

    def stick():
        tp = ws.tpad
        drv.touch(tp.cx, tp.cy)
        drv.frame(_DT)
        drv.touch_drag(tp.cx + tp.ring, tp.cy - tp.ring)
        drv.frame(_DT)
        assert tp.dirs == 6

    def window():
        drv.touch_up()
        drv.frame(_DT)
        ws.spine.exit()
        ws.wm.leave_console()
        ws.home.open_desk()
        drv.frame(_DT)
        open_cart(ws, "Moy's Jump")
        drv.frame(_DT)
        win = ws.wm.windows["desktop"]
        if win.saved is not None:
            ws.wm.toggle_max(win)
        held()
        assert ws.tpad.shows()

    def junior():
        ws.spine.exit()
        ws.home.open_desk()
        ws.open_in_editor(_cart_by_title(ws, "Moy's Jump"))
        held()
        assert ws.editor_app.junior and ws.tpad.shows()

    def shelf_needs():
        drv.touch_up()
        drv.frame(_DT)
        ws.spine.exit()
        if desk:
            ws.wm.enter_console()
        ws.home.go_home()
        shutil.copytree(str(TWO_PADDLES), os.path.join(str(ws.carts_root),
                                                       TWO_PADDLES.name))
        ws.carts.rescan()
        assert select_on_home(ws, "Two Paddles") is not None
        assert ws.launcher._meta(ws.launcher.selected())[-1] == "Needs a multi-touch screen"

    def pause_only():
        ws.touch_panel = type("Panel", (), {"max": 5})()
        open_cart(ws, "Two Paddles")
        held()
        assert ws.tpad.shows() and not ws.tpad.full

    if desk:
        return [("touchpad_console", console), ("touchpad_console_stick", stick),
                ("touchpad_window", window), ("touchpad_junior", junior),
                ("touchpad_shelf_needs", shelf_needs), ("touchpad_pause_only", pause_only)]
    return [("touchpad_handheld", console), ("touchpad_handheld_stick", stick),
            ("touchpad_handheld_shelf_needs", shelf_needs),
            ("touchpad_handheld_pause_only", pause_only)]


def _desk_popover_plan(ws):
    """Every desk popover over the desk with a Calc window, at the config's
    font scale: each must fit the glass (`DESK_POPOVERS`)."""
    def popover(widget, then=None, day=_DATE):
        def enter():
            ws.close_popover()
            if widget == "clock":
                ws.home.open_desk()
                _open_calc(ws)
            ws.bar_layer.today = lambda: day       # the card sizes as it opens
            ws._golden_popover = True
            ws.widget_tap(widget)
            assert ws.sysmenu.open and ws.sysmenu.widget == widget, widget
            if then is not None:
                then()
        return enter

    def six():
        # November 2026's six weeks, the card opened at their height (a
        # month paged to keeps the card it opened in): `_quiesce` pins the
        # day back to October's, a month before
        ws.sysmenu.comp.off = 1

    def many():
        ws.settings_layer.wifi_nets = list(_NETS_MANY)

    def panel(text):
        def enter():
            from runtime.status_items import parse
            ws.close_popover()
            it = _panel_item(ws)
            it.section.set(parse(text))
            it.changed()
            ws.notices.open_status_menu(it)
            assert ws.sysmenu.open and ws.status_open is it
        return enter

    def music():
        from runtime.status_items import ITEMS
        ws.close_popover()
        for it in ITEMS.slots:          # the panels' program is gone: Music's item alone
            if it.pid:
                ITEMS._free(it)
        _music(ws, _MUSIC_LIST, ("list", "Road trip mix", "/m/r.m3u"), tab=1,
               files=_MUSIC_FILES)
        # Calc's window, open since the clock's, over Music's. Not opened
        # again: a cart opened while it runs runs afresh, and this code runs
        # as its process, so Music's item above is the run's.
        assert "desktop" in ws.wm.windows
        ws.wm.bring_to_front("desktop")
        _music_wake_off()
        ws.notices.open_status_menu(ITEMS.at(0))
        assert ws.sysmenu.open and ws.sysmenu.widget == "status"

    return [("popover_clock", popover("clock")), ("popover_clock_six",
                                                 popover("clock", six, _NOVEMBER)),
            ("popover_wifi", popover("wifi")), ("popover_wifi_many", popover("wifi", many)),
            ("popover_control", popover("control")), ("status_desk_panel", panel(_PANEL)),
            ("status_desk_panel_full", panel(_PANEL_FULL)), ("music_desk_menu", music)]


def _home_plan(ws, cfg):
    """The home alone, one surface a tab -- a config that changes only its
    arrangement (the layout's `home`)."""
    def tab(t):
        def enter():
            ws.home.go_home()
            if cfg["windowed"]:
                ws.home.open_library()
            ws.home.set_home_tab(t)
        return enter

    return [("launcher" if t == "games" else "launcher_" + t, tab(t))
            for t in HOME_TAB_IDS]


def _widget_page_plan(ws):
    """Console mode's popover for each widget, over the home."""
    def page(widget):
        def enter():
            ws.sysmenu.close()
            ws.home.go_home()
            ws._golden_popover = True
            ws.widget_tap(widget)
            assert ws.sysmenu.open and ws.sysmenu.widget == widget, widget
        return enter

    return [("page_" + w, page(w)) for w in WIDGETS]


def _open_get_carts(ws):
    """Get Carts over the carts repository's index snapshot (tests/fixtures/carts)
    through an in-memory transport, so its golden is the LIST a kid sees on a
    fresh console rather than the no-network notice. The store's free space is
    the one machine-dependent number on that screen, so it is pinned. The
    check runs to its end first, and the covers' fetches after it (the
    snapshot serves none, so each card keeps its icon): its busy page and a
    shelf whose covers are on their way both settle in pixels, and the
    golden is the shelf as it stays."""
    def enter():
        ws.cart_net = MemNet({INDEX_URL: snapshot("index.json")})
        app = ws.app("getcarts")
        app._inst.free = lambda: (64 * 1048576, 4096)
        ws.spine.open_app(app)
        for _ in range(20):
            if app.phase != "checking" and not app._covers and not app._jobs:
                break
            _quiesce(ws)
            ws.mark_dirty()
            ws.frame(_DT)
    return enter


def _get_carts_consent(ws):
    """The install prompt over Get Carts' shelf's first cart, its lines the
    permission table's for a cart that asks for the network, its own
    settings and nearby consoles."""
    def enter():
        from runtime import app_perms
        app = ws.app("getcarts")
        app.cur = app.rows[0]
        app.question = app_perms.prompt(
            {"runtime": "lua", "permissions": ["graphics", "network", "prefs", "multiplayer"]})
        app._go("consent")
    return enter


def surface_names(config_name):
    """The surfaces a config covers -- the key set its goldens must carry."""
    cfg = CONFIGS[config_name]
    if cfg.get("plan") == "popovers":
        return ["desk_window_calc"] + ["popover_" + w for w in WIDGETS]
    if cfg.get("plan") == "desk_popovers":
        return list(DESK_POPOVERS)
    if cfg.get("plan") == "widget_pages":
        return ["page_" + w for w in WIDGETS]
    if cfg.get("plan") == "home":
        return ["launcher" if t == "games" else "launcher_" + t for t in HOME_TAB_IDS]
    if cfg.get("plan") == "menus":
        return list(MENU_SURFACES if cfg["windowed"] else HAND_MENU_SURFACES)
    if cfg.get("plan") == "procs":
        return list(PROCS_SURFACES)
    if cfg.get("plan") == "tasks":
        return list(TASKS_SURFACES)
    if cfg.get("plan") == "music":
        return list(MUSIC_DESK if cfg["windowed"] else MUSIC_HANDHELD)
    if cfg.get("plan") == "music_noaudio":
        return ["music_noaudio"]
    if cfg.get("plan") == "status":
        return list(STATUS_DESK if cfg["windowed"] else STATUS_HANDHELD)
    if cfg.get("plan") == "net":
        return list(NET_DESK if cfg["windowed"] and not cfg.get("console") else NET_HANDHELD)
    if cfg.get("plan") == "osk":
        return list(OSK_DESK if cfg["windowed"] else OSK_HANDHELD)
    if cfg.get("plan") == "pad":
        return list(PAD_DESK if cfg["windowed"] else PAD_HANDHELD)
    if cfg.get("plan") == "twin":
        return list(TWIN_SURFACES)
    if cfg.get("plan") == "junior":
        return list(JUNIOR_SURFACES)
    if cfg.get("plan") == "junior_window":
        return list(JUNIOR_WINDOW_SURFACES)
    if cfg.get("plan") == "junior_over":
        return list(JUNIOR_OVER_SURFACES)
    if cfg.get("plan") == "junior_small":
        return list(JUNIOR_SMALL_SURFACES)
    if cfg.get("plan") == "upright":
        return list(UPRIGHT_SURFACES)
    if cfg.get("plan") == "wide":
        return ["wide_settings", "wide_settings_foot"] + (
            ["wide_" + p for p in WIDE_PAGES] if cfg["theme"] == "window" else []) + ["wide_appearance"]
    if cfg.get("plan") == "large":
        return list(LARGE_SURFACES)
    if cfg.get("plan") == "touchpad":
        return list(TOUCHPAD_DESK if cfg["windowed"] else TOUCHPAD_HANDHELD)
    if cfg.get("plan") == "setup":
        return ["setup_" + s for s in SETUP_STEPS]
    if cfg.get("plan") == "kids":
        return list(KIDS_DESK if cfg["windowed"] else KIDS_HANDHELD)
    if cfg.get("plan") == "pages":
        return list(PAGES_DESK if cfg["windowed"] else PAGES_HANDHELD)
    if cfg.get("plan") == "sidebar":
        return list(SIDEBAR_DESK if cfg["windowed"] else SIDEBAR_HANDHELD)
    names = []
    if cfg["windowed"] and not cfg.get("console"):
        names += ["desk", "desk_window_calc", "desk_window_projects"]
    names += ["launcher", "settings"]
    names += ["settings_achievements", "settings_licences", "settings_licence",
              "settings_log", "settings_permissions", "about", "unlock_banner"]
    names += ["editor_" + t for t in TABS]
    for a in APPS:
        if a == "terminal":
            continue
        names.append("app_" + a)
        if a == "getcarts":
            names.append("app_getcarts_consent")
        if a == "appearance" and cfg.get("appearance"):
            names += ["app_appearance_walls", "app_appearance_name"]
    names += ["script_console"]
    for a, _title in APP_CARTS:
        names.append("app_" + a)
    names += ["app_notes_note", "app_notes_script"]
    names += ["web_console", "app_terminal"]
    if cfg.get("appearance"):
        names += ["app_terminal_listing", "app_terminal_completion", "app_terminal_keys"]
        if not cfg["windowed"]:
            names.append("app_terminal_touch")
        names += ["app_terminal_edit", "app_terminal_top", "app_terminal_neofetch",
                  "app_terminal_colours", "app_terminal_ansi"]
        if not cfg["windowed"]:
            names += list(CODE_SURFACES)
    names += ["open_with", "pick", "app_files_document", "app_moymesh"]
    names += [name for name, _lua in MESH_PAGES]
    if cfg["windowed"] and not cfg.get("console"):
        names.append("desk_two_windows")
    names.append("launcher_make_broken")
    if cfg.get("card"):
        names += ["card_" + kind for kind in CARD_TROUBLE]
    return names


def _ui():
    from runtime import ui_draw
    return ui_draw


def capture(config_name, carts_dir, golden=None, moved=None):
    """{surface: sha256} for one configuration. With `golden`, a surface that
    moved from it is written as a PNG (`pixel_goldens`) and its path added to
    `moved`."""
    cfg = CONFIGS[config_name]
    import wallclock
    now = wallclock._now
    wallclock._now = lambda: _NOW
    try:
        with stopped_clock(_TICKS):
            return _capture(cfg, config_name, carts_dir, golden, moved)
    finally:
        wallclock._now = now


def _leave(ws, kind):
    """Put back what a plan leaves process-wide: the console's run, its
    services, the theme and the input `kind` it was built under."""
    from runtime import ui_draw
    ws.home.go_home()                   # the run in front ends: its canvas is the glass's
    from runtime import scheduler
    scheduler.SCHED.reset()        # a service a plan started is process-wide too
    from runtime import notifications
    notifications.NOTES.reset()    # ...and so is what it posted
    from runtime import devices
    devices.MIC[0] = 0             # ...and the microphone's holder
    from runtime import moy_lora, moybyte
    while moy_lora.owner():        # ...and the radio, Moy Mesh's service's
        moybyte.end(moy_lora.owner())
    from runtime.host import lora_sim
    lora_sim.remove()
    _network_off()                 # ...and the SSH server the net plan fakes
    _ui().use_shape(None)          # the shape is process-wide: leave none behind
    _ui().theme_uninstall()        # ...as is the installed package
    ui_draw.input_kind(kind[0])    # ...and the input in use
    ui_draw.hint_kind(kind[1])     # ...and the keys its hints name
    ui_draw.menu_twin(False)       # ...and the menu button the board draws
    from runtime import layout_base
    layout_base.dock_keys(0)       # ...and the on-screen keyboard's dock
    ui_draw.keys_docked(False)
    ws.app("terminal").close_session()   # ...and the shell's session
    crash_guard._native = _CRASH_NATIVE  # ...and the kernel's crash record


def _capture(cfg, config_name, carts_dir, golden, moved):
    ws = _build(cfg, carts_dir)
    expect_bytes = ws.glass_canvas.w * ws.glass_canvas.h * 2  # RGB565
    out = {}
    from runtime import ui_draw
    kind = ui_draw.input_kind(), ui_draw.hint_kind()
    try:
        for name, enter in _surface_plan(ws, cfg):
            enter()
            assert len(bytes(ws.glass_canvas._buf)) == expect_bytes, (
                "%s/%s: the glass is %d bytes, expected %d (w*h*2)"
                % (config_name, name, len(bytes(ws.glass_canvas._buf)), expect_bytes))
            out[name] = _render(ws, name, config_name)
            if golden is not None:
                cv = ws.glass_canvas
                moved.append(pixel_goldens.check(
                    name, out[name], golden.get(name),
                    lambda: pixel_goldens.rgb565_rows(cv._buf, cv.w, cv.h),
                    cv.w, cv.h))
    finally:
        _leave(ws, kind)
    return out


# ---------------------------------------------------------------------------
# the goldens file + the explicit re-baseline
# ---------------------------------------------------------------------------

def _load_goldens():
    if not GOLDEN_FILE.exists():
        raise AssertionError(
            "%s is missing. Baseline it deliberately:\n    %s"
            % (GOLDEN_FILE, REBASELINE_CMD))
    return json.loads(GOLDEN_FILE.read_text(encoding="utf-8"))


def _updating(request):
    if os.environ.get(UPDATE_ENV):
        return True
    # The pytest flag is registered in tests/conftest.py; `getoption` with a
    # default keeps this module importable without it.
    return bool(request.config.getoption("--update-goldens", default=False))


# config -> ({surface: hash}, {surface: [whole, rest]}), filled only while updating
_CAPTURED = {}


@pytest.fixture(scope="module", autouse=True)
def _write_goldens_on_teardown(request):
    """Write the re-baselined file ONCE, after the last test in this module.

    Per-test writes would race under xdist, so update mode refuses to run
    distributed (below) and accumulates into `_CAPTURED` instead."""
    yield
    if not _CAPTURED:
        return
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    stored = {}
    if GOLDEN_FILE.exists():
        stored = json.loads(GOLDEN_FILE.read_text(encoding="utf-8"))
    stored.update({c: got for c, (got, _) in _CAPTURED.items()})
    if set(_CAPTURED) == set(CONFIGS):
        # A FULL re-baseline may prune configs that no longer exist; a partial
        # one (`-k tdeck`) must never delete the rows it did not render.
        stored = {k: v for k, v in stored.items() if k in CONFIGS}
    GOLDEN_FILE.write_text(
        json.dumps(stored, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    counts = json.loads(COUNTS_FILE.read_text(encoding="utf-8")) \
        if COUNTS_FILE.exists() else {}
    counts.update({c: drawn for c, (_, drawn) in _CAPTURED.items()})
    counts = {k: v for k, v in counts.items() if k in stored}
    COUNTS_FILE.write_text("{\n%s\n}\n" % ",\n".join(
        '  "%s": {\n%s\n  }' % (c, ",\n".join(
            '    "%s": %s' % (k, json.dumps(v)) for k, v in sorted(counts[c].items())))
        for c in sorted(counts)), encoding="utf-8")


# ---------------------------------------------------------------------------
# the tests
# ---------------------------------------------------------------------------

def test_every_cover_builds_in_its_own_frame_under_test():
    """The pin the goldens stand on is the suite's, in force for every test."""
    from runtime import cover_cache
    assert cover_cache._COVER_SLICE_MS >= _COVER_SLICE_UNBOUNDED


@pytest.mark.parametrize("config_name", sorted(CONFIGS))
def test_shell_surfaces_match_goldens(config_name, tmp_path, request,
                                     monkeypatch):
    from runtime import ui_draw
    del ui_draw.primary_warnings[:]
    ui_draw._PRIMARY_WARNED.clear()
    updating = _updating(request)
    golden = None if updating else _load_goldens().get(config_name)
    pngs = []
    got = capture(config_name, tmp_path / "carts",
                  None if updating else golden or {}, pngs)
    assert ui_draw.primary_warnings == [], (
        "a surface draws more than one primary button in a frame (DESIGN.md, "
        "'Button kinds'): %r" % ui_draw.primary_warnings)
    many = {s: n for (c, s), n in _MARKED.items() if c == config_name and n > 1}
    assert not many, (
        "a frame draws more than one focus mark (DESIGN.md, the marks: "
        "exactly one a screen, never in a window behind): %r" % many)
    # Now: another test of this file may render the same surfaces again.
    drawn = {s: _DRAWN[(config_name, s)] for s in got}
    if updating:
        assert not hasattr(request.config, "workerinput"), (
            "re-baselining under xdist would have every worker rewrite the "
            "goldens file. Run it serially:\n    " + REBASELINE_CMD)
        _CAPTURED[config_name] = got, drawn
        pytest.skip("re-baselining %s (%d surfaces)" % (config_name, len(got)))

    assert golden is not None, (
        "no goldens stored for config %r (axes: %s). Baseline it:\n    %s"
        % (config_name, _axes(CONFIGS[config_name]), REBASELINE_CMD))

    moved = []
    for surface in sorted(set(got) | set(golden)):
        want = golden.get(surface)
        have = got.get(surface)
        if want != have:
            moved.append((surface, want, have))
    if moved:
        lines = [
            "SHELL PIXELS MOVED -- config %r" % config_name,
            "  axes: %s" % _axes(CONFIGS[config_name]),
            "  %d surface(s) changed:" % len(moved),
        ]
        for surface, want, have in moved:
            lines.append("    %-20s golden=%s  rendered=%s"
                         % (surface,
                            (want[:16] + "..") if want else "<absent>",
                            (have[:16] + "..") if have else "<not rendered>"))
        lines.append("")
        lines.append("  Each line is one shell surface whose rendered system "
                     "canvas no longer hashes to the bytes stored in")
        lines.append("  %s." % GOLDEN_FILE.relative_to(ROOT))
        lines.append("  If the change is INTENDED and you can say which pixel "
                     "moved and why, re-baseline deliberately:")
        lines.append("    " + REBASELINE_CMD)
        raise AssertionError("\n".join(lines) + pixel_goldens.message(pngs))

    pinned = json.loads(COUNTS_FILE.read_text(encoding="utf-8")).get(config_name, {})
    off = _budget_moves(pinned, drawn)
    assert not off, (
        "DRAW BUDGET MOVED -- config %r, [fills, texts] of the dearest frame "
        "(whole) or of the frame at rest (rest):\n%s\n"
        "  Same pixels, different work. A cheaper draw is re-pinned; a dearer "
        "one needs a reason first. Re-pin with:\n    %s"
        % (config_name, "\n".join(off), REBASELINE_CMD))


def _budget_moves(pinned, drawn):
    """A line for each pair of `drawn` that is not `pinned`'s, naming it."""
    lines = []
    for s in sorted(drawn):
        for pair, was, now in zip(_PAIRS, pinned.get(s) or (None, None), drawn[s]):
            if now != was:
                dearer = was is None or any(n > w for n, w in zip(now, was))
                lines.append("    %-24s %-5s pinned %s, drew %s (%s)"
                             % (s, pair, was, now, "DEARER" if dearer else "cheaper"))
    return lines


def test_a_budget_that_moves_names_its_pair():
    """A page whose whole draw doubles while it rests at nothing is named, and
    so is one that no longer rests."""
    pins = {"a": [[58, 8], [0, 0]], "b": [[9, 6], [2, 0]]}
    assert _budget_moves(pins, pins) == []
    whole, = _budget_moves(pins, dict(pins, a=[[110, 8], [0, 0]]))
    assert whole.split() == "a whole pinned [58, 8], drew [110, 8] (DEARER)".split()
    rest, = _budget_moves(pins, dict(pins, b=[[9, 6], [1, 0]]))
    assert rest.split() == "b rest pinned [2, 0], drew [1, 0] (cheaper)".split()
    assert len(_budget_moves({}, {"new": [[1, 1], [0, 0]]})) == 2


def _no_cover(covers, n):
    """`CoverCache._take` with no headroom for a cover: each COVER cache
    refused, every other cache the ledger's."""
    from runtime import moy_mem as mm
    mm.chaos(mm.CHAOS_REFUSE)
    try:
        return mm.cache(n, mm.COVER)
    finally:
        mm.chaos(mm.CHAOS_OFF)


@pytest.mark.parametrize("mode", ["drop", "refuse"])
@pytest.mark.parametrize("config_name", sorted(CONFIGS))
def test_the_goldens_hold_under_the_chaos_lever(config_name, mode, tmp_path, request,
                                                monkeypatch):
    """The ledger's chaos lever (native/moy_kernel/memory_budget.md 7): with
    every unheld cache dropped at each take, each surface draws its golden
    -- a cache saves a repaint, never changes one. With every cache refused
    it draws what it draws where only the shelf's covers are refused: a
    cover is the one cache that is content, and a cover refused shows the
    cart's lettered face, as one still decoding does."""
    if _updating(request):
        pytest.skip("re-baselining: the goldens are being written")
    from runtime import moy_mem as mm
    from runtime import cover_cache
    want = _load_goldens().get(config_name)
    assert want is not None, "no goldens stored for config %r" % config_name
    if mode == "refuse":
        with monkeypatch.context() as m:
            m.setattr(cover_cache.CoverCache, "_take", _no_cover)
            want = capture(config_name, tmp_path / "ref" / "carts")
    pngs = []
    mm.chaos(mm.CHAOS_DROP if mode == "drop" else mm.CHAOS_REFUSE)
    try:
        # (a path as deep as the reference's: a dialog's hints fit its text)
        got = capture(config_name, tmp_path / "run" / "carts", want, pngs)
    finally:
        mm.chaos(mm.CHAOS_OFF)
    moved = sorted(s for s in set(got) | set(want) if got.get(s) != want.get(s))
    assert not moved, ("SHELL PIXELS MOVED under the chaos lever (%s) -- config %r: %s"
                       % (mode, config_name, moved)) + pixel_goldens.message(pngs)


def test_goldens_do_not_read_the_wall_clock(tmp_path, request, monkeypatch):
    """A slow machine renders the same goldens: with the input clock jumping
    past the pointer's linger on every read, the config whose page lies under
    the parked pointer still hashes to its golden. The pointer is pinned by
    `_quiesce`, not by how soon a workstation reaches its settled frame."""
    if _updating(request):
        pytest.skip("re-baselining")
    from runtime import moy_input
    now = [0]

    def jumping():
        now[0] += 2 * moy_input.POINTER_LINGER_MS
        return now[0]
    monkeypatch.setattr(moy_input, "_ticks_ms", jumping)
    name = "tdeck_320x240_fs1_moy_menus"
    got = capture(name, tmp_path / "carts")
    golden = _load_goldens()[name]
    moved = sorted(s for s in set(got) | set(golden) if got.get(s) != golden.get(s))
    assert not moved, "%r moved under a slow clock" % moved


@pytest.mark.parametrize("name", ["tdeck_320x240_fs1_status",
                                  "p4_1024x600_cs2_fs1_junior_window"])
def test_goldens_stand_on_a_stopped_clock(name, tmp_path, request, monkeypatch):
    """A busy machine renders the same goldens: with the tick clock racing
    a second ahead at every read, the paused game under the bar (its ticks
    and its time) and the map's undo flash still hash to their goldens,
    because `capture` stops the clock (`stopped_clock`)."""
    if _updating(request):
        pytest.skip("re-baselining")
    import time
    now = [0]

    def racing():
        now[0] += 1000
        return now[0]
    monkeypatch.setattr(time, "ticks_ms", racing, raising=False)
    monkeypatch.setattr(time, "ticks_us", lambda: racing() * 1000, raising=False)
    monkeypatch.setattr(time, "ticks_diff", lambda a, b: a - b, raising=False)
    monkeypatch.setattr(time, "ticks_add", lambda t, d: t + d, raising=False)
    got = capture(name, tmp_path / "carts")
    golden = _load_goldens()[name]
    moved = sorted(s for s in set(got) | set(golden) if got.get(s) != golden.get(s))
    assert not moved, "%r moved under a racing tick clock" % moved


def test_goldens_file_covers_exactly_the_matrix(request):
    """No stale rows, no missing rows -- a deleted surface or a renamed config
    has to be re-baselined rather than quietly left behind in the file."""
    if _updating(request):
        pytest.skip("re-baselining: the file is rewritten at module teardown")
    stored = _load_goldens()
    assert sorted(stored) == sorted(CONFIGS), (
        "stored configs %s != matrix %s -- re-baseline:\n    %s"
        % (sorted(stored), sorted(CONFIGS), REBASELINE_CMD))
    for config_name in CONFIGS:
        assert sorted(stored[config_name]) == sorted(surface_names(config_name)), (
            "config %r: stored surfaces %s != expected %s -- re-baseline:\n    %s"
            % (config_name, sorted(stored[config_name]),
               sorted(surface_names(config_name)), REBASELINE_CMD))
        for surface, digest in stored[config_name].items():
            assert isinstance(digest, str) and len(digest) == 64, (
                "%s/%s: %r is not a sha256 hex digest"
                % (config_name, surface, digest))


def test_no_two_surfaces_of_a_config_are_the_same_picture(request):
    """A surface that shows another one's pixels pins nothing of its own: its
    page closed before the render, or never opened."""
    if _updating(request):
        pytest.skip("re-baselining: the goldens are being written")
    twins = []
    for config, golden in _load_goldens().items():
        first = {}
        for surface, h in sorted(golden.items()):
            if first.setdefault(h, surface) != surface:
                twins.append("%s: %s is %s" % (config, surface, first[h]))
    assert not twins, twins


def test_every_axis_is_actually_exercised():
    """The matrix must MOVE each axis, not merely name it. A config list that
    silently collapsed onto one geometry would keep every golden green while
    covering nothing."""
    sizes = {(c["sys_size"] or (320, 240)) for c in CONFIGS.values()}
    assert (320, 240) in sizes and (480, 320) in sizes
    assert {c["font_scale"] for c in CONFIGS.values()} >= {1, 2, 3}
    assert {c["variant"] for c in CONFIGS.values()} == {"dark", "light"}
    assert {c["windowed"] for c in CONFIGS.values()} == {True, False}
    assert {bool(c["diagonal_in"]) for c in CONFIGS.values()} == {True, False}
    from runtime.layout_base import class_of
    assert {class_of(c["diagonal_in"]) for c in CONFIGS.values()} == {
        "handheld", "desk"}
    assert {c.get("render", 1) for c in CONFIGS.values()} == {1, 2}


# A running APP CART on the fixed 320x240 GAME raster would draw its minimal
# bar there too -- `bar_layer._bar_canvas("tool")` IS `ws.run.canvas` and its
# height the flat `_STATUS_H` -- and hash the same on both sides of the
# declared diagonal, #203 working rather than missing. No golden surface does
# since Notes, the one app cart here, became responsive (it takes the whole
# surface and its bar moves with the diagonal). Asserted BOTH ways below, so
# an exemption that stops being true goes red instead of widening.
TAP_FLOOR_EXEMPT = frozenset()


def test_the_tap_floor_moves_chrome_and_leaves_text_alone(request):
    """#203's whole claim, as pixels. Two configs differ ONLY by the declared
    panel diagonal, so every surface that draws OS chrome must differ -- and the
    surfaces that draw none must not."""
    if _updating(request):
        pytest.skip("re-baselining: the file is rewritten at module teardown")
    stored = _load_goldens()
    plain = stored["guition_480x320_fs1_dark"]
    floored = stored["guition_tapfloor_dark"]
    same = [s for s in plain
            if s not in TAP_FLOOR_EXEMPT and plain[s] == floored.get(s)]
    assert not same, (
        "these surfaces hash IDENTICALLY with and without the tap-target "
        "floor, i.e. the declared diagonal reached nothing: %s" % sorted(same))
    moved = [s for s in TAP_FLOOR_EXEMPT if plain[s] != floored.get(s)]
    assert not moved, (
        "these surfaces are exempt because they draw on the scaled GAME "
        "raster, and they moved with the diagonal: %s" % sorted(moved))


def test_the_light_variant_really_draws_different_pixels(request):
    """The blind spot this harness was built for: `variant="light"` appeared
    five times in the suite and was never followed by a draw, so a light panel
    could have rendered black-on-black forever. Two configs differ ONLY by the
    variant, so every surface that reads a theme token must differ."""
    if _updating(request):
        pytest.skip("re-baselining: the file is rewritten at module teardown")
    stored = _load_goldens()
    dark = stored["tdeck_320x240_fs1_dark"]
    light = stored["tdeck_320x240_fs1_light"]
    same = [s for s in dark if dark[s] == light.get(s)]
    assert not same, (
        "these surfaces hash IDENTICALLY in dark and light, i.e. they ignore "
        "the theme variant: %s" % sorted(same))


def test_editor_tabs_render_independently(tmp_path):
    """An Editor tab renders the same pixels whatever tab was rendered before it.

    `_surface_plan` re-opens the Editor per tab, and that alone does not buy
    independence: the tab layouts are singletons on `ws` that another tab can
    leave bound to other geometry. In #216 the Blocks tab bound
    `ws.scene_ui.layout` to a pane of its own and the Scene tab entered
    afterwards drew into it, so one golden was a function of the surface
    before it; `EditorApp._relayout_tab` re-derives the entered tab's layout.

    Every ORDERED PAIR, at the largest handheld config. The pairs share one
    workstation, so the state also ACCUMULATES across them -- a stronger claim
    than pairwise, for the price of one build."""
    cfg = CONFIGS[_INDEPENDENCE_CONFIG]
    alone = {tab: _editor_tab_hash(_build(cfg, tmp_path / ("alone_" + tab)), tab)
             for tab in TABS}
    ws = _build(cfg, tmp_path / "pairs")
    leaked = []
    for before in TABS:
        for tab in TABS:
            if tab == before:
                continue
            _editor_tab_hash(ws, before)
            if _editor_tab_hash(ws, tab) != alone[tab]:
                leaked.append("%s after %s" % (tab, before))
    assert not leaked, (
        "these Editor tabs render DIFFERENT pixels depending on which tab was "
        "rendered before them (config %r, cart %r): %s. A tab must re-derive its "
        "own state on entry -- see EditorApp._relayout_tab."
        % (_INDEPENDENCE_CONFIG, _EDITOR_CART, leaked))


def test_tab_ladder_is_fully_covered():
    """Every real Editor tab has a golden (the sentinel PROJECTS/UNDO/REDO/PLAY
    zone entries are actions, not tabs)."""
    from runtime import editor_app
    live = tuple(t for t, _glyph in editor_app.ZONE_ITEMS
                 if t and not t.startswith("\x00"))
    assert live == TABS, (
        "the Editor tab ladder changed (%s) -- add the new tab here and "
        "re-baseline:\n    %s" % (list(live), REBASELINE_CMD))


def test_every_registered_app_is_covered(tmp_path):
    """Every registered system app has a golden. A new app that skips this
    list is a coverage hole the refactor would not see."""
    ws = _build(CONFIGS["tdeck_320x240_fs1_dark"], tmp_path / "carts")
    assert sorted(a.id for a in ws.app_layers) == sorted(APPS), (
        "the system-app registry changed (%s) -- add the new app here and "
        "re-baseline:\n    %s" % (sorted(a.id for a in ws.app_layers), REBASELINE_CMD))


def test_every_app_cart_is_covered(tmp_path):
    """The other half: an app that is a CART is claimed by no registry, so its
    coverage is pinned against the seeded store."""
    ws = _build(CONFIGS["tdeck_320x240_fs1_dark"], tmp_path / "carts")
    carts = {c.get("title") for c in ws.carts.all if ws.spine.is_user_app(c)}
    assert carts == {title for _s, title in APP_CARTS}, (
        "the app-cart roster changed (%s) -- add it to APP_CARTS and "
        "re-baseline:\n    %s" % (sorted(carts), REBASELINE_CMD))
