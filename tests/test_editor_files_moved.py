"""The open game's files written by something else -- a push over the cable, an
update, the computer that had the card -- under the Editor that holds it
(`EditorApp.files_moved`): it shows them as they are, no save puts the old
ones back, and where a change of the person's is in the same file they are
asked which stays."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from runtime import host_app, iconsets
from tests.test_editor_unsaved import _desk, _quiet
from tests.test_undo_everywhere import (_block, _cards, _cart, _doc, _frames, _fresh, _holds, _idle,
                                        _pitch, _place, _put, _show, _stroke, _type)
from store_room import Room
from unix_mp import require_unix_mp, runtime_tree

PUSHED = "# pushed\ndef _draw():\n    cls(7)\n"


def _opened(tmp_path, desk, tab, base="py"):
    _fresh(tmp_path, base)
    ws = _desk(tmp_path) if desk else host_app.build_workstation(str(tmp_path / "carts"))
    ws.said = []
    notice = ws.notices.notice
    ws.notices.notice = lambda *a, **k: (ws.said.append(a[0]), notice(*a, **k))[1]
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _tab(ws, tab)
    return ws, Path(_cart(ws)["path"])


def _tab(ws, tab):
    if ws.editor_desk is not None:
        ws.editor_desk.switch({"code": "code", "paint": "art", "cards": "settings", "blocks": "blocks"}[tab])
        _frames(ws)
    else:
        _show(ws, tab)


def _push(ws, d, **files):
    for name, text in files.items():
        f = d / name.replace("_", ".")
        f.write_text(text)
        os.utime(f, (f.stat().st_mtime + 2,) * 2)       # never in the tick of a save before it
    ws.carts.synced()
    _frames(ws, 3)


both = pytest.mark.parametrize("desk", [False, True], ids=["handheld", "desk"])


@both
def test_a_pushed_script_is_shown_and_typed_on(tmp_path, desk):
    ws, d = _opened(tmp_path, desk, "code")
    _push(ws, d, main_py=PUSHED)
    assert ws.said == ["The game changed"] and not ws.confirm.open
    assert ws.editor.text() == PUSHED and ws.editor_app.unsaved() == []
    _type(ws)
    _quiet(ws)
    assert (d / "main.py").read_text() == "# x\n" + PUSHED
    while ws.history.undo():
        pass
    assert ws.editor.text() == PUSHED


@both
def test_what_the_blocks_make_is_the_editors_own_write(tmp_path, desk):
    """The shelf read again between a Blocks save and the next: the program the
    save wrote after it is no push."""
    ws, d = _opened(tmp_path, desk, "blocks", "blocks")
    for color in ("red", "blue"):
        made = (d / "main.py").read_text()
        _block(color)(ws)
        ws.history._seal_active_local()
        _quiet(ws)
        ws.run.project.finish_code()
        assert (d / "main.py").read_text() != made
        ws.carts.synced()
        _frames(ws, 3)
        assert ws.said == [] and not ws.confirm.open


@both
def test_a_change_in_another_file_is_kept_beside_the_pushed_one(tmp_path, desk):
    ws, d = _opened(tmp_path, desk, "paint")
    _stroke(3, 9)(ws)
    drawn = _doc(ws, "paint")
    _push(ws, d, main_py=PUSHED)
    assert not ws.confirm.open and _doc(ws, "paint") == drawn
    assert (d / "main.py").read_text() == PUSHED and _holds(ws)["sprites"] == drawn.strip()
    ws.home.go_home()
    assert (d / "main.py").read_text() == PUSHED and _holds(ws)["sprites"] == drawn.strip()


def _answer_mine(ws):
    ws.confirm.picked(0)


def _answer_new(ws):
    ws.confirm.picked(1)


def _cancel(ws):
    ws.confirm.cancel()


def _leave(ws):
    ws.home.go_home()


def _restart(ws):
    assert ws.keep_everything() == []


@both
@pytest.mark.parametrize("how", [_answer_mine, _answer_new, _cancel, _leave, _restart],
                         ids=lambda f: f.__name__[1:])
def test_a_change_in_the_pushed_file_is_asked_about(tmp_path, desk, how):
    ws, d = _opened(tmp_path, desk, "code")
    was = ws.editor.text()
    _type(ws)
    _push(ws, d, main_py=PUSHED)
    assert ws.confirm.open and ws.confirm.verb == "choose"
    assert None not in map(iconsets.slot_of, ws.confirm.icons), "each answer has its picture"
    _quiet(ws)
    assert (d / "main.py").read_text() == PUSHED, "no save before the answer"
    how(ws)
    _frames(ws, 3)
    ws.home.go_home()
    _frames(ws)
    left = PUSHED if how is _answer_new else "# x\n" + was
    assert (d / "main.py").read_text() == left
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _tab(ws, "code")
    assert ws.editor.text() == left
    if left != PUSHED:
        assert ws.history.undo() and ws.editor.text() == PUSHED, "the other one is an undo away"


# what is made and saved of each file before something else writes it: the tab, the change
MADE = {"sprites.moygfx": ("paint", _stroke(3, 9)), "map.moymap": ("map", _put(3, 5)),
        "sounds.json": ("music", _pitch(0, 50)), "blocks.json": ("blocks", _block("red")),
        "main.py": ("code", _type), "config.json": ("cards", _cards("set_int", "spd", 5)),
        "scenes/level1.moyscene": ("scene", _place(40))}


@pytest.mark.parametrize("file", [f for f in MADE if f != "map.moymap"])
def test_replace_it_with_mine_puts_back_what_was_saved_before(tmp_path, file):
    """The question is about the game: with an edit of the map waiting, the
    picture drawn and saved a minute ago is the person's as well."""
    ws, d = _opened(tmp_path, False, "code", "py" if file in ("main.py", "config.json") else "blocks")
    tab, change = MADE[file]
    other = (d / file).read_text() if (d / file).exists() else None
    for t, do in ((tab, change), MADE["map.moymap"]):
        _show(ws, t)
        do(ws)
        _quiet(ws)
    ws.run.project.finish_code()
    mine = _holds(ws)
    _put(5, 6)(ws)
    _push(ws, d, **{file.replace(".", "_") if "/" not in file else file: other or "{}",
                    "map.moymap": mine["map"].replace("5", "7")})
    assert ws.confirm.open
    _answer_mine(ws)
    _frames(ws, 3)
    ws.home.go_home()
    _frames(ws)
    now = _holds(ws)
    assert now.pop("map") != mine.pop("map")
    assert now == mine
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _show(ws, tab)
    assert ws.history.undo(), "what was pushed is an undo away"


