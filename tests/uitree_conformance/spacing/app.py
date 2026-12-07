"""Conformance fixture `spacing` (level 2), the Python half: a group's gap=,
literal on an uncaptioned group and bound to a state on a captioned one, and
a card under the page's rows. Its Lua half is spacing.moy/main.lua."""
import uitree as ui

s = ui.state(gap=2)


def wider():
    s.gap += 6


ui.action("wider", "Wider", wider)


def build():
    with ui.page("Spacing"):
        with ui.group("", gap=8):
            ui.label("Heading", face="title")
            ui.label("The words under it.", tone="dim")
        with ui.group("Bound", gap="{gap}"):
            ui.link("wider")
            ui.info("Gap", "{gap}")
        ui.label("A card under a row:")
        with ui.group("", look="card"):
            ui.info("Card", "on it")
