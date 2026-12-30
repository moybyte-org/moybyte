"""The PSRAM ledger (native/moy_kernel/moy_mem.h, native/moy_kernel/memory_budget.md)
on the host, over a fake heap standing in for a board's PSRAM and the host's
build of THE SHARES' lines standing in for its caps (runtime/host/moy_mem.py,
runtime/host/moy_play.py's share_use).

What phase 1 counts: rows and their blocks, the caps, the counted-only PROCS,
the lock discipline, and every refusal's text. Phase 2's: THE HEAP, the gc
heap's areas as the HEAP row's blocks, held to the reserve. Phase 4's: THE
CACHES, made only from headroom, dropped in the declared order on the VM's
task alone, and the chaos lever. Phase 5's: THE RUNS, a run's need held as a
reservation the reserve counts, and THE SHORTFALL, posted to the VM's task."""

import os
import sys

import pytest

from runtime import moy_mem as mm
from runtime import moy_play as mp

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))

KIB, MIB = 1024, 1 << 20
CONSOLES = ("tdeck", "guition_s3", "cores3", "p4", "guition_p4", "elecrow_p4")


@pytest.fixture
def heap():
    """An 8 MiB fake PSRAM heap and a table of 512 entries; the host's own
    ledger again afterwards."""
    mm.fake(8 * MIB, 512)
    yield
    mp.share_use(None)
    mm.fake(0)


def test_a_take_books_its_bytes_to_its_row_and_a_give_returns_them(heap):
    r = mm.row(mm.BUFS, "sheet")
    assert r
    p = mm.take(r, 12 * KIB)
    q = mm.take(r, 5000)
    assert p and q
    assert mm.row_bytes(r) == 12 * KIB + 5000
    assert mm.held(mm.BUFS) == 12 * KIB + 5000
    st = mm.stats()
    assert st[3] == 2, "the two blocks and nothing else in the table"   # table_used
    assert mm.give(p) == mm.OK and mm.give(q) == mm.OK
    assert mm.row_bytes(r) == 0 and mm.held(mm.BUFS) == 0
    assert mm.end(r) == mm.OK
    assert mm.end(r) == mm.STALE


def test_a_row_ends_only_once_it_holds_nothing(heap):
    r = mm.row(mm.PROCS, "a run")
    p = mm.take(r, 8 * KIB)
    assert mm.charge(r, 1000) == mm.OK
    assert mm.end(r) == mm.HELD
    why = mm.why()
    assert "'a run'" in why and "8192 bytes" in why and "give its blocks" in why
    mm.give(p)
    mm.uncharge(r, 1000)
    assert mm.end(r) == mm.OK


def test_a_give_of_a_block_the_ledger_never_booked_is_refused_and_not_freed(heap):
    before = mm.stats()[12]                                  # strays
    used = mm.fake_read()[0]
    assert mm.give(0x12345640) == mm.STALE
    assert mm.stats()[12] == before + 1
    assert "never booked" in mm.why() and "moy_kfree" in mm.why()
    assert mm.fake_read()[0] == used, "a stray is never handed to the heap"


def test_the_standing_rows_are_one_per_kind_and_never_end(heap):
    rows = {mm.kind_row(k) for k in range(mm.KINDS)}
    assert len(rows) == mm.KINDS and 0 not in rows
    assert all(mm.end(r) == mm.STALE for r in rows)
    assert mm.kind_name(mm.RINGS) == "rings" and mm.kind_name(mm.KINDS) is None


def test_the_rows_live_on_the_heap_and_a_heap_without_room_keeps_the_standing_ones():
    """The rows are made beside the table from the ledger's heap, off
    internal SRAM; a heap that cannot hold them leaves the standing rows,
    and a row asked past them is refused by name."""
    try:
        mm.fake(8 * MIB, 512)
        assert mm.fake_read()[1] == 3                # the rows, the table and the caches
        r = mm.row(mm.BUFS, "a sheet")
        assert r and mm.end(r) == mm.OK
        mm.fake(1 * KIB, 512)
        assert mm.stats()[3] == 0                            # no table either
        assert all(mm.kind_row(k) for k in range(mm.KINDS))
        assert mm.row(mm.BUFS, "a sheet") == 0
        assert "all %d rows are live" % (1 + mm.KINDS) in mm.why()
    finally:
        mm.fake(0)


def test_a_board_with_no_table_gives_its_heap_no_block_for_rows():
    """The C3's ledger (no PSRAM, no table: moy_kmem.h) keeps the standing
    rows alone, static: its one heap gives the ledger no block, so making it
    at boot costs the board's internal SRAM nothing."""
    try:
        mm.fake(8 * MIB, 0)
        assert mm.stats()[3] == 0
        assert mm.fake_read()[:2] == (0, 0)
        assert all(mm.kind_row(k) for k in range(mm.KINDS))
        assert mm.row(mm.BUFS, "a sheet") == 0
    finally:
        mm.fake(0)


def test_the_table_keeps_its_high_water_and_refuses_past_its_room(heap):
    r = mm.row(mm.BUFS, "many")
    got = []
    while True:
        p = mm.take(r, 4 * KIB)
        if not p:
            break
        got.append(p)
    st = mm.stats()
    assert st[2] == 512 and st[4] == st[3] == len(got) == 511     # cap, high, used
    assert "block table is full" in mm.why() and "MOY_MEM_ROW_MIN" in mm.why()
    for p in got:
        mm.give(p)
    assert mm.stats()[3] == 0 and mm.stats()[4] == len(got)
    mm.end(r)


def test_a_heap_refusal_names_the_row_the_bytes_and_the_heap(heap):
    mm.fake_largest(64 * KIB)
    r = mm.row(mm.GLASS, "canvas")
    assert not mm.take(r, 128 * KIB)
    why = mm.why()
    assert "'canvas'" in why and "131072 bytes" in why and "largest 65536" in why
    assert mm.row_bytes(r) == 0
    mm.end(r)


@pytest.mark.parametrize("name", CONSOLES)
@pytest.mark.parametrize("kind", (mm.MEDIA, mm.RINGS, mm.ELF, mm.LANES))
def test_a_shares_kind_is_held_to_its_cap_on_each_line(heap, name, kind):
    """Takes and charges together fit up to the kind's cap on the line and not
    one byte past it, the refusal naming the row, the cap and the fix; an
    absent kind refuses every one, the smallest too."""
    mp.share_use(name)
    cap = mp.shares(name)[kind]
    r = mm.row(kind, "probe")
    if cap is None:
        assert mm.charge(r, 1) == mm.FIT
        assert "no %s row" % mm.kind_name(kind) in mm.why()
        mm.end(r)
        return
    p = mm.take(r, 4 * KIB)
    assert p
    assert mm.charge(r, cap - 4 * KIB - 100) == mm.OK
    assert mm.charge(r, 100) == mm.OK
    assert mm.held(kind) == cap
    assert mm.charge(r, 1) == mm.FIT
    assert not mm.take(r, 4 * KIB)
    why = mm.why()
    assert "'probe'" in why and "cap is %d" % cap in why and "moy_play.h" in why
    mm.uncharge(r, 100)
    assert mm.charge(r, 101) == mm.FIT
    assert mm.charge(r, 100) == mm.OK
    mm.give(p)
    mm.uncharge(r, cap)
    assert mm.held(kind) == 0
    mm.end(r)


