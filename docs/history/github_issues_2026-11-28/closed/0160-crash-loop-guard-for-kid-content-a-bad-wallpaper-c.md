# #160 — Crash-loop guard for kid content — a bad wallpaper cart can brick the device at boot

- **State:** CLOSED
- **Labels:** maturity:idea, area:carts, area:p4, area:tdeck, build:device
- **Author:** nikola-j
- **Created:** 2026-07-26
- **Updated:** 2026-11-15
- **Closed:** 2026-11-15
- **URL:** https://github.com/moybyte-org/moybyte/issues/160

## Description

A kid can author content that runs at boot. The crash guard strikes out a wallpaper or app that hangs or faults the board, so it cannot boot-loop; the hang watchdog and the recovery floor are in. One piece of the kid-facing surface is missing: a struck-out cart is not marked in the launcher.

**Landed:** the wallpaper guard (18215217), the panic and hang record with armed-id attribution and the hang watchdog (45b278b58), and the recovery floor (57b2cb23c).

**What's left:**
- [ ] **A broken-cart badge on the launcher's Make tab.** `ws.cart_broken(cart)` (`runtime/shell/console_spine.py`) and `app_guard.broken_ids()` answer whether the guard turned a cart off, but nothing in `runtime/` calls them outside the tests. Draw the badge from them. The cart must stay on the Make tab and editable: editing is how it gets fixed, and the kid never loses work, the cart just stops auto-running. Open: whether the strike is also visible in the Editor (a badge on the project) or only on the desk.

## Comments (3)

### nikola-j — 2026-08-20

**Half of this shipped 2026-08-19 (`3b22d5a`, Phase 8 of the UI refactor) — and
the half that shipped is not the half this issue reported.**

**What exists now: `runtime/crash_guard.py`.** A breadcrumb store in the shape
this issue asked for, keyed by an arbitrary id:

    arm(id)      -> strike++, remember id as OPEN, persist   (BEFORE the cart runs)
    frame()      -> after HEAL_FRAMES painted frames: strike = 0, OPEN = None, persist
    disabled(id) -> strikes >= STRIKES

- **Three strikes**, not PURR's five (the scope sketch's "2 is probably kinder"
  landed at 3), and `HEAL_FRAMES` is 3 — ~100 ms, deliberately small, because
  that window is where an unrelated power pull can charge a false strike.
- State lives in the existing `system.json` under `app_guard`, so it inherits
  that file's atomic write rather than growing a new sidecar.
- **Armed for `type:"app"` carts only**, in `Player.start`. Two settings writes
  per guarded open is ~800 ms of P4 flash each, and a game that always crashes
  shows the panel and is not a brick — so games are deliberately unguarded.
- The refusal is not silent: a disabled cart lands on the ordinary error panel,
  whose top bar carries EDIT/CODE, so "it is broken" and "here is how to fix it"
  are one screen. The cart stays in the picker and stays editable.
- Proven twice in `tests/test_user_apps.py`: strikes 1→2→3 and the 4th open
  refuses with the cart's own error text **absent** (the code never ran), and the
  strikes survive a reboot across three fresh workstations over one store.

**What remains — the wallpaper, which is the actual report in this issue's
title.** `wallpaper.compile()` is still unguarded: a kid's wallpaper cart runs
itself at boot, every boot, and that is the auto-run path that can brick a
device. `CrashGuard` is keyed by an arbitrary id precisely so the wallpaper can
adopt it in a few lines; the commit and `docs/ui_refactor_2026-08.md` both record
that as a deliberate tail, not an oversight.

Also still open from the scope sketch, unchanged by this:

- **The hang / native-fault case.** `CrashGuard`'s breadcrumb outlives a reset by
  construction, but nothing yet correlates `machine.reset_cause()` with a
  leftover OPEN mark, and the **task-WDT subscribe + `PANIC`** work (measure the
  worst legitimate frame on both boards first) is untouched.
- **The broken-app badge** in the launcher/picker. `ws.cart_broken(cart)` and
  `ws.app_guard.broken_ids()` exist and are tested; the badge needs a new
  corner-chrome idiom in `launcher_layer` plus a visual-identity call.
- The per-cart-vs-per-role strike question (a cart that is fine when tapped and
  fatal as a wallpaper) — which the wallpaper adoption will have to answer.

**Landing alongside this in the same push:** crash-guard **forgiveness** — the
strikes clear when the kid commits fixed code, so a repaired cart un-disables
itself without a "tap to try again" gesture. Treat the "three strikes is
permanent until X" reading above as already superseded when you read the code.

### nikola-j — 2026-10-05

The wallpaper half landed on dev in 18215217. `Wallpaper.compile` arms `ws.wallpaper_guard` before the cart's code runs, and the backdrop heals it once it has painted. After three unhealed runs the desk boots on its solid fill with a "WALLPAPER OFF" notice that names the cart.

- **Per role**: a second `CrashGuard` over the same `system.json`, under `wallpaper_guard`. A cart that is fatal as the backdrop stays playable and editable as an app, and the reverse holds too.
- **Boot cost**: a healthy wallpaper costs zero settings writes per boot. The heal records a proof (crc32 over the firmware build and the cart's source), and an arm whose proof is on record writes nothing. It pays two writes again only when the source or the firmware changes. The trade, stated in `crash_guard.py`: a proven wallpaper that starts dying with neither changed is not attributed. The proof is a software crc32 on purpose. The first hardware SHA-256 of a boot holds ~236 B of internal SRAM (measured on the Guition S3), and that tipped the wasm idle-cost guard on the P4 and Guition S3.
- **Ways back**: a code commit (`Workstation.forgive_wallpaper`, beside `forgive_app`), or picking the wallpaper again in Appearance.

Still open here: the task-WDT subscribe+PANIC, correlating `machine.reset_cause()` with a leftover OPEN mark, and the launcher's broken-cart badge.

### nikola-j — 2026-11-15

The last item landed in phase 7 of the refactor sprint (#258): ca09ee7a9 "The Make tab marks a cart the crash guard turned off". The home grid draws a broken mark on a Make-tab card from `ws.spine.cart_broken` / `broken_cart_ids` (`runtime/home/home_grid.py` `_draw_broken_badge`, wired in `runtime/shell/console_home.py`). The cart stays on the Make tab and editable. The open question (a mark in the Editor as well) was not taken up; it can come back as its own issue if wanted. Closing: the guard, the hang watchdog, the recovery floor and the mark are all in.
