"""The Multiplayer screen a two-player cart's menu opens (#350,
docs/netplay_lobby_2026-12.md §1, §5, §6).

Pinned:
  * a two-player cart launches straight into its own run, one player, no radio;
  * the screen's rows and their greying per board (no radio, a radio that could
    not start, no second controller), a grey row ignoring its press;
  * backing out resumes the run, still one player;
  * Same Screen binds chooser=P0/other=P1 for that run only; Nearby arms the
    radio only while the screen is open, and a match forms only from a lobby.
"""

import json
import types
from pathlib import Path

from runtime import host_app
from runtime import play_sheet as ps
from runtime import moy_input as _mi
from tests.test_local_two_player import _FakeBle

# The T-Deck's inputs as its board module declares them (Workstation.use_inputs).
TDECK_INPUTS = (("kbd", "tdeck"), ("ball", "tdeck"), ("ble", "keys"), ("touch", "touch"))


def _make_cart(root, folder, title, perms=(), ctype="game"):
    d = Path(root) / folder
    d.mkdir(parents=True, exist_ok=True)
    moy = {"type": ctype, "permissions": list(perms)}
    (d / "manifest.json").write_text(json.dumps({
        "format": "moy-1", "version": 1, "title": title,
        "id": "local." + folder.replace(".moy", ""),
        "runtime": "python", "main": "main.py", "moybyte": moy,
    }), encoding="utf-8")
    (d / "main.py").write_text(
        "P = 0\ndef _init():\n    global P\n    P = players()\ndef _update(dt): pass\ndef _draw(): cls(0)\n",
        encoding="utf-8",
    )
    return str(d)


def _drain(ws):
    for _ in range(4):
        ws.run_deferred()


class _FakeLink:
    def __init__(self, available=True, beaming=False):
        self.started = 0
        self.announced = []
        self.offered = []
        self._avail = available
        self._beaming = beaming

    def available(self):
        return self._avail

    def start(self):
        self.started += 1

    def announce(self, title, state=0, fps=None):
        self.announced.append((title, state))

    def offer(self, ws, title):
        self.offered.append(title)

    def end_match(self, ws):
        ws.netplay = None

    def stop(self, ws=None):
        pass

    def poll(self, ws=None):
        pass


def test_multiplayer_screen_rows_and_greying_per_board(tmp_path):
    carts = tmp_path / "carts"
    _make_cart(carts, "mp.moy", "Brick Two", perms=("graphics", "multiplayer"))
    _make_cart(carts, "couch.moy", "Couch Only", perms=("graphics",))
    ws = host_app.build_workstation(str(carts))
    mp = next(c for c in ws.carts.all if c["title"] == "Brick Two")
    couch = next(c for c in ws.carts.all if c["title"] == "Couch Only")
    sheet = ws.play_sheet

    def ids(cart):
        sheet.open_lobby(cart)
        got = [r["id"] for r in sheet.rows]
        sheet.cancel()
        _drain(ws)
        return got

    # Without the multiplayer permission Nearby is absent, not grey.
    ws.open(couch)
    assert ids(couch) == []
    # ...and Same screen is grey with its reason, with no second controller.
    assert not sheet.same_live and sheet.same_sub
    ws.spine.exit_to_caller()

    # With the permission and no link, Nearby is a grey row with its reason.
    ws.open(mp)
    ws.link = None
    sheet.open_lobby(mp)
    assert [(r["id"], r["live"]) for r in sheet.rows] == [("nb_off", False)]
    sheet.cancel()
    _drain(ws)

    # With a live link, Host a game is live; while beaming, Nearby is grey.
    ws.link = _FakeLink()
    assert ids(mp)[0] == "host"
    ws.link._beaming = True
    assert ids(mp) == ["nb_off"]

    # The T-Deck's inputs: with a connected second keyboard, Same screen is live.
    ble = _FakeBle(ws.input, connected=True)
    ws.keyboard = types.SimpleNamespace(src=ws.input.source("kbd"))
    ws.ble_keyboard = ble
    ws.input_kinds = dict(TDECK_INPUTS)
    sheet.open_lobby(mp)
    assert sheet.same_live
    sheet.cancel()
    _drain(ws)
    ble.state = "idle"
    sheet.open_lobby(mp)
    assert not sheet.same_live
    sheet.cancel()


