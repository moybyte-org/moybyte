"""App status items and the handheld control center
(runtime/system/status_items.py, docs/theme_and_shell_2026-11.md §8.6): an
item is a preallocated record, ordered by `order` then age, swept with its
process, its section run as its process; the handheld bar's status cluster
is one focus stop that opens the control center; on the desk an item is a
cell that opens its menu. And Stop & play: a compiled game the VM must stop
for while the music holds the radio asks first."""

import pytest

import moybyte
from runtime import moy_log
from runtime.status_items import ITEMS, ON, PAUSED, CAP
from ws_helpers import build_desktop_ws, build_ws, make_drv


class Section:
    """A Python section: its rows, and who it ran as when described and
    pressed."""

    def __init__(self):
        self.drawn = []
        self.stops = 0

    def panel(self):
        self.drawn.append(moy_log.current())
        return "text Song\tStation\nbutton pause Pause\nbutton stop Stop"

    def press(self, rid, v):
        self.drawn.append(moy_log.current())
        if rid == "stop":
            self.stops += 1


@pytest.fixture(autouse=True)
def _fresh():
    for it in ITEMS.slots:
        if it.pid:
            ITEMS._free(it)
    yield
    for it in ITEMS.slots:
        if it.pid:
            ITEMS._free(it)


def _as(pid, fn, *a):
    was = moy_log.current()
    moy_log.current(pid)
    try:
        return fn(*a)
    finally:
        moy_log.current(was)


def test_items_are_ordered_capped_and_swept_with_their_process():
    a = _as(7, moybyte.status, "music", Section(), 5)
    b = _as(8, moybyte.status, "pulse", Section(), 1)
    assert a.pid == 7 and b.pid == 8
    assert ITEMS.count() == 0, "an item shows only once it says so"
    a.show()
    b.show(PAUSED)
    assert [it.pid for it in ITEMS.shown] == [8, 7], "lower order first"
    assert b.state == PAUSED
    rest = [_as(9, moybyte.status, "stop", Section(), 0) for _ in range(CAP)]
    assert rest[-1] is None and sum(r is not None for r in rest) == CAP - 2
    moybyte.WAKES.end(7)
    assert a.pid == 0 and [it.pid for it in ITEMS.shown] == [8]
    b.remove()
    assert ITEMS.count() == 0


def test_a_change_moves_the_generation_and_allocates_no_record():
    it = _as(7, moybyte.status, "music", Section(), 0)
    it.show()
    gen, lgen = ITEMS.gen, ITEMS.layout_gen
    it.changed()
    assert ITEMS.gen != gen and ITEMS.layout_gen == lgen, "a change moves no layout"
    it.show(ON)
    assert ITEMS.gen == gen + 1, "showing the state it shows is no change"
    slots = list(ITEMS.slots)
    it.remove()
    it2 = _as(7, moybyte.status, "music", Section(), 0)
    assert it2 in slots, "the records are the preallocated ones"


def test_the_post_hook_is_bound_when_moybyte_loads():
    """The hook is bound with the boot's objects: its bound method lives as
    long as the console, and made at the first process's end it sat at the
    top of the P4's gc heap, parting its longest free run for good."""
    assert moybyte._STATUS is ITEMS
    assert ITEMS.post == moybyte.WAKES.post


def test_the_section_draws_as_its_process(tmp_path):
    ws = build_ws(tmp_path)
    sec = Section()
    it = _as(42, moybyte.status, "music", sec, 0)
    it.show()
    ws.widget_tap("control")
    assert ws.sysmenu.open and type(ws.sysmenu.comp).__name__ == "ControlCenter"
    ws.frame(1 / 30)
    drv = make_drv(ws)
    _tap_row(ws, drv, "0.2/press")
    assert sec.stops == 1 and sec.drawn and set(sec.drawn) == {42}, "described and pressed as its process"
    assert moy_log.current() != 42, "the shell's again after"


