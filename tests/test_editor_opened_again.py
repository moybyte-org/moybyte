"""A game opened again in the console it was left in. The shelf holds one dict
of each game, and the Editor edits that one (`CartManager.one`): what was made
after an undo, or after something else wrote the game's files, is there at the
next opening and stays there under the next key. What a full store refused
stays with its game while the console runs (`EditorApp.held`). And the
pause's save, which every one of those openings counts on, comes whoever has
the keys."""
import json
import os
import random
import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

import test_editor_random as T
from runtime import host_app, moy_carts, moy_journal, ticks
from store_room import Room

both = pytest.mark.parametrize("desk", [False, True], ids=["handheld", "desk"])


@pytest.fixture
def game(tmp_path, monkeypatch):
    monkeypatch.setattr(ticks, "time", T.CLOCK)
    monkeypatch.setattr(host_app, "_seed_system_carts", moy_carts.ensure_dirs)

    def make(desk, kind, late=False):
        """`late`: the saver writes beside the frames, as on a board."""
        r = T.Run(tmp_path, desk, kind, Room(monkeypatch))
        T.SAVER[0] = late
        moy_journal._native._save_hold(late)
        return r
    yield make
    T.SAVER[0] = False
    moy_journal._native._save_hold(False)


def _type(r, text, wait=3000):
    ws = r.ws
    ws.editor.goto_row(0, 0)
    ws.history.code_burst_open()
    for ch in text:
        ws.editor.key(13 if ch == "\n" else ord(ch))
    T._touch(ws, "code")
    T.frames(ws, 3, wait)


def _one_dict(ws):
    assert ws.cart is T.cart_of(ws) and ws.editor_app.project.cart is ws.cart


def _push(r, name, text):
    f = Path(r.path) / name
    f.write_text(text)
    t = time.time_ns() + 2 * 10 ** 9
    os.utime(f, ns=(t, t))
    r.ws.carts.synced([Path(r.path).name])
    T.frames(r.ws, 2)


@both
@pytest.mark.parametrize("way", T.AGAIN)
def test_lines_typed_after_an_undo_are_there_when_the_game_is_opened_again(game, desk, way):
    r = game(desk, "multi")
    r.tab("code")
    _type(r, "--first\n")
    r.leave("home")
    ws = r.ws
    r.tab("code")
    assert r.press("undo")
    T.frames(ws, 1)
    _type(r, "--second\n")
    _one_dict(ws)
    if way in ("shelf", "projects"):
        ws.home.go_home()
        T.frames(ws, 2)
    r.open(way)
    r.tab("code")
    assert ws.editor.text().startswith("--second\n")
    _type(r, "-")
    assert (Path(r.path) / "main.lua").read_text().startswith("---second\n")


@both
@pytest.mark.parametrize("kind", ["py", "blocks"])
@pytest.mark.parametrize("way", ["home", "x", "other"])
def test_work_after_a_name_is_undone_is_there_when_the_game_is_opened_again(game, desk, kind, way):
    r = game(desk, kind)
    r.tab("cards")
    r.ws.cards_layer.commit_meta("Table 9", "me")
    T._touch(r.ws, "cards")
    T.frames(r.ws, 3, 3000)
    r.leave("home")
    r.tab("cards")
    assert r.press("undo")
    T.frames(r.ws, 1)
    _one_dict(r.ws)
    assert T.cart_of(r.ws)["title"] == "Table"
    if kind == "py":
        r.tab("code")
        _type(r, "# mine\n")
    else:
        r.tab("blocks")
        was = r.seen()["blocks"]
        T.edit_blocks(r.ws, random.Random(3))
        assert r.seen()["blocks"] != was
    r.leave(way, "shelf")               # holds what was seen against the files and the tabs
    _one_dict(r.ws)