def test_replace_it_with_mine_gives_back_a_blank_picture(tmp_path):
    """Nothing is drawn in the game, which is the person's as well."""
    ws, d = _opened(tmp_path, False, "paint", "py")
    (d / "sprites.moygfx").write_text("")
    ws.open_in_editor(_cart(ws))
    _show(ws, "map")
    _put(3, 5)(ws)
    _push(ws, d, **{"sprites.moygfx": "7" * 64, "map.moymap": "2 1\n0101\n"})
    assert ws.confirm.open
    _answer_mine(ws)
    _frames(ws, 3)
    ws.home.go_home()
    _frames(ws)
    assert not _holds(ws)["sprites"].strip("0\n")


@pytest.mark.parametrize("saved", [False, True])
@pytest.mark.parametrize("file", list(MADE))
def test_a_step_undone_just_before_the_push_stays_undone_over_theirs(tmp_path, file, saved):
    """Undo, and before the pause the same file is written: "mine" is the game
    without that step, as the page shows it."""
    ws, d = _opened(tmp_path, False, "code", "py" if file in ("main.py", "config.json") else "blocks")
    tab, change = MADE[file]
    _show(ws, tab)
    f = d / file
    was, start = f.read_text(), _holds(ws)
    change(ws)
    ws.history._seal_active_local()
    if saved:
        _quiet(ws)
        ws.run.project.finish_code()
    assert ws.history.undo()
    theirs = {"main.py": PUSHED, "config.json": '{"spd": 9}', "map.moymap": "2 1\n0101\n"}.get(
        file, was.replace("1", "2", 3))
    _push(ws, d, **{file.replace(".", "_") if "/" not in file else file: theirs})
    assert ws.confirm.open
    _answer_mine(ws)
    _frames(ws, 3)
    ws.home.go_home()
    _frames(ws)
    end = _holds(ws)
    for h in (start, end):
        h.pop("files")
        h["cfg"] = dict({"spd": 3}, **h["cfg"])     # what a field says with no line of its own
    assert end == start


