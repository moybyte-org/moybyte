"""What the Editor holds unsaved is asked of every tab, and not of the one in
front (`EditorApp.unsaved`): a desk shows several at once, a save the store
refused waits behind the tab it was made in, and a game beside the Editor may
have the keys. Each of these lost a person's work in silence."""
import json
from pathlib import Path

import pytest

from runtime import host_app, moy_carts
from runtime.ticks import _ticks_ms
from tests.store_room import Room
from tests.test_undo_everywhere import (_block, _cart, _frames, _fresh, _holds, _open, _pitch,
                                        _place, _put, _show, _stroke, _type)
DT = 1 / 30
EDITS = {"paint": _stroke(1, 9), "map": _put(5, 2), "scene": _place(80), "music": _pitch(1, 60),
         "blocks": _block("red"), "code": _type}


def _desk(tmp_path):
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.home.open_desk()
    return ws


def _quiet(ws):
    """The tab's quiet moment, whatever wait the store's refusals have grown to."""
    ws.history.edit_ms = _ticks_ms() - 70000
    ws.history._again_ms = None
    _frames(ws)
    ws.run.project.saver_wait()


def _again(ws):
    """The Editor's retry of what the store refused, as the time comes."""
    assert ws.history.edit_ms is not None, "nothing tries it again"
    _quiet(ws)


def _pane(ws, tab):
    d = ws.editor_desk
    for n, pane, _r in d._shown_panes():
        if d.tab_of(pane) == tab:
            d.focus_pane(n)
            _frames(ws)
            return
    raise AssertionError("no %s pane" % tab)


# -- a desk's panes ----------------------------------------------------------------

def _pause(ws):
    _quiet(ws)


def _close(ws):
    ws.wm.close_window_kind("menu")


def _restart(ws):
    assert ws.keep_everything() == []


def _home(ws):
    ws.home.go_home()


def _other(ws):
    ws.open(next(c for c in ws.carts.all if c["title"] == "Star Catcher"))


@pytest.mark.parametrize("leave", [_pause, _close, _restart, _home, _other], ids=lambda f: f.__name__[1:])
@pytest.mark.parametrize("space,made,seen", [("art", "paint", "map"), ("blocks", "blocks", "scene")])
def test_a_pane_left_for_the_one_beside_it_keeps_its_change(tmp_path, leave, space, made, seen):
    _fresh(tmp_path, "blocks")
    ws = _desk(tmp_path)
    cart = _cart(ws)
    ws.open_in_editor(cart)
    _frames(ws)
    ws.editor_desk.switch(space)
    _pane(ws, made)
    was = _shape(cart)
    EDITS[made](ws)
    ws.history.edit_ms = _ticks_ms()
    _pane(ws, seen)
    assert ws.editor_app.unsaved() == [made]
    leave(ws)
    _frames(ws)
    assert _shape(cart)[made] != was[made]


def _shape(cart):
    got = moy_carts.load(cart["path"])
    return {"paint": got["sprites"], "blocks": moy_carts.program_of(got.get("blocks") or {})}


def test_what_no_tab_has_read_is_not_built_to_be_asked_about(tmp_path):
    ws = _fresh(tmp_path, "blocks")
    ws.open_in_editor(_cart(ws))
    _show(ws, "cards")
    p = ws.run.project
    p._sheet = p._tilemap = None
    for attr in ("map_ui", "scene_ui", "music_ui"):
        setattr(ws, "_" + attr, None)
    assert ws.editor_app.unsaved() == []
    assert p._sheet is None and p._tilemap is None
    assert not any(ws.built(attr) for attr in ("map_ui", "scene_ui", "music_ui"))


def test_a_frame_with_no_edit_asks_nothing(tmp_path, monkeypatch):
    ws = _open(tmp_path, "blocks", "paint")
    _quiet(ws)
    asked = []
    monkeypatch.setattr(ws.editor_app, "_tab_is_clean", lambda tab: asked.append(tab) or True)
    _frames(ws, 30)
    assert asked == []


# -- a store that refuses --------------------------------------------------------------

@pytest.mark.parametrize("tab,base", [("paint", "py"), ("map", "py"), ("scene", "py"), ("music", "py"),
                                      ("blocks", "blocks"), ("code", "py")])
