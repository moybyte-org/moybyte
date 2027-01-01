---
paths:
  - "runtime/**"
---

<!-- The shell kernel and the invariants its refactors left. -->

### Host == device: the shared console (important)

The console UI is **one codebase** that both the host simulator and the
device run — they render the *same* pixels in the *same* faces: the shell draws
its theme's faces (Day Sans, Inter, Atkinson Hyperlegible; `runtime/toolkit/fontset.py`),
and petme128 is the carts' font.
The canonical sources live in `runtime/`; `build.sh` **stages copies into the
firmware `modules/` tree**, re-staged every build and gitignored, so the device
freezes the identical code. The shipped **2026-07 shell** (spec
`docs/shell_ux_v1.md`) is everything-is-a-process: two concerns — authoring and
playing — joined by one primitive, `run(cart)` plays until exit and returns control
to whoever called it.

- `runtime/shell/console.py` — the shell **kernel**: `Workstation`, shrunk by the 2026-07
  refactor to a compositor — the Layer-stack frame loop, the shared draw
  toolkit (`_glyph`/`_icon`/`_btn`) and store/service attach points
  (`carts_store`/`wifi`/`updater`); the rest of the console is its services,
  one object per `console_*` module that `Workstation.__init__` builds over
  itself (`ws.router`, `ws.home`, `ws.spine`, ...; `runtime/README.md` lists
  them): the key and pointer routers are `console_input.py`'s, and the spawn/exit verbs, app registration and
  the WiFi lease `runtime/shell/console_spine.py`'s, over the spine's components
  in `native/moy_spine` and the lease table's radio rows (ids, kinds and tags,
  never objects); everything
  the user sees is an app it runs. Backend-agnostic: injected `make_api` + cart
  store. (frozen as `console`)
- **The 2026-07 shell split** — `project.py` / `player.py` / `editor_app.py` /
  `wm.py` / `wm_windowed.py`. `runtime/README.md` says what each file holds and
  `docs/shell_ux_v1.md` is the UX authority; what neither can tell you:
  - **`Player` has zero knowledge of who launched it.** `run(cart)` plays until
    exit and returns to the CALLER — launcher→launcher, Editor-PLAY→the same tab.
    A run that stops opens the **stop card**, the pause card's sibling
    (docs/history/look_2026-10.md step 33): its See why is the crash-to-code throw,
    and with no open cart, or for a compiled (`"runtime": "wasm"`) cart's
    trap, which has no source line, it offers Restart and Home alone.
  - **There is NO SAVE and no dirty star** (#111). Commits ride a typing-idle
    debounce plus every exit path; a commit also appends the undo journal and runs
    graduation detection.
  - **All seven Editor tabs lay out through their `*Layout` formulas on every
    canvas, the T-Deck's 320×240 included**, so the Editor reflows to any panel
    or window size — **only a RUNNING GAME is fixed at its canvas (320×240
    unless it declares one)**; an app that lays out (`_layout`, a UI tree)
    takes the surface it runs on: the glass, its desk window, or the desk
    Editor's Run slot.
  - **`ws.screen` is a read-only PROJECTION of the WM back-stack top**, not state.
    The visible/draw stack is memoized (zero per-frame list churn, #66).
  - **`WindowedWM` is host/P4 only and deliberately NOT staged to the S3.**
    Windows exist only in DESKTOP mode (`wm.mode`,
    `docs/theme_and_shell_2026-11.md` §8.1); console mode parks them outside the
    back-stack and presents every kind fullscreen, and every tier-sensitive
    branch reads the mode, never the stack shape.
  - **Input focus is decoupled from the back-stack**: clicking a window or its chip
    moves keyboard focus WITHOUT popping, so a playtest keeps ticking while the
    Editor beside it is typed in — its pointer feed click-stripped so the
    background cart never eats editor taps. Only an explicit exit ends a run,
    and closing the Editor is one for its own playtest (owner, 2026-10-31); a
    game the pause card's Play in a window moved out (`WindowedWM.play_in_window`,
    on every board with a desk, console mode included) is its own window,
    outlives the Editor and takes the Game tab out of its workspaces while it
    lasts. Play on the desk is full screen with no window buttons; Projects'
    Play runs a Make card in a window (`docs/theme_and_shell_2026-11.md` §8.1).
    The keyboard's text mode follows focus: the input policy
    (`runtime/shell/input_policy.py`) derives it each frame from the focused
    window's surface, so a field in one never leaves a game beside it in text
    mode.
- **Editor-as-an-app UX (this replaced the maker/player tap-mode):** the home
  (`docs/theme_and_shell_2026-11.md` §8.10) has four tabs, and a tap on Games, Mine or
  Apps **always RUNS the cart** (an app's opens the app) — no mode, no type
  dispatch; a tap on **Make** EDITS. **Make is the ONE projects list** (owner,
  2026-10-14): there is no project picker on any tier and no PROJECTS button
  on the Editor's bar (its X pops back to where it was opened from); Make's
  verbs are ＋New / CHANGE / Duplicate / DEL, and in the desk's Projects window PLAY
  (third, in a desk window) (DEL, like every Delete of a cart, asks first:
  `shell_cards.DeleteConfirm`). The desk's
  PROJECTS is the same home in a window (`HomeWindowLayer`): the console
  home's design (hero, details, shelf) in the window's content rect whatever
  the theme's home arrangement, on Make; a pick there opens its window above
  it, but a full-screen Projects hands its screen to the Editor it opens and
  the Editor's back gives it back (`WindowedWM.hand_screen`, owner
  2026-12-06). On a board with a desk the Editor is always a window: a Make pick,
  CHANGE or NEW from the console-mode home goes back to the desk first
  (owner, 2026-10-20), and its X comes back (`Workstation.editor_closed`).
  **Wallpapers are backdrop-only**: on none of the tabs that run, chosen on Settings'
  **Theme and wallpaper** page (the ONE appearance surface; the desk's
  right-click menu opens it too),
  still editable on Make.
- **Lay out in the content rect, never under a bar's rows.** A surface under
  the host's bar takes its geometry from its layout's `cx`/`cy`/`cw`/`ch`
  (`layout_base.content_of`, the function the bar itself is placed by), never
  `18 * cs` as its top or `h` as its floor; the bar's own rects (right zone,
  lent zone, the fixed game-canvas cluster) are BAR coordinates, which
  `BarLayer.handle_bar_tap` translates a tap into. Bars are global
  (docs/theme_and_shell_2026-11.md §8.5): `tests/test_content_rect.py` moves the bar
  to the bottom and fails a surface that stayed behind.
