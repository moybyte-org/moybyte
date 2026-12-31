#!/usr/bin/env python3
# Map (grep -n a name to jump there):
#   -- the console side      DEVICE: the walk's console code (fingerprint, frame watch, targets, blocks, restore)
#   -- the screens           SCREENS: each screen's setup lines; SCRATCH, the Editor's scratch carts
#   Monkey                   the board session: setup, one tap, its restore, a drag, one screen's walk
#   Monkey.tap               one tap armed, watched and read
#   Monkey.restore           what a tap moved put back, the screen set up again
#   Monkey.drag              a row dragged along, set beside a tap where it ended
#   Monkey.walk_screen       a screen's targets, then its random taps and drags
#   measure                  a tap's frames as glass, done and long
#   report                   a run's file as its tables
#   compare                  two runs of one board side by side
#   walk                     the scratch carts, the walk over every screen, the desk back
#   main                     the arguments
"""Every tappable control of the console's screens tapped through the real
pointer feed on a board: how long each tap takes to reach the glass, which
taps change nothing, which need a second tap, and which raise.

    python3 tools/tap_monkey.py --board p4 --out DIR [--only desk,settings] [--random 8]
    python3 tools/tap_monkey.py --report DIR/p4_taps.json [--top 25]

The question is #352's (the window manager) as the owner put it on
2026-12-02: "some are slow some are fast some need to be tapped twice".
The numbers go to #352, never into a doc.

**The screens** are set up on the live console the way `tools/wm_split.py`
sets its screens up (its console half is loaded first, and its desk reset
`_ws_close_all` is the walk's): the desk, Projects, Settings and each of its
pages, Appearance, Files, Get Carts, Storybook, Calc, Notes, the Editor's
tabs and Junior, the system menu, a dialog, and on a handheld the home's
tabs. A screen whose app or page this board lacks is skipped, named.

**The targets** are what the frame itself reports as tappable: every stop
the toolkit's contexts drew last frame (`moy_ui.api_stop_box`, the part of
its box a press takes, for every `AppHost` that began a frame on this screen
-- windows, the bar, the desk, the system menu, cards and popovers alike),
named by its uitree engine's stop id where one drew it; the WM's strip
buttons and taskbar chips; the bar's cells. A modal's stops stand alone
while one shows, and a window's stop counts only where that window is the
one under its centre; a carousel's or a grid's own stop gives way to its
tiles. Then a seeded random pass (`--random`, `--seed`) taps points no
target holds, and names any that changed something.

**A drag** runs along each row whose left and right are its own (a
slider's, a cycle's; `--max-drags` a screen), from just past its middle
to near its end, and its glass is set beside a tap where the drag ended:
`follows` where the two match, `lost` where the drag left the value of
where the finger went down.

**A tap** is the dev channel's (`moy_loop.tap`: the press merged on the
next frame, the release on the one after, through the board's touch
source, as `tools/board.py X tap` taps). It is issued from the end of a
frame, and every frame after it is stamped on the console's clock: `glass`
is the end of the first painted frame from the press on, `done` the end
of the last painted frame on which what the screen holds (its stack,
windows, focus, menus and pages) moved, `long` the longest loop iteration
in the window. A tap that changed nothing -- neither that state, nor the
front buffer's pixels (a CRC over it before and after), nor a setting --
is tapped once more; one the second tap moved is `twice`, one it did not
is `dead`. Serial lines carrying a traceback during a tap are its errors.

**What it leaves.** After each tap that moved something, a setting it
changed is written back and applied as a board's page sync applies one
(`apply_system_keys`; an App permissions switch's record read again by
the console, which holds the records in RAM: `Consent.reload`), the look
it moved put back, and the screen set up again (a popover or a dialog a
page kept is backed out of). The consent records are taken as the walk
starts and given back as it ends (`push_cart.consent_give_back`), which
names any app whose switch a tap left turned. Verbs that
would end the session or change the store are refused while the walk runs
(sleep, reboot, the machine's reset, cart deletes, installs, the Wi-Fi
forget, the USB drive, the look's changes, which write the store's
`custom` theme), each refusal
noted on its tap; the console's volume is held at 0 on the T-Deck and the
CoreS3. The Editor's tabs and Junior are walked on copies of two seed carts
pushed for the walk and removed after it (`SCRATCH`). Every wrapper comes
off at the end and the desk comes back.
"""

import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import push_cart  # noqa: E402
import wm_split  # noqa: E402  (its console half and its Run carry the walk)

# -- the console side ------------------------------------------------------------

