"""tools/wasm_module.py writes the provenance key the board's check wants.

The board side (native/moy_wasm/modmoy_wasm.c) compares a module's
`moybyte.key` section against "format <MOY_WASM_FORMAT_VERSION>" plus its
chip's block in moy_wasm_key.h, byte for byte (owner, 2026-09-30, ESP 88: the
key stopped naming the fork commit, which moved on every re-vendor for
reasons that did not touch what an installed module needs from the runtime it
loads into). The tool derives the same text and the wamrc flags from that
header, so the two cannot disagree by construction; these tests pin the
derivation. The on-glass suites compare the tool's key against the one a live
board reports (`moy_wasm.KEY`), which is the end-to-end half.
"""

import os
import re
import shutil

import pytest

from tools import wasm_module as wm

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIELDS = ["target", "cpu", "abi", "features", "opt", "size", "bounds",
          "stack-bounds", "xip"]


def test_the_header_has_a_block_per_console_chip():
    blocks = wm.targets()
    assert sorted(blocks) == ["esp32p4", "esp32s3"]
    for chip, fields in blocks.items():
        assert [n for n, _v in fields] == FIELDS, chip


def test_the_s3_block_keeps_the_large_code_model():
    """The S3 fetches AOT text through a fetch-only alias, so a literal pool
    is unreadable: --size-level=0 is what makes a module run there at all."""
    assert dict(wm.targets()["esp32s3"])["size"] == "0"


def test_the_key_names_this_trees_format_version_not_the_fork():
    fmt = wm.format_version()
    header = open(os.path.join(ROOT, "native", "moy_wasm", "moy_wasm_key.h")).read()
    assert '#define MOY_WASM_FORMAT_VERSION "%s"' % fmt in header
    tail = wm.key_tail("esp32s3")
    assert tail.startswith("format %s\ntarget xtensa\n" % fmt)
    assert tail.endswith("xip 1\n")
    assert "fork" not in tail


def test_the_fork_commit_is_still_read_for_diagnostics_only():
    """FORK (moy_wasm.FORK) still reports which fork commit the engine was
    vendored from -- useful, but no longer part of the key."""
    commit = wm.fork_commit()
    pin = open(os.path.join(ROOT, "native", "moy_wasm", "wamr_pin.h")).read()
    assert '"%s"' % commit in pin
    assert re.fullmatch(r"[0-9a-f]{40}", commit)


def test_the_full_key_leads_with_the_magic_and_the_wasm_hash():
    text = wm.key_text(b"\0asm\x01\0\0\0", "esp32p4")
    lines = text.splitlines()
    assert lines[0] == "moybyte-aot 1"
    assert re.fullmatch(r"wasm [0-9a-f]{64}", lines[1])
    assert text.endswith(wm.key_tail("esp32p4"))


def test_the_flags_are_the_key_s_fields():
    assert wm.wamrc_flags("esp32s3") == [
        "--target=xtensa", "--cpu=esp32s3", "--opt-level=3", "--size-level=0",
        "--bounds-checks=1", "--stack-bounds-checks=1", "--xip",
        "--enable-builtin-intrinsics=" + ",".join(wm.XIP_RUNTIME_OPS["xtensa"])]
    assert wm.wamrc_flags("esp32p4") == [
        "--target=riscv32", "--cpu=generic-rv32", "--target-abi=ilp32f",
        "--cpu-features=+m,+a,+f,+c,+fast-unaligned-access", "--opt-level=3",
        "--size-level=3", "--bounds-checks=1", "--stack-bounds-checks=1", "--xip",
        "--enable-builtin-intrinsics=" + ",".join(wm.XIP_RUNTIME_OPS["riscv32"]),
        "--mllvm=-riscv-lower-fpimm-cost=3"]
    # the chip's own f32 and i32 instructions, and its i64 multiply and shifts
    for target in ("xtensa", "riscv32"):
        ops = wm.XIP_RUNTIME_OPS[target]
        assert not {"f32.common", "i32.common", "i64.common", "i32.const",
                    "i64.mul", "i64.shl"} & set(ops), target
    # a module built before XIP: relocated into PSRAM, and still admitted
    assert "--xip" not in wm.wamrc_flags("esp32p4", override={"xip": "0"})


def test_an_override_changes_the_key_and_the_flags_together():
    assert "size 3\n" in wm.key_tail("esp32s3", override={"size": "3"})
    assert "--size-level=3" in wm.wamrc_flags("esp32s3", override={"size": "3"})
    with pytest.raises(wm.ToolError):
        wm.fields("esp32s3", {"nonsense": "1"})


def test_the_c_check_is_built_from_the_same_header():
    """Routing, not behaviour: the board's expected key is the header's chip
    block after the format line, which is what key_tail() writes."""
    src = open(os.path.join(ROOT, "native", "moy_wasm", "modmoy_wasm.c")).read()
    assert '"format " MOY_WASM_FORMAT_VERSION "\\n" KEY_TARGET' in src
    for chip in wm.targets():
        assert "#define KEY_TARGET MOY_WASM_KEY_%s" % chip.upper() in src


