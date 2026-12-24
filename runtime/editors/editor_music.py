"""The handheld Editor's Music tab as a `uitree` page: the full Music
editor at the T-Deck's size (docs/design/tdeck_music_ux_2026-12.md). Its
head is always there: Sounds or Song, the view's verbs, Hear and More (the
slot menu). Three views under it:
- **Sounds:** the bank's sounds as chips and "Song" (the sound into a new
  row), the step's row (the step's note, its wave, volume and effect) and
  one page of the note grid over an octave; New and the microphone in the
  head.
- **Song:** the four lanes of slots (`music_view.MusicView.draw_lanes`,
  compact) and under them the picked slot's words with Pick, Edit and
  Clear (a silent slot: Pick sound); Row and the Tempo in the head.
- **A slot's notes:** the step's row (the slot's sound and its count
  first) and the slot's grid, the other lanes' notes ghosts; Swap (Copy
  where its sound is shared) in the head.
The hints end the page. Each part is a table of one canvas a row, a row's
`sig` moving where its pixels do, so a key's step draws as the rows it
changed.

A clip (SPEC.md 8.4) has no steps: its waveform takes the grid's room and
its tools (Hear, Record again where there is a microphone, Rename, Loop)
a row under it. The popovers: a shared sound's once-only ask (All or Just
this one), the Tempo's stepper, the Rate's slider, the name's field, a
chord's two voices' sliders, the recorder (clip_record) and Delete sound's
ask (where a song plays the sound: Cancel or Delete), the last six hung
where the menu or the control that opened them is (`pop_at`). The
slot menu, the step menu and its effects, chords and waves are the shell's
menu, hung at the pointer or the slot (`music_editor_ui._Music.open_menu`).

`MusicEditorUI` (music_editor_ui.py) is the host, which the handlers and
the rows' draws reach through `uitree_app.env()`: it writes the core's
state into the page's (`sync`), draws each part (`music_view.MusicView`)
and does what the handlers ask over the core, every edit its undo step.
The keys are the host's but while a popover is open or the buttons hold
them (`ctrl`: the head's, the step row's cells and the slot bar's, the
page's focus)."""
import uitree as ui
import uitree_app
from audio import SFX_NAME_MAX
import clip_record

