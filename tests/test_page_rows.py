"""The browser page's rows (firmware/web_runner/page_link.py): what the
page's top bar did is the console's. With a page around the console the
system menu offers Full screen and Add a file, the open cart's
group Download (and Play on the console where a console serves
the page), the home's card Save; each row asks the page, and the page's
word comes back as Settings' Carts row, the row's words, a notice or a card.
Without one (a board) none of it shows."""
import os
import sys

import pytest

from ws_helpers import build_ws, make_drv

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "firmware", "web_runner"))
import page_link  # noqa: E402


def _menu(ws, drv):
    ws.toggle_sysmenu()
    drv.frame(1 / 30)
    return [it[4] if len(it) > 4 else it[1] for it in ws.sysmenu.items if it[0] == "item"]


def _pick(ws, text):
    for it in ws.sysmenu.items:
        if it[0] == "item" and len(it) > 4 and it[4] == text:
            it[2]()
            return
    raise AssertionError("no row %r" % text)


def test_a_board_shows_none_of_the_page_s_rows(tmp_path):
    ws = build_ws(tmp_path)
    drv = make_drv(ws)
    rows = _menu(ws, drv)
    for text in ("Full screen", "Add a file", "Download",
                 "Play on the console"):
        assert text not in rows, rows


def test_the_system_menu_asks_the_page_for_full_screen_and_a_file(tmp_path):
    ws = build_ws(tmp_path)
    ws.page = page_link.PageLink()
    drv = make_drv(ws)
    assert "Full screen" not in _menu(ws, drv), "a browser with no full screen has no row"
    ws.sysmenu.open = False
    ws.page.heard(ws, {"canfs": True})
    rows = _menu(ws, drv)
    assert "Full screen" in rows and "Add a file" in rows, rows
    _pick(ws, "Full screen")
    _pick(ws, "Add a file")
    assert ws.page.drain() == [{"do": "fullscreen", "on": True}, {"do": "open"}]
    assert ws.page.drain() is None
    ws.page.heard(ws, {"fs": True})
    ws.sysmenu.open = False
    assert "Leave full screen" in _menu(ws, drv)
    _pick(ws, "Leave full screen")
    assert ws.page.drain() == [{"do": "fullscreen", "on": False}]


def test_a_cart_s_rows_save_it_and_a_served_page_plays_it_on_the_console(tmp_path):
    ws = build_ws(tmp_path)
    ws.page = page_link.PageLink(served=True)
    drv = make_drv(ws)
    ws.launcher.sel = 0
    ws.open()
    folder = page_link.folder_of(ws.cart)
    assert folder
    rows = _menu(ws, drv)
    assert "Download" in rows and "Play on the console" in rows, rows
    _pick(ws, "Download")
    _pick(ws, "Play on the console")
    assert ws.page.drain() == [{"do": "save", "cart": folder}, {"do": "pod", "cart": folder}]


def test_a_static_page_offers_no_play_on_the_console(tmp_path):
    ws = build_ws(tmp_path)
    ws.page = page_link.PageLink(served=False)
    drv = make_drv(ws)
    ws.launcher.sel = 0
    ws.open()
    rows = _menu(ws, drv)
    assert "Download" in rows and "Play on the console" not in rows, rows


def test_the_home_s_card_saves_the_selected_cart_and_plays_it_on_the_console(tmp_path):
    ws = build_ws(tmp_path)
    ws.page = page_link.PageLink()
    make_drv(ws)
    home = ws.launcher_layer
    it = home.grid.selected()
    assert it and it.get("path")
    assert "save" in home.card_verbs() and "pod" not in home.card_verbs()
    home._do_verb("save")
    folder = page_link.folder_of(it)
    assert ws.page.drain() == [{"do": "save", "cart": folder}]
    ws.page.served = True
    assert "pod" in home.card_verbs()
    home._do_verb("pod")
    assert ws.page.drain() == [{"do": "pod", "cart": folder}]


