"""A split row of three equal cells with a gap between them, flowing in a
`ui.scroll` and placed as a page's only node: every cell as wide as the
others, the last ending at the split's edge."""
import uitree as ui

s = ui.state(log="", wide=False, strips=ui.model(key="id", id=""))


def press(arg):
    s.log = arg


def opened():
    s.strips = [{"id": "s%d" % k} for k in range(8)]


ui.hook("opened", opened)
ui.action("press", "Press", press, takes="arg")


def flowing():
    with ui.page(""):
        with ui.scroll("sc"):
            ui.button("press", arg="top", label="Top")
            with ui.split("row", sizes="1* 1* 1*", gap=6, pad=6):
                for k in range(3):
                    ui.button("press", arg=str(k), label="Cell %d" % k)


def placed():
    with ui.page(""):
        with ui.split("row", sizes="1* 1* 1*", gap=6, pad=6):
            for k in range(3):
                ui.button("press", arg=str(k), label="Cell %d" % k)


SEEN = []


def _row(cv, x, y, w, h, row):
    SEEN.append((row.id, y, h, cv._clip_y0, cv._clip_y1))


def _bar():
    with ui.split("row", sizes=(1, 1), gap=0, pad=0):
        for k in range(2):
            ui.button("press", arg=str(k), label="Cell %d" % k)


def switched():
    """A split whose first cell is a switch, over a cell of canvases a list lays out."""
    with ui.page("Switched"):
        with ui.split("col", sizes=(40, "1*"), gap=0, pad=0):
            ui.switch("wide", {False: _bar, True: _bar})
            with ui.group("", gap=0):
                with ui.rows("strips"):
                    ui.canvas("strip", _row, h=50, reads=["strips"])
