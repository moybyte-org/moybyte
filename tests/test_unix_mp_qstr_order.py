"""The firmware's qstr pools are sorted by hash, and every name is found there.

`tools/patch_qstr_hash_order.py` writes both ROM pools (the C build's and the
frozen modules') in the order of their hashes and searches the hashes, where
stock bisects the strings in flash. A pool left in another order would not
fail: a name's lookup would miss it and intern a second copy in RAM, a
name's qstr no longer the one the frozen code compares by.
"""

import os
import re
import subprocess

import pytest

from unix_mp import require_unix_mp

WHY = "The qstr pools' order is the build's: only a built interpreter has it."

PROBE = r"""
import micropython, sys
class O: pass
micropython.qstr_info()
with open(sys.argv[1], "rb") as fh:
    for line in fh:
        hasattr(O, bytes(int(line[i:i + 2], 16) for i in range(0, len(line) - 1, 2)).decode())
micropython.qstr_info()
hasattr(O, "not_a_name_" + "of_the_build")
micropython.qstr_info()
"""


def _build(board_model):
    return os.path.dirname(require_unix_mp(board_model=board_model, why=WHY))


def _pool(text, start):
    body = text[text.index(start) + len(start):]
    return body[:body.index("};")]


def _frozen(build):
    """(hashes, names) of the frozen modules' pool, in its order."""
    with open(os.path.join(build, "frozen_content.c"), encoding="utf-8") as fh:
        text = fh.read()
    hashes = [int(n) for n in re.findall(r"\d+", _pool(text, "mp_qstr_frozen_const_hashes[] = {"))]
    pool = _pool(text, "mp_qstr_frozen_const_pool = {")
    assert "2, // is_sorted, by hash" in pool
    names = [bytes(int(x, 16) for x in re.findall(r"\\x([0-9a-f]{2})", s))
             for s in re.findall(r'^        "(.*)",$', pool, re.M)]
    return hashes, names


def _c_build(build):
    """(hashes, names) of the C build's own sorted pool, in its order."""
    with open(os.path.join(build, "genhdr", "qstrdefs.generated.h"), encoding="utf-8") as fh:
        rows = re.findall(r'^QDEF1\(\w+, (\d+), (\d+), "(.*)"\)$', fh.read(), re.M)
    names = []
    for _hash, n, s in rows:
        raw = re.sub(rb"\\x([0-9a-f]{2})", lambda m: bytes([int(m.group(1), 16)]), s.encode())
        if b"\\" not in raw:
            assert len(raw) == int(n), s
            names.append(raw)
    return [int(h) for h, _n, _s in rows], names


@pytest.mark.parametrize("board_model", [False, True])
def test_every_name_of_the_build_is_found_where_it_is(board_model, tmp_path):
    build = _build(board_model)
    names = []
    for hashes, got in (_frozen(build), _c_build(build)):
        assert len(hashes) > 100 and hashes == sorted(hashes)
        names += got
    listed = tmp_path / "names"
    listed.write_text("".join(n.hex() + "\n" for n in names))
    probe = tmp_path / "probe.py"
    probe.write_text(PROBE)
    out = subprocess.run([os.path.join(build, "micropython"), str(probe), str(listed)],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    before, after, one_more = (int(n) for n in re.findall(r"n_qstr=(\d+)", out.stdout))
    assert after == before, "%d of %d names were interned a second time" % (after - before, len(names))
    assert one_more == before + 1
