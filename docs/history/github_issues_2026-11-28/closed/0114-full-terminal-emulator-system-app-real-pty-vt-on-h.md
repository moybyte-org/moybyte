# #114 — Full terminal emulator system app (real pty/VT on host + portable shell on device)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-11-11
- **Closed:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/114

## Description

## Idea

Add a **full terminal emulator** to the `.moy` console as a **first-class system app** (like Writer/Editor/Calc), not a `.moy` cart. Not a toy command parser — a real workstation terminal:

- a real command shell with a broad **Linux command set** (`ls`, `cat`, `cd`, `cp`, `mv`, `rm`, `ps`, `df`, `free`, …);
- a **Python REPL** as one of those commands (`python`);
- on the host, the **actual** `bash` / `ssh` / `scp` / `vim` / `top` / `tmux` binaries over a real pty;
- **TUI apps** — `vim`, a `top`/`htop`-style system-usage monitor you can watch while a cart runs.

**Decision: we're going full terminal.** This is a headline usability lift for the P4 desktop-workstation direction, not a deferred nice-to-have. The tier-2 pty terminal (below) is now a committed goal, not an open question.

## Target device: ESP32-P4, not the T-Deck

**The T-Deck is being sunset.** Go-forward target is the **ESP32-P4 (Waveshare 7B)** — 7″ 1024×600 desktop-tier board (#58), which *wants* a real terminal:

- **Keyboard = USB-HID** (a real external keyboard). So the T-Deck keyboard caveats (no physical `Esc`, missing `[ ] { } < > % =`, 1-byte/frame, raw-matrix mode) are **transitional stopgaps, not architecture drivers**. A real keyboard has `Esc` and every symbol — exactly what a shell and `vim` want.
- **1024×600** = a generous terminal cell grid.

## The architecture: dispatcher + two tiers

**The prompt is a shell command line, not a Python prompt.** It parses `ls -la` / `ssh user@host` / `vim file` as *commands*; Python is just the `python` command. The terminal is a **command dispatcher over a registry** — a command is a name → a handler; *how* it's implemented (pure-Python, real subprocess, native) is hidden behind the registry. This is the seam that makes both tiers composable and gives a future capability gate one place to live.

### Tier 1 — portable line-shell (runs everywhere, device included)

Command registry of pure-Python builtins over `os`/`uos` (`ls`/`cat`/`cd`/`pwd`/`rm`/`mkdir`/…), the `python` REPL command, and the Python `vi`-subset. Line-oriented in/out. **All shared code written against the MicroPython-available subset so the same module drops onto the P4 unchanged.** This is the foundation — the app shell, scrollback, input, dispatcher — and it's what runs on-device.

### Tier 2 — real pty/VT terminal (host; committed)

On the host the app becomes a **genuine VT100/ANSI terminal** hosting the *actual* binaries. The de-risking decision: **don't hand-roll the ANSI machinery.**

- **`pyte`** (mature pure-Python VT emulator) maintains the screen buffer (grid of cells + attributes: color, bold, cursor).
- **`os.openpty()` + `subprocess`** spawns the child (`bash`, `ssh`, `vim`, …) with the pty slave as its stdio; `TERM=xterm-256color`.
- Loop: bytes from the pty master → feed `pyte` → render its cell grid with `print` (map the 256/truecolor attrs down to MOY64); user keystrokes → write to the pty master; window resize → `TIOCSWINSZ` (`fcntl`).

That yields **real** `bash`/`ssh`/`scp`/`vim`/`top`/`htop`/`tmux` — they're the genuine programs, zero reimplementation. `pyte` is a pure-Python host dependency (not staged to firmware).

**Synergy:** tier 2 + the existing web-view transport = drive a full terminal from a browser; the cell-grid render maps onto the draw-command recorder.

### The honest device constraint (the one thing "full terminal" can't override)

The P4 is **MicroPython on ESP32** — no pty, no `subprocess`, no POSIX binaries. Real `ssh`/`vim` **cannot run locally on the device.** So on-device "full terminal" has two forms, and **this is the one remaining open decision**:

1. **Local portable shell only** — the tier-1 `os` line-shell + Python `vi`-subset, running on the device. Real but modest.
2. **Device as an ssh *client*** (connect-out) — it can't run vim locally, but over its WiFi it can ssh *out* to a real box where bash/vim/tmux live. This is arguably the actual "pocket workstation" killer feature (a 7″ SSH terminal into your real machines), **but it's genuine R&D** — no mature MicroPython SSH exists, so it likely means native/mbedTLS work. Committing to it as a goal is fine; it is not a free ride.

## Why an app, not a cart

A `.moy` cart's injected `make_api` namespace is locked to ~30 graphics/input/audio verbs — **no `exec`, no filesystem, only 1 keyboard byte/frame**. Too thin. A first-class app (`ws.register_app(app, text_mode=True)`) is ordinary runtime Python: full keyboard, filesystem, imports, window chrome, taskbar title, theme tokens, P4/web-window reflow.

## Feasibility — the building blocks already exist

- **App template**: **Calc** (`runtime/calc_app.py` + `system_carts/calc.moy`, contract `docs/app_api_v1.md`); **Writer** (`runtime/writer_app.py`) is the `text_mode=True` typing precedent.
- **Full-keyboard text entry**: reuse `CodeEditor` (`runtime/editors.py`) — `.key(code)` handles printable ASCII, backspace, enter, tab; Writer wires it to `inp.last_key` in ~5 lines.
- **Text rendering**: `print(s, x, y, c)` = arbitrary pixel positioning; generous cell grid on 1024×600; reflows per window via the responsive layout.
- **`exec`/`compile` at runtime**: present on host AND device — the runtime already runs every cart with them (`runtime/player.py`, device `moy_runtime.py`). `moybyte_cli/portable.py`'s "no eval/exec/open" list is a **static lint for kids' shared carts, never a runtime sandbox** (not invoked from `runtime/`).

## ⚠️ Access / sandboxing

Fully open today — `exec` + filesystem ungated — which is why it's easy now, and will **probably get gated later** (a kid-facing shell with `exec` + fs + `ssh` is a lot of power). The dispatcher's **curated command registry + curated REPL globals** are the seam a future gate slots into.

## Phased scope

- **Phase 1 — host, tier-1 foundation:** `terminal_app.py` (cloned from `calc_app.py`/`writer_app.py`) — scrollback ring + input line (via `CodeEditor`), command dispatcher + registry, `os`-based builtins, `python` REPL command. Shared code against the MicroPython subset. ~app-sized.
- **Phase 2 — host, tier-2 real terminal:** `pyte` + `os.openpty` + `subprocess`; render the cell grid; real `bash`/`ssh`/`vim`/`top`. This is the "full terminal" payoff.
- **Phase 3 — device (P4/MicroPython):** tier-1 shell + Python `vi`-subset on-glass; broaden the portable command set. Decide the on-device fork (local-only vs ssh-client-out).
- **Phase 4 — device ssh client (R&D, if chosen):** native/mbedTLS SSH so the P4 is a pocket ssh terminal.
- **Cross-cutting:** the capability gate; web-view terminal (tier-2 over the browser transport).

> This has grown from "an app" into a multi-phase project — worth considering a tracking/epic split (Phase 1 + `vi`-subset + tier-2 + ssh-client as sub-issues) once we start.

## `vim`

- **Portable `vi`-subset (tier 1):** modal NORMAL/INSERT/COMMAND state machine over `CodeEditor` (already does insert/newline/backspace/move/scroll — `hjkl`/`i`/`a`/`o`/`x`/`dd`/`:w`/`:q` route to existing verbs, no new buffer engine). Pure Python + `os`, drops onto the device. Scope NORMAL/INSERT + `:w`/`:q`/`:wq` first; visual/registers/search/`.`-repeat further stretch.
- **Real `vim` (tier 2):** the actual binary over the pty — host-only, arrives free with Phase 2.
- **Keyboard:** on the P4's USB-HID keyboard `<Esc>` and `:` symbols are just real keys. T-Deck (retiring) would need the `Esc` mapping + code-editor symbol palette — stopgap only.

### Wiring checklist (`docs/app_api_v1.md`)
1. `runtime/terminal_app.py` (Layer) + `system_carts/terminal.moy` (identity cart: manifest marker permission + fallback `main.py`).
2. `ws.register_app(...)` in console's app block (one line, `text_mode=True`).
3. Staging: both firmware `build.sh` module lists; `host_app` bare-name alias.
4. `tools/gen_device_carts.py` `CART_ORDER` + parity map in `tests/test_device_seed_parity.py`.
5. Tests (see `tests/test_app_api.py` for the Calc set).

### Key file references
- Why a cart is too thin: `runtime/host_app.py` (`make_api`)
- App template + contract: `runtime/calc_app.py`, `runtime/writer_app.py`, `docs/app_api_v1.md`
- Text-entry widget to reuse: `runtime/editors.py` (`CodeEditor.key`)
- Registration: `runtime/console.py` (`register_app`)
- Runtime exec: `runtime/player.py` (host), device `moy_runtime.py`
- Web-view transport (browser terminal synergy): `firmware/lilygo_t_deck_plus_micropython/modules/moy_webserver.py`, `runtime/web_view.py`
- Target board bring-up + constraints: `firmware/esp32_p4_wifi6_touch_lcd_7b/` (#58)
- The lint (not a sandbox): `moybyte_cli/portable.py`

## Comments (3)

### nikola-j — 2026-07-23

## Prior-art research: ssh / vim / top on ESP32 + host VT

Findings that shape the device tier and de-risk the sub-issues. **Headline: `top` and `vim` on-device are nearly free (working reference libs exist); host tier is production-ready today via `pyte`; on-device ssh is confirmed as a native-C-module job, not portable Python. No fantasy console has a real terminal — this is novel positioning.**

### Host tier (#116) — `pyte` confirmed as the right core
- **pyte** (https://github.com/selectel/pyte, docs https://pyte.readthedocs.io/) — pure-Python, production-grade VT100/VTxxx emulator. `stream.feed(bytes)` → 2D cell grid `Screen.buffer[row][col]` (`Char` with `data`/`fg`/`bg`/`bold`/`reverse`/…). Use `HistoryScreen` for scrollback; render the grid to our indexed canvas. Canonical `os.openpty()` + `subprocess` + pyte walkthrough: https://cefboud.com/posts/terminals-pty-tty-pyte/. Embedded-widget reference: https://github.com/scottpeterman/tkwinterm.
- **Gotchas:** (1) resize needs BOTH `screen.resize()` AND the pty `TIOCSWINSZ` ioctl (`fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))`) or vim/top draw at a stale 80×24 (https://github.com/manaflow-ai/cmux/issues/2588). (2) 256/truecolor attrs → nearest MOY64 index; reverse-video/default-color are the fiddly bits. (3) pyte is per-byte pure-Python — batch reads and re-render only `screen.dirty` lines, don't repaint the whole grid each frame.
- Real `ssh`/`vim`/`top` just run inside this pty; the OS OpenSSH does all crypto → **zero SSH R&D on host.**

### Device `top` (#118) — EASIEST; a reference impl already exists
- **`esp32.idf_task_info()`** (mainline MicroPython ~v1.24+, https://docs.micropython.org/en/latest/library/esp32.html) returns `(total_runtime, [tasks])`, each task `(id, name, state, priority, runtime, stack_high_water_mark, core_id)` — the FreeRTOS task table `top` needs. Requires the P4 build to set `CONFIG_FREERTOS_USE_TRACE_FACILITY=y` (+ `GENERATE_RUN_TIME_STATS`, `VTASKLIST_INCLUDE_COREID`) — we control the build.
- **utop** (in `micropython-lib`, https://github.com/micropython/micropython-lib) — a live `top`-style renderer already built on `idf_task_info()`. **Basically "top for MicroPython, already written"** — wrap its data source, draw on our canvas. Plus `gc.mem_free/alloc`, `micropython.mem_info()`, `esp32.mcu_temperature()`, `machine.freq()`. **Low risk.**

### Device `vim` (#117) — adopt `pye`, don't hand-roll
- **pye / Micropython-Editor** (Robert Hammelrath, https://github.com/robert-hh/Micropython-Editor) — THE mature on-device MicroPython full-screen editor (ESP32/RP2040/etc.). Pure MicroPython, VT100-driven so it **drops into our pty/VT terminal unchanged**, and ships a `pye_lcd.py` LCD-direct variant. Has find/replace, goto, undo/redo, block indent/comment, multi-file. Ancestor is `pfalcon/pyedit` (~500-line VT100 editor) if we want a minimal base. **This reshapes #117: vendor/lift pye rather than build a vi from scratch.** (It's also the gentle "nano-like" default editor — a modal vi can be layered on later.)
- **pyvim** (https://github.com/prompt-toolkit/pyvim) — real Vim clone but depends on prompt_toolkit+Pygments → **CPython/host-only**, irrelevant to device.

### Device `ssh` (#119) — confirmed: native C module, genuine R&D (but proven)
- **No SSH in mainline MicroPython** and **no pure-Python SSH is feasible** (DH/curve25519 + AES + HMAC too heavy interpreted); the community ask went unanswered (https://github.com/orgs/micropython/discussions/14240). Even plain TLS is finicky on ESP32 (https://github.com/micropython/micropython/issues/5808).
- **It works only as vendored native C** — same pattern as our `moy_lua`/`moy_gfx`/`moy_sd`:
  - **PocketSSH** (https://github.com/0015/PocketSSH) — **a portable SSH terminal on the LilyGO T-Deck Plus, our exact original board.** ESP-IDF 5.5 + LVGL9 + **libssh2** (`skuodi__libssh2_esp`), VT100/PTY 80×24, password + SD-stored RSA-key auth, v1.2.0 (Feb 2026). **Most relevant single project.** Its README documents that **screen-heavy TUIs like `htop` are the weak spot** — a direct redraw-perf warning for our device tier. Overview: https://www.hackster.io/news/a-pocket-sized-terminal-b028df7d38bd
  - **LibSSH-ESP32** (https://github.com/ewpa/LibSSH-ESP32) — maintained (libssh 0.11.4, 2026) FreeRTOS port, client+server+SCP. The old **LoBo** MicroPython fork (https://github.com/loboris/MicroPython_ESP32_psRAM_LoBo/wiki/ssh) proved libssh2+mbedTLS-as-a-C-module SSH under MicroPython — but is abandoned (2018).
- **Also needs a device-side VT parser** (pyte is too allocation-hungry to run as-is on the P4) — reimplement a subset of pyte's state machine in MicroPython, or lift PocketSSH's hand-rolled VT100. Coordinate with #118/#116.
- **Verdict:** budget #119 as a **libssh2 native-module bring-up + a lean device VT**, not a Python feature. Proven possible (PocketSSH on our own board class), always C, always PSRAM, full-screen-TUI redraw is the known pain.

### Positioning
PICO-8/TIC-80/Picotron ship **Lua REPL / cart-management shells, not real POSIX terminals** hosting ssh/vim/top (https://www.lexaloffle.com/pico-8.php?page=manual, https://handwiki.org/wiki/Software:TIC-80). A real VT terminal system app is a **genuine differentiator with no cart-format prior art to copy.** The directly-relevant prior art is the ESP32 handheld SSH terminals (PocketSSH on the T-Deck; M5Cardputer clients https://github.com/fernandofatech/M5Cardputer-SSHClient) — all C/Arduino, all libssh/libssh2, all citing heavy-TUI redraw as the limit.

### Net effect on the sub-issues
- **#118 top** and **#117 vim** drop from "reimplement" to "adopt utop / adopt pye" — low risk.
- **#116 host** is production-ready today (pyte + openpty + real binaries).
- **#119 ssh** stays the hard one, now with a concrete path (vendor libssh2, à la PocketSSH) and a concrete warning (heavy-TUI redraw over the link).

---
_Generated by [Claude Code](https://claude.ai/code)_

### nikola-j — 2026-11-03

**The wiring notes above predate the 2026-11 runtime/ refactor; the files now live at:**
- `runtime/calc_app.py` → `runtime/apps/calc_app.py`
- `runtime/editors.py` (`CodeEditor`) → `runtime/editors/editors_code.py`
- `runtime/console.py` (`register_app`) → `runtime/shell/console_spine.py`
- `runtime/player.py` → `runtime/run/player.py`
- `runtime/host_app.py` (`make_api`) → `runtime/run/cart_api.py`
- `moy_webserver.py` / `runtime/web_view.py` → `device/moy_webhost.py`
- a terminal app would live under `runtime/apps/`

**The design changed too:** the shell is now a C shell with bash syntax (`docs/os_2026-11/system.md`), with `TextConsole` as its on-screen renderer; commands are processes of kind `command`. Phase 3 of #246.

### nikola-j — 2026-11-11

Landed as the C shell (`native/moy_sh`, dash-derived) with the Terminal app, SSH, SFTP and the web terminal (#246 P3.1). #115, #117, #118 and #121 are done, #116 and #120 are superseded, and #119 (SSH client) stands on its own.
