"""The Editor over a board's own store: the saver writes beside the frames, and
the card is FAT. The host has neither, so two faults were seen here alone: what
was made after an undo went at the next opening, and no file that something else
wrote under the open game was noticed."""

import glass
from glass import needs
from on_glass import RESCAN

NAMES = ("glass_own_a.moy", "glass_own_b.moy")
GAME = "def _update(dt):\n    pass\ndef _draw():\n    cls(1)\n"

# `_ed(how)` on the first of NAMES: what the test below says of each answer.
STEPS = """
def _ed(how):
    from ticks import _ticks_ms
    a, b = [[c for c in ws.carts.all if c['title'] == t][0] for t in ('glass_own_a', 'glass_own_b')]
    sd = getattr(ws, 'with_sd', None) or (lambda fn: fn())
    def read(f):
        def go():
            with open(a['path'] + '/' + f) as h:
                return h.read()
        try:
            return sd(go)
        except OSError:
            return None
    def frames(n=3):
        for _ in range(n):
            ws.mark_dirty()
            ws.frame(0.033)
    def saved():
        ws.history.edit_ms = _ticks_ms() - 99000
        frames(1)
        ws.run.project.saver_wait()
        frames(1)
    def tile(x):
        me = ws.map_ui.mapedit
        me.brush = 1
        me.begin_edit()
        me.place(x, 1)
        me.end_edit()
        saved()
    def show(cart, tab):
        ws.open_in_editor(cart)
        frames()
        ws.text.set_menu_view(tab)
        frames()
    if how == 'undo':
        show(a, 'map')
        tile(1)
        first = read('map.moymap')
        undone = ws.history.undo()
        saved()
        tile(3)
        made = read('map.moymap')
        show(b, 'map')
        show(a, 'map')
        out = undone, made not in (None, first), read('map.moymap') == made
    else:
        show(a, 'code')
        def write():
            with open(a['path'] + '/main.py', 'w') as h:
                h.write('# pushed\\n')
        ws.carts.synced()
        frames()
        own = ws.confirm.open
        sd(write)
        ws.carts.synced()
        frames()
        out = own, ws.confirm.open, ws.editor.text()
    ws.home.go_home()
    frames()
    return out
"""


def _games(board, tmp_path):
    import push_cart
    for name in NAMES:
        d = tmp_path / name
        d.mkdir()
        (d / "main.py").write_text(GAME, encoding="utf-8")
        (d / "manifest.json").write_text(
            '{"format": "moy-1", "title": "%s", "version": 1, "main": "main.py", "runtime": "python", "fps": 30}'
            % name[:11], encoding="utf-8")
        push_cart.push_folder(board, glass.BOARD_DIR, str(d), name)
    board.pyexec(RESCAN, timeout=60)
    board.pyexec(STEPS, timeout=30, strict=True)


def _steps(board, tmp_path, how):
    from push_cart import remove_folders
    try:
        _games(board, tmp_path)
        return board.pyval("ws._g['_ed'](%r)" % how, timeout=90, strict=True)
    finally:
        board.pyexec("ws.home.go_home()\npass", timeout=20)
        remove_folders(board, list(NAMES))


@needs("console")
def test_what_is_made_after_an_undo_is_there_at_the_next_opening(board, tmp_path):
    undone, saved, there = _steps(board, tmp_path, "undo")
    assert undone and saved, "the steps did not run"
    assert there, "the next opening took the change back"


@needs("console")
def test_a_script_written_under_the_open_game_is_shown(board, tmp_path):
    own, asks, text = _steps(board, tmp_path, "pushed")
    assert not own and not asks, "nothing of the person's was in it to ask about"
    assert text == "# pushed\n"
