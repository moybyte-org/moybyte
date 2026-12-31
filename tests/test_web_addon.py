"""The browser console add-on (runtime/carts/web_addon.py): a cart per page,
listed in the release's own signed index (tools/web_pack.py), installed like
any cart, served by the webhost from its folder (native/moy_net/moy_page.h).

What is pinned here: a console sees only the add-on that fits its image; a
firmware update installs the add-on its new image names before the reboot,
beside the old one, which stays until an image confirms itself, so a
rolled-back image still serves its own; the confirm takes the others off,
recording no removal; a Zero's step brings the one that fits by itself; the
pack never crosses the sync wire, never goes into a backup and is never
read as a cart's text."""

import json
import os
import shutil
import sys
from pathlib import Path

import pytest

from cart_store_fixtures import MemNet
from runtime import cart_index as ci, moy_carts, web_addon
from runtime import net_binding as nb

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import gen_web_blob  # noqa: E402
import web_pack  # noqa: E402

BASE = "http://mirror.invalid/firmware-beta/"


def _page(tmp_path, tag):
    """A pack of a page (its bytes differ by `tag`) and its digest."""
    data, want = gen_web_blob.pack_bytes([("index.html.gz", b"\x1f\x8b" + tag),
                                          ("worker.js.gz", b"\x1f\x8bw")])
    path = tmp_path / ("page-%s.pack" % tag.decode())
    path.write_bytes(data)
    return str(path), want.hex()


def _release(tmp_path, *tags):
    """The release folder for pages `tags`, oldest first, as the publisher
    leaves it: the carts and carts-tdeck.json over them all."""
    rel = tmp_path / "release"
    rel.mkdir(exist_ok=True)
    pages = [_page(tmp_path, t) for t in tags]
    for v, page in enumerate(pages, 1):
        web_pack.publish_addon(page, str(rel), "tdeck", v)
    routes = {BASE + n: (rel / n).read_bytes() for n in os.listdir(rel)}
    return pages, routes


class Inst:
    def __init__(self, root, net):
        self._root = root
        self._net = net
        self.held = 0
        self.rescans = []

    def net(self):
        return self._net

    def root(self):
        return self._root

    def op(self, fn):
        return fn()

    def chip(self):
        return None, None

    def hold(self):
        self.held += 1
        return True

    def release(self):
        self.held -= 1

    def rescan(self, folder=None):
        self.rescans.append(folder)

    def removed(self, folder):
        return web_addon.removal(self, folder)


@pytest.fixture
def board(monkeypatch):
    """`import moy_net` is the host's face, whose webhost names a page when a
    test says so."""
    monkeypatch.setitem(sys.modules, "moy_net", nb)
    yield
    nb._bake({})
    nb.page_at("")


def _names(digest, monkeypatch):
    nb._bake({"index.html.gz": b"\x1f\x8b"})            # the library up, a stamp
    import ctypes
    nb._lib().moy_page_name(ctypes.create_string_buffer(bytes.fromhex(digest), 32),
                            ctypes.create_string_buffer(bytes(32), 32))
    monkeypatch.setattr(ci, "page_want", lambda: digest)


def test_a_console_sees_only_the_add_on_that_fits_its_image(tmp_path, monkeypatch):
    pages, routes = _release(tmp_path, b"a", b"b")
    data = routes[BASE + "carts-tdeck.json"]
    monkeypatch.setattr(ci, "page_want", lambda: pages[0][1])
    got = ci.fitting(ci.parse_index(data, BASE + "carts-tdeck.json"))
    assert [c["id"] for c in got] == [web_pack.cart_id(pages[0][1])]
    monkeypatch.setattr(ci, "page_want", lambda: None)
    assert ci.fitting(ci.parse_index(data, BASE + "carts-tdeck.json")) == [], \
        "an image that names no page fits no add-on"


def test_the_add_on_runs_with_no_engine_of_this_console_s():
    assert ci.runs_on({"runtime": "web"}, ("lua",))
    assert not ci.runs_on({"runtime": "wasm"}, ("lua",))


def test_the_console_s_own_index_is_read_last(tmp_path, monkeypatch):
    root = str(tmp_path / "carts")
    os.makedirs(root)
    own = BASE + "carts-tdeck.json"
    assert ci.load_indexes(root, own) == list(ci.DEFAULT_INDEXES) + [own]
    assert ci.load_indexes(root) == list(ci.DEFAULT_INDEXES)


def test_a_zero_s_step_installs_the_add_on_that_fits_and_takes_the_old_one_away(
        tmp_path, monkeypatch, board):
    """A Zero's add-on fits the old image after its update: the step installs
    the one the new image fits through the ordinary install, takes the old
    one off, and the webhost serves the new one."""
    pages, routes = _release(tmp_path, b"old", b"new")
    root = str(tmp_path / "carts")
    os.makedirs(root)
    old = web_pack.cart_id(pages[0][1]) + ".moy"
    import zipfile
    with zipfile.ZipFile(tmp_path / "release" / (web_pack.CART_NAME % pages[0][1])) as z:
        z.extractall(root)
    assert os.listdir(root) == [old]
    _names(pages[1][1], monkeypatch)
    nb.page_at(root)
    assert nb.page_state() == web_addon.STATE_STALE
    inst = Inst(root, MemNet(routes))
    step = web_addon.AddonStep(inst, BASE + "carts-tdeck.json")
    assert step.start()
    n = 0
    while step.tick(1000):
        n += 1
        assert n < 1000
    assert step.error is None
    assert os.listdir(root) == [web_pack.cart_id(pages[1][1]) + ".moy"]
    assert nb.page_state() == 3 and nb.page_why() is None
    assert inst.held == 0 and inst.rescans == [None]
    assert not step.start(), "an add-on that fits wants nothing"


def _absent(tmp_path, monkeypatch, *tags):
    """A store with no add-on, its image naming the last of `tags`' pages."""
    pages, routes = _release(tmp_path, *tags)
    root = str(tmp_path / "carts")
    os.makedirs(root)
    _names(pages[-1][1], monkeypatch)
    nb.page_at(root)
    assert nb.page_state() == web_addon.STATE_ABSENT
    return pages, routes, root


