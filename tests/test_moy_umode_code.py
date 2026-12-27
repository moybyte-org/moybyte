"""THE CODE (native/moy_elf/moy_umode.h): a mapping a U-mode module publishes
is executable and not writable, a store into it turns it writable and not
executable, and nothing else the process holds ever turns. The turns are
the header's, compiled here as the P4 boards build them; the cache sync and
the other core's IPC around them are on glass.

A window opens for an access when an extent's perm holds every bit the
access wants (moy_umode.c's window_fault), so W and X are each read off the
perm the way the PMP is loaded."""

import subprocess
from pathlib import Path

import pytest

from runtime.host import native_build

CC = native_build.cc()
if CC is None:
    pytest.skip("no C compiler", allow_module_level=True)

HEADER_DIR = Path(__file__).resolve().parent.parent / "native" / "moy_elf"

R, W, X, CODE = 1, 2, 4, 8
STACK = (0x10000, 0x10800)
DATA = (0x20000, 0x30000)
CODE_MAP = (0x40000, 0x80000)

DRIVER = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "moy_umode.h"

// The process: a thread's stack, a data mapping and a mapping the JIT
// publishes, each an extent as moy_os adds them (RW).
int main(int argc, char **argv) {
    static moy_u_proc_t p;
    const uint32_t ext[3][2] = {{0x10000, 0x10800}, {0x20000, 0x30000}, {0x40000, 0x80000}};
    for (int i = 0; i < 3; i++) {
        p.ext[p.n++] = (moy_u_ext_t){ext[i][0], ext[i][1], MOY_U_R | MOY_U_W};
    }
    for (int i = 1; i + 1 < argc; i += 2) {
        uint32_t a = (uint32_t)strtoul(argv[i + 1], 0, 0);
        int r = 0;
        if (strcmp(argv[i], "publish") == 0) {
            r = moy_u_code_set(&p, a, 1);
        } else if (strcmp(argv[i], "store") == 0) {
            moy_u_ext_t got = {0, 0, 0};
            const uint32_t none[1] = {0};
            r = moy_u_access(&p, a, MOY_U_W, none, 1, 0, p.gen, &got) == MOY_U_TURN;
        } else if (strncmp(argv[i], "at", 2) == 0) {
            r = moy_u_code_at(&p, a, (uint32_t)strtoul(argv[i] + 2, 0, 0)) < 0 ? -1 : 0;
        }
        printf("%d", r);
        for (uint32_t k = 0; k < p.n; k++) {
            printf(" %u", (unsigned)p.ext[k].perm);
        }
        printf(" %u %u %u\n", (unsigned)p.gen, (unsigned)p.turns[0], (unsigned)p.turns[1]);
    }
    return 0;
}
"""


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    d = tmp_path_factory.mktemp("umode_code")
    src = d / "code.c"
    src.write_text(DRIVER)
    exe = d / "code"
    subprocess.run([CC, "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(HEADER_DIR),
                    "-o", str(exe), str(src)], check=True)

    def go(*steps):
        args = [str(exe)]
        for op, a in steps:
            args += [op, hex(a)]
        out = subprocess.run(args, capture_output=True, text=True, check=True).stdout
        rows = []
        for line in out.splitlines():
            v = [int(x) for x in line.split()]
            rows.append({"r": v[0], "stack": v[1], "data": v[2], "code": v[3],
                         "gen": v[4], "turns": (v[5], v[6])})
        return rows
    return go


def wx(perm):
    """(writable, executable) as the PMP window is loaded from `perm`."""
    return bool(perm & W), bool(perm & X)


def test_a_publish_makes_the_mapping_executable_and_not_writable(run):
    (s,) = run(("publish", CODE_MAP[0]))
    assert s["r"] == 0
    assert s["code"] == CODE | R | X
    assert wx(s["code"]) == (False, True)
    assert s["gen"] == 1


def test_a_store_into_published_code_turns_it_writable_and_not_executable(run):
    _, s = run(("publish", CODE_MAP[0]), ("store", CODE_MAP[0] + 0x1234))
    assert s["r"] == 1
    assert s["code"] == CODE | R | W
    assert wx(s["code"]) == (True, False)
    assert s["gen"] == 2 and s["turns"] == (1, 1)


def test_publish_and_store_take_turns_and_never_hold_w_and_x(run):
    steps = []
    for k in range(4):
        steps += [("publish", CODE_MAP[0]), ("store", CODE_MAP[1] - 4 - k)]
    rows = run(*steps)
    assert all(wx(s["code"]) != (True, True) for s in rows)
    assert [wx(s["code"]) for s in rows] == [(False, True), (True, False)] * 4
    assert [s["gen"] for s in rows] == list(range(1, 9))
    assert rows[-1]["turns"] == (4, 4)


def test_a_store_into_code_that_is_writable_already_is_no_turn(run):
    # its window is all it lacks (LOAD), or a turn the core has not seen
    # (RETRY): the race below holds which
    _, _, s = run(("publish", CODE_MAP[0]), ("store", CODE_MAP[0]), ("store", CODE_MAP[0]))
    assert s["r"] == 0 and s["gen"] == 2 and s["turns"] == (1, 1)


def test_a_publish_of_published_code_is_no_turn(run):
    # a JIT publishes each range it wrote: the first turns the mapping, the
    # rest find it RX, and no window is reloaded for them (the generation)
    rows = run(("publish", CODE_MAP[0]), ("publish", CODE_MAP[0]), ("publish", CODE_MAP[0]),
               ("store", CODE_MAP[0] + 8), ("publish", CODE_MAP[0]), ("publish", CODE_MAP[0]))
    assert [s["r"] for s in rows] == [0, 0, 0, 1, 0, 0]
    assert [s["gen"] for s in rows] == [1, 1, 1, 2, 3, 3]
    assert rows[-1]["turns"] == (2, 1)
    assert wx(rows[-1]["code"]) == (False, True)


def test_a_store_outside_published_code_is_no_turn(run):
    rows = run(("store", DATA[0] + 8), ("store", STACK[0]), ("store", CODE_MAP[0]),
               ("store", CODE_MAP[1]), ("store", 0x90000))
    assert [s["r"] for s in rows] == [0] * 5
    assert rows[-1]["gen"] == 0
    assert rows[-1]["data"] == R | W and rows[-1]["stack"] == R | W


def test_only_an_extent_published_by_its_start_turns(run):
    # moy_os's row finds the mapping holding the range and publishes it by
    # its start: an address inside it, or one no extent starts at, is none
    rows = run(("publish", CODE_MAP[0] + 0x80), ("publish", 0x90000))
    assert [s["r"] for s in rows] == [-1, -1]
    assert rows[-1]["code"] == R | W and rows[-1]["gen"] == 0


def test_the_other_extents_never_turn(run):
    rows = run(("publish", CODE_MAP[0]), ("store", CODE_MAP[0] + 4), ("publish", CODE_MAP[0]))
    assert all(s["data"] == R | W and s["stack"] == R | W for s in rows)


# -- both cores at once --------------------------------------------------------
#
# Every interleaving of two cores' short programs over one mapping, each
# access decided by the header's moy_u_access. A core's step is what the
# other can come between: an access against its loaded window (a trap where
# the window forbids it), the trap's decision (one hold of the lock), and the
# way back to U-mode (its mark set, then the generation looked at, a step
# each, its windows reloaded where that moved). A turn or a publish reads the other
# core's mark in its own hold and waits by IPC only where it is set: the IPC
# goes on once that core is not in a trap with interrupts off, and takes it
# out of U-mode and back in.

RACE = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "moy_umode.h"

#define LO 0x40000u
#define TRAPS_MAX 100

enum { USER, TRAP, BACK, IPC, IN };

typedef struct {
    const char *at;             // the program left: S store, P publish, F fetch
    int state, traps, publishing, wait, behind;
    const moy_u_proc_t *in;     // its mark
    uint32_t slot, perm, seen;  // the window loaded, and at which generation
} core_t;

typedef struct {
    moy_u_proc_t p;
    core_t c[2];
} world_t;

static int g_blind;             // the rule broken: a core told it is current
static int g_late;              // the way in broken: it looks, then marks
static int g_unseen;            // the slots broken: a turn reads the other core's as empty
static moy_u_proc_t g_me;       // what a mark names (the world is copied)
static unsigned long g_ends, g_kills, g_both, g_wrong, g_stale, g_hang, g_most, g_skips,
    g_plain, g_waits;

// The way into U-mode: the header's own, the mark over a name that outlives
// the world's copies.
static void reload(world_t *w, core_t *c) {
    c->in = &g_me;
    if (moy_u_behind(&w->p, c->seen)) {
        c->slot = c->perm = 0;
        c->seen = w->p.gen;
    }
}

// Core i's turn from generation `was`, in its hold: whether to wait for the
// other core, and its own one window set where the rest are current.
static int turned(world_t *w, int i, uint32_t was) {
    core_t *c = &w->c[i], *o = &w->c[!i];
    const uint32_t none = 0;
    if (w->p.gen != was && c->seen == was) {
        c->perm = c->slot == LO ? w->p.ext[0].perm : c->perm;
        c->seen = w->p.gen;
    }
    return moy_u_in_read(&o->in, &g_me, g_unseen ? &none : &o->slot, 1, LO);
}

static uint32_t wants(char op) {
    return op == 'F' ? MOY_U_X : MOY_U_W;
}

static void go(world_t w);

static void step(world_t w, int i) {
    core_t *c = &w.c[i], *o = &w.c[!i];
    moy_u_ext_t got = {0, 0, 0};
    uint32_t want;
    switch (c->state) {
    case USER:
        if (*c->at == 'P') {
            uint32_t gen = w.p.gen;
            moy_u_code_set(&w.p, LO, 1);
            g_plain += w.p.gen == gen;  // RX already: no turn, the wait all the same
            c->publishing = 1;
            c->in = NULL;
            c->wait = turned(&w, i, gen);
            c->state = IPC;
            break;
        }
        want = wants(*c->at);
        if (c->slot != LO || !(c->perm & want)) {
            c->state = TRAP;
            c->in = NULL;
            if (++c->traps > TRAPS_MAX) {
                g_hang++;
                return;
            }
            break;
        }
        // the access happens: the other core, in U-mode, holds the mapping
        // no other way than this one does (a fetch between a turn and its
        // IPC is fine: the store that turned it waits, no byte written yet)
        if (o->state == USER && o->slot == LO
            && (o->perm & (want == MOY_U_X ? MOY_U_W : MOY_U_X))) {
            g_stale++;
        }
        if ((unsigned long)c->traps > g_most) {
            g_most = (unsigned long)c->traps;
        }
        c->traps = 0;
        c->at++;
        break;
    case TRAP: {
        want = wants(*c->at);
        uint32_t perm = w.p.ext[0].perm, was = w.p.gen;
        int r = moy_u_access(&w.p, LO, want, &c->slot, 1, 0, g_blind ? w.p.gen : c->seen, &got);
        if (r == MOY_U_FAULT) {
            g_kills++;
            if ((perm & want) || want == MOY_U_W) {
                g_wrong++;      // the mapping allows it, or a turn would
            }
            return;
        }
        if (r == MOY_U_LOAD) {
            c->slot = got.lo;
            c->perm = got.perm;
        }
        c->wait = r == MOY_U_TURN && turned(&w, i, was);
        c->state = r == MOY_U_TURN ? IPC : BACK;
        break;
    }
    case IPC:
        if (c->wait && o->state == USER) {
            reload(&w, o);
        }
        g_skips += !c->wait;
        g_waits += c->wait;
        if (c->publishing) {
            c->publishing = 0;
            c->at++;
        }
        c->state = BACK;
        break;
    case BACK:                  // the first of the way in's two steps
        if (g_late) {
            c->behind = moy_u_behind(&w.p, c->seen);
        } else {
            moy_u_in_mark(&c->in, &g_me);
        }
        c->state = IN;
        break;
    case IN:
        if (!g_late) {
            c->behind = moy_u_behind(&w.p, c->seen);
        }
        if (c->behind) {
            c->slot = c->perm = 0;
            c->seen = w.p.gen;
        }
        c->behind = 0;
        c->in = &g_me;
        c->state = USER;
        break;
    }
    if ((c->perm & (MOY_U_W | MOY_U_X)) == (MOY_U_W | MOY_U_X)
        || (w.p.ext[0].perm & (MOY_U_W | MOY_U_X)) == (MOY_U_W | MOY_U_X)) {
        g_both++;
    }
    go(w);
}

static int done(const core_t *c) {
    return *c->at == 0 && c->state == USER;
}

// A world met before is not walked again: what the rules read of it, `gen`
// only as each core's distance from it.
#define SEEN_MAX (1u << 22)
static uint64_t *g_met;

static int met(const world_t *w) {
    uint64_t k = w->p.ext[0].perm;
    for (int i = 0; i < 2; i++) {
        const core_t *c = &w->c[i];
        uint32_t back = w->p.gen - c->seen;
        k = k << 28 | (uint64_t)strlen(c->at) << 25 | (uint64_t)c->state << 22
            | (uint64_t)c->publishing << 21 | (uint64_t)c->wait << 20 | (uint64_t)c->behind << 19
            | (uint64_t)(c->in != NULL) << 18 | (uint64_t)(c->slot != 0) << 17
            | (uint64_t)c->perm << 13 | (uint64_t)(back > 15 ? 15 : back) << 9
            | (uint64_t)c->traps;
    }
    for (uint64_t h = k * 0x9e3779b97f4a7c15u >> 42;; h = (h + 1) % SEEN_MAX) {
        if (g_met[h] == k) {
            return 1;
        }
        if (g_met[h] == 0) {
            g_met[h] = k;
            return 0;
        }
    }
}

static void go(world_t w) {
    if (met(&w)) {
        return;
    }
    if (done(&w.c[0]) && done(&w.c[1])) {
        g_ends++;
        return;
    }
    int ran = 0;
    for (int i = 0; i < 2; i++) {
        // an IPC waits out the other core's trap, whose interrupts are off
        if (done(&w.c[i])
            || (w.c[i].state == IPC && w.c[i].wait
                && (w.c[!i].state == TRAP || w.c[!i].state == BACK || w.c[!i].state == IN))) {
            continue;
        }
        ran = 1;
        step(w, i);
    }
    if (!ran) {
        g_hang++;
    }
}

int main(int argc, char **argv) {
    // argv: the mapping's perm at the start (rx, rw), each core's program,
    // a rule broken, `without`. Each core has the mapping loaded as it stands,
    // the second one not where it starts `without`.
    world_t w;
    memset(&w, 0, sizeof w);
    g_met = calloc(SEEN_MAX, sizeof *g_met);
    int rx = strcmp(argv[1], "rx") == 0;
    w.p.ext[w.p.n++] = (moy_u_ext_t){LO, 0x80000u, MOY_U_CODE | MOY_U_R | (rx ? MOY_U_X : MOY_U_W)};
    for (int i = 0; i < 2; i++) {
        w.c[i].at = argv[2 + i];
        w.c[i].slot = LO;
        w.c[i].perm = w.p.ext[0].perm;
        w.c[i].in = &g_me;
    }
    g_blind = argc > 4 && strcmp(argv[4], "blind") == 0;
    g_late = argc > 4 && strcmp(argv[4], "late") == 0;
    g_unseen = argc > 4 && strcmp(argv[4], "unseen") == 0;
    if (argc > 4 && strcmp(argv[4], "without") == 0) {
        w.c[1].slot = w.c[1].perm = 0;
    }
    go(w);
    printf("%lu %lu %lu %lu %lu %lu %lu %lu %lu %lu\n", g_ends, g_kills, g_both, g_wrong, g_stale,
           g_hang, g_most, g_skips, g_plain, g_waits);
    return 0;
}
"""