DEVICE = r"""
import time, binascii, sys, array, gc
import moy_loop as _L
import ui_host as _UH
import ui_draw as _UD
_T = time.ticks_us
_D = time.ticks_diff

class _TMS:
    pass

TM = getattr(ws, '_tm', None)
if TM is None:
    TM = ws._tm = _TMS()
    TM.installed = False
    TM.hosts = {}
    TM.engines = {}
    TM.blocked = []
    TM.cap = 240
    TM.fe = array.array('i', [0] * TM.cap)     # each frame's end, us from the tap
    TM.fp_ = bytearray(TM.cap)                 # bit 0 painted, bit 1 the state moved
    TM.on = False
    TM.pend = None
    TM.ran = 0

def _tm_fp():
    # what the screen holds, as one string: its stack, windows and their
    # rects, focus, the menus, the open pages and popovers
    wm = ws.wm
    z = getattr(wm, 'z_order', None) or ()
    o = [str(ws.screen), str(getattr(wm, 'focus_key', None))]
    for k in z:
        w = wm.windows.get(k)
        o.append('%s:%d,%d,%d,%d,%d' % (k, w.x, w.y, w.w, w.h, w.saved is not None) if w is not None else k)
    o.append('m%d%d' % (bool(ws.sysmenu.open), bool(ws.confirm.open)))
    try:
        o.append(','.join([l.id for l in wm.visible_stack_rev()]))
    except Exception:
        pass
    sl = getattr(ws, 'settings_layer', None)
    if sl is not None:
        o.append(','.join(getattr(sl, '_stack', ())))
    ea = getattr(ws, 'editor_app', None)
    if ea is not None:
        o.append(str(getattr(ea, 'tab', '')))
    pop = getattr(ws, 'popover', None)
    if pop is not None:
        o.append(str(getattr(pop, 'open', '')) + str(getattr(pop, 'kind', '')))
    o.append(str(getattr(ws, 'about', '')))
    lw = getattr(ws, 'launcher', None)
    if lw is not None:
        o.append(str(getattr(lw, 'tab', '')))
    pj = getattr(ws, 'projects_grid', None)
    if pj is not None:
        o.append(str(getattr(pj, 'tab', '')))
    pg = []
    for e in ws._tm.engines.values():
        try:
            if len(e.pages) > 1 or e.dialog_shown() or e.popover_key():
                pg.append('%d%s%s' % (len(e.pages), e.dialog_shown(), e.popover_key()))
        except Exception:
            pass
    pg.sort()
    o.append(','.join(pg))
    lk = ws.look
    o.append('%s%s%s%s%s' % (lk.font_scale, lk.chrome_scale, lk.theme_name, lk.theme_variant,
                             ws.metric_class))
    return '|'.join(o)

def _tm_buf():
    comp = ws.comp
    comp = getattr(comp, '_c', comp)        # wm_split's present wrapper
    fbs = getattr(comp, '_fbs', None)
    if not fbs:
        return None
    k = len(fbs)
    i = getattr(comp, '_front', None)
    if i is None:
        q = len(getattr(comp, '_pend3', None) or ())
        i = (comp._back - 1 - q) % k if k > 1 else 0
    w = getattr(comp, '_pw', None) or comp._w
    h = getattr(comp, '_ph', None) or comp._h
    return memoryview(fbs[i])[:w * h * 2]

def _tm_px():
    b = _tm_buf()
    return binascii.crc32(b) if b is not None else 0

def _tm_rows():
    s = ws.system
    return dict([(k, s.text(k)) for k in s.keys()])

def _tm_frame(dt):
    S = ws._tm
    n0 = ws.frame_state.frames_drawn
    S.ran = 0
    r = S.of(dt)
    if S.on:
        e = _D(_T(), S.t0)
        i = S.n
        if i < S.cap:
            S.fe[i] = e
            f = (1 if ws.frame_state.frames_drawn != n0 else 0) | S.ran
            fp = _tm_fp()
            if fp != S.last:
                f |= 2
                S.last = fp
            S.fp_[i] = f
            S.n = i + 1
            if f & 1:
                S.lastp = e
        if e >= S.lim or (e >= S.min_us and _D(e, S.lastp) >= S.quiet_us) or S.n >= S.cap:
            S.on = False
            S.done = True
    elif S.pend is not None:
        x, y = S.pend
        S.pend = None
        _L.tap(x, y)
        S.t0 = _T()
        S.n = 0
        S.lastp = 0
        S.on = True
    return r

def _tm_block(o, n, what):
    f = getattr(o, n, None)
    if f is None:
        return
    def g(*a, **k):
        ws._tm.blocked.append(what)
        return None
    try:
        _set(o, n, g)
    except (AttributeError, TypeError):
        ws._ws.wrapped.pop()

def _tm_vol0(orig):
    def g(level=None):
        return orig() if level is None else orig(0)
    return g

def _tm_install(mute):
    S = ws._tm
    if S.installed:
        return
    S.of = ws.frame
    _set(ws, 'frame', _tm_frame)
    def run(self, *a, **k):
        T = ws._tm
        T.hosts[id(self)] = self
        r = S.orun(self, *a, **k)
        T.ran |= 8 if r else 12
        return r
    S.orun = _UH.AppHost.run
    _set(_UH.AppHost, 'run', run)
    try:
        import uitree_c as _UC
        for cls in (_UC.CEngine, _UC.CEditorEngine):
            if 'paint' not in cls.__dict__:
                continue
            def mk(of):
                def paint(self, *a):
                    h = getattr(self, '_ui', None)
                    if h is not None:
                        ws._tm.engines[id(h)] = self
                    return of(self, *a)
                return paint
            _set(cls, 'paint', mk(cls.__dict__['paint']))
    except ImportError:
        pass
    # the verbs a tap must not reach while the walk runs
    sm = ws.menu_ui
    for n in ('_menu_sleep', '_menu_reboot', '_menu_delete_cart'):
        _tm_block(sm, n, 'sysmenu.' + n)
    try:
        import machine
        for n in ('reset', 'soft_reset', 'deepsleep', 'lightsleep'):
            _tm_block(machine, n, 'machine.' + n)
    except ImportError:
        pass
    # by class, so every instance's call is caught: (module, class, verbs)
    for mod, cls, names in (('usb_drive', 'UsbDrive', ('turn_on',)),
                            ('moy_ota', 'OtaUpdater', ('begin', 'begin_download')),
                            ('moy_ota', 'C6Updater', ('begin', 'begin_download')),
                            ('pkg', None, ('install', 'remove')),
                            ('cart_manager', None, ('delete',))):
        m = sys.modules.get(mod)
        if m is None:
            continue
        for cn in ([cls] if cls else dir(m)):
            c = getattr(m, cn, None)
            if not isinstance(c, type):
                continue
            for n in names:
                if n in c.__dict__:
                    _tm_block(c, n, '%s.%s' % (cn, n))
    for mod, names in (('settings_layer', ('clear_core_dump',)), ('settings_ui', ('_forget',))):
        m = sys.modules.get(mod)
        if m is not None:
            for n in names:
                _tm_block(m, n, mod + '.' + n)
    sl = getattr(ws, 'settings_layer', None)
    if sl is not None:
        for n in ('_wifi_forget', 'clear_dump'):
            _tm_block(sl, n, 'settings.' + n)
    wh = getattr(ws, 'webhost', None)
    if wh is not None:
        _tm_block(wh, 'forget', 'webhost.forget')
    # the look's one write path into the store's `custom` theme package
    # (Appearance's accent, tint, wallpaper, frame and fonts): the package
    # is the person's, and a change replaces it
    for o, names in ((getattr(ws, 'look', None), ('change',)),
                     (getattr(ws, 'home', None), ('new_cart_and_edit',)),
                     (getattr(ws, 'carts', None), ('dup', 'delete')),
                     (getattr(ws, 'link', None), ('beam_send',)),
                     (getattr(ws, 'launcher_layer', None), ('_new',)),
                     (getattr(ws, 'projects_layer', None), ('_new',))):
        for n in names:
            if o is not None and hasattr(o, n):
                _tm_block(o, n, '%s.%s' % (type(o).__name__, n))
    if mute:
        for m in list(sys.modules.values()):
            f = getattr(m, 'console_volume', None)
            if f is not None and getattr(m, '__name__', '') != '':
                _set(m, 'console_volume', _tm_vol0(f))
        try:
            import audio_session
            audio_session.console_volume(0)
        except Exception:
            pass
    lk = ws.look
    S.look0 = (lk.font_scale, lk.chrome_scale, lk.theme_name, lk.theme_variant)
    S.class0 = ws.metric_class
    S.installed = True

def _tm_screen():
    S = ws._tm
    S.hosts = {}
    S.engines = {}
    ws.mark_dirty()

def _tm_base():
    S = ws._tm
    S.b_fp = _tm_fp()
    S.b_px = _tm_px()
    S.b_rows = _tm_rows()
    return S.b_fp

def _tm_arm(x, y, lim_ms, quiet_ms):
    S = ws._tm
    S.a_fp = _tm_fp()
    S.a_px = _tm_px()
    S.a_rows = _tm_rows()
    S.last = S.a_fp
    S.lim = lim_ms * 1000
    S.min_us = 350000
    S.quiet_us = quiet_ms * 1000
    S.done = False
    S.blocked = []
    S.pend = (x, y)

def _tm_done():
    return ws._tm.done

def _tm_read():
    S = ws._tm
    n = min(S.n, S.cap)
    fp = _tm_fp()
    rows = _tm_rows()
    moved = [k for k in rows if S.a_rows.get(k) != rows[k]] + [k for k in S.a_rows if k not in rows]
    rb = [k for k in rows if S.b_rows.get(k) != rows[k]] + [k for k in S.b_rows if k not in rows]
    return {'f': [(S.fe[i], S.fp_[i]) for i in range(n)], 'fp0': S.a_fp, 'fp': fp,
            'px': _tm_px() != S.a_px, 'rows': moved, 'rb': rb, 'blocked': list(S.blocked),
            'base': fp == S.b_fp, 'pt': (ws.pointer.x, ws.pointer.y)}

def _tm_rows_back():
    # a setting the tap changed, written back and applied as a page sync
    S = ws._tm
    s = ws.system
    now = _tm_rows()
    keys = []
    for k, v in S.b_rows.items():
        if now.get(k) != v:
            s.set_text(k, v)
            keys.append(k)
    for k in now:
        if k not in S.b_rows:
            s.delete(k)
            keys.append(k)
    if __import__('app_perms').KEY in keys:
        ws.consent.reload()         # the switches' records, which it holds in RAM
    lk = ws.look
    fs, cs, th, tv = S.look0
    if lk.font_scale != fs or lk.chrome_scale != cs or ws.metric_class != S.class0:
        lk.chrome_scale = cs
        lk.set_font_scale(fs, persist=False)
        ws.place_tier()
    if lk.theme_name != th or lk.theme_variant != tv:
        lk.set_theme(th, persist=False, variant=tv)
    if 'pointer' in keys:
        lk.set_pointer(s.get('pointer', ''), persist=False)
    if 'volume' in keys:
        import audio_session
        audio_session.console_volume(int(s.get('volume', 7)))
    if keys:
        ws.spine.apply_system_keys(keys)
    ws.mark_dirty()
    return keys

def _tm_names(h):
    # a uitree engine's stops by their hit boxes, where one drew the host's
    # page: box -> (id, over a dialog or a popover)
    e = ws._tm.engines.get(id(h))
    out = {}
    if e is None:
        return out
    x = getattr(e, '_x', None)
    i = 0
    while x is not None and i < 400:
        try:
            got = x.stop(i)
        except Exception:
            break
        if got is None:
            break
        b = _UD._C.api_hit_box(h.ctx, got[1])
        if b is not None:
            out[tuple(b)] = (got[1], x.stop_over(i))
        i += 1
    return out

def _tm_stops(h, names):
    # (x, y, w, h, flags) of each stop the host's last frame drew
    sb = getattr(_UD._C, 'api_stop_box', None)
    out = []
    if sb is None:
        for b, v in names.items():
            out.append((b[0], b[1], b[2], b[3], 128 if v[1] else 0))
        return out
    i = 0
    while i < 400:
        got = sb(h.ctx, i)
        if got is None:
            break
        out.append(got)
        i += 1
    return out

def _tm_where(h):
    # (window, x, y): where the host's canvas sits on the glass -- a window's
    # content buffer at its content rect, the root canvas (or a view of it)
    # at its origin; None where the canvas is neither
    cv = h._cv
    wm = ws.wm
    for k in (getattr(wm, 'z_order', None) or ()):
        w = wm.windows.get(k)
        c = getattr(getattr(w, 'ctx', None), 'sys_canvas', None)
        if c is not None and c is cv and w.kind != 'desktop':
            r = w.content_rect()
            return (k, r[0], r[1])
    roots = (getattr(wm, 'root_canvas', None), getattr(ws, 'sys_canvas', None))
    if cv is not None and any(cv is r for r in roots if r is not None):
        ox, oy = h._hp[10], h._hp[11]
        for k in (getattr(wm, 'z_order', None) or ()):
            w = wm.windows.get(k)
            # a window's page drawn straight into the root (the WM's direct
            # render), through a viewport at its content rect
            if w is not None and w.kind != 'desktop' and getattr(w, 'ctx', None) is not None:
                r = w.content_rect()
                if (ox | oy) and r[0] == ox and r[1] == oy:
                    return (k, ox, oy)
        return (None, ox, oy)
    if cv is not None and getattr(cv, '_ox', 0) | getattr(cv, '_oy', 0):
        return (None, h._hp[10], h._hp[11])
    return None

def _tm_owner(h):
    e = ws._tm.engines.get(id(h))
    if e is not None:
        m = getattr(getattr(e, 'decl', None), 'module', None)
        m = getattr(m, '__name__', m)
        if m:
            return str(m).split('.')[-1]
    a = getattr(h, 'app', None)
    if a is not None:
        return str(getattr(a, 'id', type(a).__name__))
    return 'host'

def _tm_targets():
    S = ws._tm
    wm = ws.wm
    pw, ph = ws.pointer.w, ws.pointer.h
    desk = getattr(wm, 'has_desk', False)
    out = []
    modal = []
    S.lost = []
    S.slides = []
    for h in list(S.hosts.values()):
        at0 = _tm_where(h)
        if at0 is None:
            S.lost.append(_tm_owner(h))
            continue
        win, ox, oy = at0
        names = _tm_names(h)
        own = _tm_owner(h)
        e = S.engines.get(id(h))
        tiles = _tm_tiles(e, own + (('@' + win) if win else ''), ox, oy) if e is not None else []
        i = 0
        for got in _tm_stops(h, names):
            i += 1
            x, y, w, hh, fl = got
            if fl & 1 or w < 3 or hh < 3:          # a page's own rect; nothing showing
                continue
            if sum(1 for t in tiles if ox + x <= t[3] + t[5] // 2 < ox + x + w
                   and oy + y <= t[4] + t[6] // 2 < oy + y + hh) > 1:
                continue                            # a carousel's or cells' own stop: its tiles are

            cx, cy = ox + x + w // 2, oy + y + hh // 2
            if not (0 <= cx < pw and 0 <= cy < ph):
                continue
            if desk:
                at = wm.window_at(cx, cy)
                if win is not None and at != win:
                    continue
                if win is None and at is not None and not fl & 128:
                    continue
            nm = names.get((x, y, w, hh))
            nm = nm[0] if nm is not None else '#%d' % (i - 1)
            t = ('ui', own + (('@' + win) if win else ''), nm, ox + x, oy + y, w, hh)
            (modal if fl & 128 else out).append(t)
            if fl & 2 and w >= 60:              # STOP_KEEP_LR: a slider's, a cycle's row
                S.slides.append(t)
        if tiles:
            for t in tiles:
                if not desk or wm.window_at(t[3] + t[5] // 2, t[4] + t[6] // 2) == win:
                    out.append(t)
    if modal:
        return modal
    if desk:
        for k in (getattr(wm, 'z_order', None) or ()):
            w = wm.windows.get(k)
            if w is None or w.docked is not None:
                continue
            try:
                for n, r, _side in wm.frame_buttons(w):
                    if wm.window_at(r[0] + r[2] // 2, r[1] + r[3] // 2) == k:
                        out.append(('strip', k, n, r[0], r[1], r[2], r[3]))
            except Exception:
                pass
        try:
            for k, r, _l in wm.chip_rects():
                out.append(('chip', 'bar', k, r[0], r[1], r[2], r[3]))
        except Exception:
            pass
    bl = ws.bar_layer
    # on the desk the glass's bar is the desk's (a window's is in its own
    # content, `_tm_zones`)
    bw = 'desk' if desk else ws.router.bar_where()
    for b in (bl._packed(bw) if bw else ()):
        bx, by = b[1][0], b[1][1]
        for c in b[3]:
            r = c[1]
            if r[2] < 3 or r[3] < 3 or c[0] in ('chips', 'zone'):
                continue
            cx, cy = bx + r[0] + r[2] // 2, by + r[1] + r[3] // 2
            if desk and wm.window_at(cx, cy) is not None:
                continue
            out.append(('bar', bw, str(c[0]), bx + r[0], by + r[1], r[2], r[3]))
    out.extend(_tm_zones(desk))
    return out

def _tm_tiles(e, own, ox, oy):
    # a carousel's or a shelf's cards, each a tile the engine places
    out = []
    a = array.array('i', [0] * 25)
    b = array.array('i', [0] * 4)
    for kind, has, tile in (('tile', 'carousel', 'carousel_tile'), ('card', 'cells', 'cells_tile')):
        f = getattr(e, has, None)
        if f is None:
            continue
        try:
            if not f(a):
                continue
            for i in range(48):
                if getattr(e, tile)(i, b) and b[2] > 2 and b[3] > 2:
                    out.append(('ui', own, '%s/%d' % (kind, i), ox + b[0], oy + b[1], b[2], b[3]))
        except Exception:
            pass
    return out

def _tm_zones(desk):
    # the row a page lends the bar (its tabs, its verbs): each cell the
    # zone's owner hit-tests, on the bar of the home or of a window's strip
    bl = ws.bar_layer
    wm = ws.wm
    out = []
    bw = ws.router.bar_where()
    wheres = [(bw, None)] if bw and bw != 'desk' else []
    if desk:
        z = list(getattr(wm, 'z_order', None) or ())
        wheres = [(k, k) for k in z] + ([('app', z[-1])] if z else [])
    for where, kind in wheres:
        w = wm.windows.get(kind) if kind is not None else None
        if kind is not None and (w is None or w.minimized):
            continue
        # a window's bar is laid out in its own layout context, at its
        # content rect's origin
        if w is not None:
            wm.install_window(w.ctx, w, draws=False)
        try:
            z = bl._zone_owner(where)
            if z is None or not hasattr(z, '_layout'):
                continue
            bars = [(b, bl.lent_zone(where, b)) for b in bl._packed(where)]
            cells = [(b, z._layout(zr)[0]) for b, zr in bars if zr is not None]
        except Exception:
            continue
        finally:
            if w is not None:
                wm.install_window(wm.root_ctx)
        for b, cs in cells:
            ox, oy = (w.content_rect()[:2]) if w is not None else (0, 0)
            ox += b[1][0]
            oy += b[1][1]
            for c in cs:
                if c[1] == 'text':
                    continue
                r = c[0]
                cx, cy = ox + r[0] + r[2] // 2, oy + r[1] + r[3] // 2
                if desk and wm.window_at(cx, cy) != kind:
                    continue
                nm = c[3] if c[3] not in (None, '') else c[2]
                out.append(('zone', where, str(nm), ox + r[0], oy + r[1], r[2], r[3]))
    return out

def _tm_unpop():
    # every recorded page's popover or dialog backed out of: how many
    n = 0
    for e in list(ws._tm.engines.values()):
        try:
            if e.popover_key() or e.dialog_shown():
                e.back()
                n += 1
        except Exception:
            pass
    if n:
        ws.mark_dirty()
    return n

def _tm_reset():
    # the desk as it boots: _ws_close_all's, and what it leaves up
    if getattr(ws, 'about', False):
        try:
            ws.menu_ui.about.close()
        except Exception:
            pass
    lk = getattr(ws, 'link', None)
    if lk is not None and lk.beam_role() is not None:
        lk.beam_stop(ws)
    if ws.play_sheet.open:
        ws.play_sheet.cancel()
    _ws_close_all()

def _tm_uninstall():
    # the walk's state goes whole: what it recorded holds hosts, engines
    # and their canvases (megabytes of PSRAM on a P4)
    global TM
    _ws_uninstall()
    S = getattr(ws, '_tm', None)
    if S is not None:
        S.hosts = {}
        S.engines = {}
    TM = None
    try:
        del ws._tm
    except AttributeError:
        pass
    gc.collect()
"""