def _run(step):
    n = 0
    while step.tick(1000):
        n += 1
        assert n < 1000


def test_a_zero_with_no_add_on_installs_the_one_that_fits(tmp_path, monkeypatch, board):
    """A Zero's step has `absent` (its page is its whole use): a store with
    none -- a wiped one, a board that never had it -- gets the one its image
    fits from its release."""
    pages, routes, root = _absent(tmp_path, monkeypatch, b"old", b"new")
    inst = Inst(root, MemNet(routes))
    step = web_addon.AddonStep(inst, BASE + "carts-tdeck.json", absent=True)
    assert step.start()
    _run(step)
    assert step.error is None
    assert os.listdir(root) == [web_pack.cart_id(pages[1][1]) + ".moy"]
    assert nb.page_state() == 3 and inst.held == 0
    assert not step.start(), "an add-on that fits wants nothing"


def test_a_step_without_absent_brings_no_first_add_on(tmp_path, monkeypatch, board):
    _pages, routes, root = _absent(tmp_path, monkeypatch, b"new")
    step = web_addon.AddonStep(Inst(root, MemNet(routes)), BASE + "carts-tdeck.json")
    assert not step.start() and os.listdir(root) == []


def test_a_removed_console_is_never_fetched_and_its_install_brings_it_back(
        tmp_path, monkeypatch, board):
    """A removal records the console (moy_seed.ADDON_LINE): the step never
    fetches it, whichever page's folder was removed, until an install drops
    the line (pkg.landed) or a Zero's page asks for it again (`restore`)."""
    pages, routes, root = _absent(tmp_path, monkeypatch, b"new")
    assert moy_carts.note_removed(root, web_pack.cart_id("ab" * 32) + ".moy")
    assert moy_carts.load_removed(root) == [moy_carts.ADDON_LINE]
    net = MemNet(routes)
    step = web_addon.AddonStep(Inst(root, net), BASE + "carts-tdeck.json", absent=True)
    assert step.removed() and not step.wanted()
    assert not step.start() and not step.start(retry=True)
    assert net.opened == [] and os.listdir(root) == []
    assert step.restore()
    _run(step)
    assert step.error is None and moy_carts.load_removed(root) == []
    assert os.listdir(root) == [web_pack.cart_id(pages[0][1]) + ".moy"]


def test_a_failure_backs_off_doubling_to_its_ceiling(tmp_path, monkeypatch, board):
    _pages, _routes, root = _absent(tmp_path, monkeypatch, b"new")
    clock = [0]
    monkeypatch.setattr(web_addon, "_now", lambda: clock[0])
    step = web_addon.AddonStep(Inst(root, MemNet({})), BASE + "carts-tdeck.json",
                               absent=True)
    waits = []
    for _ in range(9):
        assert step.start(retry=True)
        _run(step)
        assert step.error
        waits.append(step._wait)
        clock[0] += step._wait - 1
        assert not step.start(retry=True), "a failure waits its back-off out"
        clock[0] += 1
    assert waits[:3] == [web_addon.RETRY_MS, 2 * web_addon.RETRY_MS, 4 * web_addon.RETRY_MS]
    assert waits[-1] == web_addon.RETRY_MAX_MS
    assert step.start(), "the owner's choice does not wait"
    step.stop()


class _Stuck:
    """A document in flight whose step breaks without letting its request
    go: what holds the http worker's radio ("http") until it is closed."""

    def __init__(self):
        self.closed = 0

    def step(self):
        raise RuntimeError("the worker's request broke")

    def close(self):
        self.closed += 1


def test_a_step_that_fails_lets_its_request_go(tmp_path, monkeypatch, board):
    """Every end of the step closes what it fetched with (#354: a failed
    update left `wifi_held ["http", "update"]` until the next reset)."""
    _pages, routes, root = _absent(tmp_path, monkeypatch, b"new")
    inst = Inst(root, MemNet(routes))
    step = web_addon.AddonStep(inst, BASE + "carts-tdeck.json", absent=True)
    assert step.start() and inst.held == 1
    stuck = step._fetch = _Stuck()
    step.phase = "index"
    assert step.tick(1000) is False
    assert step.error and stuck.closed == 1 and step._fetch is None
    assert inst.held == 0


def test_a_release_with_no_add_on_for_the_image_is_not_asked_again_by_the_loop(
        tmp_path, monkeypatch, board):
    """An image its release publishes no add-on for (a build of this tree)
    is told so once; the serving loop's retries fetch the index no more, and
    a start that is no retry (the owner's choice) still asks."""
    pages, routes = _release(tmp_path, b"old")
    root = str(tmp_path / "carts")
    os.makedirs(root)
    _names(_page(tmp_path, b"unpublished")[1], monkeypatch)
    nb.page_at(root)
    net = MemNet(routes)
    step = web_addon.AddonStep(Inst(root, net), BASE + "carts-tdeck.json", absent=True)
    assert step.start()
    while step.tick(1000):
        pass
    assert step.error == "no browser console for this firmware"
    monkeypatch.setattr(web_addon, "RETRY_MS", 0)
    assert not step.start(retry=True)
    assert len(net.opened) == 1
    assert step.start()
    step.stop()


def test_a_failed_attempt_waits_before_a_browser_s_retry(tmp_path, monkeypatch, board):
    pages, routes = _release(tmp_path, b"old", b"new")
    root = str(tmp_path / "carts")
    os.makedirs(os.path.join(root, web_pack.cart_id(pages[0][1]) + ".moy"))
    _names(pages[1][1], monkeypatch)
    nb.page_at(root)
    inst = Inst(root, MemNet({}))
    step = web_addon.AddonStep(inst, BASE + "carts-tdeck.json")
    assert step.start()
    while step.tick(1000):
        pass
    assert step.error and inst.held == 0
    assert not step.start(retry=True), "a browser asking again waits RETRY_MS"
    assert step.start(), "the owner's choice does not"
    step.stop()