def test_grey_row_ignores_press_and_cancel_returns_to_game(tmp_path):
    carts = tmp_path / "carts"
    _make_cart(carts, "mp.moy", "Brick Two", perms=("graphics", "multiplayer"))
    ws = host_app.build_workstation(str(carts))
    ws.link = None
    mp = next(c for c in ws.carts.all if c["title"] == "Brick Two")

    # Opening a 2P game launches straight into the game with no OS popup.
    ws.open(mp)
    assert ws.play_sheet.open is False
    assert ws.screen == "desktop"
    assert ws.cart["title"] == "Brick Two"

    # Calling moybyte.lobby() opens the fullscreen OS Multiplayer Lobby.
    assert ws.play_sheet.open_lobby() is True
    assert ws.play_sheet.open is True
    assert ws.play_sheet.card == "multiplayer"
    assert ws.play_sheet.same_live is False

    # Activating a grey row (Same Screen without 2nd controller, or nb_off) keeps lobby open.
    ws.play_sheet.chosen(ps.SAME)
    ws.play_sheet.chosen("nb_off")
    _drain(ws)
    assert ws.play_sheet.open is True

    # Backing out closes the OS lobby and returns cleanly to the running game.
    ws.play_sheet.cancel()
    _drain(ws)
    assert ws.play_sheet.open is False
    assert ws.screen == "desktop"
    assert ws.ns["P"] == 1


def test_direct_launch_never_arms_radio_and_lobby_arms_only_when_opened(tmp_path):
    carts = tmp_path / "carts"
    _make_cart(carts, "mp.moy", "Brick Two", perms=("graphics", "multiplayer"))
    ws = host_app.build_workstation(str(carts))
    link = _FakeLink()
    ws.link = link
    mp = next(c for c in ws.carts.all if c["title"] == "Brick Two")

    # Launching a 2P game directly never arms radio; Pause stays compact (no Multiplayer row).
    ws.open(mp)
    assert ws.play_sheet.open is False
    assert ws.screen == "desktop"
    assert ws.ns["P"] == 1
    assert link.started == 0 and link.offered == []

    ws.pause.show()
    assert "Multiplayer" not in ws.pause.rows
    ws.pause.close()

    # Opening the fullscreen OS Multiplayer Lobby arms radio; backing out drops it.
    assert ws.play_sheet.open_lobby() is True
    assert ws.play_sheet.open is True and ws.play_sheet.card == "multiplayer"
    assert link.started == 1
    ws.play_sheet.cancel()
    assert ws.play_sheet.open is False

    # If the radio fails to start (e.g. ESP_ERR_NO_MEM 257), never pretend to scan.
    link.error = "257"
    link.active = False
    ws.play_sheet.open_lobby()
    assert any(r["id"] == "nb_off" and "Radio couldn't start" in r["label"]
               for r in ws.play_sheet.rows)
    ws.play_sheet.cancel()

    # A radio with no ESP-NOW (a P4's C6 on its vendor's firmware): a sentence,
    # no number, and nothing to host.
    link.error = "262"
    for usable in (True, False):            # the first try, and after it
        link.available = lambda usable=usable: usable
        ws.play_sheet.open_lobby()
        assert [(r["label"], r["live"], r["sub"]) for r in ws.play_sheet.rows] == [
            ("This console can't play over the radio", False, "")]
        ws.play_sheet.cancel()


