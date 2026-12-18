"""The stops one frame records are bounded by what its views show, never by
how long a page runs (moy_ui_api.c's mua_beyond): of the rows a scroll
holds past its view, only the line nearest the view on each side, and the
focused row and the line on each side of it, take a stop -- the ones a key
steps onto next, which the reveal then scrolls in. So every row of a page
longer than MOY_UI_API_STOPS is reached by a tap once it shows and by the
keys from the first to the last (a rail of 76 verbs lost every row past
its 40th, the Handbook's past `scene`)."""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "uitree_fixtures")]

DT = 1 / 30
N = 100

PY = '''
import uitree as ui

s = ui.state(items=ui.model(key="id", id="", title="", group=""), went="")


def opened():
    s.items = [dict(id="r%d" % i, title="Row %d" % i, group="Group %d" % (i // 10)) for i in range(N)]


ui.hook("opened", opened)


def pick(row):
    s.went = row.id


ui.action("pick", "Open", pick, takes="row")


def build():
    with ui.page("Rows"):
        with ui.scroll("list"):
            with ui.rows("items", group="{.group}"):
                ui.link("pick", "", label="{.title}")
'''.replace("N)", "%d)" % N)


def _rows(config):
    import uitree_app
    import uitree_c
    import uitree_conf as C
    import uitree_parity as P
    from runtime.host_api import ConsoleDriver
    g = P._goldens()
    root = tempfile.mkdtemp(prefix="stops_in_view_")
    app_py = os.path.join(root, "rows", "app.py")
    os.makedirs(os.path.dirname(app_py))
    with open(app_py, "w") as fh:
        fh.write(PY)
    mod = C._module(app_py)
    cls = uitree_app.app_layer("rows_c", "Rows", mod.build, engine=uitree_c.CEngine)
    ws = g._build(g.CONFIGS[config], os.path.join(root, "carts"))
    app = P.host(ws, cls)
    drv = ConsoleDriver(ws)
    most = [0]

    def settle(n=8):
        for _ in range(n):
            g._quiesce(ws)
            ws.mark_dirty()
            drv.frame(DT)
            most[0] = max(most[0], len(_stops(app.engine)))

    def done():
        ws.home.go_home()
        from runtime import scheduler
        scheduler.SCHED.reset()
        g._ui().theme_uninstall()
    settle(3)
    return ws, drv, app, settle, most, done


def _inside(b, v):
    """Whether box b lies wholly inside view v."""
    return b is not None and v[1] <= b[1] and b[1] + b[3] <= v[1] + v[3]


def _stops(e):
    """The last frame's stops: (x, y, w, h, flags) each."""
    from runtime import ui_draw
    out = []
    while True:
        got = ui_draw._C.api_stop_box(e._ui.ctx, len(out))
        if got is None:
            return out
        out.append(tuple(got))


def _view(e):
    """The scrolling view's box: the least of the frame's page stops."""
    return min((b for b in _stops(e) if b[4] & 1), key=lambda b: b[2] * b[3])[:4]


def test_the_keys_walk_every_row_of_a_long_scroll_down_and_back(capsys):
    ws, drv, app, settle, most, done = _rows("tdeck_320x240_fs1_dark")
    try:
        e = app.engine
        assert e._focus_key() == "r0/pick", e._focus_key()
        seen = [e._focus_key()]
        for _ in range(N - 1):
            drv.press("down")
            settle()
            seen.append(e._focus_key())
            assert _inside(e._ui.box(seen[-1]), _view(e)), seen[-1]
        assert seen == ["r%d/pick" % i for i in range(N)], seen
        for _ in range(N - 1):
            drv.press("up")
            settle()
            seen.append(e._focus_key())
            assert _inside(e._ui.box(seen[-1]), _view(e)), seen[-1]
        assert seen[N:] == ["r%d/pick" % i for i in range(N - 2, -1, -1)], seen
        drv.press("a")
        settle(3)
        assert e.s._v["went"] == "r0"
        assert most[0] < 40, most[0]
        assert "past the ones it records" not in capsys.readouterr().out
    finally:
        done()


def test_a_click_reaches_every_row_of_a_long_scroll_once_the_wheel_brings_it_in(capsys):
    ws, drv, app, settle, most, done = _rows("p4_1024x600_cs2_fs1_windowed")
    try:
        e = app.engine
        cx, cy, _w, _h = ws.wm.windows[app.id].content_rect()
        for i in range(N):
            key = "r%d/pick" % i
            for _ in range(60):
                v, b = _view(e), e._ui.box(key)
                if _inside(b, v):
                    break
                drv.hover(cx + v[0] + v[2] // 2, cy + v[1] + v[3] // 2)
                drv.wheel(0, 1)
                settle(12)
            assert _inside(b, v), (key, b, v)
            drv.click(cx + b[0] + b[2] // 2, cy + b[1] + b[3] // 2)
            settle(3)
            assert e.s._v["went"] == "r%d" % i, (key, e.s._v["went"])
        assert most[0] < 48, most[0]
        assert "past the ones it records" not in capsys.readouterr().out
    finally:
        done()


def test_home_end_and_the_page_keys_reach_rows_past_the_view(capsys):
    """Home and End land on the scroll's first and last row, and PgDn and
    PgUp step a view of rows less one each time, as far past the view as
    that reaches: the page's first and last stops are always kept, and a
    page step the kept stops run out on takes the rest from the stops the
    next frame keeps for it."""
    from runtime import moy_input as mi
    ws, drv, app, settle, most, done = _rows("tdeck_320x240_fs1_dark")
    try:
        e = app.engine

        def key(code):
            drv.key_down(code)
            drv.frame(DT)
            drv.key_up(code)
            settle(30)
            f = e._focus_key()
            assert _inside(e._ui.box(f), _view(e)), f
            return int(f.split("/")[0][1:])
        assert e._focus_key() == "r0/pick"
        a = key(mi.KEY_PGDN)
        b = key(mi.KEY_PGDN)
        c = key(mi.KEY_PGDN)
        assert 2 < a and b - a == a and c - b == a, (a, b, c)
        assert key(mi.KEY_END) == N - 1
        d = key(mi.KEY_PGUP)
        assert key(mi.KEY_PGUP) == d - a == N - 1 - 2 * a, d
        assert key(mi.KEY_HOME) == 0
        assert key(mi.KEY_END) == N - 1
        assert most[0] < 40, most[0]
        assert "past the ones it records" not in capsys.readouterr().out
    finally:
        done()
