"""A change a full card refused, and its game opened again on the same console:
the change is there, whichever way the game was left (the notice on the way
out says to delete a cart first, and then there is room)."""
import array
import json
from pathlib import Path

import pytest

from runtime import moy_journal
from runtime.audio import AudioBank
from tests.junior_child import Child
from tests.store_room import Room
from tests.test_editor_unsaved import EDITS, _again, _cart, _desk, _quiet
from tests.test_undo_everywhere import _boot, _flag, _frames, _place, _fresh, _holds, _show


def _heard_and_seen(ws):
    """The drawings, the map, the actors and the sounds in the game's files,
    one that is not there as the empty one."""
    now = _holds(ws)
    return [set(now["sprites"]) <= set("0\n "), set(now["map"].split("\n", 1)[-1]) <= set("0\n "),
            now["scenes"], now["sounds"] or AudioBank.default().to_dict()]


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


@pytest.mark.parametrize("presses", [["undo"], ["undo", "redo"], ["undo", "redo", "undo"]], ids="-".join)
@pytest.mark.parametrize("saved", [0, 1])
@pytest.mark.parametrize("tab", ["paint", "map", "scene", "music"])
def test_the_first_of_a_kind_undone_on_a_full_card_stays_undone(tmp_path, monkeypatch, tab, saved, presses):
    """A game's first drawing, tile, actor or note, which made its file: undone
    (and done again), `saved` of the presses before the card is full, the game
    left, and opened again once there is room."""
    room = Room(monkeypatch)
    ws = _fresh(tmp_path, "py")
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _show(ws, tab)
    states = [_heard_and_seen(ws)]
    EDITS[tab](ws)
    _quiet(ws)
    states.append(_heard_and_seen(ws))
    assert states[0] != states[1]
    _home(ws)                               # the walk is the journal's
    _frames(ws)
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _show(ws, tab)
    for n, press in enumerate(presses):
        if n == saved:
            _quiet(ws)
            room.full = True
        assert getattr(ws.history, press)()
    _home(ws)
    _frames(ws)
    room.full = False
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _quiet(ws)
    assert not ws.run.project.unsaved
    _home(ws)
    _frames(ws)
    assert _heard_and_seen(ws) == states[presses[-1] == "redo"]


def test_the_first_actors_undone_on_a_full_card_are_redone_one_by_one(tmp_path, monkeypatch):
    """The last undo takes the scene away, for which there is room; the one
    before it has none."""
    room = Room(monkeypatch)
    ws = _fresh(tmp_path, "py")
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _show(ws, "scene")
    for x in (40, 80):
        _place(x)(ws)
        _quiet(ws)
    both = _holds(ws)["scenes"]
    _home(ws)
    _frames(ws)
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _show(ws, "scene")
    room.full = True
    for press in ("undo", "undo", "redo", "redo"):
        assert getattr(ws.history, press)(), press
        _frames(ws)
    room.full = False
    _quiet(ws)
    assert _holds(ws)["scenes"] == both


def test_a_flag_undone_and_then_a_drawing_are_saved_together(tmp_path, monkeypatch):
    """Both on a full card, the game left between the two: a restart with room
    again saves them, and asks nothing."""
    room = Room(monkeypatch)
    ws = _fresh(tmp_path, "blocks")
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _show(ws, "paint")
    before = _holds(ws)["flags"]
    _flag(ws)
    _quiet(ws)
    assert _holds(ws)["flags"] != before
    for full in (True, True):               # the undo is the journal's, and then the project's own
        _home(ws)
        _frames(ws)
        ws.open_in_editor(_cart(ws))
        _frames(ws)
        _show(ws, "paint")
        if not room.full:
            room.full = full
            assert ws.history.undo()
    EDITS["paint"](ws)
    _frames(ws)
    drawn = ws.paint.sheet.to_hex()
    room.full = False
    assert ws.keep_everything() == []
    now = _holds(ws)
    assert now["flags"] == before and now["sprites"] == drawn.strip()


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


@pytest.fixture
def held_saver():
    """A test's `late` child holds the store's saver, which ends with it."""
    yield
    moy_journal._native._save_hold(False)


