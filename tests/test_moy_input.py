"""The input table's C (native/moy_input), below both bindings: the fuzz walk
under the sanitizers, the latches a board's writers use, and the native
module on the desktop MicroPython agreeing with the host's binding."""

import ctypes
import os
import shutil
import subprocess

import pytest

from runtime import moy_input as mi

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INPUT = os.path.join(ROOT, "native", "moy_input")
SPINE = os.path.join(ROOT, "native", "moy_spine")


def test_the_fuzz_walk_holds_under_the_sanitizers(tmp_path):
    cc = shutil.which(os.environ.get("CC", "cc"))
    if cc is None:
        pytest.skip("no C compiler")
    exe = str(tmp_path / "fuzz_input")
    build = subprocess.run(
        [cc, "-std=c99", "-g", "-O1", "-fsanitize=address,undefined",
         "-fno-sanitize-recover=all", "-I", INPUT, "-I", SPINE,
         "-I", os.path.join(ROOT, "native", "moy_kernel"),
         os.path.join(INPUT, "fuzz_input.c"), os.path.join(INPUT, "moy_input.c"),
         os.path.join(INPUT, "moy_hid.c"), os.path.join(INPUT, "moy_hidrep.c"),
         "-o", exe],
        capture_output=True, text=True)
    assert build.returncode == 0, build.stderr
    out = subprocess.run([exe, "1", "4000", "12"], capture_output=True,
                         text=True, timeout=300)
    assert out.returncode == 0, out.stderr[-2000:]


def test_a_one_shot_key_is_delivered_for_one_frame_with_a_gap_between_equal_keys():
    t = mi.InputTable()
    kbd = t.source("kbd")
    for k in (0x61, 0x61, 0x62):
        kbd.key(k)
    seen = []
    for _ in range(6):
        t.begin_frame()
        seen.append(t.last_key)
    assert seen == [0x61, 0, 0x61, 0x62, 0, 0]


def test_a_button_let_go_before_the_merge_is_held_for_one_frame():
    """A press shorter than a frame -- a game's start is a long one -- or one
    a source's own driver wrote over reads pressed, once, then released."""
    t = mi.InputTable()
    src = t.source("local")
    src.set_button("a", True)
    src.set_button("a", False)
    got = []
    for _ in range(3):
        t.begin_frame()
        got.append((t.held("a"), t.pressed("a")))
    assert got == [(True, True), (False, False), (False, False)]
    src.set_button("a", True)
    src.set_button("a", False)
    t.release_all()                 # every button dropped: the press too
    t.begin_frame()
    assert not t.held("a") and not t.pressed("a")


class _Sample(ctypes.Structure):             # moy_input_sample_t
    _fields_ = [(n, ctypes.c_bool) for n in ("any", "down", "edge", "fresh", "cancel")] \
        + [("x", ctypes.c_int32), ("y", ctypes.c_int32)]


def _merged(t):
    s = _Sample()
    t.begin_frame()
    mi._lib().moy_input_sample(ctypes.c_void_p(t._t), ctypes.byref(s))
    return s


@pytest.mark.parametrize("writes,want", [
    # pressed and let go: a frame down where it was pressed, then up where it ended
    ([(50, 60, True, True), (55, 61, False, False)],
     [(True, True, 50, 60), (False, False, 55, 61), (False, False, 55, 61)]),
    # a drag that starts in it: the press where it began, then where it is
    ([(50, 60, True, True), (90, 60, True, False)],
     [(True, True, 50, 60), (True, False, 90, 60)]),
    # two whole taps are one, the first
    ([(50, 60, True, True), (50, 60, False, False), (200, 100, True, True),
      (200, 100, False, False)],
     [(True, True, 50, 60), (False, False, 200, 100)]),
])
def test_a_pointer_press_between_two_merges_is_held_for_one_frame(writes, want):
    t = mi.InputTable()
    src, mouse = t.source("touch"), t.source("mouse")
    for x, y, down, edge in writes:
        src.point(x, y, down, edge)
    mouse.point(300, 200, False)            # a mouse that only moves outranks no press
    got = []
    for i in range(len(want)):
        s = _merged(t)
        if i == 0:
            mouse.point(300, 200, False)
            src.point(*writes[-1][:3])
        got.append((s.down, s.edge, s.x, s.y))
    assert got == want


def test_a_cancelled_press_between_two_merges_is_no_press():
    t = mi.InputTable()
    src = t.source("touch")
    src.point(50, 60, True, True)
    src.point(50, 60, False)
    src.point_cancel()
    s = _merged(t)
    assert not s.down and not s.edge


def test_a_level_write_drops_the_sources_queue():
    t = mi.InputTable()
    kbd = t.source("kbd")
    kbd.key(0x61)
    kbd.last_key = 0x77
    t.begin_frame()
    assert t.last_key == 0x77
    t.begin_frame()
    assert t.last_key == 0x77, "a level stays until the source writes again"


