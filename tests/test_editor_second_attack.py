"""Ways a change a person made in the Editor is gone, or one they took back is
in the game: each test is the shortest steps of one. Three small games stand on
the shelf (`Person`), the card can be full, and the saver is late, as on a board."""
import json
import os
import random
from pathlib import Path

import pytest

from runtime import host_app, moy_carts, moy_journal, ticks
from tests import test_editor_random as T
from tests.junior_child import Child
from tests.store_room import Room

MAIN = "function _draw() cls(1) end\n"


@pytest.fixture(autouse=True)
def late_saver(monkeypatch):
    monkeypatch.setattr(T, "SAVER", [True])
    moy_journal._native._save_hold(True)
    yield
    moy_journal._native._save_hold(False)


class Person:
    def __init__(self, root, monkeypatch, desk=False):
        monkeypatch.setattr(ticks, "time", T.CLOCK)
        monkeypatch.setattr(host_app, "_seed_system_carts", moy_carts.ensure_dirs)
        self.root, self.desk = root, desk
        carts = root / "carts"
        moy_carts.ensure_dirs(str(carts))
        for name in ("One", "Two"):
            d = carts / ("local.%s.moy" % name.lower())
            d.mkdir()
            (d / "manifest.json").write_text(json.dumps(
                {"format": "moy-1", "title": name, "main": "main.lua", "runtime": "lua", "type": "game",
                 "id": "local." + name.lower(), "sources": ["lib.lua", "main.lua"]}))
            (d / "main.lua").write_text(MAIN)
            (d / "lib.lua").write_text("function helper() end\n")
        T._copy_seed(carts, "moybyte.catch_the_stars.moy", "local.blocky.moy", "Blocky")
        self.room = Room(monkeypatch)
        self.ws = T.boot(root, desk)

    def path(self, name):
        return Path(self.root) / "carts" / ("local.%s.moy" % name.lower())

    def frames(self, n=1, ms=33):
        T.frames(self.ws, n, ms)

    def open(self, name, tab):
        cart = next(c for c in self.ws.carts.all if c["path"] == str(self.path(name)))
        self.ws.open_in_editor(cart)
        self.frames(3)
        self.name = name
        self.tab(tab)

    def tab(self, tab):
        T.Run.tab(self, tab)

    def up(self):
        return self.name

    def edit(self, seed):
        """One change in the tab that shows, which changes the game."""
        was, r = self.page(), random.Random(seed)
        for _ in range(30):
            T.EDITS[self.ws.editor_app.tab](self.ws, r)
            self.frames()
            if self.page() != was:
                return self.page()
        raise AssertionError("no change was made")

    def rest(self):
        self.frames(3, 3000)

    def space(self):
        """The card has room again, and the console has time to notice."""
        self.room.full = False
        self.rest()
        self.frames(75, 1000)

    def undo(self, redo=False):
        h = self.ws.history
        h.edit_ms = T.CLOCK.t
        done = h.redo() if redo else h.undo()
        self.frames(2)
        return done

    def home(self):
        self.ws.home.go_home()
        self.frames(2)

    def next_day(self):
        self.home()
        self.ws.keep_everything()
        self.ws = T.boot(self.root, self.desk)

    def page(self):
        self.ws.history._seal_active_local()
        got = T.on_card(str(self.path(self.name)))
        got.update(T.in_ram(self.ws))
        return {k: v for k, v in got.items() if k != "grad"}

    def card(self, name):
        return {k: v for k, v in T.on_card(str(self.path(name))).items() if k != "grad"}


@pytest.fixture
def person(tmp_path, monkeypatch):
    return lambda desk=False: Person(tmp_path, monkeypatch, desk)


DESK = pytest.mark.parametrize("desk", [False, True], ids=["handheld", "desk"])


@DESK
@pytest.mark.parametrize("tab,key", [("map", "map"), ("code", "code:main.lua")])
def test_a_refused_change_outlives_an_undo_of_the_change_after_it(person, desk, tab, key):
    p = person(desk)
    p.open("One", tab)
    p.edit(1)
    p.rest()
    p.room.full = True
    first = p.edit(2)[key]
    p.rest()
    p.home()
    p.open("One", tab)
    assert p.page()[key] == first
    p.edit(3)
    p.undo()
    assert p.page()[key] == first
    p.space()
    p.next_day()
    assert p.card("One")[key] == first


@DESK
@pytest.mark.parametrize("tab,key", [("paint", "paint"), ("map", "map"), ("code", "code:main.lua"), ("music", "music")])
def test_undo_on_a_full_card_takes_one_change_and_redo_brings_it_back(person, desk, tab, key):
    p = person(desk)
    p.open("One", tab)
    saved = p.edit(1)[key]
    p.rest()
    p.room.full = True
    refused = p.edit(2)[key]
    p.rest()
    p.home()
    p.open("One", tab)
    assert p.page()[key] == refused
    if p.undo():
        assert p.page()[key] == saved, "one Undo took more than one change"
        p.undo(redo=True)
    assert p.page()[key] == refused, "Redo does not bring the refused change back"


