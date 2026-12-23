"""The ESP-NOW owner: discovery, pairing and dispatch (#7/#65 Phase 2).

No radio here -- a fake one, which MODELS THE TRAPS the real hardware taught us
(2026-08-20, T-Deck <-> Guition) rather than an idealised link:

  * reconfiguring rxbuf on a LIVE radio raises, permanently, until an active
    cycle -- so the fake raises too, and the order test below is what stops
    somebody "tidying" the recipe back into the shape that desyncs the ring;
  * send() reports success whether or not anything is delivered, because the
    real link-layer ack does exactly that.

The protocol half is board-agnostic on purpose (every hardware handle is built
inside a guarded method), which is what lets the whole handshake and a full
two-console match run here instead of only on glass.
"""

import ctypes
import json
import types

import pytest

from runtime import players as moy_espnow, players as netplay, players as players_mod

BROADCAST = moy_espnow.BROADCAST


class _Air:
    """The shared medium. `lossy` drops every nth frame; `deaf` cuts it dead."""

    def __init__(self):
        self.radios = {}
        self.deaf = False
        self.sent = 0

    def carry(self, src, dst, payload):
        self.sent += 1
        if self.deaf:
            return
        ch = _ch(self.radios.get(src))
        for mac, r in self.radios.items():
            if mac == src or _ch(r) != ch:
                continue
            if dst == BROADCAST or dst == mac:
                r.inbox.append((src, payload))


def _ch(radio):
    """The channel a fake radio is on: its station's (one channel for all
    when the test gave it none)."""
    w = getattr(radio, "wlan", None)
    return 1 if w is None else w.ch


class _FakeRadio:
    def __init__(self, air, mac, rssi=None):
        self.air = air
        self.mac = mac
        self.inbox = []
        self.on = False
        self.peers = set()
        self.cfg = {}
        self.log = []
        self.rssi = rssi
        self._last_rssi = None
        air.radios[mac] = self

    def config(self, **kw):
        if "rxbuf" in kw and self.on:
            # The measured trap: a live rxbuf change desyncs the ring for good.
            raise ValueError("ESPNow.recv(): buffer error")
        self.cfg.update(kw)
        self.log.append(("config", tuple(sorted(kw))))

    def active(self, on=None):
        if on is None:
            return self.on
        self.on = bool(on)
        self.log.append(("active", self.on))
        return self.on

    def add_peer(self, mac):
        self.peers.add(bytes(mac))

    def send(self, mac, payload, sync=False):
        # Returns True regardless of delivery -- the ack lies, and code written
        # against this fake must not come to depend on it telling the truth.
        self.air.carry(self.mac, bytes(mac), bytes(payload))
        return True

    def irecv(self, timeout=0):
        if not self.inbox:
            self._last_rssi = None
            return (None, None)
        item = self.inbox.pop(0)
        self._last_rssi = self.rssi
        return item

    def last_rssi(self):
        return self._last_rssi


class _FakeWlan:
    """The station a link reads. It refuses a power-save mode: that is the
    idle ladder's alone (native/moy_net/moy_net.h), never a match's."""

    def __init__(self, mac):
        self._mac = mac
        self.ch = 1
        self.assoc = False              # associated: pinned to the AP's channel

    def active(self, on=None):
        return True

    def isconnected(self):
        return self.assoc

    def config(self, *a, **kw):
        assert "pm" not in kw and a[:1] != ("pm",), "a link sets no power save"
        if kw:
            if "channel" in kw:
                if self.assoc:
                    raise OSError("the station is associated")
                self.ch = int(kw["channel"])
            return None
        if a and a[0] == "channel":
            return self.ch
        if a and a[0] == "mac":
            return self._mac
        return None


class _Clock:
    def __init__(self):
        self.t = 1000

    def __call__(self):
        return self.t

    def advance(self, ms):
        self.t += ms


class _Input:
    def __init__(self):
        self.down = set()

    def held(self, name, player=None):
        return name in self.down


class _Ws:
    """The slice of the Workstation a link touches."""

    def __init__(self):
        self.input = _Input()
        self.input.players = players_mod.PlayerRouter(self.input)
        self.netplay = None
        self.launched = []
        self.run = types.SimpleNamespace(project=types.SimpleNamespace(config=None))


def _link(air, clock, mac, board="tdeck", name="A", launch=None, on_lobby=None,
          on_end=None, rssi=None):
    radio, wlan = _FakeRadio(air, mac, rssi=rssi), _FakeWlan(mac)
    radio.wlan = wlan
    lk = moy_espnow.EspNowLink(board=board, name=name, ticks_ms=clock,
                               radio=radio, wlan=wlan, launch=launch,
                               on_lobby=on_lobby, on_end=on_end)
    lk.start()
    return lk


def _pair(launch=None, on_lobby=None, on_end=None, rssi=None):
    air, clock = _Air(), _Clock()
    a = _link(air, clock, b"\x01" * 6, "tdeck", "Ada", launch, on_lobby, on_end, rssi=rssi)
    b = _link(air, clock, b"\x02" * 6, "guition_s3", "Bo", launch, on_lobby, on_end, rssi=rssi)
    return air, clock, a, b


def _see_each_other(a, b, clock, cart="Brick Siege"):
    a.announce(cart, 0)
    b.announce(cart, 0)
    clock.advance(10)
    a.poll()
    b.poll()


def _join_lobby(a, b, clock, wsa, wsb, cart="Brick Siege", cart_id="moybyte.brick_siege",
                version=1, fps_a=None, fps_b=None):
    """A hosts a lobby and B discovers and joins it (ready, before START)."""
    assert a.lobby_host(wsa, cart, cart_id=cart_id, version=version, fps=fps_a) is True
    b.looking(cart, fps=fps_b)
    clock.advance(10)
    b.poll(wsb)
    found = b.sessions_for(cart_id, cart)
    assert found, "guest heard host's lobby beacon"
    p = found[0]
    assert b.lobby_join(p.mac, p.lobby_id, p.cart, p.cart_id, p.cart_version,
                        p.ch, fps=fps_b) is True
    clock.advance(10)
    a.poll(wsa)
    b.poll(wsb)
    lob = a.lobby_info()
    assert lob is not None and lob.has_guest and lob.guest_ready
    return p


def _start_lobby(a, b, clock, wsa, wsb, cart="Brick Siege", cart_id="moybyte.brick_siege",
                 version=1, fps_a=None, fps_b=None, seed=None):
    """Form a lobby and start the match on both consoles."""
    _join_lobby(a, b, clock, wsa, wsb, cart=cart, cart_id=cart_id, version=version,
                fps_a=fps_a, fps_b=fps_b)
    assert a.lobby_start(wsa, seed=seed) is True
    b.poll(wsb)
    return wsa.netplay, wsb.netplay


# -- the recipe -------------------------------------------------------------

def test_start_applies_the_recipe_in_the_order_that_does_not_desync_the_ring():
    """rxbuf BEFORE active(True) and the rate AFTER. Reversing the first pair is
    the mistake that raises `buffer error` on every later recv until an active
    cycle -- measured, and the reason this ordering is a test and not a comment."""
    air, clock = _Air(), _Clock()
    lk = _link(air, clock, b"\x01" * 6)
    log = lk.radio.log
    kinds = [e[0] for e in log]
    first_active = kinds.index("active")
    rxbuf_at = next(i for i, e in enumerate(log)
                    if e[0] == "config" and "rxbuf" in e[1])
    assert rxbuf_at < first_active, "rxbuf must be set before the radio is active"
    rate_at = next((i for i, e in enumerate(log)
                    if e[0] == "config" and "rate" in e[1]), None)
    if rate_at is not None:
        assert rate_at > first_active, "the rate is only settable once active"
    assert lk.radio.cfg["rxbuf"] == moy_espnow.RXBUF == 163840
    assert BROADCAST in lk.radio.peers, "broadcast must be a peer or discovery is mute"


def test_a_board_with_no_radio_degrades_to_an_inactive_link():
    lk = moy_espnow.EspNowLink(board="p4", ticks_ms=_Clock())
    assert lk.start() is False        # no espnow module under CPython
    assert lk.active is False and lk.error
    assert lk.broadcast(b"\x01\x02") is False    # and every verb stays safe
    assert lk.poll(None) == 0
    assert lk.status() == (False, 0, False, None)


# -- discovery --------------------------------------------------------------

def test_beacons_make_peers_visible_and_silence_expires_them():
    air, clock, a, b = _pair()
    _see_each_other(a, b, clock)
    assert len(a.peers) == 1 and len(b.peers) == 1
    peer = list(a.peers.values())[0]
    assert (peer.name, peer.board, peer.cart) == ("Bo", "guition_s3", "Brick Siege")

    air.deaf = True                   # Bo walks into the next room
    a.poll()                          # drain whatever was already in flight
    clock.advance(moy_espnow.PEER_TTL_MS + 1)
    a.poll()
    assert a.peers == {}, "a peer that walked away must stop being a candidate"


def test_sessions_for_matches_hosted_lobbies_by_cart_and_ignores_playing():
    air, clock, a, b = _pair()
    wsa, wsb = _Ws(), _Ws()
    a.lobby_host(wsa, "Harpoon Pop", cart_id="moybyte.harpoon", version=1)
    clock.advance(10)
    b.poll(wsb)
    assert b.sessions_for("moybyte.brick_siege", "Brick Siege") == []
    a.lobby_leave(wsa)
    a.lobby_host(wsa, "Brick Siege", cart_id="moybyte.brick_siege", version=2)
    clock.advance(10)
    b.poll(wsb)
    found = b.sessions_for("moybyte.brick_siege", "Brick Siege")
    assert len(found) == 1
    p = found[0]
    assert (p.name, p.cart, p.cart_id, p.cart_version, p.have, p.want, p.proto) == (
        "Ada", "Brick Siege", "moybyte.brick_siege", 2, 1, 2, moy_espnow.PROTO)
    assert p.lobby_id != 0

    # A console already playing (state 2) is visible in peers, not in sessions_for.
    a.lobby_leave(wsa)
    a.announce("Brick Siege", 2)
    clock.advance(10)
    b.poll(wsb)
    assert len(b.peers) == 1
    assert b.sessions_for("moybyte.brick_siege", "Brick Siege") == []


# -- lobby & pairing --------------------------------------------------------

def test_sitting_on_the_same_cart_never_auto_pairs():
    """Protocol 4: two consoles on the same cart never hijack each other."""
    air, clock, a, b = _pair(lambda ws, title, path: True)
    wsa, wsb = _Ws(), _Ws()
    a.announce("Brick Siege", 1)
    b.announce("Brick Siege", 1)
    for _ in range(10):
        clock.advance(moy_espnow.BEACON_MS + 1)
        a.poll(wsa)
        b.poll(wsb)
    assert a.session is None and b.session is None
    assert wsa.netplay is None and wsb.netplay is None


def test_a_full_handshake_gives_each_console_the_other_half_of_one_game():
    launched = []

    def launch(ws, title, path):
        launched.append(title)
        ws.launched.append(title)
        return True

    air, clock, a, b = _pair(launch)
    wsa, wsb = _Ws(), _Ws()
    _start_lobby(a, b, clock, wsa, wsb, "Brick Siege")

    assert wsa.netplay is not None and wsb.netplay is not None
    assert wsa.netplay.index == 0 and wsb.netplay.index == 1
    assert wsa.netplay.seed == wsb.netplay.seed, "one seed or the sims diverge"
    assert wsa.netplay.session == wsb.netplay.session
    assert launched == ["Brick Siege"], "the guest opened the host's cart"
    assert a.status()[2] is True and b.status()[2] is True


def test_the_host_names_the_tick_and_the_guest_takes_it():
    """START carries the host's tick and the guest takes it: 60 when both
    consoles say they hold it (a cart paced 60 or "free"; the guest says it in
    its JOIN), else 30. `link rate` on the host forces its own."""
    for fps, force, theirs, hz in ((None, None, "free", 30), ("free", None, "free", 60),
                                   (60, None, 60, 60), ("free", None, 30, 30),
                                   (None, 60, 30, 60), ("free", 30, "free", 30)):
        air, clock, a, b = _pair(lambda ws, title, path: True)
        a.rate_force = force
        wsa, wsb = _Ws(), _Ws()
        _start_lobby(a, b, clock, wsa, wsb, "Brick Siege", fps_a=fps, fps_b=theirs)
        assert wsa.netplay.tick_hz == wsb.netplay.tick_hz == hz, (fps, force, theirs)
        assert abs(wsb.netplay.dt - 1.0 / hz) < 1e-9
        assert a.stats()["match"]["hz"] == hz


def test_a_match_across_a_page_opens_at_the_page_s_delay():
    """Either side of a match whose other side is a page (board "web", the
    browser console's) opens at MOY_MATCH_PAGE_DELAY_MS rounded up to the
    tick: its inputs cross the board's socket, which one tick does not cover.
    Two consoles open at one tick."""
    for page, fps, hz, delay in ((False, None, 30, 1), (True, None, 30, 2),
                                 (True, "free", 60, 3)):
        air, clock = _Air(), _Clock()
        a = _link(air, clock, b"\x01" * 6, "tdeck", "Ada", lambda ws, title, path: True)
        b = _link(air, clock, b"\x02" * 6, "web" if page else "guition_s3", "Bo",
                  lambda ws, title, path: True)
        wsa, wsb = _Ws(), _Ws()
        _see_each_other(a, b, clock)
        _start_lobby(a, b, clock, wsa, wsb, "Brick Siege", fps_a=fps, fps_b=fps)
        for side in (a, b):
            m = side.stats()["match"]
            assert (m["hz"], m["delay"]) == (hz, delay), (page, side.board, m)


