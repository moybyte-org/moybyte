"""End-to-end host tests for Moy Party Pack (tests/fixtures/partypack.moy,
moybyte-org/carts' carts/partypack/), the Lua cart Zero Button Mode
(device/zero_button.py) speaks to."""
import shutil
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "device"))
sys.path.insert(0, str(ROOT))

import zero_button as zb  # noqa: E402
from runtime import host_app  # noqa: E402
from runtime import players as P  # noqa: E402
from tests import test_espnow_link as E  # noqa: E402

CART_DIR = ROOT / "tests" / "fixtures" / "partypack.moy"


def _make_ws(tmp_path, name, air, mac, clock):
    root = tmp_path / name
    shutil.copytree(CART_DIR, root / CART_DIR.name)
    ws = host_app.build_workstation(str(root))
    radio = E._FakeRadio(air, mac)
    radio.wlan = E._FakeWlan(mac)
    ws.link = P.EspNowLink(
        board="tdeck", name=name, ticks_ms=clock,
        radio=radio, wlan=radio.wlan,
        launch=P.launch_cart, on_lobby=P.on_match_lobby, on_end=P.on_match_end,
    )
    cart = next(c for c in ws.carts.all if c.get("id") == "partypack")
    return ws, cart, radio


def _tick(ws, clock, n=1, dt_ms=33):
    for _ in range(n):
        clock.advance(dt_ms)
        if ws.link.active:
            ws.link._m.poll(clock())
        ws.input.begin_frame()
        ws.frame(dt_ms / 1000.0)
        ws.run_deferred()


def _tap(ws, clock, x, y):
    ws.pointer.place(x, y)
    ws.pointer.down = True
    ws.pointer.click = True
    _tick(ws, clock, 1)
    ws.pointer.down = False
    ws.pointer.click = False
    _tick(ws, clock, 1)


def test_party_pack_cover_is_valid_128x128_indexed_png():
    im = Image.open(CART_DIR / "cover.png")
    assert im.size == (128, 128)
    assert im.mode == "P"


def test_lua_game_with_multiplayer_opens_net_port_42_without_app_roles(tmp_path):
    air, clock = E._Air(), E._Clock()
    ws, cart, _radio = _make_ws(tmp_path, "host", air, b"\xaa\x01\x02\x03\x04\x05", clock)
    ws.open(cart)
    _tick(ws, clock, 3)
    assert ws.run.player.cart_error is None
    # Role select -> tap HOST A PARTY card (24, 116, 272, 46)
    _tap(ws, clock, 160, 140)
    _tick(ws, clock, 3)
    assert ws.run.player.cart_error is None
    # Port 42 is open and radio is active while in Host Lobby!
    assert ws.link.active is True
    assert ws.link.port_drops(42) == 0
    # Closing back to role select closes port 42 cleanly.
    _tap(ws, clock, 20, 10)
    _tick(ws, clock, 2)
    assert ws.run.player.cart_error is None


def test_party_pack_host_talks_to_zero_button_mode_end_to_end(tmp_path):
    """Real Lua Moy Party Pack Host on channel 6 <-> real zero_button.ButtonSession
    starting on channel 1: sweeps, locks onto channel 6, buzzes, gets LED strobe."""
    air, clock = E._Air(), E._Clock()
    host_mac = b"\xe0\x72\xa1\xcc\xe7\x08"
    c3_mac = b"\x88\x56\xa6\x76\xe5\x5c"
    ws, cart, hr = _make_ws(tmp_path, "host", air, host_mac, clock)
    # Host sits on an AP on Wi-Fi channel 6.
    hr.wlan.ch = 6
    hr.wlan.assoc = True

    c3_radio = E._FakeRadio(air, c3_mac)
    c3_radio.wlan = E._FakeWlan(c3_mac)  # starts on channel 1 (unassociated)
    def _c3_chan(ch=0):
        if ch > 0:
            c3_radio.wlan.ch = ch
        return c3_radio.wlan.ch
    c3_radio.channel = _c3_chan
    c3_radio.active(True)
    c3_radio.add_peer(zb.BCAST)
    c3_pressed = [False]
    c3_leds = []

    sess = zb.ButtonSession(
        c3_radio, c3_mac, 1, "C3-E55C",
        read_pressed=lambda: c3_pressed[0],
        set_led=lambda on: c3_leds.append(on),
        now_ms=clock,
        sleep_ms=clock.advance,
    )
    sess.start()

    ws.open(cart)
    _tick(ws, clock, 2)
    # Enter HOST lobby
    _tap(ws, clock, 160, 140)
    # Pump both Host and C3 ButtonSession: C3 sweeps ch 1 -> ch 6 and locks on!
    for _ in range(25):
        _tick(ws, clock, 1, dt_ms=40)
        sess.step()
    assert sess.host_mac == host_mac
    assert c3_radio.wlan.ch == 6
    assert sess.host_proto in (3, 4)

    # Host starts Quiz Buzzer (tap 1. QUIZ BUZZER at 8, 178, 98, 24)
    _tap(ws, clock, 50, 190)
    _tick(ws, clock, 3)

    # C3 player presses BOOT -> sends MPB -> Host locks #1 and strobes C3 LED (led_mode=2)!
    c3_pressed[0] = True
    sess.step()
    clock.advance(zb.DEBOUNCE_MS)
    sess.step()
    for _ in range(6):
        _tick(ws, clock, 1, dt_ms=33)
        sess.step()
    assert sess.led_mode == 2

    # Host taps "+1 OK" at (10, 126, 98, 28) -> awards point & clears C3 LED!
    _tap(ws, clock, 55, 140)
    for _ in range(6):
        _tick(ws, clock, 1, dt_ms=33)
        sess.step()
    assert sess.led_mode == 0
    assert ws.run.player.cart_error is None