def test_the_handheld_cluster_is_one_stop_that_opens_the_control_center(tmp_path):
    ws = build_ws(tmp_path)
    it = _as(42, moybyte.status, "music", Section(), 0)
    it.show()
    ws.frame(1 / 30)
    items = ws.bar_layer.focus_items("home")
    names = [i[2] for i in items]
    assert names.count("cluster") == 1
    assert not {"wifi", "battery", "control", "status"} & set(names)
    drv = make_drv(ws)
    k = names.index("cluster")
    assert ws.bar_layer.focus_enter("home", k=k)
    drv.press("a")
    drv.frame(1 / 30)
    assert ws.sysmenu.open and ws.sysmenu.widget == "control"


def test_the_desk_item_is_a_cell_that_opens_its_menu(tmp_path):
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    sec = Section()
    it = _as(42, moybyte.status, "music", sec, 0)
    it.show()
    ws.home.open_desk()
    ws.frame(1 / 30)
    got = ws.bar_layer.cell("desk", "status")
    assert got is not None
    bar, (x, y, w, h) = got
    ws.bar_layer.handle_bar_tap("desk", x + w // 2, y + h // 2)
    assert ws.sysmenu.open and ws.sysmenu.widget == "status"
    assert ws.status_open is it
    ws.frame(1 / 30)
    assert ws.sysmenu.comp.host.box("%d.2/press" % it.k) is not None, "its rows in the menu"
    it.remove()
    assert not ws.sysmenu.open, "the item's menu closes with it"


def _tap_row(ws, drv, rid):
    """Tap the middle of row `rid` of the open desk menu, after asserting it
    lies inside the menu's card (a tap outside it closes the menu); the
    press frame, then the release frame the row acts on."""
    comp = ws.sysmenu.comp
    x, y, w, h = comp.host.box(rid)
    px, py, pw, ph = ws.sysmenu.panel_rect()
    assert px <= x and x + w <= px + pw and py <= y and y + h <= py + ph, \
        (rid, (x, y, w, h), (px, py, pw, ph))
    drv.click(x + w * 3 // 4, y + h // 2)
    for _ in range(2):
        drv.frame(1 / 30)
    assert ws.sysmenu.open, "a tap on a row keeps the menu open"


@pytest.mark.parametrize("fs", [1, 2])
def test_a_tap_on_a_desk_menu_row_acts_on_it(tmp_path, fs):
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0, font_scale=fs)
    sec = Section()
    it = _as(42, moybyte.status, "music", sec, 0)
    it.show()
    ws.home.open_desk()
    ws.notices.open_status_menu(it)
    drv = make_drv(ws)
    drv.frame(1 / 30)
    _tap_row(ws, drv, "%d.2/press" % it.k)
    assert sec.stops == 1, "the app's button heard its tap"


@pytest.mark.parametrize("fs", [1, 2])
def test_a_tap_on_a_compiled_panel_row_acts_on_it(tmp_path, fs):
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0, font_scale=fs)
    from runtime.status_items import parse
    h = ITEMS.show_compiled(42, "music", PAUSED, 3)
    it = ITEMS.slots[h - 1]
    ITEMS.panels[it.k].set(parse(PANEL))
    heard = []
    was = ITEMS.post
    ITEMS.post = lambda pid, name, args: heard.append(args)
    try:
        ws.home.open_desk()
        ws.notices.open_status_menu(it)
        drv = make_drv(ws)
        drv.frame(1 / 30)
        k = it.k
        _tap_row(ws, drv, "%d.1/press" % k)
        _tap_row(ws, drv, "%d.2/flag" % k)
        _tap_row(ws, drv, "%d.3/v" % k)
    finally:
        ITEMS.post = was
    assert heard[:2] == [(h, "skip", 1), (h, "shuffle", 0)], heard
    assert ITEMS.panels[it.k].v[2] == 0, "the toggle flipped"
    assert len(heard) == 3 and heard[2][1] == "vol" and heard[2][2] != 6, heard
    assert ITEMS.panels[it.k].v[3] == heard[2][2], "the slider moved where it was tapped"


