"""A split row of three equal cells with a gap between them, flowing in a
`ui.scroll` and placed as a page's only node: every cell as wide as the
others, the last ending at the split's edge."""
import uitree as ui

s = ui.state(log="", wide=False, bar=True, strips=ui.model(key="id", id=""))


def press(arg):
    s.log = arg


def opened():
    s.strips = [{"id": "s%d" % k} for k in range(8)]


def strip_press(ev):
    s.log = "%s %s %d" % (ev.kind, ev.row.id, ev.y)


ui.hook("opened", opened)
ui.hook("strip_press", strip_press, takes="pointer")
ui.action("press", "Press", press, takes="arg")
ui.action("open", "Open", opened)
ui.action("beside", "Open", opened)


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
                    ui.canvas("strip", _row, h=50, reads=["strips"], pointer="strip_press")


def _tall(n):
    def body():
        with ui.group("", gap=0):
            for k in range(12):
                ui.button("press", arg="%s%d" % (n, k), label="%s %d" % (n, k))
    return body


def turn(arg):
    s.wide = arg == "b"
    if arg == "foot":
        ui.focus("press/a11")


ui.action("turn", "Turn", turn, takes="arg")


def cases():
    """Two switches as a split's cells: one whose shown case's one node is
    hidden till `wide`, one of a column taller than the cell in each case."""
    with ui.page("Cases"):
        with ui.split("col", sizes=(40, "1*"), gap=0, pad=0):
            ui.switch("bar", {False: _bar, True: lambda: ui.button("press", arg="hid", label="Hidden", shown="wide")})
            ui.switch("wide", {False: _tall("a"), True: _tall("b")})


def two_lines():
    """A list of a link of two lines and the same one in a row beside a shorter column."""
    with ui.page(""):
        with ui.scroll("sc"):
            ui.link("open", label="Kitchen", sub="All 3 on")
            with ui.split("row", sizes="1* 1* 1*", gap=0, pad=0, align="center"):
                with ui.group(""):
                    ui.link("beside", label="Kitchen", sub="All 3 on")
                with ui.group(""):
                    ui.button("press", arg="short", label="Off")
                with ui.group("", align="end"):
                    ui.button("press", arg="low", label="Off")
