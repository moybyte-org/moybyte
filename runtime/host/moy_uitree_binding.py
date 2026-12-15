# Map (grep -n a name to jump there):
#   lib                          the library, its functions bound (_SIGS)
#   check_prop                   a node prop's value checked by the C's own table
#   check_decl                   a declaration or a build's rule, the C's
#   check_run                    a run rule asked with no store (what runs: none)
#   layout                       the C's layout constants
#   mem                          the engine's bytes, as the board module's mem()
#   Engine                       one uit_t: the MicroPython face's Engine, name for name
#   Engine.build_begin           a page's tree, node by node
#   Engine.frame                 one frame drawn into a canvas
#   Engine.pics_on               the picture body over a front's source
#   Engine.carousel_desk         the desk's carousel laid out by the C
#   Engine.next                  the next event the engine answers
#   Engine.save                  a page's record, saved and loaded
"""The UI engine (native/moy_uitree/moy_uitree.h) on the host: its share of
the host's one library (runtime/host/host_native.py), compiled beside the
toolkit whose verbs its walk calls, and its functions bound by ctypes.
`runtime/uitree/uitree_c.py` is the front end that drives it."""

import ctypes as c
import os

import face_ctypes
import native_build
from moy_uitree_face import uit_pic_src_t as _PicSrc

_DIR = os.path.join(native_build.ROOT, "native", "moy_uitree")

PART = native_build.Part("uitree", ("moy_uitree.h", "moy_uitree_int.h", "moy_uitree.c",
                                    "moy_uitree_lang.c", "moy_uitree_walk.c", "moy_uitree_aot.c", "moy_uitree_run.c",
                                    "moy_uitree_check.c", "moy_uitree_check.h", "moy_uitree_schema.h",
                                    "moy_uitree_wasm.h", "moy_uitree_wasm_rows.h", "moy_uitree_wasm.c",
                                    "moy_uitree_pics.c", "moy_png.h", "moy_png.c", "moy_img.h"),
                          (_DIR, os.path.join(native_build.ROOT, "native", "moy_png"),
                           os.path.join(native_build.ROOT, "native", "moy_store")))

_P, _I, _S, _Z = c.c_void_p, c.c_int, c.c_char_p, c.c_size_t
_I32 = c.POINTER(c.c_int32)


def _addr(words, n):
    """The address of array('i') `words`, at least `n` of them."""
    if len(words) < n:
        raise TypeError("moy_uitree: takes array('i') of %d words" % n)
    return words.buffer_info()[0]

