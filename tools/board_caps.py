#!/usr/bin/env python3
"""A board's capabilities: what its on-glass suite may ask of it, read from
what the board already declares (docs/testing_2026-12.md section 4).

The suite (`tests/glass/`) is one, for every board. A check names what it
needs (`@glass.needs("wasm", "sd")`) and runs on every board whose set holds
those names; a board whose set lacks one skips it with the reason "board.toml
declares no `sd`". There is no roster of which board runs what: a new board
has a set the day its board.toml lands.

The names, and where each comes from:

    handheld, desktop, headless   `[board] tier`
    console                       a handheld or desktop tier (the dev channel)
    fullscreen, windowed          the handheld tier, the desktop tier
    caches                        a console tier: its shell keeps caches in the
                                  PSRAM ledger (native/moy_kernel/memory_budget.md
                                  §4.3), which the pass's chaos stage drops
                                  and refuses
    esp32s3, esp32p4, esp32c3     `[board] chip`
    wasm, elf, lua, sd, ppa, ...  each shared native module the board compiles
                                  in (`board_config.native_modules`), less its
                                  `moy_` prefix
    spi2, gpio, radio, ...        each `[[hardware.resource]]` row the OS or a
                                  class drives or leases (a `never` row is pads
                                  nothing touches), by its name
    lease:<row>                   each row a process may lease (`class =
                                  "lease"`), by its name
    http, ble, battery, ...       each device API a `class` row serves
    check:<name>                  each generic check a row names (`check`)
    web_addon, web_online         `[web] console`, on a board with a `[web]`
                                  table or a console tier
    roster_cut                    `[roster] image` other than "all"
    code_area                     `[store] code_floor_kib`: a new store keeps a code
                                  area (native/moy_store/code_area.md)
    attach_only, resettable       `[serial] attach_only`
    radio_rests                   `[net] radio_rest_ms`: a request's radio stays
                                  joined after it (moy_lease.h's THE REST)
    turns                         `[panel] orientations`: Settings turns the screen
    flips                         `[panel] flips`: ...and stands it the other way up
    vm_stop, timed_lanes          a lever the board's mpconfigboard.h defines
                                  (DEFINES): the kernel's VM stop for a run
                                  (native/moy_play/moy_play_stop.c), a wasm
                                  cart's timed lanes
                                  (native/moy_wasm/moy_wasm_session.h); a
                                  board without one: ABSENCE

A row's `check` names the generic check that covers it, with the facts the
check needs as `check_<fact>` keys (a canvas size, a count). `check = "own"`
says the board's own module (`tests/glass/boards/<id>.py`) holds its checks;
`check = "none"` says no check reaches it, and `check_why` says why. A
`never` row needs none. `tests/test_board_caps.py` holds every row to that.

    python3 tools/board_caps.py tdeck       the T-Deck's set
    python3 tools/board_caps.py --all       every board's
"""

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import board_config  # noqa: E402

TIERS = ("handheld", "desktop", "headless")
CHIPS = ("esp32s3", "esp32p4", "esp32c3")

# The generic checks a `[[hardware.resource]]` row may name, and what each
# reads. Every name but "own" and "none" is a test in tests/glass marked
# `@glass.check(name)`, which runs on every board with a row naming it.
CHECKS = {
    "panel": "the system canvas is the declared glass (check_canvas: [w, h]; "
             "check_rotated: the angle its picture is turned onto the "
             "glass, check_rotated_turned: a screen Settings turned's; "
             "check_viewport, check_viewport_turned: the game's place over the "
             "touch pad)",
    "card": "the cart store is the card when one is mounted",
    "touch": "the pointer's controller answers, at the declared size "
             "(check_size: [w, h])",
    "backlight": "the idle ladder turns the light off and the next input on again",
    "battery": "the bar's battery reads a level or none, never out of range",
    "mic": "the kernel's mic driver reads samples at its rate",
    "leds": "the leds device API: a process holds the LEDs, lights them and "
            "its end turns them dark (check_count: how many)",
    "radio": "the WiFi status reads, and BLE stops and starts again",
    "lora": "Moy Mesh's service reaches the radio",
    "lease": "a lease hands its pins or unit to one process and takes them back",
    "own": "the board's own module, tests/glass/boards/<id>.py",
    "none": "no check reaches it (check_why says why)",
}

