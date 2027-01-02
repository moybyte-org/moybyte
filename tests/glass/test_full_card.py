"""The Editor on a card with no room left, for real: what the card refused is
there when its game is opened again, is saved once there is room, and is one
step of Undo. The host's tests refuse a write where they are told to
(tests/store_room.py); here FAT does, where it runs out of clusters, and a save
may still find the one its own backup gives back.

The room is taken once for all of it, by files of this check's own, `zz_fill_N`
in the card's root, by allocation alone (a seek past the end). They go at the
end. Beside them lies `zz_fill_note`, written first and taken off last: the
free bytes there were, the games made and the theme that was on, so what a run
that was cut short left goes at the next start. A file of that name the note
does not account for is somebody's: the check fails and touches nothing."""
import time

import pytest

import glass_over
from glass import junior_board, needs
from glass.test_junior import _home_back, _made_off, _until

ROOM = 64 << 20             # what `room` gives back: the rest stays taken till the end
FILL_S = 120                # a card that takes longer to fill is left alone

ON_THE_CONSOLE = junior_board.ON_THE_CONSOLE.split("class _Child:")[0] + """
import os
from ticks import _ticks_ms
class _Full:
    path = None
    def free(self):
        s = os.statvfs('/sd')
        return s[1] * s[3]
    def names(self):
        return [f for f in os.listdir('/sd') if f.startswith('zz_fill_')]
    def take(self, name, n):
        # a piece at a time, each on the card before the next: a reset loses none of the chain
        try:
            with open('/sd/zz_fill_' + name, 'wb') as f:
                at = 1
                while True:
                    f.seek(at - 1)
                    f.write(b'z')
                    f.flush()
                    if at >= n:
                        break
                    at = min(n, at + (16 << 20))
        except OSError:
            pass
        return self.free()
    def give(self, start='zz_fill_'):
        for f in self.names():
            if f.startswith(start) and f != 'zz_fill_note':
                os.remove('/sd/' + f)
        return self.free()
    def found(self):
        # (the names nothing accounts for, the note)
        try:
            with open('/sd/zz_fill_note') as f:
                note = json.load(f)
        except (OSError, ValueError):
            note = None
        def ours(f):
            f = f[8:]
            return note is not None and (f.isdigit() or f in ('note', 'last_0', 'last_1'))
        return [f for f in self.names() if not ours(f)], note
    def note(self, **k):
        note = self.found()[1] or {}
        note.update(k)
        with open('/sd/zz_fill_note', 'w') as f:
            json.dump(note, f)
    def read(self, f):
        with open(self.path + '/' + f) as h:
            return h.read()
    def cart(self):
        return [c for c in ws.carts.all if c.get('path') == self.path][0]
    def tab(self, t):
        d = ws.editor_desk
        d.switch({'cards': 'settings', 'paint': 'art', 'scene': 'world', 'music': 'sound'}.get(t, t))
        for i, p in enumerate(d.panes()):
            if t in p[0]:
                d._tabs[p[0]] = p[0].index(t)
                d.focus_pane(i)
        ws.mark_dirty()
    def edit(self, t, n):
        if t == 'paint':
            pe = ws.paint
            pe.n, pe.color = 2, 1 + n
            pe.begin_stroke()
            pe.paint(n % 8, 3)
            pe.end_stroke()
        elif t == 'scene':
            ws.scene_ui.sceneedit.place(8 * (4 + n), 24)
            ws.scene_ui._sync_live()
        elif t == 'music':
            ws.music_ui.musicedit.set_pitch(40 + n)
        elif t == 'blocks':
            ws.block_ui.blocks_ed.insert_block('cls', {'color': ('red', 'green', 'blue')[n % 3]})
        elif t == 'code':
            ws.history.code_burst_open()
            ws.editor.goto_row(0, 0)
            for ch in 'x = %d\\n' % n:
                ws.editor.insert(ch)
            ws.editor.dirty = True
        else:
            ws.run.project.commit_manifest(title='Full %d' % n)
        ws.history.edit_ms = _ticks_ms()
        ws.history._seal_active_local()
        ws.mark_dirty()
    def doc(self, t):
        p = ws.run.project
        if t == 'paint':
            return _jc_sum(p.sheet.pix)
        if t == 'scene':
            return _jc_sum([(r['tag'], r['x'], r['y']) for r in ws.scene_ui.sceneedit.rows])
        if t == 'music':
            return _jc_sum(ws.music_ui.musicedit.bank.to_dict()['sfx'])
        if t == 'blocks':
            return _jc_sum([(k, v) for k, v in ws.block_ui.blocks_ed.program.items() if k not in ('made', 'owed')])
        return ws.editor.text() if t == 'code' else ws.cart['title']
    def soon(self):
        ws.history.edit_ms = _ticks_ms() - 99999
        ws.history._again_ms = None
        ws.mark_dirty()
    def theme(self, n=None):
        doc = ws.editor_app.theme
        if n is None:
            ws.open_appearance()
            ws.look.edit_file()
        else:
            d = json.loads(doc.ed.text())
            d['colors']['dark']['panel'] = n
            doc.ed.set_text(json.dumps(d))
            doc.ed.dirty = True
            self.soon()
ws._fc = _Full()
"""


