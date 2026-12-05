"""tools/packsrv: the machine-wide console store a local board build puts its
pack in (gen_web_blob.py), and the server that answers a build's mirror from
it -- names, atomic writes, pruning, and which request paths reach a file."""

import os
import sys
import threading
import urllib.error
import urllib.request

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tools", "packsrv"))
import gen_web_blob  # noqa: E402
import packsrv  # noqa: E402


def _pack(seed):
    return gen_web_blob.pack_bytes([("index.html", b"<p>%d</p>" % seed),
                                    ("worker.js", b"w" * (seed + 1))])


def test_put_names_the_pack_by_the_digest_gen_web_blob_gives(tmp_path):
    data, digest = _pack(1)
    path = packsrv.put(data, digest, str(tmp_path))
    assert os.path.basename(path) == digest.hex() + ".pack"
    assert open(path, "rb").read() == data
    assert packsrv.digest_of(data) == digest.hex()
    assert not [n for n in os.listdir(tmp_path) if n.startswith(".")], \
        "the temporary file the atomic write renames is left behind"


def test_put_refuses_a_digest_the_head_does_not_name(tmp_path):
    data, _ = _pack(1)
    with pytest.raises(ValueError):
        packsrv.put(data, _pack(2)[1], str(tmp_path))
    assert os.listdir(tmp_path) == []


def test_put_is_atomic_a_failed_write_leaves_no_pack(tmp_path, monkeypatch):
    data, digest = _pack(1)

    def boom(src, dst):
        raise OSError("disk full")
    monkeypatch.setattr(packsrv.os, "replace", boom)
    with pytest.raises(OSError):
        packsrv.put(data, digest, str(tmp_path))
    assert os.listdir(tmp_path) == []


def test_put_keeps_the_newest_and_a_repeat_put_counts_as_new(tmp_path):
    packs = [_pack(i) for i in range(5)]
    for i, (data, digest) in enumerate(packs):
        p = packsrv.put(data, digest, str(tmp_path), keep=3)
        os.utime(p, (1000 + i, 1000 + i))
    names = lambda: sorted(os.listdir(tmp_path))        # noqa: E731
    assert names() == sorted(d.hex() + ".pack" for _, d in packs[2:])
    packsrv.put(*packs[2], str(tmp_path), keep=3)       # the oldest, put again
    packsrv.put(*packs[0], str(tmp_path), keep=3)
    assert packs[2][1].hex() + ".pack" in names()
    assert packs[3][1].hex() + ".pack" not in names()


def test_the_build_puts_its_pack_in_the_store_but_not_under_ci(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    dist.mkdir()
    for name in gen_web_blob.asset_names():
        (dist / name).write_bytes(b"x" + name.encode())
    store = tmp_path / "store"
    monkeypatch.setenv("MOYBYTE_CONSOLE_STORE", str(store))
    argv = ["--dist", str(dist), "--out", str(tmp_path / "blob.c"),
            "--pack", str(tmp_path / "p.pack"), "--quiet", "--mirror", "http://x/"]
    monkeypatch.setenv("CI", "1")
    assert gen_web_blob.main(argv) == 0
    assert not store.exists()
    monkeypatch.delenv("CI")
    assert gen_web_blob.main(argv) == 0
    data = (tmp_path / "p.pack").read_bytes()
    assert os.listdir(store) == [packsrv.digest_of(data) + ".pack"]


@pytest.mark.parametrize("path", [
    "/console/../../etc/passwd", "/console/%2e%2e/x.pack", "/console/",
    "/console/" + "A" * 64 + ".pack", "/console/" + "a" * 63 + ".pack",
    "/console/" + "a" * 64 + ".pack/", "/console/" + "a" * 64 + ".packx",
    "/console//" + "a" * 64 + ".pack", "/" + "a" * 64 + ".pack",
    "/console/" + "a" * 64 + ".tmp", "/console/.put-x.pack"])
def test_no_path_but_a_digest_reaches_a_file(tmp_path, path):
    (tmp_path / ("a" * 64 + ".tmp")).write_bytes(b"x")
    (tmp_path / ".put-x.pack").write_bytes(b"x")
    assert packsrv.lookup(path, str(tmp_path)) is None


def test_a_miss_is_found_in_the_repos_builds_and_put(tmp_path):
    data, digest = _pack(3)
    built = tmp_path / "repo" / ".claude" / "worktrees" / "t" / "dist" / "c3_zero"
    built.mkdir(parents=True)
    (built / "moybyte_web.pack").write_bytes(data)
    store = tmp_path / "store"
    path = "/console/%s.pack?x=1" % digest.hex()
    assert packsrv.lookup(path, str(store)) is None
    hit = packsrv.lookup(path, str(store), str(tmp_path / "repo"))
    assert hit == str(store / (digest.hex() + ".pack"))
    assert open(hit, "rb").read() == data


@pytest.fixture
def server(tmp_path):
    handler = type("H", (packsrv.Handler,), {"store": str(tmp_path)})
    srv = packsrv.Server(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv, "http://127.0.0.1:%d" % srv.server_address[1]
    srv.shutdown()
    srv.server_close()


def test_the_server_answers_a_pack_and_nothing_else(tmp_path, server):
    srv, base = server
    data, digest = _pack(4)
    packsrv.put(data, digest, str(tmp_path))
    r = urllib.request.urlopen(base + "/console/%s.pack" % digest.hex())
    assert r.status == 200 and r.read() == data
    assert r.headers["Content-Type"] == "application/octet-stream"
    assert r.headers["Access-Control-Allow-Origin"] == "*"
    for path in ("/", "/console/", "/console/%s.pack" % ("0" * 64),
                 "/console/../" + digest.hex() + ".pack"):
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(base + path)
        assert e.value.code == 404, path
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(urllib.request.Request(
            base + "/console/%s.pack" % digest.hex(), data=b"x", method="PUT"))
    assert e.value.code == 501
    assert not srv.yielded


def test_the_server_yields_to_a_request_from_this_machine(server):
    srv, base = server
    assert packsrv.ask_yield(srv.server_address[1])
    assert srv.yielded
