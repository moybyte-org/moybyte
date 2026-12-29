"""What "home" is, in one place, and who the console is for, in one place.

`Home.land` is the one way back to a mode's root and `Home.shown` the one
question "is the home what shows"; `ws.who` (console_home.Everyone, Kids) holds
every way the kids desk differs. A surface that names the home's route kind,
or asks whether this is a child's console, is a second place that a new kind
of home would have to be taught."""

import re
from pathlib import Path

import pytest

from runtime import console_home
from ws_helpers import build_desktop_ws, build_ws

ROOT = Path(__file__).resolve().parent.parent
SOURCES = sorted(p for d in ("runtime", "device") for p in (ROOT / d).rglob("*.py"))
HOME_KIND = re.compile(r'''top_is\(\s*["']launcher["']|screen\s*[!=]=\s*["']launcher["']|root_kind\(\)''')

# Who may ask by the kind itself: the home's own three verbs, and the task
# manager's return, a kind it keeps.
ASKS = {"console_home.py": 3, "console.py": 1}


def _code(path):
    """`path`'s lines with their comments and prose out."""
    src = re.sub(r'"""(?:.|\n)*?"""', '""', path.read_text(encoding="utf-8"))
    return [re.sub(r"(^|\s)#.*", "", ln) for ln in src.splitlines()]


def test_the_home_is_named_by_its_own_verbs_alone():
    found = {}
    for p in SOURCES:
        for ln in _code(p):
            if HOME_KIND.search(ln):
                found[p.name] = found.get(p.name, 0) + 1
    assert found == ASKS, "ask ws.home.shown(), and go back with ws.home.land()"


def test_nobody_asks_whether_it_is_a_childs_console():
    """`who.kids` is the switch's value, for the switch and Settings' page
    under it: a new difference is a value of `Everyone`."""
    asks = {p.name for p in SOURCES for ln in _code(p) if re.search(r"\bwho\.kids\b|\.kids_desk\b", ln)}
    assert asks == {"console_settings.py", "console_spine.py", "settings_rows.py", "setup_ui.py"}


def test_everything_a_child_changes_is_a_value_everyone_has():
    def values(c):
        return {k for k in vars(c) if not k.startswith("__")}
    assert values(console_home.Kids) == values(console_home.Everyone)


@pytest.mark.parametrize("build,root", [(build_ws, "launcher"), (build_desktop_ws, "desk")])
def test_each_way_back_lands_on_the_modes_root(tmp_path, build, root):
    ws = build(tmp_path)
    for go in (ws.home.go_home, ws.home.land):
        ws.open_settings()
        assert not ws.home.shown()
        go()
        assert ws.wm.top_kind() == root
        assert ws.home.shown() is (root == "launcher")


def test_play_shows_the_home_and_its_x_the_desk(tmp_path):
    ws = build_desktop_ws(tmp_path)
    ws.home.open_library()
    assert ws.home.shown()
    ws.home.home_key()
    assert ws.wm.top_kind() == "desk" and not ws.home.shown()