def test_a_free_console_finds_a_peer_pinned_to_its_aps_channel():
    """SSH holds a console's station on its AP, and ESP-NOW is heard only on
    the channel it is sent on: the pinned console hosts on 6, the free one
    scans Nearby at 150 ms, hears the pinned host's beacon on 6, joins on 6,
    and the match forms there with the station still associated."""
    air, clock, a, b = _pair(lambda ws, title, path: True)
    a.wlan.ch, a.wlan.assoc = 6, True        # a's station is on its AP
    wsa, wsb = _Ws(), _Ws()
    assert a.lobby_host(wsa, "Brick Siege", cart_id="moybyte.brick_siege", version=1)
    b.looking("Brick Siege")
    for _ in range(40):
        clock.advance(160)
        a.poll(wsa)
        b.poll(wsb)
        if b.sessions_for("moybyte.brick_siege", "Brick Siege"):
            break
    found = b.sessions_for("moybyte.brick_siege", "Brick Siege")
    assert found, "free scanner found pinned host on channel 6"
    p = found[0]
    assert p.ch == 6
    assert b.lobby_join(p.mac, p.lobby_id, p.cart, p.cart_id, p.cart_version, p.ch)
    for _ in range(10):
        clock.advance(50)
        a.poll(wsa)
        b.poll(wsb)
        if a.lobby_info().has_guest:
            break
    assert a.lobby_start(wsa)
    b.poll(wsb)
    assert a.session is not None and b.session is not None, "the match formed"
    assert a.wlan.ch == 6 and a.wlan.assoc, "the pinned station never moved"
    assert b.wlan.ch == 6, "the free one followed it"


def test_a_free_host_finds_a_guest_pinned_to_its_aps_channel():
    """The other way round, which is a page a Zero serves joining a
    console's game: the guest's station is on its AP's channel and cannot
    move, the free host's sits at home. A host with no guest yet probes as a
    free console does, hears the pinned guest's beacon and goes to its
    channel, where the guest finds the game, joins, and the match forms with
    the guest's station still associated. Once its guest has joined, a host
    holds its channel."""
    air, clock, a, b = _pair(lambda ws, title, path: True)
    b.wlan.ch, b.wlan.assoc = 6, True        # the guest's station is on its AP
    wsa, wsb = _Ws(), _Ws()
    assert a.lobby_host(wsa, "Brick Siege", cart_id="moybyte.brick_siege", version=1)
    b.looking("Brick Siege")
    for _ in range(120):
        clock.advance(160)
        a.poll(wsa)
        b.poll(wsb)
        found = b.sessions_for("moybyte.brick_siege", "Brick Siege")
        if found and found[0].ch == 6:       # a beacon sent mid-probe names home
            break
    assert found and found[0].ch == 6, "the pinned guest found the free host on its channel"
    p = found[0]
    assert b.lobby_join(p.mac, p.lobby_id, p.cart, p.cart_id, p.cart_version, p.ch)
    for _ in range(20):
        clock.advance(50)
        a.poll(wsa)
        b.poll(wsb)
        if a.lobby_info().has_guest:
            break
    assert a.lobby_info().has_guest
    for _ in range(20):                      # a host with its guest never probes away
        clock.advance(400)
        a.poll(wsa)
        b.poll(wsb)
        assert a.wlan.ch == 6
    assert a.lobby_start(wsa)
    b.poll(wsb)
    assert a.session is not None and b.session is not None, "the match formed"
    assert b.wlan.ch == 6 and b.wlan.assoc, "the pinned station never moved"


def test_a_pinned_guest_answers_a_probing_host_so_it_stays():
    """A probing host rests one tick on a pinned guest's channel, and the
    guest's own beacon tick can fall outside it or be lost (on glass a C3
    Zero's page listed a T-Deck's game for one tick, which then went home,
    and the page's Join found an empty list). The pinned guest answers a
    host of its cart that arrives with its beacon at once: here every beacon
    it sends in a poll that heard no host is lost, and the host still stays
    on the guest's channel and is listed there for good."""
    air, clock, a, b = _pair(lambda ws, title, path: True)
    b.wlan.ch, b.wlan.assoc = 6, True
    wsa, wsb = _Ws(), _Ws()
    assert a.lobby_host(wsa, "Brick Siege", cart_id="moybyte.brick_siege", version=1)
    b.looking("Brick Siege")
    rb = air.radios[b"\x02" * 6]
    real = air.carry
    allow = {"on": False}

    def carry(src, dst, payload):
        if src == b"\x02" * 6 and payload[1:2] == bytes((netplay.T_BEACON,)) and not allow["on"]:
            return
        real(src, dst, payload)
    air.carry = carry
    clock.advance(160)                       # the guest's beacon tick a poll after the host's
    b.poll(wsb)
    stayed = 0
    for _ in range(400):
        clock.advance(160)
        a.poll(wsa)
        allow["on"] = any(src == b"\x01" * 6 for src, _p in rb.inbox)
        b.poll(wsb)
        allow["on"] = False
        stayed = stayed + 1 if a.wlan.ch == 6 else 0
        if stayed >= 10:
            break
    assert stayed >= 10, "the host stayed on the pinned guest's channel"
    found = b.sessions_for("moybyte.brick_siege", "Brick Siege")
    assert found and found[0].ch == 6, "the guest lists the host on its channel"


def _match_header(name):
    """A number of native/moy_play/moy_match.h, which the C reads."""
    import re
    from pathlib import Path
    head = (Path(__file__).resolve().parents[1] / "native" / "moy_play" / "moy_match.h").read_text()
    value = re.search(r"#define MOY_MATCH_%s (\w+)" % name, head).group(1)
    return int(value) if value.isdigit() else _match_header(value[len("MOY_MATCH_"):])


def _drop_from(air, mac, passes):
    """Cut the frames `mac` sends but those `passes(n)` lets through, n
    counting its frames from 0; returns the air's own carry."""
    real, sent = air.carry, [0]

    def carry(src, dst, payload):
        if src == mac:
            n, sent[0] = sent[0], sent[0] + 1
            if not passes(n):
                return
        real(src, dst, payload)
    air.carry = carry
    return real


def test_a_free_host_holds_a_lossy_pinned_guest_s_channel():
    """A page a Zero serves is pinned to its router's channel, and across a
    lossy link a free T-Deck hosting heard 3 to 7 of its ~33 frames in 12 s
    (2026-12-03): gaps past a peer's lifetime, after which the host went home
    and the page's channel was lost. A free console follows a pinned peer for
    FOLLOW_HOLD_MS after its last frame, so the host stays on the guest's
    channel through the gaps, the guest's JOIN lands again, and the match
    starts there."""
    hold, ttl = _match_header("FOLLOW_HOLD_MS"), _match_header("PEER_TTL_MS")
    air, clock, a, b = _pair(lambda ws, title, path: True)
    b.wlan.ch, b.wlan.assoc = 6, True
    wsa, wsb = _Ws(), _Ws()
    assert a.lobby_host(wsa, "Brick Siege", cart_id="moybyte.brick_siege", version=1)
    b.looking("Brick Siege")
    for _ in range(120):
        clock.advance(160)
        a.poll(wsa)
        b.poll(wsb)
        found = b.sessions_for("moybyte.brick_siege", "Brick Siege")
        if found and found[0].ch == 6:
            break
    assert found and found[0].ch == 6
    p = found[0]
    assert b.lobby_join(p.mac, p.lobby_id, p.cart, p.cart_id, p.cart_version, p.ch)
    every = 12                               # one frame in 12 of the guest's: ~5 s apart
    clean = _drop_from(air, b"\x02" * 6, lambda n: n % every == 0)
    gap = longest = 0
    heard = len(air.radios[b"\x01" * 6].inbox)
    for _ in range(150):                     # a minute
        clock.advance(400)
        a.poll(wsa)
        b.poll(wsb)
        assert a.wlan.ch == 6, "the host held the lossy guest's channel"
        now = len(air.radios[b"\x01" * 6].inbox)
        gap = 0 if now != heard else gap + 400
        heard, longest = now, max(longest, gap)
    assert ttl < longest < hold, "the gaps outlived a peer's lifetime, not the hold"
    air.carry = clean
    for _ in range(20):
        clock.advance(400)
        a.poll(wsa)
        b.poll(wsb)
        if a.lobby_info().has_guest:
            break
    assert a.lobby_start(wsa)
    b.poll(wsb)
    assert a.session is not None and b.session is not None, "the match formed"
    assert a.wlan.ch == b.wlan.ch == 6


def test_a_free_console_goes_home_once_its_pinned_peer_is_silent_past_the_hold():
    """A pinned peer that really left (the page closed) is followed no longer
    than FOLLOW_HOLD_MS after its last frame: the free console then rests at
    MOY_MATCH_HOME_CH between its probes, where a free console finds it."""
    hold, beacon = _match_header("FOLLOW_HOLD_MS"), _match_header("BEACON_MS")
    home = _match_header("HOME_CH")
    air, clock, a, b = _pair()
    b.wlan.ch, b.wlan.assoc = 6, True
    for _ in range(200):
        clock.advance(beacon)
        a.poll()
        b.poll()
        if a.wlan.ch == 6:
            break
    for _ in range(4):                       # followed, and hearing it
        clock.advance(beacon)
        a.poll()
        b.poll()
        assert a.wlan.ch == 6
    clock.advance(1)
    a.poll()                                 # the last frame of it the console takes
    _drop_from(air, b"\x02" * 6, lambda n: False)
    gone = clock.t
    chans = []
    while clock.t - gone < hold + 3 * beacon:
        clock.advance(beacon)
        a.poll()
        b.poll()
        chans.append((clock.t - gone, a.wlan.ch))
    assert all(ch == 6 for t, ch in chans if t <= hold), "held through the hold"
    assert any(ch == home for t, ch in chans if t > hold), "home once it is past"


class _Party:
    """A console running Moy Party Pack's radio half: port 42 open, the
    host's MPH every 350 ms or a guest's MPJ every 1.2 s, and every frame its
    port takes logged as (now, sender)."""

    def __init__(self, air, clock, mac, name, host=False, pinned=None, phase=0):
        self.lk = _link(air, clock, mac, name=name)
        self.mac, self.clock = mac, clock
        if pinned is not None:
            self.lk.wlan.ch, self.lk.wlan.assoc = pinned, True
        assert self.lk.open_port(42) == 0
        self.every = 350 if host else 1200
        self.body = b"MPH\x00\x00" + name.encode() if host else b"MPJ\x03" + name.encode()
        self.next = clock.t + phase
        self.heard = []

    def step(self):
        if self.clock.t >= self.next:
            self.next += self.every
            self.lk.port_send(42, self.body)
        self.lk.poll()
        while True:
            got = self.lk.port_take(42)
            if not isinstance(got, tuple):
                break
            self.heard.append((self.clock.t, bytes(got[0])))

    def heard_from(self, other, since):
        return [t for t, mac in self.heard if mac == other.mac and t >= since]


def _run_party(clock, consoles, ms, every=33):
    end = clock.t + ms
    while clock.t < end:
        clock.advance(every)
        for c in consoles:
            c.step()


@pytest.mark.parametrize("ch", [6, 7])
@pytest.mark.parametrize("arrives", range(0, 5400, 900))
def test_three_consoles_gather_on_the_channel_a_pinned_one_is_held_on(arrives, ch):
    """Moy Party Pack on three consoles (2026-12-05): a host and a guest whose
    stations are free play at home and hear each other's ports, and a third
    whose station is associated to its AP (on 6, or on 7 as the bench's is)
    opens the game later, at any phase of their glances. The two free
    consoles share the glance list out, one finds the pinned console, says
    so at home and goes; the other follows, and within the bound (half the
    list's walk at GLANCE_EVERY_MS and its jitter, a tick, and the cart's
    1.2 s hello) every console's port hears the other two, on the pinned
    channel, where they stay."""
    air, clock = _Air(), _Clock()
    a = _Party(air, clock, b"\x01" * 6, "Ada", host=True)
    b = _Party(air, clock, b"\x02" * 6, "Bo", phase=500)
    _run_party(clock, (a, b), 20000 + arrives)
    assert a.heard_from(b, clock.t - 3000) and b.heard_from(a, clock.t - 3000)
    c = _Party(air, clock, b"\x03" * 6, "Cy", pinned=ch, phase=100)
    t0, met = clock.t, None
    while clock.t - t0 < 15000:
        _run_party(clock, (a, b, c), 33)
        if all(x.heard_from(y, t0) for x in (a, b, c) for y in (a, b, c) if x is not y):
            met = clock.t - t0
            break
    assert met is not None, "the three never met"
    assert met <= 12500, "met %d ms after the pinned console came" % met
    since, on6 = clock.t, []
    for _ in range(600):                     # 20 s more, sampled each frame
        _run_party(clock, (a, b, c), 33)
        on6.append(a.lk.wlan.ch == ch and b.lk.wlan.ch == ch)
    assert sum(on6) >= 0.85 * len(on6), "the free ones rest there between glances"
    assert c.lk.wlan.ch == ch and c.lk.wlan.assoc, "the pinned station never moved"
    assert len(a.heard_from(c, since)) >= 14, "the host hears the pinned guest's hellos"
    assert len(c.heard_from(a, since)) >= 0.8 * 20000 / 350, "and the guest the host"


