# Map (grep -n a name to jump there):
#   BlockLayout                     the page's geometry: the outline's rows and the foot
#   BlockEditorUI                   the structured-outline UI over a cart's block program
#   BlockEditorUI.build             build the BlockEditor over the cart's program
#   BlockEditorUI.save_blocks       compile-on-save to the cart's source
#   BlockEditorUI.graduate_to_code  the one-way graduation to code
"""The block editor's UI layer (issue #29 Part 2): the structured outline of a
cart's block program, its palette, its menus and pickers, and the name/text prompts.

Two layers, the same split as the console's other sub-editors:
  * BlockEditor (runtime/editors/editors_block.py) -- the pure tree-edit core: flattens the
    program into cursor-addressable rows, inserts/deletes/moves blocks, sets
    slot values. No canvas, no input.
  * BlockEditorUI (here) -- the UI: the host of the `uitree` page
    `runtime/editors/editor_blocks.py` (the handheld's tab and a desk Editor's
    Blocks pane alike), which draws the outline, the menus and the prompts:
    it writes the core's state into the page's, draws the outline's rows,
    takes the outline's keys and does what the page's handlers ask --
    the menus' and the prompts' state, save and graduation.

One instance lives on Workstation (`ws.block_ui`), with a back-reference to
it for the primitives it shares with the rest of the console (canvas, input,
cart, carts_store, _with_sd, set_menu_view, _leave_or_home,
_btn, editor, pointer, sys_canvas). `NAMES` / `_err_text` are injected at
construction instead of imported back from console.py, which would be a
circular import.
"""

import ui_draw as _ui_draw
import ui_font as _ui_font
import uitree_editor
import editor_blocks
import block_pictures as _pictures

from editors_block import BlockEditor, tree_clone
from editors_scene import parse_rows as _scene_rows
from editors_base import TextEntry, text_key as _text_key
# The block vocabulary/compiler (#29). Mirrors console.py's own import (see its
# comment there): bare `blocks` on the device (frozen top-level) and once
# host_app has aliased it on the host, or `runtime.blocks` when a test loads
# this module directly without that alias.
import blocks as _blocks_mod
import moy_carts as _moy_carts
from layout_base import LayoutBase, BASE_W as _BASE_W, BASE_H as _BASE_H
import layout_base as _layout_base

# An outline row's pitch and a depth's indent, at the font scale: the page's
# table rows are ROW tall on a handheld (`BlockLayout.row`, at its chrome
# scale where a tap floor raised it), or the text's height; DESK_ROW and
# DESK_INDENT on the desk, its plates as tall as a 32 pixel picture. A
# slot's tap target is at least TAP wide where a finger is the pointer.
ROW = 22
INDENT = 14
TAP = 44
DESK_ROW = 36
DESK_INDENT = 22
GRIP = 24              # a movable row's drag grip at the row's end, on a desk (fs 1)
# The number picker's cell on the desk (half that, at the font scale, on a
# handheld).
PICK_CELL = 64
# The narrowest value card whose foot holds two variables by name beside
# Use a block, at the font scale.
VAL_TWO = 340

# The menus (a block's actions, a slot's options, variables or reporters) are
# the page's popover, its keys the engine's; B closes one.
_BLK_MENU_ROWS = 10

# The menu's caption by its mode.
MENU_TITLES = {"dropdown": "Pick one",
               "variable": "Pick a variable", "valvar": "Pick a variable", "list": "Pick a list",
               "expr": "Pick a value", "actions": "Block actions",
               "proc": "Edit this block"}

# The entry prompts (the page's dialog): their titles by kind and the field's
# caption by kind; a name's says the rule for one.
_KBD_TITLES = {"text": "Type some text", "proc": "Name your block",
               "param": "Name an input"}
_KBD_CAPTIONS = {"text": "Text"}
# In-row slot editing: tapping/right-step on a selected block cycles to its NEXT
# editable slot; that slot is highlighted, and A opens its editor (number bump,
# variable/dropdown picker, expr -> a nested expression insert).
# Kid-facing category names for the palette (the catalog ids are terse keys).
_CAT_LABEL = {
    "events": "When...", "control": "Control", "draw": "Draw", "input": "Buttons",
    "variables": "Variables", "lists": "Lists", "actors": "Sprite", "looks": "Looks",
    "operators": "Math", "sound": "Sound", "myblocks": "My Blocks",
}

# Sentinel menu row: "make a brand-new variable + name it". It heads the Variables
# block list AND the variable-slot picker, so a kid can always create + name a
# variable with just ▲▼ + A (no dragging) and then use it everywhere (#29 Bug 2).
_NEW_VAR_ITEM = "\x00new_var"
_NEW_VAR_LABEL = "+ new variable"

# The list analogue (#48): heads the Lists block list AND the list-slot picker, so a
# kid creates + names a list the same way they make a variable.
_NEW_LIST_ITEM = "\x00new_list"
_NEW_LIST_LABEL = "+ new list"

# Custom blocks (#48: My Blocks / procedures). "+ new block" heads the My Blocks
# category (create + name a proc), then one "call NAME" row per defined proc --
# encoded as the _CALL_PREFIX + the proc name so a menu item stays a plain string.
_NEW_PROC_ITEM = "\x00new_proc"
_NEW_PROC_LABEL = "+ new block"
_CALL_PREFIX = "\x00call:"
# The PROC ACTIONS menu (opened with A on a define-hat): add/remove an input, rename
# or delete the whole block. Sentinels so they never collide with a real block id.
_PROC_ADD = "\x00proc_add"
_PROC_RENAME = "\x00proc_rename"
_PROC_DELP = "\x00proc_delp"
_PROC_DEL = "\x00proc_del"
_PROC_LABELS = {
    _PROC_ADD: "Add an input",
    _PROC_RENAME: "Rename block",
    _PROC_DELP: "Remove last input",
    _PROC_DEL: "Delete this block",
}

# Sentinel menu row in the expr-slot chooser: "type a number" -- the Scratch white
# editable oval. It heads the reporter list so a typed literal (the common case:
# `set score to 0`, `> 100`) is the first, obvious choice; picking it opens the
# number keypad instead of dropping a block (#29).
_NUM_LITERAL_ITEM = "\x00num_lit"
_NUM_LITERAL_LABEL = "123 type a number"

# The #93 BLOCK ACTIONS menu items (context-sensitive rows, built by
# _blk_open_actions). Sentinels so they never collide with a real block id.
_ACT_COPY = "\x00act_copy"
_ACT_DUP = "\x00act_dup"
_ACT_PASTE = "\x00act_paste"
_ACT_MOVE = "\x00act_move"
_ACT_ADD = "\x00act_add"
_ACT_FOLD = "\x00act_fold"
_ACT_DEL = "\x00act_del"
_ACT_CODE = "\x00act_code"
_ACT_LABELS = {
    _ACT_ADD: "Add a block",
    _ACT_COPY: "Copy",
    _ACT_DUP: "Duplicate",
    _ACT_PASTE: "Paste here",
    _ACT_MOVE: "Move...",
    _ACT_DEL: "Delete",
    _ACT_CODE: "See code",
}

# The outline's letter keys on a keyboard (the T-Deck's and a desk's): add,
# move (grab), copy and paste; its menu is M, every keyboard's menu key
# (the hint action `options`), and Delete deletes.
_K_ADD, _K_MOVE, _K_MENU, _K_COPY, _K_PASTE = "n", "g", "m", "c", "v"
_K_DEL = 127

# The hints under the outline: (key or hint action, its word), by the input
# in use, and while a block moves.
_HINTS = {
    "tdeck": (("N", "Add"), ("G", "Move"), ("options", "Menu"), ("back", "Back")),
    "keys": (("change", "Slot"), ("N", "Add"), ("G", "Move"), ("options", "Menu"),
             ("Del", "Delete")),
    "pad": (("more", "Add"), ("options", "Menu"), ("back", "Back")),
}
# A pad that reaches the menu only by a chord (the CoreS3's Select+A, its
# `ui_draw.menu_twin`) reaches Add by one too: the band names A's verb on the
# cursor's row instead (Add on an add row or a body, Edit on a block's
# values), so one chord at most stands in it. Add stays under Select+B.
_HINTS_CHORD = {"Edit": (("confirm", "Edit"), ("options", "Menu"), ("back", "Back")),
                "Add": (("confirm", "Add"), ("options", "Menu"), ("back", "Back")),
                None: (("options", "Menu"), ("back", "Back"))}
_HINTS_MOVING = (("scroll", "Spot"), ("confirm", "Drop"), ("back", "Cancel"))
# A card's Cancel: the T-Deck's Backspace rubs out a digit there (the page's
# typed keys take it), so its key is a field's cancel, Mic+Backspace.
_HINTS_CARD = {"tdeck": (("cancel", "Cancel"),), "keys": (("back", "Cancel"),)}
_HINTS_PAL = {
    "tdeck": (("I", "Where"), ("search", "Search"), ("change", "Pane"), ("back", "Close")),
    "keys": (("I", "Where"), ("search", "Search"), ("change", "Pane"), ("back", "Close")),
    "pad": (("change", "Pane"), ("confirm", "Add"), ("back", "Close")),
}


# The palette's own category: the blocks added last, newest first.
PAL_RECENT = "recent"
PAL_RECENT_N = 8
_PAL_NEW = {_blocks_mod.CAT_VARIABLES: (_NEW_VAR_ITEM, _NEW_VAR_LABEL),
            _blocks_mod.CAT_LISTS: (_NEW_LIST_ITEM, _NEW_LIST_LABEL),
            _blocks_mod.CAT_PROCS: (_NEW_PROC_ITEM, _NEW_PROC_LABEL)}


def _statement(t):
    """Whether block type `t` stands in a script: a statement or a C-block
    (a hat heads one, a reporter goes in a slot)."""
    d = _blocks_mod.block_def(t)
    return d is not None and d["shape"] in (_blocks_mod.SHAPE_STATEMENT, _blocks_mod.SHAPE_CBLOCK)


def palette_filled(d):
    """A catalog block's label as a new block reads: each slot its default,
    one with none its name ("move by {dx} {dy}" reads "move by 2 0")."""
    label = d.get("palette_label") or d["label"]
    for slot in d.get("slots", ()):
        v = slot.get("default")
        if v is not None:
            label = label.replace("{%s}" % slot["name"], str(v))
    label = label.replace("{", "").replace("}", "")
    while "  " in label:
        label = label.replace("  ", " ")
    return label.strip()


def palette_items(be, cat, recent=()):
    """(item, label) for the statements category `cat` offers: its make-one
    row first where it has one, My Blocks' calls, the recent's `recent`;
    never a hat or a reporter."""
    if cat == PAL_RECENT:
        return [(t, palette_filled(_blocks_mod.block_def(t))) for t in recent]
    out = []
    if cat in _PAL_NEW:
        out.append(_PAL_NEW[cat])
    if cat == _blocks_mod.CAT_PROCS:
        for n in (be.proc_names() if be is not None else []):
            out.append((_CALL_PREFIX + n, "call " + n))
        return out
    for t in _blocks_mod.blocks_in_category(cat):
        if _statement(t):
            out.append((t, palette_filled(_blocks_mod.block_def(t))))
    return out


def cat_word(c):
    """Category `c` in a child's words ("When...", "Sprite", "Math")."""
    return _CAT_LABEL.get(c, c)


def palette_cats():
    """The categories that hold a statement, in the catalog's order (the
    Buttons and the Math are reporters alone)."""
    return [c for c in _blocks_mod.categories()
            if c in _PAL_NEW or any(_statement(t) for t in _blocks_mod.blocks_in_category(c))]


def _blk_plain_label(label):
    """A block's display label with the {slot} placeholders stripped to bare names,
    so a menu/row reads like 'repeat times' or 'if cond'. The renderer fills the
    real slot values inline; this is the human template without the braces."""
    out = ""
    for ch in str(label):
        if ch == "{":
            out += ""              # drop the brace; keep the slot name that follows
        elif ch == "}":
            out += ""
        else:
            out += ch
    return out


def _compiled(prog, store):
    """Block program `prog` compiled, and the store's parse check of the
    source: (src, (ok, message)); no store checks nothing."""
    src = _blocks_mod.compile_blocks(prog)
    return src, (store.compile_check(src) if store else (True, ""))


def _slot_value(block, name):
    """Slot `name`'s value on `block`: a call's `argN` from its args list."""
    p = block.get("p", {}) or {}
    if block.get("t") == _blocks_mod.CALL and name[:3] == "arg":
        args = p.get("args") or []
        i = int(name[3:])
        return args[i] if i < len(args) else None
    return p.get(name)


def _blk_num_allow(c, text):
    """A number literal: digits, one leading '-' and at most one '.'
    (parse_number_literal tolerates more; the filter keeps the buffer honest)."""
    return c.isdigit() or (c == "-" and not text) or (c == "." and "." not in text)


def _blk_name_allow(c, text):
    """A variable / list / block / input name: name-legal characters only."""
    return c.isalpha() or c.isdigit() or c in ("_", " ", "-")


# Which characters each prompt kind types; a kind not listed is a NAME.
_BLK_KBD_ALLOW = {"text": None}

class BlockLayout(LayoutBase):
    """The block editor's geometry, from the SYSTEM canvas size (w, h) and
    font scale: the content rect the page lays out in, on the handheld and
    in a desk Editor's Blocks pane alike; a row's least pitch (`row`) and its plate's least
    height (`plate`), both taller where the text is (`BlockEditorUI.row_h`),
    the picture's scale (`pic`, its 16 pixels each that square) and the
    least width a slot's tap target is (`hit`, bleeding past the value it
    stands on); a depth's indent (`indent`), a body's spine's width
    (`spine`), the pad either side of a slot's value on its pill (`pill`)
    and a fold chevron's width (`chev`); the number picker's cell and gap
    (`pick_*`)."""

    def __init__(self, w=_BASE_W, h=_BASE_H, font_scale=1,
                 chrome_scale=None):
        LayoutBase.__init__(self, w, h, font_scale,
                            chrome_scale=chrome_scale)
        fs = self.fs
        desk = _layout_base.metric_class() == _layout_base.DESK
        self.pic = (2 if desk else 1) * fs
        self.plate = _pictures.SIZE * self.pic + (0 if desk else 2) * fs
        # a board's tap floor (a chrome scale over the font scale) grows the
        # rows and the slots' targets as it grows the rest of the chrome
        self.row = max(self.plate + 2 * fs, DESK_ROW if desk else ROW * self.cs)
        self.hit = TAP if desk or self.cs > fs else 0
        self.indent = (DESK_INDENT if desk else INDENT) * fs
        self.spine = (4 if desk else 3) * fs
        self.pill = (4 if desk else 3) * fs
        self.chev = (12 if desk else 8) * fs
        # the number picker's pad: two rows of five cells, the number big
        # beside them (`BlockEditorUI._pick_geo`)
        self.pick_cell = PICK_CELL if desk else PICK_CELL // 2 * fs
        self.pick_gap = (6 if desk else 3) * fs


