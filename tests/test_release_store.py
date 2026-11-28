"""tools/release_store.py's commands on the real bucket: one the bucket's API
answers with a 5xx runs again, and any other failure fails at once."""

import os
import subprocess
import sys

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


def test_a_missing_object_is_not_retried(monkeypatch, tmp_path):
    calls, waits = _answers(monkeypatch, (1, b"The specified key does not exist."))
    assert release_store.Release("firmware-latest").download("x.json", str(tmp_path / "x")) is False
    assert len(calls) == 1 and not waits
