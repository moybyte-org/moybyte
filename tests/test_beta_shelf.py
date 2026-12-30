"""A cart of the carts repository listed for beta consoles alone
(tools/beta_shelf.py), and carried over by the next beta publish."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

from cart_store_fixtures import MemNet
from runtime import cart_index as ci

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import beta_shelf  # noqa: E402
import ota_sign  # noqa: E402
import web_pack  # noqa: E402
from test_cart_store import _install  # noqa: E402
from test_ota_signing import TEST_KEYS  # noqa: E402
from test_pkg import _sign  # noqa: E402

BASE = "https://os.moybyte.com/releases/firmware-beta/"
SHELF = "https://os.moybyte.com/carts/"
BOARDS = {"deck": {"chip": "esp32s3", "tier": "handheld"},
          "slab": {"chip": "esp32p4", "tier": "desktop"},
          "zero": {"chip": "esp32c3", "tier": "headless"}}


def _ref(url, data, **more):
    return dict(more, url=url, size=len(data), sha256=hashlib.sha256(data).hexdigest())


def _other(cid, runtime, **more):
    ref = _ref(cid + ".zip", cid.encode())
    return dict({"id": cid, "name": cid, "version": 3, "folder": cid + ".moy", "runtime": runtime,
                 "licence": _ref("l.md", b"l"), "assets": [dict(ref, name=cid + ".zip", files={})]},
                **more)


class Store:
    """release_store.Release over a dict."""
    tag = "firmware-beta"

    def __init__(self):
        self.files = {}

    def read(self, name):
        return self.files.get(name)

    def put(self, paths):
        for p in paths:
            self.files[Path(p).name] = Path(p).read_bytes()


@pytest.fixture
def signed(monkeypatch):
    monkeypatch.setattr(ota_sign, "sign_index", lambda data, key: _sign(data))
    monkeypatch.setattr(ci, "INDEX_KEYS", TEST_KEYS)


@pytest.fixture
def store(signed):
    s = Store()
    for ota in BOARDS:
        doc = web_pack.index_doc(ota, _other("web_console_a", "web", moybyte={"fits": "a" * 64}),
                                 official=[_other("moybyte.notes", "python")])
        s.files["carts-%s.json" % ota] = _sign(doc)
    return s


def _carts(root, version=7, chips=(), lua=b"-- home", unsigned=False):
    """A carts checkout whose beta.json lists `home`, or no beta.json for
    version None."""
    (root / "beta.json").unlink(missing_ok=True)
    if version is None:
        return root
    files = {"manifest.json": json.dumps({"title": "Home", "runtime": "lua", "main": "main.lua",
                                          "version": version}).encode(), "main.lua": lua}
    if not unsigned:
        files["main.luac"] = b"chunk of " + lua
    data = web_pack.io_zip("home.moy", files)
    for rel, body in (("carts/home/LICENSE.txt", b"MIT"), ("carts/home/cover.png", b"png"),
                      ("build/dist/home/home.moy.zip", data)):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(body)
    url = "https://os.moybyte.com/releases/carts/home-v%d/home.moy.zip" % version
    asset = _ref(url, data, name="home.moy.zip", mirror="releases/home-v%d/home.moy.zip" % version,
                 files={n: {"size": len(b), "sha256": hashlib.sha256(b).hexdigest()}
                        for n, b in files.items()})
    (root / "beta.json").write_text(json.dumps({"version": 1, "name": "Moybyte carts", "carts": [{
        "id": "home", "name": "Home", "version": version, "folder": "home.moy", "runtime": "lua",
        "chips": list(chips), "licence": _ref("carts/home/LICENSE.txt", b"MIT", spdx="MIT"),
        "cover": _ref("carts/home/cover.png", b"png", w=128, h=128), "source": SHELF + "#home",
        "release": url, "assets": [asset], "external": [], "build": {"commit": "0"}}]}))
    return root


def _run(carts, store, publish=True):
    return beta_shelf.run(str(carts), store, publish, "key", BOARDS, log=lambda _s: None)


def _ids(store, ota):
    return [c["id"] for c in json.loads(store.read("carts-%s.json" % ota))["carts"]]


def test_only_the_boards_that_run_it_list_it_and_the_rest_keeps_its_bytes(tmp_path, store):
    before = dict(store.files)
    assert "carts-deck.json" in _run(_carts(tmp_path), store, publish=False)
    assert store.files == before, "a dry run uploaded"
    _run(_carts(tmp_path), store)
    assert _ids(store, "deck") == ["moybyte.notes", "home", "web_console_a"] == _ids(store, "slab")
    assert store.files["carts-zero.json"] == before["carts-zero.json"]
    _run(_carts(tmp_path, chips=["esp32p4"]), store)
    assert store.files["carts-deck.json"] == before["carts-deck.json"], "another chip's"
    assert "home" in _ids(store, "slab")
    _run(_carts(tmp_path, None), store)
    assert {n: b for n, b in store.files.items() if n in before} == before


def test_what_it_refuses_leaves_the_release_as_it_was(tmp_path, store):
    before = dict(store.files)
    with pytest.raises(beta_shelf.ShelfError, match="no signed chunk of main.lua"):
        _run(_carts(tmp_path, unsigned=True), store)
    zipped = _carts(tmp_path) / "build/dist/home/home.moy.zip"
    zipped.write_bytes(b"other")
    with pytest.raises(beta_shelf.ShelfError, match="not the file beta.json names"):
        _run(tmp_path, store)
    with pytest.raises(beta_shelf.ShelfError, match="SIGNING_KEY"):
        beta_shelf.run(str(_carts(tmp_path)), store, True, None, BOARDS)
    assert store.files == before
    for bad in (ota_sign.index_unsigned(before["carts-slab.json"]),
                before["carts-slab.json"].replace(b"notes", b"nites")):
        store.files["carts-slab.json"] = bad
        with pytest.raises((beta_shelf.ShelfError, ci.InstallError)):
            _run(tmp_path, store)
        assert store.files["carts-deck.json"] == before["carts-deck.json"]


def test_the_next_publish_keeps_it(tmp_path, store):
    _run(_carts(tmp_path), store)
    doc = web_pack.index_doc("deck", _other("web_console_b", "web", moybyte={"fits": "b" * 64}),
                             store.read("carts-deck.json"), [_other("moybyte.notes", "python")])
    store.files["carts-deck.json"] = _sign(doc)
    assert _ids(store, "deck") == ["moybyte.notes", "home", "web_console_b", "web_console_a"]
    before = dict(store.files)
    _run(_carts(tmp_path), store)
    assert store.files == before, "the same entry written another way"
    assert set(web_pack.shelf_files(store.read("carts-deck.json"))) - {"l.md"} \
        >= {n for n in store.files if n.startswith("home-")}


def test_a_beta_console_gets_it_and_updates_from_the_open_shelf(tmp_path, store):
    root = tmp_path / "store" / "carts"
    root.mkdir(parents=True)

    def install(cart, routes):
        job = _install(cart, str(root), MemNet(routes), chip="esp32p4")
        assert job.error is None, job.error

    def state(cart):
        return ci.cart_state(cart, ci.plan(cart, "esp32p4", 2),
                             ci.load_record(str(root)).get("home.moy"), (root / "home.moy").exists())

    _run(_carts(tmp_path), store)
    own = BASE + "carts-slab.json"
    beta = [c for c in ci.parse_index(store.read("carts-slab.json"), own, own=own)
            if c["id"] == "home"][0]
    assert ci.is_reviewed(beta) and not ci.is_official(beta) and state(beta) == "get"
    install(beta, {BASE + n: b for n, b in store.files.items()})
    assert state(beta) == "installed"
    (root / "home.moy" / "pmem.bin").write_bytes(b"kept")

    def opened(version):
        _carts(tmp_path, version, lua=b"-- home" if version == 7 else b"-- 8")
        listed = json.loads((tmp_path / "beta.json").read_text())
        cart = ci.parse_index(_sign(json.dumps(listed).encode()), SHELF + "index.json")[0]
        return cart, {cart["assets"][0]["url"]: (tmp_path / "build/dist/home/home.moy.zip").read_bytes(),
                      SHELF + "carts/home/LICENSE.txt": b"MIT", SHELF + "carts/home/cover.png": b"png"}
    assert state(opened(7)[0]) == "installed", "the same cart on the open shelf"
    cart, routes = opened(8)
    assert state(cart) == "update"
    install(cart, routes)
    assert (root / "home.moy" / "main.lua").read_bytes() == b"-- 8"
    assert (root / "home.moy" / "pmem.bin").read_bytes() == b"kept"
    assert ci.load_record(str(root))["home.moy"]["index"] == SHELF + "index.json"
