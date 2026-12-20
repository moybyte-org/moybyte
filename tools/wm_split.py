#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   Plan          one event's timed steps, played from inside the frame loop
#   build         an event's plan over a screen: move, click, wheel, key, drag
#   Run           the board session: the device code installed, run, read, removed
#   run_screen    one screen's setup and its events, measured
#   app_open      one screen's open, timed
#   summary       a run's record as per-frame means and the frame's figures
#   row           one line of the live table
#   report        a run's file as the markdown table
#   main          the arguments, the screens, the run
"""Where the Python between the kernel and an app spends a frame: the input
routing, the WM's policy and paint, the bar, the cursor, per screen and per
event, timed on the live console.

    python3 tools/wm_split.py --board p4 --out DIR [--only desk,settings] [--events idle,move]
    python3 tools/wm_split.py --board tdeck --out DIR
    python3 tools/wm_split.py --report DIR/p4_split.json

The question is #352's ("The window manager"): which part of the console's
Python a frame pays for, so that what moves to C is chosen on numbers. The
numbers go to #352, never into a doc.

**What is timed.** The tool wraps, on the live console, the entry points of
each part, and sums their microseconds per loop frame: the input upcall
(`InputRouter.handle_input`, its key routing `_route_keys` and each
layer's `handle_input`; the keyboard-mode look `InputPolicy.sync`, which
the pointer upcall and the frame's tail run too), the pointer's
(`_route_taps`, `_long_press`, and each layer's `handle_pointer`: the
windows layer's is the WM's routing, the bar's the bar handlers), the frame
upcall (`ws.frame`) and inside it the redraw gate (`_needs_redraw`), the
running set (`procs.frame`), the WM's draw policy (`draw_stack`, and
whether it took the full stack), each layer's draw (the windows layer is
the WM's paint, the focused app's content inside it), the cursor's layer
and its shape lookup (the WM's `cursor_shape` inside it), the bar's strip, the root's copies and stamps
(`copy_last`, `blit_strip`) and the present (`comp.flush`). What no wrapper
names is the frame's own glue (`frame` less its parts). The kernel's stage
meters (`moy_loop.meters`, armed for the run with `moy_loop.capture`, the
console's own PERF DIAG left off so no deep meter runs) give the C half:
the inputs, the pointer latch, the present hook, the frame stage (the
three upcalls) and the tail.

**The events** are played from inside the frame loop on the console's own
clock: a mouse's motion through the board's real HID path where it has one
(`moy_usb.bench`: reports from a timer at a mouse's rate, the P4s), else
the pointer moved as that path moves it (`Pointer.move`); clicks and wheel
notches as a mouse's (a hovering pointer's sample, its button, the
notches) on the top window's title strip, where a press acts on nothing but
focus; arrow keys; that title dragged with the mouse; a dimming modal (the
system menu, a dialog) over Projects with the mouse moved over it; a
Python, a Lua and a compiled game each in a desk window (Make's Play); and
each app's and modal's open, the call and the frames after it.
`hidden` counts the frames the cursor was hidden while the mouse was in use
(it should be none), `full` the frames the WM drew its whole stack.

**Overhead.** Each wrapper costs a call and two clock reads; the run
measures one (`cal_us`) and the report states it, so a part's number can be
read against it.

The console is left as it was found: every wrapper comes off, the kernel's
capture goes back, opened windows close and the desk comes back.
"""

import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# -- the console side ------------------------------------------------------------

