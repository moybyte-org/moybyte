"""What starts late and stays, or comes and goes, leaves internal SRAM's free
space whole (native/moy_kernel/moy_kmem.h, THE SPLITTERS).

A small block made once and kept lands wherever the heap has room at that
moment. Made while a run or the radios hold the memory under it, it stands in
the middle of the free space once they go, and a console's largest free block
is halved until the next boot with next to nothing lost. The Wi-Fi driver, the
speaker, ESP-IDF's interrupt and timer tables and a C6's transmit task each
did it, found one at a time (#389).

Each row of STARTS starts one thing with HOLD_KB of the main internal heap
held, lets the hold go, stops the thing where it stops, and does it all again.
The largest free block may end short of what the row found by no more than the
row still holds; a block between two free pieces is named, by size, time,
task and call. The rows share a boot: what a row keeps is in the next row's
reading, and a row that splits the space gives the next one a fresh boot.
"""

import time

import pytest

import glass
import on_glass
from glass import needs

# Held of the main internal heap while a row starts its thing. The least that
# takes it off the heap's largest block is used: a board's DMA reserve can
# swallow the first.
HOLDS_KB = (24, 36, 48, 60)
HELD = 16 * 1024
# ESP-IDF's largest block is rounded down to its size class: 4 KB here.
CLASS = 4096
# A split parts two pieces of this or more: less, and nothing large is lost.
PIECE = 4096

# (free, the largest free block) of internal SRAM
HEAP = ("(lambda r: (sum(x[1] for x in r), max(x[2] for x in r)))"
        "(__import__('esp32').idf_heap_info(0x808))")

# What may stand between two free pieces for good: a call's name -> why.
PINNED = {}


def splitters(board, piece=PIECE):
    """[(below, above, [block, ...])]: the runs of blocks made since `who`
    that stand between two free pieces of `piece` bytes or more, each block
    "SIZE bytes at MS ms by TASK: call < call ..."."""
    import prof_sample
    at = len(board.lines)
    line = board.cmd("heapwalk split", wait_for="REMOTE heapwalk split", timeout=60)
    assert line and not line.endswith(" -1"), "the record of the blocks is not started: %r" % line
    board.drain(0.3)
    said = [w.split() for w in board.lines[at:] if w.startswith("SPLIT ")]
    pcs = sorted({int(p, 16) for w in said if "calls" in w for p in w[w.index("calls") + 1:]} - {0})
    names, _why = prof_sample.site_names(glass.BOARD_DIR, pcs)
    out = {}
    for w in said:
        if len(w) > 4 and w[3] == "free":
            out[w[2]] = (int(w[4]), int(w[5]), [])
        elif len(w) > 4 and w[3] == "block":
            calls = [names.get(int(p, 16), p).split(" ")[0]
                     for p in w[w.index("calls") + 1:] if int(p, 16)]
            task = " ".join(w[w.index("task") + 1:w.index("calls")])
            out[w[2]][2].append("%s bytes at %s ms by %s: %s" % (
                w[5], w[7], task, " < ".join(c for c in calls if not c.startswith("heap_caps"))))
    return [s for s in out.values() if min(s[0], s[1]) >= piece]


# -- the starts --------------------------------------------------------------

MIC = "__import__('moy_mic')."
AUD = "__import__('moy_audio')."
USB = "__import__('moy_usb')."
LORA = "__import__('moy_lora')."
OWNER = 1 << 20                         # no process's: the checks' own holder
SONG_AT = "/_split_song.mp3"


class Start:
    """One thing that starts late: `on` starts it, `up` says it runs (a row
    that started nothing proves nothing), `off` stops it (None: it stays for
    the board's life, and is started once). `needs` are the board's
    capabilities, `push` what brings its cart, sent at each start: the end
    reading (`store_as_begun`) takes off what the session pushed before it."""

    def __init__(self, on, up, off=None, needs=(), push=None):
        self.on, self.up, self.off, self.needs, self.push = on, up, off, needs, push


def _cart(title):
    def on(b):
        said = b.cmd("run " + title, wait_for="REMOTE run", timeout=60)
        assert said and "no cart match" not in said, said
        b.drain(4.0)

    def off(b):
        b.leave_cart()
        b.drain(2.0)
    return on, lambda b: bool(b.state(timeout=20).get("cart")), off


def _val(expr):
    return lambda b: b.pyval(expr, timeout=30, strict=True)


def _do(expr, wait):
    def run(b):
        b.pyexec(expr, timeout=30, strict=True)
        b.drain(wait)
    return run


def _ble(what, wait=0.0):
    def run(b):
        got = b.pyval("%s.%s" % (on_glass._ble(b), what), timeout=30)
        b.drain(wait)
        return got
    return run


