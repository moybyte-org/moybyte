"""Retro's licence check (experiments/retro_go/licences.py): each of the
cart's modules is a program of its own, judged by its own files."""
import importlib.util
import os
import sys

import pytest

RETRO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "experiments", "retro_go")


def _load():
    """The check by its path: the console has a `licences` module too."""
    spec = importlib.util.spec_from_file_location("retro_licences", os.path.join(RETRO, "licences.py"))
    mod = importlib.util.module_from_spec(spec)
    was = list(sys.path)
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path[:] = was
        sys.modules.pop("build", None)
    return mod


licences = _load()


def test_a_gpl_file_and_a_non_commercial_one_never_share_a_module():
    takes = {"MIT", "GPL-2.0-only", "non-commercial"}       # even where a row says it takes both
    mixed = {"core.c": ["GPL-2.0-only"], "chip.c": ["non-commercial"], "port.c": ["MIT"]}
    assert list(licences.judge("x", takes, mixed)) == ["chip.c"]
    for left in ("core.c", "chip.c"):                       # each alone beside ours is well
        assert not licences.judge("x", takes, {k: v for k, v in mixed.items() if k != left})


def test_the_library_takes_no_gpl_file():
    own, takes = licences.MODULES["library"]
    assert own == "MIT" and not any("GPL" in n for n in takes)
    assert licences.judge(own, takes, {"a.c": ["GPL-2.0-or-later"]})


def test_the_ports_files_with_an_emulators_lines_keep_its_licence():
    want = {"port/ps1.c": "GPL-3.0-or-later", "port/ps1_regs.S": "GPL-3.0-or-later",
            "port/moy_z80.cpp": "BSD-3-Clause", "port/mame/z80.h": "BSD-3-Clause",
            "port/cpu/z80.h": "BSD-3-Clause", "port/gen_core.c": "AGPL-3.0-or-later",
            "port/gen_fm.c": "AGPL-3.0-or-later", "port/gen_lines.c": "AGPL-3.0-or-later",
            "port/gen_psg.c": "AGPL-3.0-or-later", "port/gen.c": "MIT", "port/library.c": "MIT", "port/moy_rg.h": "MIT"}
    for path, name in want.items():
        (_project, said, _where), wrong = licences.licence(path)
        assert said == [name] and wrong is None, (path, said, wrong)
        with open(os.path.join(licences.HERE, path)) as f:
            assert ("SPDX-License-Identifier: " + name in f.read()) == (name != "MIT"), path


def test_a_file_that_says_non_commercial_is_heard(tmp_path, monkeypatch):
    monkeypatch.setattr(licences, "HERE", str(tmp_path))
    monkeypatch.setitem(licences.PROJECTS, "core/", ("Core", "BSD-3-Clause", "its header"))
    (tmp_path / "core").mkdir()
    (tmp_path / "core" / "a.c").write_text("/* Free for non-commercial use. */\nint a;\n")
    (_project, said, _where), wrong = licences.licence("core/a.c")
    assert said == ["non-commercial"] and wrong is None


def test_nofrendo_is_taken_under_the_gpl():
    """fetch.sh writes the GPL into nofrendo's notices, as the Library GPL's
    section 3 asks of a copy taken so; one that still says the Library GPL
    does not go into the module."""
    own, takes = licences.MODULES["nes"]
    assert "LGPL-2.0-only" not in takes
    with open(os.path.join(RETRO, "fetch.sh")) as f:
        assert "s/GNU Library General/GNU General/" in f.read()
    said = " version 2 of the GNU %sGeneral Public License as published by the Free Software Foundation"
    names = [next(n for n, pat in licences.SAYS[0] if licences.re.search(pat, said % lib))
             for lib in ("", "Library ")]
    assert names == ["GPL-2.0-only", "a GPL"]
    assert not licences.judge(own, takes, {"a.c": names[:1]}) and licences.judge(own, takes, {"a.c": names[1:]})


def test_newlibs_notices_speak_for_what_a_module_takes_of_it(tmp_path, monkeypatch):
    with open(os.path.join(RETRO, "newlib.txt")) as f:
        head = f.read().split("\n\n")[0].replace("\n", " ")
    for name in licences.NEWLIB:
        assert licences.re.search(r"\b%s\b" % name, head), name
    assert licences.NEWLIB <= set(licences.elf_cart.PURE)
    # A module that takes another is named, and so is one whose symbols are gone.
    monkeypatch.setattr(licences.build, "CART", str(tmp_path))
    monkeypatch.setattr(licences.elf_cart, "SYMBOLS", str(tmp_path / "symbols"))
    (tmp_path / "a.esp32p4.elf").write_bytes(b"a")
    assert "not kept" in licences.unspoken()["a.esp32p4.elf"]
    (tmp_path / "symbols").mkdir()
    (tmp_path / "symbols" / (licences.hashlib.sha256(b"a").hexdigest() + ".elf")).write_bytes(b"")
    for out, bad in (("0 T memcpy\n0 T update\n", False), ("0 T memcpy\n0 T qsort\n", True)):
        monkeypatch.setattr(licences.subprocess, "run",
                            lambda *a, _out=out, **k: type("P", (), {"stdout": _out})())
        assert bool(licences.unspoken()) == bad


def test_a_module_names_no_day_and_no_folder_of_its_build():
    """What a copy is held to its source by: the same bytes on any day and
    from any folder."""
    assert len(licences.build.NAMES) == 3      # the repository, the port, fetch.sh's trees
    with open(os.path.join(RETRO, "build.py")) as f:
        text = f.read()
    assert 'os.environ["SOURCE_DATE_EPOCH"] = "315532800"' in text
    assert text.count('"--cart", "--unsigned", "-o", out,') == text.count('*("--cflag=" + f for f in NAMES)]') == 6
    assert '"-o", out, *NAMES, *more]' in text


def test_the_gba_s_bios_is_what_its_source_builds():
    """port/gba_bios/bios.bin is built here, not taken as it came, and has no
    logo (experiments/retro_go/gba_bios.py)."""
    sys.path.insert(0, RETRO)
    import gba_bios
    with open(gba_bios.OUT, "rb") as f:
        data = f.read()
    assert 0 < len(data) <= 16384
    gcc = gba_bios.compiler()
    if gcc is None or not os.path.isdir(gba_bios.SOURCE):
        pytest.skip("no GNU Arm toolchain %s, or gpSP is not fetched" % gba_bios.VERSION)
    assert gba_bios.build(gcc) == data


def test_the_modules_text_face_is_the_console_s():
    sys.path.insert(0, RETRO)
    import console_font
    with open(console_font.OUT, encoding="utf-8") as f:
        assert f.read() == console_font.source()
