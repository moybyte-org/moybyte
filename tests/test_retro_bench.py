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
    rom_dir = tmp_path / "retro" / "roms"
    cart.mkdir()
    rom_dir.mkdir(parents=True)
    for name in ("SOURCE.txt", "main.wasm"):
        (cart / name).write_bytes(b"x")
    shutil.copy(MANIFEST, cart)
    for s in systems:
        (cart / ("%s.esp32s3.elf" % s)).write_bytes(b"elf")
    for r in (*roms, retro_bench.LAST):
        (rom_dir / r).write_bytes(b"rom")
    monkeypatch.setattr(retro_bench, "CART", str(cart))
    monkeypatch.setattr(retro_bench, "RETRO", str(rom_dir.parent))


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
    assert "--fetch" in retro_bench.absent(nes, "esp32s3")
    assert "--chip esp32p4" in retro_bench.absent(gbc, "esp32p4")
    for system in ("gen", "ps1"):
        heavy = next(e for e in retro_bench.BENCH if e["system"] == system)
        assert "not on esp32s3" in retro_bench.absent(heavy, "esp32s3")


def test_a_push_carries_the_library_and_only_the_system_it_runs(tmp_path, monkeypatch):
    _cart(tmp_path, monkeypatch, systems=("gbc", "nes"))
    files = retro_bench.cart_files("esp32s3", [retro_bench.BENCH[1]])
    assert sorted(files) == ["SOURCE.txt", "main.wasm", "manifest.json", "nes.esp32s3.elf"]
    assert all(os.path.isfile(p) for p in files.values())


def test_the_cache_has_a_folder_for_each_version_of_the_patches(tmp_path, monkeypatch):
    """What fetch.sh makes there is found by a checkout with the same patches
    and by no other, and only once its run ended."""
    retro = tmp_path / "retro_go"
    retro.mkdir()
    for n in ("fetch.sh", "nes_database.py", "a.patch"):
        (retro / n).write_text(n)
    monkeypatch.setattr(retro_bench, "RETRO", str(retro))
    monkeypatch.setenv("MOYBYTE_RETRO_CACHE", str(tmp_path / "cache"))
    first = retro_bench.cache_dir()
    os.makedirs(os.path.join(first, "roms"))
    assert retro_bench.trees() is None, "a fetch that did not end"
    open(os.path.join(first, "roms", retro_bench.LAST), "w").close()
    assert retro_bench.trees() == first
    (retro / "a.patch").write_text("changed")
    assert retro_bench.cache_dir() != first and retro_bench.trees() is None


def test_a_module_is_built_once_for_the_files_it_is_made_of(tmp_path, monkeypatch):
    """The second build takes every module from the cache; a change to what
    they are built of builds them again."""
    _cart(tmp_path, monkeypatch)
    monkeypatch.setenv("MOYBYTE_RETRO_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(retro_bench, "fetch_files", lambda: [])
    made = tmp_path / "made_of"
    made.write_text("1")
    monkeypatch.setattr(retro_bench, "MADE_OF", (str(made),))
    ran = []

    def build(cmd, env):
        name, chip = cmd[2], cmd[4]
        ran.append((name, chip))
        out = "main.wasm" if chip == "wasm" else "%s.%s.elf" % (name, chip)
        with open(os.path.join(retro_bench.CART, out), "w") as f:
            f.write(made.read_text())
        return 0
    monkeypatch.setattr(retro_bench.subprocess, "call", build)
    assert retro_bench.build(["esp32s3"]) == 0
    assert ("library", "wasm") in ran and ("nes", "esp32s3") in ran and ("ps1", "esp32s3") not in ran
    n = len(ran)
    assert retro_bench.build(["esp32s3"]) == 0 and len(ran) == n
    made.write_text("2")
    assert retro_bench.build(["esp32s3"]) == 0 and len(ran) == 2 * n
    with open(os.path.join(retro_bench.CART, "nes.esp32s3.elf")) as f:
        assert f.read() == "2"
