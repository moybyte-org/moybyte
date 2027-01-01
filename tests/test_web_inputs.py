"""The browser declares its inputs as a board does (docs/history/ui_api_2026-10.md,
"Hints"): a phone's page (`(pointer: coarse)`, which page_tail.js tells the
worker at init) is on touch from boot, a key brings the keys back and the
page's pointer press puts touch back in use; a fine pointer is a mouse, no
finger, and its page stays on its keys."""

import json
import os
import sys
from pathlib import Path

import pytest

from web_host import import_web_boot

from runtime import ui_draw
from ws_helpers import build_ws, make_drv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def web_boot():
    """web_boot imported for its declarations and its pointer sink -- no VM,
    no canvas (as tests/test_moy_sync.py imports it)."""
    for p in ("firmware/web_runner", "device", "runtime"):
        d = os.path.join(ROOT, p)
        if d not in sys.path:
            sys.path.insert(0, d)
    try:
        web_boot = import_web_boot()
    except Exception as exc:  # noqa: BLE001 -- a wasm-only dep would skip, not fail
        pytest.skip("web_boot not importable on the host: %s" % exc)
    yield web_boot
    ui_draw.input_kind("keys")


def test_a_coarse_pointer_page_starts_on_touch_and_a_key_brings_the_keys(web_boot,
                                                                         tmp_path):
    ws = build_ws(Path(tmp_path))
    drv = make_drv(ws)
    ws.use_inputs(web_boot.WEB_TOUCH_INPUTS)
    assert ui_draw.input_kind() == "touch"
    drv.press("down")
    drv.frame(1 / 30)
    assert ui_draw.input_kind() == "keys"
    sink = web_boot._PointerSink(drv)
    sink.down = True
    assert ui_draw.input_kind() == "touch", "the page's pointer is a finger"


def test_a_fine_pointer_page_stays_on_its_keys(web_boot, tmp_path):
    ws = build_ws(Path(tmp_path))
    drv = make_drv(ws)
    ws.use_inputs(web_boot.WEB_INPUTS)
    web_boot._PointerSink(drv).click = True
    assert ui_draw.input_kind() == "keys", "a mouse is no finger"


def test_a_touch_page_offers_the_consoles_touch_pad_and_keyboard(web_boot, tmp_path):
    """A phone's or a tablet's page declares touch, so the console stands
    its own touch pad beside a game and docks its own keyboard for a field,
    as a touch board does (#466); a mouse's page has a keyboard and neither."""
    ws = build_ws(Path(tmp_path))
    ws.use_inputs(web_boot.WEB_TOUCH_INPUTS)
    assert ws.tpad.available() and ws.osk.available() and ws.text.can_type()
    ws.use_inputs(web_boot.WEB_INPUTS)
    assert not ws.tpad.available() and not ws.osk.available() and ws.text.can_type()


def test_the_page_holds_no_button_of_its_own():
    """The page draws no pad: the only holds it sends are a gamepad's, held
    at the browser, from that source (page_tail.js); a key is the
    keyboard's, by its code."""
    web = Path(ROOT, "firmware", "web_runner")
    page = (web / "page_core.html").read_text(encoding="utf-8")
    tail = (web / "page_tail.js").read_text(encoding="utf-8")
    assert 'type:"hold"' not in page
    assert tail.count('type:"hold"') == 2 and tail.count('src:"gamepad"') == 2


def test_the_pages_mouse_reaches_the_consoles_pointer_as_a_mouse(web_boot, tmp_path):
    """A hover makes the console's pointer a mouse (it hovers, as a finger
    never does: the text views select under its drag), and a press holds the
    pointer's primary button in the input table."""
    from runtime import moy_input, web_input
    ws = build_ws(Path(tmp_path))
    drv = make_drv(ws)
    sink = web_boot._PointerSink(drv)
    web_input.apply_events([{"type": "hover", "x": 30, "y": 40}], drv.input, sink)
    assert ws.pointer.hovers and (ws.pointer.x, ws.pointer.y) == (30, 40)
    web_input.apply_events([{"type": "down", "x": 30, "y": 40, "mods": moy_input.SHIFT}],
                           drv.input, sink, on_mods=drv.set_mods)
    ws.input.begin_frame()
    assert ws.input.pointer_buttons == moy_input.PB_PRIMARY
    assert ws.input.mods & moy_input.SHIFT


