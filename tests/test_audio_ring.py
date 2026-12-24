"""The render-ahead audio ring (docs/os_2026-11/hardware.md section 2): the
mix's stream at a depth the app chooses (native/moy_audio/moy_audio_snd.h),
its Python face (`moybyte.snd_open`/`snd`/`snd_close`), a compiled cart's
manifest field, and the constants the C restates from THE SHARES.

The host's ctypes build of moy_aud.c is the same C a board runs, so the
ring's depth, its room and its starvation are read here as a board reads
them; what only a board has (the RINGS row's refusal, the timed lanes and
their deadline monitor) is its on-glass suite's."""

import array
import json
import os
import re

import pytest

from runtime.host import audio_binding

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _src(rel):
    with open(os.path.join(ROOT, rel)) as fh:
        return fh.read()


def _share_row(name):
    m = re.search(r"MOY_SHARE_%s = (\d+)" % name, _src("native/moy_play/moy_play.h"))
    return int(m.group(1))


def _mem_kind(name):
    m = re.search(r"MOY_MEM_%s = (\d+)" % name, _src("native/moy_kernel/moy_mem.h"))
    return int(m.group(1))


def test_the_c_that_restates_a_ledger_kind_names_the_same_kind():
    """The ledger's kinds are THE SHARES' rows index for index, and the C
    that names one weakly restates its number."""
    for name in ("PROCS", "MEDIA", "RINGS", "ELF", "LANES"):
        assert _mem_kind(name) == _share_row(name)
    assert int(re.search(r"#define AUD_RINGS_KIND (\d+)",
                         _src("native/moy_audio/moy_aud.c")).group(1)) == _mem_kind("RINGS")
    assert int(re.search(r"#define RINGS_KIND (\d+)u",
                         _src("native/moy_input/moy_input.c")).group(1)) == _mem_kind("RINGS")
    assert int(re.search(r"#define TL_LANES_KIND (\d+)",
                         _src("native/moy_wasm/moy_wasm_tlane.c")).group(1)) == _mem_kind("LANES")


def test_the_python_face_restates_the_depths_the_c_takes():
    from runtime import moybyte
    h = _src("native/moy_audio/moy_audio_snd.h")
    for name, v in (("DEPTH", moybyte.SND_DEPTH), ("MIN", moybyte.SND_MIN),
                    ("MAX", moybyte.SND_MAX)):
        assert int(re.search(r"#define MOY_AUDIO_SND_%s (\d+)" % name, h).group(1)) == v
    a = audio_binding.Module
    assert (a.SND_DEPTH, a.SND_MIN, a.SND_MAX) == (moybyte.SND_DEPTH, moybyte.SND_MIN,
                                                    moybyte.SND_MAX)


@pytest.fixture
def aud():
    a = audio_binding.get()
    if a is None:
        pytest.skip("no C compiler: the host has no audio")
    _close_all(a)
    yield a
    _close_all(a)


def _close_all(a):
    for s in range(1, a.SND_STREAMS + 1):
        a.snd_close(s)


def _drain(a, frames):
    out = bytearray(2 * frames)
    a.render(out, frames)
    return out


def test_the_ring_is_as_deep_as_the_app_asks(aud):
    s = aud.snd_open(256)
    assert s > 0 and aud.snd(s) == 256
    tone = array.array("h", [1000] * 300)
    assert aud.snd(s, tone) == 256       # the rest is the caller's to offer again
    assert aud.snd(s) == 0
    c = aud.snd_counts(s)
    assert c[0] == 256 and c[4] == 1 and c[5] == 256
    aud.snd_close(s)
    s = aud.snd_open(8192)               # deeper than the reserved ring: its own
    assert s > 0 and aud.snd(s) == 8192 and aud.snd_counts(s)[5] == 8192
    aud.snd_close(s)
    s = aud.snd_open(0)
    assert s > 0 and aud.snd(s) == 2048
    for bad in (1, 63, 65537):
        assert aud.snd_open(bad) == 0