class Person:
    """Somebody in the full Editor of a desk."""

    def __init__(self, board):
        self.board, self.made = board, []

    def own(self, path):
        """The folder `path` is this check's, and goes with it."""
        self.made.append(path)
        self.do("ws._fc.note(made=%r)" % self.made, 0)
        return path

    def val(self, expr, timeout=60):
        return self.board.pyval(expr, timeout=timeout, strict=True)

    def do(self, code, secs=0.4, timeout=60):
        self.board.pyexec(code, timeout=timeout, strict=True)
        self.board.drain(secs)

    # -- the card --

    def full(self):
        """The rest of it: a file that asks for more than there is keeps what
        it got."""
        self.val("ws._fc.take('last_0', ws._fc.free() + %d)" % ROOM)
        left = self.val("ws._fc.free()")
        assert self.val("ws._fc.take('last_1', 1)") >= left, "there is room yet"

    def room(self):
        self.val("ws._fc.give('zz_fill_last_')")
        for _ in range(2):
            self.rest()

    # -- the games --

    def new(self, kind):
        return self.own(self.val("ws.carts.new(%r)['path']" % kind))

    def open(self, path, tab):
        self.do("ws._fc.path = %r\nws.open_in_editor(ws._fc.cart())" % path)
        _until(self.board, "ws.menu_view is not None and ws.editor_app.project is not None "
                           "and ws.cart['path'] == ws._fc.path", "opened the game")
        if self.val("bool(ws.editor_app.junior)"):
            self.do("ws.editor_app.leave_junior(tab=%r)" % tab)
        self.tab(tab)

    def tab(self, tab):
        self.do("ws._fc.tab(%r)" % tab)

    def home(self):
        self.do("ws.home.go_home()")
        _home_back(self.board)

    def rest(self):
        """The pause in which an edit is saved, or refused: on a full card the
        search for room takes longer than any save."""
        self.do("ws._fc.soon()", 2.0)
        _until(self.board, "ws.run.project is None or not ws.run.project.saver_busy()", "heard from the card")

    def edit(self, tab, n):
        self.do("ws._fc.edit(%r, %d)" % (tab, n), 0.3)
        return self.doc(tab)

    def doc(self, tab):
        return self.val("ws._fc.doc(%r)" % tab)

    def unsaved(self):
        return self.val("sorted(ws.editor_app.project.unsaved)")

    def refused(self, tab, last):
        """Changes until the card refuses one: (the last it took, the refused)."""
        for n in range(1, 9):
            now = self.edit(tab, n)
            self.rest()
            if self.unsaved():
                assert now != last
                return last, now
            last = now
        raise AssertionError("the full card took every change")

    def undo(self, redo=False):
        took = self.val("bool(ws.history.%s())" % ("redo" if redo else "undo"))
        self.board.drain(0.4)
        return took


@pytest.fixture(scope="module")
def card(board):
    """The card with no more than ROOM left."""
    def val(expr):
        return board.pyval(expr, timeout=300, strict=True)
    board.pyexec(ON_THE_CONSOLE, timeout=30, strict=True)
    strange, note = val("ws._fc.found()")
    assert not strange, "%s on the card: no run of this check says they are its own" % ", ".join(strange)
    if note:
        _cleared(board, note)
        glass_over.stored("had a full-card run cut short on it: %d bytes free before it, %d now"
                          % (note["free"], val("ws._fc.free()")))
    free, t0 = val("ws._fc.free()"), time.monotonic()
    val("ws._fc.note(free=%d, made=[], theme=None) or 1" % free)
    full, left, n = None, free, 0
    try:
        while left > 2 * ROOM:
            left = val("ws._fc.take('%d', %d)" % (n, min(left - ROOM, 1 << 30)))
            n += 1
            took = time.monotonic() - t0
            whole = took * free / max(1, free - left)
            if whole > FILL_S:
                pytest.skip("%d GB free: filling them would take %d s of the %d allowed"
                            % (free >> 30, whole, FILL_S))
        full = time.monotonic()
        yield
    finally:
        t1 = time.monotonic()
        _cleared(board, {})
        after = val("ws._fc.free()")
        board.pyexec("ws._fc = None", timeout=20)
        if full is not None:
            glass_over.stored("was full for the Editor's steps: %d s to fill, %d s the steps, %d s to empty"
                              % (full - t0, t1 - full, time.monotonic() - t1))
    assert after == free, "the card had %d bytes free, and has %d" % (free, after)