@pytest.mark.parametrize("name", CONSOLES)
def test_procs_is_counted_and_never_refused(heap, name):
    """Admission and the scheduler read PROCS (runtime/run/player_fit.py), so
    phase 1 counts a take past its cap (`over`) and refuses nothing."""
    mp.share_use(name)
    cap = mp.shares(name)[mm.PROCS]
    r = mm.row(mm.PROCS, "run")
    over = mm.stats()[8]
    assert mm.charge(r, cap) == mm.OK
    p = mm.take(r, 8 * KIB)
    assert p and mm.stats()[8] == over + 1
    mm.give(p)
    mm.uncharge(r, cap)
    mm.end(r)


def test_with_no_line_nothing_is_refused_and_everything_is_counted(heap):
    r = mm.row(mm.RINGS, "rings")
    assert mm.charge(r, 1 << 30) == mm.OK
    assert mm.held(mm.RINGS) == 1 << 30
    mm.uncharge(r, 1 << 30)
    mm.end(r)


@pytest.mark.parametrize("name", CONSOLES)
def test_the_kill_threshold_reads_the_ledgers_rows(heap, name):
    mp.share_use(name)
    rows = mp.shares(name)
    present = sum(v for v in rows if v is not None)
    assert mp.kill_below(0) == present
    if rows[mm.RINGS]:
        r = mm.row(mm.RINGS, "ring")
        p = mm.take(r, 4 * KIB)
        assert mp.share_held(mm.RINGS) == 4 * KIB
        assert mp.kill_below(0) == present - 4 * KIB
        mm.give(p)
        mm.end(r)


def test_nothing_reaches_the_heap_under_the_lock(heap):
    """The lock is a leaf: the heap is asked outside it (moy_mem.h, THE LOCK)."""
    r = mm.row(mm.BUFS, "b")
    ps = [mm.take(r, n) for n in (4 * KIB, 9000, 64 * KIB)]
    for p in ps:
        mm.give(p)
    mm.fake_largest(1)
    assert not mm.take(r, 4 * KIB)
    used, allocs, frees, locked, _pages = mm.fake_read()
    assert allocs >= 3 and frees >= 3
    assert locked == 0
    mm.end(r)


def test_a_booked_block_moves_between_rows_and_unbooks(heap):
    """What another allocator of the ledger made (moy_kalloc, moy_pages) is
    booked, moved as the glass moves a pooled buffer, and taken off again."""
    a, b = mm.row(mm.GLASS, "lent"), mm.kind_row(mm.CACHE)
    cache = mm.held(mm.CACHE)
    addr = 0x40000000
    assert mm.book(a, addr, 16 * KIB) == mm.OK
    assert mm.row_bytes(a) == 16 * KIB
    assert mm.move(addr, b) == mm.OK
    assert mm.row_bytes(a) == 0 and mm.held(mm.CACHE) == cache + 16 * KIB
    assert mm.unbook(addr) == b
    assert mm.held(mm.CACHE) == cache
    assert mm.unbook(addr) == 0
    mm.end(a)


def test_a_block_booked_again_at_its_address_replaces_the_old(heap):
    """A block freed past the ledger leaves its entry; the next block made at
    that address replaces it and the old row loses its bytes (`stale`)."""
    a, b = mm.row(mm.BUFS, "old"), mm.row(mm.BUFS, "new")
    stale = mm.stats()[13]
    mm.book(a, 0x48000000, 8 * KIB)
    mm.book(b, 0x48000000, 4 * KIB)
    assert mm.row_bytes(a) == 0 and mm.row_bytes(b) == 4 * KIB
    assert mm.stats()[13] == stale + 1
    mm.unbook(0x48000000)
    mm.end(a)
    mm.end(b)




def test_the_glass_books_its_buffers_by_use():
    """The glass's pixel allocator books each buffer in the ledger
    (native/moy_glass/moy_buf.h, THE LEDGER): the glass's own under GLASS, a
    cart owner's under PROCS, the CACHE role and the pool under CACHE."""
    from runtime import glass_binding as g
    g.evict()                               # what an earlier check pooled
    k0, c0, x0 = mm.held(mm.GLASS), mm.held(mm.PROCS), mm.held(mm.CACHE)
    o = g.owner("t_ledger")
    a = g.buf(300, g.ROLE_SCRATCH)
    b = g.buf(500, g.ROLE_LAYER, o)
    c = g.buf(700, g.ROLE_CACHE)
    assert mm.held(mm.GLASS) == k0 + 300
    assert mm.held(mm.PROCS) == c0 + 500
    assert mm.held(mm.CACHE) == x0 + 700
    a.release()
    c.release()
    g.owner_end(o)                          # the layer goes to the pool: a cache
    assert mm.held(mm.PROCS) == c0
    assert mm.held(mm.CACHE) == x0 + 500
    g.evict()
    assert mm.held(mm.CACHE) == x0 and mm.held(mm.GLASS) == k0


# -- THE HEAP (moy_mem.h; tools/patch_gc_ledger.py calls these) ----------------

KEEP, LENT = 3 * MIB, 1 * MIB         # an S3's figures (its mpconfigboard.h)


@pytest.fixture
def s3_heap(heap):
    """The fake 8 MiB PSRAM with an S3's reserve and a window whose blocks
    start at 256 KiB (moy_pages.h's MOY_PAGES_MIN)."""
    mm.heap_reserve(KEEP, LENT)
    mm.fake_pages(256 * KIB)
    yield
    mm.need_end()


def _fill(n):
    """PSRAM taken down by `n` bytes in one KERNEL block, given back by the
    caller."""
    return mm.take(mm.kind_row(mm.KERNEL), n)


def test_an_area_is_a_block_of_the_heap_row_and_a_give_frees_it(s3_heap):
    first = mm.heap_area(64 * KIB)
    assert first and mm.held(mm.HEAP) == 64 * KIB
    area, got = mm.heap_grow(20 * KIB, 512 * KIB)
    assert area and got == 512 * KIB
    assert mm.held(mm.HEAP) == 576 * KIB
    assert mm.fake_read()[4] == 1, "the grown area is pages, the first one block"
    assert mm.give(area) == mm.OK and mm.give(first) == mm.OK
    assert mm.held(mm.HEAP) == 0


def test_a_growth_needs_pages_not_one_contiguous_block(s3_heap):
    """PSRAM in pieces: no block holds the step, but its pages add up."""
    mm.fake_largest(128 * KIB)
    area, got = mm.heap_grow(300 * KIB, 512 * KIB)
    assert area and got == 512 * KIB
    mm.give(area)


