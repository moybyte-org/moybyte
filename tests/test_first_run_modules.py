"""A cart's own modules (`lib/`) are there on its very first run. A console that
saves its compiles runs a source it has not seen before from the source, and a
host always does; the run's path has the folder either way
(code_area.run_source), and nothing of it is left after the run."""

import sys
from pathlib import Path

from runtime import host_app

DT = 1 / 30


def test_a_source_carts_first_run_imports_its_own_module(tmp_path):
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    c = host_app.moy_carts.create(
        "Parts", carts, type="game",
        src="import zq_part\n\ndef _draw():\n    cls(zq_part.COLOUR)\n")
    lib = Path(c["path"]) / "lib"
    lib.mkdir()
    (lib / "zq_part.py").write_text("COLOUR = 3\n")
    ws = host_app.build_workstation(carts, sys_size=(1024, 600), font_scale=1,
                                    windowed=True, panel_diagonal_in=7.0)
    drv = host_app.ConsoleDriver(ws)
    ws.open(next(x for x in ws.carts.all if x["title"] == "Parts"))
    drv.frame(DT)
    assert ws.run.player.cart_error is None
    assert ws.run.player.ns["zq_part"].COLOUR == 3
    ws.spine.exit_to_caller()
    assert "zq_part" not in sys.modules
    assert not [p for p in sys.path if p.endswith("/lib") and carts in p]


def test_a_first_run_that_fails_leaves_no_path(tmp_path):
    from runtime import code_area
    (tmp_path / "lib").mkdir()
    was = list(sys.path)
    try:
        code_area.run_source({"path": str(tmp_path), "main": "main.py"}, lambda: 1 / 0,
                             lambda fn: fn())
    except ZeroDivisionError:
        pass
    assert sys.path == was
