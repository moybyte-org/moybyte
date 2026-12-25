"""The first full-screen game a console plays with keys after its setup names
the key that pauses it, once (`Notices.tell_pause`), and that key does."""

import pytest

import moy_input as mi
from runtime import console_notices, host_app
from ws_helpers import ship_shelf

DT = 1.0 / 30.0
BOARDS = {"tdeck": ({}, [("local", "tdeck"), ("touch", "touch")]),
          "cores3": ({}, [("pad", "pad"), ("touch", "touch")]),
          "p4": (dict(sys_size=(1024, 600), font_scale=1, windowed=True, panel_diagonal_in=7.0),
                 [("touch", "touch"), ("local", "keys")])}


def _ws(tmp_path, board):
    size, inputs = BOARDS[board]
    ws = host_app.build_workstation(str(tmp_path / "carts"), pad=board == "cores3", **size)
    ws.use_inputs(list(inputs))
    ship_shelf(ws, "device")
    drv = host_app.ConsoleDriver(ws)
    _run(drv)
    assert not ws.pause_hint, "a console in use is told nothing"
    ws.notices.owe_pause_hint()
    return ws, drv


def _run(drv, n=6):
    for _ in range(n):
        drv.frame(DT)


def _hint(ws):
    up = ws.notice_up
    return up and up[0] if up and up[0] in console_notices.PAUSE_HINT.values() else None


def _tap(ws, drv, board):
    if board == "tdeck":
        drv.set_mods(mi.SUPER)
        _run(drv, 1)
        drv.set_mods(0)
    elif board == "cores3":
        drv.hold("start", True, source="pad")
        _run(drv, 1)
        drv.hold("start", False, source="pad")
    else:
        drv.escape()
    _run(drv)


@pytest.mark.parametrize("board, source, words", [
    ("tdeck", "local", "Mic pauses the game"), ("p4", "local", "Esc pauses the game"),
    ("cores3", "pad", "Start pauses the game")])
def test_the_first_game_played_with_keys_names_the_key_that_pauses_it(tmp_path, board, source, words):
    ws, drv = _ws(tmp_path, board)
    ws.input_used(source)
    ws.home.launch_named("Moy's Jump")
    _run(drv)
    assert _hint(ws) == words and ws.system.get("pause_hint") is None
    _tap(ws, drv, board)
    assert ws.pause.open, "the key it names pauses"
    assert _hint(ws) is None, "and the notice goes from over the card"
    ws.pause.close()
    ws.spine.exit()
    _run(drv)
    ws.home.launch_named("Star Catcher")
    _run(drv)
    assert _hint(ws) is None, "once per console"
    ws2 = host_app.build_workstation(str(tmp_path / "carts"), **BOARDS[board][0])
    assert not ws2.pause_hint


def test_the_setups_end_owes_the_notice_over_a_restart(tmp_path):
    ws, drv = _ws(tmp_path, "tdeck")
    ws.pause_hint = False
    ws.system.delete("pause_hint")
    ws.settings_layer.setup_done()
    assert ws.pause_hint
    _run(drv)
    ws.prefs.write_now()
    assert host_app.build_workstation(str(tmp_path / "carts")).pause_hint


def test_touch_is_told_nothing_until_keys_take_over(tmp_path):
    """The touch pad's pause button is on the glass; a key hides the pad."""
    ws, drv = _ws(tmp_path, "p4")
    ws.input_used("touch")
    ws.home.launch_named("Moy's Jump")
    _run(drv)
    assert ws.tpad.on and _hint(ws) is None and ws.pause_hint
    ws.input_used("local")
    _run(drv)
    assert _hint(ws) == "Esc pauses the game"


def test_a_mouse_is_told_nothing_beside_its_pause_button(tmp_path):
    ws, drv = _ws(tmp_path, "p4")
    ws.input_used("local")
    ws.tpad.mouse_used()
    ws.home.launch_named("Moy's Jump")
    _run(drv)
    assert ws.tpad.on and _hint(ws) is None and ws.pause_hint


def test_juniors_play_keeps_its_own_hint(tmp_path):
    ws, drv = _ws(tmp_path, "p4")
    ws.input_used("local")
    ws.home.edit(ws.home.starter())
    _run(drv)
    ws.editor_desk.junior_view().tap(("play",))
    _run(drv)
    assert not ws.editor_app.playing() and ws.notice_up[0] == "Esc to go back"
    assert ws.pause_hint, "Esc goes back to Junior there"