def test_stop_and_play_stops_the_stream_then_opens_the_game(tmp_path, monkeypatch):
    ws = build_ws(tmp_path)
    from runtime import devices
    stopped = []
    opened = []

    class Media:
        def stop(self):
            stopped.append(moy_log.current())

        def running(self):
            return 0                    # the run given back at once

    monkeypatch.setattr(devices, "api", lambda name: Media() if name == "media" else None)
    monkeypatch.setattr(ws, "open", lambda cart: opened.append(cart))
    cart = {"title": "Doom"}
    ws.notices.ask_stop_music(cart)
    c = ws.confirm
    assert c.open and c.title == "Stop the music to play Doom?"
    c.cancel()
    assert not stopped and not opened, "Cancel leaves the music playing"
    ws.notices.ask_stop_music(cart)
    ws.confirm._act()
    assert stopped and opened == [cart]


def test_a_game_that_fits_only_without_the_music_asks_first(tmp_path, monkeypatch):
    ws = build_ws(tmp_path)
    from runtime import player as P

    why = ["media"]
    ended = []
    monkeypatch.setattr(P._moy_play, "info", lambda run: (0,) * 11 + (why[0], 0), raising=False)
    monkeypatch.setattr(P._moy_play, "end", lambda run, *a: ended.append(run), raising=False)
    asked = []
    monkeypatch.setattr(ws.notices, "ask_stop_music", lambda cart: asked.append(cart))
    cart = {"title": "Doom", "runtime": "wasm"}
    ws.run.player._log_begin(cart)
    assert moy_log.current() != moy_log.SHELL
    assert ws.run.player.pace.music_keeps_the_vm(5, cart)
    assert asked == [cart] and ended == [5] and ws.run.player.declined
    # the declined run's process is over: the dialog's answer, which stops
    # the shell's stream, runs as the shell
    assert moy_log.current() == moy_log.SHELL and ws.run.player.pid is None
    why[0] = "lease"
    assert not ws.run.player.pace.music_keeps_the_vm(5, cart), "another hold: the verdict stands"


# -- a compiled program's item: the panel it describes ---------------------------

PANEL = ("text Now playing\tGroove Salad\n"
         "button skip Skip\n"
         "toggle shuffle Shuffle 1\n"
         "slider vol Volume 0 10 6")


def test_a_description_parses_into_rows_or_is_refused():
    from runtime.status_items import parse, ROWS_MAX, TEXT, BUTTON, TOGGLE, SLIDER
    assert parse(PANEL) == [
        (TEXT, "", "Now playing", "Groove Salad", 0, 0, 0),
        (BUTTON, "skip", "Skip", "", 1, 0, 0),
        (TOGGLE, "shuffle", "Shuffle", "", 1, 0, 0),
        (SLIDER, "vol", "Volume", "", 6, 0, 10)]
    assert parse("") == [] and parse(None) == [] and parse("\n\n") == []
    assert parse("button go Go to the next one") == [
        (BUTTON, "go", "Go to the next one", "", 1, 0, 0)], "a label runs to the line's end"
    assert parse("slider v Level two 0 4 9")[0][2:] == ("Level two", "", 4, 0, 4), \
        "a value outside the range is held to it"
    for bad in ("image x y", "button skip", "toggle t T 2", "toggle t T on",
                "slider v V 5 5 5", "slider v V 0 9", "text ", "button " + "x" * 17 + " X"):
        assert parse(bad) is None, bad
    assert parse("\n".join(["text a"] * ROWS_MAX)) is not None
    assert parse("\n".join(["text a"] * (ROWS_MAX + 1))) is None


