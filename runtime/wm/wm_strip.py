"""A window's title strip drawn and placed from the strip page
(`wm_strip_ui`): `draw` is a frame of the page onto the strip of a frame the
window manager drew, `buttons` the strip's buttons as the window
manager's tap resolution reads them, `fire` a button's action run as the
page runs it. One page serves every window: what a window shows is written
into its states before each draw, a write that changes nothing marking
nothing.

`stamp` is the window manager's draw of a strip: the engine draws the
strip (its plate and the page) into a layer kept for what it shows, and
every frame that strip is on the glass -- a drag's above all -- stamps the
layer at the window's place, inside the canvas's clip, with no page work
and nothing allocated. `CAP` layers are kept, the least recently stamped
drawn over first; each is as wide as the canvas, so a strip of any window
draws into one already made (a layer costs an allocation and a canvas's
construction, the most of a strip's first render on a board). They are
the memory ledger's caches (`moy_mem.STRIP`), kept for the console's life
(`reset`): the ledger may drop one, which is then made again where it
is stamped next, and where it refuses one the strip draws straight onto
the canvas."""

import moy_mem as _mem
import uitree as S
import wm_strip_ui
from shell_layout import SCREENS as _SCREENS

_PAD = wm_strip_ui.PAD
GAP = wm_strip_ui.GAP

s = wm_strip_ui.s
_PAGE = [None]
_DIRTY = [False]                # a state written since the page's store last took the writes
_D = [None]
_AT = [0, 0, 0, 0]              # the page's area: the strip's size at 0, 0
NAMES = ("back", "min", "max", "close")
_SCR = [None, None, None]       # the `scr` rows, the screens' rows they were made from, and the rows last written
_SCR_KEYS = tuple(str(k) for k in range(16))
SCREEN_NAMES = tuple("screen" + k for k in _SCR_KEYS)    # their buttons, as `buttons` names them


def _scr(full):
    """The `scr` rows a full-screen row shows (`shell_layout.SCREENS`'s),
    none on a framed window's strip; kept while that tuple stands."""
    rows = _SCREENS[0] if full else ()
    c = _SCR
    if c[1] is not rows:
        c[0] = [{"k": _SCR_KEYS[k], "icon": rows[k][0], "on": rows[k][1]}
                for k in range(min(len(rows), len(_SCR_KEYS)))]
        c[1] = rows
    return c[0]


def _page():
    p = _PAGE[0]
    if p is None:
        import uitree_editor
        p = _PAGE[0] = uitree_editor.page(wm_strip_ui.strip, None, None)
        forget()
    return p


def forget():
    """The next draw writes every state again (a new page, a new console)."""
    _DIRTY[0] = True
    _SCR[2] = None


def _put(nm, v):
    if s._v[nm] != v:
        s._v[nm] = v
        s._ver[nm] += 1
        _DIRTY[0] = True


