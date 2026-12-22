"""moy_pages (native/moy_pages/moy_pages.h): big PSRAM blocks of scattered
64 KB pages mapped side by side, its bookkeeping over a fake PSRAM and page
table (native/moy_pages/moy_pages_host.c). The fake heap is page-grained: a
run of k pages takes k + 1, its tail in the page after."""

import ctypes
import os

import pytest

from runtime.host import native_build

ROOT = native_build.ROOT
PAGES = os.path.join(ROOT, "native", "moy_pages")
PAGE = 64 * 1024
KB = 1024


class Stats(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint32) for n in
                ("window", "used", "longest", "blocks", "runs", "peak", "made", "refused")]


@pytest.fixture(scope="module")
def lib():
    part = native_build.Part("moy_pages", ["moy_pages.h", "moy_pages.c", "moy_pages_host.c"], PAGES)
    path = native_build.build_parts("moy_pages", [part],
                                    os.path.join(ROOT, ".build", "moy_pages_c"))
    if path is None:
        pytest.skip(native_build.explain_no_cc())
    U32, P = ctypes.c_uint32, ctypes.c_void_p
    return native_build.load_cdll(path, (
        ("moy_pages_host_reset", [U32, U32], ctypes.c_int),
        ("moy_pages_host_pin", [U32], None),
        ("moy_pages_host_free_pages", [], U32),
        ("moy_pages_host_entry", [U32], ctypes.c_int32),
        ("moy_pages_host_errors", [], U32),
        ("moy_pages_host_window", [], ctypes.c_size_t),
        ("moy_pages_wants", [ctypes.c_size_t], ctypes.c_bool),
        ("moy_pages_alloc", [ctypes.c_size_t], P),
        ("moy_pages_free", [P], ctypes.c_bool),
        ("moy_pages_grow", [P, ctypes.c_size_t], ctypes.c_bool),
        ("moy_pages_cut", [P, ctypes.c_size_t], ctypes.c_bool),
        ("moy_pages_host_forgot", [], U32),
        ("moy_pages_room", [], ctypes.c_size_t),
        ("moy_pages_owns", [P], ctypes.c_bool),
        ("moy_pages_held", [P], ctypes.c_size_t),
        ("moy_pages_stats", [ctypes.POINTER(Stats)], None),
    ))


def stats(lib):
    s = Stats()
    lib.moy_pages_stats(ctypes.byref(s))
    return s


def entries(lib, ptr, n):
    first = (ptr - lib.moy_pages_host_window()) // PAGE
    return [lib.moy_pages_host_entry(first + i) for i in range(n)]


@pytest.fixture
def heap(lib):
    """A 256-page heap (16 MB) and a 128-page window."""
    assert lib.moy_pages_host_reset(256, 128) == 0
    yield lib
    assert lib.moy_pages_host_errors() == 0


def test_a_board_with_no_window_makes_no_blocks(lib):
    lib.moy_pages_host_reset(256, 0)
    assert not lib.moy_pages_wants(4 * 1024 * KB)
    assert lib.moy_pages_alloc(4 * 1024 * KB) is None
    assert stats(lib).window == 0


def test_a_block_is_pages_from_256_kb(heap):
    assert not heap.moy_pages_wants(256 * KB - 1)
    assert heap.moy_pages_wants(256 * KB)
    assert heap.moy_pages_alloc(200 * KB) is None
    assert stats(heap).refused == 0                # not wanted is not refused


def test_a_block_s_last_page_is_shared_with_the_heap_so_rounding_costs_nothing(heap):
    free = heap.moy_pages_host_free_pages()
    p = heap.moy_pages_alloc(1024 * KB + 100 * KB)   # 17.6 pages
    assert p and stats(heap).used == 18
    assert heap.moy_pages_host_free_pages() == free - 18      # the tail in the last page
    heap.moy_pages_free(p)
    assert heap.moy_pages_host_free_pages() == free


def test_a_whole_heap_gives_one_run_and_free_gives_it_back(heap):
    free = heap.moy_pages_host_free_pages()
    p = heap.moy_pages_alloc(1024 * KB)
    assert p and heap.moy_pages_owns(p)
    s = stats(heap)
    assert (s.used, s.blocks, s.runs, s.made) == (16, 1, 1, 1)
    phys = entries(heap, p, 16)
    assert phys == list(range(phys[0], phys[0] + 16))
    assert heap.moy_pages_host_free_pages() == free - 17          # its tail page too
    assert heap.moy_pages_free(p)
    assert heap.moy_pages_host_free_pages() == free
    assert entries(heap, p, 16) == [-1] * 16
    assert (stats(heap).used, stats(heap).blocks, stats(heap).peak) == (0, 0, 16)