def test_two_free_consoles_alone_glance_and_stay_home():
    """Two free consoles playing Moy Party Pack with nobody pinned anywhere
    rest at home: each is away only for its glances, and every hello each
    sends is heard but for the few a glance takes."""
    air, clock = _Air(), _Clock()
    a = _Party(air, clock, b"\x01" * 6, "Ada", host=True)
    b = _Party(air, clock, b"\x02" * 6, "Bo", phase=500)
    _run_party(clock, (a, b), 3000)
    since, home = clock.t, []
    for _ in range(900):                     # 30 s
        _run_party(clock, (a, b), 33)
        home.append(a.lk.wlan.ch == 1 and b.lk.wlan.ch == 1)
    assert sum(home) >= 0.85 * len(home)
    assert len(a.heard_from(b, since)) >= 0.8 * 30000 / 1200


def test_two_consoles_mid_game_never_glance():
    """Once a port's game is under way it takes no more players
    (moy_match_port_gather; Moy Party Pack's host says so in its MPH), and a
    console no longer glances: two consoles playing stay on their channel
    every frame, as a live match never tunes, and glance again in the lobby."""
    air, clock = _Air(), _Clock()
    a = _Party(air, clock, b"\x01" * 6, "Ada", host=True)
    b = _Party(air, clock, b"\x02" * 6, "Bo", phase=500)
    _run_party(clock, (a, b), 3000)
    for c in (a, b):
        assert c.lk.port_gather(42, False) == 0
    home = []
    for _ in range(1500):                    # 30 s at 50 fps
        _run_party(clock, (a, b), 20, every=20)
        home.append(a.lk.wlan.ch == 1 and b.lk.wlan.ch == 1)
    assert all(home), "a game under way never leaves its channel"
    for c in (a, b):
        c.lk.port_gather(42, True)
    away = []
    for _ in range(300):
        _run_party(clock, (a, b), 20, every=20)
        away.append(a.lk.wlan.ch != 1)
    assert any(away), "the lobby glances again"


def test_a_press_sent_during_a_glance_goes_out_where_the_console_rests():
    """What a glancing console's ports send is held and sent on its own
    channel when it is back: a guest's press sent mid-glance, and its repeat,
    reach the host, and nothing of it goes out on the glance channel."""
    air, clock = _Air(), _Clock()
    a = _Party(air, clock, b"\x01" * 6, "Ada", host=True)
    b = _Party(air, clock, b"\x02" * 6, "Bo", phase=500)
    _run_party(clock, (a, b), 3000, every=10)
    sent, real = [], air.carry

    def carry(src, dst, payload):
        if src == b.mac and payload[1:2] == bytes((netplay.T_PORT,)):
            sent.append((_ch(air.radios[src]), bytes(payload[4:7])))
        real(src, dst, payload)
    air.carry = carry
    for _ in range(500):
        _run_party(clock, (a, b), 10, every=10)
        if b.lk.wlan.ch != 1:
            break
    assert b.lk.wlan.ch != 1, "the guest glanced"
    since = clock.t
    assert b.lk.port_send(42, b"MPB\x07\x01\x01") == 0
    clock.advance(25)
    assert b.lk.port_send(42, b"MPB\x07\x01\x01") == 0
    _run_party(clock, (a, b), 300, every=10)
    presses = [x for x in sent if x[1] == b"MPB"]
    assert presses and all(ch == 1 for ch, _x in presses), presses
    got = [t for t, mac in a.heard if mac == b.mac and t >= since]
    assert len(got) >= 2, "the host heard the press and its repeat"


def test_two_free_consoles_gather_on_a_zero_s_page_held_on_7():
    """A page a Zero serves runs the match in the browser over its board's
    radio, its link always pinned to the board's station's channel
    (native/moy_net/moy_link_web.c), so it beacons as a pinned console does:
    two free consoles at home hearing each other glance, find the page
    hosting Moy Party Pack on 7, and gather there."""
    air, clock = _Air(), _Clock()
    a = _Party(air, clock, b"\x01" * 6, "Ada", phase=200)
    b = _Party(air, clock, b"\x02" * 6, "Bo", phase=800)
    _run_party(clock, (a, b), 20000)
    page = _Party(air, clock, b"\x05" * 6, "Page", host=True, pinned=7)
    t0, met = clock.t, None
    while clock.t - t0 < 15000:
        _run_party(clock, (a, b, page), 33)
        if a.heard_from(page, t0) and b.heard_from(page, t0) and page.heard_from(a, t0) \
                and page.heard_from(b, t0):
            met = clock.t - t0
            break
    assert met is not None and met <= 12500, met


class _Notices:
    def __init__(self):
        self.said = []

    def notice(self, title, sub="", kind="ok", ms=6000):
        self.said.append((title, sub))


def test_two_consoles_pinned_to_two_channels_say_which_channel_holds_them():
    """Two consoles whose stations are associated to APs on 6 and 11 never
    hear each other, and neither can move: each, having heard nobody for
    ALONE_MS with the game's port open, says which channel holds it."""
    alone = _match_header("ALONE_MS")
    air, clock = _Air(), _Clock()
    p = _Party(air, clock, b"\x01" * 6, "Ada", host=True, pinned=6)
    q = _Party(air, clock, b"\x02" * 6, "Bo", pinned=11)
    _run_party(clock, (p, q), alone - 1000)
    assert p.lk._m.channel_note(clock.t) is None
    _run_party(clock, (p, q), 2000)
    assert p.lk._m.channel_note(clock.t) == (2, "", 6)
    assert q.lk._m.channel_note(clock.t) == (2, "", 11)
    ws = _Ws()
    ws.notices = _Notices()
    p.lk.sync(ws)
    p.lk.sync(ws)
    assert ws.notices.said == [("Wi-Fi holds this console on channel 6",
                                "Consoles held on other channels are not heard")]


def test_a_free_console_that_hears_two_pinned_channels_names_the_other_on_each():
    """A third console, free, finds the pinned host on 6 and the pinned guest
    on 11 in its glances: the lower channel gathers it, and every console
    says which console another network's channel holds, in words: the host
    and the free one name the guest on 11, the guest names the host on 6."""
    air, clock = _Air(), _Clock()
    p = _Party(air, clock, b"\x01" * 6, "Ada", host=True, pinned=6)
    q = _Party(air, clock, b"\x02" * 6, "Bo", pinned=11)
    f = _Party(air, clock, b"\x03" * 6, "Cy", phase=300)
    _run_party(clock, (p, q, f), 12000)
    on6 = []
    for _ in range(90):
        _run_party(clock, (p, q, f), 33)
        on6.append(f.lk.wlan.ch == 6)
    assert sum(on6) >= 0.85 * len(on6), "the lower channel gathers the free one"
    assert f.lk._m.channel_note(clock.t) == (1, "Bo", 11)
    assert p.lk._m.channel_note(clock.t) == (1, "Bo", 11)
    assert q.lk._m.channel_note(clock.t) == (1, "Ada", 6)
    ws = _Ws()
    ws.notices = _Notices()
    q.lk.sync(ws)
    assert ws.notices.said == [("Ada is on another Wi-Fi network's channel",
                                "Its network holds it on channel 6")]


def _lossy_lobby(every):
    """A lobby on one channel whose guest's frames reach the air one in
    `every`; returns the air, the clock, both links and their worlds, and the
    times the guest's frames got through."""
    air, clock, a, b = _pair(lambda ws, title, path: True)
    wsa, wsb = _Ws(), _Ws()
    _join_lobby(a, b, clock, wsa, wsb)
    through = []

    def passes(n):
        if n % every:
            return False
        through.append(clock.t)
        return True
    _drop_from(air, b"\x02" * 6, passes)
    return air, clock, a, b, wsa, wsb, through


def test_a_lobby_keeps_a_lossy_guest_through_gaps_past_a_peer_s_lifetime():
    """Across the lossy link of 2026-12-03 (3 to 7 of ~33 frames heard in
    each 12 s) a host that let its guest go at a peer's lifetime showed
    "Lost" and took the guest back a moment later. A lobby keeps its member
    for LOBBY_HOLD_MS after its last frame: through a minute in which the
    host hears one of the guest's frames in twelve, the roster never changes,
    no note says Lost, and the guest stays joined."""
    ttl, hold = _match_header("PEER_TTL_MS"), _match_header("LOBBY_HOLD_MS")
    air, clock, a, b, wsa, wsb, through = _lossy_lobby(12)
    start = clock.t
    for _ in range(150):                     # a minute
        clock.advance(400)
        a.poll(wsa)
        b.poll(wsb)
        la, lb = a.lobby_info(), b.lobby_info()
        assert la.has_guest and la.guest_ready and la.guest_name == "Bo", "the roster held"
        assert la.note == "", "no Lost while the guest is held"
        assert lb.joined and not lb.closed and lb.note == ""
    times = [start] + through
    longest = max(t1 - t0 for t0, t1 in zip(times, times[1:]))
    assert ttl < longest < hold, "the gaps outlived a peer's lifetime, not the hold"
    assert a.lobby_start(wsa)
    b.poll(wsb)
    assert a.session is not None and b.session is not None, "the held lobby starts"


def test_a_lobby_member_that_falls_silent_is_lost_once_the_hold_ends():
    """A member that left without a word (a page closed, a console switched
    off) is held LOBBY_HOLD_MS after its last frame and no longer: then the
    host's slot frees and says Lost, and a guest whose host fell silent
    closes its lobby the same way."""
    hold, beacon = _match_header("LOBBY_HOLD_MS"), _match_header("BEACON_MS")
    air, clock, a, b = _pair(lambda ws, title, path: True)
    wsa, wsb = _Ws(), _Ws()
    _join_lobby(a, b, clock, wsa, wsb)
    clock.advance(beacon)
    a.poll(wsa)
    b.poll(wsb)
    clock.advance(1)
    a.poll(wsa)                              # the last frame of the guest the host takes
    air.deaf = True
    gone = clock.t
    seen = []
    while clock.t - gone < hold + 2 * beacon:
        clock.advance(beacon)
        a.poll(wsa)
        b.poll(wsb)
        la, lb = a.lobby_info(), b.lobby_info()
        seen.append((clock.t - gone, la.has_guest, la.note, lb.closed, lb.note))
    held = [r for r in seen if r[0] < hold]
    assert all(g and not n and not c for _, g, n, c, _ in held), "held through the hold"
    t, has_guest, note, closed, guest_note = seen[-1]
    assert t > hold and not has_guest and note == "Lost Bo", "the host's slot frees"
    assert closed and guest_note == "Lost Ada", "the guest's lobby closes"


def test_two_free_consoles_meet_at_home_and_a_match_never_tunes():
    air, clock, a, b = _pair(lambda ws, title, path: True)
    b.wlan.ch = 9                            # a station's scan left it elsewhere
    wsa, wsb = _Ws(), _Ws()
    a.lobby_host(wsa, "Brick Siege", cart_id="moybyte.brick_siege", version=1)
    b.looking("Brick Siege")
    for _ in range(20):
        clock.advance(160)
        a.poll(wsa)
        b.poll(wsb)
        if b.sessions_for("moybyte.brick_siege", "Brick Siege"):
            break
    p = b.sessions_for("moybyte.brick_siege", "Brick Siege")[0]
    b.lobby_join(p.mac, p.lobby_id, p.cart, p.cart_id, p.cart_version, p.ch)
    for _ in range(10):
        clock.advance(100)
        a.poll(wsa)
        b.poll(wsb)
        if a.lobby_info().has_guest:
            break
    assert a.lobby_start(wsa)
    b.poll(wsb)
    assert a.wlan.ch == b.wlan.ch == 1, "both free stations sit at home"
    assert a.session is not None and b.session is not None
    a.wlan.ch = b.wlan.ch = 3                # a live match stays where it is
    for _ in range(3):
        clock.advance(400)
        a.poll(wsa)
        b.poll(wsb)
    assert a.session is not None and a.wlan.ch == b.wlan.ch == 3


def test_the_guest_ends_the_match_when_it_does_not_have_the_cart():
    air, clock, a, b = _pair(lambda ws, title, path: False)     # "no such cart here"
    wsa, wsb = _Ws(), _Ws()
    _join_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    a.lobby_start(wsa)
    b.poll(wsb)
    assert b.session is None, "no cart, no match -- not a half-formed one"


# -- a whole match ----------------------------------------------------------

def _run(a, b, wsa, wsb, frames):
    """Both consoles tick, exchanging over the fake air the way the frame loop
    does: drain, then advance."""
    ok = []
    for _ in range(frames):
        clock_ticks = (a, b)
        for lk, ws in ((a, wsa), (b, wsb)):
            lk.poll(ws)
        ra = wsa.netplay.advance(netplay.mask_of(wsa.input, moy_espnow.CART_BUTTONS))
        rb = wsb.netplay.advance(netplay.mask_of(wsb.input, moy_espnow.CART_BUTTONS))
        ok.append((ra, rb))
        assert clock_ticks
    return ok


