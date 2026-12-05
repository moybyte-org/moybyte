"""A placed page's wrap= row (`ui.row(wrap=True)` in a stack): six icon
buttons over a status line, a canvas filling what they leave."""
import uitree as ui

s = ui.state(said="")
VERBS = ("undo", "redo", "copy", "cut", "paste", "run")


def _say(arg):
    s.said = arg


ui.action("say", "Say", _say, takes="arg")


def _draw(cv, x, y, w, h):
    pass


def build():
    with ui.page("Wrap"):
        ui.canvas("body", _draw, grow=True)
        with ui.row("tools", wrap=True):
            for v in VERBS:
                ui.button("say", arg=v, icon=v, alone=True)
        with ui.row("foot"):
            ui.status("{said}")