def _cleared(board, note):
    """The room given back, and what `note` names; the note itself last."""
    board.pyval("ws._fc.give()", timeout=300, strict=True)
    for path in note.get("made") or ():
        _made_off(board, path)
    if note.get("theme"):
        board.pyexec("ws.look.set_theme(%r)" % note["theme"], timeout=30, strict=True)
    board.pyexec("os = __import__('os')\nif 'zz_fill_note' in os.listdir('/sd'):\n    os.remove('/sd/zz_fill_note')",
                 timeout=30, strict=True)


@pytest.fixture
def person(board, card):
    p = Person(board)
    yield p
    board.pyval("ws._fc.give('zz_fill_last_')", timeout=60, strict=True)
    board.pyexec("ws.home.go_home()", timeout=40)
    _home_back(board)
    for path in p.made:
        _made_off(board, path)
    board.pyexec("ws._fc.note(made=[], theme=None)", timeout=30, strict=True)


DESK = needs("console", "desktop", "sd", "esp32p4")


@DESK
@pytest.mark.parametrize("kind,tab", [("python", "paint"), ("junior", "blocks")])
def test_a_refused_change_is_one_step_of_undo(person, kind, tab):
    p = person
    game = p.new(kind)
    p.open(game, tab)
    saved = p.edit(tab, 0)
    p.rest()
    p.full()
    saved, refused = p.refused(tab, saved)
    p.home()
    p.open(game, tab)
    assert p.doc(tab) == refused, "gone as the game was opened again"
    if p.undo():
        assert p.doc(tab) == saved, "one Undo took more than one change"
        assert p.undo(redo=True)
    assert p.doc(tab) == refused, "Redo does not bring it back"
    p.room()
    assert p.unsaved() == [] and p.doc(tab) == refused
    p.home()
    p.open(game, tab)
    assert p.doc(tab) == refused, "gone though there was room"
    assert p.undo() and p.doc(tab) == saved, "it is no step of its own"


@DESK
def test_a_block_and_then_code_are_both_saved(person):
    p = person
    game = p.new("junior")
    p.open(game, "blocks")
    saved = p.edit("blocks", 0)
    p.rest()
    p.full()
    _, block = p.refused("blocks", saved)
    p.tab("code")
    typed = p.edit("code", 7)
    p.rest()
    p.tab("paint")
    p.tab("code")
    assert p.doc("code") == typed, "the blocks made the code again over it"
    p.tab("blocks")
    assert p.val("bool(ws.block_ui.blk_graduated)"), "the blocks take changes the code will lose"
    p.room()
    p.home()
    assert p.val("ws._fc.read('main.py')") == typed
    p.open(game, "blocks")
    assert p.doc("blocks") == block


@DESK
def test_two_games_sounds_go_into_their_own(person):
    p = person
    games = [p.new("python"), p.new("python")]
    p.full()
    heard = []
    for n, game in enumerate(games):
        p.open(game, "music")
        for k in range(1, 9):
            heard[n:] = [p.edit("music", 10 * n + k)]
            p.rest()
            if p.unsaved():
                break
        assert p.unsaved(), "the full card took every note"
    assert heard[0] != heard[1]
    p.home()
    p.do("ws.keep_everything()")
    p.room()
    p.home()
    p.do("ws.keep_everything()", 2.0)
    for n, game in enumerate(games):
        p.do("ws._fc.path = %r" % game)
        on_card = p.val("_jc_sum(json.loads(ws._fc.read('sounds.json'))['sfx'])".replace(
            "_jc_sum", "ws._g['_jc_sum']").replace("json.", "__import__('json')."))
        assert on_card == heard[n], "it has the other game's" if on_card == heard[1 - n] else "it is gone"


