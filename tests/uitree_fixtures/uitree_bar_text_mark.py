"""A row lent to the shell's bar whose button is marked by a TEXT state
compared to a literal (`marked="mode=play"`), as the bar's own items are
by `opened`: the C walk compares the text."""
import uitree as ui

s = ui.state(mode="idle", went=0)


def go():
    s.went += 1


ui.action("go", "Go", go)


def page():
    with ui.page("Text mark"):
        with ui.tools("head", lend="bar"):
            ui.button("go", icon="run", alone=True, marked="mode=play")
