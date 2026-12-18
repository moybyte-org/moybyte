"""tools/hot_code.py: the S3's packed hot code (native/moy_kernel/moy_hot.ld)
and the board build's check of it, on symbol tables made here (CI's host lane
links no board image)."""

import sys
from pathlib import Path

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