def test_the_page_s_word_is_the_console_s(tmp_path):
    """Where it keeps the carts is Settings' Carts row; what it says is a
    notice, a card, or an import's card whose Open plays the cart."""
    import settings_rows  # noqa: F401
    ws = build_ws(tmp_path)
    opened = []
    ws.page = page_link.PageLink(play=opened.append)
    drv = make_drv(ws)
    ws.page.heard(ws, {"kept": "In this browser"})
    assert ws.page.kept == "In this browser"
    ws.page.heard(ws, {"say": ["Saved x.moy.zip", "", "ok"]})
    assert ws.notice_up[0] == "Saved x.moy.zip"
    # A conversion's progress: said with its time each second, and taken
    # down with 0 where it is the notice up, and only there.
    ws.page.heard(ws, {"say": ["Importing c.p8", "Writing the cart (3s)", "ok", 2500]})
    assert ws.notice_up[:2] == ("Importing c.p8", "Writing the cart (3s)")
    assert ws.notices.notice_active()
    ws.page.heard(ws, {"say": ["Importing other.p8", "", "ok", 0]})
    assert ws.notices.notice_active()
    ws.page.heard(ws, {"say": ["Importing c.p8", "", "ok", 0]})
    assert not ws.notices.notice_active()
    ws.page.heard(ws, {"tell": ["The console stopped answering", ["Do not reload.", "danger"]]})
    assert ws.confirm.open and ws.confirm.verb == "tell"
    assert ws.confirm.line_rows() == (("Do not reload.", "danger"),)
    ws.confirm.cancel()
    ws.page.heard(ws, {"offer": ["tiny dash imported.", "local.tiny_dash.moy",
                                 ["It runs.", "plain"]]})
    assert ws.confirm.verb == "open" and ws.confirm.line_rows() == (("It runs.", "plain"),)
    ws.confirm.answer()
    drv.frame(1 / 30)
    assert opened == ["local.tiny_dash.moy"]


_HOME = "Add to Home Screen"


def test_a_browser_without_full_screen_offers_the_home_screen(tmp_path):
    """An iPhone's Safari has no full screen: the system menu offers Add to
    Home Screen, whose card has the steps, until the page runs as the
    home-screen app."""
    ws = build_ws(tmp_path)
    ws.page = page_link.PageLink()
    drv = make_drv(ws)
    ws.page.heard(ws, {"canfs": False, "app": False, "host": "os.moybyte.com"})
    rows = _menu(ws, drv)
    assert _HOME in rows and "Full screen" not in rows, rows
    _pick(ws, _HOME)
    assert ws.confirm.open and ws.confirm.verb == "tell"
    lines = [t for t, _tone in ws.confirm.line_rows()]
    assert "2. Choose Add to Home Screen." in lines and not any(".local" in t for t in lines)
    ws.confirm.cancel()
    ws.sysmenu.open = False
    ws.page.heard(ws, {"app": True})
    assert _HOME not in _menu(ws, drv), "the home-screen app has no row for it"
    ws.sysmenu.open = False
    ws.page.heard(ws, {"canfs": True, "app": False})
    assert _HOME not in _menu(ws, drv), "a browser with full screen has its row"


def test_a_board_s_page_at_a_number_is_saved_from_its_name(tmp_path):
    """A board's page opened at a number says to save it from the board's
    .local name, which a new lease does not move, and that the app pairs
    with the board once; at its name it says only the pairing."""
    for host, by_number in (("192.168.1.40", True), ("moybyte.local", False)):
        ws = build_ws(tmp_path / host)
        ws.page = page_link.PageLink(served=True)
        ws.page.heard(ws, {"canfs": False, "host": host})
        ws.page.home_screen(ws)
        lines = " ".join(t for t, _tone in ws.confirm.line_rows())
        assert (".local" in lines and host in lines) == by_number, lines
        assert "pairs with it once" in lines, lines


def test_page_link_tells_a_number_from_a_name():
    assert page_link._is_number("192.168.1.40") and page_link._is_number("fe80::1")
    assert not page_link._is_number("moybyte.local") and not page_link._is_number("localhost")


