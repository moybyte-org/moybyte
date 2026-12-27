"""The one on-glass suite: every board, every check its board.toml admits
(docs/testing_2026-12.md section 4).

    MOYBYTE_GLASS_BOARD=tdeck MOYBYTE_GLASS_PORT=$(tools/board.py tdeck port) \\
        .venv/bin/python -m pytest tests/glass

`tools/board.py pass` sets both for each board. The board is named by its
`[board] ota` id, and its capability set is `tools/board_caps.py`'s, read
from its board.toml: a check says what it needs (`needs`) and the conftest
skips it where the set lacks a name, saying which. A board's own hardware
that has no generic shape is `boards/test_<id>.py`, collected only for that
board. The per-board numbers the checks hold a board to are
`floors/<id>.py`.

The pair stage runs `test_pair.py` alone, on a board with a second one
beside it (MOYBYTE_GLASS_PEER, its id, and MOYBYTE_GLASS_PEER_PORT): a
check of both says what the peer needs too (`peer_needs`).

A check that fails on a board that never ran it before lands as a strict
xfail naming its issue (`xfail_on`), never as a skip.

The chaos stage runs the checks marked `chaos` alone, with the PSRAM
ledger's chaos lever thrown (MOYBYTE_GLASS_CHAOS, `drop` or `refuse`: the
dev channel's `chaos` word, native/moy_kernel/memory_budget.md §4.3), on a
board whose set has `caches`: the board pass's stage after the suite.

The soak (`test_soak.py`, #389) runs only where MOYBYTE_GLASS_SOAK names
its rounds (`tools/board.py BOARD soak`): a session's long life on a board
just booted, every heap's room held to its after-boot reading.
"""

import importlib
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

import board_caps  # noqa: E402

BOARD = os.environ.get("MOYBYTE_GLASS_BOARD") or None
PORT = os.environ.get("MOYBYTE_GLASS_PORT") or None
PEER = os.environ.get("MOYBYTE_GLASS_PEER") or None
PEER_PORT = os.environ.get("MOYBYTE_GLASS_PEER_PORT") or None
CHAOS = os.environ.get("MOYBYTE_GLASS_CHAOS") or None
SOAK = int(os.environ.get("MOYBYTE_GLASS_SOAK") or 0)

DIRS = board_caps.board_dirs()
BOARD_DIR = Path(DIRS[BOARD]) if BOARD in DIRS else None
PEER_DIR = Path(DIRS[PEER]) if PEER in DIRS else None
CAPS = board_caps.caps(BOARD_DIR) if BOARD_DIR else frozenset()
PEER_CAPS = board_caps.caps(PEER_DIR) if PEER_DIR else frozenset()
FACTS = board_caps.facts(BOARD_DIR) if BOARD_DIR else {}


def needs(*names):
    """The check runs where the board's set holds every name."""
    return pytest.mark.needs(*names)


def peer_needs(*names):
    """A pair check runs where the peer's set holds every name too."""
    return pytest.mark.peer_needs(*names)


def check(name):
    """The check is the generic one a `[[hardware.resource]]` row names
    (`check = "<name>"`): it runs on every board with such a row."""
    return pytest.mark.check(name)


# A check the chaos stage runs too: it drives the shell's caches (a modal, a
# drag, an app's open and close, the covers, Paint) and asserts what the
# person sees or the heap holds, never how often a cache was built.
chaos = pytest.mark.chaos


def xfail_on(*boards, reason):
    """A check that fails on `boards`, which never ran it before: a strict
    xfail there, `reason` naming its issue. It passes there the day the
    failure is fixed, and then the strict xfail fails, which is the cue to
    drop the board from the list."""
    return pytest.mark.xfail_on(*boards, reason=reason)


def has(name):
    return name in CAPS


def arm(board):
    """What the session sets on a desk as it boots (conftest's `board`, and
    `reboot` below): a P4 runs under PERF DIAG, a console
    records who makes each block of internal SRAM (test_split.py), and the
    chaos stage's lever is thrown (a boot puts it off)."""
    if has("esp32p4"):
        board.cmd("diag 1")
    if has("console") and has("caches"):
        line = board.cmd("heapwalk who", wait_for="REMOTE heapwalk who", timeout=20)
        assert line and line.endswith(" 1"), (
            "the image keeps no record of its internal blocks: %r" % (line,))
    if CHAOS:
        line = board.cmd("chaos %s" % CHAOS, wait_for="CHAOS ")
        assert line and line.startswith("CHAOS %s" % CHAOS), (
            "the board did not throw the chaos lever: %r" % (line,))


def vm_since(name):
    """The expression for the first check this VM saw, which is `name` where
    none said its own: kept on the console, which goes with the VM, so a boot
    and a VM stop both start it again (conftest's `left_as_found` says each
    check's)."""
    return ("(getattr(ws, '_zsince', None) or setattr(ws, '_zsince', %r) or ws._zsince)" % name)


# The kernel's crash record gone from NVS, for the next boot to have none: what a
# check that crashed its console on purpose leaves, or the next suite says the
# board crashed.
NO_CRASH = """
import esp32
try:
    _n = esp32.NVS('moy_kernel')
    _n.erase_key('crash')
    _n.commit()
except OSError:
    pass
"""


def reboot(board, by=None, **how):
    """The session's board booted again and armed: the one way a check boots
    it (tests/test_on_glass_fixture.py holds the suite to it). `by`: the
    expression on the console that restarts it, in place of a reset; `how`,
    on_glass.reboot's own words for one that does more than start again."""
    import on_glass
    on_glass.reboot(board, BOARD_DIR, by, **how)
    arm(board)


def fact(check_name, name, default=None):
    """A fact the board's row gives its check (`check_<name>` beside
    `check = "<check_name>"`)."""
    return FACTS.get(check_name, {}).get(name, default)


def rotated(board):
    """Whether the compositor turns the picture onto the panel, this start's
    way up (board.toml [panel] orientations)."""
    return board.pyval("bool(getattr(comp, 'rotated', False))", strict=True)


def floor(name, default=None):
    """The board's number `name` from `floors/<id>.py`, or `default` where
    the board has none."""
    if not BOARD:
        return default
    try:
        mod = importlib.import_module("glass.floors." + BOARD)
    except ModuleNotFoundError:
        return default
    return getattr(mod, name, default)
