"""Home as cells in cells (tests/fixtures/apps/moyhome.moy/tree.lua): splitting,
removing and changing places keep a tree a tree, and what each cell gets covers
the page whole with none under its least while there is room for them all."""

import json
import random
from pathlib import Path

import pytest

CART = Path(__file__).resolve().parent / "fixtures" / "apps" / "moyhome.moy"
UPRIGHT = ["col", [22, 17, 23, 22, 10], "clock", "weather", "temps", "music", ["row", [4, 5], "ask", "pins"]]


def _lua(v):
    if isinstance(v, list):
        return "{" + ",".join(map(_lua, v)) + "}"
    return json.dumps(v)


@pytest.fixture(scope="module")
def tree():
    from runtime import lua_binding
    if not lua_binding.HostLuaRun.available():
        pytest.skip("no Lua runtime on this host")
    run = lua_binding.HostLuaRun(bytearray(32 * 32 * 2), 32, 32)
    assert run.exec((CART / "tree.lua").read_text(), "tree.lua") is None
    assert run.exec('''function show(v)
  if type(v) == "table" then
    local out = {}
    for i, k in ipairs(v) do out[i] = show(k) end
    return "[" .. table.concat(out, ",") .. "]"
  end
  return type(v) == "string" and '"' .. v .. '"' or v == nil and "null" or tostring(v)
end
function flat(id) return 60 + #id, 40 end
function known(id) return id ~= "?" end''', "show") is None

    def ask(call, *args):
        err = run.exec("__R = show({ %s(%s) })" % (call, ", ".join(
            a[1:] if isinstance(a, str) and a[:1] == "=" else _lua(a) for a in args)), "ask")
        assert err is None, err
        return json.loads(run.get_global("__R"))
    yield ask
    run.close()


def _whole(n, inside=None):
    """Whether `n` is written as a tree is: no row in a row, two nodes or more, a share each."""
    if isinstance(n, str):
        return True
    return (n[0] != inside and len(n) >= 4 and len(n[1]) == len(n) - 2 and min(n[1]) > 0
            and all(_whole(k, n[0]) for k in n[2:]))


def test_a_split_in_its_parents_way_makes_one_more_beside_it(tree):
    assert tree("tree_split", UPRIGHT, "clock", "col", "days")[0] == \
        ["col", [11, 11, 17, 23, 22, 10], "clock", "days", "weather", "temps", "music", ["row", [4, 5], "ask", "pins"]]
    assert tree("tree_split", UPRIGHT, "clock", "row", "days")[0][2] == ["row", [1, 1], "clock", "days"]
    assert tree("tree_split", "clock", "clock", "row", "days")[0] == ["row", [1, 1], "clock", "days"]


def test_what_is_left_alone_takes_the_cell(tree):
    assert tree("tree_remove", UPRIGHT, "ask")[0][-1] == "pins"
    assert tree("tree_remove", ["row", [1, 2], "a", ["col", [1, 1], "b", ["row", [1, 3], "c", "d"]]], "b")[0] == \
        ["row", [1, 0.5, 1.5], "a", "c", "d"]
    assert tree("tree_remove", "clock", "clock") == []


def test_a_part_takes_a_cell_or_changes_places(tree):
    assert tree("tree_ids", tree("tree_swap", UPRIGHT, "clock", "music")[0])[0] == \
        ["music", "weather", "temps", "clock", "ask", "pins"]
    assert tree("tree_ids", tree("tree_swap", UPRIGHT, "clock", "days")[0])[0][0] == "days"


def _sizes(tree, n, w, h, gap):
    """Every cell of the tree in w x h: { id: (x, y, w, h) }."""
    out = {}

    def lay(n, x, y, w, h):
        if isinstance(n, str):
            out[n] = (x, y, w, h)
            return
        row = n[0] == "row"
        got = tree("tree_sizes", n, w if row else h, "=flat", gap)[0]
        assert all(isinstance(v, int) for v in got) and sum(got) + gap * (len(got) - 1) == (w if row else h)
        for v, k in zip(got, n[2:]):
            lay(k, x, y, v if row else w, h if row else v)
            x, y = (x + v + gap, y) if row else (x, y + v + gap)
    lay(n, 0, 0, w, h)
    return out


@pytest.mark.parametrize("seed", range(12))
def test_whatever_is_done_to_it_it_stays_a_tree_and_covers_the_page(tree, seed):
    rnd, n, made = random.Random(seed), "p0", 0
    for _ in range(40):
        ids = tree("tree_ids", n)[0]
        do, one = rnd.choice(("split", "split", "remove", "swap")), rnd.choice(ids)
        if do == "split" and len(ids) < 10:
            made += 1
            n = tree("tree_split", n, one, rnd.choice(("row", "col")), "p%d" % made)[0]
            assert sorted(tree("tree_ids", n)[0]) == sorted(ids + ["p%d" % made])
        elif do == "remove" and len(ids) > 1:
            n = tree("tree_remove", n, one)[0]
            assert tree("tree_ids", n)[0] == [i for i in ids if i != one]
        elif do == "swap":
            n = tree("tree_swap", n, one, rnd.choice(ids))[0]
            assert sorted(tree("tree_ids", n)[0]) == sorted(ids)
        assert _whole(n), n
        least = tree("tree_least", n, "=flat", 8)
        for w, h in ((least[0], least[1]), (least[0] + 37, least[1] + 211), (1200, 900)):
            if w < least[0] or h < least[1]:
                continue
            for part, (_x, _y, pw, ph) in _sizes(tree, n, w, h, 8).items():
                assert pw >= 60 + len(part) and ph >= 40, (n, part, pw, ph)


def test_with_no_room_for_them_all_each_is_as_short_of_it(tree):
    got = tree("tree_sizes", ["col", [1, 1, 8], "a", "b", "c"], 70, "=flat", 5)[0]
    assert sum(got) == 60 and max(got) - min(got) <= 1


@pytest.mark.parametrize("bad", (["col", [1], "a"], ["row", [1, 1], "a", "a"], ["row", [1, 0], "a", "b"], ["row", [1, 1], "a", "?"],
                                 ["col", [1, 1], "a", ["col", [1, 1], "b", "c"]], ["down", [1, 1], "a", "b"], 7, ["row"]))
def test_what_a_file_held_is_a_tree_or_it_is_not_taken(tree, bad):
    assert tree("tree_ok", bad, "=known") == [False]
    assert tree("tree_ok", UPRIGHT, "=known") == [True]
