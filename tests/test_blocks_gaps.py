"""The Blocks editor's seven gaps after its v4 redesign, each built through
the toolkit: the outline's flat peek, the value card's number pad, the
edited row kept in view over it, the desk's drag grip, the objects' icons
on their tabs, the add's scope chip and Cancel in the hint band."""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from runtime import blocks  # noqa: E402
from test_blocks_v4 import _ws, _frames, _row_of  # noqa: E402

mk = blocks.make_block


def _long(be, n=14):
    """on_update with `n` move blocks, the cursor on the first."""
    be.cur = 1
    first = None
    for i in range(n):
        b = be.insert_block("move_actor_by", {"dx": i, "dy": 0})
        first = first or b
    be.cur = _row_of(be, first)
    return first


# -- 1: the outline's rows run flat to its edge, the next one peeking in -------

def test_the_outline_cut_at_its_foot_draws_no_fade(tmp_path):
    import moy_ui
    ws = _ws(tmp_path)
    ui = ws.block_ui
    _long(ui.blocks_ed)
    _frames(ws)
    x, y, w, h = ui.page().rect_of("lines")
    assert len(ui.blocks_ed.rows) * ui.row_h() > h      # the rows run on past its foot
    moy_ui.api_fades(True)
    _frames(ws, 1)
    assert moy_ui.api_fades(False) == 0


# -- 6: the add's scope is a menu button, its chevron after its words ----------

def _px(cv, x, y):
    i = 2 * (y * cv.w + x)
    return cv._buf[i] << 8 | cv._buf[i + 1]


def _ink_cols(cv, box):
    """The columns inside `box` on canvas `cv` that hold a pixel other than
    its plate, as (first, last + 1), and the box's rows of pixels."""
    x, y, w, h = box
    ground = _px(cv, x + w // 8, y + h // 2)            # the plate, clear of its words
    rows = [[_px(cv, x + i, y + j) for i in range(w)] for j in range(h)]
    cols = [i for i in range(6, w - 6) if any(rows[j][i] != ground for j in range(4, h - 4))]
    return cols[0], cols[-1] + 1, rows


def test_a_menu_buttons_chevron_stands_after_its_label(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parent / "uitree_fixtures"))
    import uitree_app
    import uitree_menu_button as F
    from runtime import ui_draw
    from ws_helpers import build_ws

    class _Damage:
        def all(self):
            pass

    ws = build_ws(tmp_path)
    cv, th = ws.sys_canvas, ws.theme_colors
    host = ui_draw.AppHost()
    pg = uitree_app.hosted_page(F.page, host, _Damage())
    pg.open()
    rect = (0, 0, cv.w, cv.h)
    for _ in range(2):
        host.begin(cv, th, rect, False)
        pg.paint(0.0, cv, th, rect, False)
    menu, plain = host.box("menu"), host.box("plain")
    assert menu[2] == plain[2]                          # as wide: the chevron in the icon's room
    m0, m1, mrows = _ink_cols(cv, menu)
    p0, p1, prows = _ink_cols(cv, plain)
    # the plain button's ink starts with the chevron; the menu button's shows it in its
    # right half, past its words
    chev = [[r[i] for r in prows] for i in range(p0, p0 + 3)]
    cols = [[r[i] for r in mrows] for i in range(menu[2])]
    at = [i for i in range(m0, m1 - 2) if cols[i:i + 3] == chev]
    assert at and at[0] > (m0 + m1) // 2, (at, m0, m1)
