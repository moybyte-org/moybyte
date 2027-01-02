"""What a console with no memory left still does: PSRAM held to its last free
run, and the kernel's region (native/moy_kernel/moy_kmem.h, THE REGION) to its
last block. Past the drift checks: the region's high water and the blocks it
refused are the boot's.
"""

from glass import needs

# The region's room taken, a UI store at a time (each asks the region first,
# then PSRAM's heap) until it refuses one; then every free run of PSRAM of
# 512 B and more; then a store again, which drops a cache where one is left,
# whose room is taken too, until a store is refused with none left: a setting
# changed and written, and all of it given back.
#
# The memory filled is C's. Python's own heap grows only while PSRAM has room,
# and a console whose heap is full refuses a write by name and makes it again
# later (tests/test_system_store.py), so the check never fills it: the runs go
# to one buffer each and not to thousands of stores, each a Python object of
# 468 bytes, and eight holes of 2 KB are left in it before PSRAM is taken,
# between blocks held to the end, so that no collection gives them back.
#
# The setting changed has its row before the memory is filled. One that has none
# needs a larger table where the 8th, the 16th or the 32nd row took the last
# place (native/moy_spine/moy_settings.c, reserve_row), and a full memory
# refuses that with a MemoryError: how many a board keeps must not decide this.
#
# `at`: a change saved before the memory is filled, and the next one's write
# begun that many ms after it.
_FULL = """
def _full(at):
    import esp32, gc, moy_kernel, moy_mem, moy_uitree
    from time import sleep_ms, ticks_diff, ticks_ms
    held, stores, size = [], [], len(ws.system.file())
    def run():
        return max(r[2] for r in esp32.idf_heap_info(0x400))
    pool = moy_kernel.kpool
    ws.system.set('zz_full', at, persist=False)
    if at:
        ws.prefs.write_now()
    t0 = ticks_ms()
    try:
        refused = pool() and pool()[1]
        while pool() and pool()[1] == refused:
            stores.append(moy_uitree.Engine(True))
        walls, gaps = [], []
        for _ in range(8):
            walls.append(bytearray(2048))
            gaps.append(bytearray(2048))
        del gaps[:]
        while True:
            while run() >= 512:
                n = run()
                held.append(moy_mem.buf(n - (1024 if n >= 4096 else 384)))
            try:
                stores.append(moy_uitree.Engine(True))
            except MemoryError:
                break
        room = gc.mem_free()
        ws.system.set('zz_full', 42)
        sleep_ms(max(0, at - ticks_diff(ticks_ms(), t0)))
        t1 = ticks_ms()
        ws._full = (run(), len(stores), size, room, ws.prefs.write_now(), ticks_diff(ticks_ms(), t1))
    finally:
        for b in held:
            moy_mem.free(b)
        del stores[:]
        gc.collect()
ws._full = None
_full(%d)
del _full
"""
_IDLE_MS = 2000                 # the saver's: native/moy_store/moy_save.c, SAVE_IDLE_MS


def _filled(board, at=0):
    """A change written with the memory full: the ms its write took."""
    board.pyexec(_FULL % at, timeout=120, strict=True)
    run, stores, size, room, kept, ms = board.pyval("ws._full", timeout=20, strict=True)
    print("\nFULL: PSRAM's longest free run %d B, the region's room taken by %d stores, a file of %d B, "
          "%d B free in Python's heap, written in %d ms" % (run, stores, size, room, ms))
    assert stores and run < 512 and run < size, "the memory was not full: a run of %d bytes was free" % run
    assert kept is True, "the change was not written"
    assert board.pyval("__import__('moy_docs').load_system(ws.carts_root).get('zz_full')",
                       timeout=20, strict=True) == 42
    return ms


def _ended(board):
    board.pyexec("ws._full = None\nws.system.delete('zz_full')\nws.prefs.write_now()", timeout=20)


@needs("console")
def test_a_change_is_kept_with_psram_and_the_region_full(board):
    """The settings file's text has its own block (native/moy_spine/
    modmoy_spine.c, file_room), so nothing else that filled the memory can
    lose a person's change."""
    try:
        _filled(board)
    finally:
        _ended(board)


@needs("console")
def test_a_write_ends_as_the_saver_goes_idle(board):
    """With no room for the saver's copy the VM's task writes the file itself,
    under the store's lock, and the saver, idle two seconds after its last
    write, gives its texts back, which takes that lock: the console hung there
    till its watchdog restarted it (moy_save.c, THE ORDER). The write's end is
    put at that moment, a few ms to each side of it."""
    try:
        ms = 0
        for late in (None, -5, 0, 5, 10):
            board.drain(_IDLE_MS / 1000 + 0.5)      # the saver holds no text
            at = _IDLE_MS // 2 if late is None else _IDLE_MS - ms + late
            took = _filled(board, at)
            ms = ms or took
    finally:
        _ended(board)
