"""Two windows on the desk keep apart: a window-bound app cart (Notes on a
note page) and a shell app (the Terminal) over it. Each window's title strip
shows its own title, icon and back, and its own pixels; the keyboard reaches
the focused window alone -- typed text and an editor handle's keys -- and
opening an app leaves the project another surface holds as it was."""

from ws_helpers import build_desktop_ws, make_drv, open_cart, quiesce

DT = 1.0 / 30.0
NOTE = ("story_ideas", "# Story ideas\n\n- [x] A dragon\n")


def _frame(drv):
    quiesce(drv.ws)
    drv.ws.mark_dirty()
    drv.frame(DT)


def _type(drv, text):
    for ch in text:
        drv.key_down(ord(ch))
        _frame(drv)
        drv.key_up(ord(ch))
        _frame(drv)


def _desk(tmp_path):
    """Notes on its note in a window, the Terminal opened over it and
    focused."""
    ws = build_desktop_ws(tmp_path)
    ws.look.set_theme("moy", persist=False)
    ws.bar_layer.clock_text = lambda: "10:30"
    ws.carts_store.save_file("docs", NOTE[0], NOTE[1], ws.carts_root)
    ws.home.open_desk()
    drv = make_drv(ws)
    open_cart(ws, "Notes")
    for _ in range(3):
        _frame(drv)
    ws.run.player.tree.act("open_name", NOTE[0])
    for _ in range(3):
        _frame(drv)
    term = ws.app("terminal")
    ws.spine.open_app(term)
    for _ in range(4):
        _frame(drv)
    assert ws.wm.focus_key == "terminal"
    return ws, drv, term


def _note_text(ws):
    return ws.run.player.ns["ed"].text()


def test_each_window_strip_shows_its_own_title_icon_and_back(tmp_path):
    ws, drv, _term = _desk(tmp_path)
    wm = ws.wm
    notes, term = wm.windows["desktop"], wm.windows["terminal"]
    assert wm._win_title(notes) == "Notes · Story ideas · Markdown"
    assert wm._win_title(term) == "Terminal"
    assert wm._icon_slot(notes) == "notes"
    assert ws.cart.get("title") == "Notes"      # the running app's project is its own
    shows = lambda w: "back" in dict(wm._strip_buttons(w))
    assert shows(notes) == ws.run.player.face.has_page()     # its own way back, or none
    assert not shows(term)
    assert wm._chip_title(notes) == "Notes" and wm._chip_title(term) == "Terminal"


def test_an_app_behind_another_keeps_its_own_icon(tmp_path):
    ws = build_desktop_ws(tmp_path)
    ws.home.open_desk()
    drv = make_drv(ws)
    for name in ("Calc", "Notes"):
        open_cart(ws, name)
        for _ in range(3):
            _frame(drv)
    icons = {w["title"]: w["icon"] for w in ws.wm.chip_model()}
    assert icons == {"Calc": "calc", "Notes": "notes"}


def _strip(ws, win):
    cv = ws.glass_canvas
    x0, y0 = max(0, win.x), max(0, win.y)
    x1, y1 = min(cv.w, win.x + win.w), min(cv.h, win.y + win.title_h)
    buf = bytes(cv._buf)
    return [buf[2 * (y * cv.w + x0):2 * (y * cv.w + x1)] for y in range(y0, y1)]


def test_a_window_drawn_under_another_leaves_its_strip(tmp_path):
    """Notes draws its window every frame under the Terminal's, which
    overlaps it: the Terminal's strip on a quiet frame is the one a whole
    repaint draws, never Notes' page."""
    ws, drv, _term = _desk(tmp_path)
    wm = ws.wm
    term = wm.windows["terminal"]
    for _ in range(4):
        _frame(drv)
    wm._win_sig = None                  # a whole repaint: every window and its chrome
    _frame(drv)
    _frame(drv)
    whole = _strip(ws, term)
    _type(drv, "ls")
    for _ in range(4):
        _frame(drv)
    assert _strip(ws, term) == whole


