"""A change a full card refused, and its game opened again on the same console:
the change is there, whichever way the game was left (the notice on the way
out says to delete a cart first, and then there is room)."""
import pytest

from tests.store_room import Room
from tests.test_editor_unsaved import EDITS, _cart, _desk, _quiet
from tests.test_undo_everywhere import _boot, _frames, _fresh, _holds, _show


def _home(ws):
    ws.home.go_home()


def _play(ws):
    ws.editor_app.leave()
    _frames(ws)
    ws.home.go_home()


def _picked(ws):
    """Picked again where it is open (Projects, or Make), the card still full."""
    ws.open_in_editor(_cart(ws))


@pytest.mark.parametrize("leave", [_home, _play, _picked], ids=lambda f: f.__name__[1:])
@pytest.mark.parametrize("body", ["handheld", "desk"])
@pytest.mark.parametrize("tab", ["paint", "map", "scene", "music"])
def test_a_refused_change_is_there_when_its_game_is_opened_again(tmp_path, monkeypatch, tab, body, leave):
    room = Room(monkeypatch)
    _fresh(tmp_path, "blocks")
    ws = _desk(tmp_path) if body == "desk" else _boot(tmp_path)
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    if body == "desk":
        ws.editor_desk.switch({"paint": "art", "map": "art", "scene": "world", "music": "sound"}[tab])
        _frames(ws)
        ws.editor_app.set_tab(tab)
    else:
        _show(ws, tab)
    was = _holds(ws)
    room.full = True
    EDITS[tab](ws)
    _frames(ws)
    leave(ws)
    _frames(ws)
    room.full = False
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _quiet(ws)
    ws.home.go_home()
    _frames(ws)
    now = _holds(ws)
    assert [k for k in was if now[k] != was[k] and k != "files"], "the change is gone"
