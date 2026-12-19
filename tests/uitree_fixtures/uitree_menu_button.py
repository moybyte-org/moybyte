"""A menu button (look="menu") beside a plain one with the same label and
the same icon before it."""
import uitree as ui

s = ui.state(n=0)


def go():
    pass


ui.action("menu", "Inside if", go)
ui.action("plain", "Inside if", go)


def page():
    with ui.page(""):
        ui.button("menu", look="menu")
        ui.button("plain", icon="down")