@DESK
def test_a_name_taken_back_leaves_nothing_waiting(person):
    p = person
    p.open(p.new("python"), "cards")
    title = p.doc("cards")
    p.full()
    title, _ = p.refused("cards", title)
    if p.undo():
        assert p.doc("cards") == title
    p.room()
    p.home()
    assert p.val("ws.keep_everything()") == [], "a restart says that something is not saved"


@DESK
def test_the_computers_script_shows_though_the_name_was_refused(person):
    p = person
    game = p.new("python")
    p.open(game, "cards")
    title = p.doc("cards")
    p.full()
    p.refused("cards", title)
    p.do("""
t = '# FROM THE COMPUTER\\n' + ws._fc.read('main.py')
ws._fc.give('zz_fill_last_')            # a computer finds room, and leaves none
with open(%r + '/main.py', 'w') as h:
    h.write(t)
ws._fc.take('last_0', ws._fc.free() + 65536)
ws.carts.synced([%r])
""" % (game, game.rsplit("/", 1)[-1]), 2.0)
    p.room()
    p.tab("code")
    assert p.doc("code").startswith("# FROM THE COMPUTER"), "the Editor shows the old script"
    p.rest()
    p.home()
    assert p.val("ws._fc.read('main.py')").startswith("# FROM THE COMPUTER"), "it is written over"


@DESK
@pytest.mark.parametrize("way", ["ws.editor_app.close_theme()", "ws.home.go_home()", "ws.open_settings()"],
                         ids=["done", "home", "settings"])
def test_a_themes_text_is_said_and_kept(person, way):
    p = person
    was = p.val("ws.look.theme_name")
    if p.val("any(str(c.get('path')).endswith('/custom.moy') for c in ws.carts.all)"):
        pytest.skip("the board has a theme of somebody's own")
    try:
        p.do("ws._fc.note(theme=%r)" % was)
        p.own(p.val("str(ws.carts_root)").rstrip("/") + "/custom.moy")
        p.do("ws._fc.theme()", 1.5)
        p.full()
        for n in range(1, 9):
            p.do("ws._fc.theme(%d)" % n, 2.0)
            if not p.val("bool(ws.editor_app.theme.clean())"):
                break
        else:
            raise AssertionError("the full card took every change")
        text = p.val("ws.editor_app.theme.ed.text()")
        p.do(way, 1.0)
        open_still = p.val("ws.editor_app.theme is not None")
        said = p.val("ws.notice_up and ws.notice_up[0]")
        assert open_still or said == "Your last change isn't saved", said
        p.do("ws._fc.theme()", 1.5)
        assert p.val("ws.editor_app.theme.ed.text()") == text, "the text is gone"
        p.room()
        assert p.val("bool(ws.editor_app.theme.clean())"), "there is room, and it is not saved"
        p.do("ws.editor_app.close_theme()", 0.5)
        assert p.val("__import__('json').loads(open(str(ws.carts_root) + '/custom.moy/theme.json').read())"
                     "['colors']['dark']['panel']") == n
    finally:
        p.do("ws.look.set_theme(%r)" % was, 1.0)


@DESK
def test_a_copy_is_whole_or_not_there(person):
    p = person
    game = p.new("junior")
    p.full()
    had = p.val("sorted(__import__('os').listdir(str(ws.carts_root)))")
    p.do("ws._fc.path = %r\nws._fc.got = ws.carts.dup(ws._fc.cart())" % game, 1.0)
    assert p.val("ws._fc.got is None"), "it says it copied"
    assert p.val("sorted(__import__('os').listdir(str(ws.carts_root)))") == had, "half a copy is left"
    p.room()
    p.do("ws._fc.got = ws.carts.dup(ws._fc.cart())", 1.0)
    copy = p.own(p.val("ws._fc.got['path']"))
    for f in ("main.py", "blocks.json"):
        assert p.val("ws._fc.read(%r) == open(%r).read()" % (f, copy + "/" + f)), f


@DESK
def test_an_actor_undone_stays_undone_when_the_game_is_opened_again(person):
    """No room is needed for this one: it takes the card's own pace."""
    p = person
    game = p.new("junior")
    p.open(game, "scene")
    empty = p.doc("scene")
    for n in (1, 5):
        assert p.edit("scene", n) != empty
        time.sleep(0.2)
        if n == 1:
            p.rest()
        assert p.undo() and p.doc("scene") == empty
        p.rest()
        p.home()
        p.open(game, "scene")
        assert p.doc("scene") == empty, "an undone actor is back"
