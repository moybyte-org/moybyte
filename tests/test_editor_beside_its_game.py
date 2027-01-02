"""The Editor and a run of its game at once: each model (the notes, the sheet,
the map, the scenes, the settings, the blocks) has one owner, the project, so
an edit stands whatever started, ended or came in front meanwhile."""

import json
import random
from pathlib import Path
from types import SimpleNamespace

import pytest

import test_editor_random as T
from runtime import host_app, moy_carts, ticks

WAYS = ("as opened", "play", "restart")
LEFT = ("tab", "other", "behind", "play")


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr(ticks, "time", T.CLOCK)
    monkeypatch.setattr(host_app, "_seed_system_carts", moy_carts.ensure_dirs)
    T.SAVER[0] = False
    return lambda kind="blocks", root="d": T.Run(tmp_path / root, True, kind, T.Room(monkeypatch))


def _beside(r, way):
    """The game beside the Editor by Play, which goes on with one that runs, or
    started anew by Restart, and the Editor pressed again."""
    if way != "as opened":
        r.ws.editor_app.leave(restart=way == "restart", keys=False)
        T.frames(r.ws, 4)
        r.ws.wm.move_focus("menu")
        T.frames(r.ws, 2)


def _left(r, tab, left):
    """The tab left by `left`, and come back to."""
    ws = r.ws
    if left == "tab":
        r.tab("cards" if tab == "code" else "code")
    elif left == "play":
        _beside(r, "restart")
    elif left == "other":
        ws.open_in_editor(T.cart_of(ws, "Other"))
        T.frames(ws, 2)
        ws.open_in_editor(T.cart_of(ws))
    else:                               # another game in front, and the Editor's window drawn behind it
        ws.open(T.cart_of(ws, "Other"))
        for _ in range(2):
            ws.music_ui.build()
            ws.block_ui.build()
            T.frames(ws, 2)
        ws.wm.move_focus("menu")
        T.frames(ws, 2)
        if ws.confirm.open:             # no room for both games: the other one closes
            ws.confirm.answer()
            T.frames(ws, 2)
    T.frames(ws, 3)
    assert ws.wm.input_kind() == "menu" and ws.cart["path"] == r.path
    r.tab(tab)


@pytest.mark.parametrize("left", LEFT)
@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("tab", T.TABS)
def test_an_edit_beside_the_game_stands(desk, tab, way, left):
    """An edit, the game started, an edit, the tab left and come back to, one
    more edit, home: all are in the files, and the tab showed the first two."""
    r = desk("py" if tab == "code" else "blocks")
    ws, rnd = r.ws, random.Random(7)
    def edit():
        T.EDITS[tab](ws, rnd)
        T._touch(ws, tab)
        T.frames(ws, 2)
    r.tab(tab)
    edit()
    _beside(r, way)
    edit()
    want = r.seen()
    _left(r, tab, left)
    T.differ(want, r.seen(), "back at " + tab, ("grad", "code:main.py") if tab != "code" else ("grad",))
    edit()
    want = r.seen()
    ws.home.open_library()
    ws.home.go_home()
    T.frames(ws, 3)
    T.differ(want, T.on_card(r.path), "the files", ("grad", "code:main.py") if tab != "code" else ("grad",))


def test_an_editor_put_by_holds_no_notes(desk):
    """Another game in front has the room: the notes are in the file, and read
    again as the Editor is pressed. Refused by a full store they are kept."""
    r = desk()
    ws = r.ws
    r.tab("music")
    _note(ws, 0, 41)
    for full in (False, True):
        r.room.full = full
        _note(ws, 1, 45 + full)
        p = ws.editor_app.project
        ws.open_in_editor(T.cart_of(ws, "Other"))
        T.frames(ws, 2)
        assert (p._bank is not None) == full
        r.room.full = False
        ws.open_in_editor(T.cart_of(ws))
        T.frames(ws, 3)
        r.tab("music")
        assert [s[0] for s in ws.music_ui.musicedit.bank.sfx[0].steps[:2]] == [41, 45 + full]


def _note(ws, step, pitch):
    me = ws.music_ui.musicedit
    me.view, me.sfx_idx = me.SFX_VIEW, 0
    me.select_cursor(step)
    me.set_pitch(pitch)
    T._touch(ws, "music")
    T.frames(ws, 1)


def _pitches(r):
    text = (Path(r.path) / "sounds.json").read_text()
    return [s[0] for s in json.loads(text[text.index("{"):])["sfx"][0]["steps"][:2]]


def test_a_note_is_heard_and_kept_beside_the_game(desk):
    """The run started over the notes plays the ones on the page, and the file
    has both of two changed with a look at Code between."""
    r = desk()
    ws = r.ws
    r.tab("music")
    _note(ws, 0, 50)
    _beside(r, "restart")
    _note(ws, 0, 41)
    assert ws.run.audio.bank is ws.music_ui.musicedit.bank
    r.tab("code")
    r.tab("music")
    _note(ws, 1, 45)
    ws.home.open_library()
    ws.home.go_home()
    T.frames(ws, 3)
    assert _pitches(r) == [41, 45]


def test_the_notes_an_undo_brings_back_are_everyones(desk):
    """Undo past this visit reads the song again: the page, the run and the
    next save have that one."""
    r = desk()
    ws = r.ws
    r.tab("music")
    _note(ws, 0, 41)
    r.leave("home")
    ws = r.ws
    r.tab("music")
    _beside(r, "restart")
    was = ws.music_ui.musicedit.bank
    assert ws.history.undo()
    T.frames(ws, 3)
    bank = ws.music_ui.musicedit.bank
    assert bank is not was and bank is ws.run.audio.bank and bank.sfx[0].steps[0][0] != 41
    _note(ws, 1, 45)
    ws.editor_app.save_current()
    assert _pitches(r)[1] == 45 and _pitches(r)[0] != 41


def test_a_matchs_settings_are_the_runs_alone(desk, monkeypatch):
    """The other console's settings hold for the match: the game reads them,
    and the Editor saves none of them as the person's own."""
    r = desk("py")
    ws = r.ws
    r.tab("cards")
    ws.cards_layer.set_int("spd", 4)
    ws.editor_app.save_current()
    said = []
    real = ws.make_api
    monkeypatch.setattr(ws, "make_api", lambda cv, i, cfg, *a, **k: (said.append(dict(cfg)), real(cv, i, cfg, *a, **k))[1])
    monkeypatch.setattr(ws, "cart_has_perm", lambda p, *a: p == "multiplayer")
    ws.netplay = SimpleNamespace(config={"spd": 9}, dead=False)
    try:
        ws.start()
    finally:
        ws.netplay = ws.run.player.netplay = None
    assert said and said[-1]["spd"] == 9
    assert ws.run.project.config["spd"] == 4 and ws.editor_app.unsaved() == []


def test_a_picture_pushed_behind_another_game_is_taken(desk):
    """The Editor's own run plays nothing then: the files are read again and
    no sound is opened."""
    r = desk()
    r.step(("beside", 0))
    r.push(820480886)
    assert r.ws.wm.input_kind() == "menu"
