"""tools/patch_native_in_place.py: the loader runs mapped native code where
the port answers an address for it, the saver aligns it; all or nothing,
once."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import patch_native_in_place as P  # noqa: E402


def _tree(root, skip=None):
    path = root / P.FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("// head\n" + "".join(old + "// between\n" for old, _new in P.EDITS
                                          if old != skip) + "// tail\n")
    return path


def test_each_edit_lands_once_and_a_second_run_changes_nothing(tmp_path):
    path = _tree(tmp_path)
    assert P.apply(str(tmp_path)) == "patched"
    text = path.read_text()
    for _old, new in P.EDITS:
        assert new in text
    assert "MP_PLAT_EXEC_ROM(rom, fun_data_len)" in text
    assert "if (!in_place) {" in text
    assert P.apply(str(tmp_path)) == "already"
    assert path.read_text() == text


def test_a_tree_missing_one_stock_text_is_left_untouched(tmp_path):
    path = _tree(tmp_path, skip=P.COMMIT_OLD)
    before = path.read_text()
    assert P.apply(str(tmp_path)) is None
    assert path.read_text() == before


def test_only_a_native_python_function_is_offered():
    """Viper and inline assembler may carry rodata, BSS and relocations
    written at load: only MP_CODE_NATIVE_PY's code is ever run in place."""
    assert "if (kind == MP_CODE_NATIVE_PY) {\n            rom = mp_reader_try_read_rom" in P.LOAD_NEW


def test_the_boards_that_run_it_in_place_build_with_the_patch():
    """A board header that names the loader's hook takes the patch, and
    names it only beside MOY_CODE_SAVE (the copies it runs are its own)."""
    root = Path(__file__).resolve().parent.parent
    for h in sorted(root.glob("firmware/*/boards/*/mpconfigboard.h")):
        text = h.read_text()
        if "MP_PLAT_EXEC_ROM" not in text:
            continue
        build = (h.parents[2] / "build.sh").read_text()
        assert "\nmoybyte_patch_native_in_place\n" in build, h
        block = text[text.index("#if MOY_CODE_SAVE\n"):]
        assert block.index("MP_PLAT_EXEC_ROM") < block.index("#endif"), h
