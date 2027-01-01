# Map (grep -n a name to jump there):
#   _rules            the page's bodies from here on (Rules, a picker, the sheet ...), its state and actions above
#   Small             the surface: Junior (junior.py) shown over the page, its keys and its pictures
#   Small._sync       what the page shows, handed to it as states
#   Small._keep       a strip's picture (whose rules, a rule, the counters, a tray), drawn where it moved
#   Small.take        a target taken, by a tap or a key
#   Small._go         the keys' ring led to a target
"""Editor Junior on a handheld (docs/media/junior_small_2026-12.md): the
whole screen, one page at a time, drawn by the shared elements (a `uitree`
page over `view_host.PageHost`), its tiles and strips Junior's own drawing.

`Small` holds the one `junior.Junior` a desk's workspace also holds: what
is open, a tap on a target and its edit are Junior's (`Junior.tap`), and a
target here is Junior's own, `("tile", 0, 1)` or `("pick", "walk")`. The
page is handed what Junior holds as states (`_sync`); a card's and a
button's picture is a tile Junior draws (`_face`), drawn again as what it
shows moves (`_put`)."""

import json

import iconsets as _icons
import junior as J
import junior_kinds as K
import clip_record
import junior_music as Mu
from junior_map import MAX_LEVELS
from junior_paint import SIZES, SWATCHES
import junior_rules as R
import junior_way as W
import moy_mem as _mem
import touch_pad
import ui_draw as _ui
import uitree as ui
import uitree_app
from block_editor_ui import _big_text
from layers import Layer
from ticks import _ticks_ms, _ticks_diff
from view_host import PageHost

TOP_ROW = "{tall?46 1* 42:38 1* 42}"     # whose rules or a picker's groups, what is under it, its bin
GAP = 4
SAY_H, SAID_H, WORD_H, KEYS_H = 42, 22, 18, 20    # Moy's banner, its line of words (Aa), a tile's, the keys' strip
SONG_MIN = 300                          # the least height that holds the song and a banner's words
GROUPS = 5                              # the most groups a picker has
PIC_MS = 12                             # a frame's time for the pictures it owes
TABS = ("rules", "paint", "map", "music")

s = ui.state(
    view=ui.enum("rules", "pick", "more", "ask", "rec", "paint", "map", "music", init="rules"),
    tab=ui.enum(*TABS, init="rules"),
    tall=False, can_undo=False, can_redo=False,
    who=0,                              # moves with what the pages' row draws
    solid=False, solid_on=False,        # a thing's page has its solid switch; it is on
    strips=ui.model(key="id", id="", ver=0),
    tiles=ui.model(key="id", id="", word="", pic=ui.IMAGE),
    cols=4, card_h=62,
    group=0,                            # a picker's group, open
    has_bin=False, foot_bin=False, num=False, has_new=False, has_rec=False, head=False,   # its bin; it sets a number; a row over its cards
    big=0,
    grid=0, tray=0, picture=False,      # Paint: moves with its picture, its stamps; the backdrop's
    song=0, foreign=False,      # Music: moves with the song; it is the full editor's
    swatch=0, on_top=False, zoomed=False, wide=False,   # Map: Moy's banner over it; its zoom; its width's keys
    words=False, strip_h=48,
    say=0, says=False, hints=0, keyed=False,    # Moy's banner; the keys' strip
    frame="38 1*", fit="38 1*", top_h=38,        # the frame's rows; a picker's
    head_w="1*", who_w="1*",            # those rows' cells
    **{k: False for k in ["g%d" % k for k in range(GROUPS)]         # the picker has a group of that number
       + ["do_" + t for t in ("pen", "fill", "erase", "mirror", "eye", "drums", "mrule")]
       + ["do_chord%d" % c for c in range(len(Mu.CHORDS))] + ["do_inst%d" % i for i in range(len(Mu.INSTRUMENTS))] + ["do_pen%d" % z for z in SIZES]})


def _env():
    return uitree_app.env()


def _tap(*t):
    return lambda: _env().take(t)


def _group(k):
    return lambda: _env().group_to(k)


ui.hook("sync", lambda vals: _env().synced(vals), takes="arg")
ui.hook("home", lambda: _env().focus_first())
ui.hook("focus_to", lambda k: ui.focus(k), takes="arg")
for _k, _w in zip(TABS, ("Rules", "Paint", "Map", "Music")):
    ui.action("tab_" + _k, _w, _tap("tab", _k))
ui.action("undo", "Undo", _tap("undo", False), when="can_undo", off="grey")
for _k in ("", "sheet_"):               # on the bar, and on the sheet, which has them on both sizes
    ui.action(_k + "redo", "Redo", _tap("undo", True), when="can_redo", off="grey")
    ui.action(_k + "play", "Play", _tap("play"))
    ui.action(_k + "leave", "Leave", lambda: _env().leave())
ui.action("more", "More", lambda: _env().sheet("more"))
ui.action("moy", "Moy", _tap("moy"))
ui.action("bin", "Delete", _tap("bin"))
ui.action("rule_bin", "Delete", _tap("bin"))
ui.action("take", "Pick", lambda row: _env().picked(row.id), takes="row")
ui.action("grow", "Grow", lambda: _env().sheet("grow"))
ui.action("ask_no", "Back", lambda: _env().answer(False))
ui.action("ask_yes", "Yes", lambda: _env().answer(True))
ui.action("do", "Do", lambda arg: _env().do(arg), takes="arg")
ui.action("pics", "Pictures", _tap("pics"))
ui.action("levels", "Levels", _tap("levels"))
ui.action("zoom", "Zoom", lambda: _env().zoom())
ui.action("new", "New", lambda: _env().new())
ui.hook("solid_flip", lambda: _env().solid())
ui.action("aa", "Words", lambda: _env().words())
ui.hook("strip_press", lambda ev: _env().strip_press(ev), takes="pointer")
ui.hook("swatch_to", lambda: _env().take(("swatch", s.swatch)))
ui.hook("grid_press", lambda ev: _env().grid_press(ev), takes="pointer")
ui.hook("beat_press", lambda ev: _env().beat_press(ev), takes="pointer")
ui.hook("tray_press", lambda ev: _env().strip_press(ev, "tray"), takes="pointer")
ui.hook("say_press", lambda ev: _env().say_press(ev), takes="pointer")
ui.hook("who_press", lambda ev: _env().strip_press(ev, "who"), takes="pointer")
for _k in range(GROUPS):
    ui.action("group%d" % _k, "Group", _group(_k))


def _draw_who(cv, x, y, w, h):
    _env().draw_strip(cv, x, y, w, h, "who", s.who)


def _draw_strip(cv, x, y, w, h, row):
    _env().draw_strip(cv, x, y, w, h, row.id, row.ver)


def _draw_grid(cv, x, y, w, h):
    _env().draw_grid(cv, x, y, w, h)


def _draw_tray(cv, x, y, w, h):
    _env().draw_strip(cv, x, y, w, h, "tray", s.tray)


def _draw_beats(cv, x, y, w, h):
    _env().draw_beats(cv, x, y, w, h)


def _draw_say(cv, x, y, w, h):
    _env().draw_say(cv, x, y, w, h)


def _draw_keys(cv, x, y, w, h):
    _env().draw_keys(cv, x, y, w, h)


def _draw_big(cv, x, y, w, h):
    _env().draw_big(cv, x, y, w, h, s.big)


def _pic(key, **p):
    ui.button(key, icon="own:" + key, alone=True, **p)


def _do(arg, **p):
    """A button that takes Junior's target `arg`, its words by spaces."""
    ui.button("do", arg=arg, icon="own:" + arg, alone=True, **p)


def _tab_buttons():
    for k in TABS:
        _pic("tab_" + k, marked="tab=" + k)


def _bar():
    """The bar over a wide screen: the four tabs, Undo, Play and the sheet."""
    with ui.split("row", sizes=(38, 38, 38, 38, 36, "1*", 34), gap=3, pad=0):
        _tab_buttons()
        _pic("undo")
        _pic("play")
        _pic("more")


def _bar_tall():
    """Over a tall one, whose tabs stand along its foot (`_tabs_foot`)."""
    with ui.split("row", sizes=(38, 38, 38, 58, 38, "1*"), gap=4, pad=3):
        ui.button("leave", icon="own:home", alone=True)
        _pic("undo")
        _pic("redo")
        _pic("moy")
        _pic("more")
        _pic("play")


def _rules():
    with ui.split("col", sizes=TOP_ROW, gap=2, pad=0):
        with ui.split("row", sizes="{who_w}", gap=4, pad=1):
            ui.canvas("who", _draw_who, ground="panel", reads=["who"], mark=False,
                      keys=lambda i: _env().strip_keys(i, "who"), pointer="who_press")
            ui.toggle("", "solid_on", icon="own:solid", on="solid_flip", shown="solid")
            _pic("moy", shown="!tall")
        with ui.group("", gap=0):
            with ui.rows("strips"):
                ui.canvas("strip", _draw_strip, ground="panel", h="{strip_h}", reads=["strips"], mark=False,
                          keys=lambda i, row: _env().strip_keys(i, row.id), pointer="strip_press")


def _picker():
    with ui.split("col", sizes="{fit}", gap=2, pad=2):
        with ui.split("row", sizes="{head_w}", gap=4, pad=1, shown="head"):
            _do("wide -1", shown="wide")
            ui.canvas("big", _draw_big, ground="panel", reads=["big"], shown="num")
            _do("wide 1", shown="wide")
            for k in range(GROUPS):
                _pic("group%d" % k, marked="group=%d" % k, shown="g%d" % k)
            _do("rec", shown="has_rec")
            _pic("new", shown="has_new")
            _pic("bin", shown="has_bin")
        with ui.cards("tiles", cols="{cols}", h="{card_h}", pad=6):
            ui.card("take", label="{.word}", image=".pic")
        ui.button("rule_bin", icon="own:bin", alone=True, shown="foot_bin")


def _more(rows=2):
    with ui.grid(cols=3, rows=rows, gap=8, pad=8):
        ui.button("sheet_play", icon="own:play", alone=True)
        ui.button("sheet_redo", icon="own:redo", alone=True)
        _pic("aa", marked="words")
        _pic("grow")
        ui.button("sheet_leave", icon="own:home", alone=True)


def _sheet():
    ui.switch("tall", {False: _more, True: lambda: _more(4)})


def _ask():
    """A question in pictures, and its two answers."""
    with ui.split("col", sizes=("1*", 60), gap=8, pad=8):
        ui.canvas("asks", lambda cv, x, y, w, h: _env().draw_ask(cv, x, y, w, h), ground="panel", reads=["big"])
        with ui.split("row", sizes=(1, 1), gap=8, pad=0):
            _pic("ask_no")
            _pic("ask_yes")


def _grid():
    ui.canvas("grid", _draw_grid, ground="panel", reads=["grid"], mark=False, keys=lambda i: _env().grid_keys(i),
              pointer="grid_press")


def _tray():
    ui.canvas("tray", _draw_tray, ground="panel", reads=["tray"], mark=False,
              keys=lambda i: _env().strip_keys(i, "tray"), pointer="tray_press")


