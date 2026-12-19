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
