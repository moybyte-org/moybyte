"""A console reads one cart's entry of an index as it streams
(cart_index.EntryRead), never the whole document: the entry it answers is
the one parse_index answers, wherever a read's pieces split the text, the
signature is checked over a digest of what it covers, and a release's
index read from its mirror (cart_index.index_mirror) is the release's."""

import hashlib
import io
import json
import sys

import pytest

from cart_store_fixtures import MemNet, Repo
from runtime import cart_index as ci
from test_ota_signing import TEST_KEYS
from test_pkg import BASE, _sign

URL = BASE + "/index.json"


class _Bits:
    """A response that hands over at most `k` bytes a read."""

    def __init__(self, data, k):
        self._b = io.BytesIO(data)
        self.k = k
        self.status = 200
        self.length = len(data)

    def readinto(self, buf):
        return self._b.readinto(memoryview(buf)[:self.k])

    def close(self):
        pass


class BitsNet(MemNet):
    def __init__(self, routes, k):
        MemNet.__init__(self, routes)
        self.k = k

    def open(self, url):
        self.opened.append(url)
        got = self.routes.get(url)
        if got is None:
            return MemNet.open(self, url)
        return _Bits(got, self.k)


@pytest.fixture
def keys(monkeypatch):
    from runtime import net_binding
    monkeypatch.setitem(sys.modules, "moy_net", net_binding)
    monkeypatch.setattr(ci, "INDEX_KEYS", TEST_KEYS)
    monkeypatch.setattr(ci, "REVIEW_KEYS", ())


def _repo():
    repo = Repo(BASE, "Test {carts} \"shelf\"")
    repo.add("snake", name="Snake", runtime="lua", modules=())
    repo.add("dm", name="Dungeon")
    repo.add("tricky", name='Brace } [ " \\ yourself', runtime="lua", modules=())
    repo.carts[-1]["description"] = 'It names "snake.moy" and {dm} in its text \\"'
    repo.revoke("snake", [7])
    return repo


def _read(net, url, folder, ident=None, own=None, read_from=None):
    job = ci.EntryRead(net, url, folder, ident, own, read_from)
    while job.step():
        pass
    return job.carts


STAMPS = ("index", "shelf", "signed", "reviewed", "official", "revoked")


def _installs(carts):
    """parse_index's `carts` with only what an entry read keeps of them."""
    return [dict((k, v) for k, v in c.items() if k.encode() in ci.INSTALL_KEEPS or k in STAMPS)
            for c in carts]


def _shapes(repo):
    """The index as moybyte-org/carts writes it, and as a release writes
    its own (indented, keys sorted: `carts` before `version`)."""
    doc = json.loads(repo.index())
    return [repo.index(), json.dumps(doc, indent=2, sort_keys=True).encode() + b"\n"]


@pytest.mark.parametrize("k", [1, 3, 7, 64, 4096])
def test_the_entry_read_is_the_entry_parse_index_reads(k):
    repo = _repo()
    for data in _shapes(repo):
        whole = ci.parse_index(data, URL)
        for c in json.loads(data)["carts"]:
            got = _read(BitsNet({URL: data}, k), URL, c["folder"])
            assert got == _installs([w for w in whole if w["folder"] == c["folder"]]), \
                (k, c["id"])
        assert _read(BitsNet({URL: data}, k), URL, "absent.moy") == []
        assert _read(BitsNet({URL: data}, k), URL, "snake.moy", "dm") == []
    snake = _read(BitsNet({URL: repo.index()}, 5), URL, "snake.moy")[0]
    assert snake["revoked"] == [7] and snake["shelf"] == 'Test {carts} "shelf"'