def test_without_the_pages_a_growth_takes_the_largest_block_never_less_than_needed(s3_heap):
    mm.fake_pages(0)
    mm.fake_largest(200 * KIB)
    area, got = mm.heap_grow(150 * KIB, 512 * KIB)
    assert area and got == 200 * KIB, "as much of the step as one block holds"
    mm.give(area)
    refused = mm.stats()[7]
    assert mm.heap_grow(250 * KIB, 512 * KIB) == (None, 0), "never an area too small"
    assert mm.stats()[7] == refused + 1
    assert "growth of 256000 bytes" in mm.why()
    assert "free what the console holds" in mm.why()


def test_a_growth_leaves_the_desk_reserve_and_the_lent_one_while_a_run_reserves(s3_heap):
    """The reserve is the desk's figure, and the lent figure while a run
    reserves (its need met, nothing left to take): a growth that would cut
    into it is refused whole, never cut down below what was needed."""
    free = 8 * MIB - mm.fake_read()[0]
    hog = _fill(free - KEEP - 200 * KIB)          # 200 KiB of room past the desk's reserve
    assert mm.heap_room() == 200 * KIB
    area, got = mm.heap_grow(150 * KIB, 512 * KIB)
    assert area and got == 200 * KIB, "the step cut to the room, at least what was needed"
    mm.give(area)
    assert mm.heap_grow(300 * KIB, 512 * KIB) == (None, 0)
    why = mm.why()
    assert "past the reserve" in why and "%d stay the C side's" % KEEP in why
    assert mm.need(64 * KIB, 0) and mm.need(0, 0)
    assert mm.heap_lent()
    assert mm.heap_room() == 200 * KIB + KEEP - LENT
    area, got = mm.heap_grow(300 * KIB, 512 * KIB)
    assert area and got == 512 * KIB
    mm.give(area)
    mm.need_end()
    assert not mm.heap_lent()
    assert mm.heap_grow(300 * KIB, 512 * KIB) == (None, 0)
    mm.give(hog)


def test_a_board_with_no_reserve_grows_to_its_last_bytes(heap):
    """The P4s keep no desk reserve (their mpconfigboard.h define neither
    figure): the room is what PSRAM has."""
    free = 8 * MIB - mm.fake_read()[0]
    hog = _fill(free - 300 * KIB)
    assert mm.heap_room() == 300 * KIB
    area, got = mm.heap_grow(100 * KIB, 2 * MIB)
    assert area and got == 300 * KIB
    mm.give(area)
    mm.give(hog)


def test_the_room_is_a_query_that_never_reaches_the_heap(s3_heap):
    before = mm.fake_read()[1:3]
    mm.fake_largest(64 * KIB)
    assert mm.heap_room() == 64 * KIB
    assert mm.fake_read()[1:3] == before


def test_a_cut_area_keeps_its_place_and_its_row_bytes_true(s3_heap):
    """The lent areas' tail cut (tools/patch_gc_shrink_tail.py) goes through
    moy_mem_resize: in place, the HEAP row's bytes follow it."""
    area, got = mm.heap_grow(20 * KIB, 512 * KIB)
    used = mm.fake_read()[0]
    assert mm.resize(area, 96 * KIB) == area
    assert mm.held(mm.HEAP) == 96 * KIB
    assert mm.fake_read()[0] == used - (512 - 96) * KIB
    assert mm.resize(area, 128 * KIB) is None, "a heap block does not grow where it stands"
    assert "cannot hold" in mm.why() and mm.held(mm.HEAP) == 96 * KIB
    assert mm.resize(0x12345640, 4 * KIB) is None and "never booked" in mm.why()
    mm.give(area)
    assert mm.held(mm.HEAP) == 0


# -- THE BUFFERS (moy_mem.buf, memory_budget.md decision 8) -----------------------

def test_a_buffer_is_a_zeroed_bufs_block_and_free_gives_it_back_and_empties_it(heap):
    held = mm.held(mm.BUFS)
    v = mm.buf(20000)                           # a block of whole cache lines
    assert len(v) == 20000 and not any(v[:64]) and not any(v[-64:])
    v[5:8] = b"abc"
    assert bytes(v[5:8]) == b"abc" and v[6] == ord("b")
    assert mm.held(mm.BUFS) == held + 20032
    mm.free(v)
    assert mm.held(mm.BUFS) == held
    with pytest.raises(ValueError, match="take a new one"):
        mm.free(v)


def test_a_buffer_nothing_references_gives_its_block_back(heap):
    import gc
    held = mm.held(mm.BUFS)
    v = mm.buf(9000)
    copy = v[:100]                              # a slice is a copy: it holds no block
    del v
    gc.collect()
    assert mm.held(mm.BUFS) == held and len(copy) == 100


def test_a_take_a_collect_can_answer_counts_no_refusal(heap):
    import gc

    class Cycle:                                # a Buf only the collector frees
        pass
    mm.fake(1200 * 1024, 512)
    refused = mm.stats()[7]
    c = Cycle()
    c.me, c.buf = c, mm.buf(700 * 1024)
    del c
    assert mm.fake_read()[0] >= 700 * 1024, "the cycle holds its block until a collect"
    v = mm.buf(700 * 1024)                      # past the free room until the collect
    assert len(v) == 700 * 1024 and mm.stats()[7] == refused
    mm.free(v)
    gc.collect()


def test_free_refuses_anything_but_a_buf(heap):
    with pytest.raises(TypeError):
        mm.free(bytearray(10))
    with pytest.raises(TypeError):
        mm.free(memoryview(bytearray(10)))


def test_a_buffer_the_heap_cannot_give_raises_memoryerror_naming_the_ledger(heap):
    mm.fake_largest(4096)
    with pytest.raises(MemoryError, match=r"moy_mem.buf\(9216\): moy_mem: 'bufs' asked 9216"):
        mm.buf(9216)


def test_the_vms_end_gives_back_every_buffer_it_left(heap):
    vs = [mm.buf(10240 + 64 * i) for i in range(20)]   # past one batch of the sweep
    other = mm.take(mm.kind_row(mm.GLASS), 8192)
    used = mm.fake_read()[0]
    assert mm.give_row(mm.kind_row(mm.BUFS)) == 20
    assert mm.held(mm.BUFS) == 0
    assert mm.fake_read()[0] == used - sum(10240 + 64 * i for i in range(20))
    assert mm.row_of(other) == mm.kind_row(mm.GLASS), "another row's block stays"
    del vs                                      # their finalisers give nothing twice
    import gc
    gc.collect()
    assert mm.fake_read()[0] == used - sum(10240 + 64 * i for i in range(20))
    mm.give(other)


# -- THE CACHES (moy_mem.h) -----------------------------------------------------

STEP = 512 * KIB                      # an S3's growth step (MOYBYTE_GC_GROW_MAX)
CACHES, CACHE_BYTES, DROPS, DROP_BYTES, CACHE_REFUSED = 14, 15, 10, 11, 9
REFUSED, POSTS, RESERVED, RUNS = 7, 16, 17, 18


