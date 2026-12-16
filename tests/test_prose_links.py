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