IN_WANT = 2          # moy_match.h's MOY_MATCH_IN_WANT


def _inputs_from(air, mac):
    """Every input packet `mac` puts on the air from now on, kept in order
    (the air carries each as it did)."""
    seen = []
    carry = air.carry

    def tap(src, dst, payload):
        p = bytes(payload)
        if src == mac and len(p) >= 23 and p[1] == moy_espnow.T_INPUT:
            seen.append(p)
        carry(src, dst, payload)
    air.carry = tap
    return seen


def test_an_input_packet_wants_exactly_while_its_console_lacks_the_peers_input():
    """POLL AND REPLY (native/moy_net/moy_radio.h): an input packet says
    MOY_MATCH_IN_WANT while its sender lacks the peer's input for the frame
    it waits for, which makes it a poll the peer's radio service answers at
    once; on a clean air a console that holds what it needs sends none.
    Each packet's peek (moy_match_rt_peek, what the radio service reads)
    gives its session, newest frame, wait and want."""
    from runtime import moy_play as host_play
    air, clock, a, b = _pair(lambda ws, title, path: True)
    wsa, wsb = _Ws(), _Ws()
    _start_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    _run(a, b, wsa, wsb, 6)
    from_a = _inputs_from(air, a.mac)
    _run(a, b, wsa, wsb, 20)
    assert from_a and not any(p[22] & IN_WANT for p in from_a), \
        "a console that holds the peer's inputs polls nobody"
    # B's packets stop reaching A: A stalls on its frame, and every packet it
    # sends while it does is a poll for that frame.
    carry = air.carry

    def deaf_to_b(src, dst, payload):
        if src != b.mac:
            carry(src, dst, payload)
    air.carry = deaf_to_b
    for _ in range(8):                  # what A holds of B's lead plays out
        clock.advance(moy_espnow.LOCK_MS)
        a.poll(wsa)
        if wsa.netplay.advance(0, clock()) == 0:
            break
    stuck = wsa.netplay.frame
    del from_a[:]
    for _ in range(6):
        clock.advance(moy_espnow.LOCK_MS)
        a.poll(wsa)
        assert wsa.netplay.advance(0, clock()) == 0
    assert wsa.netplay.frame == stuck
    assert from_a and all(p[22] & IN_WANT for p in from_a)
    s, n = ctypes.c_uint8(), ctypes.c_bool()
    newest, wait = ctypes.c_uint16(), ctypes.c_uint16()
    peek = host_play._lib().moy_match_rt_peek
    peek.argtypes = [ctypes.c_char_p, ctypes.c_size_t] + [ctypes.c_void_p] * 4
    peek.restype = ctypes.c_int
    p = from_a[-1]
    assert peek(p, len(p), ctypes.byref(s), ctypes.byref(n), ctypes.byref(newest),
                ctypes.byref(wait)) == 1
    assert (s.value, n.value, wait.value) == (p[2], True, stuck)
    assert newest.value == stuck + wsa.netplay.delay
    beacon = bytes([moy_espnow.PROTO if hasattr(moy_espnow, "PROTO") else 4,
                    moy_espnow.T_BEACON]) + bytes(30)
    assert peek(beacon, len(beacon), ctypes.byref(s), ctypes.byref(n), ctypes.byref(newest),
                ctypes.byref(wait)) == 0, "only an input packet is real-time"
    # B is heard again: A plays on, and wants no more.
    air.carry = carry
    _run(a, b, wsa, wsb, 4)
    del from_a[:]
    _run(a, b, wsa, wsb, 10)
    assert wsa.netplay.frame > stuck
    assert from_a and not any(p[22] & IN_WANT for p in from_a)


def test_two_consoles_play_one_game_over_the_radio():
    air, clock, a, b = _pair(lambda ws, title, path: True)
    wsa, wsb = _Ws(), _Ws()
    _start_lobby(a, b, clock, wsa, wsb, "Brick Siege")

    wsa.input.down = {"left"}         # the kid holding console A
    wsb.input.down = {"a"}            # the kid holding console B
    _run(a, b, wsa, wsb, 8)

    assert wsa.netplay.frame == wsb.netplay.frame > 3
    ra = wsa.input.players
    rb = wsb.input.players
    # Both screens agree about who is who -- the whole point.
    assert ra.held("left", 0) and rb.held("left", 0)
    assert ra.held("a", 1) and rb.held("a", 1)
    assert not ra.held("a", 0) and not rb.held("a", 0)
    assert ra.count() == 2 and rb.count() == 2


def test_a_match_leaves_at_24m_and_a_beam_at_12m(monkeypatch):
    """The kernel radio's PHY rates (docs/netplay_v1.md §4, 2026-11-27): a
    T-Deck's 54M match frames reached a CoreS3 less often than its 24M
    ones, in bursts both consoles stalled through. The rate goes in
    after active(), which resets it."""
    import sys
    log = []

    class _Link:
        def config(self, **kw):
            log.append(("config", kw))

        def active(self, on=None):
            log.append(("active", on))
            return True

        def add_peer(self, mac):
            pass

    fake = types.SimpleNamespace(Link=_Link, RATE_54M=0x0C, RATE_24M=0x09, RATE_12M=0x0A)
    monkeypatch.setitem(sys.modules, "moy_net", fake)
    lk = moy_espnow.EspNowLink(board="tdeck", name="A", ticks_ms=_Clock(),
                               wlan=_FakeWlan(b"\x01" * 6))
    lk.start()
    assert (lk._rate_match, lk._rate_beam) == (0x09, 0x0A)
    up = log.index(("active", True))
    assert ("config", {"rate": 0x09}) in log[up:], "24M, after the activation"
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src = open(os.path.join(root, "native", "moy_net", "modmoy_net.c")).read()
    assert "MP_QSTR_RATE_24M), MP_ROM_INT(WIFI_PHY_RATE_24M)" in src, \
        "the board's moy_net names the rate the link asks for"


def test_a_dead_link_stalls_both_consoles_and_neither_runs_ahead():
    air, clock, a, b = _pair(lambda ws, title, path: True)
    wsa, wsb = _Ws(), _Ws()
    _start_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    _run(a, b, wsa, wsb, 6)
    at = wsa.netplay.frame

    air.deaf = True                   # somebody walked into the next room
    _run(a, b, wsa, wsb, 10)
    assert wsa.netplay.frame == wsb.netplay.frame, "they stop TOGETHER"
    assert wsa.netplay.frame <= at + netplay.REDUNDANCY

    air.deaf = False
    _run(a, b, wsa, wsb, 10)
    assert wsa.netplay.frame > at, "and they carry on when it comes back"


# -- net.* over the radio ---------------------------------------------------

def test_a_cart_message_crosses_and_is_pumped_not_delivered_mid_send():
    air, clock, a, b = _pair()
    _see_each_other(a, b, clock)
    got = []
    b.net.on_message(got.append)
    assert a.net.send({"hi": 5}) is True
    b.poll()
    assert got == [], "queued, not dispatched inside the transport"
    b.net.pump()
    assert got == [{"hi": 5}]


def test_net_pump_and_send_import_nothing(monkeypatch):
    """net.pump() runs every frame of a multiplayer cart. On a board `json` is
    an extensible built-in that never enters sys.modules, so an `import json`
    there is a filesystem search on every call, and one inside pump halved
    Brick Siege and Harpoon Pop on every console board (#66)."""
    import builtins
    air, clock, a, b = _pair()
    _see_each_other(a, b, clock)
    got = []
    b.net.on_message(got.append)
    assert a.net.send({"hi": 5}) is True
    b.poll()
    seen = []
    real = builtins.__import__

    def spy(name, *args, **kw):
        seen.append(name)
        return real(name, *args, **kw)

    monkeypatch.setattr(builtins, "__import__", spy)
    b.net.pump()                        # a frame with a message in
    b.net.pump()                        # and one with none
    a.net.send({"again": 1})
    monkeypatch.undo()
    assert seen == [], "the frame path imported %r" % seen
    assert got == [{"hi": 5}]


def test_an_oversized_message_is_dropped_whole_rather_than_truncated():
    """A half-delivered message reads as a game-logic bug at the other end, so
    the honest failure is to refuse it and say so."""
    air, clock, a, b = _pair()
    got = []
    b.net.on_message(got.append)
    assert a.net.send("x" * (moy_espnow.EspNowNet.MAX + 10)) is False
    b.poll()
    b.net.pump()
    assert got == []


def test_net_peers_counts_what_the_radio_can_hear():
    air, clock, a, b = _pair()
    assert a.net.peers() == 0
    _see_each_other(a, b, clock)
    assert a.net.peers() == 1


# -- robustness -------------------------------------------------------------

def test_a_desynced_ring_is_recovered_by_an_active_cycle_not_a_retry():
    """The documented cure for `buffer error` is active(False)/active(True). A
    retry raises forever, which on a frame loop is a dead console."""
    air, clock, a, _b = _pair()

    calls = []

    def boom(timeout=0):
        calls.append(1)
        raise ValueError("ESPNow.recv(): buffer error")

    a.radio.irecv = boom
    a.poll(None)
    assert calls == [1], "one raise, then recovery -- not a retry loop"
    assert a.active is True, "the link recovered rather than giving up"
    assert a.radio.on is True, "and it went through a real active cycle"
    assert ("active", False) in a.radio.log
    assert a.radio.cfg["rxbuf"] == moy_espnow.RXBUF


def test_recover_reapplies_the_phy_rate_and_is_counted():
    """An active() cycle silently resets the PHY to MicroPython's 1M default,
    so _recover must re-apply the rate it started with -- until 2026-08-24 it
    did not, and one mid-match ring error put the rest of the session at 1Mbps
    with no meter naming it. The recover count rides stats() so a session that
    churned says so."""
    air, clock, a, _b = _pair()
    a._rate = 0x0B                     # what start() records when it builds the radio

    def boom(timeout=0):
        raise ValueError("ESPNow.recv(): buffer error")

    a.radio.irecv = boom
    a.poll(None)
    assert a.recovers == 1
    assert a.stats()["recovers"] == 1
    down = a.radio.log.index(("active", False))
    up = a.radio.log.index(("active", True), down)
    assert ("config", ("rate",)) in a.radio.log[up:], \
        "the rate must be re-applied AFTER the ring comes back up"


def test_drain_input_dispatches_inputs_and_parks_everything_else():
    """The Player's pre-tick drain must be mid-frame safe: T_INPUT goes to the
    session immediately (that is the point -- fresher input for this tick), and
    ANY other frame is parked for the tail poll, because a T_START can relaunch
    the cart and a T_BYE can tear down the match from inside the Player's own
    frame."""
    air, clock, a, b = _pair(lambda ws, title, path: True)
    wsa, wsb = _Ws(), _Ws()
    _start_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    del a.radio.inbox[:]                  # b's beacons from the meeting
    peer_mac = b"\xaa" * 6
    inp = bytes([moy_espnow.PROTO, netplay.T_INPUT, a.session.session, 1, 0, 1, 0]
                + [0] * 10 + [255, 255, 0, 0, 0, 0] + [5])
    beacon = bytes([moy_espnow.PROTO, netplay.T_BEACON, 0]) + b"kid|tdeck|"
    a.radio.inbox.append((b.mac, inp))
    a.radio.inbox.append((peer_mac, beacon))
    n = a.drain_input()
    assert n == 2
    assert a._m.packets_in == 1, "only the input frame reaches the session mid-frame"
    assert peer_mac not in a.peers and a._m._m.defer_n == 1, "the beacon is parked"
    a._m.close()
    a.poll(None)
    assert a._m._m.defer_n == 0
    assert peer_mac in a.peers, "the parked beacon was dispatched by the tail poll"


def test_a_stale_input_frame_from_a_previous_match_cannot_reach_a_new_one():
    air, clock, a, b = _pair(lambda ws, title, path: True)
    wsa, wsb = _Ws(), _Ws()
    _start_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    old = a.session.session
    a.lobby_back(wsa)
    b.poll(wsb)
    assert a.lobby_start(wsa)
    b.poll(wsb)
    assert a.session.session != old, "a new match gets a new session id"
    stale = bytes(bytearray([netplay.PROTO, netplay.T_INPUT, old, 9, 0, 0xFF, 0]
                            + [0] * 10 + [255, 255, 0, 0, 0, 0] + [0, 0]))
    a._dispatch(wsa, b"\x02" * 6, stale)
    assert a.session.packets_in == 0


def test_status_reports_none_for_the_frame_when_there_is_no_match():
    """Never 0 -- a frozen 0 is also what a broken lockstep looks like, and that
    ambiguity is exactly what hid the scale-fold meter for a month."""
    air, clock, a, _b = _pair()
    assert a.status() == (True, 0, False, None)


def test_the_host_config_wins_so_two_tunings_cannot_desync_the_sims():
    """'Make it mine' lets each kid retune their own copy. Two consoles running
    the same cart with different tuning diverge on frame one -- silently, since
    both screens still look like a working game."""
    air, clock, a, b = _pair(lambda ws, title, path: True)
    wsa, wsb = _Ws(), _Ws()
    wsa.run.project.config = {"enemies": 9}
    wsb.run.project.config = {"enemies": 3}
    _start_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    assert wsa.netplay.config == {"enemies": 9}
    assert wsb.netplay.config == {"enemies": 9}, "the guest takes the host's"