_SIGS = (
    ("uit_new", [], _P),
    ("uit_free", [_P], None),
    ("uit_error", [_P], _S),
    ("uit_error_code", [_P], _S),
    ("uit_error_fix", [_P], _S),
    ("uit_error_node", [_P], _I),
    ("uit_state", [_P, _S, _I, _S, _Z], _I),
    ("uit_model", [_P, _I, _S, _Z, _S, _I, _I], _I),
    ("uit_field_enum", [_P, _I, _I, _S, _Z], _I),
    ("uit_row_of", [_P, _I, _I], _I),
    ("uit_action_row", [_P, _I, _I], _I),
    ("uit_action_chars", [_P, _I, _S], _I),
    ("uit_action", [_P, _S, _S, _S, _S, _I, _I, _S, _S], _I),
    ("uit_letter", [_P, _I], _I),
    ("uit_role_keys", [_P, _I, _I], _I),
    ("uit_labels", [_P, _S, _S, _Z, _S, _Z], _I),
    ("uit_derive", [_P, _I, _S, _I], _I),
    ("uit_derive_settle", [_P], _I),
    ("uit_derive_reads", [_P, _I, c.POINTER(c.c_int16), _I], _I),
    ("uit_expr", [_P, _S, _I], _I),
    ("uit_expr_holds", [_P, _I], _I),
    ("uit_action_holds", [_P, _I], _I),
    ("uit_expr_text", [_P, _I, c.POINTER(_Z)], c.POINTER(c.c_char)),
    ("uit_focused", [_P, c.c_char_p, _Z], _I),
    ("uit_draft", [_P, _S, c.POINTER(_Z)], c.POINTER(c.c_char)),
    ("uit_stop", [_P, _I, c.c_char_p, _Z], _I),
    ("uit_leave", [_P], _I),
    ("uit_run", [_P, _I, _I], _I),
    ("uit_running", [_P], _I),
    ("uit_write", [_P, _I], _I),
    ("uit_read", [_P, _I], _I),
    ("uit_command", [_P, _I, _S], _I),
    ("uit_set_int", [_P, _I, c.c_int32], _I),
    ("uit_set_num", [_P, _I, c.c_double], _I),
    ("uit_set_absent", [_P, _I], _I),
    ("uit_set_text", [_P, _I, _S, _Z], _I),
    ("uit_set_model", [_P, _I, _I, _S, _Z], _I),
    ("uit_get_int", [_P, _I], c.c_int32),
    ("uit_get_text", [_P, _I, c.POINTER(_Z)], c.POINTER(c.c_char)),
    ("uit_get_cell", [_P, _I, _I, _I], c.c_char_p),
    ("uit_build_begin", [_P, _S], None),
    ("uit_node", [_P, _I, _S, _I], _I),
    ("uit_prop", [_P, _I, _S, _S, _S], _I),
    ("uit_node_action", [_P, _I, _I], _I),
    ("uit_on_draw", [_P, _P, _P], None),
    ("uit_on_pic", [_P, _P, _P], None),
    ("uit_pics_moved", [_P], None),
    ("uit_pics_on", [_P, _P, _P, c.c_uint32], _I),
    ("uit_pics_card", [_P, _I, c.POINTER(c.c_char), _Z, _I32], _I),
    ("uit_pics_budget", [_P, c.c_uint32], None),
    ("uit_pics_lender", [_P, c.c_uint32], None),
    ("uit_pics_owed", [_P], _I),
    ("uit_pics_step", [_P], _I),
    ("uit_pics_changed", [_P, _S, _Z], _I),
    ("uit_pics_ask", [_P, _S, _Z, _I, _I], _I),
    ("uit_pics_held", [_P, _S, _Z, _I, _I, _I32], _I),
    ("uit_pics_stats", [_P, _I32], None),
    ("uit_pics_sizes", [_P, _I32, _I], _I),
    ("uit_carousel", [_P, _P], _I),
    ("uit_draw_clip", [_P, _P], _I),
    ("uit_carousel_tile", [_P, _I, _P], _I),
    ("uit_carousel_at", [_P, _I, _I], _I),
    ("uit_carousel_geom", [_P, _P, _I, _I, _P], _I),
    ("uit_cells", [_P, _P], _I),
    ("uit_cells_tile", [_P, _I, _P], _I),
    ("uit_cells_at", [_P, _I, _I], _I),
    ("uit_cells_geom", [_P, _P, _I, _I, _P], _I),
    ("uit_carousel_desk", [_P, _I, _I, _I, _P, _P, _P, _P], _I),
    ("uit_build_end", [_P], _I),
    ("uit_open", [_P], None),
    ("uit_close", [_P], None),
    ("uit_want_focus", [_P, _S], _I),
    ("uit_focus_missed", [_P], _I),
    ("uit_set_placed", [_P, _I], None),
    ("uit_set_ground", [_P, _I, _I, _I, _I], None),
    ("uit_set_band_extra", [_P, _S, _Z], None),
    ("uit_place", [_P, _I, _I, _I, _I, _I, _I], _I),
    ("uit_rect", [_P, _S, _I32], _I),
    ("uit_cond_of", [_P, _I, _S], _I),
    ("uit_anchor", [_P, _S, _I, _I, _I, _I], None),
    ("uit_take_focused", [_P], _I),
    ("uit_back_closer", [_P, c.c_char_p, _Z], _I),
    ("uit_lent", [_P, _S, _I32, _I, c.c_char_p, _Z], _I),
    ("uit_live", [_P, c.c_char_p, _I, c.POINTER(_I)], _I),
    ("uit_lent_place", [_I32, _I, _I, _I, _I, _I, _I, _I32, c.POINTER(_I), _I32], _I),
    ("uit_frame", [_P, _P, _P, _I, _I, _I, _I, _I, _I, _I], _I),
    ("uit_panes_set", [_P, _I, _S, _I, c.c_uint32], None),
    ("uit_set_unit", [_P, _I], None),
    ("uit_set_scale", [_P, _I], None),
    ("uit_set_app", [_P, _I], None),
    ("uit_panes", [_P, _I32, _I], _I),
    ("uit_splits", [_P, _P, _P, _I, _I32], _I),
    ("uit_split_held", [_P, _I32], None),
    ("uit_absent", [_P, _I], _I),
    ("uit_pane_ask", [_P, _I, _I, _I], _I),
    ("uit_next", [_P, _I32, c.c_char_p, _Z], _I),
    ("uit_trace_next", [_P, c.c_char_p, _Z], _I),
    ("uit_can", [_P, _I, _I], _I),
    ("uit_dialog", [_P], _I),
    ("uit_back_dialog", [_P, c.c_char_p, _Z], _I),
    ("uit_back_popover", [_P, c.c_char_p, _Z], _I),
    ("uit_unfocused", [_P], _I),
    ("uit_editing", [_P], _I),
    ("uit_still", [_P, _P, _I, _I, _I, _I, _I, _I, _I], _I),
    ("uit_dump", [_P, c.c_char_p, _Z], _I),
    ("uit_hints", [_P, c.c_char_p, _Z], _I),
    ("uit_fits_on", [_P, _I], None),
    ("uit_fits", [_P, c.c_char_p, _Z], _I),
    ("uit_gens", [_P, c.POINTER(c.c_int32), _I], _I),
    ("uit_page_rects", [_P, c.POINTER(c.c_int32)], _I),
    ("uit_band", [_P, c.POINTER(c.c_int32)], _I),
    ("uit_stop_over", [_P, _I], _I),
    ("uit_row_stop", [_P, c.c_char_p, c.c_char_p, c.c_char_p, _Z], _I),
    ("uit_popover", [_P, c.c_char_p, _Z], _I),
    ("uit_stats", [_P, _I32], _I),
    ("uit_layout_hash", [], c.c_uint32),
    ("uit_check_prop", [_S, _S, _I, _S, c.c_char_p, _Z], _S),
    ("uit_prop_words", [_S, _S], _S),
    ("uit_check_decl", [_S, c.c_char_p, _Z, c.c_char_p, _Z], _S),
    ("uit_check_run", [_I, _I, _I, _S, c.c_char_p, _Z], _S),
    ("uit_save", [_P, c.c_char_p, _Z, _S, c.c_uint32, c.c_char_p, _Z], _I),
    ("uit_load", [_P, c.c_char_p, _Z, _S, _S], _I),
    ("uit_mem", [c.POINTER(c.c_uint32)], None),
    ("uit_mem_peak_reset", [], None),
    ("moy_ui_api_ctx", [_P, _Z], _P),
)