def test_an_iphone_offers_both_full_screens(tmp_path):
    """An iPhone's or an iPad's element full screen keeps the browser's strip
    and Close, so its menu offers Full screen, the quick one, and Add to Home
    Screen, the true one; its home-screen app, full screen already, neither.
    Android's installed app keeps Full screen where it runs with the phone's
    bars. A browser that offers to install the page has the row too."""
    ws = build_ws(tmp_path)
    ws.page = page_link.PageLink()
    drv = make_drv(ws)
    cases = (({"canfs": True, "ios": True, "app": False}, True, True),
             ({"canfs": False, "ios": True, "app": False}, False, True),
             ({"canfs": True, "ios": True, "app": True}, False, False),
             ({"canfs": True, "ios": False, "app": False}, True, False),
             ({"canfs": True, "ios": False, "app": True, "inst": 1}, True, False),
             ({"canfs": True, "ios": False, "app": False, "inst": 0}, True, False))
    for ev, full, home in cases:
        ws.sysmenu.open = False
        ws.page.heard(ws, ev)
        rows = _menu(ws, drv)
        assert ("Full screen" in rows, _HOME in rows) == (full, home), (ev, rows)
    ws.sysmenu.open = False
    ws.page.heard(ws, {"canfs": True, "ios": False, "app": False, "inst": 1})
    rows = _menu(ws, drv)
    assert "Install" in rows and _HOME not in rows, "Chrome's own word, and it fits the menu"
    ws.sysmenu.open = False
    ws.page.heard(ws, {"inst": 0})
    ws.page.home_screen(ws)
    assert ws.confirm.line_rows()[0][0] == "True full screen, no browser bars:"
    ws.confirm.cancel()
    ws.page.drain()
    ws.page.heard(ws, {"inst": 1})
    ws.page.home_screen(ws)
    assert not ws.confirm.open and ws.page.drain() == [{"do": "install"}], "Chrome asks itself"


def test_about_offers_the_fast_console_where_the_board_has_it(tmp_path):
    """Where the board serving the page has the fast console (its https
    origin, loader.html), About's Fast console on iPhone row shows on an
    iPhone's page (Off) and on the fast page itself (On), nowhere else; it
    sends the page to the loader at the board's http address, which asks
    again."""
    import settings_rows
    ws = build_ws(tmp_path)
    ws.page = page_link.PageLink(served=True)
    drv = make_drv(ws)
    ws.open_settings()
    cases = (({"fast": 0, "ios": True}, False, "Off"),
             ({"fast": 1, "ios": False}, False, "Off"),
             ({"fast": 1, "ios": True}, True, "Off"),
             ({"fast": 2, "ios": False}, True, "On"))
    for ev, shown, word in cases:
        ws.page.heard(ws, dict(ev, host="mojbajt.local"))
        drv.frame(1 / 30)
        assert (settings_rows.s.has_fast, settings_rows.s.fast_word) == (shown, word), ev
    ws.page.drain()
    ws.page.fast_again()
    assert ws.page.drain() == [{"do": "go", "url": "http://mojbajt.local/?fast"}]


def test_the_volume_is_kept_for_the_pages_next_chime(tmp_path):
    """Settings' Volume is kept in the page's storage for its next start,
    whose boot chime plays at it (page_core.html's THE CHIME), as a board's
    kernel keeps it for its boot's."""
    ws = build_ws(tmp_path)
    ws.page = page_link.PageLink()
    ws.settings_layer.set_level("volume", 3)
    ws.settings_layer.set_level("volume", 0)
    assert ws.page.drain() == [{"do": "keep", "key": "vol", "v": 3},
                               {"do": "keep", "key": "vol", "v": 0}]


# -- the phone's own keyboard (console_osk.py, THE PHONE'S OWN KEYBOARD) --------------------

def _phone(tmp_path):
    """The upright phone's console on the Code tab, a finger its input, its
    page one that brings the phone's keyboard."""
    from runtime import ui_draw
    ws = build_ws(tmp_path, sys_size=(320, 693), panel_diagonal_in=3.5)
    drv = make_drv(ws)
    ws.use_inputs([("touch", "touch"), ("ble", "keys")])
    page = ws.page = page_link.PageLink()
    page.heard(ws, {"keys": 1})
    ws.launcher.sel = 0
    ws.open_in_editor()
    ws.text.set_menu_view("code")
    ws.editor.set_text("\n".join("line %d" % i for i in range(1, 201)))
    ws.input_used("touch")
    assert ui_draw.input_kind() == "touch"
    return ws, drv, page