def test_a_lobby_hosted_from_outside_the_cart_sends_the_hosted_carts_config(tmp_path):
    """A lobby the launcher or the Players sheet hosts names a cart that is
    not running: START carries that cart's own config.json, never the
    running project's (another cart's, or none). On glass a CoreS3 whose
    Brick Siege said 7 enemies hosted a P4 whose copy said 6, the START said
    nothing, and the worlds parted at frame 32."""
    folder = tmp_path / "moybyte.brick_siege.moy"
    folder.mkdir()
    (folder / "config.json").write_text('{"enemies": 7, "autoplay": 0}')
    hosted = {"title": "Brick Siege", "id": "moybyte.brick_siege", "path": str(folder)}
    air, clock, a, b = _pair(lambda ws, title, path: True)
    wsa, wsb = _Ws(), _Ws()
    wsa.run.project = types.SimpleNamespace(
        config={"theme": "dark"}, cart={"id": "moybyte.desk", "path": "/desk.moy"})
    wsb.run.project.config = {"enemies": 6, "autoplay": 0}
    assert a.lobby_host(wsa, "Brick Siege", cart_id=hosted["id"], version=1, cart=hosted)
    b.looking("Brick Siege")
    clock.advance(10)
    b.poll(wsb)
    p = b.sessions_for(hosted["id"], "Brick Siege")[0]
    assert b.lobby_join(p.mac, p.lobby_id, p.cart, p.cart_id, p.cart_version, p.ch)
    clock.advance(10)
    a.poll(wsa)
    b.poll(wsb)
    assert a.lobby_start(wsa)
    b.poll(wsb)
    assert wsa.netplay.config == {"enemies": 7, "autoplay": 0}
    assert wsb.netplay.config == wsa.netplay.config, "the guest plays the host's tuning"
    # The hosted cart running on the host: its live config is the one sent.
    sent = []
    a._m = types.SimpleNamespace(set_config=sent.append)
    wsa.run.project = types.SimpleNamespace(config={"enemies": 9}, cart=dict(hosted))
    a._apply_config(wsa)
    assert sent == ['{"enemies": 9}']


def test_an_oversized_config_is_dropped_rather_than_half_applied():
    air, clock, a, b = _pair(lambda ws, title, path: True)
    wsa, wsb = _Ws(), _Ws()
    wsa.run.project.config = {("k%d" % i): i for i in range(40)}
    _start_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    assert wsa.netplay.config is None and wsb.netplay.config is None, (
        "both keep their own defaults -- wrong together beats wrong apart")


def test_announce_cannot_downgrade_a_live_match():
    """The Player announces the cart on EVERY start, restart included -- and the
    restart is exactly what a forming match triggers. Writing "available" over
    "matched" there tells the peer we are free while we are already playing it."""
    air, clock, a, b = _pair(lambda ws, title, path: True)
    wsa, wsb = _Ws(), _Ws()
    _start_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    assert a.state == 2
    a.announce("Brick Siege", 1)          # what Player.start does on the restart
    assert a.state == 2, "a live match outranks the caller's idea of the state"
    a.lobby_leave(wsa)
    a.announce("Brick Siege", 1)
    assert a.state == 1, "...and once the match is over the state is the caller's"


def test_a_restart_for_a_forming_match_does_not_stop_the_radio():
    """THE ON-GLASS BUG (2026-08-22). A match forms by the peer's invite arriving
    while this console is ALREADY playing: the link sets ws.netplay and re-runs
    the cart from frame zero. The dying run tears down on the way through, and it
    used to stop the radio there -- killing the session that caused the restart.
    It read as the host stalling at frame 0 forever while the guest played on
    alone, and nothing was logged anywhere."""
    from runtime import host_app

    ws = host_app.build_workstation(None)
    stops = []

    class _Link:
        net = None

        def stop(self):
            stops.append(1)

    ws.link = _Link()

    # A session is already arranged for the run about to start.
    ws.netplay = object()
    ws.run.player.release_world()
    assert stops == [], "the radio must survive a restart that a match asked for"
    assert ws.netplay is not None, "and so must the session"

    # An ordinary exit, with nothing pending, still puts the radio away.
    ws.netplay = None
    ws.run.player.release_world()
    assert stops == [1], "an ordinary exit stops the radio"


def test_the_link_rides_the_radio_lease(tmp_path):
    """The radio is a LEASE (2026-09-07): the console's WiFi is off unless
    something holds it, and a match is one of the holders. The hold is taken
    BEFORE link.start(), so the STA the link activates is one the wifi service
    owns and can power down; a restart a forming match asked for keeps it, an
    ordinary exit lets it go."""
    from ws_helpers import build_ws, open_cart

    class _Link:
        net = None

        def __init__(self):
            self.calls = []

        def start(self):
            self.calls.append("start")
            return True

        def announce(self, cart="", state=0, fps=None):
            pass

        def offer(self, ws, cart, router=None, seed=None):
            return False

        def end_match(self, ws=None):
            pass

        def stop(self):
            self.calls.append("stop")

    ws = build_ws(tmp_path)
    ws.link = _Link()
    assert ws.wifi.radio is False
    open_cart(ws, "Brick Siege", plan="nearby")  # NEARBY chosen: the link runs
    assert ws.link.calls == ["start"]
    assert "link" in ws.leases.holders() and ws.wifi.radio is True

    ws.netplay = object()                  # a session arranged for the next run
    ws.run.player.release_world()
    assert "link" in ws.leases.holders() and ws.wifi.radio is True

    ws.netplay = None
    ws.run.player.release_world()
    assert ws.link.calls[-1] == "stop"
    assert ws.leases.holders() == [] and ws.wifi.radio is False


def _lose_invites(air, n):
    """Swallow the next n INVITES -- acked and never delivered, which is the
    measured behaviour of this radio rather than a hypothetical. Dropping by
    FRAME TYPE, not by addressing mode: the handshake is broadcast now (see
    EspNowLink._for_us for the on-glass reason), so "the invite went missing"
    can no longer be spelled as "a unicast went missing"."""
    real = air.carry
    state = {"left": n}

    def carry(src, dst, payload):
        if state["left"] > 0 and len(payload) > 1 and payload[1] == netplay.T_START:
            state["left"] -= 1
            return
        real(src, dst, payload)
    air.carry = carry


def test_a_lost_invite_is_re_sent_until_the_guest_answers():
    """THE ON-GLASS DEADLOCK (2026-08-22). START is chased on beacon ticks
    until the guest's first input arrives."""
    air, clock, a, b = _pair(lambda ws, title, path: True)
    wsa, wsb = _Ws(), _Ws()
    _join_lobby(a, b, clock, wsa, wsb, "Brick Siege")

    _lose_invites(air, 1)                       # the invite evaporates
    assert a.lobby_start(wsa) is True
    b.poll(wsb)
    assert wsb.netplay is None, "the guest never heard it (that is the premise)"

    clock.advance(moy_espnow.BEACON_MS + 1)  # the host chases on the beacon tick
    a.poll(wsa)
    b.poll(wsb)
    assert wsb.netplay is not None, "the re-sent invite landed"
    assert wsb.netplay.index == 1
    assert wsa.netplay.seed == wsb.netplay.seed
    assert wsa.netplay.session == wsb.netplay.session


def test_a_guest_still_asking_gets_told_again():
    """The other half of the same heal: the guest that lost the invite sends
    JOIN again and the host re-sends START (same session and seed)."""
    air, clock, a, b = _pair(lambda ws, title, path: True)
    wsa, wsb = _Ws(), _Ws()
    p = _join_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    _lose_invites(air, 1)
    a.lobby_start(wsa)
    b.poll(wsb)
    assert wsb.netplay is None

    lid = p.lobby_id
    j = (bytes([netplay.PROTO, netplay.T_JOIN]) + a.mac
         + lid.to_bytes(4, "little") + bytes([netplay.TICK_HZ, 1]) + b"Bo")
    b.broadcast(j)
    a.poll(wsa)                              # the host answers the ask
    b.poll(wsb)
    assert wsb.netplay is not None


def test_a_host_whose_peer_never_answers_returns_to_lobby():
    """After a bounded chase, an unanswered START returns the host to the
    lobby (ACT_LOBBY) rather than stalling forever or forcing a solo run."""
    returned = []
    air, clock, a, b = _pair(
        launch=lambda ws, title, path: True,
        on_lobby=lambda ws, title, why: returned.append((ws.netplay, title, why)),
    )
    wsa, wsb = _Ws(), _Ws()
    _join_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    _lose_invites(air, 10_000)                  # the peer is simply gone
    a.lobby_start(wsa)
    assert a.session is not None

    for _ in range(moy_espnow.START_TRIES + 2):
        clock.advance(moy_espnow.BEACON_MS + 1)
        a.poll(wsa)
    assert a.session is None, "the host gave up rather than stalling forever"
    assert wsa.netplay is None
    assert len(returned) == 1 and returned[0][0] is None and returned[0][1] == "Brick Siege"
    assert "didn't answer" in returned[0][2]
    assert a.lobby_info().role == moy_espnow.LOBBY_HOST
    assert a.lobby_info().has_guest is False


def _matched(ended=None, returned=None):
    seen_end = ended if ended is not None else []
    seen_lob = returned if returned is not None else []
    air, clock, a, b = _pair(
        launch=lambda ws, title, path: True,
        on_lobby=lambda ws, title, why: seen_lob.append((ws, ws.netplay, title, why)),
        on_end=lambda ws, title, why: seen_end.append((ws, ws.netplay, title, why)),
    )
    wsa, wsb = _Ws(), _Ws()
    _start_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    assert wsa.netplay is not None and wsb.netplay is not None
    return air, clock, a, b, wsa, wsb


def test_a_match_that_dies_opens_the_end_card_with_no_session():
    """A match that hits GIVE_UP drops its session on both link and console
    and triggers ACT_END (End card), never handing a dead session to any run."""
    ended = []
    air, clock, a, b, wsa, wsb = _matched(ended=ended)
    dead = wsa.netplay

    air.deaf = True                        # the peer walked away / rebooted
    for _ in range(netplay.GIVE_UP + 2):
        dead.advance(0)
    assert dead.dead, "the premise: the match declared itself unhealable"

    clock.advance(moy_espnow.BEACON_MS + 1)
    a.poll(wsa)
    assert a.session is None, "the link gave up"
    assert wsa.netplay is None, "...and so did the console"
    assert len(ended) == 1 and ended[0][1] is None and "Lost" in ended[0][3]
    assert a.active, "the radio stays up: host may return to lobby"


def test_a_peer_that_says_goodbye_opens_the_end_card():
    """T_BYE drops the session immediately and fires ACT_END with who left."""
    ended = []
    air, clock, a, b, wsa, wsb = _matched(ended=ended)

    a._dispatch(wsa, b.mac, bytes(bytearray([netplay.PROTO, netplay.T_BYE])))
    assert a.session is None and wsa.netplay is None
    assert len(ended) == 1 and ended[0][1] is None and "left" in ended[0][3]
    assert b.mac not in a.peers, "and forgot the console that left"
    assert a.active


def test_a_cart_that_does_not_load_at_the_start_leaves_the_match_and_says_why():
    """A match's START opened the guest's cart onto its panel (no memory for
    its module, on glass 2026-12-22): the launch had answered, so the
    guest kept a session nothing ticked, at frame 0, and said nothing. It
    leaves, and the host's End card says the game could not start there."""
    ended = []

    def launch(ws, title, path):
        if getattr(ws, "fails", False):
            ws.run.player = types.SimpleNamespace(cart_error="Too big for this console.",
                                                  netplay=ws.netplay)
        return True
    air, clock, a, b = _pair(launch=launch,
                             on_end=lambda ws, title, why: ended.append((ws, title, why)))
    wsa, wsb = _Ws(), _Ws()
    wsb.fails = True
    _join_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    assert a.lobby_start(wsa) is True
    b.poll(wsb)
    assert b.session is None and wsb.netplay is None and wsb.run.player.netplay is None
    a.poll(wsa)
    assert a.session is None and wsa.netplay is None
    assert [(ws, why) for ws, _t, why in ended] == [(wsa, "Bo couldn't start the game")]
    # a plain leave says it left, as it did
    assert netplay.BYE_NO_START == _match_header("BYE_NO_START") == 1


def _pads_at_end(seen):
    def on_end(ws, title, why):
        r = ws.input.players
        seen.append((ws.netplay, r.count(), r.held("left", 0)))
    return on_end


def _matched_pads(seen):
    air, clock, a, b = _pair(launch=lambda ws, title, path: True, on_end=_pads_at_end(seen))
    wsa, wsb = _Ws(), _Ws()
    _start_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    _run(a, b, wsa, wsb, 6)
    assert wsa.input.players.count() == 2
    seen[:] = []
    return air, clock, a, b, wsa, wsb