def test_same_screen_runs_two_players_with_chooser_as_p0_and_clears_on_exit(tmp_path):
    carts = tmp_path / "carts"
    _make_cart(carts, "mp.moy", "Brick Two", perms=("graphics", "multiplayer"))
    ws = host_app.build_workstation(str(carts))
    link = _FakeLink()
    ws.link = link
    kbd = ws.input.source("kbd")
    ble = _FakeBle(ws.input, connected=True)
    ws.keyboard = types.SimpleNamespace(src=kbd)
    ws.ble_keyboard = ble
    ws.input_kinds = dict(TDECK_INPUTS)
    mp = next(c for c in ws.carts.all if c["title"] == "Brick Two")

    ws.open(mp)
    assert ws.ns["P"] == 1
    ws.play_sheet.open_lobby()
    assert ws.play_sheet.same_live is True
    ws.last_input_src = "ble"          # BLE keyboard chose SAME SCREEN
    ws.play_sheet.chosen(ps.SAME)
    _drain(ws)
    assert ws.play_sheet.open is False
    assert ws.screen == "desktop"
    assert ws.ns["P"] == 2
    assert ble.src.player == 0 and kbd.player == 1

    # Exiting clears the per-run player assignment.
    ws.spine.exit_to_caller()
    assert ble.src.player == 0 and kbd.player == 0


def test_editor_play_and_in_game_title_menu_opens_os_lobby(tmp_path):
    ws = host_app.build_workstation(str(tmp_path / "carts"))
    link = _FakeLink()
    ws.link = link
    bs = next(c for c in ws.carts.all if c["title"] == "Brick Siege")

    # Editor PLAY launches straight into the game with no OS popup.
    ws.open_in_editor(bs)
    assert ws.screen == "menu"
    assert link.started == 0
    ws.editor_app.leave()
    assert ws.play_sheet.open is False
    assert ws.screen == "desktop"
    assert link.started == 0

    # Brick Siege opens on its in-game title menu (PRESS A TO PLAY).
    assert ws.ns["mode"] == "title"
    # Press A -> the choice: SINGLE PLAYER / MULTIPLAYER.
    ws.input.set_held("a", True)
    ws.input.begin_frame()
    ws.frame(1 / 30)
    ws.input.set_held("a", False)
    ws.input.begin_frame()
    ws.frame(1 / 30)
    assert ws.ns["mode"] == "pick" and ws.ns["choice"] == 0

    # Down -> MULTIPLAYER, A -> calls moybyte.lobby() -> fullscreen OS Multiplayer Lobby!
    ws.input.set_held("down", True)
    ws.input.begin_frame()
    ws.frame(1 / 30)
    ws.input.set_held("down", False)
    ws.input.set_held("a", True)
    ws.input.begin_frame()
    ws.frame(1 / 30)
    ws.input.set_held("a", False)
    assert ws.play_sheet.open is True and ws.play_sheet.card == "multiplayer"
    assert ws.frame_state.dirty is True
    assert link.started == 1

    # Cancel returns cleanly to Brick Siege's mode choice menu.
    ws.play_sheet.cancel()
    _drain(ws)
    assert ws.play_sheet.open is False
    assert ws.ns["mode"] == "pick"


def test_fullscreen_lobby_draws_on_handheld_and_desk(tmp_path):
    carts = tmp_path / "carts"
    _make_cart(carts, "mp.moy", "Brick Two", perms=("graphics", "multiplayer"))
    ws = host_app.build_workstation(str(carts))
    mp = next(c for c in ws.carts.all if c["title"] == "Brick Two")
    ws.open(mp)
    ws.play_sheet.open_lobby()
    assert ws.play_sheet.open is True
    # Paint a frame to prove the fullscreen uitree page compiles and renders cleanly.
    ws.frame(0.016)
    assert ws.play_sheet.open is True
    ws.play_sheet.cancel()
    _drain(ws)
    assert ws.play_sheet.open is False


# -- Phase C: Nearby, Host/Guest lobbies, Pause, End card, dev verbs --------

