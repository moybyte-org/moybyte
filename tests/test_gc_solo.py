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
import subprocess

from unix_mp import require_unix_mp

KIB = 1024
PAGE = 64 * KIB             # a PSRAM page: what a growth is taken in
STEP = 512 * KIB            # MOYBYTE_GC_GROW_MAX in the board model
SOLO = 64 * KIB             # MOYBYTE_GC_SOLO_MIN in the board model
GROW_ROOM = 8 << 20         # what a growth may take: an S3's PSRAM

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


def test_without_room_the_board_model_heap_is_the_fixed_one(tmp_path):
    """MOY_GC_ROOM unset: no growth, so a request past the first area fails
    as it did before the board model's heap was split."""
    exe = require_unix_mp(board_model=True)
    done = subprocess.run([exe, "-X", "heapsize=%d" % (256 * KIB), "-c",
                           "try:\n x = bytearray(%d)\n print('GREW')\n"
                           "except MemoryError:\n print('FIXED')" % (384 * KIB)],
                          capture_output=True, text=True, timeout=60, env={})
    assert done.stdout.strip() == "FIXED", done.stdout + done.stderr
