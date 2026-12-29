# Map (grep -n a name to jump there):
#   PartHost        the host of a desk pane's own page (editor_part.py)
#   PartHost._sync  each part's state from the cores
#   PartHost.act    what the page's handlers ask: a pick, a verb, Insert
#   palette_items   a blocks category's rows in the palette
#   add_block       a palette row activated: its block at the Blocks pane's cursor
#   made_lines      the code the blocks make, as the made pane's lines
#   log_rows        the Reference's Log: the run's and the code's errors, to their line
#   goto            the Code pane on a file and line, with the keys
"""The desk Editor's own panes (docs/media/look_2026-10/EDITOR_LAYOUT.md's
World, Art, Code and Sound workspaces), over the editor cores the handheld
tabs edit (`SceneEditor`, `MusicEditor`, the blocks): each a part of
editor_part.py's page, hosted by `PartHost` on the pane's body -- the
Actor, the Sheet, the Reference's Sprites, Sounds, Map and Log, the
Stamps, the made code, the Blocks workspace's palette, and the Sound workspace's
list and Song. A change is the core's own (its undo step), synced to the
running game as the tab's is."""

import clip_record
import music_view as MV
import ui_draw as _ui_draw
import ui_font as _ui_font
from ticks import _ticks_ms
import blocks as B
import block_editor_ui as BUI
import block_pictures as _pictures
import view_host as _V


def _lines_of(text, w, fs):
    """`text` in the lines it takes `w` wide in the UI face at `fs`,
    broken at its words (a word wider than `w` alone on its line)."""
    out, cur = [], ""
    for word in text.split(" "):
        t = word if not cur else cur + " " + word
        if cur and _V.text_w(t, fs) > w:
            out.append(cur)
            cur = word
        else:
            cur = t
    out.append(cur)
    return out
from view_host import PageHost, cursor

_LIST_ROW = 28              # a list's row on the desk (style.json's stack_desk)

# Pane contents that are a part of the page, and the part each shows (the
# Sounds content is the Reference's outside the Sound workspace).
PAGES = ("actor", "sheet", "sprites", "stamps", "made", "palette", "sounds", "song", "maps", "log")


def part_of(desk, c):
    """The part pane content `c` shows on `desk`."""
    if c == "sounds" and desk.key != "sound":
        return "ref_sounds"
    return c


def _music(desk):
    mu = desk.ws.music_ui
    if mu.musicedit is None:
        mu.build()
    return mu, mu.musicedit


_WAVES = {}                 # a clip's pcm -> (its bars' count, its levels)