def _two_linked_ws(tmp_path, rssi=None):
    import test_espnow_link as E
    from runtime import players as P
    air, clock = E._Air(), E._Clock()
    wss = []
    for i, (mac, name) in enumerate(((b"\x01" * 6, "Ada"), (b"\x02" * 6, "Bo"))):
        ws = host_app.build_workstation(str(tmp_path / ("c%d" % i)))
        radio = E._FakeRadio(air, mac, rssi=rssi)
        radio.wlan = E._FakeWlan(mac)
        ws.link = P.EspNowLink(
            board="tdeck", name=name, ticks_ms=clock,
            radio=radio, wlan=radio.wlan,
            launch=P.launch_cart, on_lobby=P.on_match_lobby, on_end=P.on_match_end,
        )
        wss.append(ws)
    return air, clock, wss[0], wss[1]


def _step_both(clock, a, b, ms=20):
    clock.advance(ms)
    for ws in (a, b):
        if ws.link.active:
            ws.link._m.poll(clock())
        ws.frame(ms / 1000.0)
        ws.run_deferred()


def test_phase_c_nearby_host_guest_start_back_to_lobby_and_end_card(tmp_path):
    air, clock, a, b = _two_linked_ws(tmp_path, rssi=-52)
    cart_a = next(c for c in a.carts.all if c["title"] == "Brick Siege")
    cart_b = next(c for c in b.carts.all if c["title"] == "Brick Siege")

    # Both open Brick Siege directly, then open the fullscreen OS Multiplayer Lobby.
    a.open(cart_a)
    b.open(cart_b)
    assert a.play_sheet.open is False and b.play_sheet.open is False
    a.play_sheet.open_lobby()
    b.play_sheet.open_lobby()
    assert a.play_sheet.card == "multiplayer" and b.play_sheet.card == "multiplayer"
    assert any(r["id"] == "scan" for r in b.play_sheet.rows)

    # Host picks "Host a game": Start is grey until guest joins.
    a.play_sheet.chosen("host")
    assert a.play_sheet.card == "host"
    assert next(r for r in a.play_sheet.rows if r["id"] == "start")["live"] is False

    # Guest discovers host in Nearby with signal bars (4 bars for -52 dBm).
    _step_both(clock, a, b)
    join_rows = [r for r in b.play_sheet.rows if r["id"].startswith("join:")]
    assert len(join_rows) == 1
    assert join_rows[0]["label"] == "Ada" and join_rows[0]["signal"] == 4
    assert join_rows[0]["live"] is True

    # Guest taps Ada -> enters guest lobby, host sees Bo ready & Start goes live.
    b.play_sheet.chosen(join_rows[0]["id"])
    assert b.play_sheet.card == "guest"
    _step_both(clock, a, b)
    assert next(r for r in a.play_sheet.rows if r["id"] == "start")["live"] is True
    assert "Bo" in a.play_sheet.p2_label

    # Host taps Start -> both consoles launch Brick Siege in lockstep (menu skipped)!
    a.play_sheet.chosen("start")
    _step_both(clock, a, b)
    _step_both(clock, a, b)
    assert a.play_sheet.open is False and b.play_sheet.open is False
    assert a.netplay is not None and b.netplay is not None
    assert a.netplay.index == 0 and b.netplay.index == 1
    assert a.ns["mode"] == "play" and b.ns["mode"] == "play"

    # Host opens PauseMenu -> local_paused=True, peer sees peer_paused=True.
    a.pause.show()
    assert a.netplay.local_paused is True
    _step_both(clock, a, b)
    assert b.netplay.peer_paused is True
    a.pause.close()
    assert a.netplay.local_paused is False

    # Guest chooses Back to Lobby -> BOTH return to their lobby pages, slots intact!
    b.pause.show()
    assert "Restart" not in b.pause.rows and "Restart Match" not in b.pause.rows
    b.pause.choose(b.pause.rows.index("Back to Lobby"))
    _step_both(clock, a, b)
    assert b.play_sheet.open is True and b.play_sheet.card == "guest"
    assert a.play_sheet.open is True and a.play_sheet.card == "host"
    assert next(r for r in a.play_sheet.rows if r["id"] == "start")["live"] is True

    # Host starts again -> Guest quits from PauseMenu -> Host gets End screen!
    a.play_sheet.chosen("start")
    _step_both(clock, a, b)
    _step_both(clock, a, b)
    assert a.netplay is not None and b.netplay is not None

    b.pause.show()
    b.pause.choose(b.pause.rows.index("Quit"))
    _step_both(clock, a, b)
    assert a.netplay is None
    assert a.play_sheet.open is True and a.play_sheet.card == "end"
    assert "Bo left" in a.play_sheet.note

    # Host picks Play solo on End screen -> runs solo with players() == 1, no radio.
    a.play_sheet.chosen("solo")
    _step_both(clock, a, b)
    assert a.play_sheet.open is False
    assert a.netplay is None
    assert a.input.players.count() == 1
    assert a.link.active is False


