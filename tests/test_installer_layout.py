"""The one-slot layout and its installer, held where a build cannot see it
(#385, native/moy_installer).

A board whose table keeps one app slot beside `factory` has nothing but the
installer to boot when its slot does not, so every such board must build one
and put it in its cable image: board.toml's `[installer]` with a floor, its
build calling the installer's build and the merge's patch, its `[flash]`
otadata where its table has it. The build's own guard
(`tools/installer_build.py place`) holds the installer's size against its
partition; this file runs that guard on images made here.
"""

import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import board_config  # noqa: E402
import board_flash  # noqa: E402
import installer_build  # noqa: E402

TYPES = {"app": 0, "data": 1}
SUBTYPES = {"factory": 0x00, "ota_0": 0x10, "ota_1": 0x11, "ota": 0x00, "phy": 0x01,
            "nvs": 0x02, "coredump": 0x03, "fat": 0x81}


def _rows(board_dir):
    name = board_config.sdkconfig_get(board_dir, "CONFIG_PARTITION_TABLE_CUSTOM_FILENAME")
    (csv,) = (Path(board_dir) / "boards").glob("*/" + name)
    rows = []
    for line in csv.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            rows.append([f.strip() for f in line.split(",")])
    return rows


def _boards():
    out = []
    for toml in sorted((ROOT / "firmware").glob("*/board.toml")):
        d = toml.parent
        try:
            names = {r[0] for r in _rows(d)}
        except (KeyError, ValueError):
            continue
        if "factory" in names and "ota_0" in names and "ota_1" not in names:
            out.append(d)
    return out


ONE_SLOT = _boards()


def test_the_one_slot_boards_are_the_converted_ones():
    assert {d.name for d in ONE_SLOT} == {"esp32_p4_wifi6_touch_lcd_7b", "guition_jc3248w535",
                                         "guition_jc8012p4a1c", "lilygo_t_deck_plus_mainline",
                                         "m5stack_cores3_se", "elecrow_crowpanel_p4_10_1"}


@pytest.mark.parametrize("board_dir", ONE_SLOT, ids=lambda d: d.name)
def test_a_one_slot_board_builds_and_places_its_installer(board_dir):
    cfg = board_config.load(board_dir)
    inst = cfg.get("installer")
    assert inst is not None, "a one-slot table needs [installer]"
    assert int(inst.get("headroom_floor_kib", 0)) > 0
    assert inst.get("screen") in installer_build.SCREENS + (None,)
    assert inst.get("net") in installer_build.NETS + (None,)
    build = (board_dir / "build.sh").read_text()
    assert "moybyte_build_installer " in build and "moybyte_patch_makeimg_slot" in build
    rows = {r[0]: r for r in _rows(board_dir)}
    assert int(cfg["flash"]["otadata_offset"], 0) == int(rows["otadata"][3], 0)
    assert int(rows["factory"][3], 0) == 0x20000
    # the table and its signature sector sit below the first partition
    first = min(int(r[3], 0) for r in rows.values())
    assert board_flash.table_offset(board_dir) + 0x1000 <= first
    assert board_flash.table_offset(board_dir) in board_flash.PT_OFFSETS


def _merged(tmp_path, entries, offset=0x0, table_at=0x8000):
    table = b"".join(struct.pack("<HBBII16sI", 0x50AA, TYPES[k], SUBTYPES[s], o, n,
                                 name.encode(), 0) for name, k, s, o, n in entries)
    end = max(o + n for _n, _k, _s, o, n in entries)
    img = bytearray(b"\xff" * (end - offset))
    img[0] = 0xE9
    img[table_at - offset:table_at - offset + len(table)] = table
    path = tmp_path / "merged.bin"
    path.write_bytes(bytes(img))
    return path


ONE = [("nvs", "data", "nvs", 0x9000, 0x14000), ("otadata", "data", "ota", 0x1D000, 0x2000),
       ("factory", "app", "factory", 0x20000, 0x140000),
       ("ota_0", "app", "ota_0", 0x160000, 0x10000)]