def _lobby_on(b):
    b.cmd("run Brick Siege", wait_for="REMOTE run", timeout=60)
    b.drain(3.0)
    said = b.cmd("link host Brick Siege", wait_for="LINK ", timeout=30)
    assert '"active": true' in (said or ""), said
    b.drain(3.0)


def _lobby_off(b):
    b.cmd("link leave", wait_for="LINK ", timeout=30)
    b.leave_cart()
    b.cmd("link off", wait_for="LINK ", timeout=30)
    b.drain(3.0)


def _usb_again(b):
    b.pyval(USB + "port_yield()", timeout=20)
    b.drain(1.0)
    b.pyval(USB + "port_resume()", timeout=20)
    b.drain(4.0)


def _shell(b):
    st, out = on_glass._sh(b, "ls / | wc -l", timeout=20)
    assert st == 0 and out, (st, out)


def _page_on(b):
    """A page signed in on its live socket, the browser console switched on for
    it."""
    from board_page import BoardPage
    from glass import test_web as web
    b.split_page = None                 # _served skips where there is no network
    web._room_to_pair(b)
    b.split_page = page = BoardPage(web._served(b), "zbench")
    token = web._token(b)
    page.signed(lambda br: br.pair_token(token))
    b.drain(3.0)


def _page_up(b):
    """The page's sealed request is answered. A connection a weak link ended
    is opened again, as a page opens its own, with the key it paired."""
    page = b.split_page
    for k in range(on_glass.JOIN_ASKS):
        try:
            if k:
                page.signed(lambda br: br.sign_in())
            return page.closed is None and page.browser.json("GET", "/carts.json")[0] == 200
        except OSError as exc:
            print("PAGE connection %d ended: %s" % (k + 1, exc))
    return False


def _page_off(b):
    page = b.split_page
    if page is None:
        return
    if page.c is not None:
        page.drop()
    for kid, *_ in page.browser.keys.values():
        b.pyval("__import__('moy_net').web_key_drop(%r)" % kid, timeout=20)
    b.pyexec("ws.web.turn(False)", timeout=30, strict=True)
    b.drain(6.0)


def _song_on(b):
    b.pyexec("__import__('dev_media').play(%r, then=[%r] * 3)" % (SONG_AT, SONG_AT), strict=True)
    b.drain(3.0)


def _aside(b, name, s):
    """What already runs of the row's thing put aside before it is measured:
    what starts it again, or None."""
    if name == "lora":
        back = on_glass.services_aside(b, "moy_lora")
        return back and (lambda _b: back())
    if name == "page" and STARTS["web console"].up(b):
        STARTS["web console"].off(b)
        return STARTS["web console"].on
    if name in ("bluetooth", "web console") and s.up(b):
        s.off(b)
        return s.on
    return None


STARTS = {
    "speaker": Start(_val(AUD + "start()"), _val(AUD + "out()[0] == 1"), needs=("speaker",)),
    "mic": Start(_val(MIC + "open(%d)" % OWNER), _val(MIC + "owner() == %d" % OWNER),
                 _val(MIC + "close(%d)" % OWNER), needs=("mic",)),
    "usb host": Start(_usb_again, _val(USB + "count() >= 0"), needs=("usb_host",)),
    "wifi": Start(_do("ws.spine.wifi_hold('dev')", 4.0), lambda b: on_glass.station_up(b) is True,
                  _do("ws.spine.wifi_release('dev')", 5.0), needs=("net",)),
    "bluetooth": Start(_ble("start()", 2.0), lambda b: _ble("available")(b) is True,
                       _ble("stop()", 3.0), needs=("ble",)),
    "lobby": Start(_lobby_on, lambda b: True, _lobby_off, needs=("net",)),
    "lora": Start(_val(LORA + "open(%d)" % OWNER), _val(LORA + "owner() == %d" % OWNER),
                  _val(LORA + "close(%d)" % OWNER), needs=("lora",)),
    "web console": Start(_do("ws.web.turn(True)", 8.0), _val("ws.web.switched_on()"),
                         _do("ws.web.turn(False)", 6.0), needs=("net", "web")),
    "page": Start(_page_on, _page_up, _page_off, needs=("net", "web", "http")),
    "song": Start(_song_on, _val("(__import__('dev_media').now() or {}).get('state') == 'playing'"),
                  _do("__import__('dev_media').stop()", 2.0), needs=("media", "speaker")),
    "shell": Start(_shell, lambda b: True, lambda b: None, needs=("sh",)),
    "python cart": Start(*_cart("Brick Siege")),
    "lua cart": Start(*_cart("SRAM Grow"), needs=("lua",), push=on_glass.sram_grow_push),
    "native cart": Start(*_cart("Lanes Wasm"), needs=("wasm",), push=on_glass.lanes_carts_push),
}
RADIO = ("wifi", "lobby", "web console", "page")