def test_a_signed_index_is_checked_over_its_streamed_digest(keys):
    repo = _repo()
    for data in _shapes(repo):
        signed = _sign(data)
        got = _read(BitsNet({URL: signed}, 13), URL, "snake.moy")
        assert got == _installs([c for c in ci.parse_index(signed, URL) if c["id"] == "snake"])
        assert got[0]["signed"] is True and got[0]["reviewed"] is True
        assert _read(MemNet({URL: data}), URL, "snake.moy")[0]["signed"] is False
        for bad in (signed.replace(b'"Dungeon"', b'"Dungeom"'),
                    _sign(data, d=__import__("test_ota_signing").TEST_D + 2),
                    signed.replace(b', "sig": "', b', "sig": "', 1)[:-3] + b'0"}\n'):
            with pytest.raises(ci.InstallError) as exc:
                _read(MemNet({URL: bad}), URL, "snake.moy")
            assert exc.value.text == ci.BAD_SIGNATURE


def test_a_sig_that_is_not_the_last_member_is_refused(keys):
    doc = json.loads(_repo().index())
    doc = {"sig": "ab", "version": 1, "name": "x", "carts": doc["carts"]}
    with pytest.raises(ci.InstallError) as exc:
        _read(MemNet({URL: json.dumps(doc).encode()}), URL, "snake.moy")
    assert exc.value.text == ci.BAD_SIGNATURE


def test_what_is_not_an_index_is_refused():
    for bad in (b"[1, 2]", b'{"version": 1, "carts": [', b'{"version": 2, "carts": []}',
                b'{"version": 1}} ', b"not json"):
        with pytest.raises(ci.InstallError) as exc:
            _read(MemNet({URL: bad}), URL, "snake.moy")
        assert exc.value.text == ci.UNREACHABLE, bad
    with pytest.raises(ci.InstallError):
        _read(MemNet({}), URL, "snake.moy")


@pytest.mark.parametrize("shape", [0, 1])
def test_an_entry_past_its_bound_is_refused_and_the_others_read(monkeypatch, shape):
    """The entry asked for past what this console reads of one is refused
    with why (TOO_BIG), never answered as an index that does not list it;
    any other entry past it is passed over."""
    repo = _repo()
    bound = max(len(json.dumps(c)) for c in repo.carts) + 8
    monkeypatch.setattr(ci, "entry_max", lambda: bound)
    repo.carts[1]["name"] = "x" * bound
    index = _shapes(repo)[shape]
    with pytest.raises(ci.InstallError) as got:
        _read(MemNet({URL: index}), URL, "dm.moy")
    assert got.value.text == ci.TOO_BIG and "dm.moy" in got.value.detail
    assert _read(MemNet({URL: index}), URL, "snake.moy")[0]["id"] == "snake"


def test_an_entry_s_bound_is_a_c3_s_on_a_c3_s_heap(monkeypatch):
    """A cart of a few hundred files has an entry past ENTRY_MAX (Moybyte
    Island's is about 23 KB): a heap with room reads it, a C3's holds no
    more than ENTRY_MAX of one."""
    import sys
    import types
    for free, most in ((44 * 1024, ci.ENTRY_MAX), (ci.ENTRY_ROOM * ci.ENTRY_MOST, ci.ENTRY_MOST)):
        monkeypatch.setitem(sys.modules, "gc", types.SimpleNamespace(mem_free=lambda free=free: free))
        assert ci.entry_max() == most
    monkeypatch.undo()
    assert ci.entry_max() == ci.ENTRY_MOST          # the host's gc has no mem_free


