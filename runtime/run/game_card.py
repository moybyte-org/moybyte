"""The pause card of a game that has a start of its own (run/game_boot.py), as
two pictures the console draws before it goes: the card with no row picked, and
with every row picked. The kernel shows one, a row of the other over it, and
fills a level's steps (native/moy_kernel/moy_game_card.h): the card's words,
faces and colours are the console's."""

import struct

import ui_draw as _ui
from chrome import finger_px

# A row's id (moy_game_card.h's MOY_CARD_*).
RESUME, RESTART, VOLUME, LIGHT, PAD, QUIT = range(6)
STEPS = 8                               # a level's, 0 to 7 (settings_model.LEVELS)


def rows(ws, pads):
    """The card's rows, (id, words, icon): Brightness where the board's light
    dims, Touch controls where the pad has two ways to stand (`pads`)."""
    lad = getattr(ws, "idle_ladder", None)
    got = [(RESUME, "Resume", "play"), (RESTART, "Restart", "rotate"), (VOLUME, "Volume", "volume")]
    if lad is not None and lad.can_dim:
        got.append((LIGHT, "Brightness", "sun"))
    if pads:
        got.append((PAD, "Touch controls on top", "pointer"))
    got.append((QUIT, "Quit", "close"))
    return got


def packed(ws, title, pads):
    """The card's part of the launch file: its size, its rows' places, a
    filled and an empty step's colour, then the two pictures, RGB565. In the
    shell's faces and icons, whatever the run left them at."""
    was = _ui.cart_text(False)
    try:
        ws.icon_spec()
        return _packed(ws, title, pads)
    finally:
        _ui.cart_text(was)


def _packed(ws, title, pads):
    sc = ws.sys_canvas
    th = ws.theme_colors
    fs = ws.layout.fs
    pw, ph = ws.panel_wh
    rh = max(_ui.TAP_ROW * (1 if _ui.tap_floor() else fs), finger_px(pw, ph, ws.panel_diagonal_in),
             _ui.metrics("row")[6] * fs)
    pad = 8 * fs
    listed = rows(ws, pads)
    while (len(listed) + 1) * rh + 2 * pad > sc.h and rh > 20:
        rh -= 2
    w = min(sc.w - 2 * pad, 260 * fs)
    h = (len(listed) + 1) * rh + 2 * pad
    step = max(4, (w * 2 // 5) // STEPS)
    gap = max(1, step // 4)
    bar = rh * 2 // 5
    at = []
    pictures = []
    for lit in (False, True):
        cv = sc.new_layer(w, h)

        def icon(kind, rect, ink, cv=cv):
            return ws.draw_icon(kind, rect, ink, cv)

        _ui.panel(cv, th, (0, 0, w, h), None, fs)
        _ui.row(cv, th, (pad, pad, w - 2 * pad, rh), title, glyph="game", glyph_draw=icon,
                value="Paused", edge=False)
        y = pad + rh
        for rid, words, name in listed:
            _ui.row(cv, th, (pad, y, w - 2 * pad, rh), words, on=lit, glyph=name, glyph_draw=icon, edge=False,
                    glyph_ink=th["accent"] if lit else None)
            n = STEPS - 1 if rid in (VOLUME, LIGHT) else 1 if rid == PAD else 0
            x = w - 2 * pad - n * step
            if not lit:
                at.append((rid, y, rh, n, x, y + (rh - bar) // 2, step - gap, bar))
            y += rh
        st = cv._stride
        px = memoryview(cv._buf)
        pictures.append(b"".join([bytes(px[2 * st * r:2 * (st * r + w)]) for r in range(h)])
                        if st != w else bytes(px[:2 * w * h]))
    head = struct.pack("<hhhhHH", w, h, len(at), step, sc._col(th["accent"]), sc._col(th["border"]))
    return head + b"".join([struct.pack("<8h", *a) for a in at]) + b"".join(pictures)
