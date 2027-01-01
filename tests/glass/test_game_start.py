# Map (grep -n a name to jump there):
#   started     the fixture cart's game started on its own, and the console back from it
#   the tests   a game left, its pause card, its Restart, its buttons, a crash, a hang
#   the saves   what a game kept is at the console after a leave, a crash and a reset
"""A game that has a start of its own (native/moy_kernel/moy_game_boot.c,
runtime/run/game_boot.py): the board restarts into it with the whole L2 cache
and no console, and the console starts again when it ends, however it ends. No
console runs meanwhile, so the launch file carries what the check asks of it
(`game_boot.test`)."""

import json
import os
import re
import tempfile

import pytest

import glass
import on_glass
from glass import needs
from on_glass import ROOT

ROM = "application/x-gameboy-rom"
FOLDER = "game_start.moy"
TITLE = "Game Start"
PADDED = "game_buttons.moy"
PADDED_TITLE = "Game Buttons"
SAVER = "game_saves.moy"
SAVER_TITLE = "Game Saves"
SECS = 60.0
RESETS = 6
_CART = "[c for c in ws.carts.all if c.get('title') == %r][0]"
_OPEN = ("(lambda I, c, p: (lambda g: (setattr(g, 'by', I.SHELL), I.INTENTS._give(c, g))[1])"
         "(I.INTENTS.grant_for(p)))(__import__('intents'), " + _CART + ", 'Roms/start.gb')")
_LEVELS = "[__import__('settings_model').level(ws, k)[0] for k in ('volume', 'brightness')]"


@pytest.fixture(scope="module")
def rom(board):
    """The ROM each fixture game is opened with, and the first start's card
    answered."""
    assert board.pyval("__import__('game_boot').able()", strict=True), "this image has no such start"
    board.pyval("ws.carts_store.save_file('roms', 'start.gb', bytes(64), ws.carts_root) or 1",
                timeout=20, strict=True)
    told = board.pyval("ws.system.get('own_start_told')", strict=True)
    board.pyval("ws.system.set('own_start_told', True) or 1", strict=True)
    yield
    board.pyval("(ws.system.delete('own_start_told') if %r is None else "
                "ws.system.set('own_start_told', %r)) or 1" % (told, told), strict=True)
    # its own file, off the card itself: the store's delete puts it in the player's Trash,
    # with the copy the store kept as it wrote it
    board.pyval("ws.with_sd(lambda: (lambda os, d: [os.remove(d + '/' + n) for n in os.listdir(d) "
                "if n in ('start.gb', '.start.gb.moybak')])(__import__('os'), "
                "ws.carts_root.rsplit('/', 1)[0] + '/files/Roms')) or 1", timeout=20)


def _shelved(board, fixture, folder, title):
    """The fixture game `fixture` (tests/fixtures/elf) on the shelf, its one
    module a ROM's that asks for a start of its own."""
    from tools import elf_cart
    import push_cart
    out = os.path.join(tempfile.mkdtemp(prefix="moy_start_"), folder)
    elf_cart.build(str(ROOT / "tests" / "fixtures" / "elf" / fixture), out, ["esp32p4"],
                   signed=True)
    man = os.path.join(out, "manifest.json")
    with open(man) as f:
        m = json.load(f)
    m["title"] = title
    m["id"] = "local." + folder.split(".")[0]
    m["moybyte"]["handles"] = [ROM]
    m["buttons"] = ["x", "y", "l", "r", "select", "start"]
    m["moybyte"]["modules"] = {"main": {"types": [ROM], "native": ["esp32p4"], "start": "own"}}
    with open(man, "w") as f:
        json.dump(m, f)
    push_cart.push_folder(board, glass.BOARD_DIR, out, folder)


@pytest.fixture(scope="module")
def shelf(board, rom):
    import push_cart
    _shelved(board, "elf_game.moy", FOLDER, TITLE)
    yield
    push_cart.remove_folders(board, [FOLDER])


@pytest.fixture(scope="module")
def padded(board, rom):
    """A game every button leaves playing (the shelf's A faults and its B quits)."""
    import push_cart
    _shelved(board, "elf_buttons.moy", PADDED, PADDED_TITLE)
    yield
    push_cart.remove_folders(board, [PADDED])


@pytest.fixture(scope="module")
def saver(board, rom):
    import push_cart
    _shelved(board, "elf_saves.moy", SAVER, SAVER_TITLE)
    yield
    push_cart.remove_folders(board, [SAVER])    # and what it kept