def test_a_custom_section_round_trips():
    wasm = b"\0asm\x01\0\0\0" + b"\x01\x04\x01\x60\x00\x00"   # one empty type
    out = wm.with_custom_section(wasm, wm.KEY_SECTION, b"payload" * 40)
    secs = wm.sections(out)
    assert secs[0][0] == 1
    assert secs[-1] == (0, wm.KEY_SECTION, b"payload" * 40)
    with pytest.raises(wm.ToolError):
        wm.with_custom_section(out, wm.KEY_SECTION, b"again")


def test_the_compilers_are_pinned_by_hash():
    for target, pin in wm.COMPILERS.items():
        assert re.fullmatch(r"[0-9a-f]{64}", pin["sha256"]), target
        assert pin["url"].startswith("https://os.moybyte.com/releases/tools/"), target


def _compilers_here():
    return all(os.path.isfile(os.path.join(wm.DIST, p["file"]))
               for p in wm.COMPILERS.values())


@pytest.mark.skipif(not _compilers_here(), reason="no pinned wamrc in "
                    "experiments/wasm_aot/toolchain/dist (tools/wasm_module.py "
                    "compilers fetches them)")
@pytest.mark.parametrize("chip", ["esp32s3", "esp32p4"])
def test_the_hello_module_carries_its_key(tmp_path, chip):
    if not (shutil.which("clang") or os.path.isfile(
            os.path.join(wm.SPIKE, "toolchain", "wasi-sdk", "bin", "clang"))):
        pytest.skip("no clang with a wasm32 backend")
    from test_wasm_signing import TEST_KEYS, sign_with_test_key
    out = str(tmp_path / "hello.aot")
    wasm = wm.hello_wasm()
    text = wm.build(wasm, chip, out, sign_with=sign_with_test_key)
    data = open(out, "rb").read()
    assert data[:4] == b"\0aot"
    assert text.encode() in data
    assert wm.verify(data, chip, TEST_KEYS) is None


def _alloc_section_aligns(obj):
    """{section name: alignment} of an ELF32 object's allocated sections."""
    import struct
    shoff, = struct.unpack_from("<I", obj, 0x20)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", obj, 0x2e)
    hdrs = [struct.unpack_from("<10I", obj, shoff + i * shentsize) for i in range(shnum)]
    names = hdrs[shstrndx][4]

    def name(off):
        return obj[names + off:obj.index(b"\0", names + off)].decode()
    return {name(h[0]): h[8] for h in hdrs if h[2] & 0x2}


@pytest.mark.skipif(not _compilers_here(), reason="no pinned wamrc in "
                    "experiments/wasm_aot/toolchain/dist (tools/wasm_module.py "
                    "compilers fetches them)")
@pytest.mark.parametrize("chip", ["esp32s3", "esp32p4"])
def test_every_section_fits_the_alignment_a_mapping_starts_on(tmp_path, chip):
    """The loader places a module's data sections at page-aligned offsets
    from the start of one os_mmap mapping, so a section is only as aligned as
    the mapping, and the compiled code relies on the section's own alignment
    (RISC-V addresses a stack-size entry as the table's %hi with the entry's
    offset in its %lo alone). The vendored ESP-IDF os_mmap's MMAP_ALIGN must
    cover every allocated section these flags emit."""
    if not (shutil.which("clang") or os.path.isfile(
            os.path.join(wm.SPIKE, "toolchain", "wasi-sdk", "bin", "clang"))):
        pytest.skip("no clang with a wasm32 backend")
    import subprocess
    memmap = open(os.path.join(ROOT, "native", "moy_wasm", "wamr", "core", "shared",
                               "platform", "esp-idf", "espidf_memmap.c"),
                  encoding="utf-8").read()
    align = int(re.search(r"#define MMAP_ALIGN (\d+)", memmap).group(1))
    target = dict(wm.fields(chip))["target"]
    for name, wasm in (("hello", wm.hello_wasm()), ("misaligned", wm.misaligned_wasm()),
                       ("conversions", wm.conversions_wasm())):
        src, obj = tmp_path / (name + ".wasm"), tmp_path / (name + ".o")
        src.write_bytes(wasm)
        subprocess.run([wm.compiler(target)] + wm.wamrc_flags(chip)
                       + ["--format=object", "-o", str(obj), str(src)],
                       check=True, capture_output=True, cwd=str(tmp_path))
        aligns = _alloc_section_aligns(obj.read_bytes())
        assert aligns and max(aligns.values()) <= align, (name, chip, aligns)


