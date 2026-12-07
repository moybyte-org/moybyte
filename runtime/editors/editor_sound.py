"""The desk Editor's Music pane as a `uitree` page: the full Music editor's
notes under the Song pane's lanes (docs/media/editor_2026-12/README.md,
`music_desk-*`). Its head (whose slot it is and how many slots share its
sound, Make a copy, the whole sound's wave, Hear; a sound alone its name,
where the song leaves it no channel, Into a slot, its wave, its Rate,
Hear), the step's row (the slot's sound and its count, the wave brush, the
volume, the effect, the chord), the strip
over the grid (each row's span named; a looping sound's loop bar and its
handle, "then again"), one note grid across the rows the lanes mark, and
the Vol and FX lanes under it. Under touch the grid zooms to the slot's
row and the lanes under it go: a step's volume and effect are set from its
row. An empty slot says how to give it a sound.

A clip (SPEC.md 8.4) has no steps: its waveform takes the grid's room and
its tools a row under it (Hear, Record again where there is a microphone,
Rename, Loop). The popovers are the handheld page's (`editor_music.py`):
the once-only ask, the Tempo's stepper, the Rate's slider, the name, a
chord's voices, the recorder and Delete sound's ask, hung at `pop_at`; the slot menu, the step menu and its effects,
chords and waves are the shell's (`music_editor_ui._Music.open_menu`).

`SoundPane` (music_editor_ui.py) is the host, which the handlers and the
canvases' draws reach through `uitree_app.env()`: it writes the core's
state into the page's (`sync`), draws each part (`music_view.MusicView`)
and does every verb over the `MusicEditor` core, each its own undo step.
The pane's keys are the desk's (`SoundPane.keys`)."""
import uitree as ui
import uitree_app
from audio import SFX_NAME_MAX
import clip_record

s = ui.state(
    none=False, empty=False, clip=False, mic=False, playing=False, looping=False, clip_len="",
    head="", step="", spans="", under="",
    grid=ui.model(key="k", k="", sig=""), grid_at=ui.row_of("grid"), grid_rh=8,
    names="", names_w=0,
    touch=False,
    stops=False,
    asking=ui.enum("none", "ask", "value", "tempo", "name", "rec", "chord", "del", init="none"),
    pop_at="",                  # where a value's, the name's, a chord's or the recorder's popover hangs: "X Y 0 0"
    c_lo=0, c_hi=0,
    ask_title="", all_word="",
    del_title="", del_line="",
    v_word="", v_val=1,
    t_word="", t_slow=False, t_fast=False,
    f_name="", rec_said="",
    **clip_record.FIELDS
)


def sync(vals):
    """The host's values: (no bank, the slot silent, a clip, a microphone,
    the preview playing, the clip loops, the clip's length, the head's,
    the step's, the strip's rows, the grid's rows, the cursor's note's row,
    the rows' height, the lanes under's row, touch, the names' column's sig
    and width)."""
    (s.none, s.empty, s.clip, s.mic, s.playing, s.looping, s.clip_len, head, step, spans, grid,
     grid_at, s.grid_rh, under, s.touch, names, s.names_w) = vals
    s.names = names
    s.head, s.step, s.spans, s.under = head, step, spans, under
    if s.grid != grid:
        s.grid = grid
    if s.grid_at != grid_at:
        s.grid_at = grid_at


def ask_open(arg):
    """The once-only ask: (its title, the All button's word)."""
    s.ask_title, s.all_word = arg
    s.asking = "ask"
    ui.focus("ask_all")


def value_open(arg):
    """The Rate's slider, 1 to 30: (its word, its value, where it hangs)."""
    s.v_word, s.v_val, s.pop_at = arg
    s.asking = "value"
    ui.focus("v_val")


def tempo_open(arg):
    """The song's Tempo between its slower and faster: (its word, whether
    each goes, where it hangs). Opening it writes nothing."""
    tempo_sync(arg[:3])
    s.pop_at = arg[3]
    s.asking = "tempo"
    ui.focus("faster")


def tempo_sync(arg):
    """The Tempo's word and whether slower and faster go, after a step."""
    s.t_word, s.t_slow, s.t_fast = arg


