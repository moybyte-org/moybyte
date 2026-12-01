"""The desk Editor's Sound pane as a `uitree` page
(docs/media/look_2026-10/EDITOR_LAYOUT.md's Sound workspace): one sound of
the cart's bank as the wave brush (a swatch a wave, the step's own picked),
then a canvas of its pitch graph (16 steps a page over two octaves, the
selected step's note named), each step's wave under it and the volume
ladder, then the ops row (the step ops as icons, the octave and page
steppers). A clip (SPEC.md 8.4) has no steps: its waveform takes the
graph's room and its tools the ops row's (Hear, Record again where there is
a microphone, Rename, Loop). The rename popover hangs from the pane's header, and where no
Sounds list shows (800 x 480) the sounds menu does.

`SoundPane` (music_editor_ui.py) is the host, which the handlers and the
canvas's draw reach through `uitree_app.env()`: it writes the core's state
into the page's (`sync`), draws the graph and answers the pointer on it,
and does every verb over the `MusicEditor` core the handheld Music tab
edits, each its own undo step. The pane's header tools are its header
page's (editor_head.py, their state `SoundPane.head_vals`) and its keys the
desk's (`SoundPane.keys`)."""
import uitree as ui
import uitree_app
from audio import SFX_NAME_MAX
import clip_record

# The brush's order (EDITOR_LAYOUT.md's pictures), as wave ids
# (`audio.WAVE_*`): square, triangle, saw, pulse, organ, noise, phaser, tilted.
WAVES = (0, 1, 2, 4, 5, 3, 7, 6)
WAVE_WORDS = ("Square", "Triangle", "Saw", "Noise", "Pulse", "Organ", "Tilted", "Phaser")   # by id
# A wave's ink, a MOY64 index by wave id: on a light ground the deeper
# kin that holds 3:1 on white, on a dark one the colour itself; and the
# same as 0xRRGGBB, what the brush's swatches take (libmoy's MOY64).
WAVE_INK_DAY = (42, 3, 8, 5, 4, 45, 35, 13)
WAVE_INK_NIGHT = (12, 11, 8, 6, 9, 14, 10, 13)
WAVE_RGB_DAY = (0x2D8AE0, 0x008751, 0xFF004D, 0x5F574F, 0xAB5236, 0xE02DC4, 0x9E936A, 0x83769C)
WAVE_RGB_NIGHT = (0x29ADFF, 0x00E436, 0xFF004D, 0xC2C3C7, 0xFFA300, 0xFF77A8, 0xFFEC27, 0x83769C)

PAGE = 16                   # steps a page
SPAN = 24                   # semitones the graph shows: two octaves
LEVELS = 7                  # the ladder's lit levels; 0 is silence

# The ops row: (icon, its words, action), the delete a danger; then the
# octave's stepper and, where the sound runs past a page, the page's, the
# octave's only where the row holds both at STEPPER_W.
OPS = (("new", "Add a step", "add"), ("trash", "Delete the step", "del"),
       ("copy", "Copy the step", "copy"), ("paste", "Paste", "paste"),
       ("dup", "Duplicate the sound", "dup"), ("arrow_left", "Move earlier", "earlier"),
       ("arrow_right", "Move later", "later"), ("mute", "Rest", "rest"))
OP_W = 36                   # an op's button across
STEPPER_W = 96              # a stepper's room: its two chevrons and its value

s = ui.state(
    none=False,
    waves=ui.model(key="k", k="", rgb=0),
    brush=ui.row_of("waves"),
    word="", oct="", span="", paged=False, roomy=False, tight=False, graph_h=0,
    clip=False, mic=False, sounding=False, looping=False,
    asking=ui.enum("none", "name", "menu", "rec", init="none"),
    rec_hang="", rec_w=360, rec_said="",
    f_name="", name_at="", name_w=300, menu_at="", menu_w=220,
    sounds=ui.model(key="k", k="", label="", icon=""),
    **clip_record.FIELDS
)


def wave_ink(th, wv):
    t = WAVE_INK_DAY if th.get("surface_light", False) else WAVE_INK_NIGHT
    return t[wv & 7]


def row_label(me, k):
    """A sound's row: its number, and its name where it has one."""
    name = getattr(me.bank.sfx[k], "name", None)
    return "%d  %s" % (k, name) if name else "%d" % k


def sync(vals):
    """The host's values: (no bank, the brush's swatches, the wave
    picked, its word, the octave's word, the page's span, whether the
    sound runs past a page, whether the ops row holds both steppers, the
    graph's least height where the pane is too short for it, 0 where it is
    not, whether the sound is a clip, whether there is a microphone,
    whether the sound plays and whether it loops)."""
    (s.none, rows, brush, s.word, s.oct, s.span, s.paged, s.roomy, s.graph_h,
     s.clip, s.mic, s.sounding, s.looping) = vals
    s.tight = s.graph_h > 0
    if s.waves != rows:
        s.waves = rows
    if s.brush != brush:
        s.brush = brush


def rename_open(arg):
    """The name popover, from the host: (the name, where it hangs, its width)."""
    s.f_name, s.name_at, s.name_w = arg
    s.asking = "name"
    ui.focus("f_name")


