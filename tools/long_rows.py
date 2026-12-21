#!/usr/bin/env python3
"""A model of thousands of rows scrolling while rows arrive, on a board: the
frames' ms and the memory it holds (#352).

    python3 tools/long_rows.py --board guition_s3 [--rows 1000,5000] [--arrive 20]

Long List (tests/fixtures/apps/long_list.moy) is pushed and opened. For each
size its model is offered that many rows (`Engine.offer`, the host's write:
no handler runs), then the list is swiped down and up while `--arrive` rows
a second are appended to it from the console's frame, each arrival an
offer of the grown list. Each size gives the painted frames' median and p90
ms, the handler runs (none is owed), and the memory before the rows came,
with them, and after the scroll (the Python heap's free and used, internal
SRAM's and PSRAM's free and largest block: `tools/board.py BOARD mem`'s
reading). The cart is removed after.

The numbers go to #352, never into a doc.
"""

import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

APP = os.path.join(ROOT, "tests", "fixtures", "apps", "long_list.moy")
TITLE = "Long List"

DEVICE = r'''
import time
def _lr_rows(n, base=0):
    return [{"k": "r%d" % i, "name": "Row %d" % i, "size": "%d KB" % (i * 7 % 97)} for i in range(base, base + n)]

def _lr_on(n, per_s):
    e = ws.run.player.tree.engine
    G = ws._g
    G['lr'] = {'items': _lr_rows(n)}
    e.offer(G['lr'])
    G['lr_n'] = [0]
    G['lr_fr'] = []
    G['lr_in'] = []
    G['lr_due'] = [time.ticks_ms(), n]
    def run(*a, _r=e.run, **k):
        G['lr_n'][0] += 1
        return _r(*a, **k)
    e.run = run
    def f(dt, _f=ws.frame):
        due = G['lr_due']
        now = time.ticks_ms()
        if per_s and time.ticks_diff(now, due[0]) >= 1000 // per_s:
            due[0] = now
            t = time.ticks_us()
            G['lr']['items'] = G['lr']['items'] + _lr_rows(1, due[1])
            due[1] += 1
            e.offer(G['lr'])
            G['lr_in'].append(time.ticks_diff(time.ticks_us(), t))
        d = ws.frame_state.frames_drawn
        t = time.ticks_us()
        r = _f(dt)
        if ws.frame_state.frames_drawn != d:
            G['lr_fr'].append(time.ticks_diff(time.ticks_us(), t))
        return r
    ws.frame = f

def _lr_off():
    try:
        del ws.frame
    except AttributeError:
        pass
    try:
        del ws.run.player.tree.engine.run
    except AttributeError:
        pass

def _lr_rect():
    for w in getattr(ws.wm, 'windows', {}).values():
        if w.kind == 'desktop':
            return tuple(w.content_rect())
    lay = ws.layout
    return (lay.cx, lay.cy, lay.cw, lay.ch)
'''


def _port(board):
    try:
        return subprocess.check_output([sys.executable, os.path.join(HERE, "board.py"), board, "port"],
                                       text=True).strip()
    except subprocess.CalledProcessError:
        raise SystemExit("%s: its port is held or absent (`tools/board.py ports`)" % board)


def _mem(b):
    import board
    got = b.pyval(board.MEM, timeout=20)
    if got is None:
        return None
    free, alloc, sram, psram = got

    def heaps(hs):
        return (sum(h[0] for h in hs) // 1024, max([h[1] for h in hs] or [0]) // 1024)
    return {"py free K": free // 1024, "py used K": alloc // 1024,
            "sram free/largest K": heaps(sram), "psram free/largest K": heaps(psram)}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--board", default="guition_s3")
    ap.add_argument("--rows", default="1000,5000")
    ap.add_argument("--arrive", type=int, default=20, help="rows a second appended while it scrolls")
    ap.add_argument("--swipes", type=int, default=6)
    a = ap.parse_args()
    _port(a.board)
    import board
    import push_cart
    dirs = board.boards()
    b = board.attach(a.board, dirs, None, False, log=None)
    folder = os.path.basename(APP)
    pushed = push_cart.push_folder(b, dirs[a.board], APP, folder)

    def gx(code):
        return b.pyexec("exec(%r, ws._g)" % code, timeout=40, strict=True)

    def gv(expr):
        return b.pyval("eval(%r, ws._g)" % expr, timeout=40, strict=True)
    try:
        gx(DEVICE)
        gx("ws.open([c for c in ws.carts.all if c.get('title') == %r][0])" % TITLE)
        b.drain(3.0)
        x, y, w, h = gv("_lr_rect()")
        for n in [int(v) for v in a.rows.split(",") if v]:
            before = _mem(b)
            gx("_lr_on(%d, %d)" % (n, a.arrive))
            b.drain(2.0)
            held = _mem(b)
            for i in range(a.swipes):
                y0, y1 = (y + h * 4 // 5, y + h // 5) if i % 2 == 0 else (y + h // 5, y + h * 4 // 5)
                b.swipe(x + w // 2, y0, x + w // 2, y1, frames=15, timeout=120.0)
                b.drain(1.0)
            fr = sorted(gv("ws._g['lr_fr']") or [0])
            runs = gv("ws._g['lr_n'][0]")
            arr = sorted(gv("ws._g['lr_in']") or [0])
            rows = gv("len(ws._g['lr']['items'])")
            gx("_lr_off()")
            after = _mem(b)
            print("%d rows (%d at the end, %d a second arriving): %d painted frames, median %.1f ms, p90 %.1f ms, "
                  "handler runs %d; an arrival's offer median %.1f ms" % (
                      n, rows, a.arrive, len(fr), fr[len(fr) // 2] / 1000.0, fr[len(fr) * 9 // 10] / 1000.0,
                      runs, arr[len(arr) // 2] / 1000.0), flush=True)
            for label, m in (("before", before), ("held", held), ("after", after)):
                print("  memory %-6s %s" % (label, m), flush=True)
    finally:
        try:
            gx("_lr_off()")
        except Exception:  # noqa: BLE001 -- the board may have gone; the cart still goes
            pass
        if b.state().get("cart"):
            b.leave_cart()
        if pushed:
            push_cart.drop_folders(b, [folder])
        b.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
