# Map (grep -n a name to jump there):
#   -- code-editor geometry           the code tab's constants (console.py imports them back)
#   symbols_for                       the tappable symbol palette for a source language
#   draw_symbol_keys                  the symbol palette renderer
#   -- code-editor syntax highlighting  the token colours
#   CodeLayer                         the host of the Code tab's page: the buffer, keys, pointer
"""The Editor's Code tab (#24/#39): the host of its `uitree` page
(runtime/editors/code_ui.py).

The page is the tab: the text editor over the cart's script, the find
strip, completion, Go to, the scripts menu, See why's popover, the status
line, and on a touch glass the tool row and the symbol keys (the T-Deck
keyboard cannot type `=[]{}<>%`). This layer hosts it in the Code tab's
content rect (`ws.code_layout`, which the desk's pane sets) under the
shell's zoned bar, and is the engine's side of what the page cannot own
yet:

- the document is the console's buffer, `ws.editor` (built by
  `ws.text.set_menu_view`), adopted with its journal, the Editor's per-tab
  history (`ws.history`): each run of typing the document closes is an op
  of it, and an edit re-checks the marked error (`_recheck_err`);
- the console's values the page shows (the error mark, See why's text,
  read-only, the input kind) are written into its state before each frame
  (`_sync_page`);
- the arrows reach the caret through the console (`ws.router.nav`), and an
  open popover's rows through `overlay_step`; a held key's repeats and the
  wheel come here;
- the pointer in the text: a tap places the caret, a mouse's press, drag
  and middle button select and autoscroll (`TextMouse`), select mode's drag
  extends, a drag scrolls the view and leaves the caret where it stood.

There is no SAVE: every exit path commits (#385). The syntax highlighter's
words live here; the code tab's geometry is chrome.py's, so the console
reflows it with no import of this module."""
from editors_code import CodeEditor
from array import array as _array

import ui_draw as _ui_draw
from uitree_c import VIEW_X, VIEW_Y, VIEW_W, VIEW_H, VIEW_TOP, VIEW_CELL, VIEW_LH, VIEW_X0, VIEW_LEFT
from layers import Layer
import layout_base as _lb
from widgets import rect_in as _in   # one hit-test


def _desk():
    return _lb.metric_class() == _lb.DESK


# The wake that warms the completion (`CodeLayer._warm`), while one runs.
_WARM = [None]


def _warm_tick():
    """A slice of the Code tab's warm-up: the page's host's (code_ui's), the
    wake gone once it has none left or there is no host."""
    import code_ui
    h = code_ui._host[0]
    if h is None or h.PAGE != "code_page" or h.warm_step():
        wid, _WARM[0] = _WARM[0], None
        if wid is not None:
            import moybyte as _mb
            _mb.WAKES.cancel(wid)
from moy_input import (PB_MIDDLE as _PB_MIDDLE, SHIFT as _SHIFT, CTRL as _CTRL, ALT as _ALT,
                       SUPER as _SUPER, MODS_AT as _MODS_AT, KEY_LEFT as _KEY_LEFT,
                       KEY_RIGHT as _KEY_RIGHT, KEY_F1 as _F1)
from editors_code import TextMouse
from ticks import _ticks_ms, _ticks_diff

# The console-wide editor MODE table (docs/theme_and_shell_2026-11.md §10): this tab
# edits a cart's MAIN file, so its language and its parse gate are the `code`
# mode's, asked here rather than re-derived.
import text_modes as _modes


# -- code-editor geometry: chrome.py's (the code tab's CodeLayout reflows off
# it); what needs the editor's size stays here.
from chrome import (_CODE_X0, _CODE_Y0, _CODE_LEAD, _CODE_LH, _CODE_SYMBOLS, _SYM_Y,
                    _SYM_H, _SYM_CELL, _SYM_MIN, _SYM_MARGIN, _CODE_INSET, _CODE_MARK,
                    _CODE_STATUS_H)
_CODE_AREA = (_CODE_X0, _CODE_Y0, CodeEditor.COLS * 8, CodeEditor.ROWS * _CODE_LH)
# A lua cart (#67 Phase 5) swaps in the Lua set: `~` joins (for `~=`; `..` is
# two taps of `.`) and the optional `;` -- which Lua never needs -- makes
# room. The same length as _CODE_SYMBOLS, so the layout geometry is untouched.
_LUA_SYMBOLS = "=~()[]{}<>:,.\"_%"
_SYM_AREA = (0, _SYM_Y, _SYM_CELL * len(_CODE_SYMBOLS), _SYM_H)


def symbols_for(lang):
    """The tappable symbol palette for a source language: the keys the
    keyboard lacks, in the order they are laid out."""
    return _LUA_SYMBOLS if lang == "lua" else _CODE_SYMBOLS


def draw_symbol_keys(cv, th, syms, x0, y, cell, h, fs, rects=None, w=None):
    """The symbol palette renderer (the Code tab's): each key a normal
    button of theme `th` in a cell `cell` apart from `x0`, inset by fs (2*fs
    apart, fs off the strip's edges), its picture the symbol itself. `w` (the strip's width) shares it out whole
    instead, cell i starting at x0 + i * w // n. Appends each key's rect to
    `rects` when a list is given."""
    n = len(syms)
    for i in range(n):
        if w is None:
            kx, kw = x0 + i * cell, cell
        else:
            kx = x0 + i * w // n
            kw = x0 + (i + 1) * w // n - kx
        if rects is not None:
            rects.append((kx, y, kw - 1, h - 1))
        _ui_draw.button(cv, th, (kx + fs, y + fs, kw - 2 * fs, h - 2 * fs),
                        syms[i], kind="normal", app="code")


