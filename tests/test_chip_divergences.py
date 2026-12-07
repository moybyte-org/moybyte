"""Every chip branch in `native/` is named in docs/chip_divergences_2026-12.md.

The doc is the one place that says where the S3, the P4 and the C3 do the same
thing differently and whether anyone chose it. A branch on the chip added to
our C without a line there is the next divergence nobody decided, so a source
file outside the vendored trees that branches on `CONFIG_IDF_TARGET*`,
`__XTENSA__` or `__riscv` fails here until the doc names it, and a file the doc
names that no longer branches fails too.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "chip_divergences_2026-12.md"
NATIVE = ROOT / "native"

# Vendored trees: their fixes go to their upstream or our fork, and the doc's
# rows cover what they place and sync.
VENDORED = (
    "native/moy_wasm/wamr/",
    "native/moy_elf/elf_loader/",
    "native/moy_elf/patches/",
    "native/p4/moy_dsi/vendor/",
    "native/moycore/libmoy/",
    "native/moy_audio/libmoy/",
)
SUFFIXES = {".c", ".h", ".S", ".cmake", ".txt"}
BRANCH = re.compile(r"CONFIG_IDF_TARGET\w*|__XTENSA\w*__|__riscv\b")


def chip_branching_files():
    found = set()
    for path in NATIVE.rglob("*"):
        if path.suffix not in SUFFIXES or not path.is_file():
            continue
        rel = path.relative_to(ROOT).as_posix()
        if rel.startswith(VENDORED) or "/.staged/" in rel or "/build" in rel:
            continue
        if BRANCH.search(path.read_text(errors="replace")):
            found.add(rel)
    return found


def named_in_doc():
    section = DOC.read_text().split("## Every chip branch in `native/`", 1)[1]
    section = section.split("\n## ", 1)[0]
    return {p for p in re.findall(r"`(native/[^`]+)`", section)
            if not p.endswith("/")}


def test_every_chip_branch_in_native_is_named_in_the_divergence_doc():
    missing = sorted(chip_branching_files() - named_in_doc())
    assert not missing, (
        "these files branch on the chip and docs/chip_divergences_2026-12.md "
        "does not say what the branch is or whether it was decided: %s" % missing)


def test_the_doc_names_no_file_that_no_longer_branches():
    stale = sorted(named_in_doc() - chip_branching_files())
    assert not stale, "the doc names files with no chip branch: %s" % stale
