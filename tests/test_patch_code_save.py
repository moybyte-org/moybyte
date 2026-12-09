"""tools/patch_code_save.py: the save fields on RAM-compiled code alone, all
or nothing, once."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import patch_code_save as P  # noqa: E402


def _tree(root, skip=None):
    for name, edits in P.EDITS:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("// head\n" + "".join(old for old, _new in edits if old != skip) + "// tail\n")


def test_each_edit_lands_once_and_a_second_run_changes_nothing(tmp_path):
    _tree(tmp_path)
    assert P.apply(str(tmp_path)) == "patched"
    texts = {name: (tmp_path / name).read_text() for name, _e in P.EDITS}
    for name, edits in P.EDITS:
        for old, new in edits:
            assert new in texts[name]
    assert "!MOY_CODE_SAVE" in texts["py/emitglue.h"] and "!MOY_CODE_SAVE" in texts["py/objfun.c"]
    assert P.apply(str(tmp_path)) == "already"
    assert {name: (tmp_path / name).read_text() for name, _e in P.EDITS} == texts


def test_a_tree_missing_one_stock_text_is_left_untouched(tmp_path):
    _tree(tmp_path, skip=P.TOOL_MIN_OLD)
    before = {name: (tmp_path / name).read_text() for name, _e in P.EDITS}
    assert P.apply(str(tmp_path)) is None
    assert {name: (tmp_path / name).read_text() for name, _e in P.EDITS} == before


def test_a_file_written_afresh_by_another_patch_takes_its_edit_again(tmp_path):
    """The native-lines patch writes py/emitnative.c from the checkout on
    every build: its edit lands again while the other files keep theirs."""
    _tree(tmp_path)
    assert P.apply(str(tmp_path)) == "patched"
    (tmp_path / "py/emitnative.c").write_text("// head\n" + P.LINES_OLD + "// tail\n")
    assert P.apply(str(tmp_path)) == "patched"
    assert P.LINES_NEW in (tmp_path / "py/emitnative.c").read_text()
    assert P.apply(str(tmp_path)) == "already"
