"""The first ten minutes on glass (#129, #354 step 3): the first-run setup a
new console opens on its first frame, walked on the board by the inputs a
person has, to a first thing made -- the on-glass half of
tests/test_first_ten_minutes.py, which walks every step's controls on the
host.

The setup is made due the way a new store's boot makes it (the `setup`
row, `moy_docs.mark_setup`) and opened by the console's own first-frame
check (`Workstation.setup_if_due`). From there every reach is a tap through
the kernel's pointer feed (the dev channel's `tap`) on a control the
surface that drew it says is there, or a key typed into the board's
keyboard source (`InputSource.key`, where its keyboard drivers put theirs)
where no on-screen keyboard came up:

  Hello        Start
  look         kept: Next
  Wi-Fi        Choose a network, a network the board knows that is in range
               (the bench network from MOYBYTE_BENCH_WIFI, typed, where it
               knows none), back on the setup joined, Next; Skip where
               neither is in range
  name         typed, Enter
  password     where none is set: Choose a password, typed twice, back on
               the setup, Next; else Next
  kids desk    left off: Skip
  make         on a desk (`desktop`): Not now, and the desk with nothing
               over it; its Make, Moy's Jump's card, Change, which
               opens the kid's own copy in Editor Junior. Elsewhere: Play
               Moy's Jump, left again, and its card changed: the kid's own
               copy in the full Editor
  first make   Junior: Level 2's rule, A pressed -> jump, in four taps,
               and its Play. The full Editor: Moy's page, his walk's 2 made
               a 4, Play. Either is saved in the copy, the built-in is as
               it was, and the game runs with no error.

THE STORE GOES BACK. What the walk changed is put back in a `finally`:
the name, the `setup` and `starter_copy` rows, the known networks (read and written on the
board, so no password crosses the cable), the password it set (only one
it set: a board with a password keeps it untouched), and the copy, which
goes the way the console removes a cart. A copy of Moy's Jump the store
already held is set aside for the walk, its Junior stars with it, and put
back after it. Nothing is
formatted and the look is never changed."""

import json
import os
import secrets
import time

import glass
from glass import needs, chaos

NAME = "Journey Moy"
# The password the walk chooses where none is set: MOYBYTE_JOURNEY_PASSWORD,
# or one made for this run (the `finally` clears it again).
PASSWORD = os.environ.get("MOYBYTE_JOURNEY_PASSWORD") or "moy" + secrets.token_hex(4)
COPY = "Moy's Jump copy"

