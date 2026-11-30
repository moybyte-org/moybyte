# #209 — Refactor debt: the Workstation god class + three genuine duplications

- **State:** CLOSED
- **Labels:** maturity:spec
- **Author:** nikola-j
- **Created:** 2026-08-25
- **Updated:** 2026-08-28
- **Closed:** 2026-08-28
- **URL:** https://github.com/moybyte-org/moybyte/issues/209

## Description

A survey taken 2026-08-25 right after the sync stack landed, while the tree was fresh. Ranked backlog with verdicts, so nobody re-measures. Detail lives in the working note `docs/refactor_debt_2026-08.md` (uncommitted in the tree); this issue is the tracker and is self-contained. Measured over tracked source only, excluding the intentional staged copies (`firmware/*/modules/`) and vendored trees.

**None of this is urgent, and it wants its OWN branch off `dev`, never a feature branch.**

## God class (the one that matters)
`Workstation` in `runtime/console.py` — **5,472 lines, 275 methods**. The 2026-07 refactor "shrunk it to a compositor/router"; it still owns ~a dozen concerns: the frame/input/pointer loop, the draw toolkit, service attach points, spawn/exit, cart management + cover caches, `system.json`/achievements persistence, the #197 web-console switch, crash-to-code, notices, theming.

Proposed carve (façade stays, callers unchanged, shell goldens are the net — extract ONE at a time, goldens green after each): `CartManager` (new/dup/delete + `_apply_items` + cover caches), `ServiceRegistry` (the injected seams + `wire_workstation_core`), `WebConsoleController` (park/stop/unpark/web_pin — already nearly separable), `SystemPrefs` (system.json + achievements + skin). A multi-session project with owner sign-off on the carve, not a pass.

Everything else big is cohesive (`DeviceCanvas` 61 draw verbs, `WindowedWM`, `BlockEditorUI`) — leave them.

## Duplication (genuine, after filtering idioms)
1. **The 7 editor `*Layout` classes** (Cards/Paint/Map/Music/Scene/Code/Block) each re-declare `_BASE_W`/`_BASE_H` + an identical `__init__` head + `self._base = (...)`. CLAUDE.md's #39 note says they are *meant* to be "`_base`-verbatim byte-identical" — the textbook case for a `LayoutBase` making that structural. Highest value, golden-protected. **Do this first.**
2. **`tools/vendor_libmoy.py` ↔ `tools/vendor_p8_import.py`** share ~20 lines of manifest-write + change-report + `--check` + dirty-warning. The CLAUDE.md note forbids MERGING the scripts, not a shared `tools/vendor_common.py` helper. Clean, self-contained.
3. **`runtime/launcher_layer.py`** repeats the retained-frame invalidation check (`_statics_key`/`_full_streak`/`_retained_n`) **3× in one file** — and `ui_damage_model_v1.md` names repeated invalidation logic as the class that "produced the same silent cache bug." A private helper retires exactly that pattern.

**Evaluated and dismissed (not duplication):** the host/device `try/except ImportError` import shim (an idiom); `size()`/`framebuffer()` across canvas backends (a polymorphic contract, `surface_model_v1.md` §4); argparse headers in the `p4_*` tools (boilerplate).

## Suggested order
vendor_common (warm-up, zero risk) → LayoutBase (the main event) → launcher helper → Workstation (separate, with sign-off).

## Comments (4)

### nikola-j — 2026-08-26