def test_nearby_signal_omitted_when_none_and_proto3_row_is_grey(tmp_path):
    from runtime import players as P
    air, clock, a, b = _two_linked_ws(tmp_path, rssi=None)
    cart_a = next(c for c in a.carts.all if c["title"] == "Brick Siege")
    a.open(cart_a)
    a.play_sheet.open_lobby()
    old = bytes([P.PROTO - 1, P.T_BEACON, 1]) + b"OldBox|tdeck|Brick Siege|30|1"
    full = (bytes([P.PROTO, P.T_BEACON, 3])
            + b"FullBox|tdeck|Brick Siege|30|1|moybyte.brick_siege|1|00001234|2/2|0")
    a.link._dispatch(a, b"\x08" * 6, old, rssi=None)
    a.link._dispatch(a, b"\x09" * 6, full, rssi=None)
    a.play_sheet.tick()
    by_label = {r["label"]: r for r in a.play_sheet.rows}
    assert by_label["OldBox"]["live"] is False
    assert by_label["OldBox"]["value"] == "needs an update"
    assert by_label["OldBox"]["signal"] == -1
    assert by_label["FullBox"]["live"] is False
    assert by_label["FullBox"]["value"] == "2/2 full"
    assert by_label["FullBox"]["signal"] == -1


def test_dev_channel_link_lobby_verbs_drive_a_match(tmp_path):
    from runtime.boot import devch_links as dl
    air, clock, a, b = _two_linked_ws(tmp_path)
    dl.link(None, a, ["link", "host", "Brick Siege"], "link host Brick Siege")
    dl.link(None, b, ["link", "look", "Brick Siege"], "link look Brick Siege")
    _step_both(clock, a, b)
    dl.link(None, b, ["link", "join", "Ada"], "link join Ada")
    _step_both(clock, a, b)
    dl.link(None, a, ["link", "start"], "link start")
    _step_both(clock, a, b)
    assert a.netplay is not None and b.netplay is not None
    assert a.netplay.index == 0 and b.netplay.index == 1
    dl.link(None, a, ["link", "back"], "link back")
    _step_both(clock, a, b)
    assert a.netplay is None and b.netplay is None
    assert a.play_sheet.card == "host" and b.play_sheet.card == "guest"
    dl.link(None, a, ["link", "leave"], "link leave")
    _step_both(clock, a, b)
    assert a.link.lobby_info() is None


def test_go_home_cancels_open_play_sheet(tmp_path):
    """Leaving a cart via go_home() while the fullscreen lobby is open must
    tear down the lobby and drop its radio lease so it never lingers over
    the launcher or the next cart opened."""
    air, clock, a, _b = _two_linked_ws(tmp_path)
    cart_a = next(c for c in a.carts.all if c["title"] == "Brick Siege")
    a.open(cart_a)
    a.play_sheet.open_lobby()
    assert a.play_sheet.open is True
    assert a.link.active is True
    a.home.go_home()
    assert a.play_sheet.open is False
    assert a.link.active is False


# The CoreS3's inputs (its moy_runtime.INPUT_KINDS): the Gamepad3, the touch,
# and a Bluetooth keyboard's source; and a touch desk's (wire_input's).
CORES3_INPUTS = (("pad", "pad"), ("touch", "touch"), ("ble", "keys"))
P4_INPUTS = (("touch", "touch"), ("ble", "keys"))