s = ui.state(
    none=False, empty=False, clip=False, mic=False, playing=False, looping=False, clip_len="",
    chips="", chips_h=36, cpage_h=32, hear_w=0,
    cpages=ui.model(key="k", k="", sig=""), cpage=ui.row_of("cpages"),
    step="", step_h=24,
    grid=ui.model(key="k", k="", sig=""), grid_at=ui.row_of("grid"), grid_rh=12,
    names="", names_w=0,
    hints=ui.model(key="k", k="", keys="", words="", tail=False, spare=False),
    stops=False,
    mode=ui.enum("sounds", "song", "notes", init="sounds"),
    ctrl=False, touch=False, bar_h=20, more_w=22, lanes_h=120,
    lpages=ui.model(key="k", k="", sig=""), lpage=ui.row_of("lpages"),
    slot_word="", slot_empty=False, shared=False, tempo_label="",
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
    """The host's values: (no bank, the slot silent, a clip, a microphone, the preview
    playing, the clip loops, the clip's length, the Sounds chip row's (its
    sig, its pages, the sound's page, a page's height: its view's, Hear's
    width) and its height, the step's row and its height, the grid's rows, the cursor's
    note's row and the rows' height, the hints, the names' column's sig
    and width)."""
    (s.none, s.empty, s.clip, s.mic, s.playing, s.looping, s.clip_len, chips, s.chips_h, step, s.step_h,
     grid, grid_at, s.grid_rh, hints, names, s.names_w) = vals
    s.names = names
    s.chips, pages, cur, s.cpage_h, s.hear_w = chips
    s.step = step
    if s.cpages != pages:
        s.cpages = pages
    if s.cpage != cur:
        s.cpage = cur                   # the slot's page: the view scrolls to it
    if s.grid != grid:
        s.grid = grid
    if s.grid_at != grid_at:
        s.grid_at = grid_at
    if s.hints != hints:
        s.hints = hints


ui.derive("heard", cond="!clip || mode=song")     # the head's Hear and the hints: a clip's tools hold their own


def hh_sync(vals):
    """The handheld's own values: (its view: Sounds, the Song's lanes or
    a slot's notes; whether the buttons hold the keys; touch; the lanes'
    pages (a key and their sig each), the slot's page and a page's height:
    its view's; the picked slot's words, whether it is silent, whether its
    sound is shared; the Tempo's word; the button rows' height and More's
    width, a finger's under the board's tap floor)."""
    (s.mode, s.ctrl, s.touch, pages, cur, s.lanes_h, s.slot_word, s.slot_empty, s.shared,
     s.tempo_label, s.bar_h, s.more_w) = vals
    if s.lpages != pages:
        s.lpages = pages
    if s.lpage != cur:
        s.lpage = cur                   # the slot's page: the view scrolls to it


def lift(key):
    """The keys go up from the grid or the lanes to the buttons: `key`
    focused."""
    ui.focus(key)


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
    """A popover let go (B, a tap outside it)."""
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
    return lambda ev: uitree_app.env().press(part, ev.kind, ev.x, ev.y)


def chips_press(ev):
    if ev.row is not None:
        uitree_app.env().chips_pointer(int(ev.row.k), ev.kind, ev.x, ev.y)


def grid_press(ev):
    uitree_app.env().grid_pointer(ev.kind, int(ev.row.k), ev.x, ev.y)


ui.hook("sync", sync, takes="arg")
ui.hook("hh_sync", hh_sync, takes="arg")
ui.hook("lift", lift, takes="arg")
ui.hook("lanes_press", lambda ev: ev.row is not None and uitree_app.env().lanes_pointer(
    int(ev.row.k), ev.kind, ev.x, ev.y), takes="pointer")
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
ui.hook("chips_press", chips_press, takes="pointer")
ui.hook("step_press", _press("step"), takes="pointer")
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
ui.action("play", "{playing?Pause:Hear}", lambda: uitree_app.env().play_here())
for _k, _w in (("to_sounds", "Sounds"), ("to_song", "Song"), ("new_sound", "New"), ("record", "Record"),
               ("add_row", "Row"), ("tempo", "Tempo"), ("swap", "Swap"),
               ("copy", "Copy"), ("more", "More"), ("into_song", "Song"), ("pick", "Pick"),
               ("edit", "Edit"), ("clear", "Clear"), ("pick_new", "Pick sound")):
    ui.action(_k, _w, (lambda k: lambda: _do(k))(_k))


def _draw_chips(cv, x, y, w, h, row):
    uitree_app.env().draw_part("chips", cv, x, y, w, h, int(row.k))


def _draw_none(cv, x, y, w, h):
    pass


def _draw_step(cv, x, y, w, h):
    uitree_app.env().draw_part("step", cv, x, y, w, h)


def _draw_names(cv, x, y, w, h):
    uitree_app.env().draw_part("names", cv, x, y, w, h)


def _draw_grid_row(cv, x, y, w, h, row):
    uitree_app.env().draw_grid_row(cv, int(row.k), x, y, w, h)


def _draw_wave(cv, x, y, w, h):
    uitree_app.env().draw_wave(cv, x, y, w, h)


def step_keys(i):
    return uitree_app.env().step_keys(i)


def _draw_lanes(cv, x, y, w, h, row):
    uitree_app.env().draw_part("lanes", cv, x, y, w, h, int(row.k))


def _draw_rec(cv, x, y, w, h):
    uitree_app.env().draw_rec(cv, x, y, w, h)


def music_page():
    with ui.page(""):
        ui.empty("No sounds", icon="music", lines=["This cart has no sound bank"], shown="none")
        # the handheld's head: Sounds or the Song, the view's verbs, Hear and More
        with ui.row("mode_row", pad=1, gap=1, shown="!none"):
            ui.button("to_sounds", label="Sounds", marked="mode=sounds")
            ui.button("to_song", label="Song", marked="mode!=sounds")
            ui.button("new_sound", label="New", icon="plus", kind="primary", shown="mode=sounds")
            ui.button("record", icon="mic", alone=True, shown="mode=sounds && mic")
            ui.button("add_row", label="Row", icon="plus", shown="mode=song")
            ui.button("tempo", label="{tempo_label}", icon="sliders", shown="mode=song")
            ui.button("swap", label="Swap", shown="mode=notes && !shared")
            ui.button("copy", label="Copy", shown="mode=notes && shared")
            ui.canvas("head_gap", _draw_none, w=0, grow=True, h="{bar_h}", ground="panel", mark=False)
            ui.button("play", label="{playing?Pause:Hear}", icon="{playing?pause:music}", marked="playing",
                      w="{hear_w}", shown="heard")
            ui.button("more", icon="more", alone=True, w="{more_w}")
        with ui.row("chip_row", gap=0, shown="!none && mode=sounds"):
            # a bank longer than the row: its chips' pages, a table a page tall kept on the sound's
            with ui.table("cpages", row="{cpage_h}", cur="cpage", focus="stops"):
                ui.canvas("chips", _draw_chips, pointer="chips_press", ground="panel", mark=False)
            ui.button("into_song", label="Song", icon="forward")
            ui.canvas("chip_end", _draw_none, w=4, h="{chips_h}", ground="panel", mark=False)
        # the Song: its four lanes of slots, and the picked slot's verbs under them
        # a song longer than a page: its pages, a table a page tall kept on the slot's
        with ui.row("lanes_row", gap=0, grow=True, shown="!none && mode=song"):
            with ui.table("lpages", row="{lanes_h}", cur="lpage", focus="stops"):
                ui.canvas("lanes", _draw_lanes, pointer="lanes_press", ground="panel", mark=False)
        with ui.row("slot_bar", pad=2, gap=2, shown="!none && mode=song"):
            ui.label("{slot_word}", tone="dim", size="text")
            ui.canvas("bar_gap", _draw_none, w=0, grow=True, h="{bar_h}", ground="panel", mark=False)
            ui.button("pick", label="Pick", shown="!slot_empty")
            ui.button("edit", label="Edit", kind="primary", shown="!slot_empty")
            ui.button("clear", label="Clear", shown="!slot_empty")
            ui.button("pick_new", label="Pick sound", icon="plus", kind="primary", shown="slot_empty")
        # the step's cells: a stop of the buttons' while they hold the keys (`step_keys`)
        ui.canvas("step_row", _draw_step, h="{step_h}", reads=["step"], pointer="step_press", ground="panel",
                  keys=step_keys, mark=False, shown="!none && !clip && !empty && mode!=song")
        ui.empty("", icon="music", lines=["A silent slot.", "Enter, or a tap on it, gives it a sound."],
                 shown="!none && empty && mode!=song")
        with ui.row("body", pad=8, gap=0, grow=True, shown="!none && !empty && mode!=song"):
            ui.canvas("names", _draw_names, w="{names_w}", reads=["names"], mark=False, ground="panel",
                      shown="!clip")
            with ui.table("grid", row="{grid_rh}", focus="stops", shown="!clip"):
                ui.canvas("note_row", _draw_grid_row, pointer="grid_press", mark=False, ground="panel")
            ui.canvas("wave", _draw_wave, grow=True, shown="clip", ground="surface")
        with ui.row("clip_ops", pad=4, gap=6, shown="!none && clip && mode!=song"):
            ui.button("hear", label="{playing?Pause:Hear}", icon="{playing?pause:music}", marked="playing")
            ui.button("again", icon="mic", alone=True, shown="mic")
            ui.button("rename", icon="pencil", alone=True)
            ui.button("loop", icon="loop", alone=True, marked="looping")
            ui.canvas("clip_gap", _draw_none, w=0, h="{bar_h}", ground="panel", mark=False)
            ui.label("{clip_len}", tone="dim", align="end")
        with ui.row("hint_row", pad=4, shown="!none && !touch && heard"):
            ui.hints("hints", keys="{.keys}", label="{.words}", tail=".tail", drop=".spare")
        with ui.popover("ask_pop", at="12 40 296 0", w=296, close="close", shown="asking=ask"):
            ui.label("{ask_title}")
            ui.label("Change all, or this slot alone?", tone="dim")
            with ui.row("ask_do", gap=6):
                ui.button("ask_all", label="{all_word}", kind="primary")
                ui.button("ask_one", label="Just this one")
        with ui.popover("del_pop", at="{pop_at}", w=240, close="close", shown="asking=del"):
            ui.label("{del_title}")
            ui.label("{del_line}", tone="dim")
            with ui.row("del_do", gap=6):
                ui.button("del_no", label="Cancel")
                ui.button("del_yes", label="Delete", kind="danger")
        with ui.popover("value_pop", at="{pop_at}", w=240, close="close", shown="asking=value"):
            ui.slider("{v_word}", "v_val", 1, 30, on="valued")
        with ui.popover("tempo_pop", at="{pop_at}", w=240, close="close", shown="asking=tempo"):
            ui.label("Tempo, rows a second")
            ui.stepper("{t_word}", "slower", "faster")
        with ui.popover("name_pop", at="{pop_at}", w=280, close="close", shown="asking=name"):
            ui.field("Name", "f_name", max=SFX_NAME_MAX, on="named", hint="no name", edit="open")
        with ui.popover("rec_pop", at="{pop_at}", w=300, close="close", shown="asking=rec"):
            clip_record.place(ui, _draw_rec)
            ui.label("{rec_said}", tone="dim")
        with ui.popover("chord_pop", at="{pop_at}", w=240, close="close", shown="asking=chord"):
            ui.slider("Lower voice", "c_lo", 0, 15, on="chorded")
            ui.slider("Upper voice", "c_hi", 0, 15, on="chorded")
