"""tools/release_store.py on the real bucket: a write the bucket's API answers
with a 5xx runs again; a read is an HTTPS GET of os.moybyte.com's address,
fetched again while it fails or disagrees with its size or sha256, written
whole or not at all, and a 404 is an absent object."""

import hashlib
import io
import os
import subprocess
import sys
import threading
import types
import urllib.error

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import release_store  # noqa: E402

BUSY = (b"Failed to fetch /accounts/x/r2/buckets/moybyte-releases/objects/firmware-latest/"
        b"a.zip - 503: Service Unavailable;")


def _answers(monkeypatch, *answers):
    """subprocess.run answering each call with the next (returncode, stderr)."""
    calls, waits = [], []

    def run(cmd, **_kw):
        code, err = answers[len(calls)]
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, code, b"", err)
    monkeypatch.setattr(release_store.subprocess, "run", run)
    monkeypatch.setattr(release_store.time, "sleep", waits.append)
    monkeypatch.delenv(release_store.ENV_LOCAL, raising=False)
    return calls, waits


def test_a_put_the_bucket_answers_503_runs_again(monkeypatch, tmp_path):
    calls, waits = _answers(monkeypatch, (1, BUSY), (1, BUSY), (0, b""))
    release_store.Release("firmware-latest").put([str(tmp_path / "a.zip")])
    assert len(calls) == 3 and waits == list(release_store.RETRY_WAITS[:2])


def test_a_bucket_that_stays_busy_fails_the_put(monkeypatch, tmp_path):
    calls, waits = _answers(monkeypatch, *[(1, BUSY)] * (len(release_store.RETRY_WAITS) + 1))
    with pytest.raises(release_store.StoreError, match="503"):
        release_store.Release("firmware-latest").put([str(tmp_path / "a.zip")])
    assert len(calls) == len(release_store.RETRY_WAITS) + 1


def _serve(monkeypatch, objects, answers=None):
    """urlopen over `objects` ({url: bytes}); `answers` ({url: [status...]})
    answers a url's first fetches with those statuses (or bytes) first."""
    seen, waits, live = [], [], [0, 0]
    lock = threading.Lock()
    answers = {k: list(v) for k, v in (answers or {}).items()}

    def urlopen(req, timeout=None):
        u = req.full_url
        assert req.get_header("User-agent") == release_store.AGENT
        with lock:
            seen.append(u)
            live[0] += 1
            live[1] = max(live[1], live[0])
            nxt = answers[u].pop(0) if answers.get(u) else None
        try:
            threading.Event().wait(0.01)
            if isinstance(nxt, int):
                raise urllib.error.HTTPError(u, nxt, "status", {}, None)
            if u not in objects:
                raise urllib.error.HTTPError(u, 404, "Not Found", {}, None)
            return io.BytesIO(nxt if isinstance(nxt, bytes) else objects[u])
        finally:
            with lock:
                live[0] -= 1
    monkeypatch.setattr(release_store.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(release_store, "time", types.SimpleNamespace(sleep=waits.append))
    monkeypatch.delenv(release_store.ENV_LOCAL, raising=False)
    return seen, waits, live


def _url(name):
    return release_store.url("firmware-latest", name)


def test_a_read_is_a_get_of_the_public_address(monkeypatch, tmp_path):
    seen, waits, _ = _serve(monkeypatch, {_url("a.bin"): b"image"})
    out = str(tmp_path / "a.bin")
    assert release_store.Release("firmware-latest").download(
        "a.bin", out, 1700000000, size=5, sha256=hashlib.sha256(b"image").hexdigest())
    assert open(out, "rb").read() == b"image" and os.path.getmtime(out) == 1700000000
    assert seen == ["https://os.moybyte.com/releases/firmware-latest/a.bin"] and not waits


def test_a_missing_object_is_absent_and_not_fetched_again(monkeypatch, tmp_path):
    seen, waits, _ = _serve(monkeypatch, {})
    assert release_store.Release("firmware-latest").download("x.json", str(tmp_path / "x")) is False
    assert len(seen) == 1 and not waits and not os.listdir(str(tmp_path))


def test_a_503_or_a_short_answer_is_fetched_again(monkeypatch, tmp_path):
    u = _url("a.bin")
    seen, waits, _ = _serve(monkeypatch, {u: b"image"}, {u: [503, b"ima"]})
    out = str(tmp_path / "a.bin")
    assert release_store.Release("firmware-latest").download("a.bin", out, size=5)
    assert len(seen) == 3 and waits == list(release_store.FETCH_WAITS[:2])
    assert open(out, "rb").read() == b"image"


def test_a_file_that_never_matches_its_sha256_fails_and_leaves_nothing(monkeypatch, tmp_path):
    seen, waits, _ = _serve(monkeypatch, {_url("a.bin"): b"image"})
    with pytest.raises(release_store.StoreError, match="hash"):
        release_store.Release("firmware-latest").download(
            "a.bin", str(tmp_path / "a.bin"), sha256="0" * 64)
    assert len(seen) == len(release_store.FETCH_WAITS) + 1 and not os.listdir(str(tmp_path))


def test_fetch_all_reads_eight_at_once_and_names_the_absent(monkeypatch, tmp_path):
    names = ["f%02d.bin" % i for i in range(20)]
    seen, _waits, live = _serve(monkeypatch, {_url(n): n.encode() for n in names})
    wants = [(n, str(tmp_path / n), None, len(n), None) for n in names + ["gone.bin"]]
    absent = release_store.fetch_all(release_store.Release("firmware-latest"), wants)
    assert absent == ["gone.bin"]
    assert sorted(os.listdir(str(tmp_path))) == names
    assert 1 < live[1] <= release_store.PARALLEL == 8
