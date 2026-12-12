---
paths:
  - "runtime/**/*canvas*.py"
  - "runtime/toolkit/ui_draw.py"
  - "runtime/shell/chrome.py"
  - "runtime/**/*_layer.py"
  - "runtime/**/*_ui.py"
  - "runtime/wm/**"
  - "device/device_canvas.py"
  - "native/moy_gfx/**"
  - "docs/surface_model_v1.md"
---

<!-- The raster, the widget toolkit, and the goldens that gate them. -->

### The indexed-canvas portability contract (why the canvas is "indexed")

The `.moy` canvas works in **palette indices** (the `MOY64` palette) with a plain-function drawing API (`cls/pset/line/rect/rectfill/circ/circfill/spr/print`) — no dependency on `framebuf`, LVGL, or even Python. This is deliberate: the *same* `.moy` runs on the host, on every board and in the browser. **There is now ONE canvas class on every tier** — `device_canvas.DeviceCanvas`, RGB565 with the palette resolved at draw time; the host builds it on CPython through `runtime/host/host_canvas.py` (the host's own indexed raster, runtime/canvas.py, was deleted 2026-08-15 — git history has it). So a drawing feature is added ONCE, in that class + the `moy_gfx`/libmoy kernel under it. The SYSTEM-surface contract (#39: font_scale text, font-scale layers, `blit_cover`) is one body too since 2026-08-18 — `device_canvas.SystemCanvas`, which the host/web/P4 classes subclass for only their per-tier pieces; two of the three hand-copies it replaced had silently drifted (the P4's print stride, its lost cart-palette layer rider).

**The native rect/rectb gates fill SOLID.** Every canvas with a native `moy_gfx` (the boards, the wasm head) swaps them in over the Python verbs, and the host's ctypes kernel has none, so a host test cannot see a draw state the gates do not know. The fill pattern is one: the row's `ST_FILLP` flag (the draw-state array's last entry, `device_canvas._ST_FILLP`, in step with `moy_canvas.h` and `modmoy_gfx.c`) makes the gates decline while one is set, and `tests/test_web_fillp.py` draws a patterned rect and rectb in the wasm VM. `ST_DMA_MIN` is the other decline: on a canvas with a DMA fill (the P4s' `ppa_fill`) a rect of that many pixels or more goes back to `rect` → `_fill`, which hands it to the engine (`tests/test_dma_fill.py`). State a gate reads is a new `ST_*` entry, never a Python-only attribute.


### Graphics is conformance-checked, and the indexed canvas was MEASURED AND DECLINED