def _states(title, icon, tone, back, unit, inset, full=False, way=False):
    page = _page()
    page._bind()
    _put("title", title)
    _put("titled", bool(title))
    _put("way", way)
    _put("icon", icon)
    _put("tone", tone)
    _put("back_on", back)
    _put("max_icon", "restore" if full else "maximize")
    scr = _scr(full and not way)
    if _SCR[2] is not scr:
        _SCR[2] = scr
        s._v["scr"] = S._check(s._t["scr"], scr, "s.scr")
        s._ver["scr"] += 1
        _DIRTY[0] = True
    _put("screens_on", bool(scr))
    _put("pad", max(_PAD, -(-inset // unit)))     # at 1x: the inset's, where that is more
    if _DIRTY[0]:
        _DIRTY[0] = False
        pushed = getattr(page, "committed", None)
        if pushed is not None:
            pushed()            # the C engine's store takes the writes
    return page


def _place(rect, unit, title, icon, tone, back, inset, full=False, way=False):
    page = _states(title, icon, tone, back, unit, inset, full, way)
    page.unit = page.scale = unit
    page.bar = full
    _AT[2] = rect[2]
    _AT[3] = rect[3]
    page.place(_AT, desk=True)
    return page


def buttons(rect, unit, title, icon, tone, back, inset, out, full=False, way=False):
    """The strip at `rect`'s buttons into `out` (cleared), left to right:
    [(name, rect, right)] on the canvas the strip lies on, `right` False
    for the back chevron alone; on a full-screen row the screens'
    indicator's icons before minimise, `screen0` and on (`SCREEN_NAMES`).
    `inset`: the columns at each end the frame's corners take, which the
    strip's pad keeps clear. `full`: a full-screen window's row; `way`: the
    chevron alone."""
    page = _place(rect, unit, title, icon, tone, back, inset, full, way)
    del out[:]
    x, y = rect[0], rect[1]
    for name in NAMES:
        if name == "min":
            for k in range(len(s._v["scr"])):
                r = page.rect_of(_SCR_KEYS[k] + "/screen")
                if r is not None:
                    out.append((SCREEN_NAMES[k], (x + r[0], y + r[1], r[2], r[3]), True))
        r = page.rect_of(name)
        if r is not None and (name == "back" and back or name != "back" and not way):
            out.append((name, (x + r[0], y + r[1], r[2], r[3]), name != "back"))
    return out


def head(rect, unit, title, icon, tone, back, inset, full=False):
    """The icon and title's cell on the canvas the strip lies on (`full`:
    a full-screen window's row)."""
    page = _place(rect, unit, title, icon, tone, back, inset, full)
    r = page.rect_of("head")
    return None if r is None else (rect[0] + r[0], rect[1] + r[1], r[2], r[3])


def fire(name):
    """Strip button `name`'s action, run as the page runs it."""
    page = _page()
    page._bind()
    page.run_action(page.actions[name], (), "the window's strip")


class _NoDamage:
    """The strip is drawn again when the window's chrome signature moves
    (`WindowChrome._win_chrome`), never because the page asked."""

    def all(self):
        pass

    def add(self, *a):
        pass


CAP = 4
_KEYS = [[None] * 13 for _ in range(CAP)]     # what each kept layer shows
_LAYS = [None] * CAP
_USED = [0] * CAP
_TICK = [0]
_WIN = [0, 0, 0, 0]
_STAMPS = [None, False]         # the canvas last stamped onto, and whether it takes a clipped stamp


def _hit(k, cv, w, h, title_h, title, focused, btns, fs, unit, icon, tone, back, look):
    return (k[0] is cv and k[1] == w and k[2] == h and k[3] == title_h and k[4] == title
            and k[5] == focused and k[6] == btns and k[7] == fs and k[8] == unit and k[9] == icon
            and k[10] == tone and k[11] == back and k[12] == look)


def stamp(cv, th, x, y, w, h, title_h, title, focused, btns, fs, unit, icon, tone, back, look, inset):
    """Window (x, y, w, h)'s strip onto `cv`, whose frame the caller drew
    (`ui_draw.frame`, `btns` its word): the strip's layer, made by the
    engine where none kept shows this, stamped at (x + 1, y + 1) inside
    `cv`'s clip, `inset` columns at each end left to the frame (a depth's
    rounded corners, which the strip's pad keeps its items out of). `look` is the look's generation. A canvas with no
    clipped stamp (`blit_strip_rect`: the web's recording layer) has the
    page drawn straight onto it."""
    if _STAMPS[0] is not cv:
        _STAMPS[0], _STAMPS[1] = cv, hasattr(cv, "blit_strip_rect") and hasattr(cv, "_clip_x0")
    if not _STAMPS[1]:
        _WIN[0], _WIN[1], _WIN[2], _WIN[3] = x + 1, y + 1, w - 2, title_h
        draw(cv, th, _WIN, unit, title, icon, tone, back, inset)
        return
    _TICK[0] += 1
    i = -1
    for j in range(CAP):
        if _hit(_KEYS[j], cv, w, h, title_h, title, focused, btns, fs, unit, icon, tone, back, look):
            i = j
            break
    if i < 0 or not _LAYS[i].live:          # (a kept one the ledger dropped is drawn again)
        if i < 0:
            i = 0
            for j in range(1, CAP):
                if _USED[j] < _USED[i]:
                    i = j
        if not _render(i, cv, th, w, h, title_h, title, focused, btns, fs, unit, icon, tone, back, look,
                       inset):
            _WIN[0], _WIN[1], _WIN[2], _WIN[3] = x + 1, y + 1, w - 2, title_h
            draw(cv, th, _WIN, unit, title, icon, tone, back, inset)
            return
    _USED[i] = _TICK[0]
    lay = _LAYS[i]
    ox, oy = cv._ox, cv._oy
    x0, y0 = cv._clip_x0 - ox, cv._clip_y0 - oy
    x1, y1 = cv._clip_x1 - ox, cv._clip_y1 - oy
    sx0, sx1 = x + 1 + inset, x + w - 1 - inset
    if sx0 > x0:
        x0 = sx0
    if sx1 < x1:
        x1 = sx1
    if y + 1 > y0:
        y0 = y + 1
    if y + 1 + title_h < y1:
        y1 = y + 1 + title_h
    if x1 > x0 and y1 > y0:
        cv.blit_strip_rect(lay, x + 1, y + 1, x0, y0, x1 - x0, y1 - y0)


def _render(i, cv, th, w, h, title_h, title, focused, btns, fs, unit, icon, tone, back, look, inset):
    """The strip drawn into kept layer `i`, made where it has none of this
    size and canvas or the ledger dropped it: False where the ledger
    refuses one."""
    lay = _LAYS[i]
    if lay is None or not lay.live or lay.w < w - 2 or lay.h != title_h or _KEYS[i][0] is not cv:
        release(i)
        lay = cv.new_cache(max(w - 2, cv.w), title_h, _mem.STRIP)
        if not lay.live:
            return False
        _LAYS[i] = lay
    D = _D[0]
    if D is None:
        import ui_draw as D
        _D[0] = D
    _WIN[0], _WIN[1], _WIN[2], _WIN[3] = -1, -1, w, h
    D.frame(lay, th, _WIN, title_h, title, focused, btns, fs)
    draw(lay, th, (0, 0, w - 2, title_h), unit, title, icon, tone, back, inset)
    k = _KEYS[i]
    k[0], k[1], k[2], k[3], k[4], k[5], k[6], k[7] = cv, w, h, title_h, title, focused, btns, fs
    k[8], k[9], k[10], k[11], k[12] = unit, icon, tone, back, look
    return True


def release(i=None):
    """Kept layer `i` given back (every one where None): a layer is off
    the gc heap on a board and nothing collects it."""
    for j in (range(CAP) if i is None else (i,)):
        lay = _LAYS[j]
        _LAYS[j] = None
        _KEYS[j][0] = None
        rel = getattr(lay, "release", None)
        if rel is not None:
            rel()


def reset():
    """Everything the strip keeps of a console given back: its layers, the
    canvas it last stamped onto and its page (a new
    console, a console whose windows all went)."""
    release()
    _STAMPS[0] = None
    _PAGE[0] = None


def draw(cv, th, rect, unit, title, icon, tone, back, inset, full=False, way=False):
    """A frame of the strip page onto `cv` at `rect` (the strip of a frame
    drawn bare, or a full-screen window's row: `full`, its maximise drawn
    as restore), the toolkit's target the host's frame set given back."""
    page = _states(title, icon, tone, back, unit, inset, full, way)
    if page._damage is None:
        page._damage = _NoDamage()
    D = _D[0]
    if D is None:
        import ui_draw as D
        _D[0] = D
    t = D.UI_TARGET
    a, b, c, d = t[0], t[1], t[2], t[3]
    try:
        D.passive_frame(cv, th, rect, True)
        page.unit = page.scale = unit
        page.bar = full         # a full-screen row stands where the bar does: its icons the bar's
        page.bare = True
        page.band = False
        page.paint(0, cv, th, rect, True)
    finally:
        t[0], t[1], t[2], t[3] = a, b, c, d
    return page
