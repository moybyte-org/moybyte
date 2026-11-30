# #208 — Shared bodies with no executable coverage — the shape that hid fold=0 for weeks

- **State:** CLOSED
- **Labels:** maturity:spec, area:tooling, build:host
- **Author:** nikola-j
- **Created:** 2026-08-21
- **Updated:** 2026-08-28
- **Closed:** 2026-08-28
- **URL:** https://github.com/moybyte-org/moybyte/issues/208

## Description

## Why this is one issue and not a chore

On 2026-08-22 the PUMP diag line's `fold=` was found to have printed **0 on every board since the #190 fold shipped**. It read `getattr(comp, "fold_count", 0)` against a name **no compositor has ever defined**. CLAUDE.md called that line "the on-glass proof" of the lever the whole time, and `tests/test_micropython_spike.py` pinned the format *string*, which is exactly why a grep-based test stayed green over it.

The shape generalises: **a mechanism gets promoted into one body so several consumers can share it, and nothing executable guards the body.** A `sys.settrace` sweep of the full suite found several more where only the `def` line ever runs.

Four were closed the same day (`FileGridView._page_rects`, `OpHistoryMixin._redo`, `_SceneLayer.handle_input`, `device_boot.IdleBlank` — 25 tests, each mutation-checked, 8 perturbations 8 red), and `BandedCompositor` got its first 39 (`tests/test_banded_panel.py`). These are what is left.

## Ranked

### 1. `native/moy_flush/moy_flush.c` — 355 lines, two boards, zero executable coverage
The feeder task, the handoff protocol, the reset-order invariant and all three bounded waits. Its own header says **"every clause was a race once."** `tests/test_banded_panel.py` looks like coverage but drives the *Python* `BandedCompositor` against a `FakeLcd` — the C never runs.

Note the precedent: an agent that could not compile in-tree extracted `moy_ppa`'s fence logic into a standalone harness and compiled it `-Wall -Wextra -Werror`, exercising a missed ISR, late-ISR overshoot and 32-bit counter wrap. The same shape would work here and needs no board.

### 2. `tools/board_flash.py` (98 lines) — never imported by anything
Including the **otadata-erase-first ordering the tool exists for**: a board that has taken an OTA otherwise writes ota_0 and boots the stale ota_1, which looks exactly like a flash that did nothing. `tests/test_board_toml.py` validates the `[flash]` *data* and greps the Makefile; nothing runs the tool.

### 3. `tools/push_cart.py` (245 lines) — never imported
`push_file`'s **256-byte UART chunking was measured on glass** (768 corrupts silently on the P4's stdin ring, which has no flow control) and is untested.

### 4. `runtime/app_context.py` role verbs that never execute
`Files.count`, `Files.empty_trash`, `Files.decode_text`, `_RawFiles.empty_trash`, `Carts.save_deck`, `Carts.images`, `Theme.set_variant`. This is **the one granted surface the app tier and user carts reach storage through**, so an untested verb here is a permission-model gap as much as a correctness one.

### 5. `device_boot.apply_touch` and `poll_webhost` — grep-only
Asserted as source *strings* in `test_micropython_spike.py`. Both are shared across all three boards.

### 6. `tools/esp32_build_lib.sh` (340 lines, all three boards) — no shell test harness
`moybyte_sdkconfig_guard` is asserted only as a substring. It now derives every board's required-settings list, so its blast radius grew on 2026-08-22.

### Single consumer, large, never executed
`device/device_audio.py` (515), `device/device_input.py` (350 — `tests/test_touch_sample_gaps.py` says outright that `Touch.poll` is "pinned by the firmware **grep** test"), `device/moybyte_sd.py` (289 — holds the documented sdspi/panel-bus hazard; `tests/test_moybyte_diag.py` deliberately stubs `with_sd_live` rather than call it), `device/device_diag.py` (682 — only `_diag_pump` runs).

## What "done" means

Not line coverage. Each test should be **mutation-checked**: perturb the body, watch it go red, restore, record the evidence. `tests/test_banded_panel.py` (19 mutations, 18 red, with the one survivor documented as an equivalent mutant) and `tests/test_idle_blank.py` are the models. A test that passes against both the real body and a broken one is worse than none — it reads as protection, which is precisely how `fold=` survived.

Clean bill, for contrast: `runtime/chrome.py` and `runtime/ui.py` have **zero** never-called defs.

