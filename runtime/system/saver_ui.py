"""Settings' Screensaver page: the games' covers and each wallpaper with a
saver for this glass, and when it comes; choosing one sets it, and a time
where there was none (runtime/shell/idle_ladder.py). `settings_ui.SettingsPages`
hosts it; its state is its own, so no other page keeps it."""

import uitree as ui
import uitree_app
import idle_ladder as _il

OFF = "Screensaver after is off: choose one and it comes."
LATE = "Make Screensaver after shorter than Screen off after."

s = ui.state(rows=ui.model(key="id", id="", title=""), now="", sel=ui.row_of("rows"), when="")


def saver_opened():
    """The games' covers and the wallpapers with a saver for this glass (idle_ladder.savers)."""
    ws = uitree_app.env()
    now = _il.saver_now(ws)
    s.rows = [{"id": _il.COVERS, "title": "Game covers"}] + [
        {"id": str(c.get("id")), "title": str(c.get("title") or "?")} for c, _name in _il.savers(ws)]
    s.now = s.sel = _il.COVERS if now is None else str(now[0].get("id"))
    _say_when(ws.idle_ladder)


def _say_when(ladder):
    after, dark = ladder.value("idle_saver"), ladder.value("idle_blank")
    if not after:
        s.when = OFF
    elif 0 < dark <= after:
        s.when = LATE
    elif after < 60:
        s.when = "Comes after %d seconds" % after
    else:
        s.when = "Comes after %d minute%s" % (after // 60, "" if after < 120 else "s")


def show_saver(row):
    ws = uitree_app.env()
    _il.choose_saver(ws, row.id)
    s.now = row.id
    _say_when(ws.idle_ladder)


ui.hook("saver_opened", saver_opened)
ui.action("show_saver", "Choose", show_saver, takes="row")


def saver_page():
    with ui.page(""):
        with ui.group("Screensaver"):
            with ui.rows("rows", cur="sel", current="now", check=True):
                ui.link("show_saver", label="{.title}")
            ui.label("{when}", wrap="word", tone="dim")
