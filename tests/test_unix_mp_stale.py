"""A desktop MicroPython older than a source it compiled is refused by name
(tests/unix_mp.py's `StaleBuild`), not run: its checks would test the
bindings before the change and fail as if the change broke them."""

import os

import pytest

import unix_mp


@pytest.fixture(autouse=True)
def _unprobed(monkeypatch):
    monkeypatch.setattr(unix_mp, "_PROBED", {})


def _build(tmp_path):
    """A port dir with a linked binary and one object's dependency file
    naming a source by an absolute and a port-relative path."""
    port = tmp_path / "ports" / "unix"
    build = port / "build-moybyte"
    (build / "mod").mkdir(parents=True)
    src = tmp_path / "mod.c"
    hdr = tmp_path / "ports" / "mod.h"
    for p in (src, hdr):
        p.write_text("")
    exe = build / "micropython"
    exe.write_text("")
    (build / "mod" / "mod.P").write_text(
        "build-moybyte/mod/mod.o: \\\n %s \\\n /usr/include/stdint.h ../mod.h\n" % src)
    t = os.stat(exe).st_mtime
    for p in (src, hdr):
        os.utime(p, (t - 10, t - 10))
    return str(exe), src, hdr


def test_a_build_newer_than_its_sources_is_fresh(tmp_path):
    exe, _src, _hdr = _build(tmp_path)
    assert unix_mp.stale_sources(exe) == []


@pytest.mark.parametrize("which", ["absolute", "relative"])
def test_a_source_changed_after_the_link_makes_it_stale(tmp_path, which):
    exe, src, hdr = _build(tmp_path)
    p = src if which == "absolute" else hdr
    t = os.stat(exe).st_mtime
    os.utime(p, (t + 10, t + 10))
    assert unix_mp.stale_sources(exe) == [str(p)]


def test_a_source_gone_makes_it_stale(tmp_path):
    exe, src, _hdr = _build(tmp_path)
    src.unlink()
    assert unix_mp.stale_sources(exe) == [str(src) + " (gone)"]


def test_finding_a_stale_build_names_the_make(tmp_path, monkeypatch):
    exe, src, _hdr = _build(tmp_path)
    t = os.stat(exe).st_mtime
    os.utime(src, (t + 10, t + 10))
    monkeypatch.setenv("MOYBYTE_MICROPYTHON", exe)
    with pytest.raises(unix_mp.StaleBuild, match="make unix-micropython"):
        unix_mp.find_unix_mp()
