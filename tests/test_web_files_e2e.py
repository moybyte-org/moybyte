"""A big file in the browser's storage, in real Chrome: a disc dropped on the
page, a start with it there, and a compiled cart that reads it by its
`files:roms` grant.

The rules (which file is big, what a rename, a copy or a full storage does) are
`files_test.mjs`'s over a fake OPFS (tests/test_web_files.py). What only a
browser can show is here: that OPFS and FileReaderSync are what the fake
says, and that a disc in the store costs a start neither memory nor time.

    MOYBYTE_WEB_E2E=1 .venv/bin/python -m pytest tests/test_web_files_e2e.py

Gated like its siblings (`tests/web_e2e.py`). The disc is generated in the
page: 100 MB, byte i a function of i.
"""

import json
import os
import shutil
import subprocess
import sys
import threading
import time

import pytest

import web_e2e
from test_web_wasm_e2e import _built, _site

pytestmark = pytest.mark.skipif(
    not os.environ.get("MOYBYTE_WEB_E2E"),
    reason="MOYBYTE_WEB_E2E not set (spawns headless Chrome for ~60 s)")

MB = 1 << 20
SIZE = 100 * MB


def _byte(i):
    """The disc's byte `i`: its 4 MB block over and over (`_DROP`)."""
    return ((i % (4 * MB)) * 2654435761 % (1 << 32)) >> 24


_DROP = """(() => {
  const b = new Uint8Array(4 << 20);
  for (let i = 0; i < b.length; i++) b[i] = Math.imul(i, 2654435761) >>> 24;
  const one = new Blob([b]), parts = [];
  for (let i = 0; i < 25; i++) parts.push(one);
  window.__moyImported = null;
  window.__said = [];
  window.__t0 = performance.now();
  pzImport(new File(parts, 'disc.iso'));
  return 'dropped';
})()"""

# The cart: what it finds at a few places of "Roms/disc.iso", in pmem.
_WAT = """(module
  (import "moy" "read" (func $read (param i32 i32 i32 i32 i32) (result i32)))
  (import "moy" "pmem" (func $pmem (param i32 i32 i32) (result i32)))
  (memory (export "memory") 32 32)
  (data (i32.const 1024) "Roms/disc.iso")
  (func $at (param $off i32) (param $n i32) (result i32)
    (call $read (i32.const 1024) (i32.const 13) (local.get $off) (i32.const 65536) (local.get $n)))
  (func $put (param $k i32) (param $v i32)
    (drop (call $pmem (local.get $k) (local.get $v) (i32.const 1))))
  (func (export "_init")
    (call $put (i32.const 0) (call $at (i32.const 0) (i32.const 0)))
    (call $put (i32.const 1) (call $at (i32.const 12345678) (i32.const 2352)))
    (call $put (i32.const 2) (i32.load8_u (i32.const 65536)))
    (call $put (i32.const 3) (i32.load8_u (i32.const 67887)))
    (call $put (i32.const 4) (call $at (i32.const 50000001) (i32.const 1500000)))
    (call $put (i32.const 5) (i32.load8_u (i32.const 65536)))
    (call $put (i32.const 6) (i32.load8_u (i32.const 1565535)))
    (call $put (i32.const 7) (call $at (i32.const %d) (i32.const 2352)))
    (call $put (i32.const 8) (i32.load8_u (i32.const 65635))))
  (func (export "_update") (param f32))
  (func (export "_draw")))
""" % (SIZE - 100)


def _cart(tmp_path):
    src = tmp_path / "src" / "discs.moy"
    (src / "src").mkdir(parents=True)
    (src / "src" / "main.wat").write_text(_WAT)
    (src / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "title": "Discs", "runtime": "wasm", "main": "main.wasm",
        "memory": 32, "moybyte": {"permissions": ["files:roms"]}}))
    return _built(src, tmp_path / "carts" / "discs.moy")