@pytest.fixture(scope="module")
def boots():
    return {"fresh": False}


def _fresh(board, boots):
    """The board on a boot of this module's: the rows share one, and a row
    that split its space, or stopped half way, leaves the next another."""
    if not boots["fresh"]:
        glass.reboot(board)
        board.drain(3.0)
    boots["fresh"] = False              # until this row ends well


def _let_go(board):
    board.pyval("__import__('moy_play').sram_hold(0)", timeout=20, strict=True)


def _hold(board, big):
    """The main heap squeezed: the held bytes came off its largest block."""
    for kb in HOLDS_KB:
        got = board.pyval("__import__('moy_play').sram_hold(%d)" % (kb * 1024), timeout=20,
                          strict=True)
        if got and big - board.pyval(HEAP, strict=True)[1] >= HELD:
            return
    _let_go(board)
    raise AssertionError("no hold of %s KB took %d bytes off the largest block, %d"
                         % (HOLDS_KB, HELD, big))


def _whole(what, free, big, ends, parted):
    print("LATE %s: free %d, then %s; largest %d, then %s" % (
        what, free, [e[0] for e in ends], big, [e[1] for e in ends]))
    for f, b in ends:
        assert big - b <= max(0, free - f) + CLASS, (
            "%s splits internal SRAM: free %d to %d, largest %d to %d; between free pieces: %s"
            % (what, free, f, big, b, parted or "nothing made since the boot"))


@needs("console", "caches")
def test_nothing_made_since_the_boot_splits_the_free_space(board):
    """The session's own boot, after every check of it: no block made since
    stands between two large free pieces but the PINNED ones. It runs before
    a row below boots the board again."""
    parted = splitters(board)
    for below, above, blocks in parted:
        print("SPLIT %d | %d: %s" % (below, above, "; ".join(blocks)))
    loose = [s for s in parted if not all(any(p in b for p in PINNED) for b in s[2])]
    assert not loose, loose


# Small blocks into the holes of internal SRAM, and past them: what a drive's
# turn at the port, or a cart, takes while the USB host is stopped.
HOLES = """
def _holes():
    import moy_alloc as a
    ws._g['_held'] = [a.alloc(n, a.MEMORY_INTERNAL)
                      for n in (800, 400, 216, 196, 148, 100, 84, 64, 40, 24) for _ in range(12)]
def _holes_free():
    import moy_alloc as a
    for b in ws._g.pop('_held'): a.free(b)
ws._g['_holes'], ws._g['_holes_free'] = _holes, _holes_free
"""


@needs("console", "caches", "usb_host", "esp32p4")
def test_the_usb_host_started_again_stands_where_it_stood(board, boots):
    """The host's stop, its holes taken by others, its start and the others
    gone: none of its blocks parts the free space (moy_usb_keep.h)."""
    _fresh(board, boots)
    boots["fresh"] = True                   # the next row boots its own
    board.pyexec(HOLES, timeout=20, strict=True)
    n = board.pyval(USB + "count()", timeout=20, strict=True)
    assert board.pyval(USB + "port_yield()", timeout=20) == 0
    board.drain(1.0)
    board.pyexec("ws._g['_holes']()", timeout=20, strict=True)
    try:
        board.pyval(USB + "port_resume()", timeout=20)
        end = time.monotonic() + 15.0
        while time.monotonic() < end and board.pyval(USB + "count()", timeout=20) != n:
            board.drain(0.5)
    finally:
        board.pyexec("ws._g['_holes_free']()", timeout=20, strict=True)
    assert board.pyval(USB + "count()", timeout=20) == n
    parted = splitters(board)
    for s in parted:
        print("SPLIT %d | %d: %s" % (s[0], s[1], "; ".join(s[2])))
    assert not parted, parted