def test_party_pack_host_and_handheld_guest_across_modes(tmp_path):
    """Two consoles running Moy Party Pack: Host + Handheld Guest across all 3 modes."""
    air, clock = E._Air(), E._Clock()
    ws_h, cart_h, _ = _make_ws(tmp_path, "host", air, b"\xaa\x00\x00\x00\x00\x01", clock)
    ws_g, cart_g, _ = _make_ws(tmp_path, "guest", air, b"\xbb\x00\x00\x00\x00\x02", clock)

    ws_h.open(cart_h)
    ws_g.open(cart_g)
    for _ in range(3):
        _tick(ws_h, clock, 1)
        _tick(ws_g, clock, 1)

    # WS H -> HOST, WS G -> GUEST
    _tap(ws_h, clock, 160, 140)
    _tap(ws_g, clock, 160, 195)
    for _ in range(15):
        _tick(ws_h, clock, 1, dt_ms=33)
        _tick(ws_g, clock, 1, dt_ms=33)
    assert ws_h.run.player.cart_error is None
    assert ws_g.run.player.cart_error is None

    # Exercise Quick-Draw Reaction (tap 2. QUICK-DRAW at 111, 178, 98, 24)
    _tap(ws_h, clock, 160, 190)
    for _ in range(5):
        _tick(ws_h, clock, 1, dt_ms=33)
        _tick(ws_g, clock, 1, dt_ms=33)
    # Guest taps giant buzzer early -> false start handled cleanly
    _tap(ws_g, clock, 160, 128)
    for _ in range(5):
        _tick(ws_h, clock, 1, dt_ms=33)
        _tick(ws_g, clock, 1, dt_ms=33)
    assert ws_h.run.player.cart_error is None

    # Back to Lobby -> start Moy Hurdle Sprint (tap 3. HURDLES at 214, 178, 98, 24)
    _tap(ws_h, clock, 20, 10)
    _tick(ws_h, clock, 2)
    _tap(ws_h, clock, 260, 190)
    for _ in range(80):
        _tick(ws_h, clock, 1, dt_ms=40)
        _tick(ws_g, clock, 1, dt_ms=40)
    assert ws_h.run.player.cart_error is None
    assert ws_g.run.player.cart_error is None


def test_a_lua_game_holds_only_the_device_permissions_it_was_granted():
    """A game's grant is prefs and, for a Lua game, the device permissions
    among those the owner granted (the trust ladder): the manifest asking is
    not enough, and no role comes with them."""
    from runtime import player
    lua = {"runtime": "lua", "permissions": ["graphics", "multiplayer", "leds"]}
    assert player._game_perms(lua, ("graphics", "multiplayer")) == ("multiplayer", "prefs")
    assert player._game_perms(lua, ("graphics",)) == ("prefs",)
    assert player._game_perms(lua, ()) == ("prefs",)
    py = {"runtime": "python", "permissions": ["multiplayer"]}
    assert player._game_perms(py, ("multiplayer",)) == ("prefs",)


def _lobby_glass(tmp_path, monkeypatch, code=None, off=()):
    """The glass of Moy Party Pack's host lobby once HOST is tapped, the
    radio's open answering `code` (dev_handles' negated code; None: it
    opens) and the permissions `off` turned off in Settings first."""
    import app_perms
    import dev_handles
    if code is not None:
        monkeypatch.setattr(dev_handles, "open", lambda pid, name, cfg=None: code)
    air, clock = E._Air(), E._Clock()
    ws, cart, _radio = _make_ws(tmp_path / ("%s%s" % (code, "".join(off))), "host", air,
                                b"\xaa\x01\x02\x03\x04\x05", clock)
    for perm in off:
        ws.consent.turn(app_perms.app_id(cart), perm, False)
    ws.open(cart)
    _tick(ws, clock, 3)
    _tap(ws, clock, 160, 140)
    _tick(ws, clock, 3)
    assert ws.run.player.cart_error is None
    cv = ws.sys_canvas
    rows = [bytes(cv._buf[y * cv.w * 2:(y + 1) * cv.w * 2]) for y in range(cv.h)]
    monkeypatch.undo()
    return rows


def _box(rows, x0, y0, x1, y1):
    return b"".join(r[x0 * 2:x1 * 2] for r in rows[y0:y1])


def test_the_lobby_says_why_the_radio_did_not_open(tmp_path, monkeypatch):
    """Each code the console's radio open answers (dev_handles.open: no
    radio, the permission off, the port another app's, no room, a radio
    that would not start) draws its own words over the slots nobody can
    join, and the lobby's bar keeps no ERR chip; a game whose "Talk to
    nearby consoles" is off (no dev_open at all) says what the refusal
    does."""
    import dev_handles as D
    ok = _lobby_glass(tmp_path, monkeypatch)
    words, chip = (0, 94, 320, 166), (200, 2, 240, 22)
    said = {c: _lobby_glass(tmp_path, monkeypatch, c)
            for c in (D.ABSENT, D.DENIED, D.BUSY, D.FULL, D.IO, D.NOMEM, D.BAD)}
    for c, rows in said.items():
        assert _box(rows, *words) != _box(ok, *words), c
        assert _box(rows, *chip) == _box(ok, *chip), c
    groups = ((D.ABSENT,), (D.DENIED,), (D.BUSY,), (D.FULL,), (D.IO, D.NOMEM, D.BAD))
    seen = []
    for g in groups:
        first = _box(said[g[0]], *words)
        assert all(_box(said[c], *words) == first for c in g), g
        assert first not in seen, g
        seen.append(first)
    off = _lobby_glass(tmp_path, monkeypatch, off=("multiplayer",))
    assert _box(off, *words) == _box(said[D.DENIED], *words)