def started(board, test, window=False, title=TITLE):
    """The game started, `test` asked of it, the console back: how it ended,
    (state, end, code, error, ms), and the lines its start said."""
    n0 = len(board.lines)
    board.pyval("setattr(__import__('game_boot'), 'test', %r) or 1" % test, strict=True)
    glass.reboot(board, by=_OPEN % title, says="PLAY boot:", secs=SECS, window=window)
    got = board.pyval("list(__import__('moy_kernel').game_back() or ())", strict=True)
    said = [ln for ln in board.lines[n0:] if "GAMEBOOT" in ln or " kept " in ln or " found " in ln]
    print("\nGAME START %s: %r\n%s" % (test, got, "\n".join(said)))
    assert got, said
    return got, said


def _put_away(board):
    """The window that says how the game ended, closed: the desk as it boots."""
    board.leave_cart()
    on_glass._home_desk(board)


def _refreshes(board):
    """The panel's refreshes a second at the console."""
    return board.pyval("(lambda d, t: (lambda a, b: (t.sleep_ms(1000), (d.refreshes() - a) * 1000 / "
                       "t.ticks_diff(t.ticks_ms(), b))[1])(d.refreshes(), t.ticks_ms()))"
                       "(__import__('moy_dsi'), __import__('time'))", timeout=20, strict=True)


@needs("console", "elf", "esp32p4")
def test_a_game_left_gives_the_console_back(board, shelf):
    rate = _refreshes(board)
    got, said = started(board, "leave")
    assert abs(_refreshes(board) - rate) < 1.5, "the console's panel has its own rate again"
    for m in re.finditer(r"picture=(\d+) leave=(\d+) now=\d+ refreshes=(\d+)", "\n".join(said)):
        up, left, n = (int(x) for x in m.groups())
        assert n * 1000 / (left - up) < min(62, rate + 2), "a game's panel is no faster than 60"
    assert got[:4] == [3, 1, 0, ""], said
    assert board.pyval("ws.run.player.cart_error", strict=True) is None
    size = board.pyval("__import__('machine').mem32[0x3ff10278] & 0xffff", strict=True)
    assert size == 1 << 10, "the console's cache is its 256 KB again"


# What the kernel holds in PSRAM since its start: its pool's high water, the blocks the pool
# refused, and the blocks outside it less the caches it may drop.
_HOLDS = ("(lambda k: (k.kpool()[3], k.kpool()[1], sum(r[1] - r[3] for r in k.kalloc_sites(2))))"
          "(__import__('moy_kernel'))")


def _holds(board):
    board.drain(3.0)
    pool, misses, rest = board.pyval(_HOLDS, strict=True)
    print("KERNEL HOLDS pool high %d, refused %d, outside %d" % (pool, misses, rest))
    return pool + rest, misses


@needs("console", "elf", "esp32p4")
def test_a_console_a_game_returns_to_keeps_nothing_of_its_launch_file(board, shelf):
    """Beside a start no game came before. A launch file holds the touch pad's and the pause
    card's pictures, some hundred KB on any P4's glass, in the pool or, where that is too
    small for it, outside."""
    glass.reboot(board)
    plain, refused = _holds(board)
    got, said = started(board, "leave")
    assert got[:4] == [3, 1, 0, ""], said
    back, more = _holds(board)
    assert more == refused, "the pool refused a block"
    assert back - plain < 128 << 10, "the return keeps %d KB more" % ((back - plain) >> 10)


@needs("console", "elf", "esp32p4")
def test_what_the_pause_card_sets_holds_at_the_console(board, shelf):
    top = board.pyval("bool(ws.pad_top)", strict=True)
    kept = board.pyval("ws.system.get('pad_top')", strict=True)
    volume, light = board.pyval(_LEVELS, strict=True)
    # the fixture's 320 by 240: the stick has a second place there or not
    pads = board.pyval("len(ws.tpad.packed(0, 320, 240)[0][1]) > 0", timeout=20, strict=True)
    try:
        got, said = started(board, "card")
        assert got[:4] == [3, 1, 0, ""], said
        assert board.pyval(_LEVELS, strict=True) == [min(7, volume + 1), min(7, light + 1)]
        assert board.pyval("bool(ws.pad_top)", strict=True) == (not top if pads else top)
    finally:
        board.pyval("[__import__('settings_model').set_level(ws, 'volume', %d), "
                    "__import__('settings_model').set_level(ws, 'brightness', %d), "
                    "ws.toggles.set_pad_top(%r), %r is None and ws.system.delete('pad_top')] and 1"
                    % (volume, light, top, kept), strict=True)