DEVICE = r"""
import time, array
import moy_loop as _L
_T = time.ticks_us
_D = time.ticks_diff
try:
    import moy_usb as _U
except ImportError:
    _U = None

NAMES = ('in', 'keys', 'taps', 'press', 'frame', 'gate', 'procs', 'policy',
         'windows', 'content', 'backdrop', 'bar', 'cursor', 'shape', 'other',
         'present', 'copy', 'h_windows', 'h_bar', 'h_other', 'strip', 'refill',
         'sync', 'wm_shape', 'k_layers')
_N = len(NAMES)
_I = {}
for _i in range(_N):
    _I[NAMES[_i]] = _i

class _S:
    pass

class _Comp:
    def __init__(s, c):
        s._c = c
    def flush(s, *a):
        t = _T()
        r = s._c.flush(*a)
        ws._ws.cur[15] += _D(_T(), t)
        return r
    def __getattr__(s, n):
        return getattr(s._c, n)

S = getattr(ws, '_ws', None)
if S is None:
    S = ws._ws = _S()
    S.cur = array.array('i', [0] * _N)
    S.pt = array.array('i', [0] * _N)      # sums over painted frames
    S.ut = array.array('i', [0] * _N)      # sums over unpainted frames
    S.mx = array.array('i', [0] * _N)      # each part's longest frame
    S.cap = 1200
    S.fr = array.array('i', [0] * (2 * S.cap))   # painted: (start, loop frame us)
    S.wrapped = []
    S.on = False
    S.oc = ws.comp
    S.src = ws.input.source('wmsplit')
    S.cap0 = None
    ws.comp = _Comp(ws.comp)

def _set(o, n, v):
    d = getattr(o, '__dict__', None)
    had = d is not None and n in d
    ws._ws.wrapped.append((o, n, had, d[n] if had else None))
    setattr(o, n, v)

def _w0(o, n, slot):
    f = getattr(o, n)
    def g():
        t = _T()
        r = f()
        ws._ws.cur[slot] += _D(_T(), t)
        return r
    _set(o, n, g)

def _w1(o, n, slot):
    f = getattr(o, n)
    def g(a):
        t = _T()
        r = f(a)
        ws._ws.cur[slot] += _D(_T(), t)
        return r
    _set(o, n, g)

def _w3(o, n, slot):
    f = getattr(o, n)
    def g(a, b, c):
        t = _T()
        r = f(a, b, c)
        ws._ws.cur[slot] += _D(_T(), t)
        return r
    _set(o, n, g)

def _wv(o, n, slot):
    f = getattr(o, n)
    def g(*a):
        t = _T()
        r = f(*a)
        ws._ws.cur[slot] += _D(_T(), t)
        return r
    _set(o, n, g)

def _policy():
    wm = ws.wm
    f = wm.draw_stack
    def g():
        t = _T()
        r = f()
        S = ws._ws
        S.cur[7] += _D(_T(), t)
        if r is wm.full_stack():
            S.fullf = 1
        return r
    _set(wm, 'draw_stack', g)

def _layers():
    wm = ws.wm
    seen = []
    for l in wm.full_stack():
        if not any(l is o for o in seen):
            seen.append(l)
    for l in wm.visible_stack_rev():
        if not any(l is o for o in seen):
            seen.append(l)
    for l in seen:
        if getattr(l, '_ws_d', False):
            continue
        nm = getattr(l, 'id', '')
        if l is ws.cursor_layer:
            d, h = 12, 19
        elif nm == 'windows':
            d, h = 8, 17
        elif nm in ('desktop', 'launcher', 'wallpaper', 'backdrop'):
            d, h = 10, 19
        elif nm == 'bar':
            d, h = 11, 18
        else:
            d, h = 14, 19
        try:
            _w1(l, 'draw', d)
        except AttributeError:
            pass
        if hasattr(l, 'handle_pointer'):
            _w3(l, 'handle_pointer', h)
        if hasattr(l, 'handle_input'):
            _w1(l, 'handle_input', 24)
        _set(l, '_ws_d', True)
    cf = getattr(wm, 'content_for', None)
    for k in list(getattr(wm, 'z_order', ()) or ()):
        w = wm.windows.get(k)
        c = cf(w.kind) if (w is not None and cf is not None) else None
        if c is not None and not getattr(c, '_ws_c', False):
            try:
                _w1(c, 'draw', 9)
                _set(c, '_ws_c', True)
            except Exception:
                pass
    rc = getattr(wm, 'root_canvas', None) or getattr(ws, 'sys_canvas', None)
    if rc is not None and not getattr(rc, '_ws_d', False):
        for nm in ('copy_last', 'blit_strip', 'blit_strip_rect'):
            if getattr(rc, nm, None) is not None:
                _wv(rc, nm, 16)
        _set(rc, '_ws_d', True)

def _fr(dt):
    S = ws._ws
    if not S.on:
        return S.of(dt)
    n0 = ws.frame_state.frames_drawn
    t = _T()
    r = S.of(dt)
    e = _T()
    cur = S.cur
    cur[4] += _D(e, t)
    _tail(S, ws.frame_state.frames_drawn != n0, e)
    return r

def _tail(S, painted, e):
    cur = S.cur
    tot = S.pt if painted else S.ut
    mx = S.mx
    for i in range(_N):
        v = cur[i]
        tot[i] += v
        if v > mx[i]:
            mx[i] = v
        cur[i] = 0
    S.nl += 1
    S.full += S.fullf
    S.fullf = 0
    if painted:
        if S.np < S.cap:
            S.fr[2 * S.np] = _D(S.t_in, S.t0)
            S.fr[2 * S.np + 1] = _D(e, S.t_in)
        S.np += 1
    p = ws.pointer
    if S.mouse and p is not None and not p.visible:
        # hidden by the idle timer (the mouse still for idle_ms) or by
        # something else: a press, a drag, a wheel
        if _D(time.ticks_ms() & 0x3fffffff, p._last_move) >= p.idle_ms:
            S.idle_hidden += 1
        else:
            S.hidden += 1

def _hi():
    S = ws._ws
    if S.on:
        S.t_in = _T()
        _play(S, _D(S.t_in, S.t0) // 1000)
    t = _T()
    r = S.ohi()
    S.cur[0] += _D(_T(), t)
    return r

def _play(S, now):
    if now >= S.end:
        _stop(S)
        return
    ev = S.ev
    src = S.src
    p = ws.pointer
    while S.ei < len(ev) and ev[S.ei][0] <= now:
        e = ev[S.ei]
        S.ei += 1
        k = e[1]
        if k == 'goto':
            if p is not None:
                p.move(e[2] - p.x, e[3] - p.y)
                p.hovers = True
        elif k == 'down':
            S.left = True
            S.edge = True
        elif k == 'up':
            S.left = False
        elif k == 'wheel':
            src.scroll(0, -e[2])
        elif k == 'key':
            src.set_button(e[2], e[3])
            src.last_key = e[4] if e[3] else 0
        elif k == 'usb':
            _U.bench(e[2], e[3], e[4])
        elif k == 'line':
            S.seg = (now, p.x, p.y, e[2], e[3], e[4])
        elif k == 'py':
            exec(e[2], ws._g)
    sg = S.seg
    if sg is not None and p is not None:
        u = now - sg[0]
        if u >= sg[5]:
            x, y = sg[3], sg[4]
            S.seg = None
        else:
            x = sg[1] + (sg[3] - sg[1]) * u // sg[5]
            y = sg[2] + (sg[4] - sg[2]) * u // sg[5]
        p.move(x - p.x, y - p.y)
    if S.mouse and p is not None:
        src.point(p.x, p.y, S.left, S.edge, True)
        src.pointer_buttons = 1 if S.left else 0
        S.edge = False

def _stop(S):
    S.on = False
    S.src.point(0, 0, False, False, False)
    S.src.pointer_buttons = 0
    S.src.release_all()
    S.src.last_key = 0
    S.m1 = _L.meters()
    S.f1 = (_L.frames(), _L.drawn())
    S.u1 = _ustats()
    S.dur = _D(_T(), S.t0)

def _ustats():
    if _U is None or not hasattr(_U, 'stats'):
        return None
    return tuple(_U.stats())

def _install():
    S = ws._ws
    if getattr(S, 'installed', False):
        return
    S.of = ws.frame
    ws.frame = _fr
    S.ohi = ws.router.handle_input
    _set(ws.router, 'handle_input', _hi)
    _w0(ws.router, '_route_keys', 1)
    _w0(ws.router, '_route_taps', 2)
    _w0(ws.router, '_long_press', 3)
    _w1(ws, '_needs_redraw', 5)
    _w1(ws.procs, 'frame', 6)
    _w0(ws, 'pointer_shape', 13)
    _w1(ws.bar_layer, 'draw_status_strip', 20)
    _w0(ws.input_policy, 'sync', 22)
    if hasattr(ws.wm, 'cursor_shape'):
        _w0(ws.wm, 'cursor_shape', 23)
    if hasattr(ws.wm, 'refill_step'):
        _w0(ws.wm, 'refill_step', 21)
    _policy()
    S.installed = True

def _ws_arm(ev, ms, mouse):
    S = ws._ws
    _install()
    _layers()
    for a in (S.cur, S.pt, S.ut, S.mx):
        for i in range(_N):
            a[i] = 0
    S.ev = ev
    S.ei = 0
    S.end = ms
    S.mouse = mouse
    S.left = S.edge = False
    S.seg = None
    S.nl = S.np = S.full = S.fullf = S.hidden = S.idle_hidden = 0
    S.t_in = _T()
    S.m1 = None
    if S.cap0 is None:
        S.cap0 = _L.capture()
    _L.capture(True)
    _L.meters_reset()
    S.f0 = (_L.frames(), _L.drawn())
    if _U is not None and hasattr(_U, 'stats_clear'):
        _U.stats_clear()
    S.t0 = _T()
    S.on = True

def _ws_done():
    S = ws._ws
    return not S.on and S.m1 is not None

def _ws_read():
    S = ws._ws
    m = {}
    for k, v in S.m1.items():
        m[k] = v[1]
    np = min(S.np, S.cap)
    return {'names': NAMES, 'pt': list(S.pt), 'ut': list(S.ut), 'mx': list(S.mx),
            'nl': S.nl, 'np': S.np, 'full': S.full, 'hidden': S.hidden,
            'idle_hidden': S.idle_hidden,
            'frames': [S.fr[i] for i in range(2 * np)], 'meters': m,
            'kf': S.f1[0] - S.f0[0], 'kd': S.f1[1] - S.f0[1], 'dur': S.dur,
            'usb': S.u1}

def _ws_cal():
    # one wrapper's own cost: a timed call of a function that does nothing
    S = ws._ws
    a = array.array('i', [0])
    def f():
        return None
    def g():
        t = _T()
        r = f()
        a[0] += _D(_T(), t)
        return r
    t = _T()
    for _ in range(200):
        g()
    w = _D(_T(), t)
    t = _T()
    for _ in range(200):
        f()
    b = _D(_T(), t)
    return (w - b) // 200

def _ws_uninstall():
    S = getattr(ws, '_ws', None)
    if S is None:
        return
    S.on = False
    try:
        S.src.point(0, 0, False, False, False)
        S.src.pointer_buttons = 0
        S.src.release_all()
    except Exception:
        pass
    for o, n, had, old in reversed(S.wrapped):
        try:
            if had:
                setattr(o, n, old)
            else:
                delattr(o, n)
        except AttributeError:
            pass
    ws.comp = S.oc
    try:
        delattr(ws, 'frame')
    except AttributeError:
        pass
    if S.cap0 is not None:
        _L.capture(S.cap0)
    del ws._ws

def _ws_desk():
    ws.home.go_home()
    if getattr(ws.wm, 'has_desk', False) and ws.wm.top_kind() != 'desktop':
        try:
            ws.home.open_desk()
        except Exception:
            pass
    ws.mark_dirty()

def _ws_cart(title):
    for c in ws.carts.all:
        if c.get('title') == title:
            return c
    return None

def _ws_close_all():
    wm = ws.wm
    if ws.confirm.open:
        ws.confirm.cancel()
    ws.close_popover()
    for k in list(getattr(wm, 'z_order', ()) or ()):
        try:
            wm.close_window_kind(k)
        except Exception:
            pass
    _ws_desk()

def _ws_top():
    # (x, y, w, h, title_h) of the top window, glass pixels; None with none
    wm = ws.wm
    o = list(getattr(wm, 'z_order', ()) or ())
    if not o:
        return None
    w = wm.windows[o[-1]]
    return (w.x, w.y, w.w, w.h, w.title_h)
"""

