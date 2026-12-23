"""The Retro bench's table (tools/retro_bench.py): what the board pass reads
of it on a checkout with and without Retro's modules and ROMs."""

import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import retro_bench  # noqa: E402


MANIFEST = os.path.join(ROOT, "experiments", "retro_go", "retro_go.moy", "manifest.json")


def _cart(tmp_path, monkeypatch, systems=(), roms=()):
    cart = tmp_path / "retro_go.moy"
    rom_dir = tmp_path / "roms"
    cart.mkdir()
    rom_dir.mkdir()
    for name in ("SOURCE.txt", "main.wasm"):
        (cart / name).write_bytes(b"x")
    shutil.copy(MANIFEST, cart)
    for s in systems:
        (cart / ("%s.esp32s3.elf" % s)).write_bytes(b"elf")
    for r in roms:
        (rom_dir / r).write_bytes(b"rom")
    monkeypatch.setattr(retro_bench, "CART", str(cart))
    monkeypatch.setattr(retro_bench, "ROMS", str(rom_dir))


def test_every_system_of_the_manifest_is_on_the_bench_once():
    with open(MANIFEST) as f:
        modules = json.load(f)["moybyte"]["modules"]
    systems = [e["system"] for e in retro_bench.BENCH]
    assert sorted(systems) == sorted(modules)
    assert len({retro_bench.label(e) for e in retro_bench.BENCH}) == len(systems)


def test_a_system_without_its_module_or_its_rom_is_absent(tmp_path, monkeypatch):
    gbc, nes = retro_bench.BENCH[0], retro_bench.BENCH[1]
    _cart(tmp_path, monkeypatch, systems=("gbc", "nes"), roms=(gbc["rom"],))
    assert retro_bench.absent(gbc, "esp32s3") is None
    assert "fetch.sh" in retro_bench.absent(nes, "esp32s3")
    assert "--chip esp32p4" in retro_bench.absent(gbc, "esp32p4")
    for system in ("gba", "gen", "ps1"):
        heavy = next(e for e in retro_bench.BENCH if e["system"] == system)
        assert "not on esp32s3" in retro_bench.absent(heavy, "esp32s3")


def test_a_push_carries_the_library_and_only_the_system_it_runs(tmp_path, monkeypatch):
    _cart(tmp_path, monkeypatch, systems=("gbc", "nes"))
    files = retro_bench.cart_files("esp32s3", [retro_bench.BENCH[1]])
    assert sorted(files) == ["SOURCE.txt", "main.wasm", "manifest.json", "nes.esp32s3.elf"]
    assert all(os.path.isfile(p) for p in files.values())