def test_a_compiled_item_is_a_slot_its_panel_drawn_by_the_shell(tmp_path):
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    from runtime.status_items import parse
    h = ITEMS.show_compiled(42, "music", PAUSED, 3)
    it = ITEMS.slots[h - 1]
    assert ITEMS.of(42, h) is it and ITEMS.of(43, h) is None and ITEMS.of(42, h + 1) is None
    assert it.visible and it.state == PAUSED and ITEMS.bare(it), "no panel: a bare item"
    ITEMS.panels[it.k].set(parse(PANEL))
    assert not ITEMS.bare(it) and ITEMS.rows(it) == 4
    heard = []
    was = ITEMS.post
    ITEMS.post = lambda pid, name, args: heard.append((pid, name, args))
    try:
        ws.home.open_desk()
        ws.notices.open_status_menu(it)
        ws.frame(1 / 30)
        assert ws.sysmenu.open and ws.status_open is it
        drv = make_drv(ws)
        for k in ("a", "down", "a", "down", "right"):    # Skip, Shuffle, Volume
            drv.press(k)
            drv.frame(1 / 30)
    finally:
        ITEMS.post = was
    assert heard == [(42, "moybyte.status", (h, "skip", 1)),
                     (42, "moybyte.status", (h, "shuffle", 0)),
                     (42, "moybyte.status", (h, "vol", 7))], heard
    assert ITEMS.panels[it.k].v[2:4] == [0, 7], "a row keeps the value it moved to"
    moybyte.WAKES.end(42)
    assert it.pid == 0 and not ws.sysmenu.open, "the end sweeps it, its menu closed"