def menu_open(arg):
    """The sounds menu, from the host: (its rows, where it hangs, its width)."""
    s.sounds, s.menu_at, s.menu_w = arg
    s.asking = "menu"


def rec_open(arg):
    """The recorder popover, from the host: (where it hangs, its width)."""
    s.rec_hang, s.rec_w = arg
    s.asking = "rec"


def rec_sync(vals):
    """The recorder's values (RecordHost.rec_vals) and what it says."""
    (s.rec_on, s.rec_have, s.rec_at, s.rec_hearing), s.rec_said = vals


def close():
    if s.asking == "rec":
        uitree_app.env().rec_close()
    s.asking = "none"


def named():
    uitree_app.env().set_name(s.f_name)
    s.asking = "none"


def picked(row):
    s.asking = "none"
    uitree_app.env().pick_sound(int(row.k))


def brushed():
    uitree_app.env().set_brush(int(s.brush))


def graph(ev):
    uitree_app.env().graph_pointer(ev.kind, ev.x, ev.y)


def _do(op):
    uitree_app.env().act(op)


ui.hook("sync", sync, takes="arg")
ui.hook("rename_open", rename_open, takes="arg")
ui.hook("menu_open", menu_open, takes="arg")
ui.hook("rec_open", rec_open, takes="arg")
ui.hook("rec_sync", rec_sync, takes="arg")
for _a in clip_record.ACTIONS:
    ui.action(*_a)
ui.hook("brushed", brushed)
ui.hook("graph", graph, takes="pointer")
ui.action("close", "Close", close)
ui.action("named", "Name", named)
ui.action("pick", "Open", picked, takes="row")
ui.action("oct_down", "Lower", lambda: _do("oct-"))
ui.action("oct_up", "Higher", lambda: _do("oct+"))
ui.action("page_down", "Earlier steps", lambda: _do("page-"))
ui.action("page_up", "Later steps", lambda: _do("page+"))
for _i, _w, _op in OPS:
    ui.action(_op, _w, (lambda v: lambda: _do(v))(_op))
ui.action("hear", "{sounding?Pause:Hear}", lambda: uitree_app.env().play())
ui.action("again", "Record again", lambda: uitree_app.env().record_again())
ui.action("rename", "Rename", lambda: uitree_app.env().rename())
ui.action("loop", "Loop", lambda: _do("loop"))


def _draw_rec(cv, x, y, w, h):
    uitree_app.env().draw_rec(cv, x, y, w, h)


def _draw_graph(cv, x, y, w, h):
    uitree_app.env().draw_graph(cv, x, y, w, h)


def _brush():
    with ui.row("brush", pad="{@desk?6:12}", shown="!none && !clip"):
        ui.seg("Wave  {word}", "brush", text="{.rgb}", look="swatches", on="brushed")


def _ops():
    with ui.row("ops", pad="{@desk?6:12}", shown="!none && !clip"):
        for icon, _w, op in OPS:
            ui.button(op, icon=icon, alone=True, w=OP_W, kind="danger" if op == "del" else "normal")
        with ui.row("oct_step", pad="{@desk?4:8}", shown="!paged || roomy"):
            ui.stepper("{oct}", "oct_down", "oct_up", tone="dim", grow=True)
        with ui.row("page_step", pad="{@desk?4:8}", shown="paged"):
            ui.stepper("{span}", "page_down", "page_up", tone="dim", grow=True)
    with ui.row("clip_ops", pad="{@desk?6:12}", gap=8, shown="clip"):
        ui.button("hear", label="{sounding?Pause:Hear}", icon="{sounding?pause:run}", marked="sounding")
        ui.button("again", label="Record again", icon="mic", shown="mic")
        ui.button("rename", label="Rename", icon="pencil")
        ui.button("loop", label="Loop", icon="loop", marked="looping")


def _roomy():
    """The brush, the graph taking what the rows leave, the ops."""
    _brush()
    ui.canvas("graph", _draw_graph, pointer="graph", shown="!none")
    _ops()


def _tight():
    """A pane too short for the graph: the three at their heights, scrolled."""
    with ui.scroll("tight_view"):
        _brush()
        ui.canvas("graph", _draw_graph, pointer="graph", h="{graph_h}", shown="!none")
        _ops()


def sound_page():
    with ui.page(""):
        ui.empty("No sound", icon="music", lines=["This cart has no sound bank"], shown="none")
        ui.switch("tight", {False: _roomy, True: _tight})
        with ui.popover("sound_name", at="{name_at}", w="{name_w}", close="close", shown="asking=name"):
            ui.field("Name", "f_name", max=SFX_NAME_MAX, on="named", hint="no name", edit="open")
        with ui.popover("sound_menu", at="{menu_at}", w="{menu_w}", close="close", shown="asking=menu"):
            with ui.rows("sounds"):
                ui.link("pick", label="{.label}", icon="{.icon}")
        with ui.popover("sound_rec", at="{rec_hang}", w="{rec_w}", close="close", shown="asking=rec"):
            clip_record.place(ui, _draw_rec)
            ui.label("{rec_said}", tone="dim")


DESK_PAGES = (sound_page,)