@pytest.mark.parametrize("k", [1, 5, 4096])
def test_an_entry_is_held_with_only_the_members_an_install_reads(k):
    """What an entry's read holds is what its install reads (INSTALL_KEEPS):
    moybyte-org/carts' Jet Teapot carries a build record, a source bundle
    and free text an install never reads, and on a C3 its whole entry ran
    the Python heap out beside a page's session (#276). Every other member
    streams past unheld, whatever it weighs and wherever the pieces split
    it, and no bound counts it."""
    repo = _repo()
    dm = repo.carts[1]
    dm["description"] = 'Not {"folder": "x.moy"}, "id": 1, \\ ] ' + "a long tale " * 2000
    dm["build"] = {"pins": dict(("p%d" % i, {"note": "{[" * 40, "url": "u"}) for i in range(80)),
                   "folder": "dm.moy"}
    dm["screenshots"] = [{"url": "s%d.png" % i} for i in range(200)]
    data = json.dumps(json.loads(repo.index()), indent=2).encode()
    tag, want = ci._wants("dm.moy", None)
    scan = ci._Scan(tag, want, ci.INSTALL_KEEPS)
    most = 0
    for at in range(0, len(data), k):
        scan.feed(data[at:at + k])
        most = max(most, len(scan.cap))
    assert most < ci.INDEX_READ + len(json.dumps(dict((n, v) for n, v in dm.items()
                                                       if n.encode() in ci.INSTALL_KEEPS)))
    assert len(json.dumps(dm)) > 10 * most
    whole = [c for c in ci.parse_index(data, URL) if c["folder"] == "dm.moy"]
    got = _read(BitsNet({URL: data}, k), URL, "dm.moy")
    assert got == _installs(whole) and "build" not in got[0] and "description" not in got[0]
    assert ci.check_cart(got[0]) is None and ci.plan(got[0]) == ci.plan(whole[0])


def test_an_entry_naming_another_folder_is_never_held_past_its_buffer():
    """A shelf's index is written indented and its entries run to several
    KB (moybyte-org/carts' Doom and Jet Teapot): an entry whose own `folder`
    is another cart's stops being captured once it fills the buffer, and
    the one asked for is held without its lines' indentation, so a C3's
    heap reads the index entry by entry (#276)."""
    repo = _repo()
    repo.carts[0]["description"] = "a long tale " * 400
    data = json.dumps(json.loads(repo.index()), indent=2).encode()
    tag, want = ci._wants("dm.moy", None)
    scan = ci._Scan(tag, want)
    most = 0
    for at in range(0, len(data), ci.INDEX_READ):
        scan.feed(data[at:at + ci.INDEX_READ])
        most = max(most, len(scan.cap))
    dm = [c for c in json.loads(data)["carts"] if c["id"] == "dm"][0]
    assert most <= len(json.dumps(dm)) + ci.INDEX_READ < len(repo.carts[0]["description"])
    assert [c["id"] for c in scan.found] == ["dm"] and scan.big == 0
    whole = [c for c in ci.parse_index(data, URL) if c["folder"] == "dm.moy"]
    assert _read(BitsNet({URL: data}, 7), URL, "dm.moy") == _installs(whole)
    assert _read(BitsNet({URL: data}, 7), URL, "snake.moy") \
        == _installs([c for c in ci.parse_index(data, URL) if c["folder"] == "snake.moy"])


def test_a_read_that_runs_out_of_memory_gives_its_response_back(monkeypatch):
    """The response is the transport's (a socket, its TLS buffers): a read
    that raises MemoryError closes it, as one refused does."""
    closed = []

    class Net(MemNet):
        def open(self, url):
            r = MemNet.open(self, url)
            r.close = lambda: closed.append(url)
            return r

    def full(self, b):
        raise MemoryError
    monkeypatch.setattr(ci._Scan, "feed", full)
    job = ci.EntryRead(Net({URL: _repo().index()}), URL, "dm.moy")
    with pytest.raises(MemoryError):
        while job.step():
            pass
    assert closed == [URL] and job._resp is None


def test_the_signature_with_keys_where_there_is_no_kernel(monkeypatch):
    """A page has no kernel: a signed index is unverified (None) unless the
    console's keys are given, which rsa_check's arithmetic checks."""
    monkeypatch.setattr(ci, "_native", lambda: None)
    monkeypatch.setattr(ci, "REVIEW_KEYS", ())
    data = _sign(_repo().index())
    assert ci.check_signature(data, URL) is None
    assert ci.check_signature(data, URL, TEST_KEYS) is True
    with pytest.raises(ci.InstallError):
        ci.check_signature(data.replace(b"Snake", b"Snakf"), URL, TEST_KEYS)


