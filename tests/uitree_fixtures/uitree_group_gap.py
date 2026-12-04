"""Two buttons in a group with gap=, one page for each kind of group: an
uncaptioned one, a captioned one, one on a card, and one in a split's cell;
and a card under a row, under another card, and two free rows."""
import uitree as ui

s = ui.state(gap=0)
GAP = [0]               # the gap the next page opens with


def opened():
    s.gap = GAP[0]


def a():
    pass


def b():
    pass


ui.action("a", "First", a)
ui.action("b", "Second", b)
ui.hook("opened", opened)


def _two():
    ui.button("a")
    ui.button("b")


def plain():
    with ui.page(""):
        with ui.group("", gap="{gap}"):
            _two()


def captioned():
    with ui.page(""):
        with ui.group("Two", gap="{gap}"):
            _two()


def card():
    with ui.page(""):
        with ui.group("", look="card", gap="{gap}"):
            _two()


def cell():
    with ui.page(""):
        with ui.split("row", sizes=("1*",)):
            with ui.group("", gap="{gap}"):
                _two()


def under_rows():
    with ui.page(""):
        ui.button("b")
        with ui.group("", look="card"):
            ui.button("a")


def under_group():
    with ui.page(""):
        with ui.group("", look="card"):
            ui.button("b")
        with ui.group("", look="card"):
            ui.button("a")


def free():
    with ui.page(""):
        ui.button("b")
        ui.button("a")
