"""Scroll offset read/jump (`scroll_y`, `scroll_to`) and inline prose/code/canvas
stacking inside `ui.scroll`."""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "uitree_fixtures")]

DT = 1 / 30

PY = '''
import uitree as ui

s = ui.state(
    p0="Step one has a \\x01first link\\x02 and enough words to wrap across more than one line on a small screen.",
    p1="Step two has a \\x01second link\\x02 and more words that follow after the code block.",
    l0=ui.model(key="k", k="", to=""),
    l1=ui.model(key="k", k="", to=""),
    c0=ui.doc("x = 1\\ny = 2\\nspr(1, x, y)", "python"),
    went="",
    draws=0,
)


def opened():
    s.l0 = [dict(k="0", to="first")]
    s.l1 = [dict(k="0", to="second")]


ui.hook("opened", opened)


def go(row):
    s.went = row.to


ui.action("go", "Open", go, takes="row")


def draw_box(cv, x, y, w, h):
    cv.rect(x, y, w, h, 1)


def build():
    with ui.page("Scroll"):
        with ui.scroll("body"):
            with ui.group("", look="card"):
                ui.label("Step 1", face="title")
                ui.text_view("p0", face="ui", wrap="word", links="l0", on="go")
                ui.text_editor("c0", look="ring")
                ui.canvas("pic0", draw_box, h=60, mark=False)
            with ui.group("", look="card"):
                ui.label("Step 2", face="title")
                ui.text_view("p1", face="ui", wrap="word", links="l1", on="go")
                ui.canvas("pic1", draw_box, h=60, mark=False)
'''


def test_scroll_y_and_scroll_to_read_and_jump_and_inline_cards_stack():
    import uitree_app
    import uitree_conf as C
    import uitree_editor
    import uitree_parity as P
    from runtime.host_api import ConsoleDriver
    g = P._goldens()
    root = tempfile.mkdtemp(prefix="scroll_jump_")
    app_py = os.path.join(root, "scroll", "app.py")
    os.makedirs(os.path.dirname(app_py))
    with open(app_py, "w") as fh:
        fh.write(PY)
    mod = C._module(app_py)
    cls = uitree_app.app_layer("scroll_c", "Scroll", mod.build, engine=uitree_editor.Engine)
    ws = g._build(g.CONFIGS["tdeck_320x240_fs1_dark"], os.path.join(root, "carts"))
    try:
        app = P.host(ws, cls)
        drv = ConsoleDriver(ws)
        e = app.engine
        for _ in range(3):
            ws.mark_dirty()
            drv.frame(DT)
        assert e.scroll_y("body") == 0
        # Step 1's link is in view and Step 2 sits below Step 1.
        b0 = e._ui.box("p0.0")
        assert b0 is not None
        r0 = e._x.rect("pic0")
        r1 = e._x.rect("pic1")
        assert r0 is not None and r1 is not None and r1[1] > r0[1] + r0[3]
        # Jump down by 120 px and verify scroll_y reflects the jump and cards shifted up.
        e.scroll_to("body", 120)
        ws.mark_dirty()
        drv.frame(DT)
        sy = e.scroll_y("body")
        assert sy > 0, sy
        r0_after = e._x.rect("pic0")
        assert r0_after[1] == r0[1] - sy
        # Jump back to negative clamps to 0.
        e.scroll_to("body", -50)
        for _ in range(2):
            ws.mark_dirty()
            drv.frame(DT)
        assert e.scroll_y("body") == 0
        # Activate the first inline link via click (box is in canvas coordinates on fullscreen).
        b0 = e._ui.box("p0.0")
        drv.click(b0[0] + b0[2] // 2, b0[1] + b0[3] // 2)
        for _ in range(3):
            drv.frame(DT)
        assert mod.s.went == "first"
        # Jump to Step 2 and activate its inline link via keys.
        e.scroll_to("body", 140)
        for _ in range(3):
            ws.mark_dirty()
            drv.frame(DT)
        b1 = e._ui.box("p1.0")
        assert b1 is not None
        drv.click(b1[0] + b1[2] // 2, b1[1] + b1[3] // 2)
        for _ in range(3):
            drv.frame(DT)
        assert mod.s.went == "second"
    finally:
        import shutil
        shutil.rmtree(root, ignore_errors=True)