def test_one_frame_takes_one_change_of_the_pointer():
    from runtime import web_input
    down, up = {"type": "down", "x": 1, "y": 2}, {"type": "up"}
    move = {"type": "move", "x": 5, "y": 2}
    assert web_input.frame_cut([]) == 0
    assert web_input.frame_cut([down, up, {"type": "hover", "x": 1, "y": 2}]) == 3
    assert web_input.frame_cut([down, up, down, up]) == 2
    assert web_input.frame_cut([{"type": "key", "code": 97}, down, up, down]) == 3
    assert web_input.frame_cut([down, move, up]) == 1
    assert web_input.frame_cut([move, move, up]) == 2
    assert web_input.frame_cut([up, {"type": "hover", "x": 1, "y": 2}, down]) == 3


def _web_code(web_boot, tmp_path, monkeypatch, text):
    from test_mouse_pointer import _code, _code_xy
    ws, d, ed = _code(Path(tmp_path), text)
    monkeypatch.setattr(web_boot, "_S", {"ws": ws, "driver": d,
                                         "sink": web_boot._PointerSink(d)})

    def at(row, col):
        return _code_xy(ws, ed, row, col)

    def send(*events):
        web_boot.apply_events_json(json.dumps({"events": list(events)}))

    x, y = at(0, 0)
    send({"type": "hover", "x": x, "y": y})
    web_boot.step_frame_json(1 / 30)
    return ed, at, send


def test_a_double_click_that_reaches_one_frame_takes_the_word(web_boot, tmp_path, monkeypatch):
    """A slow frame lets both presses of a double click reach the page's next
    frame in one batch. The pointer carries one press a frame, so the second
    goes to the frame after it: the Code tab sees two presses at one place
    and takes the word."""
    ed, at, send = _web_code(web_boot, tmp_path, monkeypatch, "alpha beta_2 gamma\nsecond")
    x, y = at(0, 8)
    click = [{"type": "down", "x": x, "y": y}, {"type": "up"}]
    send(*(click + click))
    web_boot.step_frame_json(1 / 30)
    assert not ed.has_selection(), "the first press only places the caret"
    web_boot.step_frame_json(1 / 30)
    assert ed.selected_text() == "beta_2"
    assert web_boot._S["evq"] == []


def test_a_drag_that_reaches_one_frame_selects_to_its_end(web_boot, tmp_path, monkeypatch):
    """A whole drag in one batch -- the press, its moves and the release --
    is the press's frame, the held moves' and the release's, so the
    selection reaches the place the button went up at."""
    ed, at, send = _web_code(web_boot, tmp_path, monkeypatch, "alpha beta_2 gamma\nsecond")
    (x0, y), (x2, _), (x4, _) = at(0, 0), at(0, 2), at(0, 4)
    send({"type": "down", "x": x0, "y": y}, {"type": "move", "x": x2, "y": y},
         {"type": "move", "x": x4, "y": y}, {"type": "up"})
    for _ in range(3):
        web_boot.step_frame_json(1 / 30)
    assert ed.selected_text() == "alph"
    assert web_boot._S["evq"] == []


