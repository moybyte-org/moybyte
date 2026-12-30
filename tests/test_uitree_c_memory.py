"""The C engine's memory on the boards' MicroPython (the board model `make
unix-micropython` builds): every block the engine holds is counted by its
allocator (`moy_uitree.mem()`, native/moy_uitree/moy_uitree.c), which a board
points at PSRAM. The desk holds the home's band (`home_ui.band`), its
tabs' row lent to the bar (`home_bar_ui.head`), its hint strip
(`home_strip_ui.strip`) and the bar (`bar_ui.bar`), the pages it shows; a page made at boot holds nothing until it opens; a page
left keeps only its lowered tree and its state's values (`Engine.close`), so
opening and leaving every page again and again ends where the first round
ended but for what the values hold (the log's lines grow with the log), and letting
each go (`forget`) ends at no engine byte. A page opened again draws the
tree it kept: no build, no lowering.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_frame_alloc as FA  # noqa: E402

# The engine bytes at the T-Deck's desk before any other page opens: the home's
# band (`home_ui.band`, its lowered tree and the tab's cards), its tabs' row
# (`home_bar_ui.head`), its hint strip with its search field
# (`home_strip_ui.strip`) and the bar (`bar_ui.bar`, which places and draws a
# handheld's bar too), each build's arrays held at what they hold and each
# store's focus ids grown from four, every other page the console makes at boot
# (Settings' rows, Wi-Fi, the log) holding no store yet. A store holds no block
# for what its page does not draw (a carousel's or a shelf's words, the
# anchors, a pass's row cells, a failure's words) until it draws one (20,069 B
# with the bar, its control center's icon, Wi-Fi tone and the opened marks of
# its icons and clock among it; the screens' indicator: its row, the `scr`
# rows and their button lowered, and their states, 686 B though one screen
# shows none of it; the band's `menu` action, which the menu role and the
# CoreS3's twin run, 62 B; and five engines' `struct uit`, 932 B each on the
# boards' 32-bit layout, its byte fields packed into its padding).
DESK_MAX = 20 * 1024 - 256
# The lowered trees and state values of the pages below, kept after each is
# left (69,334 B, so 298 are left: who adds a row makes room for it first; the rows page is 27,517 B of it, the Use SD card toggle and
# the line under it 796 B among it, the Screen row, its line and Restart
# now 1,674 B, the Touch controls row's two forms 1,986 B, and the
# Computers row, its Password sign-in
# and a trial's line 1,431 B, the Start in row, its group and its choices
# 1,132 B, the line under it and the Hide the top bar row 845 B, Back after and its line 703 B, the
# Screensaver row 381 B; App permissions' sign-ins, with the question
# that ends one and what to do after it, 2,206 B). Each page's engine
# also keeps the buffer its band's last words are held in (`band_last`, 12 B a
# page, the band kept through a focus in passage).
KEPT_MAX = 68 * 1024
ROUNDS = 20

DRIVER = r'''
ALL = []


def _pre():
    """Before the console boots: each engine made kept in ALL (they live as
    long as the console anyway)."""
    import uitree_c, uitree as S
    made = uitree_c.CEngine._c_init
    def keep(self):
        ALL.append(self)
        return made(self)
    uitree_c.CEngine._c_init = keep
    for cls, name in ((S.Builder, "_build"), (uitree_c.CEngine, "lower")):
        f = getattr(cls, name)
        def counted(self, *a, f=f, name=name):
            CALLS[name] = CALLS.get(name, 0) + 1
            return f(self, *a)
        setattr(cls, name, counted)
    return None


CALLS = {}


def mem(loop):
    import gc, moy_uitree
    ws = loop.ws

    def steps(n):
        for _ in range(n):
            loop.step()

    def live():
        gc.collect()
        return moy_uitree.mem()[0]

    sl = lambda: ws.settings_layer
    def page(p):
        return lambda: sl().open_page(p)
    pages = [("settings_rows", None, ws.open_settings), ("tz", ws.open_settings, page("tz")),
             ("log", ws.open_settings, page("log")), ("permissions", ws.open_settings, page("permissions")),
             ("licences", ws.open_settings, page("licences")),
             ("achievements", ws.open_settings, page("achievements")),
             ("wifi", ws.open_settings, page("wifi")), ("tasks", None, ws.open_tasks)]
    steps(40)
    out = {"desk": live(), "engines_at_desk": len(ALL), "rounds": [], "kept": {}, "calls": [],
           "mods": sorted(__import__("sys").modules)}
    for r in range(ROUNDS):
        for name, prep, opener in pages:
            before = live()
            if prep is not None:
                prep()
                steps(2)
            CALLS.clear()
            opener()
            steps(3)
            out["calls"].append((r, name, CALLS.get("_build", 0), CALLS.get("lower", 0)))
            ws.home.go_home()
            steps(2)
            if r == 0:
                out["kept"][name] = live() - before
        out["rounds"].append((live(), sum(e._x.stats()[6] for e in ALL if e._x is not None)))
    for e in ALL:
        e.forget()
    out["forgot"] = live()
    out["engines"] = len(ALL)
    out["peak"] = moy_uitree.mem()[1]
    print("RESULT " + __import__("json").dumps(out))
'''


@pytest.fixture(scope="module")
def result(tmp_path_factory, once):
    info, _ = once("uitree_c_memory", lambda: FA._run(
        tmp_path_factory.mktemp("uitree_c_mem"), entry="(_pre() or mem)",
        more="ROUNDS = %d\n" % ROUNDS + DRIVER,
        why="the C engine's memory on the boards' MicroPython: this is its check there"))
    print(info)
    return info


def test_the_desk_holds_the_home_band_tabs_and_strip_alone_before_a_page_opens(result):
    assert result["engines_at_desk"] > 0, "the console made no page at boot: the pin measures nothing"
    assert 0 < result["desk"] <= DESK_MAX, result["desk"]


def test_the_desk_loads_no_shaped_bar_page(result):
    """The T-Deck's bar is the bar page's (`bar_engine.placed`): the shaped
    pages (`bar_shape_ui`) load only for a bar of another shape, and the
    console's first layout is the default theme's on its tier, not a
    shaped bar its theme then replaces."""
    assert "bar_shape_ui" not in result["mods"]


def test_the_desk_imports_no_app_module(result):
    """A boot registers each system app from its declaration
    (`app_slot.AppSlot`): no app's module is imported, nor its context
    and host made, until the app first runs."""
    from runtime.app_decls import APPS
    mods = set(d["entry"].partition(":")[0] for d in APPS)
    assert mods and mods.isdisjoint(result["mods"]), sorted(mods & set(result["mods"]))


def test_leaving_a_page_keeps_its_tree_and_nothing_grows(result):
    """Each round opens and leaves every page; the engine bytes at every
    round's end less the state values the stores hold are the same, and
    they are the lowered trees and values the pages keep."""
    rounds = result["rounds"]
    held = [b - v for b, v in rounds]
    assert len(set(held)) == 1, rounds
    assert sum(result["kept"].values()) == rounds[0][0] - result["desk"], result["kept"]
    assert rounds[0][0] - result["desk"] <= KEPT_MAX, (rounds[0], result["kept"])


def test_letting_every_page_go_returns_every_byte(result):
    assert result["forgot"] == 0, result["forgot"]


def test_a_page_opened_again_neither_builds_nor_lowers(result):
    first = [c for c in result["calls"] if c[0] == 0]
    again = [c for c in result["calls"] if c[0] > 0]
    assert all(c[2] >= 1 and c[3] >= 1 for c in first), first
    assert all(c[2] == 0 and c[3] == 0 for c in again), [c for c in again if c[2] or c[3]]


def test_a_declared_action_holds_on_itself_only_what_its_class_does_not():
    """A board's image declares hundreds of actions and hooks at boot, and
    each attribute an instance holds costs its dict a slot: what an action's
    declaration left at its class's value stays the class's."""
    import uitree as S
    import uitree_compile
    for m in uitree_compile.SYSTEM:
        __import__(m)
    n = 0
    for d in S._DECLS.values():
        for a in d.actions.values():
            n += 1
            same = [k for k, v in a.__dict__.items() if k in S.Action.__dict__ and S.Action.__dict__[k] == v]
            assert not same, (d.module, a.name, same)
    assert n > 100, n


def test_the_ledgers_ui_kind_holds_what_the_engines_hold():
    """Every engine block with its head is the UI kind's while it lives, made,
    grown or given back, and the mark is the most it held. Differences: the
    engines other tests left stood when the ledger was last made anew."""
    import gc
    from runtime import moy_mem as mm
    import moy_uitree

    def now():
        live, _peak, blocks, high, sram = moy_uitree.mem()
        assert sram == 0 and high >= live + 8 * blocks
        return live + 8 * blocks, mm.held(mm.UI)
    gc.collect()
    (was, booked), kernel = now(), mm.held(mm.KERNEL)
    e = moy_uitree.Engine(0)
    d = moy_uitree.Doc("a line\n" * 4000)
    grown, held = now()
    assert held - booked == grown - was > 4000 * 7 and mm.held(mm.KERNEL) == kernel
    del d, e
    gc.collect()
    assert now() == (was, booked) and moy_uitree.mem()[3] >= grown
