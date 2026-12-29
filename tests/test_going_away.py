"""The one way the console goes away (`Workstation.go_away`): whatever restarts
it or puts its screen out, everything unsaved is on its storage first, and a
save that fails is asked about, or said on waking."""

import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from runtime import card_format, host_app, idle_ladder, moy_carts, story_doc
from runtime import moy_loop as L
from runtime.sh_door import ShellDoor
from runtime.ticks import _ticks_ms as ticks_ms
from ws_helpers import build_ws, select_on_home

ROOT = Path(__file__).resolve().parent.parent
MARK = "UNSAVED"


# -- what is open, edited and not saved: (is it on the storage?, refuse its writes) ----

def _paint(ws):
    ws.spine.open_app(ws.app("artwork"))
    app = ws.app("artwork")
    ws.frame(1 / 30)
    app.doc.pix[7] = 13
    app._mark_changed()
    art = app._art

    def stored():
        name = art.doc_name()
        text = moy_carts.load_file(art.DRAWINGS, name, ws.carts_root) if name else None
        return text is not None and moy_carts.decode_moyimg(text)[2][7] == 13
    return stored, (art, "save", lambda *a, **k: False), "Paint"


def _code(ws):
    cart = next(c for c in ws.carts.all if c.get("path") and c.get("runtime") != "lua")
    path = cart["path"]
    ws.open_in_editor(cart)
    ws.text.set_menu_view("code")
    ws.editor.set_text("def _draw():\n    cls(9)  # " + MARK + "\n")
    ws.editor.dirty = True
    ws.history.edit_ms = ticks_ms()          # as the key that typed it does
    return (lambda: MARK in moy_carts.load(path)["src"],
            (ws.carts_store, "save_code", _full), "Editor")


def _notes(ws):
    assert select_on_home(ws, "Notes") is not None
    ws.open()
    drv = host_app.ConsoleDriver(ws)
    drv.frame(1 / 30)
    for ch in "nmilk\r" + MARK:
        drv.type_char(ord(ch))
        for _ in range(2):
            ws.mark_dirty()
            drv.frame(1 / 30)
    ed = ws.run.player.editors[-1]
    assert ed.text() == MARK and ed.dirty()
    return (lambda: moy_carts.load_file("docs", "milk", ws.carts_root) == MARK,
            (ed._files, "save", lambda *a, **k: (None, "Storage is full")), "Notes")


def _storybook(ws):
    doc = story_doc.new_doc("Brave")
    moy_carts.save_file("stories", "brave/story.json", story_doc.write(doc), ws.carts_root)
    app = ws.app("storybook")
    ws.spine.open_app(app)
    ws.frame(1 / 30)
    app._open_story(app.stories[0], "slides")
    app.story.doc["title"] = MARK
    app.story.dirty = True
    return (lambda: MARK in moy_carts.load_file("stories", "brave/story.json", ws.carts_root),
            (app._files, "save", lambda *a, **k: (None, "Storage is full")), "Storybook")


def _full(*a, **k):
    raise OSError(28, "ENOSPC")


SURFACES = {"paint": _paint, "code": _code, "notes": _notes, "storybook": _storybook}


# -- the doors: each goes as far as the user's last answer -----------------------------

def _answer(ws, how):
    """The question answered; what it does runs at the frame's tail."""
    how()
    ws.mark_dirty()
    ws.frame(1 / 30)


def _menu(ws, _mp):
    ws.menu_ui.reboot()


def _settings_row(ws, mp):
    from runtime import settings_rows
    mp.setattr(settings_rows, "uitree_app", NS(env=lambda: NS(ws=ws)))
    settings_rows.restart()


def _card(ws, mp):
    mp.setattr(card_format, "format", lambda card: None)
    mp.setattr(card_format, "OFFER", {"sectors": 1, "data": False})
    mp.setattr(card_format, "_ASKED", [False])
    assert card_format.offer(ws)
    _answer(ws, ws.confirm.answer)


