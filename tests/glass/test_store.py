"""Flash and the store on real media: the card as the cart store, a card
transfer's memory, a commit to internal flash under a running cart, and
compiled code run in place from the code area."""

import pytest

import glass
from glass import needs, check
from on_glass import display_underruns_are_zero


def internal_flash_commits_under_a_cart(board, title="Star Catcher", n=10):
    """Ten commits to the kernel's internal volume under a running cart
    (docs/history/kernel_survival_2026-10.md section 6.9): a flash write turns the
    cache off on both cores, so the panel feeder pauses for it (moy_kvfs.c
    waits the frame in flight out first) -- on a banded panel the feeder's
    timeouts and errors stay where they were; on a DSI panel the scan-out
    never underruns. Returns the longest commit, ms."""
    import time
    st0 = board.state()
    pump0 = st0.get("pump")
    board.cmd("run %s" % title, wait_for="REMOTE run")
    board.drain(3.0)
    longest = 0
    try:
        for i in range(n):
            t = board.pyval(
                "(lambda t0: (open('/kv_commit.bin','wb').write(bytes(4096)), "
                "__import__('time').ticks_diff(__import__('time').ticks_ms(), t0))[1])"
                "(__import__('time').ticks_ms())", strict=True)
            longest = max(longest, t)
            board.drain(0.2)
        assert board.state(keys=("cart",))["cart"] is not None, "the cart did not survive the commits"
        pump1 = board.state().get("pump")
        if pump0 is not None:
            # (pump, idle, idle_n, feed, bands, blocked, timeouts, errs, stopfails)
            assert pump1[6] == pump0[6] and pump1[7] == pump0[7], (pump0, pump1)
        else:
            display_underruns_are_zero(board)
    finally:
        board.pyval("__import__('os').remove('/kv_commit.bin')")
        board.leave_cart()
        time.sleep(0.5)
    return longest


def cart_store_follows_the_card(board):
    """One store per boot, and it is the card's when the card mounted: a board
    that says `mounted` keeps its carts and the system documents beside them on
    the card, and one that does not (no card, or a filesystem its build cannot
    read) runs on its internal flash -- never a mix, never the read-only floor.
    The update directory is the device's own and stays internal either way.
    Which of the two this run is depends on what is in the slot, so the test
    pins the pairing, and the board's `card_store.STATUS` names the verdict."""
    status = board.pyval("__import__('card_store').STATUS")
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    update = "/moy/update"
    if status is None:
        # No mount verdict to read: the T-Deck mounts its card per session
        # (moybyte_sd, on the panel's SPI host), and its store is the card's
        # when a session worked, the update directory with it.
        assert root in ("/sd/moybyte/carts", "/moy/carts"), root
        if root.startswith("/sd/"):
            update = "/sd/update"
    elif status == "mounted":
        assert root == "/sd/moybyte/carts", (status, root)
    else:
        assert root == "/moy/carts", (status, root)
    assert board.pyval("ws.updater.update_dir") == update
    assert board.pyval("len(ws.carts.all)") > 0, "the store shows no carts"


