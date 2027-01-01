"""What a child made in Editor Junior is still there: over home and back, in
the full Editor's tabs, behind an Undo and beside another game. On a desk and
on a handheld, by the steps of junior_child.py's child."""

import json
from pathlib import Path

import pytest

from runtime import junior_kinds as K
from runtime import junior_rules as R
from junior_child import Child

BODIES = pytest.mark.parametrize("body", ["desk", "hand"])


@pytest.fixture
def child(tmp_path):
    def make(body="desk", start="new", name="a"):
        c = Child(tmp_path / name, body, start)
        c.strict = False
        return c
    return make


def _home(c):
    c.ws.still_now()
    c.ws.home.go_home()
    c.frames(3)


def _rest(c):
    """The edit saved, and main.py made of it."""
    c.ws.still_now()
    c.frames(3)
    c.ws.run.project.finish_code()
    c.frames(2)


def _level(c, n=1):
    c.ws.still_now()
    text = (Path(c.path) / ("scenes/level%d.moyscene" % n)).read_text()
    return [(r["tag"], r["x"] // 8) for r in json.loads(text)]


def _main(c):
    return (Path(c.path) / "main.py").read_text()


def _rules(c, page="hero"):
    return [s.when for s in R.strips(c.j.program(), page)]


def _put(c, key, *cells):
    c.take(("tab", "map"))
    c.take(("drawer", c.j.kinds().kind_of(key)))
    c.take(("stamp", key))
    for cell in cells:
        c._cell(*cell)


def _song(c):
    return c.j.musicview().song()["chords"]


def _hero_pixels(c):
    return c.j.kinds().painted(c.j.kinds().tile_of("hero"))


# -- home and back ------------------------------------------------------------------

@BODIES
def test_a_level_made_today_is_there_after_home(child, body):
    c = child(body)
    c.do_draw(0, 1, 1)
    c.take(("tab", "map"))
    c.take(("level", -1))
    _put(c, "hero", (5, 5), (9, 5))
    was = _level(c, 2)
    _home(c)
    c.reopen()
    assert c.j.mapview().count() == 2
    c.take(("level", -1))
    _home(c)
    assert _level(c, 2) == was


@BODIES
def test_a_name_given_today_is_on_the_shelf_after_home(child, body):
    c = child(body)
    c.take(("tab_full", "cards"))
    assert c.ws.run.project.commit_manifest(title="Cat Game")
    _home(c)
    assert [x["title"] for x in c.ws.carts.all if x["path"] == c.path] == ["Cat Game"]
    c.ws.open_in_editor(next(x for x in c.ws.carts.all if x["path"] == c.path))
    c.frames(4)
    assert c.ws.cart["title"] == "Cat Game"
    c.ws.run.project.commit_manifest(author="Ana")
    _home(c)
    assert json.loads((Path(c.path) / "manifest.json").read_text())["title"] == "Cat Game"