@pytest.mark.parametrize("tab", ["paint", "code"])
@pytest.mark.parametrize("how", ["settings", "projects", "game"])
def test_a_change_is_saved_while_another_window_has_the_keys(game, tab, how):
    r = game(True, "lua")
    ws = r.ws
    r.tab(tab)
    if how == "game":
        ws.editor_app.leave()
        T.frames(ws, 5)
        ws.wm.move_focus("menu")
        T.frames(ws, 2)
    k = "paint" if tab == "paint" else "code:main.lua"
    was = T.on_card(r.path)[k]
    if tab == "paint":
        ws.paint.n, ws.paint.color = 40, 9
        ws.paint.begin_stroke()
        ws.paint.paint(2, 2)
        ws.paint.end_stroke()
    else:
        ws.history.code_burst_open()
        for ch in "-- hi":
            ws.editor.key(ord(ch))
    T._touch(ws, tab)
    T.frames(ws, 1)
    assert T.on_card(r.path)[k] == was
    if how == "settings":
        ws.open_settings()
    elif how == "projects":
        ws.home.open_projects()
    else:
        ws.wm.move_focus("desktop")
    T.frames(ws, 1)                     # with no wait for a pause: they went elsewhere
    ws.run.project.saver_wait()
    assert ws.wm.input_kind() != "menu"
    assert T.on_card(r.path)[k] == r.seen()[k] != was


@both
def test_a_copy_has_the_last_change_in_it(game, desk):
    r = game(desk, "lua")
    ws = r.ws
    r.tab("code")
    ws.history.code_burst_open()
    for ch in "-- hi":
        ws.editor.key(ord(ch))
    T._touch(ws, "code")
    made = ws.carts.dup(T.cart_of(ws))
    assert T.on_card(made["path"])["code:main.lua"] == ws.editor.text()


@both
def test_a_game_renamed_on_the_computer_keeps_that_name(game, desk):
    """Its author is given in the Editor after: the whole manifest line is written."""
    r = game(desk, "py")
    man = json.loads((Path(r.path) / "manifest.json").read_text())
    man["title"] = "Table of theirs"
    _push(r, "manifest.json", json.dumps(man))
    _one_dict(r.ws)
    r.tab("cards")
    r.ws.cards_layer.commit_meta(r.ws.cart["title"], "me")
    T.frames(r.ws, 3, 3000)
    assert T.on_card(r.path)["title"] == ("Table of theirs", "me")
    assert T.cart_of(r.ws)["author"] == "me"


@both
def test_a_script_pushed_while_the_game_plays_is_the_one_edit_opens(game, desk):
    """The pause card's Edit hands over the run's own game, which was read
    before the push."""
    r = game(desk, "multi")
    ws = r.ws
    ws.home.go_home()
    ws.open(T.cart_of(ws))
    T.frames(ws, 3)
    _push(r, "main.lua", "--theirs\nfunction _draw() cls(2) end\n")
    plays = ws.cart
    ws.spine.exit_to_caller()
    T.frames(ws, 1)
    ws.open_in_editor(plays)
    T.frames(ws, 3)
    _one_dict(ws)
    r.tab("code")
    assert ws.editor.text().startswith("--theirs\n")
    _type(r, "-")
    assert (Path(r.path) / "main.lua").read_text().startswith("---theirs\n")


def test_a_program_looked_at_for_its_permissions_stays_whole_under_the_editor(game):
    """The services page reads a program's manifest off the shelf: the one the
    Editor has open keeps its blocks and its code."""
    from runtime.console_services import _unasked
    r = game(True, "blocks")
    ws = r.ws
    had = ws.cart["blocks"]
    assert had and "src" in ws.cart
    _unasked(ws, ws.cart)
    assert ws.cart.get("blocks") is had and "src" in ws.cart


def _make(ws, tab, n):
    if tab == "music":
        ws.music_ui.musicedit.select_cursor(0)
        ws.music_ui.musicedit.set_pitch(40 + n)
    elif tab == "map":
        me = ws.map_ui.mapedit
        me.brush = 9
        me.begin_edit()
        me.place(n, 1)
        me.end_edit()
    elif tab == "scene":
        ws.scene_ui.sceneedit.place(8 * n, 8)
        ws.scene_ui._sync_live()
    elif tab == "cards":
        ws.cards_layer.set_int("spd", n)
    else:
        ws.paint.n, ws.paint.color = 40, 9
        ws.paint.begin_stroke()
        ws.paint.paint(n, 2)
        ws.paint.end_stroke()
    T._touch(ws, tab)