@pytest.mark.parametrize("death", ["give_up", "bye"])
def test_the_survivor_of_a_match_gets_its_own_pad_back(death):
    """THE MATCH THAT NEVER ENDED (owner, T-Deck <-> CoreS3, 2026-11-27):
    when the match ends in C, the survivor's view releases its two player
    slots before the End card runs, so slot 0 is the local kid's again."""
    seen = []
    air, clock, a, b, wsa, wsb = _matched_pads(seen)
    wsa.input.down = {"left"}
    if death == "give_up":
        air.deaf = True
        for _ in range(netplay.GIVE_UP + 8):
            wsa.netplay.advance(0)
        assert wsa.netplay.dead
        clock.advance(moy_espnow.BEACON_MS + 1)      # the beacon tick looks
        a.poll(wsa)
    else:
        a._dispatch(wsa, b.mac, bytes(bytearray([netplay.PROTO, netplay.T_BYE])))
    assert a.session is None and wsa.netplay is None
    assert seen == [(None, 1, True)], \
        "the survivor is one player again, and its pad is the local kid's"
    assert wsa.input.players.count() == 1


def test_a_console_that_leaves_a_match_says_so_and_the_peer_sees_end_card():
    """Leaving the cart (the pause menu's Quit; the run's teardown closes its
    session) says BYE, and the peer opens the End card on its next poll."""
    seen = []
    air, clock, a, b, wsa, wsb = _matched_pads(seen)
    wsb.netplay.close()                    # Player.release_world
    b.stop(wsb)                            # ...and its release_radio
    assert wsb.input.players.count() == 1, "the leaver is one player again"
    a.poll(wsa)
    assert a.session is None and wsa.netplay is None, "the peer heard the BYE"
    assert seen == [(None, 1, False)]


def _goodbye(link):
    """`link`'s goodbye (moy_match_goodbye) as (destination, frame) pairs."""
    recs, out, at = link.goodbye(), [], 0
    while at + 8 <= len(recs):
        n = recs[at] | recs[at + 1] << 8
        out.append((recs[at + 2:at + 8], recs[at + 8:at + 8 + n]))
        at += 8 + n
    assert at == len(recs), "whole records"
    return out


def _kinds(frames):
    return [(f[1], f[2]) if f[1] == netplay.T_LOBBY else (f[1],) for _d, f in frames]


def test_the_goodbye_is_what_stopping_says_and_the_peer_takes_it_as_a_leave():
    """THE GOODBYE (a page a Zero serves leaves it with its board): what the
    link's stop would say now, each frame BYE_SENDS times to everyone, and,
    sent for a console that says nothing more, its peer sees it leave."""
    sends = _match_header("BYE_SENDS")
    air, clock, a, b = _pair()
    wsa, wsb = _Ws(), _Ws()
    assert a.goodbye() == b"" and b.goodbye() == b"", "outside a lobby: nothing to say"
    _join_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    a.poll(wsa)
    host, guest = _goodbye(a), _goodbye(b)
    assert _kinds(host) == [(netplay.T_LOBBY, netplay.LOBBY_CLOSE)] * sends
    assert _kinds(guest) == [(netplay.T_LOBBY, netplay.LOBBY_LEAVE)] * sends
    assert all(d == BROADCAST for d, _f in host + guest)
    for d, f in guest:                    # the guest's board, for a guest gone
        air.carry(b.mac, d, f)
    a.poll(wsa)
    assert a.lobby_info().has_guest is False and "Bo left" in a.lobby_info().note
    b.stop(wsb)
    assert b.goodbye() == b"", "a stopped link says nothing more"


def test_a_match_s_goodbye_says_bye_and_back_in_the_lobby_none():
    sends = _match_header("BYE_SENDS")
    ended = []
    air, clock, a, b, wsa, wsb = _matched(ended=ended)
    g = _goodbye(b)
    assert _kinds(g) == [(netplay.T_LOBBY, netplay.LOBBY_LEAVE)] * sends + \
        [(netplay.T_BYE,)] * sends
    assert all(f[2] == wsb.netplay.session for _d, f in g if f[1] == netplay.T_BYE), \
        "the BYE names the match's session"
    for d, f in g:
        air.carry(b.mac, d, f)
    a.poll(wsa)
    assert a.session is None and wsa.netplay is None, "the peer heard the BYE"
    assert len(ended) == 1 and "left" in ended[0][3]

    air, clock, a, b, wsa, wsb = _matched()
    b.lobby_back(wsb)
    assert _kinds(_goodbye(b)) == [(netplay.T_LOBBY, netplay.LOBBY_LEAVE)] * sends, \
        "back in the lobby: no match to say BYE to"


def test_a_bye_naming_another_session_ends_nothing():
    """A BYE carries its session: one from the peer's previous match, landing
    late, does not end the one it is playing now."""
    air, clock, a, b, wsa, wsb = _matched()
    s = a.session
    other = (s.session + 1) & 0xFF
    a._dispatch(wsa, b.mac, bytes(bytearray([netplay.PROTO, netplay.T_BYE, other])))
    assert a.session is s and wsa.netplay is not None
    a._dispatch(wsa, b.mac, bytes(bytearray([netplay.PROTO, netplay.T_BYE, s.session])))
    assert a.session is None


def test_a_stranger_can_neither_play_nor_end_nor_talk_into_a_match():
    """Frames carry no signature, so the sender's address is the check: a live
    match is bound to its peer, and an input frame carrying the match's
    session id, a BYE or a net message from any other console is dropped,
    whether the frame lands mid-frame (drain_input) or at the tail."""
    air, clock, a, b, wsa, wsb = _matched()
    a.net.on_message(lambda m: None)
    stranger = b"\x07" * 6
    session = a.session
    inp = bytes([netplay.PROTO, netplay.T_INPUT, session.session, 9, 0, 0xFF, 0]
                + [0x3F] * 10 + [255, 255, 0, 0, 0, 0] + [0, 0])
    before = session.packets_in
    a.radio.inbox.append((stranger, inp))
    a.drain_input()
    a._dispatch(wsa, stranger, inp)
    assert session.packets_in == before, "a stranger's input reached the match"
    a._dispatch(wsa, stranger, bytes([netplay.PROTO, netplay.T_MSG]) + b'"hi"')
    assert a._m._m.inbox_n == 0, "a stranger's message reached on_net"
    a._dispatch(wsa, stranger, bytes(bytearray([netplay.PROTO, netplay.T_BYE])))
    assert a.session is session and wsa.netplay is not None, "a stranger ended the match"
    a._dispatch(wsa, b.mac, bytes([netplay.PROTO, netplay.T_MSG]) + b'"hi"')
    assert a._m._m.inbox_n == 1, "the peer's message is taken"


def _start_from(to, session, lobby_id, cart):
    return (bytes([netplay.PROTO, netplay.T_START, session, 1, 7, 0, 0, 0]) + bytes(to)
            + bytes([netplay.TICK_HZ]) + int(lobby_id).to_bytes(4, "little")
            + bytes(8) + cart.encode() + b"\x00{}")


def test_a_start_or_roster_from_a_stranger_or_wrong_lobby_is_dropped():
    """START and ROSTER are accepted ONLY from the host whose lobby this
    console joined, and ONLY with that lobby's id."""
    launched = []
    air, clock, a, b = _pair(lambda ws, title, path: launched.append(title) or True)
    wsa, wsb = _Ws(), _Ws()
    p = _join_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    stranger = b"\x07" * 6

    # Stranger sending START with the right lobby id -> dropped.
    b._dispatch(wsb, stranger, _start_from(b.mac, 5, p.lobby_id, "Brick Siege"))
    assert b.session is None and launched == []

    # Real host sending START with the WRONG lobby id -> dropped.
    b._dispatch(wsb, a.mac, _start_from(b.mac, 5, p.lobby_id ^ 0xFF, "Brick Siege"))
    assert b.session is None and launched == []

    # Stranger sending ROSTER trying to kick us out -> dropped.
    fake_roster = (bytes([netplay.PROTO, netplay.T_LOBBY, netplay.LOBBY_ROSTER])
                   + p.lobby_id.to_bytes(4, "little") + bytes([1, 1]) + b"\x00" * 6)
    b._dispatch(wsb, stranger, fake_roster)
    assert b.lobby_info().joined is True

    # Real host with real lobby id -> accepted.
    b._dispatch(wsb, a.mac, _start_from(b.mac, 5, p.lobby_id, "Brick Siege"))
    assert b.session is not None and launched == ["Brick Siege"]


def test_a_run_never_adopts_a_dead_session(tmp_path):
    """Player.start adopts ws.netplay, and a dead session is ended at the run
    boundary rather than inherited."""
    from ws_helpers import build_ws, open_cart

    class _Link:
        net = None

        def __init__(self):
            self.calls = []

        def start(self):
            self.calls.append("start")
            return True

        def announce(self, cart="", state=0, fps=None):
            self.calls.append(("announce", cart, state))

        def end_match(self, ws=None):
            self.calls.append("end_match")
            if ws is not None:
                ws.netplay = None

        def stop(self):
            self.calls.append("stop")

    class _Dead:
        dead = True
        config = None

    ws = build_ws(tmp_path)
    link = _Link()
    ws.link = link
    open_cart(ws, "Brick Siege", plan="nearby")
    link.calls[:] = []
    ws.netplay = _Dead()

    assert ws.start(plan="nearby") is True
    assert ws.netplay is None, "the dead session did not survive the run boundary"
    assert ws.run.player.netplay is None, "...so the run is solo"
    assert "end_match" in link.calls


def test_the_chase_stops_the_moment_the_guest_is_heard():
    air, clock, a, b = _pair(lambda ws, title, path: True)
    wsa, wsb = _Ws(), _Ws()
    _start_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    # One exchange in each direction, then the host should stop re-inviting.
    wsb.netplay.advance(0)
    a.poll(wsa)
    assert a.session.packets_in > 0
    clock.advance(moy_espnow.BEACON_MS + 1)
    a.poll(wsa)
    assert a._m.start_len == 0, "an answered invite is not chased"
    assert a.session is not None


def test_hearing_a_peer_registers_it_with_the_radio():
    """ESP-NOW delivers a UNICAST only from a registered peer."""
    air, clock, a, b = _pair()
    assert a.radio.peers == {BROADCAST}, "only broadcast to begin with"
    _see_each_other(a, b, clock)
    assert b.mac in a.radio.peers, "hearing Bo must make Bo addressable"
    assert a.mac in b.radio.peers


def test_the_handshake_is_broadcast_and_addressed_in_the_payload():
    """JOIN, ROSTER and START are broadcast with the destination in the
    payload, never unicast."""
    air, clock, a, b = _pair(lambda ws, title, path: True)
    wsa, wsb = _Ws(), _Ws()
    seen = []
    real = air.carry
    air.carry = lambda src, dst, p: (seen.append((dst, p[1])), real(src, dst, p))[1]

    _start_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    kinds = {k: d for d, k in seen}
    assert kinds[netplay.T_JOIN] == BROADCAST
    assert kinds[netplay.T_LOBBY] == BROADCAST
    assert kinds[netplay.T_START] == BROADCAST
    assert wsb.netplay is not None


def test_an_invite_meant_for_somebody_else_is_ignored():
    """A bystander in Nearby is never dragged into someone else's match."""
    air, clock, a, b = _pair(lambda ws, title, path: True)
    c = _link(air, clock, b"\x03" * 6, "tdeck", "Cy", lambda ws, t: True)
    wsa, wsb, wsc = _Ws(), _Ws(), _Ws()
    c.looking("Brick Siege")
    _start_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    c.poll(wsc)
    assert wsb.netplay is not None, "the addressee joined"
    assert wsc.netplay is None, "the bystander did not"


def test_a_stopped_link_asks_nothing_of_the_next_run():
    """A START landing in the C poll before stop() is discarded on stop."""
    launched = []
    air, clock, a, b = _pair(lambda ws, title, path: launched.append(title) or True)
    wsa, wsb = _Ws(), _Ws()
    _join_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    assert a.lobby_start(wsa) is True
    b._m.poll(clock())                # the kernel tail's C poll: the START lands
    assert launched == []
    b.stop(wsb)                       # the run ends before the console's tail

    b.start()
    b.sync(wsb)
    assert launched == [], "a stopped link's request reached the next run"
    assert b.session is None


def test_a_lua_run_after_a_stopped_match_opens_once(tmp_path):
    """A pending START left before link.stop() never re-runs the next cart."""
    from ws_helpers import build_ws, open_cart

    air, clock = _Air(), _Clock()
    host = _link(air, clock, b"\x01" * 6, "tdeck", "Ada")
    ws = build_ws(tmp_path)
    ws.link = moy_espnow.EspNowLink(board="guition_s3", name="Bo", ticks_ms=clock,
                                    radio=_FakeRadio(air, b"\x02" * 6),
                                    wlan=_FakeWlan(b"\x02" * 6),
                                    launch=moy_espnow.launch_cart)
    ws.link.start()
    wsh = _Ws()
    _join_lobby(host, ws.link, clock, wsh, ws, cart="Brick Siege Lua",
                cart_id="moybyte.brick_siege_lua")
    assert host.lobby_start(wsh) is True
    ws.link._m.poll(clock())          # the START lands in the C poll alone
    ws.link.stop(ws)
    host.stop()

    starts = []
    real = ws.run.player.start
    ws.run.player.start = lambda project, **kw: starts.append(1) or real(project, **kw)
    open_cart(ws, "Brick Siege Lua")
    assert ws.cart_error is None, ws.cart_error
    assert starts == [1], "the run was started %d times" % len(starts)