# On the board, in the pyexec namespace (`ws._g`): what the walk may change,
# read before it, and the helpers that say where a control is on the glass
# (system canvas rects times the loop's `render_scale`).
_BEFORE = """
import moy_docs as _jdocs
import ssh_service as _jssh
import setup_ui as _jsu
def _jsum(p):
    try:
        h = __import__('hashlib').sha256()
        with open(p, 'rb') as f:
            b = f.read(512)
            while b:
                h.update(b)
                b = f.read(512)
        return __import__('binascii').hexlify(h.digest()).decode()
    except OSError:
        return None
_jjump = ws.home.starter()
_jb = {
    'name': ws.system.get('name'), 'setup': ws.system.get('setup'),
    'starter_copy': ws.system.get('starter_copy'), 'pause_hint': ws.pause_hint,
    'theme': (ws.look.theme_name, ws.look.theme_variant),
    'pw': _jssh.is_set(ws), 'wifi': _jdocs.load_wifi(ws.carts_root),
    'jump': None if _jjump is None else _jsum(_jjump['path'] + '/blocks.json'),
    'windows': list(getattr(ws.wm, 'window_kinds', lambda: [])()),
}
def _jstore(fn):
    g = getattr(ws, 'with_sd', None)
    return fn() if g is None else g(fn)
def _jrescan():
    return len(ws.carts.synced() or ())
def _jaside():
    kept = ws.system.get('starter_copy')
    own = None
    for c in ws.carts.all:
        if kept and str(c.get('path') or '').rstrip('/').rsplit('/', 1)[-1] == kept:
            own = c
    if own is None and _jjump is not None:
        own = ws.home._made_copy(_jjump)
    if own is None:
        return None
    r = str(ws.carts_root).rstrip('/')
    f = str(own['path']).rstrip('/').rsplit('/', 1)[-1]
    try:
        jh = __import__('junior_hints')
    except ImportError:
        jh = None
    stars = None if jh is None else ws.system.get(jh.STARS, None)
    _jb['aside'] = (own['path'], stars.get(own['path']) if isinstance(stars, dict) else None)
    if stars is not None:
        jh.forget(ws.system, own['path'])
    _jstore(lambda: __import__('os').rename(r + '/' + f, r + '/' + f + '.journey'))
    _jrescan()
    return f
def _jhas(f):
    try:
        __import__('os').stat(str(ws.carts_root).rstrip('/') + '/' + f)
        return True
    except OSError:
        return False
def _jback(f):
    r = str(ws.carts_root).rstrip('/')
    _jstore(lambda: __import__('os').rename(r + '/' + f + '.journey', r + '/' + f))
    path, got = _jb['aside']
    if got is not None:
        jh = __import__('junior_hints')
        stars = ws.system.get(jh.STARS, None)
        stars = dict(stars) if isinstance(stars, dict) else {}
        stars[path] = got
        ws.system.set(jh.STARS, stars)
    return _jrescan()
def _jglass(r, ox=0, oy=0):
    if r is None:
        return None
    k = getattr(ws, 'render_scale', 1)
    return [(r[0] + ox) * k, (r[1] + oy) * k, r[2] * k, r[3] * k]
def _jsettings(r):
    w = getattr(ws.wm, 'windows', {}).get('settings')
    if r is None or w is None or not ws.wm.has_desk:
        return _jglass(r)
    cx, cy = w.content_rect()[:2]
    return _jglass(r, cx, cy)
def _jsub(key):
    return _jsettings(ws.settings_layer._sub.box(key))
def _jnet(names):
    nets = ws.settings_layer.wifi_nets
    for row in ws.settings_layer.wifi.engine.s._v['nets']:
        k = int(row.id[3:])
        n = str(nets[k][0]) if k < len(nets) else None
        if n in names and row.name == n[:len(row.name)]:
            return n, _jsub('%s/join' % row.id)
    return None
def _josk():
    o = ws.osk
    if not o.shown:
        return None
    return [_jglass(k[:4]) + [k[4], k[5]] for k in o.keys]
def _jtile(target):
    d = ws.editor_desk
    ox, oy = d._origin()
    for r, t in d.junior_view()._targets:
        if t == target:
            return _jglass(r, ox, oy)
    return None
def _jwalk():
    for i, row in enumerate(ws.block_ui.blocks_ed.rows):
        b = row.block if row.kind == 'block' else None
        if b and b.get('t') == 'call' and b['p'].get('name') == 'walk':
            return i, b['p']['args'][0]
    return None
def _jtab(name):
    import ui_font
    u = ws.block_ui
    fs = u.block_layout.fs
    x, y, _w, h = u._host.box('obj')
    for tag in ['Stage'] + list(u._tags):
        w = ui_font.print_size(tag, fs)[0] + 20 * fs
        if tag == name:
            return _jglass((x + w // 2 - 4, y, 8, h))
        x += w
    return None
def _jrows():
    u = ws.block_ui
    if getattr(u, '_jreal', None) is None:
        real = u._jreal = u.draw_row
        def rec(cv, k, x, y, w, h):
            u._jy = y - k * h
            real(cv, k, x, y, w, h)
        u.draw_row = rec
def _jrow_y(i):
    u = ws.block_ui
    return getattr(u, '_jy', u._host.box('lines')[1]) + i * int(u.s.row_h)
def _jswipe(i):
    u = ws.block_ui
    if not u._host.still():
        return 'moving'
    x, y, w, h = u._host.box('lines')
    top = _jrow_y(i)
    if y <= top and top + int(u.s.row_h) <= y + h:
        return None
    a, b = y + h * 3 // 4, y + h // 4
    if top < y:
        a, b = b, a
    k = getattr(ws, 'render_scale', 1)
    return [(x + w // 2) * k, a * k, b * k]
def _jnumber(i):
    import ui_font
    u = ws.block_ui
    be = u.blocks_ed
    row = be.rows[i]
    b = row.block
    was = ui_font.print_face('ui')
    sg = [r for r in u._seg_layout(b)[0] if r[2]][0]
    ui_font.print_font(was)
    x0 = u._row_x(row) + u._text_off(u._is_hat_block(b)) + sg[3]
    return _jglass((x0, _jrow_y(i), sg[4], int(u.s.row_h)))
def _jcell(v):
    u = ws.block_ui
    p = u.blk_pick
    if p is None or 'geo' not in p:
        return None
    x, y = u._host.box('pick_pad')[:2]
    cx, cy, cw, ch = u._pick_cell(p, v - p['lo'])
    return _jglass((x + cx, y + cy, cw, ch))
def _jplay():
    bl = ws.bar_layer
    bar = bl.cell('menu', 'zone')[0]
    r = ws.editor_app._head().box('play', None, bl.lent_zone('menu', bar))
    return r and _jglass((bar[1][0] + r[0], bar[1][1] + r[1], r[2], r[3]))
def _jkeys():
    for name, kind in (ws.input_kinds or {}).items():
        if kind in ('tdeck', 'keys'):
            return name
    return None
def _jtype(text):
    src = ws.input.source(_jkeys())
    for c in text:
        src.key(ord(c))
def _jicon(label):
    for _k, box, _lr, lab, _c in ws.wm._backdrop_layer._icon_rects():
        if lab == label:
            return _jglass(box)
    return None
def _jproj():
    w = ws.wm.windows.get('projects')
    return None if w is None else w.content_rect()[:2]
def _jcard(title):
    g = ws.projects_grid
    o = _jproj()
    t = [it.get('title') for it in g.items]
    if o is None or title not in t:
        return None
    r = g.tile_rect(t.index(title))
    return r and _jglass(r, o[0], o[1])
def _jverb(verb):
    o = _jproj()
    for v, r, _k in ws.wm.content_for('projects')._desk_buttons():
        if v == verb and o is not None:
            return _jglass(r, o[0], o[1])
    return None
def _jmade():
    p = ws.cart.get('path')
    return None if p is None else (_jsum(p + '/blocks.json'), _jsum(_jjump['path'] + '/blocks.json'))
"""