def test_a_cut_up_heap_still_gives_a_block_its_pieces_add_up_to(heap):
    for page in range(0, 256, 6):                   # no free run longer than 5 pages
        heap.moy_pages_host_pin(page)
    free = heap.moy_pages_host_free_pages()
    p = heap.moy_pages_alloc(1024 * KB)
    assert p
    s = stats(heap)
    assert s.runs > 1 and s.used == 16
    phys = entries(heap, p, 16)
    assert len(set(phys)) == 16 and all(x % 6 for x in phys)      # no pinned page
    heap.moy_pages_free(p)
    assert heap.moy_pages_host_free_pages() == free


def test_a_block_in_too_many_pieces_is_refused_and_every_run_goes_back(heap):
    for page in range(0, 256, 3):                   # runs of one page, then a tail
        heap.moy_pages_host_pin(page)
    free = heap.moy_pages_host_free_pages()
    assert heap.moy_pages_alloc(17 * PAGE) is None
    assert heap.moy_pages_host_free_pages() == free
    s = stats(heap)
    assert (s.used, s.blocks, s.refused) == (0, 0, 1)
    assert heap.moy_pages_alloc(16 * PAGE)          # sixteen pieces is the most


def test_a_heap_with_too_few_pages_refuses_and_keeps_its_own(heap):
    for page in range(16, 256):
        heap.moy_pages_host_pin(page)
    assert heap.moy_pages_alloc(16 * PAGE) is None
    assert heap.moy_pages_host_free_pages() == 16
    assert heap.moy_pages_alloc(8 * PAGE)


def test_window_addresses_are_first_fit_and_a_gap_too_short_refuses(lib):
    lib.moy_pages_host_reset(256, 32)
    a, b, c = (lib.moy_pages_alloc(8 * PAGE) for _ in range(3))
    assert b - a == c - b == 8 * PAGE
    lib.moy_pages_free(b)
    assert stats(lib).longest == 8
    assert lib.moy_pages_alloc(16 * PAGE) is None   # 16 pages free, 8 and 8 apart
    assert lib.moy_pages_alloc(8 * PAGE) == b
    assert lib.moy_pages_host_errors() == 0


def test_only_a_block_s_own_address_is_freed(heap):
    p = heap.moy_pages_alloc(512 * KB)
    assert not heap.moy_pages_free(0x48000000)      # a heap address: the caller's
    assert heap.moy_pages_owns(p + PAGE)
    assert heap.moy_pages_free(p + PAGE)            # inside, not a block's start: nothing
    assert stats(heap).blocks == 1
    assert heap.moy_pages_free(p)
    assert stats(heap).blocks == 0


def test_blocks_come_and_go_all_day_and_leave_the_heap_whole(heap):
    free = heap.moy_pages_host_free_pages()
    live = []
    for i in range(400):
        size = (4 + i % 9) * PAGE
        p = heap.moy_pages_alloc(size)
        if p:
            live.append(p)
        if len(live) > 5 or not p:
            heap.moy_pages_free(live.pop(i % len(live)))
    for p in live:
        heap.moy_pages_free(p)
    s = stats(heap)
    assert (s.used, s.blocks, s.longest) == (0, 0, 128)
    assert heap.moy_pages_host_free_pages() == free


def test_a_block_of_whole_pages_grows_where_it_stands(heap):
    free = heap.moy_pages_host_free_pages()
    p = heap.moy_pages_alloc(8 * PAGE)
    before = entries(heap, p, 8)
    assert heap.moy_pages_grow(p, 20 * PAGE)
    assert entries(heap, p, 8) == before                  # its bytes stay where they were
    assert -1 not in entries(heap, p, 20)
    s = stats(heap)
    assert (s.used, s.blocks, s.peak) == (20, 1, 20)
    assert heap.moy_pages_grow(p, 12 * PAGE)              # smaller: it already holds it
    assert stats(heap).used == 20
    heap.moy_pages_free(p)
    assert heap.moy_pages_host_free_pages() == free
    assert entries(heap, p, 20) == [-1] * 20


def test_a_cut_up_heap_still_grows_a_block(heap):
    for page in range(0, 256, 6):
        heap.moy_pages_host_pin(page)
    free = heap.moy_pages_host_free_pages()
    p = heap.moy_pages_alloc(4 * PAGE)
    assert heap.moy_pages_grow(p, 24 * PAGE)
    phys = entries(heap, p, 24)
    assert len(set(phys)) == 24 and all(x % 6 for x in phys)
    heap.moy_pages_free(p)
    assert heap.moy_pages_host_free_pages() == free


