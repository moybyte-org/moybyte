"""The fullscreen OS Multiplayer Lobby (#350, docs/netplay_lobby_2026-12.md):
a `uitree` page that `play_sheet.PlaySheet` hosts full-screen on 320x240
handhelds and across the content area on desks.

Every selectable row is a `ui.link` so keys (up/down, Enter/A, Esc/B) and
touch work identically on every board. Dimmed rows keep focus, show why
under them, and ignore presses (handled by the host).
"""

import uitree as ui
import uitree_app

s = ui.state(
    card=ui.enum("multiplayer", "host", "guest", "end", "players", init="multiplayer"),
    title="",
    sub="",
    note="",
    rows_head="",
    same_tone="dim",
    same_sub="",
    p1_label="",
    p1_val="",
    p2_label="",
    p2_val="",
    p2_icon="wifi",
    rows=ui.model(key="id", id="", label="", value="", sub="", has_sub=False,
                  icon="", tone="", signal=-1),
    sel=ui.row_of("rows"),
)


def put():
    """The lobby state the host holds, as the page shows it."""
    uitree_app.env().put(s)


def _pick(row):
    uitree_app.env().chosen(row.id)


def _same():
    uitree_app.env().chosen("same")


def _away():
    uitree_app.env().cancel()


ui.hook("put", put)
ui.action("same", "Choose", _same)
ui.action("same_dim", "Choose", _same)
ui.action("pick", "Choose", _pick, takes="row")
ui.action("pick_sub", "Choose", _pick, takes="row")
ui.action("away", "Back", _away, keys=("role:back",), hint="Back")


def page():
    with ui.page(""):
        ui.info("{title}", "{sub}", icon="game")
        ui.label("{note}", tone="dim", wrap="word", lines=2, shown="note")
        with ui.group("This console", shown="card=multiplayer"):
            ui.link("same", "", label="2 Players · Same screen",
                    icon="game", tone="{same_tone}", shown="!same_sub")
            ui.link("same_dim", "", label="2 Players · Same screen",
                    sub="{same_sub}", icon="game", tone="{same_tone}",
                    shown="same_sub")
        with ui.group("Players", shown="card=host || card=guest"):
            ui.info("{p1_label}", "{p1_val}", icon="smile")
            ui.info("{p2_label}", "{p2_val}", icon="{p2_icon}")
        with ui.group("{rows_head}", shown="rows"):
            with ui.rows("rows", cur="sel"):
                ui.link("pick", "{.value}", label="{.label}",
                        icon="{.icon}", tone="{.tone}", signal="{.signal}",
                        shown="!.has_sub")
                ui.link("pick_sub", "{.value}", label="{.label}", sub="{.sub}",
                        icon="{.icon}", tone="{.tone}", signal="{.signal}",
                        shown=".has_sub")
