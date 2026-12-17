"""tools/new_board.py: a board made from a saved answer file in a copy of the
tree validates, takes the answers, and joins the tables every board joins."""

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ANSWERS = ROOT / "tests/fixtures/new_board/cores3_twin.toml"
sys.path.insert(0, str(ROOT / "tools"))

import board_caps  # noqa: E402
import board_config  # noqa: E402
import new_board  # noqa: E402


def _copy(tmp_path):
    """The tracked tree, copied and added to a repository of its own: the tool
    edits the tables it joins and reads the twin through git."""
    files = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], check=True,
                           capture_output=True).stdout.decode().split("\0")
    dst = tmp_path / "tree"
    for f in filter(None, files):
        src = ROOT / f
        if src.is_file():
            (dst / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst / f)
    for cache in ("host", "host_audio", "host_wamr", "unix_micropython"):
        if (ROOT / ".build" / cache).exists():      # the host builds, shared as a worktree's are
            (dst / ".build").mkdir(exist_ok=True)
            (dst / ".build" / cache).symlink_to((ROOT / ".build" / cache).resolve())
    subprocess.run(["git", "init", "-q", str(dst)], check=True)
    subprocess.run(["git", "-C", str(dst), "add", "-A"], check=True)
    return dst


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    root = _copy(tmp_path_factory.mktemp("new_board"))
    a = new_board.ask(str(ANSWERS))
    tid, dst, changed, generate, kept = new_board.make(root, a)
    return root, a, tid, dst, changed, generate


def test_the_twin_is_the_board_the_answers_describe(made):
    root, a, tid, dst, _changed, generate = made
    assert tid == "cores3" and generate
    assert dst == root / "firmware/example_s3"
    assert board_config.load(dst)["board"]["ota"] == "example"
    assert board_config.load(dst)["flash"]["image"] == "dist/example/moybyte_example.bin"
    assert board_caps.board_dirs(root)["example"] == str(dst)


def test_the_board_validates_and_takes_its_answers(made):
    root, a, _tid, dst, _changed, _generate = made
    caps = new_board.validate(dst)
    assert {"check:touch", "check:panel", "check:card", "check:battery"} <= caps
    prof = board_config.profile(dst)
    assert prof["touch"]["kind"] == board_config.TOUCH_KINDS["ft6x36"]
    assert prof["speaker"]["codec"] == board_config.CODECS["aw88298"]
    _chip, unused, rows = board_config.hardware(dst)
    spi = next(r for r in rows if r["name"] == "spi2")
    assert sorted(spi["pins"]) == [3, 4, 35, 36, 37]
    assert 10 in next(r for r in rows if r["name"] == "i2c0")["pins"]
    h = next(dst.glob("boards/MOYBYTE_EXAMPLE/mpconfigboard.h")).read_text()
    assert '"example"' in h and "MOY_INPUT_PAD3" in h and "MOY_LCD_PANEL_ILI9342" in h
    assert (dst / "boards/MOYBYTE_EXAMPLE/partitions-moybyte-example.csv").exists()
    assert "partitions-moybyte-example.csv" in (dst / "boards/MOYBYTE_EXAMPLE/sdkconfig.board").read_text()


def test_the_board_joins_the_tables(made):
    root, _a, _tid, _dst, changed, _generate = made
    for rel in ("tests/test_board_routing.py", "tests/test_board_pass.py", "tools/make_licences.py",
                "tools/publish_firmware_release.py", "tests/test_site_flash.py",
                "tests/test_installer_layout.py", "tests/test_store_image.py",
                "device/moy_ota.py", "native/moy_play/moy_play.h", "Makefile",
                "runtime/system/licences.py", "tools/board_pass.py",
                "tests/test_mem_ledger.py"):
        assert rel in changed, rel
    assert (root / "native/moy_play/moy_play.h").read_text().count('X("example",') == 2
    assert "firmware-build-example:" in (root / "Makefile").read_text()
    bp = (root / "tools/board_pass.py").read_text()
    assert re.search(r'PAIR_CONSOLES = \([^)]*"example"', bp)
    assert re.search(r'SUITE_TARGET_S = \{b: [^(]*\([^)]*"example"', bp)
    # The licences test that reads the boards; the page's own tests need a
    # MicroPython tree the copy does not have.
    out = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                          "-p", "no:xdist", "tests/test_board_toml.py", "tests/test_board_routing.py",
                          "tests/test_board_pass.py",
                          "tests/test_licences.py::test_a_vendored_modules_parts_name_the_boards_that_compile_it",
                          "tests/test_firmware_release.py", "tests/test_site_flash.py",
                          "tests/test_installer_layout.py", "tests/test_store_image.py",
                          "tests/test_shares.py", "tests/test_mem_ledger.py",
                          "tests/test_board_caps.py"],
                         cwd=root, capture_output=True, text=True)
    assert out.returncode == 0, out.stdout[-3000:]


def test_a_part_with_no_driver_names_the_step(tmp_path):
    a = new_board.ask(str(ANSWERS))
    a["touch"] = {"kind": "cst816"}
    with pytest.raises(new_board.Refused, match="needs a driver: .* step 10"):
        new_board.check(ROOT, a)
    a = new_board.ask(str(ANSWERS))
    a["board"]["id"] = "cores3"
    with pytest.raises(new_board.Refused, match="already cores3"):
        new_board.check(ROOT, a)