# -- the plan -----------------------------------------------------------------------

ARROW = {"left": 0x110, "right": 0x111, "up": 0x112, "down": 0x113}


class Plan:
    """Events on the console's clock, ms from the run's start."""

    def __init__(self, ms):
        self.ev = []
        self.ms = ms
        self.mouse = False

    def add(self, t, *e):
        self.ev.append((int(t),) + e)
        return self

    def sorted(self):
        return sorted(self.ev, key=lambda e: e[0])


def build(event, spot, usb, top):
    """The plan for `event` on a screen whose top window is `top` (x, y, w,
    h, title_h; None with none): the mouse moves and
    wheels over the window's middle, clicks and drags its title strip (a
    press there acts on nothing but focus), and with no window uses `spot`
    (glass pixels)."""
    x, y = spot
    tx, ty = x, y
    if top is not None:
        x = top[0] + top[2] // 2
        y = top[1] + top[4] + (top[3] - top[4]) // 2
        tx = top[0] + top[2] // 2
        ty = top[1] + max(4, top[4] // 2)
    if event == "idle":
        return Plan(3000)
    p = Plan(4000)
    p.mouse = event != "key"
    if event == "move":
        p.add(0, "goto", x, y)
        if usb:
            # a 125 Hz mouse, 4 px a report: 500 px/s, 64 reports out and back
            p.add(100, "usb", 125, 480, 4)
        else:
            for i in range(8):
                x1 = x + (160 if i % 2 == 0 else 0)
                p.add(100 + i * 480, "line", x1, y, 480)
        return p
    if event == "click":
        p.add(0, "goto", tx, ty)
        for i in range(5):
            t = 300 + i * 700
            p.add(t, "down")
            p.add(t + 100, "up")
        return p
    if event == "wheel":
        p.add(0, "goto", x, y)
        for i in range(24):
            p.add(200 + i * 125, "wheel", 1 if i < 12 else -1)
        return p
    if event == "key":
        p = Plan(3500)
        for i in range(12):
            t = 200 + i * 250
            name = "down" if i < 6 else "up"
            p.add(t, "key", name, True, ARROW[name])
            p.add(t + 80, "key", name, False, ARROW[name])
        return p
    if event == "drag":
        if top is None:
            return None
        p.add(0, "goto", tx, ty)
        p.add(200, "down")
        for i in range(6):
            p.add(300 + i * 500, "line", tx + (120 if i % 2 == 0 else 0), ty, 480)
        p.add(3400, "up")
        return p
    raise ValueError(event)


# -- the screens -----------------------------------------------------------------

def _app(app):
    return ("_ws_desk()\n" + ("ws.open_settings()" if app == "settings"
                              else "ws.spine.open_app(ws.app(%r))" % app))


SCREENS = {
    # name: (setup, spot as fractions of the glass, events, teardown)
    "desk": ("_ws_close_all()", (0.5, 0.45), ("idle", "move", "click", "wheel", "key"), None),
    "projects": ("_ws_desk()\nws.home.open_projects()", (0.5, 0.92),
                 ("idle", "move", "click", "wheel", "key", "drag"), "_ws_close_all()"),
    "junior": ("_ws_desk()\nws.open_in_editor(_ws_cart(\"Moy's Jump\"))", (0.5, 0.97),
               ("idle", "move", "click", "wheel", "key", "drag"), "_ws_close_all()"),
    "editor": ("_ws_desk()\nws.open_in_editor(_ws_cart('Star Catcher'))\n"
               "ws.editor_app.set_tab('code')", (0.3, 0.6),
               ("idle", "move", "click", "wheel", "key", "drag"), "_ws_close_all()"),
    "settings": (_app("settings"), (0.5, 0.97),
                 ("idle", "move", "click", "wheel", "key", "drag"), "_ws_close_all()"),
    "appearance": (_app("appearance"), (0.5, 0.97),
                   ("idle", "move", "click", "wheel", "key", "drag"), "_ws_close_all()"),
    "files": (_app("files"), (0.5, 0.97),
              ("idle", "move", "click", "wheel", "key", "drag"), "_ws_close_all()"),
    "sysmenu": ("_ws_desk()\nws.home.open_projects()\nws.system_key()", (0.7, 0.8),
                ("idle", "move"), "_ws_close_all()"),
    "dialog": ("_ws_desk()\nws.home.open_projects()\n"
               "ws.confirm.tell('Measuring', (('the cursor', 'plain'),))", (0.15, 0.85),
               ("idle", "move"), "_ws_close_all()"),
}

# The carts' screens: a game in a window, by the Editor's Run slot.
CARTS = {
    "py_game": "Star Catcher",
    "lua_game": "Brick Siege Lua",
    "wasm_game": "Jet Teapot",
}
for _k, _t in CARTS.items():
    # Make's Play on the desk (`_play_window`): opened and put in its window
    # before a frame, so no run binds the kernel's front
    SCREENS[_k] = (["_ws_close_all()", "ws.open(_ws_cart(%r))\nws.wm.play_in_window()" % _t],
                   (0.5, 0.97),
                   ("idle", "move", "click", "key", "drag"), "_ws_close_all()")

ORDER = ("desk", "projects", "junior", "editor", "settings", "appearance", "files",
         "sysmenu", "dialog", "py_game", "lua_game", "wasm_game")


# -- the run ---------------------------------------------------------------------

def _port(board):
    try:
        return subprocess.check_output([sys.executable, os.path.join(HERE, "board.py"),
                                        board, "port"], text=True).strip()
    except subprocess.CalledProcessError:
        raise SystemExit("%s: its port is held or absent (`tools/board.py ports`)" % board)


class Run:
    def __init__(self, b, board):
        self.b = b
        self.board = board

    def ex(self, code, settle=0.0):
        if "\n" not in code:
            code = "exec(%r, ws._g)" % code      # a one-line `py` runs in a fresh scope
        if not self.b.pyexec(code, timeout=40):
            print("  ! %s: %s" % (code.splitlines()[0][:60], self.b.last_error), flush=True)
            return False
        if settle:
            self.b.drain(settle)
        return True

    def val(self, expr):
        return self.b.pyval("eval(%r, ws._g)" % expr, timeout=30)

    def setup(self):
        self.ex(DEVICE)
        self.usb = bool(self.val("_U is not None and hasattr(_U, 'bench') and _U.console_on()"))
        self.size = tuple(self.val("(ws.pointer.w, ws.pointer.h)") or (0, 0))
        self.cal = self.val("_ws_cal()")
        print("glass %s, usb mouse %s, wrapper %s us" % (self.size, self.usb, self.cal),
              flush=True)

    def event(self, event, spot):
        top = self.val("_ws_top()")
        plan = build(event, spot, self.usb, top)
        if plan is None:
            return None
        self.ex("_ws_arm(%r, %d, %r)" % (plan.sorted(), plan.ms, plan.mouse))
        self.b.drain(plan.ms / 1000.0 + 0.3)
        for _ in range(20):
            if self.val("_ws_done()"):
                break
            self.b.drain(0.3)
        r = self.val("_ws_read()")
        if r is None:
            print("  ! %s: %s" % (event, self.b.last_error), flush=True)
        else:
            r["cal"] = self.cal
        return r

    def cleanup(self):
        self.ex("_ws_uninstall()")


def run_screen(run, name, events):
    setup, frac, evs, teardown = SCREENS[name]
    spot = (int(run.size[0] * frac[0]), int(run.size[1] * frac[1]))
    out = {}
    for step in ([setup] if isinstance(setup, str) else setup):
        if step.startswith("@"):
            run.b.cmd(step[1:])
            run.b.drain(3.0)
        elif step.startswith("?"):
            # a step that answers whether it took, tried until it does
            for _ in range(15):
                if run.val(step[1:]):
                    break
                run.b.drain(1.0)
            else:
                print("  ! %s never took" % step[1:], flush=True)
                return out
            run.b.drain(3.0)
        elif not run.ex(step, 3.0):
            return out
    try:
        for ev in evs:
            if events and ev not in events:
                continue
            r = run.event(ev, spot)
            if r is None:
                continue
            out[ev] = r
            print("  " + row(name, ev, r), flush=True)
    finally:
        if teardown:
            run.ex(teardown, 1.5)
    return out


OPENS = {
    # name: (what stands before, the open that is timed)
    "settings": ("", "ws.open_settings()"),
    "files": ("", "ws.spine.open_app(ws.app('files'))"),
    "appearance": ("", "ws.spine.open_app(ws.app('appearance'))"),
    "projects": ("", "ws.home.open_projects()"),
    "junior": ("", "ws.open_in_editor(_ws_cart(\"Moy's Jump\"))"),
    "editor": ("", "ws.open_in_editor(_ws_cart('Star Catcher'))"),
    "sysmenu": ("ws.home.open_projects()", "ws.system_key()"),
    "dialog": ("ws.home.open_projects()",
               "ws.confirm.tell('Measuring', (('the cursor', 'plain'),))"),
}


def app_open(run, name):
    """An open: the call that opens it and the frames after it, timed."""
    pre, timed = OPENS[name]
    run.ex("_ws_close_all()", 1.0)
    if pre:
        run.ex(pre, 3.0)
    run.ex("_ws_arm([], 2500, False)")
    run.ex("_t = time.ticks_us()\n" + timed
           + "\nws._ws_open = time.ticks_diff(time.ticks_us(), _t)")
    run.b.drain(2.8)
    for _ in range(20):
        if run.val("_ws_done()"):
            break
        run.b.drain(0.3)
    r = run.val("_ws_read()")
    if r is not None:
        r["open_us"] = run.val("ws._ws_open")
        r["cal"] = run.cal
    run.ex("_ws_close_all()", 1.0)
    return r


# -- the report ------------------------------------------------------------------

def summary(r):
    """Per painted frame: each part's mean ms; and the frame's figures."""
    names = r["names"]
    np = max(1, r["np"])
    nl = max(1, r["nl"])
    mean = {}
    for i, n in enumerate(names):
        mean[n] = r["pt"][i] / np / 1000.0
    for n in COLS:
        if isinstance(n[1], str):
            mean.setdefault(n[1], 0.0)
    parts = ("gate", "procs", "policy", "windows", "backdrop", "bar", "cursor", "other",
             "present", "refill", "strip")
    mean["glue"] = max(0.0, mean["frame"] - sum(mean[k] for k in parts))
    fr = r["frames"]
    loop = sorted(fr[1::2])
    starts = fr[0::2]
    gaps = sorted(b - a for a, b in zip(starts, starts[1:]))

    def pct(v, q):
        return v[min(len(v) - 1, int(len(v) * q))] / 1000.0 if v else 0.0
    dur = max(1, r["dur"]) / 1e6
    m = r.get("meters") or {}
    usb = r.get("usb")
    return {
        "mean": mean,
        "loop_p50": pct(loop, 0.5), "loop_p90": pct(loop, 0.9), "loop_max": pct(loop, 1.0),
        "gap_p50": pct(gaps, 0.5), "gap_p90": pct(gaps, 0.9),
        "fps": r["kd"] / dur, "loops": r["kf"] / dur,
        "full": r["full"] / max(1, r["nl"]), "hidden": r["hidden"],
        "idle_hidden": r.get("idle_hidden", 0),
        "idle_frame": r["ut"][names.index("frame")] / max(1, nl - r["np"]) / 1000.0,
        "k": {k: (m.get(k) or 0) / 1000.0 for k in ("inputs", "pointer", "present", "frame",
                                                     "tail", "account")},
        "usb_wait": (usb[8] / usb[7] / 1000.0) if usb and usb[7] else None,
        "usb_wait_max": (usb[9] / 1000.0) if usb and usb[7] else None,
    }


def row(screen, ev, r):
    s = summary(r)
    m = s["mean"]
    return ("%-10s %-6s fps %5.1f  frame p50 %5.1f p90 %5.1f  in %4.1f taps %4.1f "
            "policy %4.1f win %5.1f bg %4.1f bar %4.1f cur %4.1f oth %4.1f pres %4.1f glue %4.1f "
            "full %3.0f%% hid %d/%d" % (
                screen, ev, s["fps"], s["loop_p50"], s["loop_p90"], m["in"], m["taps"],
                m["policy"], m["windows"], m["backdrop"], m["bar"] + m["strip"], m["cursor"],
                m["other"], m["present"], m["glue"], 100 * s["full"], s["hidden"],
                s["idle_hidden"]))


# The report's columns: (heading, the summary's mean key or a function of it).
COLS = (
    ("in", "in"), ("sync", "sync"), ("keys", "keys"), ("k.layers", "k_layers"),
    ("taps", "taps"), ("h.win", "h_windows"), ("h.bar", "h_bar"),
    ("gate", "gate"), ("policy", "policy"), ("win", "windows"), ("content", "content"),
    ("copy", "copy"), ("bg", "backdrop"), ("bar", lambda m: m["bar"] + m["strip"]),
    ("other", "other"), ("cursor", "cursor"), ("shape", "shape"), ("wm.shape", "wm_shape"),
    ("present", "present"), ("glue", "glue"),
)


def report(path):
    with open(path) as f:
        data = json.load(f)
    out = ["# %s: the Python between the kernel and an app" % data["board"], "",
           "image %s; a timed call costs %s us. Per PAINTED frame, mean ms: `frame` is "
           "the loop frame from the input upcall to the frame's end (p50/p90), `gap` "
           "painted to painted (p50/p90), `K` the kernel's stage means per loop frame; "
           "content/copy nest in win, shape in cursor, wm.shape in shape, sync, keys and "
           "k.layers in in. `hidden` frames the cursor was hidden but not by its idle "
           "timer / by it; `full` the share of frames the WM drew its whole stack."
           % (data.get("image"), data.get("cal")), "",
           "| screen | event | fps | frame | gap | " + " | ".join(c[0] for c in COLS)
           + " | full | hidden | K in | K frame | usb wait |",
           "|" + "---|" * (len(COLS) + 10)]
    for scr, evs in data["screens"].items():
        for ev, r in evs.items():
            s = summary(r)
            m = s["mean"]
            cells = []
            for _h, k in COLS:
                v = k(m) if callable(k) else m.get(k, 0.0)
                cells.append("%.1f" % v if v >= 0.05 else "")
            out.append("| %s | %s | %.1f | %.1f/%.1f | %.1f/%.1f | %s | %.0f%% | %d/%d | %.1f | "
                       "%.1f | %s |" % (
                           scr, ev, s["fps"], s["loop_p50"], s["loop_p90"], s["gap_p50"],
                           s["gap_p90"], " | ".join(cells), 100 * s["full"], s["hidden"],
                           s["idle_hidden"], s["k"]["inputs"], s["k"]["frame"],
                           "-" if s["usb_wait"] is None else "%.1f/%.1f" % (
                               s["usb_wait"], s["usb_wait_max"])))
    opens = data.get("opens") or {}
    if opens:
        out += ["", "| open | the call, ms | frames after it: p50/max ms |", "|---|---|---|"]
        for name, r in opens.items():
            s = summary(r)
            out.append("| %s | %.1f | %.1f/%.1f |" % (name, (r.get("open_us") or 0) / 1000.0,
                                                      s["loop_p50"], s["loop_max"]))
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--board")
    ap.add_argument("--out", help="the run's directory (BOARD_split.json)")
    ap.add_argument("--only", default="", help="screens, comma separated")
    ap.add_argument("--events", default="", help="events, comma separated")
    ap.add_argument("--opens", default=",".join(OPENS),
                    help="screens whose open is timed ('' for none)")
    ap.add_argument("--image", default="", help="the commit the board's image was built from")
    ap.add_argument("--report", help="a run's file: print its table")
    a = ap.parse_args()
    if a.report:
        print(report(a.report))
        return
    if not a.board or not a.out:
        ap.error("--board and --out")
    from p4_autotest import P4Board, board_dirs
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, "%s_split.json" % a.board)
    only = [x.strip() for x in a.only.split(",") if x.strip()]
    events = [x.strip() for x in a.events.split(",") if x.strip()]
    b = P4Board(_port(a.board), board_dir=board_dirs()[a.board])
    run = Run(b, a.board)
    data = {"board": a.board, "image": a.image, "date": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "screens": {}, "opens": {}}
    import push_cart
    pushed = []
    try:
        # a cart no image carries (Brick Siege Lua, a test fixture) is pushed
        # from this tree for the run and removed after it
        pushed = push_cart.push_fixtures(b, board_dirs()[a.board],
                                         [t for k, t in CARTS.items()
                                          if not only or k in only])
        run.setup()
        data["cal"] = run.cal
        data["usb"] = run.usb
        for name in ORDER:
            if only and name not in only:
                continue
            print("== %s" % name, flush=True)
            data["screens"][name] = run_screen(run, name, events)
            with open(path, "w") as f:
                json.dump(data, f)
        for name in [x for x in a.opens.split(",") if x.strip()]:
            if only and name not in only:
                continue
            r = app_open(run, name)
            if r is not None:
                data["opens"][name] = r
                print("open %-10s %.1f ms" % (name, (r.get("open_us") or 0) / 1000.0), flush=True)
        with open(path, "w") as f:
            json.dump(data, f)
    finally:
        try:
            run.ex("_ws_close_all()", 0.5)
            run.cleanup()
            push_cart.drop_folders(b, pushed)
        finally:
            b.close()
    print("\n" + report(path))


if __name__ == "__main__":
    main()