@pytest.mark.parametrize("unsaved", [True, False])
def test_mine_with_no_room_for_it_stays_on_the_page_till_there_is(tmp_path, monkeypatch, unsaved):
    ws, d = _opened(tmp_path, False, "code", "blocks")
    _show(ws, "paint")
    _stroke(3, 9)(ws)
    if not unsaved:
        _quiet(ws)
    _show(ws, "map")
    _put(3, 5)(ws)
    drawn, theirs = _doc(ws, "paint"), "7" * 128
    _push(ws, d, sprites_moygfx=theirs, map_moymap="2 1\n0101\n")
    room = Room(monkeypatch)
    room.full = True
    _answer_mine(ws)
    _frames(ws, 3)
    assert _doc(ws, "paint") == drawn and "sprites.moygfx" in ws.run.project.unsaved
    assert (d / "sprites.moygfx").read_text() == theirs
    room.full = False
    _quiet(ws)
    assert _doc(ws, "paint") == drawn and not ws.run.project.unsaved
    ws.home.go_home()
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _show(ws, "paint")
    assert _doc(ws, "paint") == drawn


@pytest.mark.parametrize("answer", ["nothing asked", "the new one"])
def test_a_script_pushed_while_a_drawing_waits_for_room_is_a_step_of_undo(tmp_path, monkeypatch, answer):
    """Undone and redone once there is room, and the drawing stays."""
    room = Room(monkeypatch)
    ws, d = _opened(tmp_path, False, "code")
    _type(ws)
    _quiet(ws)
    typed = ws.editor.text()
    room.full = True
    if answer != "nothing asked":
        _type(ws)
        _quiet(ws)
    _show(ws, "paint")
    _stroke(3, 9)(ws)
    for _ in range(3):
        _quiet(ws)
    drawn = _doc(ws, "paint")
    _push(ws, d, main_py=PUSHED)
    if ws.confirm.open:
        _answer_new(ws)
        _frames(ws, 3)
    room.full = False
    for _ in range(3):
        _quiet(ws)
        _frames(ws, 3)
    assert not ws.run.project.unsaved and not (d / "journal" / "open.json").exists()
    _show(ws, "code")
    assert ws.editor.text() == PUSHED
    assert ws.history.undo() and ws.editor.text() == typed
    assert ws.history.redo() and ws.editor.text() == PUSHED
    assert _doc(ws, "paint") == drawn


@pytest.mark.parametrize("tab", ["code", "blocks", "paint"])
def test_a_change_the_store_refused_outlives_a_push_of_another_file(tmp_path, monkeypatch, tab):
    ws, d = _opened(tmp_path, False, "code", "py" if tab == "code" else "blocks")
    _show(ws, tab)
    room = Room(monkeypatch)
    room.full = True
    {"code": _type, "blocks": _block("red"), "paint": _stroke(3, 9)}[tab](ws)
    _quiet(ws)
    mine = _doc(ws, tab)
    assert ws.run.project.unsaved
    _push(ws, d, config_json='{"spd": 7}')
    assert _doc(ws, tab) == mine and ws.run.project.unsaved and not ws.confirm.open
    room.full = False
    ws.history.retry()
    _quiet(ws)
    ws.run.project.finish_code()
    assert not ws.run.project.unsaved
    ws.carts.synced()
    _frames(ws, 3)
    assert ws.run.project.config["spd"] == 7 and _doc(ws, tab) == mine
    ws.home.go_home()
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    _show(ws, tab)
    assert _doc(ws, tab) == mine and json.loads((d / "config.json").read_text())["spd"] == 7