# the header's numbers
BOOL, INT, NUM, TEXT, ENUM, ROWOF, MODEL = range(1, 8)
PAGE, GROUP, LABEL, INFO, LINK, BUTTON, TOGGLE, ROWS, DIALOG, SEG, SLIDER, FIELD = range(1, 13)
EV_NONE, EV_ACTION, EV_WRITE = range(3)
F_DESK, F_ON_BAR, F_BAND, F_BARE, F_TRACE, F_UP, F_DOWN, F_GEN = 1, 2, 4, 8, 16, 32, 64, 128
F_PAGES_SHIFT = 8
OWE = 1 << 16
A_HOOK, A_ROLE_CONFIRM, A_ROLE_BACK, A_ROW, A_SHIFT_ENTER = 1, 2, 4, 8, 16
INPUTS = ("keys", "tdeck", "pad", "touch")


def lib():
    return face_ctypes.lib(_SIGS)


def b(s):
    return s.encode("utf-8") if isinstance(s, str) else s


def check_prop(kind, prop, vc, word):
    """None, or (code, what, expected, fix): uit_check_prop, as the
    MicroPython module's `check_prop`."""
    out = c.create_string_buffer(1024)
    code = lib().uit_check_prop(b(kind), b(prop), vc, b(word) if word is not None else None, out, 1024)
    if code is None:
        return None
    parts = out.value.decode("utf-8").split("\x1f")
    return (code.decode("ascii"), parts[0], parts[1], parts[2])


def check_run(running, op, flags, name):
    """None, or (code, what, expected, found, fix): uit_check_run, the run
    rules a front with no store asks, as the MicroPython module's `check_run`."""
    out = c.create_string_buffer(1024)
    code = lib().uit_check_run(running, op, flags, b(name), out, 1024)
    if code is None:
        return None
    return (code.decode("ascii"),) + tuple(out.value.decode("utf-8").split("\x1f")[:4])


def check_decl(rule, args):
    """None, or (code, what, expected, found, fix): uit_check_decl over the
    front's packed values, as the MicroPython module's `check_decl`."""
    a = b(args)
    out = c.create_string_buffer(1024)
    code = lib().uit_check_decl(b(rule), a, len(a), out, 1024)
    if code is None:
        return None
    return (code.decode("ascii"),) + tuple(out.value.decode("utf-8").split("\x1f")[:4])


def prop_words(kind, prop):
    """Word prop `prop`'s words, comma-separated, or None."""
    w = lib().uit_prop_words(b(kind), b(prop))
    return w.decode("ascii") if w is not None else None


def layout():
    """This engine's layout hash (uit_layout_hash)."""
    return lib().uit_layout_hash()


def _format():
    import re
    with open(os.path.join(_DIR, "moy_uitree.h")) as f:
        return int(re.search(r"#define UIT_FORMAT (\d+)", f.read()).group(1))


FORMAT = _format()              # UIT_FORMAT, read from the header the library is built from


def mem():
    """(bytes live, the most live since peak_reset(), blocks live): every
    engine's together, as the MicroPython module's `mem()`."""
    out = (c.c_uint32 * 3)()
    lib().uit_mem(out)
    return tuple(out)


def peak_reset():
    lib().uit_mem_peak_reset()


_DRAW = c.CFUNCTYPE(None, c.c_void_p, c.c_int, c.c_int, c.c_int, c.c_int, c.c_int, c.c_int, c.c_int)
_PIC = c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_int, c.POINTER(c.c_char), c.c_size_t, c.POINTER(c.c_int32))


