"""The gc heap gives back the area a big transient request grew (#389).

The consoles' Python heap is split: it grows by areas
(tools/patch_gc_grow_step.py caps a growth at the step) and frees one only
when a sweep finds it wholly empty. A big request a collect cannot place
grows an area of its own size, and no smaller request is placed in it
(tools/patch_gc_solo.py), so once the big object dies the next collect frees
the area whole, however many small objects the session made and kept while it
lived.

HOW IT MEASURES. The boards' object model (`make unix-micropython`'s 32-bit
build) splits its heap as a console does: its first area is `-X heapsize`'s,
a growth may take the environment's MOY_GC_ROOM bytes (moy_mem_host.c), and
its step and solo floor are the S3 consoles' (Makefile's UNIX_MP_R32_CFLAGS).
The heap's footprint is its areas' pools after a collect: `gc.mem_alloc()`
and `gc.mem_free()`, less the growth room the latter counts in.
"""

import json
import os
import subprocess

from tools.board_config import runtime_file
from unix_mp import require_unix_mp

KIB = 1024
PAGE = 64 * KIB             # a PSRAM page: what a growth is taken in
STEP = 512 * KIB            # MOYBYTE_GC_GROW_MAX in the board model
SOLO = 64 * KIB             # MOYBYTE_GC_SOLO_MIN in the board model
GAP = 64 * KIB              # MOYBYTE_GC_GROW_GAP in the board model
GROW_ROOM = 8 << 20         # what a growth may take: an S3's PSRAM
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# A session's heap with holes: pairs of small objects fill the first area
# until `room` bytes are left, and one of each pair is dropped, so the free
# space is two-block holes and one run of about `room`, which a big request
# does not fit. Then the transient: `big` bytes, alive while the session
# churns `churn` small objects and keeps one in `every`; then it dies.
SESSION = r'''
import gc, json, sys

args = json.loads(sys.argv[1])


def free():
    return gc.mem_free() - args["grow"]


def footprint():
    gc.collect()
    return free() + gc.mem_alloc()


pairs, a, b = [], [], []
while free() > args["room"]:
    for _ in range(256):
        a.append(tuple(range(4)))
        b.append(tuple(range(4)))
    pairs.append(a)
    a, b = [], []
pairs.append(a)
a = b = None
out = {"boot": footprint()}

kept, chunk = [], []
if args["big"]:
    big = bytearray(args["big"])
    out["grown"] = footprint()
for n in range(args["churn"]):
    t = tuple(range(4))
    if n % args["every"] == 0:
        chunk.append(t)
        if len(chunk) == 256:
            kept.append(chunk)
            chunk = []
kept.append(chunk)
out["kept"] = sum(len(c) for c in kept)
big = None
out["after"] = footprint()
print("SESSION " + json.dumps(out))
'''


def _session(tmp_path, heap, **args):
    exe = require_unix_mp(board_model=True,
                          why="tests/test_gc_solo.py runs the boards' split heap")
    script = tmp_path / "session.py"
    script.write_text(SESSION, encoding="utf-8")
    args["grow"] = GROW_ROOM
    done = subprocess.run([exe, "-X", "heapsize=%d" % heap, str(script), json.dumps(args)],
                          capture_output=True, text=True, timeout=120,
                          env={"MOY_GC_ROOM": str(GROW_ROOM)})
    assert done.returncode == 0, done.stderr[-2000:]
    line = next(x for x in done.stdout.splitlines() if x.startswith("SESSION "))
    return json.loads(line[len("SESSION "):])


def test_a_late_transient_grows_the_heap_and_its_death_gives_the_growth_back(tmp_path):
    """384 KiB late in a session whose heap has room only in holes: the heap
    grows for it, the session makes and keeps small objects while it lives,
    and after it dies one collect brings the heap's footprint back to within
    a page of what it was."""
    out = _session(tmp_path, heap=1024 * KIB, room=96 * KIB, big=384 * KIB,
                   churn=60000, every=50)
    assert out["grown"] >= out["boot"] + 384 * KIB, out
    assert out["kept"] == 1200, out
    assert out["after"] - out["boot"] <= PAGE, (
        "the area the transient grew is still held: %d bytes over the %d before it, "
        "a small survivor placed in it keeps it" % (out["after"] - out["boot"], out["boot"]))


def test_a_transient_the_size_of_a_step_and_more_is_given_back_too(tmp_path):
    out = _session(tmp_path, heap=1024 * KIB, room=96 * KIB, big=STEP + 128 * KIB,
                   churn=60000, every=50)
    assert out["grown"] >= out["boot"] + STEP + 128 * KIB, out
    assert out["after"] - out["boot"] <= PAGE, out


