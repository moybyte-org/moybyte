# #17 — Retire the legacy host UI superseded by the shared console

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-24
- **Updated:** 2026-06-24
- **Closed:** 2026-06-24
- **URL:** https://github.com/moybyte-org/moybyte/issues/17

## Description

The host simulator now runs the **shared** `console.py` / `editors.py` / `kid_carts.py` (via `runtime/host_app.py`), rendering the same 320x240 pixels as the device. That makes the pre-unification host UI dead code, kept alive only by its tests:

- `runtime/shell.py` (`DesktopShell`)
- `runtime/workstation.py` (`Catalog`/`Launcher`/`Workstation`)
- `runtime/engine.py` (`DesktopRuntime`)
- `runtime/api.py` (`make_api(runtime)`)
- `runtime/cartridge.py` (`Cartridge`/`Catalog`)

**Task:** remove these, migrate/retire their tests in `tests/test_v04_userland.py` onto the shared console + `host_app`, and trim `runtime/__init__.py` exports. Low-risk cleanup (kills the duplication the shared console replaced).

## Comments (1)

### nikola-j — 2026-06-24

Done. Removed runtime/{shell,workstation,engine,api,cartridge}.py (the pre-unification host UI), trimmed runtime/__init__ exports, and dropped the dead code_lines() synthesized view from the shared console. Migrated the still-relevant tests onto the shared console + kid_carts + host_app; dropped tests for behaviors that no longer exist. 101 tests pass.
