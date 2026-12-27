"""The image ledger: a link map and an ELF read into parts, and the ledger
written from records and checked against them (tools/image_ledger.py)."""

import os
import struct
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import image_ledger as il                                         # noqa: E402

TDECK = os.path.join(ROOT, "firmware", "lilygo_t_deck_plus_mainline")

MAP = """\
Archive member included to satisfy reference by file (symbol)

 .rodata        0x00000000     0x9999 never/counted.o

Linker script and memory map

.flash.text     0x42000020      0x100
 .text.mp_execute_bytecode
                0x42000020       0x60 esp-idf/main/libmain.a(vm.c.obj)
 .text.moy_ui_draw
                0x42000080       0x40 CMakeFiles/micropython.elf.dir/work/x/firmware/b/native/.staged/moy_ui/moy_ui.c.obj
                0x42000080                moy_ui_draw
 *fill*         0x420000c0       0x20
 .text.esf_buf_alloc
                0x420000e0       0x40 /idf/components/esp_wifi/lib/esp32s3/libpp.a(esf_buf.o)

.flash.rodata   0x3c000020      0x200
 .rodata        0x3c000020       0x80 CMakeFiles/micropython.elf.dir/work/x/firmware/b/native/.staged/moy_web/moy_web_blob.gen.c.obj
 .rodata.mp_qstr_frozen_const_pool
                0x3c0000a0       0x60 esp-idf/main/libmain.a(frozen_content.c.obj)
 .rodata.a.str1.4
                0x3c000100       0x90 esp-idf/main/libmain.a(vm.c.obj)
 .rodata.b.str1.4
                0x3c000100       0x50 esp-idf/mbedtls/mbedtls/library/libmbedcrypto.a(sha256.c.obj)
 .rodata.c.str1.4
                0x3c000140       0x40 esp-idf/hal/libhal.a(gpio_hal.c.obj)
 .rodata.tab    0x3c000180       0x60 /x/lib/esp32s3/no-rtti/libc_nano.a(lib_a-ctype_.o)
 .rodata        0x3c0001e0       0x40 libmoy_wamr.a(wasm_runtime.c.obj)

.dram0.bss      0x3fc90000     0x1000
 .bss.big       0x3fc90000     0x1000 esp-idf/main/libmain.a(gc.c.obj)
"""


def _elf(path, sections):
    """A little-endian ELF32 whose only content is its section headers:
    `sections` is [(name, sh_type, sh_flags, size)]."""
    names = b"\0" + b"".join(n.encode() + b"\0" for n, *_ in sections) + b".shstrtab\0"
    shoff = 52 + len(names)
    heads = [struct.pack("<IIIIIIIIII", *([0] * 10))]
    at = 1
    for n, typ, flags, size in sections:
        heads.append(struct.pack("<IIIIIIIIII", at, typ, flags, 0, 0, size, 0, 0, 4, 0))
        at += len(n) + 1
    heads.append(struct.pack("<IIIIIIIIII", at, 3, 0, 0, 52, len(names), 0, 0, 1, 0))
    hdr = bytearray(52)
    hdr[:6] = b"\x7fELF\x01\x01"
    struct.pack_into("<I", hdr, 0x20, shoff)
    struct.pack_into("<HHH", hdr, 0x2E, 40, len(heads), len(heads) - 1)
    with open(path, "wb") as f:
        f.write(bytes(hdr) + names + b"".join(heads))


@pytest.fixture
def build(tmp_path):
    (tmp_path / "micropython.map").write_text(MAP)
    _elf(str(tmp_path / "micropython.elf"),
         [(".flash.text", 1, 6, 0x100), (".flash.rodata", 1, 2, 0x200),
          (".dram0.bss", 8, 3, 0x1000), (".debug_info", 1, 0, 0x5000)])
    return tmp_path