def _clip_sketch(cv, th, s, x, y, w, h, u):
    """A clip's tile (SPEC.md 8.4): its waveform as bars, the levels worked
    out once a recording and bar count; a clip without its file a flat line."""
    if s.pcm is None:
        cv.rect(x, y + h // 2, w, 1 * u, th["border"])
        return
    n = max(4, w // (3 * u))
    got = _WAVES.get(id(s.pcm))
    if got is None or got[0] is not s.pcm or got[1] != n:
        if len(_WAVES) > 16:
            _WAVES.clear()
        got = (s.pcm, n, clip_record.waveform(s.pcm, n))
        _WAVES[id(s.pcm)] = got
    clip_record.draw_bars(cv, x, y, w, h, got[2], n, th["value"], th["border"], 1 * u)


def _sketch(cv, th, s, x, y, w, h, u, ink=None):
    """A sound's sketch in neutral ink (colour is the channels'): its
    wave's glyph and its notes' picture; a clip, its waveform."""
    if getattr(s, "clip", None) is not None:
        _clip_sketch(cv, th, s, x, y, w, h, u)
        return
    ink = th["ink_dim"] if ink is None else ink
    if s.steps:
        MV.wave_glyph(cv, s.steps[0][1], x, y, 16 * u, h, ink, u)
    MV.contour(cv, x + 18 * u, y + 3 * u, w - 18 * u, h - 6 * u, s.steps, ink, u)


def new_sound(desk):
    """Sounds' New sound: a new sound at the end of the bank, alone."""
    desk.ws.music_ui.sound.new_sound()


# -- the block palette ---------------------------------------------------------------

_CALL = "\x00call:"


def _blocks(desk):
    bu = desk.ws.block_ui
    if bu.blocks_ed is None:
        bu.build()
    return bu, bu.blocks_ed


def palette_cats(values):
    """The categories the palette offers: those with a statement, or with
    a reporter (`values`)."""
    if not values:
        return BUI.palette_cats()
    return [c for c in B.categories() if _reporters(c)]


def _reporters(cat):
    return [t for t in B.blocks_in_category(cat) if B.block_def(t)["shape"] == B.SHAPE_EXPR]


def palette_items(be, cat, values=False, find=""):
    """(item, label) for the blocks category `cat` offers: its statements
    (`block_editor_ui.palette_items`), or its reporters (`values`); with
    `find`, every category's whose words hold it."""
    if find:
        want = find.strip().lower()
        return [it for c in palette_cats(values) for it in palette_items(be, c, values)
                if want in it[1].lower() and not it[0].startswith("\x00new")]
    if values:
        return [(t, BUI.palette_filled(B.block_def(t))) for t in _reporters(cat)]
    return BUI.palette_items(be, cat)


def add_block(desk, item, values=False):
    """A palette row activated: a statement at the Blocks pane's cursor's
    place (`BlockEditorUI._pal_add`), a make-one row's new one, or a
    reporter into the slot its cursor is on (`values`)."""
    bu, be = _blocks(desk)
    if be is None or bu.blk_graduated:
        return
    if values:
        bu.value_into_slot(item)
    else:
        bu._pal_add(item)
    desk.ws.mark_dirty()


# -- the code the blocks make ----------------------------------------------------------

_made = [None, -1, None, ""]    # [the editor, its edit count, the lines and the text made then]


def made_lines(be):
    """The blocks' code as lines, made again only when the program moved
    (its editor's `rev`)."""
    if _made[0] is not be or _made[1] != be.rev:
        try:
            src = B.compile_blocks(be.program)
        except B.BlockError as e:
            src = "# " + str(e)
        src = src.rstrip("\n")
        _made[0] = be
        _made[1] = be.rev
        _made[2] = src.split("\n")
        _made[3] = src
    return _made[2]


def made_text(be):
    """`made_lines` as one text."""
    made_lines(be)
    return _made[3]


# -- the Reference (the Code workspace's context pane) ---------------------------------

def _first_cell(tm):
    """Where the Reference's map opens: the first cell holding a tile."""
    for y in range(tm.h):
        for x in range(tm.w):
            if tm.mget(x, y):
                return (x, y)
    return (0, 0)


def log_rows(desk):
    """(text, file, row) for each error the Log names: the run's crash at its
    line, the code's own error."""
    ws = desk.ws
    out = []
    err, line = ws.cart_error, ws.run.player.crash_line
    if err:
        f = ws.run.player.crash_file or ws.text.code_file_name()
        if line:
            out.append(("%s:%d  %s" % (f, line, err), f, line - 1))
        else:
            out.append((str(err), None, None))
    if ws.code_err and ws.code_err_row is not None:
        f = ws.text.code_file_name()
        out.append(("%s:%d  %s" % (f, ws.code_err_row + 1, ws.code_err), f, ws.code_err_row))
    return out


def goto(desk, name, row):
    """The Code pane on file `name`, its caret on `row`, and the keys."""
    ws = desk.ws
    if row is None:
        return
    if name and name != ws.text.code_file_name():
        ws.text.open_code_file(name)
    ed = ws.editor
    if ed is not None:
        ed.goto_row(row)
    for n, (pane, _r, _p) in enumerate(desk.panes()):
        if "code" in pane:
            desk.focus_pane(n)
    ws.mark_dirty()


# -- the panes that are a page of their own ------------------------------------------

_SHEET_COLS, _SHEET_ROWS = 16, 8    # a sheet page: 16 x 8 tiles
SHEET_ZOOMS = (1, 2, 3, 4)          # the Sheet's zoom: a tile's pixels at 8 x this (the desk's unit)


class PartHost(PageHost):
    """Part `part`'s page (editor_part.py) on the desk `desk`'s pane body,
    the pane showing content `c`: its state from the cores (`_sync`), the
    canvases it draws, picks from and moves along (the sheet, the song's
    slots, the Reference's map, a sound's sketch), and the verbs its rows and
    buttons ask for (`act`)."""

    def __init__(self, desk, c, part):
        import editor_part
        PageHost.__init__(self, desk.ws, None, part, editor_part.part_page)
        self.desk = desk
        self.part = part
        self.tab = c                    # the pane content: whether the keys are in it
        self._sheet_at = None           # the sheet's pages as drawn: (x0, y0, page w, page h,
                                        # caption, columns, pages shown, the first, tile px, gap)
                                        # in its canvas
        self._cv_xy = (0, 0)            # the sheet canvas's corner, as drawn
        self._map_at = None             # the map as drawn: (x0, y0, cols, rows, tile px)
        self._items = ()                # the palette's blocks: (item, label)
        self._items_for = (None, -1, None, None, None)  # what they were made for: (editor, its rev,
                                        # category, Blocks or Values, the filter's words)
        self._cats_shown = None         # the categories the page was handed last
        self._fold = (None, 0, 0, False)  # the categories' fold: (width, scale, unit, folded)
        self._names = [None, 0, 0, ()]  # their names in lines: for the items, width, scale
        self._item_w = 0                # the width a palette row last drew
        self._cats_at = None            # the categories as drawn: (x0, y0, cell w, row h)
        self._snd_w = 0                 # a sounds row's width, as drawn
        self._lanes = None              # the lanes' pages: (what they were made from, the pages, the slot's)

    def _sync(self):
        part = self.part
        fn = getattr(self, "_sync_" + part, None)
        self.push((part, fn() if fn is not None else None))

    def _sync_actor(self):
        ws = self.ws
        roomy = ws.look.effective_font_scale() < 2
        se = ws.scene_ui.sceneedit
        a = se.selected() if se is not None else None
        if a is None:
            return (False, "", (), "", False, "", roomy)
        tag = str(a.get("tag") or "")
        got = []
        for row in se.rows:
            t = row.get("tag")
            if t and str(t) not in got:
                got.append(str(t))
        tags = tuple(got[:5])
        gap = "   " if roomy else "  "
        place = gap.join(("Tile %d" % a.get("tile", 0), "x %d" % a.get("x", 0), "y %d" % a.get("y", 0)))
        return (True, tag, tags, tag if tag in tags else "", bool(a.get("flip")), place, roomy)

    def _sync_sheet(self):
        return (self.desk._sheet_zoom,)

    def _sync_stamps(self):
        se = self.ws.scene_ui.sceneedit
        return (self.desk._sheet_zoom,
                (getattr(se, "stamp_tag", None) if se is not None else None) or "thing")

    def _sync_sprites(self):
        return (self.desk._sheet_zoom, "spr(%d, x, y)" % self.desk._cur_sprite())

    def _sync_made(self):
        _bu, be = _blocks(self.desk)
        return made_text(be) if be is not None else ""

    def _pal_mode(self):
        """Blocks or Values, the categories it offers and the current one
        among them."""
        st = self.desk.part_state
        mode = st.get("block mode", "blocks")
        cats = palette_cats(mode == "values")
        cat = st.get("block cat", "actors")
        if cat not in cats:
            cat = st["block cat"] = cats[0]
        return mode, cats, cat

    def _sync_palette(self):
        d = self.desk
        bu, be = _blocks(d)
        mode, cats, cat = self._pal_mode()
        if be is None:
            return (False, "", 0, False, self._row_h(), 0, "", mode, "", None)
        find = d.part_state.get("block find", "")
        rev = be.rev if cat == "myblocks" else 0      # My Blocks' calls are the program's
        k = self._items_for
        if k[0] is not be or k[1] != rev or k[2] != cat or k[3] != mode or k[4] != find:
            self._items = palette_items(be, cat, mode == "values", find)
            self._items_for = (be, rev, cat, mode, find)
        items = self._items
        note = ("No blocks hold those words" if not items and find
                else "Nothing to add here" if not items
                else "This cart is code now: its blocks only read" if bu.blk_graduated else "")
        rh = self._row_h()
        fold = self._cats_fold(self._rect[2] if self._rect is not None else 0)
        u = d._unit()
        w = self._item_w or ((self._rect[2] if self._rect is not None else 0) - 16 * u)
        lines = max([len(n) for n in self._names_in(w - self._item_inset() - 8 * u)] or [1])
        ih = rh if lines < 2 else max(rh, lines * self._line_h() + 8 * u)
        shown = None
        if self._cats_shown != cats:
            self._cats_shown = cats
            shown = [(c, BUI.cat_word(c)) for c in cats]
        rows = (len(cats) + 1) // 2
        return (True, cat, rows * rh + 12 * u, fold, ih, 0 if note else len(items), note, mode,
                bu._pal_where(), shown)

    def _line_h(self):
        """A wrapped palette name's line pitch: the UI face's ascent at the
        scale and a gap."""
        return _V.ui_line() * self.ws.look.effective_font_scale() + 2 * self.desk._unit()

    def _names_in(self, w):
        """The palette's names, each in the lines it takes `w` wide in the
        UI face: a name too long for one row wraps at its words. Kept while
        the names, `w` and the scale stand."""
        fs = self.ws.look.effective_font_scale()
        k = self._names
        if k[0] is not self._items or k[1] != w or k[2] != fs:
            k[0], k[1], k[2] = self._items, w, fs
            k[3] = [_lines_of(label, w, fs) for _i, label in self._items]
        return k[3]

    def _cats_fold(self, w):
        """Whether the categories fold into a cycle of them on a page `w`
        wide: where a name would not fit its half of two columns beside
        its colour (`draw_cats`)."""
        u = self.desk._unit()
        fs = self.ws.look.effective_font_scale()
        k = self._fold
        if k[0] != w or k[1] != fs or k[2] != u:
            need = 20 * u + max(_V.text_w(BUI.cat_word(c), fs) for c in B.categories())
            k = self._fold = (w, fs, u, bool(w) and 2 * need + 16 * u > w)
        return k[3]

    def _row_h(self):
        """A list's row: 28 desk units, taller where the text is (Large and
        Larger)."""
        fs = self.ws.look.effective_font_scale()
        return max(_LIST_ROW * self.desk._unit(), _V.ui_line() * fs + 8)

    def _snd_cur(self, me):
        """The key of the sounds row that is current: the slot's sound, or
        the sound alone ("" an empty slot)."""
        if self.part == "ref_sounds":
            return str(self.desk.part_state.get("ref sound", 0))
        if me.in_song() and me.slot_sound() < 0:
            return ""
        return str(me.sfx_idx)

    def _sync_sounds(self):
        _mu, me = _music(self.desk)
        if me is None:
            return (False, 0, (), "", False, "")
        cur = self._snd_cur(me)
        rows = tuple((str(k), cur == str(k)) for k in range(len(me.bank.sfx)))
        return (True, self._row_h(), rows, cur, clip_record.can_record(), "")

    def _sync_ref_sounds(self):
        _mu, me = _music(self.desk)
        if me is None:
            return (False, 0, (), "", False, "")
        st = self.desk.part_state
        st["ref sound"] = max(0, min(len(me.bank.sfx) - 1, st.get("ref sound", 0)))
        got = self._sync_sounds()
        return got[:4] + (False, "sfx(%d)" % st["ref sound"])

    def _sync_song(self):
        mu, me = _music(self.desk)
        if me is None:
            return (False, 0, (), "")
        v = mu.view
        u = self.desk._unit()
        w, h = self._lanes_room()
        _lw, _rw, shown, _lh, _ru, _ew = v.lanes_geom(me, w - 8 * u, h - 6 * u, u)
        v.per_page["lanes"] = shown
        v.unit = u
        n = me.slot_count()
        made = (me.bank.rev, me.view, me.slot, me.lane, me.sfx_idx, me.track_idx, me.sel, n,
                v.flashing(_ticks_ms()), v.drop, tuple(v.grid.spans), w, h)
        got = self._lanes
        if got is None or got[0] != made:
            sig = str(made)
            pages = [dict(k=str(p), sig=sig) for p in range(v.pages(n, shown))]
            got = self._lanes = (made, pages, str(min(me.slot // shown, len(pages) - 1)))
        return (True, h, got[1], got[2])

    def _lanes_room(self):
        """A page of the lanes: the view's size as the last frame laid it
        out, else the pane's body's."""
        r = self.rect_of("lpages")
        if r is None or r[2] <= 0 or r[3] <= 0:
            r = self._rect
        return (r[2], r[3]) if r is not None else (0, 0)

    def _sync_maps(self):
        if self.ws.run.project.tilemap is None:
            return (False, "")
        self._map_view(1, 1)
        cx, cy = self.desk.part_state["ref cell"]
        return (True, "mget(%d, %d)" % (cx, cy))

    def _sync_log(self):
        return tuple(t for t, _f, _r in log_rows(self.desk))

    def draw(self, r, dt):
        """The page on body rect `r`, on the pane's card (its ground)."""
        ws = self.ws
        cv = ws.sys_canvas
        th = ws.theme_colors
        pg = self._page()
        if self._rect != r:
            self._rect = r
        d = self.desk
        away = d.tab_of(d.focused()[0]) != self.tab
        self._host.begin(cv, th, r, True, False, away)
        self._sync()
        pg.paint(dt, cv, th, r, True)
        self._host.end()
        if not self._host.still():
            ws.request_frame()

    # -- what the handlers ask

    def act(self, verb, *args):
        ws = self.ws
        d = self.desk
        if verb == "insert":
            if ws.editor is not None:
                ws.history.code_burst_open()
                ws.editor.insert_text(self._shown[1][-1])
                ws.mark_dirty()
            return
        if verb == "zoom":
            i = SHEET_ZOOMS.index(d._sheet_zoom) + args[0]
            d._sheet_zoom = SHEET_ZOOMS[max(0, min(len(SHEET_ZOOMS) - 1, i))]
            ws.mark_dirty()
            return
        if verb == "cat":
            d.part_state["block cat"] = args[0]
            ws.mark_dirty()
            return
        if verb in ("mode", "find"):
            d.part_state["block " + verb] = args[0]
            ws.mark_dirty()
            return
        if verb == "where":
            _bu, be = _blocks(d)
            if be is not None:
                be.next_scope()
                ws.mark_dirty()
            return
        if verb == "block":
            if args[0].isdigit() and int(args[0]) < len(self._items):
                add_block(d, self._items[int(args[0])][0], self._pal_mode()[0] == "values")
            return
        if verb == "goto":
            rows = log_rows(d)
            if 0 <= args[0] < len(rows):
                goto(d, rows[args[0]][1], rows[args[0]][2])
            return
        if verb in ("sound", "play"):
            self._sound(verb, args[0])
            return
        if verb == "new_sound":
            new_sound(d)
            return
        if verb == "record":
            ws.music_ui.sound.open_record(d)
            return
        su = ws.scene_ui
        se = su.sceneedit
        if se is None or se.selected() is None:
            return
        if verb == "tag":
            if not args[0] or args[0] == se.selected().get("tag") or not se.set_tag(args[0]):
                return
        elif verb == "flip":
            se.toggle_flip()
        elif verb == "front":
            se.front_sel()
        elif verb == "back":
            se.back_sel()
        elif verb == "remove":
            se.delete_sel()
        su._sync_live()
        ws.mark_dirty()
        d._owe_restart("scene")

    def _sound(self, verb, k):
        """A sounds row picked (`sound`: the Song or a sound to edit; the
        Reference's the one whose call Insert puts) or its play tool."""
        ws = self.ws
        mu, me = _music(self.desk)
        if me is None:
            return
        if self.part == "ref_sounds":
            if verb == "sound":
                self.desk.part_state["ref sound"] = int(k)
            elif mu.music_preview == ("sfx", int(k)):
                mu._stop_music_preview()
            else:
                au = ws.run.audio
                if au is not None:
                    au.focus()
                    au.sound_stop()
                    au.sfx(int(k))
                    mu.music_preview = ("sfx", int(k))
            ws.mark_dirty()
            return
        if verb == "sound":
            n = int(k)
            if me.in_song() and me.slot_sound() < 0:
                me.assign(n)                    # an empty slot picked, then a sound: it plays there
            else:
                at = me.first_slot(n) if not (me.in_song() and me.slot_sound() == n) else None
                if at is not None:
                    me.select_slot(at[0], at[1])
                elif not (me.in_song() and me.slot_sound() == n):
                    me.pick_sound(n)
        elif mu.music_preview == ("sfx", int(k)):
            mu._stop_music_preview()
        else:
            me.pick_sound(int(k))
            mu.sound.hear()
        ws.mark_dirty()

    # -- the sounds' rows

    def draw_snd(self, cv, x, y, w, h, k):
        """Sounds row `k`: its number from 1, its name, its wave's glyph and
        its notes' picture in neutral ink (a clip its waveform), and how
        many slots of the song play it ("7×"), or the game's mark where
        none does: a sound only the game plays. A copy just made flashes."""
        mu, me = _music(self.desk)
        if me is None or not k.isdigit() or int(k) >= len(me.bank.sfx):
            return
        th = self.ws.theme_colors
        u = self.desk._unit()
        self._snd_w = w
        n = int(k)
        ink, dim = th["ink"], th["ink_dim"]
        if k == self._snd_cur(me):
            got = _V.current(cv, th, (x, y, w, h), 4 * u, item="row")
            if got is not None:
                ink = dim = got
        was = _ui_font.print_face("mono")
        _V.label(cv, (x + 4 * u, y, 20 * u, h), str(n + 1), dim, _V.ALIGN_RIGHT)
        _ui_font.print_font(was)
        name = getattr(me.bank.sfx[n], "name", None) or "Sound %d" % (n + 1)
        tail = 40 * u
        sk = min(48 * u, max(0, w - 30 * u - 70 * u - tail))
        _V.label(cv, (x + 30 * u, y, w - 30 * u - sk - tail, h), name, ink)
        if self.part == "sounds":
            _sketch(cv, th, me.bank.sfx[n], x + w - tail - sk, y + 6 * u, sk, h - 12 * u, u, dim)
            uses = me.uses(n)
            if uses:
                _V.label(cv, (x + w - tail, y, tail - 6 * u, h), "%d\u00d7" % uses, dim, _V.ALIGN_RIGHT)
            else:
                g = 18 * u
                self.ws.draw_icon("game", (x + w - tail + 10 * u, y + (h - g) // 2, 22 * u, g), dim, cv)
            if mu.view.flashing(_ticks_ms()) == n:
                cv.rrect(x + u, y + u, w - 2 * u, h - 2 * u, _ui_draw.corner(6 * u), None, ring=th["ink"])
            return
        _sketch(cv, th, me.bank.sfx[n], x + w - tail - sk, y + 6 * u, sk, h - 12 * u, u, dim)

    def snd_pointer(self, kind, x, y, k):
        """A tap on a row picks it (`_sound`); the Sound workspace's row
        dragged across onto a slot of the Song pane plays there
        (`EditorDesk.carry_sound`)."""
        if self.part == "sounds" and self.desk.carry_sound(kind, k):
            return
        if kind == "up":
            self._sound("sound", k)

    # -- the palette

    def draw_item(self, cv, x, y, w, h, k):
        """A block of the palette's category: its category's bar, its
        picture in its colour, its label."""
        if not k.isdigit() or int(k) >= len(self._items):
            return
        th = self.ws.theme_colors
        u = self.desk._unit()
        cat = self.desk.part_state.get("block cat", "actors")
        ink = self.ws.look.content_colors().get("block_" + cat, th["border"])
        cv.rect(x + 8 * u, y + 4 * u, 3 * u, h - 8 * u, ink)
        item = self._items[int(k)][0]
        pic = self.ws.block_ui.block_layout.pic
        _pictures.draw(cv, "call" if item.startswith(_CALL) else item, x + 15 * u,
                       y + (h - _pictures.SIZE * pic) // 2, ink, pic)
        if w != self._item_w:
            self._item_w = w                # the next sync's rows take its lines
            self.ws.mark_dirty()
        tx = self._item_inset()
        lines = self._names_in(w - tx - 8 * u)[int(k)]
        lh = self._line_h()
        ly = y + (h - len(lines) * lh) // 2
        for i in range(len(lines)):
            _V.label(cv, (x + tx, ly + i * lh, w - tx - 8 * u, lh), lines[i], th["ink"])

    def _item_inset(self):
        """A palette item's label's x off its row's left: past the bar and
        the block's picture, at the Blocks outline's scale."""
        u = self.desk._unit()
        return 20 * u + _pictures.SIZE * self.ws.block_ui.block_layout.pic

    def draw_cats(self, cv, x, y, w, h):
        """The palette's categories in two columns, each by its colour, the
        current one marked."""
        th = self.ws.theme_colors
        u = self.desk._unit()
        cols = self.ws.look.content_colors()
        cat = self.desk.part_state.get("block cat", "actors")
        pad = 6 * u
        cw = (w - 2 * pad - 4 * u) // 2
        rh = self._row_h()
        self._cats_at = (pad, pad, cw, rh)
        for n, k in enumerate(self._pal_mode()[1]):
            label = BUI.cat_word(k)
            cx = x + pad + (n % 2) * (cw + 4 * u)
            cy = y + pad + (n // 2) * rh
            ink = th["ink"]
            if k == cat:
                got = _V.current(cv, th, (cx, cy, cw, rh), 4 * u, item="row")
                ink = got if got is not None else ink
            d = 8 * u
            cv.rrect(cx + 5 * u, cy + (rh - d) // 2, d, d, 2 * u, cols.get("block_" + k, th["border"]))
            _V.label(cv, (cx + 18 * u, cy, cw - 20 * u, rh), label, ink)

    def _cat(self, n):
        k = self._pal_mode()[1][n]
        st = self.desk.part_state
        if st.get("block cat") != k:
            st["block cat"] = k
            self.ws.mark_dirty()

    def cats_pointer(self, kind, x, y):
        """A press on a category opens its blocks."""
        g = self._cats_at
        if g is None or kind != "down":
            return
        x0, y0, cw, rh = g
        col, row = (x - x0) // (cw + 4 * self.desk._unit()), (y - y0) // rh
        if x >= x0 and y >= y0 and col < 2 and 0 <= row * 2 + col < len(self._pal_mode()[1]):
            self._cat(row * 2 + col)

    def cats_keys(self, i):
        """The arrows across the two columns open the next category; one
        past the grid's edge is not taken."""
        dx = i.steps("right") - i.steps("left")
        dy = i.steps("down") - i.steps("up")
        if not (dx or dy):
            return False
        keys = self._pal_mode()[1]
        cur = self.desk.part_state.get("block cat", "actors")
        n = keys.index(cur) if cur in keys else 0
        m = n + dx + 2 * dy
        if not 0 <= m < len(keys) or (dx and m // 2 != n // 2):
            return False
        self._cat(m)
        return True

    # -- the Song's slots

    def draw_slots(self, cv, x, y, w, h, page):
        """Page `page` of the song's four lanes of slots
        (`MusicView.draw_lanes`), the presses' rects kept in the canvas's
        coordinates."""
        mu, me = _music(self.desk)
        if me is None:
            return
        u = self.desk._unit()
        v = mu.view
        v.draw_lanes(cv, self.ws.theme_colors, me, x + 4 * u, y + 2 * u, w - 8 * u, h - 6 * u, u,
                     _ticks_ms(), page)
        key = MV.page_key("lanes", page)
        hs = v.hits.get(key)
        if hs:
            v.hits[key] = [(hx - x, hy - y, hw, hh, vb, a) for hx, hy, hw, hh, vb, a in hs]

    def slots_pointer(self, kind, x, y, page):
        """A press on page `page` of the lanes: the Music pane's
        (`_Music.press`)."""
        self.ws.music_ui.sound.press_part(MV.page_key("lanes", page), kind, x, y)

    def lanes_at(self, px, py):
        """The slot of the lanes under (px, py) on the glass, as the last
        frame drew them: (row, lane), else None."""
        vr = self.rect_of("lpages")
        if vr is None or not (vr[0] <= px < vr[0] + vr[2] and vr[1] <= py < vr[1] + vr[3]):
            return None
        v = self.ws.music_ui.view
        for row in self._lanes[1] if self._lanes is not None else ():
            r = self.rect_of(row["k"] + "/slots")
            if r is not None and r[0] <= px < r[0] + r[2] and r[1] <= py < r[1] + r[3]:
                verb, arg = v.hit(MV.page_key("lanes", int(row["k"])), px - r[0], py - r[1])
                return arg if verb == "slot" else None
        return None

    # -- the Reference's map

    def _map_view(self, cols, rows):
        """The picked cell, and the view's corner kept round it, `cols` x
        `rows` cells shown."""
        tm = self.ws.run.project.tilemap
        st = self.desk.part_state
        if "ref cell" not in st:
            st["ref cell"] = _first_cell(tm)
        cx, cy = st["ref cell"]
        cx = max(0, min(tm.w - 1, cx))
        cy = max(0, min(tm.h - 1, cy))
        vx, vy = st.get("ref view", (0, 0))
        vx = max(min(vx, cx), cx - cols + 1)
        vy = max(min(vy, cy), cy - rows + 1)
        vx = max(0, min(vx, max(0, tm.w - cols)))
        vy = max(0, min(vy, max(0, tm.h - rows)))
        st["ref cell"] = (cx, cy)
        st["ref view"] = (vx, vy)
        return cx, cy, vx, vy

    def draw_map(self, cv, x, y, w, h):
        """The Reference's Map: the cart's map at 1x from the view's corner,
        the picked cell ringed."""
        ws = self.ws
        tm, sh = ws.run.project.tilemap, ws.sheet
        self._map_at = None
        if tm is None or sh is None:
            return
        th = ws.theme_colors
        u = self.desk._unit()
        pad = 6 * u
        tw = 8 * u
        cols = max(1, (w - 2 * pad) // tw)
        rows = max(1, (h - pad) // tw)
        mx, my, mw, mh = x + pad, y + pad, cols * tw, rows * tw
        self._map_at = (pad, pad, cols, rows, tw)
        cx, cy, vx, vy = self._map_view(cols, rows)
        cv.rect(mx, my, mw, mh, th["surface_alt"])
        cv.clip(mx, my, mw, mh)
        for row in range(min(rows, tm.h - vy)):
            for col in range(min(cols, tm.w - vx)):
                t = tm.mget(vx + col, vy + row)
                if t:
                    img = sh.tile_image(t, 0)
                    if img is not None:
                        cv.spr(img, mx + col * tw, my + row * tw, u)
        self.desk.unclip(cv)
        cursor(cv, (mx + (cx - vx) * tw, my + (cy - vy) * tw, tw, tw))

    def map_pointer(self, kind, x, y):
        """A press on the map picks its cell."""
        g = self._map_at
        if g is None or kind not in ("down", "drag"):
            return
        x0, y0, cols, rows, tw = g
        if not (x0 <= x < x0 + cols * tw and y0 <= y < y0 + rows * tw):
            return
        st = self.desk.part_state
        vx, vy = st.get("ref view", (0, 0))
        st["ref cell"] = (vx + (x - x0) // tw, vy + (y - y0) // tw)
        self.ws.mark_dirty()

    def map_keys(self, i):
        """The arrows move the map's cell."""
        if self.ws.run.project.tilemap is None:
            return False
        dx = i.steps("right") - i.steps("left")
        dy = i.steps("down") - i.steps("up")
        if not (dx or dy):
            return False
        st = self.desk.part_state
        cx, cy = st.get("ref cell", (0, 0))
        st["ref cell"] = (cx + dx, cy + dy)
        self.ws.mark_dirty()
        return True

    def map_wheel(self, d):
        """The wheel over the map: `d` notches, three rows each."""
        st = self.desk.part_state
        vx, vy = st.get("ref view", (0, 0))
        cx, cy = st.get("ref cell", (0, 0))
        st["ref view"] = (vx, max(0, vy + 3 * d))
        st["ref cell"] = (cx, max(0, cy + 3 * d))
        self.ws.mark_dirty()

    # -- the sheet

    def _cur(self):
        """The tile the sheet rings: the Stamps' brush, else the sprite."""
        if self.tab == "stamps":
            se = self.ws.scene_ui.sceneedit
            return se.n if se is not None else -1
        return self.desk._cur_sprite()

    def _sheet_grid(self, w, h):
        """The Sheet's pages (16 x 8 tiles each) as a grid in a canvas `w`
        by `h`, at the desk's zoom (a tile 8 x zoom pixels at the desk's
        unit): (columns, rows, page w, page h, caption, gap, tile px), as
        many columns as the width takes, wrapping into the rows the height
        takes, at least one of each."""
        u = self.desk._unit()
        tw = 8 * self.desk._sheet_zoom * u
        pw, ph = _SHEET_COLS * tw, _SHEET_ROWS * tw
        cap, gap = 20 * u, 6 * u
        cols = max(1, w // (pw + cap))
        rows = max(1, (h + gap) // (ph + gap))
        return cols, rows, pw, ph, cap, gap, tw

    def draw_sheet(self, cv, x, y, w, h):
        """The sprite sheet's pages as a grid (`_sheet_grid`) from the first
        shown, each captioned with its number at its left, the grid centred
        down the canvas; the current tile ringed by the cursor."""
        ws = self.ws
        sh = ws.sheet
        self._sheet_at = None
        if sh is None:
            return
        th = ws.theme_colors
        u = self.desk._unit()
        pages = max(1, sh.rows // _SHEET_ROWS)
        cols, rows, pw, ph, cap, gap, tw = self._sheet_grid(w, h)
        first = self._sheet_first(pages, cols * rows, cols)
        n = min(pages - first, cols * rows)
        used = (n + cols - 1) // cols
        top = y + max(0, (h - used * (ph + gap) + gap) // 2)
        self._cv_xy = (x, y)
        self._sheet_at = (cap, top - y, pw, ph, cap, cols, n, first, tw, gap)
        cur = self._cur()
        ring = None
        for k in range(n):
            pg = first + k
            px = x + cap + (k % cols) * (pw + cap)
            py = top + (k // cols) * (ph + gap)
            cv.print(str(pg + 1), px - cap + 6 * u, py, th["ink_dim"], 1)
            cv.rect(px, py, pw, ph, th["surface_alt"])
            cv.sspr(sh, 0, pg * _SHEET_ROWS * 8, _SHEET_COLS * 8, _SHEET_ROWS * 8, px, py, pw, ph, 0)
            t = cur - pg * _SHEET_ROWS * _SHEET_COLS
            if 0 <= t < _SHEET_ROWS * _SHEET_COLS:
                ring = (px + (t % _SHEET_COLS) * tw, py + (t // _SHEET_COLS) * tw, tw, tw)
        if ring is not None:
            cursor(cv, ring)

    def _sheet_first(self, pages, n, cols):
        """The first page the Sheet shows, `n` at a time a row of `cols` at
        a time: the desk's, held where the pages fill the grid."""
        d = self.desk
        last = max(0, pages - n)
        last = (last + cols - 1) // cols * cols
        d._sheet_page = max(0, min(last, d._sheet_page)) // cols * cols
        return d._sheet_page

    def sheet_wheel(self, step):
        """The wheel over the Sheet: its grid a row of pages on (`step` 1)
        or back (-1), where there are more."""
        g = self._sheet_at
        sh = self.ws.sheet
        if g is None or sh is None:
            return False
        cols, n = g[5], g[6]
        pages = max(1, sh.rows // _SHEET_ROWS)
        d = self.desk
        was = d._sheet_page
        if step > 0 and was + n < pages:
            d._sheet_page = was + cols
        elif step < 0 and was > 0:
            d._sheet_page = max(0, was - cols)
        return d._sheet_page != was

    def _tile_at(self, x, y):
        """The tile under (x, y) in the canvas, or -1."""
        g = self._sheet_at
        if g is None:
            return -1
        x0, y0, pw, ph, cap, cols, n, first, tw, gap = g
        if x < x0 or y < y0:
            return -1
        c, r = (x - x0) // (pw + cap), (y - y0) // (ph + gap)
        ax, ay = x - x0 - c * (pw + cap), y - y0 - r * (ph + gap)
        k = r * cols + c
        if not (0 <= c < cols and 0 <= k < n and 0 <= ax < pw and 0 <= ay < ph):
            return -1
        return ((first + k) * _SHEET_ROWS + ay // tw) * _SHEET_COLS + ax // tw

    def sheet_pointer(self, kind, x, y):
        """A press on the sheet, its slide and its release: the tile under
        it picked (`_pick_tile`), its loupe over the finger while held."""
        d = self.desk
        if kind == "menu":
            return
        if kind == "up":
            d._loupe = None
            self.ws.mark_dirty()
            return
        t = self._tile_at(x, y)
        if t < 0:
            return
        self._pick_tile(t)
        d._loupe = (t, self._cv_xy[0] + x, self._cv_xy[1] + y)
        self.ws.mark_dirty()

    def _pick_tile(self, t):
        """Tile `t` picked: the Stamps' brush, else the sprite (`EditorDesk._pick`)."""
        ws = self.ws
        if self.tab == "stamps":
            se = ws.scene_ui.sceneedit
            if se is None or se.n == t:
                return
            se.set_brush(t)
        elif self.desk._cur_sprite() == t:
            return
        else:
            self.desk._pick(t)
        ws.request_frame()

    def sheet_keys(self, i):
        """The arrows along the sheet: the next tile picked, the pages shown
        following it; one past the sheet's edge is not taken."""
        ws = self.ws
        sh = ws.sheet
        if sh is None:
            return False
        dx = i.steps("right") - i.steps("left")
        dy = i.steps("down") - i.steps("up")
        if not (dx or dy):
            return False
        cur = self._cur()
        n = cur + dx + dy * _SHEET_COLS
        if not 0 <= n < sh.cols * sh.rows or (dx and n // _SHEET_COLS != cur // _SHEET_COLS):
            return False
        self._pick_tile(n)
        page = n // (_SHEET_COLS * _SHEET_ROWS)
        d = self.desk
        g = self._sheet_at
        cols, shown = (g[5], g[6]) if g is not None else (1, 1)
        if page < d._sheet_page:
            d._sheet_page = page // cols * cols
        elif page >= d._sheet_page + shown:
            d._sheet_page = (page - shown) // cols * cols + cols
        ws.mark_dirty()
        return True