def _run(ws, drv, n=4):
    for _ in range(n):
        ws.page.type_step(ws)
        ws.mark_dirty()
        drv.frame(1 / 30)


@pytest.fixture
def _keys_after():
    yield
    from runtime import layout_base, ui_draw
    ui_draw.input_kind("keys")
    ui_draw.keys_docked(False)
    layout_base.dock_keys(0)


def test_the_phone_s_keyboard_docks_its_room_and_draws_no_key(tmp_path, _keys_after):
    """A finger's page: the console asks the page for the phone's keyboard
    (the frame's `keys`) and docks nothing until the page says what it
    covers; then its keyboard takes that room off the Code tab, with no key
    of its own, the symbols' row and the status line right above it and the
    caret's line in view."""
    ws, drv, page = _phone(tmp_path)
    ed = ws.editor
    view = ws.layer_of("code").page.view
    _run(ws, drv)
    osk = ws.osk
    assert osk.asks and not osk.shown, "asked for, and nothing docked before its height"
    k = page.keys(ws)
    assert k[:3] == [1, "code", "enter"] and k[3:] == [0, 0, 320, 693], k
    assert page.keys_turned(ws) == k and page.keys_turned(ws) is None, "said once a change"
    tall = view("code")[8]
    ed.row, ed.col = tall - 2, 0
    _run(ws, drv, 2)
    page.heard(ws, {"kb": 290})
    _run(ws, drv)
    assert osk.shown and osk.sys and osk.rect == (0, 693 - 290, 320, 290) and osk.keys == []
    rows = view("code")[8]
    assert rows < tall and ed.top <= ed.row < ed.top + rows, (ed.top, ed.row, rows)
    assert page.keys(ws)[3:] == [0, 0, 320, 693 - 290]
    assert not osk.handle_pointer(160, 600, True), "no key of ours under the phone's"
    page.heard(ws, {"kb": 250})             # a suggestion row went: docked again at its height
    _run(ws, drv)
    assert osk.shown and osk.rect[3] == 250
    # the person closes the phone's keyboard: the console's Hide, until a tap
    page.heard(ws, {"kb": -1})
    _run(ws, drv)
    assert not osk.shown and osk.hidden and page.keys(ws)[0] == 0
    assert view("code")[8] == tall
    osk.tapped()
    _run(ws, drv)
    assert osk.asks and page.keys(ws)[0] == 1 and not osk.shown


def test_the_phone_s_keyboard_types_as_edits(tmp_path, _keys_after):
    """Swipe typing, a correction and a held Backspace arrive as characters
    taken back and text; they type through the console's keyboard's own
    source, so the keyboard stays and no physical keyboard is seen."""
    ws, drv, page = _phone(tmp_path)
    ed = ws.editor
    ed.set_text("")
    page.heard(ws, {"kb": 290})
    _run(ws, drv)
    page.heard(ws, {"typed": [0, "teh quick"]})         # a swiped pair of words
    _run(ws, drv, 30)
    assert ed.lines[0] == "teh quick"
    page.heard(ws, {"typed": [9, "the quick "]})        # the correction over them
    _run(ws, drv, 60)
    assert ed.lines[0] == "the quick "
    page.heard(ws, {"typed": [0, "caf\u00e9 \U0001F600\n"]})    # past ASCII: left out, cleanly
    _run(ws, drv, 20)
    assert ed.lines[:2] == ["the quick caf ", ""], ed.lines[:2]
    page.heard(ws, {"typed": [3, ""]})                  # a held Backspace: over the line break too
    _run(ws, drv, 20)
    assert not page._typed, "all of it typed"
    assert ed.lines[0] == "the quick ca" and len(ed.lines) == 1
    assert ws.osk.shown and ws.osk.sys and not ws.osk.keys_seen