_SD_SQUEEZE = r"""
def _sd_squeeze(caps):
    import esp32, moy_alloc
    def largest():
        return max(r[2] for r in esp32.idf_heap_info(caps))
    held = []
    for _ in range(256):
        big = largest()
        if big < 512:
            break
        try:
            held.append(moy_alloc.alloc(max(big - 128, 64), caps))
        except MemoryError:
            try:                # a block the request's header overflows
                held.append(moy_alloc.alloc(big // 2, caps))
            except MemoryError:
                break
    return held, largest()

def _sd_release(held):
    import moy_alloc
    for v in held:
        moy_alloc.free(v)

def _sd_io(caps):
    import moy_sd, os
    path = '/sd/moybyte/.sd_squeeze'
    data = bytes(range(256)) * 12
    ref = bytearray(16 * 512)
    buf = bytearray(16 * 512)
    moy_sd.read(64, ref, 16)
    out = {'read': None, 'write': None}
    held, out['left'] = _sd_squeeze(caps)
    try:
        try:
            moy_sd.read(64, buf, 16)
            out['read'] = 'same' if buf == ref else 'differs'
        except OSError as e:
            out['read'] = str(e)
        try:
            with open(path, 'wb') as f:
                f.write(data)
            out['write'] = 'ok'
        except OSError as e:
            out['write'] = str(e)
    finally:
        _sd_release(held)
    try:
        with open(path, 'rb') as f:
            out['back'] = f.read() == data
        os.remove(path)
    except OSError as e:
        out['back'] = str(e)
    return out

def _sd_saves(caps):
    import moy_sd, moy_store, os
    path = '/sd/moybyte/.sd_squeeze.pmem'
    moy_store.save_wait()
    before = moy_store.save_stats()[1], moy_sd.stats()
    held, left = _sd_squeeze(caps)
    try:
        for i in range(3):
            moy_store.pmem_save(path, list(range(i, i + 256)))
            moy_store.save_wait()
    finally:
        _sd_release(held)
    import array
    cells = array.array('i', bytes(1024))
    moy_store.pmem_read(path, cells)
    back = list(cells) == list(range(2, 258))
    try:
        os.remove(path)
    except OSError:
        pass
    after = moy_store.save_stats()[1], moy_sd.stats()
    return {'left': left, 'refused': after[0] - before[0],
            'errors': after[1][2] - before[1][2], 'back': back,
            'psram_stack': after[1][4] - before[1][4]}

ws._g['_sd_io'] = _sd_io
ws._g['_sd_saves'] = _sd_saves
"""

# MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL: what an S3's SPI card would take.
SD_INTERNAL_DMA = 0x808
# MALLOC_CAP_SPIRAM: where a P4's SDMMC bounce lives.
SD_PSRAM = 0x400


def sd_card_io_allocates_nothing(board, caps, saves=True):
    """A card transfer takes no memory of its own (native/moy_sd/moy_sd.c's
    header): with every block of `caps` taken (the largest left under one
    sector), a 16-sector multi-block read returns the card's bytes, a store
    file is written and reads back, and (`saves`) the saver's records --
    written on its own task, whose stack is PSRAM -- land with no write
    refused. `caps` is the memory the board's transfer would otherwise take:
    internal DMA on an S3's SPI card, where a per-call buffer failed a cart's
    module read with EIO under a radio's burst, and every saver write once it
    ran short; PSRAM on a P4's SDMMC, whose bounce was taken per call. What
    an S3's saver lost was a few bytes a command, under what the squeeze
    can reach (moy_alloc's registry nodes are internal SRAM too), so there
    its transfers are also held to have been asked on its PSRAM stack, whose
    command bytes sdspi moves through its slot's bounce. A P4
    checks no saves: the store's file and record buffers are PSRAM
    (moy_store_alloc), so with PSRAM gone the saver's open is refused before
    the card sees a sector. The squeeze is moy_alloc's, freed before each
    check returns."""
    if not board.pyval("__import__('moy_sd').sector_count()", strict=True):
        pytest.skip("no card in the slot")
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True))
    if not root.startswith("/sd"):
        pytest.skip("the card's volume did not mount (the store is %s)" % root)
    board.pyexec(_SD_SQUEEZE, strict=True)
    got = board.pyval("(getattr(ws, 'with_sd', None) or (lambda fn: fn()))"
                      "(lambda: ws._g['_sd_io'](%d))" % caps, timeout=30, strict=True)
    assert got["left"] < 512, ("the squeeze left a sector's worth: no power", got)
    assert got["read"] == "same", got
    assert got["write"] == "ok" and got["back"] is True, got
    if not saves:
        return got, None
    saves = board.pyval("ws._g['_sd_saves'](%d)" % caps, timeout=30, strict=True)
    assert saves["left"] < 512, ("the squeeze left a sector's worth: no power", saves)
    assert saves["refused"] == 0 and saves["errors"] == 0 and saves["back"], saves
    if caps == SD_INTERNAL_DMA:
        assert saves["psram_stack"] > 0, saves
    return got, saves


@needs("console", "sd")
@check("card")
def test_the_cart_store_is_the_card_when_one_mounted(board):
    cart_store_follows_the_card(board)