@pytest.mark.usefixtures("held_saver")
@pytest.mark.parametrize("body", ["hand", "desk"])
@pytest.mark.parametrize("late", [False, True])
@pytest.mark.parametrize("stuck", ["sprites.moygfx", "scene", "blocks.json"])
def test_what_landed_of_a_refused_step_stays_as_the_rest_lands_later(tmp_path, monkeypatch, body, late, stuck):
    """A rule, a drawing, a stamp and a recording of one step: the card is full,
    then has room but for one file, and then for it too. Each was saved in the
    end, so the next start takes none of it back."""
    room = Room(monkeypatch)
    c = Child(tmp_path, body, "new", late)
    c.do_draw(0, 1, 1)
    c.do_rule(0, 0, 0)
    c.ws.still_now()
    c.frames(4)
    c.ws.keep_everything()
    path = Path(c.path)
    hard = next((path / "scenes").iterdir()) if stuck == "scene" else path / stuck
    room.full = True
    c.do_draw(0, 3, 2)
    c.ws.cart_error = None
    c.do_rule(0, 1, 1)
    c.ws.cart_error = None
    c.do_stamp(1, 3, 3)
    c.ws.cart_error = None
    c.take(("tab", "music"))
    c.j.musicview().rec_kept(array.array("h", [900, -900] * 400).tobytes())
    c.ws.keep_everything()
    was = c.game()
    assert was["clips"]
    room.full = False
    hard.chmod(0o444)
    assert c.ws.keep_everything() == ["Editor"]
    hard.chmod(0o644)
    c.ws.cart_error = None
    assert c.ws.keep_everything() == []
    assert not (path / "journal" / "open.json").exists()
    c.ws.home.go_home()
    c.frames(3)
    c.fresh()
    assert c.differ(was, c.game()) == ""


@pytest.mark.usefixtures("held_saver")
@pytest.mark.parametrize("body", ["hand", "desk"])
@pytest.mark.parametrize("late", [False, True])
@pytest.mark.parametrize("what", ["draw", "new", "level", "rule", "backdrop"])
@pytest.mark.parametrize("left", [False, True])
def test_undo_in_junior_takes_what_was_refused_alone_once_it_is_saved(tmp_path, monkeypatch, body, late, what, left):
    """A drawing saved, and the next thing made with the card full: Undo is
    dark, and with room again it takes the two one by one."""
    room = Room(monkeypatch)
    c = Child(tmp_path, body, "new", late)
    c.ws.keep_everything()
    start = c.game()
    c.do_draw(100, 200, 300)
    c.ws.keep_everything()
    c.frames(4)
    first = c.game()
    room.full = True
    getattr(c, "do_" + what)(402, 501, 607)
    c.ws.keep_everything()
    second = c.game()
    assert first != second and c.ws.run.project.unsaved
    if left:
        c.ws.home.go_home()
        c.frames(3)
        c.reopen()
        assert c.differ(second, c.game()) == ""
    for redo in (False, True):
        assert not c.j.can_undo(redo) and not c.j.undo(redo)
        c.frames(2)
        assert c.differ(second, c.game()) == ""
    room.full = False
    c.ws.cart_error = None
    assert c.ws.keep_everything() == []
    c.frames(4)
    for redo, want in ((False, first), (False, start), (True, first), (True, second)):
        assert c.j.can_undo(redo) and c.j.undo(redo)
        c.frames(2)
        assert c.differ(want, c.game()) == ""
    c.ws.home.go_home()
    c.frames(3)
    c.fresh()
    assert c.differ(second, c.game()) == ""


@pytest.mark.parametrize("presses", ["u", "ur", "uru"])
@pytest.mark.parametrize("saved", [0, 1])
@pytest.mark.parametrize("what", ["draw", "backdrop", "rule"])
def test_undo_in_junior_on_a_full_card_is_kept_as_it_was_left(tmp_path, monkeypatch, what, saved, presses):
    room = Room(monkeypatch)
    c = Child(tmp_path, "hand", "new")
    c.ws.keep_everything()
    states = [c.game()]
    getattr(c, "do_" + what)(402, 501, 607)
    c.ws.keep_everything()
    states.append(c.game())
    c.ws.home.go_home()
    c.frames(3)
    c.reopen()
    for n, press in enumerate(presses):
        if n == saved:
            c.ws.keep_everything()
            room.full = True
        assert c.j.undo(press == "r")
        c.frames(2)
    c.ws.home.go_home()
    c.frames(3)
    room.full = False
    c.ws.cart_error = None
    c.reopen()
    assert c.ws.keep_everything() == [] and not c.ws.run.project.unsaved
    c.frames(4)
    c.ws.home.go_home()
    c.frames(3)
    c.fresh()
    assert c.differ(states[presses[-1] == "r"], c.game()) == ""