# -- the screens -----------------------------------------------------------------

# A screen's setup is console code, each line run on its own; a line `?EXPR`
# is a condition the screen needs (false: skipped on this board).
_RESET = "_tm_reset()\n"

# The carts the Editor's screens are walked on: copies of two seed carts
# under an id and title of their own, pushed for the walk and removed after
# it, so a tap that paints or types writes into neither the seed nor a
# project of the owner's. (seed folder, the copy's folder and id, its title)
SCRATCH = (("moybyte.star_catcher.moy", "user.tap_monkey", "Tap Monkey"),
           ("moybyte.moys_jump.moy", "user.tap_monkey_jr", "Tap Monkey Jr"))


def _app(app_id):
    return _RESET + "?ws.app(%r) is not None\nws.spine.open_app(ws.app(%r))" % (app_id, app_id)


def _settings(page=None):
    s = _RESET + "ws.open_settings()"
    if page:
        s += "\nws.settings_layer.open_page(%r)" % page
    return s


def _home(tab):
    return _RESET + "?not ws.wm.has_desk\nws.launcher_layer.zone_open_tab(%r)" % tab


SCREENS = {
    "desk": _RESET,
    "home_games": _home("games"),
    "home_mine": _home("mine"),
    "home_apps": _home("apps"),
    "home_make": _home("make"),
    "projects": _RESET + "?ws.wm.has_desk\nws.home.open_projects()",
    "settings": _settings(),
    "settings_wifi": _settings("wifi"),
    "settings_bt": _RESET + "?'bt' in ws.settings_layer._settings_rows()\nws.open_settings()\n"
                   "ws.settings_layer.open_page('bt')",
    "settings_tz": _settings("tz"),
    "settings_paired": _settings("paired"),
    "settings_crash": _settings("crash"),
    "settings_achievements": _settings("achievements"),
    "settings_licences": _settings("licences"),
    "settings_log": _settings("log"),
    "settings_permissions": _settings("permissions"),
    "appearance": _settings("appearance"),
    "files": _app("files"),
    "getcarts": _app("getcarts"),
    "storybook": _app("storybook"),
    "calc": _RESET + "?_ws_cart('Calc') is not None\nws.open(_ws_cart('Calc'))",
    "paint": _app("artwork"),
    "myart": _app("myart"),
    "music": _app("jukebox"),
    "terminal": _app("terminal"),
    "notes": _RESET + "?_ws_cart('Notes') is not None\nws.open(_ws_cart('Notes'))",
    "tasks": _RESET + "ws.open_tasks()",
    "editor_cards": _RESET + "ws.open_in_editor(_ws_cart(%r))" % SCRATCH[0][2] + "\nws.editor_app.set_tab('cards')",
    "editor_blocks": _RESET + "ws.open_in_editor(_ws_cart(%r))" % SCRATCH[0][2] + "\nws.editor_app.set_tab('blocks')",
    "editor_code": _RESET + "ws.open_in_editor(_ws_cart(%r))" % SCRATCH[0][2] + "\nws.editor_app.set_tab('code')",
    "editor_paint": _RESET + "ws.open_in_editor(_ws_cart(%r))" % SCRATCH[0][2] + "\nws.editor_app.set_tab('paint')",
    "editor_map": _RESET + "ws.open_in_editor(_ws_cart(%r))" % SCRATCH[0][2] + "\nws.editor_app.set_tab('map')",
    "editor_scene": _RESET + "ws.open_in_editor(_ws_cart(%r))" % SCRATCH[0][2] + "\nws.editor_app.set_tab('scene')",
    "editor_music": _RESET + "ws.open_in_editor(_ws_cart(%r))" % SCRATCH[0][2] + "\nws.editor_app.set_tab('music')",
    "junior": _RESET + "ws.open_in_editor(_ws_cart(%r))" % SCRATCH[1][2],
    "sysmenu": _RESET + "ws.home.open_projects()\nws.system_key()",
    "dialog": _RESET + "ws.home.open_projects()\n"
              "ws.confirm.tell('Measuring', (('the taps', 'plain'),))",
}