FACT_PREFIX = "check_"

# The capabilities a board's mpconfigboard.h define gives (set and not 0).
DEFINES = {"vm_stop": "MOY_VM_STOP", "timed_lanes": "MOY_WASM_TIMED_LANES"}


def _checks_of(row):
    c = row.get("check")
    if c is None:
        return ()
    return (c,) if isinstance(c, str) else tuple(c)


def rows(board_dir):
    """The board's `[[hardware.resource]]` rows, checked
    (`board_config.hardware`); () for a target with no table."""
    hw = board_config.hardware(board_dir)
    return hw[2] if hw else []


def checks(board_dir):
    """[(row name, check name, {fact: value})] for every check a row names."""
    out = []
    for r in rows(board_dir):
        facts = {k[len(FACT_PREFIX):]: v for k, v in r.items()
                 if k.startswith(FACT_PREFIX)}
        for c in _checks_of(r):
            out.append((r["name"], c, facts))
    return out


def facts(board_dir):
    """{check name: {fact: value}}, the facts every row naming that check
    gives, merged (a later row's fact wins)."""
    out = {}
    for _row, c, f in checks(board_dir):
        out.setdefault(c, {}).update(f)
    return out


def _define(board_dir, name):
    """The value of `#define <name> (<v>)` in the board's mpconfigboard.h,
    or None where the board does not define it."""
    for h in sorted(Path(board_dir).glob("boards/*/mpconfigboard.h")):
        m = re.search(r"^#define\s+%s\s+\(?(\w+)\)?" % name,
                      h.read_text(encoding="utf-8"), re.M)
        if m:
            return m.group(1)
    return None


def caps(board_dir):
    """The board's capability set (a frozenset of names, the module header's
    table)."""
    cfg = board_config.load(board_dir)
    b = cfg.get("board", {})
    out = set()
    tier, chip = b.get("tier"), b.get("chip")
    if tier:
        out.add(tier)
    if tier in ("handheld", "desktop"):
        out.add("console")
        out.add("caches")
        out.add("fullscreen" if tier == "handheld" else "windowed")
    if chip:
        out.add(chip)
    out.update(m[4:] if m.startswith("moy_") else m
               for m in board_config.native_modules(board_dir))
    for r in rows(board_dir):
        if r["class"] == "never":
            continue
        out.add(r["name"])
        if r["class"] == "lease":
            out.add("lease:" + r["name"])
        out.update(r["api"])
        out.update("check:" + c for c in _checks_of(r) if c not in ("none",))
    if "web" in cfg or "console" in out:
        out.add("web_" + board_config.web_console(board_dir))
    if board_config.roster_only(board_dir):
        out.add("roster_cut")
    if board_config.code_area(board_dir):
        out.add("code_area")
    if cfg.get("net", {}).get("radio_rest_ms"):
        out.add("radio_rests")
    if board_config.orientations(board_dir):
        out.add("turns")
    if board_config.flips(board_dir):
        out.add("flips")
    out.add("attach_only" if cfg.get("serial", {}).get("attach_only") else "resettable")
    out.update(cap for cap, name in DEFINES.items()
               if _define(board_dir, name) not in (None, "0"))
    return frozenset(out)


def board_dirs(root=ROOT):
    """{ota id: board dir} for every flashable board in the tree."""
    import p4_autotest
    return p4_autotest.board_dirs(root)


def vocabulary(root=ROOT):
    """Every name some board's set holds: what a `@needs` may ask for."""
    out = set()
    for d in board_dirs(root).values():
        out |= caps(d)
    return frozenset(out)


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="tools/board_caps.py",
                                 description="Each board's capability set.")
    ap.add_argument("boards", nargs="*", help="board ids (the [board] ota id)")
    ap.add_argument("--all", action="store_true", help="every board")
    a = ap.parse_args(argv)
    dirs = board_dirs()
    names = sorted(dirs) if a.all else a.boards
    if not names:
        ap.error("which boards? (or --all)")
    for n in names:
        if n not in dirs:
            ap.error("no board %r -- one of %s" % (n, ", ".join(sorted(dirs))))
        print("%s: %s" % (n, " ".join(sorted(caps(dirs[n])))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
