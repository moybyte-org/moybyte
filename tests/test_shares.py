"""THE SHARES' ROWS (native/moy_play/moy_play.h, P2.1): each console board's
line, the fit check a taker of each row asks, and the kill threshold the rows
derive, on the host's build of the C (runtime/host/moy_play.py) standing in
for each board's line."""

import itertools
import pytest

from runtime import moy_play as mp
from runtime.run import player_fit as fit

KIB, MIB = 1024, 1 << 20
CONSOLES = ("tdeck", "guition_s3", "p4", "guition_p4", "elecrow_p4")
ROWS = {"procs": mp.SHARE_PROCS, "media": mp.SHARE_MEDIA, "rings": mp.SHARE_RINGS,
        "elf": mp.SHARE_ELF, "lanes": mp.SHARE_LANES}


@pytest.fixture
def board():
    yield lambda name: mp.share_use(name)
    mp.share_use(None)


def test_the_host_has_no_line():
    assert mp.shares() is None
    assert mp.kill_below(0) is None
    assert fit.board_share() is None


def test_each_console_has_a_line_and_nothing_else_does():
    for name in CONSOLES:
        assert mp.shares(name) is not None
    for name in ("xiao_zero", "web", "host", "nope"):
        assert mp.shares(name) is None
    assert not mp.share_use("xiao_zero")


def test_the_s3s_rows_are_what_their_desks_keep_above_the_cart_floor():
    """Both S3s have the cart floor, the rings, ELF and lanes; the T-Deck has
    MEDIA, and the Guition S3, the one-running-thing tier for media, has
    none: ABSENT (None), never 0."""
    for name in ("tdeck", "guition_s3"):
        procs, media, rings, elf, lanes = mp.shares(name)
        assert procs == 4 * MIB
        assert rings is not None and 0 < rings <= 64 * KIB
        assert elf == 256 * KIB and lanes == 64 * KIB
    assert mp.shares("tdeck")[mp.SHARE_MEDIA] == 192 * KIB
    assert mp.shares("guition_s3")[mp.SHARE_MEDIA] is None


def test_the_p4s_have_every_row():
    for name in ("p4", "guition_p4", "elecrow_p4"):
        assert all(v is not None and v > 0 for v in mp.shares(name))
        assert mp.shares(name)[mp.SHARE_PROCS] == 7 * MIB


@pytest.mark.parametrize("name", CONSOLES)
def test_admission_counts_the_procs_row(name):
    assert fit.board_share(name) == mp.shares(name)[mp.SHARE_PROCS]


def test_held_and_the_kill_threshold_read_only_what_runs_reserved(board):
    """moy_share_held answers for the refused kinds (MEDIA, RINGS, ELF,
    LANES): what the standing rows and PROCS book in the ledger moves neither
    the Player's given_back nor moy_share_kill_below."""
    from runtime import moy_mem as mm
    assert board("tdeck")
    kill, procs, kernel = mp.kill_below(0), mp.share_held(mp.SHARE_PROCS), mm.held(mm.KERNEL)
    rows = [mm.row(mm.PROCS, "a window"), mm.row(mm.KERNEL, "a block")]
    ps = [mm.take(r, 64 * KIB) for r in rows]
    try:
        assert mm.held(mm.KERNEL) == kernel + 64 * KIB
        assert mp.share_held(mp.SHARE_PROCS) == procs == 0
        assert mp.share_held(mm.KERNEL) == 0
        assert mp.kill_below(0) == kill
    finally:
        for p, r in zip(ps, rows):
            assert mm.give(p) == mm.OK and mm.end(r) == mm.OK
    lanes = mm.row(mm.LANES, "a lane")
    assert mm.charge(lanes, 8 * KIB) == mm.OK
    assert mp.share_held(mp.SHARE_LANES) == 8 * KIB
    assert mp.kill_below(0) == kill - 8 * KIB
    mm.uncharge(lanes, 8 * KIB)
    assert mm.end(lanes) == mm.OK