def test_the_pack_never_travels_and_is_never_backed_up():
    """One rule, the store's: the sync wire's pull and the backup archive
    both skip by it, and the pack is fetched again by its digest."""
    from runtime import moy_store
    for history in (False, True):
        assert moy_store.skip(web_pack.PACK_FILE, history)
        assert not moy_store.skip("manifest.json", history)


def test_the_pull_carries_the_add_on_s_manifest_and_not_its_pack(tmp_path, board):
    pages, _ = _release(tmp_path, b"a")
    root = tmp_path / "carts"
    import zipfile
    with zipfile.ZipFile(tmp_path / "release" / (web_pack.CART_NAME % pages[0][1])) as z:
        z.extractall(root)
    from test_moy_webhost import _pull
    pulled = _pull(root)
    folder = web_pack.cart_id(pages[0][1]) + ".moy"
    assert folder + "/manifest.json" in pulled
    assert folder + "/" + web_pack.PACK_FILE not in pulled


def test_opening_the_add_on_never_reads_its_pack(tmp_path):
    """Its main is the pack: bytes the webhost serves a piece at a time,
    which a whole load would read into RAM and refuse as text."""
    folder = tmp_path / "carts" / "web_console_0123456789ab.moy"
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(
        '{"format": "moy-1", "title": "Browser console", "runtime": "web", '
        '"main": "moybyte_web.pack", "moybyte": {"type": "web", "fits": "00"}}')
    (folder / "moybyte_web.pack").write_bytes(b"\xff\xfe" * 300000)
    cart = moy_carts.load(str(folder))
    assert cart is not None and cart["src"] == ""
    assert [e["path"] for e in moy_carts.catalogue(str(tmp_path / "carts"))] \
        == [str(folder)]


def _shelved(tmp_path, monkeypatch, fit, *tags):
    """A store holding the add-ons of pages `tags`, its image naming the
    `fit`-th's (None: another page's): the pages, the routes, the root."""
    import zipfile
    pages, routes = _release(tmp_path, *(tags + (b"other",)))
    root = str(tmp_path / "carts")
    os.makedirs(root)
    for _path, digest in pages[:len(tags)]:
        with zipfile.ZipFile(tmp_path / "release" / (web_pack.CART_NAME % digest)) as z:
            z.extractall(root)
    _names(pages[-1 if fit is None else fit][1], monkeypatch)
    nb.page_at(root)
    return pages, routes, root


def _folder(page):
    return web_pack.cart_id(page[1]) + ".moy"


def _zero_host():
    sys.path.insert(0, str(ROOT / "device"))
    try:
        import zero_host
    finally:
        sys.path.pop(0)
    return zero_host


def test_the_confirm_takes_the_add_ons_that_do_not_fit_off_and_records_no_removal(
        tmp_path, monkeypatch, board):
    """The one that fits is there already (the website's install, a cable
    push, the move to a card) beside add-ons of earlier builds: until the
    image confirms itself they stay (an image rolled back serves its own);
    the confirm's tidy takes them off, once a boot, without the removal
    record that would stop the board fetching its console."""
    pages, routes, root = _shelved(tmp_path, monkeypatch, 2, b"a", b"b", b"c")
    assert nb.page_state() == web_addon.STATE_READY
    net = MemNet(routes)
    inst = Inst(root, net)
    step = web_addon.AddonStep(inst, BASE + "carts-tdeck.json", absent=True)
    assert not step.start(), "an add-on that fits wants nothing"
    assert len(os.listdir(root)) == 3, "before the confirm every one stays"
    assert step.tidy()
    _run(step)
    assert step.error is None and step.phase is None and inst.held == 0
    assert os.listdir(root) == [_folder(pages[2])]
    assert sorted(inst.rescans) == sorted(_folder(p) for p in pages[:2])
    assert moy_carts.load_removed(root) == [] and not moy_carts.addon_removed(root)
    assert net.opened == [] and nb.page_state() == web_addon.STATE_READY
    assert not step.tidy(), "once a boot"


def test_a_console_s_tidy_reads_its_shelf_and_lists_nothing(tmp_path, monkeypatch, board):
    """A console keeps the shelf its boot scanned (the server's `carts()`):
    the tidy finds the add-ons there, so a warm boot lists no folder."""
    pages, _routes, root = _shelved(tmp_path, monkeypatch, 1, b"a", b"b")
    shelf = moy_carts.catalogue(root)

    class Shelf(Inst):
        def carts(self):
            return shelf

    def listed(*_a):
        raise AssertionError("listed the carts folder")
    monkeypatch.setattr(web_addon, "installed", listed)
    step = web_addon.AddonStep(Shelf(root, MemNet({})), BASE + "carts-tdeck.json",
                               absent=True)
    assert step.tidy()
    _run(step)
    assert os.listdir(root) == [_folder(pages[1])]
    shelf = [c for c in shelf if not c["path"].endswith(_folder(pages[0]))]
    step = web_addon.AddonStep(Shelf(root, MemNet({})), BASE + "carts-tdeck.json")
    assert not step.tidy(), "a warm boot: nothing to take"


def test_a_store_without_the_one_that_fits_is_left_to_the_install(
        tmp_path, monkeypatch, board):
    """No add-on fits (an update's first boot): the tidy takes nothing, so
    an install that fails leaves the old console's add-on where it was."""
    _pages, _routes, root = _shelved(tmp_path, monkeypatch, None, b"a", b"b")
    assert nb.page_state() == web_addon.STATE_STALE
    before = sorted(os.listdir(root))
    step = web_addon.AddonStep(Inst(root, MemNet({})), BASE + "carts-tdeck.json",
                               absent=True)
    assert not step.tidy() and step.phase is None
    assert sorted(os.listdir(root)) == before


def test_a_zero_s_first_turn_after_the_confirm_tidies(tmp_path, monkeypatch, board):
    zero_host = _zero_host()
    pages, routes, root = _shelved(tmp_path, monkeypatch, 0, b"a", b"b")
    net = MemNet(routes)
    step = web_addon.AddonStep(Inst(root, net), BASE + "carts-tdeck.json", absent=True)
    assert zero_host.tend_addon(step, None)
    while zero_host.tend_addon(step, None):
        pass
    assert os.listdir(root) == [_folder(pages[0])] and net.opened == []
    assert moy_carts.load_removed(root) == []


