# #115 — Terminal: app foundation — dispatcher shell, scrollback, input, os builtins, `python` REPL

- **State:** CLOSED
- **Labels:** build:host
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-11-11
- **Closed:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/115

## Description

Sub-issue of the full-terminal epic #114. **This is the base every other terminal sub-issue depends on.**

## Scope (Phase 1, host, tier-1 portable line-shell)

The first-class system app + the portable command core, built on the app API (`docs/app_api_v1.md`), cloned from `runtime/calc_app.py` / `runtime/writer_app.py`.

- **The app Layer**: `runtime/terminal_app.py` (id/domain/TITLE, responsive `*Layout`, `open`/`relayout`/`is_app`, `draw`/`handle_input`/`handle_pointer`) + `system_carts/terminal.moy` identity cart (manifest marker permission + fallback `main.py`). Register with `ws.register_app(..., text_mode=True)`.
- **Terminal surface**: scrollback ring buffer + a current input line (reuse `CodeEditor` from `runtime/editors.py` for line editing), rendered with `print` on a cell grid; reflows per window.
- **Command dispatcher + registry**: the prompt is a **shell command line, not a Python prompt**. Parse `cmd arg…`; a command is a name → handler. This registry is the seam tier-2 and the capability gate hang off.
- **Portable `os` builtins**: `ls`/`cat`/`cd`/`pwd`/`rm`/`mkdir`/`echo`/`cp`/`mv`/… over `os`/`uos`, written against the **MicroPython-available subset** so the module drops onto the P4 unchanged (no `subprocess`, no CPython-only APIs in shared code).
- **`python` command**: drops into a curated Python REPL (compile/exec a line, exceptions into scrollback). Curated globals from day one (the future-gate seam).

## Wiring (from `docs/app_api_v1.md`)
1. `runtime/terminal_app.py` + `system_carts/terminal.moy`.
2. `ws.register_app(...)` in console's app block.
3. Staging: both firmware `build.sh` module lists; `host_app` bare-name alias.
4. `tools/gen_device_carts.py` `CART_ORDER` + parity map in `tests/test_device_seed_parity.py`.
5. Tests (see `tests/test_app_api.py` for the Calc set).

## Done when
- Terminal opens from the launcher, takes keyboard input, runs the `os` builtins + `python` REPL, scrolls back, reflows to a window. Host + P4-portable (no host-only APIs in shared code).

## Comments (2)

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

Landed: the Terminal is a system app over the C shell, with POSIX-style builtins, a `python` REPL, history and completion, on every tier (526eaefc0).
