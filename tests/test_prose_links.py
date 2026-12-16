"""A prose text view's links on a handheld's keys (`face="ui"`, links=,
on=): the links are the view's stops and it takes no keys of its own, so
its last link keeps Up and Down while the view runs on past it -- Down
scrolls on to the view's end before it leaves the view, and Up scrolls back
until the link shows again before it leaves the link."""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "uitree_fixtures")]

from test_stops_in_view import _inside, _view  # noqa: E402

DT = 1 / 30

PY = '''
import uitree as ui

WORDS = "Open \\x01the other page\\x02 from here. " + " ".join(
    ["After the link the words run on, line after line, past the foot of the view."] * 14)
s = ui.state(words=WORDS, links=ui.model(key="k", k="", to=""), went="")


def opened():
    s.links = [dict(k="0", to="other")]


ui.hook("opened", opened)


def go(row):
    s.went = row.to


ui.action("go", "Open", go, takes="row")


def done():
    pass


ui.action("done", "Done", done)


def build():
    with ui.page("Links"):
        with ui.split("col", sizes=("1*", 30), gap=6):
            ui.text_view("words", face="ui", wrap="word", links="links", on="go")
            ui.button("done")
'''


def test_the_keys_scroll_past_a_views_last_link_and_back_before_they_leave_it():
    import uitree_app
    import uitree_c
    import uitree_conf as C
    import uitree_parity as P
    from runtime.host_api import ConsoleDriver
    g = P._goldens()
    root = tempfile.mkdtemp(prefix="prose_links_")
    app_py = os.path.join(root, "links", "app.py")
    os.makedirs(os.path.dirname(app_py))
    with open(app_py, "w") as fh:
        fh.write(PY)
    mod = C._module(app_py)
    cls = uitree_app.app_layer("links_c", "Links", mod.build, engine=uitree_c.CEngine)
    ws = g._build(g.CONFIGS["tdeck_320x240_fs1_dark"], os.path.join(root, "carts"))
    try:
        app = P.host(ws, cls)
        drv = ConsoleDriver(ws)
        e = app.engine

        def key(name):
            drv.press(name)
            for _ in range(8):              # the glide lands
                g._quiesce(ws)
                ws.mark_dirty()
                drv.frame(DT)
            return e._focus_key(), e._ui.box("words.0")[1]
        for _ in range(3):
            ws.mark_dirty()
            drv.frame(DT)
        f, y0 = e._focus_key(), e._ui.box("words.0")[1]
        if f != "words.0":
            f, y0 = key("up")
        assert f == "words.0", f
        ys = [y0]
        for _ in range(30):                 # Down scrolls on, the link kept, to the view's end
            f, y = key("down")
            if f != "words.0":
                break
            ys.append(y)
        assert f == "done", f
        assert len(ys) > 2 and ys == sorted(ys, reverse=True) and ys[-1] < y0, ys
        f, y = key("up")                    # Up comes back to the link, scrolled where it was left
        assert f == "words.0", f
        for _ in range(30):                 # and scrolls back until the link shows
            f, y = key("up")
            if f != "words.0" or y >= y0:
                break
        assert f == "words.0" and y == y0, (f, y, y0)
        drv.press("a")                      # and A follows it
        for _ in range(3):
            ws.mark_dirty()
            drv.frame(DT)
        assert e.s._v["went"] == "other"
    finally:
        ws.home.go_home()
        from runtime import scheduler
        scheduler.SCHED.reset()
        g._ui().theme_uninstall()


# -- a view with more links than one frame shows ------------------------------------

SINGLES, BUNCH = 20, 20     # a paragraph a link, then one paragraph of BUNCH links

MANY = '''
import uitree as ui

PARAS = ["Paragraph %d opens \\x01page %d\\x02, and its words run on past the link, line after line, "
         "so the view holds more than it shows." % (i, i) for i in range(SINGLES)]
PARAS.append("The index: " + ", ".join("\\x01entry %d\\x02" % (SINGLES + i) for i in range(BUNCH)) + ".")
s = ui.state(words="\\n".join(PARAS), links=ui.model(key="k", k="", to=""), went="")


def opened():
    s.links = [dict(k=str(i), to="p%d" % i) for i in range(SINGLES + BUNCH)]


ui.hook("opened", opened)


def go(row):
    s.went = row.to


ui.action("go", "Open", go, takes="row")


def done():
    pass


ui.action("done", "Done", done)


def build():
    with ui.page("Links"):
        with ui.split("col", sizes=("1*", 30), gap=6):
            ui.text_view("words", face="ui", wrap="word", links="links", on="go")
            ui.button("done")
'''.replace("SINGLES", str(SINGLES)).replace("BUNCH", str(BUNCH))


