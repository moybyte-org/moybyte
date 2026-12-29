"""A damaged deflate stream ends where a code of it names nothing.

uzlib's symbol decoder answers an error under 0, which its caller took for a
literal byte, or for a distance's index ahead of its table
(tools/patch_uzlib_codes.py). A dynamic block may leave codes unused, so a
stream can hold one: here its length tree's, then its distance tree's.
"""

import subprocess

import pytest

from unix_mp import require_unix_mp

READ = r'''
import binascii, deflate, io, sys
z = io.BytesIO(binascii.unhexlify(sys.argv[1]))
got = b""
try:
    with deflate.DeflateIO(z, deflate.RAW) as d:
        while True:
            c = d.read(1)
            if not c:
                break
            got += c
    print("END", got)
except OSError:
    print("REFUSED", got)
'''


class _Bits:
    def __init__(self):
        self.v = self.n = 0

    def low(self, v, n):
        self.v |= v << self.n
        self.n += n

    def code(self, s):
        for c in s:
            self.low(int(c), 1)

    def bytes(self):
        return self.v.to_bytes(self.n // 8 + 1, "little")


def _block(lengths, dist, body):
    """A last dynamic block: `lengths` {literal or length symbol: 1 or 2},
    one distance code of `dist` bits, then the codes `body`."""
    b = _Bits()
    top = max(lengths) + 1
    b.low(1, 1), b.low(2, 2), b.low(top - 257, 5), b.low(0, 5), b.low(14, 4)
    order = (16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1)
    for s in order:
        b.low(2 if s in (0, 1, 2, 18) else 0, 3)
    codes = {0: "00", 1: "01", 2: "10"}
    for s in range(top):
        b.code(codes[lengths.get(s, 0)])
    b.code(codes[dist])
    b.code(body)
    return b.bytes() + bytes(16)


# "A" and the block's end, and with them a length of 3
TWO = {65: 1, 256: 2}                   # A 0, end 10, and 11 names nothing
THREE = {65: 2, 256: 2, 257: 2}         # A 00, end 01, length 3 10, and 11 names nothing


@pytest.mark.parametrize("name, stream, want", [
    ("whole", _block(TWO, 1, "0010"), "END b'AA'"),
    ("a length", _block(TWO, 1, "00" + "1" * 40), "REFUSED b'AA'"),
    ("a match", _block(THREE, 1, "00" + "10" + "0" + "01"), "END b'AAAA'"),
    ("a distance", _block(THREE, 1, "00" + "10" + "1" * 40), "REFUSED b'A'"),
], ids=("whole", "a length", "a match", "a distance"))
@pytest.mark.parametrize("board_model", (False, True))
def test_a_code_that_names_nothing_ends_the_stream(name, stream, want, board_model):
    exe = require_unix_mp(board_model=board_model)
    run = subprocess.run([exe, "-c", READ, stream.hex()], capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == want, name