Graphics has not followed audio into vendoring, and the reason is measured
rather than assumed: **the indexed canvas was A/B'd on P4 glass (2026-08-05) and
565-at-draw won**, losing no colour — every scene hashed identical on silicon.
That question is CLOSED on performance. Why, by how much, and the two readings
not to misquote: **`docs/perf_native_gap_v1.md` §8** (#77). Do not re-derive it
here.

**Nine verbs are libmoy's now (2026-08-07), and the hand-porting argument lost.**
`tri`/`sspr`/`tline`/`circ`/`circb`/`line` went first, then `print`/`blit_map`/
`blit_batch` later the same day; in `moy_gfx` all nine are CALLS into vendored
libmoy (`native/moy_gfx/libmoy/`, built `MOY_PIXEL_RGB565` at `-O3` via
`libmoy_kernels.c`), not transcriptions of it. The reason is one measurement: on 2026-08-06 the board failed
`provisional_tline` against the golden (2773 px, 3.61%) while the host passed it,
because the only lane that exercises the REAL C kernel is on-glass conformance
and it had never been run on that verb — `test_device_canvas_parity.py` compares
the host to a *Python transcription* of the kernel, which cannot catch the
transcription being right and the C being wrong. Routing the verb through the
spec's own raster took it to **0 differing pixels**, all ten scenes pass on the
P4, and the cart-level cost is nil (per-verb A/B within the bench's ±5% noise;
per-cart fps unchanged across the roster). **`print`, `blit_map` and the sprite
path were declined first and then CROSSED** — the numbers that kept them out were
stale (they predated `moy_print`'s off-clip early-out and `moy_spr`'s scale-1 fast
path), and re-measuring on 2026-08-07 reversed two of the three; adopting `spr`
also deleted the RGB565 tile atlas, which handed back 64 KB of S3 internal SRAM
and removed a ~100ms first-use bake nobody had attributed. What `moy_gfx` still
owns is its COMPOSITOR — viewport-aware `fill`/`fill_rect`, `blit565_scale`, `blit565_resize`,
the layer restore (`layer_*`), `scroll_rect` and `shift_rect` (a canvas's `shift_last`), `copy_block` (its `copy_last_into`), `blit_window`, `blit_indices`, `blit_indices_scale`, `fill_spans`,
`draw_ctx`, the one-byte-a-pixel marks Paint's drawings take (`ifill`/`iline`/`icopy`/`iflood`,
called from `runtime/apps/artwork.py`) and the sheet's decoder (`sheet_hex`, a `.moygfx` text into
a sheet, `runtime/carts/editors_sheet.py`) — which the spec's raster has no counterpart for.
**`native/moy_gfx/libmoy/UPSTREAM.md` is the authority on which verbs cross and
why** (it carries the before/after table, the dates, and the warning about which
of the bench's verbs are too cheap to quote); fixes belong upstream (`moy_circ`
already went that way — moy-spec `ef01426`). Tooling: `tools/p4_perf.py` (per-cart fps),
`tools/p4_cart_bench.py` (the Bench cart's per-verb µs — since 2026-08-17 the
Lua twin reports over serial too: both carts write a fixed PMEM layout the tool
reads live via `moycore.pmem_image`, so `--json`/`--diff` speak one format for
both twins; `tests/test_bench_pmem_report.py` locks the three layout copies
together), `tools/p4_bench.py` (the console's own UI-panel bench),
`tools/p4_conformance.py --board p4 --serve` (holds the board across the suite,
so the capture helper installs once and the desk stays where it is).

**`tests/test_spec_conformance.py` is that gate** (suite vendored under
`tests/spec_conformance/`, see its UPSTREAM.md). It replays the spec's recorded
verb traces through the host's canvas (`runtime/host/host_canvas.py` → `DeviceCanvas`) and hashes each frame against the
golden — every scene in the suite, the 3D verbs included, in ~0.1s, on every
`make test`. It exists because the suite previously only checked this repo from
*outside* it (moy-spec's `conformance/parity.py --ref`, and `tools/p4_conformance.py`
on a board), so `make test` could go green on a raster that no longer drew what
the spec said. The device inherits it through `test_device_canvas_parity.py`
(host↔device), and `tools/p4_conformance.py` is still the only check that
reaches the real C kernel on real glass — run it when the raster changes.

**The compiled-vs-compiled check is a `make` target now (2026-08-15).**
`tests/test_gfx_binding.py::test_matches_the_native_moy_gfx` drives **an op
script across every compositor verb** through the host's ctypes binding AND through the real native
`moy_gfx` under a desktop MicroPython — the only lane in `make test` where two
independently COMPILED rasters meet. It used to point at a hand-built binary
nothing produced, so it passed on one machine and silently SKIPPED in CI.
**`make unix-micropython`** builds it (~15s cold, <1s warm, **no cache** — a
cache miss that skips the check is the bug), every preflight builds it, and a
missing binary WARNS locally and FAILS under `CI`/`MOYBYTE_REQUIRE_UNIX_MP`.
The same binary carries `moycore` and `moy_audio`. On the strength of it,
`tests/test_device_canvas_parity.py` shed its ~400-line Python transcription of
libmoy's nine verbs — `_FakeGfx` forwards them to the binding and transcribes
only `moy_gfx`'s OWN compositor. Its `gfx=False` arm went with the no-kernel
Python lanes it ran (sprint 3's glass pass, 2026-10-07): every tier carries the
kernel, so `device_canvas` has no draw lane without it. Two
things not to undo in that op script: its framebuffer is a `memoryview` into a
larger **patterned** arena (without it a capacity guard that fails to clamp
writes past the end on BOTH sides and reads as agreement), and its clamp ops aim
ONE pixel past each edge, because a mutant that clamps at `max_rows + 1`
survives any large overhang. Every suite that drives the real native modules
resolves the binary through ONE shared lookup, `tests/unix_mp.py`
(`require_unix_mp`, probing the binary for the modules the suite needs;
`MOYBYTE_MICROPYTHON` overrides) — `test_gate_pal_sync`, `test_semantic_traces`,
`test_moycore_loop`, `test_audio_parity`'s native case and `test_gfx_binding`
all ride it, none carries its own path, and absence WARNS locally / FAILS under
`CI`/`MOYBYTE_REQUIRE_UNIX_MP` instead of silently skipping. (This line used to
say five suites "still point at their own hand-built binaries" for days after
the unification landed — the 2026-08-17 sweep verified all five run, 19 passed
0 skipped.) Do NOT symlink into
`firmware/lilygo_t_deck_plus_mainline/.build/micropython/`, which `build.sh` git-clones into.


### The UI refactor landed (2026-08-19) — one widget vocabulary, apps as data, user apps

Record: `docs/history/ui_refactor_2026-08.md` (it folds `ui_widgets_2026-08.md`
and `shell_decoupling_2026-08.md`, and CUT about half the combined program on
evidence — read its Section 1 before proposing any cut part again). The rules it
left:

- **Every golden row draws through the toolkit, the T-Deck's 320×240 included.**
  The frozen 320×240 branches (`_base`) retired with theming phase 3 step 4
  (`docs/history/theming_2026-09.md` §9): each `*Layout` derives the T-Deck's geometry
  from the formulas every tier runs, so a widget or a layout formula change
  moves the T-Deck rows too, and `tests/test_layout_base.py` fails a `_base`
  coming back. The net is `tests/test_shell_goldens.py` + `test_settings_layer_pixels.py`. `tools/golden_png.py CONFIG` renders a config's goldens to PNGs to look at. A pixel test that fails writes its moved frames under `.build/goldens/` (`tests/pixel_goldens.py`), and `tools/golden_diff.py REF` sets each beside its picture at REF with a marked diff and an index page: a re-bake's commit names its surfaces and its review reads that page.
- **Adding a system app is TWO files** (`docs/app_api_v1.md` has the checklist):
  an `"app"` block in the identity cart's manifest, and `runtime/shell/app_decls.py`, its
  generated frozen copy. The five hand-lists it replaced failed silently and on
  device only. Ratchet: `tests/test_app_registry.py`.
- **The bar contract is a HOST guarantee**, scoped to `"tool"` — there are SEVEN
  strip kinds and collapsing them breaks the others.
- **Apps declare what they need** (`runtime/shell/app_context.py`, a pure leaf) and there
  is **zero `ws.` in the app tier**. `ctx.files` and `ctx.carts` are split
  deliberately: carts authors executable content, so granting it to a cart is
  self-escalation. **No `property` forwards** (a plain hop is +0.5µs, a property
  +5.1µs) — live state reads through a method. `prefs_ns` exists because
  `paint_doc` is the real key in kids' `system/settings` since #108.
- **Style is data** — `native/moy_ui/style.json`, resolved by `native/moy_ui`'s
  C, with `runtime/toolkit/ui_draw.py` its face (sprint 6, `docs/history/kernel_toolkit_2026-10.md`);
  the UI tree (`docs/app_api_v1.md`) is the one app UI over it, and an app
  passes no colour.
  A data edit is the JSON plus `tools/gen_os_table.py`'s committed output
  (`tests/test_ui_tables.py` fails a stale one). There is no skin: what a look
  changes beyond colours is its theme's shape (surfaces, frame, metrics, text
  effects), installed with the theme, and `tests/test_style.py` holds the style
  tables and the `colors=` hatch.
- **A user can add an app.** `runtime/shell/system_api.py` maps manifest permissions to
  roles as an ALLOWLIST (`native/os_calls.json`'s role rows are the table); never
  grantable: `artwork`, `carts`, `damage`, `install`, `notify`, `surface`,
  `wallpaper`. `clipboard` comes with the clipboard permission, and `ui` goes to
  every app. **An ungranted verb is ABSENT, not
  stubbed** (`system_carts/moybyte.notes.moy` is the proof). Storybook/Files/Paint
  STAY shell code; Calc is portable today.
- **The windowed DESK world must NOT bind the system canvas** — a cart there lives
  in a window whose blit source IS `ws.run.canvas`, so binding makes the desktop blit
  itself. Found only by rendering it.
- **`crash_guard` disables a type:"app" cart after three crashed opens**, and
  committing fixed CODE forgives the strikes (`Project.commit_code` →
  `forgive_app` is the only thing that clears the count).

