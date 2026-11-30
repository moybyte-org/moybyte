# #116 — Terminal: host tier-2 — real pty/VT terminal via `pyte` (real bash/ssh/vim/top)

- **State:** CLOSED
- **Labels:** build:host
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-11-11
- **Closed:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/116

## Description

Sub-issue of #114. **Depends on the terminal app foundation #115.**

## Scope (Phase 2, host only)

Turn the terminal app into a **genuine VT100/ANSI terminal** that hosts the *actual* binaries — zero reimplementation. The de-risking decision: **don't hand-roll the ANSI machinery.**

- **`pyte`** (pure-Python VT emulator) maintains the screen buffer (grid of cells + attributes: color, bold, cursor position). Host-only dependency, **not staged to firmware**.
- **`os.openpty()` + `subprocess`** spawn the child (`bash`, `ssh`, `vim`, `top`, `tmux`, …) with the pty slave as its stdio; `TERM=xterm-256color`.
- Loop: bytes from the pty master → feed `pyte` → render its cell grid with `print` (map 256/truecolor attrs down to MOY64); user keystrokes → write to pty master; window resize → `TIOCSWINSZ` via `fcntl`.

This delivers **real** `bash`/`ssh`/`scp`/`vim`/`top`/`htop`/`tmux` on the host tier for free.

## A "run in this terminal" command tier
The dispatcher (#115) grows a class of commands that exec real binaries through the pty path (host-only, cleanly "unavailable" on device).

## Stretch / follow-up
- **Web-view browser terminal**: the pty cell-grid render maps onto the existing draw-command recorder (`runtime/web_view.py`, `moy_webserver.py`) → drive a full terminal from a browser.

## Known gotchas to handle
- Resize propagation (`TIOCSWINSZ` + `SIGWINCH`) so `vim`/`top` reflow.
- Attribute mapping (xterm-256 → MOY64) and cursor rendering.
- Non-blocking master reads / render cadence vs the console frame loop.

## Done when
- `vim`, `top`, and `ssh user@host` run as the real programs inside the terminal window on the host, with correct enough rendering to use.

## Comments (1)

### nikola-j — 2026-11-11

Superseded by the 2026-11-03 design: one C shell on every tier, and the simulator and host tests run the same `moy_sh` session through ctypes (`docs/os_2026-11/system.md`). A host-only pty is not planned.
