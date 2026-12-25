"""A run's sound ends with the run, on every exit path, whoever launched it
(owner, 2026-12-02: Moy's Jump played from the desk's Projects kept its
music after it was closed). Measured where a speaker would hear it: the mix
the host pulls each frame (`ws.audio_out`, the board's feeder task pulls the
same focused session), on the P4's 1024x600 desk.

Two carts: Moy's Jump, the one seed cart with a song, and an ordinary game
whose `_init` starts the same song with no Junior anywhere."""

import array
import shutil
from pathlib import Path

import pytest

import audio_synth
from runtime import host_app
from ws_helpers import settle_badges

ROOT = Path(__file__).resolve().parents[1]
JUMP = "Moy's Jump"
TUNE = "Tune"
DT = 1 / 30


@pytest.fixture(autouse=True)
def _audio():
    if not audio_synth.available():
        pytest.skip("no C compiler: the host has no audio module")


def _desk(tmp_path):
    carts = str(tmp_path / "carts")
    host_app.moy_carts.ensure_dirs(carts)
    c = host_app.moy_carts.create(
        TUNE, carts, type="game",
        src="def _init():\n    music(0)\n\ndef _draw():\n    cls(1)\n")
    shutil.copy(ROOT / "system_carts" / "moybyte.moys_jump.moy" / "sounds.json",
                Path(c["path"]) / "sounds.json")
    ws = host_app.build_workstation(carts, sys_size=(1024, 600), font_scale=1,
                                    windowed=True, panel_diagonal_in=7.0)
    drv = host_app.ConsoleDriver(ws)
    ws.home.open_desk()
    drv.frame(DT)
    return ws, drv


def _peak(ws, drv, n):
    """The loudest sample of the mix over the next `n` frames."""
    p = 0
    for _ in range(n):
        drv.frame(DT)
        pcm = ws.audio_out.last_pcm
        if pcm:
            p = max(p, max(abs(x) for x in array.array("h", pcm)))
    return p


def _silent_after(ws, drv):
    """Nothing of the run sounds: its session is quiet, and past the stop's
    release the mix is silence."""
    _peak(ws, drv, 2)
    au = ws.run.audio
    assert au is None or not au.is_active()
    assert _peak(ws, drv, 30) == 0


def _projects_play(ws, drv, title):
    """Projects' Play: the Make card run in a desk window of its own."""
    ws.home.open_projects()
    g = ws.projects_grid
    g.sel = next(i for i, it in enumerate(g.items) if it.get("title") == title)
    for _ in range(3):
        drv.frame(DT)
    ws._content_layers["projects"]._do_verb("window")
    assert _peak(ws, drv, 30) > 0, "the song plays"
    settle_badges(ws)                   # its badge's beep comes with no game's end
    win = ws.wm.windows["desktop"]
    assert win.own and not win.full()
    return win


@pytest.mark.parametrize("title", [JUMP, TUNE])
def test_the_window_x_ends_the_run_and_its_song(tmp_path, title):
    ws, drv = _desk(tmp_path)
    win = _projects_play(ws, drv, title)
    xr = dict(ws.wm._strip_buttons(win))["close"]
    drv.touch(xr[0] + 2, xr[1] + 2)
    drv.frame(DT)
    assert "desktop" not in ws.wm.windows and ws.wm.focus_key == "projects"
    assert ws.run.player.pid is None and not ws.run.player.ns
    _silent_after(ws, drv)


@pytest.mark.parametrize("title", [JUMP, TUNE])
def test_the_task_managers_close_ends_the_run_and_its_song(tmp_path, title):
    ws, drv = _desk(tmp_path)
    _projects_play(ws, drv, title)
    ws.tasks_close("desktop")
    assert ws.run.player.pid is None
    _silent_after(ws, drv)


@pytest.mark.parametrize("title", [JUMP, TUNE])
def test_the_pause_cards_quit_ends_the_song(tmp_path, title):
    """Full screen (the window's maximize), the console's key, Quit."""
    ws, drv = _desk(tmp_path)
    win = _projects_play(ws, drv, title)
    ws.wm.toggle_max(win)
    drv.frame(DT)
    ws.system_key()
    drv.frame(DT)
    assert ws.pause.open
    ws.pause.choose(ws.pause.rows.index("Quit"))
    _silent_after(ws, drv)


@pytest.mark.parametrize("title", [JUMP, TUNE])
def test_esc_on_a_desk_game_pauses_and_quit_ends_the_song(tmp_path, title):
    """Play on the desk (full screen): Esc is the console's back, which
    pauses the game; the pause holds the mix, and Quit ends the song."""
    ws, drv = _desk(tmp_path)
    ws.open(next(c for c in ws.carts.all if c["title"] == title))
    assert _peak(ws, drv, 30) > 0
    drv.escape()
    drv.frame(DT)
    assert ws.pause.open and _peak(ws, drv, 5) == 0
    ws.pause.choose(ws.pause.rows.index("Quit"))
    _silent_after(ws, drv)


def test_the_run_the_desk_editor_holds_is_unheard_until_play(tmp_path):
    """The desk Editor starts the cart behind it, ready for Play, and its
    Stop closes the playtest's window with the run held for the next Play:
    a run the desk shows no window for is not heard."""
    ws, drv = _desk(tmp_path)
    ws.open_in_editor(next(c for c in ws.carts.all if c["title"] == TUNE))
    for _ in range(3):
        drv.frame(DT)
    assert ws.run.audio.is_active(), "its _init started the song"
    assert _peak(ws, drv, 20) == 0
    ws.text.leave_menu()                          # Play
    assert _peak(ws, drv, 20) > 0
    assert ws.editor_app.playing()
    ws.editor_app.open_zone_tab("stop")
    assert "desktop" not in ws.wm.windows and ws.run.player.ns
    assert _peak(ws, drv, 30) == 0
    ws.text.leave_menu()                          # Play again
    assert _peak(ws, drv, 20) > 0