def del_open(arg):
    """Delete sound's ask, where a song plays the sound: (its title, the
    places it plays, where it hangs)."""
    s.del_title, s.del_line, s.pop_at = arg
    s.asking = "del"
    ui.focus("del_no")


def deleted():
    s.asking = "none"
    uitree_app.env().delete_sound(True)


def rename_open(arg):
    """The name's field: (the name, where it hangs)."""
    s.f_name, s.pop_at = arg
    s.asking = "name"
    ui.focus("f_name")


def rec_open(at):
    """The recorder, hung at `at`."""
    s.pop_at = at
    s.asking = "rec"


def chord_open(arg):
    """A chord's two voices' sliders, 0 to 15 semitones over the step's
    note: (the lower, the upper, where it hangs)."""
    s.c_lo, s.c_hi, s.pop_at = arg
    s.asking = "chord"
    ui.focus("c_lo")


def chorded():
    uitree_app.env().set_chord(s.c_lo, s.c_hi)


def rec_sync(vals):
    """The recorder's values (RecordHost.rec_vals) and what it says."""
    (s.rec_on, s.rec_have, s.rec_at, s.rec_hearing), s.rec_said = vals


def close():
    if s.asking == "rec":
        uitree_app.env().rec_close()
    if s.asking == "ask":
        uitree_app.env().asked(None)
    s.asking = "none"


def named():
    uitree_app.env().set_name(s.f_name)
    s.asking = "none"


def valued():
    uitree_app.env().set_value(s.v_val)


def answered(every):
    s.asking = "none"
    uitree_app.env().asked(every)


def _do(verb):
    uitree_app.env().act(verb)


def _press(part):
    return lambda ev: uitree_app.env().press_part(part, ev.kind, ev.x, ev.y)


def grid_press(ev):
    uitree_app.env().grid_pointer(ev.kind, int(ev.row.k), ev.x, ev.y)


ui.hook("sync", sync, takes="arg")
ui.hook("ask_open", ask_open, takes="arg")
ui.hook("value_open", value_open, takes="arg")
ui.hook("tempo_open", tempo_open, takes="arg")
ui.hook("tempo_sync", tempo_sync, takes="arg")
ui.hook("del_open", del_open, takes="arg")
ui.hook("rename_open", rename_open, takes="arg")
ui.hook("rec_open", rec_open, takes="arg")
ui.hook("chord_open", chord_open, takes="arg")
ui.hook("chorded", chorded)
ui.hook("rec_sync", rec_sync, takes="arg")
for _part in ("head", "step", "spans", "under"):
    ui.hook(_part + "_press", _press(_part), takes="pointer")
ui.hook("grid_press", grid_press, takes="pointer")
ui.hook("valued", valued)
for _a in clip_record.ACTIONS:
    ui.action(*_a)
ui.action("close", "Close", close)
ui.action("slower", "Slower", lambda: uitree_app.env().nudge_tempo(-1), when="t_slow", off="grey")
ui.action("faster", "Faster", lambda: uitree_app.env().nudge_tempo(1), when="t_fast", off="grey")
ui.action("named", "Name", named)
ui.action("ask_all", "{all_word}", lambda: answered(True))
ui.action("ask_one", "Just this one", lambda: answered(False))
ui.action("del_no", "Cancel", close)
ui.action("del_yes", "Delete", deleted)
ui.action("again", "Record again", lambda: _do("again"))
ui.action("rename", "Rename", lambda: _do("rename"))
ui.action("hear", "{playing?Pause:Hear}", lambda: _do("hear"))
ui.action("loop", "Loop", lambda: _do("loop"))


def _draw_head(cv, x, y, w, h):
    uitree_app.env().draw_part("head", cv, x, y, w, h)


def _draw_step(cv, x, y, w, h):
    uitree_app.env().draw_part("step", cv, x, y, w, h)


def _draw_spans(cv, x, y, w, h):
    uitree_app.env().draw_part("spans", cv, x, y, w, h)


def _draw_under(cv, x, y, w, h):
    uitree_app.env().draw_part("under", cv, x, y, w, h)


def _draw_names(cv, x, y, w, h):
    uitree_app.env().draw_part("names", cv, x, y, w, h)


