"""A split's cells are as wide as their widest rows need, and a list's every row is measured for it,
drawn or not. A scroll of a page that shows what it did takes the widths the frame before measured
(`wide_w`, native/moy_uitree/moy_uitree_walk.c); a row changed or added under the finger is measured."""
import os
import sys
import time

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__))]

from test_app_page_rest import _is_whole, _open  # noqa: E402

PY = '''s = ui.state(side=ui.model(key="i", i="", n=0), rows=ui.model(key="i", i="", n=0))
ui.app("Keys", icon="calc")


def go(row):
    pass


def named(a, more=0):
    s.side = [dict(i=a if k == 3 else "P%d" % k, n=k) for k in range(6 + more)]


def opened():
    named("P3")
    s.rows = [dict(i="Row %d" % k, n=k * 7) for k in range(ROWS)]


ui.action("go", "Go", go, takes="row")
ui.action("side_go", "Go", go, takes="row")
ui.hook("opened", opened)


def build():
    with ui.page("Keys"):
        with ui.split("row", sizes=(60, "1*")):
            with ui.group(""):
                with ui.rows("side"):
                    ui.link("side_go", label="{.i}", value="{.n}")
            with ui.group(""):
                with ui.scroll("list"):
                    with ui.rows("rows"):
                        ui.link("go", label="{.i}", value="{.n}")
'''


def _app(tmp_path, rows):
    opened = _open(tmp_path, "python", True, text=PY.replace("ROWS", str(rows)))
    ws, drv = next(opened)
    x, y, w, h = ws.wm.windows["desktop"].content_rect()
    return opened, ws, drv, (x + w * 3 // 4, y + h * 3 // 4)


def test_a_row_changed_or_added_while_the_list_scrolls_is_measured(tmp_path):
    opened, ws, drv, at = _app(tmp_path, 80)
    named, moved = ws.run.player.ns["named"], 0
    for k in range(30):
        drv.touch(*at) if not k else drv.touch_drag(at[0], at[1] - 8 * k)
        if k == 8:
            named("A place with a long name")       # wider
        elif k == 15:
            named("P3")                             # and narrow again
        elif k == 22:
            named("A place with a long name", 40)   # rows added, the widest among them
        drv.frame(1 / 30)
        moved += ws.run.player.face.change[8] and ws.run.player.face.change[3] > 0
        if k % 7 == 5 or k in (8, 9, 15, 16, 22, 23):
            _is_whole(ws, drv)
    assert moved > 10
    for _ in opened:
        pass


def test_a_scroll_does_not_measure_the_rows_again(tmp_path):
    """In a list of 3000 rows, all of them measured by a whole frame, a scroll's costs a part of it."""
    opened, ws, drv, at = _app(tmp_path, 3000)
    face, whole, scroll = ws.run.player.face, [], []
    for k in range(24):
        drv.touch(*at) if not k else drv.touch_drag(at[0], at[1] - 8 * k)
        t = time.process_time()
        drv.frame(1 / 30)
        if k > 4:
            scroll.append(time.process_time() - t)
            face.owe()
            ws.mark_dirty()
            face.holds = lambda cv: False
            t = time.process_time()
            drv.frame(0)
            whole.append(time.process_time() - t)
            del face.holds
            drv.frame(0)
    assert min(scroll) * 2 < min(whole), (min(scroll), min(whole))
    for _ in opened:
        pass