def test_a_zero_s_root_undoes_a_removal_when_its_link_is_followed(
        tmp_path, monkeypatch, board):
    """A Zero has no face but its page, so where its owner removed the
    console the root says so and links the way back (device/zero_host.
    way_back over moy_page_say); the link followed restores the record and
    the next turn installs the console. Unfollowed, a removal holds."""
    zero_host = _zero_host()
    monkeypatch.setattr(zero_host, "_PAGE", [None, nb.page_asked()])
    pages, routes, root = _absent(tmp_path, monkeypatch, b"new")
    moy_carts.note_removed(root, web_pack.cart_id(pages[0][1]) + ".moy")
    net = MemNet(routes)
    step = web_addon.AddonStep(Inst(root, net), BASE + "carts-tdeck.json", absent=True)
    try:
        assert not zero_host.tend_addon(step, None)
        assert nb.page_why() == zero_host.PAGE_REMOVED and net.opened == []
        assert not zero_host.tend_addon(step, None), "a removal holds"
        nb.page_at(root)
        nb.page_state()
        nb._lib().moy_page_ask()               # the root's link, followed
        assert zero_host.tend_addon(step, None)
        while zero_host.tend_addon(step, None):
            pass
        assert step.error is None and moy_carts.load_removed(root) == []
        assert nb.page_state() == 3
    finally:
        nb.page_say("", 0)


class Sized(Inst):
    """A store with `room` bytes free in blocks of 512."""

    def __init__(self, root, net, room):
        Inst.__init__(self, root, net)
        self.room = room

    def free(self):
        return self.room, 512


def test_a_store_with_no_room_for_the_add_on_is_not_asked_again(tmp_path, monkeypatch, board):
    """An add-on larger than the store's free space is found out once, the
    index fetched and the radio let go, and the store records it. The next
    boot's step starts nothing, holds no radio and fetches nothing; the
    screen says what it needs; and the free space reaching the record (a
    card mounted, carts deleted) lets a start install it."""
    pages, routes, root = _absent(tmp_path, monkeypatch, b"new")
    clock = [0]
    monkeypatch.setattr(web_addon, "_now", lambda: clock[0])
    index = BASE + "carts-tdeck.json"
    net = MemNet(routes)
    inst = Sized(root, net, room=1024)
    step = web_addon.AddonStep(inst, index, absent=True)
    assert step.short() is None, "nothing is known before an attempt"
    assert step.start()
    _run(step)
    assert step.error is None and inst.held == 0
    assert os.listdir(root) == [] and step.short() is not None
    need, free = step.short()
    assert free == 1024 and need > free
    assert "needs" in step.short_text() and "card" in step.short_text()
    assert not step.start(retry=True)
    asked = list(net.opened)
    assert inst.held == 0

    boot = web_addon.AddonStep(Sized(root, net, room=1024), index, absent=True)
    assert boot.wanted() and boot.short() == (need, 1024)
    assert not boot.start() and boot.phase is None
    assert boot.inst.held == 0 and net.opened == asked, "a boot fetches nothing"

    boot.inst.room = need - 1       # still short by a byte
    clock[0] += web_addon.ROOM_RECHECK_MS
    assert boot.short() == (need, need - 1)
    boot.inst.room = need           # the room is there
    assert boot.start(), "a start that is no retry looks at the room again"
    _run(boot)
    assert boot.error is None and boot.short() is None
    assert os.listdir(root) == [web_pack.cart_id(pages[0][1]) + ".moy"]
    assert nb.page_state() == web_addon.STATE_READY


def test_a_console_keeps_its_reserve_free_beside_the_add_on(tmp_path, monkeypatch, board):
    """A console's step (CONSOLE_RESERVE) brings the add-on only where the
    store keeps the reserve free beside it: an add-on that fits the free
    space but would eat into the reserve is recorded as short, with the
    reserve in what it needs and in what the screen says, and the free space
    reaching that installs it. The console's wiring passes the reserve."""
    pages, routes, root = _absent(tmp_path, monkeypatch, b"new")
    index = BASE + "carts-tdeck.json"
    net = MemNet(routes)
    reserve = web_addon.CONSOLE_RESERVE
    roomy = Sized(root, net, room=1 << 20)
    plain = web_addon.AddonStep(roomy, index, absent=True)
    assert plain.start()
    _run(plain)
    assert plain.short() is None, "with no reserve the add-on fits"
    for f in os.listdir(root):
        shutil.rmtree(os.path.join(root, f))
    nb.page_at(root)
    step = web_addon.AddonStep(Sized(root, net, room=reserve), index, absent=True,
                               reserve=reserve)
    assert step.start()
    _run(step)
    assert step.error is None and os.listdir(root) == []
    need, free = step.short()
    assert free == reserve and reserve < need < reserve + (1 << 20)
    assert ci.size_text(reserve) in step.short_text()
    step.inst.room = need
    assert step.start()
    _run(step)
    assert step.short() is None
    assert os.listdir(root) == [web_pack.cart_id(pages[0][1]) + ".moy"]
    src = open(os.path.join(ROOT, "device", "wire_links.py")).read()
    assert "reserve=web_addon.CONSOLE_RESERVE" in src


class _FullInstall:
    """An install that runs out of store part way: what a store whose free
    count said the add-on fits answers once its blocks are gone."""

    def __init__(self, cart, *_a, **_k):
        self.cart = cart
        self.done = self.total = 0
        self.path = None
        self.finished = False
        self.error = None

    def step(self, _budget=None):
        self.finished = True
        self.error = ci.FULL
        return False

    def cancel(self):
        return True