def test_an_event_ring_is_a_take_from_the_rings_row(board):
    """native/moy_input's rings a task writes are takes from the PSRAM
    ledger's RINGS row (native/moy_kernel/moy_mem.h), held to THE SHARES'
    RINGS cap: a source gets a ring while the cap has room and none past it,
    and its bytes go back when the table is freed. (Each row's cap and the
    kill threshold over the ledger are tests/test_mem_ledger.py's.)"""
    import gc
    from runtime import moy_input as mi
    from runtime import moy_mem as mm
    gc.collect()
    gc.disable()                # no other table's give lands mid-count
    try:
        mi.InputTable().__del__()   # a first free makes the kernel's table
        board("tdeck")
        base = mp.share_held(mp.SHARE_RINGS)
        t = mi.InputTable()     # its "local" source's ring
        one = mp.share_held(mp.SHARE_RINGS) - base
        assert one > 0
        t.source("probe")
        assert mp.share_held(mp.SHARE_RINGS) == base + 2 * one
        cap = mp.shares("tdeck")[mp.SHARE_RINGS]
        filler = mm.row(mm.RINGS, "filler")
        assert mm.charge(filler, cap - base - 2 * one) == mm.OK      # the cap reached
        t.source("starved")                     # a source with no ring
        assert mp.share_held(mp.SHARE_RINGS) == cap
        mm.uncharge(filler, cap)
        mm.end(filler)
        t.__del__()
        assert mp.share_held(mp.SHARE_RINGS) == base
    finally:
        gc.enable()


# -- THE SRAM BUDGET (native/moy_play/moy_play.h) ------------------------------

SRAM_ROWS = {"display": mp.SRAM_DISPLAY, "radio": mp.SRAM_RADIO, "audio": mp.SRAM_AUDIO,
             "lua": mp.SRAM_LUA, "svcs": mp.SRAM_SVCS, "kernel": mp.SRAM_KERNEL,
             "ble": mp.SRAM_BLE}


def test_the_sram_budget_has_a_line_for_every_console_and_none_elsewhere(board):
    for name in CONSOLES + ("cores3",):
        line = mp.sram(name)
        assert line is not None and len(line) == 1 + mp.SRAM_ROWS
        assert line[0] > 0
    for name in ("xiao_zero", "c3_zero", "web", "host", "nope"):
        assert mp.sram(name) is None
    assert mp.sram() is None                    # the host's own: no line
    assert mp.sram_fit(mp.SRAM_AUDIO, 0)        # ...so every start fits


def test_a_board_lacking_an_owner_has_its_row_absent_never_0():
    """The P4s flush through no bounce slots (DSI and the PPA read PSRAM)
    and their Bluetooth is the C6's; the Guition S3 has no MEDIA row, so no music start."""
    for name in ("p4", "guition_p4", "elecrow_p4"):
        assert mp.sram(name)[1 + mp.SRAM_DISPLAY] is None
        assert mp.sram(name)[1 + mp.SRAM_BLE] is None
    assert mp.sram("guition_s3")[1 + mp.SRAM_AUDIO] is None
    for name in CONSOLES:
        assert all(v is None or v > 0 for v in mp.sram(name))


def test_the_lua_row_is_the_games_internal_cap():
    """MOYCORE_SRAM_CAP (native/moycore/moycore_lua.c): a game's Lua heap
    takes no more internal SRAM than its row."""
    import re
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / "native" / "moycore"
           / "moycore_lua.c").read_text()
    cap = int(re.search(r"#define MOYCORE_SRAM_CAP \((\d+) \* 1024\)", src).group(1))
    for name in CONSOLES:
        assert mp.sram(name)[1 + mp.SRAM_LUA] == cap * KIB


@pytest.mark.parametrize("name", CONSOLES)
@pytest.mark.parametrize("row", ("radio", "audio", "svcs", "ble"))
def test_a_start_fits_while_it_leaves_the_floor_and_not_one_byte_past(board, name, row):
    board(name)
    line = mp.sram()
    floor, need = line[0], line[1 + SRAM_ROWS[row]]
    r = SRAM_ROWS[row]
    if need is None:                            # no such start on this board
        assert mp.sram_fit(r, 0)
        return
    assert mp.sram_fit(r, floor + need)
    assert not mp.sram_fit(r, floor + need - 1)
    assert not mp.sram_fit(r, floor - 1)
    assert not mp.sram_fit(r, 0)


# DMA-capable internal bytes measured on glass (moy_kernel.sram_dip, 2026-12-23,
# the T-Deck, the S3 with the least of them): free at the idle desk, and what
# each start took of them.
DESK, TAKES = 115795, {"radio": 38748, "ble": 49544, "audio": 7964, "svcs": 356}


