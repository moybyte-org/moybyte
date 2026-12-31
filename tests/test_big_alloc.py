"""The shell keeps no big byte buffer on the Python heap.

A `bytes`, `bytearray` or `array` of `MOY_MEM_GC_BIG` bytes or more that the
shell keeps is a BUFS block (`moy_mem.buf`), never a gc-heap object
(native/moy_kernel/memory_budget.md, decision 8): on a board every collect
scans it, and it needs one run of the heap whole, which a long session's
heap stops having.

HOW IT MEASURES. The T-Deck's console boots on the boards' model (the unix
MicroPython of `make unix-micropython`, its modules frozen, its hardware
faked: `test_frame_alloc._run`), whose build counts every such storage made
or grown on the gc heap (`gc.big`, tools/patch_gc_big.py). Each of the
shell's paths runs once to warm it, then again with the count armed at
`moy_mem.GC_BIG`: home frames, a modal opened and closed, a game's frames,
its pause card opened and closed, the Editor opened on a cart and walked
through its tabs, a save of its sprites and map, Paint opened, a compiled
page inflated and a picture drawn from its indices.

WHAT IT PINS. No path makes one. A failure names the path and what it made,
by type and size. And a page's drawing context, itself such a block, is given
back with its page: fifty visits leave as many as two.
"""

import shutil

import pytest

from test_frame_alloc import ROOT, _run

DRIVER = r'''
import moy_mem
import time
import uctypes


def _steps(loop, n):
    for _ in range(n):
        loop.step()


def _counted(loop, out, name, path):
    """`path` run twice, the second time counted."""
    for armed in (False, True):
        if armed:
            gc.collect()
            gc.big(moy_mem.GC_BIG)
        path()
        if armed:
            n, log = gc.big(0)
            out[name] = [n, [list(t) for t in log]]


def bigs(loop):
    import ui_draw
    ws = loop.ws
    out = {}
    _steps(loop, 30)

    _counted(loop, out, "home", lambda: _steps(loop, 30))

    def modal():
        ws.confirm.ask_lines("Probe", ["a line"], lambda: None)
        _steps(loop, 10)
        ws.confirm.cancel()
        _steps(loop, 10)
    _counted(loop, out, "modal", modal)

    cart = next(c for c in ws.carts.all if c.get("title") == "Star Catcher")

    def play():
        ws.home.select_cart(cart)
        _steps(loop, 3)
        ws.open(plan="solo")
        _steps(loop, 30)
        out["play_error"] = str(ws.cart_error)
        ws.home.go_home()
        _steps(loop, 10)
    _counted(loop, out, "play", play)

    def pause():
        ws.home.select_cart(cart)
        _steps(loop, 3)
        ws.open(plan="solo")
        _steps(loop, 10)
        ws.pause.show()
        _steps(loop, 10)
        out["pause_open"] = ws.pause.open
        ws.pause.close()
        _steps(loop, 10)
        ws.home.go_home()
        _steps(loop, 10)
    _counted(loop, out, "pause", pause)

    def editor():
        ws.open_in_editor(cart)
        _steps(loop, 5)
        tabs = []
        for t in ("cards", "blocks", "code", "paint", "map", "scene", "music"):
            if ws.editor_app._offers(t):
                ws.text.set_menu_view(t)
                _steps(loop, 5)
                tabs.append(ws.menu_view)
        out["tabs"] = tabs
        ws.home.go_home()
        _steps(loop, 5)
    _counted(loop, out, "editor", editor)

    def save():
        ws.open_in_editor(cart)
        _steps(loop, 5)
        ws.text.set_menu_view("paint")
        _steps(loop, 5)
        ws.saves.save_sprites()
        ws.saves.save_map()
        _steps(loop, 5)
        ws.home.go_home()
        _steps(loop, 5)
    _counted(loop, out, "save", save)

    def paint():
        ws.spine.open_app(ws.app("artwork"))
        _steps(loop, 10)
        out["paint_top"] = ws.wm.top_kind()
        ws.home.go_home()
        _steps(loop, 10)
    _counted(loop, out, "paint", paint)

    # the Handbook's page and its pictures, which no staged card holds
    from moy_image import Image
    import uitree_aot
    n = 54287
    whole = bytes(20) + n.to_bytes(4, "little") + bytes(n - 24)
    packed = uitree_aot.pack(whole)
    whole = None

    def page():
        got = uitree_aot.unpack(packed)
        assert len(got) == n
        moy_mem.free(got)
    _counted(loop, out, "page", page)

    # a dialog's page, where PSRAM has no room: on the gc heap
    class Refusing:
        GC_BIG = moy_mem.GC_BIG
        Buf = moy_mem.Buf

        def buf(n):
            raise MemoryError(n)

        def room(total, block):
            return False
    m = moy_mem.GC_BIG - 1
    small = uitree_aot.pack(bytes(20) + m.to_bytes(4, "little") + bytes(m - 24))
    uitree_aot._mem = Refusing
    try:
        out["small_page"] = len(uitree_aot.unpack(small)) == m
    except MemoryError:
        out["small_page"] = False
    uitree_aot._mem = moy_mem

    def picture():
        pix = moy_mem.buf(160 * 120)
        ws.sys_canvas.image(Image(160, 120, pix), 0, 0, 160, 120, 0, 0)
        moy_mem.free(pix)
    _counted(loop, out, "picture", picture)

    # An edit of a blocks game as long as Moy's Jump, its code made after it.
    import junior_rules
    ws.open_in_editor([c for c in ws.carts.all if c["title"] == "Moy's Jump"][0])
    _steps(loop, 120)
    p = ws.run.project

    def edit(key):
        ws.junior_layer.junior.edit(junior_rules.add_rule, "", key)
        _steps(loop, 20)
        t = time.ticks_ms()             # the code waits for a quiet moment, by the clock
        while (p.code_owed() or p.saver_busy()) and time.ticks_diff(time.ticks_ms(), t) < 30000:
            loop.step()

    edit("press:b")
    gc.collect()
    was = len(ws.cart["src"])
    gc.big(1025, True)
    edit("press:x")
    _n, log = gc.big(0)
    out["edit"] = [was, len(ws.cart["src"]), p.code_owed(), [list(t) for t in log]]
    ws.home.go_home()
    _steps(loop, 20)

    # A page's drawing context goes with its page: Files has a new one each time.
    line = moy_mem.buf(ui_draw.UI_SIZE)
    whole = [n for at, n in moy_mem.bufs() if at == uctypes.addressof(line)][0]
    moy_mem.free(line)

    def contexts():
        gc.collect()
        gc.collect()
        return sum(1 for _at, n in moy_mem.bufs() if n == whole)

    def visit():
        ws.spine.open_app(ws.app("files"))
        _steps(loop, 6)
        shown = ws.wm.top_kind()
        during = contexts()
        ws.home.go_home()
        _steps(loop, 6)
        return shown, during

    visit()
    visit()
    out["ctx_before"] = contexts()
    out["ctx_page"] = visit()
    for _ in range(49):
        visit()
    out["ctx_after"] = contexts()

    print("RESULT " + json.dumps(out))
'''