def _many(config):
    """The app above on a console built as `config`: (ws, driver, app, done)."""
    import uitree_app
    import uitree_c
    import uitree_conf as C
    import uitree_parity as P
    from runtime.host_api import ConsoleDriver
    g = P._goldens()
    root = tempfile.mkdtemp(prefix="prose_many_")
    app_py = os.path.join(root, "many", "app.py")
    os.makedirs(os.path.dirname(app_py))
    with open(app_py, "w") as fh:
        fh.write(MANY)
    mod = C._module(app_py)
    cls = uitree_app.app_layer("many_c", "Links", mod.build, engine=uitree_c.CEngine)
    ws = g._build(g.CONFIGS[config], os.path.join(root, "carts"))
    app = P.host(ws, cls)
    drv = ConsoleDriver(ws)

    def done():
        ws.home.go_home()
        from runtime import scheduler
        scheduler.SCHED.reset()
        g._ui().theme_uninstall()

    def settle(n=8):
        for _ in range(n):
            g._quiesce(ws)
            ws.mark_dirty()
            drv.frame(DT)
    settle(3)
    return ws, drv, app, settle, done




def test_every_link_of_a_long_view_is_a_stop_the_keys_walk_in_order(capsys):
    """Forty links, twenty of them in one paragraph: Tab walks every one in
    the view's order, each scrolled into view as focus lands on it, and
    Down walks the paragraphs' links one by one -- none past the sixteenth
    draws as plain words, and no frame records more stops than it holds."""
    ws, drv, app, settle, done = _many("tdeck_320x240_fs1_dark")
    try:
        e = app.engine
        e._ui.focus("words.0")
        settle()
        assert e._focus_key() == "words.0"
        seen = ["words.0"]
        for _ in range(SINGLES - 1):            # Down: a paragraph's link to the next one's
            drv.press("down")
            settle()
            seen.append(e._focus_key())
        assert seen == ["words.%d" % i for i in range(SINGLES)], seen
        for _ in range(SINGLES - 1):            # Up: back the same way, each scrolled in
            drv.press("up")
            settle()
            seen.append(e._focus_key())
            assert _inside(e._ui.box(seen[-1]), _view(e)), seen[-1]
        assert seen[SINGLES:] == ["words.%d" % i for i in range(SINGLES - 2, -1, -1)], seen
        seen = ["words.0"]
        for _ in range(SINGLES + BUNCH):        # Tab: every link in the view's order, then on
            drv.key_down(9)
            drv.key_up(9)
            settle()
            f = e._focus_key()
            seen.append(f)
            if f.startswith("words."):
                v = _view(e)
                assert _inside(e._ui.box(f), v), (f, e._ui.box(f), v)
        assert seen[:-1] == ["words.%d" % i for i in range(SINGLES + BUNCH)], seen
        assert seen[-1] == "done", seen
        from moy_input import SHIFT
        drv.key_down(9, SHIFT)                  # Shift+Tab back onto the last link, which A follows
        drv.frame(DT)
        drv.key_up(9, SHIFT)
        settle()
        assert e._focus_key() == "words.%d" % (SINGLES + BUNCH - 1)
        drv.press("a")
        settle(3)
        assert e.s._v["went"] == "p%d" % (SINGLES + BUNCH - 1)
        assert "past the ones it records" not in capsys.readouterr().out
    finally:
        done()


def _underlined(ws, x, y, w, h):
    """Whether a row of box (x, y, w, h) on the glass runs one colour, other
    than the ground above the box, across most of the box: a link's
    underline (words draw no such run)."""
    cv = ws.glass_canvas
    ground = bytes(cv._buf[2 * ((y - 1) * cv.w + x):][:2])
    for r in range(y, y + h):
        row = bytes(cv._buf[2 * (r * cv.w + x):2 * (r * cv.w + x + w)])
        run, last = 0, None
        for i in range(0, len(row), 2):
            px = row[i:i + 2]
            run = run + 1 if px == last else 1
            last = px
            if px != ground and run >= w * 3 // 4:
                return True
    return False


def test_every_link_of_a_long_view_is_tapped_once_the_wheel_brings_it_in(capsys):
    """On the desk, the wheel scrolls the view and a click on each of the
    forty links, once it shows, follows that link -- the seventeenth and
    on drawn as links as the first are."""
    ws, drv, app, settle, done = _many("p4_1024x600_cs2_fs1_windowed")
    try:
        e = app.engine
        cx, cy, _w, _h = ws.wm.windows[app.id].content_rect()
        for i in range(SINGLES + BUNCH):
            key = "words.%d" % i
            for _ in range(60):
                v, b = _view(e), e._ui.box(key)
                if _inside(b, v):
                    break
                drv.hover(cx + v[0] + v[2] // 2, cy + v[1] + v[3] // 2)
                drv.wheel(0, 1)
                settle(12)
            assert _inside(b, v), (key, b, v)
            assert _underlined(ws, cx + b[0], cy + b[1], b[2], b[3]), key
            drv.click(cx + b[0] + b[2] // 2, cy + b[1] + b[3] // 2)
            settle(3)
            assert e.s._v["went"] == "p%d" % i, (key, e.s._v["went"])
        assert "past the ones it records" not in capsys.readouterr().out
    finally:
        done()
