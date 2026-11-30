# #14 — On-device: editing a cart can corrupt the SD / hang the launcher, and there is no error reporting

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-24
- **Updated:** 2026-06-25
- **Closed:** 2026-06-25
- **URL:** https://github.com/moybyte-org/moybyte/issues/14

## Description

## Report (from on-device testing)

Editing a cart in the on-device code editor can leave it in a **bad state** (e.g.
invalid Python). After that — on **save**, and possibly **even without saving** —
the **desktop launcher hangs** (gray screen). The launcher hang and the corruption
look like they may be the **same underlying issue**. There is also **no error
reporting on the device**: a broken cart just fails silently.

## Analysis / hypotheses

- **No error surface.** `Workstation._start()` (shared `console.py`) catches cart
  exceptions and `print()`s them, but the `run_desktop` native loop **starves USB**
  (documented constraint), so nothing reaches serial and nothing is drawn on screen.
  A cart that fails to exec (SyntaxError) or raises in `_update`/`_draw` therefore
  fails invisibly.
- **Unsafe save.** `kid_carts.save_code`/`save_sprites` write `main.py`/`sprites.kgfx`
  in place over the shared SPI bus (`with_sd_live`). A partial/interrupted write can
  leave the `.kcart` corrupt (bad `manifest.json` / `main.py`).
- **Boot hang.** On next boot `_prefetch_carts` -> `kid_carts.scan/load` reads carts
  before display init. A corrupt cart *should* be skipped (`load` returns None), but a
  bad SD/bus state can hang the next panel flush (the documented "gray screen, dead
  USB" failure mode), which matches the reported launcher hang.

## Proposed work

1. **On-device error reporting** — draw a friendly error panel on the canvas (mirror
   the host `engine._draw_error`) when a cart fails to start or raises, so you see
   *what went wrong* without serial. Keep the editor reachable to fix it.
2. **Safe save** — write to a temp file + atomic rename; optionally `compile()` the
   source first and refuse/flag a save that won't parse, and/or keep a `.bak`.
3. **Resilient boot** — confirm `scan`/`load` skip corrupt carts without hanging;
   harden the SD prefetch so one bad cart cannot brick boot; consider a recovery/safe
   path that still boots the launcher when a cart is unreadable.
4. **Repro + root-cause the hang** — determine whether it is the SD/bus state or an
   uncaught exception, since that decides whether (1)+(2) fully fix it.

Found while building the on-device code editor (#3). Related: the SD / shared-SPI
constraints documented in CLAUDE.md.

## Comments (1)

### nikola-j — 2026-06-25

Software hardening done on the `fleet-integration` branch (not yet merged). Items 1–3 are complete; **item 4 needs the physical T-Deck, so leaving this open for that.**

**Done:**
1. **On-device error reporting** — a friendly error panel paints on the canvas when a cart fails to start or raises in `_update`/`_draw`, and the editor stays reachable to fix it. Review hardened this so *no* cart exception can escape the loop (including a cart whose exception `__str__` itself raises, which previously propagated → silent device hang).
2. **Safe save** — `save_code`/`save_sprites`/`save_config`/`save_shared_sheet` are atomic (temp file + rename), `compile()`-gated (a save that won't parse is refused, leaving the good file intact), keep a `.bak`, and are **crash-recoverable** — `load()` restores from `.bak` if a write was interrupted. Review fixed a FAT rename-fallback that could previously delete the original with no backup.
3. **Resilient scan/load** — corrupt carts (bad manifest/main.py) are skipped without throwing, so one bad cart can't break the gallery or boot.

**Remaining (hardware-only, keeping this issue open):**
4. Reproduce + root-cause the SD/SPI **bus-sharing hang** (the "gray screen / dead USB" failure mode documented in CLAUDE.md). None of the above touched the native `kc_sd`/bus logic; the software hardening prevents the *silent* failure and corruption-on-save, but the bus-state hang itself still needs on-device diagnosis.

Covered by `tests/test_safe_edit.py`.