def test_parts_are_the_loaded_sections_by_object(build):
    got = il.breakdown(str(build / "micropython.map"), str(build / "micropython.elf"),
                       0x300 + 0x40)
    p = got["parts"]
    assert got["loaded"] == 0x300                     # no bss, no debug
    assert p["MicroPython"] == 0x60
    assert p["our C"] == 0x40 + 0x40 + 0x80           # moy_ui, WAMR's archive, moy_web
    assert got["native"] == {"moy_ui": 0x40, "moy_wasm": 0x40, "moy_web": 0x80}
    assert p["radios: Wi-Fi, BT, lwIP"] == 0x40
    assert "browser console (baked)" not in p
    assert p["frozen Python console"] == 0x60
    assert p["C library, compiler runtime"] == 0x60
    assert p["image format"] == 0x40
    # Merged strings: three listed at 0x130 bytes, 0x80 by their addresses.
    assert p["C string literals (merged)"] == 0x80
    assert "mbedTLS" not in p
    assert sum(v for k, v in p.items() if k != "image format") == got["loaded"]


def test_static_dram_is_the_data_and_the_bss(tmp_path):
    elf = str(tmp_path / "micropython.elf")
    _elf(elf, [(".flash.text", 1, 6, 0x100), (".dram0.data", 1, 3, 0x200),
               (".dram0.bss", 8, 3, 0x1000), (".iram0.text", 1, 6, 0x400)])
    assert il.static_dram(elf) == 0x1200
    _elf(elf, [(".flash.text", 1, 6, 0x100)])
    assert il.static_dram(elf) is None


SRAM_MAP = """\
sram_low         0x4ff00000         0x0002cbd0         xrw

Linker script and memory map

.iram0.text     0x4ff00000     0x1200
 .iram1.0       0x4ff00000     0x1000 esp-idf/freertos/libfreertos.a(tasks.c.obj)
 *fill*         0x4ff01000        0x4
 .iram1.1       0x4ff01004       0x40 esp-idf/hal/libhal.a(mmu_hal.c.obj)
.dram0.bss      0x4ff01200     0x%x
 .bss.item      0x4ff01200     0x%x CMakeFiles/x.dir/work/native/.staged/moy_c6/modmoy_c6.c.obj
.dram1.bss      0x4ff40000        0x0
.flash.text     0x40000020   0x100000
"""


def _sram(tmp_path, n):
    m = tmp_path / "micropython.map"
    m.write_text(SRAM_MAP % (n, n))
    return il.sram_use(str(m))


def test_the_static_sram_is_a_p4_s_code_and_data_by_object(tmp_path):
    use = _sram(tmp_path, 0x600)
    assert use["used"] == 0x1800 and use["room"] == 0x2cbd0 - 0x1800
    assert use["objects"] == {"freertos/tasks.c": 0x1000, "moy_c6/modmoy_c6.c": 0x600,
                              il.SMALL: 0x200}
    m = tmp_path / "micropython.map"
    m.write_text("dram0_0_seg      0x3fc88000         0x00061710         rw\n")
    assert il.sram_use(str(m)) is None


def test_a_p4_image_over_the_limit_fails_with_what_grew(tmp_path):
    was, use = _sram(tmp_path, 0x600), _sram(tmp_path, 0x900)
    assert il.sram_verdict("p4", was, [], 0x1800)[0]
    ok, msg = il.sram_verdict("p4", use, [{"sram": was}, {"sram": use}, {}], 0x1800)
    assert not ok and "768 over" in msg
    assert msg.splitlines()[1].split()[:2] == ["moy_c6/modmoy_c6.c", "+768"]
    assert len(msg.splitlines()) == 2
    assert "freertos/tasks.c" in il.sram_verdict("p4", use, [], 0x1800)[1]


def test_the_static_dram_pin_is_a_ratchet():
    """Over the pin fails; under it by more than the slack fails too, until
    the pin is lowered to the figure; a board with no pin passes."""
    assert il.dram_verdict("c3_zero", 46_000, None) == (True, None)
    assert il.dram_verdict("c3_zero", 46_000, 46_000)[0]
    assert il.dram_verdict("c3_zero", 46_000 - il.DRAM_SLACK, 46_000)[0]
    ok, msg = il.dram_verdict("c3_zero", 46_001, 46_000)
    assert not ok and "1 over" in msg
    ok, msg = il.dram_verdict("c3_zero", 45_000, 46_000)
    assert not ok and "to 45000" in msg