def test_a_shallow_ring_starves_where_a_deep_one_rides_the_same_stall(aud):
    """A writer that refills once per 50 ms (a collection's stall) keeps a
    deep ring fed and starves a shallow one: the depth is the app's trade."""
    rate = aud.rate()
    tone = array.array("h", [800] * 8192)
    starved = {}
    for depth in (256, 4096):
        s = aud.snd_open(depth)
        for _ in range(20):
            aud.snd(s, tone)
            _drain(aud, rate // 20)
        starved[depth] = aud.snd_counts(s)[2]
        aud.snd_close(s)
    assert starved[4096] == 0
    assert starved[256] > rate // 2


def _level(pcm):
    return max(abs(v) for v in memoryview(pcm).cast("h"))


def test_every_open_stream_plays_summed_and_a_close_leaves_the_others(aud):
    """Two streams open at once both reach the mix, added, saturating, at
    the console's level; closing one leaves the other playing, and its id
    and ring are the next open's."""
    vol = aud.volume()
    aud.volume(7)
    try:
        a, b = aud.snd_open(0), aud.snd_open(0)
        assert a > 0 and b > 0 and a != b
        assert aud.snd(a, array.array("h", [3000] * 2048)) == 2048
        assert aud.snd(b, array.array("h", [5000] * 2048)) == 2048
        assert _level(_drain(aud, 256)) == 8000
        c = aud.snd_counts()
        assert c[4] == 2 and c[5] == 4096
        aud.snd_close(a)
        assert aud.snd(a, array.array("h", [1] * 8)) == 0
        assert _level(_drain(aud, 256)) == 5000      # the other still plays
        assert aud.snd_counts()[4] == 1
        assert aud.snd_open(0) == a      # the closed stream's id, free again
        assert aud.snd(a, array.array("h", [30000] * 2048)) == 2048
        assert _level(_drain(aud, 256)) == 32767     # summed, saturating
    finally:
        aud.volume(vol)


def test_every_stream_is_open_at_once_and_one_more_is_refused(aud):
    ids = [aud.snd_open(64) for _ in range(aud.SND_STREAMS)]
    assert sorted(ids) == list(range(1, aud.SND_STREAMS + 1))
    assert aud.snd_open(64) == 0


def test_a_soft_reset_closes_every_stream(aud):
    """A run cut off by a board's soft reset has no VM left to close its
    stream; every id left open would leave the runs after it without one. The
    kernel closes them all there, beside the processes it ends, and not at a
    VM stop, whose run plays on."""
    for _ in range(2):
        assert 0 not in [aud.snd_open(64) for _ in range(aud.SND_STREAMS)]
        assert aud.snd_open(64) == 0
        aud.snd_close_all()
        assert aud.snd_counts(0)[4] == 0
    s = aud.snd_open(64)
    assert s == 1 and aud.snd(s, bytes(64)) == 32
    k = _src("native/moy_kernel/moy_kernel.c")
    ended = k[k.index("    if (!keep) {"):]
    assert "moy_audio_snd_close_all();" in ended[:ended.index("\n    }")]


def test_the_face_gives_the_ring_to_one_process_and_sweeps_it(aud):
    from runtime import moybyte
    moybyte.SND[:] = [0, 0]
    assert moybyte.snd_open(512) is True
    pid = moybyte.SND[0]
    assert pid and moybyte.snd() == 512
    moybyte.SND[0] = pid + 1             # another process's
    with pytest.raises(OSError):
        moybyte.snd_open(512)
    moybyte.SND[0] = pid
    moybyte.WAKES.end(pid)               # its end sweeps it
    assert moybyte.SND == [0, 0] and moybyte.snd_counts()[4] == 0
    assert moybyte.snd(array.array("h", [1] * 8)) == 0


def test_a_process_plays_beside_a_compiled_cart(aud):
    from runtime import moybyte
    moybyte.SND[:] = [0, 0]
    cart = aud.snd_open(0)               # what moycore opens for a cart's `snd`
    assert cart > 0
    try:
        assert moybyte.snd_open(512) is True
        assert moybyte.SND[1] not in (0, cart)
        assert moybyte.snd_counts()[5] == 512
        assert aud.snd_counts()[4] == 2
    finally:
        moybyte.snd_close()


def test_the_manifest_field_is_moybyte_s_own(tmp_path):
    from runtime.carts import moy_carts
    for man, want in (({"moybyte": {"audio_ring": 384}}, 384),
                      ({"audio_ring": 384}, None),
                      ({"moybyte": {"audio_ring": "x"}}, None), ({}, None)):
        d = tmp_path / ("c%d.moy" % len(list(tmp_path.iterdir())))
        d.mkdir()
        base = {"format": "moy-1", "title": "R", "runtime": "wasm", "main": "main.wasm",
                "memory": 1}
        base.update(man)
        (d / "manifest.json").write_text(json.dumps(base))
        (d / "main.wasm").write_bytes(b"\0asm\1\0\0\0")
        cart = moy_carts.load(str(d))
        assert cart["audio_ring"] == want, man
