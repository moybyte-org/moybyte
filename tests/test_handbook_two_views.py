"""Two scroll views side by side on one page, the Handbook's rail and its
entry on the desk: a view scrolled leaves the other's stops where they are
drawn and taking a click. A frame records its stops in MOY_UI_API_STOPS
slots (native/moy_ui/moy_ui_api.h), the views' in the order they draw, so
the room is what every view shows at once: a rail scrolled to show more
rows leaves the entry's links, drawn after it, taking a click. The UI
checks (tests/ui_checks.py `lost`) fail any console frame that draws a
stop past them."""

from runtime import host_app, ui_draw
from ws_helpers import no_unlock_banner

DT = 1 / 30


def _book(tmp_path, pid):
    ws = host_app.build_workstation(str(tmp_path / "carts"), sys_size=(1280, 800),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True)
    ws.home.open_desk()
    no_unlock_banner(ws)
    drv = host_app.ConsoleDriver(ws)
    app = ws.app("handbook")
    ws.spine.open_app(app)
    _frames(drv)
    ws.wm.toggle_max(ws.wm.windows["handbook"])         # the desk's whole glass, as the owner's
    _frames(drv)
    app.show(pid, deep=False)
    _frames(drv)
    return ws, drv, app


def _frames(drv, n=4):
    for _ in range(n):
        drv.frame(DT)


def _stops(e):
    out = []
    while True:
        got = ui_draw._C.api_stop_box(e._ui.ctx, len(out))
        if got is None:
            return out
        out.append(tuple(got))


def _rail(e):
    """The rail's view: the smallest page stop under the search field."""
    x0 = e._ui.box("query")[0]
    return min((b for b in _stops(e) if b[4] & 1 and b[0] <= x0 < b[0] + b[2]),
               key=lambda b: b[2] * b[3])


def _entry(e):
    """The entry's view: the page stop right of the rail."""
    r = _rail(e)
    return max((b for b in _stops(e) if b[4] & 1 and b[0] >= r[0] + r[2]), key=lambda b: b[2] * b[3])


def _first_row(e):
    """The first of the rail's rows its view shows: where it is scrolled to."""
    import handbook_app as H
    v = _rail(e)
    for r in H.s.pages:
        b = e._ui.box("%s/pick" % r.id)
        if b is not None and v[1] <= b[1] < v[1] + v[3]:
            return r.id
    return None


def _in(p, v):
    return v[0] <= p[0] < v[0] + v[2] and v[1] <= p[1] < v[1] + v[3]


def _scroll_rail(ws, drv, e, how, n):
    """The rail moved by `n` wheel notches (down for n > 0), or dragged `n`
    row pitches (the list moving up for n > 0)."""
    cx, cy, _w, _h = ws.wm.windows["handbook"].content_rect()
    v = _rail(e)
    mx, my = cx + v[0] + v[2] // 2, cy + v[1] + v[3] // 2
    if how == "wheel":
        drv.hover(mx, my)
        for _ in range(abs(n)):
            drv.wheel(0, 1 if n > 0 else -1)
            _frames(drv, 3)
    else:
        step = 24 if n > 0 else -24
        drv.touch(mx, my)
        drv.frame(DT)
        for k in range(1, abs(n) + 1):
            drv.touch_drag(mx, my - step * k)
            drv.frame(DT)
        drv.touch_up()
    _frames(drv, 30)


def _make_it_move(app):
    """The link "Make it move" in the Blocks Map's words: its stop's name
    and the box its words drew in, read from the text the entry drew."""
    import handbook_app as H
    to = [r.to for r in H.s.links]
    assert "move" in to, to
    key = "words.%d" % to.index("move")
    box = app.engine._ui.box(key)
    assert box is not None and box[2] > 0, (key, box)
    return key, box


# the rail's moves: by wheel and by drag, to several offsets, down and back up
MOVES = [("wheel", 2), ("wheel", 5), ("wheel", 9), ("wheel", 14), ("drag", 4), ("drag", 9),
         ("wheel", 9, -4), ("drag", 9, -5), ("wheel", 20, -20)]


def test_a_rail_scrolled_any_way_leaves_the_entrys_link_taking_a_click(tmp_path):
    import handbook_app as H
    ws, drv, app = _book(tmp_path, "cheat.blocks")
    e = app.engine
    cx, cy, _w, _h = ws.wm.windows["handbook"].content_rect()
    key, box = _make_it_move(app)
    seen = set()
    for move in MOVES:
        app.show("cheat.blocks", deep=False)
        _frames(drv)
        _scroll_rail(ws, drv, e, move[0], move[1])
        if len(move) > 2:
            _scroll_rail(ws, drv, e, move[0], move[2])
        seen.add(_first_row(e))
        assert e._ui.box(key) == box, (move, "the entry moved or its link took no stop",
                                       e._ui.box(key), box, len(_stops(e)))
        assert _in((box[0] + box[2] // 2, box[1] + box[3] // 2), _entry(e)), (move, box)
        drv.click(cx + box[0] + box[2] // 2, cy + box[1] + box[3] // 2)
        _frames(drv)
        assert H.s.pid == "move", (move, H.s.pid)
    assert len(seen) >= 5, ("the moves left the rail on too few offsets", seen)


def test_an_entry_scrolled_leaves_the_rails_rows_taking_a_click(tmp_path):
    """The mirror: the entry scrolled by wheel and by drag, the rail left
    where it is, a click on each row the rail shows opens its page."""
    import handbook_app as H
    ws, drv, app = _book(tmp_path, "move")
    e = app.engine
    cx, cy, _w, _h = ws.wm.windows["handbook"].content_rect()
    rail = _rail(e)
    rows = [r.id for r in H.s.pages]
    shown = [pid for pid in rows if (lambda b: b is not None and rail[1] <= b[1]
                                     and b[1] + b[3] <= rail[1] + rail[3])(e._ui.box("%s/pick" % pid))]
    assert len(shown) > 4, shown
    for how, n in (("wheel", 3), ("wheel", 8), ("drag", 6), ("wheel", -4)):
        for pid in (shown[-1], shown[len(shown) // 2], shown[0]):
            app.show("move", deep=False)
            _frames(drv)
            v = _entry(e)
            mx, my = cx + v[0] + v[2] // 2, cy + v[1] + v[3] // 2
            if how == "wheel":
                drv.hover(mx, my)
                for _ in range(abs(n)):
                    drv.wheel(0, 1 if n > 0 else -1)
                    _frames(drv, 3)
            else:
                drv.touch(mx, my)
                drv.frame(DT)
                for k in range(1, n + 1):
                    drv.touch_drag(mx, my - 24 * k)
                    drv.frame(DT)
                drv.touch_up()
            _frames(drv, 30)
            assert _rail(e) == rail, (how, n, "the rail moved")
            b = e._ui.box("%s/pick" % pid)
            assert b is not None, (how, n, pid, "the row took no stop", len(_stops(e)))
            drv.click(cx + b[0] + b[2] // 2, cy + b[1] + b[3] // 2)
            _frames(drv)
            assert H.s.pid == pid, (how, n, pid, H.s.pid)