def test_small_requests_still_grow_the_heap_by_its_step_and_keep_it(tmp_path):
    """Growth for what the session keeps is unchanged: small requests past
    the first area grow areas of the step, which their survivors hold."""
    out = _session(tmp_path, heap=256 * KIB, room=16 * KIB, big=0,
                   churn=40000, every=1)
    assert out["after"] >= out["boot"] + STEP - PAGE, out
    assert out["kept"] == 40000, out


# A heap whose free space is small holes: small objects fill it to 24 KB and
# every other one is dropped, `hold` bytes in all, so past the 24 KB no piece
# fits the five UI contexts (8,920 bytes) then asked for.
HOLES = r'''
import gc, json, sys

grow, hold = json.loads(sys.argv[1])
free = lambda: gc.mem_free() - grow
FOUR, ONE = (0, 1, 2, 3), (4,)


def chunk():                        # 128 objects of two blocks, no garbage
    out = [None] * 128
    for n in range(128):
        out[n] = FOUR + ONE
    return out


gc.collect()
had = free()
keep, drop = [chunk()], [chunk()]
pair = had - free()
pairs = (free() - 24 * 1024) // pair
stay = pairs - hold * 2 // pair     # of each pair past these, one is dropped
for n in range(pairs):
    keep.append(chunk())
    (keep if n < stay else drop).append(chunk())
drop = None
gc.collect()
was, had = free() + gc.mem_alloc(), free()
ctx = [bytearray(8920) for _ in range(5)]
gc.collect()
print("HOLES " + json.dumps([had, was, free() + gc.mem_alloc()]))
small = []
for n in range(240):                # a megabyte, 60 KB of it kept: what the
    small.append(chunk())           # pieces have room for once it is swept
    if n % 16:
        small.pop()
ctx = None
gc.collect()
print("PAGES", free() + gc.mem_alloc() - was)
print("READS", file=sys.stderr)
for n in range(200):                # reads, each dropped before the next
    ctx = bytearray(60000)
    ctx = None
gc.collect()
print("LEFT", free() + gc.mem_alloc() - was)
print("FULL", file=sys.stderr)
ctx = bytearray(60000)
top = gc.mem_free()
while gc.mem_free() <= top:         # the pieces filled, until it grows again
    top = gc.mem_free()
    small.append(chunk())
'''


def _holes_run(tmp_path, hold):
    exe = require_unix_mp(board_model=True,
                          why="tests/test_gc_solo.py runs the boards' split heap")
    script = tmp_path / "holes.py"
    script.write_text(HOLES, encoding="utf-8")
    done = subprocess.run([exe, "-X", "heapsize=%d" % (1024 * KIB), str(script),
                           json.dumps([GROW_ROOM, hold])], capture_output=True, text=True,
                          timeout=30, env={"MOY_GC_ROOM": str(GROW_ROOM), "MOY_GC_TRACE": "1"})
    assert done.returncode == 0, done.stderr[-2000:]
    return done


def _holes(tmp_path, hold):
    line = next(x for x in _holes_run(tmp_path, hold).stdout.splitlines()
                if x.startswith("HOLES "))
    return json.loads(line[len("HOLES "):])


def test_small_objects_made_beside_a_page_leave_it_when_its_big_ones_die(tmp_path):
    """The page takes no small request, not even where the session's garbage
    has filled the pieces: the few it keeps do not hold the page (#389)."""
    done = _holes_run(tmp_path, hold=300 * KIB)
    assert "PAGES 0" in done.stdout.splitlines(), done.stdout


def test_a_heap_that_fills_beside_a_page_grows_by_the_step_less_it(tmp_path):
    """A page and then the step were 64 KB more than the step alone, which a
    heap whose first growth was the step would hold (#389)."""
    done = _holes_run(tmp_path, hold=300 * KIB)
    grown = done.stderr.split("FULL\n")[1].splitlines()
    assert grown == ["GROWTH %d" % GAP, "GROWTH %d" % (STEP - GAP)], grown


def test_transients_past_the_free_pieces_grow_the_heap_once(tmp_path):
    """Reads of 60,000 bytes on a heap whose free pieces are smaller: the
    collect a read makes keeps the emptied area for that read, where giving
    it back grew it again at every one (#389). The session's own collect
    then gives it back."""
    done = _holes_run(tmp_path, hold=300 * KIB)
    grown = done.stderr.split("READS\n")[1].split("FULL\n")[0].splitlines()
    assert grown == ["GROWTH %d" % GAP], grown
    assert "LEFT 0" in done.stdout.splitlines(), done.stdout