# A card transfer's buffers: an S3's DMA takes internal SRAM, a P4's PSRAM
# (whose card saves are not this check's).
@needs("console", "sd")
def test_a_card_transfer_takes_no_memory_of_its_own(board):
    if glass.has("esp32p4"):
        sd_card_io_allocates_nothing(board, SD_PSRAM, saves=False)
    else:
        sd_card_io_allocates_nothing(board, SD_INTERNAL_DMA)


# PSRAM taken to its last KB, then two folders made on the card and a setting
# written; all of it one step, so nothing draws or asks for memory meanwhile.
# ws._psf: PSRAM's largest free run then, each folder's ms and entries,
# whether the setting was kept, the ms of the same folders with room, and for a
# setting that was not: the text's length, the kernel pool's figures and whether
# it was kept once there was room.
PSRAM_FULL = """
def _psf():
    import os, time, esp32, moy_kernel, moy_mem, moy_store
    sd = getattr(ws, 'with_sd', None) or (lambda fn: fn())
    dirs = ['/sd/zz_full_%d' % i for i in range(2)]
    def make():
        out = []
        for d in dirs:
            t = time.ticks_us()
            os.mkdir(d)
            out.append((time.ticks_diff(time.ticks_us(), t) / 1000, len(os.listdir(d))))
        for d in dirs:
            os.rmdir(d)
        return out
    room = sd(make)
    held = []
    old, new, path = b'a' * 900, b'b' * 8000, '/sd/zz_late'
    def late():
        sd(lambda: (moy_store.save_file(path, old), moy_store.save_file(path, new)))
        moy_store.save_wait(path)
        return sd(lambda: os.stat(path)[6])
    def run_of():
        return max(r[2] for r in esp32.idf_heap_info(0x400))
    try:
        run = run_of()
        while run >= 4096:          # each take fits: the session's ledger counts the refused ones
            held.append(moy_mem.buf(run - 1024))
            run = run_of()
        full = sd(make)
        ws.system.set('zz_full', 41)
        kept = ws.prefs.write_now()
        pool = moy_kernel.kpool()
        last = [late() for _ in range(5)]
    finally:
        for b in held:
            moy_mem.free(b)
        sd(lambda: os.remove(path))
    ws._psf = (run, full, kept, room, (len(ws.system.file_view()), pool, ws.prefs.write_now()), last)
    ws.system.file_end()
_psf()
del _psf
"""


@needs("console", "sd")
def test_with_psram_full_a_folder_is_made_and_a_change_is_kept(board):
    """A new folder clears its cluster in runs of zeros made for the write
    (native/moy_store/moy_card.c), and the settings file's text is made for
    each save (native/moy_spine/modmoy_spine.c): with no memory for either the
    folder is cleared a sector at a time, and the text takes the kernel pool's
    room to spare. The saver, with no memory for a file's newer text, leaves it
    to its caller and writes no older one after it (native/moy_store/moy_save.c)."""
    try:
        n0 = len(board.lines)
        board.pyexec(PSRAM_FULL, timeout=90, strict=True)
        run, full, kept, room, why, last = board.pyval("ws._psf", timeout=20, strict=True)
        print("\nNEW FOLDER: %s ms with PSRAM full, %s with room"
              % ([round(ms, 1) for ms, _n in full], [round(ms, 1) for ms, _n in room]))
        assert run < 16384, "PSRAM was not full: a run of %d bytes was free" % run
        assert [n for _ms, n in full + room] == [0] * 4, "a new folder is empty"
        said = [ln for ln in board.lines[n0:] if "save failed" in ln]
        assert kept is True, ("the change was not written", said, why)
        assert last == [8000] * 5, "an older text the saver held was written over the newer one"
        assert board.pyval("__import__('moy_docs').load_system(ws.carts_root).get('zz_full')",
                           timeout=20, strict=True) == 41
    finally:
        board.pyexec("ws._psf = None\nws.system.delete('zz_full')\nws.prefs.write_now()", timeout=20)


@needs("console")
def test_internal_flash_commits_under_a_running_cart(board):
    ms = internal_flash_commits_under_a_cart(board)
    print("\nlongest internal-flash commit under a cart: %d ms" % ms)