@needs("console", "elf", "esp32p4")
def test_restart_starts_the_game_again_and_then_the_console(board, shelf):
    got, said = started(board, "restart")
    assert got[:4] == [3, 1, 0, ""], said
    if said:                            # none where the port goes with the restart
        assert sum("GAMEBOOT ends" in ln for ln in said) == 2, said


# What each press of MOY_GAME_TEST_BUTTONS (moy_game_boot.c's PRESSES) reads as in a
# game that lists x to start, SPEC.md 7.3's bits, in the order pressed.
_WAYS = [1, 2, 4, 8]
_REST = [1 << i for i in (4, 5, 7, 8, 9, 10, 11, 12)]
PRESSED = ([0] + _WAYS + _REST                          # the glass: none, then each control
           + _WAYS + _REST                              # a pad
           + _WAYS + _REST[:-1] + [1 << 6 | 1 << 12]    # the keys: Enter is run and Start
           + [0] * 4)                                   # Esc and Super, the card's


def presses(said):
    """The masks a start's lines say its game read."""
    return [int(m.group(1), 16) for m in re.finditer(r"GAMEBOOT press \d+ \d+ read=(\w+)",
                                                     "\n".join(said))]


@needs("console", "elf", "esp32p4")
def test_every_button_reaches_the_game_from_the_glass_a_pad_and_the_keys(board, padded):
    """tests/test_game_buttons.py's table through a board's own drivers, and the
    pause card opened and closed by Esc, then by Super."""
    got, said = started(board, "buttons", title=PADDED_TITLE)
    assert got[:4] == [3, 1, 0, ""], said
    if said:                            # none where the port goes with the restart
        assert presses(said) == PRESSED, said
        assert sum(" pause " in ln for ln in said) == 2, said


# A key's usage and the buttons the game reads of it, beside the console too.
_KEYS = ((0x1D, "a"), (0x1B, "b"), (0x06, "x"), (0x19, "y"), (0x14, "l"), (0x08, "r"),
         (0x2B, "select"), (0x50, "left"), (0x4F, "right"), (0x52, "up"), (0x51, "down"))


def _key(board, *usages, mods=0):
    """A keyboard's report into the console's USB host (moy_usb_inject), whose
    first plugs the keyboard in."""
    r = bytes([mods, 0] + list(usages) + [0] * (6 - len(usages)))
    assert board.pyval("__import__('moy_usb').inject(0, 0, %r, 0)" % r, strict=True) == 0
    board.drain(0.3)


@needs("console", "elf", "esp32p4")
def test_beside_the_console_every_key_reaches_the_game_and_esc_pauses_it(board, padded):
    """The same game where no start of its own can be made: it plays full screen
    in the kernel's front, whose console has no frames of its own."""
    front = "__import__('moy_play').front_live()"
    held = "[b for b in ws.run.buttons if b and ws.input.held(b)]"
    board.pyexec("import game_boot\nws._g['able'] = game_boot.able\ngame_boot.able = lambda: False",
                 strict=True)
    try:
        assert board.pyval(_OPEN % PADDED_TITLE, timeout=30, strict=True)
        board.drain(4.0)
        assert board.pyval(front, strict=True), "the kernel's front has it"
        for usage, name in _KEYS:
            _key(board, usage)
            assert board.pyval(held, strict=True) == [name]
        _key(board, 0x28)               # Enter: the keys' Start, the input in use now
        assert board.pyval(held, strict=True) == ["run", "run"]
        _key(board)
        assert board.pyval(front, strict=True), "and has it again after the change of input"
        for usages, mods in (((0x29,), 0), ((), 8)):
            for up in (True, False):
                _key(board, *usages, mods=mods)
                _key(board)
                assert board.pyval("ws.pause.open", strict=True) is up, (usages, mods, up)
    finally:
        board.pyval("__import__('moy_usb').inject(0, 0, b'', 0)", strict=True)      # and out
        board.pyexec("import game_boot\ngame_boot.able = ws._g['able']", strict=True)
        _put_away(board)


@needs("console", "elf", "esp32p4")
@pytest.mark.parametrize("how", ["fault", "hang"])
def test_a_game_that_crashes_or_hangs_ends_at_the_console_with_its_words(board, shelf, how):
    limit = "__import__('moy_crash').crash_limit()[1]"
    got, said = started(board, how, window=True)
    assert got[0] == 2, said            # it never said it ended
    board.drain(1.0)
    assert "crashed" in str(board.pyval("str(ws.run.player.cart_error)", strict=True))
    last = board.pyval("__import__('moy_crash').last()", strict=True)
    assert last["role"] == "game" and last["pid"] is not None, last
    assert board.pyval(limit, strict=True) == 0, "no crash of the console's"
    _put_away(board)


