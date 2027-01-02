"""A change a full card refused, and its game opened again on the same console:
the change is there, whichever way the game was left (the notice on the way
out says to delete a cart first, and then there is room)."""
import array
import json
from pathlib import Path

import pytest

from tests.junior_child import Child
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


@pytest.mark.parametrize("full", ["as it is saved", "since before its tile"])
@pytest.mark.parametrize("body", ["hand", "desk"])
def test_a_recording_in_junior_a_full_card_refused_once_is_there_the_next_day(tmp_path, monkeypatch, body, full):
    """Its sound is written and the list that names it is refused; saved once
    there is room, both stay when the game is next opened."""
    room = Room(monkeypatch)
    c = Child(tmp_path, body, "new")
    c.do_draw(0, 1, 1)
    c.do_rule(0, 0, 0)
    strip = c._strip(0, 0)
    assert strip is not None
    if full == "since before its tile":
        c.ws.still_now()
        c.frames(4)
        room.full = True
    c.take(("add", strip[1], -1))
    assert "sfx" in c.j.legal()
    c.take(("pick", "sfx"))             # the tile's rule waits to be saved with it
    acts = c.j.strips()[strip[1]].acts
    c.take(("tile", strip[1], len(acts) - 1))
    c.j.musicview().rec_kept(array.array("h", [900, -900] * 400).tobytes())
    c.ws.mark_dirty()
    c.frames(2)
    room.full = True
    c.frames(3)
    c.ws.keep_everything()
    room.full = False
    assert c.ws.keep_everything() == []
    c.frames(3)
    c.ws.home.go_home()
    c.frames(3)
    path = Path(c.path)

    def heard():
        f = path / "sounds.json"
        sounds = json.loads(f.read_text())["sfx"] if f.exists() else []
        named = [s["clip"] for s in sounds if s.get("clip")]
        return named, sorted(f.name for f in path.glob("*.pcm"))
    was = heard()
    assert was[0] and was[0] == was[1], "the recording was not saved"
    c.fresh()
    c.frames(3)
    assert heard() == was
