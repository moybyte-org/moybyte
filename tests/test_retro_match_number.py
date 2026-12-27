"""The number each of Retro's emulator modules states (`match` in its
manifest, experiments/retro_go/match_number.py), which two consoles compare
before a match: it is the one the tree makes, it moves with anything the
module is made of, and no other module's moves with it."""

import json
import os
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RETRO = os.path.join(ROOT, "experiments", "retro_go")


@pytest.fixture
def mn(monkeypatch, tmp_path):
    """match_number.py over a copy of what it reads."""
    monkeypatch.syspath_prepend(RETRO)
    for name in ("build", "match_number"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    import build
    import match_number
    assert build.__file__.startswith(RETRO)
    for name in os.listdir(RETRO):
        if name.endswith((".patch", ".py")) or name == "fetch.sh":
            shutil.copy(os.path.join(RETRO, name), tmp_path)
    shutil.copytree(os.path.join(RETRO, "port"), tmp_path / "port")
    monkeypatch.setattr(match_number, "HERE", str(tmp_path))
    monkeypatch.setattr(build, "PORT", str(tmp_path / "port"))
    match_number.here = tmp_path
    yield match_number
    for name in ("build", "match_number"):
        sys.modules.pop(name, None)


def _moved(mn, change):
    before = {s: mn.number(s) for s in mn.STEMS}
    change()
    return {s for s in mn.STEMS if mn.number(s) != before[s]}


def _edit(mn, name, a, b):
    path = mn.here / name
    text = path.read_text()
    assert a in text, (name, a)
    return lambda: path.write_text(text.replace(a, b, 1))


def test_the_manifest_states_each_modules_number(mn):
    want = {s: mn.number(s) for s in mn.STEMS}
    assert mn.stated() == want, "run experiments/retro_go/match_number.py --write"
    assert len(set(want.values())) == len(want)


CORES = {"gbc", "nes", "pce", "sms"}


def test_every_source_of_the_ports_is_in_the_number(mn, monkeypatch):
    import build
    monkeypatch.setattr(build, "bios_c", lambda: "gba_bios.c")      # these two make files, one from a fetched tree
    monkeypatch.setattr(build, "musashi_ops", lambda: "musashi")
    for stem in ("gba", "gen", "ps1", "snes"):
        known = {what[5:] for what in mn.parts(stem) if what.startswith("port/")}
        built = {os.path.relpath(f, build.PORT) for chip in mn.CHIPS
                 for f in getattr(build, stem + "_sources")(chip) if f.startswith(build.PORT)}
        assert built and built <= known, (stem, sorted(built - known))


@pytest.mark.parametrize("name, a, b, moved", (
    ("fetch.sh", "\nCLOWN_PIN=f", "\nCLOWN_PIN=e", {"gen"}),
    ("fetch.sh", "\nMUSASHI_PIN=3", "\nMUSASHI_PIN=4", {"gen"}),
    ("fetch.sh", "\nMAME_PIN=f", "\nMAME_PIN=e", {"gen", "sms"}),
    ("fetch.sh", "\nGPSP_PIN=3", "\nGPSP_PIN=4", {"gba"}),
    ("fetch.sh", "\nPCSX_PIN=d", "\nPCSX_PIN=c", {"ps1"}),
    ("fetch.sh", "\nPIN=4", "\nPIN=5", CORES),
    ("musashi.patch", "\n+", "\n+ ", {"gen"}),
    ("clownmdemu.patch", "\n+", "\n+ ", {"gen"}),
    ("nes_database.py", "import", "import  ", {"nes"}),
    ("port/gen_beside.c", "#define WAKE_LINES 8", "#define WAKE_LINES 9", {"gen"}),
    ("port/gen_m68kconf.h", "M68K_LOOP_LEFT 32", "M68K_LOOP_LEFT 33", {"gen"}),
    ("port/mame/z80.h", "device_reset", "device_reset_", {"gen", "sms"}),
    ("port/gba_cpu.cc", "OWED = 0x40000000", "OWED = 0x20000000", {"gba"}),
    ("port/ps1_regs.S", ".bss.ps1_regs", ".bss.ps1", {"ps1"}),
    ("port/main_core.c", "int ", "long ", CORES),
))
def test_a_change_moves_its_own_modules_alone(mn, name, a, b, moved):
    assert _moved(mn, _edit(mn, name, a, b)) == moved


def test_a_patch_to_one_of_retro_gos_emulators_moves_that_one(mn):
    text = (mn.here / "moybyte.patch").read_text()
    head = "diff --git a/retro-core/components/nofrendo/"
    at = text.index("\n+", text.index(head))
    assert _moved(mn, lambda: (mn.here / "moybyte.patch").write_text(
        text[:at] + "\n+ " + text[at + 2:])) == {"nes"}


def test_a_comment_moves_none_and_a_switch_moves_its_own(mn, monkeypatch):
    path = mn.here / "port" / "gen_z80.cpp"
    assert _moved(mn, lambda: path.write_text("// said\n" + path.read_text() + "/* and\nsaid */\n")) == set()
    import build
    assert _moved(mn, lambda: monkeypatch.setattr(build, "PLAIN", ["z80"])) == {"gen"}
    monkeypatch.setattr(build, "PLAIN", [])
    assert _moved(mn, lambda: [monkeypatch.setattr(build, w, [f]) for w, f in (
        ("STATE", "-DMOY_RG_STATE"), ("PROF", "-DGEN_PROF"), ("AHEAD", "-DGEN_AHEAD"))]) == set()


@pytest.mark.parametrize("chip", ("host", "esp32s3", "esp32p4", "wasm"))
def test_every_chips_build_and_wasms_give_one_number(mn, chip, monkeypatch):
    """A build says no chip to the number, and each one's own files are in it."""
    import build
    for stem in mn.STEMS:
        had = set(mn.parts(stem))
        assert {"port/" + f for f in build.port_files(stem, chip)} <= had
        assert "the flags for " + chip in had


@pytest.mark.parametrize("chip, stem", (("esp32p4", "gba"), ("wasm", "gba"), ("esp32p4", "gen")))
def test_one_chips_own_flags_move_the_number_of_all(mn, monkeypatch, chip, stem):
    real = mn.flags
    assert _moved(mn, lambda: monkeypatch.setattr(
        mn, "flags", lambda s, c: real(s, c) + (["-DX"] if (s, c) == (stem, chip) else []))) == {stem}


def test_the_build_makes_every_module_the_manifest_names(mn, monkeypatch):
    """A chip's build skips no system the manifest says it runs."""
    import build
    made = []
    for name in ("build_native", "build_gba", "build_gen", "build_ps1", "build_snes"):
        monkeypatch.setattr(build, name, lambda *a: made.append(os.path.basename(a[-1])) or 0)
    monkeypatch.setattr(build, "build_library", lambda out: 0)
    monkeypatch.setattr(build.os.path, "isdir", lambda p: True)
    monkeypatch.setattr(mn, "write", lambda names: None)
    with open(os.path.join(RETRO, "retro_go.moy", "manifest.json"), encoding="utf-8") as f:
        modules = json.load(f)["moybyte"]["modules"]
    for chip in ("host", "esp32s3", "esp32p4"):
        monkeypatch.setattr(sys, "argv", ["build.py", *modules, "--chip", chip])
        build.main()
    assert {"%s.%s.elf" % (m, c) for m, d in modules.items() for c in d["native"]} <= set(made)
