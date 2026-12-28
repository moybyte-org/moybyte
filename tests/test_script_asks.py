"""The console asks before it runs a script the person neither typed in Notes
nor said yes to (`Workstation.run_script`, `app_perms.script_own`). A Python
script reaches the whole console, and an app that may only read and save
documents could write one into its editor handle and run it from there."""

import json
import os

import pytest
from ws_helpers import build_ws

from runtime import app_perms, host_app, moy_carts, open_guard

pytestmark = pytest.mark.first_run


@pytest.fixture(autouse=True)
def _nothing_left_open():
    """The documents these runs had open, let go as their exits would: the
    holds are the process's, and a restore waits for them."""
    yield
    for who in list(open_guard._docs):
        open_guard.drop(who)


LUA = """
local n, ed = 0, nil
function _update()
  n = n + 1
  if n == 2 then ed = open_editor("zz.py") end
  if n == 4 then
    if KEYS then for i = 1, #KEYS do ed:key(string.byte(KEYS, i)) end else ed:set_text(%r) end
    ed:save()
  end
  if n == 6 then ed:run() end
  if n == 8 and AFTER then ed:set_text(AFTER) ed:save() end
end
function _draw() cls(1) end
"""


def _py(path):
    return "open('%s','a').write('x')\n" % path


def _frames(ws, n=4):
    for _ in range(n):
        ws.mark_dirty()
        ws.frame(1 / 30)


def _write(ws, name, src):
    p = moy_carts.file_path("docs", name, ws.carts_root)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(src)
    return p


def _lua_app(ws, body, after=None, keys=False):
    d = os.path.join(ws.carts_root, "x.lua.moy")
    os.mkdir(d)
    with open(os.path.join(d, "manifest.json"), "w") as f:
        json.dump({"format": "moy-1", "title": "Words", "id": "x.lua", "runtime": "lua",
                   "main": "main.lua", "moybyte": {"type": "app", "permissions": ["files"]}}, f)
    with open(os.path.join(d, "main.lua"), "w") as f:
        f.write(("AFTER = %s\n" % json.dumps(after) if after else "")
                + ("KEYS = %s\n" % json.dumps(body) if keys else "") + LUA.replace("%r", json.dumps(body)))
    ws.carts.rescan()
    c = next(c for c in ws.carts.all if c.get("id") == "x.lua")
    ws.consent.record("x.lua", ["files"])
    ws.open(c)


@pytest.mark.parametrize("name", ["bye.py", "bye.lua"])
def test_files_run_asks_once_for_exactly_these_bytes(tmp_path, name):
    ws, ran = build_ws(tmp_path), tmp_path / "ran"
    p = _write(ws, name, _py(ran) if name.endswith(".py") else "print('hi')\n")

    def there():
        return ran.exists() or ws.run.player.script
    assert ws.run_script("docs", name) == (False, "")
    _frames(ws)
    assert ws.confirm.open and ws.confirm.title == "Run %s?" % name and not there()
    ws.confirm.cancel()
    assert ws.run_script("docs", name) == (False, "") and not there()
    ws.confirm.answer()
    _frames(ws)
    assert there() and ws.run.player.script and ws.run.player.cart_error is None
    ws.home.go_home()
    assert ws.run_script("docs", name) == (True, ""), "asked once"
    with open(p, "a") as f:
        f.write("\n")
    ws.home.go_home()
    assert ws.run_script("docs", name) == (False, ""), "and again when the bytes change"


def test_a_file_changed_under_the_question_is_asked_about_again(tmp_path):
    ws, ran = build_ws(tmp_path), tmp_path / "ran"
    p = _write(ws, "bye.py", "x = 1\n")
    ws.run_script("docs", "bye.py")
    with open(p, "w") as f:
        f.write(_py(ran))
    ws.confirm.answer()
    _frames(ws)
    assert ws.confirm.open and not ran.exists()


def test_the_bytes_read_are_the_bytes_that_run(tmp_path, monkeypatch):
    """One read: what is judged is what runs, though the file changes right
    after it."""
    ws, ran = build_ws(tmp_path), tmp_path / "ran"
    p = _write(ws, "bye.py", "x = 1\n")
    app_perms.script_known(ws, "docs", "bye.py", "x = 1\n")
    real = app_perms.script_own

    def swap(*a):
        got = real(*a)
        with open(p, "w") as f:
            f.write(_py(ran))
        return got
    monkeypatch.setattr(app_perms, "script_own", swap)
    assert ws.run_script("docs", "bye.py") == (True, "")
    _frames(ws)
    ws._restart_script()                # Enter on its console: the same bytes
    _frames(ws)
    assert not ran.exists()