def test_a_held_finger_s_paste_asks_the_page_for_the_browser_s_clipboard(web_boot, tmp_path,
                                                                        monkeypatch):
    """Cut, Copy and Paste under a held finger or a right click, on a page:
    the frame that drew the menu says where its Paste row is (`paste_at`),
    so the page reads the browser's clipboard in the tap that lands there,
    and the frame after the menu went says it is gone. Paste itself pastes
    nothing: it asks the page (`paste`), whose `paste` event answers with
    the browser's text, or with none, and then the console's own clipboard
    is pasted."""
    import page_link
    ed, at, send = _web_code(web_boot, tmp_path, monkeypatch, "alpha beta\nsecond")
    ws = web_boot._S["ws"]
    ws.page = page_link.PageLink()
    monkeypatch.setattr(web_boot, "_PASTE_AT", [None])
    monkeypatch.setattr(web_boot, "_CLIP", [None])

    def frames(n=4):
        out = {}
        for _ in range(n):
            got = web_boot.step_frame_json(1 / 30)
            for k, v in (json.loads(got) if got else {}).items():
                if k in ("paste_at", "ask"):
                    out[k] = v
        return out

    def menu(word):
        x, y = at(0, 7)
        send({"type": "rdown", "x": x, "y": y}, {"type": "rup", "x": x, "y": y})
        said = frames()
        assert ws.sysmenu.open and ed.selected_text() == word
        return said

    def paste():
        m = ws.sysmenu
        m.sel = next(i for i, r in enumerate(m.items) if r[0] == "item" and r[4] == "Paste")
        m.activate()
        return frames()

    frames()
    said = menu("beta")
    x, y, w, h = said["paste_at"]
    card = ws.menu_ui.look_card()
    assert w > 0 and h > 0 and card[0] <= x and card[1] <= y < card[1] + card[3], (said, card)
    said = paste()
    assert said["ask"] == [{"do": "paste"}] and said["paste_at"] == 0, said
    assert ed.lines[0] == "alpha beta", "the page answers before anything is pasted"
    send({"type": "paste", "text": "browser"})
    frames()
    assert ed.lines[0] == "alpha browser"
    ws.clipboard.put_text("console")
    menu("browser")
    assert paste()["ask"] == [{"do": "paste"}]
    send({"type": "paste"})
    frames()
    assert ed.lines[0] == "alpha console", "the browser gave nothing: the console's own"
    assert ws.input_policy.text_row("Paste") is None


def test_the_pages_paste_types_into_the_terminal_and_a_copy_goes_back(web_boot, tmp_path,
                                                                      monkeypatch):
    """The page's `paste` event is the console's paste (ConsoleDriver.paste:
    the Terminal types it whole), never sent back to the page as a copy; a
    copy in the console is (`_clip_out`), once."""
    from runtime import web_input
    ws = build_ws(Path(tmp_path))
    drv = make_drv(ws)
    monkeypatch.setitem(web_boot._S, "ws", ws)
    monkeypatch.setitem(web_boot._S, "driver", drv)
    monkeypatch.setattr(web_boot, "_CLIP", [None])
    assert web_boot._clip_out() is None, "the first frame learns where it stands"
    app = ws.app("terminal")
    ws.spine.open_app(app)
    try:
        for _ in range(3):
            drv.frame(1 / 30)
        web_input.apply_events([{"type": "paste", "text": "echo pasted\n"}], drv.input,
                               None, on_paste=web_boot._paste)
        drv.frame(1 / 30)
        app.face.take()
        assert any(ln.strip() == "pasted" for ln in app.face.lines())
        assert web_boot._clip_out() is None, "the page's own paste goes back as nothing"
        ws.clipboard.put_text("copied")
        assert web_boot._clip_out() == "copied" and web_boot._clip_out() is None
    finally:
        app.close_session()


def test_a_frame_says_where_an_edit_waits_for_its_autosave(web_boot, tmp_path, monkeypatch):
    """The page's unsaved guard (page_tail.js, THE UNSAVED GUARD): the frame
    where an Editor edit began waiting for its autosave names it
    (`unsaved` 1), and the frame where the autosave took it names that."""
    ws = build_ws(Path(tmp_path))
    drv = make_drv(ws)
    monkeypatch.setitem(web_boot._S, "ws", ws)
    monkeypatch.setitem(web_boot._S, "driver", drv)
    monkeypatch.setattr(web_boot, "_UNSAVED", [0])
    monkeypatch.setattr(ws.history, "idle_tick", lambda app=None: None)     # the autosave waits

    def unsaved():
        s = web_boot.step_frame_json(1 / 30)
        return json.loads(s).get("unsaved") if s else None

    assert unsaved() is None
    ws.history.edit_ms = 1
    assert unsaved() == 1
    assert unsaved() is None, "said once"
    ws.history.edit_ms = None
    assert unsaved() == 0