def test_a_request_past_the_longest_run_fails_only_where_no_area_can_come(tmp_path):
    """Why the gc heap's longest run gates nothing (tools/perf_pass.py): half
    a megabyte free in 1 KB runs, and a request of any size is made while the
    board can give the heap an area. Where it can give none the same requests
    fail, so what is held to the boards' history is PSRAM's room."""
    exe = require_unix_mp(board_model=True)
    code = ("import gc\n"
            "hold = [bytearray(1000) for _ in range(980)]\n"
            "for i in range(0, 980, 2):\n    hold[i] = None\n"
            "gc.collect()\n"
            "for n in (20000, 60000, 200000, 500000):\n"
            "    try:\n        x = bytearray(n)\n        print('MADE', n)\n"
            "    except MemoryError:\n        print('REFUSED', n)\n"
            "    x = None\n")
    said = []
    for room in (4 * 1024 * KIB, 0):
        done = subprocess.run([exe, "-X", "heapsize=%d" % (1024 * KIB), "-c", code],
                              capture_output=True, text=True, timeout=60,
                              env={"MOY_GC_ROOM": str(room)})
        assert done.returncode == 0, done.stderr[-1000:]
        said.append([line.split()[0] for line in done.stdout.splitlines()])
    assert said == [["MADE"] * 4, ["REFUSED"] * 4]


def test_a_grown_area_whose_one_live_object_is_its_first_block_stays(tmp_path):
    """The sweep reads an area's last used block, and 0 is both none and the
    first: MicroPython freed the area under a live one-block object, and the
    next allocations overwrote it."""
    exe = require_unix_mp(board_model=True)
    code = ("import gc\nx = None\nwas = gc.mem_free()\n"
            "while True:\n"
            "    x = (77, x)\n"
            "    now = gc.mem_free()\n"
            "    if now > was + 1000:\n        break\n"
            "    was = now\n"
            "gc.collect()\n"
            "y = [bytearray(b'\\xee' * 2000) for _ in range(300)]\n"
            "print('LIVE', x[0], x[1][0])")
    done = subprocess.run([exe, "-X", "heapsize=%d" % (600 * KIB), "-c", code],
                          capture_output=True, text=True, errors="replace", timeout=60,
                          env={"MOY_GC_ROOM": str(GROW_ROOM)})
    assert done.stdout[:100].strip() == "LIVE 77 77", (done.returncode, done.stdout[:200])


def test_a_request_the_free_pieces_are_too_small_for_adds_a_page_not_a_step(tmp_path):
    """The T-Deck's Music (#389): 265 KB free, no 8,920 bytes of it together."""
    had, was, now = _holes(tmp_path, hold=300 * KIB)
    assert had >= STEP // 4, "the heap has too little free to say anything: %d" % had
    assert 0 < now - was <= GAP, (had, was, now)


def test_a_heap_that_is_full_still_grows_by_its_step(tmp_path):
    had, was, now = _holes(tmp_path, hold=32 * KIB)
    assert had < STEP // 4, had
    assert now - was >= STEP - PAGE, (had, was, now)


def test_every_big_request_fits_the_area_grown_for_it(tmp_path):
    """The area is the request and its tables, its own header among them: a
    size whose area was a header short was a MemoryError beside 4 MB free."""
    exe = require_unix_mp(board_model=True)
    code = ("import gc\nbad = []\n"
            "for n in range(60 * 1024, 200 * 1024, 509):\n"
            "    try:\n        x = bytearray(n)\n"
            "    except MemoryError:\n        bad.append(n)\n"
            "    x = None\n    gc.collect()\n"
            "print('BAD', len(bad), bad[:1], bad[-1:])")
    done = subprocess.run([exe, "-X", "heapsize=%d" % (48 * KIB), "-c", code],
                          capture_output=True, text=True, timeout=60,
                          env={"MOY_GC_ROOM": str(GROW_ROOM)})
    assert done.stdout.strip() == "BAD 0 [] []", done.stdout + done.stderr[-500:]