@both
@pytest.mark.parametrize("tab", ["music", "map", "scene", "cards", "paint"])
@pytest.mark.parametrize("what", ["undone", "made"])
def test_what_waits_for_its_save_stands_when_another_file_is_pushed(game, desk, tab, what):
    """Within the pause: a step just undone, or one just made."""
    r = game(desk, "py")
    k = {"scene": "scene:main"}.get(tab, tab)
    r.tab(tab)
    for n in (1, 2):
        _make(r.ws, tab, n)
        T.frames(r.ws, 3, 3000)
    r.leave("home")                     # the steps are the journal's
    r.tab(tab)
    was = r.seen()[k]
    if what == "undone":
        assert r.press("undo")
    else:
        _make(r.ws, tab, 3)
    T.frames(r.ws, 1)
    now = r.seen()[k]
    assert now != was
    _push(r, "main.py", (Path(r.path) / "main.py").read_text() + "# theirs\n")
    assert not r.ws.confirm.open and r.seen()[k] == now
    r.leave("home")
    got = T.on_card(r.path)
    assert got[k] == now and got["code:main.py"].endswith("# theirs\n")


def _edit(r, tab, seed=0, wait=3000):
    """An edit in `tab` that the game did not have; what it is with it."""
    was = r.seen()
    if tab == "code":
        _type(r, "--%d\n" % seed, wait)
    elif tab == "blocks":
        for n in range(seed, seed + 20):
            T.edit_blocks(r.ws, random.Random(n))
            if r.seen()["blocks"] != was["blocks"]:
                break
    else:
        _make(r.ws, tab, 4 + seed % 4)
    now = r.seen()
    assert now != was
    return now


def _refused(r, tab, seed=3):
    """An edit in `tab` with no room left on the store; what the game is with it."""
    r.tab(tab)
    r.room.full = r.was_full = True
    return _edit(r, tab, seed)


def _is(r, want):
    for t in r.tabs:
        r.tab(t)
    T.differ(want, r.seen(), "the game opened again", r.made(T.on_card(r.path)))


full_tabs = pytest.mark.parametrize("kind, tab", [
    ("multi", "paint"), ("multi", "map"), ("multi", "scene"), ("multi", "code"), ("multi", "music"),
    ("blocks", "blocks"), ("blocks", "cards"), ("blocks", "music")])


@both
@full_tabs
@pytest.mark.parametrize("way", ["home", "pick", "other", "play"])
def test_a_change_with_no_room_for_it_is_there_when_the_game_is_opened_again(game, desk, kind, tab, way):
    """And a cart deleted, the pause saves it without another key."""
    r = game(desk, kind)
    ws = r.ws
    want = _refused(r, tab)
    if way == "home":
        ws.home.go_home()
    elif way == "other":
        ws.open_in_editor(T.cart_of(ws, "Other"))
        T.frames(ws, 3)
        ws.home.go_home()
    elif way == "play":
        ws.editor_app.leave()
        T.frames(ws, 3)
        ws.home.go_home()
    T.frames(ws, 3)
    r.open()
    _is(r, want)
    assert ws.run.project.unsaved and ws.editor_app.held(ws.cart) is ws.run.project
    r.room.full = False
    r.pause()
    T.differ(want, T.on_card(r.path), "the files", r.made(T.on_card(r.path)))
    assert not ws.editor_app.held() and ws.keep_everything() == []


@both
@pytest.mark.parametrize("way", ["home", "other", "tab"])
@pytest.mark.parametrize("kind, tab", [("multi", "paint"), ("multi", "map"), ("multi", "scene"),
                                       ("multi", "code"), ("multi", "music"), ("blocks", "blocks"),
                                       ("blocks", "cards")])
def test_a_step_undone_with_no_room_for_it_stays_undone(game, desk, kind, tab, way):
    """The card is full by the time of an Undo: the game is without that step
    when it is opened again, and its files once there is room."""
    r = game(desk, kind)
    r.tab(tab)
    was = r.seen()
    _refused(r, tab)
    r.room.full = False
    r.pause()
    assert not r.ws.run.project.unsaved and T.on_card(r.path) != was
    r.leave("home")                     # (a new console)
    ws = r.ws
    r.tab(tab)
    r.room.full = True
    assert r.press("undo")
    T.frames(ws, 3, 3000)
    T.differ(was, r.seen(), "undone", r.made(was))
    if way == "tab":
        other = "music" if tab != "music" else "map"
        r.tab(other)
        _make(ws, other, 5)
        T.frames(ws, 3, 3000)
        was = dict(was, **{other: r.seen()[other]})
    elif way == "other":
        ws.open_in_editor(T.cart_of(ws, "Other"))
        T.frames(ws, 3)
    ws.home.go_home()
    T.frames(ws, 3)
    r.open()
    _is(r, was)
    r.room.full = False
    r.pause()
    T.differ(was, T.on_card(r.path), "the files", r.made(T.on_card(r.path)))
    assert not ws.editor_app.held() and ws.keep_everything() == []