# -- the saves ----------------------------------------------------------------------------

# What the console reads of the saver: each file, (count, whole), from the
# app's own folder (native/moy_store/moy_files.h: a write a reset caught between its
# two renames is `~done`, which the next open of the cart's files puts in place),
# the pmem's cells 7 to 9, and how often the launches' rows count it.
_KEPT = """
def _kept():
    import struct, moy_carts
    cart = [c for c in ws.carts.all if c.get('title') == %r][0]
    out = {}
    for name in ('big', 'side'):
        at = ws.carts_root.rsplit('/', 1)[0] + '/apps/game_saves/saves%%2f' + name
        raw = b''
        for end in ('~done', ''):
            try:
                with open(at + end, 'rb') as f:
                    raw = f.read()
                break
            except OSError as x:
                if x.errno != 2:        # not there; a file that will not read is no missing one
                    raise
        n = struct.unpack_from('<I', raw)[0] if raw else 0
        whole = len(raw) in (0, 49152)
        for i in range(1, len(raw) // 4):
            if struct.unpack_from('<I', raw, 4 * i)[0] != ((n * 2654435761) ^ (i * 40503)) & 0xffffffff:
                whole = False
                break
        out[name] = (n, whole)
    cells = __import__('array').array('i', bytes(1024))
    moy_carts.load_pmem(cart['path'], cells)
    out['cells'] = list(cells[7:10])
    out['plays'] = ws.carts._plays_rows().get(cart['path'], (0, 0))[0]
    return out
ws._g['kept'] = ws.with_sd(_kept)
""" % SAVER_TITLE


def _kept(board):
    board.pyexec(_KEPT, timeout=60, strict=True)
    return {k: board.pyval("ws._g['kept'][%r]" % k, strict=True)
            for k in ("big", "side", "cells", "plays")}


def _said(lines, name):
    """The last count the game said it had written of `name`, 0 on a board
    whose port goes with the restart."""
    got = re.findall(r"%s kept (\d+)" % name, "\n".join(lines))   # a boot's text may follow the count
    return int(got[-1]) if got else 0


def _whole(board, was, lines, how, wrote=True):
    """What the console finds: each file whole, no older than before the run
    nor than the last write the game heard was done, and newer than before it
    where the run wrote one to its end (`wrote`)."""
    now = _kept(board)
    print("GAME SAVES %s: said big %d side %d, was %r, now %r"
          % (how, _said(lines, "big"), _said(lines, "side"), was, now))
    for name, cell in (("big", 1), ("side", 2)):
        count, whole = now[name]
        assert whole, "%s: %s is cut" % (how, name)
        assert count >= was[name][0] + wrote, "%s: nothing of %s was kept" % (how, name)
        assert count >= max(_said(lines, name), now["cells"][cell]), "%s: %s lost a write" % (how, name)
    assert now["cells"][0] >= _said(lines, "big") - 15, how     # the cells go each second
    assert now["plays"] == was["plays"] + 1, "the launch is counted"
    return now


@needs("console", "elf", "esp32p4")
@pytest.mark.parametrize("how", ["leave", "fault"])
def test_what_a_game_kept_is_at_the_console(board, saver, how):
    was = _kept(board)
    got, said = started(board, how, window=how == "fault", title=SAVER_TITLE)
    assert got[0] == (3 if how == "leave" else 2), said
    # a crash comes in the middle of a write where the card is slow
    now = _whole(board, was, said, how, wrote=how == "leave")
    if how == "leave":
        assert now["cells"][0] == now["big"][0], "a game that ends has its last cells kept"
    _put_away(board)


@needs("console", "elf", "esp32p4")
def test_a_reset_in_the_middle_of_a_save_leaves_a_whole_one(board, saver):
    """RESETS starts of a game that writes all the time, each reset a
    different while into its run. One that comes in a file's first write finds
    the file as it was; the later ones find it newer."""
    newer = 0
    for i in range(RESETS):
        was = _kept(board)
        n0 = len(board.lines)
        board._write_line("py " + _OPEN % SAVER_TITLE)
        assert on_glass._said_since(board, n0, "PLAY boot:", 20.0), board.lines[n0:][-20:]
        board.drain(5.0 + 0.137 * i)
        # A reset that keeps the RTC memory (no power cut does) says the game crashed.
        glass.reboot(board, window=True)
        now = _whole(board, was, board.lines[n0:], "reset %d" % (i + 1), wrote=False)
        newer += now["big"][0] > was["big"][0]
        _put_away(board)
    assert newer > RESETS // 2, "%d of %d resets came after a write" % (newer, RESETS)
