"""Retro's licence check (experiments/retro_go/licences.py): each of the
cart's modules is a program of its own, judged by its own files."""
import importlib.util
import os
import sys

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