def test_a_change_the_store_refused_is_saved_once_there_is_room(tmp_path, monkeypatch, tab, base):
    """Refused behind a tab switch, room again a moment later: it is tried
    again with another tab in front, and until then a restart asks."""
    room = Room(monkeypatch)
    ws = _open(tmp_path, base, tab)
    was = _holds(ws)
    EDITS[tab](ws)
    ws.history._seal_active_local()
    room.full = True
    _show(ws, "map" if tab != "map" else "paint")
    assert ws.run.project.unsaved
    assert ws.keep_everything() == ["Editor"]
    room.full = False
    _again(ws)
    ws.run.project.finish_code()
    assert not ws.run.project.unsaved and ws.keep_everything() == []
    assert _holds(ws) != was


def test_settings_the_store_refused_are_saved_once_there_is_room(tmp_path, monkeypatch):
    room = Room(monkeypatch)
    ws = _open(tmp_path, "py", "cards")
    p = ws.run.project
    p.record_config("spd", p.config.get("spd"), 9)
    p.config["spd"] = 9
    room.full = True
    _show(ws, "paint")
    assert ws.keep_everything() == ["Editor"]
    room.full = False
    _again(ws)
    assert _holds(ws)["cfg"]["spd"] == 9


def test_a_script_refused_as_another_is_opened_keeps_its_line(tmp_path, monkeypatch):
    from tests.test_code_multifile import LIB, MAIN, _multi, _ws_with
    room = Room(monkeypatch)
    d = _multi(tmp_path)
    ws = _ws_with(tmp_path, d)
    for ch in "-- mine\n":
        ws.editor.insert(ch)
    room.full = True
    ws.text.open_code_file("lib.lua")
    ws.text.open_code_file("main.lua")
    assert ws.editor.text() == "-- mine\n" + MAIN
    ws.text.open_code_file("lib.lua")
    ws.history.code_burst_open()
    for ch in "-- lib's\n":
        ws.editor.insert(ch)
    room.full = False
    _again(ws)
    assert (d / "main.lua").read_text(encoding="utf-8") == "-- mine\n" + MAIN
    assert (d / "lib.lua").read_text(encoding="utf-8") == "-- lib's\n" + LIB
    assert ws.history.undo() and ws.editor.text() == LIB


@pytest.mark.parametrize("tab", ["paint", "scene", "music"])
def test_a_change_refused_as_another_game_comes_in_front_is_there_on_the_way_back(tmp_path, monkeypatch, tab):
    room = Room(monkeypatch)
    _fresh(tmp_path, "blocks")
    ws = _desk(tmp_path)
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    ws.editor_desk.switch({"paint": "art", "scene": "world", "music": "sound"}[tab])
    _frames(ws)
    ws.editor_app.set_tab(tab)
    was = _holds(ws)
    EDITS[tab](ws)
    ws.history.edit_ms = _ticks_ms()
    room.full = True
    _other(ws)
    _frames(ws)
    ws.wm.move_focus("menu")
    _frames(ws)
    room.full = False
    for _ in range(3):
        _quiet(ws)
    now = _holds(ws)
    assert [k for k in was if now[k] != was[k] and k != "files"], "the change is gone"
    assert not ws.editor_app.project.unsaved


# -- Code, then Blocks ------------------------------------------------------------------

@pytest.mark.parametrize("seen", [False, True], ids=["first", "seen before"])
def test_blocks_only_read_once_a_line_was_typed_in_code(tmp_path, seen):
    """The line typed a moment before the Blocks tab takes the game out of its
    blocks: a block added there would never reach the game."""
    ws = _open(tmp_path, "blocks", "blocks" if seen else "cards")
    _show(ws, "code")
    ws.history.code_burst_open()
    ws.editor.goto_row(0, 0)
    for ch in "mine = 1\n":
        ws.editor.insert(ch)
    _show(ws, "blocks")
    assert ws.block_ui.blk_graduated
    man = json.loads((Path(ws.cart["path"]) / "manifest.json").read_text())
    assert man["moybyte"]["graduated"] and ws.cart["src"].startswith("mine = 1\n")


