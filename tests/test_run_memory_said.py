"""A run that ends for want of memory leaves what held it in the log (player_fit._memory_said)."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]


def _run(tmp_path, said):
    from runtime import host_app
    from ws_helpers import open_cart, quiesce
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    folder = os.path.join(carts, "local.full.moy")
    os.makedirs(folder)
    with open(os.path.join(folder, "manifest.json"), "w") as f:
        json.dump({"format": "moy-1", "id": "local.full", "title": "Full", "runtime": "lua", "main": "main.lua"}, f)
    with open(os.path.join(folder, "main.lua"), "w") as f:
        f.write('local n = 0\nfunction _draw() n = n + 1 if n > 3 then error("%s", 0) end end\n' % said)
    ws = host_app.build_workstation(carts, sys_size=(1024, 600), windowed=True, panel_diagonal_in=7.0)
    drv = host_app.ConsoleDriver(ws)
    open_cart(ws, "Full")
    quiesce(ws)
    for _ in range(10):
        drv.frame(1 / 30)
    assert said in ws.run.player.cart_error
    ws.spine.exit()


def test_a_run_that_ends_for_memory_says_what_held_it(tmp_path, capsys):
    _run(tmp_path, "not enough memory")
    out = capsys.readouterr().out
    line = next(ln for ln in out.split("\n") if ln.startswith("Moybyte memory: "))
    assert "largest=" in line and "last refusal: " in line and line.count("K ") >= 2


def test_another_error_says_nothing_of_memory(tmp_path, capsys):
    _run(tmp_path, "no such thing")
    assert "Moybyte memory: " not in capsys.readouterr().out