@pytest.mark.parametrize("name", ("tdeck", "cores3"))
@pytest.mark.parametrize("order", sorted(itertools.permutations(TAKES)))
def test_every_start_fits_whatever_the_order(board, name, order):
    """Both radios, music and an app's service together, from any of them
    first to any of them last: a refusal that turned on the order was the
    fault (Bluetooth first refused Wi-Fi, both radios refused music)."""
    board(name)
    free = DESK
    for what in order:
        assert mp.sram_fit(SRAM_ROWS[what], free), (what, free, order)
        free -= TAKES[what]
    assert free >= mp.sram()[0], free           # the floor, still there
    # Music again, the speaker running: its row is taken, so it takes nothing.
    assert mp.sram_fit(mp.SRAM_AUDIO, mp.sram_spent(mp.SRAM_AUDIO, free))


def test_bluetooths_row_holds_what_its_start_takes_in_the_notes_words(board):
    """Its row covers the measured start, and a refusal names the run that
    has the memory; both texts fit the notification (moy_notes.h)."""
    import re
    from pathlib import Path
    for name in ("tdeck", "guition_s3", "cores3"):
        assert mp.sram(name)[1 + mp.SRAM_BLE] >= TAKES["ble"], name
    help_ = "Close an app, or turn off Wi-Fi, and it starts by itself."
    s, b = mp.sram_words("Bluetooth", "Star Catcher", help_, True)
    assert s == "Bluetooth starts after this game"
    assert mp.sram_words("Bluetooth", "", help_, True)[0] == \
        "Can't start Bluetooth: not enough memory"
    assert mp.sram_words("the music", "Star Catcher", "", False)[0] == \
        "Can't start the music: not enough memory"
    assert b == ("There's no room for it beside Star Catcher. "
                 "Quit that, and it starts by itself.")
    assert mp.sram_words("Wi-Fi", "Star Catcher", "", False)[1].endswith("Quit that, then try again.")
    assert mp.sram_words("Bluetooth", "", help_, True)[1] == help_
    head = (Path(__file__).resolve().parent.parent / "native" / "moy_kernel"
            / "moy_notes.h").read_text()
    most = lambda n: int(re.search(r"#define MOY_NOTES_%s (\d+)u" % n, head).group(1))
    assert len(mp.sram_words("the music", "", "", False)[0]) <= most("SUMMARY")
    assert len(mp.sram_words("Bluetooth", "W" * 47, help_, True)[1]) <= most("BODY")


def test_every_radio_and_musics_start_asks_the_one_check():
    """The three starts the kernel makes go through moy_sram_start with the
    row that is theirs (their literals, where the header is out of reach)."""
    from pathlib import Path
    native = Path(__file__).resolve().parent.parent / "native"
    for path, row in (("moy_net/moy_wifi.c", "%du /* MOY_SRAM_RADIO */" % mp.SRAM_RADIO),
                      ("moy_input/moy_ble_task.c", "%du /* MOY_SRAM_BLE */" % mp.SRAM_BLE),
                      ("moy_media/moy_media.c", "MOY_SRAM_AUDIO")):
        assert "!moy_sram_start(" + row in (native / path).read_text(), path
    src = (native / "moy_input" / "moy_ble_task.c").read_text()
    start = src[src.index("bool moy_ble_start(void) {"):]
    assert start.index("if (!room())") < start.index("nimble_port_init()")
    assert start.index("if (!room())") < start.index("esp_hosted_connect_to_slave()")


def test_a_start_over_its_own_row_still_leaves_the_floor(board):
    board("cores3")
    floor, need = mp.sram()[0], mp.sram()[1 + mp.SRAM_AUDIO]
    fits = lambda free: mp.sram_fit(mp.SRAM_AUDIO, mp.sram_spent(mp.SRAM_AUDIO, free))
    assert fits(floor) and not fits(floor - 1) and not mp.sram_fit(mp.SRAM_AUDIO, floor)
    assert need
    board("guition_s3")                         # no speaker: nothing to add back
    assert mp.sram_spent(mp.SRAM_AUDIO, 5) == 5


def test_a_lua_run_that_may_start_the_radio_leaves_the_radio_its_start():
    """The Lua heap's floor while a run may start the radio
    (device/moycore_glue.py's RADIO_FLOOR_KB) leaves the station's start its
    row above the board's floor, or the radio a multiplayer Lua cart opens
    would be refused. The S3s' own radio is the start the check refuses; a
    P4's is the C6's, its link made at boot."""
    import moycore_glue
    for name in ("tdeck", "guition_s3", "cores3"):
        line = mp.sram(name)
        if line[1 + mp.SRAM_RADIO] is not None:
            assert moycore_glue.RADIO_FLOOR_KB * KIB >= line[0] + line[1 + mp.SRAM_RADIO], name
