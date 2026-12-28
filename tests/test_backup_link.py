"""Settings' Backups page on a page a console serves (#480,
firmware/web_runner/backup_link.py), its worker played by the test: what it
asks for and what it says. The worker's own half is tests/test_web_backup_e2e.py's."""

import json
import re
import sys
from pathlib import Path

import pytest
from ws_helpers import build_ws

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "firmware" / "web_runner"))

import backup_link  # noqa: E402
import page_link    # noqa: E402

FOUND = {"on": "ready", "games": 3, "all": 9 << 20, "few": 2 << 20, "own": 7 << 20, "many": [False, False]}


@pytest.fixture
def ws(tmp_path):
    return _served(tmp_path, True)


def _served(tmp_path, restores):
    ws = build_ws(tmp_path)
    ws.cart_home = "board"
    ws.page = page_link.PageLink(served=True)
    ws.backup_link = backup_link.BackupLink(ws, restores)
    ws.open_settings()
    ws.settings_layer.open_page("backups")
    return ws


def _s(ws, name):
    return ws.backup_link.page.s._v[name]


def _press(ws, fn):
    ws.backup_link._say(getattr(backup_link, fn))


def _say(ws, **ev):
    ws.backup_link.event_json(json.dumps(ev))
    ws.frame(1 / 30)


def _asks(ws):
    out = []
    while True:
        t = ws.backup_link.poll_json()
        if not t:
            return out
        out.append(json.loads(t))


def test_settings_has_the_row_where_the_console_answers(tmp_path):
    ws = build_ws(tmp_path)
    ws.cart_home = "board"
    import settings_rows
    row = lambda: (ws.open_settings(), ws.frame(1 / 30), settings_rows.s.has_backups)[-1]
    assert not row()
    ws.backup_link = backup_link.BackupLink(ws, True)
    assert row()
    ws.toggles.set_kids_desk(True)
    assert not row()


def test_a_backup_is_looked_at_asked_about_and_fetched(ws):
    assert _s(ws, "view") == "list" and _asks(ws) == []
    _press(ws, "now")
    assert _asks(ws) == [{"do": "look"}] and _s(ws, "view") == "busy"
    _say(ws, **FOUND)
    assert (_s(ws, "title"), _s(ws, "l0"), _s(ws, "l2")) == (
        "Back up 3 games?", "With your files: 9.0 MB.", "Only the games: 2.0 MB.")
    _press(ws, "games")
    assert _asks(ws) == [{"do": "write", "files": False}]
    _say(ws, on="at", done=1 << 20, of=2 << 20)
    assert _s(ws, "pct") == 50
    _say(ws, on="saved", name="moybyte-2026-12-28-1207.zip", size=2 << 20, short=0, lacks=[])
    assert _s(ws, "title") == "Saved on this computer" and _s(ws, "l0") == "moybyte-2026-12-28-1207.zip, 2.0 MB"
    assert _s(ws, "l1") == ""
    _press(ws, "back")
    assert _s(ws, "view") == "list" and _asks(ws) == [], "there is nothing left to stop"


def test_what_it_lacks_is_named(ws):
    _press(ws, "now")
    _say(ws, on="saved", name="a", size=1, short=5, lacks=["files/a", "files/b", "files/c", "files/d"])
    assert _s(ws, "l1") == ("The console could not read 5 things, so they are not in it: "
                            "files/a, files/b, files/c and 2 more.")


def test_more_files_than_a_backup_holds(ws):
    _press(ws, "now")
    _say(ws, **dict(FOUND, many=[True, False]))
    assert _s(ws, "all_word") == "" and _s(ws, "games_word") and "more files" in _s(ws, "l0")
    _say(ws, **dict(FOUND, own=0, few=9 << 20))
    assert _s(ws, "all_word") == "Back up" and _s(ws, "games_word") == "" and _s(ws, "l2") == ""


def test_a_restore_ends_at_the_console_s_own_question(ws):
    _press(ws, "choose")
    assert ws.page.drain() == [{"do": "backup"}] and _asks(ws) == []
    _say(ws, on="sending", size=3 << 20)
    assert _s(ws, "title") == "Sending 3.0 MB to the console" and _s(ws, "view") == "busy"
    _say(ws, on="arrived")
    assert _s(ws, "title") == "Look at the console" and "nothing has changed yet" in _s(ws, "l0")
    assert _asks(ws) == []


@pytest.mark.parametrize("leave", ["back", "close"])
def test_leaving_the_page_ends_it(ws, leave):
    _say(ws, on="sending", size=9)
    if leave == "back":
        assert ws.backup_link.back() and _s(ws, "view") == "list" and not ws.backup_link.back()
    else:
        ws.settings_layer.close_page()
    assert _asks(ws) == [{"do": "stop"}]
    _say(ws, on="at", done=5, of=9)
    _say(ws, on="why", why="gone")
    assert _s(ws, "view") in ("list", "busy") and _s(ws, "said") == ""
    if leave == "close":
        _say(ws, on="sending", size=9)          # a file chosen once the page was left
        assert _asks(ws) == [{"do": "stop"}]


def test_every_reason_has_its_words(ws):
    _say(ws, on="sending", size=9)
    _say(ws, on="why", why="room", size=12 << 20, free=3 << 20)
    assert _s(ws, "said") == "This backup does not fit: it is 12.0 MB, and the console has room for 3.0 MB."
    _say(ws, on="sending", size=9)
    _say(ws, on="why", why="open", name="Star Catcher")
    assert _s(ws, "said").startswith("Close Star Catcher first.")
    said = set()
    for f in ("device/page_backup.py", "device/console_webhost.py"):
        text = (ROOT / f).read_text()
        text = text[text.find("class ConsoleBackup"):text.find("class ConsoleSystem")] if "console_web" in f else text
        said |= set(re.findall(r'(?:False, |fail\(|return |return \(|else |error = "error", |if \w+ )"(\w+)"', text))
    said -= {"ready", "looking", "done"}
    assert {"room", "size", "write", "strange", "later", "memory", "changed", "read", "kids", "safe", "open",
            "page", "console", "gone"} <= said, said
    assert said <= set(backup_link.WHY), said - set(backup_link.WHY)


def test_a_console_with_no_screen_is_offered_the_backup_alone(tmp_path):
    ws = _served(tmp_path, False)
    ws.frame(1 / 30)
    assert not _s(ws, "back_ok")
