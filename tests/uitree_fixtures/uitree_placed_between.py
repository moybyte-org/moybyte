"""A placed page's value between two chevrons, as the Editor's Sound pane
header and its sprite's before and after draw one: a bar button each side
of a size="text" label (row "a"), a dim label (row "b"), a centred one
(row "c") and a plain one (row "d"); the focus on a button at the end of
the row above them, its ring clear of the values."""
import uitree as ui

s = ui.state(n="16")

ui.action("first", "First", lambda: None)
for _k in "abcd":
    ui.action("prev_" + _k, "Previous", lambda: None)
    ui.action("next_" + _k, "Next", lambda: None)


def _between(k, **p):
    ui.button("prev_" + k, icon="back", kind="bar", alone=True)
    ui.label("{n}", **p)
    ui.button("next_" + k, icon="forward", kind="bar", alone=True)


def build():
    with ui.page("Between"):
        with ui.row("top"):
            ui.label("")
            ui.button("first", focus=True)
        with ui.row("a", gap=6):
            _between("a", size="text")
        with ui.row("b", gap=6):
            _between("b", tone="dim")
        with ui.row("c", gap=6):
            _between("c", size="text", align="center")
        with ui.row("d", gap=6):
            _between("d")


def layer(engine):
    import uitree_app
    return uitree_app.app_layer("placed_between", "Placed between fixture", build, engine=engine)
