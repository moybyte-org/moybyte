# Map (grep -n a name to jump there):
#   Junior            Editor Junior's work surface: the rail, a tab's page, the game, Moy
#   Junior.draw       the whole frame, its taps and focus stops recorded as it draws
#   Junior.tap        what a tap on a recorded target does
#   Junior.handle_input  the keys and the pad: focus, pick, back, Moy's hint
#   Junior.follow_hint  Moy's hint followed: its page opened, the hand on its step
#   Junior.edit       one edit of the rules: recorded, saved, the level restarted
#   Junior.undo       Undo and Redo, a step of the cart's journal: the strip or cell it changed, flashed
#   Junior.start_level  the level the frame plays and the Map shows (`level`, _follow)
#   Junior._at        the hit test, _step the focus walk: Junior's own, since its popover insets and scrolls
#   Junior._counters  the level page's counters row (§2.4); _counter_tap its taps
#   Junior._goal      the level's goal card, Moy's resting bubble; _asked, Moy asking about a thing
"""Editor Junior (docs/media/editor_2026-12/README.md, "Editor Junior"): the
Editor's mode for young children on a big screen, entered per cart through
its manifest's `"moybyte": {"editor": "junior"}` (`EditorApp.junior_for`).
It is the desk Editor's workspace `junior` (runtime/editors/editor_panes.py's
JUNIOR), drawn and driven here instead of through panes:

- a rail of big picture tabs (Rules, Paint, Map, Music), Undo and Redo at
  its foot;
- the work area: Rules, the cart's blocks as rule strips
  (runtime/editors/junior_rules.py), whose tiles open pickers that offer
  only what is legal there (a sound tile the Sounds picker); Paint, a
  picture of the cart's (runtime/editors/junior_paint.py); Map, the levels,
  "show me" and the drawers (runtime/editors/junior_map.py); or Music, the
  song as chords (runtime/editors/junior_music.py); Map and Paint share
  the drawers of the kinds of tile (runtime/editors/junior_kinds.py);
- the live game at 320x240 in the desk's Run slot (`EditorDesk._game`,
  docked by `_dock`), the keys' pill under it and Play; where the content
  rect has no room for the game beside the narrowest work area (a desk
  window), Play alone in its column, the game held;
- Moy in the corner with the level's goal card, a hint in pictures, or
  after a key or pad press the focus ring and the hint strip; a hint
  followed (a tap on Moy or its bubble, or the more key) opens the page its
  step is on and points there.

Every frame lays out from the content rect (`draw`); the window stops at
`minimum()`. The pictures are Junior's own: its tiles', the rail's and the
row's furniture in colour (`junior_pics.py`), a few one-ink marks
(`iconsets.junior`), and the theme's icons for the small marks (`small`).

The program edited is the Blocks tab's (`block_ui.blocks_ed`), so its undo
steps, its save and its compile are the Blocks tab's own; an edit saves at
once and restarts the playtest (`EditorApp.reload`).

**The level.** `level` is the one the frame plays and the Map shows. The
frame's run starts on it: `EditorApp.leave` hands it to the cart as its
`cfg("level")` for that run only (`Player.config_over`), which the
starter's program reads at its start (`setting "level"`) and goes to that
level's scene. Tapping a level's page sets it and restarts the run; the
game moving on (its flag) moves it too, read back from the program's own
`level` variable (`_follow`). So an edit restarts the level being played,
from its start, and the engine knows nothing of levels: they are the
program's variable, its scenes and the cart API's `cfg`."""

import ui_draw as _ui
import iconsets as _icons
import block_pictures as _pictures
import junior_rules as R
from junior_rules import MAX_LEVELS
import junior_way
from junior_way import CHOSEN, LIT, OFF, PLATE, PLAY, STAR
import junior_kinds as K
import junior_hints as Hn
import junior_pics as _pics
from ticks import _ticks_ms, _ticks_diff
from moy_store_base import SCENE_EXT
from moy_store import save_hush as _save_hush

_ASK = (0b01110, 0b10001, 0b00001, 0b00110, 0b00100, 0b00000, 0b00100)   # Moy's "?"

# The design's measures, in desk units (README "Editor Junior"): the rail's
# tabs (a tab its pitch less 12, as big as the height holds between TAB_MIN
# and 88) and Undo and Redo; a tile and a strip; the game's frame.
# Junior draws at one unit, whatever the desk's chrome size: its tiles are
# already a child's finger wide, and its pictures are of one size
# (iconsets.JUNIOR_PX, 48 px; junior_pics' at 48 and its marks at 24).
UNIT = 1
# What Junior's edits write: Undo walks them all as one (`Junior.undo`).
FILES = ("blocks.json", "main.py", "sprites.moygfx", "flags.moyflags", "map.moymap", "config.json", "sounds.json",
         "images/backdrop.moyimg", "scenes") + tuple(["scenes/level%d" % (n + 1) + SCENE_EXT for n in range(MAX_LEVELS)])


def _place_of(files):
    """The place of a step with no note of Junior's (`did`), an edit of the
    full Editor's: the page `files` are of."""
    for f in files:
        if f in ("blocks.json", "main.py"):
            return ("rules", None)
        if f.endswith("moygfx") or f.startswith("images/"):
            return ("paint", None)
        if f == "sounds.json":
            return ("music",)
    return ("map", None, None, None)

TAB_PITCH, TAB_TOP, TAB_MIN = 100, 14, 52
HIST_H, HIST_PITCH = 64, 72
TILE, STRIP_H, STRIP_GAP, WHO_H = 60, 78, 8, 44
SOLID_W, SOLID_H = 72, 64        # a thing's solid switch: its picture, then the switch
HUSH_MS = 300                    # an edit on its way to the glass (moy_vol.h, THE HUSH)
WORDS_FOOT = 4                   # what a word or a key's cap under a tile reaches below its strip
HOW_W = 84                       # a counter's look in the game, beside its tile
COUNTERS = -2                    # a picker's `strip` while it is the counters row's
# The narrowest work area a page lays out in (Music's four chords and its
# Hear tile); the game's column beside it, and the Play column that stands
# for it where the content rect has no room for the game.
WORK_MIN = 528
GAME_COL_H = 400
PLAY_COL = 88
CELL, CELL_GAP, PER_ROW = 64, 10, 7
NUM_CELL, NUM_GAP = 64, 8
GAME_W, GAME_H = 320, 240
HOLD_MS = 450                   # a press held this long shows its tile's word
FLASH_MS = 900                  # what Undo brought back, lit
RESTART_MS = 1500               # the pill says the level restarted
PILL_H = 34                     # the keys' pill under the game
PAD_H = 96                      # the touch pad's row in the pill's place (touch_pad.py)
PLAY_H, PLAY_MIN = 70, 56       # Play under them; under the pad as low as the rect holds it
MOY_ROOM = 122                  # Moy (84) and his bubble's rise over him (30, 8 clear): under Play
COVER_SIDE = 64                 # the square of Level 1 a made game's cover is
PULSE_MS = 900                  # the free level's pulse: lit, then dim

# The rail: (tab, its glyph, its word).
TABS = (("rules", "blocks", "Rules"), ("paint", "paint", "Paint"), ("map", "map", "Map"),
        ("music", "music", "Music"))
# The targets the Paint page (junior_paint.py) and the Music page and its
# Sounds picker (junior_music.py) take; those a held press shows the word of.
_PAINT = ("ptool", "mirror", "swatch", "pic")
# The drawers' targets (junior_kinds.Kinds.tray), the open page's: a tab,
# + new, the drawer's scroll; and the move picker's tabs.
_DRAWER = ("drawer", "new", "tray")
_MUSIC = ("chord", "beat", "drum", "inst", "drums", "hear", "mrule", "ready", "clip", "rec",
          "rgo", "rhear", "rkeep", "ragain")
_WORDY = ("solid", "counter", "chow", "cnew", "cpicked", "tile", "pick", "ptool", "mirror",
          "pic", "chord", "inst", "drums", "hear", "ready", "clip", "rec", "stamp", "drawer",
          "new", "eye", "moveto", "wide", "dropl",
          "pbin", "delete")
# The stamps a drag carries onto a drawer's tab (`Kinds.move`).
_CARRIED = ("stamp", "pic")
DRAG = 12                       # a stamp's press moving this far carries it

# The pictures in colour (junior_pics.py) that stand for a name the rail,
# the hints and the pages draw by (`pic`): the rest are iconsets.JUNIOR's.
_PIC = {"blocks": "rules", "paint": "paint", "map": "level", "music": "music", "undo": "undo",
        "redo": "redo", "trash": "trash", "show": "eye", "volume": "sfx"}

# A trigger's word.
_DIR_WORD = {"left": "left", "right": "right", "up": "up", "down": "down", "a": "A", "b": "B"}
_ARROW = {"left": "arrow_left", "right": "arrow_right", "up": "arrow_up", "down": "arrow_down"}
# A mark's theme icon where the image carries no pictures (`mark`).
_MARK = {"then": "arrow_right", "plus": "plus", "level": "map"}
# The glyph a theme's icon stands in for where its set has none.
_GLYPH = {"arrow_left": "arr_l", "arrow_right": "arr_r", "arrow_up": "arr_u",
          "arrow_down": "arr_d", "pencil": "edit", "bucket": "fill"}

# How far over a tile's foot its dots stand, under a picture of so many 24s.
_FOOT = (0, 6, 9, 11)

# The hint strip after a key or pad press, along Junior's foot.
_PAD_HINTS = ("confirm", "Pick", "back", "Back", "change", "Tile", "scroll", "Rule")
_MOY_HINT = ("more", "Hint")        # where Moy has a hint to give
# Paint's and the Map's: on the grid, and on what stands round it.
_GRID_HINTS = {"paint": (("confirm", "Paint", "back", "Tools"),
                         ("confirm", "Pick", "back", "Picture")),
               "map": (("confirm", "Stamp", "back", "Stamps"), ("confirm", "Pick", "back", "Map"))}
HINT_H = 24
# The pill's line under keys: the key that gives the game the keys.
_PLAY_KEYS = ("confirm", "the game to play it")


def minimum():
    """The least content rect (w, h) Junior lays out in: the rail at its
    smallest tabs, the narrowest work area and the Play column across; the
    rail's four smallest tabs over Undo and Redo down."""
    return ((TAB_MIN + 24 + 16 + WORK_MIN + 12 + PLAY_COL + 16) * UNIT,
            (TAB_TOP + 4 * (TAB_MIN + 12) + 2 * HIST_PITCH) * UNIT)


_PIC_OF = {key: glyph for key, glyph, _w in TABS}
# A game button's hint action (native/moy_ui/moy_ui_parts.c): the key the
# input in use presses it with.
_GAME_KEY = {"a": "game_a", "b": "game_b"}


def trigger_word(key):
    """Trigger `key`'s word under its tile: a string, or for a game button
    the hint items (its action, then the word) that name the key the input
    in use presses (`Junior.keys_word`)."""
    if key == "start":
        return "level starts"
    if key == "always":
        return "always"
    kind, _c, arg = key.partition(":")
    if key == "held:lr":
        return "left right held"
    if kind == "held":
        return _DIR_WORD[arg] + " held"
    if kind == "press" and arg in _GAME_KEY:
        return (_GAME_KEY[arg], "pressed")
    if kind == "press":
        return _DIR_WORD[arg] + " pressed"
    if kind == "bump":
        return arg + " bumps me"
    if kind == "touch":
        return "touches " + arg
    if key == "ground":
        return "bumps the ground"
    if key == "dice":
        return "sometimes"
    if kind == "reach":
        return arg + " reaches"
    return key


def _held(i):
    """Whether the pick is down: A, or a keyboard's Enter (`run`)."""
    return i.held("a") or i.held("run")


