# Map (grep -n a name to jump there):
#   _open                    Moy's Jump open in Junior
#   _round                   one round: every page, a game played and left
#   test_junior_opens_plays_and_gives_its_memory_back  ten rounds, and what they keep
#   test_junior_answers_a_finger  a tap's first picture, a scroll's frames
#   test_junior_draws_with_stack_to_spare  the VM's stack under a page's draw
#   test_a_game_made_by_keys_alone_plays_its_last_rule  no finger on the glass
#   test_undo_outlives_the_visit_and_answers_at_once  Undo after a visit, and its time
#   test_an_edit_holds_no_frame  the loop's longest trip after an edit
#   test_a_quick_edit_holds_no_frame_beside_the_save_before_it  two edits in a row
#   test_junior_opens_beside_both_radios_and_music  the memory with all of it on
#   test_a_game_started_after_juniors_is_left_as_it_is  the next game's folder, byte for byte
#   test_an_edit_is_what_plays_from_junior_and_from_the_code_tab  the code a run has, after an edit
#   test_the_editor_saves_into_the_cart_it_shows  three games in windows, on a desk
"""Editor Junior on a handheld (runtime/editors/junior_small.py): every page
opened, a game played and come back from, ten times round, and what that
leaves of the heap, the internal SRAM and the PSRAM; what a page's frame
takes; and the same beside both radios and a song."""

import time

import pytest

import glass
from glass import chaos, needs
from on_glass import RESCAN, _ble, _desk_back, mark_pushed, station_up
from glass.test_sram import MARGIN_KB, _song

ROUNDS = 10
# What a round may keep, a middle one to the last, of the Python heap: a page
# made at its first visit and a picture's cache settle in the first rounds.
KEPT_KB = 24
# ... and of the PSRAM and the heap free together: a native block a round leaves shows here alone.
KEPT_PSRAM_KB = 8
# A tap's first picture of what it opened.
FIRST_MS = 250
# A scroll's middle frame, on the slowest of them.
SCROLL_MS = 40
# The VM's stack a page's draw leaves: a card over it, a cart's name in a message and the
# dev channel each stand a few calls deeper.
STACK_SPARE = 1536
# The longest trip round the console's loop from an edit of Moy's Jump until its
# code is made, the edit's own press included, wherever the carts are. A
# collection alone is 68 ms on the Guition S3, whose carts are on its card, and
# 95 on the CoreS3 late in a session (#389); on the internal flash one erase
# stops both cores (native/moy_store/moy_kvfs.c), and its pass waits it out.
EDIT_MS = 100
# From an edit's press until its picture is on the glass.
EDIT_SEEN_MS = 200
# An Undo from its tap to the end of the picture that shows it, and a whole
# level's, whose files are written before it.
UNDO_MS, UNDO_LEVEL_MS = 350, 1000

_ON_THE_CONSOLE = """
import gc, time, esp32
def _jr_room():
    gc.collect()
    gc.collect()
    s, p = esp32.idf_heap_info(0x804), esp32.idf_heap_info(0x400)
    return (gc.mem_alloc(), gc.mem_free(), sum(x[1] for x in s), max(x[2] for x in s),
            sum(x[1] for x in p), max(x[2] for x in p))
def _jr_frame(n=8):
    # the console's own next `n` draws of the page, each whole, timed into ws._jr_ms
    L, out = ws.junior_layer, []
    real = L.draw
    def draw(dt):
        t = time.ticks_us()
        real(dt)
        out.append(time.ticks_diff(time.ticks_us(), t) / 1000)
        if len(out) < n:
            L._synced = None
            ws.request_frame()
        else:
            del L.draw
            ws._jr_ms = out
    ws._jr_ms = None
    L._synced = None
    L.draw = draw
    ws.mark_dirty()
def _jr_deep():
    # the page's draws with ever more calls under them, till the VM's stack refuses one: the bytes
    # to spare into ws._jr_ms
    import micropython
    L = ws.junior_layer
    real, su = L.draw, micropython.stack_use
    at = [0, su(), 0]
    def under(n, dt):
        if n:
            return under(n - 1, dt)
        at[2] = su()
        real(dt)
    def draw(dt):
        try:
            under(at[0], dt)
        except RuntimeError:            # at the first depth: none to spare
            del L.draw
            L._synced = None
            ws._jr_ms = [at[1] if at[0] else at[2], at[2]]
            ws.request_frame()
            return
        if at[0] == 0:
            at[1] = at[2]
        at[0] += 1
        L._synced = None
        ws.request_frame()
    ws._jr_ms = None
    L.draw = draw
    ws.mark_dirty()
def _jr_watch():
    # every draw of the page from now on, (start, end, a scroll's), and what was taken, ms
    L = ws.junior_layer
    draw, take = L.draw, L.take
    ws._jr_ms = ([], [])
    def drawn(dt):
        t = time.ticks_ms()
        draw(dt)
        ws._jr_ms[0].append((t, time.ticks_ms(), bool(L._host.moved)))
    def taken(t):
        ws._jr_ms[1].append(time.ticks_ms())
        return take(t)
    L.draw, L.take = drawn, taken
def _jr_seen():
    L = ws.junior_layer
    del L.draw, L.take
    return ws._jr_ms
ws._jr_room, ws._jr_frame, ws._jr_watch, ws._jr_seen, ws._jr_deep = _jr_room, _jr_frame, _jr_watch, _jr_seen, _jr_deep
"""
_PAGES = ("rules", "paint", "map", "music")