def test_a_bare_item_opens_its_app(tmp_path, monkeypatch):
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    opened = []
    monkeypatch.setattr(ws.notices, "open_status_app", lambda item: opened.append(item))
    it = ITEMS.slots[ITEMS.show_compiled(42, "music", ON, 0) - 1]
    ws.home.open_desk()
    ws.frame(1 / 30)
    bar, (x, y, w, h) = ws.bar_layer.cell("desk", "status")
    ws.bar_layer.handle_bar_tap("desk", x + w // 2, y + h // 2)
    assert opened == [it] and not ws.sysmenu.open, "the desk's tap opens the app, no menu"


def test_a_bare_item_s_card_is_one_open_row_on_a_handheld(tmp_path, monkeypatch):
    ws = build_ws(tmp_path)
    opened = []
    monkeypatch.setattr(ws.notices, "open_status_app", lambda item: opened.append(item))
    it = ITEMS.slots[ITEMS.show_compiled(42, "music", ON, 0) - 1]
    ws.frame(1 / 30)
    ws.widget_tap("control")
    assert ws.sysmenu.open and type(ws.sysmenu.comp).__name__ == "ControlCenter"
    drv = make_drv(ws)
    drv.frame(1 / 30)
    _tap_row(ws, drv, "%d./press" % it.k)
    assert opened == [it]


def _page_item():
    import status_page_app as P
    del P.RAN[:], P.DRAWN[:]
    it = _as(42, moybyte.status, "music", P.PageSection(), 0)
    it.show()
    return P, it


def _slot(ws):
    return next(sc for sc in ws.sysmenu.comp.secs if sc is not None)


def test_a_page_section_draws_in_its_slot_and_its_taps_run_as_its_process(tmp_path):
    """A Python section that is a page (a canvas and a button) is drawn by
    its own engine in its slot of the control center, inside the card, and a
    tap on either runs as the item's process."""
    P, it = _page_item()
    ws = build_ws(tmp_path)
    ws.widget_tap("control")
    for _ in range(2):
        ws.frame(1 / 30)
    assert ITEMS.page(it) is P.page and not ITEMS.bare(it)
    sc = _slot(ws)
    px, py, pw, ph = ws.sysmenu.panel_rect()
    x, y, w, h = P.DRAWN[-1]
    assert px <= x and x + w <= px + pw and py <= y and y + h <= py + ph, "drawn inside the card"
    drv = make_drv(ws)
    drv.click(x + 4, y + 4)
    for _ in range(2):
        drv.frame(1 / 30)
    bx, by, bw, bh = sc.host.box("ping")
    drv.click(bx + bw // 2, by + bh // 2)
    for _ in range(2):
        drv.frame(1 / 30)
    assert P.RAN == [("dot", 42), ("ping", 42)]
    assert moy_log.current() != 42, "the shell's again after"


def test_a_page_section_s_changed_hook_runs_as_its_process(tmp_path):
    """`item.changed()` with the card open runs the page's `changed` hook,
    as Music's card has for its volume and track, as the item's process."""
    P, it = _page_item()
    ws = build_ws(tmp_path)
    ws.widget_tap("control")
    for _ in range(2):
        ws.frame(1 / 30)
    del P.RAN[:]
    it.changed()
    ws.popover_touch()          # the tap that changed it draws the card again
    for _ in range(2):
        ws.frame(1 / 30)
    assert P.RAN == [("changed", 42)]
    assert moy_log.current() != 42, "the shell's again after"


def test_a_status_change_with_no_input_draws_a_frame(tmp_path):
    """An item that moves on its own (a track ending, a pause from another
    client) draws the next frame: an open card runs its `changed` hook and
    paints, and with the menu closed the bar's icon follows."""
    P, it = _page_item()
    ws = build_ws(tmp_path)
    for _ in range(3):
        ws.frame(1 / 30)
    f0 = ws.frame_state.frames_drawn
    ws.frame(1 / 30)
    assert ws.frame_state.frames_drawn == f0, "a still desk draws nothing"
    it.show(PAUSED)
    ws.frame(1 / 30)
    assert ws.frame_state.frames_drawn == f0 + 1, "the bar's icon follows"
    ws.widget_tap("control")
    for _ in range(3):
        ws.frame(1 / 30)
    del P.RAN[:]
    f0 = ws.frame_state.frames_drawn
    it.changed()
    ws.frame(1 / 30)
    assert ws.frame_state.frames_drawn == f0 + 1
    assert P.RAN == [("changed", 42)], "the open card ran its hook"


def test_the_control_center_s_focus_enters_a_page_section_and_leaves_it(tmp_path):
    """Down from Wi-Fi lands on the section's top stop, Enter acts there as
    its process, and up from its top stop goes back to Wi-Fi: the slot never
    holds the focus."""
    P, it = _page_item()
    ws = build_ws(tmp_path)
    ws.widget_tap("control")
    drv = make_drv(ws)
    drv.frame(1 / 30)
    cc = ws.sysmenu.comp
    seen = []
    for _ in range(6):
        drv.press("down")
        for _ in range(2):
            drv.frame(1 / 30)
        seen.append(cc.page.focused_id())
        if seen[-1] == "sec0":
            break
    sc = _slot(ws)
    assert seen[-2:] == ["wifi", "sec0"] and sc.engine.focused_id() == "ping", seen
    drv.press("a")
    for _ in range(2):
        drv.frame(1 / 30)
    assert P.RAN == [("ping", 42)]
    drv.press("up")
    for _ in range(2):
        drv.frame(1 / 30)
    assert cc.page.focused_id() != "sec0", "up from its top stop leaves the slot"


def test_a_desk_menu_hosts_a_page_section(tmp_path):
    P, it = _page_item()
    ws = build_desktop_ws(tmp_path, panel_diagonal_in=7.0)
    ws.home.open_desk()
    ws.notices.open_status_menu(it)
    drv = make_drv(ws)
    for _ in range(2):
        drv.frame(1 / 30)
    bx, by, bw, bh = _slot(ws).host.box("ping")
    drv.click(bx + bw // 2, by + bh // 2)
    for _ in range(2):
        drv.frame(1 / 30)
    assert P.RAN == [("ping", 42)]