def test_an_install_that_fills_the_store_gives_the_add_on_up(tmp_path, monkeypatch, board):
    """The store's free count says the add-on fits and its install runs out
    of room part way (the CoreS3): the step lets the radio go at once, asks
    for nothing again, not a minute later, and the screen says
    why. A store too full for the record keeps it for the boot; the next
    boot's attempt records it, and the one after starts nothing; the free
    space growing past what was free lets it install."""
    pages, routes, root = _absent(tmp_path, monkeypatch, b"new")
    clock = [0]
    monkeypatch.setattr(web_addon, "_now", lambda: clock[0])
    index = BASE + "carts-tdeck.json"
    net = MemNet(routes)
    real = ci.Install
    monkeypatch.setattr(ci, "Install", _FullInstall)

    stamp = web_addon.save_room_stamp

    def unwritable(*_a):
        raise OSError(28, "ENOSPC")
    monkeypatch.setattr(web_addon, "save_room_stamp", unwritable)
    inst = Sized(root, net, room=50 << 20)
    step = web_addon.AddonStep(inst, index, absent=True)
    assert step.start()
    _run(step)
    assert step.phase is None and inst.held == 0
    need, free = step.short()
    assert free == 50 << 20 and need > free
    assert "needs" in step.short_text()
    assert not os.path.exists(os.path.join(str(tmp_path), web_addon.ROOM_STAMP))
    asked = list(net.opened)
    clock[0] += web_addon.RETRY_MAX_MS
    assert not step.start(retry=True)
    assert not step.start(), "a start that is no retry looks at the room again: still short"
    assert net.opened == asked and inst.held == 0

    monkeypatch.setattr(web_addon, "save_room_stamp", stamp)    # room for the record now
    boot = web_addon.AddonStep(Sized(root, net, room=50 << 20), index, absent=True)
    assert boot.start(), "a boot whose store kept no record tries once"
    _run(boot)
    assert boot.short() is not None and boot.inst.held == 0
    asked = list(net.opened)
    again = web_addon.AddonStep(Sized(root, net, room=50 << 20), index, absent=True)
    assert not again.start() and net.opened == asked

    monkeypatch.setattr(ci, "Install", real)
    again.inst.room = again.short()[0]     # a card mounted, carts deleted
    assert again.start()
    _run(again)
    assert again.error is None and again.short() is None
    assert os.listdir(root) == [web_pack.cart_id(pages[0][1]) + ".moy"]


def test_an_online_console_s_own_copy_is_its_owner_s_choice(tmp_path, monkeypatch, board):
    """"Works offline" (device/zero_offline.py over the step, the owner's call
    2026-11-26): off by default, so an online console takes every add-on off
    its store at the confirm; on, it fetches the one its image fits through
    the release's signed index and serves its own pack; off again, the
    folder goes and the loader is online again. A store that cannot hold it
    is refused with the sizes, and the choice is a file of the store, so it
    outlives an update."""
    zh = _zero_host()
    sys.path.insert(0, str(ROOT / "device"))
    try:
        import zero_offline as zo
    finally:
        sys.path.pop(0)
    pages, routes, root = _shelved(tmp_path, monkeypatch, 0, b"a")
    monkeypatch.setattr(zo, "FILE", str(tmp_path / "console_offline"))
    monkeypatch.setattr(zh, "console_online", lambda: True)
    inst = Inst(root, MemNet(routes))
    step = web_addon.AddonStep(inst, BASE + "carts-tdeck.json", absent=True)
    step.keep = step.absent = zo.chosen()
    off = zo.Offline(step, root)
    monkeypatch.setattr(off, "_needs", lambda: 2 << 20)
    assert not step.keep and step.tidy(), "off: the confirm takes the copy off"
    _run(step)
    assert os.listdir(root) == [] and nb.page_state() == web_addon.STATE_ABSENT
    assert not moy_carts.addon_removed(root), "and records no removal"
    monkeypatch.setattr(zh, "_free_bytes", lambda _r: zh.SEED_RESERVE + (1 << 20))
    ok, why = off.choose(True)
    assert not ok and why == "It needs 2.1 MB and this board has 1.0 MB free."
    assert not zo.chosen()
    monkeypatch.setattr(zh, "_free_bytes", lambda _r: zh.SEED_RESERVE + (8 << 20))
    ok, _why = off.choose(True)
    assert ok and zo.chosen() and step.busy()
    _run(step)
    assert step.error is None and os.listdir(root) == [_folder(pages[0])]
    assert nb.page_state() == web_addon.STATE_READY
    st = off.state()
    assert st["on"] and st["installed"] and st["needs"] == 2 << 20 and not st["busy"]
    ok, _why = off.choose(False)
    assert ok and not zo.chosen()
    _run(step)
    assert os.listdir(root) == [] and nb.page_state() == web_addon.STATE_ABSENT
    assert not off.state()["installed"]
    assert not step.start(), "off: nothing is fetched"


def _own_copy(tmp_path, monkeypatch, step, nets):
    """A console's `ws` and its OwnCopy over `step`: `nets` the networks it
    knows, its scheduler's wakes in `ws.wakes`."""
    import types
    sys.path.insert(0, str(ROOT / "device"))
    try:
        import console_webhost as cw
    finally:
        sys.path.pop(0)
    import scheduler
    os.makedirs(tmp_path / "system", exist_ok=True)
    monkeypatch.setattr(cw, "_system_dir", lambda _ws: str(tmp_path / "system"))
    monkeypatch.setattr(nb, "page_online", lambda: True)
    wakes = {}
    monkeypatch.setattr(scheduler.SCHED, "plain_every",
                        lambda ms, fn: wakes.setdefault(len(wakes) + 1, fn) and len(wakes))
    monkeypatch.setattr(scheduler.SCHED, "plain_cancel", lambda w: wakes.pop(w, None))
    step.inst.free = lambda: (64 << 20, 4096)
    ws = types.SimpleNamespace(
        addon=step, carts_root=step.inst.root(), wakes=wakes, mark_dirty=lambda: None,
        wifi=types.SimpleNamespace(_root="r", _store=types.SimpleNamespace(
            load_wifi=lambda _r: nets)))
    copy = cw.own_copy(ws)
    monkeypatch.setattr(copy, "_needs", lambda: 2 << 20)
    return ws, copy