def test_a_block_added_after_the_code_was_looked_at_reaches_the_game(tmp_path):
    """The Code tab's text is from before the block, and no edit of anybody's."""
    ws = _open(tmp_path, "blocks", "code")
    _show(ws, "blocks")
    was = ws.cart["src"]
    _block("red")(ws)
    ws.history._seal_active_local()
    _quiet(ws)
    ws.run.project.finish_code()
    made = ws.cart["src"]
    assert made != was and ws.editor_app.unsaved() == []
    _home(ws)
    assert (Path(_cart(ws)["path"]) / "main.py").read_text(encoding="utf-8") == made
    assert not moy_carts.load(_cart(ws)["path"]).get("graduated")


def test_undo_in_blocks_leaves_the_actor_placed_beside_them(tmp_path):
    """One pause saves the Blocks pane and the Scene pane, each as its own step."""
    _fresh(tmp_path, "blocks")
    ws = _desk(tmp_path)
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    ws.editor_desk.switch("blocks")
    _frames(ws)
    _pane(ws, "blocks")
    was = _holds(ws)
    _block("red")(ws)
    _pane(ws, "scene")
    _place(80)(ws)
    _pane(ws, "blocks")
    _close(ws)
    made = _holds(ws)
    assert made["scenes"] != was["scenes"] and made["blocks"] != was["blocks"]
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    ws.editor_desk.switch("blocks")
    _pane(ws, "blocks")
    assert ws.history.undo()
    _close(ws)
    got = _holds(ws)
    assert got["scenes"] == made["scenes"] and got["blocks"] == was["blocks"]


# -- a project's own file, written in the text app ------------------------------------------

@pytest.mark.parametrize("desk", [False, True], ids=["handheld", "desk"])
def test_settings_written_as_a_file_stay_as_they_were_written(tmp_path, desk):
    _fresh(tmp_path, "py")
    ws = _desk(tmp_path) if desk else host_app.build_workstation(str(tmp_path / "carts"))
    cart = _cart(ws)
    ws.open_in_editor(cart)
    _frames(ws)
    ws.editor_app.set_tab("code")
    _frames(ws)
    assert ws.open_project_file(cart, "config.json")
    _frames(ws)
    f = Path(cart["path"]) / "config.json"
    ws.run.player.ns["ed"].set_text('{"spd": 8}')
    assert ws.run.player.ns["ed"].save()[0]
    ws.spine.exit_to_caller()
    _frames(ws)
    _home(ws)
    assert json.loads(f.read_text()) == {"spd": 8}


# -- a store that was full -----------------------------------------------------------------

def test_what_is_typed_on_after_a_refused_save_is_saved_with_it(tmp_path, monkeypatch):
    ws = _open(tmp_path, "py", "code")
    room = Room(monkeypatch)
    room.full = True
    _type(ws)
    _quiet(ws)
    assert "code" in ws.editor_app.unsaved()
    _type(ws)
    room.full = False
    _quiet(ws)
    _quiet(ws)
    assert (Path(_cart(ws)["path"]) / "main.py").read_text() == ws.editor.text()
    assert ws.editor.text().startswith("# x\n# x\n") and ws.editor_app.unsaved() == []


def test_undo_goes_back_to_what_was_there_before_a_refused_save(tmp_path, monkeypatch):
    """Another game opened beside the Editor while the store is full: the tab's
    own list of steps is gone by the time there is room."""
    _fresh(tmp_path, "blocks")
    ws = _desk(tmp_path)
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    ws.editor_desk.switch("sound")
    _frames(ws)
    was = (Path(_cart(ws)["path"]) / "sounds.json").read_bytes()
    room = Room(monkeypatch)
    room.full = True
    _pitch(1, 60)(ws)
    ws.open(next(c for c in ws.carts.all if c["title"] != "Table"))
    _frames(ws)
    ws.wm.move_focus("menu")
    _frames(ws)
    room.full = False
    ws.home.go_home()
    _frames(ws)
    assert (Path(_cart(ws)["path"]) / "sounds.json").read_bytes() != was
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    ws.editor_desk.switch("sound")
    _pane(ws, "music")
    assert ws.history.undo()
    ws.home.go_home()
    _frames(ws)
    assert json.loads((Path(_cart(ws)["path"]) / "sounds.json").read_bytes()) == json.loads(was)