class Junior:
    """The Junior workspace of the desk Editor `desk` (`EditorDesk`)."""

    def __init__(self, ws, desk):
        self.ws = ws
        self.desk = desk
        self.tab = "rules"
        self.page = None            # whose rules: a thing's tag, or R.LEVEL
        self.words = False          # Aa: every tile's word under it
        self.touched = None         # (page, strip, tile or -1) last touched: Grow's landing
        self._of = None             # the workspace (`Project`) its pages and steps are of (`field`)
        self.pick = None            # an open picker: dict(kind, strip, tile, ...)
        self.keys = False           # a key or pad press came last: rings and hints
        self.focus = (0, 0)         # (row, stop) of the focus stops
        self._flip = None           # the wake the pulse flips at (`pulse`)
        self._pans = {}             # a row wider than its view, by key: its ScrollRegion
        self._sliding = []          # those the last draw showed
        self._swipe = None          # the ScrollRegion a finger slides
        self._see = None            # the rules' target the next draw brings into view
        self._home = None           # the target an open picker gives the focus back to
        self._picking = False       # a picker was open when last drawn
        self._entered = False       # another tab opened: the keys start on its page
        self.flash = None           # (page, strip, until): what Undo brought back
        self.restarted = 0          # when an edit last restarted the level
        self._press = None          # (target, its rect, when) of a press not yet released
        self._from = (0, 0)         # where that press began
        self.held = None            # (rect, word) shown while a press is held
        self._targets = []          # (rect, target) the last draw placed, top last
        self._rows = []             # the focus stops, a row a list of (rect, target)
        self.strips_view = _ui.ScrollRegion()   # the page's strips, scrolled by their page:
        self._ss = []               # each strip and its stops, as the last draw had them
        self.list = None            # it (junior_list.py), made at its first draw
        self._read = 0              # how far it had scrolled last
        self._slid = False          # the frame before was the list's alone, moving
        self._put = (0, 0, 0, 0)    # its first row and how many, its first target and how many
        self.cards_view = _ui.ScrollRegion()    # the open picker's cards
        self._carded = None         # the picker its last cards were
        self._run_owed = False      # the frame's playtest asked to start again
        self._save_owed = False     # an edit is not saved yet (`changed`)
        self.level = 0              # the level the frame plays and the Map shows
        self._seen = None           # the run's `level` when last read (`_follow`)
        self._map = None            # the Map page (junior_map.JuniorMap), at first use
        self._paint = None          # the Paint page (junior_paint.JuniorPaint)
        self._music = None          # the Music page (junior_music.JuniorMusic)
        self._kinds = None          # the kinds of tile (junior_kinds.Kinds)
        self._field = (None, {})    # (cart path, its Junior field)
        self._opening = False       # a cart just read: its first run's level checked
        self.hints = Hn.Hints(self)  # Moy's hints and the stars (junior_hints.py)
        self.pics = _pics.Pictures()  # the tiles' pictures in colour (junior_pics.py)
        self.carry = None           # (stamp, x, y): a stamp dragged toward a drawer's tab
        self._akey = None           # (target, when): A down on a stamp, not yet let go
        self._seek = False          # a hint followed: the next draw goes to its spot
        self._dt = 0.0              # the drawn frame's dt (Moy's jump in "you made a game")
        self._note = None           # what the edit not saved yet leaves Undo to land on (`did`)
        self.strip = None           # the banner Moy's bubble stands in on a small screen, a rect
        self.edits = 0              # moves with every edit, Undo and Redo
        self.looks = 0              # ...but one of one strip's own (R.OF_ONE_STRIP)

    def _run(self):
        self._run_owed = False
        self.ws.editor_app.junior_run()

    def mapview(self):
        """The Map page (runtime/editors/junior_map.py)."""
        m = self._map
        if m is None:
            import junior_map
            m = self._map = junior_map.JuniorMap(self)
        return m

    def paintview(self):
        """The Paint page (runtime/editors/junior_paint.py)."""
        p = self._paint
        if p is None:
            import junior_paint
            p = self._paint = junior_paint.JuniorPaint(self)
        return p

    def musicview(self):
        """The Music page and the Sounds picker (runtime/editors/junior_music.py)."""
        m = self._music
        if m is None:
            import junior_music
            m = self._music = junior_music.JuniorMusic(self)
        return m

    def kinds(self):
        """The kinds of tile and the drawers (runtime/editors/junior_kinds.py)."""
        k = self._kinds
        if k is None:
            k = self._kinds = K.Kinds(self)
        return k

    def _drawers(self):
        """The page whose drawers show: Paint's on Paint, else the Map's."""
        return self.paintview() if self.tab == "paint" else self.mapview()

    def move_kind(self, key, to):
        """Stamp `key` moved to drawer `to` (`Kinds.move`): one of Junior's
        steps, saved and the level restarted; the open page's drawer
        follows it."""
        got = self.kinds().move(key, to)
        if got is None:
            return False
        self._land_kind(got[1])
        self.did(("kinds", self.tab) + got)
        return True

    def delete_kind(self, key):
        """Stamp `key` deleted (`Kinds.delete`): one of Junior's steps, the
        drawer's stamp before it picked."""
        got = self.kinds().delete(key)
        if got is not None:
            self._land_kind(got[1])
            self.did(("kinds", self.tab) + got)

    def _land_kind(self, at):
        """The open page's drawer on `at`, (stamp, drawer), that stamp picked;
        the Map's stamp too where its own is gone."""
        key, kind = at
        m = self.mapview()
        if m.stamp not in K.STAYS and m.stamp not in self.kinds().drawer(
                self.kinds().kind_of(m.stamp)):
            m.drawer, m.first, m.stamp = kind, 0, K.SKY if key == K.PICTURE else key
        v = self._drawers()
        v.drawer = kind
        keys = self.kinds().drawer(kind)
        v.first = max(0, keys.index(key) - 1) if key in keys else 0
        if key == K.SKY:
            return
        if self.tab == "paint":
            v.open(key)
        else:
            v.stamp = key

    def new_picture(self, kind):
        """A drawer's + new: an empty picture of `kind` (`Kinds.new`), open
        in Paint and picked on the Map, one of Junior's steps."""
        pv, tab = self.paintview(), self.tab
        was = (pv.pic, pv.drawer) if tab == "paint" else (self.mapview().stamp, self.mapview().drawer)
        made = self.kinds().waiting(kind) is None
        key = self.kinds().new(kind)
        if key is None:
            return
        self._draw(key, kind)
        if made:
            self.did(("kinds", tab, was, (key, kind)))

    def _first(self):
        """Paint in a game with no one in it opens on someone to draw."""
        if self.tab == "paint" and not self.tags():
            key = self.kinds().first()
            if key is not None:
                self._draw(key, K.THINGS)

    def _draw(self, key, kind):
        """Stamp `key` of drawer `kind` open in Paint and picked on the Map."""
        m = self.mapview()
        m.drawer, m.stamp = kind, key
        self.pick = None
        self.tab = "paint"
        self.paintview().open(key)

    def next_sky(self):
        """The sky stamp: the next sky, one of Junior's steps."""
        k = self.kinds()
        if k.sky_block() is not None and self.edit_quietly(k.next_sky):
            self.did(("sky", self.tab))

    def start_level(self):
        """The level a run Junior starts begins on (`EditorApp.leave`); the
        run's own `level` is read afresh from then on. A cart's first run
        begins on its first level with no star (`Hints.first_open`)."""
        self._seen = None
        self.field()
        self.hints.rerun()
        return self.level

    def watched(self, dt):
        """A tick of the run (`EditorApp._junior_watch`): its level followed,
        the hints' look at it."""
        self._follow()
        self.hints.watch(dt)

    def _follow(self):
        """The game's level, where it moved on by itself (its flag), taken as
        Junior's: the program's `level`, a change of it since the last read."""
        ns = self.ws.ns
        v = ns.get("level") if ns is not None else None
        if type(v) is not int:
            return
        if self._seen is not None and v != self._seen and v >= 0 \
                and (self._map is None or v < self._map.count()):
            self.level = v
            self.ws.mark_dirty()
        self._seen = v

    def stuck(self, n):
        """Opened from the pause card of a run on level `n`: that level, and
        Moy's hint on what it lacks."""
        self.field()
        if type(n) is int and n != self.level and 0 <= n < self.mapview().count():
            self.play_level(n)
        self.hints.stuck()

    def owes(self, tab):
        """Whether its own pages hold an edit of `tab`'s that is in no file
        yet: the levels, the song, the backdrop picture (`EditorApp.unsaved`).
        None: the Editor knows what else the tab holds."""
        if tab == "scene":
            return self._map is not None and self._map.owes()
        if tab == "music":
            return self._music is not None and self._music.owes()
        if tab == "paint" and self._paint is not None and self._paint.owes():
            return True
        return None

    def commit(self, tab):
        """What its own pages hold of `tab`, written (`EditorApp.save_tab`).
        False: the tab's own save writes it."""
        if tab == "scene":
            self._map.commit()
        elif tab == "music":
            self._music.commit()
        elif tab == "paint":
            p = self.ws.run.project
            if p.sheet is not None and p.sheet.dirty or p.flags_dirty:
                p.commit_sprites()
            if self._paint is not None:
                self._paint.commit()
        else:
            return False
        return True

    def let_go(self):
        """The cart's files were all read again (`HistoryRouter.reload_files`):
        what its own pages held beside them is no edit of the cart any more."""
        for v in (self._map, self._paint, self._music):
            if v is not None:
                v.let_go()

    def step(self):
        """One save of Junior's, one step of Undo whatever files it writes:
        it takes the place of every step undone before it."""
        note, self._note = self._note, None
        return self.ws.run.project.step(FILES, note)

    def play_level(self, n):
        """The frame plays level `n` from its start."""
        self.level = n
        self.changed()

    def stamp_at(self, cell):
        """The Map page's stamp put on `cell` of the level: an undo step of
        Junior's, saved, the level restarted."""
        if cell is not None:
            self.did(self.mapview().put(self.level, cell[0], cell[1]))

    def did(self, note, restart=True):
        """A page's edit made (None: nothing changed): one of Junior's
        steps, saved and the level restarted, or not `restart`, part of the
        edit that follows it. `note` is what Undo lands on (`_landed`):
        ("map", level, cx, cy), ("paint", picture), ("music",), ("rules",
        page), ("sky", tab), or a move's ("kinds", tab, from, to)."""
        if note is None:
            return
        self.kinds().settle()
        self.hints.edited()
        self.edits += 1
        self.looks += 1
        self._note = note
        if restart:
            self.changed()

    # -- the program --------------------------------------------------------------

    def _be(self):
        bu = self.ws.block_ui
        if bu.blocks_ed is None:
            bu.build()
        return bu.blocks_ed

    def program(self):
        be = self._be()
        return be.program if be is not None else R.B.empty_program()

    def tags(self):
        """The kinds of thing, on every level (`Kinds.tags`)."""
        return self.kinds().tags()

    def pages(self):
        return R.pages(self.program(), self.tags())

    def shown_pages(self):
        """The pages the Rules page's tabs show: the hero's, those of the
        kinds on the level the frame plays (a thing of it there, or its
        picture a cell there once its things were made cells), the open one
        and the level's. A kind on no level (the critter waiting in the
        Things drawer) has no tab until a thing of it is stamped there."""
        m = self.mapview()
        here, cells = set(), set()
        if self.level < m.count():
            here = set(a.get("tag") for a in m.scene(self.level).rows)
            cells = m.tiles(self.level)
        k = self.kinds()
        hero = self.hero()
        out = []
        for key, tag in self.pages():
            if tag is None or tag == hero or key == self.page or tag in here \
                    or (k.tile_of(tag) in cells and not k.placed(tag)):
                out.append((key, tag))
        return out

    def field(self):
        """The cart's Junior field (docs/junior_learning_2026-12.md §8.3):
        its hero and its challenges, read once a cart; asking writes
        nothing (`opened` does what an opening gives). Its steps are the
        open workspace's, as each tab's history is: another opening starts
        with none."""
        project = self.ws.run.project
        path = self.ws.editor_app._path()
        if self._of is not project or self._field[0] != path:
            self._let_go()
            self._of = project
        if self._field[0] != path:
            import moy_carts
            got = self.ws.with_sd(lambda: moy_carts.junior_of(path)) if path else {}
            self._field = (path, got if isinstance(got, dict) else {})
            self.hints.reset()
            self.hints.opened()
            self.level = self.hints.first_open(self.mapview().count())
            self._opening = True
        return self._field[1]

    def opened(self):
        """A person opened the cart in Junior (`EditorApp.enter_junior`): the
        one door by which a game is given its blocks."""
        self.field()
        self._give_blocks()
        self._first()                   # a desk's page is the one the last game was left on

    def hush(self):
        """Junior goes, by any way out (home, Grow, Play, another game): the
        song Hear plays ends and a take lets the microphone go."""
        m = self._music
        if m is not None:
            if m.recorder is not None:
                m.rec_close()
            m.quiet()

    def left(self):
        """The Editor is left and its pages let go: the pictures in colour and
        the list go too, made again at the next visit's first draw."""
        self.pics = _pics.Pictures()
        self.list, self._read = None, 0

    def reset(self):
        """The Editor was left with its workspace (`Workstation.release_editor`)."""
        self._let_go()

    def _let_go(self):
        """Nothing kept of the workspace open before: no picker, no finger's
        hold, no slide, no sound, and no page that reads its sheet and levels
        or remembers its kinds, made again at its first use."""
        self.hush()
        self._of = None
        self._map = self._paint = self._kinds = None
        self._note = None
        self.pick = self.touched = self.flash = self.held = self.carry = None
        self._press = self._akey = self._swipe = self._see = self._home = None
        self._pans = {}
        self._sliding = []

    def _give_blocks(self):
        """A game that has not the blocks behind Junior's tiles given them
        (`R.give_blocks`): an empty one, or one made while a new game had only
        those that draw a level; its hero the thing it is played with
        (`_player`), and a level where it has none."""
        prog = self.program()
        if self._field[1] or not R.lacks_blocks(prog):
            return
        import moy_carts
        w, h = self.mapview().size()
        hero = self._player() or moy_carts.JUNIOR_HERO
        be = self._be()
        be.program = R.give_blocks(prog, w * 8, h * 8, hero)
        be.dirty = True
        be.reflow()
        field = moy_carts.junior_field(hero)
        if self.ws.carts.writable(self.ws.cart):
            self.ws.with_sd(lambda: moy_carts.set_junior(self.ws.cart, field))
        self._field = (self._field[0], field)
        if self.mapview().count() == 0:
            self.mapview().add_level()
        self.changed()

    def _player(self):
        """The thing a game that names no hero is played with: the one a key
        moves, else the first on a level, else the first there is."""
        k = self.kinds()
        tags = k.tags()
        for tag in tags:
            if any(R.way_of(s.when) for s in R.strips(self.program(), tag)):
                return tag
        for tag in tags:
            if k.placed(tag):
                return tag
        return tags[0] if tags else None

    def _open_level(self):
        """A cart's first frame: a run its opening began elsewhere starts
        again on the level Junior opens on."""
        if not self._opening or not self.ws.editor_app.playing():
            return
        self._opening = False
        ns = self.ws.ns
        if ns is not None and ns.get("level") != self.level:
            self.changed()

    def made_a_game(self):
        """The last star landed (docs/junior_learning_2026-12.md §4.5): the
        cart's cover becomes Level 1 as the child made it, the bottom-left
        square of COVER_SIDE pixels (where the hero starts, on the ground)
        at twice its size, as the shipped cover frames it."""
        ws = self.ws
        cart = ws.cart
        path = cart.get("path") if cart else None
        m = self.mapview()
        if not path or m.count() == 0:
            return
        k = COVER_SIDE
        lh = m.size()[1] * 8
        sq = m.snapshot(0, 0, lh - k, k)
        grow = 128 // k
        out = bytearray(128 * 128)
        for y in range(128):
            row = (y // grow) * k
            for x in range(128):
                out[y * 128 + x] = sq[row + x // grow]
        import moy_carts
        if not ws.carts.writable(cart):
            return
        try:
            ws.with_sd(lambda: moy_carts.save_cover(cart, moy_carts.encode_cover(out)))
        except OSError:
            return
        ws.covers.invalidate([path])

    def hero(self):
        """The thing the player steers, as the Junior field names it; None
        for a cart that names none."""
        h = self.field().get("hero")
        return h if isinstance(h, str) and h else None

    def solid(self, tag):
        """Kind `tag`'s solid switch flipped (`Kinds.set_solid`): one of
        Junior's steps, saved and the level restarted."""
        got = self.kinds().set_solid(tag)
        if got is not None:
            self.did(("kinds", "rules") + got)

    def _page(self):
        keys = [k for k, _t in self.pages()]
        if self.page not in keys:
            self.page = keys[0]
        return self.page

    def strips(self):
        return R.strips(self.program(), self._page())

    # -- editing -----------------------------------------------------------------

    def edit_quietly(self, fn, *args):
        """An edit of the program, unsaved: part of a step another edit
        makes. `fn(prog, ...)`'s answer."""
        be = self._be()
        if be is None:
            return None
        if fn not in R.OF_ONE_STRIP:
            self.looks += 1
        got = fn(be.program, *args)
        be.dirty = True
        be.reflow()
        return got

    def edit(self, fn, *args):
        """One edit of the rules: one of Junior's steps, the program saved
        and the playtest restarted on it. `fn(prog, ...)`."""
        if self._be() is None:
            return None
        got = self.edit_quietly(fn, *args)
        self.kinds().settle()
        self.hints.edited(self.page)
        self._note = ("rules", self._page())
        self.changed()
        return got

    def grown_at(self):
        """Where Grow lands in the full Editor (docs/junior_learning_2026-12.md
        §7): ("music", track) from the Music page, else ("blocks", block),
        the block of the rule last touched (its tile's, where a tile was) or
        None where no rule was touched or it is gone."""
        if self.tab == "music":
            return ("music", self.musicview().track())
        t = self.touched
        block = None
        if t is not None:
            ss = R.strips(self.program(), t[0])
            if t[1] < len(ss):
                s = ss[t[1]]
                acts = s.acts or ()
                block = acts[t[2]] if 0 <= t[2] < len(acts) else s.stmt
        return ("blocks", block)

    def changed(self):
        """The program moved (an edit, Undo, Redo): saved, and the frame
        runs the cart as edited from the level's start. With no playtest (a
        handheld) the save is the first still pass's: a press of a tree page
        is too deep in the VM's stack for it, and the edit is on the glass
        first."""
        ws = self.ws
        self.edits += 1
        self.restarted = _ticks_ms() or 1
        ws.run.project.owed_ms = _ticks_ms()    # main.py's making rests while the edit is shown
        self.hints.rerun()
        app = ws.editor_app
        if app.playing():
            app.reload()
        else:
            _save_hush(HUSH_MS)         # till its own save, the one before it writes nothing
            if not self._save_owed:
                self._save_owed = True
                ws.when_still(self._save)
        ws.mark_dirty()

    def _save(self):
        if not self._save_owed:
            return                      # Undo's, or the way out's, made it
        self._save_owed = False
        app = self.ws.editor_app
        if app._junior() is self:       # left in the same frame, that saved
            app.save_current(finish=False)
        _save_hush(0)

    def reread(self):
        """The cart's files were read again under it (`EditorApp.files_moved`):
        its pages are drawn anew."""
        self.pick = None
        self.edits += 1
        self.looks += 1

    def undo(self, redo=False):
        """The step of the cart's journal behind (`redo`: ahead of) where it
        stands taken, whatever page or Editor tab made it, however long ago:
        its tab shown, the strip or the cell it changed lit for a moment,
        the level restarted. False at either end."""
        self.field()
        if self._save_owed:
            self._save()                # an edit of this frame is a step first
        ws = self.ws
        old = self.program()
        got = ws.history.take_step(FILES, redo)
        if got is None:
            return False
        self.pick = None
        self._landed(got["note"] or _place_of(got["files"]), redo, old)
        self._first()
        self.edits += 1
        self.looks += 1
        self.restarted = _ticks_ms() or 1
        self.hints.rerun()
        ws.editor_app.reload()          # a playtest runs on; a handheld has none
        ws.mark_dirty()
        return True

    def _landed(self, note, redo, old):
        """The place of a step's `note` (`did`) shown; `old` is the program
        the step left."""
        kind, at = note[0], None
        if kind == "kinds":
            at = note[3 if redo else 2]
        if kind == "rules":
            self.tab = "rules"
            if note[1] is not None:
                self.page = note[1]
            page = self._page()
            rows, was = [[s.stmt for s in R.strips(p, page)] for p in (self.program(), old)]
            i = 0
            while i < len(rows) and i < len(was) and rows[i] == was[i]:
                i += 1
            self.flash = (page, min(i, max(0, len(rows) - 1)), _ticks_ms())
            self._show(i)
        elif kind in ("kinds", "sky"):
            self.tab = note[1]
            at = at or (K.SKY, K.BACKDROP)
            self._land_kind(at)
            if self.tab == "rules" and isinstance(at[0], str):
                self.page = at[0]           # a solid switch: its page
        else:
            self.tab = kind
            {"map": self.mapview, "paint": self.paintview, "music": self.musicview}[kind]().landed(*note[1:])

    # -- a tap ---------------------------------------------------------------------

    def pad_roles(self):
        """The band's Y, Moy's hint, where it names one (`Layer.pad_roles`)."""
        return (("Hint", self._hint_asked),) if self.keys and self._hinted() else ()

    def _hint_asked(self):
        self.keys = True
        self.follow_hint()

    def step_tab(self, d):
        """The rail's next (`d` 1) or previous (-1) tab, as a tap on it
        (Q and E, `InputPolicy.tab_step`)."""
        names = [t[0] for t in TABS]
        at = names.index(self.tab) if self.tab in names else 0
        self.tap(("tab", names[(at + d) % len(names)]))
        self.ws.mark_dirty()
        return True

    def tap(self, t):
        """Target `t` (as the draw recorded it) taken."""
        ws = self.ws
        app = ws.editor_app
        kind = t[0]
        if kind == "tab":
            self.pick = None
            if self._music is not None and t[1] != "music" and self._music.heard:
                self._music.quiet()         # Hear's song ends with its page
            self._entered = self.tab != t[1]
            self.tab = t[1]
            self._first()
            return
        if kind == "tab_full":
            app.leave_junior(tab=t[1])
            return
        if kind in _CARRIED and t[1] == K.SKY:
            self.next_sky()
            return
        if kind in _DRAWER:
            v = self._drawers()
            if kind == "drawer":
                v.drawer, v.first = t[1], 0
            elif kind == "new":
                self.new_picture(t[1])
            else:
                v.first = max(0, v.first + t[1])
            return
        if kind == "solid":
            self.pick = None
            self.solid(t[1])
            return
        if kind == "card":
            return
        if kind == "free":
            self.tap(("tab", "map"))
            return
        if kind in ("moy", "hint"):
            self.follow_hint()
            return
        if kind == "goal":
            self.tap(("tab", "rules"))
            self.tap(("page", t[1]))
            return
        if kind == "hintx":
            self.hints.dismiss()
            return
        if kind == "eye":
            m = self.mapview()
            m.show_me = not m.show_me
            return
        if kind == "wide":
            self.did(self.mapview().widen(self.level, t[1]))
            return
        if kind == "pbin":
            key = self.paintview().pic
            n, told = self.kinds().uses(key)
            if n or told:               # worn: asked first
                self.pick = {"kind": "delete", "key": key, "n": n, "strip": -1, "tile": -1,
                             "at": next((r for r, got in self._targets if got == t), None)}
            else:
                self.delete_kind(key)
            return
        if kind == "delete":
            p = self.pick
            self.pick = None
            if t[1] and p is not None and p["kind"] == "delete":
                self.delete_kind(p["key"])
            return
        if kind == "moveto":
            p = self.pick
            self.pick = None
            if p is not None and p["kind"] == "move":
                self.move_kind(p["key"], t[1])
            return
        if kind in _PAINT:
            self.paintview().tap(t)
            return
        if kind in _MUSIC:
            self.musicview().tap(t)
            return
        if kind == "undo":
            self.undo(t[1])
            return
        if kind == "game":
            ws.wm.move_focus("desktop")
            return
        if kind == "play":
            ws.defer(app.junior_play)
            return
        if kind == "level":
            n = t[1]
            if n < 0:
                got = self.mapview().add_level()
                if got is None:
                    return
                n = got[1]
                self.did(got, restart=False)
            self.play_level(n)
            return
        if kind == "dropl":
            got = self.mapview().drop_level()
            if got is not None:
                self.did(got, restart=False)
                self.play_level(got[1] - 1)
            return
        if kind == "stamp":
            m = self.mapview()
            if m.stamp != K.ERASE:
                m.last = m.stamp
            m.stamp = t[1]
            return
        if kind == "grid":
            if self.tab == "map":
                self.stamp_at(self.mapview().cursor_cell())
            return
        if kind == "page":
            self.page = t[1]
            self._see = t
            self.pick = None
            self.strips_view.offset = 0
            return
        if kind == "pan":
            self._pans[t[1]].scroll_by(t[2] * 2 * (TILE + 8) * self.u)
            return
        if kind == "pick":
            self._picked(t[1])
            return
        if kind == "num":
            self._number(t[1])
            return
        if kind == "bin":
            self._bin()
            return
        if kind == "off":
            self.pick = None
            return
        if kind == "grey":
            app.leave_junior(block=t[1])
            return
        if kind in ("counter", "chow", "cnew", "cpicked"):
            self._counter_tap(t)
            return
        # a strip's tile, its +, or "+ rule": its picker, a number tile's numbers
        i, j = t[1], t[2]
        if i >= 0:
            self.touched = (self._page(), i, j)
        if kind == "tile" and j < 0 and i >= 0:
            n = R.when_number(self.strips()[i].stmt)
            if n is not None:               # "reaches n": its number (§2.4)
                lo, hi = R.COUNTER_RANGE
                self.pick = {"kind": "num", "strip": i, "tile": -1, "lo": lo, "hi": hi, "cur": n}
                return
        if kind == "tile" and j >= 0:
            s = self.strips()[i]
            b = s.acts[j]
            if R.action_of(self.program(), b) == "sfx":
                self.pick = {"kind": "snd", "strip": i, "tile": j, "cur": R.number_of(b)}
                return
            if R.number_of(b) is not None and R.action_of(self.program(), b) is not None:
                lo, hi = R.number_range(self.program(), b)
                self.pick = {"kind": "num", "strip": i, "tile": j, "lo": lo, "hi": hi,
                             "cur": R.number_of(b)}
                return
        self.pick = {"kind": kind, "strip": i, "tile": j}

    def _counter_tap(self, t):
        """A tap on the counters row (§2.4): a counter opens the number it
        starts at, its look flips between the number and one each, the +
        opens the pictures a new one can wear, a picture taken is a new
        counter."""
        kind = t[0]
        if kind == "cnew":
            self.pick = {"kind": "cpic", "strip": COUNTERS, "tile": -1}
            return
        self.pick = None
        if kind == "cpicked":
            self.edit(R.add_counter, t[1])
            return
        b = R.counter_of(self.program(), t[1])
        if b is None:
            return
        if kind == "chow":
            self.edit(R.set_counter, t[1], None,
                      R.NUMBER if b["p"].get("show") == R.EACH else R.EACH)
            return
        lo, hi = R.COUNTER_RANGE
        self.pick = {"kind": "cnum", "var": t[1], "strip": COUNTERS, "tile": -1, "lo": lo,
                     "hi": hi, "cur": b["p"].get("start", 0)}

    def counter_pictures(self):
        """The pictures a new counter can wear: the things', then the other
        pictures of the sheet, but those a counter wears already."""
        k = self.kinds()
        have = [b["p"].get("pic") for b in R.counters(self.program())]
        out = []
        for tag in k.tags():
            t = k.tile_of(tag)
            if t is not None and t not in have and t not in out:
                out.append(t)
        fl = self.ws.run.project.flags
        for t in range(len(fl) if fl is not None else 0):
            if t not in have and t not in out and not k.blank(t):
                out.append(t)
        return out

    def follow_hint(self):
        """Moy's hint followed (`Hints.follow`): hint 2, and the page its
        step is on open on the Rules tab, a picker open on it kept; the next
        draw brings the step's strip into view and puts the focus on the
        spot the hand points at (`_seek`)."""
        page = self.hints.follow()
        tab = self.hints.step_tab()
        if tab is not None and tab != self.tab:
            self.tap(("tab", tab))
        if page is not None and not self.hints.there():
            self.tap(("tab", "rules"))
            self.tap(("page", page))
        self._seek = True
        self.ws.mark_dirty()

    def _hinted(self):
        """Whether Moy has a hint to give: one showing, or the level's."""
        return self.hints.current() is not None or self.hints.challenge(self.level) is not None

    def _picked(self, key):
        """A tile picked in the open picker; the keys go on at the strip's +
        after a new rule or action, else at the tile."""
        p = self.pick
        self.pick = None
        if p is None:
            return
        pg = self._page()
        kind, i, j = p["kind"], p["strip"], p["tile"]
        if kind == "rule":
            i = self.edit(R.add_rule, pg, key)
        elif kind == "tile" and j < 0:
            i = self.edit(R.set_trigger, pg, i, key)
        elif kind == "tile":
            self.edit(R.set_action, pg, i, j, key)
        elif kind == "add":
            self.edit(R.add_action, pg, i, key)
            j = len(self.strips()[i].acts) - 1
        if i is not None:
            self.touched = (pg, i, j if kind != "rule" else -1)
            self._see = self._home = ("add", i, -1) if kind in ("rule", "add") else ("tile", i, j)

    def sound_picked(self, n):
        """The Sounds picker's sound `n` (an index of the cart's bank) taken
        as its tile's sound."""
        p = self.pick
        self.pick = None
        if p is not None and p["kind"] == "snd" and n != p["cur"]:
            self.edit(R.set_number, self._page(), p["strip"], p["tile"], n)

    def _number(self, v):
        p = self.pick
        self.pick = None
        if p is not None and p["kind"] == "cnum":
            if v != p["cur"]:
                self.edit(R.set_counter, p["var"], v)
            return
        if p is not None and v != p["cur"]:
            self.edit(R.set_number, self._page(), p["strip"], p["tile"], v)

    def _bin(self):
        """The picker's bin: the tile it was opened from gone, or from a
        trigger, the rule."""
        p = self.pick
        self.pick = None
        if p is None:
            return
        pg = self._page()
        if p["kind"] == "cnum":
            self.edit(R.remove_counter, p["var"])
            self._home = ("cnew",)
            return
        i, j = p["strip"], p["tile"]
        n = len(self.strips())
        if j >= 0 and p["kind"] in ("tile", "num", "snd"):
            self.edit(R.remove_action, pg, i, j)
        else:
            self.edit(R.remove_rule, pg, i)
        ss = self.strips()
        if len(ss) < n:                     # the rule too: a level's start goes with its last tile
            self._home = ("tile", i - 1, -1) if i else ("rule", -1, -1)
        else:
            self._home = ("tile", i, j) if j < len(ss[i].acts) else ("add", i, -1)
        self._see = self._home

    def _show(self, i):
        """Strip `i` brought into the page's view."""
        g = getattr(self, "_geo", None)
        if g:
            self.strips_view.scroll_to_show(i * g[3], g[3])

    # -- the pointer -------------------------------------------------------------

    def _at(self, px, py):
        for k in range(len(self._targets) - 1, -1, -1):
            (x, y, w, h), t = self._targets[k]
            if x <= px < x + w and y <= py < y + h:
                return t, (x, y, w, h)
        return None, None

    def handle_pointer(self, px, py, click):
        """A press finds its target; its release takes it, unless it was held
        long enough to show the tile's word. A press in the editor gives the
        keys back from the game. A press whose release came in the same
        frame (`web_input.frame_cut`) is a click: its release is taken with
        it, as the toolkit takes one (`ui_host`'s `point`)."""
        ws = self.ws
        down = ws.pointer.down
        if click:
            if self._paint is not None and self._paint.drawing:
                self._pen_up()
            self.keys = False
            self.hints.card = False         # the first open's card goes at the first tap
            if ws.wm.input_holder() == "desktop":
                ws.wm.move_focus("menu")
            self._from = (px, py)
            going = [sv for sv in [self.cards_view] + self._sliding if sv.animating]
            on = self._on_list()
            if going or on and self.list.moving:   # the press that stops a coasting row takes no tile
                for sv in going:
                    sv.stop()
                if on:
                    self.list.point(px, py, True)
                self._press = None
                return True
            if on:
                self.list.point(px, py, True)
            t, r = self._at(px, py)
            self._press = (t, r, _ticks_ms())
            self.held = None
            self.carry = None
            self._swipe = None
            if t is not None and t[0] == "grid":
                self._grid().press(px, py)
            if down:
                ws.mark_dirty()
                return True
        if not click and self._on_list():
            self.list.point(px, py, False)
        p = self._press
        if p is None:
            return False
        t, r, at = p
        if t is not None and t[0] == "grid":
            g = self._grid()
            if down:
                if g.drag(px, py):
                    ws.mark_dirty()
                return True
            self._press = None
            got = g.release(px, py)
            if self.tab == "map":
                self.stamp_at(got)
            else:
                self.did(got)
            ws.mark_dirty()
            return True
        if self._swiped(px, py, down):
            if not down:
                self._press = self._swipe = None
            ws.mark_dirty()
            return True
        if t is not None and t[0] in _CARRIED and t[1] not in K.STAYS:
            if down and self.carry is None and max(abs(px - self._from[0]),
                                                   abs(py - self._from[1])) >= DRAG * self.u:
                self.carry = (t[1], px, py)
                self.held = None
            if self.carry is not None:
                if down:
                    self.carry = (self.carry[0], px, py)
                else:
                    key = self.carry[0]
                    self._press = self.carry = None
                    d, _r = self._at(px, py)
                    if d is not None and d[0] == "drawer":
                        self.move_kind(key, d[1])
                ws.mark_dirty()
                return True
        if down:
            if self.held is None and t is not None and t[0] in _WORDY \
                    and _ticks_diff(_ticks_ms(), at) >= HOLD_MS:
                self.held = (r, self.word_of(t))
                ws.mark_dirty()
            elif self.held is None:
                ws.request_frame()
            return True
        self._press = None
        if self.held is not None:
            self.held = None
        elif t is not None:
            self.tap(t)
        elif self.pick is not None:
            self.pick = None
        ws.mark_dirty()
        return True

    def _on_list(self):
        """Whether the press at hand began on the strips, no picker over them."""
        r = self.list_rect()
        if r is None or self.pick is not None:
            return False
        x, y, w, h = r
        return x <= self._from[0] < x + w and y <= self._from[1] < y + h

    def _swiped(self, px, py, down):
        """Whether the press slides Rules: across, the long row it began on;
        up and down, the strips, or an open picker's cards, where they are
        more than fit."""
        s = self._swipe
        if s is None:
            fx, fy = self._from
            dx, dy = abs(px - fx), abs(py - fy)
            if not down or self.tab != "rules" or max(dx, dy) < DRAG * self.u:
                return False
            sv = self.strips_view if self.pick is None else self.cards_view
            for sv in (self._sliding if dx >= dy and self.pick is None else
                       (sv,) if dy > dx and sv.content > sv.view[3] else ()):
                x, y, w, h = sv.view
                if x <= fx < x + w and y <= fy < y + h:
                    break
            else:
                return False
            self.held = None
            s = self._swipe = sv
            s.drag_start(fx if s.horizontal else fy)
        if s is self.strips_view:
            return True                     # its page has the press
        if down:
            s.drag_move(px if s.horizontal else py, int(self._dt * 1000))
        else:
            s.drag_end()
        return True

    def _coast(self, sv):
        """Region `sv` on by this frame's time while it moves on its own."""
        if sv.animating:
            sv.tick(int(self._dt * 1000))
            self.ws.request_frame()

    def _slide(self, cv, th, key, view, total, at, u):
        """A row `total` wide in `view` (x, y, w, h), slid to show its span
        `at` ((from, width), or None), between ‹ and › where it runs past:
        (the x its first pixel is at, the x and width it shows in)."""
        x, y, w, h = view
        if total <= w:
            return x, x, w
        x, w = x + 28 * u, w - 56 * u
        sv = self.slid(key, (x, y, w, h), total)
        self._coast(sv)
        if at is not None:
            sv.stop()
            sv.scroll_to_show(at[0], at[1])
        self._sliding.append(sv)
        for name, r, live in self._ends(sv):
            self.small(cv, name, r, th["ink"] if live else th["ink_dim"])
            if live:
                self._target(r, ("pan", key, -1 if name == "arrow_left" else 1))
        return x - sv.offset, x, w

    def _ends(self, sv):
        """The ‹ and › of slid row `sv`: (picture, rect, whether it runs on there)."""
        u = self.u
        x, y, w, h = sv.view
        return (("arrow_left", (x - 28 * u, y, 24 * u, h), sv.offset > 0),
                ("arrow_right", (x + w + 4 * u, y, 24 * u, h), sv.offset < sv.content - w))

    def slid(self, key, view, total):
        """Row `key`'s ScrollRegion: `total` wide in `view`."""
        sv = self._pans.get(key)
        if sv is None:
            sv = self._pans[key] = _ui.ScrollRegion(True)
        sv.set(view, total)
        return sv

    @staticmethod
    def slid_bar(cv, th, sv, x, y, u):
        """How much of a slid row shows, and where: a line under it at `y`,
        `x` its surface's left."""
        x += sv.view[0]
        w = sv.view[2]
        cv.rect(x, y, w, 2 * u, th["border"])
        cv.rect(x + sv.offset * w // sv.content, y, w * w // sv.content, 2 * u, th["value"])

    def _shown(self, r, x, w, t, row):
        """Stop `t` at `r` of a row that shows in `w` from `x`: a focus stop
        of `row`, and a target as far as it shows. Whether it does."""
        row.append((r, t))
        x0, x1 = max(r[0], x), min(r[0] + r[2], x + w)
        if x1 <= x0:
            return False
        self._target((x0, r[1], x1 - x0, r[3]), t)
        return True

    def _grid(self):
        return self.paintview() if self.tab == "paint" else self.mapview()

    def word_of(self, t):
        """The word of a tile target."""
        if t[0] in _PAINT:
            return self.paintview().word(t)
        if t[0] in _MUSIC:
            return self.musicview().word(t)
        if t[0] in ("stamp", "drawer", "new", "moveto"):
            k = self.kinds()
            w = k.word(t[1]) if t[0] == "stamp" else K.WORD[t[1]]
            return "new " + w if t[0] == "new" else w
        if t[0] in ("eye", "wide", "dropl"):
            return self.mapview().word(t)
        if t[0] == "pbin" or t[0] == "delete":
            return "delete" if t[0] == "pbin" or t[1] else "keep"
        if t[0] == "solid":
            return "solid: on" if self.kinds().solid(t[1]) else "solid: off"
        if t[0] in ("counter", "chow"):
            b = R.counter_of(self.program(), t[1])
            if b is None:
                return t[1]
            if t[0] == "chow":
                return "shows one each" if b["p"].get("show") == R.EACH else "shows the number"
            return t[1] + " starts at " + str(b["p"].get("start", 0))
        if t[0] == "cnew":
            return "a new counter"
        if t[0] == "level":
            return "level %d" % (t[1] + 1)
        if t[0] == "cpicked":
            return "this picture"
        prog = self.program()
        if t[0] == "pick":
            key = t[1]
            ai = R.action_info(key)
            return ai[2] if ai is not None else trigger_word(key)
        i, j = t[1], t[2]
        s = self.strips()[i]
        if j < 0:
            n = R.when_number(s.stmt)
            w = trigger_word(s.when) if s.when else "no tile in Junior"
            return w + " " + str(n) if n is not None and type(w) is str else w
        b = s.acts[j]
        a = R.action_of(prog, b)
        return self._action_word(a, b) if a else "no tile in Junior"

    def _action_word(self, a, b):
        w = R.action_info(a)[2]
        n = R.number_of(b)
        return w + " " + str(n) if n is not None and a != "sfx" and a != "music" else w

    # -- the keys ------------------------------------------------------------------

    def back(self):
        """B, and Esc as the console's back (`EditorDesk.back`): the open
        picker closes; else the keys go between Paint's picture and its
        tools, the Map's grid and its stamps, and on the others up, to whose
        rules and then the page's tab, and never out of Junior. False where
        the keys are not in use."""
        if self.pick is not None:
            self.pick = None
        elif not self.keys or not self._rows:
            return False
        else:
            r, c = self._at_focus()
            on = self._rows[r][c][1]
            home = ("tab", self.tab)
            if self.tab == "paint":
                if not self.paintview().drawing:
                    self._focus_on(self.paintview().tool_target() if on == ("grid",)
                                   else ("grid",))
            elif self.tab == "map":
                m = self.mapview()
                if on != ("grid",):
                    self._focus_on(("grid",))
                elif not self._focus_on(("stamp", m.stamp)):
                    self._focus_on(("drawer", m.drawer))
            elif on != home:
                self._focus_on(("page", self._page())
                               if self.tab == "rules" and on[0] not in ("page", "tab") else home)
        self.ws.mark_dirty()
        return True

    def page_keys(self, i, take):
        """The keys that mean one thing on every page of both Juniors
        (docs/media/junior_small_2026-12.md section 5), each a target handed
        to `take`: M and a pad's Y are Moy, Z undoes, P plays, H and X hear
        the song, X the Map's eraser and Paint's next tool. Whether one was
        pressed."""
        ch = getattr(i, "typed", 0) | 0x20
        x = i.pressed("x")
        on = self.tab if self.pick is None else None
        if i.pressed("y") or ch == 0x6D:
            self.keys = True
            take(("moy",))
        elif on == "music" and (x or ch == 0x68):
            take(("hear",))
        elif on == "map" and x:
            m = self.mapview()
            take(("stamp", m.last if m.stamp == K.ERASE else K.ERASE))
        elif on == "paint" and x:
            self.paintview().next_tool()
        elif ch == 0x7A:
            if self.can_undo():
                take(("undo", False))
        elif ch == 0x70:
            take(("play",))
        else:
            return False
        self.ws.mark_dirty()
        return True

    def can_undo(self, redo=False):
        """Whether Undo (`redo`: Redo) has a step: an edit not saved yet is
        one, a level played again (no note) is not. There is none, with a
        change the store refused (`HistoryRouter.journal_both`)."""
        if self._save_owed and self._note is not None and not self.ws.run.project.unsaved:
            return not redo
        return self.ws.history.journal_both(FILES)[redo]

    def handle_input(self, i):
        """The arrows move the focus (`_step`), on a page's grid its cell
        (held, it runs on), A or Enter picks, B or Esc goes back; the rest
        are `page_keys`."""
        pv = self._paint
        if pv is not None and pv.drawing:
            # A down on the picture: a stroke, over the pixels the arrows cross
            if _held(i):
                self._grid_keys(i)
            else:
                self._pen_up()
            return True
        ak = self._akey
        if ak is not None:
            # A on a stamp: let go it is a tap; held, the drawers to move it to
            if _held(i):
                if _ticks_diff(_ticks_ms(), ak[1]) >= HOLD_MS:
                    self._akey = None
                    self.pick = {"kind": "move", "key": ak[0][1], "strip": -1, "tile": -1,
                                 "at": ak[2]}
                    self.ws.mark_dirty()
                return True
            self._akey = None
            self.tap(ak[0])
            self.ws.mark_dirty()
            return True
        wy = getattr(i, "wheel_y", 0) or 0
        if wy and self.tab == "rules":              # a row a notch
            sv = self.cards_view
            if self.pick is None:
                if self.list_rect() is not None:
                    self.list.wheel(wy)
            elif sv.content > sv.view[3]:
                sv.step(wy, (CELL + CELL_GAP) * self.u)
            self.ws.mark_dirty()
            return True
        if self.page_keys(i, self.tap):
            return True
        if self.keys and self._grid_keys(i):
            return True
        moved = None
        for name, d in (("left", (0, -1)), ("right", (0, 1)), ("up", (-1, 0)),
                        ("down", (1, 0))):
            if i.pressed(name):
                moved = d
        pick = i.pressed("a") or i.pressed("run")
        back = i.pressed("b") or i.pressed("stop")
        if moved is None and not pick and not back:
            return False
        self.hints.card = False
        ws = self.ws
        first = not self.keys
        self.keys = True
        if self._rows:
            r, c = self._at_focus()
            self._see = self._rows[r][c][1]
        ws.mark_dirty()
        if first and not back:
            return True                 # the first press shows where the focus is
        rows = self._rows
        if back:
            self.back()
            return True
        if not rows:
            return True
        if moved is not None:
            self._step(moved[0], moved[1])
            self._see = self._rows[self.focus[0]][self.focus[1]][1]
            return True
        r, c = self._at_focus()
        rect, t = rows[r][c]
        if t == ("grid",) and self.tab == "paint":
            self.paintview().pen_down()
            return True
        if self.pick is None:
            self._home = t              # where a picker it opens gives the focus back
            if t[0] in _CARRIED and t[1] not in K.STAYS:
                self._akey = (t, _ticks_ms(), rect)
                return True
        self.tap(t)
        return True

    # -- the focus -------------------------------------------------------------------

    def _at_focus(self):
        """The focus, kept on a stop the last draw placed: (row, stop)."""
        rows = self._rows
        r = min(self.focus[0], len(rows) - 1)
        return r, max(0, min(self.focus[1], len(rows[r]) - 1))

    def _on_grid(self):
        """Whether the focus is on the open page's grid (Map, Paint)."""
        if self.pick is not None or not self._rows:
            return False
        r, c = self._at_focus()
        return self._rows[r][c][1] == ("grid",)

    def _pen_up(self):
        """The keys' stroke on the picture let go, one step of Undo."""
        self.did(self.paintview().release())
        self.ws.mark_dirty()

    def _grid_keys(self, i):
        """The arrows on the page's grid: its cell moves, and a held one runs
        on to the grid's edge. A fresh press past the edge is the focus's."""
        if not self._on_grid():
            return False
        dx = i.steps("right") - i.steps("left")
        dy = i.steps("down") - i.steps("up")
        if not (dx or dy):
            return False
        fresh = i.pressed("left") or i.pressed("right") or i.pressed("up") or i.pressed("down")
        if not self._grid().nudge(dy, dx, fresh) and fresh:
            return False
        self.ws.mark_dirty()
        return True

    def _step(self, dr, dc):
        """The focus one stop `dr` down or `dc` right, as the page is drawn:
        the rail and the game over its Play are columns, up and down in them,
        left of the page and right of it; the page's rows go up and down, to
        the stop nearest across, and past a row's end is the column there.
        An open picker keeps the focus."""
        rows = self._rows
        r, c = self._at_focus()
        last = len(rows) - 1
        game = last > 0 and self.pick is None and rows[last][0][1][0] in ("game", "play")
        top = last - 1 if game else last            # the page's last row
        way = self.paintview().beside(r, dr, dc) \
            if self.tab == "paint" and self.pick is None and 0 < r <= top else None
        if type(way) is int:
            dr = way - r
        if way is not None and dc and not 0 <= c + dc < len(rows[r]):
            r, c = self._beside(way[0], way[1], 0 if dc > 0 else -1)
        elif self.pick is None and (r == 0 or r > top):
            if dr:
                c = max(0, min(len(rows[r]) - 1, c + dr))
            elif (dc > 0) == (r == 0):
                r, c = self._beside(1, top, -1 if r else 0)
        elif dr:
            if 1 <= r + dr <= top:
                x, _y, w, _h = self._focus_rect()
                x += min(w, TILE * self.u) // 2
                r += dr
                c = min(range(len(rows[r])), key=lambda k: max(
                    rows[r][k][0][0] - x, x - rows[r][k][0][0] - rows[r][k][0][2], 0))
        elif 0 <= c + dc < len(rows[r]):
            c += dc
        elif self.pick is None:
            if dc < 0:
                r, c = 0, self._level_with(rows[0])
            elif game:
                r, c = last, self._level_with(rows[last])
        self.focus = (r, c)

    def _off_by(self, rect):
        """How far `rect` is above or below the middle of the focus's."""
        _x, y, _w, h = self._focus_rect()
        y += h // 2
        return max(rect[1] - y, y - rect[1] - rect[3], 0)

    def _level_with(self, col):
        """The stop of column `col` level with the focus."""
        return min(range(len(col)), key=lambda k: self._off_by(col[k][0]))

    def _beside(self, a, b, end):
        """(row, stop) of the page's rows `a` to `b` level with the focus,
        at their first (`end` 0) or last (-1) stop."""
        rows = self._rows
        r = min(range(a, b + 1), key=lambda k: self._off_by(rows[k][end][0]))
        return r, end % len(rows[r])

    def _focus_rect(self):
        """The focused stop's rect, on a page's grid its cell's."""
        r, c = self._at_focus()
        return self._grid().cursor_rect() if self._on_grid() else self._rows[r][c][0]

    def _refocus(self):
        """After a draw that changed what the keys walk: into a picker as it
        opens, on what it was opened for (or where Moy's hand points), and
        back on its tile as it closes; on a page as its tab opens, but where
        the keys are on the rail."""
        picking = self.pick is not None
        was, self._picking = self._picking, picking
        entered, self._entered = self._entered, False
        if not self.keys:
            return
        if picking and not was:
            self.focus = (1, 0)
            if not self._to_spot():
                self._focus_on(self._current())
        elif was and not picking:
            self._focus_on(self._home)
        elif entered and self.focus[0]:
            self.focus = (1, 0)
            self._focus_on(("grid",))

    def _focus_on(self, t):
        """The focus on target `t`, where a stop has it. Whether one did."""
        for r, row in enumerate(self._rows):
            for c, (_rect, got) in enumerate(row):
                if got == t:
                    self.focus = (r, c)
                    return True
        return False

    def _current(self):
        """The open picker's target for what is there now."""
        p = self.pick
        kind, i, j = p["kind"], p["strip"], p["tile"]
        if kind in ("num", "cnum"):
            return ("num", p["cur"])
        if kind != "tile":
            return None
        s = self.strips()[i]
        return ("pick", s.when if j < 0 else R.action_of(self.program(), s.acts[j]))

    # -- drawing -------------------------------------------------------------------

    def look(self, cv, th):
        """A frame begins, on `cv` in theme `th`: the open cart's field read,
        its level and its first step found, and the page's sound carried on."""
        self.th, self.cv, self.u = th, cv, UNIT
        self.field()
        self._open_level()
        self.hints.steps()
        m = self._music
        if m is not None:
            if m.recorder is not None and (self.pick is None or self.pick["kind"] != "snd"):
                m.rec_close()
            m.tick()

    def draw(self, cv, th, lay, dt):
        """The frame in the content rect at Junior's one unit: the ground,
        the rail, the work area, the game's column (the game's frame, what
        is under it and Moy) or, where the rect has no room for it, the Play
        column, under keys the hint strip along the foot, the open picker,
        the focus ring and a held tile's word."""
        self._targets = []
        self._sliding = []
        self._slid = False
        self._dt = dt
        rows = self._rows = []
        ws = self.ws
        if not self._run_owed and not ws.editor_app.playing():
            self._run_owed = True
            ws.defer(self._run)
        u = UNIT
        x0, y0 = lay.cx, lay.cy
        W, H = lay.cw, lay.ch
        self.look(cv, th)
        cv.rect(x0, y0, W, H, th["panel"])
        # the rail: its tabs as big as the height holds, Undo and Redo at its foot
        pitch = max(TAB_MIN + 12, min(TAB_PITCH, (H // u - TAB_TOP - 2 * HIST_PITCH) // 4))
        tab = (pitch - 12) * u
        rw = tab + 24 * u
        cv.rect(x0, y0, rw, H, th["surface"])
        cv.rect(x0 + rw, y0, u, H, th["border"])
        rail = []
        for n, (key, glyph, _w) in enumerate(TABS):
            r = (x0 + 12 * u, y0 + (TAB_TOP + n * pitch) * u, tab, tab)
            on = key == self.tab
            cv.rrect(r[0], r[1], r[2], r[3], _ui.corner(14 * u), self.plate(on)[0],
                     self.plate(on)[1], 2 * u if on else _ui.rim(2 * u))
            self.pic(cv, glyph, r, self.plate(on)[2])
            self._target(r, ("tab", key), rail)
        for n, glyph in enumerate(("undo", "redo")):
            redo = n == 1
            live = self.can_undo(redo)
            r = (x0 + 12 * u, y0 + H - (HIST_PITCH * (2 - n) + 4) * u, tab, HIST_H * u)
            cv.rrect(r[0], r[1], r[2], r[3], _ui.corner(14 * u), th["surface_alt"], th["border"], _ui.rim(2 * u))
            self.pic(cv, glyph, r, th["ink"] if live else th["ink_dim"])
            if live:
                self._target(r, ("undo", redo), rail)
        rows.append(rail)
        # the game's column right where the rect holds it beside the
        # narrowest work area, else the Play column; the work area between;
        # under keys the hint strip's row along the foot, under both
        wx = x0 + rw + 16 * u
        foot = HINT_H * u if self.keys else 0
        full = (x0 + W - wx >= (WORK_MIN + 12 + GAME_W + 16) * u
                and H - foot >= GAME_COL_H * u)
        self.full = full
        if full:
            cx = x0 + W - (16 + GAME_W) * u
        else:
            cx = x0 + W - (16 + PLAY_COL) * u
        ww = cx - 12 * u - wx
        wy, wh = y0 + 12 * u, H - 24 * u - foot
        if full:
            self._game(cv, th, cx, y0 + 18 * u, wy + wh,
                       None if self.keys else y0 + H - MOY_ROOM * u, u)
        else:
            self._play_tile(cv, th, cx, y0 + 18 * u, u)
        if self.tab == "map":
            self.mapview().draw(cv, th, wx, wy, ww, wh, u)
        elif self.tab == "paint":
            self.paintview().draw(cv, th, wx, wy, ww, wh, u)
        elif self.tab == "music":
            self.musicview().draw(cv, th, wx, wy, ww, wh, u)
        else:
            self._rules(cv, th, wx, wy, ww, wh, u)
        # the game's row of stops: the game, Play (README's focus order, 4)
        if full:
            rows.append([(self._game_r, ("game",)), (self._play_r, ("play",))])
        else:
            rows.append([(self._play_r, ("play",))])
        if self.keys:
            _ui.hints(cv, th, (wx - 8 * u, y0 + H - foot - 4 * u, x0 + W - wx, foot),
                      self._key_hints(), True, answer=False)
        else:
            self._moy(cv, th, x0 + W, y0 + H, self._play_r[1] + self._play_r[3], full, u)
        if self.pick is not None:
            self._picker(cv, th, wx, wy, ww, wh, u)
        if self.carry is not None:
            self._carried(cv, th, u)
        self._refocus()
        self._see = None
        if self._seek:
            self._seek = False
            self._to_spot()
        if self.keys:
            if self._on_grid() and self.tab == "paint":
                _ui.cursor(cv, self._focus_rect())
            else:
                self._ring(cv, th, u)
        self._hand(cv, th, (x0 + W, y0 + H), u)
        if self.held is not None:
            self._held(cv, th, u)

    def _key_hints(self):
        """The hint strip's items for where the focus is."""
        if self.keys and self.pick is None and self.focus[0] > 0 and self.tab in _GRID_HINTS:
            got = _GRID_HINTS[self.tab][not self._on_grid()]
        else:
            got = _PAD_HINTS
        return got + _MOY_HINT if self._hinted() else got

    def _target(self, r, t, row=None):
        self._targets.append((r, t))
        if row is not None:
            row.append((r, t))

    def _to_spot(self):
        """The focus on the stop the hint's hand points at. Whether it has
        one."""
        got = self.hints.pointed()
        if got is not None:
            for r, row in enumerate(self._rows):
                for c, (rect, _t) in enumerate(row):
                    if rect == got[0]:
                        self.focus = (r, c)
                        return True
        return False

    def _ring(self, cv, th, u):
        self.focus = self._at_focus()
        x, y, w, h = self._focus_rect()
        g = 3 * u
        cv.rrect(x - g, y - g, w + 2 * g, h + 2 * g, _ui.corner(min(14 * u, h // 4)), None, th["accent"], 2 * u)

    # -- the game --------------------------------------------------------------------

    def _game(self, cv, th, gx, gy, floor, moy, u):
        """The live game at 320x240 in a frame that wears the play ink while
        the game has the keys; under it the keys' pill, or the touch pad
        where the column holds it above `floor`, and Play, ending above
        `moy` where the pad and Play still fit there, so Moy's bubble shows
        under them (`_moy`)."""
        ws = self.ws
        keys = ws.wm.input_holder() == "desktop"
        play = self.tint(PLAY)[0]
        cv.rrect(gx - 4 * u, gy - 4 * u, (GAME_W + 8) * u, (GAME_H + 8) * u, _ui.corner(12 * u),
                 th["surface_alt"], play if keys else th["border"], (3 if keys else 2) * u)
        # the Run slot centres the game at the largest whole scale inside its
        # 4-unit pad: 320x240 for a 160x120 cart, as for a 320x240 one
        self.desk._game(cv, th, (gx - 4 * u, gy - 4 * u, (GAME_W + 8) * u, (GAME_H + 8) * u), u)
        g = self._game_r = (gx, gy, GAME_W * u, GAME_H * u)
        self._target(g, ("game",))
        # the pill: where the keys are, or that an edit restarted the level;
        # on a touch console, where the column holds it with Play under it,
        # the touch pad in its place (Q9)
        px, py = gx - 4 * u, gy + (GAME_H + 10) * u
        pw, ph = (GAME_W + 8) * u, PILL_H * u
        left = floor - py - (PAD_H + 10) * u
        if moy is not None and moy - py - (PAD_H + 10) * u >= PLAY_MIN * u:
            left = min(left, moy - py - (PAD_H + 10) * u)
        ox, oy = self.desk._origin()
        if left >= PLAY_MIN * u and ws.tpad.row(cv, th["panel"], px, py, pw, PAD_H * u, ox, oy):
            ph = PAD_H * u
            hp = min(PLAY_H * u, left)
        else:
            self._pill(cv, th, px, py, pw, ph, keys, play, u)
            hp = PLAY_H * u
        self._play_face(cv, th, (px, py + ph + 10 * u, pw, hp), u)

    def _pill(self, cv, th, px, py, pw, ph, keys, play, u):
        fresh = self.restarted and _ticks_diff(_ticks_ms(), self.restarted) < RESTART_MS
        cv.rrect(px, py, pw, ph, _ui.corner(ph // 2), th["surface_alt"],
                 play if keys else th["border"], 2 * u if keys else _ui.rim(2 * u))
        ink = play if keys else th["ink_dim"]
        if fresh:
            self.small(cv, "rotate", (px + 8 * u, py + 5 * u, 24 * u, 24 * u), th["value"])
            _ui.label(cv, (px + 42 * u, py, pw - 52 * u, ph), "the level starts again",
                      th["value"])
            self.ws.request_frame()
        elif keys:
            self.small(cv, "run", (px + 8 * u, py + 5 * u, 24 * u, 24 * u), ink)
            self.small(cv, "key", (px + 34 * u, py + 5 * u, 24 * u, 24 * u), ink)
            _ui.label(cv, (px + 66 * u, py, pw - 76 * u, ph), "game has the keys", ink)
        else:
            self.small(cv, "game", (px + 8 * u, py + 5 * u, 24 * u, 24 * u), ink)
            if self.keys:
                _ui.hints(cv, th, (px + 38 * u, py, pw - 48 * u, ph), _PLAY_KEYS, True,
                          answer=False)
            else:
                _ui.label(cv, (px + 46 * u, py, pw - 56 * u, ph), "tap the game to play it",
                          ink)

    def _play_tile(self, cv, th, x, y, u):
        """Play alone, where the content rect has no room for the game."""
        self._game_r = None
        self._play_face(cv, th, (x, y - 4 * u, PLAY_COL * u, PLAY_COL * u), u)

    def _play_face(self, cv, th, r, u):
        """Play, the game full screen from this level: the play ink, the
        play sign in the full-screen corners."""
        self._play_r = r
        fill, edge, ink = self.tint(PLAY)
        cv.rrect(r[0], r[1], r[2], r[3], _ui.corner(18 * u), fill, edge, 2 * u)
        self.pic(cv, "play_full", r, ink)
        self._target(r, ("play",))

    # -- the rules ---------------------------------------------------------------------

    def tint(self, kind):
        """(fill, edge, ink) of `kind` in the live theme (junior_way.tint)."""
        return junior_way.tint(self.ws, kind)

    def plate(self, on):
        """`tint` of a button's plate, chosen or not."""
        return self.tint(CHOSEN if on else PLATE)

    def _rules(self, cv, th, x, y, w, h, u):
        """Whose rules (a tab a thing, then the level), then a strip a rule
        and the "+ rule" strip. What does not fit slides: the strips up and
        down, a long strip and the tabs across."""
        prog = self.program()
        pg = self._page()
        who = []
        shown = self.shown_pages()
        wide = (230 if self.words else 150) * u
        narrow = max(48 * u, min(64 * u, (w - wide) // max(1, len(shown) - 1) - 10 * u))
        k = self.hints.goal_level()
        ringed = self.hints.challenge(k).get("page") if k is not None else None
        see = self._see
        at = open_at = 0
        for n, (key, _tag) in enumerate(shown):
            open_at = n if key == pg else open_at
            at = n if see == ("page", key) else at
        before = narrow + 10 * u
        tx, vx, vw = self._slide(
            cv, th, "pages", (x, y, w, WHO_H * u), (len(shown) - 1) * before + wide,
            (at * before + (wide - narrow if at > open_at else 0),
             wide if at == open_at else narrow) if see is not None and see[0] == "page" else None, u)
        if vw < w:
            cv.clip(vx, y - 4 * u, vw, (WHO_H + 8) * u)
        for key, tag in shown:
            on = key == pg
            tw = wide if on else narrow
            r = (tx, y, tw, WHO_H * u)
            if key == ringed:                       # the page whose fix the level wants
                g = 4 * u
                cv.rrect(r[0] - g, r[1] - g, r[2] + 2 * g, r[3] + 2 * g, _ui.corner(15 * u), None,
                         th["value"], 3 * u)
            cv.rrect(r[0], r[1], r[2], r[3], _ui.corner(12 * u), self.plate(on)[0],
                     self.plate(on)[1], 2 * u if on else _ui.rim(2 * u))
            ink = self.plate(on)[2]
            if tag is None:
                self.mark(cv, "level", (tx + 8 * u, y + 8 * u, 28 * u, 28 * u), ink)
            else:
                sx = tx + (12 * u if on else (tw - 32 * u) // 2)
                self._sprite(cv, tag, sx, y + 6 * u, 4 * u)
                if not self.kinds().placed(tag):      # its kind has no thing on any level
                    self._dashed(cv, (sx - 4 * u, y + 2 * u, 40 * u, 40 * u), ink, u)
            if on:
                self.small(cv, "blocks", (tx + 48 * u, y + 10 * u, 24 * u, 24 * u), ink)
                if self.words:
                    word = "The level's rules" if tag is None else tag[:1].upper() + tag[1:] + "'s rules"
                    _ui.label(cv, (tx + 78 * u, y, tw - 86 * u, WHO_H * u), word, ink)
                else:
                    self.mark(cv, "then", (tx + 78 * u, y + 10 * u, 24 * u, 24 * u), ink)
                    f, e, _i = self.tint(R.WHEN)
                    cv.rrect(tx + 110 * u, y + 12 * u, 20 * u, 20 * u, _ui.corner(5 * u), f, e, u)
            self._shown(r, vx, vw, ("page", key), who)
            tx += tw + 10 * u
        cv.clip()
        self._rows.append(who)
        sy = y + (WHO_H + 10) * u
        if pg != R.LEVEL and pg != self.hero() and self.kinds().tile_of(pg) is not None:
            sy = self._solid_row(cv, th, pg, x, sy, u)
        if pg == R.LEVEL:
            sy = self._counters(cv, th, x, sy, w, u)
        ss = R.strips(prog, pg)
        pitch = (STRIP_H + STRIP_GAP) * u
        fits = max(1, (y + h - sy - 48 * u) // pitch)
        self._geo = (x, sy, w, pitch, fits)
        sv = self.strips_view
        sv.set((x, sy, w + 8 * u, fits * pitch), len(ss) * pitch)
        self._ss = [(s, self._stops(prog, s, i)) for i, s in enumerate(ss)]
        if self._seek and self.hints.there():
            got = self.hints.pointed([(t, t) for _s, row in self._ss for t in row])
            see = got[0] if got is not None else None
        edited = self.pick["strip"] if self.pick is not None else -1
        for i, (_s, row) in enumerate(self._ss):
            if see in row or i == edited:
                sv.scroll_to_show(i * pitch, pitch)
            _tiles, slid = self._tiles(i)
            if slid is not None:
                self._coast(slid)
                if see in row[1:]:
                    slid.stop()
                    slid.scroll_to_show((row.index(see) - 1) * self._tile_step(), TILE * u)
                self._sliding.append(slid)
        flash = self.flash
        if flash is not None and (flash[0] != pg or _ticks_diff(_ticks_ms(), flash[2]) > FLASH_MS):
            flash = self.flash = None
        if flash is not None:
            self.ws.request_frame()
        self._put = (len(self._rows), 0, len(self._targets), 0)
        self._scrolled(1)
        sy += min(len(ss), fits) * pitch
        # "+ rule"
        r = (x, sy, w, 40 * u)
        self._dashed(cv, r, th["border"], u)
        self.small(cv, "plus", (x + 12 * u, sy, 24 * u, 40 * u), th["ink_dim"])
        f, e, _i = self.tint(R.WHEN)
        cv.rrect(x + 44 * u, sy + 10 * u, 20 * u, 20 * u, _ui.corner(5 * u), f, e, u)
        self.mark(cv, "then", (x + 70 * u, sy, 24 * u, 40 * u), th["ink_dim"])
        if self.words:
            _ui.label(cv, (x + 100 * u, sy, 200 * u, 40 * u), "a new rule", th["ink_dim"])
        self._target(r, ("rule", -1, -1), [])
        self._rows.append([(r, ("rule", -1, -1))])

    def _solid_row(self, cv, th, tag, x, y, u):
        """A thing's solid switch at its page's top (§5): its picture with
        Moy standing on it on Ground's firm edge, lit while on; the y under
        it."""
        on = self.kinds().solid(tag)
        h = SOLID_H * u
        r = (x, y, (SOLID_W + 64) * u, h)
        cv.rrect(r[0], r[1], r[2], r[3], _ui.corner(12 * u), self.plate(on)[0],
                 self.plate(on)[1], 2 * u if on else _ui.rim(2 * u))
        self.solid_pic(cv, tag, x + 18 * u, y + 28 * u, 4 * u, on)
        self.switch(cv, th, x + SOLID_W * u, y + (SOLID_H - 28) // 2 * u, on, u)
        self._word(cv, th, r, "solid: on" if on else "solid: off", u)
        row = []
        self._target(r, ("solid", tag), row)
        self._rows.append(row)
        return y + (SOLID_H + (26 if self.words else 10)) * u

    def solid_pic(self, cv, tag, x, y, s, on):
        """Thing `tag` at (x, y), `s` px a pixel, Moy standing on it, a pixel
        smaller; `on` lights Ground's firm edge under him."""
        hero = self.hero()
        if hero:
            self._sprite(cv, hero, x + 4, y - 8 * (s - 1), s - 1)
        self._sprite(cv, tag, x, y, s)
        if on:
            cv.rect(x, y, 8 * s, max(1, s // 2), K.EDGE)

    def stop(self, cv, th, t, r, u, st=None, on=False, past=12, lead=0):
        """Stop `t`'s tile in `r`, lit where a picker is open on it (`on`):
        one of strip `st`'s, or of the level's counters. `past` and `lead`:
        its word's room (`_word`)."""
        k = t[0]
        if k in ("add", "cnew"):
            fill, edge, ink = self.plate(on)
            self._dashed(cv, r, edge, u)
            if on:
                cv.rrect(r[0] + 2 * u, r[1] + 2 * u, r[2] - 4 * u, r[3] - 4 * u, _ui.corner(10 * u), fill)
            self.mark(cv, "plus", r, ink if on else th["ink_dim"])
            if k == "cnew":
                self._word(cv, th, r, "new", u, past)
        elif k == "grey":
            self._grey(cv, th, t[1], r, u)
        elif k == "counter":
            c = R.counter_of(self.program(), t[1])["p"]
            fill, edge, ink = self.plate(on)
            x, y, w, h = r
            s = self._side(r, u) // 12
            cv.rrect(x, y, w, h, _ui.corner(12 * u), fill, edge, 2 * u)
            self._tile_sprite(cv, c.get("pic", 0), x + (w - 8 * s) // 2, y + 6 * u, s)
            self._dots(cv, c.get("start", 0), x, y + h - 3 * s, w, ink, u)
            self._word(cv, th, r, t[1], u, past)
        elif k == "chow":
            self._how(cv, th, R.counter_of(self.program(), t[1])["p"], r, u, past)
        elif t[2] < 0:
            self._when(cv, th, st.when, r, u, n=R.when_number(st.stmt), lead=lead)
        else:
            b = st.acts[t[2]]
            self._act(cv, th, R.action_of(self.program(), b), b, r, u, past=past)

    def _counters(self, cv, th, x, y, w, u):
        """The level's counters row (§2.4): a tile a counter, its picture
        and the number it starts at in dots, beside it how it shows in the
        game (its picture and the number, or the picture once for each),
        then a dashed + for a new one; the y under it."""
        H = SOLID_H * u
        self._crow = (y, H)
        p = self.pick
        row = []
        have = [b["p"] for b in R.counters(self.program())]
        step = H + (HOW_W + 16) * u
        see = self._see
        at = None
        if see == ("cnew",):
            at = (len(have) * step, H)
        elif see is not None and see[0] in ("counter", "chow"):
            at = [(n * step, step - 12 * u) for n, c in enumerate(have) if c["var"] == see[1]]
            at = at[0] if at else None
        tx, vx, vw = self._slide(cv, th, "counters", (x, y, w, H), len(have) * step + H, at, u)
        if vw < w:
            cv.clip(vx, y, vw, H + (15 + WORDS_FOOT if self.words else 0) * u)
        for c in have:
            var = c["var"]
            on = p is not None and p.get("var") == var
            for t, r in ((("counter", var), (tx, y, H, H)),
                         (("chow", var), (tx + H + 4 * u, y, HOW_W * u, H))):
                self.stop(cv, th, t, r, u, on=on, past=0)
                self._shown(r, vx, vw, t, row)
            tx += step
        r = (tx, y, H, H)
        self.stop(cv, th, ("cnew",), r, u, on=p is not None and p["kind"] == "cpic")
        self._shown(r, vx, vw, ("cnew",), row)
        cv.clip()
        self._rows.append(row)
        return y + H + (26 if self.words else 10) * u

    def _how(self, cv, th, c, r, u, past):
        """How counter `c` shows in the game, in `r`: its picture and its
        number, or the picture once for each (three of them)."""
        x, y, w, h = r
        cv.rrect(x, y, w, h, _ui.corner(12 * u), th["surface"], th["border"], _ui.rim(2 * u))
        pic = c.get("pic", 0)
        S = 16 * u
        cy = y + (h - S) // 2
        if c.get("show") == R.EACH:
            for k in range(3):
                self._tile_sprite(cv, pic, x + 8 * u + k * (S + 6 * u), cy, 2 * u)
            word = "one each"
        else:
            n = str(c.get("start", 0))
            k = 2 * u
            tw = S + 6 * u + len(n) * 8 * k
            sx = x + (w - tw) // 2
            self._tile_sprite(cv, pic, sx, cy, 2 * u)
            cv.print(n, sx + S + 6 * u, cy, th["ink"], k)
            word = "number"
        self._word(cv, th, r, word, u, past)

    def _stops(self, prog, s, i):
        """The targets of strip `s` (the page's `i`th): its trigger, its
        actions and its +; a grey tile's block where Junior has none."""
        if s.kind == R.GREY:
            return [("grey", s.stmt)]
        return [("tile", i, -1)] + [
            ("grey", b) if R.action_of(prog, b) is None else ("tile", i, j)
            for j, b in enumerate(s.acts)] + [("add", i, -1)]

    def _tile_step(self):
        """From one action's tile of a strip to the next."""
        return (TILE + (12 if self.words else 8)) * self.u

    def _tiles(self, i):
        """Strip `i`'s stops where the list stands: [(target, its x, from
        and to which x it shows)], the trigger, the actions and the dashed +
        for the next one; and the ScrollRegion of those past the trigger
        where they are more than fit, between ‹ and ›, else None."""
        u = self.u
        s, stops = self._ss[i]
        x, sy, w, pitch, _fits = self._geo
        T = TILE * u
        out = [(stops[0], x + 12 * u, x + 12 * u, x + 12 * u + T)]
        if s.kind == R.GREY:
            return out, None
        a, b = x + 50 * u + T, x + w - 12 * u
        at, sv, step = a, None, self._tile_step()
        total = len(stops) * step - step - (step - T)
        if total > b - a:
            a, b = a + 28 * u, b - 28 * u
            sv = self.slid((self._page(), i), (a, sy + i * pitch - self.strips_view.offset, b - a, STRIP_H * u), total)
            at = a - sv.offset
        for t in stops[1:]:
            out.append((t, at, max(at, a), min(at + T, b)))
            at += step
        return out, sv

    def paint_strip(self, cv, i, x, y):
        """Strip `i` painted, its top left at (x, y) of the list's canvas."""
        u, th = self.u, self.th
        s = self._ss[i][0]
        w = self._geo[2]
        tiles, sv = self._tiles(i)
        x += 4 * u                                  # the list's edge, a flash's ring
        dx = x - self._geo[0]
        T = TILE * u
        ty = y + (3 if self.words else 9) * u
        foot = y + (STRIP_H + (WORDS_FOOT if self.words else 0)) * u
        clip = (cv._clip_x0 - cv._ox, cv._clip_y0 - cv._oy, cv._clip_x1 - cv._clip_x0, cv._clip_y1 - cv._clip_y0)
        flash = self.flash is not None and self.flash[1] == i
        edited = self.pick is not None and self.pick["strip"] == i
        cv.rrect(x, y, w, foot - y, _ui.corner(14 * u), th["surface"],
                 th["value"] if edited or flash else th["border"], (2 if edited or flash else 1) * u)
        if clip[1] + clip[3] <= ty or clip[1] >= (foot if self.words or sv is not None else ty + T):
            return                                  # a scroll uncovers its edge alone
        t, tx = tiles[0][:2]
        self.stop(cv, th, t, (tx + dx, ty, T, T), u, s, lead=34)
        if s.kind == R.GREY:
            _ui.label(cv, (tx + dx + T + 12 * u, y, w - T - 36 * u, STRIP_H * u),
                      "Junior has no tile for this yet", th["ink_dim"])
            return
        self.mark(cv, "then", (tx + dx + T + 6 * u, ty, 26 * u, T), th["ink_dim"])
        if sv is not None:
            vx, _vy, vw, _vh = sv.view
            for name, r, live in self._ends(sv):
                self.small(cv, name, (r[0] + dx, y, r[2], r[3]), th["ink"] if live else th["ink_dim"])
            if not self.words:                      # how much of it shows, and where
                self.slid_bar(cv, th, sv, dx, y + 73 * u, u)
            y0, y1 = max(y, clip[1]), min(foot, clip[1] + clip[3])
            cv.clip(vx + dx - 4 * u, y0, vw + 8 * u, max(0, y1 - y0))
        for t, tx, x0, x1 in tiles[1:]:
            if x1 > x0:
                r = (tx + dx, ty, T, T)
                self.stop(cv, th, t, r, u, s, edited and self.pick["kind"] == "add", past=4)
                if flash and t[0] != "add":
                    cv.rrect(r[0] - 4 * u, r[1] - 4 * u, r[2] + 8 * u, r[3] + 8 * u, _ui.corner(14 * u), None,
                             th["value"], 2 * u)
        if sv is not None:
            cv.clip(*clip)

    # -- the list's frame (junior_list.py) -------------------------------------

    def _scrolled(self, word):
        """The list painted by its page, as far as it has scrolled, and its
        stops and targets put where that left them; `word`: what the window
        holds of it (`AppHost.window`)."""
        lst = self.list
        if lst is None:
            import junior_list
            lst = self.list = junior_list.List(self)
        u, sv = self.u, self.strips_view
        x, sy, w, pitch, _fits = self._geo
        h = min(sv.view[3], sv.content)
        page = lst._page()
        if sv.offset != self._read:                 # a strip shown, or another page's top
            page.scroll_to("list", sv.offset)
        if h:
            lst.show((x - 4 * u, sy, w + 12 * u, h), (pitch, len(self._ss)), self._dt, word)
            if lst.moving:
                self.ws.request_frame()
        else:
            lst.rect = None
        self._read = sv.offset = page.scroll_y("list") if h else 0
        T = TILE * u
        rows, ts = [], []
        for i in range(len(self._ss)):
            y = sy + i * pitch - sv.offset
            ty = y + (3 if self.words else 9) * u
            y0, y1 = max(ty, sy), min(ty + T, sy + h)
            tiles, slid = self._tiles(i)
            rows.append([((tx, ty, T, T), t) for t, tx, _a, _b in tiles])
            if y1 > y0:
                ts += [((a, y0, b - a, y1 - y0), t) for t, _x, a, b in tiles if b > a]
                if slid is not None:
                    e0, e1 = max(y, sy), min(y + STRIP_H * u, sy + h)
                    ts += [((r[0], e0, r[2], e1 - e0), ("pan", (self._page(), i), -1 if name == "arrow_left" else 1))
                           for name, r, live in self._ends(slid) if live]
        a, m, b, n = self._put
        self._rows[a:a + m] = rows
        self._targets[b:b + n] = ts
        self._put = (a, len(rows), b, len(ts))

    def list_rect(self):
        """Where the last frame drew the list; None with no strip or another tab."""
        return self.list.rect if self.tab == "rules" and self.list is not None else None

    def slides(self):
        """Whether what this frame moves can be the list alone: it moves, or
        the frame before was its own and nothing has come since."""
        return (self.list_rect() is not None and self.pick is None and self.held is None
                and self.flash is None and not self._seek and not self.keys and self.hints.pointed() is None
                and not any([sv.animating for sv in self._sliding])
                and (self._slid or self._slides()))

    def _slides(self):
        """Whether the list moves: a finger is down on it, or it has input of
        its own or coasts."""
        return self.list.busy or self.ws.pointer.down and self._on_list()

    def surround(self):
        """What a frame shows but how far the list has scrolled."""
        ws = self.ws
        look, lay = ws.look, ws.layout
        return (self.tab, self.edits, self.page, self.level, self.words, self.can_undo(), self.can_undo(True),
                self.restarted, self.keys, self.pick is None, ws.editor_app.playing(), self.says(),
                [sv.offset for sv in self._sliding], look.look_gen,
                look.effective_font_scale(), look.effective_chrome_scale(), _ui.hint_kind(),
                ws.bar_layer.shown_gen("menu"), lay.cx, lay.cy, lay.cw, lay.ch)

    def scroll_frame(self, dt, word):
        """The list alone, scrolled."""
        self._dt = dt
        self._slid = self._slides()
        self._scrolled(word)

    def _tile(self, cv, th, kind, r, u, on=False):
        f, e, _i = self.tint(kind)
        cv.rrect(r[0], r[1], r[2], r[3], _ui.corner(12 * u), f, th["value"] if on else e, (3 if on else 2) * u)
        return e

    def _roles(self, th, edge, fill, ink):
        """The roles of a tile's picture: what it draws in the tile's edge is
        light where that is the ink its outlines have."""
        self.pics.roles(th, edge if edge != ink else th["surface"], fill, ink)

    def _word(self, cv, th, r, word, u, past=12, lead=0):
        """With Words on, `word` under tile `r`: in its middle and at most
        `past` beyond it each side, 2 less than half way to a neighbour's.
        With `lead` one wider than its tile starts at the tile's edge and
        runs on at most `lead` past the other."""
        if self.words:
            wr = (r[0] - past * u, r[1] + r[3] + u, r[2] + 2 * past * u, 15 * u)
            if type(word) is tuple:
                self.keys_word(cv, th, wr, word)
            elif lead and _ui.text_width(word, max(1, int(getattr(cv, "font_scale", 1)))) > r[2]:
                _ui.label(cv, (r[0], wr[1], r[2] + lead * u, wr[3]), word, th["ink"])
            else:
                _ui.label(cv, wr, word, th["ink"], 1)

    def keys_word(self, cv, th, r, items):
        """Hint items naming a game button (`trigger_word`) in `r`: its key
        on the input in use, as the menu hints draw it, or under touch the
        letter the touch pad's button wears."""
        if _ui.hint_kind() == "touch":
            import touch_pad
            btn = "a" if items[0] == "game_a" else "b"
            _ui.label(cv, r, touch_pad.letter(btn) + " " + " ".join(items[1:]), th["ink"], 1)
        else:
            _ui.hints(cv, th, r, items, True, answer=False)

    def _when(self, cv, th, key, r, u, words=True, n=None, lead=0):
        """A trigger's tile: its picture (junior_pics.py), a button's in the
        face of the input in use, a bump's with this page's thing and the
        other where they meet; a counter's "reaches" its picture with an
        equals sign, its number `n` in dots."""
        e = self._tile(cv, th, R.WHEN, r, u)
        f, _e, ink = self.tint(R.WHEN)
        kind, _c, arg = key.partition(":")
        name = kind if kind in ("bump", "touch") else key
        self._roles(th, e, f, ink)
        d = self._side(r, u)
        if kind == "reach":
            self._count_pic(cv, arg, "=", r, e, f, 5 * d // 48 if n is not None else 0, u)
            if n is not None:
                self._dots(cv, n, r[0], r[1] + r[3] - _FOOT[d // 24 // u] * u, r[2], ink, u)
        elif not self.pics.draw(self, cv, name, r[0] + (r[2] - d) // 2,
                              r[1] + (r[3] - d) // 2, d, self._me(), arg):
            # a trigger no page offers (an older program's press of left
            # or right): its arrow, else its word
            if arg in _ARROW:
                self.small(cv, _ARROW[arg], (r[0], r[1], r[2], r[3] - 10 * u), e)
            else:
                _ui.label(cv, r, _DIR_WORD.get(arg, "?"), e, 1)
        if words:
            w = trigger_word(key)
            self._word(cv, th, r, w + " " + str(n) if n is not None else w, u, lead=lead)

    @staticmethod
    def _side(r, u):
        """A tile's picture's side: the most 24s `r` holds beside its dots."""
        return max(1, (min(r[2], r[3]) - 10 * u) // (24 * u)) * 24 * u

    def _count_pic(self, cv, var, sign, r, edge, fill, lift, u):
        """Counter `var`'s picture centred in tile `r` (raised by `lift`),
        a plain score's where it has no counter, with a badge in the tile's
        `edge` at its corner, its "+", "-" or "=" in the `fill` (§5)."""
        b = R.counter_of(self.program(), var)
        x, y, w, h = r
        d = self._side(r, u)
        k = max(1, d // 48)                 # the badge's line
        S = d * 2 // 3 if b is not None else max(24 * u, d * 5 // 6)
        px, py = x + (w - S) // 2 - d // 12, y + (h - S) // 2 - lift
        if b is not None:
            self._tile_sprite(cv, b["p"].get("pic", 0), px, py, d // 12)
        else:
            self.pics.draw(self, cv, "score", px, py, S, self._me())
        a = 5 * d // 48
        bx, by = px + S + d // 24, py + S - d // 12
        cv.circ(bx, by, d // 6, edge)
        cv.rect(bx - a, by - k - (2 * k if sign == "=" else 0), 2 * a, 2 * k, fill)
        if sign == "=":
            cv.rect(bx - a, by + k, 2 * a, 2 * k, fill)
        elif sign == "+":
            cv.rect(bx - k, by - a, 2 * k, 2 * a, fill)

    def _me(self):
        """The thing whose page is open, which a picture's figure shows."""
        pg = self.page
        return pg if pg and pg != R.LEVEL else self.hero()

    def _act(self, cv, th, a, b, r, u, words=True, past=12):
        """An action's tile: its picture in its kind's tint (the page's own
        thing as its figure), a number as its count of pips."""
        kind = R.action_info(a)[0]
        e = self._tile(cv, th, kind, r, u)
        f, _e, ink = self.tint(kind)
        x, y, w, h = r
        n = R.number_of(b) if b is not None else None
        d = self._side(r, u)
        lift = 5 * d // 48 if n is not None else 0
        self._roles(th, e, f, ink)
        var = R.counter_var(a)
        if var is not None:                # a counter with its + or - badge
            self._count_pic(cv, var, "-" if a.startswith(R.MINUS) else "+", r, e, f, lift, u)
        elif self.pics.draw(self, cv, a, x + (w - d) // 2, y + (h - d) // 2 - lift, d, self._me()):
            pass                           # its picture in colour
        elif a.startswith("move:"):        # a thick arrow pointing its way
            self.pic(cv, _ARROW[a[5:]], (x, y, w, h - 10 * u if d > 24 * u else h), e)
        else:
            s = d // 24
            _pictures.draw(cv, a, x + (w - 16 * s) // 2, y + 3 * s, e, s)
        if n is not None:
            self._dots(cv, n, x, y + h - _FOOT[d // 24 // u] * u, w, ink, u)
        if words:
            self._word(cv, th, r, self._action_word(a, b) if b is not None else R.action_info(a)[2],
                       u, past)

    def _dots(self, cv, n, x, y, w, ink, u):
        """`n` as dots in `ink`, five a row (0 an empty ring, a numeral past
        ten or under nothing), smaller where `w` does not hold five."""
        d = (9 if w >= 46 * u else 7 if w >= 38 * u else 6) * u
        rad = d * 4 // 9
        if n == 0:
            cv.circb(x + w // 2, y, rad, ink)
            return
        if not (isinstance(n, int) and 1 <= n <= 10):
            _ui.label(cv, (x, y - 6 * u, w, 14 * u), str(n), ink, 1)
            return
        tw = min(n, 5) * d - 2 * u
        for k in range(n):
            row, col = divmod(k, 5)
            cx = x + (w - tw) // 2 + col * d + rad - u
            cy = y + row * (d - u) - (rad if n > 5 else 0)
            cv.circ(cx, cy, rad - u, ink)

    def _grey(self, cv, th, b, r, u):
        """A tile for what Junior cannot show: grey, its block's picture."""
        self._tile(cv, th, R.NONE, r, u)
        t = b.get("t") if isinstance(b, dict) else None
        s = max(1, min(r[2], r[3]) // (20 * u)) * u
        if not _pictures.draw(cv, t, r[0] + (r[2] - 16 * s) // 2, r[1] + (r[3] - 16 * s) // 2,
                              th["ink_dim"], s):
            _ui.label(cv, r, "?", th["ink_dim"], 1)

    def _sprite(self, cv, tag, x, y, s):
        """Kind `tag`'s picture (`Kinds.tile_of`) at scale `s`."""
        t = self.kinds().tile_of(tag)
        if t is not None:
            self._tile_sprite(cv, t, x, y, s)

    def card(self, cv, th, t, r, u, on=False):
        """A picker's card in `r`, lit where it is what is there now (`on`):
        a rule's tile, a number, a counter's picture or a sound."""
        k = t[0]
        x, y, w, h = r
        if k == "pick":
            if R.action_info(t[1]) is not None:
                self._act(cv, th, t[1], None, r, u, words=False)
            else:
                self._when(cv, th, t[1], r, u, words=False)
            if on:
                cv.rrect(x, y, w, h, _ui.corner(12 * u), None, th["value"], 3 * u)
        elif k == "ready":
            self.musicview().ready_face(cv, th, t[1], r, on, u)
        elif k == "clip":
            self.musicview().clip_face(cv, th, t[1], r, on, u)
        else:
            fill, edge, ink = self.plate(on)
            cv.rrect(x, y, w, h, _ui.corner(12 * u), fill, edge, 2 * u)
            if k == "num":
                self._dots(cv, t[1], x, y + h // 2 - (2 * u if t[1] <= 5 else 0), w,
                           ink, u)
            else:
                z = min(w, h) // 12
                self._tile_sprite(cv, t[1], x + (w - 8 * z) // 2, y + (h - 8 * z) // 2, z)

    def bin_tile(self, cv, th, r, u, row):
        """A picker's bin, a focus stop of `row`: a cell for the tile it was
        opened from, or two cells for the whole rule, a little rule beside
        (or over) the bin."""
        x, y, w, h = r
        cv.rrect(x, y, w, h, _ui.corner(12 * u), th["surface_alt"], th["danger"], 2 * u)
        C = min(w, h)
        self.pic(cv, "trash", (x + w - C, y + h - C, C, C), th["danger"])
        if w != h:
            s = C // 4
            cy = y + C // 2
            cv.rrect(x + 6 * u, cy - s // 2 - 6 * u, C - 8 * u, s + 12 * u, _ui.corner(6 * u), th["panel"],
                     th["border"], u)
            for at, kind in ((x + 10 * u, R.WHEN), (x + C - 6 * u - s, R.MOVE)):
                f, e, _i = self.tint(kind)
                cv.rrect(at, cy - s // 2, s, s, _ui.corner(4 * u), f, e, u)
            mx = x + C // 2 + 2 * u
            cv.tri(mx - 4 * u, cy - 5 * u, mx - 4 * u, cy + 5 * u, mx + 4 * u, cy, th["ink"])
        self._target(r, ("bin",), row)

    def pic(self, cv, name, r, ink):
        """Picture `name` centred in `r` at its one size: Junior's in colour
        (`_PIC`, its ink-drawn cells in `ink`), else its one-ink mark in
        `ink` (iconsets.JUNIOR), else the theme's icon of that name."""
        d = _icons.JUNIOR_PX if min(r[2], r[3]) >= _icons.JUNIOR_PX else 24
        x, y = r[0] + (r[2] - d) // 2, r[1] + (r[3] - d) // 2
        got = _PIC.get(name)
        if got is not None:
            th = self.th
            self.pics.roles(th, th["border"], th["surface"], ink)
            if self.pics.draw(self, cv, got, x, y, d):
                return
        if d == 24 or not _icons.junior(cv, name, x, y, ink):
            self.small(cv, name, r, ink)

    def small(self, cv, kind, r, ink, scale=2):
        """Icon `kind` of the theme's set centred in `r` at the largest size
        `r` holds; its glyph at `scale` where the set has none."""
        if not self.ws.draw_icon(kind, r, ink, cv):
            _ui.glyph(cv, _GLYPH.get(kind, kind), r, ink, scale * self.u)

    def star(self, cv, r, won):
        """A level's star in `r`: filled once won, empty till then."""
        self.small(cv, "star_on" if won else "star", r, self.tint(STAR)[0] if won else self.th["ink_dim"])

    def mark(self, cv, name, r, ink):
        """Junior's mark `name` in colour, centred in `r` at 48 px where it
        holds that, else at 24, its ink cells `ink`: "then" (the arrow
        between a rule's tiles), "plus" (an add slot's) or "level" (a
        level's page tab); the theme's icon where the image has none."""
        u = self.u
        d = (48 if min(r[2], r[3]) >= 48 * u else 24) * u
        th = self.th
        self.pics.roles(th, th["border"], th["surface"], ink)
        if not self.pics.draw(self, cv, name, r[0] + (r[2] - d) // 2, r[1] + (r[3] - d) // 2, d):
            self.small(cv, _MARK[name], r, ink)

    def icon(self, cv, kind, r, ink, scale):
        """Picture `kind` centred in `r`: Junior's own where `r` holds it,
        else the theme's icon (its glyph at `scale` where the set has none)."""
        if kind in _icons.JUNIOR_AT and min(r[2], r[3]) >= _icons.JUNIOR_PX:
            self.pic(cv, kind, r, ink)
        else:
            self.small(cv, kind, r, ink, scale // self.u)

    def switch(self, cv, th, x, y, on, u):
        """A switch at (x, y) that shows on (Play's, its knob right) or off."""
        track, edge, knob = self.tint(LIT if on else OFF)
        cv.rrect(x, y, 52 * u, 28 * u, _ui.corner(14 * u), track, edge, 2 * u)
        cv.circ(x + (38 if on else 14) * u, y + 14 * u, 10 * u, knob)

    def picture(self, cv, name, r, s):
        """Picture `name` centred in `r`, `s` px a pixel: a thing's sprite
        (the actors wearing it), the star, the drum or the sprout."""
        x, y = r[0] + (r[2] - 8 * s) // 2, r[1] + (r[3] - 8 * s) // 2
        if name == "star":
            self.icon(cv, "star", r, self.tint(STAR)[0], max(1, s // 2))
        elif name == "sprout":
            self._sprout(cv, r, s)
        elif name == "drum":
            for ink, lines in _DRUM:
                for j, line in enumerate(lines):
                    for i in range(8):
                        if line >> (7 - i) & 1:
                            cv.rect(x + i * s, y + j * s, s, s, ink)
        else:
            t = self.mapview().actor_tile(name)
            sh = self.ws.sheet
            if t is not None and sh is not None:
                ox, oy = sh.tile_origin(t)
                cv.sspr(sh, ox, oy, 8, 8, x, y, 8 * s, 8 * s, 0)

    def _dashed(self, cv, r, ink, u):
        x, y, w, h = r
        for k in range(0, w - 8 * u, 10 * u):
            cv.rect(x + 4 * u + k, y, 6 * u, 2 * u, ink)
            cv.rect(x + 4 * u + k, y + h - 2 * u, 6 * u, 2 * u, ink)
        for k in range(0, h - 8 * u, 10 * u):
            cv.rect(x, y + 4 * u + k, 2 * u, 6 * u, ink)
            cv.rect(x + w - 2 * u, y + 4 * u + k, 2 * u, 6 * u, ink)

    def _moy(self, cv, th, right, bottom, top, full, u):
        """Moy in the corner, below `top`: the system menu's Moy, the one
        its button on the bar draws (`iconsets.moy`); in the game's column
        its bubble beside it, whose hint is pictures: a tile and the hand
        that taps it."""
        mx, my = right - 84 * u, bottom - 84 * u
        if my < top + 8 * u:
            return
        hn = self.hints
        jump = 0
        if hn.made > 0 and full:
            hn.made = max(0.0, hn.made - self._dt)
            ph = (_ticks_ms() // 10) % 50           # a hop every half second
            jump = (ph * (50 - ph)) * 24 * u // 625
            self.ws.request_frame()
        _icons.moy(cv, (mx, my - jump, 64 * u, 64 * u), self.ws.icon_spec())
        self._target((mx, my, 64 * u, 64 * u), ("moy",))
        if not full or bottom - MOY_ROOM * u < top:
            return
        b = self.says()
        if hn.mark and (b is None or b[0] in ("asked", "goal")):
            self._ask(cv, (mx + 44 * u, my - 18 * u, 24 * u, 24 * u), th["value"], 2 * u)
        if b is not None:
            self.say(cv, th, b, mx, my, u)
            return
        bx, by = mx - 124 * u, my - 30 * u
        bw, bh = 112 * u, 64 * u
        cv.rrect(bx, by, bw, bh, _ui.corner(14 * u), th["surface_alt"], th["border"], _ui.rim(2 * u))
        r = (bx + 6 * u, by + 8 * u, 48 * u, 48 * u)
        if self.pick is not None and self.pick["kind"] == "snd":
            self.pic(cv, "mic" if self.musicview().recorder else "volume", r, th["ink"])
        elif self.tab == "map":
            self.mapview().face(cv, th, self.mapview().stamp, r, th["ink"], u)
        elif self.tab == "paint":
            self.pic(cv, self.paintview().glyph(), r, th["ink"])
        elif self.tab == "music":
            self.pic(cv, "music", r, th["ink"])
        else:
            f, e, _i = self.tint(R.WHEN)
            t = (r[0] + 7 * u, r[1] + 7 * u, 34 * u, 34 * u)
            cv.rrect(t[0], t[1], t[2], t[3], _ui.corner(8 * u), f, e, 2 * u)
            self.small(cv, "plus", t, e)
        self.pic(cv, "hand", (bx + 58 * u, by + 12 * u, 48 * u, 48 * u), th["value"])

    def says(self):
        """What Moy's bubble shows, (kind, of what), or None at rest."""
        unsaved = self.ws.run.project.unsaved
        if unsaved:                     # said again with each edit it holds for
            return ("unsaved", (max(unsaved.values()), self.edits))
        hn = self.hints
        if hn.card or hn.made > 0:
            return ("card", hn.made > 0)
        cur = hn.current()
        if cur is not None:
            return ("hint", cur)
        if hn.free():
            return ("free", None)
        k = hn.goal_level()
        if k is None:
            return None
        ask = hn.asked()
        return ("goal", k) if ask is None else ("asked", ask)

    def say(self, cv, th, b, mx, my, u):
        """Bubble `b` (`says`) beside Moy at (mx, my)."""
        getattr(self, "_" + b[0])(cv, th, b[1], mx, my, u)

    def _unsaved(self, cv, th, of, mx, my, u):
        """The store refused the last change: that and why, in words whether
        Aa is on or not, until it is written."""
        lines = ("Your last change isn't saved", "ink"), (self.ws.run.project.why(of[0]), "ink_dim")
        fs = max(1, int(getattr(cv, "font_scale", 1)))
        wide = max(280 * u, 68 * u + max([_ui.text_width(line, fs, "ui") for line, _ in lines]))
        bx, by, bw, bh, T, top = self._bubble(cv, th, mx, my, min(wide, mx - 24 * u), u, th["danger"])
        self.small(cv, "warn", (bx + 6 * u, top, T, T), th["danger"])
        x = bx + T + 12 * u
        for k, (line, ink) in enumerate(lines):
            _ui.label(cv, (x, top + (T // 2 - 16 * u) + k * 18 * u, bx + bw - 4 * u - x, 16 * u), line, th[ink])

    def _hint(self, cv, th, cur, mx, my, u):
        """Moy's hint in its bubble beside Moy, never over the game (§4.4):
        pictures only (with Aa, a line of words under them), whose page
        first, its x; a tap on it follows it (`follow_hint`)."""
        kind, n, stage = cur
        words = self.words or kind == Hn.FIRST and self.strip is None
        bx, by, bw, bh, T, top = self._bubble(cv, th, mx, my, 232 * u, u, th["value"], words)
        r = [bx + 8 * u, top, T, T]
        word = None
        hero = self.hero()
        if kind == Hn.LEVEL:
            c = self.hints.challenge(n)
            page = c.get("page")
            rule = c.get("rule") or c.get("add")
            act = c.get("number") or (rule[1] if rule else None)
            when = rule[0] if rule else None
            if stage < 2 and self._mini(cv, th, (r[0], r[1] - 2 * u, T + 4 * u, T + 4 * u), u):
                r[0] += T + 10 * u
            self._whose(cv, page, r, u)
            r[0] += T + 6 * u
            if stage < 2:
                if R.action_info(act) is not None:
                    self._act(cv, th, act, None, tuple(r), u, words=False)
                    self._dashed(cv, (r[0] - 3 * u, r[1] - 3 * u, T + 6 * u, T + 6 * u),
                                 th["value"], u)
                r[0] += T + 6 * u
                self._ask(cv, (r[0], r[1], 24 * u, T), th["value"], 3 * u)
            else:
                if when:
                    self._when(cv, th, when, tuple(r), u, words=False)
                    r[0] += T + 4 * u
                    self.mark(cv, "then", (r[0], r[1], 24 * u, T), th["ink_dim"])
                    r[0] += 28 * u
                if R.action_info(act) is not None:
                    self._act(cv, th, act, None, tuple(r), u, words=False)
            if self.words:
                tw = trigger_word(when) if when else None
                ai = R.action_info(act)
                aw = ai[2] if ai is not None else ""
                pw = page[:1].upper() + page[1:] + "'s page: "
                word = (tw[0], pw + tw[1] + ", " + aw) if type(tw) is tuple else \
                    pw + ((tw + ", ") if tw else "") + aw
        elif kind == Hn.STILL:
            if hero:
                self._whose(cv, hero, r, u)
                r[0] += T + 8 * u
            self._when(cv, th, "held:lr", tuple(r), u, words=False)
            r[0] += T + 4 * u
            self.mark(cv, "then", (r[0], r[1], 24 * u, T), th["ink_dim"])
            r[0] += 28 * u
            self._act(cv, th, "walk", None, tuple(r), u, words=False)
            word = "Moy cannot move: left right held, walk"
        elif kind == Hn.IDLE:
            self.pic(cv, "hand", tuple(r), th["value"])
            r[0] += T + 8 * u
            self.small(cv, "game", tuple(r), th["ink"])
            r[0] += T + 8 * u
            self.small(cv, "arrow_left", (r[0], r[1], 22 * u, T), th["ink"])
            self.small(cv, "arrow_right", (r[0] + 22 * u, r[1], 22 * u, T), th["ink"])
            word = "Tap the game to play it"
        elif kind == Hn.RUNAWAY_K:
            self.pic(cv, "undo", tuple(r), th["ink"])
            r[0] += T + 8 * u
            self.pic(cv, "hand", tuple(r), th["value"])
            word = "The level keeps starting again: Undo"
        elif kind == Hn.NOHERO:
            if hero:
                self._sprite(cv, hero, r[0] + 6 * u, r[1] + 6 * u, 4 * u)
            r[0] += T + 12 * u
            self._ask(cv, tuple(r), th["value"], 4 * u)
            word = "No one to play: put Moy on the level"
        elif kind == Hn.FALLING:
            self.pic(cv, "show", tuple(r), th["ink"])
            r[0] += T + 8 * u
            self.kinds().tab_look(cv, th, K.GROUND, tuple(r))
            word = "Moy falls through: show me, the Ground drawer"
        elif kind == Hn.FIRST:
            tab, word = Hn.STEPS[n]
            self.pic(cv, _PIC_OF[tab], tuple(r), th["ink"])
            tag = self.hints.someone()
            if self.strip is not None and tab == "rules":   # no words: the rule itself
                for fn, key in ((self._when, "held:lr"), (self._act, "walk")):
                    r[0] += T
                    self.mark(cv, "then", (r[0], r[1], 24 * u, T), th["ink_dim"])
                    r[0] += 24 * u
                    f = (cv, th, key) + ((None,) if key == "walk" else ())
                    fn(*(f + (tuple(r), u)), words=False)
            elif tag is not None:
                r[0] += T + 4 * u
                self.mark(cv, "then", (r[0], r[1], 24 * u, T), th["ink_dim"])
                self._whose(cv, tag, [r[0] + 28 * u, r[1], T, T], u)
        if words and word:
            wr = self._line(bx, top + T, bw - 24 * u, u)
            if type(word) is tuple:
                self.keys_word(cv, th, wr, word)
            else:
                _ui.label(cv, wr, word, th["ink"], 1)
        self._target((bx, by, bw, bh), ("hint",))
        x = (bx + bw - 30 * u, by + 4 * u, 26 * u, 26 * u)
        self.small(cv, "close", x, th["ink_dim"])
        self._target(x, ("hintx",))

    def _goal(self, cv, th, n, mx, my, u):
        """Level `n`'s goal card, Moy's resting bubble from the level's
        start (§4.4): what does not work (whose page, the challenge's
        trigger or the tile whose number it wants, a "?") and what winning
        looks like (the hero by the flag where one stands on the level, by
        the goal counter's picture in a cart with one, else at the open
        edge). A tap opens whose page on Rules."""
        hn = self.hints
        c = hn.challenge(n)
        page = c.get("page")
        rule = c.get("rule") or c.get("add")
        bx, by, bw, bh, T, y = self._bubble(cv, th, mx, my, 232 * u, u, th["value"])
        x = bx + 8 * u
        self._whose(cv, page, (x, y, T, T), u)
        x += T + 4 * u
        if isinstance(rule, list) and len(rule) == 2:
            self._when(cv, th, rule[0], (x, y, T, T), u, words=False)
        elif R.action_info(c.get("number")) is not None:
            self._act(cv, th, c["number"], None, (x, y, T, T), u, words=False)
        x += T + 4 * u
        self._ask(cv, (x, y, 28 * u, T), th["value"], 3 * u)
        x += 30 * u
        self.mark(cv, "then", (x, y + (T - 24 * u) // 2, 24 * u, 24 * u), th["ink_dim"])
        x += 26 * u
        hero = self.hero()
        if hero:
            self._sprite(cv, hero, x, y + (T - 32 * u) // 2, 4 * u)
        x += 36 * u
        win = "end"
        prog = self.program()
        goal = hn.goal()
        flag = self.kinds().tile_of("flag")
        m = self.mapview()
        if flag is not None and self.level < m.count() and any(
                a.get("tag") == "flag" for a in m.scene(self.level).rows):
            self._tile_sprite(cv, flag, x, y + (T - 32 * u) // 2, 4 * u)
            win = "the flag"
        elif goal is not None and R.counter_of(prog, goal) is not None:
            self._tile_sprite(cv, R.counter_of(prog, goal)["p"].get("pic", 0), x,
                              y + (T - 32 * u) // 2, 4 * u)
            win = "more " + goal
        else:
            self.small(cv, "arrow_right", (x, y, 32 * u, T), th["value"])
        if self.words:
            who = "Moy" if page == hero else page[:1].upper() + page[1:]
            _ui.label(cv, self._line(bx, y + T, bw, u),
                      who + "'s page needs " + ("a bigger number" if c.get("number")
                                                else "a rule") + " for " + win, th["ink"], 1)
        self._target((bx, by, bw, bh), ("goal", page))

    def _asked(self, cv, th, tag, mx, my, u):
        """Moy asking about the thing it touched that does not work yet
        (`Hints.asks`): its picture and a big "?", for a second, in place of
        the goal card. The playtest is a window docked over the Run slot and
        Junior never writes into the run (L1), so the "?" is Moy's, not
        drawn over the thing."""
        bx, by, bw, bh, T, top = self._bubble(cv, th, mx, my, 120 * u, u, th["value"])
        z = T // (8 * u) * u
        self._sprite(cv, tag, bx + 10 * u, top + (T - 8 * z) // 2, z)
        self._ask(cv, (bx + 58 * u, top - 2 * u, T + 4 * u, T + 4 * u), th["value"], z)
        self._target((bx, by, bw, bh), ("goal", self.hints.challenge(
            self.hints.goal_level()).get("page")))
        self.ws.request_frame()

    def _bubble(self, cv, th, mx, my, bw, u, edge, words=False):
        """A bubble `bw` wide beside Moy at (`mx`, `my`), its tail at Moy,
        its line of words' room with Aa on or where it always has `words`:
        (x, y, w, h), the side of its pictures and their top. Where Junior
        has a `strip` for it, that rect in its place."""
        if self.strip is not None:
            x, y, w, h = self.strip
            return x, y, w, h, 34 * u, y + 4 * u
        words = words or self.words
        bh = (64 + (18 if words else 0)) * u
        bx, by = mx - bw - 12 * u, my - 30 * u
        cv.rrect(bx, by, bw, bh, _ui.corner(14 * u), th["surface_alt"], edge, 2 * u)
        cv.tri(bx + bw - u, by + 26 * u, bx + bw - u, by + 42 * u, bx + bw + 10 * u,
               by + 40 * u, edge)
        return bx, by, bw, bh, 44 * u, by + 10 * u

    def _line(self, bx, y, bw, u):
        """The rect of a bubble's line of words under its pictures, whose
        foot is `y`: in a `strip` it runs on under Moy."""
        x = bx + 8 * u if self.strip is None else 8
        return (x, y + 4 * u, bx + bw - 8 * u - x, 18 * u)

    def _card(self, cv, th, made, mx, my, u):
        """The first open's card (docs/junior_learning_2026-12.md §4.5): the
        cart's own picture of what is to be made (the field's `card`, Moy's
        Jump's wrench sign) and an empty star for each challenge, until the
        first tap anywhere; and "you `made` a game", the same card with every
        star lit while Moy jumps."""
        bx, by, bw, bh, T, top = self._bubble(cv, th, mx, my, 232 * u, u, th["value"])
        hn = self.hints
        t = hn.card_tile()
        if t is not None:
            z = T // (8 * u) * u
            self._tile_sprite(cv, t, bx + 10 * u, top + (T - 8 * z) // 2, z)
        n = len([k for k in range(len(hn.challenges())) if hn.earns(k)])
        have = hn.stars()
        sx, S = bx + 60 * u, 26 * u
        per = max(1, min(n, (bw - 64 * u) // S))
        rows = (n + per - 1) // per
        sy = top - 10 * u + (T + 20 * u - rows * S) // 2
        k = 0
        for c in range(len(hn.challenges())):
            if not hn.earns(c):
                continue
            r = (sx + (k % per) * S, sy + (k // per) * S, S - 4 * u, S - 4 * u)
            self.star(cv, r, c in have)
            k += 1
        if self.words:
            _ui.label(cv, self._line(bx, top + T, bw, u),
                      "You made a game!" if made else
                      "Help Moy finish the game: a star for each level", th["ink"], 1)
        self._target((bx, by, bw, bh), ("card",))

    def _free(self, cv, th, _of, mx, my, u):
        """After "you made a game" (§4.5): Play, and the free level's page
        pulsing; a tap on it opens the Map, where that page pulses too."""
        lit = self.pulse()
        bx, by, bw, bh, T, top = self._bubble(cv, th, mx, my, 176 * u, u,
                                              th["value"] if lit else th["border"])
        self._target((bx, by, bw, bh), ("free",))
        r = (bx + 8 * u, top - 2 * u, 72 * u, T + 4 * u)
        fill, edge, ink = self.tint(PLAY)
        cv.rrect(r[0], r[1], r[2], r[3], _ui.corner(12 * u), fill, edge, 2 * u)
        self.pic(cv, "play_full", r, ink)
        self._target(r, ("play",))
        r = (bx + 90 * u, top - 2 * u, 72 * u, T + 4 * u)
        self._dashed(cv, r, th["value"] if lit else th["border"], u)
        self.small(cv, "plus", (r[0], r[1] + 4 * u, r[2], T - 22 * u), th["ink"])
        sh = self.ws.sheet
        hero = self.hero()
        t = self.kinds().tile_of(hero) if hero else None
        if t is not None and sh is not None:
            self._tile_sprite(cv, t, r[0] + 6 * u, r[1] + T - 16 * u, 2 * u)
        t = self.kinds().tile_of("flag")
        if t is not None and sh is not None:
            self._tile_sprite(cv, t, r[0] + r[2] - 22 * u, r[1] + T - 16 * u, 2 * u)
        if self.words:
            _ui.label(cv, self._line(bx, top + T, bw, u),
                      "Play it, or make a new level", th["ink"], 1)

    def pulse(self):
        """The free level's pulse: whether it is lit this frame. The next
        frame it owes is the one it flips in."""
        now = _ticks_ms()
        if self._flip is None:
            import moybyte as _mb
            self._flip = _mb.WAKES.after(PULSE_MS - now % PULSE_MS, self._flipped)
        return (now // PULSE_MS) % 2 == 0

    def _flipped(self):
        self._flip = None
        self.ws.mark_dirty()

    def _tile_sprite(self, cv, t, x, y, s):
        """Sheet tile `t` at scale `s`."""
        sh = self.ws.sheet
        if sh is None:
            return
        ox, oy = sh.tile_origin(t)
        cv.sspr(sh, ox, oy, 8, 8, x, y, 8 * s, 8 * s, 0)

    def _mini(self, cv, th, r, u):
        """Hint 1's first picture, the problem (§4.4): a miniature of the
        level the frame plays where the hero stopped getting further, six
        cells by six at one pixel a pixel, the hero there; False where there
        is nothing to show."""
        hn = self.hints
        m = self.mapview()
        p = self.ws.run.project
        tm, sh = p.tilemap, p.sheet
        n = self.level
        far = hn.far.get(n)
        if tm is None or sh is None or far is None or not 0 <= n < m.count():
            return False
        lw, lh = m.cols(n), m.size()[1]
        k = 6
        cx = max(0, min(lw - k, far // 8 - 1))
        fy = hn.far_y.get(n, 0)
        cy = max(0, min(lh - k, fy // 8 - 3))
        lx0, ly0 = m.origin(n)
        s = max(1, r[2] // (8 * k))
        x, y = r[0] + (r[2] - 8 * k * s) // 2, r[1] + (r[3] - 8 * k * s) // 2
        cv.rect(x, y, 8 * k * s, 8 * k * s, self.kinds().sky_ink())
        cv.map(tm, sh, lx0 + cx, ly0 + cy, k, k, x, y, 0, s)
        hero = self.hero()
        ox, oy = (lx0 + cx) * 8, (ly0 + cy) * 8
        for a in m.scene(n).rows:
            ax, ay = a["x"] - ox, a["y"] - oy
            if a.get("tag") != hero and 0 <= ax <= 8 * (k - 1) and 0 <= ay <= 8 * (k - 1):
                self._tile_sprite(cv, a.get("tile", 0), x + ax * s, y + ay * s, s)
        hx, hy = far - cx * 8, fy - cy * 8
        if hero and 0 <= hx <= 8 * (k - 1) and 0 <= hy <= 8 * (k - 1):
            self._sprite(cv, hero, x + hx * s, y + hy * s, s)
        cv.rrect(x - u, y - u, 8 * k * s + 2 * u, 8 * k * s + 2 * u, _ui.corner(6 * u), None, th["border"],
                 u)
        return True

    def _whose(self, cv, page, r, u):
        """Whose page a hint's step is on, at the bubble's `r`: the thing,
        or the level's mark."""
        if page == R.LEVEL:
            self.mark(cv, "level", tuple(r), self.th["ink"])
        else:
            self._sprite(cv, page, r[0] + (r[2] - 32 * u) // 2, r[1] + (r[3] - 32 * u) // 2, 4 * u)

    def _ask(self, cv, r, ink, s):
        """Moy's "?", five pixels by seven at `s` px a pixel, centred in
        `r` (the font's "?" stays at the font's size)."""
        x0, y0 = r[0] + (r[2] - 5 * s) // 2, r[1] + (r[3] - 7 * s) // 2
        for y, row in enumerate(_ASK):
            for x in range(5):
                if row >> (4 - x) & 1:
                    cv.rect(x0 + x * s, y0 + y * s, s, s, ink)

    def _hand(self, cv, th, end, u):
        """Hint 2's hand on the next step of its path (§4.4), kept inside
        the content rect's `end`; a picker's tile it points at wears a ring.
        It takes no input."""
        got = self.hints.pointed()
        if got is None:
            return
        (x, y, w, h), ring = got
        if ring:
            g = 4 * u
            cv.rrect(x - g, y - g, w + 2 * g, h + 2 * g, _ui.corner(14 * u), None, th["value"], 3 * u)
        d = 48 * u
        self.pic(cv, "hand", (min(x + w // 2 - 8 * u, end[0] - d), min(y + h // 2, end[1] - d), d, d),
                 th["value"])

    def _held(self, cv, th, u):
        """A held tile's word in a bubble under it."""
        (x, y, w, h), word = self.held
        keys = type(word) is tuple
        tw = 150 * u if keys else _ui.text_width(word, max(1, int(getattr(cv, "font_scale",
                                                                          1)))) + 24 * u
        bx, by = x + w // 2 - tw // 2, y + h + 10 * u
        cv.rrect(bx, by, tw, 30 * u, _ui.corner(10 * u), th["surface"], th["value"], 2 * u)
        cv.tri(x + w // 2 - 7 * u, by + u, x + w // 2 + 7 * u, by + u, x + w // 2, by - 7 * u,
               th["value"])
        if keys:
            self.keys_word(cv, th, (bx + 6 * u, by, tw - 12 * u, 30 * u), word)
        else:
            _ui.label(cv, (bx, by, tw, 30 * u), word, th["ink"], 1)

    # -- the pickers -------------------------------------------------------------------

    def _panel(self, cv, th, x, y, w, ph, nx, u):
        """A picker's panel `ph` tall under the edited strip (over it where
        there is no room under), its notch at `nx`; its top."""
        p = self.pick
        i = p["strip"]
        x0, sy0, _w, pitch, _f = self._geo
        if i == COUNTERS:
            sy, sh = self._crow
        elif i < 0:
            top = self._targets_rule_y()
            sy, sh = top, 40 * u
        else:
            sy, sh = sy0 + i * pitch - self.strips_view.offset, STRIP_H * u
        py = sy + sh + 12 * u
        below = py + ph <= y + self._wh
        above = sy - 12 * u - ph >= y
        if not below:
            py = sy - 12 * u - ph if above else y + self._wh - ph
        r = (x, py, w, ph)
        self._target((x - 4 * self.u, y, w + 8 * self.u, self._wh), ("off",))
        cv.rrect(x, py, w, ph, _ui.corner(16 * u), th["surface"], th["value"], 2 * u)
        if below:
            cv.tri(nx - 10 * u, py + u, nx + 10 * u, py + u, nx, py - 10 * u, th["value"])
        elif above:
            cv.tri(nx - 10 * u, py + ph - u, nx + 10 * u, py + ph - u, nx, py + ph + 10 * u,
                   th["value"])
        return r

    def _targets_rule_y(self):
        for (r, t) in self._targets:
            if t[0] == "rule":
                return r[1]
        return 0

    def _src_x(self):
        """The middle of the tile the open picker came from."""
        p = self.pick
        if p["strip"] == COUNTERS:
            want = ("counter", p.get("var")) if p["kind"] == "cnum" else ("cnew",)
            for (r, t) in self._targets:
                if t == want:
                    return r[0] + r[2] // 2
            return 0
        for (r, t) in self._targets:
            if t[0] in ("tile", "add", "rule") and len(t) > 2 and t[1] == p["strip"] \
                    and (t[0] == "rule" or (t[2] == p["tile"] and t[0] == p["kind"])
                         or (p["kind"] in ("num", "snd") and t[0] == "tile"
                             and t[2] == p["tile"])):
                return r[0] + (TILE * self.u) // 2
        return 0

    def picks_trigger(self):
        """Whether the open picker's tiles are triggers."""
        p = self.pick
        return p["kind"] == "rule" or (p["kind"] == "tile" and p["tile"] < 0)

    def legal(self):
        """The open tile picker's legal tiles: the triggers in a trigger's
        slot or "+ rule", else the actions after the strip's trigger."""
        p = self.pick
        prog = self.program()
        pg = self._page()
        if not self.picks_trigger():
            return R.actions(prog, pg, self.hero(), self.strips()[p["strip"]].when)
        keys = R.triggers(prog, pg, self.tags())
        if p["kind"] == "tile" and self.strips()[p["strip"]].when == "start" and "start" not in keys:
            keys = keys + ["start"]
        return keys

    def bin_of(self):
        """The open picker's bin: 1 a tile's, 2 a trigger's, for its whole
        rule, 0 none (one opened from a +)."""
        p = self.pick
        if p["kind"] in ("snd", "cnum"):
            return 1
        if p["kind"] not in ("tile", "num"):
            return 0
        return 2 if p["tile"] < 0 else 1

    def _picker(self, cv, th, x, y, w, h, u):
        """The open picker: the legal tiles (actions after a trigger, the
        triggers in a trigger's slot or "+ rule") and the bin; or the number
        picker under a number tile."""
        self._wh = h
        p = self.pick
        del self._rows[1:]              # the picker's stops replace the page's
        self.cards_view.content = 0     # its cards', where it has them
        if p["kind"] == "move":
            self._move_panel(cv, th, x, y, w, u)
            return
        if p["kind"] == "delete":
            self._delete_panel(cv, th, x, y, w, u)
            return
        nx = self._src_x()
        if p["kind"] in ("num", "cnum"):
            self._numbers(cv, th, x, y, w, h, nx, u)
            return
        if p["kind"] == "snd":
            px, py, _pw, _ph = self._panel(cv, th, x, y, w, 296 * u, nx, u)
            self.musicview().sounds(cv, th, px, py, u, p["cur"])
            return
        C = CELL * u
        G = CELL_GAP * u
        per = max(2, min(PER_ROW, (w - 24 * u + G) // (C + G)))
        if p["kind"] == "cpic":
            ts = [("cpicked", t) for t in self.counter_pictures()]
            h = min(h, 3 * (C + G) + C // 2 + 24 * u)
        else:
            ts = [("pick", key) for key in self.legal()]
        bins = self.bin_of()
        ph = max(1, -(-(len(ts) + bins) // per)) * (C + G) - G + 24 * u
        high = -(-len(ts) // per) * (C + G) - G
        if ph > h:                      # they scroll, half of the next row showing, over the bin
            foot = 24 * u + (C + G if bins else 0)
            high = (h - foot - C // 2) // (C + G) * (C + G) + C // 2
            ph = high + foot
        px, py, _pw, _ph = self._panel(cv, th, x, y, w, ph, nx, u)
        px += 12 * u
        row = self._cards(cv, th, ts, None, (px, py + 12 * u, w - 20 * u, high), per, C, G, u)
        if bins:
            if len(row) + bins > per:
                row = []
                self._rows.append(row)
            self.bin_tile(cv, th, (px + (per - bins) * (C + G), py + ph - 12 * u - C,
                                   bins * (C + G) - G, C), u, row)

    def _cards(self, cv, th, ts, cur, view, per, C, G, u):
        """A picker's cards, targets `ts` of which `cur` is lit, `per` to a
        row, `C` a side and `G` apart, in `view`: more than it holds scroll,
        to the card the keys are on and, as the picker opens, to the hint's
        or what is there now. Each row is a row of focus stops; the last."""
        x, y, w, h = view
        sv = self.cards_view
        sv.set(view, -(-len(ts) // per) * (C + G) - G)
        self._coast(sv)
        hinted = self.hints.pointed([(t, t) for t in ts])
        hinted = None if hinted is None else hinted[0]
        see = self._see
        if self.pick is not self._carded:
            self._carded = self.pick
            sv.stop()
            sv.offset = 0
            see = self._current() if hinted is None else hinted
        if see in ts:
            sv.stop()
            sv.scroll_to_show(ts.index(see) // per * (C + G), C)
        more = sv.content > h
        if more:
            cv.clip(x - 4 * u, y, w, h)
        row = []
        for k, t in enumerate(ts):
            if k % per == 0:
                row = []
                self._rows.append(row)
            r = (x + k % per * (C + G), y + k // per * (C + G) - sv.offset, C, C)
            row.append((r, t))
            top, foot = max(r[1], y), min(r[1] + C, y + h)
            if foot > top:
                self.card(cv, th, t, r, u, t == cur)
                self._target((r[0], top, C, foot - top), t)
            elif t == hinted:           # out of view: the hand at the edge it is past
                self._target((r[0], y if r[1] < y else y + h, C, 0), t)
        if more:
            cv.clip()
            sv.draw_bar(cv, th)
        return row

    def _carried(self, cv, th, u):
        """The stamp a drag carries, under the finger, and the drawers' tabs
        it can drop on ringed."""
        key, px, py = self.carry
        S = 64 * u
        for r, t in self._targets:
            if t[0] == "drawer" and t[1] != self.kinds().kind_of(key):
                cv.rrect(r[0] - 4 * u, r[1] - 4 * u, r[2] + 8 * u, r[3] + 8 * u, _ui.corner(14 * u), None,
                         th["value"], 3 * u)
        r = (px - S // 2, py - S // 2, S, S)
        cv.rrect(r[0], r[1], S, S, _ui.corner(12 * u), th["surface_alt"], th["value"], 2 * u)
        self.kinds().look(cv, th, key, r, th["surface_alt"])

    def _stamp_panel(self, cv, th, x, y, w, n, u):
        """A panel of `n` 72 px cells in a row, 12 apart, over the target it
        was opened from (`"at"`), or under one at the page's top, the
        picker's stamp in its first: its corner."""
        p = self.pick
        T, G = 72 * u, 12 * u
        pw, ph = n * T + (n + 1) * G, T + 2 * G
        sx, sy, sw, sh = p["at"]
        nx = sx + sw // 2
        px = max(x, min(x + w - pw, nx - pw // 2))
        over = sy - 14 * u - ph >= y
        py = sy - 14 * u - ph if over else sy + sh + 14 * u
        self._target((x - 4 * u, y, w + 8 * u, self._wh), ("off",))
        cv.rrect(px, py, pw, ph, _ui.corner(16 * u), th["surface"], th["value"], 2 * u)
        ny, d = (py + ph - u, 11 * u) if over else (py + u, -11 * u)
        cv.tri(nx - 10 * u, ny, nx + 10 * u, ny, nx, ny + d, th["value"])
        r = (px + G, py + G, T, T)
        cv.rrect(r[0], r[1], T, T, _ui.corner(12 * u), th["surface_alt"], th["border"], _ui.rim(2 * u))
        self.kinds().look(cv, th, p["key"], r, th["surface_alt"])
        return px, py

    def _delete_panel(self, cv, th, x, y, w, u):
        """The bin's question on a stamp in use: the stamp and how many stand
        on the levels, then keep it, where the keys start, or the bin."""
        T, G = 72 * u, 12 * u
        n = self.pick["n"]
        px, py = self._stamp_panel(cv, th, x, y, w, 4 if n else 3, u)
        at = px + G + T + G
        if n:
            _ui.label(cv, (at, py + G, T, T), "x " + str(n), th["ink"], 1)
            at += T + G
        row = []
        for yes, name, ink, edge in ((0, "close", th["ink"], th["border"]),
                                     (1, "trash", th["danger"], th["danger"])):
            r = (at, py + G, T, T)
            cv.rrect(r[0], r[1], T, T, _ui.corner(12 * u), th["surface_alt"], edge, 2 * u)
            self.pic(cv, name, r, ink)
            self._target(r, ("delete", yes), row)
            at += T + G
        self._rows.append(row)

    def _move_panel(self, cv, th, x, y, w, u):
        """The move picker (a stamp's A held): the stamp, an arrow and the
        drawers it can go to, over the stamp; its kind's own tab dim."""
        k = self.kinds()
        key = self.pick["key"]
        T, G = 72 * u, 12 * u
        px, py = self._stamp_panel(cv, th, x, y, w, 5, u)
        self.small(cv, "arrow_right", (px + G + T, py + G, T, T), th["ink_dim"])
        row = []
        was = k.kind_of(key)
        for i, kind in enumerate(K.DRAWERS):
            r = (px + G + (2 + i) * (T + G), py + G, T, T)
            live = kind != was
            cv.rrect(r[0], r[1], T, T, _ui.corner(12 * u), th["surface_alt"],
                     th["value"] if live else th["border"], 2 * u if live else _ui.rim(2 * u))
            k.tab_look(cv, th, kind, r)
            if live:
                self._target(r, ("moveto", kind), row)
            else:
                cv.fillp(K.HALF)
                cv.rect(r[0], r[1], T, T, th["surface"])
                cv.fillp()
        self._rows.append(row)

    def _numbers(self, cv, th, x, y, w, h, nx, u):
        """The number picker: the number big, a cell a value in rows of
        five (two at least), each up to 64 px as the width holds, its count
        of dots; the bin at the last row's end."""
        p = self.pick
        G = NUM_GAP * u
        C = min(NUM_CELL * u, (w - 124 * u - 5 * G) // 6)
        nrows = max(2, (p["hi"] - p["lo"] + 5) // 5)
        ph = nrows * (C + G) - G + 32 * u
        px, py, pw, _ = self._panel(cv, th, x, y, w, ph, nx, u)
        nb = (px + 16 * u, py + 16 * u, 80 * u, ph - 32 * u)
        fill, edge, ink = self.plate(True)
        cv.rrect(nb[0], nb[1], nb[2], nb[3], _ui.corner(14 * u), fill, edge, 2 * u)
        text = str(p["cur"])
        k = 5 * u
        from block_editor_ui import _big_text
        _big_text(cv, text, nb[0] + (nb[2] - 8 * k * len(text)) // 2, nb[1] + (nb[3] - 8 * k) // 2,
                  k, ink)
        gx = nb[0] + nb[2] + 12 * u
        _f, edge, _i = self.tint(R.MOVE)
        ts = [("num", v) for v in range(p["lo"], p["hi"] + 1)]
        row = self._cards(cv, th, ts, ("num", p["cur"]), (gx, py + 16 * u, 5 * (C + G), ph - 32 * u),
                          5, C, G, u)
        tall = self.bin_of()                        # "reaches n": its rule's
        self.bin_tile(cv, th, (gx + 5 * (C + G), py + 16 * u + (nrows - tall) * (C + G), C,
                               tall * (C + G) - G), u, row)

    def _sprout(self, cv, r, s):
        x, y = r[0] + (r[2] - 8 * s) // 2, r[1] + (r[3] - 8 * s) // 2
        for j, (line, ink) in enumerate(_SPROUT):
            for i in range(8):
                if line >> (7 - i) & 1:
                    cv.rect(x + i * s, y + j * s, s, s, ink)


# The drum's picture, 8x8: (ink, a byte a row) a layer.
_DRUM = ((7, (0x3C, 0x42, 0xFF, 0, 0, 0, 0, 0)), (0, (0, 0x3C, 0, 0, 0, 0, 0, 0)),
         (8, (0, 0, 0, 0xAA, 0xAA, 0xAA, 0x54, 0)), (2, (0, 0, 0, 0x55, 0x55, 0x55, 0x2A, 0)))
# The grow tile's sprout, 8x8 a byte a row, each row's ink.
_SPROUT = ((0x00, 11), (0xC3, 11), (0xA5, 11), (0x5A, 11), (0x18, 11), (0x18, 11), (0x3C, 4),
           (0x7E, 4))