def test_the_press_is_published_once_a_press_whoever_reads_it():
    """THE PRESS (moy_input.h): a held level is one press, a byte after a
    frame with none is a press again, a one-shot key is one press, and a
    Ctrl chord is its control byte."""
    t = mi.InputTable()
    kbd = t.source("kbd")
    seen = []
    for k in (0x61, 0x61, 0, 0x61, 0x62, 0x62):
        kbd.last_key = k
        t.begin_frame()
        seen.append(t.typed)
        seen.append(t.typed)            # a second reader sees the same press
    assert seen == [0x61, 0x61, 0, 0, 0, 0, 0x61, 0x61, 0x62, 0x62, 0, 0]
    kbd.last_key = 0
    t.begin_frame()
    kbd.key(0x63)
    t.begin_frame()
    assert t.typed == 0x63
    t.begin_frame()
    assert t.typed == 0
    kbd.last_key = mi.event(ord("z"), mi.CTRL)
    t.begin_frame()
    assert t.typed == 0x1A


def test_spending_the_press_swallows_the_byte_held_until_it_is_pressed_again():
    t = mi.InputTable()
    kbd = t.source("kbd")
    kbd.last_key = 0x0D
    t.begin_frame()
    assert t.typed == 0x0D
    t.spend_key()                       # a surface took the keyboard on it
    assert t.typed == 0
    t.begin_frame()
    assert t.typed == 0, "the byte held as it was spent is no press"
    kbd.last_key = 0
    t.begin_frame()
    kbd.last_key = 0x0D
    t.begin_frame()
    assert t.typed == 0x0D, "let go and pressed again, it types"
    kbd.last_key = 0x71                 # down between two merges, then spent
    t.spend_key()
    t.begin_frame()
    assert t.typed == 0
    t.begin_frame()
    t.spend_edges()                     # the frame's edges take the press too
    kbd.last_key = 0
    t.begin_frame()
    kbd.last_key = 0x72
    t.begin_frame()
    t.spend_edges()
    assert t.typed == 0


def test_a_direct_write_is_the_frames_press_against_the_last_merge():
    t = mi.InputTable()
    t.begin_frame()
    t.last_key = 0x61                   # written after the merge: this frame's
    assert t.typed == 0x61
    t.last_key = 0
    assert t.typed == 0
    t.begin_frame()
    t.last_key = 0x62                   # written before the merge: the merge's
    t.begin_frame()
    assert t.typed == 0x62
    t.last_key = 0x62
    assert t.typed == 0, "the byte the last merge saw is no press"


def test_the_sources_are_bounded_and_say_so():
    t = mi.InputTable()
    for i in range(mi.SOURCES - 1):
        t.source("s%d" % i)
    with pytest.raises(OSError):
        t.source("one-too-many")
    with pytest.raises(ValueError):
        t.source("p", player=mi.PLAYERS)


def test_every_source_a_console_makes_has_room():
    """The table's own, then each name the kernel and the shell ask for: the
    last to come, the touch pad beside a game among them, is never the one
    without a place."""
    t = mi.InputTable()
    for name in ("touch", "devch", "ble", "usbhid", "kbd", "ball", "blepad", "blepad2",
                 "usbpad", "usbpad2", "pad", "osk", "tpad"):
        t.source(name).set_button("a", True)
    t.begin_frame()
    assert t.held("a")


def test_masks_for_a_player_no_source_sits_on_are_empty():
    t = mi.InputTable()
    t.source("pad", 1).set_held("a", True)
    t.begin_frame()
    assert t.button_masks(mi.NAMES, 1) == (16, 16)
    assert t.button_masks(mi.NAMES, 2) == (0, 0)
    assert t.button_masks(mi.NAMES, 0) == (0, 0)
    assert t.button_masks(mi.NAMES) == (16, 16)


def test_a_new_vm_forgets_every_wrapper_the_last_one_cached():
    """A soft reset re-initialises the heap, not the root pointers: each root
    the binding registers is cleared when the kernel starts the next VM, or
    the next `kernel()` hands back a word of the new heap (a Ctrl-D once met
    `'list' object has no attribute 'pointer'`)."""
    import re
    with open(os.path.join(INPUT, "modmoy_input.c")) as f:
        binding = f.read()
    with open(os.path.join(ROOT, "native", "moy_kernel", "moy_kernel.c")) as f:
        kernel = f.read()
    roots = re.findall(r"MP_REGISTER_ROOT_POINTER\(mp_obj_t (\w+)\);", binding)
    fresh = binding.split("void moy_input_vm_fresh(void) {", 1)[1].split("}", 1)[0]
    assert roots and all("MP_STATE_VM(%s) = MP_OBJ_NULL;" % r in fresh for r in roots)
    start = kernel.split("soft_reset:", 1)[1]
    assert start.index("mp_init();") < start.index("moy_kernel_vm_fresh();") \
        < start.index("pyexec_frozen_module")
