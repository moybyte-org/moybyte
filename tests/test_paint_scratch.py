"""A board's checks and benches leave no drawing behind: tools/paint_scratch.py
over the real console, and the session's own look at the user files
(tests/on_glass.py's `take_files`)."""

import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import on_glass  # noqa: E402
import paint_scratch  # noqa: E402
from runtime import host_app, moy_carts  # noqa: E402


class _Board:
    """A serial board's link, its console here."""

    def __init__(self, ws):
        self.ws, self.g = ws, {"ws": ws}

    def pyexec(self, code):
        exec(code, self.g)
        return True

    def pyval(self, expr, timeout=0, strict=False):
        return eval(expr, self.g)

    def drain(self, _s):
        self.ws.frame(1 / 30)


@pytest.fixture
def board(tmp_path, monkeypatch):
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    font_scale=1, windowed=True, panel_diagonal_in=7.0)
    monkeypatch.setitem(sys.modules, "moy_store",
                        types.SimpleNamespace(forget_bak=sys.modules["runtime.moy_fs"]._forget_bak))
    ws.home.open_desk()
    pix = bytes([5]) * (320 * 240)
    moy_carts.save_file("drawings", "mine", moy_carts.encode_moyimg(320, 240, pix), ws.carts_root)
    ws.artwork.open_named("mine")
    assert ws.spine.open_app(ws.app("artwork"))
    ws.frame(1 / 30)
    return _Board(ws)


def test_a_scratch_drawing_is_gone_and_the_persons_is_open_again(board):
    ws, was = board.ws, on_glass.take_files(board)
    mine = moy_carts.load_file("drawings", "mine", ws.carts_root)
    folder = Path(moy_carts.file_path("drawings", "mine", ws.carts_root)).parent

    def files():
        return sorted(p.name for p in folder.iterdir() if p.is_file())
    had = files()
    paint_scratch.begin(board)
    app = ws.app("artwork")
    app._paint_at((10, 10), (200, 100))
    app._mark_changed()
    assert app._save() and app._save()
    assert on_glass.files_left(board, was) == ["drawings/" + app._art.doc_name()]
    paint_scratch.end(board)
    assert on_glass.files_left(board, was) == []
    assert files() == had, "no backup either"
    assert app._art.doc_name() == "mine"
    assert moy_carts.load_file("drawings", "mine", ws.carts_root) == mine
    paint_scratch.end(board)                # nothing where none is under way


def test_a_card_nobody_drew_on_has_no_drawing_after(board):
    """Paint then has no drawing to go back to: its page is a new one nobody
    marked, which no later save writes."""
    ws, app = board.ws, board.ws.app("artwork")
    ws.home.go_home()
    ws.carts_store.delete_file("drawings", "mine", ws.carts_root)
    app._art._set_doc_name(None)
    was = on_glass.take_files(board)
    assert was["drawings"] == []
    assert ws.spine.open_app(app)
    paint_scratch.begin(board)
    app._paint_at((10, 10), (200, 100))
    app._mark_changed()
    assert app._save()
    ws.home.go_home()
    paint_scratch.end(board)
    assert app.keep()                       # what a VM stop asks of every app
    assert on_glass.files_left(board, was) == []


def test_the_names_come_by_the_page(board):
    for i in range(20):
        moy_carts.save_file("docs", "note%02d" % i, "x", board.ws.carts_root)
    assert len(on_glass.take_files(board, page=3)["docs"]) >= 20