def _update(ws, _mp):
    ui = ws.update_ui
    ui._upd_phase, ui._upd_at = "done", ticks_ms() - 5000
    for _ in range(3):
        ui._pump_update(1 / 30)


def _radio_update(ws, _mp):
    ws.c6_updater = object()
    ui = ws.update_ui
    ui._upd_phase, ui._upd_at = "c6_done", ticks_ms() - 5000
    for _ in range(3):
        ui._pump_c6()


DOORS = {"menu": _menu, "settings": _settings_row, "card": _card, "update": _update,
         "radio update": _radio_update}


@pytest.fixture
def console(tmp_path):
    ws = build_ws(tmp_path)
    ws.frame(1 / 30)
    ws.gone = []

    class Updater:
        def board(self):
            return "tdeck"

        def version_label(self):
            return "v0.7"

        def reset(self):
            ws.gone.append(ws.stored())
    ws.updater = Updater()
    ws.reboot_hook = lambda: ws.gone.append(ws.stored())
    return ws


@pytest.mark.parametrize("what", SURFACES)
@pytest.mark.parametrize("door", DOORS)
def test_every_restart_has_the_open_edit_on_the_storage_first(console, monkeypatch, door, what):
    ws = console
    ws.stored, _refused, _name = SURFACES[what](ws)
    assert not ws.stored() and ws.unsaved()
    DOORS[door](ws, monkeypatch)
    assert ws.gone == [True], "the restart came before the save"
    assert not ws.unsaved() or what == "code"    # the Editor's says so until its idle window ends


@pytest.mark.parametrize("what", SURFACES)
@pytest.mark.parametrize("door", DOORS)
def test_a_save_that_fails_is_asked_about_and_restarts_nothing(console, monkeypatch, door, what):
    ws = console
    ws.stored, refused, name = SURFACES[what](ws)
    monkeypatch.setattr(*refused)
    DOORS[door](ws, monkeypatch)
    assert ws.gone == [] and ws.confirm.open and ws.confirm.verb == "restart"
    assert ws.confirm.title == "Can't save " + name
    _answer(ws, ws.confirm.cancel)
    assert ws.gone == []
    ws.menu_ui.reboot()                      # asked again, and Restart this time
    _answer(ws, ws.confirm.answer)
    assert ws.gone == [False]


@pytest.mark.parametrize("what", SURFACES)
def test_the_shells_reboot_asks_the_console_first(console, monkeypatch, what):
    """`reboot` (b_reboot, native/moy_sh/moy_sh_board.c) restarts on an empty
    answer and names what the answer says otherwise."""
    ws = console
    stored, refused, name = SURFACES[what](ws)
    with monkeypatch.context() as m:
        m.setattr(*refused)
        assert ShellDoor(ws)(b"leaving") == name
    assert ShellDoor(ws)(b"leaving") == "" and stored()


@pytest.mark.parametrize("what", SURFACES)
def test_a_game_that_stops_the_vm_takes_no_unsaved_edit_with_it(console, monkeypatch, what):
    """An S3's VM ends for a game that needs its memory, and every surface
    with it (`Pace.stop_for`)."""
    ws = console
    ws.stored, refused, name = SURFACES[what](ws)
    monkeypatch.setitem(sys.modules, "moy_kernel", NS(stop=ws.reboot_hook, resume=lambda rec: None))
    pace, cart = ws.run.player.pace, {"title": "Big", "path": "/x/big.moy"}
    info = [None] * 11 + ["stops", None]
    with monkeypatch.context() as m:
        m.setattr(*refused)
        assert not pace.stop_for(1, cart, info)
        assert ws.gone == [] and ws.notice_up[0] == "Can't save " + name
    assert pace.stop_for(1, cart, info) and ws.gone == [True]