def test_a_grow_that_cannot_stand_where_it_is_leaves_the_block_as_it_was(heap):
    a = heap.moy_pages_alloc(8 * PAGE)
    b = heap.moy_pages_alloc(8 * PAGE)                   # right after it in the window
    free = heap.moy_pages_host_free_pages()
    assert not heap.moy_pages_grow(a, 9 * PAGE)
    assert heap.moy_pages_host_free_pages() == free
    assert stats(heap).used == 16
    tail = heap.moy_pages_alloc(4 * PAGE + 100 * KB)      # ends inside a page
    assert not heap.moy_pages_grow(tail, 6 * PAGE)
    assert not heap.moy_pages_grow(a + PAGE, 9 * PAGE)    # not a block's start
    for page in range(256):                               # no heap pages left
        heap.moy_pages_host_pin(page)
    assert not heap.moy_pages_grow(b, 9 * PAGE)
    assert stats(heap).used == 16 + 6


def test_a_grow_in_too_many_pieces_gives_back_only_what_it_took(heap):
    for page in range(0, 256, 3):
        heap.moy_pages_host_pin(page)
    p = heap.moy_pages_alloc(8 * PAGE)                    # eight runs of one page
    free = heap.moy_pages_host_free_pages()
    assert not heap.moy_pages_grow(p, 17 * PAGE)          # nine more would be seventeen
    assert heap.moy_pages_host_free_pages() == free
    assert stats(heap).runs == 8
    assert heap.moy_pages_grow(p, 16 * PAGE)


def test_a_cut_keeps_the_block_where_it_stands_and_gives_the_rest_back(heap):
    """A gc area's tail cut (tools/patch_gc_shrink_tail.py): the pages past
    the new end unmapped and given back, the run it ends in trimmed, the
    window's lines over the rest of its last page dropped first."""
    free = heap.moy_pages_host_free_pages()
    p = heap.moy_pages_alloc(8 * PAGE)
    before = entries(heap, p, 8)
    assert heap.moy_pages_cut(p, 3 * PAGE + 1000)
    assert entries(heap, p, 4) == before[:4], "its bytes stay where they were"
    assert entries(heap, p, 8)[4:] == [-1] * 4
    assert stats(heap).used == 4
    assert heap.moy_pages_host_forgot() == PAGE - 1024    # 1000 rounds to a line
    assert heap.moy_pages_host_free_pages() == free - 4   # the tail in its last page
    assert not heap.moy_pages_grow(p, 5 * PAGE), "its last page is the heap's too"
    assert heap.moy_pages_cut(p, PAGE)                    # to a whole page: nothing to drop
    assert heap.moy_pages_host_forgot() == PAGE - 1024
    assert heap.moy_pages_host_free_pages() == free - 2
    heap.moy_pages_free(p)
    assert heap.moy_pages_host_free_pages() == free


def test_a_cut_up_block_gives_back_the_runs_past_its_new_end(heap):
    for page in range(0, 256, 4):                       # free runs of three pages
        heap.moy_pages_host_pin(page)
    free = heap.moy_pages_host_free_pages()
    p = heap.moy_pages_alloc(16 * PAGE)
    assert stats(heap).runs == 8                        # two pages of each
    assert heap.moy_pages_cut(p, 5 * PAGE)
    s = stats(heap)
    assert (s.used, s.runs) == (5, 3)
    assert heap.moy_pages_host_free_pages() == free - 8     # each run's pages and its tail's
    assert -1 not in entries(heap, p, 5)
    heap.moy_pages_free(p)
    assert heap.moy_pages_host_free_pages() == free


def test_only_a_block_s_own_bytes_are_cut(heap):
    p = heap.moy_pages_alloc(8 * PAGE)
    assert not heap.moy_pages_cut(p, 9 * PAGE), "a cut never grows"
    assert heap.moy_pages_cut(p, 8 * PAGE)
    assert not heap.moy_pages_cut(p + PAGE, PAGE)
    assert not heap.moy_pages_cut(0x1000, PAGE)
    assert stats(heap).used == 8


def test_the_room_is_the_whole_pages_the_heap_s_pieces_give_at_most_the_window_s(lib):
    lib.moy_pages_host_reset(256, 0)
    assert lib.moy_pages_room() == 0                      # no window, no pages
    lib.moy_pages_host_reset(256, 128)
    assert lib.moy_pages_room() == 128 * PAGE             # the window's longest run
    lib.moy_pages_host_reset(256, 256)
    for page in range(0, 256, 6):                         # pieces of five pages
        lib.moy_pages_host_pin(page)
    room = lib.moy_pages_room()
    assert room == 16 * 4 * PAGE                          # four of each of the sixteen a block takes
    p = lib.moy_pages_alloc(room)                         # sixteen pieces, as the room counts them
    assert p
    assert lib.moy_pages_room() == room                   # twenty-six pieces of four are left
    lib.moy_pages_free(p)
    assert lib.moy_pages_host_errors() == 0