# What the walk changed, put back: each its own short command, since a
# store write inside a chunked `pyexec` stalls the loop under the upload
# (.claude/rules/testing.md).
_AFTER = (
    "ws.settings_layer.set_name(ws._g['_jb']['name'] or '')",
    "ws._g['_jb']['name'] is not None or ws.system.get('name') is None"
    " or ws.system.delete('name')",
    "ws.system.get('setup') == ws._g['_jb']['setup'] or (ws.system.delete('setup')"
    " if ws._g['_jb']['setup'] is None else ws.system.set('setup', ws._g['_jb']['setup']))",
    "ws.system.get('starter_copy') == ws._g['_jb']['starter_copy'] or"
    " (ws.system.delete('starter_copy') if ws._g['_jb']['starter_copy'] is None"
    " else ws.system.set('starter_copy', ws._g['_jb']['starter_copy']))",
    "ws._g['_jb']['pause_hint'] or (setattr(ws, 'pause_hint', False),"
    " ws.system.delete('pause_hint'))",       # the setup's end made it due
    "ws._g['_jdocs'].load_wifi(ws.carts_root) == ws._g['_jb']['wifi']"
    " or ws._g['_jdocs'].save_wifi(ws._g['_jb']['wifi'], ws.carts_root)",
    "[ws.wm.close_window_kind(k) for k in list(getattr(ws.wm, 'window_kinds', lambda: [])())"
    " if k not in ws._g['_jb']['windows']]",
    "getattr(ws.block_ui, '_jreal', None) is None or delattr(ws.block_ui, 'draw_row')"
    " or delattr(ws.block_ui, '_jreal')",
)