def test_a_picture_the_person_has_none_of_stays_when_theirs_is_kept(tmp_path):
    ws, d = _opened(tmp_path, False, "code")
    _show(ws, "paint")
    _show(ws, "code")
    _type(ws)
    pushed = "9" * 128 + "\n" + "0" * 128
    _push(ws, d, main_py=PUSHED, sprites_moygfx=pushed)
    _answer_mine(ws)
    _frames(ws, 3)
    ws.home.go_home()
    assert (d / "main.py").read_text().startswith("# x\n") and (d / "sprites.moygfx").read_text() == pushed


def test_an_undo_not_written_yet_is_a_change_of_the_persons(tmp_path):
    ws, d = _opened(tmp_path, False, "map")
    _put(3, 5)(ws)
    _idle(ws)
    ws.history.active_history().clear()
    assert ws.history.undo()
    undone = _doc(ws, "map")
    theirs = _holds(ws)["map"].replace("5", "7")
    _push(ws, d, map_moymap=theirs)
    assert ws.confirm.open
    _answer_mine(ws)
    _frames(ws, 3)
    assert _doc(ws, "map") == undone and not ws.editor_app.unsaved()
    assert set(_holds(ws)["map"].split("\n", 1)[1]) <= set("0\n"), "as before the first tile"
    assert ws.history.undo()
    _idle(ws)
    assert _holds(ws)["map"] == theirs, "what was written over is an Undo away"


@pytest.mark.parametrize("base", ["py", "blocks"])
def test_what_the_editor_wrote_itself_is_nobody_elses(tmp_path, base):
    """Every tab's save, an undo of each and a new script: the shelf read
    again finds nothing moved, and the undo steps stand."""
    ws, d = _opened(tmp_path, False, "paint", base)
    for tab, edit in (("paint", _stroke(3, 9)), ("map", _put(3, 5)), ("scene", _place(80)),
                      ("music", lambda ws: ws.music_ui.musicedit.set_pitch(50)), ("code", _type)):
        _show(ws, tab)
        edit(ws)
        _idle(ws)
        ws.carts.synced()
        assert ws.history.undo(), tab
        _idle(ws)
        ws.carts.synced()
    assert ws.cards_layer.commit_newf("lib") == ""
    _idle(ws)
    ws.carts.synced()
    assert ws.said == [] and not ws.confirm.open


@pytest.mark.parametrize("front", ["settings", "another game"])
@pytest.mark.parametrize("typed", [False, True], ids=["clean", "typed"])
def test_a_push_with_the_editor_behind_another_window(tmp_path, front, typed):
    ws, d = _opened(tmp_path, True, "code")
    was = ws.editor.text()
    if typed:
        _type(ws)
    if front == "settings":
        ws.open_settings()
    else:
        ws.open(next(c for c in ws.carts.all if c["title"] == "Star Catcher"))
    _frames(ws, 3)
    assert ws.wm.input_kind() != "menu"
    asks = typed and front == "settings"    # another game's opening saved it
    _push(ws, d, main_py=PUSHED)
    _frames(ws, 5)
    assert ws.confirm.open == asks
    if asks:
        _answer_mine(ws)
        _frames(ws, 3)
    ws.wm.move_focus("menu")
    _frames(ws, 5)
    assert ws.editor.text() == ("# x\n" + was if asks else PUSHED)
    ws.home.go_home()
    assert (d / "main.py").read_text() == ("# x\n" + was if asks else PUSHED)


def test_a_read_only_project_shows_the_pushed_files(tmp_path):
    _fresh(tmp_path, "py")
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    ws.open_in_editor(_cart(ws), read_only=True)
    _show(ws, "code")
    d = Path(_cart(ws)["path"])
    _push(ws, d, main_py=PUSHED)
    assert ws.editor.text() == PUSHED and not ws.confirm.open