class _Light:
    """The kernel's loop as the ladder sees it."""
    def __init__(self):
        self.off = []

    def __getattr__(self, name):
        return getattr(L, name)

    def power(self, on):
        self.off.append(self.stored())


@pytest.mark.parametrize("what", SURFACES)
@pytest.mark.parametrize("sleeps", ["menu", "idle"])
def test_the_edit_is_saved_before_the_light_goes(console, sleeps, what):
    ws = console
    light = _Light()
    L.trace_init(30, False, 1000)
    ws.idle_ladder = lad = idle_ladder.IdleLadder(ws, light, 300)
    light.stored, _refused, _name = SURFACES[what](ws)
    if sleeps == "menu":
        ws.menu_ui._menu_sleep()
        assert light.off == [True]
    lad.moved(idle_ladder.BLANK)
    assert light.stored()
    lad.moved(0)
    assert ws.notice_up is None or "Can't save" not in ws.notice_up[0]


@pytest.mark.parametrize("what", SURFACES)
def test_a_save_that_fails_at_sleep_is_said_on_waking(console, monkeypatch, what):
    ws = console
    light = _Light()
    L.trace_init(30, False, 1000)
    ws.idle_ladder = lad = idle_ladder.IdleLadder(ws, light, 300)
    light.stored, refused, name = SURFACES[what](ws)
    monkeypatch.setattr(*refused)
    ws.menu_ui._menu_sleep()
    assert light.off == [False]              # it sleeps anyway
    lad.moved(idle_ladder.BLANK)
    assert ws.notice_up is None or "Can't save" not in ws.notice_up[0]
    lad.moved(0)
    assert ws.notice_up[0] == "Can't save " + name


# -- the list of resets ----------------------------------------------------------------

# Every line of the tree that restarts a board, by file: what goes through
# `go_away`, and what has nothing open to lose.
RESETS = {
    "runtime/shell/shell_cards.py": 1,           # `_restart`, `go_away`'s
    "runtime/system/update_ui.py": 1,            # `_into_the_update`, `go_away`'s
    "device/wire_links.py": 1,                   # the hook those two call
    "device/moy_ota.py": 1,                      # the updater's reset, `_into_the_update`'s
    "native/moy_sh/moy_sh_board.c": 1,           # the shell's reboot: the door's `leaving`
    # a Zero: no editor
    "device/zero_host.py": 2, "device/zero_setup.py": 1, "device/zero_button.py": 1,
    # before the console, or with none left to ask
    "native/moy_sd/moy_sd.c": 1, "native/moy_kernel/moy_recovery_floor.c": 7,
    "native/moy_installer/app/main/installer_main.c": 4,
    # a crash, a test's crash, a test's restart amid a cache sync, and a game's
    # start with no room for its task
    "native/moy_kernel/moy_kernel.c": 4,
    # a game's own start, once `game_boot.start` has kept everything
    # (`Workstation.keep_everything`), and the game's end, with no console
    "native/moy_kernel/moy_game_boot.c": 2,
}


def test_no_restart_is_missing_from_the_list():
    files = subprocess.run(["git", "ls-files", "runtime", "device", "native", "firmware"], cwd=ROOT,
                           capture_output=True, text=True, check=True).stdout.split()
    call = re.compile(r"\besp_restart\(\)|\bmachine\.reset\b|\breboot_hook\b(?! *=)|updater\.reset\(")
    found = {}
    for f in files:
        if not f.endswith((".py", ".c", ".h", ".cpp")) or f.startswith("native/moy_wasm/"):
            continue
        text = (ROOT / f).read_text(encoding="utf-8", errors="replace")
        text = re.sub(r'""".*?"""|//[^\n]*|(?m:^\s*#[^\n]*)|\s#\s[^\n]*', "", text, flags=re.S)
        n = len(call.findall(text))
        if n:
            found[f] = n
    assert found == RESETS, "a restart goes through Workstation.go_away, or says why it need not"
