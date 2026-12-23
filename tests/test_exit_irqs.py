"""A cart's own machine.Timer and Pin.irq end with its run, on every way out
(Player._close_irqs over the board's moy_kernel.end_irqs): asked with the
run's namespace while it still holds the cart's functions. The host has no
timers; the glass test (tests/glass/test_carts.py) hears a real one stop."""

import sys
import types

import pytest

import player
from runtime import host_app

DT = 1 / 30
SRC = "N = %d\n\ndef _draw():\n    cls(1)\n"


@pytest.fixture
def ended(monkeypatch):
    """N of every namespace whose interrupts were ended."""
    got = []
    monkeypatch.setattr(player, "_end_irqs", lambda ns: got.append(
        ns.get("N") if isinstance(ns, dict) else ns.__name__))
    return got


@pytest.fixture
def desk(tmp_path):
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    for n, title in ((1, "One"), (2, "Two")):
        host_app.moy_carts.create(title, carts, type="game", src=SRC % n)
    ws = host_app.build_workstation(carts, sys_size=(1024, 600), font_scale=1,
                                    windowed=True, panel_diagonal_in=7.0)
    drv = host_app.ConsoleDriver(ws)
    ws.home.open_desk()
    drv.frame(DT)

    def play(title):
        ws.open(next(c for c in ws.carts.all if c["title"] == title))
        drv.frame(DT)
        drv.frame(DT)
    play("One")
    assert ws.run.player.ns["N"] == 1
    return ws, drv, play


def test_quit_and_the_task_manager_end_them(desk, ended):
    ws, drv, play = desk
    ws.pause.show()
    ws.pause.choose(ws.pause.rows.index("Quit"))
    drv.frame(DT)
    assert ended == [1] and not ws.run.player.ns
    play("Two")
    ws.tasks_close("desktop")
    assert ended == [1, 2]


def test_a_restart_ends_the_last_runs(desk, ended):
    ws, drv, _play = desk
    ws.pause.show()
    ws.pause.choose(ws.pause.rows.index("Restart"))
    drv.frame(DT)
    assert ended == [1] and ws.run.player.ns["N"] == 1


def test_a_crash_ends_them_when_its_card_goes(desk, ended):
    ws, drv, _play = desk

    def boom():
        raise ValueError("no")
    ws.run.player.draw = boom
    drv.frame(DT)
    assert ws.run.player.cart_error
    ws.spine.exit_to_caller()
    assert ended == [1]


def test_a_run_set_aside_keeps_them_until_it_closes(desk, ended):
    """Home with the game kept running, then its row's close."""
    ws, drv, _play = desk
    ws.pause.show()
    ws.pause.choose(ws.pause.rows.index("Play in a window"))
    drv.frame(DT)
    ws.procs.detach()
    for _ in range(5):
        drv.frame(DT)
    (kept,) = ws.procs.list
    assert kept.player.ns["N"] == 1 and ended == [], "the game goes on"
    ws.procs.close(kept)
    assert ended == [1]


def test_the_modules_a_cart_brought_are_ended_before_their_code_goes(desk, ended, monkeypatch, tmp_path):
    import code_area
    ws, _drv, _play = desk
    mod = types.ModuleType("own_part")
    mod.__file__ = str(tmp_path / "lib" / "own_part.py")
    monkeypatch.setitem(sys.modules, "own_part", mod)
    ws.run.player.code = code_area.Running(None, "ram", lib=str(tmp_path / "lib"))
    ws.spine.exit_to_caller()
    assert ended == [1, "own_part"] and "own_part" not in sys.modules


def test_the_machine_code_stays_while_a_thread_lives(monkeypatch):
    freed = []
    monkeypatch.setitem(sys.modules, "moy_gfx", types.SimpleNamespace(
        native_code_free_all=lambda: freed.append(1) or True))
    monkeypatch.setattr(player, "_threads", lambda: True)
    assert player._free_native_code() is False and not freed
    monkeypatch.setattr(player, "_threads", lambda: False)
    assert player._free_native_code() is True and freed