PATHS = ("home", "modal", "play", "pause", "editor", "save", "paint", "page", "picture")


def _stage(dest):
    for name in ("moybyte.paint.moy", "moybyte.files.moy", "moybyte.moys_jump.moy"):
        shutil.copytree(ROOT / "system_carts" / name, dest / "carts" / name)


@pytest.fixture(scope="module")
def counted(tmp_path_factory, once):
    info, _ = once("big_alloc", lambda: _run(
        tmp_path_factory.mktemp("big_alloc"), entry="bigs", more=DRIVER, stage=_stage,
        why="This is the only check that the shell keeps its big byte buffers off "
            "the boards' Python heap (memory_budget.md, decision 8)."))
    return info


def test_the_paths_ran(counted):
    assert counted["play_error"] == "None", counted["play_error"]
    assert counted["pause_open"] is True
    assert {"cards", "code", "paint", "map"} <= set(counted["tabs"]), counted["tabs"]
    assert counted["paint_top"] == "artwork"
    assert counted["small_page"] is True


@pytest.mark.parametrize("path", PATHS)
def test_a_path_makes_no_big_byte_buffer_on_the_gc_heap(counted, path):
    _n, kinds = counted[path]
    assert kinds == [], (
        "%s made bytes/bytearray/array of MOY_MEM_GC_BIG or more on the gc heap, "
        "[type, bytes, times]: %s -- make each a moy_mem.buf" % (path, kinds))


def test_a_pages_context_is_given_back_with_its_page(counted):
    shown, during = counted["ctx_page"]
    assert (shown, during) == ("files", counted["ctx_before"] + 1)
    assert counted["ctx_after"] == counted["ctx_before"]


def test_an_edits_code_is_made_in_pieces_of_1_kb(counted):
    """What a long session's heap has no whole run for grows it by an area
    (#389). The program itself is one text, and the manifest one read."""
    was, now, owed, big = counted["edit"]
    assert now > was > 9000 and not owed
    manifest = (ROOT / "system_carts" / "moybyte.moys_jump.moy" / "manifest.json").stat().st_size
    rest = [k for k in big if k[1] != now + 1 and abs(k[1] - manifest) > 64]
    assert rest == [], "[type, bytes, times] over 1 KB in one piece: %s" % rest
    assert [k[2] for k in big if k[1] == now + 1] == [1], big