def test_without_room_the_board_model_heap_is_the_fixed_one(tmp_path):
    """MOY_GC_ROOM unset: no growth, so a request past the first area fails
    as it did before the board model's heap was split."""
    exe = require_unix_mp(board_model=True)
    done = subprocess.run([exe, "-X", "heapsize=%d" % (256 * KIB), "-c",
                           "try:\n x = bytearray(%d)\n print('GREW')\n"
                           "except MemoryError:\n print('FIXED')" % (384 * KIB)],
                          capture_output=True, text=True, timeout=60, env={})
    assert done.stdout.strip() == "FIXED", done.stdout + done.stderr


def test_reading_the_growth_stall_takes_nothing_from_the_next_reader(tmp_path):
    """gc.grows() (tools/patch_gc_meters.py) twice, the heap grown before the
    first and not between them: the same tries, areas, total and longest. The
    pass's end probe reads the line again after a figure moved, and a longest
    the first read emptied stood as 0 in every record."""
    exe = require_unix_mp(board_model=True)
    code = ("import gc\n"
            "x = [bytearray(60000) for _ in range(20)]\n"
            "a, b = gc.grows(), gc.grows()\n"
            "print('GROWS', a == b, a[0] > 0, a[1] > 0, 0 < a[3] <= a[2])")
    done = subprocess.run([exe, "-X", "heapsize=%d" % (256 * KIB), "-c", code],
                          capture_output=True, text=True, timeout=60,
                          env={"MOY_GC_ROOM": str(4 * 1024 * KIB)})
    assert done.returncode == 0, done.stderr[-1000:]
    assert "GROWS True True True True" in done.stdout, done.stdout


# The heap of holes again, and the text main.py is (runtime/editors/blocks.py,
# `whole`) asked of it twice, by itself and through `in_one`: the collections
# each makes on a heap just collected.
LONG_TEXT = r'''
import gc, json, sys

args = json.loads(sys.argv[1])
sys.path[:0] = args["path"]
import blocks

keep, drop = [], []
while gc.mem_free() - args["grow"] > 24 * 1024:
    keep.append(bytearray(4000))
    drop.append(bytearray(4000))
drop = None
lines = ["x" * 60] * 660
out = {}
for name, left, make in (("bare", 0, lambda: "\n".join(lines)), ("whole", 0, lambda: blocks.in_one(lambda: "\n".join(lines))),
                         ("late", 48, lambda: blocks.in_one(lambda: "\n".join(lines)))):
    text = None
    gc.collect()
    for _ in range(left):       # garbage since: a KB each, in the holes
        bytearray(1000)
    n, g = gc.pauses()[0], gc.grows()[1]
    text = make()
    out[name] = [gc.pauses()[0] - n, gc.grows()[1] - g, len(text)]
out["on"] = gc.isenabled()


class Full:                     # PSRAM with no room for a growth
    stats = staticmethod(lambda: (0,) * 20 + (524288,))
    room = staticmethod(lambda total, block: asked.append((total, block)))


asked = []
gc.collect()
out["room"] = blocks.in_one(gc.isenabled)
blocks._mem = Full
out["full"] = blocks.in_one(gc.isenabled)
out["asked"] = asked
print("SESSION " + json.dumps(out))
'''


def test_a_long_text_grows_the_heap_with_no_second_collection(tmp_path):
    """40 KB in one piece of a heap whose holes are 4 KB and its longest run 24, collected a moment before: a
    bare request collects again and finds nothing, 76 ms on a CoreS3 late in a session, and `in_one` grows at
    once. One that gave out 48 KB since is collected first, its garbage being no reason to grow, and so is one
    with no room for a growth's step. The collector is on again after."""
    exe = require_unix_mp(board_model=True, why="tests/test_gc_solo.py runs the boards' split heap")
    script = tmp_path / "text.py"
    script.write_text(LONG_TEXT, encoding="utf-8")
    args = {"grow": GROW_ROOM, "path": [str(runtime_file(n).parent) for n in ("blocks.py", "cart_verbs.py")]}
    done = subprocess.run([exe, "-X", "heapsize=%d" % (1024 * KIB), str(script), json.dumps(args)],
                          capture_output=True, text=True, timeout=120, env={"MOY_GC_ROOM": str(GROW_ROOM)})
    assert done.returncode == 0, done.stderr[-2000:]
    out = json.loads(next(x for x in done.stdout.splitlines() if x.startswith("SESSION "))[len("SESSION "):])
    assert out["bare"] == [1, 1, 40259], out
    assert out["whole"] == [0, 1, 40259], out
    assert out["late"][0] == 1, out
    assert out["on"] is True and out["room"] is False and out["full"] is True, out
    assert out["asked"] == [[524288, 524288]], out
