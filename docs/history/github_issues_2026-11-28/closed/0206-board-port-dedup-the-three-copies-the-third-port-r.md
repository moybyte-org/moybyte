# #206 — Board-port dedup: the three copies the third port revealed (panel compositor, PERF sampler, on-glass suite serial facts)

- **State:** CLOSED
- **Labels:** maturity:spec, area:hardware, area:tooling, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-08-20
- **Updated:** 2026-08-28
- **Closed:** 2026-08-28
- **URL:** https://github.com/moybyte-org/moybyte/issues/206

## Description

#202's Phases A–D made board N+1 cheap, and then the Guition S3 walked the checklist and showed exactly which copies the kit does not yet cover. #161 made staging data; #202 made flash/CI data, the frame loop shared, GT911 shared and the checklist written. These four are what the **third** port revealed, measured on the tree as it stands after `e314218`.

The rule this repo already uses applies to all of them: **promote on the SECOND consumer, never earlier** (#202 Phase C). All four now have two or three.

## 1. `guition_panel.py` is `tdeck_panel.py` with a different native module underneath

**54 of `guition_panel.py`'s 119 non-comment lines are byte-identical to `tdeck_panel.py`'s 150** (comments and blanks stripped, whitespace collapsed) — and the verb set is identical **by design**, because `moy_axs` deliberately mirrors `moy_lcd`'s `kick`/`pump`/`drain`/`show`/`bounce_stats` protocol even though it could not share the C body (raw `spi_master` vs `esp_lcd`, whole frame under one CS). Same ping-pong, same `_async` lever, same meters, same compositor surface.

The copy is not free and it is already carrying dead weight: `guition_panel` ships `bounce_flush`, `pump_last_us` and `bounce_stats`, **whose only consumer in the tree is `device_diag.py` — which this board's `board.toml` explicitly denies.** Nothing on the Guition can read them.

Shape of the fix: a shared compositor base in `device/`, parameterized by the native module (the modules already agree on the verb names, which is the hard half), with per-board subclasses for the genuine differences — the T-Deck's soft pump timer and draw-op pokes (its feed still runs on the VM core), the Guition's fold arm/disarm and its retired pump timer. `moy_lcd`'s `fold_supported` absence is already the established way to say "this board does not have that lever".

## 2. The PERF sampler is a P4→Guition copy-paste, and its FORMAT is a contract

`firmware/guition_jc3248w535/modules/moy_runtime.py`'s sampler says so itself: *"the P4's PERF line, verbatim shape (`tools/p4_perf.py` parses it)"*. So there are two producers of a format a host tool parses, plus the T-Deck's, and the only thing keeping them in step is that someone copied carefully.

`device_boot.FrameLoop` already has the natural home: the **`account(now, elapsed, sleep_ms)`** hook, called after pace, which exists precisely for frame accounting and which each board already supplies. A shared sampler behind that hook makes the PERF line one implementation with per-board fields, and `tools/p4_perf.py` (and `p4_cart_bench.py`, which already ran unmodified on the third board) keeps parsing one format because there is only one.

## 3. The on-glass suites hand-encode serial facts that are now board.toml data

**82 of `tests/test_guition_on_glass.py`'s 131 non-comment lines are identical to `tests/test_tdeck_on_glass.py`'s 121** — the attach fixture, the skip-if-no-port guard, the state/diag/mem checks, the cart run-and-exit.

Worse than the duplication: each suite hand-encodes the line state at open (`P4Board(PORT, dtr=True, rts=True)`) and the never-reset rule in a prose comment. Those facts became **data** on 2026-08-19 — `[serial]` in each `board.toml`, with `dtr`/`rts` and the attach-only rule, and the P4's block says as much out loud: *"the same facts `tests/test_p4_on_glass.py` and `tests/test_tdeck_on_glass.py` encode by hand, as data instead."* Today the only reader is `tools/push_cart.py`.

The three suites should read `[serial]` too, over a shared attach fixture, so that a board whose line state is discovered to be wrong is fixed in one file rather than four. (The failure mode this prevents is specific and expensive: opening a USB-Serial/JTAG board with both lines low chip-resets it, the device re-enumerates under the open handle, and every read returns nothing forever — which reads exactly like a dead board.)

## 4. `board_ports_2026-08.md`'s checklist should gain what this found

The doc's six-stage checklist held for the Guition — #202 records "none structural". But a fourth board would re-pay items 1–3 unless the checklist says which shared pieces to take rather than copy. A stage-6 line listing the compositor base, the sampler hook and the serial fixture is cheap insurance.

## Verification

Host-side: `make test`, plus `tests/test_staging_closure.py` / `tests/test_board_toml.py` for anything that moves a module between trees. Device-side: **each board's own on-glass suite is the gate**, the same rule #202 Phase B used for the FrameLoop extraction — T-Deck 9/9, P4 25/25, Guition 10/10, or the extraction reverts. Item 2 additionally wants one `tools/p4_perf.py` run per board against a pre-change capture, since the whole point is that the parse must not move.

Not in scope, and deliberately: a driver registry or an ABI, and any codegen — both declined in `docs/board_ports_2026-08.md` and not reopened here.

## Comments (2)

### nikola-j — 2026-08-21

## Item 3 done; item 1 extended; and the remaining duplication, measured

**Item 3 (on-glass suite serial facts) — DONE 2026-08-22.** `declared_chunk` generalised to `declared_serial(board_dir)` (`dtr`/`rts`/`attach_only`/`chunk`); `P4Board` takes `board_dir=` and resolves all four, with the explicit kwargs still winning as overrides. Both S3 suites hand-write nothing now. **`attach_only` gained teeth**: `P4Board.reset()` refuses on a board that declares it — until then that fact was `board.toml` data with no consumer at all. CLAUDE.md had claimed this was already true for three days; it is true now.

**Items 2 and 4 remain open** (the three copy-pasted PERF samplers; the stage-6 checklist line).

### Also landed, same family

- **Two `build.sh` patch blocks were byte-identical and asserted on one board of two** — the REPR_C guarded sed (9/9) and the #169 PSRAM vendor gate (5/5). `tests/test_micropython_spike.py` read only the T-Deck's `build.sh`, so if the Guition's copy rotted, `make test` stayed green and that board silently shipped **REPR_A** — the 16-byte-per-float boxing behind the 130–175 ms hitch #66 closed, with nothing naming the cause. Both now live in `tools/esp32_build_lib.sh`; the P4 keeps its written opt-out.
- **A board's sdkconfig facts are stated once.** Each `build.sh` handed the guard a hand-typed subset of its own fragment; a setting left out silently did nothing on a warm tree, which `082fb9e` hit twice in one commit. The guard derives the list now and splits "is the tree stale" (a fingerprint over the fragment + `mpconfigboard.cmake` + `MPY_TAG`) from "did Kconfig honour it" (a grep meaningful only once the fingerprint matches, so a miss means **REFUSED**). It immediately caught `CONFIG_BT_CTRL_BLE_ADV_REPORT_FLOW_CTRL_NUM=20` sitting below IDF's `range 50 1000` on both S3 boards — the advertising saving `082fb9e` describes was never happening.

### The remaining duplication, with numbers

Method: strip comments/docstrings, collapse whitespace, multiset-intersect byte-identical lines; share-of-max. Calibrated so it reports the two S3 panels at **63–75 %** the commit before `9cc3c53`, and `BandedCompositor`↔`P4Compositor` at **16 %**.

| candidate | identical | home | why it matters |
|---|---|---|---|
| `run_desktop` boot spine, Guition↔P4 | **71 %** (115/162) | `DeviceBoot.wire_optional_services` | the same share at which the S3 panels were promoted; the T-Deck is a real outlier at 21 % |
| on-glass suites' **assertion layer** | **75 %**, 81 identical lines | — | largest duplicate pair in the tree; the P4's third copy has already drifted to 40 % and reports worse on a real failure |
| `_bt_cmd`, Guition↔P4 | **81 %** (17/21) | `BleHidKeyboard.diag_line()` | both copies read `keyboard._conn_interval_ms` / `_notify_count` — **private attributes of the shared driver, from two board files** — and nothing executes either body |
| `park_pin()` | **91 %** (10/11) | `moy_flush` | differs only in the function name |
| `bars()` | 56 % (20/36) | `moy_flush` | every non-shared line is the module name or a `MOY_{LCD,AXS}_*` constant; the algorithm has zero board content |

**Deliberately NOT merged, with the measurement that kills it:** the T-Deck and Guition `sdkconfig.board` files are **35 of 36 settings byte-identical** — the strongest-looking candidate in the tree. Each value carries its own per-board argument, including a knowingly divergent cache-line size kept precisely so the other setting stays a legitimate future A/B. A shared fragment would convert "the T-Deck's verdict, adopted" into "the shared setting" and delete the freedom the file exists to preserve.

### nikola-j — 2026-08-28

## Items 2, 3 and 4 landed 2026-08-28 (dev, unpushed)

**Item 2 — the PERF sampler.** The issue said "two producers plus the T-Deck's"; on glass it was worse than that. Measured on the three attached boards before touching anything:

    T-Deck : Moybyte <ms> PERF cart=Sakura_Lua fps=53 net=- flush=0 draw=14
    P4     : PERF fps=0/62 net=- busy=2ms draw=33 flush=1 ... wmr=28 ppa=0/0/0/0/0 fence_ms=0.0 cart=-
    Guition: PERF fps=0/61 busy=4ms draw=72 flush=0 ... chrome=72 cart=-

Three shapes under one name, and the T-Deck's sampler only fires while a cart runs, which is why an idle capture reads as "this board has no PERF line". Worse than duplication: the T-Deck's line is prefixed `Moybyte <ms> `, and both readers filtered on `startswith("PERF ")` — so **every T-Deck sample was silently dropped by the tool that produces #66's numbers**, and that board was invisible to it.

Now `runtime/perf_line.py` holds the field table that IS the field order, the formatter AND the parser (one module, so the halves cannot drift), measured by `device_boot.PerfSampler` on the existing `FrameLoop.account` hook. No board carries a PERF format string.

Owner call during the work: *"we need the same format for all three, that comes from the same data, that gives us enough info to debug stuff and measure performance."* So it is one field set on every board, and **a field a board cannot measure prints `-`, never `0`** — the P4 under `diag 0` now prints `wmr=-` where it printed `wmr=0`, which is the fix, not a regression. Two byte-level rules follow from being parseable: cart titles are slugged, and ` home(wp=3 grid=4 bar=1)` became `home=3/4/1`, since an inner `=` reads as a field to any tokeniser.

Also fixed, and it was a live hazard: `tools/p4_perf.py` took only `--port` and constructed `P4Board` with the P4's defaults, i.e. dtr/rts LOW — on either S3 board that is a chip reset that strands the handle. It now requires `--board` and resolves the port from the usb id.

**Item 3 — the on-glass suites.** `tests/on_glass.py` holds the gate, the session and nine checks; reset-vs-attach branches on `P4Board.attach_only`, i.e. board.toml data rather than a choice written into a suite. Collect-only diff is EMPTY (45 ids, same order, same skip reasons). `tests/test_on_glass_fixture.py` guards the fixture itself, since it became the one place all three suites make that decision and nothing in `make test` executed it; its damage case is not a recorder — for attach_only boards the fake's `reset()` raises.

**Item 4 — the checklist.** `docs/board_ports_2026-08.md` stage 6 gains a **TAKE THESE, DO NOT COPY THEM** list: the compositor base, the PERF line, the on-glass fixture and the flush engine, each with the failure that copying it caused.

**Gate, on the exact committed tree:** T-Deck 10/10, Guition 12/12, P4 25/25, host suite 3537 passed / 54 skipped / 0 failed. And the point of the exercise — one tool reading every board, which was impossible before:

| board | Brick Siege | Sakura |
|---|---|---|
| P4 | 60.0 | 52.0 |
| T-Deck | 56.0 | 59.0 |
| Guition | 42.5 | 43.0 |

In line with the ranges #66 records. Image cost: T-Deck +2156 B, P4 +1353 B, Guition +1806 B.

Item 1 (the Python panel compositor) landed 2026-08-21 as `BandedCompositor`. All four items are done, so closing.