def _swatches(cols, side):
    ui.cells("swatch", colors=" ".join([str(c) for c in SWATCHES]), cols=cols, side=side, h=30, gap=4, edge=True,
             on="swatch_to")


def _tools(mirror):
    """The pencil, the bucket and the eraser, and on a thing's picture the mirror."""
    for t in ("pen", "fill", "erase"):
        _do("ptool " + t, marked="do_" + t)
    if mirror:
        _do("mirror", marked="do_mirror")


def _sizes():
    for z in SIZES:
        _do("ptool pen %d" % z, marked="do_pen%d" % z)


def _paint_wide():
    with ui.split("row", sizes=(164, "1*"), gap=4, pad=2):
        _grid()
        with ui.split("col", sizes=(36, "1*", 36), gap=4, pad=0):
            with ui.split("row", sizes=(1, 1, 1, 1), gap=3, pad=0):
                _tools(True)
            _swatches(4, 34)
            with ui.split("row", sizes=(1, 1, 1), gap=3, pad=0):
                _pic("pics")
                _pic("new")
                _pic("moy")


def _picture_wide():
    with ui.split("row", sizes=(164, "1*"), gap=4, pad=2):
        with ui.split("col", sizes=("1*", 36), gap=4, pad=0):
            _grid()
            with ui.split("row", sizes=(1, 1), gap=8, pad=0):
                _pic("pics")
                _pic("moy")
        with ui.split("col", sizes=(34, 34, "1*"), gap=4, pad=0):
            with ui.split("row", sizes=(1, 1, 1), gap=3, pad=0):
                _sizes()
            with ui.split("row", sizes=(1, 1), gap=3, pad=0):
                _do("ptool fill", marked="do_fill")
                _do("ptool erase", marked="do_erase")
            _swatches(4, 34)


def _paint_tall():
    with ui.split("col", sizes=(40, "1*", 80, 50), gap=4, pad=2):
        with ui.split("row", sizes=(1, 1, 1, 1), gap=6, pad=0):
            _tools(True)
        _grid()
        _swatches(6, 46)
        _tray()


def _picture_tall():
    with ui.split("col", sizes=(40, "1*", 80), gap=4, pad=2):
        with ui.split("row", sizes="1* 1* 1* 1* 1* 2*", gap=4, pad=0):
            _sizes()
            _do("ptool fill", marked="do_fill")
            _do("ptool erase", marked="do_erase")
            _pic("pics")
        _grid()
        _swatches(6, 46)


def _map_top():
    with ui.split("row", sizes="{tall?86 1* 58:86 1* 50 50 58}", gap=4, pad=2, shown="!on_top"):
        _pic("levels")
        ui.label("")
        _do("eye", marked="do_eye")
        _pic("zoom", marked="zoomed", shown="!tall")
        _pic("moy", shown="!tall")
    ui.canvas("say_top", _draw_say, ground="panel", reads=["say"], pointer="say_press", shown="on_top")


def _eraser():
    _do("stamp -1", marked="do_erase")


def _map_wide():
    with ui.split("col", sizes="{top_h} 1* 42", gap=1, pad=0):
        _map_top()
        _grid()
        with ui.split("row", sizes=("1*", 46), gap=2, pad=0):
            _tray()
            _eraser()


def _map_tall():
    with ui.split("col", sizes="{top_h} 1* 42 50", gap=2, pad=0):
        _map_top()
        _grid()
        with ui.split("row", sizes=(1, 1, 1, 1), gap=4, pad=2):
            for k in range(len(K.DRAWERS)):
                ui.button("do", arg="drawer " + K.DRAWERS[k], icon="own:drawer%d" % k, alone=True,
                          marked="group=%d" % k)
            _eraser()
        _tray()


def _map():
    ui.switch("tall", {False: _map_wide, True: _map_tall})


def _toggles():
    _do("drums", marked="do_drums")
    _do("mrule", marked="do_mrule")


def _chords():
    for c in range(len(Mu.CHORDS)):
        _do("chord %d" % c, marked="do_chord%d" % c)
    _do("hear")


def _instruments():
    for i in range(len(Mu.INSTRUMENTS)):
        _do("inst %d" % i, marked="do_inst%d" % i)


def _beats():
    ui.canvas("beats", _draw_beats, ground="panel", reads=["song"], mark=False, keys=lambda i: _env().beat_keys(i),
              pointer="beat_press")


def _music_wide():
    with ui.split("col", sizes=(38, "1*", 42), gap=2, pad=1):
        with ui.split("row", sizes="1* 1* 1* 1* 64 54", gap=4, pad=0):
            _chords()
            _pic("moy")
        _beats()
        with ui.split("row", sizes="46 46 46 1* 1*", gap=4, pad=0):
            _instruments()
            _toggles()


def _music_tall():
    with ui.split("col", sizes=(54, 122, 52, 54, "1*"), gap=6, pad=4):
        with ui.split("row", sizes="1* 1* 1* 1* 88", gap=6, pad=0):
            _chords()
        _beats()
        with ui.split("row", sizes=(1, 1, 1), gap=6, pad=0):
            _instruments()
        with ui.split("row", sizes=(1, 1), gap=6, pad=0):
            _toggles()
        ui.label("")


def _full_song():
    """A song the full Music editor made: the way to it."""
    with ui.split("col", sizes=("1*", 96, 40, "1*"), gap=4, pad=8):
        ui.label("")
        _do("tab_full music")
        ui.label("This song is the full Music editor's", align="center")
        ui.label("")


def _music():
    ui.switch("foreign", {True: _full_song, False: lambda: ui.switch("tall", {False: _music_wide, True: _music_tall})})


def _recorder():
    """The Sounds picker's recorder: record or stop, the take as it comes in,
    then hear it, keep it or take it again."""
    with ui.split("col", sizes=("1*", 52), gap=6, pad=6):
        with ui.split("{tall?col:row}", sizes=("2*", "3*"), gap=8, pad=0):
            _do("rgo")
            ui.canvas("take", lambda cv, x, y, w, h: _env().draw_take(cv, x, y, w, h), ground="panel", reads=["big"])
        with ui.split("row", sizes=(1, 1, 1), gap=8, pad=0):
            for k in ("rhear", "rkeep", "ragain"):
                _do(k)


def _paint():
    ui.switch("tall", {False: lambda: ui.switch("picture", {False: _paint_wide, True: _picture_wide}),
                       True: lambda: ui.switch("picture", {False: _paint_tall, True: _picture_tall})})


def _soon():
    ui.label("")


def _tabs_foot():
    with ui.split("row", sizes=(1, 1, 1, 1), gap=4, pad=3, shown="tall"):
        _tab_buttons()


def build():
    with ui.page("Junior"):
        with ui.split("col", sizes="{frame}", gap=0, pad=0):
            ui.switch("tall", {False: _bar, True: _bar_tall})
            ui.switch("view", {"rules": _rules, "pick": _picker, "more": _sheet, "ask": _ask,
                               "paint": _paint, "map": _map, "music": _music, "rec": _recorder})
            ui.canvas("say", _draw_say, ground="panel", reads=["say"], pointer="say_press", shown="says")
            ui.canvas("keys", _draw_keys, ground="panel", reads=["hints"], shown="keyed")
            _tabs_foot()