@both
@pytest.mark.parametrize("way", ["saved", "undone"])
def test_a_name_and_a_scene_made_after_the_shelf_was_read_again(tmp_path, desk, way):
    """The shelf shows the name, and the game opened from it has the scene:
    its entry is the one the Editor holds, read again or not."""
    ws, d = _opened(tmp_path, desk, "paint")
    ws.carts.synced()
    held = ws.editor_app.project.cart
    assert _cart(ws) is held
    p = ws.run.project
    scene = '[{"tag": "foe", "tile": 1, "x": 8, "y": 16}]'
    p.commit_manifest(title="Table of mine")
    p.commit_scene("main", scene)
    _quiet(ws)
    assert _cart(ws)["title"] == "Table of mine"
    if way == "undone":
        _tab(ws, "cards")
        while ws.history.undo():
            pass
        _quiet(ws)
    ws.open_in_editor(next(c for c in ws.carts.all if c["title"] == "Star Catcher"))
    _frames(ws)
    name = "Table" if way == "undone" else "Table of mine"
    assert _cart(ws)["title"] == name
    ws.open_in_editor(_cart(ws))
    _frames(ws)
    p = ws.run.project
    assert p.cart is held and p.cart["title"] == name
    assert p.scenes.names == ["main"] and "foe" in p.scenes.raw("main")


@both
def test_a_change_in_a_game_that_is_gone_is_said_to_be_lost(tmp_path, desk):
    ws, d = _opened(tmp_path, desk, "code")
    shutil.rmtree(d)
    ws.carts.synced()
    assert ws.said == ["This game was deleted"]
    _type(ws)
    _quiet(ws)
    assert ws.keep_everything() == ["Editor"]
    ws.home.go_home()
    assert ws.said == ["This game was deleted", "Your last change isn't saved"]
    assert not d.exists()


# -- the card's own volume -----------------------------------------------------------------

CARD = '''
import sys, os, vfs
sys.path[:0] = [@RUNTIME@]
import moy_store, project_store


class Disk:
    b = bytearray(8192 * 512)
    def read(self, block, buf, n):
        buf[:] = memoryview(self.b)[block * 512:(block + n) * 512]
    def write(self, block, buf, n):
        memoryview(self.b)[block * 512:(block + n) * 512] = buf
    def readblocks(self, block, buf):
        self.read(block, buf, len(buf) // 512)
    def writeblocks(self, block, buf):
        self.write(block, buf, len(buf) // 512)
    def ioctl(self, op, arg):
        return 8192 if op == 4 else (512 if op == 5 else 0)


d = Disk()
vfs.VfsFat.mkfs(d)
vfs.mount(moy_store.card(8192, d), "/sd")
for p in ("/sd/moybyte/a.moy", "/sd/moybyte/a.moy/scenes", "/sd/moybyte/a.moy/journal"):
    os.mkdir(p)
for f in ("main.py", "scenes/main.moyscene", "journal/journal.jsonl", "manifest.json"):
    with open("/sd/moybyte/a.moy/" + f, "w") as h:
        h.write("12345")


class P:
    cart = {"path": "/sd/moybyte/a.moy"}


print("STATS", sorted((f, st[0]) for f, st in project_store.ProjectStore._stats(P()).items()))
'''


def test_every_file_of_a_cart_on_the_card_is_looked_at(tmp_path):
    """The card's FAT knows no folder by a name with a slash at its end, as
    every file system of a computer does: there the Editor looked at nothing."""
    exe = require_unix_mp(board_model=True, why="CPython has no card volume.")
    script = tmp_path / "card.py"
    script.write_text(CARD.replace("@RUNTIME@", repr(runtime_tree())))
    out = subprocess.run([exe, "-X", "heapsize=16m", str(script)], capture_output=True, text=True, timeout=120)
    assert "STATS [('main.py', 5), ('scenes/main.moyscene', 5)]" in out.stdout, out.stdout + out.stderr
