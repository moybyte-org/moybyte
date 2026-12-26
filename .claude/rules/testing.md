---
paths:
  - "tests/**"
  - "tools/p4_autotest.py"
  - "tools/board.py"
  - "tools/check_docs.py"
---

<!-- How this repo tests, and why a grep is not coverage. -->

- **Host tests execute the device tier now, they do not grep it.** The firmware
  suites once asserted device bodies as source STRINGS, which is how a meter
  printed a constant for weeks behind a green test. What legitimately stays a grep
  is ROUTING — that a board still calls a shared helper — and
  `tests/test_board_routing.py` keeps only those; the T-Deck's own drivers are
  executed in `tests/test_tdeck_input.py`, the device make_api in
  `tests/test_device_make_api.py`.

- **A worker that dies under xdist load is a native heap bug until shown
  otherwise: run it through `tools/asan_pytest.sh <pytest args>`.** It loads the
  host's one library built under AddressSanitizer (`MOYHOST_ASAN`,
  `runtime/host/host_native.py`), so a write into a freed or overrun buffer stops at
  the access with where the memory was freed, serially and every time, instead
  of corrupting the heap for a later test to die on. Preflight does not run it.

- **One module object per runtime name.** `runtime.<folder>.<name>` resolves
  to `runtime.<name>` (`FlatFinder`, `runtime/__init__.py`): a second copy of
  `glass_binding` once took the glass's one drop callback, and a dropped cache
  was drawn into after it was freed (4c5d47be2). A test that pops or swaps a
  module in `sys.modules` puts it back; conftest's `_canvas_module_kept` fails
  one that leaves `device_canvas` on another module (31e61c9ae).

- **The hosted console's browser suites have one net, and their skips have TEETH.**
  The `tests/test_web_*_e2e.py` suites (sync, persist, p8, update, store, wasm) are
  the only checks that drive the wasm head in real headless Chrome; all are
  gated on `MOYBYTE_WEB_E2E`. GitHub Actions runs the host suite alone
  (owner, 2026-12-15), so `tools/preflight.sh`'s browser lane is their only
  run: `--web` forces it, and a change under the paths `web_touched` lists
  runs it without asking. It runs the suites `tools/preflight_web_suites.txt`
  lists, the list of record, which names every suite gated on
  `MOYBYTE_WEB_E2E` (`tests/test_preflight_web_filter.py`).
  Prerequisites resolve through `tests/web_e2e.py`, which warns and skips on a
  bench but FAILS under `CI`/`MOYBYTE_REQUIRE_WEB_E2E` (which the lane sets) —
  same doctrine as `MOYBYTE_REQUIRE_UNIX_MP`. A skip is the right answer to a
  missing emsdk build on a laptop and the wrong one in a run that asked for
  the suite, so the lane also fails a run that skipped anything.

