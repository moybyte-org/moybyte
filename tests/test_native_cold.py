"""The units a board builds at -Os (native/moy_kernel/moy_cold.h): the store's
and the links' board sources, each with the header as its first include, and
nothing else in native/.

The images build -O2; these units wait on a card, a flash or a network, so
their level is image bytes in both OTA slots. A new file of either module
joins the set by including the header; a unit on a frame's path stays out,
and so do the radio link's owner (moy_link.c), its lanes (moy_radio.c),
which carry a match's inputs every frame, and the reliable lane's stream
(moy_radio_stream.c), which a beam pumps every frame. A grep, and the right one: what it holds is ROUTING,
which file takes which level."""

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NATIVE = os.path.join(ROOT, "native")
COLD = ("moy_store", "moy_net")
HOT = {"moy_net/moy_link.c", "moy_net/moy_radio.c", "moy_net/moy_radio_stream.c"}
INCLUDE = re.compile(r'^#\s*include\s+["<]([^">]+)[">]', re.M)


def _board_unit(name):
    return name.endswith(".c") and not name.startswith("fuzz_") \
        and not name.endswith(("_host.c", "_web.c"))


def _first_include(path):
    with open(path, encoding="utf-8") as f:
        m = INCLUDE.search(f.read())
    return m.group(1) if m else None


def test_the_store_and_the_links_build_their_board_units_at_os():
    for mod in COLD:
        for name in sorted(os.listdir(os.path.join(NATIVE, mod))):
            rel = mod + "/" + name
            if not _board_unit(name):
                continue
            first = _first_include(os.path.join(NATIVE, mod, name))
            if rel in HOT:
                assert first != "moy_cold.h", rel
            else:
                assert first == "moy_cold.h", rel


def test_no_other_unit_takes_the_level():
    for top, _dirs, files in os.walk(NATIVE):
        rel_dir = os.path.relpath(top, NATIVE).split(os.sep)[0]
        for name in files:
            if not name.endswith((".c", ".h")) or name == "moy_cold.h":
                continue
            with open(os.path.join(top, name), encoding="utf-8", errors="replace") as f:
                takes = "moy_cold.h" in INCLUDE.findall(f.read())
            if takes:
                assert rel_dir in COLD and os.path.dirname(os.path.relpath(
                    os.path.join(top, name), NATIVE)) == rel_dir, (top, name)


def test_every_o3_unit_stands_down_on_a_board_with_no_frame():
    """The XIAO Zero links the raster and draws nothing (MOY_NO_FRAME, its
    mpconfigboard.cmake): one unit whose -O3 forgets it costs that image tens
    of KB in each slot."""
    found = []
    for top, _dirs, files in os.walk(NATIVE):
        if ".staged" in top:
            continue
        for name in files:
            if not name.endswith((".c", ".h")):
                continue
            path = os.path.join(top, name)
            with open(path, encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
            for i, line in enumerate(lines):
                if re.match(r'#\s*pragma GCC optimize\("O3"\)', line):
                    found.append(os.path.relpath(path, NATIVE))
                    assert "MOY_NO_FRAME" in lines[i - 1], path
    assert "moy_gfx/moy_path.c" in found and "moycore/libmoy_p8_binding.c" in found
    cmake = os.path.join(ROOT, "firmware", "seeed_xiao_esp32s3_zero", "boards",
                         "MOYBYTE_ZERO", "mpconfigboard.cmake")
    with open(cmake, encoding="utf-8") as f:
        assert re.search(r"^\s*MOY_NO_FRAME=1$", f.read(), re.M)
