"""The installer's screens, rendered on the host from its own screen code
(tools/installer_screens.py over native/moy_installer/app/main/
installer_screen.c and native/moy_gfx's moy_splash): every screen it shows,
at every installer board's geometry, fits the glass."""

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import installer_screens as scr  # noqa: E402


def _lib(geom):
    lib = scr.library(geom)
    if lib is None:
        pytest.skip("no C compiler")
    return lib


def test_every_screen_show_is_rendered():
    """Each `screen_show` in installer_main.c shows a literal the tool reads,
    the install's stage (`WHAT`) or a line it composes (`line`: "Making
    room" and a network's reason), so no screen escapes the render."""
    main = (scr.MAIN / "installer_main.c").read_text()
    words = {s for s, _ in scr.statuses()}
    for m in re.finditer(r"screen_show\(([^;]*)\);", main):
        arg = m.group(1)
        lits = [s.replace("\\n", "\n") for s in re.findall(r'"([^"]+)"', arg)]
        if lits:
            assert set(lits) <= words, arg
        else:
            assert arg.split(",")[0].strip() in ("line", "WHAT[stage]"), arg
    assert "Making room 50%" in words
    assert any(s.startswith("\0") for s in words)


@pytest.mark.parametrize("board", sorted(set(scr.with_screen()) | {"tdeck", "cores3"}))
def test_every_screen_fits_the_glass(board):
    geom = scr.geometry(board)
    lib = _lib(geom)
    bad = []
    for status, permille in scr.statuses():
        words = scr.line(lib, status)
        rows, fails = scr.render(lib, geom, words, permille)
        if fails or scr.clipped(rows):
            bad.append(words)
    assert not bad


def test_a_turned_panel_shows_the_same_picture():
    """The Guition P4's portrait glass turned back is the landscape picture."""
    w, h, rot, swap = scr.geometry("guition_p4")
    assert rot in (90, 270)
    turned, flat = _lib((w, h, rot, swap)), _lib((w, h, 0, swap))
    a, _ = scr.render(turned, (w, h, rot, swap), "Installing the update", 500)
    b, _ = scr.render(flat, (w, h, 0, swap), "Installing the update", 500)
    assert a == b


def _ink_rows(rows):
    bg = rows[0][0]
    return [y for y, r in enumerate(rows) if r.count(bg) != len(r)]


def _bands(ys):
    out = []
    for y in ys:
        if out and y == out[-1][1] + 1:
            out[-1][1] = y
        else:
            out.append([y, y])
    return out


def test_a_long_status_breaks_onto_lines():
    """The splash breaks a status at a newline, and one wider than the
    glass at its spaces: the network's reason and what else installs are two
    lines on a handheld, where one line would have run off both edges."""
    geom = scr.geometry("tdeck")
    lib = _lib(geom)
    one, _ = scr.render(lib, geom, "Starting", -1)
    words = scr.line(lib, "\0the saved network did not take its password")
    assert words == "The saved network did not take its password\nUse a card or a cable"
    two, _ = scr.render(lib, geom, words, -1)
    assert len(_bands(_ink_rows(two))) == len(_bands(_ink_rows(one))) + 1
    long = "a b c d e f g h i j k l m n o p q r s t u v w x y z " * 2
    rows, fails = scr.render(lib, geom, long.strip(), -1)
    assert not fails and not scr.clipped(rows)


@pytest.mark.parametrize("board", sorted(set(scr.with_screen()) | {"tdeck", "cores3"}))
def test_the_picture_stands_still_between_screens(board):
    """Moy and the wordmark sit on the same rows on every screen of a board,
    with the track or without, on one status line or three: the picture
    never jumps as the installer moves from one state to the next."""
    geom = scr.geometry(board)
    lib = _lib(geom)
    bare, _ = scr.render(lib, geom, "", -1)
    last = _ink_rows(bare)[-1]           # the wordmark's lowest row
    for status, permille in scr.statuses():
        rows, _ = scr.render(lib, geom, scr.line(lib, status), permille)
        assert rows[:last + 1] == bare[:last + 1], (status, permille)


def test_the_tool_writes_a_png_a_screen(tmp_path):
    if scr.library(scr.geometry("tdeck")) is None:
        pytest.skip("no C compiler")
    assert scr.main([str(tmp_path), "tdeck"]) == 0
    pngs = sorted(tmp_path.glob("tdeck_*.png"))
    assert len(pngs) == len(scr.statuses())
    assert all(p.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n" for p in pngs)