@pytest.mark.parametrize("desk, late", [(False, False), (False, True), (True, True)],
                         ids=["handheld", "handheld-late", "desk-late"])
@pytest.mark.parametrize("saved", [False, True], ids=["undo-room", "room-undo"])
@full_tabs
def test_undo_back_to_a_refused_change_keeps_it(game, desk, late, kind, tab, saved):
    """The card is full, a change is refused, the game left and opened again;
    one more edit and its Undo, before there is room or after: what the page
    shows is what the card gets."""
    r = game(desk, kind, late)
    want = _refused(r, tab)
    r.leave("home", "shelf")
    ws = r.ws
    r.tab(tab)
    _edit(r, tab, 20)
    for undo in ((False, True) if saved else (True, False)):
        if undo:
            assert r.press("undo")
            T.frames(ws, 1)
        else:
            r.room.full = False
            r.pause()
    T.differ(want, r.seen(), "undone", r.made(T.on_card(r.path)))
    r.leave("home")
    T.differ(want, T.on_card(r.path), "the files", r.made(T.on_card(r.path)))


@pytest.mark.parametrize("desk, late", [(False, False), (False, True), (True, True)],
                         ids=["handheld", "handheld-late", "desk-late"])
@pytest.mark.parametrize("way", ["home", "other", "stay"])
@full_tabs
def test_undo_goes_past_a_refused_change_once_it_is_saved(game, desk, late, kind, tab, way):
    """One change saved and the next refused. Till there is room Undo is dark
    where it would go past it, and then it is a step like any other: taken
    back alone, and brought back."""
    r = game(desk, kind, late)
    r.tab(tab)
    saved = _edit(r, tab, 30)
    r.pause()
    want = _refused(r, tab, 60)
    if way == "other":
        r.leave("other", "shelf")
    elif way == "home":
        r.leave("home", "shelf")
    ws = r.ws
    r.tab(tab)
    hist = ws.history
    while hist.active_history() is not None and hist.active_history().can_undo():
        assert hist.can_undo() and r.press("undo")       # what the open tab still has in RAM
        T.frames(ws, 1)
    at = r.seen()
    for _ in range(3):
        assert not hist.can_undo() and not r.press("undo")
        T.frames(ws, 3, 3000)
        T.differ(at, r.seen(), "undone", r.made(T.on_card(r.path)))
    while hist.can_redo():
        assert r.press("redo")
        T.frames(ws, 1)
    T.differ(want, r.seen(), "redone", r.made(T.on_card(r.path)))
    r.room.full = False
    r.pause()
    T.differ(want, T.on_card(r.path), "the files", r.made(T.on_card(r.path)))
    assert hist.can_undo() and r.press("undo")
    T.frames(ws, 1)
    T.differ(saved, r.seen(), "undone with room", r.made(T.on_card(r.path)))
    r.pause()
    assert hist.can_redo() and r.press("redo")
    r.pause()
    T.differ(want, r.seen(), "redone with room", r.made(T.on_card(r.path)))
    r.leave("home")
    T.differ(want, T.on_card(r.path), "the next day", r.made(T.on_card(r.path)))


@both
@pytest.mark.parametrize("day", [False, True])
def test_an_actor_taken_back_before_the_game_was_left_stays_away(game, desk, day):
    """The list of scenes is a file of its own in the history, and the save
    of the scene without its actor had put it one further."""
    r = game(desk, "blocks", late=True)         # it comes with a scene
    for wait in (3000, 0):
        r.tab("scene")
        was = T.on_card(r.path)
        _make(r.ws, "scene", 5)
        T._touch(r.ws, "scene")
        T.frames(r.ws, 3, wait)
        T._touch(r.ws, "scene")
        assert r.ws.history.undo()
        T.frames(r.ws, 3, 3000)
        T.differ(was, T.on_card(r.path), "undone")
        r.leave("home", None if day else "shelf")
    T.differ(was, T.on_card(r.path), "opened again")
    T.differ(was, T.in_ram(r.ws), "the page")