def test_typing_reaches_the_focused_window_alone(tmp_path):
    ws, drv, term = _desk(tmp_path)
    was = _note_text(ws)
    _type(drv, "xyq")
    assert term.face.line() == "xyq"
    assert _note_text(ws) == was, "the Terminal's keys typed into Notes"
    for name in ("left", "right", "up", "down"):    # the arrows step no other caret
        drv.press(name)
        _frame(drv)
        _frame(drv)
    _type(drv, "\x1b")
    assert ws.run.player.ns["ed"] is not None, "the Terminal's Esc closed Notes' note"
    ws.wm.bring_to_front("desktop")
    for _ in range(2):
        _frame(drv)
    assert ws.wm.focus_key == "desktop"
    _type(drv, "ab")
    assert _note_text(ws) != was
    assert "ab" in _note_text(ws)
    assert term.face.line() == "xyq", "Notes' keys typed into the Terminal"


def test_opening_an_app_leaves_the_editors_project(tmp_path):
    ws = build_desktop_ws(tmp_path)
    ws.home.open_desk()
    drv = make_drv(ws)
    cart = next(c for c in ws.carts.all if c["title"] == "Star Catcher")
    ws.open_in_editor(cart)
    for _ in range(3):
        _frame(drv)
    ws.spine.open_app(ws.app("terminal"))
    for _ in range(3):
        _frame(drv)
    assert ws.editor_app.project.cart.get("title") == "Star Catcher"
    assert ws.wm._win_title(ws.wm.windows["menu"]) == "Editor · Star Catcher"


def test_the_system_menu_dims_the_desk_beside_an_apps_window_once(tmp_path):
    """The menu's wash goes over the app's own pixels again each frame, and over nothing beside them."""
    ws = build_desktop_ws(tmp_path)
    ws.home.open_desk()
    drv = make_drv(ws)
    open_cart(ws, "Calc")
    for _ in range(8):
        quiesce(ws)
        drv.frame(DT)
    win, cv = ws.wm.windows["desktop"], ws.sys_canvas
    x, y, w, h = win.content_rect()
    assert ws.run.canvas.w > w and x + w + 40 < cv.w
    at = (y + h // 2) * cv.w + x + w + 30
    bright = cv._buf[at]
    drv.click(12, 12)
    drv.frame(DT)
    assert ws.sysmenu.open and cv._buf[at] != bright
    dim = cv._buf[at]
    for _ in range(6):
        drv.frame(DT)
        assert cv._buf[at] == dim


def test_the_system_menu_heads_its_cart_group_with_the_window_in_front(tmp_path):
    """An app of the shell's own in front of a cart: none of the cart's verbs."""
    ws = build_desktop_ws(tmp_path)
    ws.home.open_desk()
    drv = make_drv(ws)
    cart = next(c for c in ws.carts.all if c["title"] == "Calc")
    ws.menu_ui._deletable = lambda c: c is cart
    open_cart(ws, "Calc")
    for _ in range(3):
        _frame(drv)

    def heads():
        return [r[4] for r in ws.menu_ui._sysmenu_items() if r[0] == "header"]
    assert heads()[0] == "Calc"
    ws.spine.open_app(ws.app("terminal"))
    for _ in range(3):
        _frame(drv)
    assert ws.wm.focus_key == "terminal" and "Calc" not in heads()


def test_a_page_named_as_its_app_is_named_once(tmp_path, monkeypatch):
    ws = build_desktop_ws(tmp_path)
    ws.home.open_desk()
    drv = make_drv(ws)
    open_cart(ws, "Notes")
    for _ in range(3):
        _frame(drv)
    win = ws.wm.windows["desktop"]
    monkeypatch.setattr(ws.bar_layer, "page_named", lambda where: "Notes")
    assert ws.wm._win_title(win) == "Notes"
    monkeypatch.setattr(ws.bar_layer, "page_named", lambda where: "Story ideas")
    assert ws.wm._win_title(win) == "Notes · Story ideas"