## Comments (2)

### nikola-j — 2026-08-28

## Ranks 1-4 closed 2026-08-28 (dev, unpushed). Ranks 5-6 and the single-consumer list remain.

### Rank 1 — `native/moy_flush/moy_flush.c`, and it found a real bug

`tests/moy_flush_harness/` compiles the **real** `moy_flush.c` unmodified against 11 stub ESP-IDF / FreeRTOS / MicroPython headers, `cc -std=c11 -Wall -Wextra -Werror`, no board. Nothing is transcribed and a ratchet refuses a copy of the engine — the `provisional_tline` lesson, that only the real C catches the real C being wrong.

Under the stubs is a **cooperative ucontext discrete-event scheduler with a virtual clock, deliberately not threads**: the subject matter is races, and a pthread harness would reproduce them non-deterministically — a flaky test that reads as protection, which is the exact failure mode this issue exists to stop. The board double fails loudly on the two hazards the pacing prevents: a slot rewritten while its DMA reads it, and any write into a freed slot.

**35 scenarios, 43 mutations, 41 red**, both survivors argued as equivalent at their sites.

**The bug.** The feed loop's comment promises *"the tail wait below still runs: already-queued bands are unaffected and still reading a slot"*, and the tail wait describes itself as *"the promise the T-Deck's SD fence relies on"* — but its condition carried `tx_err == ESP_OK`, so a latched queue error skipped it entirely. Two boards depend on that promise:

- **T-Deck**: `moy_lcd_sd_guard(on)` drains, then opens an sdspi session on the SPI host the panel shares. A band still on the wire is the documented hang — gray screen, dead USB, no panic.
- **Guition**: `moy_axs_frame_end` reaps `while (s_retrieved < moy_flush.done)`, so a band `done` never reached leaks its transaction slot and skews `s_retrieved` **permanently** — `frame_begin` deliberately leaves the counter alone on the premise that the previous `frame_end` reconciled it, which the missing wait falsifies. And the bus is released with a transaction outstanding.

Fix is one term, in the tail wait only; the feed loop's error bail stays. Worst case does not grow — both waits share the frame's one absolute deadline. On a healthy board (`errs 0`) every meter is byte-identical; on an error frame `timeouts` can now increment where it structurally could not, and `blocked` grows because drain really did wait.

**Honest limit:** with `errs 0` the fix is a no-op, so the green on-glass gate (T-Deck 10/10, Guition 12/12, P4 25/25) proves no regression, **not** that the fix works. The proof is the mutation plus the board double's own message: *"band 0 overwrote bounce slot 0 while band 2 was still reading it"*. Exercising the real path on glass would need a fault-injection lever that does not exist, and adding one was judged not worth it.

### Ranks 2-3 — `board_flash.py` and `push_cart.py`