def test_the_room_counts_only_the_pieces_one_block_may_have(lib):
    lib.moy_pages_host_reset(256, 256)
    for page in range(0, 256, 3):                         # 85 pieces of two pages: a page each
        lib.moy_pages_host_pin(page)
    room = lib.moy_pages_room()
    assert room == 16 * PAGE                              # sixteen of them, not 85
    assert lib.moy_pages_alloc(room + PAGE) is None       # what the room does not promise
    p = lib.moy_pages_alloc(room)
    assert p
    lib.moy_pages_free(p)
    assert lib.moy_pages_host_errors() == 0


def test_a_big_moy_alloc_buffer_is_the_heap_s_first_then_pages():
    """moy_alloc.alloc (a caps-named buffer, as big as Paint's 614,400 B drawing) asks the
    heap for one block first and takes pages only where it has none, zeroed
    as the heap's calloc is; every buffer goes back through the one release
    that tells the two apart. Pages first would make every big buffer pay the
    window's mapping on its reads, and a release that only knew the heap
    would hand it a window address."""
    import re
    with open(os.path.join(ROOT, "native", "moy_alloc", "modmoy_alloc.c")) as f:
        src = f.read()
    body = src.split("static mp_obj_t moy_alloc_alloc(", 1)[1].split("\n}\n", 1)[0]
    heap = body.index("heap_caps_aligned_calloc(")
    pages = body.index("moy_pages_alloc(")
    assert heap < pages < body.index("memset(buf, 0,")
    rel = src.split("static void buf_release(void *p) {", 1)[1].split("\n}\n", 1)[0]
    assert rel.index("moy_pages_free(p)") < rel.index("heap_caps_free(p)")
    assert not re.search(r"heap_caps_free\((buf|node->ptr)\)", src), \
        "a buffer freed past buf_release"


def test_a_board_run_holds_a_front_only_where_it_is_too_small_to_give_back():
    """A board's run the pads lift is the heap's aligned allocation, whose gap
    in front goes back to the free space the pads leave under it. One no pad
    lifts is a plain block a page longer, asked again aligned where its front
    is at least PG_PAD_LEAST and kept only in the plain block's place (the
    aligned search, two pages longer, may cut a bigger free block: Doom's fit
    on a T-Deck failed so), so a run holds a front, up to a page, only where
    it is too small to be worth having back and no small block settles in a
    gap of its own beside it. Every run plain held each gc area's front at an
    idle desk (#456). A plain run's handle carries bit 0, so its free and its
    trim reach the block under it."""
    with open(os.path.join(PAGES, "moy_pages_esp.c")) as f:
        src = f.read()
    body = src.split("static void *pg_run_alloc(size_t bytes) {", 1)[1].split("\n}\n", 1)[0]
    assert "bool aligned = np > 0;" in body
    assert body.index("heap_caps_aligned_alloc(") < body.index("heap_caps_malloc(pg_ask(want, false)")
    assert "handle ? NULL :" in body, "the plain block is asked only where no aligned run is"
    assert "if (np == 0 && block != NULL && pg_front(block) >= PG_PAD_LEAST) {" in body
    assert "pg_run(handle) < at || pg_run(handle) + want > at + pg_ask(want, false)" in body
    for fn in ("static void pg_run_free(void *handle) {", "static void pg_run_trim(void *handle,"):
        assert "pg_block(handle)" in src.split(fn, 1)[1].split("\n}\n", 1)[0], fn



def test_a_block_holds_its_runs_whole(heap):
    """moy_pages_held: the heap bytes behind a block, each run's heap block
    whole. On the fake a run of k pages holds k + 1, so a block of one run
    holds a page more than its pages, one of two runs two more, a block cut
    where it stands what its runs are cut to, and any other pointer none."""
    one = heap.moy_pages_alloc(8 * PAGE)
    assert heap.moy_pages_held(one) == 9 * PAGE
    assert heap.moy_pages_free(one) and heap.moy_pages_held(one) == 0
    # the heap in pieces of 7 pages: a run of 6 is the most one gives
    for page in range(7, 256, 8):
        heap.moy_pages_host_pin(page)
    two = heap.moy_pages_alloc(12 * PAGE)
    assert two and stats(heap).runs == 2
    assert heap.moy_pages_held(two) == 14 * PAGE
    assert heap.moy_pages_cut(two, 4 * PAGE)
    assert stats(heap).runs == 1 and heap.moy_pages_held(two) == 5 * PAGE
    assert heap.moy_pages_held(two + PAGE) == 0, "not a block's start"
    assert heap.moy_pages_held(1 << 20) == 0, "not the window's"
    assert heap.moy_pages_free(two)
