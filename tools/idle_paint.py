#!/usr/bin/env python3
"""A page that keeps painting with nothing changed, found on a board: a long
session of opening, using and closing apps, and after each round every
watched app opened and left idle, its painted frames counted.

    python3 tools/idle_paint.py --board p4 --rounds 40 [--idle 4] [--watch appearance,settings]

An idle page paints no frame: the console's redraw gate closes once nothing
moved (`Workstation._needs_redraw`, `Layer.moved`, an engine's `owes`). A
watched app that paints more than `--most` frames in its idle window is the
fault #352 names (Appearance repainting at 12-16 fps after a long session
on the Waveshare P4): the tool then prints what the gate reads at that
moment -- each window's layer, whether it says it `moved()`, whether its
engine `owes` a frame, the console's animating, gliding and dirty words --
and stops, leaving the board as it is for a closer look (`tools/board.py
BOARD py`). A soak that never reproduces it says how long it ran.

The numbers go to #352, never into a doc.
"""

import argparse
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

DEVICE = r'''
def _ip_desk():
    ws.home.go_home()
    if getattr(ws.wm, 'has_desk', False) and ws.wm.top_kind() != 'desktop':
        try:
            ws.home.open_desk()
        except Exception:
            pass
    ws.mark_dirty()

def _ip_cart(title):
    for c in ws.carts.all:
        if c.get('title') == title:
            return c
    return None

def _ip_close_all():
    wm = ws.wm
    if ws.confirm.open:
        ws.confirm.cancel()
    ws.close_popover()
    for k in list(getattr(wm, 'z_order', ()) or ()):
        try:
            wm.close_window_kind(k)
        except Exception:
            pass
    _ip_desk()

def _ip_why():
    out = {'animating': bool(ws.animating(0)), 'ui_moving': bool(ws.ui_moving),
           'dirty': bool(ws.frame_state.dirty)}
    for k in list(getattr(ws.wm, 'z_order', ()) or ()):
        lyr = ws.layer_of(k)
        if lyr is None:
            continue
        e = getattr(lyr, 'engine', None)
        out[k] = (type(lyr).__name__, bool(lyr.moved()),
                  None if e is None else bool(getattr(e, 'owes', False)),
                  None if e is None else bool(getattr(e, 'idle_owed', False)))
    return out

_IP = [0]

def _ip_mark():
    _IP[0] = ws.frame_state.frames_drawn

def _ip_count():
    return ws.frame_state.frames_drawn - _IP[0]
'''


def _app(app):
    return "_ip_desk()\n" + ("ws.open_settings()" if app == "settings"
                             else "ws.spine.open_app(ws.app(%r))" % app)


# a round: each screen opened, a few keys pressed on it, closed
ROUND = (
    ("settings", _app("settings")),
    ("appearance", "_ip_desk()\nws.open_appearance()"),
    ("mode", "_ip_desk()\nws.open_appearance()"
             "\nws.look.set_theme_variant("
             "'light' if ws.look.theme_variant == 'dark' else 'dark', persist=False)"),
    ("walls", "_ip_desk()\nws.open_appearance()\nws.settings_layer.appearance.open_walls()"),
    ("files", _app("files")),
    ("projects", "_ip_desk()\nws.home.open_projects()"),
    ("editor", "_ip_desk()\nws.open_in_editor(_ip_cart('Star Catcher'))\nws.editor_app.set_tab('code')"),
    ("junior", "_ip_desk()\nws.open_in_editor(_ip_cart(\"Moy's Jump\"))"),
    ("game", "_ip_close_all()\nws.open(_ip_cart('Star Catcher'))\nws.wm.play_in_window()"),
    ("sysmenu", "_ip_desk()\nws.home.open_projects()\nws.system_key()"),
)
KEYS = ("down", "down", "right", "up")


def _port(board):
    try:
        return subprocess.check_output([sys.executable, os.path.join(HERE, "board.py"), board, "port"],
                                       text=True).strip()
    except subprocess.CalledProcessError:
        raise SystemExit("%s: its port is held or absent (`tools/board.py ports`)" % board)


class Session:
    def __init__(self, b):
        self.b = b

    def ex(self, code, settle=0.0):
        if "\n" not in code:
            code = "exec(%r, ws._g)" % code
        ok = self.b.pyexec(code, timeout=40)
        if not ok:
            print("  ! %s: %s" % (code.splitlines()[0][:60], self.b.last_error), flush=True)
        if settle:
            self.b.drain(settle)
        return ok

    def val(self, expr):
        return self.b.pyval("eval(%r, ws._g)" % expr, timeout=30)

    def press(self, name):
        self.b.pyval("ws.input.set_held(%r, True)" % name, timeout=10)
        self.b.drain(0.15)
        self.b.pyval("ws.input.set_held(%r, False)" % name, timeout=10)
        self.b.drain(0.2)

    def idle(self, app, secs, settle):
        """App `app` opened and left: its painted frames over `secs`."""
        self.ex("exec(%r, ws._g)" % _app(app), settle)
        self.ex("_ip_mark()")
        self.b.drain(secs)
        return self.val("_ip_count()")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--board", default="p4")
    ap.add_argument("--rounds", type=int, default=40)
    ap.add_argument("--idle", type=float, default=4.0, help="seconds each watched app is left idle")
    ap.add_argument("--settle", type=float, default=2.5, help="seconds after it opens before the count")
    ap.add_argument("--most", type=int, default=2, help="painted frames an idle window may hold")
    ap.add_argument("--watch", default="appearance,settings,files")
    a = ap.parse_args()
    _port(a.board)
    from p4_autotest import P4Board
    b = P4Board("auto")
    s = Session(b)
    s.ex(DEVICE)
    watch = [w for w in a.watch.split(",") if w]
    t0 = time.time()
    try:
        for r in range(a.rounds):
            for name, setup in ROUND:
                if not s.ex("exec(%r, ws._g)" % setup, 1.5):
                    continue
                for k in KEYS:
                    s.press(k)
                s.ex("_ip_close_all()", 0.8)
            counts = {}
            for app in watch:
                n = s.idle(app, a.idle, a.settle)
                counts[app] = n
                if n is None or n > a.most:
                    print("round %d (%.0f min): %s painted %s frames in %.0f s idle" % (
                        r + 1, (time.time() - t0) / 60, app, n, a.idle), flush=True)
                    print("  the gate now: %r" % (s.val("_ip_why()"),), flush=True)
                    print("  left as it is: tools/board.py %s py ..." % a.board, flush=True)
                    return 1
                s.ex("_ip_close_all()", 0.5)
            print("round %d (%.0f min): idle frames %r" % (r + 1, (time.time() - t0) / 60, counts), flush=True)
        print("not reproduced: %d rounds, %.0f min, %d screens a round" % (
            a.rounds, (time.time() - t0) / 60, len(ROUND)), flush=True)
        return 0
    finally:
        b.close()


if __name__ == "__main__":
    sys.exit(main())