class Walk:
    """The board's glass and keys, and a record of what each step cost."""

    def __init__(self, board):
        self.b = board
        self.taps = 0
        self.keys = 0

    def val(self, expr, timeout=30):
        return self.b.pyval(expr, timeout=timeout, strict=True)

    def until(self, expr, what, timeout=20.0):
        """Polls `expr` on the board until it is truthy; its value."""
        end = time.time() + timeout
        while True:
            got = self.val(expr)
            if got:
                return got
            assert time.time() < end, "%s did not happen in %gs" % (what, timeout)
            self.b.drain(0.2)

    def tap(self, rect, what):
        assert rect, "%s is not on the glass" % what
        x, y, w, h = rect
        self.b.tap(x + w // 2, y + h // 2, settle=0.3)
        self.taps += 1

    def sub(self, key, what):
        # a step's buttons are laid out by the frame that draws it, which can
        # come after the step itself changed: wait for the rect, then tap
        self.tap(self.until("ws._g['_jsub'](%r)" % key, "%s on the glass" % what,
                            timeout=10.0), what)

    def type(self, text, enter=True, clear=0):
        """`text` typed on the on-screen keyboard where one came up, a
        Shift before a capital and the page turned for a digit; else into
        the board's keyboard source, four keys a command. `clear`
        Backspaces first: what the field held."""
        from runtime.console_osk import K_BACK, K_CHAR, K_ENTER, K_PAGE, K_SHIFT, K_SPACE
        self.b.drain(0.3)
        keys = self.val("ws._g['_josk']()")
        if keys is None:
            assert self.val("ws._g['_jkeys']()"), "no on-screen keyboard and no keys to type with"
            text = "\b" * clear + text
            for i in range(0, len(text), 4):
                self.b.pyexec("ws._g['_jtype'](%r)" % text[i:i + 4], strict=True)
                self.b.drain(0.15)
            if enter:
                self.b.pyexec("ws._g['_jtype']('\\r')", strict=True)
            self.keys += len(text) + bool(enter)
            self.b.drain(0.5)
            return

        def find(kind, label=None):
            for k in keys:
                if k[4] == kind and (label is None or k[5] == label):
                    return k[:4]
            return None
        for _ in range(clear):
            self.tap(find(K_BACK), "Backspace")
        for c in text:
            if c == " ":
                self.tap(find(K_SPACE), "the space bar")
                continue
            low = c.lower()
            got = find(K_CHAR, low)
            if got is None:                         # the other page's
                # the bottom row's page key: 123's "ABC", the letters' "123"
                # (123's third row holds a "#+=" page key too)
                # the turned page is the frame's to lay out, which can come
                # after the tap's settle: wait for it
                self.tap(find(K_PAGE, "ABC") or find(K_PAGE, "123"), "the page key")
                end = time.time() + 5.0
                while True:
                    keys = self.val("ws._g['_josk']()")
                    got = find(K_CHAR, low)
                    if got is not None or time.time() > end:
                        break
                    self.b.drain(0.1)
            if c != low:
                self.tap(find(K_SHIFT), "Shift")
            self.tap(got, "the key %r" % low)
        if enter:
            self.tap(find(K_ENTER), "Enter")
        self.b.drain(0.5)


def _bench():
    path = os.environ.get("MOYBYTE_BENCH_WIFI")
    if not path:
        return None
    with open(path) as f:
        nets = json.load(f).get("networks", [])
    want = os.environ.get("MOYBYTE_BENCH_SSID")
    for n in nets:
        if not want or n.get("ssid") == want:
            return n["ssid"], n.get("password") or ""
    return None


def _wifi(w):
    """Choose a network: one the board knows, else the bench's, joined."""
    w.sub("wifi_open", "Choose a network")
    w.until("ws.settings_layer.page == 'wifi'", "Settings' Wi-Fi page")
    w.until("ws.settings_layer.wifi_nets and not ws.settings_layer.wifi_scanning",
            "the networks", timeout=30)
    known = w.val("ws.settings_layer.wifi_known")
    got = w.val("ws._g['_jnet'](%r)" % (list(known),)) if known else None
    typed = None
    if got is None:
        bench = _bench()
        if bench is not None:
            got = w.val("ws._g['_jnet'](%r)" % ([bench[0]],))
            typed = bench[1]
    if got is None:
        w.b.pyexec("ws.settings_layer.back()", strict=True)   # nothing to join: Skip
        w.until("ws.settings_layer.page == 'setup'", "back on the setup")
        return None
    ssid, rect = got
    w.tap(rect, "a network")
    if typed is not None:
        w.until("ws.input_policy.typing()", "the password field typing")
        w.type(typed)
    for expr, what, most in (
            ("ws.wifi.status()[0]", "joined", 45),
            ("ws.settings_layer.page == 'setup' and __import__('setup_ui').s.connected",
             "back on the setup, joined", 20)):
        try:
            w.until(expr, what, timeout=most)
        except AssertionError as e:
            page = w.val("(ws.settings_layer.page, ws.settings_layer.wifi_pick,"
                         " ws.settings_layer.wifi_msg, ws.settings_layer.wifi_joining is None)")
            raise AssertionError("%s: %r tapped, the page %r asks for %r, says %r, "
                                 "its join settled %r" % ((e, ssid) + tuple(page))) from None
    return ssid


def _password(w):
    """A password chosen and typed twice, where the board has none."""
    w.sub("password_open", "Choose a password")
    w.until("ws.settings_layer.page == 'password'", "Settings' Console password page")
    w.b.drain(0.3)
    w.sub("pw", "Password")
    w.until("ws.input_policy.typing()", "the Password field typing")
    w.type(PASSWORD)
    w.until("ws.settings_layer._sub.focused() == 'again'", "on to Again")
    w.sub("again", "Again")
    w.until("ws.input_policy.typing()", "the Again field typing")
    w.type(PASSWORD)
    w.until("__import__('ssh_service').is_set(ws)", "the password set", timeout=30)
    w.until("ws.settings_layer.page == 'setup' and __import__('setup_ui').s.pw_set",
            "back on the setup, set")


def _junior(w):
    """Level 2's gap: a rule, A pressed, its +, jump."""
    w.until("ws.editor_app.playing() and ws._g['_jtile'](('rule', -1, -1))",
            "the game beside the rules")
    w.tap(w.val("ws._g['_jtile'](('rule', -1, -1))"), "+ rule")
    w.until("ws.editor_desk.junior_view().pick is not None", "the triggers")
    w.tap(w.val("ws._g['_jtile'](('pick', 'press:a'))"), "A pressed")
    w.until("[s.when for s in ws.editor_desk.junior_view().strips()]"
            " == ['held:lr', 'press:a', 'always']", "the A rule")
    w.tap(w.val("ws._g['_jtile'](('add', 1, -1))"), "the rule's +")
    w.until("ws.editor_desk.junior_view().pick is not None", "the actions")
    w.tap(w.val("ws._g['_jtile'](('pick', 'jump'))"), "jump")
    w.until("ws.editor_desk.junior_view().pick is None"
            " and ws.editor_desk.junior_view().restarted", "the jump kept, the level restarted")
    w.tap(w.val("ws._g['_jtile'](('play',))"), "Junior's Play")
    w.until("not ws.editor_app.playing() and ws.run.player.ns.get('level') == 1",
            "the game full screen on Level 2")


def _desk(w):
    """Not now, the desk, and Moy's Jump changed from its Projects."""
    w.sub("next", "Not now")
    w.until("'settings' not in ws.wm.windows and ws.wm.desk_open()"
            " and ws.settings_layer.page != 'setup'", "the desk, nothing over it")
    w.tap(w.until("ws._g['_jicon']('Make')", "the desk's Make"), "the desk's Make")
    w.until("ws.projects_grid.tab == 'make' and ws._g['_jcard'](\"Moy's Jump\")",
            "Projects on Make")
    w.tap(w.val("ws._g['_jcard'](\"Moy's Jump\")"), "Moy's Jump's card")
    w.until("(ws.projects_grid.selected() or {}).get('title') == \"Moy's Jump\"",
            "Moy's Jump picked")
    w.tap(w.until("ws._g['_jverb']('change')", "its Change"), "Change")


def _handheld(w):
    """Moy's Jump played from the setup, its built-in, then left, and its
    card changed. The leaving and the Change are the shell's own calls: a
    handheld's hold a key or a button here, which the host walk presses."""
    w.sub("play", "Play Moy's Jump")
    w.until("ws.screen == 'desktop' and ws.run.player.ns.get('level') == 0",
            "Level 1 full screen", timeout=30)
    assert w.val("ws.cart['path'] == ws.home.starter()['path']"), "the built-in, no copy made"
    w.b.leave_cart()
    w.until("ws.screen == 'launcher' and ws.launcher.selected()['title'] == \"Moy's Jump\"",
            "the home on its card")
    w.b.pyexec("ws.home.change_selected()", strict=True)


def _faster(w):
    """Moy's page in the full Editor, his walk's 2 made a 4, and Play."""
    w.until("ws.block_ui._host.box('obj')", "the Blocks page")
    w.b.pyexec("ws._g['_jrows']()", strict=True)     # where the outline's rows draw
    w.tap(w.val("ws._g['_jtab']('moy')"), "the moy tab")
    i, speed = w.until("ws._g['_jwalk']()", "Moy's rules")
    assert speed == 2, speed
    for _ in range(8):                                # a short glass: the row swiped into view
        sw = w.until("ws._g['_jswipe'](%d) != 'moving' and [ws._g['_jswipe'](%d)]" % (i, i),
                     "the outline still")[0]
        if sw is None:
            break
        w.b.swipe(sw[0], sw[1], sw[0], sw[2], frames=12)
    else:
        raise AssertionError("Moy's walk never came into view")
    w.tap(w.val("ws._g['_jnumber'](%d)" % i), "the walk's number")    # the row
    w.tap(w.val("ws._g['_jnumber'](%d)" % i), "the walk's number")    # its picker
    w.until("ws.block_ui.blk_pick is not None", "the number picker")
    w.b.drain(0.4)                                    # where the popover settles
    w.tap(w.until("ws._g['_jcell'](4)", "the picker's cells"), "the picker's 4")
    w.until("ws._g['_jwalk']()[1] == 4", "Moy walking at 4")
    w.tap(w.val("ws._g['_jplay']()"), "the Editor's Play")
    w.until("ws.screen != 'menu' and ws.run.player.ns.get('level') == 0", "the game")


@needs("console", "uitree")
@chaos
def test_the_first_ten_minutes_from_the_setup_to_a_first_make(board):
    import on_glass
    import push_cart as pc
    w = Walk(board)
    assert board.pyexec(_BEFORE, strict=True)
    assert board.pyval("ws._g['_jjump'] is not None", strict=True), "no Moy's Jump on the shelf"
    pw_before = board.pyval("ws._g['_jb']['pw']", strict=True)
    folder = None
    # Make opens a copy of Moy's Jump the store already holds
    # (Home.own_starter), and the walk's own copy takes its path: one there
    # goes aside for the walk with its Editor Junior stars (kept by path), so
    # the first make is a copy of the built-in on any store, and it comes
    # back as it was
    aside = board.pyval("ws._g['_jaside']()", timeout=30, strict=True)
    try:
        board.pyexec("ws.system.set('setup', 'due')\nws.setup_if_due()", strict=True)
        order = w.until("ws.settings_layer.page == 'setup' and ws.settings_layer.setup.order",
                        "the setup over the desk")
        assert board.pyval("ws.system.get('setup')", strict=True) is None, "asked once"

        w.sub("next", "Start")
        w.until("__import__('setup_ui').s.step == 'look'", "the looks")
        w.sub("next", "Next")
        if "wifi" in order:
            w.until("__import__('setup_ui').s.step == 'wifi'", "the Wi-Fi step")
            _wifi(w)
            w.sub("next", "Next")
        if "name" in order:
            w.until("__import__('setup_ui').s.step == 'name' and ws.input_policy.typing()",
                    "the Name field typing")
            w.type(NAME, clear=len(board.pyval("__import__('setup_ui').s.name", strict=True)))
            w.until("ws.system.get('name') == %r" % NAME, "the name kept")
        if "password" in order:
            w.until("__import__('setup_ui').s.step == 'password'", "the password step")
            if not pw_before:
                _password(w)
            w.sub("next", "Next")
        w.until("__import__('setup_ui').s.step == 'kids'", "the kids desk step")
        w.sub("next", "Skip: the full desk")
        assert "make" in order, order
        w.until("__import__('setup_ui').s.step == 'make'", "the Make step")
        if glass.has("desktop"):
            _desk(w)
        else:
            _handheld(w)
        w.until("(ws.cart or {}).get('title') == %r and ws.editor_app is not None" % COPY,
                "the copy",
                timeout=30)
        folder = board.pyval("ws.cart['path'].rstrip('/').rsplit('/', 1)[-1]", strict=True)
        assert board.pyval("ws.carts.is_own(ws.cart)", strict=True), folder
        assert board.pyval("ws.system.get('starter_copy')", strict=True) == folder
        if board.pyval("ws.editor_app.junior", strict=True):
            _junior(w)
        else:
            assert glass.has("fullscreen"), "a desk opens the copy in Junior"
            _faster(w)
        made, built_in = w.until("ws._g['_jmade']()", "the copy's program")
        assert built_in == board.pyval("ws._g['_jb']['jump']", strict=True), \
            "the built-in's blocks.json changed"
        assert made and made != built_in, "the first make is saved in the copy"
        st = board.state()
        board.drain(1.0)
        now = board.state()
        assert now.get("cart") == COPY and now.get("frames", 0) > st.get("frames", 0), \
            "the game runs: %r then %r" % (st, now)
        assert now.get("cart_error") is None
        print("\nthe first ten minutes on %s: %d taps, %d keys" % (glass.BOARD, w.taps, w.keys))
    finally:
        board.leave_cart()
        for line in _AFTER:
            board.pyval(line, timeout=30, strict=True)
        if not pw_before and board.pyval("__import__('ssh_service').is_set(ws)", strict=True):
            board.pyval("__import__('ssh_service').set_password(ws, None)", timeout=30,
                        strict=True)
        if aside and board.pyval("ws._g['_jhas'](%r)" % aside, strict=True):
            folder = aside                # the walk's copy, made where the aside one was
        if folder and (folder == aside or folder not in (board.store_before or ())):
            pc.remove_folders(board, [folder])
        if aside:
            board.pyval("ws._g['_jback'](%r)" % aside, timeout=30, strict=True)
        on_glass._home_desk(board)
    assert board.pyval("ws.system.get('name') == ws._g['_jb']['name']", strict=True)
