"""What a console with no memory left still does: PSRAM held to its last free
run, and the kernel's region (native/moy_kernel/moy_kmem.h, THE REGION) to its
last block. Past the drift checks: the region's high water and the blocks it
refused are the boot's.
"""

from glass import needs

# The region's room taken, a UI store at a time (each asks the region first,
# then PSRAM's heap) until it refuses one: a store is a Python object too, and
# Python's heap grows only while PSRAM has room. Then every free run of PSRAM
# of 4 KB and more, and what the region has left: a setting changed and
# written, and both given back.
_FULL = """
def _full():
    import esp32, gc, moy_kernel, moy_mem, moy_uitree
    held, stores, size = [], [], len(ws.system.file())
    def run():
        return max(r[2] for r in esp32.idf_heap_info(0x400))
    pool = moy_kernel.kpool
    try:
        refused = pool() and pool()[1]
        while pool() and pool()[1] == refused:
            stores.append(moy_uitree.Engine(True))
        while run() >= 4096:        # (a store the region refuses drops a cache, whose room is taken too)
            while run() >= 4096:
                held.append(moy_mem.buf(run() - 1024))
            try:
                while True:
                    stores.append(moy_uitree.Engine(True))
            except MemoryError:
                pass
        ws.system.set('zz_full', 42)
        ws._full = (run(), len(stores), size, ws.prefs.write_now())
    finally:
        for b in held:
            moy_mem.free(b)
        del stores[:]
        gc.collect()
ws._full = None
_full()
del _full
"""


@needs("console")
def test_a_change_is_kept_with_psram_and_the_region_full(board):
    """The settings file's text has its own block (native/moy_spine/
    modmoy_spine.c, file_room), so nothing else that filled the memory can
    lose a person's change."""
    try:
        board.pyexec(_FULL, timeout=120, strict=True)
        run, stores, size, kept = board.pyval("ws._full", timeout=20, strict=True)
        print("\nFULL: PSRAM's longest free run %d B, the region's room taken by %d stores, a file of %d B"
              % (run, stores, size))
        assert stores and run < size, "the memory was not full: a run of %d bytes was free" % run
        assert kept is True, "the change was not written"
        assert board.pyval("__import__('moy_docs').load_system(ws.carts_root).get('zz_full')",
                           timeout=20, strict=True) == 42
    finally:
        board.pyexec("ws._full = None\nws.system.delete('zz_full')\nws.prefs.write_now()", timeout=20)