Driven for real: esptool behind a recorder asserting the argv **sequence** (otadata erase is call #1, image write #2), and a fake console that **executes** the uploaded helper lines, so the landed bytes and the `[256, 256, 256, 168]` chunking are observable. 37 tests, 19 mutations, 18 red + 1 documented equivalent.

Found and fixed: `_verify_identity` wrapped the probe in `try/finally` with no `except`, so an attach-only S3 dropping its node mid-probe **aborted the flash** — contradicting its own docstring, *"a wedged board is this tool's ordinary customer"*.

### Rank 4 — the `app_context` role verbs

The list of seven here was correct but incomplete. A statement-level sweep found 10 dead verbs plus 2 unreached branches in `app_context.py`, and a whole second cluster this issue does not mention: `system_api.py`'s cart-facing `ScopedFiles` had never executed at all. An untested **granted** verb is a permission-model gap, not just a correctness one. Both files 95%/82% -> **100%**. 33 mutations, 32 red + 1 documented equivalent.

Two bugs found: `Files.stamp` was the one codec verb with no store guard, raising `AttributeError` inside Paint's copy-on-use path where every neighbour degrades quietly (it now passes the blob through, as `stamp_provenance` already does — `None` there would be handed to the save on the next line and lose the drawing); and `system_api._themes()` returned `(name, tokens)` pairs while its docstring promises names and `set_theme` takes a name and falls back to `DEFAULT_THEME` **silently**, so a granted cart's documented `set_theme(themes()[0])` always chose "night".

### Still open

Rank 5 (`device_boot.apply_touch` / `poll_webhost`, grep-only), rank 6 (`tools/esp32_build_lib.sh`, no shell harness), and the single-consumer list (`device_audio.py`, `device_input.py`, `moybyte_sd.py`, `device_diag.py`). Note rank 5 partly moved under it: `device_boot` gained real execution via `PerfSampler`'s tests (#206), but `apply_touch`/`poll_webhost` themselves are still asserted as source strings.

### nikola-j — 2026-08-28

## Closing: every item on this list is now executed and mutation-checked

Ranks 1–4 landed earlier today; ranks 5–6 and the single-consumer list are done now.

| target | tests | statement coverage |
|---|---|---|
| `device/moybyte_sd.py` | 42 | **100%** |
| `device/device_input.py` | 76 | **100%** |
| `device/device_audio.py` | 79 | 99% |
| `device/device_diag.py` | 73 | 99% |
| `tools/esp32_build_lib.sh` (rank 6) | 43 | 11 of 15 functions |
| `apply_touch` / `poll_webhost` (rank 5) | +15 | `device_boot` 97% |

**257 mutations, 252 red, 5 argued equivalent at their sites.** Suite 3537 → **3863 passed, 54 skipped, 2 xfailed**.

`moybyte_sd` went first because it holds the hazard that hard-hangs a board, and its tests are about **which lifecycle touches which pin**: `with_sd_live` parks only `RADIO_CS` and never `TFT_CS`/`SD_CS`, attaches through `moy_sd` without constructing `machine.SDCard`, mounts once across N sessions and issues no deinit ever — while `with_sd` in the same file must do all of it. The greps this replaces assert `Pin(TFT_CS, ...)` exists *somewhere in the file* and cannot tell those two apart. That is the `fold=` shape exactly, in the one module where the failure mode is a dead board.

`test_micropython_spike` keeps its **routing** greps (a board still calls the helper) and drops the four **body** assertions now executed — the split `test_banded_panel` models.

### Two bugs, encoded as `xfail(strict=True)` rather than described

- **`tools/esp32_build_lib.sh:204,214` — two documented fallbacks are UNREACHABLE.** All four `build.sh` set `-euo pipefail`, so a `grep` matching nothing exits 1, pipefail carries it out of the pipeline, and the command substitution aborts the build with **empty stderr and exit 1**. A `moy_ota.py` that lost `FIRMWARE_NAME` kills the build instead of falling back to `v<version>`.
- **`device/device_diag.py:400` — `_diag_loop`'s `other` reads NEGATIVE on any capped loop.** It subtracts the pacing sleep from a frame total that never contained it (`acc[1]` accumulates before `pace()`; `acc[9]` is inside `stages`). Independently confirmed on glass by a T-Deck capture taken hours earlier for an unrelated purpose: `sleep=12.1 other=-11.7`. Present since `9cf92cd`, whose commit message states the opposite intent.

Fixing either flips its xfail to XPASS, so both are mutation-covered.

### Closing with the residue named, because a repo-wide sweep is not what happened

A coverage + AST pass over the device tier finds **85 never-executed functions in modules this issue never listed**: `moy_ota.py` (28, including `begin`/`step`/`mark_valid`), `moycore_glue.py` (11), `device_canvas.py` (8), `moybyte_diag.py` (7), `device_wifi.py` (7), `ble_keyboard.py` (6), `moy_c6_update.py` (5), `moybyte/input.py` (5), `moy_espnow.py` (3).

Two of those deserve attention before the rest, and they are recorded here rather than in a new issue: **`moycore_glue.py`** is the largest untested SHARED body left — three boards and the wasm head — which is precisely the shape this issue is about; and **`moy_ota.py`**'s only executable net today is a hardware-gated suite, so a green CI tree says nothing about the update path.

### One protocol hazard worth carrying forward

Two agents hit it independently: **a restored file can be served from a stale `__pycache__`, and an md5 check does not catch it.** A `.pyc` is keyed on *(source mtime in whole seconds, source size)*, so a byte-length-identical mutation restored inside the same second leaves a cache entry that still validates, and the next run silently executes the previous mutant. Anyone repeating the mutation protocol should unlink the `.pyc` and set `PYTHONDONTWRITEBYTECODE=1`; every campaign here was re-run that way.