def test_the_c3_pins_its_static_dram(tmp_path):
    """The C3's service starts are admitted against its one internal heap
    (#320), so its image pins its static DRAM; a board with PSRAM need not."""
    import board_config
    assert board_config.static_dram_max(os.path.join(ROOT, "firmware", "esp32c3_zero"))
    (tmp_path / "board.toml").write_text("[image]\nstatic_dram_max = 0\n")
    with pytest.raises(ValueError):
        board_config.static_dram_max(str(tmp_path))


FROZEN_MAP = """\
Linker script and memory map

.flash.rodata   0x3c000000      0x100
 .rodata.fun_data_ui_draw__lt_module_gt_
                0x3c000000       0x20 esp-idf/main/libmain.a(frozen_content.c.obj)
 .rodata.fun_data_ui_draw_pages_build
                0x3c000020       0x10 esp-idf/main/libmain.a(frozen_content.c.obj)
 .rodata.fun_data_ui__lt_module_gt_
                0x3c000030       0x08 esp-idf/main/libmain.a(frozen_content.c.obj)
 .srodata.const_obj_ui_draw_0
                0x3c000038       0x08 esp-idf/main/libmain.a(frozen_content.c.obj)
 .rodata.mp_qstr_frozen_const_pool
                0x3c000040       0x30 esp-idf/main/libmain.a(frozen_content.c.obj)
 .rodata        0x3c000070       0x10 esp-idf/main/libmain.a(frozen_content.c.obj)
 .rodata.x.str1.4
                0x3c000080       0x80 esp-idf/main/libmain.a(frozen_content.c.obj)
"""

FROZEN_C = """\
// frozen module ui
// frozen bytecode for file ui.py, scope ui__lt_module_gt_
static const byte fun_data_ui__lt_module_gt_[8] = {
// frozen module ui_draw
static const mp_obj_str_t const_obj_ui_draw_0 = {{&mp_type_str}, 1, 5, (const byte*)"\\x68\\x65\\x6c\\x6c\\x6f"};
static const mp_obj_str_t const_obj_ui_draw_1 = {{&mp_type_bytes}, 2, 14, (const byte*)"\\x00"};
"""


def test_the_frozen_console_is_read_by_module(tmp_path):
    (tmp_path / "micropython.map").write_text(FROZEN_MAP)
    (tmp_path / "frozen_content.c").write_text(FROZEN_C)
    _elf(str(tmp_path / "micropython.elf"), [(".flash.rodata", 1, 2, 0x100)])
    got = il.breakdown(str(tmp_path / "micropython.map"),
                       str(tmp_path / "micropython.elf"), 0x100,
                       str(tmp_path / "frozen_content.c"))
    # The longer name wins its scopes; each payload counts its NUL; the bare
    # .rodata (a payload with a NUL) and the merged strings are not counted twice.
    assert got["frozen"] == {"ui_draw": 0x20 + 0x10 + 0x08 + 6 + 15, "ui": 0x08,
                             il.FROZEN_SHARED: 0x30}
    assert got["parts"]["frozen Python console"] == 0x80
    assert "frozen" not in il.breakdown(str(tmp_path / "micropython.map"),
                                        str(tmp_path / "micropython.elf"), 0x100)