def _draw_grid_row(cv, x, y, w, h, row):
    uitree_app.env().draw_grid_row(cv, int(row.k), x, y, w, h)


def _draw_wave(cv, x, y, w, h):
    uitree_app.env().draw_wave(cv, x, y, w, h)


def _draw_rec(cv, x, y, w, h):
    uitree_app.env().draw_rec(cv, x, y, w, h)


def sound_page():
    with ui.page(""):
        ui.empty("No sound", icon="music", lines=["This cart has no sound bank"], shown="none")
        ui.canvas("head_row", _draw_head, h=32, reads=["head"], pointer="head_press", mark=False, ground="surface",
                  shown="!none")
        ui.empty("", icon="music", lines=["A silent slot: a click on a sound in Sounds", "puts it here."],
                 shown="!none && empty")
        ui.canvas("step_row", _draw_step, h=34, reads=["step"], pointer="step_press", mark=False, ground="surface",
                  shown="!none && !empty && !clip")
        ui.canvas("spans_row", _draw_spans, h=20, reads=["spans"], pointer="spans_press", mark=False, ground="surface",
                  shown="!none && !empty && !clip")
        with ui.row("body", pad=6, gap=0, grow=True, shown="!none && !empty"):
            ui.canvas("names", _draw_names, w="{names_w}", reads=["names"], mark=False, ground="surface",
                      shown="!clip")
            with ui.table("grid", row="{grid_rh}", focus="stops", shown="!clip"):
                ui.canvas("note_row", _draw_grid_row, pointer="grid_press", mark=False, ground="surface")
            ui.canvas("wave", _draw_wave, grow=True, shown="clip", ground="surface")
        with ui.row("clip_ops", pad=6, gap=8, shown="!none && clip"):
            ui.button("hear", label="{playing?Pause:Hear}", icon="{playing?pause:run}", marked="playing")
            ui.button("again", label="Record again", icon="mic", shown="mic")
            ui.button("rename", label="Rename", icon="pencil")
            ui.button("loop", label="Loop", icon="loop", marked="looping")
            ui.label("{clip_len}", tone="dim", align="end")
        ui.canvas("under_row", _draw_under, h=54, reads=["under"], pointer="under_press", mark=False, ground="surface",
                  shown="!none && !empty && !clip && !touch")
        with ui.popover("ask_pop", at="200 60 400 0", w=400, close="close", shown="asking=ask"):
            ui.label("{ask_title}")
            ui.label("Change all of them, or give this slot its own copy? Asked once a sound.",
                     tone="dim", wrap="word", lines=2)
            with ui.row("ask_do", gap=8):
                ui.button("ask_all", label="{all_word}", kind="primary")
                ui.button("ask_one", label="Just this one")
        with ui.popover("del_pop", at="{pop_at}", w=300, close="close", shown="asking=del"):
            ui.label("{del_title}")
            ui.label("{del_line}", tone="dim")
            with ui.row("del_do", gap=8):
                ui.button("del_no", label="Cancel")
                ui.button("del_yes", label="Delete", kind="danger")
        with ui.popover("value_pop", at="{pop_at}", w=300, close="close", shown="asking=value"):
            ui.slider("{v_word}", "v_val", 1, 30, on="valued")
        with ui.popover("tempo_pop", at="{pop_at}", w=300, close="close", shown="asking=tempo"):
            ui.label("Tempo, rows a second")
            ui.stepper("{t_word}", "slower", "faster")
        with ui.popover("name_pop", at="{pop_at}", w=300, close="close", shown="asking=name"):
            ui.field("Name", "f_name", max=SFX_NAME_MAX, on="named", hint="no name", edit="open")
        with ui.popover("rec_pop", at="{pop_at}", w=360, close="close", shown="asking=rec"):
            clip_record.place(ui, _draw_rec)
            ui.label("{rec_said}", tone="dim")
        with ui.popover("chord_pop", at="{pop_at}", w=300, close="close", shown="asking=chord"):
            ui.slider("Lower voice", "c_lo", 0, 15, on="chorded")
            ui.slider("Upper voice", "c_hi", 0, 15, on="chorded")


DESK_PAGES = (sound_page,)