def test_rsa_check_is_the_kernel_s_verdict():
    from runtime import net_binding
    import rsa_check
    data = _sign(_repo().index())
    payload, sig = ci.split_signed(data)
    digest = hashlib.sha256(payload).digest()
    assert rsa_check.verify_digest(digest, sig, TEST_KEYS) is True
    assert net_binding.ota_verify_digest(digest, sig, TEST_KEYS) is True
    assert net_binding.ota_verify(payload, sig, TEST_KEYS) is True
    wrong = hashlib.sha256(payload + b" ").digest()
    assert rsa_check.verify_digest(wrong, sig, TEST_KEYS) is False
    assert net_binding.ota_verify_digest(wrong, sig, TEST_KEYS) is False


def test_the_release_index_is_mirrored_on_os_moybyte_com():
    import moy_ota
    rel = moy_ota._RELEASES + "/firmware-latest/carts-c3_zero.json"
    assert rel.startswith(ci.RELEASES)
    assert ci.index_mirror(rel) == "https://os.moybyte.com/console/releases/" \
        "firmware-latest/carts-c3_zero.json"
    for other in (ci.DEFAULT_INDEXES[0], None, ci.RELEASES + "a/b/c.json",
                  ci.RELEASES + "../x.json", "http://192.168.1.2/carts-c3_zero.json"):
        assert ci.index_mirror(other) is None


def test_an_entry_read_from_the_mirror_is_stamped_with_the_release(keys):
    own = ci.RELEASES + "firmware-latest/carts-c3_zero.json"
    repo = _repo()
    signed = _sign(repo.index())
    mirror = ci.index_mirror(own)
    net = MemNet({mirror: signed})
    got = _read(net, own, "snake.moy", "snake", own, read_from=mirror)
    assert net.opened == [mirror]
    assert got[0]["index"] == own and got[0]["signed"] is True
    assert ci.resolve(got[0]["index"], "a.zip") == ci.RELEASES + "firmware-latest/a.zip"


@pytest.mark.parametrize("k", [7, 1024])
def test_an_index_whose_entries_name_their_folder_last_holds_no_other_entry(k):
    """An entry fills its buffer before its folder where the index's members
    are sorted (assets before folder, a release's before web_pack.ENTRY_LEAD):
    the read holds it from there as its folder and id alone, so another
    entry never grows the buffer (a C3 Zero ran out of heap on Moy's Jump's
    on its way to Calc), and the one asked for, when that was it, is read
    from a second pass over the index that holds no other."""
    repo = _repo()
    for c in repo.carts:
        c["assets"][0]["files"] = dict(("f%02d.py" % i, {"sha256": "%064x" % i, "size": i})
                                       for i in range(40))
    data = json.dumps(json.loads(repo.index()), indent=2, sort_keys=True).encode()
    carts = json.loads(data)["carts"]
    assert all(list(c).index("folder") > list(c).index("assets") for c in carts)
    for c in carts:
        assert len(json.dumps(c)) > 2 * ci.INDEX_READ
        tag, want = ci._wants(c["folder"], None)
        scan = ci._Scan(tag, want, ci.INSTALL_KEEPS)
        most = 0
        for at in range(0, len(data), k):
            scan.feed(data[at:at + k])
            most = max(most, len(scan.cap))
        assert most == ci.INDEX_READ and scan.found == []
        assert scan.missed == [carts.index(c)]
        net = BitsNet({URL: data}, k)
        whole = [w for w in ci.parse_index(data, URL) if w["folder"] == c["folder"]]
        assert _read(net, URL, c["folder"]) == _installs(whole)
        assert net.opened == [URL, URL]
    net = BitsNet({URL: data}, k)
    assert _read(net, URL, "nothing.moy") == [] and net.opened == [URL]