@pytest.mark.parametrize("body", ["hand", "desk"])
def test_undo_in_junior_on_a_full_card_takes_one_drawing(tmp_path, monkeypatch, body):
    c = Child(str(tmp_path), body, "new", True)
    c.do_draw(100, 200, 300)
    c.frames(200)
    saved = c.game()
    c.room = Room(monkeypatch)
    c.room.full = True
    c.do_draw(400, 500, 600)
    refused = c.game()
    assert refused != saved
    c.frames(200)
    c.ws.history.edit_ms = 0
    if c.j.can_undo() and c.j.undo(False):
        c.frames(3)
        assert c.game() == saved, "one Undo took more than one drawing"
        c.j.undo(True)
        c.frames(3)
    assert c.game() == refused


@DESK
def test_a_computer_s_script_shows_though_another_text_was_refused(person, desk):
    p = person(desk)
    p.open("One", "code")
    p.tab("cards")
    p.room.full = True
    p.ws.cards_layer.commit_meta("One 7", "me")
    T._touch(p.ws, "cards")
    p.rest()
    f = p.path("One") / "main.lua"
    f.write_text("-- FROM THE COMPUTER\n" + MAIN)
    os.utime(f, ns=(1, 10 ** 18))
    p.ws.carts.synced([p.path("One").name])
    p.frames(2)
    assert p.ws.notice_up is not None
    p.space()
    p.tab("code")
    p.ws.text.open_code_file("main.lua")
    p.frames(2)
    assert p.ws.editor.text().startswith("-- FROM THE COMPUTER")


@DESK
def test_a_refused_block_is_a_step_of_its_own(person, desk):
    p = person(desk)
    p.open("Blocky", "blocks")
    saved = p.edit(5)["blocks"]
    p.rest()
    p.room.full = True
    refused = p.edit(6)["blocks"]
    p.rest()
    p.home()
    p.open("Blocky", "blocks")
    p.space()
    assert p.page()["blocks"] == refused
    assert p.undo()
    assert p.page()["blocks"] == saved, "one Undo took more than one change"
    p.undo(redo=True)
    assert p.page()["blocks"] == refused


@DESK
@pytest.mark.parametrize("tab,key", [("music", "music"), ("map", "map"), ("paint", "paint")])
def test_a_refused_change_is_written_into_its_own_game(person, desk, tab, key):
    p = person(desk)
    p.room.full = True
    p.open("One", tab)
    one = p.edit(3)[key]
    p.open("Two", tab)
    two = p.edit(9)[key]
    assert one != two
    p.home()
    p.ws.keep_everything()          # a sleep, a restart, the card given to a computer
    p.space()
    p.home()
    p.ws.keep_everything()
    assert p.card("Two")[key] == two
    assert p.card("One")[key] == one, "it has the other game's" if p.card("One")[key] == two else "it is gone"


@DESK
def test_an_undone_actor_stays_undone_after_the_game_was_opened_again(person, desk):
    p = person(desk)
    p.open("Blocky", "scene")
    key = next(k for k in p.page() if k.startswith("scene:"))
    empty = p.page()[key]
    p.edit(1)
    p.rest()
    assert p.undo() and p.page()[key] == empty
    p.rest()
    p.next_day()
    p.open("Blocky", "scene")
    assert p.page()[key] == empty
    p.edit(2)
    assert p.undo() and p.page()[key] == empty
    p.rest()
    assert p.card("Blocky")[key] == empty, "the card has an undone actor"
    p.next_day()
    p.open("Blocky", "scene")
    assert p.page()[key] == empty


@DESK
def test_a_block_made_after_a_refused_text_is_kept_or_not_taken(person, desk):
    p = person(desk)
    p.open("Blocky", "code")
    p.room.full = True
    p.edit(122216105)
    p.rest()
    p.tab("blocks")
    try:
        made = p.edit(3)["blocks"]
    except AssertionError:
        return                      # the tab is read-only, as where the text was saved
    p.space()
    p.tab("paint")
    p.next_day()
    assert p.card("Blocky")["blocks"] == made


@pytest.mark.parametrize("way", ["close", "home"])
def test_a_theme_the_full_card_refused_is_not_left_in_silence(tmp_path, monkeypatch, way):
    from tests.test_theme_mode import _frames, _open, _package
    from tests.ws_helpers import build_ws
    ws = build_ws(tmp_path)
    ws.open_appearance()
    _frames(ws)
    doc = _open(ws)
    _frames(ws)
    new = json.loads(doc.ed.text())
    new["colors"]["dark"]["panel"] = 0
    full, save = [True], ws.carts_store.save_package

    def refuse(*a, **k):
        if full[0]:
            raise OSError(28)
        return save(*a, **k)

    monkeypatch.setattr(ws.carts_store, "save_package", refuse)
    doc.ed.set_text(json.dumps(new, indent=2))
    doc.ed.dirty = True
    ws.history.edit_ms = ticks._ticks_ms() - 99999
    _frames(ws, 3)
    {"close": ws.editor_app.close_theme, "home": ws.home.go_home}[way]()
    _frames(ws, 3)
    told = ws.notice_up
    full[0] = False
    ws.keep_everything()
    kept = json.loads((_package(ws) / "theme.json").read_text()) == new
    assert kept or told is not None or ws.editor_app.theme is not None, "the text is gone and nothing said so"
