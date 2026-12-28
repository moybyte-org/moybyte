"""What a bench image's kernel trusts the bench key for (tools/bench_keys.py):
a compiled module, and nothing that installs or lists. native/moy_net built as
such an image builds it, MOY_OTA_BENCH_KEY set to a key of this file's, takes
the place of the host's own; the updater and the Zero's flow over it are the
real ones."""

import os
import ctypes
import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for d in ("tools", "device", "tests"):
    sys.path.insert(0, str(ROOT / d))

import ota_sign                                             # noqa: E402
from runtime import app_perms, cart_index, host_native, native_build  # noqa: E402
from runtime import net_binding as nb                       # noqa: E402
from ota_http import Server                                 # noqa: E402
import zero_host                                            # noqa: E402
from test_moy_ota import _manifest, _route_manifest, app_image, board  # noqa: E402,F401
from test_ota_signing import TEST_D, TEST_KEYS, TEST_N      # noqa: E402
from test_signed_native import MODULE, _sign                # noqa: E402

import elf_cart                                             # noqa: E402

RELEASE = tuple(bytes.fromhex(h) for h, _e in ota_sign.public_keys())


def _by_bench(payload):
    block = ota_sign.rsa_check.block(hashlib.sha256(payload).digest(), 256)
    return "%0512x" % pow(int.from_bytes(block, "big"), TEST_D, TEST_N)


@pytest.fixture(scope="module")
def bench_lib():
    """moy_net alone, its own names bound to itself; what it asks of the other
    modules the host's one library answers, linked to it: names loaded for the
    whole process would answer for every library a later test builds."""
    whole = host_native.build()
    if whole is None:
        pytest.skip("no C compiler for the host build")
    parts, cflags, _link = host_native.parts(False, None)
    dirs = sorted({d for p in parts for d in p.dirs})
    path = native_build.build_parts(
        "moynetbench", [nb.PART], host_native.CACHE,
        cflags=host_native.CFLAGS + cflags + [f for d in dirs for f in ("-I", d)]
        + ['-DMOY_OTA_BENCH_KEY="%0512x"' % TEST_N], link_flags=["-Wl,-Bsymbolic", str(whole)])
    host = ctypes.CDLL(whole)

    class Lib(ctypes.CDLL):
        def __getattr__(self, name):
            try:
                return ctypes.CDLL.__getattr__(self, name)
            except AttributeError:
                return getattr(host, name)
    lib = Lib(path)
    for name, args, res in nb._SIGS:
        fn = getattr(lib, name)
        fn.argtypes, fn.restype = args, res
    return lib


@pytest.fixture
def bench(bench_lib):
    was, nb._LIB[0] = nb._lib(), bench_lib
    yield
    nb._LIB[0] = was


def test_a_module_signed_with_the_bench_key_runs(bench):
    signed = _sign(MODULE, "esp32s3")
    scheme = elf_cart.sig_scheme()
    assert nb.ota_admit_module(signed, scheme, "esp32s3", False)[0] is None
    assert nb.ota_signed_tail(signed[-app_perms.TAIL:]) is True
    changed = signed[:9] + b"x" + signed[10:]
    assert nb.ota_admit_module(changed, scheme, "esp32s3", False)[0] == "bad signature"


def test_the_keys_of_a_manifest_and_an_index_are_the_releases(bench):
    assert nb.ota_keys() == RELEASE
    text = b"what an update or a list of carts says"
    assert nb.ota_verify(text, _by_bench(text), TEST_KEYS) is True
    assert nb.ota_verify(text, _by_bench(text)) is False
    data = b'{"format": "moybyte-carts", "carts": []}'
    sig = _by_bench(ota_sign.INDEX_SCHEME + data)
    signed = data[:-1] + ota_sign.INDEX_TAIL + sig.encode() + b'"}\n'
    with pytest.raises(cart_index.InstallError, match="signature"):
        cart_index.check_signature(signed, "https://x.invalid/i.json")


@pytest.mark.parametrize("block, canon, judge", [
    ("c6", ota_sign.canonical_c6, nb.ota_judge_c6),
    ("installer", ota_sign.canonical_installer, nb.ota_judge_installer)])
def test_a_radio_or_installer_image_is_not_taken_on_it(bench, block, canon, judge):
    m = {"board": "xiao_zero", block: {"version": 9, "hosted": "2.12.12", "speaks": "1.1.0", "size": 9,
                                       "sha256": "ab" * 32, "url": "https://x.invalid/b.bin"}}
    m["c6_sig2" if block == "c6" else "installer_sig"] = _by_bench(canon(m))
    text = json.dumps(m).encode()
    assert judge(text, True, TEST_KEYS) is None
    assert "bad" in judge(text, True)


def _offered(board, srv):
    """The channel offers an image under a manifest the bench key signed."""
    blob = app_image(4096 * 2)
    m = _manifest(board.mod, blob, srv.url("/fw.bin"))
    m["sig"] = _by_bench(ota_sign.canonical(m))
    srv.routes["/fw.bin"] = (200, {}, blob)
    _route_manifest(srv, "/l.json", m)
    board.u._manifest_source = lambda channel=None: (srv.url("/l.json"), False)
    board.u.poll_online = lambda: True


def test_the_updater_refuses_a_manifest_the_bench_key_signed(bench, board):
    with Server() as srv:
        _offered(board, srv)
        assert board.u.check_online("stable") is None
        assert board.u.error == "bad signature"
        nb._trust(TEST_KEYS)                    # the same one, where the key is trusted
        assert board.u.check_online("stable")["url"] == srv.url("/fw.bin")


def test_a_zero_refuses_it_and_writes_nothing(bench, board):
    """A Zero has no installer behind its own check: this one is the gate."""
    with Server() as srv:
        _offered(board, srv)
        z = zero_host.ZeroUpdate(board.u)
        assert z.request("download")[0] is True
        for _ in range(8):
            z.step()
        assert z.state == "error" and z.error == "bad signature"
        assert "/fw.bin" not in [p for p, _h in srv.seen]
    assert nb._slot()[0] == b""


def test_no_test_loads_a_library_for_the_whole_process():
    """A library loaded so answers for each later library's own names: theirs
    read its tables with their sizes, and a test in another file crashes."""
    word = "RTLD_" + "GLOBAL"
    here = os.path.dirname(os.path.abspath(__file__))
    found = [f for f in sorted(os.listdir(here)) if f.endswith(".py")
             and word in open(os.path.join(here, f), encoding="utf-8").read()]
    assert not found, "%s in %s: link the library instead" % (word, found)