def _page_mb(profile):
    """The memory, its own alone, of the largest page of the browser on `profile`,
    in MB."""
    rows = [ln.split(None, 2) for ln in subprocess.run(
        ["ps", "-eww", "-o", "pid,ppid,args"], capture_output=True, text=True).stdout.splitlines()[1:]]
    rows = [r for r in rows if len(r) == 3]
    ours = {r[0] for r in rows if str(profile) in r[2]}
    while True:
        more = {r[0] for r in rows if r[1] in ours} - ours
        if not more:
            break
        ours |= more
    most = 0
    for pid, _ppid, args in rows:
        if pid in ours and "--type=renderer" in args:
            try:
                with open("/proc/%s/statm" % pid) as f:
                    _all, resident, shared = [int(v) for v in f.read().split()[:3]]
                most = max(most, (resident - shared) * 4096 // MB)
            except OSError:
                pass                     # it ended meanwhile
    return most


class _Peak(threading.Thread):
    def __init__(self, profile):
        super().__init__(daemon=True)
        self.profile, self.mb, self.on = profile, 0, True
        self.start()

    def run(self):
        while self.on:
            self.mb = max(self.mb, _page_mb(self.profile))
            time.sleep(0.2)

    def done(self):
        self.on = False
        self.join()
        return self.mb


_STATE = ("__moyState().then(s => JSON.stringify({cart: s.cart, err: s.cart_error, "
          "notice: s.notice, pmem: s.pmem}))")
_KEPT = "JSON.stringify(window.__moyKept || null)"
_FOUND = """(async () => {
  const files = await (await navigator.storage.getDirectory()).getDirectoryHandle('files');
  const roms = await files.getDirectoryHandle('Roms');
  const out = {};
  for await (const [n, h] of roms.entries()) out[n] = (await h.getFile()).size;
  return JSON.stringify(out);
})()"""


@pytest.mark.skipif(sys.platform != "linux", reason="reads the browser's memory from /proc")
def test_a_disc_in_the_store_is_read_where_a_cart_asks(tmp_path):
    web_e2e.require("store")
    server, base = web_e2e.serve(_site(tmp_path, [_cart(tmp_path)]), web_e2e.free_port())
    profile = tmp_path / "chrome"
    q = "?handheld=1&dev=1"
    try:
        # The page with nothing in its store, and a 100 MB disc dropped on it.
        peak = _Peak(profile)
        out, _ = web_e2e.run(tmp_path, "empty", q, [{"wait": 4000}], base, profile)
        empty = peak.done()
        peak = _Peak(profile)
        out, js = web_e2e.run(tmp_path, "drop", q, [
            {"js": _DROP},
            {"waitFor": "window.__moyImported"},
            {"js": "window.__moyImported"},
            {"js": _FOUND},
        ], base, profile)
        dropping = peak.done()
        assert "disc.iso" in js[1], (js, out[-3000:])
        assert json.loads(js[2]) == {"disc.iso": SIZE}, js

        # The start with it there, a cart reading it at once.
        peak = _Peak(profile)
        out, js = web_e2e.run(tmp_path, "read", q + "&cart=discs.moy", [
            {"waitFor": "__moyState().then(s => s.cart)"},
            {"wait": 4000},
            {"js": _STATE},
            {"js": _KEPT},
        ], base, profile)
        reading = peak.done()
        st = json.loads(js[0])
        assert st["cart"] == "Discs" and st["err"] is None, (st, out[-3000:])
        assert st["pmem"][:9] == [
            SIZE, 2352, _byte(12345678), _byte(12345678 + 2351),
            1500000, _byte(50000001), _byte(50000001 + 1499999),
            100, _byte(SIZE - 1)], st["pmem"]
        print("\npage MB: %d empty, %d taking a 100 MB drop, %d reading it; %s"
              % (empty, dropping, reading, js[1]))
        # Before, the disc was in the page once at its start and once more
        # when the sweep looked at it.
        assert empty > 20, "the page's memory was not found"
        assert reading < empty + 60, "a start holds the disc in memory"
        assert dropping < empty + 90, "a drop holds the file in memory"
    finally:
        server.terminate()
        server.wait(timeout=10)
        shutil.rmtree(profile, ignore_errors=True)       # the disc is in it