# The code area (native/moy_store/code_area.md): compiled bytecode written into
# an extent by the one writer and run where it lies, not copied into RAM.
CODE_CHECK = {
    "main.py": "import glass_area_lib\nglass_area = glass_area_lib.twice(21)\n"
               "glass_from = glass_area_lib.__file__\n",
    "lib/glass_area_lib.py": "def twice(x):\n    return 2 * x\n",
}


def code_runs_in_place(board):
    """A compiled main and its module under lib/ put into the area as a
    ROMFS image and run by `code_area.run_at`, as the Player runs a compiled
    cart: (where it ran, its result, whether the module came from the
    extent, whether the release took the module, its path and the mount
    away). None when this board's store predates the area (a store an older
    image formatted keeps none)."""
    import base64
    import subprocess
    import tempfile
    from pathlib import Path
    from tools.mpy_cart import MPY_CROSS
    if board.pyval("__import__('moy_code').area()", strict=True) is None:
        return None
    files = []
    with tempfile.TemporaryDirectory() as d:
        for name, text in CODE_CHECK.items():
            src = Path(d) / name.replace("/", "_")
            src.write_text(text)
            subprocess.run([str(MPY_CROSS), "-o", str(src.with_suffix(".mpy")), str(src)],
                           check=True)
            files.append((name[:-3] + ".mpy",
                          base64.b64encode(src.with_suffix(".mpy").read_bytes()).decode()))
    board.pyexec('''
import binascii, code_area, moy_code, os, sys
def _code_check(files=%r):
    img = code_area.romfs([(n, binascii.a2b_base64(b)) for n, b in files])
    at = moy_code.put(moy_code.PYTHON, "glass.code_check", 1, img)
    ns = {}
    r = code_area.run_at(at, ns)
    lib, mount = r.lib, r.mount
    try:
        got = (r.where, ns["glass_area"], ns["glass_from"].startswith(lib + "/"))
    finally:
        r.release()
        moy_code.drop(at)
    try:
        os.listdir(mount)
        gone = False
    except OSError:
        gone = "glass_area_lib" not in sys.modules and lib not in sys.path
    return got + (gone,)
ws._g["_code_check"] = _code_check
''' % (files,), strict=True)
    try:
        return tuple(board.pyval("ws._g['_code_check']()", strict=True))
    finally:
        board.pyexec("del ws._g['_code_check']", strict=True)


@needs("console", "code_area")
def test_compiled_code_runs_in_place_from_the_code_area(board):
    got = code_runs_in_place(board)
    if got is None:
        pytest.skip("this board's store predates the code area (an older image formatted it)")
    assert got == ("area", 42, True, True)


# The unix port's Lua test key (tests/test_code_area.py): its secret half.
LUA_TEST_SEED = b"moybyte code area host test key!"


@needs("console", "code_area")
def test_a_lua_chunk_signed_by_no_key_of_this_image_is_refused(board):
    """A Lua extent commits only under the key the image is built with
    (moy_code.h): the host's test key is no board's, so a chunk it signed is
    refused (EACCES) and leaves no extent."""
    import base64
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    chunk = b"\x1bLua" + bytes(40)
    signed = chunk + Ed25519PrivateKey.from_private_bytes(LUA_TEST_SEED).sign(chunk)
    if board.pyval("__import__('moy_code').area()", strict=True) is None:
        pytest.skip("this board's store predates the code area (an older image formatted it)")
    board.pyexec('''
import binascii, moy_code
def _lua_check(b=binascii.a2b_base64(%r)):
    try:
        moy_code.put(moy_code.LUA, "glass.lua_check", 1, b)
        err = 0
    except OSError as e:
        err = e.args[0]
    return err, [e[3] for e in moy_code.entries()]
ws._g["_lua_check"] = _lua_check
''' % base64.b64encode(signed).decode(), strict=True)
    try:
        err, keys = board.pyval("ws._g['_lua_check']()", strict=True)
    finally:
        board.pyexec("del ws._g['_lua_check']", strict=True)
    assert err == 13 and "glass.lua_check" not in keys
