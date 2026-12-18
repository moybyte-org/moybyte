"""A frame the engine plans as a rows frame (no input: the page's largest
view is R, everything round it held) can find the layout moved under the
plan: an action set a split's sizes and showed a canvas row where the view
was. The canvas draws before R opens, inside the old R, and R's opening
would ground it (`mua_plan_moved`): the frame draws whole from there, so a
canvas row shown for the first time keeps its drawing on the frame it
first draws in."""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "uitree_fixtures")]

DT = 1 / 30

PY = '''
import uitree as ui

WORDS = " ".join(["Words that fill the view, line after line."] * 40)
s = ui.state(on=False, sizes="24 1* 30", words=WORDS, code=ui.doc("x = 1", "python"))

DREW = []


def show():
    s.on = True
    s.sizes = "24 120 1* 30"


ui.action("show", "Show", show)


def draw(cv, x, y, w, h):
    cv.rect(x + 8, y + 8, 64, 64, 8)
    DREW.append((x - cv._cam_x + 8, y - cv._cam_y + 8))


def build():
    with ui.page("Grow"):
        with ui.split("row", sizes=(80, "1*"), gap=6):
            ui.text_editor("code")
            with ui.split("col", sizes="{sizes}", gap=6):
                ui.label("Head")
                ui.canvas("pic", draw, reads=["on"], mark=False, shown="on")
                ui.text_view("words", face="ui", wrap="word")
                ui.button("show")
'''


def test_a_canvas_row_shown_with_no_input_keeps_its_drawing_on_its_first_frame():
    import uitree_app
    import uitree_editor
    import uitree_conf as C
    import uitree_parity as P
    from device_canvas import PAL565
    from runtime.host_api import ConsoleDriver
    g = P._goldens()
    root = tempfile.mkdtemp(prefix="shift_layout_")
    app_py = os.path.join(root, "grow", "app.py")
    os.makedirs(os.path.dirname(app_py))
    with open(app_py, "w") as fh:
        fh.write(PY)
    mod = C._module(app_py)
    cls = uitree_app.app_layer("grow_c", "Grow", mod.build, engine=uitree_editor.Engine)
    ws = g._build(g.CONFIGS["p4_1024x600_cs2_fs1_windowed"], os.path.join(root, "carts"))
    try:
        app = P.host(ws, cls)
        drv = ConsoleDriver(ws)
        for _ in range(8):
            g._quiesce(ws)
            ws.mark_dirty()
            drv.frame(DT)
        e = app.engine
        e.run_action(e.actions["show"], (), "host")
        ws.mark_dirty()
        drew = len(mod.DREW)
        drv.frame(DT)                       # the frame the row first draws in, and draws once
        assert len(mod.DREW) == drew + 1, mod.DREW
        x, y = mod.DREW[-1]
        cv = ws.glass_canvas
        at = 2 * ((y + 20) * cv.w + x + 20)
        got = cv._buf[at] | cv._buf[at + 1] << 8
        assert PAL565[8] in (got, (got >> 8) | (got & 255) << 8), hex(got)
    finally:
        ws.home.go_home()
        from runtime import scheduler
        scheduler.SCHED.reset()
        g._ui().theme_uninstall()