@pytest.mark.parametrize("name", list(STARTS))
@needs("console", "caches")
def test_a_late_start_leaves_the_free_space_whole(board, boots, name):
    s = STARTS[name]
    lacks = [k for k in s.needs if not glass.has(k)]
    if lacks:
        pytest.skip("this board has no %s" % ", ".join(lacks))
    _fresh(board, boots)
    if name in RADIO and on_glass.rest_holders(board):
        boots["fresh"] = True
        pytest.skip("the SSH server holds the radio")
    if (name == "lobby" and glass.has("c6")
            and board.pyval("__import__('moy_c6').shim_version()", strict=True) is None):
        boots["fresh"] = True
        pytest.skip("this unit's C6 has no ESP-NOW")
    if s.push:
        s.push(board, glass.BOARD_DIR)
    if name == "song":
        from glass.test_sram import _song
        _song(board, SONG_AT)
    again = _aside(board, name, s)
    free, big = board.pyval(HEAP, strict=True)
    ends = []
    try:
        for _ in range(2 if s.off else 1):
            _hold(board, big)
            try:
                s.on(board)
                assert s.up(board), "%s did not start" % name
            finally:
                _let_go(board)
                if s.off:
                    s.off(board)
            board.drain(0.5)
            ends.append(board.pyval(HEAP, strict=True))
        parted = splitters(board)
    finally:
        if again:
            again(board)
        if name == "song":
            board.pyval("__import__('os').remove(%r)" % SONG_AT, timeout=20)
    _whole(name, free, big, ends, parted)
    boots["fresh"] = True


@needs("console", "caches", "lua", "ble")
def test_bluetooth_started_beside_a_game_leaves_the_free_space_whole(board, boots):
    """Bluetooth turned on for the first time while a game runs: its blocks lie
    between the game's until the game ends, then it starts again by itself
    (native/moy_input/moy_ble_task.c, THE MOVE) and stands where a start at
    the desk puts it."""
    from glass.test_sram import grown
    if glass.has("esp32p4"):
        pytest.skip("this board's radio takes none of its internal memory")
    _fresh(board, boots)
    ble, floor = STARTS["bluetooth"], None
    was = ble.up(board)
    if not was and not _ble("settings_status()[0]")(board):
        pytest.skip("Bluetooth is turned off in this board's Settings")
    on_glass.sram_grow_push(board, glass.BOARD_DIR)
    try:
        if not was:
            ble.on(board)
            assert ble.up(board), "Bluetooth did not start at the desk"
        free, big = board.pyval(HEAP, strict=True)
        ble.off(board)
        line = board.pyval("__import__('moy_play').sram()", strict=True)
        need = line[0] + line[1 + board.pyval("__import__('moy_play').SRAM_BLE", strict=True)]
        floor = board.pyval("__import__('moycore').sram_report()[2]", strict=True) // 1024
        board.pyval("__import__('moycore').set_sram_floor(%d)" % (need // 1024 + 6), strict=True)
        with grown(board, "SRAM Grow"):
            ble.on(board)
            assert ble.up(board), "Bluetooth did not start beside the game"
            beside = board.pyval(HEAP, strict=True)
            made = board.pyval("__import__('time').ticks_ms()", strict=True)
        board.drain(4.0)
        assert ble.up(board), "Bluetooth is not back after the game"
        end = board.pyval(HEAP, strict=True)
        parted = splitters(board)
        print("BLE BESIDE at the desk %d of %d, beside the game %d of %d (at %d ms), after it %d of %d"
              % (big, free, beside[1], beside[0], made, end[1], end[0]))
        assert not parted and big - end[1] <= CLASS, (big, end, parted)
    finally:
        if floor is not None:
            board.pyval("__import__('moycore').set_sram_floor(%d)" % floor, timeout=20)
        if ble.up(board) and not was:
            ble.off(board)
        elif was and not ble.up(board):
            ble.on(board)
    boots["fresh"] = True


@needs("console", "caches", "speaker", "net", "ble")
def test_radios_inside_a_stream_leave_the_free_space_whole(board, boots):
    """Both radios come up while a compiled cart's sound streams, and stay
    past its end (a game that joins a match): the speaker's long ring comes
    back to its own memory (native/moy_audio/moy_aud_out.c, chan_swap)."""
    _fresh(board, boots)
    if on_glass.rest_holders(board):
        boots["fresh"] = True
        pytest.skip("the SSH server holds the radio")
    wifi, ble = STARTS["wifi"], STARTS["bluetooth"]
    was = ble.up(board)
    if was:
        ble.off(board)
    board.pyval(AUD + "start()", timeout=20, strict=True)
    free, big = board.pyval(HEAP, strict=True)
    s = board.pyval(AUD + "snd_open(512)", strict=True)
    assert s > 0, "no stream"
    try:
        on_glass.snd_plays(board, s)
        board.drain(0.6)                # the feeder swaps between blocks
        ble.on(board)
        wifi.on(board)
        assert ble.up(board) and wifi.up(board), "the radios did not start"
        board.pyval(AUD + "snd_close(%d)" % s, timeout=20)
        board.drain(0.8)
    finally:
        board.pyval(AUD + "snd_close(%d)" % s, timeout=20)
        wifi.off(board)
        ble.off(board)
    after = board.pyval(HEAP, strict=True)
    parted = splitters(board)
    if was:
        ble.on(board)
    _whole("radios inside a stream", free, big, [after], parted)
    boots["fresh"] = True