def test_a_guest_whose_last_match_run_ended_to_the_desk_opens_the_next_match_s_cart(tmp_path):
    """Two matches in a row on the desk tier (the P4's shape). The first
    match's run ends to its caller, which closes its window and keeps the
    cart the open project; the next START opens the cart again, window and
    all. Re-running it in place started a run with no place on screen: on
    glass every second match's guest sat at the desk, live at frame 0, and
    sent nothing while the host gave up."""
    from ws_helpers import build_desktop_ws

    air, clock = _Air(), _Clock()
    host = _link(air, clock, b"\x01" * 6, "cores3", "Ada")
    ws = build_desktop_ws(tmp_path)
    ws.link = moy_espnow.EspNowLink(board="p4", name="Bo", ticks_ms=clock,
                                    radio=_FakeRadio(air, b"\x02" * 6),
                                    wlan=_FakeWlan(b"\x02" * 6),
                                    launch=moy_espnow.launch_cart)
    ws.link.start()
    wsh = _Ws()
    for match in (1, 2):
        _join_lobby(host, ws.link, clock, wsh, ws, cart="Brick Siege Lua",
                    cart_id="moybyte.brick_siege_lua")
        assert host.lobby_start(wsh) is True
        ws.link.poll(ws)
        for _ in range(3):
            ws.frame(0.016)
        assert ws.cart["title"] == "Brick Siege Lua"
        assert ws.procs.front_shown(), "match %d's cart has no window" % match
        assert ws.netplay is not None and ws.link._m.live
        # The run ends to its caller (quit(), the kernel's `end`): the desk
        # comes back with the cart still the open project.
        ws.spine.exit_to_caller()
        for _ in range(3):
            ws.frame(0.016)
        assert not ws.procs.front_shown() and ws.cart["title"] == "Brick Siege Lua"
        host.end_match(wsh)
        ws.link.end_match(ws)
        clock.advance(10)
        host.poll(wsh)
        ws.link.poll(ws)


# -- two whole consoles, one cart -----------------------------------------------

def _cart_world(ws):
    """The cart's state as text: every plain global of its namespace, the
    frame-aligned world checksum the cross-architecture hunt used
    (docs/netplay_v1.md §5). A console's own high score (pmem) is local by
    design and stays out. A cart's own object (Brick Siege's Tank) reads
    as its fields."""
    import types

    def plain(v):
        if isinstance(v, (list, tuple)):
            return "[" + ",".join(plain(x) for x in v) + "]"
        if ws.ns.get(type(v).__name__) is type(v):
            return type(v).__name__ + plain(sorted(vars(v).items()))
        return repr(v)

    out = []
    ns = ws.ns
    for k in sorted(ns):
        v = ns[k]
        if k.startswith("_") or k == "best" or callable(v) \
                or isinstance(v, types.ModuleType):
            continue
        r = plain(v)
        if " at 0x" not in r:
            out.append("%s=%s" % (k, r))
    return "\n".join(out)


def _two_consoles(tmp_path, monkeypatch, title, loss, frames, tamper=None, step=17,
                  ready=None):
    """Two real consoles in one process over a lossy air, each kid mashing
    buttons on their own seed, the cart's world recorded per lockstep frame.
    Each console keeps its own random stream (two boards share nothing).
    `ready(wss)` runs once both are built, before either opens the cart."""
    import random
    from ws_helpers import build_ws, open_cart
    import runtime.player as player_mod

    air, clock = _Air(), _Clock()
    monkeypatch.setattr(player_mod, "_ticks_ms", clock)
    drops = random.Random(99)
    carry = air.carry
    air.carry = lambda s, d, p: None if drops.random() < loss else carry(s, d, p)
    wss, streams = [], []
    # Building a console draws from the global random stream, and the match
    # follows from what it drew: seeded here, it is the same whatever ran
    # before it.
    outer = random.getstate()
    random.seed(1058)
    for i, mac in enumerate((b"\x01" * 6, b"\x02" * 6)):
        ws = build_ws(tmp_path / ("c%d" % i))
        radio = _FakeRadio(air, mac)
        radio.wlan = _FakeWlan(mac)         # the air hears by its channel
        ws.link = moy_espnow.EspNowLink(
            board="b%d" % i, name="n%d" % i, ticks_ms=clock,
            radio=radio, wlan=radio.wlan, launch=moy_espnow.launch_cart)
        ws.link.check_worlds(True)
        wss.append(ws)
        streams.append(random.Random(100 + i).getstate())
    random.setstate(outer)
    if ready is not None:
        ready(wss)

    def on(i, fn):
        random.setstate(streams[i])
        fn()
        streams[i] = random.getstate()

    for i in (0, 1):
        wss[i].spine.wifi_hold("link")
    item = next(c for c in wss[0].carts.all if str(c.get("title") or "").lower() == title.lower())
    fps = item.get("fps")
    cid = item.get("id") or ""
    ver = int(item.get("version") or 0)
    wss[0].link.lobby_host(wss[0], title, cart_id=cid, version=ver, fps=fps, cart=item)
    wss[1].link.looking(title, fps=fps)
    # Drive lobby discovery, join, and host START over the (possibly lossy) air.
    joined = False
    started = False
    for _ in range(250):
        clock.advance(160)
        wss[0].link.poll(wss[0])
        wss[1].link.poll(wss[1])
        if not joined:
            found = wss[1].link.sessions_for(cid, title)
            if found:
                p = found[0]
                wss[1].link.lobby_join(p.mac, p.lobby_id, p.cart, p.cart_id,
                                       p.cart_version, p.ch, fps=fps)
                joined = True
        elif not started:
            lob = wss[0].link.lobby_info()
            if lob is not None and lob.has_guest and lob.guest_ready:
                on(0, lambda: (wss[0].link.lobby_start(wss[0]),
                               open_cart(wss[0], title, plan="nearby")))
                started = True
        elif wss[1].run.player.netplay is not None:
            break
    assert wss[0].run.player.netplay is not None and wss[1].run.player.netplay is not None, \
        "the match formed through the lobby"
    kids = random.Random(7)
    names = ("left", "right", "up", "down", "a", "b")
    held = [set(), set()]
    worlds = ({}, {})
    for k in range(frames):
        if tamper is not None:
            tamper(k, wss)
        clock.advance(step)
        for i in (0, 1):
            ws = wss[i]
            if kids.random() < 0.15:
                held[i] = set(kids.sample(names, kids.randint(0, 2)))

            def frame():
                ws.input.begin_frame()
                for n in names:
                    ws.input.set_held(n, n in held[i])
                ws.link._m.poll(clock())
                ws.frame(step / 1000)
            on(i, frame)
            assert ws.cart_error is None, ws.cart_error
            np = ws.run.player.netplay
            if np is not None:
                worlds[i].setdefault((np.session, np.frame), _cart_world(ws))
    return worlds, wss


def test_two_consoles_on_a_lossy_air_play_the_same_brick_siege(tmp_path, monkeypatch):
    """The owner's report (2026-11-06): a Brick Siege match "quite quickly
    diverges". Two whole consoles on the shared console path over an air that
    loses a third of the packets, the kids changing buttons through every
    stall: every frame both simulated must hold the same world. A stalled
    tick's retry resampling the frame it had already emitted parted the two
    tanks within three seconds here."""
    worlds, wss = _two_consoles(tmp_path, monkeypatch, "Brick Siege", 0.35, 700)
    both = sorted(set(worlds[0]) & set(worlds[1]))
    assert len(both) > 200, "the premise: a long match formed and advanced"
    bad = [f for f in both if worlds[0][f] != worlds[1][f]]
    assert bad == [], "first divergent frame %r" % (bad[:1],)
    for ws in wss:
        np = ws.run.player.netplay
        assert np.checks >= 4 and np.desync < 0, \
            "the desync check compared checkpoints and found them agreeing"
        assert ws.ns["time"]() == np.ms(np.frame), \
            "time() is the match's clock, never a board's wall clock"
        ws.input.last_key = ord("x")
        ws.run.player._tick_keys(ws)
        assert ws.ns["key"]() == 0, "a key does not cross the air, so a match has none"


def test_two_consoles_whose_copies_are_tuned_apart_play_one_world_past_the_first_check(
        tmp_path, monkeypatch):
    """The host's copy of Brick Siege retuned (7 enemies) and the guest's as
    shipped (6), the lobby hosted from the launcher as the Players sheet
    hosts it: the START carries the hosted cart's own config, and both
    worlds agree through the checkpoints. On glass the START carried the
    launcher's (none), each console played its own copy's, and the worlds
    parted at frame 32, the first checkpoint."""
    def retune(wss):
        item = next(c for c in wss[0].carts.all if c.get("title") == "Brick Siege")
        with open(item["path"] + "/config.json", "w") as f:
            json.dump({"enemies": 7, "autoplay": 0}, f)

    worlds, wss = _two_consoles(tmp_path, monkeypatch, "Brick Siege", 0.0, 300, ready=retune)
    both = sorted(set(worlds[0]) & set(worlds[1]))
    assert len([f for f in both if f[1] > 3 * 32]) > 0, "the premise: past three checkpoints"
    bad = [f for f in both if worlds[0][f] != worlds[1][f]]
    assert bad == [], "first divergent frame %r" % (bad[:1],)
    for ws in wss:
        np = ws.run.player.netplay
        assert np.config == {"enemies": 7, "autoplay": 0}
        assert ws.ns["waiting"] + len(ws.ns["enemies"]) <= 7
        assert np.checks >= 3 and np.desync < 0, "the checkpoints compared and agreed"


def test_restarting_a_match_from_the_pause_menu_restarts_both_for_host_only(
        tmp_path, monkeypatch):
    """Owner decision (#350 §7 #4, 2026-11-29): Host's PauseMenu has
    `Restart Match` (restarts both consoles from frame 0 with a new session
    inside the same lobby) while Guest's PauseMenu has only `Back to Lobby`
    (no Restart)."""
    seen = {}

    def tamper(k, wss):
        if k == 120:
            np0, np1 = wss[0].run.player.netplay, wss[1].run.player.netplay
            assert np0 is not None and np1 is not None and np0.frame > 40, \
                "the premise: a match formed and advanced"
            seen["s0"] = np0.session
            # Guest has no Restart / Restart Match row.
            wss[1].pause.show()
            seen["guest_rows"] = tuple(wss[1].pause.rows)
            wss[1].pause.close()
            # Host picks Restart Match -> new session from frame 0 on both.
            wss[0].pause.show()
            seen["host_rows"] = tuple(wss[0].pause.rows)
            wss[0].pause.choose(wss[0].pause.rows.index("Restart Match"))
            assert wss[0].cart_error is None
            seen["host_after"] = (wss[0].run.player.netplay.session,
                                  wss[0].run.player.netplay.frame)
        elif k == 122:
            seen["guest_after"] = (wss[1].run.player.netplay.session,
                                   wss[1].run.player.netplay.frame)

    worlds, wss = _two_consoles(tmp_path, monkeypatch, "Brick Siege", 0.0, 140,
                                tamper=tamper)
    assert "Restart" not in seen["guest_rows"] and "Restart Match" not in seen["guest_rows"]
    assert "Back to Lobby" in seen["guest_rows"]
    assert "Restart Match" in seen["host_rows"] and "Back to Lobby" in seen["host_rows"]
    assert seen["host_after"][0] != seen["s0"] and seen["host_after"][1] == 0
    assert seen["guest_after"][0] == seen["host_after"][0]
    assert wss[0].run.player.netplay.frame > 5
    assert wss[0].cart_error is None and wss[1].cart_error is None


def test_a_match_plays_while_one_console_serves_ssh(tmp_path, monkeypatch):
    """SSH during a match (2026-11-07), as far as a host can take it: one
    console serves SSH, so its radio is held for "ssh" and its station is
    associated to its AP on channel 6, while the other's station is free at
    home. The free one follows the pinned one, the match forms there and
    plays in sync over a lossy air with the station associated throughout,
    and when the cart ends the link lets go of the radio while SSH keeps it.
    The airtime the session's own traffic takes, and the frame time the
    server's hops take at the frame's tail, are glass's to measure."""
    def serving(wss):
        ws = wss[0]
        ws.spine.wifi_hold("ssh")
        ws.link.wlan.ch, ws.link.wlan.assoc = 6, True

    worlds, wss = _two_consoles(tmp_path, monkeypatch, "Brick Siege", 0.1, 900,
                                ready=serving)
    both = sorted(set(worlds[0]) & set(worlds[1]))
    assert len(both) > 200, "the premise: the match formed on the AP's channel"
    assert [f for f in both if worlds[0][f] != worlds[1][f]] == []
    ssh, free = wss
    assert ssh.link.wlan.ch == 6 and ssh.link.wlan.assoc, "the station never moved"
    assert free.link.wlan.ch == 6, "the free console followed it"
    for ws in wss:
        np = ws.run.player.netplay
        assert np.desync < 0 and np.checks >= 4, (np.desync, np.checks)
        assert np.frame * 1000 / (900 * 17) > 20, "the match ticked at its rate"
    ssh.netplay = None
    ssh.run.player.release_world()
    assert ssh.leases.holders() == ["ssh"] and ssh.wifi.radio is True, \
        "the link let go and SSH still holds the radio"
    assert ssh.link.wlan.assoc, "and the session's station is still on its AP"