def _board(kinds, keyboard=None, ble=None):
    ws = types.SimpleNamespace(input=_mi.InputTable(), keyboard=keyboard,
                               ble_keyboard=ble, same_screen_armed=None)
    ws.input_kinds = dict(kinds)
    return ws


def test_a_built_in_pad_and_a_usb_pad_are_two_controllers():
    """The CoreS3: its Gamepad3 beside a USB pad is SAME SCREEN, with no
    Bluetooth keyboard connected (the central is there, idle)."""
    ws = _board(CORES3_INPUTS)
    ws.ble_keyboard = _FakeBle(ws.input, connected=False)
    assert ps.controllers(ws) == ["pad"]
    live, why, _ = ps.same_screen_sources(ws)
    assert not live and "two" in why.lower()
    ws.input_kinds["usbpad"] = "pad"                     # PadWatch: input_joined
    assert ps.controllers(ws) == ["pad", "usbpad"]
    assert ps.same_screen_sources(ws) == (True, "", ("pad", "usbpad"))
    assert ps.apply_same_screen(ws, chooser="usbpad") is True
    assert ws.input.source("usbpad").player == 0 and ws.input.source("pad").player == 1
    ps.clear_same_screen(ws)
    assert ws.input.source("usbpad").player == 0 and ws.input.source("pad").player == 0


def test_a_touch_desk_seats_two_pads_and_not_an_absent_keyboard():
    """A P4: its "ble" source is a keyboard only while one is connected, so
    one USB pad is one controller, and two pads are two."""
    ble = _FakeBle(_mi.InputTable(), connected=False)
    ws = _board(P4_INPUTS, keyboard=ble, ble=ble)
    ws.input_kinds["usbpad"] = "pad"
    assert ps.controllers(ws) == ["usbpad"]
    assert not ps.same_screen_sources(ws)[0]
    ws.input_kinds["usbpad2"] = "pad"
    assert ps.same_screen_sources(ws) == (True, "", ("usbpad", "usbpad2"))
    ble.state = "ready"                                  # the keyboard and one pad
    del ws.input_kinds["usbpad2"]
    assert ps.controllers(ws) == ["ble", "usbpad"]


def test_the_t_decks_keyboard_and_trackball_are_one_controller():
    ws = _board(TDECK_INPUTS)
    assert ps.controllers(ws) == ["kbd"]
    ws.input_kinds["blepad"] = "pad"
    assert ps.same_screen_sources(ws) == (True, "", ("kbd", "blepad"))
    assert ps.apply_same_screen(ws, chooser="ball") is True, "the trackball is the keyboard's"
    assert ws.input.source("kbd").player == 0 and ws.input.source("blepad").player == 1


def test_same_screen_runs_a_built_in_and_a_usb_pad(tmp_path):
    """The whole path on a CoreS3-shaped console: the USB pad joins, the
    lobby's SAME SCREEN is live, and the game runs two players."""
    carts = tmp_path / "carts"
    _make_cart(carts, "mp.moy", "Brick Two", perms=("graphics", "multiplayer"))
    ws = host_app.build_workstation(str(carts))
    ws.link = _FakeLink()
    ws.ble_keyboard = _FakeBle(ws.input, connected=False)
    ws.use_inputs(CORES3_INPUTS)
    mp = next(c for c in ws.carts.all if c["title"] == "Brick Two")
    ws.open(mp)
    ws.play_sheet.open_lobby()
    assert ws.play_sheet.same_live is False
    ws.play_sheet.cancel()
    _drain(ws)
    ws.input_joined("usbpad", "pad")
    ws.play_sheet.open_lobby()
    assert ws.play_sheet.same_live is True
    ws.play_sheet.chosen(ps.SAME)
    _drain(ws)
    assert ws.ns["P"] == 2
    assert ws.input.source("usbpad").player == 0 and ws.input.source("pad").player == 1
    ws.spine.exit_to_caller()
    assert ws.input.source("usbpad").player == 0 and ws.input.source("pad").player == 0