ORDER = tuple(SCREENS)

# The screens whose taps write into a project: walked on the SCRATCH carts
# (`--no-edit` leaves them out).
EDITS = tuple(n for n in SCREENS if n.startswith("editor_")) + ("junior",)

# A line the console printed that carries a traceback (the dev channel's own
# replies, `PY ...`, are the walk's and never count).
_TB = re.compile(r"Traceback|Error\b|Exception\b")


# -- the run ---------------------------------------------------------------------

def _boards_mute(board):
    """Whether the board's volume is held at 0 on the bench: the T-Deck and
    the CoreS3 (the owner's rule; the Waveshare and the Elecrow are put
    there by a pass)."""
    return board in ("tdeck", "cores3")


class Monkey:
    def __init__(self, b, board, args):
        self.b = b
        self.board = board
        self.a = args
        self.run = wm_split.Run(b, board)
        self.rng = random.Random(args.seed)

    # -- console plumbing
    def ex(self, code, settle=0.0):
        return self.run.ex(code, settle)

    def val(self, expr):
        return self.run.val(expr)

    def setup(self):
        self.ex(wm_split.DEVICE)
        self.ex(DEVICE)
        if not self.val("hasattr(_UD._C, 'api_stop_box')"):
            print("! this image has no moy_ui.api_stop_box: the uitree engines' stops alone",
                  flush=True)
        self.ex("_tm_install(%r)" % _boards_mute(self.board))
        self.size = tuple(self.val("(ws.pointer.w, ws.pointer.h)") or (0, 0))
        self.desk = bool(self.val("bool(getattr(ws.wm, 'has_desk', False))"))
        print("%s: glass %s, %s" % (self.board, self.size, "windowed desk" if self.desk else "handheld"),
              flush=True)

    def recover(self):
        """After a tap with no reading: where the console lost the walk (a
        panic and its reboot, a VM restart) the board is waited for and the
        walk installed again; the last crash record it names is returned,
        else None."""
        for _ in range(60):
            up = self.b.pyval("hasattr(ws, '_g')", timeout=5)
            if up is not None:
                break
            self.b.drain(2.0)
        if self.b.pyval("hasattr(ws, '_tm')", timeout=10):
            return None
        crash = self.b.pyval("__import__('crash_guard').last_crash()", timeout=10)
        print("  ! the console restarted; last crash %s" % crash, flush=True)
        self.b.drain(3.0)
        self.setup()
        return crash or "no crash record"

    def cleanup(self):
        try:
            self.ex("_tm_reset()", 0.5)
        finally:
            self.ex("_tm_uninstall()")

    def screen_up(self, name):
        """Set the screen up; False where this board lacks it."""
        for step in SCREENS[name].split("\n"):
            if not step:
                continue
            if step.startswith("?"):
                if not self.val(step[1:]):
                    return False
                continue
            if not self.ex(step):
                return False
        self.b.drain(1.2)
        self.ex("_tm_screen()", 0.8)
        return True

    # -- one tap
    def tap(self, x, y):
        lim = self.a.window_ms
        self.ex("_tm_arm(%d, %d, %d, %d)" % (x, y, lim, self.a.quiet_ms))
        n0 = len(self.b.lines)
        self.b.drain(0.5)
        for _ in range(int(lim / 200) + 10):
            if self.val("_tm_done()"):
                break
            self.b.drain(0.2)
        r = self.val("_tm_read()")
        if r is None:
            err = self.b.last_error
            lost = self.recover()
            return {"error": ("the console restarted: %s" % lost) if lost
                    else "no reading: %s" % err}
        errs = [ln for ln in self.b.lines[n0:] if _TB.search(ln) and not ln.startswith("PY ")]
        return measure(r, errs)

    def restore(self, name):
        """Undo what a tap did: a setting it changed written back and the
        look it moved put back (`_tm_rows_back`), the screen set up again
        where it moved."""
        how = []
        keys = self.val("_tm_rows_back()")
        if keys:
            how.append("written back %s" % ",".join(keys))
        # always set up again: a page an app opened inside itself (a
        # licence's text, a folder, a popover of its own) is no state the
        # fingerprint holds, and the next tap must land on the screen as set up
        for _ in range(2):
            self.screen_up(name)
            how.append("set up again")
            if self.val("_tm_fp() == ws._tm.b_fp"):
                break
            if self.val("_tm_unpop()"):
                # a page's popover or dialog outlives its window's close
                self.b.drain(0.4)
                how.append("closed a popover")
                if self.val("_tm_fp() == ws._tm.b_fp"):
                    break
        else:
            how.append("screen differs after setup")
            self.ex("_tm_base()")
        return how

    def drag(self, name, t):
        """A drag along a row whose left and right are its own (a slider, a
        cycle) against a tap where the drag ends: a row that follows the
        finger shows the same glass after both, one that drops the drag
        shows the value of where the finger went down."""
        kind, owner, label, x, y, w, h = t
        cy = y + h // 2
        x0, x1 = x + w * 55 // 100, x + w * 95 // 100
        rec = {"kind": "drag", "owner": owner, "label": label, "box": [x, y, w, h],
               "from": [x0, cy], "to": [x1, cy]}
        base = self.val("_tm_px()")
        try:
            self.b.swipe(x0, cy, x1, cy, frames=10)
        except RuntimeError as e:
            rec.update(verdict="error", error=str(e))
            self.restore(name)
            return rec
        self.b.drain(0.6)
        dragged = self.val("_tm_px()")
        self.restore(name)
        self.ex("_tm_base()")
        r = self.tap(x1, cy)
        tapped = self.val("_tm_px()")
        self.restore(name)
        self.ex("_tm_base()")
        rec["px"] = [base, dragged, tapped]
        rec["verdict"] = ("error" if "error" in r else
                          "inert" if dragged == base and tapped == base else
                          "follows" if dragged == tapped else "lost")
        print("  drag %-8s %-22s %s" % (rec["verdict"], owner[:22], label), flush=True)
        return rec

    def targets(self):
        """The screen's targets, one a centre, keyed (kind, owner, label)."""
        out = {}
        for t in self.val("_tm_targets()") or []:
            k = tuple(t[:3])
            if k not in out and all((u[3] + u[5] // 2, u[4] + u[6] // 2)
                                    != (t[3] + t[5] // 2, t[4] + t[6] // 2) for u in out.values()):
                out[k] = t
        return out

    def walk_screen(self, name):
        out = {"targets": [], "random": []}
        if not self.screen_up(name):
            print("== %s: not on this board" % name, flush=True)
            return None
        self.ex("_tm_base()")
        tg = self.targets()
        keys = list(tg)
        if self.a.max_targets:
            keys = keys[:self.a.max_targets]
        boxes = [t[3:] for t in tg.values()]
        print("== %s: %d targets" % (name, len(keys)), flush=True)
        for key in keys:
            t = tg.get(key)
            if t is None:
                out["targets"].append({"kind": key[0], "owner": key[1], "label": key[2],
                                       "verdict": "gone"})
                continue
            kind, owner, label, x, y, w, h = t
            cx, cy = x + w // 2, y + h // 2
            rec = {"kind": kind, "owner": owner, "label": label, "box": [x, y, w, h],
                   "at": [cx, cy]}
            r = self.tap(cx, cy)
            rec.update(r)
            moved = r.get("changed") or "error" in r
            if not moved:
                self.b.drain(0.3)
                r2 = self.tap(cx, cy)
                rec["second"] = r2
                rec["verdict"] = "twice" if r2.get("changed") else "dead"
                moved = r2.get("changed")
            else:
                rec["verdict"] = "ok" if "error" not in r else "error"
            if moved:
                rec["restore"] = self.restore(name)
                if "set up again" in rec["restore"]:
                    tg = self.targets()
            out["targets"].append(rec)
            print("  " + line(rec), flush=True)
        slides = self.val("ws._tm.slides") or []
        out["drags"] = [self.drag(name, t) for t in slides[:self.a.max_drags]]
        for _ in range(self.a.random):
            for _try in range(50):
                px = self.rng.randrange(0, self.size[0])
                py = self.rng.randrange(0, self.size[1])
                if not any(b[0] <= px < b[0] + b[2] and b[1] <= py < b[1] + b[3] for b in boxes):
                    break
            r = self.tap(px, py)
            rec = {"kind": "random", "owner": name, "label": "%d,%d" % (px, py),
                   "box": [px, py, 1, 1], "at": [px, py]}
            rec.update(r)
            rec["verdict"] = ("inert" if not r.get("changed") else
                              "focus" if _focus_only(r) else "unlisted")
            if r.get("changed") or "error" in r:
                rec["restore"] = self.restore(name)
            out["random"].append(rec)
            if rec["verdict"] == "unlisted":
                print("  " + line(rec), flush=True)
        return out


def _focus_only(r):
    """Whether a tap moved the window focus and nothing else the screen
    holds (a press on the desk or on a window behind)."""
    a, b = r.get("fp0", "").split("|"), r.get("fp", "").split("|")
    if len(a) != len(b) or r.get("rows"):
        return False
    a[1] = b[1] = ""
    return a == b


def measure(r, errs):
    """The tap's figures from its frames, each (end us from the tap, bits):
    1 painted, 2 the screen's state moved, 4 a page began unsettled (its
    picture still changing: a press's mark, a tap's answer), 8 a page began.
    `glass` is the first painted frame, `done` the last painted frame that
    moved the state or drew a page still changing; with neither, a picture
    that changed (a setting's row) shows on the first painted frame a page
    began on."""
    f = r["f"]
    glass = done = None
    longest = 0
    prev = 0
    for e, bits in f:
        longest = max(longest, e - prev)
        prev = e
        if bits & 1 and glass is None and e > 0:
            glass = e
        if bits & 1 and bits & 6:
            done = e
    moved = r["fp"] != r["fp0"]
    painted = [e for e, bits in f if bits & 1]
    for e, bits in f:
        if bits & 2 and not bits & 1:
            # the state moved on an unpainted frame: the next painted one shows it
            later = [p for p in painted if p >= e]
            if later and (done is None or later[0] > done):
                done = later[0]
    changed = moved or r["px"] or bool(r["rows"])
    if done is None and changed:
        began = [e for e, bits in f if bits & 9 == 9]
        done = began[0] if began else (painted[0] if painted else None)
    if not changed:
        done = None
    return {"changed": changed, "moved": moved, "pixels": r["px"], "rows": r["rows"],
            "rows_now": bool(r["rb"]), "glass_ms": _ms(glass), "done_ms": _ms(done),
            "long_ms": _ms(longest), "frames": len(f), "painted": len(painted),
            "blocked": r["blocked"], "errors": errs, "fp0": r["fp0"], "fp": r["fp"],
            "f": [[round(e / 1000.0, 1), bits] for e, bits in f]}


def _ms(us):
    return None if us is None else round(us / 1000.0, 1)


def line(rec):
    t = "%-7s %-22s %-18s" % (rec["verdict"], rec["owner"][:22], str(rec["label"])[:18])
    t += " glass %6s  done %6s  long %6s" % (rec.get("glass_ms"), rec.get("done_ms"),
                                            rec.get("long_ms"))
    if rec.get("blocked"):
        t += "  blocked " + ",".join(rec["blocked"])
    if rec.get("errors"):
        t += "  ERR " + rec["errors"][0][:60]
    if rec.get("restore"):
        t += "  (" + "; ".join(rec["restore"]) + ")"
    return t


# -- the report ------------------------------------------------------------------

def _all(data):
    for sname, s in data["screens"].items():
        if not s:
            continue
        for rec in s["targets"] + s["random"]:
            yield sname, rec


def _cost(rec):
    return max(rec.get("done_ms") or 0, rec.get("glass_ms") or 0)


def report(path, top=25):
    with open(path) as f:
        data = json.load(f)
    b = data["board"]
    out = ["### %s (image %s, %s)" % (b, data.get("image") or "?", data["date"]), ""]
    recs = list(_all(data))
    n = sum(1 for _s, r in recs if r["kind"] != "random")
    out.append("%d targets on %d screens, %d random taps" % (
        n, sum(1 for s in data["screens"].values() if s), len(recs) - n))
    out.append("")
    out.append("| screen | control | verdict | glass ms | done ms | long ms |")
    out.append("|---|---|---|---|---|---|")
    slow = sorted([x for x in recs if x[1].get("changed") or x[1]["verdict"] == "twice"],
                  key=lambda x: -_cost(x[1]))[:top]
    for s, r in slow:
        out.append("| %s | %s %s | %s | %s | %s | %s |" % (
            s, r["owner"], r["label"], r["verdict"], r.get("glass_ms"), r.get("done_ms"),
            r.get("long_ms")))
    odd = [x for x in recs if x[1]["verdict"] in ("twice", "dead", "error", "unlisted")
           or x[1].get("errors") or x[1].get("blocked")]
    if odd:
        out.append("")
        out.append("| screen | control | verdict | note |")
        out.append("|---|---|---|---|")
        for s, r in odd:
            note = []
            if r.get("errors"):
                note.append("error: " + r["errors"][0][:80])
            if r.get("blocked"):
                note.append("refused " + ",".join(r["blocked"]))
            if r["verdict"] == "twice":
                note.append("2nd tap: done %s ms" % r["second"].get("done_ms"))
            out.append("| %s | %s %s | %s | %s |" % (s, r["owner"], r["label"], r["verdict"],
                                                     "; ".join(note)))
    drags = [(sn, r) for sn, sc in data["screens"].items() if sc for r in sc.get("drags", ())]
    if drags:
        out.append("")
        out.append("| screen | dragged row | verdict |")
        out.append("|---|---|---|")
        for sn, r in drags:
            out.append("| %s | %s %s | %s |" % (sn, r["owner"], r["label"], r["verdict"]))
    out.append("")
    out.append("| screen | targets | slowest done ms | median done ms | dead | twice |")
    out.append("|---|---|---|---|---|---|")
    for sname, s in data["screens"].items():
        if not s:
            continue
        t = s["targets"]
        dn = sorted(r["done_ms"] for r in t if r.get("done_ms") is not None)
        out.append("| %s | %d | %s | %s | %d | %d |" % (
            sname, len(t), dn[-1] if dn else "-", dn[len(dn) // 2] if dn else "-",
            sum(1 for r in t if r["verdict"] == "dead"),
            sum(1 for r in t if r["verdict"] == "twice")))
    return "\n".join(out)


def compare(before, after, top=25):
    """Two runs of one board side by side: each control both tapped, by
    the slower of its two `done`, and every verdict that moved."""
    runs = []
    for path in (before, after):
        with open(path) as f:
            runs.append(json.load(f))
    keyed = []
    for d in runs:
        keyed.append({(s, r["kind"], r["owner"], str(r["label"])): r for s, r in _all(d)
                      if r["kind"] != "random"})
    a, b = keyed
    both = [k for k in a if k in b]
    out = ["### %s: %s -> %s" % (runs[0]["board"], runs[0].get("image") or "?",
                                 runs[1].get("image") or "?"), "",
           "| screen | control | before | after |", "|---|---|---|---|"]

    def cell(r):
        if r["verdict"] in ("ok", "twice"):
            return "%s ms%s" % (r.get("done_ms"), "" if r["verdict"] == "ok" else " (twice)")
        return r["verdict"]

    moved = [k for k in both if a[k]["verdict"] != b[k]["verdict"]]
    slow = sorted(both, key=lambda k: -max(_cost(a[k]), _cost(b[k])))[:top]
    for k in slow + [k for k in moved if k not in slow]:
        out.append("| %s | %s %s | %s | %s |" % (k[0], k[2], k[3], cell(a[k]), cell(b[k])))
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--board")
    ap.add_argument("--out", help="the run's directory (BOARD_taps.json)")
    ap.add_argument("--only", default="", help="screens, comma separated")
    ap.add_argument("--skip", default="", help="screens left out, comma separated")
    ap.add_argument("--random", type=int, default=6, help="random taps a screen")
    ap.add_argument("--seed", type=int, default=84)
    ap.add_argument("--max-targets", type=int, default=0, help="at most this many a screen")
    ap.add_argument("--max-drags", type=int, default=4,
                    help="rows a screen dragged along (a slider's, a cycle's)")
    ap.add_argument("--window-ms", type=int, default=3000, help="the longest a tap is watched")
    ap.add_argument("--quiet-ms", type=int, default=300,
                    help="a tap's watch ends after this long with no painted frame")
    ap.add_argument("--no-edit", action="store_true",
                    help="leave the Editor's tabs and Junior out (no scratch carts pushed)")
    ap.add_argument("--image", default="", help="the commit the board's image was built from")
    ap.add_argument("--report", help="a run's file: print its tables")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"),
                    help="two runs' files of one board: their taps side by side")
    a = ap.parse_args()
    if a.report:
        print(report(a.report, a.top))
        return
    if a.compare:
        print(compare(a.compare[0], a.compare[1], a.top))
        return
    if not a.board or not a.out:
        ap.error("--board and --out")
    import board_session
    with board_session.take(a.board, "tools/tap_monkey.py --board %s" % a.board):
        walk(a)
    print("\n" + report(os.path.join(a.out, "%s_taps.json" % a.board), a.top))


def _board(board, *argv):
    return subprocess.run([sys.executable, os.path.join(HERE, "board.py"), board] + list(argv),
                          capture_output=True, text=True)


def scratch_push(board, tmp):
    """The SCRATCH carts pushed: each seed copied under its own id and title."""
    root = os.path.join(os.path.dirname(HERE), "system_carts")
    for seed, ident, title in SCRATCH:
        dst = os.path.join(tmp, ident + ".moy")
        shutil.copytree(os.path.join(root, seed), dst)
        mp = os.path.join(dst, "manifest.json")
        with open(mp) as f:
            man = json.load(f)
        man["id"], man["title"] = ident, title
        man.get("moybyte", {}).pop("system", None)
        man.get("moybyte", {}).pop("order", None)
        with open(mp, "w") as f:
            json.dump(man, f, indent=2)
        got = _board(board, "push", dst)
        if got.returncode:
            raise SystemExit("could not push %s: %s" % (ident, (got.stdout + got.stderr)[-400:]))


def scratch_remove(board):
    got = _board(board, "remove", *[s[1] + ".moy" for s in SCRATCH])
    print(got.stdout.strip(), flush=True)


def walk(a):
    from p4_autotest import P4Board, board_dirs
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, "%s_taps.json" % a.board)
    only = [x.strip() for x in a.only.split(",") if x.strip()]
    skip = [x.strip() for x in a.skip.split(",") if x.strip()]
    names = [n for n in ORDER if (not only or n in only) and n not in skip
             and not (n in EDITS and a.no_edit)]
    edits = any(n in EDITS for n in names)
    tmp = tempfile.mkdtemp(prefix="tap_monkey_")
    data = {"board": a.board, "image": a.image, "date": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "seed": a.seed, "screens": {}}
    try:
        if edits:
            scratch_push(a.board, tmp)
        b = P4Board(wm_split._port(a.board), board_dir=board_dirs()[a.board])
        m = Monkey(b, a.board, a)
        consent = push_cart.consent_take(b)
        try:
            m.setup()
            data["glass"] = m.size
            for name in names:
                data["screens"][name] = m.walk_screen(name)
                with open(path, "w") as f:
                    json.dump(data, f)
        finally:
            try:
                m.cleanup()
                turned = push_cart.consent_give_back(b, consent)
                if turned:
                    data["consent_given_back"] = turned
                    print("! the walk left App permissions switches of %s turned: given back"
                          % ", ".join(turned), flush=True)
            finally:
                b.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        if edits:
            scratch_remove(a.board)
        with open(path, "w") as f:
            json.dump(data, f)
        _board(a.board, "desk")


if __name__ == "__main__":
    main()