@pytest.fixture
def s3_line(heap):
    """The fake 8 MiB PSRAM with an S3's reserve and growth step; the chaos
    lever off and the caller the VM's task again afterwards."""
    mm.heap_reserve(KEEP, LENT, STEP)
    yield
    mm.chaos(mm.CHAOS_OFF)
    mm.elsewhere(False)
    mm.poster(False)
    mm.need_end()
    mm.seen_drops()


def _down_to(free):
    """PSRAM taken down to `free` bytes in one KERNEL block."""
    return _fill(8 * MIB - mm.fake_read()[0] - free)


def test_a_cache_is_made_only_from_headroom(s3_line):
    """Rule 3: free less the cache stays at the reserve plus a step."""
    filler = _down_to(KEEP + STEP + 300 * KIB)
    ok = mm.cache_raw(mm.STAMP, 200 * KIB)
    assert ok and mm.cached(ok)
    refused = mm.stats()[CACHE_REFUSED]
    assert not mm.cache_raw(mm.STAMP, 200 * KIB), "the second would sit inside the line"
    assert mm.stats()[CACHE_REFUSED] == refused + 1
    why = mm.why()
    assert "stamp cache" in why and "refused" in why and "draws without it" in why
    mm.give(ok)
    mm.give(filler)
    assert not mm.cached(ok)


def test_a_cache_of_pages_counts_what_its_runs_hold_beside_its_bytes(s3_line):
    """A cache made of pages takes the heap its bytes and what its runs hold
    beside them (a run's front and tail, `held`), and the stats' cache bytes
    count both: the heap's free bytes and the cache bytes move by the same
    amount when it is made and when it goes, which a check that sets one
    against the other (the pause menu's, tests/glass/test_carts.py) rests on.
    A cache that is one heap block counts its own bytes."""
    mm.fake_pages(256 * KIB)
    mm.fake_front(12 * KIB)
    free0, bytes0 = mm.stats()[0], mm.stats()[CACHE_BYTES]
    page = mm.cache_raw(mm.HELD_PAGE, 1200 * KIB, flags=mm.KMEM_PSRAM | mm.KMEM_PAGES)
    assert page and mm.fake_read()[4] == 1, "made as pages"
    free1, bytes1 = mm.stats()[0], mm.stats()[CACHE_BYTES]
    assert free0 - free1 == 1212 * KIB, "the fake's block of pages holds its front"
    assert bytes1 - bytes0 == free0 - free1
    flat = mm.cache_raw(mm.STAMP, 100 * KIB)
    assert flat and mm.fake_read()[4] == 1
    assert mm.stats()[CACHE_BYTES] - bytes1 == 100 * KIB
    mm.give(flat)
    mm.give(page)
    assert (mm.stats()[0], mm.stats()[CACHE_BYTES]) == (free0, bytes0)
    mm.fake_front(0)
    mm.fake_pages(0)


SPARE_BYTES, SPARE_PAGES = 21, 22


def test_the_spare_is_the_caches_a_take_would_drop_and_no_other_block(s3_line):
    """What the drift, the end's free and room, and the residue count as free
    (tools/perf_pass.py, THE SPARE): a held cache is not in it, nor a cache
    made a row's block again, and the drops give back exactly it."""
    mm.fake_pages(256 * KIB)
    flat, page = mm.cache_raw(mm.STAMP, 100 * KIB), \
        mm.cache_raw(mm.SNAPSHOT, 600 * KIB, flags=mm.KMEM_PSRAM | mm.KMEM_PAGES)
    held, kept = mm.cache_raw(mm.HELD_PAGE, 300 * KIB), mm.cache_raw(mm.STRIP, 40 * KIB)
    mm.hold(held)
    assert mm.uncache(kept, mm.kind_row(mm.BUFS)) == mm.OK
    st = mm.stats()
    assert st[SPARE_BYTES] == 700 * KIB and st[SPARE_PAGES] == 600 * KIB
    assert st[CACHE_BYTES] == 1000 * KIB, "the held one is a cache still"
    assert [mm.fake_block(p)[1] for p in (flat, page, held, kept)] == [True, True, False, False]
    free = st[0]
    while mm.drop(8 * MIB - 1 * MIB, True):
        pass
    assert mm.stats()[0] == free + 700 * KIB and mm.stats()[SPARE_BYTES] == 0
    assert mm.cached(held) and mm.fake_block(kept) == (40 * KIB, False)
    mm.unhold(held)
    assert mm.stats()[SPARE_BYTES] == 300 * KIB
    mm.give(held)
    mm.give(kept)
    mm.fake_pages(0)


def test_the_passs_drop_leaves_a_held_cache_and_no_other(s3_line, monkeypatch):
    """perf_pass.DROP_CACHES, the word the end probe and the soak drop with,
    on the ledger itself: a held cache among them stops no drop, and none is
    made until the lever goes back."""
    import sys
    import perf_pass as pp
    monkeypatch.setitem(sys.modules, "moy_mem", mm)
    stamp, held, strip = (mm.cache_raw(o, n * KIB) for o, n in
                          ((mm.STAMP, 300), (mm.SNAPSHOT, 200), (mm.STRIP, 100)))
    mm.hold(held)
    free = mm.stats()[0]
    assert eval(pp.DROP_CACHES) == 0
    assert not mm.cached(stamp) and not mm.cached(strip) and mm.cached(held)
    assert mm.stats()[0] == free + 400 * KIB
    assert not mm.cache_raw(mm.STAMP, 4 * KIB)
    mm.chaos(mm.CHAOS_OFF)
    again = mm.cache_raw(mm.STAMP, 4 * KIB)
    assert again
    mm.unhold(held)
    mm.give(held)
    mm.give(again)


def _census(site, p):
    """The census of `site`, which asked for the block at `p` alone, from
    the row a board's kalloc_sites gives of it."""
    import perf_pass as pp
    n, spare = mm.fake_block(p)
    return pp.census([(1, n, 1, n if spare else 0)], {1: site})


def test_a_cache_left_is_no_residue_until_somebody_holds_it(s3_line):
    import perf_pass as pp
    p = mm.cache_raw(mm.SNAPSHOT, 200 * KIB)
    assert pp.residue({}, _census("px_cache", p)) == []
    mm.hold(p)
    assert pp.residue({}, _census("px_cache", p)) == ["px_cache"]
    mm.unhold(p)
    assert mm.uncache(p, mm.kind_row(mm.GLASS)) == mm.OK
    assert pp.residue({}, _census("px_cache", p)) == ["px_cache"]
    mm.give(p)
    q = mm.take(mm.kind_row(mm.BUFS), 5000)
    assert pp.residue({}, _census("mem_buf", q)) == ["mem_buf"]
    mm.give(q)


def test_whether_psram_has_a_whole_piece_is_the_growth_step(s3_line):
    assert mm.whole()
    mm.fake_largest(STEP - 1)
    assert not mm.whole()
    mm.fake_largest(STEP)
    assert mm.whole()
    mm.fake_largest(0)