def test_a_compile_is_kept_by_what_makes_it(tmp_path, monkeypatch):
    """wamrc runs once for a module, chip and compiler; the same build again
    is the kept file, and another module's bytes compile anew."""
    fake = tmp_path / "wamrc"
    runs = tmp_path / "runs"
    fake.write_text("#!/bin/sh\necho x >> %s\nwhile [ \"$1\" != -o ]; do shift; done\n"
                    "printf 'aot:' > \"$2\"; cat \"$3\" >> \"$2\"\n" % runs)
    fake.chmod(0o755)
    target = dict(wm.fields("esp32s3"))["target"]
    monkeypatch.setenv("MOYBYTE_WAMRC_%s" % target.upper(), str(fake))
    monkeypatch.setattr(wm, "AOT_CACHE", str(tmp_path / "cache"))
    out = tmp_path / "a.aot"
    for wasm in (b"\0asm one", b"\0asm one", b"\0asm two"):
        wm.build(wasm, "esp32s3", str(out), key=False, signed=False)
        assert out.read_bytes() == b"aot:" + wasm
    assert runs.read_text().count("x") == 2
    monkeypatch.setattr(wm, "AOT_CACHE", "off")
    wm.build(b"\0asm one", "esp32s3", str(out), key=False, signed=False)
    assert runs.read_text().count("x") == 3


def test_an_xip_module_left_with_text_relocations_is_refused(tmp_path, monkeypatch):
    """The board's loader refuses an XIP module whose text needs relocating,
    so the build fails it rather than shipping one no board loads."""
    fake = tmp_path / "wamrc"
    fake.write_text("#!/bin/sh\necho '2 text relocations in .rela.text section for "
                    "indirect mode'\nwhile [ \"$1\" != -o ]; do shift; done\n"
                    "printf 'aot' > \"$2\"\n")
    fake.chmod(0o755)
    monkeypatch.setenv("MOYBYTE_WAMRC_RISCV32", str(fake))
    monkeypatch.setattr(wm, "AOT_CACHE", "off")
    out = tmp_path / "a.aot"
    with pytest.raises(wm.ToolError, match="text relocations"):
        wm.build(b"\0asm one", "esp32p4", str(out), key=False, signed=False)
    assert not out.exists()
    wm.build(b"\0asm one", "esp32p4", str(out), key=False, signed=False,
             override={"xip": "0"})
    assert out.read_bytes() == b"aot"


@pytest.mark.parametrize("chip", ["esp32s3", "esp32p4"])
def test_the_float_guard_builds_for_execution_in_place(tmp_path, chip):
    """The conversions fixture's float limits were constant-pool entries in
    the P4's small data, a text relocation an XIP module may not carry, until
    the build had LLVM materialise every float constant (wamrc_flags)."""
    try:
        wm.compiler(dict(wm.fields(chip))["target"])
    except wm.ToolError:
        pytest.skip("no pinned wamrc for %s" % chip)
    if not (shutil.which("clang") or os.path.isfile(
            os.path.join(wm.SPIKE, "toolchain", "wasi-sdk", "bin", "clang"))):
        pytest.skip("no clang with a wasm32 backend")
    out = tmp_path / "c.aot"
    wm.build(wm.conversions_wasm(), chip, str(out), signed=False)
    data = out.read_bytes()
    assert data[:4] == b"\0aot"


@pytest.mark.parametrize("chip", ["esp32s3", "esp32p4"])
def test_every_numeric_operation_builds_for_execution_in_place(tmp_path, chip):
    """The chip's own instructions for what it has (XIP_RUNTIME_OPS), and the
    runtime for what its backend would reach through a library call or a
    constant in data: a module using every numeric operation compiles with
    no text relocation, which `build` refuses."""
    try:
        wm.compiler(dict(wm.fields(chip))["target"])
    except wm.ToolError:
        pytest.skip("no pinned wamrc for %s" % chip)
    if not (shutil.which("clang") or os.path.isfile(
            os.path.join(wm.SPIKE, "toolchain", "wasi-sdk", "bin", "clang"))):
        pytest.skip("no clang with a wasm32 backend")
    out = tmp_path / "ops.aot"
    wm.build(wm.xip_ops_wasm(), chip, str(out), signed=False)
    assert out.read_bytes()[:4] == b"\0aot"


def test_a_module_built_before_xip_is_still_current():
    """The board admits `xip 0` beside its build's `xip 1`, so a push keeps
    a relocated module rather than compiling one in its place."""
    wasm = b"\0asm\x01\0\0\0"
    for x in "01":
        data = b"module " + wm.key_text(wasm, "esp32s3", override={"xip": x}).encode()
        assert wm.key_matches(data, wasm, "esp32s3")
    assert not wm.key_matches(b"module " + wm.key_text(wasm, "esp32s3", override={
        "size": "3"}).encode(), wasm, "esp32s3")


def test_only_a_module_built_xip_is_the_one_this_tree_builds():
    """The board loads an `xip 0` module relocated into PSRAM; only an
    `xip 1` one runs in place from the code area. A push that wants the
    module this tree builds (tests/on_glass.py's doom_push) compiles one in
    place of a module built `xip 0`, as the published doom-v7's are."""
    wasm = b"\0asm\x01\0\0\0"
    for chip in ("esp32s3", "esp32p4"):
        built = b"module " + wm.key_text(wasm, chip).encode()
        before = b"module " + wm.key_text(wasm, chip, override={"xip": "0"}).encode()
        assert b"\nxip 1\n" in built
        assert wm.key_built(built, wasm, chip) and wm.key_matches(before, wasm, chip)
        assert not wm.key_built(before, wasm, chip)
        assert not wm.key_built(built, b"\0asm\x01\0\0\0\0", chip)