def test_a_world_that_parts_is_said_out_of_sync_on_both_screens(tmp_path, monkeypatch):
    """The desync check (2026-11-06): two worlds that disagree are SAID, on
    serial and on the screen, never left to paint two plausible games. One
    console's score is nudged mid-match -- the shape of every nondeterminism
    the lockstep contract forbids -- and the next checkpoint both consoles
    compare names it, as a world (not an input) disagreement. The score,
    not a tank: a tank nudged against a wall is pushed back and the worlds
    agree again before a checkpoint looks."""
    def nudge(k, wss):
        if k == 50:
            wss[1].ns["score"] += 1

    worlds, wss = _two_consoles(tmp_path, monkeypatch, "Brick Siege", 0.0, 200, nudge)
    for ws in wss:
        np = ws.run.player.netplay
        assert np.desync > 0 and np.desync_kind == 2, (np.desync, np.desync_kind)
        assert ws.notice_up is not None and ws.notice_up[0] == "Out of sync"
    assert wss[0].link.stats()["match"]["desync_kind"] == "worlds"


def test_a_match_too_slow_for_sixty_steps_down_and_stays_in_sync(tmp_path, monkeypatch):
    """Brick Siege paces "free", so both consoles say they hold 60 and the
    match starts there. Two consoles whose loops run at 45 frames a second
    (the Guition S3's matched Lua frame, 2026-11-06) tick the match under
    STEP_BAR% of 60: the host names a frame, both step to 30 there, and the
    match keeps ticking at the new rate with the inputs and the worlds
    agreeing across the step, frame by frame. time() runs on across it."""
    worlds, wss = _two_consoles(tmp_path, monkeypatch, "Brick Siege", 0.1, 1300, step=22)
    both = sorted(set(worlds[0]) & set(worlds[1]))
    assert [f for f in both if worlds[0][f] != worlds[1][f]] == []
    nps = [ws.run.player.netplay for ws in wss]
    f0 = nps[0].step_from
    assert f0 is not None and nps[1].step_from == f0, "the host stepped and named the frame"
    for ws, np in zip(wss, nps):
        assert np.tick_hz == 30 and np.frame > f0 + 150, (np.tick_hz, np.frame, f0)
        assert np.desync < 0 and np.checks >= 20, (np.desync, np.checks)
        assert np.dt_at(f0 - 1) == 1 / 60 and np.dt_at(f0) == 1 / 30
        assert ws.ns["time"]() == np.ms(np.frame) > np.frame * 1000 // 60


def test_a_fast_loop_does_not_flood_the_air(tmp_path, monkeypatch):
    """Two consoles looping every 4 ms (frames between ticks are cheap)
    send at most once per LOCK_MS between ticks, plus each tick's own."""
    _worlds, wss = _two_consoles(tmp_path, monkeypatch, "Brick Siege", 0.0, 1500, step=4)
    np = wss[0].run.player.netplay
    secs = 1500 * 4 / 1000
    assert np.frame > 25 * (secs - 2), "the match ticked"
    assert np.packets_out <= secs * (1000 / netplay.LOCK_MS + 30) + 40, np.packets_out


def test_a_match_draws_exactly_the_ticks_it_simulates(tmp_path, monkeypatch):
    """A kid's _draw keeps state as often as not (`t += 1` for a blink), and
    two consoles agree only if each runs it once a tick. Brick Siege paces
    "free", whose loop frames all drew in a match -- a count of loop frames,
    which two boards never share -- and a stalled tick drew with no update
    while its retry updated with no draw. Over a lossy air, every console
    draws exactly the simulated ticks."""
    seen, count = _draw_counter()
    _worlds, wss = _two_consoles(tmp_path, monkeypatch, "Brick Siege", 0.35, 600, count)
    for i, ws in enumerate(wss):
        np = ws.run.player.netplay
        f0, draws = seen[i]
        assert np.stall_ticks > 5, "the premise: the match stalled"
        assert draws == np.frame - f0, (i, draws, np.frame - f0)


def _draw_counter():
    """A tamper for _two_consoles counting each console's _draw calls from
    the frame its match began: ({console: [frame0, draws]}, tamper)."""
    seen = {}

    def count(k, wss):
        for i, ws in enumerate(wss):
            np = ws.run.player.netplay
            if np is None or i in seen:
                continue
            draw = ws.run.player.draw
            box = seen[i] = [np.frame, 0]

            def counted(draw=draw, box=box):
                box[1] += 1
                draw()
            ws.run.player.draw = counted
    return seen, count


def test_a_tick_the_clock_reaches_after_the_plan_waits_for_a_drawn_frame(
        tmp_path, monkeypatch):
    """A board's clock moves between a frame's plan (frame_plan, which says
    whether it draws) and its lockstep step. A frame planned between ticks
    that started the tick the clock reached meanwhile simulated it and never
    drew it: with a millisecond between the two on a 4 ms loop, a fifth of
    the ticks went undrawn, and a _draw that keeps state parts the worlds.
    The plan decides: such a frame only sends, and the tick waits for the
    next frame's plan."""
    import runtime.player as player_mod
    plan = player_mod.Player.frame_plan

    def planned(self, dt):
        out = plan(self, dt)
        player_mod._ticks_ms.advance(1)
        return out
    monkeypatch.setattr(player_mod.Player, "frame_plan", planned)
    seen, count = _draw_counter()
    _worlds, wss = _two_consoles(tmp_path, monkeypatch, "Brick Siege", 0.0, 1500, count,
                                 step=4)
    for i, ws in enumerate(wss):
        np = ws.run.player.netplay
        f0, draws = seen[i]
        assert np.frame - f0 > 400, "the premise: the match ticked"
        assert draws == np.frame - f0, (i, draws, np.frame - f0)


# -- Phase B pins: protocol 4 lobby, RSSI, pause, back to lobby, restart -----

def test_lobby_full_rejects_third_console_and_leave_frees_slot():
    air, clock, a, b = _pair(lambda ws, title, path: True)
    c = _link(air, clock, b"\x03" * 6, "tdeck", "Cy", lambda ws, t: True)
    wsa, wsb, wsc = _Ws(), _Ws(), _Ws()
    p = _join_lobby(a, b, clock, wsa, wsb, "Brick Siege")

    assert c.lobby_join(p.mac, p.lobby_id, p.cart, p.cart_id, p.cart_version, p.ch)
    a.poll(wsa)
    c.poll(wsc)
    lc = c.lobby_info()
    assert lc is not None and lc.full is True and lc.closed is True

    # Guest B leaves -> host slot 2 clears and C can join.
    b.lobby_leave(wsb)
    a.poll(wsa)
    la = a.lobby_info()
    assert la.has_guest is False and "Bo left" in la.note
    assert c.lobby_join(p.mac, p.lobby_id, p.cart, p.cart_id, p.cart_version, p.ch)
    a.poll(wsa)
    c.poll(wsc)
    assert a.lobby_info().has_guest is True and a.lobby_info().guest_name == "Cy"
    assert c.lobby_info().joined is True


def test_lobby_close_and_silence_end_lobby_cleanly():
    # Host closes lobby -> guest sees closed with note.
    air, clock, a, b = _pair()
    wsa, wsb = _Ws(), _Ws()
    _join_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    a.lobby_leave(wsa)
    b.poll(wsb)
    lb = b.lobby_info()
    assert lb is not None and lb.closed is True and "Ada closed" in lb.note

    # Silence past LOBBY_HOLD_MS -> host drops silent guest, guest closes silent host.
    air, clock, a, b = _pair()
    wsa, wsb = _Ws(), _Ws()
    _join_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    air.deaf = True
    clock.advance(_match_header("LOBBY_HOLD_MS") + 100)
    a.poll(wsa)
    b.poll(wsb)
    assert a.lobby_info().has_guest is False and "Lost" in a.lobby_info().note
    assert b.lobby_info().closed is True and "Lost" in b.lobby_info().note


@pytest.mark.parametrize("proto", range(moy_espnow.PROTO_OLD, moy_espnow.PROTO))
def test_an_older_beacon_is_listed_as_needing_an_update_and_never_answered(proto):
    air, clock, a, b = _pair()
    wsa = _Ws()
    a.looking("Brick Siege")
    old_mac = b"\x09" * 6
    old_beacon = bytes([proto, netplay.T_BEACON, 1]) + b"Old|tdeck|Brick Siege|30|1"
    sent_before = air.sent
    a._dispatch(wsa, old_mac, old_beacon, rssi=-55)
    found = a.sessions_for("moybyte.brick_siege", "Brick Siege")
    assert len(found) == 1
    assert found[0].proto == proto
    assert found[0].name == "Old"
    assert found[0].rssi == -55
    assert air.sent == sent_before, "an older beacon is never answered"


def test_rssi_recorded_and_smoothed_when_present_and_none_when_absent():
    air, clock, a, b = _pair(rssi=None)
    _see_each_other(a, b, clock)
    assert list(a.peers.values())[0].rssi is None, "absence is None, never 0"

    air, clock, a, b = _pair(rssi=-48)
    _see_each_other(a, b, clock)
    a.poll()                            # drain any queued beacon before changing rssi
    assert list(a.peers.values())[0].rssi == -48
    a.radio.rssi = -64
    b.announce("Brick Siege", 0)
    a.poll()
    assert list(a.peers.values())[0].rssi == -52, "EMA smooths subsequent readings"


def test_pause_stalls_peer_without_give_up_while_silence_still_gives_up():
    air, clock, a, b = _pair(lambda ws, title, path: True)
    wsa, wsb = _Ws(), _Ws()
    _start_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    _run(a, b, wsa, wsb, 5)
    f_before = wsa.netplay.frame

    # Host pauses: neither advances past already-sent delay frames, peer sees
    # peer_paused and never triggers GIVE_UP.
    wsa.netplay.pause(True)
    assert wsa.netplay.local_paused is True
    for _ in range(netplay.GIVE_UP + 20):
        clock.advance(20)
        a.poll(wsa)
        b.poll(wsb)
        wsa.netplay.advance(0, clock())
        wsb.netplay.advance(0, clock())
    assert wsb.netplay.peer_paused is True
    assert wsb.netplay.dead is False, "a live paused peer never triggers GIVE_UP"
    assert wsa.netplay.frame == f_before
    assert wsb.netplay.frame <= f_before + wsa.netplay.delay

    # Resume -> both advance cleanly again!
    wsa.netplay.pause(False)
    for _ in range(8):
        clock.advance(20)
        a.poll(wsa)
        b.poll(wsb)
        wsa.netplay.advance(0, clock())
        wsb.netplay.advance(0, clock())
    assert wsb.netplay.peer_paused is False
    assert wsa.netplay.frame > f_before and wsb.netplay.frame > f_before

    # Now host pauses AND vanishes (air goes deaf): peer_paused expires after
    # PEER_TTL_MS and GIVE_UP fires normally.
    wsa.netplay.pause(True)
    b.poll(wsb)
    assert wsb.netplay.peer_paused is True
    air.deaf = True
    clock.advance(moy_espnow.PEER_TTL_MS + 50)
    for _ in range(netplay.GIVE_UP + 5):
        clock.advance(20)
        wsb.netplay.advance(0, clock())
    assert wsb.netplay.peer_paused is False
    assert wsb.netplay.dead is True, "silence past TTL still gives up"


def test_back_to_lobby_returns_both_with_slots_intact_and_no_bye():
    returned = []
    ended = []
    air, clock, a, b = _pair(
        launch=lambda ws, title, path: True,
        on_lobby=lambda ws, title, why: returned.append((ws, title, why)),
        on_end=lambda ws, title, why: ended.append((ws, title, why)),
    )
    wsa, wsb = _Ws(), _Ws()
    _start_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    _run(a, b, wsa, wsb, 6)

    # Guest picks Back to Lobby -> host gets ACT_LOBBY, NO ACT_END, slots intact.
    b.lobby_back(wsb)
    a.poll(wsa)
    assert a.session is None and b.session is None
    assert ended == [], "BACK TO LOBBY never sends BYE"
    assert len(returned) == 1 and "Bo returned to lobby" in returned[0][2]
    assert a.lobby_info().has_guest is True and a.lobby_info().guest_ready is True
    assert b.lobby_info().joined is True and b.lobby_info().closed is False

    # Host can immediately start a fresh match from the same lobby!
    assert a.lobby_start(wsa) is True
    b.poll(wsb)
    assert wsa.netplay is not None and wsb.netplay is not None
    assert wsa.netplay.frame == 0 and wsb.netplay.frame == 0


def test_host_restart_match_restarts_both_from_frame_zero_in_same_lobby():
    launched = []
    air, clock, a, b = _pair(launch=lambda ws, title, path: launched.append(title) or True)
    wsa, wsb = _Ws(), _Ws()
    _start_lobby(a, b, clock, wsa, wsb, "Brick Siege")
    _run(a, b, wsa, wsb, 8)
    s0, f0 = wsa.netplay.session, wsa.netplay.frame
    assert f0 > 3
    launched[:] = []

    # Host restarts match inside the live lobby -> new session, frame 0, same lobby.
    assert a.lobby_start(wsa) is True
    assert wsa.netplay.session != s0 and wsa.netplay.frame == 0
    b.poll(wsb)
    assert wsb.netplay.session == wsa.netplay.session
    assert wsb.netplay.seed == wsa.netplay.seed
    assert wsb.netplay.frame == 0
    assert launched == ["Brick Siege"]
    _run(a, b, wsa, wsb, 6)
    assert wsa.netplay.frame == wsb.netplay.frame > 2
