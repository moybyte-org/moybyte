"""A question over a foot of two buttons, its words plain or large."""

import uitree as ui

s = ui.state(said="")


def no():
    s.said = "no"


def yes():
    s.said = "yes"


ui.app("Ask", icon="check", min=(160, 120))
ui.action("no", "No", no)
ui.action("yes", "Yes", yes)


def ask():
    with ui.page(""):
        with ui.group(""):
            ui.label("Open the door?")
        with ui.foot():
            ui.button("no")
            ui.button("yes", "primary")


def ask_large():
    with ui.page(""):
        with ui.group("", size="large"):
            ui.label("Open the door?")
        with ui.foot():
            ui.button("no")
            ui.button("yes", "primary")
