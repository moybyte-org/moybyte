"""The Players sheet (and in Phase C, Nearby, lobbies and the end card; #350,
docs/netplay_lobby_2026-12.md): a `uitree` page that `play_sheet.PlaySheet`
hosts as a centred card over the dimmed screen.

Every row is a `ui.link` so keys (up/down, Enter/A, Esc/B) and touch work
identically on 320x240 handhelds and touch desks. A grey row keeps its focus
and shows why under it, and takes no press (handled by the host).
"""

import uitree as ui
import uitree_app

s = ui.state(
    card=ui.enum("players", "nearby", "host", "guest", "end", init="players"),
    title="",
    sub="",
    note="",
    rows=ui.model(key="id", id="", label="", value="", sub="", has_sub=False,
                  icon="", tone="", signal=-1),
    sel=ui.row_of("rows"),
    w=228,
)


def put():
    """The sheet the host holds, as the page shows it."""
    uitree_app.env().put(s)


def _pick(row):
    uitree_app.env().chosen(row.id)


def _away():
    uitree_app.env().cancel()


ui.hook("put", put)
ui.action("pick", "Choose", _pick, takes="row")
ui.action("pick_sub", "Choose", _pick, takes="row")
ui.action("away", "Back", _away, hint="Back")


def page():
    with ui.page(""):
        with ui.popover("Players", w="{w}", close="away"):
            ui.info("{title}", "{sub}", icon="moy")
            ui.label("{note}", tone="dim", wrap="word", lines=2, shown="note")
            ui.rule()
            with ui.rows("rows", cur="sel"):
                ui.link("pick", "{.value}", label="{.label}",
                        icon="{.icon}", tone="{.tone}", signal="{.signal}",
                        shown="!.has_sub")
                ui.link("pick_sub", "{.value}", label="{.label}", sub="{.sub}",
                        icon="{.icon}", tone="{.tone}", signal="{.signal}",
                        shown=".has_sub")
