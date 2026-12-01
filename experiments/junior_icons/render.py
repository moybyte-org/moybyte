"""Renders Editor Junior's tiles: the pictures it draws today (`before`), and
the redesigned families of icons.py drawn into the real Junior, on the host
workstation the tests build (tests/test_junior.py's fixture), a page at a
time, dark and light, per input.

    .venv/bin/python experiments/junior_icons/render.py OUT

The redesign enters by replacing Junior's picture methods on the class for
the run (`install`); nothing in runtime/ changes. Which face a button
trigger wears is the rule a build would use: the touch pad's when it shows,
else the hint input's (`ui_draw.hint_kind`)."""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools"), os.path.join(ROOT, "tests")]

from runtime import host_app            # noqa: E402
from runtime import junior as J         # noqa: E402
from runtime import junior_rules as R   # noqa: E402
from runtime import junior_kinds as K   # noqa: E402
import ui_draw as _ui                   # noqa: E402
import pngwrite                         # noqa: E402
import pixel_goldens                    # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import icons as I                       # noqa: E402

DT = 1 / 30
FAMILY = ["chunky"]
ORIG = {}

TRIGGERS = ("press:a", "press:b", "held:lr", "held:left", "held:right", "held:up", "held:down",
            "press:up", "press:down", "bump:coin", "touch:coin", "always", "start")
ACTS = R.ACTION_ORDER
INPUTS = ("touch", "pad", "keys", "tdeck")


# -- drawing the new pictures --------------------------------------------------------

def face_input(j):
    """The input a button trigger's face shows: the input in use
    (`ui_draw.input_kind`), the one the touch pad shows and hides by
    (`TouchPad.sync`), so the tile wears the control the child last used."""
    return _ui.input_kind()


def resolver(th, fill, edge, ink=None):
    roles = {"E": edge, "F": fill, "I": th["ink"] if ink is None else ink, "D": th["ink_dim"],
             "P": th["surface_alt"], "PE": th["border"], "PI": th["ink"],
             "H": th.get("accent", th["value"])}
    return lambda c: roles[c] if isinstance(c, str) else c


