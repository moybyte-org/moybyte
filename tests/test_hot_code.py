"""tools/hot_code.py: the S3's packed hot code (native/moy_kernel/moy_hot.ld)
and the board build's check of it, on symbol tables made here (CI's host lane
links no board image)."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import hot_code  # noqa: E402

LO, HI = 0x42000020, 0x42015000


def test_the_list_round_trips_through_its_linker_text():
    text = hot_code.render(["gc_alloc", "qstr_hash", "gc_alloc"], "a test")
    assert hot_code.names_in(text) == ["gc_alloc", "qstr_hash"]
    assert "*(.literal.gc_alloc .literal.qstr_hash)" in text
    assert "*(.text.gc_alloc .text.qstr_hash)" in text
    # the literals come before the code they serve: an L32R reaches back
    assert text.index(".literal.gc_alloc") < text.index(".text.gc_alloc")
    assert "_moy_hot_text_end = ABSOLUTE(.);" in text
    assert "_moy_hot_rodata_end = ABSOLUTE(.);" in text


def test_the_checked_in_list_is_the_tools_own_rendering():
    """moy_hot.ld is written by the tool and never by hand, so the tree's
    copy renders again to itself from its own names."""
    text = (ROOT / "native" / "moy_kernel" / "moy_hot.ld").read_text()
    names = hot_code.names_in(text)
    assert len(names) > 100
    what = text.replace("\n * ", " ").split("sampled profile of ", 1)[1].split(";", 1)[0]
    assert hot_code.render(names, what) == text


def test_a_build_with_every_listed_function_packed_passes():
    funcs = {"gc_alloc": [0x42000100], "qstr_hash": [0x42004000],
             "cold": [0x42200000]}
    errors, inside, flash = hot_code.verdict(["gc_alloc", "qstr_hash"], funcs, LO, HI)
    assert errors == [] and inside == 2 and flash == 2


def test_a_listed_function_left_outside_the_region_fails_the_build():
    funcs = {"gc_alloc": [0x42000100], "qstr_hash": [0x42204000]}
    errors, _, _ = hot_code.verdict(["gc_alloc", "qstr_hash"], funcs, LO, HI)
    assert any("outside the packed region (qstr_hash)" in e for e in errors)


def test_a_list_the_code_has_moved_away_from_fails_the_build():
    """Names the image no longer has in flash (renamed, inlined, moved to
    IRAM) leave the region short of the list, and past MIN_SHARE the build
    says to write the list again."""
    listed = ["f%d" % i for i in range(10)]
    funcs = {"f0": [0x42000100], "f1": [0x40380000]}
    errors, inside, _ = hot_code.verdict(listed, funcs, LO, HI)
    assert inside == 1
    assert any("write the list again" in e for e in errors)
    # an image that only packs (no PSRAM pages, a Zero without the console's
    # code) is held to the placement alone
    errors, _, _ = hot_code.verdict(listed, funcs, LO, HI, served=False)
    assert errors == []


def test_an_image_without_the_region_fails_the_build():
    errors, _, _ = hot_code.verdict(["gc_alloc"], {}, LO, None)
    assert errors and "no packed region" in errors[0]


PAGES = """
#include <stdio.h>
#include "moy_hot.h"
int main(void) {
    unsigned lo, hi;
    while (scanf("%x %x", &lo, &hi) == 2) printf("%u\\n", (unsigned)moy_hot_pages(lo, hi));
}
"""


def test_a_last_page_that_holds_little_is_not_copied(tmp_path):
    """What the console copies (moy_hot.h's moy_hot_pages, compiled here) and what a build says it does
    (hot_code.pages) are one count: 64 KB of PSRAM went for 32 bytes past a page once."""
    cases = [((0x3C370120, 0x3C3C0020), (6, 5, 0x20)),          # the 32 bytes
             ((0x3C370120, 0x3C3C0000), (5, 5, 0x10000)),       # none past the page
             ((0x3C370120, 0x3C3C1FFF), (6, 5, 0x1FFF)),
             ((0x3C370120, 0x3C3C2000), (6, 6, 0x2000)),
             ((0x42000020, 0x4201671F), (2, 2, 0x671F)),
             ((0x42000020, 0x42000100), (1, 1, 0x100))]         # the only page
    for (lo, hi), want in cases:
        assert hot_code.pages(lo, hi) == want
    cc = shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        pytest.skip("no C compiler")
    (tmp_path / "p.c").write_text(PAGES)
    subprocess.run([cc, "-I", str(ROOT / "native" / "moy_kernel"), "-o", str(tmp_path / "p"), str(tmp_path / "p.c")], check=True)
    got = subprocess.run([str(tmp_path / "p")], input="".join("%x %x\n" % c for c, _ in cases),
                         capture_output=True, text=True, check=True).stdout.split()
    assert [int(x) for x in got] == [want[1] for _, want in cases]


def test_a_build_that_only_packs_records_no_pages():
    marks = {"_text_start": LO, "_moy_hot_text_end": HI, "_flash_rodata_start": 0x3C370120, "_moy_hot_rodata_end": 0x3C3C0020}
    assert hot_code.served({}, marks) == {}
    assert hot_code.served({"moy_hot_boot": [LO]}, marks)["read-only data"] == (6, 5, 0x20)
