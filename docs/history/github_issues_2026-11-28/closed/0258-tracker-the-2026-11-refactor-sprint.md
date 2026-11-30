# #258 — [tracker] The 2026-11 refactor sprint

- **State:** CLOSED
- **Labels:** tracker, maturity:spec, area:tooling
- **Author:** nikola-j
- **Created:** 2026-11-11
- **Updated:** 2026-11-16
- **Closed:** 2026-11-16
- **URL:** https://github.com/moybyte-org/moybyte/issues/258

## Description

The 2026-11 refactor sprint. **The plan is [`docs/refactor_2026-11.md`](../blob/dev/docs/refactor_2026-11.md)** (owner's approach, 2026-11-11). Every audit finding was checked against the code; the evidence is in `docs/refactor_2026-11/`.

- **The approach:** big mechanical refactors, one system per phase, then the tests, goldens and boards pass.
- **Goldens stay unchanged** unless a phase names a reviewed re-bake.
- **One final guard per system.**
- **Feature freeze while the sprint runs.**

This issue holds the sprint's status; the plan holds the design.

**Wave 0**
- [x] Phase 0. Bugs and prerequisites (dev b49b5c4e5, 2026-11-12; the T-Deck's Mic check passed on glass, owner 2026-11-16): reviewable golden diffs (X4), Mic cancel in shell apps (L1), the theme reader onto `moy_json` with a fuzz target (T8), one gfx wire-order call and the instance scan over `moy_gfx` (N3), the Guition S3 flaky tests (F1/F2, #249)

**Wave 1**
- [x] Phase 1. The native platform layer (dev, 2026-11-12)
- [x] Phase 2. One module namespace (dev, 2026-11-12)

**Wave 2**
- [x] Phase 3. Native codecs, file splits, board pins (dev; the landing comments below)
- [x] Phase 4. The call table as the source (the every-row test, one error table, the input matrix) (dev; the landing comments below)
- [x] Phase 5. The input owner (#242's items, undo into history) (dev; the landing comments below)

**Wave 3**
- [x] Phase 6. Generated binding faces (dev; the landing comments below)
- [x] Phase 7. Shell surfaces (the broken-cart badge, #160) (dev; the landing comments below)
- [x] Phase 14. The canvas leftovers (#245) (dev; the landing comments below)

**Wave 4**
- [x] Phase 8. The toolkit (dev; the landing comments below)
- [x] Phase 9. Workstation into services (dev; the landing comments below)

**Wave 5**
- [x] Phase 10. App rows and codes from the table (dev; the landing comments below)
- [x] Phase 12. The Player (dev; the landing comments below)
- [x] Phase 13. The store: one body, the trial's door, backup and restore (#127's archive) (dev; the landing comments below)

**Wave 6**
- [x] Phase 11. One timer scheduler, one Lua `moybyte` table (dev; the landing comments below)

**The gate**
- [x] One preflight, every board with every on-glass suite, and the CI run read (dev cb68e7a74, 2026-11-16; the closing comment)

**Decided (owner, 2026-11-11):**
- one timer scheduler (`moy_evq`);
- generated binding faces, with the host kept on CPython;
- Workstation carved into services;
- the trial store's door.

**Owner's rule for the rest:** an item that would slow the sprint goes after it; an item whose absence would slow the sprint goes in.

**Owner, 2026-11-12:** #127's on-device action and the strict UTF-8 merge come after the sprint.

## Comments (20)

### nikola-j — 2026-11-12

**Phase 0 landed on dev** (64eb79376..b49b5c4e5). Preflight was green; no golden moved.
- **X4:** a moved golden writes its frames, and `tools/golden_diff.py REF` gives before, after and a marked diff, with an index page. CI uploads them on a failure.
- **L1:** Mic cancels a shell app's field (Files, Appearance, Storybook, My Art). Storybook's rename also typed every key twice; fixed.
- **T8:** the theme loader reads through `moy_json`, and `fuzz_theme.c` ran 1.58M clean. 6,130 sources gave the same verdict, except two `\u`-escaped names that now decode as JSON says.
- **N3:** one call, `moy_gfx_wire`; the instance scan covers `native/moy_gfx`, which records why L3 is not a bug.
- **F1/F2:** 20/20 each on the Guition S3, plus the transcript-index fix for the race the code allowed. The full Guition S3 suite: 100 passed, 0 failed.
- A Moy Mesh test flake under xdist load is fixed (the test radio waits for three quiet rounds).

**Open:** the T-Deck Mic check on glass (the board is off USB since a hub dropped at 00:12).
**Phase 5:** Storybook's and My Art's rename dialogs don't turn text mode on, and text mode follows the dialog, not focus.

### nikola-j — 2026-11-12

**Wave 1 landed on dev** (phases 1 and 2, up to 7f4a9fa83). Preflight was green, and both Guitions passed the board run: S3 100/0, P4 110/0. No golden moved.
- **Phase 2:** `FlatFinder` makes a bare name the `runtime.` module. 600 two-arm imports in 200 files are collapsed, about −2,320 net. The guard is `tests/test_one_namespace.py`. It also surfaced test pollution: four suites were making second copies of core modules. About 600 sites matched, not the 806 the audit counted; the rest are real optional imports.
- **Phase 1:** one `moy_platform.h` (board, clock, mutex), `moy_kmem`, `moy_tasks`, and owner headers instead of 292 weak declarations. The threading model is in the kernel README. The guard is `tests/test_native_platform.py`. Net +540, not the −1,200 planned: about 107 gated includes with checked fallbacks.
- **Headroom:** Guition S3 186 → 224 KB, Guition P4 339 → 378 KB.
- **Also:** a second Moy Mesh test flake under load is fixed (the log test paces per packet).

**Open:** the T-Deck and Waveshare P4 checks for waves 0 and 1 (both off USB).

### nikola-j — 2026-11-15

## Wave 2 landed on dev (7f4a9fa83..95e42245b, 27 commits)

**Phases**
- **Phase 3:** native codecs (`moy_codec.h`, `moy_sb.h`), the `moy_kernel.c` and `moy_os.c` splits, and pins from board.toml (`MOY_HW_*`), with the guard `test_native_codecs`.
- **Phase 4:** the call table as the source. Adds the `tools/gen_os/` package, one error table, `test_every_row` and the input matrix `test_input_matrix`.
- **Phase 5:** one input owner (`runtime/shell/input_policy.py`). One cancel and one back, and Ctrl+Z/Y go to the one history. The typed-key press is published by the C input table (S3), so every KeyEdge and seed is gone. `nav.text_mode` is removed from the table. 11 matrix cells turned green.
  - The 14 compiled/ELF cells stay xfail: the toolkit linked into the module is out of the console's reach. They move to phase 8, which moves `moy_ui_wasm.c`'s run face.

**Fixes found on the way**
- A soft reset closes moycore's open run again. Phase 1 had dropped the call, so after a Ctrl-C the run kept its internal SRAM, BLE could not restart on the T-Deck, and the next VM ran the cart outside the front. Pinned by `test_board_routing`.
- Front-taking verbs (share, open_with, nav.open_app) open at the next frame instead of inside the calling cart's call, which had leaked the outgoing wasm run.
- `files.delete` of a missing name answers ABSENT on every tier.
- The spine's sanitizer suite runs on the host's one library under ASan.
- The AOT fuzz harness links `moy_http.c`.
- A typed Esc on a surface Esc leaves is its back: the Code tab closes its find strip, then leaves the Editor. The browser's handheld start option had lost its way out.
- The input matrix's compiled cells assert booleans. A failed `==` over two frames' bytes made pytest diff them for hours, and the CI image hung on it.
- The Moy Mesh log test resumes a service the supervisor suspended under load (a wall-clock strike).

**Checks**
- Preflight is green (12m03s).
- Board passes:

| board | passed | failed | headroom |
|---|---|---|---|
| T-Deck | 109 | 0 | 178 KB |
| P4 | 115 | 0 | 589 KB |
| Guition S3 | 100 | 0 | 224 KB |
| Guition P4 | 110 | 0 | 385 KB |

**Built, not yet landed**
- Phase 14 (one compositor) and phase 7 (shell surfaces, with the named re-bake: the broken-cart badge on Make).

**In progress**
- Phase 6: 8 of 14 modules are generated. It continues with store, ufiles, input and net, and the generated-file headers come from the generator.
  - The plan's line-count reduction does not hold with the output committed. The gain is hand-maintained code and guarded parity.
- Phase 9: the Workstation carved into services.

### nikola-j — 2026-11-15

## Wave 3 landed on dev (95e42245b..41cad8d16, 14 commits)

**Phase 14: one compositor and one game composite (K1, K2)**
- The browser and the host share `runtime/toolkit/one_buffer.py`.
- One C body composites a game canvas on the P4s (`moy_present_game.c`). The front's crisp frames go through the PPA. On glass, a forced PPA error answers -1, the CPU fallback.
- #245 can close at its narrower scope.

**Phase 7: shell surfaces**
- The process-end sweeps run in a stated order.
- The story's undo and the theme's Sprites undo sit on History.
- Files and My Art open through intents.
- Make marks a cart the crash guard turned off. This is the named re-bake, adding the `launcher_make_broken` golden.
- Settings' pages are one stack.
- The frame draws a surface's strip (`BarLayer.draw_surface`).

**Phase 6: generated binding faces**
- A `face.json` per native module and `tools/gen_os/face.py` generate:
  - the plain rows of moy_log, lease, mic, midi, http and evq, plus a few rows of input and net;
  - every module's name and arity parity, guarded by `test_face_parity` on CPython and the board-model MicroPython.
- Every generated file carries the generator's header and is `linguist-generated`.
- Images shrank by about 2.7 KB each.
- The plan's line-count cut does not hold with the output committed. The gain is hand-maintained code and guarded parity.
- Left for later:
  - moy_gfx, after this wave;
  - the app ABI's crypto, clipboard and theme rows (phase 10);
  - moy_net's conditional serve rows (the generator has no per-condition macro).

**Checks**
- Preflight is green.
- Board passes:

| board | passed | failed | headroom |
|---|---|---|---|
| T-Deck | 109 | 0 | 174 KB |
| P4 | 115 | 0 | 586 KB |
| Guition S3 | 100 | 0 | 223 KB |
| Guition P4 | 110 | 0 | 384 KB |

**In progress**
- Phase 9 (the Workstation carved into ten services, no outside private reads) is built. It is rebasing onto wave 3 and adding S2b: Settings and Tasks as registered apps.
- Phase 8 (the toolkit, with the 14 compiled/ELF input-matrix cells) is running.

### nikola-j — 2026-11-15

## Wave 4 landed on dev (41cad8d16..6c637165f, 20 commits): phases 9, 10 and 13

**Phase 9: the Workstation as services**
- The ten mixins are services: `ws.router`, `home`, `text`, `binding`, `perf`, `toggles`, `saves`, `notices`, `intents` and `spine`.
- `ws.mark_dirty()` replaces `ws._dirty`, and `ws.app(id)` replaces `_apps_by_id`.
- No module reads a private name of the console, its services, the WMs, the bar or the Player from outside its owner. `test_console_facade` holds this as final rules.
- console_notices.py split into `console_intents.py` and `shell_cards.py`.
- **S2b:** Settings and Tasks are registered apps. Settings reaches its radios and the USB drive through new AppContext roles (`wifi`, `bt`, `usb`, grant "never"), and no module compares a kind to "settings"/"tasks".

**Phase 10: app rows and codes from the table**
- Each code's errno and the evq codes are generated, and the send rule is one kernel body (`moy_evq_send_text`).
- Lua's role binding is one dispatcher (`l_row`) instead of 40 per-row functions.
- The ROLE door's switch and field checks are generated.
- The crypto rows stay hand-written: they run with no grant and raise moy_crypto's own messages.

**Phase 13: the store**
- The store is one body: CPython runs `native/moy_store` too, and the Python twins of pack, unpack, the fs verbs and the cover stream are gone.
- The store carries a format stamp (`store.ver`), and `sweep_store` is the one door, which writes a backup archive before any step (no step exists yet). `tests/fixtures/store_trial/` is the trial format.
- Backup and restore: `runtime/carts/moy_backup.py`, the dev channel's `backup`/`restore` words and `tools/console_backup.py`. #127's on-device action comes after the sprint.
- CLAUDE.md's store rule now says the one door.

**Fixes on the way**
- The browser's state read the terminal through a per-app attribute phase 9 removed; its default hid the miss.
- The leaked-session on-glass check still set the old dirty flag.

**Checks**
- Preflight is green.
- Board passes:

| board | passed | failed | headroom |
|---|---|---|---|
| T-Deck | 109 | 0 | 172 KB |
| P4 | 115 | 0 | 584 KB |
| Guition S3 | 100 | 0 | 221 KB |
| Guition P4 | 110 | 0 | 382 KB |

  The T-Deck's one failure was the stale test, fixed and re-run green.

**In progress**
- Phase 8: the 14 compiled/ELF matrix cells pass, the run face is `moy_ui_run.c`, and the context is in owned groups. The over keys come from `native/moy_ui/over.json`, and the sysmenu goldens were re-baked to their settled frames (reviewed). 8b is generating the ui verb faces.
- Phase 12: the Player.
- Phase 11 runs alone, last.

### nikola-j — 2026-11-15

Wave 5 pushed to dev (6c637165f..fea89efed): phase 8, the ui faces.

- The ui verb faces are generated from os_calls.json's ui rows and face.json's api rows (f0ca7dd2a). The toolkit's RUN face is moy_ui_run.c, separate from the wasm rows, and a compiled or ELF app's linked toolkit answers the console's input owner.
- fea89efed: phase 6's generated module faces are now `modmoy_<m>_face.h`. MicroPython's qstr pass drops names that appear only in an included `.c`; the desktop build failed with MP_QSTR_screen_told missing.
- Preflight green (13m42s). Board pass at fea89efed: tdeck 109/0 failed, p4 115/0, guition_s3 100/0, guition_p4 110/0. Headroom: 176 / 589 / 225 / 387 KB.

Next: phase 12 (the Player's AppFace and pacing split), rebased onto this as 272102997. Then phase 11, alone.

### nikola-j — 2026-11-15

Phase 12 pushed to dev (fea89efed..a2bddaf04).

- 272102997: the Player holds its app-cart face (`runtime/run/player_face.py`, `AppFace`) and its pacing half as two objects (S16, G3).
- a2bddaf04: two races in `tests/test_moy_ssh.py` that appeared under xdist load. `refused()` now retries a connect that timed out on a busy listener. The heap test now reads its figures from a settled STATS line, because a connection left closing by an earlier test could end after it read its count.
- Preflight green (11m36s). Board pass at a2bddaf04: tdeck 109/0 failed, p4 115/0, guition_s3 100/0, guition_p4 110/0.
- Headroom: 173 / 585 / 222 / 384 KB, which is 3-4 KB less than wave 5 on every board. That is the cost of the split, and it is within the floors.

Phase 11 (one timer scheduler) is in progress on top of this. It is the last phase before the gate.

### nikola-j — 2026-11-15

Wave 6 pushed to dev (a2bddaf04..fbc81427d): phase 11 and 11b. All fourteen phases are now landed.

- **Phase 11**, one timer scheduler and one Lua `moybyte` table (90f3c8376, 7e682c4b6, 7e931a873).
  - Every tier's timers are rows of the kernel's table.
  - Lua apps and Lua services share one C `moybyte` table (`native/moycore/moycore_moybyte.c`) and one sandbox.
  - Python notifications post through the kernel's queue.
  - New guard: `tests/test_one_scheduler.py`. No trace re-baked.
  - New on-glass checks: an S3 Lua service's timers survive a VM stop; a P4 Lua app's `every` runs beside a Python app's.
- **65f596c69**: each test starts with no event queue. Every Python process with a timer now opens one, and a long xdist worker filled the host's 24-row table, so compiled apps then failed with "no event queue for it".
- **Phase 11b (34f8b4736)**, the Scheduler split by tier.
  - Tier objects `SCHED.python`, `.lua` and `.compiled` live in `sched_python.py`, `sched_lua.py` and `sched_compiled.py`, over the leaf `sched_proc.py`.
  - `scheduler.py` goes from 1,886 to 1,309 lines.
  - Its guard is in `test_console_facade`.
- **fbc81427d**: each usermod's generated `*_face.h` is a `QSTR_GLOBAL_DEPENDENCIES` entry, so a face that changes alone re-scans the qstrs.
- **Checks:** preflight green (13m21s). Board pass at fbc81427d: tdeck 109/0 failed, p4 116/0, guition_s3 101/0, guition_p4 110/0.
- **Headroom:** 172 / 584 / 221 / 382 KB, identical to wave 4's.

Next: the gate (CI read, perf sweep against #66 and #58), and a perf stage in `tools/board.py pass` (in progress).

### nikola-j — 2026-11-15

Pushed to dev (fbc81427d..203054c63): the board pass's perf stage and the generated ledger.

- **be74b538c:** `tools/board.py pass` measures every board after its suite. It runs the #66 carts' fps and frame ms, desk idle, a window drag on the P4s, heap and GC, and Jet Teapot. It compares each value with the last run at another commit and flags moves past the noise. Multiplayer cart runs take the bench's radio room (`tools/radio_room.py`), shared with the suites.
- **203054c63:** `docs/perf/ledger.md` is generated by `tools/perf_ledger.py`, and `docs/perf/levers.md` holds the model and the levers. #66's body moved to comments, and the numbers live in the ledger now (owner, 2026-11-15).

**Sprint perf verdict.** Pre-sprint 5789c851 against the tip, both freshly flashed. Full table in the ledger.
- **T-Deck:** no change; every cart within ±2.3%.
- **P4 and Guition P4:** Hop Quest, Sky Run and Letter Blitz are 40–160% faster. The pre-sprint tree capped them at every 2nd (P4) or 3rd (Guition P4) frame, and the sprint's tree doesn't.
- **Guition S3:** Letter Blitz is about 8% slower, and Star Catcher sometimes locks at exactly 50.0 fps. A worker is on it.
- **Memory:** identical before and after, on all four boards.
- **Image headroom:** 36–46 KB more on every board (T-Deck 136 → 172 KB, Guition P4 338 → 382 KB).

### nikola-j — 2026-11-15

Sprint gaps landed on dev (2580a84dc..15329f203, preflight green incl. firmware lane):
- f933f7f1d G1 decision A recorded (phase 9: services stay `ws.<svc>` for console modules); guard `test_no_app_module_names_the_console` / `test_no_app_is_handed_the_console` — it caught `music_app.follow(ws)`, now takes `nav_of`. glyph/mini_btn moved to `bar_layer`, dead `_btn` deleted.
- fb5874b58 `ui.swatches` runs the choice verbs' one body in Lua; Python face differs only by its packer. Still hand rows of os_calls.json (a generator row field is phase 6's).
- 4567fe438 phase 11 guard: a compiled app's timers are kernel timer rows; Lua names are exact set equalities.
- ca683ba87 `tools/p4_alloc.py` drills wrap names that exist (four were silently measuring nothing).
- 99745f1ef plan records G1's boundary, the trace re-bakes, and each phase's actual size (sprint net +7,199 at fbc81427d).
- 15329f203 phase 5 guard: a PENDING table × four exits (home, jump, window X, update hand-off). It found two losses, both fixed: the update hand-off wrote only the Editor (now `Workstation.leave_every_surface()`), and a running cart app's editors were not flushed on a jump/X/update (`Player.flush_editors()`).
- Not done: the USB-keyboard column of the input matrix — no USB HID route into input exists; that is #83, after the sprint (§7).

### nikola-j — 2026-11-15

Phase 6 finished on dev (15329f203..a9f79913a, preflight green incl. web + firmware lanes):
- a2207cdba test_every_row's KNOWN list is gone (11 entries fixed: real Python app probe, wasm/WASI enum + taken mapping, error-code names).
- cc24aaf06 T9/N9: host ctypes mirrors generated from the headers (`tools/gen_os/structs.py`, 19 faces, ~120 structs); `tests/test_struct_mirrors.py` checks size + every offset against a compiled C probe.
- 8728e6955 conditional rows (`when`; moy_net 22 rows generated), string constants, moy_input's 61 constants (host EV_ALL bug: missed MIDI/LOST), moy_ufiles names as macros (T13); T10: one host face registry, `tests/test_face_registry.py`.
- 3dbc3cc08 gen_ui_tables folded into gen_os (style.py).
- Headroom, before → after (KB): T-Deck 172→174, Zero 96→98, guition_s3 221→223, P4 584→586, guition_p4 382→384 (X8).
- Left hand by design: callbacks/iterators/types/hot path. Left for a follow-up: moy_store rows (after phase 13), moy_ufiles path/list rows, app clipboard/theme rows, moy_net's remaining 60, swatches packer field.

### nikola-j — 2026-11-15

Phase 13 N15 landed on dev (940dbc712, preflight green incl. firmware): the C store is the one body on the CPython host too (option 2, 2026-11-15). The catalogue, load, copy_files, the journal, graduate, seed, folder, canon and loads rows are host rows; runtime/carts' Python bodies for them are gone (runtime −1,616/+602). `tests/test_store_one_body.py` now checks every row of the store face with no host exemption. Found and fixed: the C catalogue never read `moybyte.animates`, so on a board an app that declares it animates drew only on change; this needs the next board image. Left over: `moy_store_base.cart_folder`/`slug` still compute the folder name in Python; the host image compressor still uses zlib (switching would change the bytes the host writes).

### nikola-j — 2026-11-15

Phase 6 follow-ups on dev (940dbc712..95fc63c38, preflight green incl. web + firmware):
- `ui.swatches` generated (a ui row's `pack` names its packer; one Lua choice body takes the packer as a parameter).
- app ABI theme + clipboard rows generated (9/9; `theme.colors` stays hand) via a new role emitter, `tools/gen_os/roles.py`.
- moy_ufiles 10/47 generated (`fix`, `take`, `guard` row fields; one error mapping and one buffer take per tier); moy_net 27/82.
- Rows differing only in what they pass share one body. Net image growth against 940dbc712: guition_p4 +1712 B, guition_s3 +1312, p4 +1696, tdeck +1360, xiao_zero +576 (X8).
- 95fc63c38: the WASI service tests' poll waits 15 s and reads once more after its deadline (a load flake under preflight).

### nikola-j — 2026-11-15

Landed 259fd5ae5 on dev: a WASI poll whose deadline has already passed answers its clock event instead of waiting with no deadline (the cause of the WASI service test flake). Preflight green; dev CI green from 9a503c09d.

### nikola-j — 2026-11-15

Landed the on-glass checks' fixes on dev (7eb44551c..bfd31e81a): console_backup pull and push, the P4 internal-flash watchdog during restore, the crisp band latch, and a native cart with no module for this chip opening a notice. Results: T-Deck 13.2 MB archive of a 65-cart store in 73 s with no new memory low; sweep_store warm 0.61/0.62 ms; P4 restore byte-equal; phase 14 composite unchanged on both P4s. Open: recovery floor crc mismatch on both P4s, Notes keeping text mode, restore's ENOSPC (a worker has these); the physical-input checks need the owner.

### nikola-j — 2026-11-15

Landed on dev: the follow-ups (f7d31e569: recovery floor host render runs its shell at home and matches the P4's crc; Notes leaves text mode to its fields; a restore that would not fit is refused before it writes), and the weekly vendor advisory check (X3) with the plan's #127 correction. The check flags mbedTLS 3.6.4 (13 NVD advisories); the ESP-IDF 5.5.x bump to mbedTLS ≥ 3.6.6 is in progress before the closing board pass.

### nikola-j — 2026-11-16

Landed c24fd9e15 on dev: every board builds on ESP-IDF v5.5.6 (mbedTLS 3.6.7), and the host/browser mbedTLS copy is re-vendored to 3.6.7. Board pass green on tdeck, guition_s3 and p4; the Zero answers. TLS checked: WiFi join, HTTPS GET, the OTA manifest fetch and signature check. Open: both P4s lost internal SRAM under 5.5.6 (Waveshare free 180→162 KiB, largest 88→~50 KiB; Guition P4 109→98, 48→31), which fails the Guition P4's idle-SRAM test; being traced next. CVE-2025-66442 has no fixed release and doesn't reach our subset.

### nikola-j — 2026-11-16

Landed on dev: the P4 internal SRAM loss under ESP-IDF 5.5.6 is won back (heap priority of the low SRAM restored, the PPA transaction's context only in internal RAM, light-sleep and PARLIO ISR code out of IRAM). After-suite free/largest: Waveshare 181/88 KiB (5.5.1: 180/88), Guition P4 117/48 KiB (109/48). Both P4 board passes green; the Guition's idle-SRAM guard passes with its baseline untouched.

### nikola-j — 2026-11-16

Final gate at 667ef4d5: every console board's on-glass suite green (tdeck 109, guition_s3 101, p4 119, guition_p4 110 passed; 0 failed). Fresh records then flagged the Waveshare's gc live and window drag; landed the fixes (cb3be95f8): the shelf's catalogue entries no longer hold palettes (the rest of the gc growth was 34 test carts left from the backup check), and the P4 panels' DPI clock is a whole divisor of the 240 MHz PLL, back to 69.7 Hz on the Waveshare (5.5.6 had rounded 52 MHz to 48). Also CVE-2025-66442 acknowledged. Next: the test carts are cleared, the tip flashed, fresh records and the ledger.

### nikola-j — 2026-11-16

## The sprint is closed

**The gate:**
- Preflight was green at e3892bfdf.
- Every console board passed its full on-glass suite at 7f81a2d8: T-Deck 110, Guition S3 104, Waveshare P4 121, Guition P4 111 passed, 0 failed.
- Dev's CI is green at cb68e7a74. That commit fixes a test that faked the clock at 12:34, the minute CI happened to run it.

**The ledger:** `docs/perf/ledger.md` is regenerated from fresh-boot records at 7f81a2d8, set beside 5789c851 (`--protocol fresh`). It flags two rows WORSE, and both are run-to-run noise, not regressions:
- **Guition S3 Brick Siege fps, −7.1%.** Its frame cost is flat at 23.1–24.0 ms in every record, and its medians range from 45.2 to 48.7 fps with no code change.
- **Guition P4 window drag, 26 vs 28 fps.** The frame sits on the one/two-refresh boundary at 51.7 Hz.

**The physical-input checks passed on glass (owner, 2026-11-16):** Mic cancels the field in Files rename, Appearance name, Storybook, Settings and Notes; the keyboard, WASD, the trackball and a BLE keyboard all work.

**Landed after the phases, found by the closing checks:**
- **ESP-IDF v5.5.6 with mbedTLS 3.6.7 (c24fd9e15).** The weekly vendor advisory check (X3) found 13 advisories against mbedTLS 3.6.4. Twelve are fixed by the bump. CVE-2025-66442 has no fixed release and is acknowledged with its reason.
- **The P4 internal SRAM 5.5.6 cost, won back (91ef73981).** Waveshare free/largest 181/88 KiB, Guition P4 117/48 KiB, at or above 5.5.1.
- **The P4 panels' DPI clock is a whole divisor of the PLL (ce4ce8c53).** 5.5.6 had rounded the Waveshare's 52 MHz to 48, so its window drag fell from 35 to 30 fps.
- **Slim catalogue entries hold no palette (7e3e973d1).**
- **The quiet collect stops collecting a heap it found live (7f81a2d80).** The T-Deck idled at 59 collects/min and the Guition S3 at 29, each about 150 ms. Both now read 0.
- **#127's backup is a copy of the moybyte folder (b909d0d96).** It carries a board stamp; a folder restored onto another board drops the device rows. `console_backup.py` mirrors the folder incrementally. Checked on glass.
- **From the on-glass checks:** console_backup pull and push, the P4 flash watchdog during restore, the crisp band latch, the "Not made for this console" notice, the recovery floor's host render, Notes' text mode, and WASI polls with a deadline already past.

**Open, outside the sprint:**
- **#127:** a cart's own device identity (moymesh's node key), and LAN auto-backup.
- **The Waveshare's crisp path** falls back to the CPU in play: it needs two 64 KB internal blocks, and its largest is 88 KB. This predates the sprint.
- **#249:** the S3 20 ms frame lock, and the multiplayer lobby.
- **The C6 radio firmware** has not been rebuilt on 5.5.6.