def _turned(ws):
    while ws.wakes:
        for fn in list(ws.wakes.values()):
            fn()


@pytest.mark.parametrize("fit", [0, None])
def test_a_console_s_old_copy_goes_by_its_owner_s_word_alone(tmp_path, monkeypatch, board, fit):
    """A console whose older firmware kept a copy in its store, its console
    now online: the confirm's tidy takes nothing but a copy the image does
    not fit while one it fits is there, the board says the copy asks, and
    Remove takes it. With no Wi-Fi network known it neither asks nor goes."""
    _pages, routes, root = _shelved(tmp_path, monkeypatch, fit, b"a")
    step = web_addon.AddonStep(Inst(root, MemNet(routes)), BASE + "carts-tdeck.json", absent=True)
    nets = []
    ws, copy = _own_copy(tmp_path, monkeypatch, step, nets)
    held = os.listdir(root)
    assert not step.keep and not step.tidy() and not step.start()
    assert not copy.state()["asks"]
    ok, why = copy.choose(False)
    assert not ok and "no Wi-Fi network" in why and os.listdir(root) == held
    nets.append({"ssid": "x"})
    assert copy.state()["asks"] and not copy.state()["on"]
    assert copy.choose(False)[0] and copy.word() != "..."
    _turned(ws)
    assert os.listdir(root) == [] and not copy.state()["asks"]
    assert nb.page_state() == web_addon.STATE_ABSENT and not moy_carts.addon_removed(root)
    assert copy.word() == "Install (2.1 MB)"


def test_the_row_reads_the_store_as_settings_opens_and_while_the_copy_is_made(
        tmp_path, monkeypatch, board):
    """Open Settings standing still reads nothing: the row's word is asked for
    every second, and a console reads its card for it only where it can have
    changed."""
    import console_webhost as cw
    _pages, routes, root = _shelved(tmp_path, monkeypatch, None, b"a")
    step = web_addon.AddonStep(Inst(root, MemNet(routes)), BASE + "carts-tdeck.json", absent=True)
    ws, copy = _own_copy(tmp_path, monkeypatch, step, [{"ssid": "x"}])
    now, reads, state = [0], [], copy.state
    monkeypatch.setattr(cw, "_ticks_ms", lambda: now[0])
    monkeypatch.setattr(copy, "state", lambda: reads.append(now[0]) or state())

    def seconds(n):
        for _ in range(n):
            now[0] += 1000
            copy.word()
        got, reads[:] = len(reads), []
        return got

    assert seconds(5) == 1
    copy.look()
    assert seconds(5) == 1
    assert copy.choose(True)[0] and step.busy()
    assert seconds(3) == 3
    _turned(ws)
    seconds(1)
    assert not step.busy() and seconds(5) == 0


def test_not_now_holds_until_the_console_names_another_page(tmp_path, monkeypatch, board):
    """The answer is the console's, not a browser's: kept over a restart,
    the copy left whole and Works offline free to take it; an image with
    another page asks again."""
    _pages, routes, root = _shelved(tmp_path, monkeypatch, 0, b"a")
    held = os.listdir(root)

    def started():
        step = web_addon.AddonStep(Inst(root, MemNet(routes)), BASE + "carts-tdeck.json",
                                   absent=True)
        return _own_copy(tmp_path, monkeypatch, step, [{"ssid": "x"}])
    ws, copy = started()
    assert copy.state()["asks"]
    shelf = web_addon.OfficialCarts(ws.addon.inst, lambda: None, offline=copy)
    assert shelf.request("offline", doc={"later": True})[0]
    for _ws, copy in ((ws, copy), started()):
        st = copy.state()
        assert not st["asks"] and not st["on"] and os.listdir(root) == held
        assert copy.word().startswith("Keep ")
    _names("ab" * 32, monkeypatch)
    ws, copy = started()
    assert copy.state()["asks"]
    assert copy.later()[0] and not copy.state()["asks"]
    assert copy.choose(False)[0]
    _turned(ws)
    assert os.listdir(root) == []


def test_works_offline_on_a_console_installs_and_keeps_its_copy(tmp_path, monkeypatch, board):
    """The row of the console's own Settings: pressed, the add-on its image
    fits is fetched with nothing else the console serves turning the step;
    kept over a restart; one another image fits is asked for again."""
    pages, routes, root = _shelved(tmp_path, monkeypatch, 0)
    step = web_addon.AddonStep(Inst(root, MemNet(routes)), BASE + "carts-tdeck.json", absent=True)
    ws, copy = _own_copy(tmp_path, monkeypatch, step, [])
    assert copy.word() == "Install (2.1 MB)" and not step.start()
    assert copy.press() and copy.word() == "Installing"
    _turned(ws)
    assert step.error is None and os.listdir(root) == [_folder(pages[0])]
    assert copy.word() == "Remove" and not copy.state()["asks"]
    again = web_addon.AddonStep(Inst(root, MemNet(routes)), BASE + "carts-tdeck.json", absent=True)
    _ws, copy = _own_copy(tmp_path, monkeypatch, again, [])
    assert again.keep and copy.state()["on"]
    _names("ab" * 32, monkeypatch)             # a cable flash: another page
    nb.page_at(root)
    st = copy.state()
    assert not st["on"] and not st["asks"]
    copy._st = None
    assert copy.word() == "Install (2.1 MB)" and os.listdir(root) == [_folder(pages[0])]