def test_a_size_refused_is_refused_at_once_until_there_is_more_room(s3_line):
    """A holder asks when it wants its cache, on frames: while a run's
    reservation takes the headroom one refusal is counted, and the cache is made
    once the run ended. A size the heap had no block for waits for as much more
    to be free, a smaller one does not."""
    n = 200 * KIB

    def refused():
        return mm.stats()[CACHE_REFUSED]
    was = refused()
    assert mm.need(7 * MIB, 1 * MIB), mm.why()
    assert not mm.cache_raw(mm.STAMP, n) and refused() == was + 1
    assert not mm.cache_raw(mm.STAMP, n) and not mm.cache_raw(mm.STAMP, 2 * n) and refused() == was + 1
    mm.need_end()
    p = mm.cache_raw(mm.STAMP, n)
    assert p
    mm.give(p)
    filler = _down_to(KEEP + 4 * STEP)          # past where the largest block is asked
    mm.fake_largest(64 * KIB)
    assert not mm.cache_raw(mm.STAMP, n) and "the heap gave none" in mm.why()
    mm.fake_largest(0)
    assert not mm.cache_raw(mm.STAMP, n) and refused() == was + 2
    p = mm.cache_raw(mm.STAMP, n // 8)
    assert p
    mm.give(p)
    mm.give(filler)
    p = mm.cache_raw(mm.STAMP, n)
    assert p and refused() == was + 2
    mm.give(p)


def test_a_refused_size_waits_from_the_least_that_was_free_since(s3_line):
    """Less free than at the refusal asks nothing again; and a run that took
    memory and gave it back leaves the holder a new chance at the same free
    bytes, whose blocks may lie otherwise now."""
    n = 200 * KIB
    filler = _down_to(KEEP + 6 * STEP)
    mm.fake_largest(160 * KIB)
    assert not mm.cache_raw(mm.STAMP, n)
    was = mm.stats()[CACHE_REFUSED]
    runs = []
    for _ in range(4):                          # a new low each time
        runs.append(_fill(128 * KIB))
        assert runs[-1]
        assert not mm.cache_raw(mm.STAMP, n)
    assert mm.stats()[CACHE_REFUSED] == was
    mm.fake_largest(0)
    for p in runs:
        mm.give(p)
    p = mm.cache_raw(mm.STAMP, n)
    assert p, "as much free as at the refusal, in one piece"
    mm.give(p)
    mm.give(filler)


def test_near_the_line_a_cache_leaves_the_largest_block_a_step(s3_line):
    filler = _down_to(KEEP + 3 * STEP)
    mm.fake_largest(STEP + 64 * KIB)
    assert not mm.cache_raw(mm.STAMP, 128 * KIB)
    assert "largest block" in mm.why()
    mm.fake_largest(0)
    mm.chaos(mm.CHAOS_OFF)              # (the refusal it remembers: no byte came free since)
    p = mm.cache_raw(mm.STAMP, 128 * KIB)
    assert p
    mm.give(p)
    mm.give(filler)


def test_a_required_take_drops_caches_in_order_oldest_first_no_further_than_needed(s3_line):
    a = mm.cache_raw(mm.RETAINED, 600 * KIB)
    b = mm.cache_raw(mm.STAMP, 600 * KIB)
    c = mm.cache_raw(mm.STAMP, 600 * KIB)
    d = mm.cache_raw(mm.POOL, 100 * KIB)
    filler = _down_to(400 * KIB)
    epoch = mm.epoch()
    drops = mm.stats()[DROPS]
    p = mm.take(mm.kind_row(mm.BUFS), 1000 * KIB)
    assert p, mm.why()
    assert not mm.cached(d) and not mm.cached(b), "the pool, then the oldest stamp"
    assert mm.cached(c) and mm.cached(a), "no further than the take needed"
    assert mm.stats()[DROPS] == drops + 2 and mm.epoch() != epoch
    for q in (p, a, c, filler):
        mm.give(q)


def test_a_fit_check_drops_one_cache_a_step_in_order_and_only_on_the_vms_task(s3_line):
    """moy_mem_drop: a fit check that reads its own room (the VM-stop
    verdict, the Player's fit) drops the next unheld cache in the drop order
    each step, never a held one, and nothing off the VM's task or where the
    caches left cannot make its total; where PSRAM has the total free it
    drops still, for the block or the whole pages it is short of (#389)."""
    a = mm.cache_raw(mm.STAMP, 600 * KIB)
    b = mm.cache_raw(mm.STAMP, 600 * KIB)
    d = mm.cache_raw(mm.POOL, 100 * KIB)
    mm.hold(b)
    filler = _down_to(400 * KIB)
    mm.elsewhere(True)
    assert not mm.drop(1000 * KIB) and mm.cached(d), "another task drops nothing"
    mm.elsewhere(False)
    assert not mm.drop(4 * MIB) and mm.cached(d), "the caches cannot make 4 MiB"
    drops = mm.stats()[DROPS]
    assert mm.drop(1000 * KIB) and not mm.cached(d) and mm.cached(a), "the pool first"
    assert mm.drop(300 * KIB, pages=True) and not mm.cached(a), "free, but pages short"
    assert not mm.drop(300 * KIB, pages=True) and mm.cached(b), "a held cache stays"
    assert mm.stats()[DROPS] == drops + 2
    mm.unhold(b)
    for q in (b, filler):
        mm.give(q)


def test_a_cache_of_pages_is_dropped_for_a_block_one_of_its_pages_holds(s3_line):
    """PSRAM in small pieces, 2 MB of it free: a Lua table of 64 KB found no block while three pages'
    pictures stood, each made of whole 64 KB pages, and the app ended for want of memory."""
    mm.fake_pages(256 * KIB)
    small, large = (mm.cache_raw(mm.SNAPSHOT, n * KIB, flags=mm.KMEM_PSRAM | mm.KMEM_PAGES) for n in (600, 2000))
    mm.fake_largest(40 * KIB)
    assert not mm.drop(256 * KIB) and mm.cached(small), "its runs may be 64 KB each"
    assert mm.drop(64 * KIB) and not mm.cached(small) and mm.cached(large)
    assert mm.drop(128 * KIB) and not mm.cached(large), "31 whole pages in 16 runs: one run has two"
    mm.fake_largest(0)
    mm.fake_pages(0)


def test_the_home_s_retained_frame_drops_before_a_shelf_cover(s3_line):
    """memory_budget.md 4.4: a cover goes last, after the retained frame,
    however old it is."""
    cover = mm.cache_raw(mm.COVER, 600 * KIB)
    frame = mm.cache_raw(mm.RETAINED, 600 * KIB)
    filler = _down_to(400 * KIB)
    p = mm.take(mm.kind_row(mm.BUFS), 900 * KIB)
    assert p, mm.why()
    assert not mm.cached(frame) and mm.cached(cover)
    for q in (p, cover, filler):
        mm.give(q)


def test_a_held_cache_is_never_dropped(s3_line):
    a = mm.cache_raw(mm.POOL, 600 * KIB)
    b = mm.cache_raw(mm.BACKDROP, 600 * KIB)
    mm.hold(a)
    filler = _down_to(300 * KIB)
    p = mm.take(mm.kind_row(mm.BUFS), 800 * KIB)
    assert p and mm.cached(a) and not mm.cached(b)
    mm.unhold(a)
    q = mm.take(mm.kind_row(mm.BUFS), 600 * KIB)
    assert q and not mm.cached(a), "unheld, it is the next drop"
    for r in (p, q, filler):
        mm.give(r)


def test_the_drops_stop_when_the_caches_left_cannot_help(s3_line):
    a = mm.cache_raw(mm.STAMP, 100 * KIB)
    filler = _down_to(100 * KIB)
    drops = mm.stats()[DROPS]
    assert not mm.take(mm.kind_row(mm.BUFS), 1 * MIB)
    assert mm.cached(a) and mm.stats()[DROPS] == drops, "100 KiB of caches cannot make 1 MiB"
    mm.give(a)
    mm.give(filler)


def test_scattered_pages_are_not_dropped_for_a_contiguous_take(s3_line):
    mm.fake_pages(256 * KIB)
    a = mm.cache_raw(mm.STAMP, 512 * KIB, 0x02 | 0x80)
    assert a
    mm.fake_largest(64 * KIB)
    drops = mm.stats()[DROPS]
    assert not mm.take(mm.kind_row(mm.BUFS), 128 * KIB)
    assert mm.cached(a) and mm.stats()[DROPS] == drops
    mm.fake_largest(0)
    mm.give(a)


def test_a_take_on_another_task_drops_nothing_and_posts_its_shortfall(s3_line):
    """THE SHORTFALL: off the VM's task a take drops nothing; its owner posts
    the shortfall, the VM's task makes the drops, and the take is asked once
    more. With no way to the VM's task the post is refused, naming why."""
    a = mm.cache_raw(mm.STAMP, 600 * KIB)
    filler = _down_to(300 * KIB)
    mm.elsewhere(True)
    assert not mm.take(mm.kind_row(mm.BUFS), 800 * KIB)
    assert mm.cached(a)
    assert not mm.post(800 * KIB, 800 * KIB) and mm.cached(a)
    assert "no VM's task took the shortfall" in mm.why()
    mm.poster(True)
    posts = mm.stats()[POSTS]
    assert mm.post(800 * KIB, 800 * KIB) and not mm.cached(a)
    assert mm.stats()[POSTS] == posts + 1
    p = mm.take(mm.kind_row(mm.BUFS), 800 * KIB)
    assert p, "its own retry, once the drops made the room"
    mm.poster(False)
    mm.elsewhere(False)
    mm.give(p)
    mm.give(filler)


def test_on_the_vms_task_a_shortfall_is_dropped_for_in_place(s3_line):
    a = mm.cache_raw(mm.STAMP, 600 * KIB)
    filler = _down_to(300 * KIB)
    posts = mm.stats()[POSTS]
    assert mm.post(800 * KIB, 0) and not mm.cached(a)
    assert mm.stats()[POSTS] == posts, "nothing posted: the VM's task drops itself"
    assert not mm.post(4 * MIB, 0), "no cache left can make it"
    assert "cannot make the rest" in mm.why()
    mm.give(filler)


def test_a_shortfall_of_pages_counts_whole_pages(s3_line):
    """A memory made of pages has only the whole pages of the free bytes:
    free bytes in pieces count for a plain shortfall and not for one of
    pages, which drops a cache to make the pages up."""
    mm.fake_pages(256 * KIB)
    a = mm.cache_raw(mm.STAMP, 600 * KIB)
    filler = _down_to(1 * MIB)
    mm.fake_scatter(400 * KIB)
    assert mm.post(800 * KIB, 0) and mm.cached(a), "800 KiB of bytes are free"
    assert mm.post_pages(800 * KIB) and not mm.cached(a), "624 KiB of pages: a drop"
    assert not mm.post_pages(4 * MIB)
    assert "as pages, which whole pages hold" in mm.why()
    mm.fake_scatter(0)
    mm.give(filler)


def test_no_drop_runs_under_the_lock(s3_line):
    a = mm.cache_raw(mm.STAMP, 600 * KIB)
    filler = _down_to(300 * KIB)
    locked = mm.fake_read()[3]
    p = mm.take(mm.kind_row(mm.BUFS), 800 * KIB)
    assert p and not mm.cached(a) and mm.seen_drops() == [0]
    assert mm.fake_read()[3] == locked, "the drop and the free ran after the lock"
    mm.give(p)
    mm.give(filler)


def test_a_growth_drops_caches_to_keep_the_reserve(s3_line):
    a = mm.cache_raw(mm.BAKE, 1 * MIB)
    filler = _down_to(KEEP + 200 * KIB)
    area, got = mm.heap_grow(400 * KIB, STEP)
    assert area and got >= 400 * KIB and not mm.cached(a)
    assert mm.fake_read()[0] + KEEP <= 8 * MIB
    mm.give(area)
    mm.give(filler)


def test_a_cache_made_where_it_stands_and_made_required_again(s3_line):
    r = mm.row(mm.GLASS, "a window")
    p = mm.take(r, 64 * KIB)
    assert mm.cache_of(p, mm.STAMP) == mm.OK
    assert mm.row_bytes(r) == 0 and mm.held(mm.CACHE) == 64 * KIB
    assert mm.uncache(p, r) == mm.OK
    assert mm.row_bytes(r) == 64 * KIB and not mm.cached(p)
    assert mm.uncache(p, r) == mm.STALE, "a block that is no cache"
    mm.give(p)
    mm.end(r)


def test_the_chaos_lever_drops_every_unheld_cache_or_refuses_every_one(s3_line):
    a = mm.cache_raw(mm.COVER, 64 * KIB)
    b = mm.cache_raw(mm.COVER, 64 * KIB)
    mm.hold(b)
    mm.chaos(mm.CHAOS_DROP)
    p = mm.take(mm.kind_row(mm.BUFS), 4 * KIB)
    assert not mm.cached(a) and mm.cached(b), "every unheld cache, at a take that fits"
    mm.chaos(mm.CHAOS_REFUSE)
    assert not mm.cache_raw(mm.COVER, 4 * KIB)
    assert "chaos" in mm.why()
    mm.chaos(mm.CHAOS_OFF)
    mm.unhold(b)
    for q in (p, b):
        mm.give(q)


def test_a_cache_buffer_is_live_until_dropped_and_then_reads_empty(s3_line):
    c = mm.cache(100 * KIB, mm.COVER)
    assert c.live and len(c) == 100 * KIB
    c[0] = 7
    filler = _down_to(200 * KIB)
    with c.hold():
        p = mm.take(mm.kind_row(mm.BUFS), 250 * KIB)
        assert not p and c.live, "held: the take is refused, never the cache"
    p = mm.take(mm.kind_row(mm.BUFS), 250 * KIB)
    assert p and not c.live and len(c) == 0
    mm.free(c)                                  # a dropped cache: nothing to give
    mm.give(p)
    mm.give(filler)
    mm.chaos(mm.CHAOS_REFUSE)
    refused = mm.cache(64, mm.COVER)
    assert not refused.live and len(refused) == 0


def test_a_dropped_glass_cache_points_its_canvas_nowhere_and_releases_its_view(s3_line):
    from runtime import glass_binding as g
    b = g.cache(64 * KIB, mm.SNAPSHOT)
    assert b.live and b.nbytes == 64 * KIB
    view = b.view
    mm.chaos(mm.CHAOS_DROP)
    keep = g.buf(64, g.ROLE_SCRATCH)            # a take: every unheld cache drops
    assert not b.live
    with pytest.raises(ValueError):
        view[0]
    keep.release()
    mm.chaos(mm.CHAOS_REFUSE)
    assert not g.cache(64, mm.SNAPSHOT).live


# -- THE RUNS (moy_mem.h) -------------------------------------------------------

def test_a_runs_need_drops_caches_until_it_fits_and_holds_its_room(s3_line):
    """Decision 6: the need drops what it must, then the row holds it; its
    takes draw it down; met, the rest goes back and the reserve is the lent
    figure; ended, the desk's again. Neither the heap nor a cache grows into
    what is left."""
    a = mm.cache_raw(mm.STAMP, 600 * KIB)
    filler = _down_to(5 * MIB)
    need = 5 * MIB + 200 * KIB
    assert mm.need(need, 1 * MIB), mm.why()
    assert not mm.cached(a), "the stamp went to make the need's room"
    assert mm.heap_lent() and mm.stats()[RESERVED] == need and mm.stats()[RUNS] == 1
    free = 8 * MIB - mm.fake_read()[0]
    assert mm.heap_room() == max(0, free - LENT - need)
    assert mm.heap_grow(64 * KIB, STEP) == (None, 0), "the heap never grows into it"
    assert "a run's reservation among them" in mm.why()
    assert not mm.cache_raw(mm.STAMP, 64 * KIB), "nor a cache"
    load = mm.take(mm.kind_row(mm.PROCS), 4 * MIB)
    assert load and mm.stats()[RESERVED] == need - 4 * MIB, "its take draws it down"
    assert mm.need(0, 0), "the load answered: its need is met"
    assert mm.stats()[RESERVED] == 0 and mm.heap_lent()
    free = 8 * MIB - mm.fake_read()[0]
    assert mm.heap_room() == free - LENT
    mm.need_end()
    assert not mm.heap_lent() and mm.heap_room() == max(0, free - KEEP)
    assert mm.stats()[RUNS] == 0
    mm.give(load)
    mm.give(filler)


def test_what_more_a_module_plays_better_with_is_held_for_it_or_not_promised(s3_line):
    """A module's `heap` with a fifth number (runtime/system/cart_modules.py):
    the room the run is told of is free when it is told, the caches that were
    in it dropped, and stays free until its start has taken it from a task
    that can drop nothing; where the drops cannot make it, half a megabyte beside
    it, the run is told 0 and the stated need alone stays held."""
    from runtime.run.elf_run import ElfRuntime
    rt = ElfRuntime.__new__(ElfRuntime)
    rt.pages = lambda: 256 * KIB
    more = 2 * MIB
    stated = (3 * MIB, 1 * MIB)
    for free, told in ((5 * MIB + 812 * KIB, 2048), (5 * MIB + 212 * KIB, 0)):
        filler = _down_to(free)
        stamp = mm.cache_raw(mm.STAMP, 600 * KIB)
        assert stamp and mm.need(*stated)
        cart = {"heap": (2 * MIB, 1 * MIB, 0, 0, more)}
        rt.hold(cart, stated)
        assert cart["room_kib"] == told
        assert mm.cached(stamp) == (not told), "dropped for the room, or left where it cannot make it"
        held = stated[0] + (more if told else 0)
        assert mm.stats()[RESERVED] == held
        assert not mm.cache_raw(mm.STAMP, 1 * MIB), "no cache comes back into it"
        mm.elsewhere(True)
        takes = [mm.take(mm.kind_row(mm.PROCS), 1 * MIB) for _ in range(held // MIB)]
        mm.elsewhere(False)
        assert all(takes), mm.why()
        for p in takes:
            mm.give(p)
        mm.need_end()
        if not told:
            mm.uncache(stamp, 0)
        mm.give(filler)
    cart = {"heap": (2 * MIB, 1 * MIB, 0, 0, 0)}
    rt.hold(cart, stated)
    assert "room_kib" not in cart and not mm.heap_lent()


def test_a_start_with_no_pages_has_the_caches_dropped_past_what_it_states(s3_line):
    """An S3's free bytes lie in pieces, some too small for a module's blocks:
    the caches go for half a megabyte past the stated need, or a quarter, where
    they hold it, and the reservation stays the stated one."""
    from runtime.run.elf_run import ElfRuntime
    rt = ElfRuntime.__new__(ElfRuntime)
    rt.pages = lambda: 0
    stated = (3 * MIB, 1 * MIB)
    cart = {"heap": (2 * MIB, 1 * MIB, 0, 0, 0)}
    # beside a cache of 300 KB: what is free, and whether dropping it helps
    for free, drops in ((3 * MIB + 312 * KIB, True), (3 * MIB + 100 * KIB, True), (4 * MIB, False)):
        stamp = mm.cache_raw(mm.STAMP, 300 * KIB)
        filler = _down_to(free)
        assert stamp, mm.why()
        assert mm.need(*stated), mm.why()
        rt.hold(cart, stated)
        assert mm.cached(stamp) == (not drops), (free, drops)
        assert mm.stats()[RESERVED] == stated[0]
        mm.need_end()
        if mm.cached(stamp):
            mm.uncache(stamp, 0)
        mm.give(filler)


def test_a_need_counts_what_other_runs_have_still_to_take(s3_line):
    filler = _down_to(4 * MIB)
    a = mm.row(mm.PROCS, "a run")
    b = mm.row(mm.PROCS, "b run")
    assert mm.need_row(a, 3 * MIB, 0) == mm.OK
    assert mm.need_row(b, 2 * MIB, 0) == mm.NOMEM, "3 of the 4 free are a's"
    assert "'b run' needs 2097152 bytes" in mm.why() and "3145728 of it reserved" in mm.why()
    assert mm.need_row(b, 1 * MIB, 0) == mm.OK
    assert mm.stats()[RESERVED] == 4 * MIB
    assert mm.end(a) == mm.OK and mm.end(b) == mm.OK, "an ended row's reservation goes"
    assert not mm.heap_lent() and mm.stats()[RESERVED] == 0
    mm.give(filler)


def test_a_need_the_caches_cannot_make_is_refused_naming_the_run_and_the_fix(s3_line):
    a = mm.cache_raw(mm.STAMP, 100 * KIB)
    filler = _down_to(1 * MIB)
    r = mm.row(mm.PROCS, "doom")
    refused = mm.stats()[REFUSED]
    assert mm.need_row(r, 2 * MIB, 0) == mm.NOMEM
    assert mm.cached(a), "100 KiB of caches cannot make 1 MiB: none dropped"
    assert mm.stats()[REFUSED] == refused + 1 and not mm.heap_lent()
    why = mm.why()
    assert "'doom' needs 2097152 bytes" in why and "close what holds PSRAM" in why
    assert mm.need_row(r, 512 * KIB, 2 * MIB) == mm.NOMEM, "a block it cannot have"
    assert mm.need_row(mm.kind_row(mm.CACHE), 64, 0) == mm.BAD
    assert mm.end(r) == mm.OK
    assert mm.need_row(r, 64, 0) == mm.STALE and "no live row" in mm.why()
    mm.give(a)
    mm.give(filler)


# -- THE REGION and THE MARK (native/moy_kernel/moy_kmem.h; G4 of
# native/moy_kernel/memory_lifetimes_2026-12.md) -----------------------------------------


@pytest.mark.parametrize("n,life,flags,region", [
    (64 * KIB, mm.LIFE_BOARD, mm.KMEM_PSRAM, True),       # a lasting table, any size
    (16, mm.LIFE_KEPT, mm.KMEM_PSRAM, True),              # a small kept block
    (1024, mm.LIFE_KEPT, mm.KMEM_PSRAM, True),
    (1025, mm.LIFE_KEPT, mm.KMEM_PSRAM, False),           # a bigger one: the heap
    (64 * KIB, mm.LIFE_KEPT, mm.KMEM_PSRAM, False),
    (64, mm.LIFE_RUN, mm.KMEM_PSRAM, False),              # a run's: the heap's low end
    (64, mm.LIFE_BRIEF, mm.KMEM_PSRAM, False),
    (64, mm.LIFE_BOARD, mm.KMEM_INTERNAL, False),         # internal SRAM has no region
    (64, mm.LIFE_KEPT, 0, False),                         # the C library's rule
    (64, mm.LIFE_BOARD, mm.KMEM_PSRAM | mm.KMEM_DMA, False),
    (64, mm.LIFE_KEPT, mm.KMEM_PSRAM | mm.KMEM_PAGES, False),
    (64, 0, mm.KMEM_PSRAM, False),                        # no lifetime: refused anyway
])
def test_the_region_takes_what_lasts_and_nothing_else(n, life, flags, region):
    """A BOARD block of any size and a KEPT one of 1 KiB or less that ask
    PSRAM go to the region; a bigger kept one, a run's, a brief one and every
    other placement go where their flags say."""
    assert mm.route(n, life, flags) == region


def test_the_mark_keeps_the_alive_blocks_that_end_or_last_by_their_call():
    """THE MARK's table keeps RUN, BRIEF and BOARD blocks made after it
    (KEPT ones are not its), forgets each at its free, holds a run past a
    hole a free left, and counts what it has no room for."""
    mm.late(0)
    assert mm.late_list() is None
    mm.late(16)
    try:
        for i in range(8):
            mm.late_add(0x1000 + 8 * i, 0x42000000 + i, 100 + i, mm.LIFE_RUN)
        mm.late_add(0x9000, 0x42001000, 50, mm.LIFE_KEPT)
        mm.late_add(0x9008, 0x42002000, 70, mm.LIFE_BOARD)
        n, lost, rows = mm.late_list()
        assert n == 9 and lost == 0
        assert sorted(rows)[-1] == (0x42002000, 70, mm.LIFE_BOARD)
        for i in range(0, 8, 2):
            mm.late_del(0x1000 + 8 * i)
        n, lost, rows = mm.late_list()
        assert n == 5
        assert sorted(r[0] for r in rows) == [0x42000001, 0x42000003, 0x42000005,
                                              0x42000007, 0x42002000]
        mm.late_del(0xdead0)                        # a block it never kept
        for i in range(1, 8, 2):
            mm.late_del(0x1000 + 8 * i)
        mm.late_del(0x9008)
        assert mm.late_list() == (0, 0, [])
        for i in range(13):                         # three quarters of 16 fit
            mm.late_add(0x2000 + 8 * i, 1, 1, mm.LIFE_BRIEF)
        n, lost, _rows = mm.late_list()
        assert (n, lost) == (12, 1)
    finally:
        mm.late(0)


def test_the_mark_s_table_agrees_with_a_set_over_random_churn():
    import random
    rng = random.Random(7)
    mm.late(64)
    alive = {}
    try:
        for step in range(4000):
            if alive and rng.random() < 0.5:
                a = rng.choice(sorted(alive))
                mm.late_del(a)
                del alive[a]
            elif len(alive) < 48:
                a = 8 * rng.randrange(1, 400)
                if a not in alive:
                    alive[a] = step
                    mm.late_add(a, step, 1, mm.LIFE_RUN)
            n, lost, rows = mm.late_list(max_rows=64)
            assert lost == 0 and n == len(alive)
            assert sorted(r[0] for r in rows) == sorted(alive.values())
    finally:
        mm.late(0)


# -- THE LATE CHECK (native/moy_kernel/moy_kmem.h, THE GUARDS) ---------------


LATE_CHILD = """
import sys
sys.path.insert(0, %r)
from runtime import moy_mem as mm
mm.board_take(64)
print("before the mark: made", flush=True)
mm.host_mark(True)
mm.board_take(64)
print("after the mark: made", flush=True)
"""


def test_a_board_block_made_after_the_mark_stops_the_host_naming_its_site():
    """Before the mark a MOY_LIFE_BOARD block is the start's; after it, one
    from a site THE LATE SITES do not list stops the process and says which
    file and function made it. Run in a process of its own: the check
    aborts."""
    import subprocess
    import sys
    from pathlib import Path
    root = str(Path(__file__).resolve().parent.parent)
    done = subprocess.run([sys.executable, "-c", LATE_CHILD % root], capture_output=True,
                          text=True, timeout=300, cwd=root)
    assert done.returncode != 0, done.stdout + done.stderr
    assert "before the mark: made" in done.stdout
    assert "after the mark: made" not in done.stdout
    assert "moy_mem_host.c:moy_mem_host_board_take" in done.stderr, done.stderr


def test_the_late_sites_name_a_file_and_its_function_exactly():
    """A listed "file:func" passes; the same function in another file, a
    prefix of its name, or the file alone does not."""
    assert mm.late_listed("modmoy_spine.c", "spine_alloc")
    assert not mm.late_listed("moy_spine.c", "spine_alloc")
    assert mm.late_listed("moy_text.c", "font_changed")
    assert mm.late_listed("moy_text.c", "font_opened")
    assert not mm.late_listed("moy_text.c", "moy_font_load")
    assert not mm.late_listed("modmoy_spine.c", "spine_all")
    assert not mm.late_listed("modmoy_spine.c", "")
    assert not mm.late_listed("moy_mem_host.c", "moy_mem_host_board_take")