def _board(tmp_path, floor_kib=256):
    d = tmp_path / "board"
    d.mkdir()
    (d / "board.toml").write_text('[board]\nota = "x"\nchip = "esp32s3"\n'
                                  '[flash]\noffset = "0x0"\n'
                                  '[installer]\nheadroom_floor_kib = %d\n' % floor_kib)
    return d


def test_the_installer_goes_into_factory(tmp_path):
    merged = _merged(tmp_path, ONE)
    inst = tmp_path / "inst.bin"
    inst.write_bytes(b"\xe9" + b"I" * 1000)
    installer_build.place(_board(tmp_path), merged, inst)
    data = merged.read_bytes()
    assert data[0x20000:0x20000 + 1001] == inst.read_bytes()
    assert data[0x20000 + 1001:0x160000] == b"\xff" * (0x140000 - 1001)


def test_an_installer_past_its_floor_fails_the_build(tmp_path):
    merged = _merged(tmp_path, ONE)
    inst = tmp_path / "inst.bin"
    inst.write_bytes(b"\xe9" * (0x140000 - 256 * 1024 + 1))
    with pytest.raises(SystemExit, match="floor"):
        installer_build.place(_board(tmp_path), merged, inst)
    inst.write_bytes(b"\xe9" * (0x140000 - 256 * 1024))
    installer_build.place(tmp_path / "board", merged, inst)


def test_a_table_with_two_slots_takes_no_installer(tmp_path):
    merged = _merged(tmp_path, ONE + [("ota_1", "app", "ota_1", 0x170000, 0x10000)])
    inst = tmp_path / "inst.bin"
    inst.write_bytes(b"\xe9")
    with pytest.raises(SystemExit, match="one-slot"):
        installer_build.place(_board(tmp_path), merged, inst)


def test_the_merge_patch_puts_the_os_in_ota_0():
    import patch_makeimg_slot
    stock = ("for part in table:\n"
             "    if part.type == gen_esp32part.DATA_TYPE and part.subtype == 0:\n"
             "        pass\n"
             "    elif part.type == gen_esp32part.APP_TYPE and offset_application == 0:\n"
             "        offset_application = part.offset\n")
    text = patch_makeimg_slot.patch_text(stock)
    assert patch_makeimg_slot.MARKER in text

    class P:
        def __init__(self, name, offset):
            self.type, self.subtype, self.name, self.offset = 0, 0x10, name, offset

    class G:
        DATA_TYPE, APP_TYPE = 1, 0

    for table, want in (([P("factory", 0x20000), P("ota_0", 0x160000)], 0x160000),
                        ([P("ota_0", 0x10000), P("ota_1", 0x690000)], 0x10000),
                        ([P("factory", 0x10000)], 0x10000)):
        env = {"table": table, "gen_esp32part": G, "offset_application": 0}
        exec(text, env)
        assert env["offset_application"] == want


def test_the_installer_says_what_it_reads_as_the_os_asks():
    """moy_net_port.c's moy_installer_speaks reads the factory app's version
    string through moy_ota.c's moy_installer_speaks_of: the vocabulary and
    the words the build writes."""
    port = (ROOT / "native" / "moy_net" / "moy_ota.c").read_text()
    assert '"moyinst1", 8' in port and '" card"' in port and '" net"' in port
    assert installer_build.speaks(None) == "moyinst1 card"
    assert installer_build.speaks("native") == "moyinst1 card net"
    assert '" hosted="' in port
    assert (installer_build.speaks("hosted", "2.12.12")
            == "moyinst1 card net hosted=2.12.12")


def test_a_hosted_installer_links_the_os_build_s_own_components(tmp_path):
    port = tmp_path / "port"
    for name in installer_build.HOSTED:
        (port / "managed_components" / name).mkdir(parents=True)
    (port / "managed_components" / installer_build.HOSTED[0] / "idf_component.yml"
     ).write_text("dependencies: {}\nversion: 2.12.12\n")
    comp = tmp_path / "components"
    assert installer_build.link_hosted(port, comp, True) == "2.12.12"
    assert sorted(p.name for p in comp.iterdir()) == sorted(installer_build.HOSTED)
    assert all((comp / n).resolve() == (port / "managed_components" / n).resolve()
               for n in installer_build.HOSTED)
    assert installer_build.link_hosted(port, comp, False) is None
    assert list(comp.iterdir()) == []
