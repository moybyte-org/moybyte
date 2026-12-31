"""An index's `newer` (runtime/carts/cart_index.py, `_picked`): the versions of
a cart that need a later console than its entry in `carts` does. A console
lists and installs the highest it runs, in whatever order they come; the list
is moybyte-org/carts' scripts/make_index.py's.
"""

import itertools
import json

import pytest

from cart_store_fixtures import MemNet, Repo
from runtime import cart_index as ci
from test_entry_read import BitsNet, _installs, _read
from test_ota_signing import TEST_KEYS
from test_pkg import BASE

URL = BASE + "/index.json"
HERE = ci.api_above.__globals__["API_LEVEL"]


def _index(versions, revoked=(), indent=None, order=("carts", "newer"), **fields):
    """An index of the cart `dm` at `versions`, [(version, level), ...]: the
    first in `carts`, the others in `newer`, between two other carts."""
    repo = Repo(BASE)
    repo.add("snake", runtime="lua", modules=())
    dm = []
    for v, level in versions:
        repo.add("dm", version=v, moybyte=None if level is None else {"api": level})
        dm += [dict(c, **fields) for c in repo.carts if c["id"] == "dm"]
    repo.add("tail", runtime="lua", modules=())
    for v in revoked:
        repo.revoke("dm", [v])
    doc = json.loads(repo.index())
    carts = doc.pop("carts")
    rest = [c for c in carts if c["id"] != "dm"]
    lists = {"carts": [rest[0], dm[0], rest[1]], "newer": dm[1:]}
    head = {k: lists[k] for k in order}
    return json.dumps(dict(head, **doc), indent=indent).encode()


def _dm(data, k=64):
    """What the shelf's page lists of `dm`, which an install's read of it alone is too."""
    whole = [c for c in ci.parse_index(data, URL) if c["id"] == "dm"]
    alone = _read(BitsNet({URL: data}, k), URL, "dm.moy", "dm")
    for w, a in zip(_installs(whole), alone):
        assert {k: v for k, v in a.items() if k != "later"} == w
        assert a.get("later") == whole[0].get("later")
    assert len(whole) == len(alone) == 1
    return whole[0]["version"], whole[0].get("later")


@pytest.mark.parametrize("order", (("carts", "newer"), ("newer", "carts")))
@pytest.mark.parametrize("indent", (None, 2))
def test_a_console_lists_the_highest_version_it_runs(order, indent):
    for more in itertools.permutations(((2, HERE - 1), (3, HERE), (4, HERE + 2), (5, HERE + 4))):
        data = _index(((1, 1),) + more, indent=indent, order=order)
        assert _dm(data) == (3, HERE + 2)
    assert _dm(_index(((1, 1), (4, HERE + 2)), order=order)) == (1, HERE + 2)
    assert _dm(_index(((1, 1), (2, HERE)), order=order)) == (2, None)
    assert _dm(_index(((1, None),), order=order)) == (1, None)


def test_a_cart_no_version_of_which_runs_here_says_so():
    data = _index(((3, HERE + 1), (4, HERE + 2)))
    assert _dm(data) == (3, HERE + 2)
    got = [c for c in ci.parse_index(data, URL) if c["id"] == "dm"][0]
    assert "Update Moybyte first" in ci.newer_why(got)


def test_a_version_the_index_withdrew_is_not_the_one_listed():
    assert _dm(_index(((1, 1), (2, HERE), (3, HERE)), revoked=(3,))) == (2, None)
    assert _dm(_index(((5, 1), (2, HERE)), revoked=(5,)))[0] == 2


@pytest.mark.parametrize("bad", ({"assets": []}, {"version": "9"}, {"folder": "../x"}, {"id": 7},
                                 {"id": ["dm"]}))
def test_a_newer_entry_that_is_none_costs_the_cart_nothing(bad):
    doc = json.loads(_index(((1, 1), (2, HERE))))
    doc["newer"][0].update(bad)
    doc["newer"] += [None, 4, "x"]
    assert _dm(json.dumps(doc).encode()) == (1, None)
    doc["newer"] = {"dm": 1}
    assert _dm(json.dumps(doc).encode()) == (1, None)


def test_no_entry_says_itself_that_a_later_one_is_there():
    assert _dm(_index(((1, 1),), later=99)) == (1, None)


@pytest.mark.parametrize("k", (1, 7, 4096))
def test_entries_that_do_not_open_with_their_folder_are_all_found(monkeypatch, k):
    """Each fills the buffer before it is known whose it is, so the index is
    read again for those places alone."""
    doc = json.loads(_index(((1, 1), (2, HERE), (3, HERE + 1))))
    for c in doc["carts"] + doc["newer"]:
        c["assets"][0]["files"].update(("f%02d.py" % i, {"size": 1, "sha256": "0" * 64})
                                       for i in range(20))
    data = json.dumps(doc, sort_keys=True).encode()
    net = BitsNet({URL: data}, k)
    got = _read(net, URL, "dm.moy", "dm")
    assert [(c["version"], c.get("later")) for c in got] == [(2, HERE + 1)]
    assert net.opened == [URL, URL]