def draw_ops(j, cv, ops, x, y, px, resolve):
    """Ops of icons.build drawn with their 48-unit square at (x, y), `px`
    pixels a side: a grid by `spr` at its whole scale, a cart sprite by
    `sspr` (Junior's `_sprite`)."""
    for op in ops:
        if op[0] == "img":
            g = op[1]
            n = len(g)
            s = max(1, px // n)
            img, runs = I.sprite_of(g, n, resolve)
            cv.spr(img, x, y, s)
            for i, jj, ln, ink in runs:
                cv.rect(x + i * s, y + jj * s, ln * s, s, ink)
        else:
            _k, tag, ux, uy, s = op
            j._sprite(cv, tag, x + ux * px // 48, y + uy * px // 48, max(1, s * px // 48))


def icon(j, cv, name, r, fill, edge, ink=None, px=48, ctx=None):
    th = j.ws.theme_colors
    c = {"input": face_input(j), "me": me_of(j)}
    if ctx:
        c.update(ctx)
    ops = I.build(FAMILY[0] if px >= 48 else "chunky", name, c)
    draw_ops(j, cv, ops, r[0] + (r[2] - px) // 2, r[1] + (r[3] - px) // 2, px,
             resolver(th, fill, edge, ink))


def me_of(j):
    try:
        pg = j._page()
    except Exception:
        pg = R.LEVEL
    return pg if pg else K.HERO


def _when(self, cv, th, key, r, u, words=True):
    e = self._tile(cv, th, R.WHEN, r, u)
    f, _e = self.tint(R.WHEN)
    icon(self, cv, key, r, f, e)
    if words:
        self._word(cv, th, r, J.trigger_word(key), u)


def _act(self, cv, th, a, b, r, u, words=True):
    e = self._tile(cv, th, R.ACTIONS[a][0], r, u)
    f, _e = self.tint(R.ACTIONS[a][0])
    x, y, w, h = r
    n = R.number_of(b) if b is not None else None
    icon(self, cv, a, (x, y - (5 if n is not None else 0), w, h), f, e)
    if n is not None:
        self._dots(cv, n, x, y + h - 9, w, e, u)
    if words:
        self._word(cv, th, r, self._action_word(a, b) if b is not None else R.ACTIONS[a][2], u)


def _dots(self, cv, n, x, y, w, ink, u):
    """`n` as pips on a plate under the picture: light pips ringed dark."""
    if not (isinstance(n, int) and 0 <= n <= 10):
        return ORIG["_dots"](self, cv, n, x, y, w, ink, u)
    if n == 0:
        cv.circb(x + w // 2, y, 4, ink)
        return
    d = 9
    per = min(n, 5)
    tw = per * d - 2
    for k in range(n):
        row, col = divmod(k, 5)
        cx = x + (w - tw) // 2 + col * d + 3
        cy = y + row * 8 - (4 if n > 5 else 0)
        cv.circ(cx, cy, 4, 0)
        cv.circ(cx, cy, 3, 7)


_PIC = {"blocks": "rules", "paint": "paint", "map": "map", "music": "tunes", "undo": "undo",
        "redo": "redo", "trash": "trash", "show": "eye"}


def pic(self, cv, name, r, ink):
    new = _PIC.get(name)
    if new is None:
        return ORIG["pic"](self, cv, name, r, ink)
    th = self.ws.theme_colors
    icon(self, cv, new, r, th["surface"], th["border"], ink=ink)


def small(self, cv, kind, r, ink, scale=2):
    th = self.ws.theme_colors
    if kind == "arrow_right" and r[2] <= 26:
        return icon(self, cv, "then", r, th["surface"], th["border"], px=24)
    if kind == "plus" and min(r[2], r[3]) >= 48:
        return icon(self, cv, "plus", r, th["surface"], th["border"])
    if kind == "map" and r[2] <= 28:
        return icon(self, cv, "map", (r[0] - 2, r[1] - 2, 28, 28), th["surface"], th["border"],
                    px=24)
    return ORIG["small"](self, cv, kind, r, ink, scale)


def tab_picture(self, kind):
    return "@" + kind


def look(self, cv, th, key, r, ground):
    if not (isinstance(key, str) and key.startswith("@")):
        return ORIG["look"](self, cv, th, key, r, ground)
    kind = key[1:]
    sh = self._project().sheet
    x, y, w, h = r
    keys = [k for k in self.drawer(kind) if k != K.SKY]
    tiles = [self.picture(k) for k in keys]
    tiles = [t for t in tiles if t is not None]

    def tile(t, tx, ty, s=2):
        ox, oy = sh.tile_origin(t)
        cv.sspr(sh, ox, oy, 8, 8, tx, ty, 8 * s, 8 * s, 0)
    cx, cy = x + w // 2, y + h // 2
    if kind == K.GROUND:
        # the hero standing on a slab of the ground's tiles
        row = (tiles * 3)[:3] if tiles else []
        for i, t in enumerate(row):
            tile(t, cx - 24 + 16 * i, cy)
        hero = self.tile_of(K.HERO)
        if hero is not None:
            tile(hero, cx - 8, cy - 16)
    elif kind == K.BACKDROP:
        # a framed picture: the sky, a backdrop tile in it
        cv.rect(cx - 30, cy - 20, 60, 40, 0)
        cv.rect(cx - 29, cy - 19, 58, 38, 4)
        cv.rect(cx - 29, cy - 19, 58, 2, 9)
        cv.rect(cx - 26, cy - 16, 52, 32, self.sky_ink())
        for i, t in enumerate(tiles[:3]):
            tile(t, cx - 24 + 16 * i, cy - 2 - 8 * (i == 1))
    else:
        for i, k in enumerate(keys[:3]):
            t = self.tile_of(k)
            if t is not None:
                tile(t, cx - 38 + 26 * i, cy - 12, 3)


def install():
    for name, cls in (("_when", J.Junior), ("_act", J.Junior), ("_dots", J.Junior),
                      ("pic", J.Junior), ("small", J.Junior), ("tab_picture", K.Kinds),
                      ("look", K.Kinds)):
        ORIG[name] = getattr(cls, name)
    J.Junior._when = _when
    J.Junior._act = _act
    J.Junior._dots = _dots
    J.Junior.pic = pic
    J.Junior.small = small
    K.Kinds.tab_picture = tab_picture
    K.Kinds.look = look


def uninstall():
    for name, cls in (("_when", J.Junior), ("_act", J.Junior), ("_dots", J.Junior),
                      ("pic", J.Junior), ("small", J.Junior), ("tab_picture", K.Kinds),
                      ("look", K.Kinds)):
        setattr(cls, name, ORIG[name])


# -- the workstation ------------------------------------------------------------------

def workstation(_out, variant="dark"):
    import tempfile
    ws = host_app.build_workstation(os.path.join(tempfile.mkdtemp(), "carts"), sys_size=(1024, 600),
                                    panel_diagonal_in=7.0, font_scale=1, windowed=True,
                                    first_variant=variant)
    ws.ach.award = lambda *a, **k: False          # no badge banner over the page
    ws.home.open_desk()
    cart = [c for c in ws.carts.all if c.get("title") == "Moy's Jump"][0]
    ws.open_in_editor(cart)
    drv = host_app.ConsoleDriver(ws)
    frames(ws, drv, 6)
    return ws, drv


def frames(ws, drv, n=4):
    for _ in range(n):
        ws.mark_dirty()
        drv.frame(DT)


def shot(ws, path):
    cv = ws.glass_canvas
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pngwrite.write_png(path, pixel_goldens.rgb565_rows(cv._buf, cv.w, cv.h), cv.w, cv.h)


def set_input(ws, inp):
    if inp == "touch":
        ws.use_inputs([("touch", "touch"), ("ble", "keys")])
    else:
        ws.use_inputs([("local", inp)])
        _ui.hint_kind(inp)


def jump_on_a(ws):
    """The owner's change: the starter's jump rule is "when A"."""
    j = ws.editor_desk.junior_view()
    prog = ws.block_ui.blocks_ed.program
    for i, s in enumerate(R.strips(prog, K.HERO)):
        if s.when == "press:up":
            j.edit(R.set_trigger, K.HERO, i, "press:a")
            break


# -- the sheets ------------------------------------------------------------------------

def sheet(ws, drv, path, inp="touch", title=""):
    """Every tile Junior draws, in rows with their meaning under each."""
    j = ws.editor_desk.junior_view()
    set_input(ws, inp)
    frames(ws, drv, 2)
    cv = ws.glass_canvas
    th = ws.theme_colors
    cv.clip()
    cv.rect(0, 0, cv.w, cv.h, th["surface"])
    if title:
        _ui.label(cv, (16, 4, 900, 24), title, th["ink"])
    j.page = K.HERO
    T = 60
    rows = [
        [("when", k) for k in TRIGGERS],
        [("act", k) for k in ACTS] + [("num", 3)],
        [("then", None), ("plus", None), ("trash", None), ("rail", "blocks"), ("rail", "paint"),
         ("rail", "map"), ("rail", "music"), ("rail", "undo"), ("rail", "redo"),
         ("eye", None), ("page", None)],
        [("drawer", K.GROUND), ("drawer", K.BACKDROP), ("drawer", K.THINGS)],
    ]
    y = 34
    for row in rows:
        x = 16
        for kind, key in row:
            if kind == "drawer":
                r = (x, y, K.TAB_W, K.TAB_H)
                cv.rrect(r[0], r[1], r[2], r[3], 12, th["surface_alt"], th["border"], 2)
                j.kinds().look(cv, th, j.kinds().tab_picture(key), r, th["surface_alt"])
                word = K.WORD[key]
                _ui.label(cv, (x, y + K.TAB_H + 2, K.TAB_W, 15), word, th["ink_dim"], 1)
                x += K.TAB_W + 18
                continue
            r = (x, y, T, T)
            if kind == "when":
                j._when(cv, th, key, r, 1, words=False)
                word = J.trigger_word(key)
            elif kind == "act":
                b = None
                if key in ("walk", "jump", "fall"):
                    b = R.make_action(ws.block_ui.blocks_ed.program, key)
                j._act(cv, th, key, b, r, 1, words=False)
                word = R.ACTIONS[key][2]
            elif kind == "num":
                cv.rrect(x, y, T, T, 12, th["surface_alt"], th["border"], 2)
                j._dots(cv, key, x, y + T // 2, T, j.tint(R.MOVE)[1], 1)
                word = "three"
            elif kind == "then":
                cv.rrect(x, y, T, T, 12, th["surface"], th["border"], 1)
                j.small(cv, "arrow_right", (x + 17, y, 26, T), th["ink_dim"])
                word = "then"
            elif kind == "plus":
                j._dashed(cv, r, th["border"], 1)
                j.small(cv, "plus", r, th["ink_dim"])
                word = "add one"
            elif kind == "trash":
                j.bin_tile(cv, th, r, 1, [])
                word = "bin"
            elif kind == "rail":
                cv.rrect(x, y, T, T, 12, th["surface_alt"], th["border"], 2)
                j.pic(cv, key, r, th["ink"])
                word = {"blocks": "Rules"}.get(key, key.capitalize())
            elif kind == "eye":
                cv.rrect(x, y, T, T, 12, th["surface_alt"], th["border"], 2)
                j.pic(cv, "show", r, th["ink"])
                word = "show me"
            elif kind == "page":
                cv.rrect(x, y + 8, T, 44, 12, th["surface_alt"], th["border"], 2)
                j.small(cv, "map", (x + 16, y + 16, 28, 28), th["ink"])
                word = "level's rules"
            _ui.label(cv, (x - 6, y + T + 2, T + 12, 15), word, th["ink_dim"], 1)
            x += T + 16
        y += T + 46
    shot(ws, path)


def faces(ws, drv, path):
    """The button triggers per input: one meaning, its face per input."""
    j = ws.editor_desk.junior_view()
    cv = ws.glass_canvas
    th = ws.theme_colors
    cv.clip()
    cv.rect(0, 0, cv.w, cv.h, th["surface"])
    keys = ("press:a", "press:b", "held:lr", "held:left", "held:right", "held:up",
            "held:down", "press:up", "press:down")
    names = {"touch": "touch pad", "pad": "gamepad", "keys": "keyboard", "tdeck": "T-Deck keys"}
    T = 60
    y = 12
    x0 = 230
    for i, k in enumerate(keys):
        _ui.label(cv, (x0 + i * 82 - 8, y, 76, 30), J.trigger_word(k), th["ink_dim"], 1)
    y += 34
    for inp in INPUTS:
        set_input(ws, inp)
        _ui.label(cv, (12, y, 210, T), names[inp], th["ink"])
        for i, k in enumerate(keys):
            j._when(cv, th, k, (x0 + i * 82, y, T, T), 1, words=False)
        y += T + 24
    shot(ws, path)


def before(out):
    ws, drv = workstation(out)
    sheet(ws, drv, os.path.join(out, "before.png"), title="Junior's tiles today")


def scenes(out, fam):
    FAMILY[0] = fam
    install()
    try:
        for variant in ("dark", "light"):
            ws, drv = workstation(out, variant)
            jump_on_a(ws)
            frames(ws, drv)
            d = os.path.join(out, fam)
            sheet(ws, drv, os.path.join(d, "sheet_%s.png" % variant),
                  title="%s family, %s, touch" % (fam, variant))
            faces(ws, drv, os.path.join(d, "faces_%s.png" % variant))
            j = ws.editor_desk.junior_view()
            for inp in INPUTS:
                set_input(ws, inp)
                j.tab = "rules"
                j.pick = None
                frames(ws, drv)
                shot(ws, os.path.join(d, "%s_rules_%s.png" % (variant, inp)))
                if variant == "light" and inp != "touch":
                    continue
                # the trigger picker on the jump rule
                tap(ws, drv, lambda t: t[0] == "tile" and t[1] == 1 and t[2] == -1)
                shot(ws, os.path.join(d, "%s_triggers_%s.png" % (variant, inp)))
                j.pick = None
                frames(ws, drv)
            set_input(ws, "touch")
            tap(ws, drv, lambda t: t[0] == "add" and t[1] == 0)
            shot(ws, os.path.join(d, "%s_actions.png" % variant))
            j.pick = None
            frames(ws, drv)
            # a thing's page: the coin's rules
            j._show_page = None
            tap(ws, drv, lambda t: t[0] == "page" and t[1] == "coin")
            shot(ws, os.path.join(d, "%s_coin_page.png" % variant))
            tap(ws, drv, lambda t: t[0] == "page" and t[1] == K.HERO)
            j.tab = "map"
            frames(ws, drv)
            shot(ws, os.path.join(d, "%s_map.png" % variant))
            # a narrow desk window: Play alone in its column
            j.tab = "rules"
            win = ws.wm.windows["menu"]
            if win.saved is not None:
                ws.wm.toggle_max(win)
            mw, mh = J.minimum()
            ws.wm.resize_window(win, mw + 24, mh + 60)
            frames(ws, drv)
            shot(ws, os.path.join(d, "%s_narrow.png" % variant))
    finally:
        uninstall()


def tap(ws, drv, want):
    j = ws.editor_desk.junior_view()
    ox, oy = ws.editor_desk._origin()
    for (x, y, w, h), t in j._targets:
        if want(t):
            drv.touch(ox + x + w // 2, oy + y + h // 2)
            drv.frame(DT)
            drv.touch_up()
            drv.frame(DT)
            frames(ws, drv, 2)
            return
    raise SystemExit("no target: %r" % [t for _r, t in j._targets])


def main():
    out = os.path.abspath(sys.argv[1])
    what = sys.argv[2:] or ["before", "chunky", "sticker"]
    if "before" in what:
        before(out)
    for fam in ("chunky", "sticker"):
        if fam in what:
            scenes(out, fam)


if __name__ == "__main__":
    main()