# --- code-editor syntax highlighting (#24): code_words' (installed at boot,
# so a text view colours code before this tab is first built) ---
from code_words import (_HL_TEXT, _HL_KEYWORD, _HL_STRING, _HL_NUMBER, _HL_COMMENT,
                        _HL_BUILTIN, _HL_KEYWORDS, _HL_LUA_KEYWORDS, _HL_BUILTINS,
                        _HL_CLASSES)
# What a popover's shadow reaches past its card, at the font scale: the rows
# under it draw again the frame after.
_POP_PAD = 32


class _Journal:
    """The document's bursts' ops, undo and edits: the Editor's per-tab
    history (`ws.history`), and the error mark the host re-checks on an
    edit."""

    def __init__(self, layer):
        self.layer = layer

    def record(self, op):
        self.layer.ws.history.record_code_op(op)

    def undo(self):
        return bool(self.layer.ws.history.undo())

    def redo(self):
        return bool(self.layer.ws.history.redo())

    def can_undo(self):
        return bool(self.layer.ws.history.can_undo())

    def can_redo(self):
        return bool(self.layer.ws.history.can_redo())

    def edited(self):
        self.layer._recheck_err()


class _Damage:
    """The page's damage: the frame draws again. The page runs a key's
    action (a chord's select all, a cut, a paste) after its pass drew, so
    that damage is marked inside the frame's draw, where the dirty flag is
    the frame gate's to clear as the frame ends: there it asks for the next
    frame instead (`request_frame`)."""

    def __init__(self, ws):
        self.ws = ws
        self.painting = False       # inside the page's paint (CodeLayer.draw)

    def all(self):
        if self.painting:
            self.ws.request_frame()
        else:
            self.ws.mark_dirty()


# a tool of the touch row, the tools menu and the desk pane's `_CODE_MORE` -> its action
_TOOL_ACTION = {"sel": "select_mode", "copy": "copy", "cut": "cut", "paste": "paste",
                "find": "find", "indent": "indent", "outdent": "outdent", "gutter": "gutter",
                "auto": "complete_open", "goto": "goto_open", "undo": "undo", "redo": "redo"}


# The tools a handheld's menu lists (`CodeLayer.tools_menu`): (the tool, its
# words, its icon, whether a touch glass's row holds it)
_MENU_TOOLS = (("auto", "Complete", "code", True), ("find", "Find", "search", True),
               ("goto", "Go to", "forward", False), ("sel", "Select", "select", True),
               ("copy", "Copy", "copy", True), ("cut", "Cut", "cut", False),
               ("paste", "Paste", "paste", True), ("duplicate", "Duplicate line", "dup", False),
               ("indent", "Indent", "align_r", False), ("outdent", "Outdent", "align_l", False),
               ("gutter", "Line numbers", "text", False))


class _Tool:
    """A row of the tools menu: the tool, run on the console's Code layer
    as its tap finds it. It names the layer, never holds it: the menu's rows
    outlive the menu, and a handheld lets the layer go with the Editor
    (`Workstation.release_editor`)."""

    def __init__(self, ws, name):
        self.ws = ws
        self.name = name

    def __call__(self):
        ws = self.ws
        layer = ws.built("code_layer")
        if layer is not None and ws.editor is not None:
            layer._run_tool(self.name, ws.editor)