@pytest.mark.parametrize("tab", ["paint", "map", "scene", "code", "music", "blocks", "cards"])
def test_a_step_told_wrong_is_not_written_for_what_the_page_shows(game, tab):
    """What a page undone holds goes into its file, whatever step its place
    is said to be: one told is held against the page first."""
    r = game(False, "blocks" if tab in ("blocks", "cards") else "py")
    r.tab(tab)
    _edit(r, tab)
    T.frames(r.ws, 3, 3000)
    r.leave("home", "shelf")
    r.tab(tab)
    was = r.seen()
    _edit(r, tab, 1)
    T._touch(r.ws, tab)
    assert r.ws.history.undo()
    hist = r.ws.history.active_history()
    hist.opened(0)
    hist._marks[0] = (hist._pos, 1, False)      # the game before the first edit
    hist.walked = True
    T.frames(r.ws, 3, 3000)
    T.differ(was, T.on_card(r.path), "on the card", ("grad", "code:main.py") if tab == "blocks" else ())


def _other(name, text):
    """What something else makes of a file's `text`."""
    if name.endswith((".moygfx", ".moymap")):
        head, _, rows = text.partition("\n") if name.endswith("map") else ("", "", text)
        return head + "\n" * bool(head) + "b" + rows[1:]
    if name.startswith("main."):
        return ("-- " if name.endswith("lua") else "# ") + "theirs\n" + text
    doc = json.loads(text)
    if name.startswith("scenes/"):
        doc.append({"tag": "theirs", "tile": 1, "x": 8, "y": 8})
    elif name == "sounds.json":
        doc["sfx"][0]["speed"] = 30
    elif name == "blocks.json":
        doc["vars"].append("theirs")
    else:
        doc["spd"] = 8
    return json.dumps(doc)


@both
def test_an_undo_does_not_go_over_what_something_else_wrote_since(game, desk):
    """A Lua script's step is written at the press: where the file is not the
    one the Editor read, it shows that one and takes no step."""
    r = game(desk, "lua")
    r.tab("code")
    for n in (0, 1):
        _edit(r, "code", n)
        r.pause()
    r.leave("home", "shelf")
    r.tab("code")
    f = Path(r.path) / "main.lua"
    theirs = _other("main.lua", f.read_text())
    f.write_text(theirs)
    os.utime(f, ns=(1, 10 ** 18))
    assert not r.ws.history.undo()
    T.frames(r.ws, 2)
    assert r.ws.editor.text() == theirs == f.read_text()
    assert r.press("undo")
    r.pause()
    assert r.ws.editor.text() == f.read_text() == theirs.replace("-- theirs\n", "")


def _title(r, text):
    r.tab("cards")
    r.ws.cards_layer.commit_meta(text, "me")
    T._touch(r.ws, "cards")
    T.frames(r.ws, 3, 3000)


@both
@pytest.mark.parametrize("way", ["room", "left"])
def test_a_script_from_the_computer_is_read_once_nothing_waits(game, desk, way):
    """A title the full card refused keeps the scripts from being read again:
    nothing says that the Editor shows the new one till it does."""
    r = game(desk, "lua", late=True)
    r.tab("code")
    r.room.full = r.was_full = True
    _title(r, "Mine")
    ws, said, notice = r.ws, [], r.ws.notices.notice
    ws.notices.notice = lambda *a, **k: (said.append(a[0]), notice(*a, **k))
    theirs = "-- theirs\n" + (Path(r.path) / "main.lua").read_text()
    _push(r, "main.lua", theirs)
    assert said == ["Your last change isn't saved"]
    if way == "left":
        r.leave("home", "shelf")
    r.room.full = False
    r.pause()
    T.frames(ws, 5)
    assert said[1:] == (["The game changed"] if way == "room" else said[1:])
    r.tab("code")
    assert ws.editor.text() == theirs
    _type(r, "--mine\n")
    assert (Path(r.path) / "main.lua").read_text() == "--mine\n" + theirs
    assert json.loads((Path(r.path) / "manifest.json").read_text())["title"] == "Mine"


