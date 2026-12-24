"""Retro's page of licences (experiments/retro_go/port/reader.h, the
library's last row): the lines a text file of the cart's is read as, built
here over a file in memory."""

import ctypes
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RETRO = os.path.join(ROOT, "experiments", "retro_go")
HARNESS = r"""
#include "reader.h"
static const char *text; static int32_t length;
static int32_t reader_get(int32_t off, char *buf, int32_t n) {
    if (off >= length) return 0;
    if (n > length - off) n = length - off;
    memcpy(buf, text + off, (size_t)n);
    return n;
}
void h_open(const char *t, int32_t n) { text = t; length = n; reader_open(); }
int32_t h_line(int32_t off, char *out, int *x) { return reader_line(off, out, x); }
int32_t h_back(int32_t off) { return reader_back(off); }
"""


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        pytest.skip("no C compiler (tried $CC, cc, gcc)")
    tmp = tmp_path_factory.mktemp("retro_reader")
    (tmp / "h.c").write_text(HARNESS)
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O1", "-shared", "-fPIC", "-I",
                    os.path.join(RETRO, "port"), str(tmp / "h.c"), "-o", str(tmp / "h.so")], check=True)
    return ctypes.CDLL(str(tmp / "h.so"))


def read(lib, text):
    """[(the offset, its indent, the line)] of the whole of `text`."""
    data = text.encode()
    lib.h_open(data, len(data))
    lib.kept = data
    out, off, buf, x = [], 0, ctypes.create_string_buffer(64), ctypes.c_int()
    while True:
        nxt = lib.h_line(off, buf, ctypes.byref(x))
        if nxt == off:
            return out
        out.append((off, x.value, buf.value.decode()))
        off = nxt


def test_a_paragraph_is_filled_and_an_address_stands_alone(lib):
    got = read(lib, "Its complete source is one file in the\nsame release:\n\n"
                    "  https://os.moybyte.com/releases/carts/retro-v1/a.tar.gz\n  12 bytes\n"
                    "\n====\nA title\n====\nnaïve ©\n")
    assert [(x, t) for _o, x, t in got] == [
        (0, "Its complete source is one file in the"), (0, "same release:"), (0, ""),
        (1, "https://os.moybyte.com/releases/carts/"), (1, "retro-v1/a.tar.gz 12 bytes"), (0, ""),
        (0, "===="), (0, "A title"), (0, "===="), (0, "na?ve ?")]


def test_every_line_of_the_real_files_fits_and_goes_back(lib):
    for name in ("SOURCE.txt", "LICENSES.txt"):
        path = os.path.join(RETRO, "retro_go.moy", name)
        if not os.path.isfile(path):
            continue                    # LICENSES.txt is made (licences.py)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        got = read(lib, text)
        assert all(x + len(t) <= 39 for _o, x, t in got)
        assert "".join(t for _o, _x, t in got).replace(" ", "").replace("=", "") == "".join(
            c if ord(c) < 128 else "?" for c in text if c not in " \n=")
        for (before, _x, _t), (off, _x2, _t2) in zip(got[:400], got[1:400]):
            assert lib.h_back(off) == before
    assert lib.h_back(0) == 0