def test_works_offline_fits_a_console_s_store_with_no_card(tmp_path, monkeypatch, board):
    """What comes unasked leaves CONSOLE_RESERVE free, which a store of a few MB
    never has; the copy its owner asks for leaves CHOSEN_RESERVE. Less room
    is refused with both sizes, and nothing is kept."""
    pages, routes, root = _shelved(tmp_path, monkeypatch, 0)
    step = web_addon.AddonStep(Inst(root, MemNet(routes)), BASE + "carts-tdeck.json", absent=True,
                               reserve=web_addon.CONSOLE_RESERVE)
    ws, copy = _own_copy(tmp_path, monkeypatch, step, [{"ssid": "x"}])
    room = [(2 << 20) + web_addon.CHOSEN_RESERVE - 4096]
    step.inst.free = lambda: (room[0], 4096)
    ok, why = copy.choose(True)
    assert not ok and why == "It needs 2.1 MB and this board has 2.1 MB free."
    assert not copy.chosen() and step.reserve == web_addon.CONSOLE_RESERVE
    assert copy.state()["leaves"] is None and not copy.why()
    room[0] += 4096
    copy._st = None
    assert copy.word() == "Install (2.1 MB)"
    assert copy.why() == "The console's copy leaves %d KB for carts and saves." % (
        web_addon.CHOSEN_RESERVE // 1000)
    assert copy.press() and not copy.why()
    _turned(ws)
    assert step.error is None and os.listdir(root) == [_folder(pages[0])]
    again = web_addon.AddonStep(Inst(root, MemNet(routes)), BASE + "carts-tdeck.json", absent=True,
                                reserve=web_addon.CONSOLE_RESERVE)
    ws, copy = _own_copy(tmp_path, monkeypatch, again, [{"ssid": "x"}])
    assert again.reserve == web_addon.CHOSEN_RESERVE, "an update brings the chosen one's next"
    assert copy.choose(False)[0] and again.reserve == web_addon.CONSOLE_RESERVE


# -- the update brings the add-on (owner, 2026-12-12) --------------------------

class _Updater:
    """The slice of moy_ota.OtaUpdater the update screen's download reads:
    the image streams nothing here, and `began` is what the store held when
    its download began."""

    def __init__(self, root, staged=0):
        self.root = root
        self.staged = staged
        self.began = None
        self.error = None
        self.dl_done = self.dl_total = 0

    def store_bytes(self, _manifest):
        return self.staged

    def offer_index(self):
        return BASE + "carts-tdeck.json"

    def begin_download(self, _manifest):
        self.began = sorted(os.listdir(self.root))

    def download_step(self):
        return False

    def download_finish(self):
        return "<slot>"

    def cancel(self):
        pass

    def download_cancel(self):
        pass


def _offer(tmp_path, monkeypatch, make=Inst, staged=0, served=True):
    """A console whose image names page `old` and whose store holds its
    add-on, its update screen at the offer of an image naming page `new`
    (the release publishes both; with `served` False its mirror serves
    nothing): the workstation, the pages, the root."""
    from runtime import host_app
    tmp_path.mkdir(exist_ok=True)
    pages, routes, root = _shelved(tmp_path, monkeypatch, 0, b"old")
    ws = host_app.build_workstation(str(tmp_path / "ws"))
    ws.updater = _Updater(root, staged)
    inst = make(root, MemNet(routes if served else {}))
    ws.addon = web_addon.AddonStep(inst, BASE + "carts-tdeck.json", absent=True)
    ui = ws.update_ui
    ui._online_manifest = {"version": 2, "url": BASE + "firmware.bin", "size": 9,
                           "addon": web_pack.CART_NAME % pages[1][1]}
    ui._upd_phase = "confirm_online"
    return ws, pages, root


def _download(ws):
    ui = ws.update_ui
    ui._start_download()
    n = 0
    while ui._upd_phase == "downloading":
        ui._pump_update(0)
        n += 1
        assert n < 1000
    return ui._upd_phase


def test_an_update_installs_the_add_on_its_image_names_before_the_reboot(
        tmp_path, monkeypatch, board):
    """The update screen's download installs the add-on of the page the new
    image names (the manifest's `addon`) from the release's index, beside the
    one this image serves, before the image itself downloads: the board's
    first boot on the new image serves its page."""
    ws, pages, root = _offer(tmp_path, monkeypatch)
    assert web_addon.page_named(ws.update_ui._online_manifest) == pages[1][1]
    assert _download(ws) == "confirm"
    both = sorted([_folder(pages[0]), _folder(pages[1])])
    assert ws.updater.began == both, "the add-on landed before the image began"
    assert sorted(os.listdir(root)) == both
    assert nb.page_state() == web_addon.STATE_READY, "this image still serves its own"
    _names(pages[1][1], monkeypatch)            # the reboot: the new image names its page
    nb.page_at(root)
    assert nb.page_state() == web_addon.STATE_READY and nb.page_why() is None


def _reader_of(tag):
    """web_addon as the release `tag` shipped it."""
    import subprocess
    import types
    got = subprocess.run(["git", "show", tag + ":runtime/carts/web_addon.py"], cwd=str(ROOT),
                         capture_output=True, text=True)
    if got.returncode:
        pytest.skip("this checkout has no " + tag)
    mod = types.ModuleType("web_addon_" + tag)
    exec(compile(got.stdout, tag + "/web_addon.py", "exec"), mod.__dict__)
    return mod


def test_a_manifest_names_the_add_on_where_v0_26_does_not_look(tmp_path, monkeypatch, board):
    """v0.26 restarts in its first verified https read of a start, which on
    an update is the add-on its manifest's `cart` names: what is published
    names it as `addon`, so that version goes straight to the image. The
    console of today reads both, a manifest published before it too."""
    import gen_ota_manifest
    pages, routes, root = _shelved(tmp_path, monkeypatch, 0, b"old")
    want = pages[1][1]
    image = tmp_path / "app.bin"
    image.write_bytes(b"image")
    new = gen_ota_manifest.build_manifest(str(image), BASE + "firmware.bin", 30, board="tdeck",
                                          addon={"cart": web_pack.CART_NAME % want})
    before = dict(new, cart=new["addon"])
    del before["addon"]
    v026 = _reader_of("v0.26")
    for reader, manifest, brings in ((v026, before, True), (v026, new, False),
                                     (web_addon, before, True), (web_addon, new, True)):
        step = reader.AddonStep(Inst(root, MemNet(routes)), BASE + "carts-tdeck.json")
        assert bool(step.fetch(manifest, 0, BASE + "carts-tdeck.json")) is brings
        assert reader.page_named(manifest) == (want if brings else None)
        assert step.error is None
        step.stop()


def test_a_rolled_back_image_keeps_its_own_add_on(tmp_path, monkeypatch, board):
    """Both add-ons stay until an image confirms itself; the confirm's tidy
    then keeps the one that image serves: the old one where the bootloader
    rolled the update back, the new one where the new image confirmed."""
    import shutil
    ws, pages, root = _offer(tmp_path, monkeypatch)
    assert _download(ws) == "confirm"
    confirmed = str(tmp_path / "confirmed")
    shutil.copytree(root, confirmed)
    for image, store in ((pages[0], root), (pages[1], confirmed)):
        _names(image[1], monkeypatch)
        nb.page_at(store)
        step = web_addon.AddonStep(Inst(store, MemNet({})), BASE + "carts-tdeck.json",
                                   absent=True)
        assert step.tidy()
        _run(step)
        assert os.listdir(store) == [_folder(image)]
        assert nb.page_state() == web_addon.STATE_READY
        assert not moy_carts.addon_removed(store)


def test_an_update_with_no_room_for_the_add_on_says_so(tmp_path, monkeypatch, board):
    """No room for the add-on is no failure: the image goes on alone, and
    the screen that asks for the restart says what it leaves out."""
    said = "No room for the browser console"
    ws, _pages, _root = _offer(tmp_path / "full", monkeypatch, lambda r, n: Sized(r, n, room=1))
    assert _download(ws) == "confirm" and ws.updater.began is not None
    ws.updater.slot = lambda: "ota_0"
    ws.updater.version_label = lambda: "0.25"
    assert said in str(ws.update_ui._screen())
    ws, _pages, _root = _offer(tmp_path / "roomy", monkeypatch)
    ws.updater.slot = lambda: "ota_0"
    ws.updater.version_label = lambda: "0.25"
    assert _download(ws) == "confirm" and said not in str(ws.update_ui._screen())


def test_an_add_on_that_fails_fails_the_update(tmp_path, monkeypatch, board):
    """The add-on's failure is the update's, with its reason, and no image
    is begun; an image with no room in the store beside the add-on fails
    the same way before anything is written; a removed console's update
    brings none."""
    ws, pages, root = _offer(tmp_path / "a", monkeypatch, served=False)
    assert _download(ws) == "error"
    assert ws.update_ui._upd_msg.startswith("browser console: ")
    assert ws.updater.began is None and os.listdir(root) == [_folder(pages[0])]

    def sized(r, net):
        return Sized(r, net, room=1 << 20)
    ws, pages, root = _offer(tmp_path / "b", monkeypatch, sized, staged=2 << 20)
    assert _download(ws) == "error" and "Not enough room" in ws.update_ui._upd_msg
    assert ws.updater.began is None and os.listdir(root) == [_folder(pages[0])]

    ws, pages, root = _offer(tmp_path / "c", monkeypatch)
    moy_carts.note_removed(root, _folder(pages[1]))
    assert _download(ws) == "confirm" and ws.updater.began == [_folder(pages[0])]


@pytest.mark.parametrize("running, chosen", [
    ("stable", "unstable"), ("unstable", "stable"),
    ("stable", "stable"), ("unstable", "unstable")])
def test_an_update_s_add_on_comes_from_the_channel_that_offers_it(
        tmp_path, monkeypatch, board, running, chosen):
    """The two channels as they are published, each its manifest and its own
    index in its own folder, neither index listing the other's pages. The
    console's own updater reads the manifest of the channel the owner chose
    and the update screen downloads: the offered image's add-on is found
    whichever channel the running image was built for, with no restart
    between the choice and the update."""
    from runtime import host_app
    sys.path.insert(0, str(ROOT / "device"))
    try:
        import moy_ota
    finally:
        sys.path.pop(0)
    monkeypatch.setattr(moy_ota, "BOARD", "tdeck")
    monkeypatch.setattr(moy_ota, "FIRMWARE_CHANNEL", running)
    monkeypatch.setattr(moy_ota, "FIRMWARE_DEV", False)
    routes, pages = {}, {}
    for ch in ("stable", "unstable"):
        at = tmp_path / ch
        at.mkdir()
        tag = ch[0].encode()
        pages[ch], got = _release(at, tag + b"1", tag + b"2")
        base = moy_ota.default_manifest_url(ch).rsplit("/", 1)[0] + "/"
        for url, data in got.items():
            routes[base + url[len(BASE):]] = data
        routes[moy_ota.default_manifest_url(ch)] = json.dumps({
            "board": "tdeck", "channel": ch, "version": 1 << 30, "size": 9,
            "url": base + "firmware.bin",
            "addon": web_pack.CART_NAME % pages[ch][1][1]}).encode()
    monkeypatch.setattr(moy_ota.moy_net, "ota_check",
                        lambda url, _board, _signed: (0, routes[url].decode()), raising=False)

    root = str(tmp_path / "carts")
    os.makedirs(root)
    _names(pages[running][0][1], monkeypatch)       # the running image's page, no add-on yet
    nb.page_at(root)

    class Updater(moy_ota.OtaUpdater):
        poll_online = staticmethod(lambda: True)
        store_bytes = staticmethod(lambda _m: 0)
        begin_download = _Updater.begin_download
        download_step = _Updater.download_step
        download_finish = _Updater.download_finish
        download_cancel = cancel = _Updater.cancel

    ws = host_app.build_workstation(str(tmp_path / "ws"))
    ws.updater = up = Updater(lambda fn: fn(), update_dir=str(tmp_path / "update"))
    up.root, up.began = root, None
    ws.addon = web_addon.AddonStep(Inst(root, MemNet(routes)), up.own_index, absent=True)
    ws.system.set("ota_channel", chosen)
    ui = ws.update_ui
    ui._online_manifest = up.check_online(ws.toggles.ota_channel())
    assert ui._online_manifest["channel"] == chosen
    assert _download(ws) == "confirm", ui._upd_msg
    assert up.began == [_folder(pages[chosen][1])], "the offered image's add-on, before the image"