@both
@pytest.mark.parametrize("late", [False, True])
@pytest.mark.parametrize("how", ["edit", "undo", "edit undo", "undo edit", "undo undo", "again undo", "again edit"])
@pytest.mark.parametrize("kind, tab, name", [
    ("multi", "paint", "sprites.moygfx"), ("multi", "map", "map.moymap"), ("multi", "scene", "scenes/main.moyscene"),
    ("py", "code", "main.py"), ("multi", "music", "sounds.json"), ("blocks", "blocks", "blocks.json"),
    ("blocks", "cards", "config.json"), ("blocks", "blocks", "main.py")])
def test_no_save_goes_over_what_something_else_wrote_since(game, desk, late, kind, tab, name, how):
    """A file the Editor never heard was written over: what it held is a step
    of Undo before the save, of an edit, of an undone step and of edits
    after one."""
    r = game(desk, kind, late)
    r.tab(tab)
    _edit(r, tab)
    r.pause()
    _edit(r, tab, 1)
    r.pause()
    for n, step in enumerate(how.split()):
        if step == "undo":
            assert r.press("undo")
        elif step == "again":
            r.leave("home", "shelf")
            r.tab(tab)
        else:
            _edit(r, tab, 2 + n, wait=33)
    T.frames(r.ws, 1)
    now, f = r.seen(), Path(r.path) / name
    theirs = _other(name, f.read_text())
    f.write_text(theirs)
    os.utime(f, ns=(1, 10 ** 18))               # (and nobody says so)
    r.pause()
    T.differ(now, T.on_card(r.path), "saved", r.made(T.on_card(r.path)))
    held = [moy_journal.journal_snap(str(r.path), e["seq"]) for e in moy_journal.journal_list(str(r.path), name)]
    if name == "blocks.json":                   # (a step of blocks is the program alone)
        held = [moy_carts.program_of(json.loads(t)) for t in held]
        theirs = moy_carts.program_of(json.loads(theirs))
    assert theirs in held
    assert f.stat().st_mtime_ns != 10 ** 18


@both
@pytest.mark.parametrize("undo", [False, True])
def test_a_title_taken_back_on_a_full_card_leaves_nothing_unsaved(game, desk, undo):
    """...so a sleep or a restart once there is room says nothing of it."""
    r = game(desk, "lua", late=True)
    r.room.full = r.was_full = True
    was = json.loads((Path(r.path) / "manifest.json").read_text())["title"]
    _title(r, "Mine")
    assert r.ws.run.project.unsaved
    if undo:
        assert r.press("undo")
    else:
        _title(r, was)
    r.room.full = False
    r.pause()
    assert not r.ws.run.project.unsaved and r.ws.keep_everything() == []


@both
@pytest.mark.parametrize("forgotten", [False, True])
@pytest.mark.parametrize("tab", ["paint", "map", "scene", "code", "music", "cards"])
def test_no_game_gets_what_was_made_in_another(game, desk, tab, forgotten):
    """Two games with a refused change each, and the Editor left: before the
    sleep each is saved as it is, also where nobody let go of the second one's
    editors (`forgotten`)."""
    r = game(desk, "lua" if tab == "cards" else "multi")
    ws, other = r.ws, T.cart_of(r.ws, "Other")
    want = _refused(r, tab)
    ws.open_in_editor(other)
    T.frames(ws, 3)
    r.tab(tab)
    was = T.on_card(other["path"])
    _make(ws, tab, 5) if tab != "code" else _type(r, "--other\n")
    T.frames(ws, 3, 3000)
    theirs = dict(was, **T.in_ram(ws))
    assert theirs != was and ws.run.project.unsaved
    open_ = {"music_ui": "musicedit", "scene_ui": "sceneedit", "map_ui": "mapedit", "block_ui": "blocks_ed"}
    eds = {n: getattr(getattr(ws, n), a) for n, a in open_.items()}
    eds["editor"], eds["paint"] = ws.editor, ws.paint
    ws.home.go_home()
    T.frames(ws, 3)
    if forgotten:
        for n, ed in eds.items():
            setattr(*((getattr(ws, n), open_[n]) if n in open_ else (ws, n)), ed)
            if ed is not None:
                ed.dirty = True
    ws.keep_everything()
    r.room.full = False
    assert ws.keep_everything() == []
    T.differ(want, T.on_card(r.path), "the first game")
    T.differ(theirs, T.on_card(other["path"]), "the second game", ("grad",))