@pytest.fixture(scope="module")
def race(tmp_path_factory):
    d = tmp_path_factory.mktemp("umode_race")
    src = d / "race.c"
    src.write_text(RACE)
    exe = d / "race"
    subprocess.run([CC, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-I", str(HEADER_DIR),
                    "-o", str(exe), str(src)], check=True)

    def go(*args):
        out = subprocess.run([str(exe), *args], capture_output=True, text=True, check=True).stdout
        return dict(zip(("ends", "kills", "both", "wrong", "stale", "hang", "most",
                         "skips", "plain", "waits"),
                        (int(x) for x in out.split())))
    return go


def _held(r):
    assert r["ends"] + r["kills"] > 0
    assert (r["both"], r["wrong"], r["stale"], r["hang"]) == (0, 0, 0, 0), r


@pytest.mark.parametrize("start", ["rx", "rw"])
@pytest.mark.parametrize("a,b", [("S", "S"), ("S", "P"), ("SP", "SP"), ("SS", "PS"),
                                 ("PSP", "SP"), ("SPS", "PSS")])
def test_stores_and_publishes_on_both_cores_never_end_the_process(race, start, a, b):
    r = race(start, a, b)
    _held(r)
    assert r["kills"] == 0, r


@pytest.mark.parametrize("start", ["rx", "rw"])
@pytest.mark.parametrize("a,b", [("F", "S"), ("F", "P"), ("FF", "SP"), ("PF", "SP"),
                                 ("SPF", "SP")])