The reviewed plan of record now lives on the `shell-carve` branch: [`docs/console_architecture_2026-08.md`](https://github.com/moybyte-org/moybyte/blob/shell-carve/docs/console_architecture_2026-08.md) (rev 3), committed together with this issue's long-form survey `docs/refactor_debt_2026-08.md` in fb42882. Rev 3 = the four-rules thesis, a six-cluster carve aligned to the app_context roles (Appearance joined; ServiceRegistry declined), state-table + dict-identity mechanics, an audited per-cluster hot list, and **five gated landings** (one object per commit, gates sized by risk — WebConsole pilots, HistoryRouter last behind its own design pass). Three parallel adversarial reviews (architecture / performance / evidence) plus owner comments are folded in. Also records a live bug found during review: `_icon_cache` (console.py:1130) is never invalidated; the fix rides Landing C.

### nikola-j — 2026-08-27

## The carve LANDED — all five gated landings, 2026-08-27, branch `shell-carve`

`docs/console_architecture_2026-08.md` rev 3 executed end to end in one overnight run. One object per commit, every landing built + flashed + gated on all three boards the same night. The branch sits on `dev`@0288d85, unmerged, ready for the owner's manual pass; every commit below is on it.

### The commits

| landing | commit | what |
|---|---|---|
| A·W1 | `c07a5b5` | `tools/vendor_common.py` — one manifest-write + change-report body for both vendor scripts |
| A·W2 | `7a7f9d8` | `runtime/layout_base.py` — the eight layout heads' one `_base` predicate (scene/block extend via `base_extra`) |
| A·W3 | `05866c9` | the launcher's one streak-advance body (three verbatim sites, two classes) |
| A·pilot | `e66bb27` | **WebConsole** `ws.web` + BOTH façade ratchets born (`tests/test_console_facade.py`) |
| B | `ce4204a` | **SystemStore + StoreHandle** `ws.prefs` — in-place dict (the alias mechanism), CrashGuard wart retired, the rev-3 achievement EVENT-PUSH |
| — | `9ba6498` | fix found by the gate: `p4_push_web` + the P4 on-glass web test hand-pinned the 4-asset era; both now read `moy_webhost.ASSETS` |
| C·1 | `c3ceb1c` | **CoverCache** `ws.covers` — the #186 free-order invariant one body + perturbation test; `_icon_cache` invalidation bug FIXED (invalidate-before-slim, goldens-caught) |
| C·2 | `f4cf8c5` | **CartManager** `ws.carts` — `carts.all` with every consumer migrated incl. `p4_conformance`'s serial vocabulary; roles take StoreHandle |
| D | `f60523a` | **Appearance** `ws.look` — `select_wallpaper` as coordinator; skin ratchet re-pinned to the new two-owner set; `theme_colors` stays kernel (its `id()` IS the shelf invalidation) |
| E | `b58e944` | **HistoryRouter** `ws.history` — local-ops-then-journal routing, `idle_tick` kernel-called direct; `p4_hitch` wrap re-pointed; `save_icons`→look, `save_sprites` stays with its three siblings |

### End state

- `Workstation`: **5,435 → 3,950 lines, 275 → 208 methods**; `console.py` 6,276 → 4,606.
- Forwards on the façade: **10 total** (web 8, prefs 1, carts 1; covers/look/history landed with **zero**), each pinned with its caller in `test_console_facade.py`, beside the getattr-name ratchet (the silent-default catcher) with a 3-name absence allowlist.
- Host suite: **3,364 passed / 52 skipped, 0 failed** at the end (3,198 at the start of the night; +166 = the new mutation-checked suites). ~60 mutants built and observed red across the landings.
- Whole-program image delta: P4 +4,704 B · T-Deck +4,608 B · Guition +4,608 B (§3f's "noise" verdict held).

### The gates (A: paired dev-vs-carve A/B; B–E: per-landing vs the running record)

- `p4_bench` p50 AND p90/max: inside noise at every gate (picker drag 30/50–52/112–115, window drag 45/51–52/94–96, library 34/48–50/114 on every arm including the dev baseline).
- `p4_clicks`: tab_code 114–116, open_project 223–227, tab_map 272–277 on every arm — no movement.
- Roster (`p4_perf`): unchanged profile on every arm (see the #66 note below for the Brick Siege observation).
- T-Deck S3 arm: Brick Siege ~51 fps mean on every arm, worst in-play hitch 158–163 ms (the known GC class) on both dev and carve; launcher fling worst frame 116–135 ms both.
- idle-paints-zero: `_frames_drawn` static over quiet seconds on every arm and after every probe.
- On-glass suites: T-Deck 9/9 and Guition 11/11 green at EVERY landing; P4 22/25 at every landing — the 3 red are the documented chunked-`pyexec` OTA-verifier trio, which failed identically on the dev-era image that night (chronic, not the carve). The 4th failure the first gate showed was the stale 4-asset pin `9ba6498` fixed.
- Mechanisms proven live on glass over serial: the B event-push (award → flat deadline armed → desk static after expiry), C's `ws.carts.rescan()` (roster count + `covers.gen` bump + the invalidated icons' settle), D's theme flip + unknown-name fallback (owner's `machine` theme restored after), E's `ws.history` probes.

### Observations for other issues (not carve regressions)

1. **P4 Brick Siege painted-fps** (for #58/#66): both the dev arm and every carve arm measured painted ~29–30/loop 62 with `gfence_ms` 15–40 in identical paired diag captures, while the same tool read 62.0 in one earlier same-night session — whether the async-overlap engages appears session-unstable, and `tools/p4_perf.py`'s number follows it. Pre-existing on dev; needs #66's own reset-per-cart procedure to adjudicate. Raw captures preserved in the session logs.
2. The OTA-verifier on-glass trio failed 3/3 deterministically all night (not intermittently) — same class CLAUDE.md documents; may be worth its own look someday.
3. A latent T-Deck build-tree staleness was fixed in passing: its bootloader CMake cache still pinned the pre-shared-IDF own clone and refused the P4's shared checkout on first reconfigure; `build-MOYBYTE_TDECK` was wiped and rebuilt clean (this would have bitten the next local T-Deck build regardless).

The boards on the desk are flashed with the end state (`b58e944` images, fresh 5-asset web bundle baked). CLAUDE.md carries the dated entry; `docs/console_architecture_2026-08.md` is flipped to EXECUTED.

### nikola-j — 2026-08-27

Follow-up on the landing comment's two parked observations — **both resolved on 2026-08-27, and neither was the carve's** (nor real regressions): (1) the OTA-verifier trio was the on-glass test's hand-rolled extractor going stale when `607ba35` promoted `verify_sig` to module level — the uploaded verifier raised NameError on-device and `pyval` collapsed the board's own error into None, wearing the 'flaky chunked upload' label for two weeks; fixed host-side in `07cd528` (closure-derived extraction + a CPython leg in every `make test` + errors surfaced), P4 suite now **25/25**. (2) The Brick Siege 30 fps was a REAL ESP-NOW lockstep match with the T-Deck parked in the same cart on the same desk — by-design 30 Hz (#65); with the link detached the cart reads 62.0, the record; `e71630c` makes `p4_perf` mark linked rows LINKED. Full evidence in the #66 comment of the same date. Host suite after both: 3,370 passed / 0 failed.

### nikola-j — 2026-08-28

Executed in full and merged to dev (e766103, 2026-08-28, owner-verified on glass): the survey's whole recommended sequence — 3b vendor_common, 3a LayoutBase, 3c the launcher helper, and the Workstation carve as the five gated landings of console_architecture_2026-08 (now docs/history/, EXECUTED). The landing record and the follow-up sweep live in this issue's 2026-08-27 comments; CLAUDE.md carries the dated entry. Both docs are archived; the ratchets (test_console_facade) are the living guard.
