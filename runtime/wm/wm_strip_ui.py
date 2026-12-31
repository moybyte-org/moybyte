"""A window's title strip as a placed page: the back chevron while its app
has a page open, the window's icon and title (one bar item that takes what
the buttons leave, its title cut with "…"; with no title, the icon alone at
the strip's start, the room after it empty), then minimise, maximise and
close, every one a bar item (`button kind="bar"`) in the strip's ink
(`tone`); on a full-screen window's row maximise shows restore
(`max_icon`), and before its buttons the screens' indicator, an icon a
screen, the one that shows marked (`scr`: runtime/shell/screens.py). Over an
app on lent glass (`_Win.bare`) the page is the way back alone (`way`): a
button, and the app's title after it on a row of its own. The
window manager places it on the strip of the frame it drew
(`ui_draw.frame`: the strip's ground, nothing on it), reads the buttons' rects back for its tap
resolution, and runs a tapped button's action (`wm_strip.fire`); the
strip's drag and the frame's resize stay the window manager's own held
press."""

import uitree as ui

# The strip's look, in units: its least pad (`wm_strip` writes `pad` in
# pixels, at least the columns a depth's rounded corners take) and the gap
# between its items, which keeps a button's share of the fat-finger hit
# (`WindowChrome._strip_button_hit`) at least 32 pixels on a desk.
PAD = 8
GAP = 10
WAY_W = 48          # the way back's button on a row of its own

s = ui.state(title="", icon="app", tone="", back_on=False, pad=PAD, max_icon="maximize",
             titled=True, way=False, screens_on=False, scr=ui.model(key="k", k="", icon="", on=False))

TAP = [None]        # the window manager's run of a strip button: f(name)
SCREEN = [None]     # the screens' show of screen k (`Screens.go`): f(k)


def _tap(name):
    if TAP[0] is not None:
        TAP[0](name)


def _back():
    _tap("back")


def _min():
    _tap("min")


def _max():
    _tap("max")


def _close():
    _tap("close")


def _screen(row):
    if SCREEN[0] is not None:
        SCREEN[0](int(row.k))


def _head():
    """The title is the strip's drag handle, which the window manager holds."""


ui.action("back", "Back", _back, hint="Back")
ui.action("leave", "Back", _back, icon="back", hint="Back")
ui.action("head", "Window", _head)
ui.action("min", "Minimise", _min, hint="Minimise")
ui.action("max", "Maximise", _max, hint="Maximise")
ui.action("close", "Close", _close, hint="Close")
ui.action("screen", "Screen", _screen, takes="row")


def _titled():
    with ui.row("titled", grow=True):
        ui.button("head", label="{title}", icon="{icon}", kind="bar", tone="{tone}", grow=True)


def _bare():
    with ui.row("bare", grow=True):
        ui.button("head", icon="{icon}", alone=True, kind="bar", tone="{tone}")
        ui.row("room")


def strip():
    with ui.page(""):
        with ui.split("row", sizes=(WAY_W, "1*"), gap=GAP, pad=4, shown="way && titled"):
            ui.button("leave", alone=True)
            ui.label("{title}", face="title")
        with ui.split("row", sizes=("1*",), gap=0, pad=0, shown="way && !titled"):
            ui.button("leave", alone=True)
        with ui.row("strip", pad="{pad}", gap=GAP, grow=True, shown="!way"):
            ui.button("back", icon="back", alone=True, kind="bar", tone="{tone}", shown="back_on")
            ui.switch("titled", {True: _titled, False: _bare})
            with ui.row("screens", gap=GAP, shown="screens_on"):
                with ui.rows("scr", dir="row"):
                    ui.button("screen", icon="{.icon}", alone=True, kind="bar", tone="{tone}",
                              marked=".on")
            ui.button("min", icon="minimize", alone=True, kind="bar", tone="{tone}")
            ui.button("max", icon="{max_icon}", alone=True, kind="bar", tone="{tone}")
            ui.button("close", icon="close", alone=True, kind="bar", tone="{tone}")