def _until(board, expr, what, secs=20.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if board.pyval(expr):
            return
        board.drain(0.15)
    raise AssertionError("never %s: %s, %r" % (what, expr, board.state(keys=("stack", "cart_error"))))


def _carts(board):
    """The folder of every cart the console lists."""
    board.pyval(RESCAN, timeout=60)
    return set(board.pyval("[c['path'] for c in ws.carts.all]", timeout=20, strict=True))


def _new_game(board, had):
    """A new Junior game, open in the Editor: its folder, none of `had`."""
    board.pyexec("ws.home.new_kind('junior')", timeout=30, strict=True)
    _until(board, "ws.screen == 'menu' and ws.editor_app.junior and ws.junior_layer.junior is not None",
           "opened a new game")
    path = board.pyval("ws.cart['path']", strict=True)
    assert path not in had, path
    return path


def _game_gone(board, had, path):
    """The game a test made goes, and it alone."""
    _made_off(board, path)
    assert _carts(board) == had


def _take(board, target):
    board.pyexec("ws.junior_layer.take(%r)" % (target,), strict=True)


def _made_off(board, path):
    """The game the check made at `path` (None: none yet) taken off the store."""
    if path is not None:
        import push_cart
        mark_pushed(board, path)
        push_cart.remove_folders(board, [path.rstrip("/").rsplit("/", 1)[-1]])


def _drawn(board):
    """The page's pictures all made."""
    _until(board, "not ws.junior_layer._page().idle_owed", "drew its pictures")


def _open(board):
    """Moy's Jump itself in Junior, no save of it let through."""
    board.pyexec("ws.open_in_editor(ws.home.starter()); ws.run.project.read_only = True", timeout=30,
                 strict=True)
    _until(board, "ws.screen == 'menu' and ws.editor_app.junior"
                  " and ws.junior_layer.junior is not None", "opened Junior")
    _drawn(board)


def _played(board):
    """Play, and back as the pause card's first button goes."""
    _take(board, ("play",))
    _until(board, "ws.screen == 'desktop'", "played")
    board.drain(1.0)
    playing = board.pyval("ws._jr_room()", strict=True)
    assert board.pyval("bool(ws.editor_app.junior_full_back())", strict=True)
    _until(board, "ws.screen == 'menu' and ws.editor_app.junior", "came back")
    return playing


def _row(tag, r):
    print("JUNIOR %-9s heap used %4d free %4d KB, SRAM free %3d largest %3d KB, PSRAM free %4d largest %4d KB"
          % ((tag,) + tuple(v // 1024 for v in r)))


def _round(board, room, say):
    """Junior opened, each page and a picker, Play and back, home."""
    def seen(tag):
        if say:
            _row(tag, room())
            board.pyexec("ws._jr_frame()", strict=True)
            _until(board, "ws._jr_ms is not None", "timed its frames")
            ms = sorted(board.pyval("ws._jr_ms", strict=True))
            print("JUNIOR %-9s frame %.1f ms, worst %.1f" % (tag, ms[len(ms) // 2], ms[-1]))
    _open(board)
    for page in _PAGES:
        _take(board, ("tab", page))
        _drawn(board)
        seen(page)
    _take(board, ("tab", "rules"))
    _take(board, ("rule", -1, -1))
    _drawn(board)
    seen("picker")
    board.pyexec("ws.junior_layer.back()", strict=True)
    playing = _played(board)
    if say:
        _row("playing", playing)
    board.pyexec("ws.home.go_home()", timeout=20, strict=True)
    _until(board, "ws.screen == 'launcher'", "went home")
    board.drain(0.5)


@needs("console", "esp32s3")
def test_junior_opens_plays_and_gives_its_memory_back(board):
    board.pyexec(_ON_THE_CONSOLE, strict=True)
    room = lambda: board.pyval("ws._jr_room()", timeout=20, strict=True)
    home = room()
    _row("home", home)
    left = []
    try:
        for n in range(ROUNDS):
            _round(board, room, n == 0)
            left.append(room())
            _row("left %d" % (n + 1), left[-1])
        assert not board.state(keys=("cart_error",)).get("cart_error")
    finally:
        board.pyexec("ws._jr_room = ws._jr_frame = ws._jr_watch = ws._jr_seen = ws._jr_deep = ws._jr_ms = None", timeout=10)
        board.pyexec("ws.home.go_home()", timeout=20)
        _desk_back(board)
    kept = (left[-1][0] - left[2][0]) // 1024
    assert kept <= KEPT_KB, "Junior keeps %d KB over %d rounds" % (kept, ROUNDS - 3)
    assert left[-1][2] >= left[2][2] - 2048, "internal SRAM not given back"
    # the heap's free bytes with them: a page the heap grew by left PSRAM and is free there
    kept = (left[2][1] + left[2][4] - left[-1][1] - left[-1][4]) // 1024
    assert kept <= KEPT_PSRAM_KB, "Junior keeps %d KB of PSRAM over %d rounds" % (kept, ROUNDS - 3)


def _middle(board, key):
    x, y, w, h = board.pyval("ws.junior_layer.page._ui.box(%r)" % key, strict=True)
    return x + w // 2, y + h // 2


@needs("console", "esp32s3")
def test_junior_answers_a_finger(board):
    """A tap from what it takes to the page drawn, and a swipe's frames."""
    board.pyexec(_ON_THE_CONSOLE, strict=True)
    try:
        _open(board)
        for page in _PAGES[1:] + _PAGES[:1]:
            at = _middle(board, "tab_" + page)
            board.pyexec("ws._jr_watch()", strict=True)
            board.tap(*at)
            _drawn(board)
            draws, took = board.pyval("ws._jr_seen()", strict=True)
            after = [e - took[0] for s, e, _m in draws if s >= took[0]]
            print("JUNIOR tap %-6s first picture %d ms, all of it %d ms" % (page, after[0], after[-1]))
            assert after[0] <= FIRST_MS
        if board.pyval("ws.junior_layer.tall", strict=True):
            return                      # a tall glass shows every sheet whole
        _take(board, ("tab", "map"))
        _take(board, ("levels",))
        _drawn(board)
        board.pyexec("ws._jr_watch()", strict=True)
        board.swipe(160, 200, 160, 80, frames=30)
        board.drain(0.5)
        draws = board.pyval("ws._jr_seen()", strict=True)[0]
        # the frames that moved the cards: past the list's end nothing moves
        gaps = sorted(b[0] - a[0] for a, b in zip(draws, draws[1:]) if a[2] and b[2])
        cost = sorted(e - s for s, e, m in draws if m)
        assert gaps, "the swipe moved nothing"
        print("JUNIOR swipe: %d of %d frames move it, one every %d ms (worst %d), its draw %d ms (worst %d)"
              % (len(cost), len(draws), gaps[len(gaps) // 2], gaps[-1], cost[len(cost) // 2], cost[-1]))
        assert gaps[len(gaps) // 2] <= SCROLL_MS
    finally:
        board.pyexec("ws._jr_room = ws._jr_frame = ws._jr_watch = ws._jr_seen = ws._jr_deep = ws._jr_ms = None", timeout=10)
        board.pyexec("ws.home.go_home()", timeout=20)
        _desk_back(board)


@chaos
@needs("console", "esp32s3")
def test_junior_draws_with_stack_to_spare(board):
    """Each page, its words out and the keys' ring on it, and the sheets;
    under the chaos lever's `refuse` each strip drawn without its picture."""
    board.pyexec(_ON_THE_CONSOLE, strict=True)
    left = {}

    def deep(name):
        _drawn(board)
        board.pyexec("ws._jr_deep()", strict=True)
        _until(board, "ws._jr_ms is not None", "ran out of stack")
        base, last = board.pyval("ws._jr_ms", strict=True)
        left[name] = last - base
        print("JUNIOR stack %-8s %5d bytes to spare" % (name, last - base))
        _drawn(board)
    try:
        _open(board)
        board.pyexec("ws.junior_layer.words(); ws.junior_layer.junior.keys = True", strict=True)
        for page, sheet in (("rules", ("rule", -1, -1)), ("paint", ("pics",)), ("map", ("levels",)), ("music", None)):
            _take(board, ("tab", page))
            deep(page)
            if sheet is not None:
                _take(board, sheet)
                deep(sheet[0])
                board.pyexec("ws.junior_layer.back()", strict=True)
        assert not board.state(keys=("cart_error",)).get("cart_error")
    finally:
        board.pyexec("ws._jr_room = ws._jr_frame = ws._jr_watch = ws._jr_seen = ws._jr_deep = ws._jr_ms = None", timeout=10)
        board.pyexec("ws.home.go_home()", timeout=20)
        _desk_back(board)
    assert min(left.values()) >= STACK_SPARE, left


_KEYS = """
def _jr_key(name, code):
    # a keyboard's press: a button held 60 ms, a letter's code
    import moybyte
    src = ws.input.source('ble')
    if code:
        src.key(code)
    if name:
        src.set_button(name, True)
        # the shell's own, so a press that ends what is in front is let go too
        __import__('devices').as_shell(lambda: moybyte.WAKES.after(60, lambda: src.set_button(name, False)))
ws._jr_key = _jr_key
"""


@needs("console", "esp32s3")
def test_a_game_made_by_keys_alone_plays_its_last_rule(board):
    """Home's Make tab, someone drawn, stood in the level and told to walk,
    Play pressed the moment the rule is made; Moy's key leads the ring."""
    board.pyexec(_KEYS, strict=True)
    codes = {"a": ("run", 13), "moy": ("", ord("m")), "tab": ("", ord("e"))}

    def press(name, wait=0.3):
        board.pyexec("ws._jr_key(%r, %d)" % codes.get(name, (name, 0)), strict=True)
        board.drain(wait)

    def hand(want):
        """Moy's key to what his hand points at, `want`, and A on it."""
        _until(board, "ws.junior_layer._hinted() == %r" % (want,), "had Moy's hand on %r" % (want,))
        press("moy", 0.6)
        if want[0] != "tab":
            press("a", 0.3)
    was = board.pyval("sorted([c['path'] for c in ws.carts.all if c.get('path')])", strict=True)
    path = None
    try:
        for _ in range(5):
            if board.pyval("ws.launcher.tab") == "make":
                break
            press("tab", 0.5)
        board.pyexec("ws.launcher.sel = 0", strict=True)    # New: the tab keeps the tile it was left on
        press("a", 0.8)
        press("a", 0.5)
        _until(board, "ws.screen == 'menu' and ws.editor_app.junior and ws.junior_layer.junior is not None",
               "opened a new game")
        path = board.pyval("ws.cart['path']", strict=True)
        if path in was:
            path = None
        assert path, "the tile opened a game the store had"
        _drawn(board)
        hand(("tab", "paint"))
        for step in ("right", "right", "right", "down", "down", "down", "left", "left", "left", "up", "up"):
            press("a")
            press(step)
        hand(("tab", "map"))
        _drawn(board)
        for _ in range(12):
            if board.pyval("ws.junior_layer.page._focus_key()", strict=True) == "grid":
                break
            press("up")
        press("a", 0.6)
        hero = board.pyval("ws.junior_layer.junior.hero()", strict=True)
        hand(("tab", "rules"))
        for want in (("rule", -1, -1), ("pick", "held:lr"), ("add", 0, -1), ("pick", "walk"), ("play",)):
            hand(want)
        _until(board, "ws.screen == 'desktop'", "played")
        at = "next(iter(ws.run.player.world.each(%r))).x" % hero
        x = board.pyval(at, strict=True)
        board.pyexec("ws.input.source('ble').set_button('right', True)", strict=True)
        board.drain(0.6)
        assert board.pyval(at, strict=True) > x
    finally:
        board.pyexec("for n in ws.input.source('ble').held_names(): ws.input.source('ble').set_button(n, False)\n"
                     "ws._jr_key = None")
        board.pyexec("ws.home.go_home()", timeout=20)
        _desk_back(board)
        _made_off(board, path)


_SAVES = """
def _jr_saves():
    # what each save of Junior's takes from now on, ms, into ws._jr_ms2
    import time
    j = ws.junior_layer.junior
    real, ws._jr_ms2 = j._save, []
    def save():
        t = time.ticks_ms()
        real()
        ws._jr_ms2.append(time.ticks_diff(time.ticks_ms(), t))
    j._save = save
_jr_saves()
"""


@needs("console", "esp32s3")
def test_undo_outlives_the_visit_and_answers_at_once(board):
    """A new game edited on every page and closed; opened again, Undo takes
    all of it back, a step a tap, and Redo brings it again."""
    # a sum of each: a text of the pictures' bytes takes the console seconds
    look = ("[__import__('binascii').crc32(b) for b in (repr([s.when for s in __import__('junior_rules').strips("
            "ws.junior_layer.junior.program(), '')]).encode(),"
            " ws.run.project.sheet.pix, ws.run.project.tilemap.cells, ws.run.project.flags,"
            " repr(sorted(ws.junior_layer.junior.musicview().song().items())).encode())]")
    j = "ws.junior_layer.junior"
    edits = (("a rule", j + ".edit(__import__('junior_rules').add_rule, '', 'press:b')"),
             ("a stamp", j + ".did(%s.mapview().put(0, 3, 3))" % j),
             ("a drum", "ws.junior_layer.take(('drum', 1))"),
             ("a level", j + ".did(%s.mapview().add_level())" % j))
    board.pyexec(_ON_THE_CONSOLE, strict=True)

    def step(redo):
        """A tap of the arrow: how long till its picture stood, and what the game is then."""
        board.pyexec("ws._jr_watch()", strict=True)
        _take(board, ("undo", redo))
        board.drain(0.5)
        draws, took = board.pyval("ws._jr_seen()", strict=True)
        assert took and [e for _s, e, _m in draws if e >= took[0]]
        ms = min(e for _s, e, _m in draws if e >= took[0]) - took[0]
        board.drain(6.0)                        # its files, at the quiet moment
        return ms, board.pyval(look, strict=True)
    had, path = _carts(board), None
    try:
        path = _new_game(board, had)
        _drawn(board)
        board.pyexec(_SAVES, strict=True)
        was = [board.pyval(look, strict=True)]
        for name, edit in edits:
            board.pyexec(edit, timeout=20, strict=True)
            board.drain(1.0)
            was.append(board.pyval(look, strict=True))
            assert was[-1] != was[-2], name
            print("JUNIOR %s: saved in %r ms" % (name, board.pyval("ws._jr_ms2[-1:]", strict=True)))
        board.pyexec("del ws.junior_layer.junior._save", strict=True)
        board.pyexec("ws.home.go_home()", timeout=20, strict=True)
        _desk_back(board)
        board.pyexec("ws.open_in_editor([c for c in ws.carts.all if c['path'] == %r][0])" % path, timeout=30,
                     strict=True)
        _until(board, "ws.screen == 'menu' and ws.editor_app.junior", "opened it again")
        _drawn(board)
        slow = []
        for redo, order in ((False, range(len(edits) - 1, -1, -1)), (True, range(1, len(edits) + 1))):
            for k in order:
                ms, now = step(redo)
                print("JUNIOR %s %s: %d ms" % ("Redo of" if redo else "Undo of", edits[k - redo][0], ms))
                assert now == was[k], edits[k - redo][0]
                slow.append((ms, UNDO_LEVEL_MS if edits[k - redo][0] == "a level" else UNDO_MS))
        assert all(ms <= most for ms, most in slow), slow
    finally:
        board.pyexec("ws._jr_room = ws._jr_frame = ws._jr_watch = ws._jr_seen = ws._jr_deep = None", timeout=10)
        board.pyexec("ws._jr_ms = ws._jr_ms2 = None", timeout=10)
        board.pyexec("ws.home.go_home()", timeout=20)
        _desk_back(board)
        _game_gone(board, had, path)


_PASSES = """
import time
def _jr_pass():
    # from here on, ms: every trip round the loop, its input and its frame,
    # into ws._jr_ms with the collections' part of it, the frames it drew, whether
    # a save was on its way and the areas the heap grew by; from an edit's press
    # until the picture that shows it is on the glass, into ws._jr_seen
    out, seen, real, keys, fs = [], [], ws.frame, ws.router.handle_input, ws.frame_state
    at = [0, None, 0]               # this trip's start, the press's, the frames drawn before it
    was = [0, 0, 0]                 # ... and its collections', frames' and growths' counts
    import gc
    def handle_input():
        # the last picture's flush was waited out before this call
        was[:] = gc.pauses()[1], fs.frames_drawn, gc.grows()[1]
        t = time.ticks_us()
        if at[1] is not None and fs.frames_drawn > at[2]:
            seen.append(time.ticks_diff(t, at[1]) / 1000)
            at[1] = None
        at[0] = t
        keys()
    def frame(dt):
        real(dt)
        ms = time.ticks_diff(time.ticks_us(), at[0]) / 1000
        out.append((ms, (gc.pauses()[1] - was[0]) / 1000, fs.frames_drawn - was[1],
                    ws.run.project.saver_busy(), gc.grows()[1] - was[2]))
    ws.frame, ws.router.handle_input = frame, handle_input
    ws._jr_ms, ws._jr_seen, ws._jr_at = out, seen, at
ws._jr_pass = _jr_pass
def _jr_jump():
    # the open game's rules become Moy's Jump's, the longest there are
    import moy_catalogue as mc
    be = ws.block_ui.blocks_ed
    p = mc.load(ws.home.starter()['h'])['blocks']
    be._record()
    be.program = {k: v for k, v in p.items() if k not in ('made', 'owed')}
    be.dirty = True
    be.reflow()
    ws.junior_layer.junior.changed()
ws._jr_jump = _jr_jump
def _jr_edit(key):
    # a rule added as the picker adds it, where the next frame's press lands
    L, at = ws.junior_layer, ws._jr_at
    real = L.handle_input
    def press(i):
        L.handle_input = real
        at[1:] = at[0], ws.frame_state.frames_drawn
        L.junior.edit(__import__('junior_rules').add_rule, '', key)
        return real(i)
    L.handle_input = press
ws._jr_edit = _jr_edit
"""


@needs("console", "esp32s3")
def test_an_edit_holds_no_frame(board):
    """An edit of a game as long as Moy's Jump: its blocks written and its code
    made as the kid goes on, no trip round the console's loop long, the
    press's own included, and the picture soon after the press."""
    p = "ws.run.project"
    done = "not %s.code_owed() and not %s.saver_busy()" % (p, p)
    board.pyexec(_PASSES, strict=True)
    had, path = _carts(board), None
    try:
        path = _new_game(board, had)
        _drawn(board)
        board.pyexec("ws._jr_jump()", timeout=20, strict=True)
        board.drain(1.0)
        _until(board, done, "made the code", 60)
        board.pyexec("ws._jr_pass()", strict=True)
        worst, seen = [], []
        for key in ("press:b", "press:x", "press:y"):
            board.pyexec("del ws._jr_ms[:]\ndel ws._jr_seen[:]", strict=True)
            t = time.monotonic()
            board.pyexec("ws._jr_edit(%r)" % key, timeout=20, strict=True)
            board.drain(1.0)
            _until(board, done, "made the code", 60)
            ms = sorted(board.pyval("ws._jr_ms", strict=True))[::-1]
            (pic,) = board.pyval("ws._jr_seen", strict=True)
            print("JUNIOR an edit: longest trips (ms, collecting, frames, a save on its way, areas grown) "
                  "%r of %d, seen after %.0f ms, the code after %.1f s"
                  % (ms[:6], len(ms), pic, time.monotonic() - t))
            worst.append(ms[0][0])
            seen.append(pic)
        assert max(worst) <= EDIT_MS, worst
        assert max(seen) <= EDIT_SEEN_MS, seen
    finally:
        board.pyexec("del ws.frame, ws.router.handle_input", timeout=10)
        board.pyexec("ws._jr_pass = ws._jr_jump = ws._jr_edit = ws._jr_ms = ws._jr_seen = ws._jr_at = None", timeout=10)
        board.pyexec("ws.home.go_home()", timeout=20)
        _desk_back(board)
        _game_gone(board, had, path)


@needs("console", "esp32s3")
def test_a_quick_edit_holds_no_frame_beside_the_save_before_it(board):
    """Edits a second or a few apart, each beside the save or the making of the one before: no trip
    round the console's loop longer than an edit's alone, for the saver begins no flash write till
    the edit is on the glass (native/moy_store/moy_vol.h, THE HUSH). On a card the edit's own save
    waits for the file the saver has open there, the picture already shown."""
    if board.pyval("str(ws.carts_root)", strict=True).startswith("/sd"):
        pytest.skip("the carts are on the card")
    p = "ws.run.project"
    done = "not %s.code_owed() and not %s.saver_busy()" % (p, p)
    board.pyexec(_PASSES, strict=True)
    had, path = _carts(board), None
    try:
        path = _new_game(board, had)
        _drawn(board)
        board.pyexec("ws._jr_jump()", timeout=20, strict=True)
        board.drain(1.0)
        _until(board, done, "made the code", 60)
        board.pyexec("ws._jr_pass()", strict=True)
        worst, seen = [], []
        for k, wait in enumerate((2.8, 3.2, 3.4, 3.8, 1.0, 2.3, 2.9, 1.3, 1.7, 2.6, 1.6, 1.8)):
            board.pyexec("del ws._jr_ms[:]\ndel ws._jr_seen[:]", strict=True)
            board.pyexec("ws._jr_edit('press:%s')" % "bxy"[k % 3], timeout=20, strict=True)
            board.drain(wait)
            worst.append(max(board.pyval("ws._jr_ms", strict=True))[0])
            seen += board.pyval("ws._jr_seen", strict=True)
        print("JUNIOR quick edits: longest trips %r ms, seen after %r ms"
              % ([round(ms) for ms in worst], [round(ms) for ms in seen]))
        assert max(worst) <= EDIT_MS, worst
        _until(board, done, "made the code", 60)
    finally:
        board.pyexec("del ws.frame, ws.router.handle_input", timeout=10)
        board.pyexec("ws._jr_pass = ws._jr_jump = ws._jr_edit = ws._jr_ms = ws._jr_seen = ws._jr_at = None", timeout=10)
        board.pyexec("ws.home.go_home()", timeout=20)
        _desk_back(board)
        _game_gone(board, had, path)


@needs("console", "net", "ble", "media", "speaker", "esp32s3")
def test_junior_opens_beside_both_radios_and_music(board):
    """The most the console holds under it: Bluetooth, Wi-Fi and a song."""
    ble, dip = _ble(board), "__import__('moy_kernel').sram_dip"
    song = str(board.pyval("str(ws.carts_root)", strict=True)).rsplit("/", 1)[0] + "/_glass_song.mp3"
    was_ble = board.pyval("bool(getattr(%s, 'available', False))" % ble, strict=True)
    _song(board, song)
    board.pyexec(_ON_THE_CONSOLE, strict=True)
    room = lambda: board.pyval("ws._jr_room()", timeout=20, strict=True)
    try:
        if not was_ble:
            assert board.pyval("%s.start()" % ble, timeout=30) is True, "Bluetooth did not start"
        board.pyexec("ws.spine.wifi_hold('dev')", timeout=20, strict=True)
        board.drain(4.0)
        assert station_up(board) is True, "Wi-Fi did not start"
        board.pyexec("__import__('dev_media').play(%r, then=[%r] * 9)" % (song, song), strict=True)
        board.drain(2.0)
        _row("beside", room())
        refused = board.pyval(dip + "()[3]", strict=True)
        assert board.pyval(dip + "(True)", strict=True) is True
        _round(board, room, True)
        least, block = board.pyval(dip + "()", strict=True)[:2]
        print("JUNIOR beside both radios and music: least SRAM %d KB, block %d KB"
              % (least // 1024, block // 1024))
        _row("after", room())
        assert board.pyval(dip + "()[3]", strict=True) == refused, "internal memory was refused"
        assert least >= MARGIN_KB * 1024
        assert not board.state(keys=("cart_error",)).get("cart_error")
    finally:
        board.pyval(dip + "(False)", timeout=10)
        board.pyexec("__import__('dev_media').stop()", timeout=20)
        board.pyexec("ws.spine.wifi_release('dev')", timeout=20)
        if not was_ble:
            board.pyval("%s.stop()" % ble, timeout=30)
        board.pyexec("__import__('os').remove(%r)" % song, timeout=10)
        board.pyexec("ws._jr_room = ws._jr_frame = ws._jr_watch = ws._jr_seen = ws._jr_deep = ws._jr_ms = None", timeout=10)
        board.pyexec("ws.home.go_home()", timeout=20)
        _desk_back(board)


# A game of the user's own with no block in it: what its first start finds in a sprite it then
# draws over, and how often it started.
FOREIGN = {
    "lua": ("main.lua", "function _init() found = sget(8, 0) sset(8, 0, 5) end\n"
                        "function _update(dt) end\nfunction _draw() cls(1) end\n",
            "ws.run.player.lua.get_global('found')"),
    "python": ("main.py", "found = None\ndef _init():\n    global found\n"
                          "    found = sget(8, 0)\n    sset(8, 0, 5)\n"
                          "def _update(dt):\n    pass\ndef _draw():\n    cls(1)\n",
               "ws.run.player.ns['found']"),
}
FOREIGN_TITLE = "Glass Foreign"
# every file of a cart's folder but the compiled copy a run leaves there
_FOLDER = ("(lambda d: [(f, __import__('binascii').crc32(open(d + '/' + f, 'rb').read())) "
           "for f in sorted(__import__('os').listdir(d)) if f[-7:] != '.moybak' and f[0] != '.' "
           "and f[-4:] != '.mpy' "
           "and '.' in f])(%r)")


def _home_back(board):
    """Wait until the console shows its home again, a launcher or a desk."""
    _until(board, "set(ws.wm.stack.kinds()) <= {'launcher', 'desk'}", "came home")


@needs("console", "lua")
@pytest.mark.parametrize("over", [False, True], ids=["from_home", "over_junior"])
@pytest.mark.parametrize("runtime", ["lua", "python"])
def test_a_game_started_after_juniors_is_left_as_it_is(board, tmp_path, runtime, over):
    """Moy's Jump played in Junior, then a game off the shelf, from the home or with Junior still
    open: it starts once, its folder keeps every byte, and started again it finds its own sprites,
    the Editor's sheet read between (Player.watch, ProjectStore.play_sheet)."""
    import push_cart
    main, src, found = FOREIGN[runtime]
    local = tmp_path / "glass_foreign.moy"
    local.mkdir()
    (local / main).write_text(src, encoding="utf-8")
    (local / "sprites.moygfx").write_text(("0" * 128 + "\n") * 128, encoding="utf-8")
    (local / "manifest.json").write_text(
        '{"format": "moy-1", "title": "%s", "version": 1, "main": "%s", "runtime": "%s", "fps": 30}'
        % (FOREIGN_TITLE, main, runtime), encoding="utf-8")
    push_cart.push_folder(board, glass.BOARD_DIR, str(local), local.name)
    try:
        board.pyval(RESCAN, timeout=60)
        path = board.pyval("[c['path'] for c in ws.carts.all if c.get('title') == %r][0]"
                           % FOREIGN_TITLE, strict=True)
        was = board.pyval(_FOLDER % path, timeout=20, strict=True)
        board.pyexec("ws.open_in_editor(ws.home.starter()); ws.run.project.read_only = True",
                     timeout=30, strict=True)
        _until(board, "ws.editor_app.junior", "opened Junior")
        if not board.pyval("ws.editor_app.playing()", strict=True):
            board.pyexec("ws.defer(ws.editor_app.junior_play)", strict=True)
        _until(board, "ws.run.player.watch is not None", "played in Junior")
        board.drain(1.0)
        if not over:
            board.pyexec("ws.home.go_home()", timeout=20, strict=True)
            assert board.pyval("ws.run.player.watch is None and not ws.editor_app.junior", strict=True)
        starts = board.pyval("ws.run.player._run_seq", strict=True)
        board.cmd("run %s" % FOREIGN_TITLE, wait_for="REMOTE run", timeout=20)
        board.drain(4.0)
        assert not board.state(keys=("cart_error",)).get("cart_error")
        assert board.pyval("ws.run.player.watch is None and not ws.editor_app.junior", strict=True)
        found = "(ws.run.player._run_seq, %s)" % found
        now = board.pyval(found, strict=True)
        # over Junior on a desk the game has a run of its own, whose count begins again
        assert now[1] == 0 and (now[0] == starts + 1 or over and now[0] == 1), "started once"
        starts = now[0] - 1
        assert board.pyval("ws.run.project.sheet.pix[8]", strict=True) == 0, "the Editor's is clean"
        for n in (2, 3):
            board.pyexec("ws.restart()", timeout=20, strict=True)
            board.drain(0.5)
            assert board.pyval(found, strict=True) == (starts + n, 0), "its own sprites again"
        board.pyexec("ws.home.go_home()", timeout=20, strict=True)
        board.drain(1.0)
        assert board.pyval(_FOLDER % path, timeout=20, strict=True) == was
    finally:
        board.pyexec("ws.home.go_home()", timeout=20)
        push_cart.remove_folders(board, [local.name])
        _home_back(board)


_CODE = """
def _jr_code():
    # main.py three ways, a checksum each: the run's, the file's, what the blocks make now
    import binascii, blocks, moy_carts
    c = ws.run.project.cart
    with open(c['path'] + '/main.py', 'rb') as f:
        on_card = binascii.crc32(f.read())
    made = blocks.compile_blocks(moy_carts.program_of(c['blocks']))
    ws._jr_crc = (binascii.crc32((c.get('src') or '').encode()), on_card, binascii.crc32(made.encode()), len(made))
ws._jr_code = _jr_code
"""


@needs("console")
def test_an_edit_is_what_plays_from_junior_and_from_the_code_tab(board):
    """A rule added and Play at once, before its code is made, then once it is, then from the Code tab: each
    runs the code the blocks make, the file's too, with its hero resting where it did."""
    board.pyexec(_CODE, strict=True)
    had, path, seen = _carts(board), None, []
    junior = "ws.editor_app._junior()"          # a handheld's or the desk Editor's
    shown = "ws.editor_app.junior and 'menu' in (ws.screen, ws.wm.input_holder())"

    def plays(what):
        _until(board, "ws.run.player.world is not None and ws.run.player.cart_error is None"
                      " and not ws.run.project.code_owed()", "played " + what)
        board.drain(3.0)                # the hero has landed
        board.pyexec("ws._jr_code()", timeout=20, strict=True)
        crc = board.pyval("ws._jr_crc", strict=True)
        at = board.pyval("(lambda h: (h.x, h.y))(next(iter(ws.run.player.world.each(%r))))" % hero, strict=True)
        print("JUNIOR plays %s: code %08x of %d bytes, the hero at %r" % (what, crc[0], crc[3], at))
        assert crc[0] == crc[1] == crc[2], (what, crc)
        assert not board.state(keys=("cart_error",)).get("cart_error")
        seen.append((crc[0], at))

    try:
        board.pyexec("ws.home.new_kind('junior')", timeout=30, strict=True)
        _until(board, "%s and %s is not None" % (shown, junior), "opened a new game")
        new = board.pyval("ws.cart['path']", strict=True)
        assert new not in had, new
        path = new
        board.drain(2.0)
        hero = board.pyval(junior + ".hero()", strict=True)
        board.pyexec("(lambda j, m: (setattr(m, 'stamp', j.hero()), j.did(m.put(0, 3, 3))))"
                     "(%s, %s.mapview())" % (junior, junior), timeout=20, strict=True)
        for what, key, wait in (("at once", "press:b", 0), ("made", "press:x", 9)):
            board.pyexec("%s.edit(__import__('junior_rules').add_rule, '', %r)" % (junior, key),
                         timeout=20, strict=True)
            board.drain(wait)
            board.pyexec("ws.defer(ws.editor_app.junior_play)", strict=True)
            plays(what)
            board.pyexec("ws.editor_app.junior_full_back()", timeout=20, strict=True)
            _until(board, shown, "came back")
            board.drain(1.0)
        board.pyexec("ws.text.set_menu_view('code')", timeout=20, strict=True)
        _until(board, "ws.menu_view == 'code' and ws.editor is not None", "showed the code")
        text = board.pyval("__import__('binascii').crc32(ws.editor.text().encode())", timeout=20, strict=True)
        board.pyexec("ws.defer(ws.editor_app.leave)", strict=True)
        board.drain(1.0)
        plays("from the Code tab")
        assert seen[0][0] != seen[1][0] and seen[1] == seen[2] and text == seen[2][0], seen
        assert seen[0][1] == seen[1][1], seen
    finally:
        board.pyexec("ws._jr_code = ws._jr_crc = None", timeout=10)
        board.pyexec("ws.home.go_home()", timeout=20)
        _home_back(board)
        _game_gone(board, had, path)


OWN = "# %s\ndef _update(dt):\n    pass\ndef _draw():\n    cls(%d)\n"


@needs("console", "windowed")
def test_the_editor_saves_into_the_cart_it_shows(board, tmp_path):
    """Two games in windows and the Editor on a third: a game's window takes the focus and the
    Editor has it back, and what is typed is in the Editor's cart alone (`EditorApp.served`)."""
    import push_cart
    names = ["glass_own_a.moy", "glass_own_b.moy", "glass_own_c.moy"]
    for n, name in enumerate(names):
        d = tmp_path / name
        d.mkdir()
        (d / "main.py").write_text(OWN % (name[:11], n + 1), encoding="utf-8")
        (d / "manifest.json").write_text(
            '{"format": "moy-1", "title": "%s", "version": 1, "main": "main.py", '
            '"runtime": "python", "fps": 30}'
            % name[:11], encoding="utf-8")
        push_cart.push_folder(board, glass.BOARD_DIR, str(d), name)
    code = "open([c['path'] for c in ws.carts.all if c.get('title') == %r][0] + '/main.py').read()"
    row = "[c for c in ws.carts.all if c.get('title') == %r][0]"
    title = [n[:11] for n in names]
    try:
        board.pyexec(RESCAN, timeout=60)
        def path(t):
            return board.pyval("%s['path']" % (row % t), strict=True)
        was = [board.pyval(_FOLDER % path(t), timeout=20, strict=True) for t in title[1:]]
        board.pyexec("ws.home.open_desk()", timeout=20, strict=True)
        for t in title[1:]:
            board.cmd("run %s" % t, wait_for="REMOTE run", timeout=20)
            board.drain(1.5)
            assert not board.state(keys=("cart_error",)).get("cart_error")
        board.pyexec("ws.open_in_editor(%s)" % (row % title[0]), timeout=30, strict=True)
        board.drain(1.0)
        board.pyexec("ws.text.set_menu_view('code')", timeout=20, strict=True)
        board.drain(1.0)
        key = board.pyval("[p.key for p in ws.procs.list if p.title() == %r][0]" % title[1],
                          strict=True)
        board.pyexec("ws.wm.move_focus(%r)" % key, timeout=20, strict=True)
        board.drain(1.0)
        assert board.pyval("ws.cart['title']", strict=True) == title[1]
        board.pyexec("ws.wm.move_focus('menu')", timeout=20, strict=True)
        board.drain(1.0)
        assert board.pyval("(ws.cart['title'], ws.menu_view)", strict=True) == (title[0], "code")
        board.pyexec("ws.editor.goto_row(0, 0); ws.editor.insert('#kq '); "
                     "ws.history.edit_ms = __import__('time').ticks_ms()", strict=True)
        _until(board, "%s[:4] == '#kq '" % (code % title[0]), "saved what was typed")
        board.pyexec("ws.home.go_home(); ws.carts_store.saves_wait()", timeout=30, strict=True)
        board.drain(1.0)
        assert board.pyval(code % title[0], timeout=20, strict=True) == "#kq " + OWN % (title[0], 1)
        assert [board.pyval(_FOLDER % path(t), timeout=20, strict=True) for t in title[1:]] == was
    finally:
        board.pyexec("ws.home.go_home()", timeout=20)
        board.pyexec("[ws.procs.close(p) for p in list(ws.procs.list)]", timeout=20)
        push_cart.remove_folders(board, names)
        _home_back(board)