def test_the_console_s_own_keys_stand_in_for_the_phone_s(tmp_path, _keys_after):
    """Never no keyboard: a page that could not bring the phone's says so
    and Moybyte's keys dock meanwhile, a tap above them still the page's to
    try again with; Settings' switch chooses them for good; and a physical
    keyboard puts both away."""
    ws, drv, page = _phone(tmp_path)
    osk = ws.osk
    _run(ws, drv)
    page.heard(ws, {"kb": -2})
    _run(ws, drv)
    assert osk.shown and not osk.sys and osk.keys, "Moybyte's keys meanwhile"
    k = page.keys(ws)
    assert k[0] == 1 and k[6] == osk.rect[1], ("a tap above them means typing", k)
    page.heard(ws, {"kb": 300})             # the tap's own focus brought it
    _run(ws, drv)
    assert osk.shown and osk.sys and osk.rect[3] == 300
    ws.toggles.set_phone_keys(False)
    _run(ws, drv)
    assert osk.shown and not osk.sys and page.keys(ws) is None, "the switch: Moybyte's keys"
    assert ws.system.get("phone_keys") is False
    ws.toggles.set_phone_keys(True)
    _run(ws, drv)
    assert osk.sys
    osk.keys_used()
    _run(ws, drv)
    assert not osk.shown and page.keys(ws) is None


def test_a_field_s_kind_reaches_the_phone_s_keyboard(tmp_path, _keys_after):
    """Code gets no correction and a field prose: the frame's `keys` names
    the kind and what Enter does. A page that comes to bring the phone's
    keyboard takes the console's own keys' place."""
    from test_osk import _name_field
    ws, drv = _name_field(tmp_path)
    assert ws.osk.shown and ws.osk.keys
    page = ws.page = page_link.PageLink()
    assert page.keys(ws) is None, "a page that brings no keyboard"
    page.heard(ws, {"keys": 1})
    _run(ws, drv)
    k = page.keys(ws)
    assert k is not None and k[:3] == [1, "text", "done"], k
    assert not ws.osk.shown, "its height is not said yet"


def test_the_page_s_keyboard_block_shares_no_name_with_the_rest_of_the_page():
    """The page's scripts are one global scope: a name the keyboard block
    declares again takes the other's value (its ask was once named as the
    stored keys' localStorage key is, and never opened a keyboard)."""
    import re
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "firmware", "web_runner")
    core = open(os.path.join(root, "page_core.html"), encoding="utf-8").read()
    tail = open(os.path.join(root, "page_tail.js"), encoding="utf-8").read()
    a = core.index("// THE PHONE'S KEYBOARD (console_osk.py")
    b = core.index('cv.addEventListener("keyup"', a)
    block, rest = core[a:b], core[:a] + core[b:] + tail

    def top(src):
        """The names the block declares at its top level: its `var`s and
        its functions outside any brace."""
        out, depth, at = set(), 0, 0
        for m in re.finditer(r"[{}]|\bvar ([^;]*);|\bfunction (\w+)\(", src):
            if m.group(0) == "{":
                depth += 1
            elif m.group(0) == "}":
                depth -= 1
            elif depth == 0 and m.group(2):
                out.add(m.group(2))
            elif depth == 0:
                decl = re.sub(r"\{[^{}]*\}|\[[^\[\]]*\]|\([^()]*\)", "0", m.group(1))
                out.update(re.findall(r"(?:^|,)\s*(\w+)\s*(?==|,|$)", decl))
                depth += m.group(0).count("{") - m.group(0).count("}")
        return out

    def names(src):
        out = set(re.findall(r"\bfunction (\w+)\(", src))
        for decl in re.findall(r"\bvar ([^;]*);", src):
            out.update(re.findall(r"(?:^|,)\s*(\w+)\s*(?==|,|$)",
                                  re.sub(r"\{[^{}]*\}|\[[^\[\]]*\]|\([^()]*\)", "0", decl)))
        return out
    mine = top(block)
    assert {"KBK", "KB", "KB_KIND", "kbInp", "kbKeys", "kbOpen"} <= mine, mine
    assert all(n.lower().startswith("kb") for n in mine), sorted(mine)
    assert not mine & names(rest), sorted(mine & names(rest))