_SRC = c.CFUNCTYPE(None, c.c_void_p, c.POINTER(c.c_char), c.c_size_t, c.c_int, c.c_int, c.c_int,
                   c.POINTER(_PicSrc))
PICS_N = 7      # uit_pics_stats' counts


class Engine:
    """One engine (`uit_t`), with the methods the MicroPython face's
    `moy_uitree.Engine` has, name for name: the front end
    (runtime/uitree/uitree_c.py) drives either."""

    def __init__(self):
        from runtime.moy_ui_face import moy_ui_sink_t
        self._L = L = lib()
        if not getattr(L, "_uit_sink", False):
            L.moy_ui_sink_row.argtypes = [c.POINTER(moy_ui_sink_t), c.c_uint32, c.c_int]
            L.moy_ui_sink_row.restype = c.c_int
            L._uit_sink = True
        self._Sink = moy_ui_sink_t
        self._e = L.uit_new()
        self._ev = (c.c_int32 * 3)()
        self._buf = c.create_string_buffer(512)
        self._lent = None
        self._node = None
        self._pn = None
        self._draw = self._cb = self._raised = None
        self._pic = self._pcb = None

    def __del__(self):
        e, self._e = getattr(self, "_e", None), None
        if e:
            self._L.uit_free(e)

    free = __del__

    def close(self):
        self._L.uit_close(self._e)

    def error(self):
        return self._L.uit_error(self._e).decode("utf-8", "replace")

    def error_code(self):
        return self._L.uit_error_code(self._e).decode("ascii")

    def error_fix(self):
        return self._L.uit_error_fix(self._e).decode("utf-8")

    def error_node(self):
        return self._L.uit_error_node(self._e)

    def state(self, name, ty, values):
        return self._L.uit_state(self._e, b(name), ty, values, len(values) if values else 0)

    def model(self, slot, names, types, key):
        return self._L.uit_model(self._e, slot, names, len(names), types, len(types), key)

    def field_enum(self, slot, f, values):
        return self._L.uit_field_enum(self._e, slot, f, values, len(values))

    def row_of(self, slot, model):
        return self._L.uit_row_of(self._e, slot, model)

    def action_row(self, a, slot):
        return self._L.uit_action_row(self._e, a, slot)

    def action_chars(self, a, chars):
        return self._L.uit_action_chars(self._e, a, b(chars))

    def action(self, name, label, hint, when, off, flags, letters, icon):
        return self._L.uit_action(self._e, b(name), b(label), b(hint), b(when) if when else None,
                                  off, flags, b(letters), b(icon))

    def letter(self, ch):
        return self._L.uit_letter(self._e, ch)

    def role_keys(self, pad, key):
        return self._L.uit_role_keys(self._e, pad, key)

    def labels(self, name, keys, words):
        return self._L.uit_labels(self._e, b(name), keys, len(keys), words, len(words))

    def derive(self, slot, src, text):
        return self._L.uit_derive(self._e, slot, b(src), text)

    def derive_settle(self):
        return self._L.uit_derive_settle(self._e)

    def derive_reads(self, slot):
        out = (c.c_int16 * 32)()
        n = self._L.uit_derive_reads(self._e, slot, out, 32)
        return tuple(out[:min(n, 32)]) if n > 0 else ()

    def expr(self, src, cond):
        return self._L.uit_expr(self._e, b(src), cond)

    def expr_holds(self, x):
        return self._L.uit_expr_holds(self._e, x)

    def action_holds(self, a):
        return self._L.uit_action_holds(self._e, a)

    def expr_text(self, x):
        n = c.c_size_t()
        p = self._L.uit_expr_text(self._e, x, c.byref(n))
        return c.string_at(p, n.value).decode("utf-8")

    def focused(self):
        n = self._L.uit_focused(self._e, self._buf, 512)
        return self._buf.value.decode("utf-8") if n else ""

    def draft(self, key):
        n = c.c_size_t()
        p = self._L.uit_draft(self._e, b(key), c.byref(n))
        return c.string_at(p, n.value).decode("utf-8") if p else None

    def leave(self):
        return self._L.uit_leave(self._e)

    def stop(self, i):
        """The last frame's stop `i`: (kind, id), None past the last."""
        k = self._L.uit_stop(self._e, i, self._buf, 512)
        return None if k < 0 else (k, self._buf.value.decode("utf-8"))

    def run(self, what, node):
        return self._L.uit_run(self._e, what, node)

    def running(self):
        return self._L.uit_running(self._e)

    def write(self, slot):
        return self._L.uit_write(self._e, slot)

    def read(self, slot):
        return self._L.uit_read(self._e, slot)

    def command(self, op, name):
        return self._L.uit_command(self._e, op, b(name))

    def set_int(self, slot, v):
        return self._L.uit_set_int(self._e, slot, v)

    def set_num(self, slot, v):
        return self._L.uit_set_num(self._e, slot, v)

    def set_absent(self, slot):
        return self._L.uit_set_absent(self._e, slot)

    def set_text(self, slot, v):
        raw = b(v)
        return self._L.uit_set_text(self._e, slot, raw, len(raw))

    def set_model(self, slot, n, raw):
        return self._L.uit_set_model(self._e, slot, n, raw, len(raw))

    def get_int(self, slot):
        return self._L.uit_get_int(self._e, slot)

    def get_text(self, slot):
        n = c.c_size_t()
        p = self._L.uit_get_text(self._e, slot, c.byref(n))
        return c.string_at(p, n.value).decode("utf-8") if p else ""

    def get_cell(self, slot, row, f):
        p = self._L.uit_get_cell(self._e, slot, row, f)
        return p.decode("utf-8") if p is not None else None

    def build_begin(self, page_id):
        self._L.uit_build_begin(self._e, b(page_id))

    def node(self, kind, key, parent):
        return self._L.uit_node(self._e, kind, b(key), parent)

    def prop(self, node, name, src, rep):
        return self._L.uit_prop(self._e, node, b(name), b(src), b(rep) if rep is not None else None)

    def node_action(self, node, a):
        return self._L.uit_node_action(self._e, node, a)

    def build_end(self):
        return self._L.uit_build_end(self._e)

    def open(self):
        self._L.uit_open(self._e)

    def want_focus(self, key):
        return self._L.uit_want_focus(self._e, b(key) if key is not None else None)

    def focus_missed(self):
        return self._L.uit_focus_missed(self._e)

    def live(self, units):
        """The units shown (uit_live): `units` the int16 nodes bound to
        them; a refusal is (answer, node)."""
        if self._node is None:
            self._node = c.c_int(-1)
            self._node_at = c.byref(self._node)     # made once: a frame allocates nothing
        r = self._L.uit_live(self._e, units, len(units) // 2, self._node_at)
        return r if r >= 0 else (r, self._node.value)

    def frame(self, ctx, cv, look, x, y, w, h, flags, fs, inp):
        L = self._L
        buf = (c.c_char * len(ctx)).from_buffer(ctx)
        p = L.moy_ui_api_ctx(c.addressof(buf), len(ctx))
        hd, queue = cv._ui
        if queue[0] > 4:
            cv.flush_batch()
        sink = self._Sink()
        L.moy_ui_sink_row(c.byref(sink), int(hd), 0 if look is None else int(look))
        r = L.uit_frame(self._e, p, c.byref(sink), x, y, w, h, flags, fs, inp)
        del buf
        if self._raised is not None:
            x, self._raised = self._raised, None
            raise x
        return r

    def set_unit(self, unit):
        self._L.uit_set_unit(self._e, int(unit or 0))

    def set_scale(self, scale):
        self._L.uit_set_scale(self._e, int(scale))

    def set_app(self, app):
        self._L.uit_set_app(self._e, 1 if app else 0)

    def panes_set(self, du, pane_cur, mouse, clock):
        self._L.uit_panes_set(self._e, du, b(pane_cur or ""), 1 if mouse else 0, clock & 0xffffffff)

    _PANES = 2048       # the words of the panes' answers read at most

    def panes(self):
        """The last pass's panes (uit_panes), as a list of ints."""
        if self._pn is None:
            self._pn = (c.c_int32 * self._PANES)()
        n = self._L.uit_panes(self._e, self._pn, self._PANES)
        return self._pn[:n]

    def splits(self, ctx, cv, look, flags):
        """The last pass's dividers drawn into the pass open on `ctx`
        (uit_splits): its UIT_SP_* words."""
        L = self._L
        buf = (c.c_char * len(ctx)).from_buffer(ctx)
        p = L.moy_ui_api_ctx(c.addressof(buf), len(ctx))
        hd, queue = cv._ui
        if queue[0] > 4:
            cv.flush_batch()
        sink = self._Sink()
        L.moy_ui_sink_row(c.byref(sink), int(hd), 0 if look is None else int(look))
        out = (c.c_int32 * 9)()
        L.uit_splits(self._e, p, c.byref(sink), flags, out)
        del buf
        return list(out)

    def split_held(self):
        out = (c.c_int32 * 9)()
        self._L.uit_split_held(self._e, out)
        return list(out)

    def pane_ask(self, node, what, arg):
        return self._L.uit_pane_ask(self._e, node, what, arg)

    def absent(self, slot):
        return bool(self._L.uit_absent(self._e, slot))

    def still(self, ctx, x, y, w, h, flags, fs, inp):
        L = self._L
        buf = (c.c_char * len(ctx)).from_buffer(ctx)
        p = L.moy_ui_api_ctx(c.addressof(buf), len(ctx))
        r = L.uit_still(self._e, p, x, y, w, h, flags, fs, inp)
        del buf
        return bool(r)

    def on_draw(self, fn):
        """A canvas's draw, `fn(node, model, row, x, y, w, h)` (model and
        row -1 but in a rows' body), called inside the frame;
        what it raises is raised by the frame's call."""
        self._draw = fn
        self._cb = None if fn is None else _DRAW(self._tramp)
        self._L.uit_on_draw(self._e, self._cb, None)

    def _tramp(self, _ud, node, model, row, x, y, w, h):
        if self._raised is None:
            try:
                self._draw(node, model, row, x, y, w, h)
            except BaseException as e:      # noqa: B036 -- ctypes would print and drop it
                self._raised = e

    def on_pic(self, fn):
        """A card's or a picture's image, `fn(node, pic, r)` (uit_on_pic):
        r None asks whether it holds the picture (0, else its gen), else r is the card's tile,
        its clip and whether it is focused (moy_uitree.h); what it raises is
        raised by the frame's call."""
        self._pic = fn
        self._pcb = None if fn is None else _PIC(self._pic_tramp)
        self._L.uit_on_pic(self._e, self._pcb, None)

    def _pic_tramp(self, _ud, node, pic, n, r):
        if self._raised is not None:
            return 0
        try:
            got = self._pic(node, c.string_at(pic, n).decode("utf-8"), r if r else None)
            return int(got) if got else 0
        except BaseException as e:      # noqa: B036 -- ctypes would print and drop it
            self._raised = e
            return 0

    def pics_moved(self):
        self._L.uit_pics_moved(self._e)

    def pics_on(self, fn, budget):
        """The picture body as the store's pictures (uit_pics_on), `budget` bytes: `fn(pic, w, h,
        lend)` finds picture `pic`'s source and answers (form, data, w, h, clear) -- data a buffer,
        or for UIT_PIC_NONE why -- or None (none). What it raises is raised by the call that asked."""
        self._src = fn
        self._scb = _SRC(self._src_tramp)
        self._src_keep = None
        return self._L.uit_pics_on(self._e, self._scb, None, int(budget))

    def _src_tramp(self, _ud, pic, n, w, h, lend, out):
        if self._raised is not None:
            return
        try:
            got = self._src(c.string_at(pic, n).decode("utf-8"), w, h, lend)
        except BaseException as e:      # noqa: B036 -- ctypes would print and drop it
            self._raised = e
            return
        o = out.contents
        if not got:
            o.form = 0
            return
        form, data, gw, gh, clear = got
        o.form, o.w, o.h, o.clear = form, gw, gh, 1 if clear else 0
        if form == 0 or data is None:
            o.why = (data or "none").encode()[:61]
            return
        if isinstance(data, str):
            data = data.encode()
        n = len(data) * getattr(data, "itemsize", 1)
        try:
            buf = (c.c_char * n).from_buffer(data)
        except TypeError:
            buf = (c.c_char * n).from_buffer_copy(data)
        self._src_keep = (data, buf)        # alive while the body copies it
        o.p, o.n = c.addressof(buf), n

    def _raise(self):
        if self._raised is not None:
            x, self._raised = self._raised, None
            raise x

    def pics_card(self, node, pic, r):
        """What the body does for a card's picture (uit_pics_card), for an on_pic function that
        hands it on: `r` as the on_pic function was handed it."""
        p = b(pic)
        got = self._L.uit_pics_card(self._e, int(node), p, len(p), r)
        return got

    def pics_budget(self, budget):
        self._L.uit_pics_budget(self._e, int(budget))

    def pics_lender(self, gen):
        self._L.uit_pics_lender(self._e, int(gen) & 0xffffffff)

    def pics_owed(self):
        return bool(self._L.uit_pics_owed(self._e))

    def pics_step(self):
        r = self._L.uit_pics_step(self._e)
        self._src_keep = None
        self._raise()
        return bool(r)

    def pics_changed(self, pic):
        p = b(pic)
        return bool(self._L.uit_pics_changed(self._e, p, len(p)))

    def pics_ask(self, pic, w, h):
        p = b(pic)
        r = self._L.uit_pics_ask(self._e, p, len(p), int(w), int(h))
        self._raise()
        return bool(r)

    def pics_held(self, pic, w, h):
        """(its pixels' w, h, the bytes it counts, its first pixel) where the body holds `pic` at
        w x h, else None."""
        p, out = b(pic), (c.c_int32 * 4)()
        return tuple(out) if self._L.uit_pics_held(self._e, p, len(p), int(w), int(h), out) else None

    def pics_sizes(self):
        out = (c.c_int32 * 128)()
        n = self._L.uit_pics_sizes(self._e, out, 64)
        return [(out[2 * i], out[2 * i + 1]) for i in range(n)]

    def pics_stats(self):
        out = (c.c_int32 * PICS_N)()
        self._L.uit_pics_stats(self._e, out)
        return tuple(out)

    def draw_clip(self, out):
        """Inside a canvas's draw, what shows of its rect into `out`, an
        array('i') of 4, where it is a table's part (uit_draw_clip)."""
        return bool(self._L.uit_draw_clip(self._e, _addr(out, 4)))

    def carousel(self, out):
        """The page's carousel as the last frame drew it (uit_carousel)
        into `out`, an array('i') of 20: whether one drew."""
        return bool(self._L.uit_carousel(self._e, _addr(out, 20)))

    def carousel_tile(self, row, out):
        """Row `row`'s tile into `out`, an array('i') of 4
        (uit_carousel_tile): whether it shows."""
        return bool(self._L.uit_carousel_tile(self._e, row, _addr(out, 4)))

    def carousel_at(self, x, y):
        """The row whose tile holds (x, y), -1 none (uit_carousel_at)."""
        return self._L.uit_carousel_at(self._e, x, y)

    def carousel_geom(self, band, fs, desk, out):
        """The geometry the page's carousel lays out in `band` (an
        array('i') of 4) into `out` (of 10), outside a frame
        (uit_carousel_geom): whether the page has one."""
        return bool(self._L.uit_carousel_geom(self._e, _addr(band, 4), fs, 1 if desk else 0,
                                              _addr(out, 10)))

    def cells(self, out):
        """The page's shelf or icons as the last frame drew them (uit_cells)
        into `out`, an array('i') of 25: whether they drew."""
        return bool(self._L.uit_cells(self._e, _addr(out, 25)))

    def cells_tile(self, i, out):
        """Card `i`'s box there into `out`, an array('i') of 4
        (uit_cells_tile): whether it shows."""
        return bool(self._L.uit_cells_tile(self._e, i, _addr(out, 4)))

    def cells_at(self, x, y):
        """The card whose box or title holds (x, y), -1 none (uit_cells_at)."""
        return self._L.uit_cells_at(self._e, x, y)

    def cells_geom(self, band, fs, desk, out):
        """The geometry the page's shelf or icons lay out in `band` (an
        array('i') of 4) into `out`, an array('i') of 16 (uit_cells_geom):
        whether the page has them."""
        return bool(self._L.uit_cells_geom(self._e, _addr(band, 4), fs, 1 if desk else 0,
                                           _addr(out, 16)))

    def carousel_desk(self, band, fs, keys, sets, out):
        """The desk home's geometry in content rect `band` (an array('i')
        of 4) into `out`, an array('i') of 25 (uit_carousel_desk), the
        details pane keeping room for `sets`, a tuple of button sets, each
        a tuple of (label, kind) pairs. ValueError for a set it cannot
        take."""
        btns = [b for st in sets for b in st]
        counts = (c.c_int32 * max(1, len(sets)))(*[len(st) for st in sets])
        labels = (c.c_char_p * max(1, len(btns)))(*[b[0].encode() for b in btns])
        kinds = (c.c_char_p * max(1, len(btns)))(*[b[1].encode() for b in btns])
        if any(len(b) != 2 for b in btns) or self._L.uit_carousel_desk(
                _addr(band, 4), fs, 1 if keys else 0, len(sets), counts, labels, kinds,
                _addr(out, 25)) < 0:
            raise ValueError("carousel_desk: a button set it cannot take")

    def next(self):
        """The next event: (kind, a, b, c, text), or None."""
        k = self._L.uit_next(self._e, self._ev, self._buf, 512)
        if k == EV_NONE:
            return None
        ev = self._ev
        return k, ev[0], ev[1], ev[2], self._buf.value.decode("utf-8", "replace")

    def trace_next(self):
        if self._L.uit_trace_next(self._e, self._buf, 512) < 0:
            return None
        return self._buf.value.decode("utf-8", "replace")

    def can(self, a, row):
        return self._L.uit_can(self._e, a, row)

    def dialog(self):
        return self._L.uit_dialog(self._e)

    def back_dialog(self):
        """Back on a shown dialog: (its first button's action, its key), or -1."""
        a = self._L.uit_back_dialog(self._e, self._buf, 512)
        return a if a < 0 else (a, self._buf.value.decode("utf-8"))

    def back_popover(self):
        """Back on a shown popover: (its close= action, its key), -1 where it
        names none, -2 where none shows."""
        a = self._L.uit_back_popover(self._e, self._buf, 512)
        return a if a < 0 else (a, self._buf.value.decode("utf-8"))

    def back_closer(self):
        """Back on a shown closer row (close=): (its action, its key), -1
        where its action is off, -2 where none shows."""
        a = self._L.uit_back_closer(self._e, self._buf, 512)
        return a if a < 0 else (a, self._buf.value.decode("utf-8"))

    def unfocused(self):
        return self._L.uit_unfocused(self._e)

    def editing(self):
        return self._L.uit_editing(self._e)

    def set_placed(self, on):
        self._L.uit_set_placed(self._e, 1 if on else 0)

    def ground(self, x, y, w, h):
        self._L.uit_set_ground(self._e, x, y, w, h)

    def band_extra(self, text):
        b = text.encode()
        self._L.uit_set_band_extra(self._e, b, len(b))

    def place(self, x, y, w, h, flags, fs):
        return self._L.uit_place(self._e, x, y, w, h, flags, fs)

    def rect(self, key):
        """Where node `key` was placed last, (x, y, w, h), else None."""
        out = (c.c_int32 * 4)()
        return tuple(out) if self._L.uit_rect(self._e, b(key), out) else None

    def take_focused(self):
        return self._L.uit_take_focused(self._e)

    def anchor(self, name, x, y, w, h):
        self._L.uit_anchor(self._e, b(name), x, y, w, h)

    def cond_of(self, node, name):
        """Node `node`'s condition `name` now: 1, 0, or -1 where it has none."""
        return self._L.uit_cond_of(self._e, node, b(name))

    _LENT = 32          # the cells of a lent row read at most

    def lent(self, site):
        """The row lent to `site`: [(kind, node, value index, flags, action,
        key, value, label, icon)] a cell, None where none is lent, a
        negative answer a refusal."""
        if self._lent is None:
            self._lent = ((c.c_int32 * (5 * self._LENT))(), c.create_string_buffer(4096))
        cells, text = self._lent
        n = self._L.uit_lent(self._e, b(site), cells, self._LENT, text, 4096)
        if n < 0:
            return None if n == -1 else n
        words = text.raw.split(b"\0")
        return [tuple(cells[5 * i:5 * i + 5]) + tuple(w.decode("utf-8") for w in words[4 * i:4 * i + 4])
                for i in range(n)]

    def lent_place(self, cells, x0, w, h, fs, pad):
        """The lent row's layout (uit_lent_place): `cells` (kind, flags,
        width named) each; (density, [(x, w, labelled)], hairlines' x, need)."""
        n = len(cells)
        io = (c.c_int32 * (6 * n + 1))()
        for i, (k, f, named) in enumerate(cells):
            io[6 * i:6 * i + 3] = [k, f, named]
        hair = (c.c_int32 * (n + 1))()
        nh, need = c.c_int(0), (c.c_int32 * 1)()
        d = self._L.uit_lent_place(io, n, x0, w, h, fs, pad, hair, c.byref(nh), need)
        return d, [tuple(io[6 * i + 3:6 * i + 6]) for i in range(n)], list(hair[:nh.value]), need[0]

    def popover(self):
        if not self._L.uit_popover(self._e, self._buf, 512):
            return None
        return self._buf.value.decode("utf-8")

    def row_stop(self, cur, key):
        if not self._L.uit_row_stop(self._e, b(cur), b(key), self._buf, 512):
            return None
        return self._buf.value.decode("utf-8")

    def page_rects(self):
        r = (c.c_int32 * 8)()
        foot = self._L.uit_page_rects(self._e, r)
        return tuple(r[:4]), tuple(r[4:]) if foot else None

    def band(self):
        r = (c.c_int32 * 4)()
        return tuple(r) if self._L.uit_band(self._e, r) else None

    def stop_over(self, i):
        return self._L.uit_stop_over(self._e, i) == 1

    def gens(self):
        g = (c.c_int32 * 16)()
        n = self._L.uit_gens(self._e, g, 16)
        return tuple(g[:min(n, 16)])

    def hints(self):
        n = self._L.uit_hints(self._e, None, 0)
        buf = c.create_string_buffer(n + 1)
        self._L.uit_hints(self._e, buf, n)
        return buf.raw[:n].decode("utf-8")

    def fits_on(self, on):
        self._L.uit_fits_on(self._e, 1 if on else 0)

    def fits(self):
        n = self._L.uit_fits(self._e, None, 0)
        buf = c.create_string_buffer(n + 1)
        self._L.uit_fits(self._e, buf, n)
        return buf.raw[:n].decode("utf-8", "replace")

    def dump(self):
        n = self._L.uit_dump(self._e, None, 0)
        buf = c.create_string_buffer(n + 1)
        self._L.uit_dump(self._e, buf, n + 1)
        return buf.value.decode("utf-8")

    def stats(self):
        out = (c.c_int32 * 8)()
        self._L.uit_stats(self._e, out)
        return tuple(out)

    def save(self, variant, source, front):
        """The store as a compiled page (uit_save): bytes, or an int below 0."""
        n = self._L.uit_save(self._e, None, 0, b(variant), source, front, len(front))
        if n < 0:
            return n
        buf = c.create_string_buffer(n)
        self._L.uit_save(self._e, buf, n, b(variant), source, front, len(front))
        return buf.raw

    def load(self, blob, page_id, variant):
        return self._L.uit_load(self._e, blob, len(blob), b(page_id), b(variant))