@both
def test_two_games_wait_for_room_and_a_deleted_cart_makes_it(game, desk):
    """A restart asks while they wait; nothing of either is pushed out."""
    r = game(desk, "multi")
    ws = r.ws
    one = _refused(r, "paint")
    ws.open_in_editor(T.cart_of(ws, "Other"))
    T.frames(ws, 3)
    ws.cards_layer.commit_meta("Other one", "me")
    T._touch(ws, "cards")
    T.frames(ws, 3, 3000)
    ws.home.go_home()
    T.frames(ws, 3)
    assert ws.keep_everything() == ["Editor"]
    assert len(ws.editor_app.held()) == 2
    r.room.full = False
    made = ws.carts.new("lua")
    ws.carts.delete(made)
    assert not ws.editor_app.held() and ws.keep_everything() == []
    T.differ(one, T.on_card(r.path), "the files")
    assert T.on_card(T.cart_of(ws, "Other")["path"])["title"] == ("Other one", "me")


def test_a_game_that_needs_the_memory_a_change_waits_in_says_so(game, monkeypatch):
    """A compiled game with no room beside the console takes its memory, the
    games that wait with it: it does not start, and says why."""
    r = game(False, "multi")
    ws = r.ws
    want = _refused(r, "paint")
    ws.home.go_home()
    T.frames(ws, 3)
    gone = []
    monkeypatch.setitem(sys.modules, "moy_kernel", NS(stop=lambda: gone.append(1), resume=lambda rec: None))
    stops = [None] * 11 + ["stops", None]
    big = {"title": "Big", "path": "/x/big.moy"}
    assert not ws.run.player.pace.stop_for(1, big, stops) and not gone
    assert ws.notice_up[:2] == ("Can't save Editor", "This game needs the memory it is in")
    r.open()
    _is(r, want)
    ws.home.go_home()
    r.room.full = False
    assert ws.run.player.pace.stop_for(1, big, stops) and gone
    T.differ(want, T.on_card(r.path), "the files", r.made(T.on_card(r.path)))


def test_a_game_deleted_with_a_change_that_waits_is_not_written_again(game):
    r = game(False, "multi")
    ws = r.ws
    _refused(r, "paint")
    ws.home.go_home()
    r.room.full = False
    ws.carts.delete(T.cart_of(ws))
    assert not ws.editor_app.held() and not Path(r.path).exists()
    assert ws.keep_everything() == [] and not Path(r.path).exists()


@both
def test_a_change_that_waits_goes_on_through_a_run_and_an_app(game, desk):
    """The game played from the shelf, an app opened after it, and the game in
    the Editor again."""
    r = game(desk, "multi")
    ws = r.ws
    want = _refused(r, "map")
    ws.home.go_home()
    T.frames(ws, 2)
    ws.open(T.cart_of(ws))
    T.frames(ws, 3)
    ws.spine.exit_to_caller()
    T.frames(ws, 2)
    app = ws.app_layers[0]
    ws.spine.open_app(app, T.cart_of(ws, "Other"))
    T.frames(ws, 2)
    ws.home.go_home()
    T.frames(ws, 2)
    r.open()
    _is(r, want)


def test_a_change_that_waits_goes_over_nothing_another_wrote_since(game):
    """Room again, a cart is deleted: the pushed map stays till the person, who
    opens the game, is asked which one."""
    r = game(False, "blocks")
    ws = r.ws
    want = _refused(r, "map")
    ws.home.go_home()
    r.room.full = False
    f = Path(r.path) / "map.moymap"
    theirs = f.read_text()[:-4] + "0a0\n"
    _push(r, "map.moymap", theirs)
    ws.carts.delete(ws.carts.new("lua"))
    assert f.read_text() == theirs
    r.open()
    assert ws.confirm.open and ws.editor_app.asked
    ws.confirm.picked(0)
    T.frames(ws, 3)
    _is(r, want)
    ws.home.go_home()
    assert T.on_card(r.path)["map"] == want["map"]
