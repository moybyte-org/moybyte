"""An image's layout (tools/ota_layout.py): the partition table it needs, which
the build stamps, the publisher carries into the manifest and the kernel
compares with the table the board runs (moy_ota.h's moy_ota_needs). The
comparison and the notice are tests/test_moy_ota.py's and
tests/test_remote_update.py's; this file holds the id itself to the real
tables."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import ota_layout  # noqa: E402
from runtime import net_binding as nb  # noqa: E402

GEN = ROOT / "firmware" / "esp32_p4_wifi6_touch_lcd_7b" / ".build" / "esp-idf" / \
    "components" / "partition_table" / "gen_esp32part.py"
CSVS = sorted(ROOT.glob("firmware/*/boards/*/partitions*.csv"))


def _table(csv, tmp_path):
    out = tmp_path / (csv.stem + ".bin")
    subprocess.run([sys.executable, str(GEN), "--flash-size", "32MB", "-q",
                    str(csv), str(out)], check=True)
    return out.read_bytes()


@pytest.mark.skipif(not GEN.exists(), reason="no ESP-IDF checkout for gen_esp32part")
def test_every_board_s_table_has_one_id_in_both_languages(tmp_path):
    """The table ESP-IDF writes for each board's CSV, as the build does: the
    tool and the kernel agree, and a table that differs has another id."""
    assert CSVS
    ids = {}
    for csv in CSVS:
        table = _table(csv, tmp_path)
        lid = ota_layout.layout_of(table)
        assert lid and len(lid) == 16 and lid == nb._layout_of(table), csv
        area = ota_layout.layout_of(table, area=True)
        assert area == nb._layout_of(table, area=True) and area != lid, csv
        ids.setdefault(lid, set()).add(table[:table.index(b"\xeb\xeb")])
    assert all(len(tables) == 1 for tables in ids.values())
    assert len(ids) > 1


def test_the_stamp_adds_the_layout_and_keeps_the_identity(tmp_path):
    row = b"\xaa\x50\x00\x00" + (0x10000).to_bytes(4, "little") \
        + (0x100000).to_bytes(4, "little") + b"factory".ljust(16, b"\0") + b"\0" * 4
    table = tmp_path / "partition-table.bin"
    table.write_bytes(row.ljust(0xC00, b"\xff"))
    stamp = tmp_path / "ota_build.json"
    stamp.write_text(json.dumps({"board": "c3_zero", "version": 7}))
    assert ota_layout.main(["stamp", str(table), str(stamp)]) == 0
    doc = json.loads(stamp.read_text())
    assert doc == {"board": "c3_zero", "version": 7,
                   "layout": ota_layout.layout_of(table.read_bytes())}


def test_a_table_with_no_entry_is_no_stamp(tmp_path):
    table = tmp_path / "partition-table.bin"
    table.write_bytes(b"\xff" * 0xC00)
    stamp = tmp_path / "ota_build.json"
    stamp.write_text("{}")
    with pytest.raises(SystemExit):
        ota_layout.stamp(str(table), str(stamp))


def test_the_build_stamps_the_table_it_built():
    """Every board builds through moybyte_build_and_collect, which stamps its
    own partition table beside the app image."""
    lib = (ROOT / "tools" / "esp32_build_lib.sh").read_text()
    body = lib[lib.index("moybyte_build_and_collect() {"):]
    assert 'tools/ota_layout.py" stamp' in body[:body.index("\n}\n")]
    assert '"${bout}/partition_table/partition-table.bin" "${DIST_DIR}/ota_build.json"' in body
    assert '--board-dir "${SCRIPT_DIR}"' in body


@pytest.mark.parametrize("board,area", [("lilygo_t_deck_plus_mainline", True),
                                        ("esp32_p4_wifi6_touch_lcd_7b", True),
                                        ("elecrow_crowpanel_p4_10_1", True),
                                        ("esp32c3_zero", True),
                                        ("seeed_xiao_esp32s3_zero", False)])
def test_a_board_that_declares_a_code_area_stamps_it(tmp_path, board, area):
    """board.toml's [store] code_floor_kib or a `code` row in its table: the T-Deck's
    store has an area, the 32 MB Waveshare P4's is a partition of its own
    (native/moy_store/code_area.md), the C3 Zero's an area of its own
    services' chunks, the XIAO Zero has none."""
    row = b"\xaa\x50\x00\x00" + (0x10000).to_bytes(4, "little") \
        + (0x100000).to_bytes(4, "little") + b"factory".ljust(16, b"\0") + b"\0" * 4
    table = tmp_path / "partition-table.bin"
    table.write_bytes(row.ljust(0xC00, b"\xff"))
    stamp = tmp_path / "ota_build.json"
    stamp.write_text("{}")
    assert ota_layout.main(["stamp", str(table), str(stamp),
                            "--board-dir", str(ROOT / "firmware" / board)]) == 0
    assert json.loads(stamp.read_text())["layout"] == \
        ota_layout.layout_of(table.read_bytes(), area=area)


def test_the_floor_and_the_screen_name_one_installer():
    """The recovery floor's `update` word prints the page the update screen
    names (update_ui.install_address)."""
    sys.path.insert(0, str(ROOT / "runtime"))
    import update_ui
    floor = (ROOT / "native" / "moy_kernel" / "moy_recovery_floor.c").read_text()
    assert '#define K_INSTALL "%s"' % update_ui.install_address("stable") in floor
    assert '#define K_INSTALL_BETA "%s"' % update_ui.install_address("unstable") in floor
