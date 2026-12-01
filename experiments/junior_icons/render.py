"""Renders Editor Junior's tiles as Junior draws them (its pictures,
runtime/editors/junior_pics.py), on the host workstation the tests build
(tests/test_junior.py's fixture): every tile on one sheet, the button
triggers per input, and Junior's pages, dark and light, per input.

    .venv/bin/python experiments/junior_icons/render.py OUT [sheets] [scenes]

A button trigger wears the face of the input in use (`ui_draw.input_kind`)."""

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

DT = 1 / 30

TRIGGERS = ("press:a", "press:b", "held:lr", "held:left", "held:right", "held:up", "held:down",
            "press:up", "press:down", "bump:coin", "touch:coin", "always", "start")
ACTS = R.ACTION_ORDER
INPUTS = ("touch", "pad", "keys", "tdeck")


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


HERO = "moy"                            # Moy's Jump's hero, its Junior field's


def jump_on_a(ws):
    """The owner's change: the starter's jump rule is "when A"."""
    j = ws.editor_desk.junior_view()
    prog = ws.block_ui.blocks_ed.program
    for i, s in enumerate(R.strips(prog, HERO)):
        if s.when == "press:up":
            j.edit(R.set_trigger, HERO, i, "press:a")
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
    j.page = HERO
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
                j.kinds().tab_look(cv, th, key, r)
                word = K.WORD[key]
                _ui.label(cv, (x, y + K.TAB_H + 2, K.TAB_W, 15), word, th["ink_dim"], 1)
                x += K.TAB_W + 18
                continue
            r = (x, y, T, T)
            if kind == "when":
                j._when(cv, th, key, r, 1, words=False)
                word = J.trigger_word(key)
                if type(word) is tuple:
                    word = key[-1].upper() + " " + word[1]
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
                j.mark(cv, "then", (x + 17, y, 26, T), th["ink_dim"])
                word = "then"
            elif kind == "plus":
                j._dashed(cv, r, th["border"], 1)
                j.mark(cv, "plus", r, th["ink_dim"])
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
                j.mark(cv, "level", (x + 16, y + 16, 28, 28), th["ink"])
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
        word = J.trigger_word(k)
        if type(word) is tuple:
            word = k[-1].upper() + " " + word[1]
        _ui.label(cv, (x0 + i * 82 - 8, y, 76, 30), word, th["ink_dim"], 1)
    y += 34
    for inp in INPUTS:
        set_input(ws, inp)
        _ui.label(cv, (12, y, 210, T), names[inp], th["ink"])
        for i, k in enumerate(keys):
            j._when(cv, th, k, (x0 + i * 82, y, T, T), 1, words=False)
        y += T + 24
    shot(ws, path)


def sheets(out):
    for variant in ("dark", "light"):
        ws, drv = workstation(out, variant)
        jump_on_a(ws)
        frames(ws, drv)
        sheet(ws, drv, os.path.join(out, "sheet_%s.png" % variant), title="Junior's tiles, %s, touch"
              % variant)
        faces(ws, drv, os.path.join(out, "faces_%s.png" % variant))


def scenes(out):
    """Junior's pages, dark and light: Rules per input, the trigger picker
    on the jump rule, the action picker, a thing's page, Map, and a desk
    window at Junior's least size."""
    for variant in ("dark", "light"):
        ws, drv = workstation(out, variant)
        jump_on_a(ws)
        frames(ws, drv)
        j = ws.editor_desk.junior_view()
        for inp in INPUTS:
            set_input(ws, inp)
            j.tab = "rules"
            j.pick = None
            frames(ws, drv)
            shot(ws, os.path.join(out, "%s_rules_%s.png" % (variant, inp)))
            tap(ws, drv, lambda t: t[0] == "tile" and t[1] == 1 and t[2] == -1)
            shot(ws, os.path.join(out, "%s_triggers_%s.png" % (variant, inp)))
            j.pick = None
            frames(ws, drv)
        set_input(ws, "touch")
        tap(ws, drv, lambda t: t[0] == "add" and t[1] == 0)
        shot(ws, os.path.join(out, "%s_actions.png" % variant))
        j.pick = None
        frames(ws, drv)
        tap(ws, drv, lambda t: t[0] == "page" and t[1] == "critter")
        shot(ws, os.path.join(out, "%s_critter_page.png" % variant))
        tap(ws, drv, lambda t: t[0] == "page" and t[1] == HERO)
        j.tab = "map"
        frames(ws, drv)
        shot(ws, os.path.join(out, "%s_map.png" % variant))
        j.tab = "rules"
        win = ws.wm.windows["menu"]
        if win.saved is not None:
            ws.wm.toggle_max(win)
        mw, mh = J.minimum()
        ws.wm.resize_window(win, mw + 24, mh + 60)
        for inp in INPUTS:
            set_input(ws, inp)
            frames(ws, drv)
            shot(ws, os.path.join(out, "%s_narrow_%s.png" % (variant, inp)))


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
    what = sys.argv[2:] or ["sheets", "scenes"]
    if "sheets" in what:
        sheets(out)
    if "scenes" in what:
        scenes(out)


if __name__ == "__main__":
    main()