@pytest.fixture
def blocks_game(tmp_path, monkeypatch):
    """A game of blocks open in Code, and the card of its console."""
    room = Room(monkeypatch)
    ws = _fresh(tmp_path, "blocks")
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _show(ws, "code")
    return ws, room


def _typed(ws):
    """A line no block makes."""
    ws.history.code_burst_open()
    ws.editor.goto_row(0, 0)
    for c in "x = 1\n":
        ws.editor.insert(c)
    ws.editor.dirty = True


def _prog(ws):
    return json.dumps(ws.block_ui.blocks_ed.program, sort_keys=True)


def test_blocks_only_read_while_typed_code_waits_for_room(blocks_game):
    """Typed over, the blocks are not the game's any more: a block added now
    would go as the code lands."""
    ws, room = blocks_game
    was = _holds(ws)["blocks"]
    room.full = True
    _typed(ws)
    _show(ws, "blocks")
    assert ws.run.project.unsaved and ws.block_ui.blk_graduated
    assert ws.block_ui.save_blocks() is False
    ws.home.go_home()
    _frames(ws)
    ws.open_in_editor(_cart(ws))
    _show(ws, "blocks")
    assert ws.block_ui.blk_graduated, "opened again, the blocks take changes"
    room.full = False
    _again(ws)
    now = _holds(ws)
    assert now["graduated"] and now["blocks"] == was and "red" not in _prog(ws)


def test_code_typed_and_undone_on_a_full_card_gives_the_blocks_back(blocks_game):
    ws, room = blocks_game
    was = _holds(ws)["src"]
    room.full = True
    _typed(ws)
    _show(ws, "blocks")
    assert ws.block_ui.blk_graduated
    _show(ws, "code")
    while ws.editor.text() != was:
        assert ws.history.undo()
    _frames(ws)
    _show(ws, "blocks")
    assert not ws.block_ui.blk_graduated
    EDITS["blocks"](ws)
    made = _prog(ws)
    room.full = False
    _quiet(ws)
    ws.home.go_home()
    _frames(ws)
    now = _holds(ws)
    assert not now["graduated"] and json.dumps(now["blocks"], sort_keys=True) == made


def test_a_block_and_then_code_a_full_card_refused_both_land(blocks_game):
    ws, room = blocks_game
    _show(ws, "blocks")
    room.full = True
    EDITS["blocks"](ws)
    made = _prog(ws)
    _show(ws, "code")
    _typed(ws)
    typed = ws.editor.text()
    _quiet(ws)
    _show(ws, "paint")
    _show(ws, "code")
    assert ws.editor.text() == typed, "the blocks made the code again over it"
    _show(ws, "paint")
    room.full = False
    _again(ws)
    ws.home.go_home()
    _frames(ws)
    now = _holds(ws)
    assert now["src"] == typed and now["graduated"]
    assert json.dumps(now["blocks"], sort_keys=True) == made


def test_a_world_the_full_card_had_no_room_for_is_written_later(blocks_game):
    """The manifest's world, which the frames after a scene's save write."""
    ws, room = blocks_game
    cart, p = _cart(ws), ws.run.project
    f = Path(cart["path"]) / "manifest.json"
    man = json.loads(f.read_text())
    man["extensions"].remove("moybyte.world")
    f.write_text(json.dumps(man))
    cart["extensions"] = list(man["extensions"])
    p.world_owed = room.full = True
    _frames(ws, 5)
    assert p.world_owed and "moybyte.world" not in json.loads(f.read_text()).get("extensions", ())
    room.full = False
    p.owed_ms -= 9000                       # the wait before it is tried again
    _frames(ws, 5)
    assert not p.world_owed and "moybyte.world" in json.loads(f.read_text())["extensions"]