- **The zoned top bar (#46, macOS-menu-bar model):** one OS-owned bar, its
  metric class's bar (`layout_base.bar_rows`): 18px × the CHROME scale on a
  handheld — `chrome.Layout`'s `cs` (#203), which equals the font scale unless
  a board declared a panel diagonal small enough that a 16px icon falls under
  `chrome.MIN_TAP_MM` (which boards do is pinned in `tests/test_board_toml.py`)
  — and 40px on a desk (a declared glass of 5" or more, the P4s), whose `cs` is
  its unit of 2 at chrome size 1 (docs/history/look_2026-10.md step 9). RIGHT
  zone = OS status (clock/wifi/batt) and the apps' status items
  (`runtime/system/status_items.py`; how they read on each tier is
  docs/theme_and_shell_2026-11.md §1.5). An item allocates nothing per
  frame and draws its section AS its process; a handheld's cluster is one
  stop, and the bar reserves its focus ring's room. The LEFT zone opens with the **back
  chevron** (`BarLayer.draws_back`; a layout that places the `close` widget
  gets its X instead): one level back, as Esc and B (`InputPolicy.back` for a
  registered app, whose `back()` steps its own pages); the launcher root draws
  one only above its mode's floor -- console mode over a P4's parked desk --
  and the Editor's one bar none (its B and Esc step back, and it shows no
  Wi-Fi). LEFT zone = LENT to the active app (`draw_zone`):
  the home shows the active tab's verbs on the selected card, the Editor its
  tab ladder, UNDO, REDO and PLAY (on a desk its workspaces instead, and a Help
  that docks the Handbook beside the panes), both
  lent from `runtime/editors/editor_ui.py`'s rows (`head`, `desk_head`). Icons are the theme's icon set where its look names
  one and the image carries it (`runtime/toolkit/iconsets.py`: a smooth set's masks or the pixel
  set, a tile a slot of its `SLOTS`), else 16×16 sprites from the shell's baked `IconSheet`; the slots a
  theme's `icons.pixel_slots` names draw from the tiles its package ships, on what the
  Python shell draws alone (`runtime/toolkit/iconsets.py`). **The bar hides entirely while a GAME plays** (the cart
  owns all 320×240) and shows again over its pause card on a handheld;
  tools/apps run WITH the bar (Moy, back, title, status) so
  they're always exitable.
- **Exit model (#71's BACKSPACE pause machinery is retired).** A game is left
  through the pause menu, which the console's one key opens (`start`:
  `Workstation.system_key`; the T-Deck's is Mic); BACKSPACE is a plain key with
  no hold gesture, so a `textmode(True)` game needs no exit of its own. Tools
  and apps leave by the bar's back. `docs/shell_ux_v1.md` §9 and §9a.
- `runtime/editors/editors_*.py` — the editor cores, one module per editor:
  `CodeEditor` (`editors_code`), `PaintEditor` (`editors_paint_map`). Each is
  frozen under its own name. The formats they edit, `SpriteSheet` / `TileMap` /
  `IconSheet` (16×16 icon tiles: the shell's baked bar icons and a theme's own
  pixel tiles), are `runtime/carts/editors_sheet.py`'s, below the toolkit that
  draws the icons (`tests/test_layers.py`).
- **`runtime/carts/moy_carts.py` is the `.moy` store** (and the per-project undo
  journal; the #108 user-files layer beside it is native/moy_store's
  `moy_ufiles`, which `moy_carts` names reach and the files role's C rows
  serve). The file lists its verbs; the decisions behind it:
  - **A CART is reached by handle, through `runtime/carts/moy_catalogue.py`** -- the
    shelf's scan, a whole-cart load, create, duplicate and delete -- and every
    cart dict it returns carries its index handle as `"h"`. A path names a FILE
    (the save_* verbs, the journal, the sync wire). Calling moy_carts' own
    catalogue/load/create/duplicate/delete from outside the store is the line
    the native kernel's sprint 1b crosses on, and a test fails it.
  - **No SAVE button, no dirty star, ever** (#111). Commits fire on a typing-idle
    debounce and on EVERY exit path, and take every tab that holds a change
    (`EditorApp.unsaved`), not the one in front alone. Whatever writes an open
    project's files from outside ends in `CartManager.apply`, which asks
    `EditorApp.files_moved`: no save may go over them unasked.
  - **Undo is scoped to the active tab's file(s), never another tab's.** The one
    bar UNDO/REDO pair walks fine-grained in-RAM ops first, then whole commits.
  - **Blocks↔code graduation is one-way and reversible only by undo**: a diverging
    code commit stores `"moybyte": {"graduated": true}`, the Blocks tab goes read-only, and
    undoing past that commit un-graduates.
  - **Wallpaper previews keep a sidecar; covers DO NOT** (#155) — and the
    contrast is the point. A computed preview FRAME is far dearer to rebuild than
    to read, so it caches to disk; a cover (`cover.png`, SPEC.md 3.6) is a few KB
    of file and a native decode, so `runtime/shell/cover_cache.py` keeps the FILE and
    ONE decoded 128x128 base in RAM (and its 64x64 half) and draws it scaled --
    the shelf at a whole-number scale, the carousel's cards at any ratio through
    `blit565_resize`, one call a card -- with no per-size variants
    (docs/history/theming_2026-09.md P8). **Do not re-add cover
    sidecars.** Get Carts draws a cart the console holds through that same
    cache (`image.cart`, `uitree_pics.py`), never a fetch or a decode of its own.
  - **A FILE's DELETE moves it to `files/.Trash/`, restorable, and never confirms**; emptying
    the Trash asks first (a `ui.dialog`), and so does a Delete of what can't go into it. On a page it is
    the board's Trash (`web.md`), and what cannot go into it is asked about. A CART has no
    Trash: its delete removes the folder, so every route asks first in the
    same `ui.dialog`. WALL/GAME/wallpaper
    are **copy-on-use** — a kid's drawing is never mutated by being used
    (#108's comments hold that design discussion).
- **Cart runtimes (#67): a manifest `"runtime"` other than python routes
  `Player.start` through `ws.runtimes`, a map of the runtimes this build carries**
  -- `"lua"`, `"wasm"` (a compiled cart, `native/moy_wasm/README.md`,
  on the same moycore console over the `native/moy_wasm` engine), and
  `"elf"`, the tier of any cart whose manifest names `native` chips, played
  as a game in its own process (`runtime/run/elf_run.py`, `ElfGame`; a
  native command or service is the Terminal's and the scheduler's). A runtime a
  build lacks is an ABSENT KEY, and its carts open the runtime-missing panel.
  A compiled or native cart the console has no room for opens that same panel as a
  NOTICE, never an error: the Player compares the cart's load footprint with
  the free the runtime says that load can count on (the kernel's own answer)
  before anything loads, and a load that runs
  out anyway maps to the same notice (`native/moy_wasm/README.md`). A cart
  with no module for this console, one built for another chip or format, or
  one whose module is unsigned while its cart is not granted `full_access` is
  never refused either (2026-09-30, "A cart survives its firmware"): it plays
  on the interpreter instead, with a short notice naming the cause ("needs an
  update" or "isn't signed"), never a panel. Only tamper evidence -- a
  signature present but not verifying -- still stays an error, and so does a
  trap once the module has run (a crash in `_init` is the cart's own error and
  is never retried on the interpreter): one C policy, `moy_play_retry`
  (`native/moy_play/moy_play_cart.c`), which every compiled run's open reads.
  `docs/moycore_direction.md` is the direction doc and `native/moycore/` the
  implementation; the decisions and traps:
  - **There is exactly ONE Lua runtime and no chooser.** The old trampoline engine
    (`LuaCartRun`, `bind_draw`, the `spr_gate` batch protocol, `moy_lua_glue`) is
    DELETED and `import moy_lua` is meant to fail. Read the deletion commit before
    proposing to bring any of it back: it was kept as a fallback long after it
    should have been, and while it was there it silently ran every layer cart.
  - **What moycore registers on top of libmoy is a DENY list, not an allow list**
    (`runtime/run/lua_ext.py`, ONE definition every runtime imports). An allow list
    silently drops any moybyte verb nobody remembered to add — and it did.
    Object-valued verbs (`make_layer`/`draw_layer`/`image`, and the #85/#109
    placement family since #214) can never be registry entries: a trampoline
    marshals scalars and a Layer comes back nil, so they ride a Lua prelude over
    int handles or the run's own C (the scenes, `moycore_scene.h`). **If you add a runtime, import that module; if
    you add an object-valued verb, it goes there, not in a verb list.** It was two
    copies once, which is why layer carts crashed on the host and merely fell back
    on device.
  - **`LUA_32BITS` is DECIDED AND ON, on every tier including the host.** Both
    boards' FPUs are single-precision, so doubles would be soft-float; since the
    host binding builds it too, float semantics and integer wrap are identical
    everywhere. (This line claimed the decision was still open for weeks after it
    was made, and a perf hunt spent its last lead re-proposing it.)
  - **The Lua allocator is internal-SRAM-first with a headroom floor and a PSRAM
    fallback** — the all-PSRAM version measured ~2× slower on the S3's OCT bus.
    That is a game's run, held to a bound (`moycore_lua.c`'s THE BOUND); an
    app's, a tool's, a script's or a wallpaper's VM is PSRAM.
    `-O2` is the AFFIRMED setting on both boards: `-O3` on the VM measured a
    regression on the P4 and null on the S3, so the in-source pragmas PIN it
    rather than merely inheriting it.
  - **Three things were missing when moycore shipped**, each of which would have
    read as "moycore made the cart slower" with nothing pointing at a cause: the
    p8 shim's masked map walk (**the shim nil-guards those names, so losing them
    is SILENT**), the SRAM-floor knob, and a **seeded `rnd`** — libmoy's xorshift
    treats a zero seed as a fixed constant, so every run of every cart drew the
    same sequence.
  - **`tests/test_semantic_traces.py` is the semantic PIN** — twin Python/Lua
    carts, scripted input, hash/log/audio-order/pmem compared through the real
    glue. Run it before crossing anything further, and extend its trace vocabulary
    FIRST. The first time it drove moycore it caught a real divergence: libmoy's
    `camera` returned nothing where every other implementation returns the PREVIOUS
    offset, so `local px, py = camera(x, y)` read nil.
  - **A brand-new project has no sheet and no map, and `moy_console` holds both by
    POINTER** — `spr(0,0,0)` in an empty cart used to segfault libmoy's binding: a
    board reset with no message.
- **A play frame allocates NOTHING** -- the frame path here and in `device/`,
  pinned by `tests/test_frame_alloc.py`, which also holds a desk window's
  drag frame to the answers the drag moved; a board pays for garbage in
  whole-heap collections that stop the frame. Reuse what a per-frame call
  returns, bind probes once, and read the `perf` skill's list of the idioms
  that allocate on a board before adding one.
- **A pmem save never stalls play (owner, 2026-11-18):** `pmem(i, v)` is RAM
  + a dirty mark. The frame's tail (`Player._pmem_tick` → `Pmem.tick`) hands
  the cells to the store's saver (`native/moy_store/moy_save.h`) at most once
  per `Pmem.SAVE_MS` (10 s) while they moved; a Lua or compiled run holds no
  Pmem: it reads its cells from its folder at its begin and hands its own
  image from the frame it ends with (`moycore_run_pmem_tick`,
  `MOYCORE_PMEM_SAVE_MS`), the kernel's front included
  (`native/moycore/moycore_files.h`, THE RUN'S WORLD). On a card the saver's
  task writes it and the frame never waits; on internal flash, whose writes
  stop both cores whatever task makes them, it is written at that frame
  boundary, as one record appended to the pmem log
  (`native/moy_store/moy_plog.h`, the board's `pmem` partition, erased
  ahead) instead of a littlefs write; the console's idle desk frame
  (`moy_carts.tidy_pmem`) writes the log back into each `pmem.bin` and
  erases it, one step a frame. The record at rest is `pmem.bin`
  (`native/moy_store/moy_pmem.h`): two slots written in turn, in place, so a
  save is a few sectors and a cut one reads back as the old cells or the new.
  `Pmem.flush()` saves synchronously and waits out a save in flight, and a
  run in C's `flush_pmem` (`moycore_run_pmem_flush`) its own: exit
  (`release_world`), pause, the crash capture, the workspace swap. The old per-write SD save was Letter
  Blitz's per-pop "word-event logic spike" (#66). The perf_capture-gated
  `PMEM save=<ms>` diag line times each hand-over on the frame.
- `runtime/toolkit/font.py` — petme128 8×8 font, byte-identical to libmoy's compiled-in copy (#62): every canvas passes its blob to the native `moy_gfx.text` kernel (staged as `moy_font` at build), and UI text above scale 1 goes through the one UI text path, `native/moy_gfx/moy_text.h` (sprint 6).
- **UI scrolling is kinetic + scroll-as-blit (#113, 2026-07-22 — the living plan/status issue):** the motion (drag, fling, glide) is native/moy_ui's `moy_ui_scroll_t`, driven by `ScrollRegion` in `runtime/toolkit/ui_scroll.py` (all dt INJECTED from the loop — never a clock — so tests are exact-trajectory deterministic), plus a painted-frame ring; an eligible drag/fling frame SHIFTS the retained pixels via the `scroll_rect` system verb (ONE implementation on every tier since the canvas flip — `DeviceCanvas.scroll_rect` over `moy_gfx.scroll_rect`, which the host reaches through `runtime/host/gfx_binding.py`; the old host `canvas.py` lane is deleted) and repaints only the exposed band. The home's bands -- grid, icons and the desk shelf -- are an engine table of parts (`Launcher.band_pass`: `ui.table` with `o.part`, `o.axis "x"` for a row side by side, the scroll handed in as `o.offset` and the cards' reach as `o.spill`, each card drawn where `ui.table_part` answers, the focused one last, a grid or icons card that wears no focus copied out of its kept face (a slot of the faces' layer `home_grid.Launcher._faces_for` keeps, which card each slot holds kept by `ui.slots`), drawn once on an idle frame and stamped by `moy_gfx.face`; the layer is a ledger cache of the home's retained frame, and goes back when the ledger drops it and when the arrangement is left); the handheld's carousel moves itself in the engine (`moy_ui_api_carousel`; `runtime/README.md`'s `home_carousel.py` row); the home's band frame (`home_band._band_frame`) puts the backdrop back under the band and draws that pass whole, and a step on the fullscreen home redraws the hint strip where the buffer holds another selection's (`tests/test_home_band.py`; on the desk each buffer gets only the parts it lacks, `docs/surface_model_v1.md` §14.4). Settings' page scrolls in the public UI API's engine (`native/moy_ui/moy_ui_api.c`): a mostly vertical drag past 4 px moves it by pixels from any row, a slider's included, and is no tap, a release flings it, and the keys glide focus into view. A verbs page whose app gives its pages and pictures a `gen` draws its scroll as SHIFT FRAMES (the last frame's pixels moved, the floor drawn; `docs/surface_model_v1.md` §14.7) on the full-screen tier and in a desk window, where the app draws every frame straight into the glass and the WM's shown ring vouches (§14.3): an app that changes what such a page shows without moving its gen leaves stale rows on glass, which `tests/test_shift_apps.py` and `tests/test_wm_records.py` catch only for the sessions they play. A held key's steps that moved nothing last frame (a list's end) paint no frame (`ui_draw.steps_dead`). Files' lists are the UI tree's rows in a `ui.scroll` region. The learned rule: **everything inside a scrolled band must be a pure function of the offset** (the picker's dots now ride the scroll in-band). The ring (`ui_scroll.PaintRing`) keeps each paint's offset, focused cell, statics, `ws.covers.gen` and stamp, and vouches for the paint `RETAINED_FRAMES` back (host/layers 1, the S3 roots 2, the Waveshare's 3).
- `runtime/host/host_app.py` — host glue: host `make_api`, `build_workstation()` (maps `ws.runtimes` -- "lua" and "wasm" -- for each native binding that builds, #67), `ConsoleDriver` (mouse=touch, arrows=trackball). Not on device.

(The pre-unification host UI — `shell.py`/`workstation.py`/`engine.py`/`api.py`/
`cartridge.py` — was removed once the shared console replaced it; issue #17.)


### The shell carve LANDED (2026-08-27) — six collaborators behind the Workstation façade

Record: `docs/history/console_architecture_2026-08.md` (rev 3, #209). Six
collaborators — `ws.web`/`prefs`/`covers`/`carts`/`look`/`history` — came out
from behind the façade in five gated landings; the 2026-11 sprint (phase 9)
carved the ten mixins into services and retired every forward
(`runtime/README.md`'s console rows). `tests/test_console_facade.py` holds the
rules, among them: a private read from outside its owner is made public on
that owner, never read through; every
`getattr(ws, "…")` name in runtime/device/tools resolves. Facts not to undo:

- **`ws.system` is an ALIAS of the SystemStore rows (the spine's `Settings`) and
  is never rebound** — `SystemStore.load()` replaces its rows in place. Reads are
  `ws.system.get(key, default)`, a value decoded afresh; the ONE write is
  `ws.system.set(key, value)`, which marks the store dirty and persists it, so
  there is no `persist()` to forget and no dict beside the rows to write to. A
  write that fails stays dirty and rides on the next. The file follows the rows
  by a write-behind (`runtime/shell/system_store.py`, THE WRITE-BEHIND): the
  next quiet frame or a second, and every way out (Sleep, reboot, update, a
  cart's launch) writes it first; a write that must land before the next line
  calls `ws.prefs.write_now()`.
- **The achievement overlays are EVENT-PUSH**: an unlock writes the flat kernel
  deadlines from the arm site; `_animating` and both WMs read plain ints and never
  call into `ach`/`ach_ui`.
- **A look change is `ws.look.look_gen`, never an identity** — every cache whose
  pixels read the look folds that one int (`docs/theme_and_shell_2026-11.md` §5), set by
  `Appearance.publish()`; a new cache that reads a role and keys on a dict's or
  a sheet's `id()` goes stale on an in-place edit. `ws.theme_colors` is the flat
  kernel attribute `set_theme` assigns; the token dicts are shared, read-only.
- **The frame loop reaches collaborators directly, never through a forward**;
  per-card grid paths use injected BOUND methods.
- **`_icon_cache` is CoverCache's and invalidates on a rescan**, BEFORE
  `slim_carts` re-bakes — slimming is the last moment a cart's icon art (the
  `icon_rows` a catalogue entry carries) exists in RAM.
- **Serial vocabulary moved with the code**: `p4_conformance` speaks `ws.carts.all`,
  `p4_hitch` wraps `ws.history.idle_tick`, `p4_chrome_freeze`/`p4_scroll_ab` speak
  `ws.look`.


### The 2026-08-22 hardening pass — the rules it left

Record: #206/#207/#208's comments. The recurring shape, and the first thing to
check when adding anything here: **a mechanism was promoted into one
body and nothing executable guarded it.**

- **A board with no lever reports `None`, never `0`.** A frozen 0 is also what a
  BROKEN lever looks like, and that ambiguity is what hid `PUMP fold=` printing 0
  on every board for weeks. Apply it to every new meter.
- **A counter that reaches no consumer is not instrumentation.** The Guition's
  route is `state`, not PUMP — it stages no `device_diag` (its board.toml says
  why; the P4's absence is an unwritten omission, not a decision).
- **`sdkconfig.board` is the only copy of a board's sdkconfig facts.** The guard
  derives its list and splits "is the tree stale" (a fingerprint) from "did Kconfig
  honour it" (a grep that only means anything once the fingerprint matches).
  **The two S3 fragments are 35-of-36 identical and must NOT be merged** — each
  value carries its own per-board argument.
- **A wired service must be STARTED and POLLED, not merely built**, and `poll` must
  be per-frame: on the boot path it runs once and reads statically identical.
- **Derived values get one author.** Both tiers' InputState are one table
  (`runtime/host/moy_input.py`'s `InputTable`) over two vocabularies — the boards'
  eighteen names, which the browser's table takes too, and the simulator's first
  eight of the same order — and a mask's bit
  order is the caller's (`button_masks(order, player)`), never the vocabulary's.
- **Storage READS take the SD gate too, not just writes.** The webhost serves
  from its own task (`moy_webhost.c`, THE SERVER'S TASK) while the frame's
  feeder ships bands, and an sdspi transaction there is the documented
  panic: every store op takes the store's lock and its bus gate
  (`native/moy_store/moy_vol.h`, THE STORE'S LOCK), and the T-Deck's kick
  takes the lock.
- **The browser gets carts, not their history** — the undo journal crosses the wire
  in neither direction; the receiving side writes its own (`pmem` does cross).


### The 2026-08-28 quality sweep — the rules it left

Record and gates: #206, #207, #208.

- **ONE `PERF` line, one producer, every board.** The kernel writes it
  (`native/moy_kernel/moy_perf.c`, from its loop's account stage, the
  console pushing its half with `ws.perf.perf_push` when a sample is due, and once
  when a kernel run takes the frame, whose PERF names the cart and leaves the
  console's meters `-`) and
  `runtime/system/perf_line.py` holds the field table and the parser; it is written
  only under PERF DIAG, like every periodic line (kid mode writes none). **A field a board cannot
  measure prints `-`, never `0`.** Cart titles are slugged and compounds join with
  `/`, because both readers split on whitespace and an inner `=` reads as a field.
  `tools/p4_perf.py` requires `--board`: it used to default to the P4's dtr/rts
  LOW, which on an S3 is a chip reset that strands the handle.
- **`moy_flush`'s tail wait runs even after a queue error** — the T-Deck's SD fence
  and the Guition's `s_retrieved` reconciliation both depend on it, and skipping it
  leaves band DMA live on a bus an sdspi session is about to take.
  `tests/moy_flush_harness/` compiles the REAL C on a host with no board.
- **Adding a settings toggle is one entry in `SETTINGS_TOGGLES`**, not six sites.
  The capability gates stay expressed, and the flat mirrors stay flat attributes —
  both WMs read `ws.show_fps` on every painted game frame on every board.
- **The `colors=` hatch has no callers** (`tests/test_style.py` pins it empty):
  `ui.row`/`ui.cell` take `kind=`, like `ui.button`, and a new hand-built triple
  fails that test. `row_menu` and `row_list` are deliberately two style entries:
  `ink_dim` and `chrome_ink_dim` are separate roles a theme may resolve apart.
- **The on-glass suites share one fixture** (`tests/on_glass.py`), and
  reset-vs-attach is read from `board.toml`, never chosen in a suite.
- **A doc names a file only if it exists** — `tools/check_docs.py` resolves
  backticked paths AND bare `.py` names, and pins cross-document duplication so it
  can only shrink. Run it after any docs edit.