def _big_text(cv, text, x, y, k, ink):
    """`text` in the print font's 8x8 glyphs grown `k` times, nearest, its
    left top at (x, y): the number picker's number in a pixel theme."""
    for n in range(len(text)):
        cols = cv.glyph_cols(text[n])
        if cols is None:
            continue
        for j in range(8):
            bits = cols[j]
            r = 0
            while bits:
                if bits & 1:
                    cv.rect(x + (8 * n + j) * k, y + r * k, k, k, ink)
                bits >>= 1
                r += 1


class _Damage:
    def __init__(self, ws):
        self.ws = ws

    def all(self):
        self.ws.mark_dirty()


class BlockEditorUI:
    """The structured-outline UI over a cart's block program: cursor + palette
    + inline prompts (draw + input/pointer). One instance lives on Workstation
    (`self.block_ui`), built at its first use and let go as the Editor is left
    (`Workstation.release_editor`); `ws.block_ui.build()` is
    called lazily from `set_menu_view("blocks")` the first time a cart's block
    editor is opened, exactly like the pre-extraction code did inline."""

    def __init__(self, ws, names, err_text, clamp_scroll):
        self.ws = ws
        # Injected instead of imported back from console.py (see module docstring):
        # console.py builds this instance, so `import console` here would be a real
        # circular import at BlockEditorUI's own module-load time. `clamp_scroll` is
        # the tiny shared scrolloff helper (#dedup, stage 1) chrome holds --
        # injected here instead of duplicated.
        self._NAMES = names
        self._err_text = err_text
        self._clamp_scroll = clamp_scroll
        # Block editor (#29 Part 2): a BlockEditor over the cart's block program +
        # the structured-outline UI state. `blocks_ed` is built lazily on first open.
        self.blocks_ed = None         # BlockEditor while menu_view == "blocks"
        self.blk_slot = 0             # which slot of the selected block is highlighted
        self.blk_menu = None          # the open menu's state dict, or None
        self.blk_status = None        # last block-editor SAVE result text
        self.blk_protect = False      # block editor opened on a hand-written-code cart
        self.blk_graduated = False    # cart has GRADUATED (Stage 8): blocks read-only
        self.blk_kbd = None           # inline name-entry prompt state dict, or None
        self.blk_pick = None          # the number picker's state dict, or None
        self.blk_val = None           # the value editor's (or the colour picker's) state, or None
        self.blk_pal = None           # the palette's state, or None
        self._paletted = 0            # the palette the page shows (0 none)
        self._pal_cat = None          # the category the palette opened on last
        self._recent = []             # the block types added from it, newest first
        self._valued = 0              # the value editor the page shows (0 none)
        self._pick_gen = 0            # the pickers opened, each its number
        self._picked = 0              # the picker the page shows (0 none)
        self.block_layout = BlockLayout()
        self._page = None             # the page's engine (editor_blocks.py), made at its first use
        self._host = _ui_draw.kept_host(ws.kept_hosts, "editor_blocks", "editor_blocks", self)
        self._rect = None               # the page's rect, as the layout last placed it
        self._kbd_gen = 0             # the prompts opened, each its number
        self._asked = 0               # the prompt the page's dialog shows (0 none)
        self._px = 0                  # the last press's x (a row's slot is found by it)
        self._gripping = False        # a press on a row's drag grip moves its block
        self._ox = 0                  # the outline's left, as its rows were last drawn
        self._made = [None] * 14      # what the page's values were made from (`_sync`)
        self._shown = None            # what `_sync` wrote last
        self._at_shown = None         # the cursor's row and slot `_sync` wrote last
        self._slot_shown = None
        self._rows = []               # the outline's rows, made with `_made`
        self._looks = []              # each row's look, made at its first draw
        self._tags = []               # the objects' tabs after the Stage's: their tags
        self._obj_pics = None         # the objects' pictures last put: (key, tile) each, the sheet's gen
        self._scene = [None, ()]      # the cart's scenes and its default scene's rows, read without its editor
        self._rails = []              # each row's spines, fold chevron and add chip (`_lines`)
        self._hint_rows = [None, None]    # the hints' items and the rows made of them
        self._pill = [0, 0, 0, 0]     # the cursor's slot's pill, its focus ring's rect
        self._chip = [0, 0, 0, 0]     # an add chip's or "add block"'s rect, drawn in place
        self._add_w = 0               # "add block"'s width (`_lines`)
        self._looks_lh = 0            # a label's height (`_lines`)
        self._hint_kind = None        # the input the page's hints are for...
        self._hint_moving = 0         # ...and what the outline did: 1 a block moved, 2 a card up
        self._hint_word = None        # ...and A's verb on the cursor's row (a chord pad's band)
        self._cur_at = [0, 0, 0, 0]   # the cursor's row's rect, as it was last drawn

    def page(self):
        """The page's engine, made at its first use and opened at a visit's."""
        if self._page is None:
            self._page = uitree_editor.page(editor_blocks.blocks_page, self._host,
                                            _Damage(self.ws), gen=True)
            self._page.env = self           # what its handlers reach (`uitree_app.env()`)
            self._page.band = False         # the keys are the host's: no hints band
        if self._page.gone():
            self._page.open(hook="none")
        return self._page

    @property
    def s(self):
        """The page's state."""
        self.page()._bind()
        return editor_blocks.s

    @property
    def view_owed(self):
        """An object tab's sprite waits for its first draw (uitree_pics): the
        console steps it before the frame paints."""
        return self._page is not None and self._page.view_owed

    def idle_step(self):
        self._page.idle_step()

    def run(self, name, *args):
        """Run the page's action or hook `name` now."""
        pg = self.page()
        pg._bind()
        pg.run_action(pg.actions[name], args, "host")

    def relayout(self, w, h, fs, cs=None):
        """Rebuild the responsive layout from the live system-canvas size + the
        effective font scale (mirrors Workstation._relayout)."""
        self.block_layout = BlockLayout(w, h, fs, chrome_scale=cs)

    # -- Blocks + Scene side-by-side workspace (#93/#85) ----------------------

    def _selected_scene_tag(self):
        """The tag of the currently-selected scene actor, or None (Stage)."""
        se = getattr(self.ws.built("scene_ui"), "sceneedit", None)
        if se is not None:
            sel = getattr(se, "sel", None)
            if sel is not None and 0 <= sel < len(se.rows):
                tag = se.rows[sel].get("tag")
                if tag:
                    return str(tag)
        return None

    def _sync_target_from_scene(self):
        """Point the block outline at the selected object's scripts. Selecting/placing
        an object focuses its scripts; a tag change is followed too. No selection keeps
        whatever target is active (so a stray tap doesn't yank the kid back to Stage)."""
        be = self.blocks_ed
        if be is None:
            return
        tag = self._selected_scene_tag()
        if tag is not None:
            be.set_target(tag)

    def _roster_tags(self):
        """The ordered, distinct list of sprite tags -- every object placed in the
        scene PLUS any object that has scripts (so a sprite shows in the list whether
        or not it's on the stage yet). Scene-placement order first."""
        tags = []
        seen = {}
        se = getattr(self.ws.built("scene_ui"), "sceneedit", None)
        if se is not None:
            for r in se.rows:
                t = r.get("tag")
                if t and t not in seen:
                    seen[t] = True
                    tags.append(t)
        be = self.blocks_ed
        if be is not None:
            for o in (be.program.get("objects", []) or []):
                t = o.get("tag")
                if t and t not in seen:
                    seen[t] = True
                    tags.append(t)
        return tags

    def _select_sprite(self, tag):
        """Edit a sprite's scripts (tag) or the global Stage (tag None), and mirror the
        pick onto the stage -- selecting the first actor of that tag, like Scratch
        highlighting the chosen sprite. The two-way twin of _sync_target_from_scene."""
        be = self.blocks_ed
        if be is None:
            return
        be.set_target(tag)
        se = getattr(self.ws.built("scene_ui"), "sceneedit", None)
        if tag is not None and se is not None:
            for i, r in enumerate(se.rows):
                if r.get("tag") == tag:
                    se.sel = i
                    se.n = r.get("tile", se.n)
                    se.stamp_tag = tag
                    break

    def build(self):
        """Build the BlockEditor over the cart's block program (#29), lazily --
        called from Text.set_menu_view("blocks"). A cart authored from
        blocks carries blocks.json (cart["blocks"]); a code-only cart starts a
        fresh empty program -- saving it makes the cart block-authored from then
        on. The Part-1 `blocks` module is injected so the editor core stays
        dependency-free."""
        ws = self.ws
        if self.blocks_ed is not None or ws.run.project.cart is None:
            return
        # A DEEP COPY, never the cart's own tree (#93): the editor mutates its
        # program in place and undo/redo rebinds it -- editing an aliased
        # cart["blocks"] would drift the cart's snapshot away from both the
        # disk file and the editor (save_blocks re-syncs it with a fresh copy).
        prog = ws.run.project.cart.get("blocks")
        if prog is not None:
            prog = tree_clone(_moy_carts.program_of(prog))
        # DATA-LOSS GUARD (#29): a cart whose main.py is hand-written code (no
        # blocks.json, and main.py wasn't emitted by the block compiler) must
        # NEVER have that code clobbered by saving an empty block program. When
        # that's the case, run the block editor in PROTECTED mode: the outline
        # still opens (read-only-ish), but SAVE / graduate refuse to overwrite
        # main.py and tell the kid why. A genuinely block-authored cart (has
        # blocks.json) -- or an empty/new-template cart with no real code -- is
        # unprotected and round-trips exactly as before.
        self.blk_protect = (prog is None and ws.text.cart_has_handwritten_code())
        # GRADUATION (Stage 8, spec Section 8): a STORED, one-way project fact (read
        # from the manifest via cart["graduated"]), NOT the re-derived blk_protect
        # heuristic. A graduated cart's blocks.json is FROZEN -- it still opens (so the
        # kid sees the last-good program), but renders read-only + celebrates, and
        # SAVE/graduate refuse to overwrite the diverged main.py (see save_blocks).
        self.blk_graduated = bool(ws.run.project.cart.get("graduated"))
        self.blocks_ed = BlockEditor(_blocks_mod, prog)
        self.blk_slot = 0
        self.blk_menu = None
        if self.blk_graduated:
            self.blk_status = None            # the celebration banner carries the message
        elif self.blk_protect:
            self.blk_status = "CODE LOCKED"
        else:
            self.blk_status = None

    def reset(self):
        """Drop the active editor + any open menu/prompt (a stale one must never
        leak into an unrelated cart or back to the launcher). Called from both
        Workstation.open() (switching carts) and Home.go_home()."""
        self.blocks_ed = None
        self.blk_menu = None
        self.blk_kbd = None
        self.blk_pick = None
        self.blk_protect = False
        self.blk_graduated = False

    def on_leave(self):
        """Called from Text._leave_menu() when menu_view == "blocks"."""
        self.blk_menu = None
        self.blk_kbd = None
        self.blk_pick = None
        # #93: don't leave a half-started MOVE armed when the kid steps away.
        if self.blocks_ed is not None:
            self.blocks_ed.cancel_move()

    def commit_workspace_scene(self):
        """Persist the scene pane if it was edited in the combined workspace
        (#93/#85). Called from EditorApp.save_current when leaving the Blocks tab --
        the scene has its OWN commit path (save_scene -> Project.commit_scene),
        separate from save_blocks. No-op unless a scene editor is built AND dirty,
        so a blocks-only cart / an untouched scene never writes."""
        se = getattr(self.ws.built("scene_ui"), "sceneedit", None)
        if se is not None and getattr(se, "dirty", False):
            self.ws.saves.save_scene()

    # -- block editor (#29 Part 2) -------------------------------------------
    #
    # The structured outline. The cursor moves over the flattened script (block rows
    # + the `+` insert points between them); A inserts (at an insert point) or steps
    # through / edits the selected block's slots. No dragging -- the decided
    # device-friendly interaction. The vocabulary/compiler is Part 1's blocks module;
    # the BlockEditor core (runtime/editors/editors_block.py) owns the tree edits, this owns the UI.

    def _blk_move_cursor(self, d):
        be = self.blocks_ed
        if be is None:
            return
        be.move(d)
        self.blk_slot = 0          # a new selection resets the slot highlight

    def _blk_a(self):
        """The A/primary action in the outline: open the palette on a `+` row,
        or edit the highlighted value of the selected block, its own or one
        of a reporter block in it (`_stops`); a block with a body and no
        values opens the palette for its body."""
        be = self.blocks_ed
        if be is None:
            return
        if be.moving():
            # MOVE in progress (#93): the next insert point is the destination.
            if be.at_insert():
                if be.complete_move():
                    self.blk_slot = 0
                    self.blk_status = "MOVED"
                else:
                    self.blk_status = "CAN'T MOVE THERE"
            return
        b = be.selected_block()
        if b is None:                       # an insert row, an else: add there
            self._blk_open_categories()
            return
        if b.get("t") == _blocks_mod.PROC_DEF:
            # A define-hat (#48): A opens the PROC ACTIONS menu (add/remove input,
            # rename, delete) instead of a slot editor -- its name/params aren't slots.
            self._blk_open_proc_menu(b)
            return
        stops = self._stops(b)
        if stops:
            st = stops[self.blk_slot % len(stops)]
            self._blk_edit_slot(st[0], st[1])
        elif be.has_body(b):                # a hat, a forever: add inside it
            self._blk_open_categories()

    def _blk_next_slot(self, d=1):
        """Step the slot highlight to the selected block's next value (d 1)
        or the one before (d -1), wrapping (`_stops`)."""
        be = self.blocks_ed
        b = be.selected_block() if be is not None else None
        n = len(self._stops(b)) if b is not None else 0
        if n:
            self.blk_slot = (self.blk_slot + d) % n

    def _stops(self, b):
        """The values of block `b` the cursor stops on, in order: each of
        its slots, and after a slot that holds a reporter block that
        block's own, as deep as they nest: (the block that owns the slot,
        the slot). A reporter that is one value and no words (a variable)
        is its slot's one stop."""
        out = []
        self._stops_into(b, out)
        return out

    def _stops_into(self, b, out):
        prog = self.blocks_ed.program if self.blocks_ed is not None else {}
        for sl in _blocks_mod.block_slots(prog, b):
            out.append((b, sl))
            v = _slot_value(b, sl["name"])
            if isinstance(v, dict) and self._opens(v):
                self._stops_into(v, out)

    def _opens(self, b):
        """True where reporter block `b`'s label has words beside its
        values, so each value is a stop of its own."""
        if _blocks_mod.block_def(b.get("t")) is None:
            return False
        prog = self.blocks_ed.program if self.blocks_ed is not None else {}
        tmpl = _blocks_mod.block_label(prog, b)
        return not (tmpl[:1] == "{" and tmpl.find("}") == len(tmpl) - 1)

    # -- the palette: a category rail beside its statements -----------------
    def _blk_open_categories(self):
        """Open the palette over the outline: the categories beside the
        current one's statements (Recent first where a block was added),
        where an add goes named over them."""
        be = self.blocks_ed
        if be is None:
            return
        self.blk_menu = None
        cats = ([PAL_RECENT] if self._recent else []) + palette_cats()
        cat = self._pal_cat if self._pal_cat in cats else cats[0]
        self._pick_gen += 1
        self.blk_pal = {"gen": self._pick_gen, "cats": cats, "cat": cat, "find": None,
                        "items": palette_items(be, cat, self._recent)}

    def _pal_where(self):
        """Where an add from the palette goes, in words: "Inside if",
        "After repeat", "In this script"."""
        be = self.blocks_ed
        ts = be.places() if be is not None else []
        if not ts:
            return "Here"
        where, b, _parent, _i = ts[be.scope() % len(ts)]
        d = _blocks_mod.block_def(b.get("t")) if b is not None else None
        if d is None or d["shape"] == _blocks_mod.SHAPE_HAT:
            return "In this script"
        word = _blk_plain_label(d.get("palette_label") or d["label"]).split(" ")[0]
        return ("Inside " if where == "in" else "After ") + word

    def _pal_vals(self, p):
        """The page's palette for state `p`: (where an add goes, its
        split's sizes (its head, its lists and, but under touch, its hints),
        the categories, the current one's key, its rows)."""
        lay = self.block_layout
        pu = self._page_unit()
        head = (lay.hit or 24 * lay.fs) + 4 * lay.fs
        keys = 0 if _ui_draw.input_kind() == "touch" else _ui_draw.font("ui")[3] * lay.fs + 16 * lay.fs
        return (self._pal_where(), "%d 1* %d" % (head // pu, keys // pu) if keys else "%d 1*" % (head // pu),
                [dict(k=c, label=self._pal_cat_word(c)) for c in p["cats"]],
                p["cat"], self._pal_rows(p))

    def _pal_cat_word(self, c):
        return "\u2605 Recent" if c == PAL_RECENT else _CAT_LABEL.get(c, c)

    def _pal_rows(self, p):
        return [dict(k=str(i), label=p["items"][i][1]) for i in range(len(p["items"]))]

    def pal(self, verb, arg=None):
        """The palette's verb, from its page: "cat" a category picked,
        "add" row `arg` added at the cursor, "where" the next place an add
        can go, "find" the statements whose words hold `arg` (None: the
        category again), "close"."""
        p = self.blk_pal
        be = self.blocks_ed
        if p is None or be is None:
            return
        if verb == "close":
            self.blk_pal = None
        elif verb == "cat":
            if arg in p["cats"]:
                p["cat"] = self._pal_cat = arg
                p["find"] = None
                p["items"] = palette_items(be, arg, self._recent)
                self.run("pal_listed", (arg, self._pal_rows(p)))
        elif verb == "find":
            p["find"] = arg
            if arg is None:
                p["items"] = palette_items(be, p["cat"], self._recent)
            else:
                want = arg.strip().lower()
                p["items"] = [it for c in palette_cats() for it in palette_items(be, c)
                              if want and want in it[1].lower() and not it[0].startswith("\x00new")]
            self.run("pal_listed", (p["cat"], self._pal_rows(p)))
        elif verb == "where":
            be.next_scope()
            self.run("pal_placed", self._pal_where())
        elif verb == "add":
            i = int(arg)
            if 0 <= i < len(p["items"]):
                self.blk_pal = None
                self._pal_add(p["items"][i][0])
        self.ws.mark_dirty()

    def draw_pal_cat(self, cv, k, x, y, w, h):
        """A palette category's row: its colour's stripe at its left, its
        name."""
        fs = self.block_layout.fs
        if k != PAL_RECENT:
            cv.rect(x, y + fs, 3 * fs, h - 2 * fs, self._cat_color(k))
        self._pal_print(cv, self._pal_cat_word(k), x + 8 * fs, y, h)

    def draw_pal_item(self, cv, i, x, y, w, h):
        """A palette statement's row: its category's bar, its picture and
        its words as a new block reads."""
        p = self.blk_pal
        if p is None or not 0 <= i < len(p["items"]):
            return
        fs = self.block_layout.fs
        item, label = p["items"][i]
        d = _blocks_mod.block_def(item)
        cat = d["category"] if d is not None else (p["cat"] if p["cat"] != PAL_RECENT else "control")
        col = self._cat_color(cat)
        cv.rect(x + 2 * fs, y + 2 * fs, 3 * fs, h - 4 * fs, col)
        lx = x + 10 * fs
        if d is not None and item in _pictures.names():
            pic = self.block_layout.pic
            _pictures.draw(cv, item, lx, y + (h - _pictures.SIZE * pic) // 2, col, pic)
            lx += _pictures.SIZE * pic + 4 * fs
        self._pal_print(cv, label, lx, y, h)

    def _pal_print(self, cv, word, x, y, h):
        """`word` in the UI face, in the theme's ink, centred down a row `h`
        tall at `y`."""
        was = _ui_font.print_face("ui")
        lh = _ui_font.print_size("Ag", self.block_layout.fs)[1]
        cv.print(word, x, y + (h - lh) // 2, self.ws.theme_colors["ink"], 1)
        _ui_font.print_font(was)

    def _pal_add(self, item):
        """Palette item `item` at the cursor's place: a block (kept among
        the recent), a call, or a make-one row's new variable, list or block."""
        if item == _NEW_VAR_ITEM:
            self._blk_new_variable()
        elif item == _NEW_LIST_ITEM:
            self._blk_new_list()
        elif item == _NEW_PROC_ITEM:
            self._blk_new_proc()
        elif item[:len(_CALL_PREFIX)] == _CALL_PREFIX:
            self._blk_insert_call(item[len(_CALL_PREFIX):])
        else:
            if item in self._recent:
                self._recent.remove(item)
            self._recent.insert(0, item)
            del self._recent[PAL_RECENT_N:]
            self._blk_insert_chosen(item)

    # -- copy / paste / duplicate / move + undo (#93) ------------------------
    def _blk_open_actions(self):
        """Open the BLOCK ACTIONS menu over the cursor's row: on a block,
        Duplicate, Copy, Move..., its body's Collapse or Expand and Delete;
        on a hat Add a block and Collapse or Expand; Paste here where the
        clipboard holds a block and the row has a place; See code last. The
        shared modal-menu machinery (up/down + A, B backs out, tap-outside
        dismisses)."""
        be = self.blocks_ed
        if be is None:
            return
        items = []
        b = be.selected_block()
        r = be.row()
        stmt = b is not None and r.owner is not None
        if b is None or be.has_body(b):
            items.append(_ACT_ADD)
        if stmt:
            items.append(_ACT_DUP)
            items.append(_ACT_COPY)
            items.append(_ACT_MOVE)
        if be.has_clipboard() and be.place() is not None:
            items.append(_ACT_PASTE)
        if b is not None and be.has_body(b) and b.get("c"):
            items.append(_ACT_FOLD)
        if stmt:
            items.append(_ACT_DEL)
        items.append(_ACT_CODE)
        self.blk_menu = {"mode": "actions", "sel": 0, "top": 0, "items": items}

    def _blk_do_action(self, item):
        """Run a chosen BLOCK ACTIONS item and close the menu."""
        be = self.blocks_ed
        self.blk_menu = None
        if be is None:
            return
        if item == _ACT_ADD:
            self._blk_open_categories()
        elif item == _ACT_COPY:
            self.blk_status = "COPIED" if be.copy_block() else "CAN'T COPY THAT"
        elif item == _ACT_DUP:
            if be.duplicate() is not None:
                self.blk_slot = 0
                self.blk_status = "DUPLICATED"
        elif item == _ACT_PASTE:
            self._blk_paste()
        elif item == _ACT_MOVE:
            self._blk_start_move()
        elif item == _ACT_FOLD:
            be.fold()
        elif item == _ACT_DEL:
            self._blk_delete()
        elif item == _ACT_CODE:
            self.ws.defer(self.graduate_to_code)

    def _blk_paste(self):
        be = self.blocks_ed
        if be.paste() is not None:
            self.blk_slot = 0
            self.blk_status = "PASTED"
        else:
            self.blk_status = "CAN'T PASTE HERE" if be.has_clipboard() else "COPY A BLOCK FIRST"

    def _blk_start_move(self):
        if self.blocks_ed.start_move():
            self.blk_slot = 0
            self.blk_status = "PICK A SPOT"

    def _blk_delete(self):
        be = self.blocks_ed
        if be.delete():
            self.blk_slot = 0
            self.blk_status = "DELETED"

    def _blk_menu_label(self, i):
        """The display label for menu item i (a category name or a block label)."""
        m = self.blk_menu
        if not m:
            return ""
        item = m["items"][i]
        if item == _NEW_VAR_ITEM:
            return _NEW_VAR_LABEL
        if item == _NEW_LIST_ITEM:
            return _NEW_LIST_LABEL
        if item == _NUM_LITERAL_ITEM:
            return _NUM_LITERAL_LABEL
        if item == _NEW_PROC_ITEM:
            return _NEW_PROC_LABEL
        if item[:len(_CALL_PREFIX)] == _CALL_PREFIX:      # a "call NAME" palette row
            return "call " + item[len(_CALL_PREFIX):]
        if item == _ACT_FOLD:
            b = self.blocks_ed.selected_block() if self.blocks_ed is not None else None
            return "Expand" if b is not None and self.blocks_ed.folded_at(b) else "Collapse"
        if item in _ACT_LABELS:
            return _ACT_LABELS[item]
        if item in _PROC_LABELS:
            return _PROC_LABELS[item]
        if m["mode"] in ("dropdown", "variable", "valvar", "list"):
            return str(item)
        return str(item)

    def _blk_menu_select(self):
        """Activate the highlighted menu item (drill in or commit)."""
        m = self.blk_menu
        if not m or not m["items"]:
            return
        item = m["items"][m["sel"]]
        if item == _NEW_VAR_ITEM:
            # "+ new variable": create one with a default name and immediately open
            # the on-screen-keyboard name prompt so the kid names it (#29 Bug 2).
            self._blk_new_variable()
            return
        if item == _NEW_LIST_ITEM:
            # "+ new list": same flow, for lists (#48).
            self._blk_new_list()
            return
        if item == _NEW_PROC_ITEM:
            # "+ new block": create a custom block + name it (#48).
            self._blk_new_proc()
            return
        if item == _NUM_LITERAL_ITEM:
            # "type a number": close the chooser and open the number keypad on this
            # expr slot (the Scratch white oval -- a literal instead of a block).
            blk, name = m["block"], m["slot"]
            self.blk_menu = None
            self._blk_open_value(blk, name, None)
            return
        if m["mode"] == "actions":
            self._blk_do_action(item)
        elif m["mode"] == "proc":
            self._blk_do_proc_action(item)
        elif m["mode"] == "dropdown":
            self.blocks_ed.set_slot(m["slot"], item, m["block"])
            self.blk_menu = None
        elif m["mode"] in ("variable", "list"):
            self.blocks_ed.set_slot(m["slot"], item, m["block"])
            self.blk_menu = None
        elif m["mode"] == "expr":
            self._blk_insert_expr(item)
        elif m["mode"] == "valvar":
            self.blocks_ed.set_slot(m["slot"], _blocks_mod.make_block("var", {"var": item}), m["block"])
            self.blk_menu = None

    def _blk_menu_back(self):
        """Close the menu."""
        self.blk_menu = None

    def _blk_insert_chosen(self, type_id):
        """Insert the chosen block type at the cursor and close the menu."""
        be = self.blocks_ed
        be.insert_block(type_id)
        self.blk_slot = 0
        self.blk_menu = None

    # -- custom blocks (#48: My Blocks / procedures) -------------------------
    def _blk_insert_call(self, name):
        """Insert a call to custom block `name` (args pre-filled with 0s) and close."""
        be = self.blocks_ed
        if be is not None:
            be.insert_call(name)
        self.blk_slot = 0
        self.blk_menu = None

    def _blk_new_proc(self):
        """Create a fresh custom block and open the name prompt so the kid names it
        (mirrors _blk_new_variable). The define-hat + empty body appear in the outline;
        confirming renames the default. `proc` carries the just-created proc_def."""
        be = self.blocks_ed
        if be is None:
            return
        pd = be.new_proc("block")
        self.blk_menu = None
        self._blk_open_kbd("proc", var=_blocks_mod.proc_name(pd), proc=pd,
                           slot_target=None)

    def _blk_open_proc_menu(self, pd):
        """Open the PROC ACTIONS menu on a define-hat: add/remove an input, rename or
        delete the whole custom block. `proc` is the target proc_def block."""
        items = [_PROC_ADD, _PROC_RENAME]
        if _blocks_mod.proc_params(pd):
            items.append(_PROC_DELP)
        items.append(_PROC_DEL)
        self.blk_menu = {"mode": "proc", "sel": 0, "top": 0, "items": items,
                         "proc": pd}

    def _blk_do_proc_action(self, item):
        """Run a chosen PROC ACTIONS item. Add/rename open a name prompt; remove-input
        and delete apply immediately."""
        be = self.blocks_ed
        m = self.blk_menu
        pd = m.get("proc") if m else None
        self.blk_menu = None
        if be is None or pd is None:
            return
        if item == _PROC_ADD:
            # name the new input, then add_param on confirm.
            self._blk_open_kbd("param", var="", proc=pd, slot_target=None)
        elif item == _PROC_RENAME:
            self._blk_open_kbd("proc", var=_blocks_mod.proc_name(pd), proc=pd,
                               slot_target=None)
        elif item == _PROC_DELP:
            self.blk_status = "INPUT REMOVED" if be.remove_last_param(pd) \
                else "NO INPUTS"
        elif item == _PROC_DEL:
            if be.delete_proc(pd):
                self.blk_slot = 0
                self.blk_status = "BLOCK DELETED"

    # -- slot editors --------------------------------------------------------
    def _blk_edit_slot(self, block, slot):
        """Open the right editor for a slot's type: a number slot (and an expr slot
        holding a literal) opens its range's picker or the value editor, where the
        kid TYPES the value; an expr slot is the Scratch white oval -- a number, a
        variable OR a reporter block, a condition's its reporters first; the
        colours open their swatches, a variable or another dropdown its list; text
        opens the keyboard."""
        t = slot["type"]
        name = slot["name"]
        if t == _blocks_mod.SLOT_DROPDOWN:
            # The colours are picked from their swatches, any other option
            # from its list.
            if _blocks_mod.slot_options(slot) == _blocks_mod.COLORS:
                self._blk_open_colors(block, name)
            else:
                self._blk_open_dropdown_picker(block, slot)
        elif t == _blocks_mod.SLOT_NUMBER:
            # A small range is picked from its cells, any other number typed
            # on the value editor's keys.
            if self._picks(slot) is not None:
                self._blk_open_picker(block, name, slot)
            else:
                self._blk_open_value(block, name, slot)
        elif t == _blocks_mod.SLOT_TEXT:
            cur = str((block.get("p", {}) or {}).get(name, ""))
            self._blk_open_text_prompt(block, name, cur)
        elif t == _blocks_mod.SLOT_VARIABLE:
            self._blk_open_variable_picker(block, name)
        elif t == _blocks_mod.SLOT_LIST:
            self._blk_open_list_picker(block, name)
        elif t == _blocks_mod.SLOT_EXPR:
            # Scratch's editable oval: a literal opens the value editor (with its
            # variables and Use a block); a condition, or a slot already holding a
            # reporter block, opens the block chooser so the kid can swap it.
            val = _slot_value(block, name)
            if slot.get("expect") == "bool":
                self._blk_open_expr_menu(block, name)
            elif _blocks_mod.is_literal_value(val) and self._picks(slot) is not None:
                self._blk_open_picker(block, name, slot)
            elif _blocks_mod.is_literal_value(val):
                self._blk_open_value(block, name, slot)
            else:
                self._blk_open_expr_menu(block, name)

    # -- the number picker ---------------------------------------------------
    def _picks(self, slot):
        """(lo, hi) the number picker offers for `slot`, its catalogue
        `pick`, or None where it has none or more than the picker's cells."""
        r = slot.get("pick") if slot is not None else None
        if not r or slot["type"] not in (_blocks_mod.SLOT_NUMBER, _blocks_mod.SLOT_EXPR):
            return None
        lo, hi = int(r[0]), int(r[1])
        return (lo, hi) if 0 <= hi - lo < editor_blocks.PICK_CELLS else None

    def _blk_open_picker(self, block, name, slot):
        """Open the number picker on number slot `name` of `block`: a cell a
        value of the slot's range, the current one big."""
        lo, hi = self._picks(slot)
        self.blk_menu = None
        self._pick_gen += 1
        p = self.blk_pick = {"gen": self._pick_gen, "block": block, "slot": name, "lo": lo,
                             "hi": hi, "sel": 0, "down": -1}
        cur = self._pick_cur(p)
        for i in range(hi - lo + 1):
            if str(lo + i) == cur:
                p["sel"] = i

    def _pick_vals(self, p):
        """The page's picker for picker `p`: (the edited row's rect, the
        card's width, its pad's width and height), the pad laid out for the
        row's width (`_pick_geo`)."""
        lay = self.block_layout
        g = self._pick_geo(p, self._cur_at[2] or lay.cw)
        return ("%d %d %d %d" % tuple(self._cur_at), g[0] + 2 * lay.pick_gap, g[0], g[1])

    def _pick_geo(self, p, room):
        """Picker `p`'s pad for a row `room` wide, kept in `p["geo"]`:
        [width, height, the number's plate (x, y, w, h), Type a number's
        (x, y, w, h), the cells' left and top]. Where the card fits the row
        the number stands beside the cells in a square their two rows tall
        and Type a number after them, as tall; else both stand over the
        cells, one cell tall, Type a number at the right."""
        lay = self.block_layout
        c, gp = lay.pick_cell, lay.pick_gap
        cells_w, cells_h = 5 * c + 4 * gp, 2 * c + gp
        if cells_h + cells_w + c + 4 * gp + (lay.hit or 24 * lay.fs) <= room:
            geo = [cells_h + cells_w + c + 2 * gp, cells_h, (0, 0, cells_h, cells_h),
                   (cells_h + cells_w + 2 * gp, 0, c, cells_h), cells_h + gp, 0]
        else:
            kw = 2 * c + gp
            geo = [cells_w, c + gp + cells_h, (0, 0, cells_w - kw - gp, c),
                   (cells_w - kw, 0, kw, c), 0, c + gp]
        p["geo"] = geo
        return geo

    def _pick_cur(self, p):
        """Picker `p`'s slot's value as its text."""
        cur = _slot_value(p["block"], p["slot"])
        return str(cur) if _blocks_mod.is_literal_value(cur) and cur is not None else "0"

    def _pick_cell(self, p, i):
        """Cell `i` of picker `p`'s pad, its rect off the pad's left top;
        the cell past the range's is Type a number's."""
        if i > p["hi"] - p["lo"]:
            return p["geo"][3]
        lay = self.block_layout
        c, g = lay.pick_cell, lay.pick_gap
        geo = p["geo"]
        return (geo[4] + (i % 5) * (c + g), geo[5] + (i // 5) * (c + g), c, c)

    def draw_pad(self, cv, x, y, w, h):
        """The picker's pad: the slot's number big on the current plate, in
        the theme's result face (a pixel theme's, which has none, the print
        font's glyphs grown), a cell a value of its range, the slot's on,
        and Type a number, the keys' focus on the cell they rest on."""
        p = self.blk_pick
        if p is None or "geo" not in p:
            return
        th = self.ws.theme_colors
        fs = self.block_layout.fs
        cur = self._pick_cur(p)
        bx, by, bw, bh = p["geo"][2]
        ink = _ui_draw.current(cv, th, (x + bx, y + by, bw, bh), 8 * fs)
        ink = th["ink"] if ink is None else ink
        was = _ui_font.print_face("result")
        if was is not None:
            tw, tht = _ui_font.print_size(cur, fs)
            cv.print(cur, x + bx + (bw - tw) // 2, y + by + (bh - tht) // 2, ink, 1)
            _ui_font.print_font(was)
        else:
            k = max(1, min(bh * 3 // 5 // 8, (bw - 8 * fs) // (8 * len(cur))))
            _big_text(cv, cur, x + bx + (bw - 8 * k * len(cur)) // 2,
                      y + by + (bh - 8 * k) // 2, k, ink)
        keyed = _ui_draw.input_kind() != "touch"
        was = _ui_font.print_face("ui")
        n = p["hi"] - p["lo"] + 1
        for i in range(n):
            cx, cy, cw, ch = self._pick_cell(p, i)
            word = str(p["lo"] + i)
            _ui_draw.button(cv, th, (x + cx, y + cy, cw, ch), word, "normal", on=word == cur,
                            focus=keyed and i == p["sel"])
        kx, ky, kw, kh = self._pick_cell(p, n)
        word = "Type" if kw >= _ui_font.print_size("Type", fs)[0] + 40 * fs else ""
        _ui_draw.button(cv, th, (x + kx, y + ky, kw, kh), word, "tonal", glyph="calc",
                        glyph_draw=self._calc_icon, focus=keyed and p["sel"] == n)
        _ui_font.print_font(was)

    def _calc_icon(self, kind, rect, ink, cv):
        """Type a number's icon: the theme's icon set's `calc`."""
        self.ws.draw_icon("calc", rect, ink, cv)

    def pad_keys(self, i):
        """The arrows move the pad's focus across its cells and Type a
        number (past the cells' right, or over their top where it stands
        over them), A takes the one it rests on; a key past the pad's edge
        is not taken."""
        p = self.blk_pick
        if p is None or "geo" not in p:
            return False
        n = p["hi"] - p["lo"] + 1
        at = p["sel"]
        if i.pressed("a"):
            if at == n:
                self.pick_keypad()
            else:
                self.pick_number(at)
            return True
        dx = i.steps("right") - i.steps("left")
        dy = i.steps("down") - i.steps("up")
        if not (dx or dy):
            return False
        over = p["geo"][5] > 0              # Type a number stands over the cells
        if at == n:
            m = (min(4, n - 1) if (dy > 0 if over else dx < 0) else -1)
        else:
            m = at + dx + 5 * dy
            if over and dy < 0 and m < 0:
                m = n
            elif not over and dx > 0 and (at % 5 == 4 or at == n - 1):
                m = n
            elif not 0 <= m < n or (dx and m // 5 != at // 5):
                m = -1
        if m < 0:
            return False
        p["sel"] = m
        self.ws.mark_dirty()
        return True

    def pad_pointer(self, kind, x, y):
        """A press on a cell rests the focus there; its release on the same
        cell takes it."""
        p = self.blk_pick
        if p is None or "geo" not in p:
            return
        hit = -1
        for i in range(p["hi"] - p["lo"] + 2):
            cx, cy, cw, ch = self._pick_cell(p, i)
            if cx <= x < cx + cw and cy <= y < cy + ch:
                hit = i
        if kind == "down" and hit >= 0:
            p["sel"] = hit
            p["down"] = hit
            self.ws.mark_dirty()
        elif kind == "up":
            if hit >= 0 and hit == p.get("down"):
                if hit > p["hi"] - p["lo"]:
                    self.pick_keypad()
                else:
                    self.pick_number(hit)
            p["down"] = -1

    def pick_number(self, i):
        """The picker's cell `i` taken: its value into the slot."""
        p = self.blk_pick
        if p is not None and 0 <= i <= p["hi"] - p["lo"]:
            val = p["lo"] + i
            self.blocks_ed.set_slot(p["slot"], val, p["block"])
            self.blk_status = "= " + str(val)
        self.pick_close()

    def pick_keypad(self):
        """The picker's Type a number: the value editor on the same slot."""
        p = self.blk_pick
        self.pick_close()
        if p is not None:
            self._blk_open_value(p["block"], p["slot"], None)
            self.ws.mark_dirty()

    def pick_close(self):
        """The picker let go, the slot as it was."""
        self.blk_pick = None
        self.ws.mark_dirty()

    # -- the value editor (a number's keys) and the colour picker -------------
    def _blk_open_value(self, block, name, slot):
        """Open the value editor on number or expr slot `name` of `block`:
        its field holding the number the slot holds, picked, so the first
        digit typed replaces it while the sign, less and more act on it (a
        slot holding a variable or a block opens empty over 0); a key a
        digit, the sign and the point, less and more, OK; an expr slot's
        foot offers the cart's variables (two by name, or one button
        listing them all) and Use a block."""
        be = self.blocks_ed
        cur = _slot_value(block, name)
        expr = self._blk_slot_is_expr(block, name, slot)
        names = []
        if expr:
            names = be.current_params() + [v for v in be.variables() if v not in be.current_params()]
        self.blk_menu = None
        self._pick_gen += 1
        text = str(cur) if _blocks_mod.is_literal_value(cur) and cur is not None else ""
        self.blk_val = {"gen": self._pick_gen, "kind": "num", "block": block, "slot": name,
                        "cur": cur, "expr": expr, "names": names, "text": text, "fresh": bool(text)}

    def _blk_open_colors(self, block, name):
        """Open the colour picker on colour slot `name` of `block`: the
        sixteen colours as cells, the slot's current."""
        cur = _slot_value(block, name)
        i = _blocks_mod.COLORS.index(cur) if cur in _blocks_mod.COLORS else 0
        self.blk_menu = None
        self._pick_gen += 1
        self.blk_val = {"gen": self._pick_gen, "kind": "col", "block": block, "slot": name, "col": i}

    def _page_unit(self):
        """The pixels a page unit is (a split's sizes are in them): 1 on
        the desk, else the font scale."""
        return 1 if self._desk() else self.block_layout.fs

    def _val_vals(self, v):
        """The page's value editor for state `v`: (the caption, the text and
        whether it is picked whole, a variable or a block offered, the
        variables on its foot, the word listing them all): two by name on a
        card VAL_TWO wide, else one."""
        names = v["names"]
        lay = self.block_layout
        many = len(names) > (2 if lay.cw - 16 * lay.fs >= VAL_TWO * lay.fs else 1)
        cap = self._slot_caption(v["block"], v["slot"])
        return (cap, (v["text"], v["fresh"]), v["expr"],
                [] if many else [dict(k=str(n), name=names[n]) for n in range(len(names))],
                ("Variables (%d)" % len(names)) if many else "")

    def _slot_caption(self, b, name):
        """Slot `name` of block `b` in words: the label's words just before
        it ("move by" for `dx`), else its name."""
        prog = self.blocks_ed.program if self.blocks_ed is not None else {}
        tmpl = _blocks_mod.block_label(prog, b)
        at = tmpl.find("{" + name + "}")
        words = tmpl[:at] if at > 0 else ""
        cut = words.rfind("}")
        words = words[cut + 1:].split() if cut >= 0 else words.split()
        return " ".join(words[-2:]) if words else str(name).replace("_", " ")

    def _col_vals(self, v):
        return v["col"], self._col_word(v["col"])

    def _col_word(self, i):
        return _blocks_mod.COLORS[i].replace("_", " ")

    def val(self, verb, arg):
        """The value editor's (or the colour picker's) verb, from its page:
        "key" a key's character ("\b" rubs one out), "typed" the field's
        text, "bump" less or more, "ok", "cancel", "var" a variable into the
        slot, "vars" the list of them all, "block" the reporter menu, and the
        colour picker's "col_at" (its focus moved) and "col" (one taken)."""
        v = self.blk_val
        be = self.blocks_ed
        if v is None or be is None:
            return
        if verb == "cancel":
            self.val_close()
            return
        if verb == "col_at":
            self.run("col_named", self._col_word(int(arg)))
            return
        if verb == "col":
            be.set_slot(v["slot"], _blocks_mod.COLORS[int(arg)], v["block"])
            self.val_close()
            return
        t = v["text"]
        fresh = v["fresh"]
        v["fresh"] = False                  # the first key ends the pick
        if verb == "typed":
            t = ""
            for ch in arg:
                if _blk_num_allow(ch, t):
                    t += ch
        elif verb == "key":
            if fresh and arg != "\u00b1":
                t = ""                      # picked whole: a digit, the point or a rub-out replaces it
            if arg == "\b":
                t = t[:-1]
            elif arg == "\u00b1":
                t = t[1:] if t[:1] == "-" else "-" + t
            elif _blk_num_allow(arg, t.lstrip("-") if arg == "-" else t):
                if arg.isdigit() and t.lstrip("-") == "0":
                    t = t[:-1]              # a lone 0 is a digit's place: "-0" then 1 reads "-1"
                t += arg
        elif verb == "bump":
            n = _blocks_mod.parse_number_literal(t, v["cur"] if isinstance(v["cur"], (int, float))
                                                 and not isinstance(v["cur"], bool) else 0)
            t = str(n + int(arg))
        elif verb == "ok":
            cur = v["cur"]
            default = cur if _blocks_mod.is_literal_value(cur) and cur is not None else 0
            val = _blocks_mod.parse_number_literal(arg if arg is not None else t, default)
            be.set_slot(v["slot"], val, v["block"])
            self.blk_status = "= " + str(val)
            self.val_close()
            return
        elif verb == "var":
            be.set_slot(v["slot"], _blocks_mod.make_block("var", {"var": arg}), v["block"])
            self.val_close()
            return
        elif verb == "vars":
            self.val_close()
            self.blk_menu = {"mode": "valvar", "sel": 0, "top": 0, "items": v["names"],
                             "block": v["block"], "slot": v["slot"]}
            return
        elif verb == "block":
            self.val_close()
            self._blk_open_expr_menu(v["block"], v["slot"])
            return
        if t != v["text"] or verb == "typed" or fresh:
            v["text"] = t
            self.run("val_text", (t, False))
        self.ws.mark_dirty()

    def val_close(self):
        """The value editor (or the colour picker) let go."""
        self.blk_val = None
        self.ws.mark_dirty()

    # -- the entry prompts (name / number / text), one on-screen keypad -------
    def _blk_open_kbd(self, kind, text="", **fields):
        """Open an entry prompt as `self.blk_kbd`: `kind` routes the keypad
        (num / text / var / list / proc / param) and picks which characters
        its TextEntry accepts; `fields` are the prompt's own facts (the slot or
        variable it edits). The page's dialog shows it, its field starting
        empty (the key that opened it types nothing)."""
        entry = TextEntry(16, _BLK_KBD_ALLOW.get(kind, _blk_name_allow))
        entry.open(text)
        self._kbd_gen += 1
        fields["gen"] = self._kbd_gen
        fields["kind"] = kind
        fields["entry"] = entry
        self.blk_kbd = fields

    def cancel_prompt(self):
        """Close the open entry prompt as its Cancel does (the T-Deck's Mic,
        `InputPolicy.cancel`); False where none is open."""
        if self.blk_val is not None:
            self.val_close()
            return True
        if self.blk_pal is not None:
            self.pal("close")
            return True
        if self.blk_kbd is None:
            return False
        self._blk_kbd_cancel()
        return True

    def _blk_slot_is_expr(self, block, name, slot):
        """True if the named slot on `block` is an expr slot (so the value editor
        offers its variables and Use a block). Uses `slot` when given; else looks
        the slot up in the catalog by name."""
        if slot is not None:
            return slot["type"] == _blocks_mod.SLOT_EXPR
        d = _blocks_mod.block_def(block.get("t"))
        if d is None:
            return False
        for s in d["slots"]:
            if s["name"] == name:
                return s["type"] == _blocks_mod.SLOT_EXPR
        return False

    def _blk_open_text_prompt(self, block, name, cur):
        """Open the on-screen keyboard to TYPE a text literal into a text slot."""
        self.blk_menu = None
        self._blk_open_kbd("text", str(cur or ""), block=block, slot=name)

    def _blk_open_variable_picker(self, block, name):
        # The variable-slot picker: "+ new variable" first (so a kid can create +
        # name one right here and have the slot use it), then the enclosing custom
        # block's PARAMETERS (#48, if the cursor is inside one -- they read like
        # variables in its body), then every declared variable.
        be = self.blocks_ed
        params = be.current_params()
        items = [_NEW_VAR_ITEM] + params + [v for v in be.variables()
                                            if v not in params]
        self.blk_menu = {"mode": "variable", "sel": 0, "top": 0, "items": items,
                         "block": block, "slot": name}

    def _blk_open_list_picker(self, block, name):
        # The list-slot picker (#48): "+ new list" first, then every declared list.
        be = self.blocks_ed
        items = [_NEW_LIST_ITEM] + be.lists()
        self.blk_menu = {"mode": "list", "sel": 0, "top": 0, "items": items,
                         "block": block, "slot": name}

    # -- variable create + name (on-screen keyboard) -------------------------
    def _blk_new_variable(self):
        """Create a fresh variable (default name) and open the name-entry prompt so
        the kid types its name with the on-screen keyboard. Remembers the menu that
        was open (variable-slot picker) so that slot gets filled with the named var
        once the kid confirms (#29 Bug 2)."""
        be = self.blocks_ed
        if be is None:
            return
        m = self.blk_menu
        slot_target = None
        if m is not None and m.get("mode") == "variable":
            slot_target = (m.get("block"), m.get("slot"))
        name = be.new_var("var")
        self.blk_menu = None
        # The entry starts EMPTY so the kid types a fresh name instead of
        # appending to the default; `var` is the just-created variable's CURRENT
        # name: confirm renames it old->typed, and a blank/invalid entry keeps
        # the default. `slot_target`, if set, is the (block, slot) to fill with
        # the final name.
        self._blk_open_kbd("var", var=name, slot_target=slot_target)

    def _blk_new_list(self):
        """Create a fresh list (default name) and open the name-entry prompt (#48).
        Mirrors _blk_new_variable: if a list-slot picker was open, that slot gets
        filled with the named list on confirm; the `list` prompt kind renames it."""
        be = self.blocks_ed
        if be is None:
            return
        m = self.blk_menu
        slot_target = None
        if m is not None and m.get("mode") == "list":
            slot_target = (m.get("block"), m.get("slot"))
        name = be.new_list("list")
        self.blk_menu = None
        self._blk_open_kbd("list", var=name, slot_target=slot_target)

    def _blk_kbd_commit(self):
        """Confirm a prompt: a name prompt renames the var; a text prompt
        stores the string. Falls back to the slot's current value on a blank entry."""
        be = self.blocks_ed
        k = self.blk_kbd
        if be is None or k is None:
            self.blk_kbd = None
            return
        kind = k.get("kind", "var")
        if kind == "text":
            be.set_slot(k["slot"], k["entry"].text, k["block"])
            self.blk_status = "TEXT SET"
        elif kind == "list":                   # "list": rename the freshly-created list
            old = k["var"]
            applied = be.rename_list(old, k["entry"].text)
            final = applied if applied else old
            bt = k.get("slot_target")
            if bt is not None and bt[0] is not None:
                be.set_slot(bt[1], final, bt[0])
            self.blk_status = "LIST: " + final[:12]
        elif kind == "proc":                   # "proc": rename the custom block (#48)
            old = k["var"]
            applied = be.rename_proc(old, k["entry"].text)
            self.blk_status = "BLOCK: " + (applied if applied else old)[:12]
        elif kind == "param":                  # "param": add an input to the block (#48)
            applied = be.add_param(k.get("proc"), k["entry"].text)
            self.blk_status = ("input: " + applied[:12]) if applied \
                else "bad input name"
        else:                                  # "var": rename the freshly-created var
            old = k["var"]
            applied = be.rename_var(old, k["entry"].text)
            final = applied if applied else old   # blank/dup/invalid keeps the default
            bt = k.get("slot_target")
            if bt is not None and bt[0] is not None:
                be.set_slot(bt[1], final, bt[0])
            self.blk_status = "VAR: " + final[:12]
        self.blk_kbd = None

    def _blk_kbd_cancel(self):
        """Cancel a prompt: a number/text prompt just discards the edit (the slot keeps
        its old value); a name prompt keeps the default-named variable/list (it's already
        declared and usable) and fills the slot with that default."""
        be = self.blocks_ed
        k = self.blk_kbd
        if be is not None and k is not None and k.get("kind", "var") in ("var", "list"):
            bt = k.get("slot_target")
            if bt is not None and bt[0] is not None:
                be.set_slot(bt[1], k["var"], bt[0])
        self.blk_kbd = None

    def _blk_open_dropdown_picker(self, block, slot):
        opts = _blocks_mod.slot_options(slot)
        self.blk_menu = {"mode": "dropdown", "sel": 0, "top": 0, "items": opts,
                         "block": block, "slot": slot["name"]}

    def _blk_open_expr_menu(self, block, name):
        """Open the expression chooser for an expr slot. Heads the list with "type a
        number" (the Scratch white oval -- a typed literal is the DEFAULT a kid wants),
        then every reporter block (operator / input / variable -- everything with an
        `expr` shape); a condition's slot (`expect="bool"`) lists its reporters
        first and "type a number" last. Selecting "type a number" opens the value
        editor; selecting a block writes a fresh nested reporter into the slot."""
        ids = [_NUM_LITERAL_ITEM]
        for cat in _blocks_mod.categories():
            for bid in _blocks_mod.blocks_in_category(cat):
                if _blocks_mod.is_expr(bid):
                    ids.append(bid)
        for sl in self.blocks_ed.slots(block):
            if sl["name"] == name and sl.get("expect") == "bool":
                ids.append(ids.pop(0))      # a condition's own reporters first
        self.blk_menu = {"mode": "expr", "sel": 0, "top": 0, "items": ids,
                         "block": block, "slot": name}

    def value_into_slot(self, type_id):
        """A reporter of `type_id` into the slot the cursor is on, where
        that slot takes an expression (the desk palette's Values)."""
        be = self.blocks_ed
        b = be.selected_block() if be is not None else None
        stops = self._stops(b) if b is not None else []
        st = stops[self.blk_slot % len(stops)] if stops else None
        if st is None or st[1]["type"] != _blocks_mod.SLOT_EXPR:
            self.blk_status = "PICK A NUMBER'S SLOT FIRST"
            return
        be.set_slot(st[1]["name"], _blocks_mod.make_block(type_id), st[0])

    def _blk_insert_expr(self, type_id):
        """Write a fresh expression block of `type_id` into the target expr slot."""
        m = self.blk_menu
        self.blocks_ed.set_slot(m["slot"], _blocks_mod.make_block(type_id), m["block"])
        self.blk_menu = None

    # -- save / graduate -----------------------------------------------------
    def save_blocks(self, finish=True):
        """The block program to blocks.json, and with `finish` main.py made of it
        too (else the frames after make it, ProjectStore.make_code), surfacing
        SAVE_OK / a syntax problem like save_code does. Returns True on success.
        A non-SD/embedded cart just validates + applies in RAM."""
        ws = self.ws
        be = self.blocks_ed
        if not (be and ws.run.project.cart) or ws.run.project.read_only:
            return False                  # a shipped app looked inside writes nothing
        if not ws.text.takes_blocks():
            # Blocks compile to Python: a Lua or compiled cart's code is never
            # theirs to write (moy_carts.is_python).
            self.blk_status = "BLOCKS ARE PYTHON -- NOT SAVED"
            return False
        if self.blk_graduated:
            # GRADUATED (Stage 8, spec Section 8): the kid has leveled up to code; the
            # blocks are a FROZEN, read-only render. Regenerating from them would
            # discard the diverged main.py, so SAVE refuses (the one-way door). The
            # only way back is undoing past the graduating commit (Stage 7 journal).
            self.blk_status = "LEVELED UP TO CODE"
            return False
        if self.blk_protect:
            # DATA-LOSS GUARD (#29): this cart's main.py is hand-written code that a
            # block save would replace. Refuse and tell the kid -- their code stays.
            self.blk_status = "CART HAS CODE -- NOT SAVED"
            return False
        # Drop scene objects the kid selected but never gave a block (#85/#93), so
        # blocks.json stays clean and an empty object never forces a draw_scene(). The
        # live editor keeps its entries (prune returns a copy), so the outline is
        # unchanged; a program with no objects is returned as-is (byte-identical).
        prog = _blocks_mod.prune_empty_objects(be.program)
        store = ws.carts_store
        if not (ws.run.project.cart.get("path") and ws.can_manage and store):
            try:
                src, (ok, msg) = _compiled(prog, store)
            except Exception as exc:  # noqa: BLE001 -- BlockError on a corrupt tree
                self.blk_status = "BAD: " + self._err_text(exc)
                return False
            if not ok:
                self.blk_status = "SYNTAX " + msg
                return False
            # nothing to persist (embedded / writes deferred): apply in RAM so RUN
            # works. A DEEP COPY, never the live tree (#93) -- the editor keeps
            # mutating `prog` in place and undo/redo rebinds it, so an aliased
            # cart["blocks"] would drift from what this save captured (mirrors
            # moy_carts.save_blocks' own snapshot copy).
            ws.run.project.cart["src"] = src
            _moy_carts.follow_blocks(ws.run.project.cart, src)
            ws.run.project.cart["blocks"] = tree_clone(prog)
            ws.run.project.blocks_saved()
            be.dirty = False
            self.blk_status = None        # save is invisible (#111): no "SAVED"
            ws.ach.award("first_code")
            return True
        try:
            be._seal_pending()              # the save's place is the edit's, whole
            be.dirty = False                # the saver's word, once it refuses it
            ws.cart_error = None
            if not ws.run.project.commit_blocks(
                    prog, be.sealed if be.sealed_is and prog is be.program else None):
                self.blk_status = "CAN'T SAVE"
                return False
            if finish:
                ws.run.project.finish_code()
                if ws.run.project.code_bad is not None:
                    self.blk_status = "NOT IN THE GAME: " + ws.run.project.code_bad
                    return False
            self.blk_status = None        # save is invisible (#111): no "SAVED"
            ws.ach.award("first_code")        # Code Wizard: a program saved
            return True
        except Exception as exc:  # noqa: BLE001
            be.dirty = True
            self.blk_status = "CAN'T SAVE"
            rc = getattr(exc, "errno", None) or 12
            ws.run.project.unsaved["blocks.json"] = rc
            ws.run.project.refused("Can't save the blocks", rc)
            print("Moybyte save blocks failed:", self._err_text(exc))
            return False

    def graduate_to_code(self):
        """The one-way 'graduate to code' rung: compile the block program and open
        the generated main.py in the code editor, so a kid moves from blocks to text
        on the same cart. Saves first (so blocks.json + main.py are in lockstep), then
        switches to the code view on the freshly compiled source."""
        ws = self.ws
        be = self.blocks_ed
        if not (be and ws.run.project.cart):
            return
        if self.blk_protect or self.blk_graduated:
            # Protected (hand-written main.py) OR already GRADUATED (Stage 8): don't
            # recompile the blocks over the kid's real/diverged main.py. Just open the
            # code editor on the EXISTING source -- "graduate" here means "go edit the
            # code you already have" (for a graduated cart, that door is one-way).
            ws.editor = None
            self.blk_menu = None
            ws.text.set_menu_view("code")
            return
        try:
            src = _blocks_mod.compile_blocks(be.program)
        except Exception as exc:  # noqa: BLE001
            self.blk_status = "BAD: " + self._err_text(exc)
            return
        self.save_blocks()                       # persist (best-effort) before leaving
        ws.run.project.cart["src"] = src                     # ensure the editor opens the latest
        ws.editor = None                         # rebuild on the new source
        self.blk_menu = None
        ws.text.set_menu_view("code")

    # -- block-editor input / pointer ----------------------------------------
    def _blocks_input(self):
        """The outline's keys: up and down the cursor, left and right the
        slot, A (Enter) acts; a keyboard's N adds, M opens the block's menu,
        G moves it, C and V copy and paste and Delete deletes; a pad's Y
        (the CoreS3's Select+B) adds, its X (Select+A) opens the menu and
        Select with up or down moves the block on a handheld. While a block
        moves, up and down step its drop rows, A (or G again) drops it and
        B cancels. While the menu or a prompt is up the keys are the page's
        (the engine's), B backing the menu out a level and the console's
        cancel key closing a prompt."""
        ws = self.ws
        i = ws.input
        if self.blk_pal is not None and self.blk_kbd is None:
            p = self.blk_pal
            if p["find"] is None and (i.pressed("b") or i.last_key in (8, 127)):
                self.pal("close")
                return
            if p["find"] is None and i.last_key == ord("i"):
                self.pal("where")
                return
            if p["find"] is None and i.last_key == ord("/"):
                self.run("pal_seek")
                return
            self._sync()
            self.page().keys(i)
            return
        if self.blk_val is not None and self.blk_kbd is None:
            if i.pressed("b"):
                self.val_close()
                return
            held = i.held("a") and not i.pressed("a")      # the press that opened the card, still down
            if i.last_key in (10, 13) and not held and self.blk_val["kind"] == "num":
                self.val("ok", None)        # a keyboard's Enter is OK, the pad's A the key it is on
                return
            self._sync()
            self.page().keys(i)
            return
        if self.blk_pick is not None and self.blk_kbd is None:
            if i.pressed("b"):
                self.pick_close()
                return
            self._sync()
            self.page().keys(i)
            return
        if self.blk_menu is not None or self.blk_kbd is not None:
            if self.blk_kbd is None and i.pressed("b"):
                self._blk_menu_back()
                ws.mark_dirty()
                return
            if self.blk_kbd is not None and i.pressed("stop"):
                self._blk_kbd_cancel()
                ws.mark_dirty()
                return
            self._sync()
            self.page().keys(i)
            return
        be = self.blocks_ed
        key = i.last_key or 0
        if be is not None and be.moving():
            # A move is modal: up and down step the drop rows, A (Enter, G
            # again) drops it on the one the cursor is on, B cancels.
            d = i.steps("down") - i.steps("up")
            if d:
                self._blk_drop_step(d)
            if i.pressed("a") or i.pressed("run") or key in (ord(_K_MOVE), ord(_K_MOVE.upper())):
                self._blk_a()
            elif i.pressed("b"):
                be.cancel_move()
                self.blk_status = "MOVE OFF"
            return
        if i.held("select") and not self._desk():
            # a pad's Select with up or down moves the block (Select with
            # left and right is the Editor's tabs)
            d = i.steps("down") - i.steps("up")
            if d and be is not None:
                be.move_across(d)
                self.blk_slot = 0
            return
        if i.steps("up"):
            self._blk_move_cursor(-1)
        if i.steps("down"):
            self._blk_move_cursor(1)
        if i.steps("right"):
            self._blk_next_slot(1)
        if i.steps("left"):
            self._blk_next_slot(-1)
        ch = chr(key).lower() if 0x20 < key < 0x7F else ""
        if i.pressed("a") or i.pressed("run"):
            self._blk_a()
        elif i.pressed("y") or ch == _K_ADD:
            self.act("add")
        elif i.pressed("x") or ch == _K_MENU:
            self.act("more")
        elif ch == _K_MOVE:
            self.act("move")
        elif ch == _K_COPY and be is not None:
            self.blk_status = "COPIED" if be.copy_block() else "CAN'T COPY THAT"
        elif ch == _K_PASTE and be is not None:
            self._blk_paste()
        elif key == _K_DEL and be is not None:
            self._blk_delete()
        else:
            ws.home.leave_or_home(ws.spine.exit)

    def _desk(self):
        return _layout_base.metric_class() == _layout_base.DESK

    def _blk_drop_step(self, d):
        """The cursor to the next drop row up (d<0) or down (d>0)."""
        be = self.blocks_ed
        k = be.cur + (1 if d > 0 else -1)
        while 0 <= k < len(be.rows):
            if be.rows[k].drop:
                be.cur = k
                return
            k += 1 if d > 0 else -1

    def _blocks_pointer(self, px, py, click):
        """A pointer sample on the tab, in SYSTEM coords: the bar's first,
        then the page's (a row's tap finds its slot by the press's x)."""
        ws = self.ws
        if click:
            self._px = px
            if self.blk_kbd is None and ws.bar_layer.handle_bar_tap("menu", px, py):
                return
            if self._grip_press(px, py):
                return
        elif self._gripping:
            self._grip_drag(py, ws.pointer.down)
            return
        self._sync()
        self.page().point(px, py, click)

    def _grip_w(self):
        """A movable row's drag grip's width on a desk, 0 elsewhere."""
        return GRIP * self.block_layout.fs if self._desk() else 0

    def _row_under(self, py):
        """The outline row the last frame drew across y `py`, else -1."""
        pg = self.page()
        for i in range(len(self.blocks_ed.rows)):
            r = pg.rect_of("%d/line" % i)
            if r is not None and r[1] <= py < r[1] + r[3]:
                return i
        return -1

    def _grip_press(self, px, py):
        """A press on a movable row's grip starts its MOVE (G's), the block
        then carried under the pointer: whether it was one."""
        be = self.blocks_ed
        gw = self._grip_w()
        if not gw or be is None or be.moving() or self.blk_menu is not None or self.blk_val is not None \
                or self.blk_kbd is not None or self.s.adding:
            return False
        i = self._row_under(py)
        if i < 0 or not be.movable(be.rows[i]):
            return False
        r = self.page().rect_of("%d/line" % i)
        end = r[0] + r[2] - 8 * self.block_layout.fs
        if not end - gw <= px < end:
            return False
        be.cur = i
        self._blk_start_move()
        self._gripping = be.moving()
        self.ws.mark_dirty()
        return self._gripping

    def _grip_drag(self, py, down):
        """The carried block's drop row follows the pointer (the drop row
        nearest the row under it); released, it lands there (A's), or goes
        back where a release finds none."""
        be = self.blocks_ed
        if be is None or not be.moving():
            self._gripping = False
            return
        rows = be.rows
        i = self._row_under(py)
        if i < 0:                           # past the view: the next row beyond its edge
            v = self.page().rect_of("lines")
            i = be.cur + (-1 if v is not None and py < v[1] else 1)
        for d in range(len(rows)):
            k = i - d if 0 <= i - d < len(rows) and rows[i - d].drop else \
                i + d if 0 <= i + d < len(rows) and rows[i + d].drop else -1
            if k >= 0:
                if k != be.cur:
                    be.cur = k
                break
        if not down:
            self._gripping = False
            if be.at_insert():
                self._blk_a()
            else:
                be.cancel_move()
        self.ws.mark_dirty()

    def pointer(self):
        """The pointer, where the page's host reads whether it is held."""
        return self.ws.pointer

    def _blk_tap_row(self, ridx, px, again):
        """A tap on outline row `ridx` at x `px` (the page's table answers
        it): a first selects the row and the slot tapped, so the next tap
        edits that argument; `again`, a tap on the selected row, acts on it
        (insert / edit) -- the A action. A tap on a body's fold chevron folds
        or opens it, and on an empty body's add chip adds in it, either tap.
        While a block moves, a tap re-homes the cursor, and on a drop row
        drops the block there."""
        be = self.blocks_ed
        if be is None or not 0 <= ridx < len(be.rows):
            return
        row = be.rows[ridx]
        if be.moving():
            be.cur = ridx
            self.blk_slot = 0
            if row.kind == "insert":
                self._blk_a()
            return
        if not again:
            be.cur = ridx
            self.blk_slot = 0
        part = self._row_part(ridx, px)
        if part == "chev":
            be.cur = ridx
            be.fold(row.block)
            self.ws.mark_dirty()
            return
        if part == "add":
            be.cur = ridx
            self._blk_open_categories()
            self.ws.mark_dirty()
            return
        if row.kind == "block" and not row.is_else:
            si = self._blk_slot_at_x(row.block, self._row_x(row), px, self._rails[ridx][-2])
            if si is not None:
                self.blk_slot = si
        if again:
            self._blk_a()
        self.ws.mark_dirty()

    def _row_part(self, ridx, px):
        """What of outline row `ridx` x `px` is on: "chev" its fold chevron,
        "add" its empty body's add chip, or None."""
        rl = self._rails[ridx] if ridx < len(self._rails) else None
        look = self._looks[ridx] if ridx < len(self._looks) else None
        if rl is None or look is None:
            return None
        lay = self.block_layout
        fs = lay.fs
        rx = self._row_x(self.blocks_ed.rows[ridx])
        if rl[-2]:
            cx = rx + (6 if look[3] else 8) * fs
            if cx - 2 * fs <= px < cx + lay.chev:
                return "chev"
        if rl[-1]:
            ax = rx + look[0] + 4 * fs
            if ax <= px < ax + max(lay.row, lay.hit):
                return "add"
        return None

    # -- the page ----------------------------------------------------------------

    def _draw_blocks(self, dt=0):
        """The Blocks tab: the page in the content rect, no stop holding
        focus but the menu's and a prompt's, and the bar's strip."""
        ws = self.ws
        lay = self.block_layout
        r = self._rect
        if r is None or r[0] != lay.cx or r[1] != lay.cy or r[2] != lay.cw or r[3] != lay.ch:
            r = self._rect = (lay.cx, lay.cy, lay.cw, lay.ch)
        desk = _layout_base.metric_class() == _layout_base.DESK
        cv = ws.sys_canvas
        pg = self.page()
        up = (self.blk_menu is not None or self.blk_kbd is not None or self.blk_pick is not None
              or self.blk_val is not None or self.blk_pal is not None)
        pg.band = self.blk_kbd is not None          # a prompt's keys in the band
        self._host.begin(cv, ws.theme_colors, r, desk, False, not up)
        self._sync()
        pg.paint(dt, cv, ws.theme_colors, r, desk)
        self._host.end()
        ws.bar_layer.draw_status_strip("menu")
        if not self._host.still():
            ws.request_frame()

    def _sync(self):
        """The core's state the page shows, handed to its `sync` hook where
        it moved, and a prompt opened or closed by the host."""
        be = self.blocks_ed
        m = self.blk_menu
        k = self.blk_kbd
        if k is not None and k["gen"] != self._asked:
            self._asked = k["gen"]
            self.run("ask", self._ask_vals(k))
        elif k is None and self._asked:
            self._asked = 0
            if self.s.asking:
                self.run("asked")
        p = self.blk_pal
        if p is not None and p["gen"] != self._paletted:
            self._paletted = p["gen"]
            self.run("paletted", self._pal_vals(p))
        elif p is None and self._paletted:
            self._paletted = 0
            self.run("unpaletted")
        v = self.blk_val
        if v is not None and v["gen"] != self._valued:
            self._valued = v["gen"]
            if v["kind"] == "col":
                self.run("colored", self._col_vals(v))
            else:
                self.run("valued", self._val_vals(v))
        elif v is None and self._valued:
            self._valued = 0
            if self.s.valuing:
                self.run("unvalued")
            if self.s.coloring:
                self.run("uncolored")
        p = self.blk_pick
        if p is not None and p["gen"] != self._picked:
            self._picked = p["gen"]
            self.run("picker", self._pick_vals(p))
        elif p is None and self._picked:
            self._picked = 0
            if self.s.picking:
                self.run("unpicked")
        if be is None:
            vals = (True, False, "", [], "", [], "", False, False, "", [], 0, self.row_h())
            if vals != self._shown:
                self._shown = vals
                self.run("sync", vals)
            return
        g = self._made
        lay = self.block_layout
        st = self.blk_status
        se = getattr(self.ws.built("scene_ui"), "sceneedit", None)
        sg = se._hist.gen if se is not None else -1
        lg = self.ws.look.look_gen
        pg = getattr(self.ws.run.project.sheet, "gen", 0)      # the objects' sprites
        mode = m["mode"] if m is not None else None
        if not (g[0] is be and g[1] == be.rev and g[2] == be.target and g[3] == len(be.rows)
                and g[4] == be.moving() and g[5] is st and g[6] == self.blk_graduated
                and g[7] is m and g[8] == mode and g[9] is se and g[10] == sg and g[11] == lg
                and g[12] is lay and g[13] == pg):
            g[0], g[1], g[2], g[3], g[4] = be, be.rev, be.target, len(be.rows), be.moving()
            g[5], g[6], g[7], g[8], g[9] = st, self.blk_graduated, m, mode, se
            g[10], g[11], g[12], g[13] = sg, lg, lay, pg
            status = ""
            if st:
                status = st[:1].upper() + st[1:].lower()
            objs, obj = self._objects(be, status)
            lines = self._lines(be)
            vals = (False, self.blk_graduated, status, objs, obj, lines, self._at(be),
                    be.moving(), m is not None, MENU_TITLES.get(mode, "Pick") if m else "",
                    [dict(k=str(i), label=self.menu_word(i)) for i in range(len(m["items"]))] if m else [],
                    min(m["sel"], len(m["items"]) - 1) if m and m["items"] else 0, self.row_h())
            if vals != self._shown:
                was = self._shown or (None,) * 13
                self._shown = vals
                # the models the page holds already left out
                self.run("sync", tuple(None if i in (3, 5, 10) and vals[i] == was[i] else vals[i]
                                       for i in range(13)))
                self._at_shown = None           # the rows made again: the cursor's marked anew
        kind = _ui_draw.input_kind()
        mv = (3 if self.blk_pal is not None else 2 if self.blk_val is not None or self.blk_pick is not None
              else 1 if be.moving() else 0)
        at = self._at(be)
        word = self._a_word(be) if at is not self._at_shown else self._hint_word
        if kind is not self._hint_kind or mv != self._hint_moving or word is not self._hint_word:
            self._hint_kind = kind
            self._hint_moving = mv
            self._hint_word = word
            self.run("hinted", (self.hints(), kind == "touch"))
        # a move of the cursor or its slot alone: the rows it left and it is on
        if at is not self._at_shown or self.blk_slot != self._slot_shown:
            self.run("marked", (self._at_shown, at, self.blk_slot + 1))
            self._at_shown = at
            self._slot_shown = self.blk_slot

    def row_h(self):
        """An outline row's height in pixels: `BlockLayout.row`, taller
        where the text is (a desk's Large and Larger)."""
        lay = self.block_layout
        return max(lay.row, _ui_draw.font("ui")[3] * lay.fs + 6)

    def _a_word(self, be):
        """What A does on the cursor's row, as the band names it (`_blk_a`):
        "Add" on an add row, a divider or a block with a body and no values,
        "Edit" on a block's values or a define, else None."""
        b = be.selected_block()
        if b is None:
            return "Add"
        if b.get("t") == _blocks_mod.PROC_DEF:
            return "Edit"
        if be.slots(b):
            return "Edit"
        return "Add" if be.has_body(b) else None

    def _at(self, be):
        """The cursor's row's key, the one its row was made with."""
        rows = self._rows
        return rows[be.cur]["k"] if 0 <= be.cur < len(rows) else ""

    def _ask_vals(self, k):
        """The page's dialog for prompt `k`: (its title, the name rule
        shown, the field's caption, its placeholder)."""
        kind = k.get("kind")
        hint = "" if kind == "text" else str(k.get("var", ""))
        return (_KBD_TITLES.get(kind, "Name your variable"), kind != "text",
                _KBD_CAPTIONS.get(kind, "Name"), hint[:24])

    def _objects(self, be, status):
        """The objects' tabs: the Stage, then each object with scripts or on
        the stage while the head holds them beside the status word; and the
        picked one's key (an index)."""
        w = self.block_layout.cw
        fs = self.block_layout.fs
        was = _ui_font.print_face("ui")
        sw = min(_ui_font.print_size(status, fs)[0] + 4 * fs, w // 2) if status else 0
        room = w - 16 * fs - sw - 8 * fs - (_ui_font.print_size("Stage", fs)[0] + 20 * fs)
        tags = self._tags
        del tags[:]
        cur = 0
        icons, pics, sig = [], [], []
        sheet = self.ws.run.project.sheet
        for t in self._roster_tags():
            tile = self._tag_tile(t) if sheet is not None else None
            tw = _ui_font.print_size(t, fs)[0] + (20 + (18 if tile is not None else 0)) * fs
            if tw > room:
                break
            room -= tw
            tags.append(t)
            key = "" if tile is None else "obj:" + t
            icons.append("own:" + key if key else "")
            if key:
                pics.append((key, self._tile_render(sheet, tile)))
                sig.append((key, tile))
            if t == be.target:
                cur = len(tags)
        _ui_font.print_font(was)
        sig.append(getattr(sheet, "gen", 0))     # a pset since: each sprite drawn again
        if sig != self._obj_pics:
            self._obj_pics = sig
            self.run("iconed", pics)
        objs = [dict(k="0", name="Stage", icon="")] + [dict(k=str(i + 1), name=t, icon=icons[i])
                                                        for i, t in enumerate(tags)]
        return objs, str(cur)

    def _tag_tile(self, tag):
        """The sprite tile of the first object the scene places under `tag`
        (the scene editor's rows, else the cart's default scene as saved),
        else None."""
        se = getattr(self.ws.built("scene_ui"), "sceneedit", None)
        for r in (se.rows if se is not None else self._saved_scene()):
            if r.get("tag") == tag:
                return r.get("tile", 0)
        return None

    def _saved_scene(self):
        """The cart's default scene's rows as saved, read once a cart."""
        sc = self.ws.run.project.scenes
        c = self._scene
        if c[0] is not sc:
            names = getattr(sc, "names", None) if sc is not None else None
            c[0] = sc
            c[1] = _scene_rows(sc.raw(names[0])) if names else ()
        return c[1]

    def _tile_render(self, sheet, tile):
        """A drawer of sprite `tile` at the largest whole zoom its picture's
        size holds, on the colour key `clear=True` leaves out."""
        def render(w, h):
            lay = self.ws.sys_canvas.new_layer(w, h)
            lay.fill565(0, 0, w, h, 0xF81F)
            z = max(1, min(w, h) // 8)
            lay.spr(sheet.tile_image(tile, 0), (w - 8 * z) // 2, (h - 8 * z) // 2, z)
            return lay
        return render

    def _lines(self, be):
        """The outline's rows: each its index and what it shows -- its kind,
        depth, label and the spines that pass it -- so a frame draws the
        rows that changed. Each row's spines are made here (`_rails`): a
        body's spine runs down its rows from under its block (or else) at
        that block's depth, in its colour, and ends in a foot on the body's
        last row."""
        rows = []
        n = len(be.rows)
        rails = self._rails = [None] * n
        cols = []                                  # the spine's colour at each depth above
        for i in range(n):
            row = be.rows[i]
            d = row.depth
            nxt = be.rows[i + 1].depth if i + 1 < n else -1
            rl = []
            for lv in range(min(d, len(cols))):
                rl.append(lv)
                rl.append(cols[lv])
                rl.append(1 if nxt <= lv else 0)
            if row.kind == "block":
                del cols[d:]
                cols.append(self._cat_color("control" if row.is_else
                                            else self._blk_block_cat(row.block)))
                fold = (not row.is_else and be.folded_at(row.block))
                open_ = nxt > d
                body = row.is_else or be.has_body(row.block)
                # the spine's start under the block, its fold chevron, its add chip
                rl.append(cols[d] if open_ else -1)
                rl.append(0 if row.is_else else 2 if fold else 1 if open_ else 0)
                rl.append(1 if body and not open_ and not fold else 0)
                sig = "%s|%d %d %s" % (rl, d, row.is_else, self._blk_row_text(row.block, row.is_else))
            else:
                rl.append(-1)
                rl.append(0)
                rl.append(0)
                sig = "%s%d|%s" % ("v" if row.drop else "+", d, rl)
            rails[i] = rl
            rows.append(dict(k=str(i), sig=sig, on=0))
        self._rows = rows
        # every row's look made now, with the rows, so a frame that scrolls a
        # row into view makes nothing
        was = _ui_font.print_face("ui")
        self._add_w = _ui_font.print_size("add block", self.block_layout.fs)[0] + 28 * self.block_layout.fs
        self._looks_lh = _ui_font.print_size("Ag", self.block_layout.fs)[1]
        self._looks = [None] * n
        for i in range(n):
            self._look(i, be.rows[i])
        _ui_font.print_font(was)
        return rows

    def _row_x(self, row):
        """Outline row `row`'s left edge on the canvas, by its depth."""
        lay = self.block_layout
        return self._ox + 8 * lay.fs + row.depth * lay.indent

    def _seg_layout(self, b, is_else=False):
        """Block `b`'s label laid out in runs from its left: [text, stop,
        kind, x off, width, depth], and the label's whole width. `kind` 0
        is words, 1 a value on its pill (`pill` wider each side), 2 a
        reporter block that is one value, on its pill, 3 the pill of a
        reporter block whose words and values are the runs after it,
        inside it. `stop` is the run's place in `_stops` (a reporter's
        words carry its slot's, the row's own words -1) and `depth` how
        many reporters the run stands in."""
        out = []
        if is_else or b.get("t") == _blocks_mod.ELSE_MARKER:
            tw = _ui_font.print_size("else", self.block_layout.fs)[0]
            out.append(["else", -1, 0, 0, tw, 0])
            return out, tw
        return out, self._lay_into(b, 0, 0, -1, self._stops(b), out)

    def _lay_into(self, b, x, depth, own, stops, out):
        """Block `b`'s label's runs onto `out` from x `x` (`_seg_layout`),
        `own` the stop of the slot that holds it; the x after it."""
        fs = self.block_layout.fs
        pad = self.block_layout.pill
        d = _blocks_mod.block_def(b.get("t"))
        if d is None:
            text = str(b.get("t"))
            tw = _ui_font.print_size(text, fs)[0]
            out.append([text, own, 0, x, tw, depth])
            return x + tw
        prog = self.blocks_ed.program if self.blocks_ed is not None else {}
        tmpl = _blocks_mod.block_label(prog, b)
        i = 0
        n = len(tmpl)
        run = ""
        while i <= n:
            ch = tmpl[i] if i < n else ""
            j = tmpl.find("}", i) if ch == "{" else -1
            k = -1
            if j >= 0:
                name = tmpl[i + 1:j]
                for q in range(len(stops)):
                    if stops[q][0] is b and stops[q][1]["name"] == name:
                        k = q
                if k < 0:
                    run += name
                    i = j + 1
                    continue
            elif i < n:
                run += ch
                i += 1
                continue
            if run:
                tw = _ui_font.print_size(run, fs)[0]
                out.append([run, own, 0, x, tw, depth])
                x += tw
                run = ""
            if k < 0:
                break
            val = _slot_value(b, name)
            if isinstance(val, dict) and self._opens(val):
                g = ["", k, 3, x, 0, depth]
                out.append(g)
                end = self._lay_into(val, x + pad, depth + 1, k, stops, out) + pad
                g[4] = end - x
                x = end
            else:
                text = self._blk_slot_display(b, stops[k][1])
                tw = max(_ui_font.print_size(text, fs)[0], 4 * fs) + 2 * pad
                out.append([text, k, 2 if isinstance(val, dict) else 1, x, tw, depth])
                x += tw
            i = j + 1
        return x

    def _look(self, i, row):
        """Row `i`'s look, made with the rows (`_lines`): [plate width, fill, ink,
        hat, label height, picture, the label's x off the plate's left,
        its runs (`_seg_layout`), its stops' count] (None for an insert
        point)."""
        lk = self._looks[i]
        if lk is None and row.kind != "insert":
            b = row.block
            fs = self.block_layout.fs
            fill = self._cat_color("control" if row.is_else else self._blk_block_cat(b))
            hat = not row.is_else and self._is_hat_block(b)
            segs, tw = self._seg_layout(b, row.is_else)
            lh = _ui_font.print_size("Ag", fs)[1]
            tx = self._text_off(hat, self._rails[i][-2])
            n = 0 if row.is_else else len(self._stops(b))
            lk = self._looks[i] = [tx + tw + 8 * fs, fill, self._blk_ink(fill) if hat else None,
                                   hat, lh, "if_else" if row.is_else else str(b.get("t")), tx, segs, n]
        return lk

    def _text_off(self, hat, chev=False):
        """A block's label's x off its plate's left: the picture's pad
        (past a statement's bar), its fold chevron, the picture and the gap
        after it."""
        lay = self.block_layout
        fs = lay.fs
        return ((6 if hat else 8) * fs + (lay.chev if chev else 0)
                + _pictures.SIZE * lay.pic + 2 * lay.pic + 2 * fs)

    def _plate_h(self, h, lh):
        """The height of a row's plate in a row `h` tall, its label `lh`
        tall: `BlockLayout.plate`, taller where the text is; the plate is
        centred in the row."""
        fs = self.block_layout.fs
        return min(h - 2 * fs, max(self.block_layout.plate, lh + 4 * fs))

    def draw_row(self, cv, i, x, y, w, h):
        """Outline row `i` in its part: the spines of the bodies it stands
        in, then a hat on its category's colour or a statement on a plate
        with its category's bar, each with its fold chevron where its body
        has blocks, its block's picture and its label, each slot's value on
        a sunk pill, a reporter block's raised with its own values on
        theirs inside it, the cursor's value ringed where keys move it; an empty body's add chip after it; or an insert
        point: "add block", or a drop row while a block moves."""
        be = self.blocks_ed
        if be is None or not 0 <= i < len(be.rows) or i >= len(self._looks):
            return
        self._ox = x
        th = self.ws.theme_colors
        lay = self.block_layout
        fs = lay.fs
        row = be.rows[i]
        cursor = i == be.cur
        if cursor:
            c = self._cur_at
            if c[0] != x or c[1] != y or c[2] != w or c[3] != h:
                c[0] = x                        # one by one: four at once build a tuple
                c[1] = y
                c[2] = w
                c[3] = h
                if self.blk_pick is not None:
                    self._picked = 0            # the picker hangs from where the row is now
                    self.ws.mark_dirty()
                if self.blk_val is not None:
                    self._valued = 0            # ...and the value editor
                    self.ws.mark_dirty()
        rl = self._rails[i]
        sp = lay.spine
        base = x + 8 * fs + (lay.indent - sp) // 2 - 2 * fs
        foot_y = y + h * 2 // 3
        k = 0
        while k + 3 <= len(rl) - 3:
            sx = base + rl[k] * lay.indent
            if rl[k + 2]:
                cv.rect(sx, y, sp, foot_y - y + sp, rl[k + 1])
                cv.rect(sx, foot_y, x + 8 * fs + (rl[k] + 1) * lay.indent + 4 * fs - sx, sp, rl[k + 1])
            else:
                cv.rect(sx, y, sp, h, rl[k + 1])
            k += 3
        rx = self._row_x(row)
        gw = self._grip_w() if be.movable(row) else 0
        rw = x + w - 8 * fs - rx - gw
        if rl[-3] >= 0:                          # the body's spine starts under the block
            sx = base + row.depth * lay.indent
            cv.rect(sx, y + h // 2, sp, h - h // 2, rl[-3])
        was = _ui_font.print_face("ui")
        look = self._look(i, row)
        if look is None:
            ph = self._plate_h(h, 0)
            py = y + (h - ph) // 2
            if row.drop:
                cv.rect(rx, y + h // 2 - fs, min(rw, 40 * fs), 2 * fs, th["value"])
                _ui_draw.label(cv, (rx + 44 * fs, y, rw - 44 * fs, h), "drop here", th["ink_dim"])
            else:
                self._add_chip(cv, th, rx, py, min(rw, self._add_w), ph, "add block")
            _ui_font.print_font(was)
            return
        fill = look[1]
        tw = min(rw, look[0])
        ph = self._plate_h(h, look[4])
        py = y + (h - ph) // 2
        chev = rl[-2]
        if look[3]:
            cv.rrect(rx, py, tw, ph, _ui_draw.corner(6 * fs), fill)
            ink = look[2]
            pic_ink = ink
            px = rx + 6 * fs
        else:
            cv.rrect(rx, py, tw, ph, _ui_draw.corner(5 * fs), th["surface_alt"])
            cv.rrect(rx, py, sp, ph, fs, fill)
            ink = th["ink"]
            pic_ink = fill
            px = rx + 8 * fs
        if chev:
            cy = py + ph // 2
            if chev == 2:
                cv.tri(px, cy - 3 * fs, px, cy + 3 * fs, px + 3 * fs, cy, pic_ink)
            else:
                cv.tri(px - fs, cy - 2 * fs, px + 5 * fs, cy - 2 * fs, px + 2 * fs, cy + 2 * fs, pic_ink)
            px += lay.chev
        side = _pictures.SIZE * lay.pic
        _pictures.draw(cv, look[5], px, py + (ph - side) // 2, pic_ink, lay.pic)
        tx = rx + look[6]
        ty = py + (ph - look[4]) // 2
        keyed = cursor and _ui_draw.input_kind() != "touch"
        segs = look[7]
        deep = max(2 * fs, (ph - look[4]) // 2)      # a nested pill never cuts its text
        for n in range(len(segs)):
            sg = segs[n]
            sx = tx + sg[3]
            if sx >= rx + tw:
                break
            kind = sg[2]
            if kind:
                pw = min(sg[4], rx + tw - sx)
                iy = min((2 + sg[5]) * fs, deep)
                if kind > 1:
                    cv.rrect(sx, py + iy, pw, ph - 2 * iy, _ui_draw.corner(4 * fs),
                             th["surface_alt"] if sg[5] & 1 else th["surface"])
                elif sg[5] or not look[3]:
                    cv.rrect(sx, py + iy, pw, ph - 2 * iy, _ui_draw.corner(4 * fs), th.get("sunk", th["surface"]))
                if keyed and look[8] and sg[1] == self.blk_slot % look[8]:
                    pill = self._pill
                    pill[0] = sx
                    pill[1] = py + iy
                    pill[2] = pw
                    pill[3] = ph - 2 * iy
                    _ui_draw.focus(cv, th, pill, "cell", 4 * fs, False, None, True)
                if sg[0]:
                    cv.print(sg[0], sx + lay.pill, ty, ink if sg[5] == 0 else th["ink"], 1)
            elif sg[0]:
                cv.print(sg[0], sx, ty, ink if sg[5] == 0 else th["ink"], 1)
        if rl[-1] and rx + tw + 4 * fs + ph <= x + w - gw:    # an empty body: its add chip
            self._add_chip(cv, th, rx + tw + 4 * fs, py, ph, ph, None)
        if gw:                                   # the drag grip: two columns of three dots
            gx = x + w - 8 * fs - gw
            if cursor:
                cv.rrect(gx, py, gw, ph, _ui_draw.corner(5 * fs), th.get("sunk", th["surface"]))
            d = 2 * fs
            dx = gx + gw // 2 - 3 * fs
            dy = py + ph // 2 - 5 * fs
            for c in range(2):
                for r in range(3):
                    cv.rect(dx + c * 4 * fs, dy + r * 4 * fs, d, d, th["ink_dim"])
        _ui_font.print_font(was)

    def _add_chip(self, cv, th, x, y, w, h, word):
        """An add chip in the tonal button's colours: the plus, and `word`
        after it where one is given."""
        fill, ink, _edge = _ui_draw.state_colors(th, "button_tonal", _ui_draw.REST)
        fs = self.block_layout.fs
        if fill is not None:
            cv.rrect(x, y, w, h, _ui_draw.corner(h // 2), fill)
        r = self._chip
        r[0] = x + (4 * fs if word else 0)
        r[1] = y
        r[2] = 12 * fs if word else w
        r[3] = h
        _ui_draw.glyph(cv, "plus", r, ink)
        if word:
            cv.print(word, x + 20 * fs, y + (h - self._looks_lh) // 2, ink, 1)

    def menu_word(self, k):
        """The menu's row `k` as it reads: the item's label, a category's in
        sentence case."""
        word = self._blk_menu_label(k)
        if word.isupper():
            word = word[:1] + word[1:].lower()
        return word

    # -- the page's handlers -----------------------------------------------------------

    def pick_row(self, i):
        """A tap moved the outline's cursor to row `i`: it and the slot under
        the press."""
        self._blk_tap_row(i, self._px, False)

    def open_row(self, i):
        """A tap on the cursor's row: it acts (insert, edit its slot)."""
        self._blk_tap_row(i, self._px, True)

    def pick_object(self, key):
        """An object's tab taken: its scripts."""
        n = int(key) if key else 0
        self._select_sprite(None if n == 0 or n > len(self._tags) else self._tags[n - 1])
        self.blk_slot = 0
        self.ws.mark_dirty()

    def menu_pick(self, i):
        m = self.blk_menu
        if m is not None and 0 <= i < len(m["items"]):
            m["sel"] = i
            self._blk_menu_select()
        self.ws.mark_dirty()

    def menu_back(self):
        self._blk_menu_back()
        self.ws.mark_dirty()

    def typed(self, text):
        """What the open prompt takes of `text` (a number's digits, a name's
        letters), its entry's text."""
        k = self.blk_kbd
        if k is None:
            return text
        entry = k["entry"]
        t = ""
        for ch in text:
            t, _ev = _text_key(t, ord(ch), entry.cap, entry.allow)
        entry.text = t
        return t

    def ask_done(self, how, text):
        """The prompt's dialog let go: "ok" commits what was typed, "cancel"
        drops it."""
        if self.blk_kbd is None:
            return
        self.typed(text)
        self._asked = 0
        if how == "ok":
            self._blk_kbd_commit()
        else:
            self._blk_kbd_cancel()
        self.ws.mark_dirty()

    def act(self, verb):
        """A foot tool's verb, the keys' and the desk pane's header's too:
        add, up, down, move, dup, delete or more (the block's menu)."""
        be = self.blocks_ed
        if be is None:
            return
        if verb == "add":
            self._blk_open_categories()
        elif verb == "delete":
            self._blk_delete()
        elif verb == "dup":
            if be.row() is not None and be.row().owner is not None and be.duplicate() is not None:
                self.blk_slot = 0
                self.blk_status = "DUPLICATED"
        elif verb in ("up", "down"):
            be.move_across(-1 if verb == "up" else 1)
            self.blk_slot = 0
        elif verb == "move":
            if be.moving():
                be.cancel_move()
            else:
                self._blk_start_move()
        elif verb == "more":
            self._blk_open_actions()
        self.ws.mark_dirty()

    def hints(self):
        """The hint rows under the outline for the input in use (none under
        touch, which has the foot's tools), while a block moves its own, and
        while a value's card is up its Cancel (under touch the band's place
        holds a Cancel button): a card holds no Back of its own."""
        kind = _ui_draw.input_kind()
        be = self.blocks_ed
        if self.blk_pal is not None:
            items = _HINTS_PAL.get(kind, _HINTS_PAL["keys"])
        elif self.blk_val is not None or self.blk_pick is not None:
            items = _HINTS_CARD.get(kind, _HINTS_CARD["keys"])
        elif be is not None and be.moving():
            items = _HINTS_MOVING
        elif kind == "pad" and _ui_draw.menu_twin():
            items = _HINTS_CHORD[self._hint_word]
        else:
            items = _HINTS.get(kind, _HINTS["keys"])
        if self._hint_rows[0] is not items:
            self._hint_rows[0] = items
            self._hint_rows[1] = [dict(k=str(n), keys=items[n][0], words=items[n][1],
                                       tail=items[n][1] in ("Back", "Cancel"), spare=False)
                                  for n in range(len(items))]
        return self._hint_rows[1]

    def _blk_ink(self, fill_idx):
        """Black or white text, whichever reads on the fill colour (luminance)."""
        try:
            r, g, b = self.ws.sys_canvas.palette[fill_idx]
        except Exception:  # noqa: BLE001 - a non-RGB palette entry
            return self._NAMES["white"]
        return self._NAMES["black"] if (r * 30 + g * 59 + b * 11) > 13000 \
            else self._NAMES["white"]

    def _is_hat_block(self, b):
        d = _blocks_mod.block_def(b.get("t"))
        return bool(d) and d.get("shape") == _blocks_mod.SHAPE_HAT

    def _cat_color(self, cat):
        """A block category's colour: the theme's `block_<category>` content
        role (the Scratch look by default), dark grey for no category."""
        c = self.ws.look.content_colors().get("block_" + str(cat))
        return self._NAMES["dark_grey"] if c is None else c

    def _blk_block_cat(self, b):
        d = _blocks_mod.block_def(b.get("t"))
        return d["category"] if d else "control"

    def _blk_row_text(self, b, is_else=False):
        """Render a block's inline label: the catalog template with each {slot}
        replaced by its value's compact display (a literal, a color/button name, a
        variable, or a compact expression). Mirrors the Scratch-style inline look."""
        if is_else or b.get("t") == _blocks_mod.ELSE_MARKER:
            return "else"
        d = _blocks_mod.block_def(b.get("t"))
        if d is None:
            return str(b.get("t"))
        # Program-aware label + slots (#48): proc_def reads "define NAME p1 p2" and a
        # call reads "NAME {arg0} {arg1}" (one hole per proc parameter); every other
        # block is its static catalog label. The rest of the inline fill is unchanged.
        prog = self.blocks_ed.program if self.blocks_ed is not None else {}
        out = ""
        tmpl = _blocks_mod.block_label(prog, b)
        i = 0
        n = len(tmpl)
        slot_by_name = {}
        for s in _blocks_mod.block_slots(prog, b):
            slot_by_name[s["name"]] = s
        while i < n:
            ch = tmpl[i]
            if ch == "{":
                j = tmpl.find("}", i)
                if j < 0:
                    out += ch
                    i += 1
                    continue
                name = tmpl[i + 1:j]
                slot = slot_by_name.get(name)
                out += self._blk_slot_display(b, slot) if slot else name
                i = j + 1
            else:
                out += ch
                i += 1
        return out

    def _blk_slot_at_x(self, b, row_x, px, chev=False):
        """Which stop of block `b` (`_stops`) the tap `px` falls on, or None
        where it missed every one. A value's target is its pill in the
        drawn label, widened to `BlockLayout.hit` where the pill is
        narrower (bleeding past the plate), never past the midpoint to a
        neighbour's and never onto a reporter's words; a reporter block's
        is its words and what is left of its pill. Lets a kid tap the
        SECOND argument (or any) directly, Scratch-style, instead of
        stepping with the right-arrow. `row_x` is the row's plate's left,
        `chev` whether its fold chevron stands before its picture."""
        if self.blocks_ed is None:
            return None
        was = _ui_font.print_face("ui")
        segs = self._seg_layout(b)[0]
        _ui_font.print_font(was)
        px -= row_x + self._text_off(self._is_hat_block(b), chev)
        half = self.block_layout.hit // 2
        on = None                               # the innermost reporter px is on
        for sg in segs:
            if sg[1] < 0 or not sg[4]:
                continue
            a = sg[3]
            z = a + sg[4]
            if sg[2] in (0, 3):                 # a reporter's words, or its pill
                if a <= px < z:
                    on = sg[1]
                continue
            mid = (a + z) // 2
            x0 = min(a, mid - half)
            x1 = max(z, mid + half)
            for o in segs:
                if o is sg or o[1] < 0 or not o[4] or o[2] == 3:
                    continue
                if o[3] >= z:
                    x1 = min(x1, (z + o[3]) // 2 if o[2] else o[3])
                elif o[3] + o[4] <= a:
                    x0 = max(x0, (o[3] + o[4] + a) // 2 if o[2] else o[3] + o[4])
            if x0 <= px < x1:
                return sg[1]
        return on

    def _blk_slot_display(self, b, slot):
        """A compact string for one slot's current value (for the inline row)."""
        val = _slot_value(b, slot["name"])
        t = slot["type"]
        if t == _blocks_mod.SLOT_EXPR or isinstance(val, dict):
            return self._blk_expr_display(val)
        if t == _blocks_mod.SLOT_TEXT:
            return '"' + str(val) + '"'
        if val is None:
            return "0" if t == _blocks_mod.SLOT_NUMBER else "?"
        return str(val)

    def _blk_expr_display(self, val):
        """A compact, brace-free rendering of an expression slot value: a literal
        stays itself; an expression block renders its own label recursively (so a
        nested `(x + 1)` reads inline)."""
        if val is None:
            return "0"
        if isinstance(val, dict):
            return self._blk_row_text(val)
        if isinstance(val, str):
            return '"' + val + '"'
        return str(val)