def test_a_diff_names_what_moved(tmp_path):
    d = tmp_path / "records"
    a = _record("2026-11-17T10:00:00")
    a["frozen"] = {"junior": 100, "ui": 50}
    b = dict(_record("2026-11-17T11:00:00", image=7_000_400), commit="beef0000",
             native={"moy_ui": 300_100}, frozen={"junior": 400, "ui": 50, "pad": 30})
    c = dict(b, date="2026-11-17T12:00:00", commit="beef0000+")
    for r in (a, b, c):
        il.append(r, str(d))
    recs = il.records("tdeck", str(d))
    assert il.previous(recs, recs[-1])["commit"] == "abcd1234"
    text = "\n".join(il.diff_lines(a, b))
    assert "+400 B" in text
    assert "moy_ui" in text and "+100" in text
    assert "junior" in text and "+300" in text and "pad" in text
    assert "  frozen  ui " not in text                # unchanged: not a mover
    assert il.main(["diff", "tdeck", "abcd", "beef", "--dir", str(d)]) == 0
    assert il.main(["diff", "tdeck", "--dir", str(d)]) == 0


def test_the_tdeck_table_reads_its_slot_and_flash():
    rows = il.partitions(TDECK)
    assert il.flash_bytes(TDECK) == 16 << 20
    assert il.slot_bytes(rows) == [r for r in rows if r[0] == "ota_0"][0][4]
    end = max(off + size for _n, _t, _s, off, size in rows)
    assert end <= 16 << 20


def _record(date, image=7_000_000, board="tdeck"):
    return {"format": il.FORMAT, "board": board, "date": date, "commit": "abcd1234",
            "flash": 16 << 20, "slot": 7 << 20, "image": image, "floor": 256 << 10,
            "partitions": [["ota_0", "app", "ota_0", 0x20000, 7 << 20],
                           ["vfs", "data", "fat", 0xE40000, 0x1C0000]],
            "parts": {"frozen Python console": 1_500_000, "image format": 100},
            "addon": 1_900_000,
            "native": {"moy_ui": 300_000}, "loaded": image - 100}


def test_a_part_a_record_lacks_is_absent_never_0():
    """A record without a part shows `-` for it, in the summary and in a diff,
    never 0: a 0 reads as a part that shrank to nothing."""
    a = _record("2026-11-17T10:00:00")
    b = _record("2026-11-17T11:00:00")
    del b["parts"]["frozen Python console"]
    b["native"] = {"moy_ui": 300_000, "moy_new": 2_000}
    row = [l for l in il.summary([("tdeck", b)]).splitlines() if l.startswith("| `tdeck`")][0]
    assert row.split(" | ")[7] == "-", row
    text = "\n".join(il.diff_lines(a, b))
    assert "(1,500,000 -> -)" in text and "(- -> 2,000)" in text, text
    assert "+2000" in text and "-1500000" in text, text


def test_the_ledger_is_what_its_records_give(tmp_path):
    d = tmp_path / "records"
    il.append(_record("2026-11-17T10:00:00"), str(d))
    il.append(_record("2026-11-17T11:00:00", image=7_100_000), str(d))
    out = tmp_path / "image.md"
    assert il.main(["--out", str(out), "--dir", str(d)]) == 0
    text = out.read_text()
    assert text.startswith(il.GENERATED)
    assert "tdeck@2026-11-17T11:00:00" in text.splitlines()[1]
    assert "7,100,000" in text
    # A newer record does not turn it red: the file names the record it took.
    il.append(_record("2026-11-17T12:00:00", image=7_200_000), str(d))
    assert il.main(["--check", "--out", str(out), "--dir", str(d)]) == 0
    out.write_text(text.replace("7,100,000", "7,000,001"))
    assert il.main(["--check", "--out", str(out), "--dir", str(d)]) == 1


def test_check_skips_where_the_records_are_absent(tmp_path):
    d = tmp_path / "records"
    il.append(_record("2026-11-17T10:00:00"), str(d))
    out = tmp_path / "image.md"
    il.main(["--out", str(out), "--dir", str(d)])
    assert il.main(["--check", "--out", str(out), "--dir", str(tmp_path / "none")]) == 0




def test_the_committed_ledger_names_its_records():
    dates = il.file_dates(il.LEDGER)
    assert dates, "docs/perf/image.md names no records: regenerate it"
    assert il.main(["--check"]) == 0