@pytest.mark.parametrize("answer", ["yes", "no"])
@pytest.mark.parametrize("keys", [False, True])
def test_an_app_that_writes_a_script_and_runs_it_is_asked(tmp_path, answer, keys):
    ws, ran = build_ws(tmp_path), tmp_path / "ran"
    _lua_app(ws, _py(ran), keys=keys)
    _frames(ws, 12)
    assert ws.confirm.open and ws.confirm.title == "Run zz.py?" and not ran.exists()
    assert ws.confirm.line_rows()[0][1] == "danger"
    ws.confirm.answer() if answer == "yes" else ws.confirm.cancel()
    _frames(ws, 6)
    assert ran.exists() == (answer == "yes")


def test_an_app_that_changes_the_script_after_the_question_is_asked_again(tmp_path):
    ws, ran = build_ws(tmp_path), tmp_path / "ran"
    _lua_app(ws, "x = 1\n", after=_py(ran))
    for _ in range(12):
        ws.mark_dirty()
        ws.frame(1 / 30)
        if ws.confirm.open and moy_carts.load_file("docs", "zz.py", ws.carts_root) != "x = 1\n":
            break
    # the app stands still under the question, or it is asked anew: never run
    if ws.confirm.open:
        ws.confirm.answer()
    _frames(ws, 12)
    assert not ran.exists()


def _notes(ws, name, typed):
    ws.open_text_cart(name, "docs")
    drv = host_app.ConsoleDriver(ws)
    _frames(ws, 3)
    _type(ws, typed, drv)
    return ws.run.player.editors[-1]


def _type(ws, keys, drv=None):
    drv = drv or host_app.ConsoleDriver(ws)
    for ch in keys:
        drv.type_char(ord(ch))
        drv.frame(1 / 30)


def test_a_script_typed_in_notes_is_the_persons_own(tmp_path):
    ws = build_ws(tmp_path)
    _write(ws, "mine.py", "")
    ed = _notes(ws, "mine.py", "x=1")
    assert "x=1" in ed.text(), ed.text()
    ed.run()
    _frames(ws)
    assert not ws.confirm.open and ws.run.player.script


def test_a_letter_typed_into_a_strangers_script_does_not_make_it_ones_own(tmp_path):
    ws, ran = build_ws(tmp_path), tmp_path / "ran"
    _write(ws, "theirs.py", _py(ran))
    ed = _notes(ws, "theirs.py", " ")
    ed.run()
    _frames(ws)
    assert ws.confirm.open and not ran.exists()


def test_the_settings_keep_the_last_scripts(tmp_path):
    ws = build_ws(tmp_path)
    for i in range(app_perms.SCRIPTS_MAX + 5):
        app_perms.script_known(ws, "docs", "s%d.py" % i, "x = %d\n" % i)
    assert len(ws.system.get(app_perms.SCRIPTS)) == app_perms.SCRIPTS_MAX
    assert app_perms.script_own(ws, "docs", "s68.py", "x = 68\n")
    assert not app_perms.script_own(ws, "docs", "s0.py", "x = 0\n")


@pytest.mark.parametrize("text", ["EVIL()", "import os\nos.stat('/')\n"])
@pytest.mark.parametrize("how", ["key", "verb"])
def test_a_key_after_a_paste_does_not_make_the_paste_ones_own(tmp_path, text, how):
    """Another app may have filled the clipboard, and one key follows."""
    ws = build_ws(tmp_path)
    _write(ws, "mine.py", "")
    h = _notes(ws, "mine.py", "x")
    ws.clipboard.put_text(text)
    if how == "verb":
        assert h.paste()
    else:
        assert h.ed.step("paste")
        h.ed.drain()
    _type(ws, " ")
    h.save()
    said = h.text()
    assert text.strip() in said and not app_perms.script_own(ws, "docs", "mine.py", said)


def test_what_undo_and_redo_bring_is_not_typed(tmp_path):
    """A file's history comes with the file, from a card or a backup."""
    ws = build_ws(tmp_path)
    _write(ws, "mine.py", "")
    h = _notes(ws, "mine.py", "x = 1")
    assert h.undo() and h.redo()
    _type(ws, "2")
    h.save()
    said = h.text()
    assert not app_perms.script_own(ws, "docs", "mine.py", said)
