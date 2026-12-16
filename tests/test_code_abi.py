"""tools/code_abi.py: the saved copies' tag moves with the sources their
machine code depends on and with nothing else."""

import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "code_abi", Path(__file__).resolve().parents[1] / "tools" / "code_abi.py")
code_abi = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(code_abi)


def _tree(tmp_path):
    mpy, board = tmp_path / "mpy", tmp_path / "board"
    for rel, text in (("py/nativeglue.h", "} mp_fun_table_t;\n"), ("py/obj.h", "obj\n"),
                      ("py/emitnative.c", "emit\n"), ("py/gc.c", "gc\n"),
                      ("py/runtime.c", "runtime\n"),
                      ("ports/esp32/mpconfigport.h", "port\n")):
        (mpy / rel).parent.mkdir(parents=True, exist_ok=True)
        (mpy / rel).write_text(text)
    (board / "boards" / "B").mkdir(parents=True)
    (board / "boards" / "B" / "mpconfigboard.h").write_text("board\n")
    (board / "main.c").write_text("main\n")
    return mpy, board


def test_the_tag_moves_with_the_table_the_emitter_and_the_configuration(tmp_path):
    mpy, board = _tree(tmp_path)
    t0 = code_abi.tag(str(mpy), str(board))
    assert t0 == code_abi.tag(str(mpy), str(board))
    for f in (mpy / "py/nativeglue.h", mpy / "py/emitnative.c",
              mpy / "ports/esp32/mpconfigport.h", board / "boards/B/mpconfigboard.h"):
        before = f.read_text()
        f.write_text(before + "x\n")
        assert code_abi.tag(str(mpy), str(board)) != t0, f
        f.write_text(before)
    assert code_abi.tag(str(mpy), str(board)) == t0


def test_the_tag_keeps_through_what_only_moves_the_image(tmp_path):
    mpy, board = _tree(tmp_path)
    t0 = code_abi.tag(str(mpy), str(board))
    (mpy / "py/gc.c").write_text("gc, grown\n")
    (mpy / "py/runtime.c").write_text("runtime, longer\n")
    (board / "main.c").write_text("main, moved\n")
    assert code_abi.tag(str(mpy), str(board)) == t0


def test_the_header_is_written_only_when_it_changes(tmp_path):
    mpy, board = _tree(tmp_path)
    out = tmp_path / "moy_code_abi.gen.h"
    assert code_abi.main(["code_abi", str(mpy), str(board), str(out)]) == 0
    text = out.read_text()
    assert "#define MOY_CODE_ABI 0x%08xu" % code_abi.tag(str(mpy), str(board)) in text
    mtime = out.stat().st_mtime_ns
    assert code_abi.main(["code_abi", str(mpy), str(board), str(out)]) == 0
    assert out.stat().st_mtime_ns == mtime