class Small(PageHost, Layer):
    """Junior's surface on a handheld, the whole screen's: a content layer
    (runtime/shell/layers.py), drawn with no bar over it."""

    id = "junior"
    desk = pane = False             # its own layout: the canvas, no bar, one unit
    BAR = None
    CLOCK = False
    GROUND = "panel"                # the big page's
    OWN_GROUND = True
    tall = False
    cx = cy = 0

    def __init__(self, ws, names):
        PageHost.__init__(self, ws, names, "junior", build,
                          _ui.kept_host(ws.kept_hosts, "editor_junior", "editor_junior", self))
        self.layout = self
        self.junior = None
        self.sheet_ = None          # the sheet over the page: "more", "grow" or None
        self.group = 0              # the open picker's group
        self._n = 0                 # and how many it has
        self._pick = None           # the picker that group is of
        self._targets = []          # what each card of the open picker takes
        self._at = {}               # strip id -> the tile the keys are on
        self._on = None             # the strip they are on
        self._press = None          # (strip id, x, y, the pan then, sliding) of a finger on one
        self._says = self._said = None      # Moy's banner, and as last drawn
        self._asked = False         # Moy asked for by a key, till the next one
        self._saying = None         # the one a finger went down on
        self._beat = [0, 0]         # the keys' beat: (its chord's row or its drum's, which)
        self.near = False           # the Map's cells larger
        self._akey = None           # (target, when): A down on the tray's stamp
        self._shut = None           # the banner a tap closed, as `Junior.says` has it
        self._sigs = {}             # picture key -> what it was drawn of
        self._owed = []             # the pictures the next sync puts
        self._puts = 0              # and how many ever were
        self._drawn = {}            # picture key -> the size it was last drawn at
        self._hand = None           # the target the hint's hand is on
        self._synced = None         # where the page stood at the last _sync
        self._ahead = False         # that _sync was the coming frame's (`ahead`)
        self._pressed_at = 0        # the edits `ahead` last let the press's pass go with
        self._ver = 0
        self._tried = 0             # the edits the last Play had
        self._due_focus = None      # the stop the page just made starts on
        self._big = None
        self._kept_of = None        # the tab whose strips are kept
        self._tapped = False        # this frame is a tab's first: its strips are the next one's
        self._kept = {}             # strip id -> [its picture, what of, its number]
        self._ids = []              # the rows' strips, in order
        self._bare = []             # this frame's strips without a picture: (clip, rect, id)
        self._sizes = {}            # `_size_key` -> the size
        self._rowed = [80, 44, False]       # the first strip's top, their height, the row over them has a switch
        self._ss = None             # the page's strips as last read (`_strips`)
        self._sp = None             # ...and Junior's pages (`_pages`)
        self._out = None            # where a press on no stop went down: outside the sheet
        self.relayout(ws.sys_canvas.w, ws.sys_canvas.h)

    def relayout(self, w, h, fs=1, cs=1):
        self.cw, self.ch = w, h
        self._drawn = {}
        self.tall = h > w
        self.T = 42 if self.tall else 36        # a rule's tile

    # -- as the desk Editor's Junior (`EditorApp.junior_host`) -----------------------

    def junior_view(self):
        j = self.junior
        if j is None:
            j = self.junior = J.Junior(self.ws, None)
        return j

    def junior_hush(self):
        """Junior quiet, its glass another's: the strips' pictures go back."""
        self.junior.hush()
        self._synced = None
        self._drop_all()

    def junior_shown(self, on):
        self.sheet_ = None
        if not on:
            self.junior = None
            self._at = {}

    # -- the page's state --------------------------------------------------------------

    def draw(self, dt):
        """The page, then the pictures it asked for and has not got: the next
        frame shows them."""
        PageHost.draw(self, dt)
        if self.junior is not None and self._pictures():    # None: a button of the page left
            self.ws.request_frame()

    def _pictures(self):
        """The pictures owed drawn, as many as PIC_MS holds: whether any was."""
        pg = self.page
        if not pg.idle_owed:
            return False
        t = _ticks_ms()
        while pg.idle_owed and _ticks_diff(_ticks_ms(), t) < PIC_MS:
            pg.idle_step()
        return True

    def _put(self, key, sig, fn, on=False, ground=None):
        """Picture `key`, drawn by `fn(cv, w, h)` on a button's plate,
        chosen where `on`, or on the ink `ground`, put again where `sig`,
        what it shows, moved."""
        sig = (self._look, sig, on)
        if self._sigs.get(key) != sig:
            self._sigs[key] = sig

            def draw(w, h):
                self._drawn[key] = w, h
                lay = self.ws.sys_canvas.new_layer(w, h)
                fill, edge, _i = self.junior.plate(on)
                # a line of its own where the theme's buttons have none (Blocks)
                bare = self.ws.look.live.look[0]["buttons.normal.border.w"] == 0
                lay.rect(0, 0, w, h, ground if ground is not None else self.junior.th[self.GROUND] if bare else fill)
                if ground is None and (on or bare):
                    lay.rrect(0, 0, w, h, _ui.corner(6), fill, edge, 2 if on else 1)
                fn(lay, w, h)
                return lay
            self._owed.append((key, draw))
            self._puts += 1

    def synced(self, vals):
        """The page's `sync`: its states as `vals` after the count of
        its pictures, the owed ones put."""
        for key, fn in self._owed:
            ui.pictures.put(key, render=fn)
            if key in self._drawn:          # on the page: before the page is painted
                self.page.pics.peek("own:" + key, *self._drawn[key])
        self._owed = []
        for k, v in vals[1:]:
            if k in ("tiles", "strips"):
                v = [dict(r) for r in v]
                setattr(s, k, v)
            elif getattr(s, k) != v:
                setattr(s, k, v)

    def _edited(self):
        """Whether the page has yet to show an edit."""
        return self._synced is not None and self.junior is not None and self._synced[4] != self.junior.edits

    def ahead(self):
        """An edit's work before the frame that paints it, a pass each: the
        press that made it, a collection the next would meet, and its `_sync`,
        which draws the strips it moved. Whether this pass was one."""
        if not self._edited():
            return False
        if self._pressed_at != self.junior.edits:
            self._pressed_at = self.junior.edits
            return True
        if self.ws.heap_spent():
            return True
        self._sync()
        self._ahead = True
        return True

    def _settle(self):
        """A press before the frame an edit owes: the page is placed first,
        so the press meets what the edit left."""
        if self._ahead or self._edited():
            self.draw(0)

    def _behind(self):
        return self.junior is None or self._synced != self._stands()

    def _stands(self):
        j = self.junior
        return j.pick, self.sheet_, j.tab, j.level, j.edits, j.keys and self.page.focus_key

    def _sync(self):
        ahead, self._ahead = self._ahead, False
        if ahead and not self._behind():
            return
        ws = self.ws
        j = self.junior_view()
        self._synced = self._stands()
        th = ws.theme_colors
        j._targets = []
        self._ss = self._sp = None
        j.look(ws.sys_canvas, th)
        self._look = (ws.look.look_gen, _ui.hint_kind(), j.words)
        can_u, can_r = j.can_undo(), j.can_undo(True)
        p = j.pick
        view = "more" if self.sheet_ == "more" else "ask" if self.sheet_ or p is not None and p["kind"] == "delete" \
            else "pick" if p is not None else j.tab
        if view == "pick" and p["kind"] == "snd" and j.musicview().recorder is not None:
            view = "rec"
        self._hand = self._hinted()
        self._tapped = j.tab != self._kept_of and self._kept_of is not None
        if j.tab != self._kept_of:
            self._kept_of = j.tab
            self._drop_all()
        self._buttons(j, th, can_u, can_r)
        says = j.says() if self.sheet_ is None and p is None else None
        stop = says is not None and says[0] == "unsaved"
        if j.words and view == "music" and self.layout.ch < SONG_MIN and not stop:
            says = None                 # it waits: with its words the beats had no room
        self._says = says if says != self._shut else None
        up = self._says is not None and j.tab != "map"
        keyed = j.keys and (self.tall or not (up if view == "music" else view == "map" and self._map_says(j)))
        frame = "%s 1*%s%s%s" % ("44" if self.tall else "38", " %d" % (SAY_H + (SAID_H if j.words and not stop else 0)) if up else "",
                                 " %d" % KEYS_H if keyed else "", " 50" if self.tall else "")
        self._ver += self._says != self._said or self._says is not None and says[0] in ("free", "card", "asked")
        self._said = self._says
        vals = [self._puts, ("frame", frame), ("says", up), ("say", self._ver), ("keyed", keyed), ("hints", self._look[0]),
                ("view", view), ("tab", j.tab), ("tall", self.tall), ("can_undo", can_u), ("can_redo", can_r),
                ("words", j.words)]
        if view == "rules":
            vals += self._rules_vals(j)
        elif view == "paint":
            vals += self._paint_vals(j)
        elif view == "map":
            vals += self._map_vals(j)
        elif view == "music":
            vals += self._music_vals(j)
        elif view == "rec":
            vals += self._rec_vals(j)
        elif view == "pick":
            vals += self._sheet_vals(j, p) if p["kind"] in ("pics", "move", "levels") else self._pick_vals(j, p)
        elif view == "ask":
            self._put("ask_yes", p is None, self._art_of("trash", th["danger"]) if p is not None else
                      self._sign_of("check", th["ink"]))
            self._put("ask_no", 0, self._sign_of("close", th["ink"]))
            vals.append(("big", self._ver))
        self.push(vals)
        self._pictures()
        if self._due_focus is not None:
            key, self._due_focus = self._due_focus, None
            self.run("focus_to", key)

    def _hinted(self):
        """The target the hint's hand is on: the furthest step of its path
        among what the page shows."""
        j = self.junior
        ts = [("tab", k) for k in TABS if k != j.tab] + [("undo", False)]
        p = j.pick
        if p is not None and p["kind"] in ("pics", "move", "levels", "delete"):
            ts += self._targets + [("drawer", "things")]
        elif p is not None:
            ts += self._choices(j, p)[0]
        elif j.tab in ("paint", "map"):
            v = j._drawers()
            ts += [("grid",), ("drawer", "things"), ("level", -1)]
            if j.tab == "map" or self.tall:
                ts += self._stamps(j, v)
        elif j.tab == "rules":
            pg = j._page()
            ts += [("page", k) for k, _t in self._pages()] + [("solid", pg)]
            for i, st in enumerate(self._strips()):
                ts += j._stops(j.program(), st, i)
            ts.append(("rule", -1, -1))
        got = j.hints.pointed([(t, t) for t in ts])
        if got is None and p is None and j.hints.step_tab() is None and j.edits != self._tried \
                and j.level not in j.hints.stars() and j.hints.target(j.level):
            return ("play",)            # the level's fix is in: try it
        return got[0] if got is not None else None

    def _buttons(self, j, th, can_u, can_r):
        """The bar's and the sheet's pictures."""
        hand = self._hand

        def pic(name, live=True):
            def draw(cv, w, h):
                j.pic(cv, name, (0, 0, w, h), th["ink"] if live else th["ink_dim"])
            return draw

        def handed(fn, t):
            def draw(cv, w, h):
                fn(cv, w, h)
                if hand == t:
                    self._point(cv, (0, 0, w, h))
            return draw

        for k in TABS:
            self._put("tab_" + k, hand == ("tab", k),
                      handed(pic(J._PIC_OF[k]), ("tab", k)), k == j.tab)
        self._put("undo", (can_u, hand == ("undo", False)), handed(pic("undo", can_u), ("undo", False)))
        self._put("redo", can_r, pic("redo", can_r))
        self._put("home", 0, lambda cv, w, h: self._art(cv, "leave", w, h, th["ink"]))
        self._put("grow", 0, lambda cv, w, h: j._sprout(cv, (0, 0, w, h), 6))
        self._put("play", hand == ("play",), handed(self._draw_play, ("play",)))
        self._put("more", 0, self._draw_dots)
        self._put("aa", j.words, lambda cv, w, h: _big_text(
            cv, "Aa", w // 2 - 32, h // 2 - 16, 4, j.plate(j.words)[2]), j.words)
        self._put("moy", (j._hinted(), j.hints.mark), self._draw_moy)

    def _draw_play(self, cv, w, h):
        fill, edge, ink = self.junior.tint(W.PLAY)
        cv.rrect(0, 0, w, h, _ui.corner(6), fill, edge, 2)
        d = min(24, h // 3)
        x = w // 2 - d // 2
        cv.tri(x, h // 2 - d, x, h // 2 + d, x + d + d // 2, h // 2, ink)

    def _draw_dots(self, cv, w, h):
        for k in (-7, 0, 7):
            cv.circ(w // 2 + k, h // 2, 2, self.junior.th["ink"])

    def _draw_moy(self, cv, w, h):
        j = self.junior
        th = j.th
        S = min(24, h)
        x = max(0, (w - S - 19) // 2)
        _icons.moy(cv, (x, (h - S) // 2, S, S), self.ws.icon_spec())
        j._ask(cv, (x + S + 4, (h - 21) // 2, 15, 21), th["value"] if j._hinted() else th["ink"], 3)

    def _draw_bin(self, cv, w, h):
        """The open picker's bin; a trigger's shows the rule it takes."""
        j = self.junior
        whole = j.bin_of() == 2
        j.pic(cv, "trash", (w - 36 if whole else 0, 0, 36 if whole else w, h), j.th["danger"])
        if whole:
            i = j.pick["strip"]
            st = self._strips()[i]
            x, d = 2, min(h, 28)
            for n, (t, _w) in enumerate(self._row_of(j, "r%d" % i)):
                if t[0] == "add" or x + d > w - 40:
                    break
                self._tile(cv, j, t, (x, (h - d) // 2, d, d), st)
                if n == 0:
                    j.mark(cv, "then", (x + d, (h - 24) // 2, 24, 24), j.th["ink_dim"])
                x += d + (24 if n == 0 else 4)

    # -- the strips: Junior's tiles in a row ------------------------------------------

    def _rules_vals(self, j):
        pg = j._page()
        self._column(j)
        k = j.kinds()
        thing = pg != R.LEVEL and pg != j.hero() and k.tile_of(pg) is not None
        if thing:
            on = k.solid(pg)
            def solid(cv, w, h):
                j.solid_pic(cv, pg, (w - 16) // 2, 8, 2, on)
                if self._hand == ("solid", pg):
                    self._point(cv, (0, 0, w, h))

            self._put("solid", (pg, on, self._hand == ("solid", pg)), solid, ground=j.th[self.GROUND])
        ids = ["r%d" % i for i in range(len(self._strips()))] + ["new"]
        if pg == R.LEVEL:
            ids.insert(0, "count")
        who = "1* " + ("66 " if thing else "") + ("" if self.tall else "54")
        h = self._rowed[1] = self.T + 8 + (14 if j.words else 0) + (8 if self.tall else 0)
        self._rowed[2] = thing
        return [("who", self._keep("who")), ("who_w", who), ("strip_h", h), ("solid", thing),
                ("solid_on", thing and k.solid(pg)), ("strips", self._keep_rows(ids))]

    def _column(self, j):
        """The keys come to another strip on its tile nearest across from the
        one they left."""
        rid, was = self._focus(), self._on
        self._on = rid
        if rid is None or was is None or rid == was:
            return
        old, new = [self._laid(j, k, self._width(k))[0] for k in (was, rid)]
        if old and new:
            _t, x, w = old[min(self._at.get(was, 0), len(old) - 1)]
            x += w // 2
            self._at[rid] = min(range(len(new)), key=lambda k: max(new[k][1] - x, x - new[k][1] - new[k][2], 0))

    def _strips(self):
        """The page's strips, read once a frame and after each edit."""
        if self._ss is None:
            self._ss = self.junior.strips()
        return self._ss

    def _pages(self):
        """`Junior.shown_pages`, read as often."""
        if self._sp is None:
            self._sp = self.junior.shown_pages()
        return self._sp

    def _focus(self):
        """The strip the keys are on, by id, or None."""
        pg = self.page
        key = pg._focus_key() if pg is not None and self.junior.keys else ""
        return key.split("/")[0] if key in ("who", "tray") or key.endswith("/strip") else None

    def _row_of(self, j, rid):
        """Strip `rid`'s stops: [(target, its width)]."""
        if rid == "who":
            return [(("page", k), self.T) for k, _t in self._pages()]
        if rid == "new":
            return [(("rule", -1, -1), 0)]                      # the strip's own width
        if rid == "count":
            out = []
            for c in R.counters(j.program()):
                out += [(("counter", c["p"]["var"]), self.T), (("chow", c["p"]["var"]), 56)]
            return out + [(("cnew",), self.T)]
        if rid == "tray":
            v = j._drawers()
            row = [] if self.tall and v.TAB == "map" else [(("pics",), self.T + 12)]
            row += [(t, self.T) for t in self._stamps(j, v)]
            return row + [(("new", v.drawer), self.T)] if j.kinds().room() else row
        i = int(rid[1:])
        ss = self._strips()
        return [(t, self.T) for t in j._stops(j.program(), ss[i], i)] if i < len(ss) else []

    def _laid(self, j, rid, w):
        """Strip `rid` laid out in `w`: its stops [(target, x, w)] as slid,
        and the ScrollRegion of those that slide (`Junior.slid`). A rule's
        trigger stands and its actions slide past it."""
        row = self._row_of(j, rid)
        if rid == "new":
            return [(row[0][0], 2 * GAP, w - 4 * GAP)], j.slid(rid, (2 * GAP, 0, w - 4 * GAP, self.T), 0)
        rule = rid[0] == "r" or rid == "tray" and row and row[0][0] == ("pics",)     # its first tile stands
        words = self._worded(rid)
        g = 28 if words else GAP
        x = 0 if rid == "who" else 16 if words else 2 * GAP
        out = []
        x0 = x
        end = w - (0 if rid == "who" else 2 * GAP)
        if rule and row:
            t, tw = row[0]
            out.append((t, x, tw))
            x0 = x = x + tw + (8 if rid == "tray" else 28 if words else 24)
            row = row[1:]
        starts = [0]                    # where a slid row may rest: on whole tiles
        for _t, tw in row:
            starts.append(starts[-1] + tw + g)
        over = starts[-1] - g - (end - x0)
        most = min([v for v in starts if v >= over]) if over > 0 else 0
        sv = j.slid(self._key(j, rid), (x0, 0, end - x0, self.T), most + end - x0)
        if self._press is None or self._press[0] != rid:
            sv.offset = min(starts, key=lambda v: abs(v - sv.offset))
        x -= sv.offset
        for t, tw in row:
            out.append((t, x, tw))
            x += tw + g
        return out, sv

    def _worded(self, rid):
        """Whether strip `rid`'s tiles say their words (Aa): a rule's do, a
        page's row and a tray are one tile high."""
        return self.junior.words and rid not in ("who", "tray")

    @staticmethod
    def _key(j, rid):
        """Strip `rid`'s place among Junior's slid rows: a rule's by its page."""
        return (j._page(), int(rid[1:])) if rid[0] == "r" else rid

    # A strip is drawn into a picture of its own by the page's `_sync`, where
    # what it shows moved, and its canvas copies that: a scroll draws no tile,
    # and a tile's drawing never stands on the tree's own calls (the VM's
    # stack). A strip whose picture the ledger refused or dropped is drawn
    # once the tree has returned (`painted`). A strip the glass shows before
    # its sync is empty a frame.

    def _keep(self, rid):
        """Strip `rid`'s picture as it now looks; its number, which moves
        with it."""
        j = self.junior
        size = self._size_of(rid)
        if size is None:
            return 0
        kept = self._kept.get(rid)
        if kept is not None and (kept[0].w, kept[0].h) != size:
            self._drop(rid)
            kept = None
        if kept is None or not kept[0].live:
            lay = self.ws.sys_canvas.new_cache(size[0], size[1], _mem.RETAINED)
            if kept is None:
                kept = self._kept[rid] = [lay, None, 0]
            elif lay.live:
                kept[0], kept[1] = lay, None
        shows = self._shows(j, rid)
        if kept[1] != shows:
            lay = kept[0]
            if lay.live:
                lay.clip()
                lay.rect(0, 0, size[0], size[1], j.th[self.GROUND])
                self._draw_row(lay, 0, 0, size[0], size[1], rid)
            sv = j._pans.get(self._key(j, rid))
            kept[1] = shows[:-1] + (sv and sv.offset,)      # its slide as the draw settled it
            self._ver += 1
            kept[2] = self._ver
        return kept[2]

    def _shows(self, j, rid):
        """What strip `rid`'s picture is of."""
        sv = j._pans.get(self._key(j, rid))
        v = j._drawers() if rid == "tray" else None
        of = json.dumps(self._strips()[int(rid[1:])].stmt) if rid[0] == "r" else \
            self._pages() if rid == "who" else rid == "tray" and j.edits
        hand = self._hand
        if hand is not None and not any([t == hand for t, _w in self._row_of(j, rid)]):
            hand = None
        return (self._look, j._page(), j.looks, of, hand,
                self._at.get(rid, 0) if self._focus() == rid else -1,
                v and (v.TAB, v.drawer, self._pictured(v), j.tab == "paint" and v.drawing), sv and sv.offset)

    def _size_key(self, rid):
        return self.junior.tab if rid == "tray" else self._rowed[2]     # a tab's tray; whether a switch stands by it

    def _size_of(self, rid):
        """Strip `rid`'s size: a row's, else as its canvas had it last."""
        if rid not in ("who", "tray"):
            return self.cw, self._rowed[1]
        return self._sizes.get(self._size_key(rid))

    def _drop(self, rid):
        self._kept.pop(rid)[0].release()

    def _drop_all(self):
        for rid in list(self._kept):
            self._drop(rid)

    def _keep_rows(self, ids):
        """The strips `ids` under each other as rows of the page: those on
        the glass's height pictured, the rest's pictures given back."""
        y0, h, _solid = self._rowed
        self._ids = ids
        near = [rid for i, rid in enumerate(ids) if -h < y0 + i * (h + 2) < self.ch]
        for rid in list(self._kept):
            if rid not in near and rid != "who":
                self._drop(rid)
        if self._tapped:
            near = ()
            self.ws.request_frame()
        return [(("id", rid), ("ver", self._keep(rid) if rid in near else 0)) for rid in ids]

    def draw_strip(self, cv, x, y, w, h, rid, _ver):
        """Strip `rid`'s picture in its canvas's rect (a frame's own clip in
        force)."""
        if rid in ("who", "tray"):
            self._sizes[self._size_key(rid)] = (w, h)
        else:
            self._rowed[0] = y - self._ids.index(rid) * (h + 2)
        kept = self._kept.get(rid)
        if kept is None or (kept[0].w, kept[0].h) != (w, h):
            self._synced = None                 # the next frame has it
            return
        cx, cy = cv._clip_x0 - cv._ox, cv._clip_y0 - cv._oy
        cw, ch = cv._clip_x1 - cv._clip_x0, cv._clip_y1 - cv._clip_y0
        if kept[0].live:
            cv.blit_strip_rect(kept[0], x, y, cx, cy, cw, ch)
        else:
            self._bare.append((cx, cy, cw, ch, x, y, w, h, rid))

    def painted(self, cv):
        """The strips without a picture, each in the clip its canvas had, and
        the list's fade over the one its foot cuts."""
        if self._bare:
            was = cv._clip_x0 - cv._ox, cv._clip_y0 - cv._oy, cv._clip_x1 - cv._clip_x0, cv._clip_y1 - cv._clip_y0
            for cx, cy, cw, ch, x, y, w, h, rid in self._bare:
                cv.clip(cx, cy, cw, ch)
                self._draw_row(cv, x, y, w, h, rid)
                if y + h > cy + ch and rid not in ("who", "tray"):
                    _ui.fade(cv, (x + GAP, cy + ch - 10, w - 2 * GAP, 10), self.junior.th[self.GROUND])
            del self._bare[:]
            cv.clip(*was)

    def _draw_row(self, cv, x, y, w, h, rid):
        """Strip `rid` drawn in a rect of `cv`."""
        j = self.junior
        th = j.th
        row, sv = self._laid(j, rid, w)
        x0, most = sv.view[0], sv.content > sv.view[2]
        if not row:
            return
        who = rid == "who"
        words = self._worded(rid)
        top = y + ((h - self.T) // 2 if who else 0)
        if not who:
            hh = h - 2
            if rid == "new":
                j._dashed(cv, (x + GAP, y, w - 2 * GAP, hh), th["border"], 1)
            else:
                cv.rrect(x + GAP, y, w - 2 * GAP, hh, _ui.corner(8), th["surface"], th["border"], 1)
            top = y + (hh - self.T - (WORD_H if words else 0)) // 2
        at = min(self._at.get(rid, 0), len(row) - 1) if self._focus() == rid else -1
        st = None
        if rid[0] == "r":
            st = self._strips()[int(rid[1:])]
            j.mark(cv, "then", (x + row[0][1] + self.T + (2 if j.words else 0), top + (self.T - 24) // 2, 24, 24), th["ink_dim"])
        pin = st is not None or row[0][0] == ("pics",)
        ring = None
        g = 12 if words else 2              # a word is wider than its tile
        clip = (cv._clip_x0 - cv._ox, cv._clip_y0 - cv._oy,
                cv._clip_x1 - cv._clip_x0, cv._clip_y1 - cv._clip_y0)
        for n, (t, tx, tw) in enumerate(row):
            r = (x + tx, top, tw, self.T)
            if tx + tw <= x0 and (n or not pin) or tx >= w:
                continue
            if most and (n or not pin):
                cv.clip(x + x0 - g, clip[1], w - x0 - 2 * GAP + g + 2, clip[3])
            self._tile(cv, j, t, r, st)
            if t == self._hand:
                self._point(cv, r if t[0] != "rule" else (r[0] + 60, r[1], 40, r[3]))
            if n == at:
                ring = r
            if most:
                cv.clip(*clip)
        if most:
            j.slid_bar(cv, th, sv, x, y + h - 4, 1)
        if ring is not None:
            _ui.focus(cv, th, ring, "cell", _ui.corner(8), ring=True)

    def _tile(self, cv, j, t, r, st):
        """Target `t`'s tile in `r`, of strip `st`."""
        th = j.th
        k = t[0]
        x, y, w, h = r
        if k in ("pic", "stamp", "pics"):
            v = j._drawers()
            on = k != "pics" and t[1] == self._pictured(v)
            f = j.plate(on)[0]
            cv.rrect(x, y, w, h, _ui.corner(8), f, th["value"] if on else th["border"], 1)
            if k == "pics":
                j.kinds().tab_look(cv, th, v.drawer, (x, y, w - 10, h))
                for q in range(4):
                    cv.rect(x + w - 11 + q, y + h // 2 - 2 + q, 8 - 2 * q, 1, th["ink"])
            else:
                j.kinds().look(cv, th, t[1], r, f)
        elif k == "page":
            on = t[1] == j._page()
            cv.rrect(x, y, w, h, _ui.corner(8), j.plate(on)[0],
                     j.plate(on)[1], 2 if on else 1)
            if on:
                cv.rrect(x + 4, y + 4, w - 8, h - 8, _ui.corner(5), th["surface"])
            if t[1] == R.LEVEL:
                j.mark(cv, "level", r, th["ink"])
            else:
                j._sprite(cv, t[1], x + (w - 24) // 2, y + (h - 24) // 2, 3)
                if not j.kinds().placed(t[1]):
                    j._dashed(cv, (x + 3, y + 3, w - 6, h - 6), th["ink"], 1)
        elif k == "new":
            j.stop(cv, th, ("add",), r, 1)
        elif k == "rule":
            f, e, _i = j.tint(R.WHEN)
            j.small(cv, "plus", (x + 8, y, 20, h), th["ink_dim"], 1)
            cv.rrect(x + 34, y + h // 2 - 9, 18, 18, _ui.corner(4), f, e, 1)
            j.mark(cv, "then", (x + 54, y + (h - 24) // 2, 24, 24), th["ink_dim"])
        else:
            j.stop(cv, th, t, r, 1, st)

    def _art(self, cv, name, w, h, ink):
        """Junior's picture `name`, in the middle of a (w, h), at 48 px where it holds that."""
        j = self.junior
        th = j.th
        d = 48 if min(w, h) >= 48 else 24
        j.pics.roles(th, th["border"], th["surface"], ink)
        j.pics.draw(j, cv, name, (w - d) // 2, (h - d) // 2, d)

    def _point(self, cv, r):
        """The hint's hand on what stands in `r`, at its right foot."""
        j = self.junior
        th = j.th
        j.pics.roles(th, th["border"], th["surface"], th["value"])
        j.pics.draw(j, cv, "hand", r[0] + max(r[2] // 2 - 4, r[2] - 22), r[1] + max(r[3] // 2 - 4, r[3] - 26), 24)

    def strip_keys(self, i, rid):
        """Left and right walk strip `rid`'s tiles, A takes one."""
        j = self.junior
        self._column(j)
        row, _sv = self._laid(j, rid, self._width(rid))
        if not row:
            return False
        at = min(self._at.get(rid, 0), len(row) - 1)
        d = i.pressed("right") - i.pressed("left")
        if d:
            to = max(0, min(len(row) - 1, at + d))
            if to == at:
                return False            # past its end: on to what stands beside it
            self._at[rid] = to
            self._seen(j, rid)
            self.ws.mark_dirty()
            return True
        if i.pressed("a") or i.pressed("run"):
            t = row[at][0]
            if self._moves(t):
                self._akey = (t, _ticks_ms())
            else:
                self.take(t)
            return True
        return False

    @staticmethod
    def _moves(t):
        """Whether target `t` is a stamp a hold moves to another drawer."""
        return t[0] in ("pic", "stamp") and t[1] not in K.STAYS

    def _held_on(self):
        """A stamp held (`_akey`): long enough, the drawers it can move to."""
        t, at = self._akey
        self.ws.request_frame()
        if _ticks_diff(_ticks_ms(), at) >= J.HOLD_MS:
            self._akey = self._press = None
            self.junior._home = t
            self.junior.pick = {"kind": "move", "key": t[1], "strip": -1, "tile": -1}
            self.ws.mark_dirty()

    def _seen(self, j, rid):
        """Strip `rid` slid to show the tile the keys are on."""
        row, sv = self._laid(j, rid, self._width(rid))
        x0 = sv.view[0]
        at = min(self._at.get(rid, 0), len(row) - 1)
        if at > 0 or row[0][1] >= x0:
            was = sv.offset
            sv.scroll_to_show(row[at][1] - x0 + was, row[at][2])
            rests = [v[1] - x0 + was for v in row]          # on by whole tiles until it shows
            sv.offset = min([v for v in rests if v >= sv.offset] or [sv.offset])

    def _width(self, rid):
        r = self.rect_of(rid) if rid in ("who", "tray") else None
        return r[2] if r is not None else self.cw

    def strip_press(self, ev, rid=None):
        """A finger on a strip: a tap takes its tile, a drag along it slides
        it, a drag down or up is the list's (`CEngine.give_press`)."""
        rid = rid or ev.row.id
        if ev.kind == "down":
            self._press = [rid, ev.x, ev.y, ev.x, False]
            t = self._under(rid, ev.x)
            if t is not None and self._moves(t[1]):
                self._akey = (t[1], _ticks_ms())
            return
        p = self._press
        if p is None:
            return
        dx, dy = ev.x - p[1], ev.y - p[2]
        if ev.kind == "drag":
            if not p[4] and max(abs(dx), abs(dy)) >= J.DRAG:
                if abs(dy) > abs(dx) and rid not in ("who", "tray"):
                    self._press = None
                    self.page.give_press()
                    return
                p[4] = True
                self._akey = None
            if p[4]:
                self._laid(self.junior, rid, self._width(rid))[1].scroll_by(p[3] - ev.x)
                p[3] = ev.x
                self.ws.mark_dirty()
            return
        t = self._under(p[0], ev.x)
        self._press = self._akey = None
        self.ws.mark_dirty()
        if t is not None and not p[4] and ev.kind == "up":
            self._at[p[0]] = t[0]
            self.take(t[1])

    def _under(self, rid, px):
        """(its number, the target) of strip `rid`'s tile at `px` in it, or None."""
        for n, (t, x, w) in enumerate(self._laid(self.junior, rid, self._width(rid))[0]):
            if x - GAP // 2 <= px < x + w + GAP // 2:
                return n, t
        return None

    # -- the picker --------------------------------------------------------------------

    def _choices(self, j, p):
        """The open picker's targets, and each one's group (a key's kind), or
        None for a picker of one page."""
        kind = p["kind"]
        if kind in ("num", "cnum"):
            return [("num", v) for v in range(p["lo"], p["hi"] + 1)], None
        if kind == "cpic":
            return [("cpicked", t) for t in j.counter_pictures()], None
        if kind == "snd":
            m = j.musicview()
            return [("ready", k) for k in range(len(Mu.READY))] + [("clip", i) for i in m.clips()], None
        keys = j.legal()
        of = _when_group if j.picks_trigger() else _act_group
        return [("pick", k) for k in keys], [of(k) for k in keys]

    def _pick_vals(self, j, p):
        ts, of = self._choices(j, p)
        cur = self._current(j, p)
        groups = []
        for g in of or ():
            if g not in groups:
                groups.append(g)
        groups.sort()
        opened = p is not self._pick
        at = None
        if opened:                          # a picker just opened: on the hinted tile, else its own
            self._pick = p
            at = self._hand if self._hand in ts else cur
            self.group = groups.index(of[ts.index(at)]) if of and at in ts else 0
        n = self._n = len(groups) if len(groups) > 1 else 0
        if n:
            for k, g in enumerate(groups):
                t = ts[of.index(g)]
                self._put("group%d" % k, (t, k == self.group, j._page(), j.edits), self._group_face(j, t, k == self.group), k == self.group)
            ts = [t for t, g in zip(ts, of) if g == groups[self.group]]
        self._targets = ts
        if opened:
            self._due_focus = "p%d/take" % (ts.index(at) if at in ts else 0)
        num = p["kind"] in ("num", "cnum")
        big = p["kind"] == "snd"
        if j.bin_of():
            self._put("bin", (j.bin_of(), j.edits, p["strip"]), self._draw_bin)
        if big:
            self._put("rec", 0, self._rec_face)
        cells = ("1* " if num or big else "1* " * n) + ("" if self.tall or not j.bin_of() else "126" if j.bin_of() == 2 else "46")
        return self._cards(j, ts, cur, n, cells, 6 if num else 4 if big or not self.tall else 3,
                           (72 if self.tall else 66) if num else 52 if big else 86 if self.tall else 62) \
            + [("num", num), ("has_rec", big), ("wide", False), ("has_new", False), ("has_bin", j.bin_of() > 0 and not self.tall),
               ("foot_bin", j.bin_of() > 0 and self.tall)]

    def _word(self, t):
        """Target `t`'s word on its card, a game button's by the key the
        input in use presses."""
        w = self.junior.word_of(t)
        if type(w) is not tuple:
            return w or ""
        b = w[0][-1]
        return (_ui.game_key(b, _ui.hint_kind()).upper() or touch_pad.letter(b)) + " " + w[1]

    def _cards(self, j, ts, cur, n, cells, cols, h):
        """A sheet's states: its cards, targets `ts` of which `cur` is lit,
        `cols` to a row and `h` tall, under a row of `cells`, `n` groups in it."""
        stars = j.hints.stars() if ts and ts[0][0] == "level" else ()
        for k, t in enumerate(ts):
            self._put("t%d" % k, (t, cur, t == self._hand, j._page(), j.edits, t[-1] in stars),
                      self._face(j, t, cur), ground=j.th[self.GROUND])
        words = j.words and ts and ts[0][0] not in ("num", "cpicked")
        p = j.pick
        big = (self._look, p["kind"], p.get("cur"), p.get("key"), j.level, j.edits)
        if big != self._big:                # what the head shows: a scroll moves none of it
            self._big = big
            self._ver += 1
        return [("g%d" % k, k < n) for k in range(GROUPS)] + [
            ("tiles", [(("id", "p%d" % k), ("word", self._word(t) if words else ""),
                        ("pic", ui.image.own("t%d" % k))) for k, t in enumerate(ts)]),
            ("group", self.group), ("head", cells != ""), ("head_w", cells or "1*"),
            ("fit", ("" if cells == "" else "58 " if self.tall else "38 ") + "1* 42"),
            ("big", self._ver), ("cols", cols), ("card_h", h)]

    def _sheet_vals(self, j, p):
        """The pictures of a drawer, each tab a group, + new and, on Paint,
        the bin beside them; or a stamp's drawers, its own lit; or the levels."""
        k = j.kinds()
        v = j._drawers()
        if p["kind"] == "move":
            was = k.kind_of(p["key"])
            self._targets = [("moveto", d) for d in K.DRAWERS]
            return self._cards(j, self._targets, ("moveto", was), 0, "1*", 3, 86) \
                + [("num", True), ("has_rec", False), ("wide", False), ("has_new", False), ("has_bin", False), ("foot_bin", False)]
        if p["kind"] == "levels":
            return self._levels_vals(j, p)
        if p is not self._pick:
            self._pick = p
            cur = self._pictured(v)
            v.drawer = k.kind_of(cur) if cur != K.ERASE else v.drawer
            self._due_focus = "p0/take"
            ts = self._stamps(j, v)
            if cur in [t[1] for t in ts]:
                self._due_focus = "p%d/take" % [t[1] for t in ts].index(cur)
        self._n = len(K.DRAWERS)
        self.group = K.DRAWERS.index(v.drawer)
        ts = self._targets = self._stamps(j, v)
        paint = j.tab == "paint"
        self._drawer_pics(j, "group", v.drawer)
        if paint:
            live = k.can_delete(v.pic)
            self._put("bin", live, self._art_of("trash", j.th["danger"] if live else j.th["ink_dim"]))
        self._new_pic(j)
        return self._cards(j, ts, (ts[0][0], self._pictured(v)) if ts else None, 3,
                           "1* 1* 1* 46" + (" 46" if paint else ""), 4, 66) \
            + [("num", False), ("has_rec", False), ("wide", False), ("has_new", True), ("has_bin", paint), ("foot_bin", False)]

    def _levels_vals(self, j, p):
        """The levels, the bin after the last, under the open one's width and
        the + of a new one."""
        m = j.mapview()
        n = m.count()
        ts = [("level", k) for k in range(n)] + ([("dropl",)] if m.can_drop(n - 1) else [])
        if p is not self._pick:
            self._pick = p
            self._due_focus = "p%d/take" % max(0, j.level)
        self._targets = ts
        self._n = 0
        wide = m.most() > 1
        for d, name in ((-1, "minus"), (1, "plus")):
            self._put("wide %d" % d, 0, self._sign_of(name, j.th["ink"]))
        self._new_pic(j, n < MAX_LEVELS, self._hand == ("level", -1))
        return self._cards(j, ts, ("level", j.level), 0, "40 1* 40 60" if wide else "1* 60", 3,
                           72 if self.tall else 62) \
            + [("num", True), ("has_rec", False), ("wide", wide), ("has_new", True), ("has_bin", False), ("foot_bin", False)]

    @staticmethod
    def _pictured(v):
        return v.pic if v.TAB == "paint" else v.stamp

    @staticmethod
    def _stamps(j, v):
        """Page `v`'s open drawer's stamps, as its targets."""
        paint = v.TAB == "paint"
        return [("pic" if paint else "stamp", key) for key in j.kinds().drawer(v.drawer, paint)]

    def _drawer_pics(self, j, name, on):
        """The three drawers' buttons, `name` and a number, `on` the open one."""
        gen = (j.edits, j.kinds().sky_ink())
        for n, d in enumerate(K.DRAWERS):
            def draw(cv, w, h, d=d):
                j.kinds().tab_look(cv, j.th, d, (0, 0, w, h))
                if d == on:
                    cv.rrect(0, 0, w, h, _ui.corner(4), None, j.th["value"], 3)
            self._put("%s%d" % (name, n), (d == on, gen), draw)

    def _new_pic(self, j, live=None, hand=False):
        live = j.kinds().room() if live is None else live

        def draw(cv, w, h):
            j._dashed(cv, (0, 0, w, h), j.th["border"], 1)
            j.mark(cv, "plus", (0, 0, w, h), j.th["ink"] if live else j.th["border"])
            if hand:
                self._point(cv, (0, 0, w, h))
        self._put("new", (live, hand), draw)

    @staticmethod
    def _sign_of(name, ink):
        return lambda cv, w, h: W.sign(cv, name, w, h, ink)

    def _art_of(self, name, ink):
        return lambda cv, w, h: self.junior.pic(cv, name, (0, 0, w, h), ink)

    def _current(self, j, p):
        """The open picker's tile as it stands, a target, or None."""
        if "cur" in p:
            if p["kind"] in ("num", "cnum"):
                return ("num", p["cur"])
            k = j.musicview().ready_of(p["cur"])
            return ("clip", p["cur"]) if k is None else ("ready", k)
        if p["kind"] != "tile":
            return None
        st = self._strips()[p["strip"]]
        return ("pick", st.when if p["tile"] < 0 else R.action_of(j.program(), st.acts[p["tile"]]))

    def _group_face(self, j, t, on):
        """A group's picture, its first tile's, its tint the whole button's
        (the tile drawn past its edges), a ring in it while it is open."""
        fn = self._face(j, t, None)

        def draw(cv, w, h):
            m = 12 if h < 36 else 10            # the tile's picture never larger than h
            fn(cv, w + 2 * m, h + 2 * m, -m)
            if on:
                cv.rrect(0, 0, w, h, _ui.corner(4), None, j.th["value"], 3)
        return draw

    def _face(self, j, t, cur):
        """The drawer of target `t`'s card, lit where it is `cur`."""
        hand = t == self._hand

        def draw(cv, w, h, g=0):
            th = j.th
            r = (g, g, w, h)
            k = t[0]
            if k == "level":
                self._level_face(cv, j, t[1], w, h, t == cur)
            elif k == "dropl":
                cv.rrect(0, 0, w, h, _ui.corner(8), th["surface_alt"], th["danger"], 2)
                j.pic(cv, "trash", r, th["danger"])
            elif k in ("pic", "stamp", "moveto"):
                f = j.plate(t == cur)[0]
                cv.rrect(0, 0, w, h, _ui.corner(8), f, th["value"] if t == cur else th["border"], 1)
                if k == "moveto":
                    j.kinds().tab_look(cv, th, t[1], r)
                else:
                    j.kinds().look(cv, th, t[1], r, f)
            else:
                j.card(cv, th, t, r, 1, t == cur)
            if hand:
                self._point(cv, (0, 0, w, h))
        return draw

    def draw_say(self, cv, x, y, w, h):
        """Moy's banner over the page's foot: Moy, and what its bubble shows."""
        j = self.junior
        if self._says is None:
            return
        cv.rrect(x + GAP, y, w - 2 * GAP, h - 2, _ui.corner(10), j.th["surface_alt"], j.th["value"], 2)
        _icons.moy(cv, (x + 10, y + 9, 24, 24), self.ws.icon_spec())
        j.strip = (x + 32, y, w - 40, h - 2)
        j.say(cv, j.th, self._says, 0, 0, 1)
        j.strip = None

    def say_press(self, ev):
        if ev.kind == "down":
            self._saying = self._says
        elif ev.kind == "up":
            self.shut(self._saying)

    def shut(self, says):
        """Banner `says`, as `Junior.says` has it, closed: a hint as the big
        bubble's x, any other until Moy says another."""
        self._shut = says
        if says is not None and says[0] == "hint":
            self.junior.hints.dismiss()
        self.junior.hints.card = False
        self.ws.mark_dirty()

    def draw_keys(self, cv, x, y, w, h):
        """The keys' strip, as the big Junior's (`_key_hints`)."""
        j = self.junior
        if j.tab == "music" and j.pick is None and self.sheet_ is None:
            _ui.hints(cv, j.th, (x, y, w, h), ("confirm", "Place", "back", "Tabs", "more", "Moy"), True, answer=False)
            return
        if j.tab in ("paint", "map") and j.pick is None and self.sheet_ is None:
            paint = j.tab == "paint"
            on = self._on_grid()
            do = ("Paint" if paint else "Stamp") if on else "Pick"
            to = ("Tools" if paint else "Tray") if on else "Picture" if paint else "Level"
            _ui.hints(cv, j.th, (x, y, w, h), ("confirm", do, "back", to, "more", "Moy"), True, answer=False)
            return
        items = ("confirm", "Pick", "back", "Close" if self.sheet_ or j.pick is not None else "Back", "more", "Moy")
        _ui.hints(cv, j.th, (x, y, w, h), items, True, answer=False)

    def draw_big(self, cv, x, y, w, h, _ver):
        """The number picker's head: the tile it sets and its number, big."""
        j = self.junior
        p = j.pick
        th = j.th
        if p is not None and p["kind"] == "levels":
            m = j.mapview()
            most = m.most()
            for k in range(most) if most > 1 else ():      # its screens, as many lit as it is wide
                cv.rrect(x + w // 2 - most * 11 + k * 22, y + h // 2 - 6, 18, 12, _ui.corner(3),
                         th["value"] if k < m.screens(j.level) else th["surface_alt"], th["border"], 1)
            return
        if p is not None and p["kind"] == "move":
            r = (x + w // 2 - 50, y, h, h)
            cv.rrect(r[0], r[1], h, h, _ui.corner(8), th["surface_alt"], th["border"], 1)
            j.kinds().look(cv, th, p["key"], r, th["surface_alt"])
            j.mark(cv, "then", (x + w // 2 + 10, y, h, h), th["ink_dim"])
            return
        if p is None or "hi" not in p:
            return
        t = ("counter", p["var"]) if p["kind"] == "cnum" else ("tile", p["strip"], p["tile"])
        d = min(self.T, h - 2)
        words, j.words = j.words, False     # one tile high: no room for its word
        self._tile(cv, j, t, (x + 2, y + 1, self.T, d), None if p["kind"] == "cnum" else self._strips()[p["strip"]])
        j.words = words
        fill, edge, ink = j.plate(True)
        cv.rrect(x + self.T + 8, y + 1, 56, d, _ui.corner(8), fill, edge, 1)
        text = str(p["cur"])
        _big_text(cv, text, x + self.T + 36 - 12 * len(text), y + 1 + (d - 24) // 2, 3, ink)

    def _level_face(self, cv, j, n, w, h, on):
        """Level `n`'s card: its page small, its number and its star."""
        m = j.mapview()
        fill, edge, ink = j.plate(on)
        cv.rrect(0, 0, w, h, _ui.corner(8), fill, edge, 1)
        lw, lh = m.cols(n), m.size()[1]
        c = max(1, min((w - 8) // lw, (h - 22) // lh))
        m.draw_small(cv, n, (w - lw * c) // 2, 4, c)
        _big_text(cv, str(n + 1), 6, h - 16, 2, ink)
        if j.hints.earns(n):
            j.star(cv, (w - 20, h - 18, 16, 16), n in j.hints.stars())

    def draw_ask(self, cv, x, y, w, h):
        """The question: Grow's, Junior's sprout, then the grown-ups' code;
        a picture's in use, it and how many stand on the levels."""
        j = self.junior
        th = j.th
        my = y + h // 2
        if j.pick is None:
            j._sprout(cv, (x + w // 4 - 32, my - 32, 64, 64), 6)
            j.mark(cv, "then", (x + w // 2 - 24, my - 24, 48, 48), th["ink_dim"])
            j.small(cv, "code", (x + w * 3 // 4 - 32, my - 32, 64, 64), th["ink"], 3)
            return
        n = j.pick["n"]
        r = (x + w // 2 - (60 if n else 32), my - 32, 64, 64)
        cv.rrect(r[0], r[1], 64, 64, _ui.corner(10), th["surface_alt"], th["border"], 1)
        j.kinds().look(cv, th, j.pick["key"], r, th["surface_alt"])
        if n:
            _big_text(cv, "x%d" % n, x + w // 2 + 16, my - 12, 3, th["ink"])

    # -- Paint ---------------------------------------------------------------------------

    def _paint_vals(self, j):
        pv = j.paintview()
        pe = pv.editor()
        th = j.th
        back = pv.pic == K.PICTURE
        on = {"pen": pv.tool == "pen", "fill": pv.tool == "fill", "erase": pv.tool == "erase",
              "mirror": pe.mirror}
        for z in SIZES:
            on["pen%d" % z] = on["pen"] and pv.size == z
        for key, name in (("ptool pen", "pencil"), ("ptool fill", "bucket"), ("ptool erase", "eraser"),
                          ("mirror", "mirror")):
            lit = on[key.split(" ")[-1]]
            self._put(key, lit, self._art_of(name, j.plate(lit)[2]), lit)
        for z in SIZES:
            lit = on["pen%d" % z]
            self._put("ptool pen %d" % z, lit, lambda cv, w, h, z=z, lit=lit: cv.circ(
                w // 2, h // 2, 1 + z, j.plate(lit)[2]), lit)
        self._ver += 1

        def pics(cv, w, h):
            j.kinds().look(cv, th, pv.pic, (0, 0, w - 12, h), th["surface_alt"])
            for k in range(4):
                cv.rect(w - 11 + k, h // 2 - 2 + k, 8 - 2 * k, 1, th["ink"])
        self._put("pics", (pv.pic, j.edits, pv.drawing), pics)
        self._new_pic(j)
        self._column(j)
        return [("picture", back), ("swatch", 0 if pv.tool == "erase" else pe.color), ("grid", self._ver),
                ("tray", self._keep("tray"))] + [("do_" + k, v) for k, v in on.items()]

    # -- the Map -------------------------------------------------------------------------

    def _map_vals(self, j):
        m = j.mapview()
        th = j.th
        erase = m.stamp == K.ERASE
        for key, name, lit in (("eye", "show", m.show_me), ("stamp -1", "eraser", erase)):
            self._put(key, lit, self._art_of(name, j.plate(lit)[2]), lit)
        self._put("zoom", self.near, self._art_of("search", j.plate(self.near)[2]), self.near)

        def levels(cv, w, h):
            j.mark(cv, "level", (0, 0, 28, h), th["ink"])
            _big_text(cv, str(j.level + 1), 34, h // 2 - 8, 2, th["ink"])
            for k in range(4):
                cv.rect(w - 12 + k, h // 2 - 2 + k, 8 - 2 * k, 1, th["ink"])
            if self._hand == ("level", -1):
                self._point(cv, (0, 0, w, h))
        self._put("levels", (j.level, self._hand == ("level", -1)), levels)
        self._drawer_pics(j, "drawer", m.drawer)
        self._ver += 1
        self._column(j)
        up = self._map_says(j)
        return [("grid", self._ver), ("tray", self._keep("tray")), ("on_top", up),
                ("top_h", SAY_H + (SAID_H if j.words and self._says[0] != "unsaved" else 0) if up else 38),
                ("group", K.DRAWERS.index(m.drawer)), ("do_eye", m.show_me), ("do_erase", erase),
                ("zoomed", self.near)]

    def _map_says(self, j):
        """Whether Moy's banner stands over the level. A wide screen holds
        it or the keys' line, not both: it waits behind Moy's button while
        the keys are on, until Moy is asked."""
        return self._says is not None and (self.tall or not j.keys or self._asked
                                           or self._says[0] == "unsaved")

    def zoom(self):
        """A cell half as large again, or as it was, about the page's middle."""
        m = self.junior.mapview()
        self.near = not self.near
        if m._geo is not None:
            cols, rows = m._geo[2:4]
            n = (cols * 2 // 3, rows * 2 // 3) if self.near else (cols * 3 // 2, rows * 3 // 2)
            m.cam = (max(0, m.cam[0] + (cols - n[0]) // 2), max(0, m.cam[1] + rows - n[1]))
        self.ws.mark_dirty()

    def _draw_map(self, cv, j, x, y, w, h):
        th = j.th
        m = j.mapview()
        cell = 24 if self.near and not self.tall else 16
        cols = min(m.cols(j.level) if j.level < m.count() else m.size()[0], w // cell)
        r = m.draw_level(cv, th, x + (w - cols * cell) // 2, y, w, h, cell, 1)
        p = m._press
        if self._on_grid():
            _ui.cursor(cv, m.cursor_rect())
        elif p is not None and not m.panned:    # the cell a lift stamps
            at = m.cell_at(p[0], p[1])
            if at is not None:
                _ui.cursor(cv, (r[0] + (at[0] - m.cam[0]) * cell, r[1] + (at[1] - m.cam[1]) * cell, cell, cell))
        if self._hand == ("grid",):
            self._point(cv, (r[0] + r[2] // 2, r[1] + r[3] - 5 * cell, 24, 24))

    def draw_grid(self, cv, x, y, w, h):
        """The open page's grid in its canvas: the Map's level, or on Paint
        the picture, as large as whole pixels let it be; the keys' cell on it."""
        j = self.junior
        th = j.th
        if j.tab == "map":
            self._draw_map(cv, j, x, y, w, h)
            return
        pv = j.paintview()
        W, H = pv._dims()
        z = max(1, min((w - 2) // W, (h - 2) // H))
        gx, gy = x + (w - W * z) // 2, y + (h - H * z) // 2
        cv.rectb(gx - 1, gy - 1, W * z + 2, H * z + 2, th["border"])
        if pv.pic == K.PICTURE:
            pv.draw_picture(cv, gx, gy, z)
        else:
            pv.draw_sprite(cv, th, gx, gy, z, 1)
        if self._on_grid():
            _ui.cursor(cv, pv.cursor_rect())
        if self._hand == ("grid",):
            self._point(cv, (gx + W * z // 2, gy + H * z // 2, 24, 24))

    def _on_grid(self):
        pg = self.page
        return self.junior.keys and pg is not None and pg._focus_key() == "grid"

    def grid_press(self, ev):
        """A finger on the grid: the page's own press, drag and release."""
        j = self.junior
        r = self.rect_of("grid")
        g = j._grid()
        x, y = r[0] + ev.x, r[1] + ev.y
        if ev.kind == "down":
            g.press(x, y)
        elif ev.kind == "drag":
            g.drag(x, y)
        else:
            self._let_go(j, g.release(x, y))
        self.ws.mark_dirty()

    @staticmethod
    def _let_go(j, got):
        if j.tab == "map":
            j.stamp_at(got)
        else:
            j.did(got)

    def grid_keys(self, i):
        """The arrows on the grid move its cell, a held one runs on; past
        its edge they go on over the page. A stamps the Map's, and begins
        Paint's stroke (`handle_input` carries it on)."""
        j = self.junior
        if i.pressed("a") or i.pressed("run"):
            if j.tab == "map":
                j.stamp_at(j.mapview().cursor_cell())
            else:
                j.paintview().pen_down()
            self.ws.mark_dirty()
            return True
        return self._nudged(j, i)

    def _nudged(self, j, i):
        dx = i.steps("right") - i.steps("left")
        dy = i.steps("down") - i.steps("up")
        if not (dx or dy):
            return False
        fresh = i.pressed("left") or i.pressed("right") or i.pressed("up") or i.pressed("down")
        if not j._grid().nudge(dy, dx, fresh) and fresh:
            return False
        self.ws.mark_dirty()
        return True

    # -- Music ---------------------------------------------------------------------------

    def _music_vals(self, j):
        m = j.musicview()
        th = j.th
        song = m.song()
        self._ver += 1
        if song is None:
            self._put("tab_full music", 0, self._art_of("music", th["ink"]))
            return [("foreign", True)]
        on = {"drums": song["on"], "mrule": m._rule() is not None}

        def face(key, lit, fn):
            on[key.replace(" ", "")] = lit
            self._put(key, lit, fn, lit)
        for c in range(len(Mu.CHORDS)):
            def chord(cv, w, h, c=c, lit=c == m.chord):
                fill, edge, ink = m.chord_tint(c, "" if lit else "soft.")
                cv.rrect(1, 1, w - 2, h - 2, _ui.corner(6), fill, edge, 3 if lit else 2)
                _ui.label(cv, (0, 0, w, h), Mu.CHORDS[c][0], ink, 1)
            face("chord %d" % c, c == m.chord, chord)
        for i, (name, wave) in enumerate(Mu.INSTRUMENTS):
            def inst(cv, w, h, name=name, lit=wave == song["wave"]):
                m.small_instrument(cv, name, w, h, j.plate(lit)[2], j.plate(lit)[0])
            face("inst %d" % i, wave == song["wave"], inst)

        def hear(cv, w, h):
            live = bool(m.heard)
            fill, edge, ink = j.tint(W.PLAY if live else W.PLATE)
            if live:
                cv.rrect(0, 0, w, h, _ui.corner(6), fill, edge, 2)
                for k in (-9, 3):
                    cv.rect(w // 2 + k, h // 2 - 10, 6, 20, ink)
            else:
                cv.tri(w // 2 - 6, h // 2 - 10, w // 2 - 6, h // 2 + 10, w // 2 + 10, h // 2, ink)
        self._put("hear", bool(m.heard), hear)

        def switched(pic, lit):
            def draw(cv, w, h):
                x = max(0, (w - 68) // 2)
                pic(cv, (x, 0, 26, h))
                track, edge, knob = j.tint(W.LIT if lit else W.OFF)
                cv.rrect(x + 30, h // 2 - 11, 38, 22, _ui.corner(11), track, edge, 2)
                cv.circ(x + (57 if lit else 41), h // 2, 8, knob)
            return draw
        self._put("drums", song["on"], switched(lambda cv, r: j.picture(cv, "drum", r, 3), song["on"]))
        self._put("mrule", on["mrule"], switched(lambda cv, r: j.pic(cv, "music", r, th["ink"]), on["mrule"]))
        return [("foreign", False), ("song", self._ver)] + [("do_" + k, v) for k, v in on.items()]

    def _beat_rects(self, w, h):
        """(x, pitch, a beat's height, the gap, a drum's height, their top) of the beats in (w, h)."""
        pitch = (w - 8) // Mu.BEATS
        dh = max(30, min(44, h * 2 // 5 - 4))
        top = 10
        return (w - pitch * Mu.BEATS + 3) // 2, pitch, h - top - dh - 6, 4, dh, top

    def draw_beats(self, cv, x, y, w, h):
        j = self.junior
        m = j.musicview()
        song = m.song()
        if song is None:
            return
        x0, pitch, bh, gap, dh, top = self._beat_rects(w, h)
        got = m.draw_beats(cv, j.th, song, x + x0, y + top, pitch, 3, bh, 0, gap, dh, 1)
        if j.keys and self.page._focus_key() == "beats":
            r = got[self._beat[1]][self._beat[0]]
            _ui.focus(cv, j.th, r, "cell", _ui.corner(4), ring=True)

    def beat_press(self, ev):
        """A tap on a beat or its drum."""
        if ev.kind != "up":
            return
        r = self.rect_of("beats")
        x0, pitch, bh, _gap, _dh, top = self._beat_rects(r[2], r[3])
        b = (ev.x - x0) // pitch
        if 0 <= b < Mu.BEATS and 0 <= ev.y < r[3]:
            self._beat = [int(ev.y >= top + bh), b]
            self.take(("drum" if self._beat[0] else "beat", b))

    def beat_keys(self, i):
        """The arrows walk the beats and their drums and go on past them, A
        puts the chord or steps the drum."""
        at = self._beat
        if i.pressed("a") or i.pressed("run"):
            self.take(("drum" if at[0] else "beat", at[1]))
            return True
        to = [at[0] + i.pressed("down") - i.pressed("up"), at[1] + i.steps("right") - i.steps("left")]
        to[1] = max(0, min(Mu.BEATS - 1, to[1]))
        if to == at or not 0 <= to[0] < 2:
            return False
        self._beat = to
        self.ws.mark_dirty()
        return True

    def _rec_face(self, cv, w, h):
        """Record, on the Sounds picker."""
        th = self.junior.th
        ok = clip_record.can_record()
        cv.circ(w // 2, h // 2, min(w, h) // 2 - 3, self.junior.tint(W.REC)[0] if ok else th["border"])
        self.junior.icon(cv, "mic", (0, 0, w, h), th["panel"] if ok else th["ink_dim"], 1)

    def _rec_vals(self, j):
        m = j.musicview()
        th = j.th
        on, have, _at, hearing = m.rec_vals()
        live = have and not on

        def go(cv, w, h):
            d = min(w, h) // 2 - 4
            red, _e, white = j.tint(W.REC)
            cv.circ(w // 2, h // 2, d, red)
            if on:
                cv.rrect(w // 2 - d // 3, h // 2 - d // 3, d * 2 // 3, d * 2 // 3, _ui.corner(4), white)
            else:
                cv.circ(w // 2, h // 2, d // 3, white)
        self._put("rgo", on, go)
        for key, icon in (("rhear", "pause" if hearing else "run"), ("rkeep", "check"), ("ragain", "retry")):
            self._put(key, (icon, live), self._sign_of(icon, th["ink"] if live else th["ink_dim"]))
        self._ver += 1
        return [("big", self._ver)]

    def draw_take(self, cv, x, y, w, h):
        """The take as it comes in, the time it used, and what went wrong."""
        j = self.junior
        th = j.th
        m = j.musicview()
        _on, _have, at, _hearing = m.rec_vals()
        r = m.recorder
        clip_record.draw_bars(cv, x, y + 8, w, h - 40, r.levels if r else (), clip_record.BARS, j.tint(W.REC)[0],
                              th["border"], 3)
        cv.rrect(x, y + h - 24, w, 10, _ui.corner(5), th["surface_alt"])
        if at:
            cv.rrect(x, y + h - 24, max(10, w * at // 100), 10, _ui.corner(5), j.tint(W.REC)[0])
        if m.rec_error:
            _ui.label(cv, (x, y, w, 20), m.rec_error, th["danger"], 1)

    # -- what the page asks for ----------------------------------------------------------

    def take(self, t):
        """Target `t` taken, as a tap on Junior's own page takes it."""
        j = self.junior
        was = j.pick
        self.sheet_ = None
        if was is None:
            j._home = t
        if t[0] == "moy":
            self._shut = None
        elif t[0] == "play":
            self._tried = j.edits
        if t[0] in ("pics", "levels"):
            j.pick = {"kind": t[0], "strip": -1, "tile": -1}
        elif t[0] == "bin" and was is not None and was["kind"] == "pics":
            j.pick = None
            j.tap(("pbin",))
        elif t[0] != "moy" or self._hinted() != ("play",):     # his hand on Play: no hint starts over
            j.tap(t)
            self._ss = self._sp = None
            if t[0] in ("pic", "stamp") and t[1] != K.SKY or t[0] in ("level", "dropl"):
                j.pick = None
        if t[0] == "moy":
            self._sync()
            if self._hand is not None and j.pick is None:
                self._go(self._hand)
        elif was is not None and j.pick is None:
            self._go(j._home)
        self.ws.mark_dirty()

    def _go(self, t):
        """The keys, and the list with them, on target `t`'s stop: where a
        picker was opened from, or where the hint's hand points."""
        j = self.junior
        self.ws.mark_dirty()
        self._pick = None
        if t is not None and t[0] in ("tab", "undo", "play", "solid"):
            self._due_focus = "tab_" + t[1] if t[0] == "tab" else t[0]
            return
        if j.tab != "rules":
            stamp = t is not None and t[0] in ("pic", "stamp", "drawer", "pics", "new")
            if j.tab == "music":
                self._due_focus = "beats"
                return
            self._due_focus = "levels" if t == ("levels",) or t == ("level", -1) and j.tab == "map" else \
                "grid" if not stamp else "tray" if j.tab == "map" or self.tall else "pics"
            row = [q[0] for q in self._row_of(j, "tray")]
            self._at["tray"] = row.index(t) if t in row else 0
            if self._due_focus == "tray":
                self._seen(j, "tray")
            return
        rid = "who" if t is None else "count" if t[0] in ("counter", "chow", "cnew") else \
            "new" if t[0] == "rule" else "r%d" % t[1] if t[0] in ("tile", "add") else "who"
        ts = [q[0] for q in self._row_of(j, rid)]
        if not ts:                          # its rule is gone (an Undo)
            rid, ts = "new", [("rule", -1, -1)]
        self._at[rid] = ts.index(t) if t in ts else 0
        self._seen(j, rid)
        self._due_focus = rid if rid == "who" else rid + "/strip"

    def picked(self, pid):
        self.take(self._targets[int(pid[1:])])

    def do(self, arg):
        """A button's target, its words by spaces (`_do`)."""
        self.take(tuple([int(v) if v.lstrip("-").isdigit() else v for v in arg.split(" ")]))

    def new(self):
        """+ new: a level, or a picture of the open drawer's kind."""
        p = self.junior.pick
        if p is not None and p["kind"] == "levels":
            self.take(("level", -1))
        else:
            self.take(("new", self.junior._drawers().drawer))

    def answer(self, yes):
        """The question answered."""
        if self.junior.pick is not None:
            self.take(("delete", yes))
        elif yes:
            self.grow()
        else:
            self.sheet(None)

    def group_to(self, k):
        self.group = k
        p = self.junior.pick
        if p is not None and p["kind"] == "pics":
            self.junior.tap(("drawer", K.DRAWERS[k]))
        self.ws.mark_dirty()

    def solid(self):
        self.take(("solid", self.junior._page()))

    def words(self):
        self.junior.words = not self.junior.words
        self.ws.mark_dirty()

    def sheet(self, name):
        self.junior.pick = None
        self._due_focus = {"more": "sheet_play", "grow": "ask_no", None: "more"}[name]
        self.sheet_ = name
        self.ws.mark_dirty()

    def grow(self):
        self.sheet_ = None
        self.ws.editor_app.grow_junior()

    def leave(self):
        self.sheet_ = None
        self.ws.home.go_home()

    def focus_first(self):
        ui.focus("who")

    # -- the keys ------------------------------------------------------------------------

    def back(self):
        """B: the sheet or the picker closes, else the keys go up, to whose
        rules and then to the tabs. It never leaves Junior."""
        j = self.junior
        if self.sheet_ is not None:
            self.sheet(None)
        elif j.pick is not None and j.musicview().recorder is not None:
            j.musicview().rec_close()
        elif j.pick is not None:
            j.pick = None
            self._go(j._home)
        elif j.tab == "map":                # the level and its stamps
            on = self._on_grid()
            if on:
                m = j.mapview()
                row = [q[0] for q in self._row_of(j, "tray")]
                self._at["tray"] = row.index(("stamp", m.stamp)) if ("stamp", m.stamp) in row else 0
                self._seen(j, "tray")
            self.run("focus_to", "tray" if on else "grid")
        elif j.tab == "paint":              # the picture and its tools
            pv = j.paintview()
            self.run("focus_to", "grid" if not self._on_grid() else "do/" + " ".join(
                [str(v) for v in pv.tool_target()]))
        else:
            self.run("focus_to", "tab_" + j.tab if self._focus() in ("who", None) else "who")
        self.ws.mark_dirty()
        return True

    def step_tab(self, d):
        """Q and E, a pad's shoulders: the open picker's groups, else the tabs."""
        j = self.junior
        if j.pick is not None:
            if self._n:
                self.group_to((self.group + d) % self._n)
            return True
        self.sheet_ = None
        return j.step_tab(d)

    def at_top(self):
        return False                        # no bar over it

    def handle_input(self, i):
        j = self.junior_view()
        if j.tab == "paint" and j.paintview().drawing:
            # A down on the picture: a stroke, over the pixels the arrows cross
            if i.held("a") or i.held("run"):
                self._nudged(j, i)
            else:
                j._pen_up()
            return True
        if self._akey is not None and self._press is None:
            # A on a stamp: let go it is a tap; held, the drawers it can move to
            if i.held("a") or i.held("run"):
                self._held_on()
            else:
                t, self._akey = self._akey[0], None
                self.take(t)
            return True
        ch = getattr(i, "typed", 0) | 0x20
        if i.any_pressed() or ch != 0x20:
            self._settle()
            self._asked = i.pressed("y") or ch == 0x6D
        if j.page_keys(i, self.take):
            pass
        elif i.pressed("b") or i.pressed("stop"):
            j.keys = True
            self.back()
        else:
            if i.any_pressed() and not j.keys:
                j.keys = True
                self.ws.mark_dirty()
            self._page().keys(i)
        return True

    def _outside(self, px, py, click):
        """A tap on no stop closes the sheet or the picker; a drag from
        there scrolls its cards."""
        if self.junior.pick is None and self.sheet_ is None:
            self._out = None
        elif click:
            box = self.page._ui.box
            hit = any(_in(box(k), px, py) for k in self.page.stop_kinds() if box(k) is not None)
            self._out = None if hit else (px, py)
        elif self._out is not None:
            x, y = self._out
            if max(abs(px - x), abs(py - y)) >= J.DRAG:
                self._out = None
            elif not self.page.pointer_down():
                self._out = None
                self.back()

    def handle_pointer(self, px, py, click):
        if click:
            self._settle()
            j = self.junior_view()
            if j._paint is not None and j._paint.drawing:
                j._pen_up()
            j.keys = False
            j.hints.card = False
        PageHost.handle_pointer(self, px, py, click)
        self._outside(px, py, click)
        if self._akey is not None and self._press is not None:
            self._held_on()
        return True


def _in(r, x, y):
    return r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3]


def _act_group(k):
    return _KINDS.index(R.action_info(k)[0])


_KINDS = (R.MOVE, R.SOUND, R.LOOK, R.WORLD, R.TIME)


def _when_group(k):
    """A trigger's group: the keys, the bumps, the world's."""
    kind = k.split(":")[0]
    return 0 if kind in ("held", "press") else 1 if kind in ("bump", "touch", "ground") else 2
