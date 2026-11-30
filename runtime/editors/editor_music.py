"""The handheld Editor's Music tab as a `uitree` page
(docs/media/look_2026-10/EDITOR_LAYOUT.md's `music` pictures): Sound and
Song as tabs, the sound or the song being edited between its chevrons (a
sound by its number and its name, moy-spec's optional `name`), its speed,
whose popover holds a slider, a sound's steps as the note grid
(`note_grid.NoteGrid`'s rows as a table, a canvas drawing each), a song's slots as a table whose
canvas draws each row (its number and its slot's sound), the edit pad, and
the foot's Hear (Pause while it sounds), Loop and the count (the step's
note and the steps, on a sound past the grid's page a stepper of its
pages).

`MusicEditorUI` (music_editor_ui.py) is the host, which the handlers and
the rows' draw reach through `uitree_app.env()`: it writes the core's
state into the page's (`sync`), draws the table's rows (`draw_row`) and
does what the handlers ask over the core (`MusicEditor`), every edit its
undo step. The keys are the host's but while the popover is open: on the
grid the arrows move its cursor and A puts the note there or takes it off,
on the slots up and down the cursor, left and right its sound and A hears
it; X hears or pauses."""
import uitree as ui
import uitree_app

s = ui.state(
    none=False, song=False, view=ui.enum("sound", "song", init="sound"),
    name="", speed=1, pad_w=126, pop=False, playing=False, looping=False, count="",
    vol_word="", lower_ok=True, higher_ok=True, paged=False, grid_rh=12,
    grid=ui.model(key="k", k="", sig=""), grid_at=ui.row_of("grid"),
    steps=ui.model(key="k", k="", a="", b="", c="", lit=0),
    at=ui.row_of("steps"),
)

ui.labels("VIEWS", {"sound": "Sound", "song": "Song"})

# The pad, two to a row: (action, its word, icon, the view it shows in, its kind).
PAD = (
    ("lower", "{song?Sfx:Note}", "{song?back:arrow_down}", "", "normal"),
    ("higher", "{song?Sfx:Note}", "{song?forward:arrow_up}", "", "normal"),
    ("wave", "Wave", "rotate", "!song", "normal"),
    ("vol", "Vol {vol_word}", "volume", "!song", "normal"),
    ("rest", "Rest", "mute", "!song", "normal"),
    ("add", "Add", "new", "", "normal"),
    ("dup", "Dup", "dup", "", "normal"),
    ("del", "Del", "del", "", "danger"),
    ("copy", "Copy", "copy", "", "normal"),
    ("paste", "Paste", "paste", "", "normal"),
    ("up", "Up", "to_front", "", "normal"),
    ("down", "Down", "to_back", "", "normal"),
)


def sync(vals):
    """The host's values: (no bank, the song view, the name, the speed,
    the preview playing, the loop, the count, the rows, the cursor's row,
    the pad's width in pixels, the step's volume, whether the pad's lower
    and higher can, whether the sound runs past the grid's page, the
    grid's rows, the cursor's note's row and the rows' height)."""
    (s.none, s.song, s.name, s.speed, s.playing, s.looping, s.count, rows, at, s.pad_w,
     s.vol_word, s.lower_ok, s.higher_ok, s.paged, grid, grid_at, s.grid_rh) = vals
    if s.grid != grid:
        s.grid = grid
    if s.grid_at != grid_at:
        s.grid_at = grid_at
    v = "song" if s.song else "sound"
    if s.view != v:
        s.view = v
    if s.steps != rows:
        s.steps = rows
    if s.at != at:
        s.at = at


def closed():
    """The popover let go (B, a tap outside it)."""
    s.pop = False


def _do(verb):
    uitree_app.env().act(verb)


def view():
    uitree_app.env().set_view(s.view == "song")


def picked(row):
    uitree_app.env().pick(row.k)


def set_speed():
    uitree_app.env().set_speed(s.speed)


def grid_press(ev):
    uitree_app.env().grid_pointer(ev.kind, int(ev.row.k), ev.x, ev.y)


def speed():
    s.pop = not s.pop
    if s.pop:
        ui.focus("speed_value")


ui.hook("sync", sync, takes="arg")
ui.hook("view_moved", view)
ui.hook("picked", picked, takes="row")
ui.hook("set_speed", set_speed)
ui.hook("grid_press", grid_press, takes="pointer")
ui.action("pop_close", "Close", closed)
ui.action("speed_open", "Speed", speed)
ui.action("prev", "Previous", lambda: _do("prev"))
ui.action("next", "Next", lambda: _do("next"))
ui.action("hear", "{playing?Pause:Hear}", lambda: _do("hear"))
ui.action("loop", "Loop", lambda: _do("loop"))
ui.action("page_prev", "Earlier steps", lambda: _do("page-"))
ui.action("page_next", "Later steps", lambda: _do("page+"))
_WHEN = {"lower": "lower_ok", "higher": "higher_ok"}
for _a, _w, _i, _sh, _k in PAD:
    ui.action(_a, _a[:1].upper() + _a[1:], (lambda v: lambda: _do(v))(_a), when=_WHEN.get(_a),
              off="grey" if _a in _WHEN else None)


def _draw_row(cv, x, y, w, h, row):
    uitree_app.env().draw_row(cv, int(row.k), x, y, w, h)


def _draw_grid_row(cv, x, y, w, h, row):
    uitree_app.env().draw_grid_row(cv, int(row.k), x, y, w, h)


def music_page():
    with ui.page(""):
        ui.empty("No sounds", icon="music", lines=["This cart has no sound bank"], shown="none")
        with ui.row("head", pad=4, gap=6, shown="!none"):
            ui.tabs("view", "VIEWS", on="view_moved")
            ui.stepper("{name}", "prev", "next")
            ui.button("speed_open", label="Speed {speed}", kind="bar", marked="pop")
        with ui.row("body", grow=True, shown="!none"):
            with ui.table("grid", cur="grid_at", row="{grid_rh}", shown="!song"):
                ui.canvas("note_row", _draw_grid_row, pointer="grid_press", mark=False)
            with ui.table("steps", cur="at", row=17, changed="picked", shown="song"):
                ui.canvas("step", _draw_row)
            with ui.grid(2, 6, w="{pad_w}", h=152, gap=6):
                for a, word, icon, shown, kind in PAD:
                    if shown:
                        ui.button(a, label=word, icon=icon, kind=kind, shown=shown)
                    else:
                        ui.button(a, label=word, icon=icon, kind=kind)
        ui.rule(shown="!none")
        with ui.row("foot", pad=4, shown="!none"):
            ui.button("hear", label="{playing?Pause:Hear}", icon="{playing?pause:music}", marked="playing")
            ui.button("loop", label="Loop", icon="loop", marked="looping")
            ui.label("{count}", tone="dim", align="end", shown="!paged")
            ui.row("foot_gap", grow=True, shown="paged")
            ui.stepper("{count}", "page_prev", "page_next", tone="dim", shown="paged")
        with ui.popover("speed_pop", anchor="speed_open", w=180, close="pop_close", shown="pop"):
            ui.slider("Speed", "speed", 1, 30, on="set_speed", focus="pop")