class CodeLayer(Layer):
    """The Code tab's content Layer (system domain): hosts the tab's page
    (`code_ui.code_page`) over the console's buffer; see the module's
    docstring for what is the host's."""

    id = "code"
    domain = "system"
    PAGE = "code_page"

    def ball_steps(self):
        """The trackball is the caret's arrows (`nav`)."""
        return False

    def typing(self):
        """The code editor types, always."""
        return True

    def at_top(self):
        """Up goes on to the bar from the code's first line, where the caret
        has no line above, nothing over it (InputRouter._bar_keys): the
        d-pad's way to the Editor's tabs."""
        s = self.s
        return (self.ws.editor is not None and self.ws.editor.row == 0 and s.over == "none"
                and not s.finding and self.ws.crash_popup is None)

    def __init__(self, ws, names):
        import code_ui
        import uitree_editor
        self.ws = ws
        self._NAMES = names
        self._ui_mod = code_ui
        code_ui._ws[0] = ws
        self._host = _ui_draw.kept_host(ws.kept_hosts, "editor_code")
        self._damage = _Damage(ws)
        self.page = uitree_editor.page(getattr(code_ui, self.PAGE), self._host, self._damage)
        self.page.host_arrows = True
        self.page.pointer_down = lambda: bool(ws.pointer.down)
        self._journal = _Journal(self)
        self._opened = False
        self._pop = _array("i", [0, 0, 0, 0])   # a popover's card, as the page's pass drew it
        self._left = 0                # the first column the view drew
        self._sk = [None, None, None, None, None, None]   # what _sync wrote last
        self._mouse = TextMouse()     # a mouse's clicks, selection and autoscroll
        self._mid = False             # the middle button was held last frame
        self._sel_drag = False        # a select-mode drag is in progress this gesture
        self._tap_top = -1            # a finger's press in the text: the view's top once
        self._tap_row = 0             # it placed the caret (-1: none held), and where
        self._tap_col = 0             # the caret stood before it
        self._px = self._py = 0       # the pointer as handle_pointer last saw it
        self.page_held = False        # a press on the page's parts holds to its release
        self._ev = 0                  # the key event the last input held (its chords' edge)
        self._hk = [None, 0, 0]       # the text's edits, row and column the call hint is for
        self._complete = None         # the completion engine, made at its first list
        self.cmp = code_ui.Shown()    # what its list shows (code_ui's handlers read it)
        self._warm_for = None         # the document it was warmed for
        self._warm_key = None         # its edits and caret at the last slice,
        self._warm_at = 0             # and when they last moved
        # `run`'s fresh, with no frame asked: nothing shows the page yet (the
        # desk Editor makes it on a quiet frame, warming a workspace).
        self._ctx()
        self.page.run_action(self.page.actions["fresh"], (), "host")

    # -- what the page's handlers ask of the host --------------------------------

    def _ctx(self):
        """This tab's page is the one the module's handlers and state are
        for: the engine binds its own values (two hosts in one process, the
        Code tab and Config, two consoles in a test, each keep theirs), and
        its document is this tab's, over the console's buffer."""
        mod = self._ui_mod
        mod._host[0] = self
        mod._ws[0] = self.ws
        self.page._bind()
        self._buf()

    @property
    def s(self):
        """The page's state, this tab's values in it."""
        self._ctx()
        return self._ui_mod.s

    def _is_lua(self):
        """The open project's cart language (#67 Phase 5): the symbol keys
        and the highlighter's rules. Asked of the mode table, where the
        shell's other text surfaces ask too."""
        proj = self.ws.run.project
        cart = proj.cart if proj is not None else None
        return cart is not None and _modes.cart_lang(cart) == "lua"

    def _lang(self):
        """The highlighter's language: "lua" or "python" (a subclass's own)."""
        return "lua" if self._is_lua() else "python"

    def _symbols(self):
        return symbols_for("lua" if self._is_lua() else "python")

    def engine(self):
        """This console's completion engine (code_complete.py), made at its
        first list: the names it took rank higher here."""
        if self._complete is None:
            import code_complete
            from cart_verbs import CART_VERBS, WORLD_VERBS
            self._complete = code_complete.Engine(CART_VERBS + WORLD_VERBS)
        return self._complete

    WARM_MS = 25                  # how often the wake warms the engine
    WARM_STEP_MS = 4              # and for how long at most each time, while the keys come
    WARM_REST_MS = 300            # and once they have rested this long,
    WARM_IDLE_MS = 12             # this long: a 1200-line file warms in ~2 s, not ~7

    def _warm(self):
        """The completion's first list made cheap ahead of it: while the Code
        tab shows a document it has not warmed for, a shell wake scans its
        lines a few milliseconds at a time (`code_complete.Engine.warm`),
        more once the keys and the caret have rested. The wake is the module's (`_warm_tick`) and warms the page's host,
        so it holds no console."""
        ed = self.ws.editor
        if ed is None or self.PAGE != "code_page":
            return
        if ed is self._warm_for:
            if _WARM[0] is not None or self.engine().warmed():
                return                  # warming, or warm: a warm cut short goes on
        else:
            self._warm_for = ed
            self.engine().rewarm()
        if _WARM[0] is None:
            import moybyte as _mb
            from clip_record import _as_shell
            _WARM[0] = _as_shell(_mb.WAKES.every, self.WARM_MS, _warm_tick)

    def warm_step(self):
        """One slice of the warm-up; True once there is none left."""
        ed = self.ws.editor
        if ed is None or ed is not self._warm_for:
            return True
        now = _ticks_ms()
        k = (ed.edits, ed.row, ed.col)
        if k != self._warm_key:
            self._warm_key = k
            self._warm_at = now
        ms = (self.WARM_IDLE_MS if _ticks_diff(now, self._warm_at) >= self.WARM_REST_MS
              else self.WARM_STEP_MS)
        return self.engine().warm(ed.lines, self._lang(), ms, ed.edits)

    def lang(self):
        """The language completion reads the document in (code_complete.py:
        "python" or "lua"; another lists nothing)."""
        return self._lang()

    def hint(self):
        """The status line's hint for the call the caret is inside: the
        argument being typed and its words, then the call's signature
        (`code_complete.Engine.call`), the argument first so a narrow glass
        cuts the signature's tail; written where the caret or the text
        moved."""
        ed = self.ws.editor
        if ed is None or self.PAGE != "code_page":
            return
        st = self._ui_mod.s
        if st.over == "complete" and st.cand != self.cmp.about:
            self.run("about", st.cand)
        k = self._hk
        if k[0] == ed.edits and k[1] == ed.row and k[2] == ed.col:
            return
        k[0], k[1], k[2] = ed.edits, ed.row, ed.col
        line = ed.lines[ed.row]
        got = (self.engine().call(ed.lines, ed.row, ed.col, self._lang())
               if "(" in line[:ed.col] else None)
        text = ""
        if got is not None:
            sig, _i, name, words = got
            text = sig if not name else "%s%s · %s" % (name, (": " + words) if words else "", sig)
        if text != self._ui_mod.s.call_hint:
            self.run("set_hint", text)

    def _follows(self, k):
        """Whether the completion follows key `k`: a name's character, a dot
        (Lua's colon too), Backspace or Delete."""
        c = chr(k) if 32 < k < 127 else ""
        return bool(c == "_" or c == "." or c.isalpha() or c.isdigit()
                    or (c == ":" and self._is_lua()) or k in (8, 127))

    def _follow(self, k, mark):
        """After a key: the completion follows what it did to the word at
        the caret (`mark` the text's edits, row and column before it). A key
        it `_follows` that edited lists (`complete_live`); a caret moved by
        anything else ends it."""
        ed = self.ws.editor
        if ed is None or self.PAGE != "code_page":
            return
        edited = ed.edits != mark[0]
        if not (edited or ed.row != mark[1] or ed.col != mark[2]):
            return
        if edited and self._follows(k):
            self.run("complete_live")
        elif self._ui_mod.s.over == "complete" or (self._complete is not None
                                                   and self._complete.active()):
            self.run("complete_end")

    symbols = _symbols

    def wants_symbols(self):
        """Whether the Code tab shows its symbol keys: the last input was a
        touch, which leaves a keyboard's symbols to type (D-17)."""
        return _ui_draw.input_kind() == "touch"

    def wants_tools(self):
        """Whether the Code tab shows its tools toggle and row: a touch
        glass's; a keyboard reaches each tool by its key (D-17), and a
        handheld's every tool in the menu its keys open (`tools_menu`)."""
        return _ui_draw.input_kind() == "touch"

    def can_add_script(self):
        """Whether the open cart may gain a script (Make it mine's rule)."""
        proj = self.ws.run.project
        cart = proj.cart if proj is not None else None
        return cart is not None and self.ws.cards_layer._can_add_source(cart)

    def new_script(self):
        """New script, the scripts menu's last row: Make it mine's dialog."""
        ws = self.ws
        ws.editor_app.set_tab("cards")
        ws.cards_layer.new_script()

    def symbol_at(self, x):
        """The symbol key at x across the strip (`draw_symbols`'s cells), or -1."""
        got = self.page.rect_of("symbols")
        if not got:
            return -1
        fs = max(1, getattr(self.ws.sys_canvas, "font_scale", 1))
        ins = _CODE_INSET * fs - fs
        w = got[2] - 2 * ins
        n = len(self._symbols())
        x -= ins
        if not 0 <= x < w:
            return -1
        return ((x + 1) * n - 1) // w

    def draw_symbols(self, cv, x, y, w, h):
        """The symbol keys across the strip, the first key's edge and the
        last's on the page's text column inset (design review R3-10)."""
        fs = max(1, getattr(cv, "font_scale", 1))
        ins = _CODE_INSET * fs - fs
        draw_symbol_keys(cv, self.ws.theme_colors, self._symbols(), x + ins, y, 0, h, fs,
                         w=w - 2 * ins)

    def strip_moved(self):
        """The find strip came or went: the code's rows move under it."""
        self._host.whole()
        self.ws.mark_dirty()

    # -- the page's state the host reads and writes (the Editor and the desk) -----

    def run(self, name, *args):
        """Run the page's action or hook `name` now (a bar's, a pane's tool)."""
        self._ctx()
        act = self.page.actions[name]
        self.page.run_action(act, args, "host")
        self.ws.mark_dirty()

    @property
    def _find_open(self):
        return self.s.finding

    @property
    def _find_q(self):
        return self.s.find_q

    @_find_q.setter
    def _find_q(self, q):
        self.run("set_find", q)

    @property
    def _find_ci(self):
        return self.s.find_ci

    @_find_ci.setter
    def _find_ci(self, ci):
        self.run("set_case", bool(ci))

    @property
    def _cmp_open(self):
        return self.s.over == "complete"

    @property
    def _jump_open(self):
        return self.s.over == "goto"

    @property
    def _files_open(self):
        return self.s.over == "scripts"

    @property
    def _gutter(self):
        return self.s.gutter_on

    @property
    def _tools_open(self):
        return self.s.tools_open

    @property
    def _select_mode(self):
        return self.s.select

    def _toggle_find(self):
        self.run("find")

    def _run_tool(self, name, ed):
        """A tool of the touch row or the desk pane's menu, by its name (a
        menu row with no tool of the row its action's own name)."""
        if ed is not None:
            self.run(_TOOL_ACTION.get(name, name))

    def tools_menu(self):
        """A handheld's tools as the console's menu: every tool hung at the
        caret (a pad's X, a keyboard's Menu key, the T-Deck's trackball
        pressed, the system menu's Tools), or under a touch the ones its row
        leaves out, hung from the row's More. True where it opened."""
        ws = self.ws
        ed = ws.editor
        if ed is None or self.PAGE != "code_page" or _desk():
            return False
        self._ctx()
        touch = _ui_draw.input_kind() == "touch"
        s = self.s
        if s.over != "none":
            return False
        rows = []
        for tool, word, icon, in_row in _MENU_TOOLS:
            if touch and in_row:
                continue
            if tool == "sel" and s.select:
                word = "Stop selecting"
            elif tool == "gutter":
                word = "Hide numbers" if s.gutter_on else "Show numbers"
            rows.append(("item", word.upper(), _Tool(ws, tool), icon, word))
        at = self.box("tools_menu") if touch else None
        if at is not None:
            at = (at[0] + at[2] // 2, at[1])
        else:
            v = self.view()
            if v is None:
                return False
            rect, top, cell, lh, x0 = v
            at = (min(rect[0] + rect[2], max(rect[0], x0 + (ed.col - ed.left) * cell)),
                  min(rect[1] + rect[3], max(rect[1], rect[1] + (ed.row - top + 1) * lh)))
        ws.menu_ui.open_at(rows, at)
        ws.mark_dirty()
        return True

    def ball_click(self):
        """The T-Deck's trackball pressed, its roll the caret's arrows: an
        open completion's row is taken and Go to's definition gone to, as
        Enter does, and over the bare code the tools open as a menu at the
        caret. False where something else is over the code (the press is
        the pointer's)."""
        ws = self.ws
        self._ctx()
        s = self.s
        if ws.crash_popup is not None or s.finding or ws.editor is None:
            return False
        if s.over == "complete":
            self.run("complete_cur")
        elif s.over == "goto":
            self.run("goto_pick")
        elif s.over != "none" or not self.tools_menu():
            return False
        ws.mark_dirty()
        return True

    def pad_roles(self):
        """The tools menu, which a pad's X opens: the system menu's row for
        a console with no X (the T-Deck's Mic reaches it)."""
        if self.PAGE != "code_page" or _desk() or self.s.over != "none":
            return ()
        return (("Tools", self.tools_menu),)

    def open_scripts(self):
        """The scripts menu (the bar's Code tab tapped again); a second tap
        closes it."""
        self.run("scripts_open")

    def find_count(self):
        """(the current match from 1, the matches) of the find's query, the
        current one the match at the caret or the last before it."""
        b = self._buf()
        b.find_q = self.s.find_q
        b.find_ci = self.s.find_ci
        return b.count()

    def box(self, id):
        """Where the page drew stop `id` (an action's button, a field, a
        popover's row "ROWKEY/ACTION") last frame: (x, y, w, h), or None."""
        return self._host.box(id)

    def row_box(self, cur, key):
        """Where row `key` of the popover list whose cur= is `cur` drew last
        frame: (x, y, w, h), or None."""
        sid = self.page.row_stop(cur, key)
        return self._host.box(sid) if sid else None

    def view(self):
        """The code's rows as the page drew them last: (their rect, the first
        line shown, the cell's width, the line pitch, the text's x)."""
        v = self.page.view("code")
        if v is None:
            return None
        return (v[VIEW_X], v[VIEW_Y], v[VIEW_W], v[VIEW_H]), v[VIEW_TOP], v[VIEW_CELL], v[VIEW_LH], v[VIEW_X0]

    def overlay_step(self, d):
        """Up or down (the arrows, the T-Deck's trackball) in an open
        completion, Go to or the scripts: the row `d` away. True where one
        was open."""
        self._ctx()
        return self.page.step_rows(d)

    def caret_across(self):
        """Left or Right moves the caret: an open completion closes first
        (its word is left)."""
        self._ctx()
        if self.s.over == "complete":
            self.run("complete_end")

    def close_overlay(self):
        """Close whichever overlay is open (the find strip, completion, Go
        to, the scripts). True where one was open."""
        s = self.s
        if s.over != "none":
            self.run("overlay_close")
            return True
        if s.finding:
            self.run("find_close")
            return True
        return False

    def back(self):
        """Esc or B over the editor: See why's popover closes, else an
        open overlay."""
        ws = self.ws
        if ws.crash_popup is not None:
            ws.crash_popup = None
            ws.mark_dirty()
            return True
        return self.close_overlay()

    def dismiss(self):
        """Esc in the code: an open completion closes (on the desk Editor's
        Code pane too, whose Esc reaches no `back`), else with no overlay
        open (`back` closes those) the selection is dropped, the text kept
        (§5.1 rule 4). False with neither: Esc is then the tab's back."""
        ws = self.ws
        ed = ws.editor
        if self.s.over == "complete":
            self.run("complete_end")
            return True
        if ed is None or ws.crash_popup is not None or self.s.over != "none" or self.s.finding:
            return False
        if not ed.has_selection():
            return False
        ed.clear_select()
        ed.select_sticky = False
        ws.mark_dirty()
        return True

    def release(self):
        """Let go with the Editor (`Workstation.release_editor`): the page
        module's handlers forget this host, so nothing keeps it. The state's
        document goes back to the declaration's own: a `ui.doc` state always
        holds one, and the module outlives this host."""
        self._warm_for = None
        self._complete = None         # its scans are the file's: they go with the Editor
        mod = self._ui_mod
        if mod._host[0] is self:
            mod._host[0] = None
        st = mod.s
        ed = st._v.get("code")
        if ed is not st._init["code"]:
            ed.adopt(None)
            st._v["code"] = st._init["code"]

    def reset(self):
        """A fresh editor (`ws.text.set_menu_view`): no overlay, no select
        mode, focus on the code. The key down as it opens is spent
        (`spend_key`), so a fresh editor does not type the key that opened
        it."""
        self.ws.input.spend_key()
        self._sel_drag = False
        self._ctx()
        s = self.s
        if s.finding or s.over != "none" or s.select:
            self.run("reset")
        self.page.open(hook="none")
        if self.ws.editor is not None:
            self.ws.editor.select_sticky = False

    # -- the error mark ---------------------------------------------------------

    def _clear_err(self):
        ws = self.ws
        ws.code_err = None
        ws.code_err_row = None
        ws.run.player.crash_line = None
        ws.crash_popup = None

    def _recheck_err(self):
        """A text change RE-VALIDATES the marked error instead of blindly
        clearing it (owner 2026-07-23): the mark retires only when the
        source parses again; while it does not, it follows the live syntax
        error (without moving the caret). A runtime crash's mark cannot be
        re-proven without a run, so a parsing source retires it too. See
        why's popover is done at the first edit either way. With no mark up
        typing never pays a compile. The gate is the cart's runtime's: a lua
        cart has none, answers ok, and so keeps clear-on-edit."""
        ws = self.ws
        ws.crash_popup = None
        if ws.code_err is None and ws.code_err_row is None:
            return
        ed = ws.editor
        check = getattr(ws.carts_store, "runtime_compile_check", None) \
            if ws.carts_store is not None else None
        if ed is None or check is None:
            self._clear_err()
            return
        try:
            ok, msg = check(ws.cart, ed.text())
        except MemoryError:
            return                       # the heap's: the mark stands until the next edit
        if ok:
            self._clear_err()
        else:
            ws.run.player.crash_line = None
            ws.saves.set_code_error(msg, move=False)

    # -- the frame ----------------------------------------------------------------

    def _buf(self):
        """The page's document, `s.code`: the console's buffer, adopted (its
        bursts' ops, undo and edits the Editor's per-tab history), else the
        declaration's own."""
        st = self._ui_mod.s
        ed = self.ws.editor
        if ed is not None:
            ed.adopt(self._journal, self._lang())
            st._v["code"] = ed
        elif st._v["code"] is not st._init["code"]:
            st._v["code"].adopt(None)
            st._v["code"] = st._init["code"]
        return st._v["code"]

    def _sync_page(self):
        """The console's values the page shows, handed to its `console` hook
        where they moved: the buffer adopted, the error mark, See why's text,
        read-only, the input kind (and Config's note, `_note`)."""
        ws = self.ws
        ed = ws.editor
        k = self._sk
        stop = ws.crash_popup
        ro = bool(ed is not None and ed.read_only)
        touch = self.wants_tools()
        note = self._note()
        if (k[0] != ws.code_err_row or k[1] != ws.code_err or k[2] is not stop or k[3] != ro
                or k[4] != touch or k[5] != note):
            k[0], k[1], k[2], k[3], k[4], k[5] = ws.code_err_row, ws.code_err, stop, ro, touch, note
            self.run("console", (ws.code_err_row, ws.code_err, str(stop).strip() if stop else "", ro,
                                 _ui_draw.s("code.read_only") if ro else "", touch,
                                 self.PAGE == "code_page", note))

    def _note(self):
        """Config's status line: (its words, whether they are a note)."""
        return ("", False)

    def _rect(self):
        lay = self.ws.code_layout
        return (lay.cx, lay.cy, lay.cw, lay.ch)

    def _frame_keys(self):
        """The Editor's keys the page's band names while the text holds the
        keys (Config's), else none."""
        return ()

    def draw(self, dt):
        ws = self.ws
        self._ctx()
        if not self._opened:
            self._opened = True
            self.page.open(hook="none")
        if ws.code_layout.symbols != self.wants_symbols():
            ws.relayout_code()           # the last input moved between touch and keys
        ed = ws.editor
        v = self.page.view("code")
        if self._mouse.armed and ed is not None and v is not None:
            self._mouse.autoscroll(ed, self._px, self._py, dt, v[VIEW_LH])
        self._sync_page()
        self.hint()
        self._warm()
        host = self._host
        if ed is not None and v is not None:
            if ed.top != v[VIEW_TOP]:
                # the editor moved its top (a key, a typed line, Go to): the
                # view lands there as this frame's shift
                _ui_draw.text_aim(host, "code", ed.top, len(ed.lines))
            if ed.left != self._left:
                # the columns scrolled across: every row changes, so the frame
                # draws whole rather than first moving the last frame's pixels
                self._left = ed.left
                host.whole()
        cv = ws.sys_canvas
        desk = _desk()
        r = self._rect()
        self.page.text_keys = self._frame_keys()
        # the page grounds the canvas round its rect too: a handheld's bar
        # band, whose strip the bar draws over it, is never the last frame's
        self.page.ground = None if desk else (0, 0, cv.w, cv.h)
        host.begin(cv, ws.theme_colors, r, desk)
        self._damage.painting = True
        try:
            self.page.paint(dt, cv, ws.theme_colors, r, desk)
        finally:
            self._damage.painting = False
        host.end()
        v = self.page.view("code")
        if v is not None:
            self._left = v[VIEW_LEFT]    # the columns the view drew (the wheel pans them there)
        b = self._pop
        if host.popped(b) and b[2] > 0 and b[3] > 0:
            pad = _POP_PAD * max(1, getattr(cv, "font_scale", 1))
            _ui_draw.text_cover(host, "code", b[1] - pad, b[1] + b[3] + pad)
            self._clear_list(ed, v, b)
        if not host.still() or (ed is not None and ed.left != self._left):
            # (an action the paint ran -- a paste, a completion -- scrolled
            # the columns: the next frame draws whole)
            ws.request_frame()
        if self._mouse.armed and v is not None:
            s = ws.look.effective_font_scale()
            ay = self._mouse.anchor_y
            _ui_draw.autoscroll_mark(cv, ws.theme_colors, self._mouse.anchor_x, ay, s)
            _ui_draw.text_cover(host, "code", ay - 7 * s, ay + 7 * s)
        # the zoned bar, drawn last (chrome over the text): the tab ladder,
        # undo, redo and PLAY, as on every Editor tab
        ws.bar_layer.draw_status_strip("menu")

    def _clear_list(self, ed, v, b):
        """A handheld's completion drawn at `b`, hung under the caret's
        line and past the code's last row (the line too low for it under,
        too high for it over): the code scrolls up the lines the list
        lacks, so it stands whole, off the line being typed and the words
        under the code."""
        if _desk() or ed is None or v is None or self.s.over != "complete":
            return
        lh = v[VIEW_LH]
        line = v[VIEW_Y] + (ed.row - v[VIEW_TOP]) * lh
        over = b[1] + b[3] - (v[VIEW_Y] + v[VIEW_H])
        if over > 0 and b[1] >= line + lh // 2:
            n = min((over + lh - 1) // lh, ed.row - ed.top)
            if n > 0:
                ed.top += n
                self.ws.request_frame()

    # -- input --------------------------------------------------------------------

    def handle_input(self, i):
        ws = self.ws
        self._ctx()
        if ws.crash_popup is not None and i.last_key == 27:
            ws.crash_popup = None          # Esc closes See why's popover
            ws.mark_dirty()
            return True
        self.cmp.kept = False              # a close the last frame's key did not ask
        ev = getattr(i, "key_event", 0) or 0
        fresh = ev != self._ev
        self._ev = ev
        if fresh and ev and self._chord(ev):
            ws.mark_dirty()
            return True
        if fresh and ev == _F1 and not _desk():
            ws.editor_app.help()           # the verb under the caret in the Handbook
            return True
        if i.last_key or i.any_pressed() or (fresh and ev):
            self._mouse.stop()             # any key ends a latched autoscroll
        if self._mouse.armed:
            ws.mark_dirty()                # an autoscroll moves the code on its own
        self._wheel(i)
        k = i.typed
        s = self._ui_mod.s                 # the page's state, this tab's values in it (`_ctx`)
        if (k == 9 or k == 13) and s.over == "complete" and s.cand == self.cmp.typed:
            self.run("complete_end")       # the word stands as typed: the key is the text's
        elif k == 9 and s.over == "complete":
            self.run("complete_cur")      # Tab takes the completion, as Enter does
            ws.mark_dirty()
            return True
        if (k == 9 or k == 13) and s.over == "none" and self._ui_mod.fill_next():
            ws.mark_dirty()                # the next argument of a call being filled in
            return True
        if k == 0x29 and s.over == "none" and self._ui_mod.fill_close():
            ws.mark_dirty()                # typed past the bracket the fill-in wrote
            return True
        if (s.finding and k and s.over == "none" and self.page.focus_key != "find_q"
                and (k in (8, 13) or 32 <= k < 127)):
            # the find strip has the keyboard while it is open, whatever was
            # tapped since (a tool, the code)
            if k == 13:
                self.run("find_prev" if getattr(i, "mods", 0) & _SHIFT else "find_next")
            else:
                self.run("set_find", s.find_q[:-1] if k == 8 else s.find_q + chr(k))
                self.run("find_live")
            return True
        ed = ws.editor
        mark = (ed.edits, ed.row, ed.col) if ed is not None else None
        if s.over == "complete" and k and self._follows(k):
            # the engine leaves an open list on a typed key (its close, run as
            # the key goes in or at the paint): a key the list follows keeps
            # it, its session and its rows, and `_follow` filters them
            self.cmp.kept = True
        self.page.keys(i)
        # a held key types again at the input table's repeat (a count beside
        # the frame, never a second edge): text keys only, never into a popover
        n = getattr(ws.input, "key_repeats", 0)
        if n and s.over == "none":
            r = ws.input.repeat_key
            if r in (8, 9, 10, 13, 127) or 32 <= r < 127:
                shift = bool(getattr(ws.input, "mods", 0) & _SHIFT)
                for _ in range(n):
                    if s.finding and r != 13:
                        s.find_q = s.find_q[:-1] if r == 8 else s.find_q + chr(r)
                        self.run("find_live")
                    else:
                        self.page.type_byte(r, shift)
        if mark is not None:
            self._follow(k or (ws.input.repeat_key if n else 0), mark)
        return True

    def _chord(self, ev):
        """A desk keyboard's chord that types no byte and is the tab's own
        (Ctrl's letters are the page's actions' keys; Ctrl+Left/Right,
        Ctrl+Backspace and Ctrl+Delete the text editor's, its page's):
        Ctrl+Space completes. True where it acted."""
        code, mods = ev & 0xFFFF, ev >> _MODS_AT
        if not mods & _CTRL or mods & (_ALT | _SUPER):
            return False
        ed = self.ws.editor
        if code == 0x20:
            if self.s.over != "none":
                return False
            self.run("complete_open")
            return True
        return False

    def _wheel(self, i):
        """The wheel scrolls the code three lines a notch, wherever over the
        tab the pointer rests, and glides; Shift's, or a wheel across, pans
        its columns: both the text view's, at its pass (MOY_UI_TXO_PAN)."""
        wx = getattr(i, "wheel_x", 0)
        wy = getattr(i, "wheel_y", 0)
        if not (wx or wy):
            return
        if getattr(i, "mods", 0) & _SHIFT:
            wx, wy = wx + wy, 0
        v = self.page.view("code")
        if v is not None:
            self._host.point(v[VIEW_X] + v[VIEW_W] // 2, v[VIEW_Y] + v[VIEW_H] // 2, False)
            self._host.wheel(wx, wy)
        self.ws.mark_dirty()

    def stop_autoscroll(self):
        self._mouse.stop()

    def autoscrolling(self):
        """A middle-button autoscroll runs: the frames must keep coming."""
        return self._mouse.armed

    def _code_rect(self):
        v = self.page.view("code")
        return (v[VIEW_X], v[VIEW_Y], v[VIEW_W], v[VIEW_H]) if v is not None else (0, 0, 0, 0)

    def _cell(self, px, py, ed):
        """The document cell (row, col) under (px, py): the text view's,
        and off its rows (a drag past its edge) the lines on from them."""
        got = _ui_draw.text_at(self._host, "code", px, py)
        if got is not None:
            return got
        v = self.page.view("code")
        col = (px - v[VIEW_X0]) // max(1, v[VIEW_CELL])
        return ed.top + (py - v[VIEW_Y]) // max(1, v[VIEW_LH]), ed.left + max(0, col)

    def _place(self, px, py, ed, select=False):
        """The caret to the cell under (px, py) (`CodeEditor.place`)."""
        row, col = self._cell(px, py, ed)
        ed.place(col - ed.left, row - ed.top, select)

    def context(self, x, y):
        """A long press or a right click on the code: the word there taken
        (the document's `take_word`) and Cut, Copy and Paste offered at the pointer
        (`InputPolicy.text_menu`), the press held there ending untapped;
        elsewhere the page's stop there (`Layer.context`)."""
        ws = self.ws
        ed = ws.editor
        self._ctx()
        page = self.page
        if ed is None or page.popover_shown() or not _in(x, y, self._code_rect()):
            return Layer.context(self, x, y)
        row, col = self._cell(x, y, ed)
        if row >= len(ed.lines):
            return Layer.context(self, x, y)
        b = self._buf()
        b.take_word(row + 1, col + 1)
        if ws.pointer is not None and ws.pointer.down:
            self._host.press_end()
        ro = ed.read_only
        ws.input_policy.text_menu(self.run, lambda n: n in page.actions and (n == "copy" or not ro))
        ws.mark_dirty()
        return True

    def handle_pointer(self, px, py, click):
        """The pointer over the tab: See why's popover goes at any tap; the
        bar takes its slice; an open popover is modal, and the page's other
        parts (the find strip, the tools, the status line, the symbol keys)
        take what lands on them; in the text a tap places the caret, a drag
        scrolls (select mode: extends), and a mouse selects and autoscrolls."""
        ws = self.ws
        ed = ws.editor
        self._ctx()
        if click and ws.crash_popup is not None:
            ws.crash_popup = None
            ws.mark_dirty()
            return True
        if click and ws.bar_layer.handle_bar_tap("menu", px, py):
            return True
        page = self.page
        area = self._code_rect()
        inside = _in(px, py, area)
        if click:
            self.page_held = not inside or page.popover_shown()
        if self.page_held or page.popover_shown() or not (
                inside or self._mouse.dragging or self._host.hold or self._sel_drag):
            # a press on the page's parts holds the pointer to its release
            page.point(px, py, click)
            if not ws.pointer.down:
                self.page_held = False
            return True
        self._px, self._py = px, py
        if ed is None:
            return True
        mid = bool(getattr(ws.input, "pointer_buttons", 0) & _PB_MIDDLE)
        if mid != self._mid and (not mid or inside):
            self._mouse.middle(px, py, mid)
            ws.mark_dirty()
        self._mid = mid
        if ws.pointer.hovers and (self._mouse.dragging or (click and inside)):
            # a mouse: the press places the caret (Shift extends, a second
            # and third press take the word and the line) and its drag selects
            row, col = self._cell(px, py, ed)
            if click:
                self._mouse.press(ed, row, col, bool(getattr(ws.input, "mods", 0) & _SHIFT),
                                  _ticks_ms())
            elif ws.pointer.down:
                self._mouse.drag(ed, row, col)
                ed._scroll()
            else:
                self._mouse.release(ed)
            ws.mark_dirty()
        elif self.s.select:
            # select mode: the press drops a fresh anchor at the cell, a drag
            # extends the selection to the finger, the release ends it
            if click:
                self._place(px, py, ed)
                ed.begin_select()
                self._sel_drag = True
            elif self._sel_drag and ws.pointer.down:
                self._place(px, py, ed, True)
            elif not ws.pointer.down:
                self._sel_drag = False
            ws.mark_dirty()
        else:
            # a drag scrolls the view and its release coasts (the text view's
            # region); a tap places the caret, at its press. A press that
            # turns into a scroll puts the caret back where it stood: the
            # finger moved the view, not the caret.
            if self._host.point(px, py, click, ws.pointer.down):
                ws.mark_dirty()
            if click:
                self._tap_row, self._tap_col = ed.row, ed.col
                self._place(px, py, ed)
                self._tap_top = ed.top
            elif self._tap_top >= 0:
                if not ws.pointer.down:
                    self._tap_top = -1
                elif ed.top != self._tap_top:
                    ed.row, ed.col = self._tap_row, self._tap_col
                    self._tap_top = -1
                    ws.mark_dirty()
        return True