def test_a_fetch_against_the_other_core_ends_only_where_the_code_is_unpublished(race, start, a, b):
    # _held's `wrong`: every kill found the mapping RW when it was decided
    _held(race(start, a, b))


def test_a_fetch_beside_a_publish_alone_runs(race):
    r = race("rx", "FF", "PP")
    _held(r)
    assert r["kills"] == 0, r


@pytest.mark.parametrize("start", ["rx", "rw"])
@pytest.mark.parametrize("a,b", [("PP", "PP"), ("PPF", "SP"), ("SPPF", "PSPP"), ("PPS", "SPP"),
                                 ("PFPF", "SPSP")])
def test_a_publish_that_turns_nothing_holds_beside_the_other_core(race, start, a, b):
    """A batch of publishes: the first turns the mapping RX and the rest
    turn nothing. A store on the other core between them turns it back, so
    the next publish is a turn again, and no core fetches what the other
    may write. A fetch beside a store ends only where the code was
    unpublished at that moment (_held's `wrong`)."""
    r = race(start, a, b)
    _held(r)
    assert r["plain"] > 0, r


def test_the_model_sees_the_lost_turn(race):
    # told its windows are current, the core that lost the turn is killed on
    # an access the mapping allows: what the generation is there to tell
    r = race("rx", "S", "S", "blind")
    assert r["wrong"] > 0 and r["hang"] == 0, r