- **The p8 importer is tested UPSTREAM, and this repo does not download carts.**
  `make -C libmoy p8-carts` in moy-spec imports a corpus of real BBS carts and
  runs each through `run_cart` — the real C console — ratcheted against
  `conformance/p8_carts_expected.json`, downloaded by hand from the links in
  `conformance/p8_corpus.json`. The BBS's terms ask that no script fetch from
  it, so no automated gate runs it; moy-spec's `make test` does, on the carts a
  person has downloaded. That is where the porter lives and where a porter bug
  should turn red.
  - **Owner call 2026-09-01: moybyte owns none of that.** Real PICO-8 carts are
    other people's work, and a suite here that downloads twelve of them to test
    a VENDORED converter is coverage in the wrong repository. What stays here is
    the ordinary tests over the vendored code — `tests/test_import_p8.py` and
    `tests/test_p8_micropython.py`, which build their carts inline.
  - **That loses nothing that caught a bug.** Every p8 bug pinned here — the
    60fps cart whose update never ran, the tap that made two menu edges, the
    glyph that is both a value and a name — is pinned by a test that writes a
    few lines of p8 source and runs them on the real Player. The corpus found
    them; the inline tests hold them.
  - **What the Player still adds over `run_cart` is TIME**: run_cart calls
    update once per frame at a fixed 1/30, while the Player's scheduler
    (`native/moy_play/moy_tick.c`, #217) places a cart's declared rate on the host's
    clock, with catch-up, a draw divisor and a press-edge latch per logic tick.
    That is why the pacing tests live here (`tests/test_tick_model.py` and the
    btnp pins in `tests/test_import_p8.py`) and are worth keeping.

- **An attached board is a TEST RESOURCE, not a permission gate.**
  `tools/board.py ports` says which boards are on this machine, on which port,
  and who holds each; when one is there, run its suite, build, flash, push a
  cart and measure without asking first, and when none answers say so. The gate
  is a CABLE, never a person: `tools/preflight.sh` once closed with the suites
  needing "a human with them plugged in", which an agent read on 2026-09-12 as
  "an agent may not" — it told the owner on-glass was out of reach and shipped
  an input-path change unverified while four boards sat plugged in, then
  repeated the invented gate to a second session on 2026-09-20. Drive a board
  through `tools/board.py` or `P4Board(board_dir=…)`, never raw pyserial: the
  line state at open is per board and opposite (`.claude/rules/boards.md`), and
  the `on-glass` skill has the procedures.

- **A signing key is used only where it is named** (`$MOYBYTE_OTA_SIGNING_KEY`,
  `$MOYBYTE_LUA_SIGNING_KEY` or an argument; `tests/test_key_named.py`), and
  only the main session's passes and releases name those. A worker builds and
  runs its boards with `export MOYBYTE_BENCH_KEYS=~/.moybyte-bench`
  (`tools/bench_keys.py`): that image trusts the bench keys too, nothing
  skips, and no release tool takes it. With no key at all a compiled cart
  runs unsigned with `full_access` (`on_glass.wasm_build`), and a check about
  a signature or a place in the code area skips, saying so.

- **On-glass testing is ONE suite, `tests/glass`, for every board**
  (`docs/testing_2026-12.md` §4). It runs on the board `MOYBYTE_GLASS_BOARD`
  names (its `[board] ota` id) at `MOYBYTE_GLASS_PORT`, sharing one session
  in the conftest's module ORDER, leaving the board where it found it (its
  pushes taken off, its consent records given back: a check that leaves an
  App permissions switch turned fails the session, `on_glass.take_consent`); a host
  run names none and does not collect it (`tests/conftest.py`). A check says
  what it needs (`@glass.needs("wasm")`, `@glass.check("touch")`), and the
  board's capability set (`tools/board_caps.py`, read from its board.toml)
  decides: an unmet name SKIPS with "board.toml declares no `x`", so a typo
  fails `tests/test_board_caps.py` instead of skipping everywhere. A
  board's own hardware is `tests/glass/boards/test_<id>.py`, its numbers
  `tests/glass/floors/<id>.py`, and every check is mapped in
  `tests/glass_map.json` (`tests/test_glass_map.py` fails a `glass:` target
  whose needs the board lacks). The session (`on_glass.session`, over
  `P4Board`) RESETS the Waveshare and Elecrow P4s (external UART bridges)
  and ATTACHES to the others as they are. `tools/board.py pass` runs the
  suite on every board at once, the Zeros too (their checks are
  `tests/glass/test_web.py`: Improv over the cable, the browser console, the
  live socket, Get Carts' installs and the heap after each, the numbers as a
  perf record), then the pair stage (`tests/glass/test_pair.py`: a Zero's
  page plays a match against a console of the pass, the T-Deck where it is
  there, beams with it each way, and Moy Mesh over LoRa with a T-Deck).
  - **A check new to a board that fails there lands as a strict xfail**
    (`@glass.xfail_on("cores3", reason="#N: ...")`), naming its issue: never a
    skip, which would hide the day it starts to pass.
  - **A gesture test that fails on a board you have been driving is a DIRTY
    DESK before it is a regression.** The suites assume the launcher they were
    written against; a leftover menu or a scrolled shelf makes a fling land on
    a tile, and the failure reads as `['launcher', 'menu'] != launcher` from
    whichever swipe ran first. The windowed boards have a second shape: closing
    a cart with `ws.spine.exit()` pops through to the bare launcher and the DESK goes
    with it (`['launcher', 'desk', 'desktop']` → `['launcher']`, measured
    2026-09-22), and every test then reads `desk` False — six failures from one
    leftover on the attach-only Guition P4, where nothing resets the board at
    open. `P4Board.leave_cart()` reopens the desk it found for that reason, and
    `tools/board.py X desk` returns a board to where it boots. Check `state`'s
    stack and reboot before believing a failure: on 2026-09-21 that answer cost
    two investigations, one per S3 board, both of which went 18/18 and 15/15 on
    a clean desk. A tool that runs a cart owes the desk back when it is done
    (`tools/prof_sample.py` does it in a `finally`), and so does anything
    driven by hand. Give a reboot its whole boot before attaching — a suite
    started early errors every test with "did not answer `state`".
  - **A check every board can make is written once, and then EVERY board
    makes it.** Which boards run it is the capability set's, never a roster:
    audited 2026-09-09, the draw gates, the web console, the Lua-tier cart
    run, the `py` probe, the diag toggle, the heap report and the display
    underruns were each pinned on ONE board and silently unpinned on the
    others. A tier difference is read from the set inside the one check,
    never a second copy: a cart run leaves by the door its tier has (the
    fullscreen boards pin the kid-facing `cart_quit` flag; the desk boards pin
    `ws.spine.exit()`, because a run started from a desk window does not pop
    through the flag), and the draw gates' window-buffer half runs only where
    the set says `windowed`.
  - **The dev channel is ONE class** (`runtime/boot/dev_channel.py`) with one
    vocabulary, and `DevChannel.run` is the list of record: every word the
    boards answer to is a branch in it, from `state`/`tap`/`swipe` through the
    measurement switches (`diag`, `verbs`, `luaprof`, `perfcnt`, `cachecnt`, `luagc`,
    `uncap`) and the settings toggles the registry derives. A command a board
    cannot serve DECLINES. `recv` — the only one that stops reading lines and
    takes raw bytes — is the ONLY cart-push transport, so an image that predates
    it is refused by `tools/push_cart.py` rather than pushed slowly. Board
    extras arrive as a handler dict, `py` scope extras via `env`. Assertions
    read console STATE (`state` is one-line JSON), not pixels, and a poll
    asks for the fields it waits on (`state cart,stack`, `P4Board.state(keys=)`:
    the whole snapshot's line, kilobytes, is most of its round trip); `swipe` goes
    through the real pointer feed; `py` evals against the live console between
    frames. `tests/test_tools_smoke.py` holds every tool's verbs to that list.
  - **`quit` exits the DESKTOP to the REPL, not the running cart**
    (`REMOTE quit -> REPL`), after which every suite errors with "did not
    answer `state`". The recovery is a Ctrl-D soft reset — it re-runs `main.py`
    without re-enumerating USB, which is what makes it safe on an attach-only
    board — but only once `>>>` has appeared (the driver sends `\r\x03`, waits,
    then `\x04`). Sent into a desktop that has not reached the prompt, the
    Ctrl-D is SWALLOWED and the board answers nothing, Ctrl-C included; that
    wedge clears with `esptool --port <port> --after hard_reset read_mac`, which
    drives the SoC's USB-JTAG instead of the app (the port node survives, the
    open handle does not). `tools/board.py X reboot [--soft]` is both.
  - **Never put a call that blocks on FLASH inside a `pyexec` snippet.** `pyexec`
    uploads in chunks while `cmd` sends one line, so a real file write stalls the
    loop long enough for a streaming PERF line to interleave into the exchange;
    the reader then parses the fragment as a COMMAND and `int()`s its argument,
    surfacing as a `PY ERR` that names nothing that is wrong. Issue those as their
    own short `cmd`.
  - **The Waveshare P4's serial is a UART with NO flow control**: a byte that
    arrives with its stdin ring full is dropped with no error, and only a hash
    or a parse notices. Its ring is 4 KB (`tools/patch_stdin_ring.py`), which
    holds a harness line or a whole `recv` window while a heap collection
    stalls the reader, so `_write_line` writes every line in one burst on
    every board; a `[serial]` chunk or window that outgrows the ring brings the
    drops back, and `tests/test_board_toml.py` pins both under it. Its console
    is 115200 for every line; only a `recv` payload runs at `[serial]
    recv_baud`, switched and switched back inside the one command, so a test
    that talks to the board after a push talks at 115200.
    `SERIAL_LINE_MAX` must fit the harness's `pyexec` chunk lines — at the
    T-Deck's original 96 every P4 upload was silently dropped as noise.
  - **A P4's screen buffer is not a byte-exact copy of the game canvas while
    the PPA composites**: the composite is an engine DMA write read back
    through the CPU cache, and the buffer read need not hold the canvas's
    latest frame, so a pixel compare reads as a partial match. For an exact
    compare, in one `py --exec`: save `type(ws.sys_canvas)._ppa`, set it to
    None (the CPU kernel), call `ws.wm.composite_game()`, sample, restore it.
  - **A PERF line exists only under PERF DIAG** (owner call 2026-09-30: kid
    mode writes nothing periodic), so a test that reads one arms it through
    `on_glass.perf_diag`, which puts the diag and the FPS chip back after.
  - Waits and staleness: **wait for `REMOTE drag done`/`swipe done`** before the
    next command; PERF's `wmr/wmw/wms` are TAKEN per sample, `-` when their pass
    did not run in it; allow ~10s
    after a first `open projects` (cover pop-in, #155). `state`'s
    `uncap` is the RUNNING cart's; the switch the next run takes is `ws.uncap`.
  - **A test presses a button through its own source**
    (`ws.input.source('local').set_button`): a driver writes its source's whole
    mask from what it holds, so a hold injected into `kbd` or `ble` ends there.
  - **Look system-app carts up by TITLE, never folder name** — the device seeds
    from the title slug, the host copies the source folder, and that mismatch is
    what broke `AppearanceAppLayer.is_app` on device (pinned by
    `tests/test_device_seed_parity.py`).