def test_a_turn_waits_only_for_a_core_in_u_mode(race):
    # the other core trapped at the turn: it is not waited for, and its way
    # back in sees the turn (_held: no core runs what the other may write)
    r = race("rx", "SP", "SP")
    _held(r)
    assert r["skips"] > 0, r


@pytest.mark.parametrize("a,b", [("PSPF", ""), ("SPSPF", ""), ("PSPF", "F"), ("SPF", "S"),
                                 ("PSP", "SPF")])
def test_a_core_without_the_mapping_is_not_waited_for(race, a, b):
    """A game's drawing thread: in U-mode in the process, the code in none of
    its slots. It is waited for only from its own first access on."""
    r = race("rx", a, b, "without")
    _held(r)
    assert r["skips"] > 0, r
    assert (r["waits"] == 0) == (b == ""), r


def test_the_model_sees_a_slot_a_turn_does_not_read(race):
    r = race("rx", "SP", "FF", "unseen")
    assert r["stale"] > 0, r


@pytest.mark.parametrize("a,n,at", [(0x40000, 0x40000, 0), (0x7fff0, 0x10, 0), (0x7fff0, 0x11, -1),
                                    (0x3fff0, 0x20, -1), (0x20000, 8, -1), (0x80000, 0, 0),
                                    (0x40010, 0xffffffff, -1)])
def test_a_range_is_code_only_whole_inside_the_published_mapping(run, a, n, at):
    s = run(("publish", CODE_MAP[0]), ("at%d" % n, a))[-1]
    assert s["r"] == at


def test_the_model_sees_a_way_in_that_marks_after_it_looks(race):
    # a turn between the look and the mark waits for nobody, and the core
    # goes in on the windows the turn left behind
    r = race("rx", "SPF", "SP", "late")
    assert r["stale"] > 0, r
