# Map (grep -n a name to jump there):
#   PlayerRouter      input sources to player slots
#   NetService        the net.* seam
#   LoopbackNet       its host fake
#   mask_of           a held mask in the cart's button order
#   LockstepSession   the console's view of the kernel's session
#   Peer              a console the link can hear
#   Lobby             this console's current lobby state
#   EspNowNet         net.* over the link
#   EspNowLink        the radio's bring-up and the link's actions
#   EspNowLink.open_port  a process's port: its messages, apart from the game's
#   launch_cart       the guest's half: open the cart a host named
"""The unified, transport-neutral MULTIPLAYER layer (#65).

Two concerns, one cart-facing API, and the transport is a backend detail (exactly
the host==device backend split): a cart never knows HOW an extra player's input
arrives or HOW a shared-state message crosses to the other console.

  * Input routing -- `PlayerRouter` maps input SOURCES to player SLOTS. Slot 0 is
    the local console's existing controls (the real InputState); it behaves
    byte-for-byte as today. Extra slots (1..N) default to NONE until a transport
    registers one (a second USB gamepad #58, a phone over the web-view #41, or an
    ESP-NOW peer #7). This is architecture A ("shared-screen, many controllers") --
    no netcode, the device is the single source of truth. `btn(name, player)` /
    `players()` read it.

  * Shared state -- `NetService` is the `net.*` seam (architecture B, the "two
    consoles" fantasy). `net.send(data)` pushes a message; `on_net(fn)` registers
    the handler the Player drains each frame. `LoopbackNet` is the in-process fake
    transport for host testing (mirrors the sim's fake radio/audio): two endpoints
    are link()ed and send() delivers to the peer's inbox, so both sides of a
    two-console exchange run with zero hardware. The real ESP-NOW transport is a
    LoopbackNet-shaped backend swapped in on the device.

Both are injected like the other services (ws.wifi / ws.updater): the router is
attached to the InputState in console.build_console (every tier);
the net backend is set per board (a LoopbackNet on the host sim, None on the
device until the ESP-NOW radio lands). MicroPython-safe: plain classes, sets,
lists -- no host-only idioms, so this module stages to the device unchanged.
"""


class _Slot:
    """One extra player's input state (a transport feeds it). Its own held-set +
    press-edge, so btnp(name, player) reads a real 0->1 edge for that player. The
    local player (slot 0) is NOT a _Slot -- the router delegates slot 0 straight to
    the console's own InputState, so the single-player path is untouched."""

    def __init__(self, auto=True):
        self._held = set()
        self._prev = set()
        self._pressed = set()
        self.connected = True     # a transport clears this on disconnect
        # auto=False: the transport advances this slot's edges ITSELF, inside
        # its own per-frame step, and PlayerRouter.begin_frame must leave it
        # alone. A lockstep session needs that (netplay.LockstepSession._apply):
        # it writes held and derives the edge in the same breath, mid-tick,
        # where the router's begin_frame ran earlier in the loop and would
        # recompute `pressed` against a slot the session had not written yet.
        self.auto = auto

    def set_held(self, name, down):
        # Called by a transport backend as an extra controller's buttons change.
        if down:
            self._held.add(name)
        else:
            self._held.discard(name)

    def begin_frame(self):
        # Snapshot for edge detection; the router calls this once per frame for
        # every slot, aligned with the local InputState.begin_frame().
        self._pressed = self._held - self._prev
        self._prev = set(self._held)

    def set_mask(self, mask, names):
        """Held from `mask` (bit i is names[i]) and the press edge against
        the last call, in one step and in place: a lockstep tick sets both
        slots every tick, and two new sets a slot a tick were most of what a
        match's frame allocated."""
        held, prev, pressed = self._held, self._prev, self._pressed
        bit = 1
        for name in names:
            if mask & bit:
                if name in prev:
                    pressed.discard(name)
                else:
                    pressed.add(name)
                held.add(name)
                prev.add(name)
            else:
                held.discard(name)
                prev.discard(name)
                pressed.discard(name)
            bit <<= 1

    def held(self, name):
        return name in self._held

    def pressed(self, name):
        return name in self._pressed


class PlayerRouter:
    """Maps input sources to player slots behind `btn(name, player)` / `players()`.

    Slot 0 is the local console (the real InputState -- byte-for-byte as today).
    Slots 1..N are extra controllers a transport registers with add_player(); each
    is a _Slot the transport feeds. With no transport registered there is exactly
    one player and btn(name, p>0) is always False, so every existing single-player
    cart is unchanged (zero regression)."""

    def __init__(self, local):
        self._local = local          # the console's InputState (slot 0)
        self._slots = {}             # index (>=1) -> _Slot

    # -- the cart-facing reads (bound into make_api's btn/btnp/players) ------
    #
    # A registered slot wins at EVERY index, slot 0 included. Nothing registers
    # slot 0 in local play, so this is the old behaviour verbatim -- but a
    # lockstep match needs it (netplay.LockstepSession): the local kid is global
    # player 0 on one console and player 1 on the other, and the cart must
    # address the same character by the same index on both screens. Hardwiring
    # slot 0 to the local InputState would make that impossible to express.
    def held(self, name, player=0):
        s = self._slots.get(player)
        if s is not None:
            return s.held(name)
        if not player:
            # Slot 0 is the local console. With every source unassigned (the
            # universal case) that IS the union, byte-for-byte as before; once
            # a source carries a player of its own, slot 0 stops including it.
            return self._local.held(name, 0) if self._local_multi() \
                else self._local.held(name)
        return self._local.held(name, player) if self._local_multi() else False

    def pressed(self, name, player=0):
        s = self._slots.get(player)
        if s is not None:
            return s.pressed(name)
        if not player:
            return self._local.pressed(name, 0) if self._local_multi() \
                else self._local.pressed(name)
        return self._local.pressed(name, player) if self._local_multi() else False

    def _local_multi(self):
        """True once the local InputState has SOURCES assigned to more than one
        player -- a BLE keyboard given `src.player = 1` IS player 2, with no
        transport and no _Slot. False on a pre-source InputState (or a test
        stub), which is the old always-empty behaviour verbatim."""
        local = self._local
        # hasattr, not getattr: a bound method is an allocation every frame.
        return local.multi() if hasattr(local, "multi") else False

    def count(self):
        """The number of connected players: the DISTINCT slots anything is
        assigned to -- the local console's input sources (#26: every producer
        owns a source and carries a player) plus any extra slot a transport
        registered. A cart offers a 2P mode when this is >= 2."""
        if not self._slots and not self._local_multi():
            # THE UNIVERSAL CASE, and it must not allocate: a Lua cart asks this
            # every frame through the moycore snapshot, and the general path
            # below builds a tuple and a set to answer "one". moycore_glue's own
            # header records what a per-frame allocation on that path cost the
            # last time (~1ms on the S3, visible on glass as a Bench FLOOR gap).
            return 1
        ids = None
        srcp = getattr(self._local, "source_players", None)
        if srcp is not None:
            ids = set(srcp())
        if not self._slots:
            return len(ids) if ids else 1
        if ids is None:
            ids = set((0,))
        for i, s in self._slots.items():
            if s.connected:
                ids.add(i)
        return len(ids) or 1

    def button_masks(self, order, player):
        """(held, pressed) bitmasks for one player, in `order`.

        The bulk read the Lua tiers need: moycore takes the frame's buttons as
        an int snapshot, so asking name by name would put seven Python calls per
        player back on the path whose whole purpose is to have none. Resolves
        the same way the single reads do -- a registered slot wins at every
        index, then the local InputState's per-source players."""
        s = self._slots.get(player)
        if s is not None:
            h = p = 0
            held, pressed = s._held, s._pressed
            for i, name in enumerate(order):
                if name in held:
                    h |= 1 << i
                if name in pressed:
                    p |= 1 << i
            return h, p
        bm = getattr(self._local, "button_masks", None)
        if bm is None:
            return 0, 0
        if not player:
            return bm(order, 0) if self._local_multi() else bm(order)
        return bm(order, player) if self._local_multi() else (0, 0)

    # -- the transport-facing registration (a backend owns these) -----------
    def add_player(self, index, auto=True):
        """Register (or re-connect) player `index` and return its _Slot for the
        transport to feed. Idempotent.

        `index` may be 0: a lockstep session owns BOTH global slots, because
        which of them is the local kid differs per console. `auto=False` says
        the transport advances this slot's press edges itself -- see _Slot."""
        index = int(index)
        s = self._slots.get(index)
        if s is None:
            s = _Slot(auto)
            self._slots[index] = s
        else:
            s.auto = auto
        s.connected = True
        return s

    def remove_player(self, index):
        """Drop an extra player (a controller unplugged / a peer left)."""
        self._slots.pop(int(index), None)

    def begin_frame(self):
        """Advance every AUTO slot's press-edge for this frame. Called next to
        the local InputState.begin_frame(). The truthiness guard matters on
        MicroPython: dict.values() allocates a view + iterator PER CALL, which
        on the single-player path was per-frame churn for an empty loop.

        A non-auto slot is skipped: its transport advances it mid-tick, at the
        moment it writes held, which is the only order that keeps a lockstep
        frame's held and pressed describing the same frame."""
        if self._slots:
            for s in self._slots.values():
                if s.auto:
                    s.begin_frame()


class NetService:
    """The transport-neutral `net.*` message seam (architecture B shared state).

    The cart-facing surface is send() + on_message() (bound as `on_net`) + the
    pump() the Player drains each frame; a real transport subclasses and overrides
    send() (frame a ~250-byte ESP-NOW packet) and calls deliver() on each inbound
    frame. The verbs are send / on_message / receive, the shape a cart written
    against a radio API expects, so such a cart ports cleanly."""

    def __init__(self):
        self._inbox = []
        self._handler = None

    def send(self, data):
        # Transport-specific: the base drops (no peer). LoopbackNet / ESP-NOW override.
        pass

    def on_message(self, fn):
        """Register the handler called with each inbound message (decorator-friendly:
        returns fn). Bound into the cart namespace as `on_net`."""
        self._handler = fn
        return fn

    def deliver(self, msg):
        """A transport queues an inbound message here; pump() dispatches it to the
        cart's handler on the next frame (never mid-transport, so the cart's state
        only changes at a known point)."""
        self._inbox.append(msg)

    def pump(self):
        """Dispatch every queued inbound message to the registered handler. Called
        once per frame by the Player (before the cart's _update), so incoming state
        is applied before the cart's logic runs -- the lockstep-friendly order."""
        inbox = self._inbox
        if not inbox:
            return
        self._inbox = []
        h = self._handler
        if h is None:
            return
        for m in inbox:
            h(m)

    def reset(self):
        """Drop the handler + any queued messages -- called at each cart (re)start so
        a fresh run never inherits the previous run's handler or stale packets."""
        self._inbox = []
        self._handler = None

    def peers(self):
        """How many peers this endpoint can reach (0 = solo, no second console)."""
        return 0


class LoopbackNet(NetService):
    """In-process fake transport for host testing (the sim's fake radio, for net).

    Two endpoints are link()ed; send() delivers straight to the peer's inbox, so a
    host test drives both sides of a two-console exchange with no hardware. Unlinked
    (a solo desktop sim -- no second console), send() drops, so a "multiplayer" cart
    still runs, just with nobody on the other end."""

    def __init__(self):
        NetService.__init__(self)
        self._peer = None

    def link(self, other):
        """Wire two endpoints together (both directions)."""
        self._peer = other
        other._peer = self

    def send(self, data):
        if self._peer is not None:
            self._peer.deliver(data)

    def peers(self):
        return 1 if self._peer is not None else 0


# -- two consoles: the kernel's link and its lockstep session ------------------
#
# The protocol and the session are C (native/moy_play/moy_match.h, which has
# the rules and the measurements behind them): beacons, the same-cart
# handshake, the input exchange, the stall. What is here is the console's view
# of them: the link's bring-up over the radio (the measured recipe below), the
# session's player slots in this router, a Python cart's random stream, a
# cart's net.* messages as JSON, and the actions the link leaves for the
# console (open the cart a host named, re-run it from frame zero).

# json is imported ONCE, here, and never inside a function: on a board it is
# an extensible built-in, which MicroPython never enters in sys.modules, so
# every `import json` searches sys.path on the filesystem first -- and
# net.pump() runs every frame of a multiplayer cart (#66 has the cost).
import json

import moy_play as _mp

PROTO = 6
PROTO_OLD = 4           # the oldest whose beacon is listed, as needing an update
PORT_PROTO = 3          # what a port frame says (moy_match.h, THE PORT WIRE)
T_BEACON, T_JOIN, T_START, T_INPUT, T_MSG, T_BYE, T_PORT, T_BEAM = 1, 2, 3, 4, 5, 6, 7, 8
T_LOBBY, T_INVITE = 9, 10
LOBBY_ROSTER, LOBBY_FULL, LOBBY_READY, LOBBY_LEAVE, LOBBY_CLOSE, LOBBY_BACK = 1, 2, 3, 4, 5, 6
LOBBY_NONE, LOBBY_HOST, LOBBY_GUEST = 0, 1, 2
ACT_NONE, ACT_LAUNCH, ACT_LOBBY, ACT_END = 0, 1, 2, 3
BYE_LEFT, BYE_NO_START = 0, 1          # moy_match.h's MOY_MATCH_BYE_*: what a BYE says
# A process's port (moy_match.h, PORTS): the sender rule it opens with, and
# what the port calls answer where they fail.
FROM_ANY, FROM_MATCH = 0, 1
PORT_BAD, PORT_FULL, PORT_BUSY, PORT_ABSENT, PORT_DOWN, PORT_AGAIN = -1, -2, -3, -4, -5, -6
# The ports' send budget (moy_match.h, THE SEND BUDGET): frames/s and burst.
PORT_RATE, PORT_BURST = 10, 4
PORTS_RATE, PORTS_BURST = 30, 8
LIVE_RATE, LIVE_BURST = 10, 1
PORT_MSG_MAX = 240                      # MOY_MATCH_MSG_MAX
TICK_HZ = 30
TICK_FAST = 60
LOCK_MS = 16                            # moy_match.h's MOY_MATCH_LOCK_MS
DELAY = 1
DELAY_MAX = 2
ESCALATE_TICKS = 90
ESCALATE_AT = 12
REDUNDANCY = 4
MAX_SPAN = 24
GIVE_UP = 300

BROADCAST = b"\xff\xff\xff\xff\xff\xff"
BEACON_MS = 400
PEER_TTL_MS = 2000
START_TRIES = 12
# The radio's recipe (T-Deck <-> Guition): rxbuf BEFORE active()
# (a live change desyncs the ring for good); not the default 526 (64 of 200
# messages arrived at the default while every send said True), and room for a
# bound beam's whole window between two polls (MOY_MATCH_BEAM_DRAIN); then
# the PHY rate, after active() (an activation resets it to 1M; `phy`). The
# station's power save is none on every board and is the idle ladder's to
# rest (native/moy_net/moy_net.h), never the link's.
RXBUF = 163840
# The PHY rates (moy_net's names): a match's frames leave at 24M, a beam's at
# 12M (docs/netplay_v1.md §4).
MATCH_RATE = "RATE_24M"
BEAM_RATE = "RATE_12M"
DRAIN_MAX = 24


def mask_of(state, buttons, player=None):
    """An input's held buttons as one mask, in `buttons` order (a cart's
    order, cart_api.cart_buttons: a name of "" holds no bit). `held`, not
    `pressed`: both consoles derive edges from consecutive held masks."""
    m = 0
    bit = 1
    for name in buttons:                # enumerate allocates a tuple a button
        if state.held(name, player):
            m |= bit
        bit <<= 1
    return m


def _ticks():
    """The link's clock: the kernel's (moy_chrome.h, THE CLOCK), the one its
    loop polls the kernel's link on, so the stamps the console hands the
    link and the loop's are one clock. A VM's ticks_ms wraps every 2^30 ms
    and the kernel's every 2^32: they part once a board has been up 12.4
    days. It is a uint32 of ms, so a span on it is `_since`."""
    return _mp.kernel_ms


def _since(now, then):
    """The ms from `then` to `now` on the link's clock, across its wrap."""
    return (now - then) & 0xFFFFFFFF


def cart_config(cart):
    """The tuning `cart` (a shelf entry) keeps in its folder's config.json,
    None when it has none or it does not read."""
    path = (cart or {}).get("path")
    if not path:
        return None
    try:
        with open(path + "/config.json") as f:
            cfg = json.load(f)
        return cfg if isinstance(cfg, dict) and cfg else None
    except (OSError, ValueError):
        return None


def _same_cart(a, b):
    """Whether two cart dicts are one cart: one folder, else one id."""
    if not a or not b:
        return False
    pa, pb = a.get("path"), b.get("path")
    if pa and pb:
        return pa == pb
    return bool(a.get("id")) and a.get("id") == b.get("id")


def _decode_config(text):
    if not text:
        return None
    try:
        cfg = json.loads(text)
        return cfg if isinstance(cfg, dict) and cfg else None
    except Exception:  # noqa: BLE001
        return None


class _SendIo:
    """A lone session's transport: every packet to `send(payload)`."""

    def __init__(self, send):
        self._send = send

    def send(self, mac, payload):
        self._send(payload)
        return True

    def recv(self):
        return None

    def add_peer(self, mac):
        pass


def _plain(v, depth, kinds=()):
    if v is None or isinstance(v, (bool, int, float, str)):
        return repr(v)
    if depth > 0 and isinstance(v, (list, tuple)):
        return "[" + ",".join(_plain(x, depth - 1, kinds) or "?" for x in v) + "]"
    if depth > 0 and isinstance(v, dict):
        ks = [k for k in v if isinstance(k, (int, str))]
        ks.sort(key=repr)
        return "{" + ",".join("%r:%s" % (k, _plain(v[k], depth - 1, kinds) or "?")
                              for k in ks) + "}"
    if depth > 0 and type(v) in kinds:
        # A cart's own object is the container of its fields.
        return _plain(v.__dict__, depth, kinds)
    return None


def world_text(ns, api=()):
    """A Python cart's world as text, for the desync check's world digest:
    every global that is data (names with a leading underscore are the
    console's), three containers deep, an object of a class the cart wrote
    counting as the container of its fields. `api` names what the console
    put in the namespace before the cart ran: its classes are not the cart's,
    and nor are its objects and functions."""
    kinds = tuple(v for k, v in ns.items() if isinstance(v, type) and k not in api)
    out = []
    for k in sorted(ns):
        if k[:1] == "_":
            continue
        t = _plain(ns[k], 3, kinds)
        if t is not None:
            out.append(k + "=" + t)
    return "\n".join(out)


class LockstepSession:
    """One two-console match as the console sees it: the C session
    (moy_lockstep_*) and its two global players' slots in `router`, both
    driven here -- slot 0 included, because the local kid is global player 0
    on one console and 1 on the other, and a cart must address the same tank
    by the same index on both screens.

    Built alone (`send` is the transport) by the tests and a host's loopback;
    a link builds its own over its instance (`_m`)."""

    SLEW_TARGET_MS = 12
    SLEW_BAND_MS = 4

    def __init__(self, index, seed, send, buttons, router,
                 tick_hz=TICK_HZ, delay=DELAY, redundancy=REDUNDANCY,
                 session=0, config=None, _m=None):
        if _m is None:
            _m = _mp.Match(_SendIo(send), "", "", 0)
            _m.start(b"\x00" * 6)
            cfg = None
            if config:
                cfg = json.dumps(config)
            _m.begin(index, seed, session, cfg)
            _m.rate(tick_hz)
            _m.delay = delay
            _m.redundancy = redundancy
        self._m = _m
        self._buttons = buttons
        self.index = int(_m.index)
        self.peer = 1 - self.index
        self.seed = int(_m.seed)
        self.session = int(_m.session)
        self.config = _decode_config(_m.config)
        self._router = router
        self.world = None               # the cart's world as text, for the check
        self._lock_was = None           # lock()'s window: (ms, its counters)
        self.local = self.remote = None
        if router is not None:
            # Both slots are the session's and NOT auto-advanced: their edges
            # move inside advance(), where held is written.
            self.local = router.add_player(self.index, auto=False)
            self.remote = router.add_player(self.peer, auto=False)
        # Construction is the one moment both consoles agree on: the cart is
        # (re)started right after, so a Python cart's _init draws alike.
        import random
        random.seed(self.seed)

    def __getattr__(self, name):
        if name in ("frame", "delay", "redundancy", "stalls", "stall_ticks",
                    "waiting", "dead", "packets_in", "packets_out",
                    "last_peer_frame", "peer_need", "tick_ms", "delay_max", "raises",
                    "lowers", "peer_margin", "step_from", "tick_hz", "desync",
                    "desync_kind", "checks", "late_ms", "stall_ms", "slew_ms",
                    "local_paused", "peer_paused", "lobby_id", "frame_seed",
                    "held"):
            # self._m, never self.__dict__: on a board __dict__ is a copy
            # of the instance's attributes, made at every read.
            return getattr(self._m, name)
        if name in ("_next_ms", "_m_ema", "_last_sent", "_tps_ms"):
            return getattr(self._m, name[1:])
        raise AttributeError(name)

    def __setattr__(self, name, value):
        if name in ("delay", "redundancy", "frame", "_next_ms", "_m_ema"):
            setattr(self._m, name.lstrip("_"), value)
        else:
            object.__setattr__(self, name, value)

    @property
    def _arr_f(self):
        return self._m._m.s.arr_f          # host only: the tests' white box

    @property
    def _arr_t(self):
        return self._m._m.s.arr_t

    def pending(self, now_ms):
        return self._m.pending(now_ms)

    def due(self, now_ms):
        return self._m.due(now_ms)

    def gate(self, now_ms, due):
        """May this pass send (moy_lockstep_gate): a due tick and a stalled
        one whose input arrived always, another retry or a resend at most
        every LOCK_MS."""
        return self._m.gate(now_ms, due)

    @property
    def dt(self):
        """The next tick's dt (frame `frame`'s)."""
        return 1.0 / self._m.hz_at(self._m.frame)

    def dt_at(self, f):
        """Frame `f`'s dt: 1/its tick, which a step down moves at a frame
        both consoles agree on."""
        return 1.0 / self._m.hz_at(f)

    def ms(self, f):
        """The match's clock after `f` ticks, in ms (time() in a match)."""
        return self._m.ms(f)

    def advance(self, held_mask, now_ms=None):
        """One lockstep frame: True simulate (both slots now hold this frame's
        buttons and the random stream starts from the frame's seed), False
        STALL. Never blocks, never guesses."""
        m = self._m
        w = self.world
        if w is not None and m.world_due():
            m.world(w())
        if m.advance(held_mask, now_ms) != 1:
            return False
        held = self._m.held
        self._apply(self.local, held[self.index])
        self._apply(self.remote, held[self.peer])
        import random
        random.seed(self._m.frame_seed)
        return True

    def told(self, ticks, digest):
        """The game's own digest of its world after `ticks` of the match's
        (`moybyte.match_digest`, moy_lockstep_told)."""
        m = self._m
        return bool(m.live and m.session == self.session and m.told(ticks, digest))

    def hold(self):
        """A tick this console's game has not taken its last by: a STALL,
        counted as a missing input's (moy_lockstep_hold)."""
        self._m.hold()

    def _apply(self, slot, mask):
        if slot is not None:
            slot.set_mask(mask, self._buttons)

    def _frame_seed(self, f):
        return _mp.seed_of(self.seed, f)

    def _expand(self, f16):
        return self._m.expand(f16)

    def resend(self):
        self._m.resend()

    def pause(self, on):
        self._m.pause(bool(on))

    def on_packet(self, data, now_ms=None):
        return self._m.packet(data, now_ms)

    def tps(self, now_ms):
        """Ticks per second since the last call: the PERF line's net=. ONE
        reader -- it consumes its window."""
        return self._m.tps(now_ms)

    def lock(self, now_ms):
        """Where the tick rate went since the last call, the PERF line's
        lock=: (late, stall, slew, delay, margin). The first three are ms of
        the tick schedule given up per second -- this console's own frames
        running a whole tick long (a collection, a heavy frame), its waits
        on the peer's input, and the guest's phase moved later -- so their
        sum over the tick's ms is the ticks a second the match lost. Then
        the input delay in ms, and the ms before it needed them that the
        peer's inputs landed (None before any). ONE reader -- it consumes
        its window."""
        m = self._m
        now = (m.late_ms, m.stall_ms, m.slew_ms)
        was = self._lock_was
        self._lock_was = (now_ms, now)
        hz = m.tick_hz or TICK_HZ
        e = m.m_ema
        tail = (m.delay * 1000 // hz, None if e is None else int(e + 0.5))
        if was is None:
            return (None, None, None) + tail
        ms = (now_ms - was[0]) & 0x3FFFFFFF
        if ms <= 0:
            return (None, None, None) + tail
        return tuple((now[i] - was[1][i]) * 1000 // ms for i in range(3)) + tail

    def release(self):
        """Give the console its one local player back: the session's two
        slots go from the router. A slot outliving its session is a frozen
        pad that wins at its index, the local kid's included."""
        for i in (self.index, self.peer):
            try:
                if self._router is not None:
                    self._router.remove_player(i)
            except Exception:  # noqa: BLE001 -- teardown must never raise
                pass
        self._router = None

    def close(self):
        self.release()
        if self._m.live and self._m.session == self.session:
            self._m.close()


class Peer:
    """Another console the link can hear, as its row stands."""

    def __init__(self, row):
        (self.mac, self.name, self.board, self.cart, self.state, self.seen,
         self.cart_id, self.cart_version, self.lobby_id, self.cart_size,
         self.have, self.want, self.proto, self.rssi, self.ch) = row


class Lobby:
    """This console's current lobby state (moy_lobby_t)."""

    def __init__(self, row):
        (self.role, self.id, self.host_mac, self.guest_mac,
         self.has_guest, self.guest_ready, self.joined, self.closed,
         self.full, self.host_name, self.guest_name, self.note,
         self.cart_id, self.cart_version, self.host_ch,
         self.file, self.file_size, self.file_hash, self.file_has, self.file_want,
         self.file_module) = row


class EspNowNet(NetService):
    """A cart's `net.*` over the link: net.send is one broadcast frame of
    JSON; an inbound message is pumped to on_net before the cart's _update.
    An oversized message is DROPPED with a line, never truncated."""

    MAX = 240

    def __init__(self, link):
        NetService.__init__(self)
        self._link = link

    def send(self, data):
        try:
            body = json.dumps(data).encode()
        except Exception as exc:  # noqa: BLE001 -- a cart must not crash on send
            print("Moybyte net.send: cannot encode:", exc)
            return False
        if len(body) > self.MAX:
            print("Moybyte net.send: message too big (%d > %d bytes), dropped"
                  % (len(body), self.MAX))
            return False
        m = self._link._m
        return m is not None and m.send_msg(body) == 0

    def pump(self):
        m = self._link._m
        if m is not None:
            while True:
                b = m.take_msg()
                if b is None:
                    break
                try:
                    self.deliver(json.loads(bytes(b).decode()))
                except Exception as exc:  # noqa: BLE001 -- not ours to crash on
                    print("Moybyte net recv:", exc)
        NetService.pump(self)

    def peers(self):
        return len(self._link.peers)


class _RadioIo:
    """An injected radio (the host's tests) as the C link's transport."""

    def __init__(self, link):
        self._link = link

    def send(self, mac, payload):
        return self._link.radio.send(mac, payload, False) is not False

    def recv(self):
        mac, msg = self._link.radio.irecv(0)
        return None if msg is None else (bytes(mac), bytes(msg))

    def add_peer(self, mac):
        self._link.radio.add_peer(mac)

    def recover(self):
        return self._link._cycle_radio()

    def channel(self, set_to):
        """The station's channel (moy_match.h's io `channel`), negated while
        it is associated; `set_to` > 0 moves a free one there."""
        w = self._link.wlan
        pinned = bool(w.isconnected())
        if set_to > 0 and not pinned:
            w.config(channel=set_to)
        ch = int(w.config("channel") or 0)
        return -ch if pinned else ch

    def last_rssi(self):
        fn = getattr(self._link.radio, "last_rssi", None)
        if fn is None:
            return None
        return fn() if callable(fn) else fn


def _ble():
    """The BLE stack's handle, None on a tier without one (the browser's)."""
    import moy_input
    ble = getattr(moy_input, "ble", None)
    return ble() if ble is not None else None


class EspNowLink:
    """The console's half of the radio link: the radio's bring-up and
    teardown, the session's slots and the actions the C link leaves.

    Three kinds of holder keep the radio up: the game in front (`start` and
    `stop`, the Player's, around a run with the "multiplayer" permission),
    a process's open port (`open_port` and `close_port`, its `net`
    handle's: runtime/system/dev_handles.py) and a beam (`beam_send`,
    `beam_send_file`, `beam_receive`: runtime/run/link_beam.py). The radio stops when the last
    of them lets go; a game's stop with a port open ends the match and
    leaves the radio up, its beacon at the launcher's. A game's start ends
    a beam.

    `radio`, `wlan` and `launch(ws, title) -> bool` are injectable; left None
    on a board, the radio is the kernel's (`moy_net.Link`'s ring) and the link
    the kernel's instance, which the loop's tail polls with no crossing."""

    def __init__(self, board="", name="", ticks_ms=None, radio=None, wlan=None,
                 launch=None, on_lobby=None, on_end=None):
        self.board = board
        self.name = name or board
        self.radio = radio
        self.wlan = wlan
        self.mac = b""
        self.error = None
        self.net = EspNowNet(self)
        self._m = None
        self._view = None
        self._rate = None
        self._launch = launch
        self._on_lobby = on_lobby
        self._on_end = on_end
        self._ticks_ms = ticks_ms if ticks_ms is not None else _ticks()
        self._host_cart = None          # the shelf's entry of the cart this console hosts

    # -- the C instance's state --
    @property
    def active(self):
        return self._m is not None and bool(self._m.active)

    @property
    def state(self):
        return 0 if self._m is None else self._m.state

    @property
    def cart(self):
        return "" if self._m is None else self._m.cart

    @state.setter
    def state(self, v):
        if self._m is not None:
            self._m.state = v

    @cart.setter
    def cart(self, v):
        if self._m is not None:
            self._m.cart = v

    @property
    def peers(self):
        """{mac: Peer} of the consoles this link can hear (the kernel's table)."""
        out = {}
        if self._m is not None:
            for r in self._m.peers():
                out[r[0]] = Peer(r)
        return out

    @property
    def session(self):
        m = self._m
        if m is None or not m.live:
            # The match ended in C (a give-up, a BYE, an unanswered START):
            # its view's player slots go with it, before the solo re-run.
            if self._view is not None:
                self._view.release()
            self._view = None
            return None
        v = self._view
        if v is None or v.session != m.session or v.index != m.index:
            if v is not None:
                v.release()
            v = self._view = LockstepSession(
                m.index, m.seed, None, _cart_buttons(), self._router, _m=m)
        return v

    _router = None

    def __getattr__(self, name):
        if name in ("rx", "tx", "drops", "recovers"):
            m = self.__dict__.get("_m")
            return 0 if m is None else getattr(m, name)
        raise AttributeError(name)

    _game = False                       # the game in front holds the radio
    _beaming = False                    # ...and a beam (link_beam.Beam)
    _beam = None
    _ble_paused = False                 # idle BLE paused to free internal SRAM for Wi-Fi
    _rate_match = None                  # the PHY rates the radio offers: a match's
    _rate_beam = None                   # ...and a beam's (`phy`)

    # -- lifecycle --
    def start(self):
        """The game's radio up with the measured recipe. Idempotent; a board
        with no ESP-NOW degrades to an inactive link, never a crash. A beam
        under way ends: a game outranks it."""
        self._game = True
        if self._beaming and self._m is not None:
            self._m.beam_end()
        up = self._up()
        self.phy(False)
        return up

    def phy(self, beam):
        """The PHY rate every frame leaves at: the match's MATCH_RATE or a
        beam's BEAM_RATE. At 54M a frame's delivery depends on its bytes
        and its pair of boards: from a Guition S3 some full frames never
        arrive however often they are sent, and a T-Deck's match frames
        reached a CoreS3 less often than at 24M (docs/netplay_v1.md §4)."""
        rate = self._rate_beam if beam else self._rate_match
        if rate is None or rate == self._rate:
            return
        self._rate = rate
        if self.active and self.radio is not None:
            try:
                self.radio.config(rate=rate)
            except Exception as exc:  # noqa: BLE001
                print("Moybyte espnow rate:", exc)

    def _pause_idle_ble(self):
        """If NimBLE is running with no connected device, stop it to reclaim
        ~50 KB of internal SRAM for Wi-Fi / ESP-NOW on S3 boards (CoreS3)."""
        if self._ble_paused:
            return False
        try:
            ble = _ble()
            if ble is None:
                return False
            st = ble.status()[0]
            if st in ("connected", "off", "disabled"):
                return False
            if ble.stop():
                self._ble_paused = True
                return True
        except Exception:  # noqa: BLE001
            pass
        return False

    def _resume_idle_ble(self):
        if not self._ble_paused:
            return
        self._ble_paused = False
        try:
            ble = _ble()
            if ble is not None:
                ble.start()
        except Exception:  # noqa: BLE001
            pass

    def _up(self):
        if self.active:
            return True
        for attempt in range(2):
            try:
                if self.wlan is None:
                    from device_wifi import kernel_wlan
                    self.wlan = kernel_wlan()
                # Every start: the radio lease stops the interface between matches.
                self.wlan.active(True)
                self.mac = self.wlan.config("mac")
                kernel = self.radio is None
                if kernel:
                    import moy_net
                    self.radio = moy_net.Link()
                    self._rate_match = getattr(moy_net, MATCH_RATE, None)
                    self._rate_beam = getattr(moy_net, BEAM_RATE, None)
                if self._rate is None or self._game:
                    self._rate = self._rate_match
                try:
                    self.radio.config(rxbuf=RXBUF)      # BEFORE active(), never after
                except Exception as exc:  # noqa: BLE001
                    print("Moybyte espnow rxbuf:", exc)
                self.radio.active(True)
                if self._rate is not None:
                    try:
                        self.radio.config(rate=self._rate)
                    except Exception as exc:  # noqa: BLE001
                        print("Moybyte espnow rate:", exc)
                if self._m is None:
                    import random
                    ent = random.getrandbits(30) | 1
                    if kernel:
                        self._m = _mp.Match(None, self.name, self.board, ent)
                    else:
                        self._m = _mp.Match(_RadioIo(self), self.name, self.board, ent)
                self._m.start(self.mac)
                self.error = None
                break
            except Exception as exc:  # noqa: BLE001 -- no radio -> no link, not a dead console
                self.error = str(exc)
                if attempt == 0 and self._pause_idle_ble():
                    continue
                print("Moybyte espnow unavailable:", exc)
                break
        return self.active

    def _cycle_radio(self):
        """The recover: an active cycle with the recipe re-applied (the
        cycle resets the PHY rate to the 1M default)."""
        try:
            self.radio.active(False)
            self.radio.config(rxbuf=RXBUF)
            self.radio.active(True)
            self.radio.add_peer(BROADCAST)
            if self._rate is not None:
                self.radio.config(rate=self._rate)
            return True
        except Exception as exc:  # noqa: BLE001
            print("Moybyte espnow recover failed:", exc)
            return False

    def stop(self, ws=None):
        """The game's radio let go: the lobby and match end, and the radio
        stops unless a process's port or a beam holds it."""
        self._game = False
        if self._m is not None:
            self._m.lobby_leave()
        self.end_match(ws)
        if self._m is not None:
            # The beacon names no cart once its run stops: a radio a beam or
            # a port brings up later must not invite a peer to the last game.
            self._m.announce("", 0)
            if self._m.ports_open() or self._beaming:
                self._m.action()        # the stopped run's request, as stop() drops it
                return
        self._down()

    def _down(self):
        if self.radio is not None:
            try:
                self.radio.active(False)
            except Exception:  # noqa: BLE001
                pass
        if self._m is not None:
            self._m.stop()
        self._channel_said = ()
        self._resume_idle_ble()

    def broadcast(self, payload):
        return self.active and self._m.broadcast(payload)

    # -- a process's ports --
    def open_port(self, port, frm=FROM_ANY):
        """Port `port` (1..65535) opened, the radio brought up for it: 0, or
        PORT_BAD, PORT_FULL (every slot taken), PORT_BUSY (open already),
        PORT_DOWN (no radio)."""
        if not 0 < port <= 0xFFFF:
            return PORT_BAD
        if not self._up():
            return PORT_DOWN
        return self._m.port_open(port, frm)

    def close_port(self, port):
        """Port `port` closed, what waits on it dropped; the last port's close
        stops the radio when no game holds it."""
        if self._m is None:
            return PORT_ABSENT
        rc = self._m.port_close(port)
        if not self._game and not self._beaming and not self._m.ports_open():
            self._down()
        return rc

    def port_send(self, port, body):
        """One broadcast message on open `port`: 0, PORT_BAD (more than
        PORT_MSG_MAX bytes), PORT_ABSENT (not open), PORT_DOWN, or PORT_AGAIN
        (past the send budget: nothing sent)."""
        if self._m is None:
            return PORT_DOWN
        return self._m.port_send(port, body, self._ticks_ms())

    def port_gather(self, port, on):
        """Whether open `port`'s game still takes players (moy_match.h, THE
        GATHER): only then does the console glance for a console held on
        another channel. 0, or PORT_ABSENT."""
        return PORT_ABSENT if self._m is None else self._m.port_gather(port, on)

    def port_take(self, port, cap=PORT_MSG_MAX):
        """(sender's MAC, bytes) of the oldest message on `port`, None with
        none, PORT_FULL where it is longer than `cap` (it waits on), or
        PORT_ABSENT."""
        return PORT_ABSENT if self._m is None else self._m.port_take(port, cap)

    def port_drops(self, port):
        return -1 if self._m is None else self._m.port_drops(port)

    def port_sent(self, port):
        return -1 if self._m is None else self._m.port_sent(port)

    def port_refused(self, port):
        return -1 if self._m is None else self._m.port_refused(port)

    def port_waiting(self, port):
        return -1 if self._m is None else self._m.port_waiting(port)

    def ports_open(self):
        return 0 if self._m is None else self._m.ports_open()

    # -- the lobby's file (runtime/run/link_file.py) --
    _file = None

    def lobby_file(self):
        f = self._file
        if f is None:
            from link_file import LobbyFile
            f = self._file = LobbyFile(self)
        return f

    # -- beaming a file (runtime/run/link_beam.py) --
    def beamer(self):
        b = self._beam
        if b is None:
            from link_beam import Beam
            b = self._beam = Beam(self)
        return b

    def usable(self):
        """Whether the radio can carry a beam: False once a bring-up failed
        (a board with no ESP-NOW, the Guition P4's C6 without its shim:
        docs/netplay_v1.md §5), which no wait would change."""
        return self.error is None

    def beam_send(self, ws, cart):
        """Offer `cart` to a console nearby that is receiving."""
        return self.beamer().send(ws, cart)

    def beam_send_file(self, ws, path):
        """Offer the person's file at `path` to a console nearby."""
        return self.beamer().send_file(ws, path)

    def beam_receive(self, ws):
        """Open the receive state."""
        return self.beamer().receive(ws)

    def beam_stop(self, ws):
        """End the beam under way, the other console told."""
        if self._beam is not None:
            self._beam.stop(ws)

    def beam_role(self):
        """link_beam.SEND or RECEIVE while a beam is under way, else None."""
        return None if self._beam is None else self._beam.role()

    # -- the frame --
    def drain_input(self, budget=DRAIN_MAX):
        """Input-priority drain, safe mid-frame: inputs to the session, every
        other frame parked for the tail (a START or a BYE must not land
        inside the Player's frame)."""
        if not self.active:
            return 0
        return self._m.drain(self._ticks_ms(), budget)

    def poll(self, ws=None):
        """The tail's drain and beacon, then the console's half."""
        if not self.active:
            return 0
        n = self._m.poll(self._ticks_ms())
        self.sync(ws)
        return n

    def sync(self, ws):
        """The console's half of what the C link did: the session it formed
        or ended reaches `ws.netplay` FIRST (the run about to start adopts
        it), then the cart the link asked for is opened."""
        m = self._m
        if m is None or ws is None:
            return
        if getattr(ws, "input", None) is not None:
            self._router = getattr(ws.input, "players", None)
        if self._beam is not None:
            self._beam.tend(ws)
        if m.lobby_role and self.session is None:
            self.lobby_file().tend(ws, self.lobby_info())
        elif self._file is not None and self._file.checked is not None and not m.lobby_role:
            self._file.tend(ws, None)
        self._say_channel(ws)
        s = self.session
        if s is not None:
            if ws.netplay is not s:
                ws.netplay = s
                self._peer_paused_said = False
            if s.desync >= 0 and self._said != (s.session, s.desync):
                self._said = (s.session, s.desync)
                self._say_desync(ws)
            pp = bool(s.peer_paused)
            if pp != self._peer_paused_said:
                self._peer_paused_said = pp
                if pp:
                    lob = self.lobby_info()
                    who = ""
                    if lob is not None:
                        who = lob.guest_name if lob.role == LOBBY_HOST else lob.host_name
                    self._say_note(ws, "%s paused" % (who or "Peer"))
        elif ws.netplay is not None and isinstance(ws.netplay, LockstepSession) \
                and ws.netplay._m is m:
            self._peer_paused_said = False
            ws.netplay = None
            pl = getattr(getattr(ws, "run", None), "player", None)
            if pl is not None and getattr(pl, "netplay", None) is not None \
                    and getattr(pl.netplay, "_m", None) is m:
                pl.netplay = None
        act = m.action()
        if act is None:
            return
        kind, title, why, file_hash = act
        if kind == ACT_LAUNCH:
            ok = False
            # A lobby's file (link_file.py): the copy of the bytes START names,
            # None for a cart opened with none, False where this console has none.
            path = self.lobby_file().launch_path(file_hash)
            if self._launch is not None and path is not False:
                try:
                    ok = self._launch(ws, title, path)
                except Exception as exc:  # noqa: BLE001
                    print("Moybyte link launch failed:", exc)
            pl = getattr(getattr(ws, "run", None), "player", None)
            if not ok and m.live:
                print("Moybyte link: no cart named %r here" % title if path is not False
                      else "Moybyte link: not the host's file for %r" % title)
                self.end_match(ws)
            elif m.live and getattr(pl, "cart_error", None) is not None:
                # The cart opened onto its panel (no memory for it, a load
                # that raised): nothing here ticks the match, so this
                # console leaves it, and the peer's End card says why.
                print("Moybyte link: %r did not start here" % title)
                self.end_match(ws, BYE_NO_START)
                if getattr(getattr(pl, "netplay", None), "_m", None) is m:
                    pl.netplay = None
            elif ok and why:
                self._say_note(ws, why)
        elif kind == ACT_LOBBY:
            if self._on_lobby is not None:
                try:
                    self._on_lobby(ws, title, why)
                except Exception as exc:  # noqa: BLE001
                    print("Moybyte link lobby return failed:", exc)
        elif kind == ACT_END:
            if self._on_end is not None:
                try:
                    self._on_end(ws, title, why)
                except Exception as exc:  # noqa: BLE001
                    print("Moybyte link end card failed:", exc)

    _said = None
    _peer_paused_said = False
    _channel_at = None
    _channel_said = ()

    def _say_channel(self, ws):
        """THE GATHER's word (moy_match.h), looked at once a second: a
        console held on another network's channel, or this console held on its
        own with nobody heard, said once a radio's run."""
        now = self._ticks_ms()
        if self._channel_at is not None and _since(now, self._channel_at) < 1000:
            return
        self._channel_at = now
        note = self._m.channel_note(now)
        if note is None or note in self._channel_said:
            return
        self._channel_said = self._channel_said + (note,)
        kind, name, ch = note
        notice = getattr(getattr(ws, "notices", None), "notice", None)
        if notice is None:
            return
        if kind == 1:
            title, line = ("%s is on another Wi-Fi network's channel" % name,
                           "Its network holds it on channel %d" % ch)
        else:
            title, line = ("Wi-Fi holds this console on channel %d" % ch,
                           "Consoles held on other channels are not heard")
        try:
            notice(title, line, "link")
        except Exception:  # noqa: BLE001 -- a notice must never kill a frame
            pass

    def _say_note(self, ws, text):
        notice = getattr(getattr(ws, "notices", None), "notice", None)
        if notice is None or not text:
            return
        try:
            notice(text, "", "link")
        except Exception:  # noqa: BLE001
            pass

    def _say_desync(self, ws):
        """The match's desync on the screen: two worlds that disagree are
        said, never left to paint two plausible games."""
        notice = getattr(getattr(ws, "notices", None), "notice", None)
        if notice is None:
            return
        try:
            import ui_draw as _ud
            notice(_ud.s("notice.out_of_sync"), _ud.s("notice.out_of_sync_why"), "warn")
        except Exception as exc:  # noqa: BLE001 -- a notice must never kill a frame
            print("Moybyte link: notice failed:", exc)

    def check_worlds(self, on=True):
        """Arm the desync check's world half (a diag: a digest of the cart's
        world at every checkpoint, compared only where both consoles armed it)."""
        if self._m is None:
            self.start()
        if self._m is not None:
            self._m.arm_worlds(bool(on))

    def _dispatch(self, ws, mac, msg, rssi=None):
        if self._m is not None:
            self._m.dispatch(mac, msg, self._ticks_ms(), rssi)
            self.sync(ws)

    # -- lobby & pairing (#350, docs/netplay_lobby_2026-12.md) --
    rate_force = None                   # a dev force of the tick (30 or 60), else the cart's

    def _apply_rate(self, fps=None):
        if self._m is not None:
            if self.rate_force:
                self._m.set_rate(self.rate_force, True)
            else:
                self._m.set_rate(match_rate(fps), False)

    def _apply_config(self, ws):
        """The host's tuning, which START carries and the guest plays with
        (docs/netplay_v1.md §2): the running project's live config when it is
        the cart this console hosts (or no hosted cart is known), else the
        hosted cart's own config.json (a lobby the launcher or the Players
        sheet opened, the running project another cart or none)."""
        if self._m is None:
            return
        proj = getattr(getattr(ws, "run", None), "project", None)
        cart = self._host_cart
        if proj is not None and (cart is None or _same_cart(getattr(proj, "cart", None), cart)):
            cfg = getattr(proj, "config", None)
        else:
            cfg = cart_config(cart)
        try:
            self._m.set_config(json.dumps(cfg) if cfg else None)
        except Exception:  # noqa: BLE001
            self._m.set_config(None)

    def announce(self, cart="", state=0, fps=None):
        """What this console sits on, in its beacon: the cart, and the tick it
        holds for it (`match_rate` of the cart's pace; `link rate` forces
        it). A host starts the match at the lower of the two."""
        if self._m is not None:
            self._apply_rate(fps)
            self._m.announce(cart or "", state)

    def looking(self, cart="", fps=None):
        """Bring the radio up and scan for nearby lobbies (state 1)."""
        if not self.start():
            return False
        self.announce(cart or "", 1, fps=fps)
        return True

    def lobby_host(self, ws, title, cart_id="", version=0, size=0, fps=None, cart=None):
        """Open a host lobby for `title` (state 3); `cart` is its shelf
        entry, whose config the match takes when it is not the running one."""
        if not self.start():
            return False
        self._host_cart = cart
        self._apply_rate(fps)
        self._apply_config(ws)
        if not self._m.lobby_host(title or "", cart_id or "", int(version or 0),
                                  int(size or 0), self._ticks_ms()):
            return False
        self.lobby_file().host(ws, cart)
        return True

    def lobby_join(self, host_mac, lobby_id, title, cart_id="", version=0,
                   host_ch=0, fps=None):
        """Join a host's lobby and send T_JOIN."""
        if not self.start():
            return False
        self._apply_rate(fps)
        return bool(self._m.lobby_join(
            host_mac, int(lobby_id), title or "", cart_id or "",
            int(version or 0), int(host_ch or 0), self._ticks_ms()))

    def lobby_ready(self, ready):
        if self._m is not None:
            self._m.lobby_ready(bool(ready))

    def lobby_start(self, ws, router=None, seed=None):
        """Host starts (or restarts) the match from its lobby."""
        if not self.active:
            return False
        self._apply_config(ws)
        if router is not None:
            self._router = router
        ok = self._m.lobby_start(self._ticks_ms(), seed)
        self.sync(ws)
        return bool(ok and self.session is not None)

    def lobby_back(self, ws=None):
        """Either side in a live match: return both consoles to the lobby."""
        if self._m is not None:
            if self._view is not None:
                self._view.release()
                self._view = None
            self._m.lobby_back()
        if ws is not None:
            ws.netplay = None

    def lobby_leave(self, ws=None, module=False):
        """Leave or cancel the lobby; `module`: over this console's module
        for the lobby's file, which the host's lobby then says."""
        if self._m is not None:
            if self._view is not None:
                self._view.release()
                self._view = None
            self._m.lobby_leave(module)
        if ws is not None:
            ws.netplay = None

    def goodbye(self):
        """What stopping the link would say now (moy_match_goodbye's
        records), b"" with nothing to say or no link up."""
        if self._m is None or not self.active:
            return b""
        return self._m.goodbye()

    def lobby_info(self):
        """This console's current Lobby, or None."""
        if self._m is None:
            return None
        r = self._m.lobby_info()
        return None if r is None else Lobby(r)

    def sessions_for(self, cart_id="", title=""):
        """Hosted lobbies matching `cart_id` / `title`, plus older peers on
        the same cart so Nearby can show them as needing an update."""
        out = []
        for p in self.peers.values():
            if PROTO_OLD <= p.proto < PROTO:
                if not title or p.cart == title:
                    out.append(p)
                continue
            if p.proto != PROTO or p.state != 3:
                continue
            if cart_id and p.cart_id:
                if p.cart_id == cart_id:
                    out.append(p)
            elif not title or p.cart == title:
                out.append(p)
        return out

    def end_match(self, ws=None, why=BYE_LEFT):
        """Drop the match, and the console's reference to it; its BYE says
        `why` (BYE_*)."""
        if self._m is not None:
            # the match's end first: the view's close says a plain BYE
            # where the session is still live
            self._m.end(why)
            if self._view is not None:
                self._view.close()
        self._view = None
        if ws is not None:
            ws.netplay = None

    # -- diagnostics --
    def status(self):
        """(active, peers, matched, frame); frame is None with no match,
        never 0 (a frozen 0 is what a broken lockstep reads as)."""
        s = self.session
        return (self.active, len(self.peers), s is not None,
                None if s is None else s.frame)

    def _lanes(self):
        """The radio service's lanes' counts (moy_link.h's moy_link_lanes),
        None where the radio has no lanes."""
        lanes = getattr(self.radio, "lanes", None)
        if lanes is None:
            return None
        k = ("rt_puts", "rt_sent", "rt_replaced", "rt_replies", "rt_resent", "rt_failed",
             "rel_sent", "rel_full", "rel_failed")
        return dict(zip(k, lanes()))

    def stats(self):
        m = self._m
        s = self.session
        lob = self.lobby_info()
        return {
            "active": self.active,
            "mac": self.mac.hex() if self.mac else None,
            "peers": [(p.name, p.board, p.cart, p.state, p.rssi) for p in self.peers.values()],
            "rx": self.rx, "tx": self.tx, "drops": self.drops,
            "recovers": self.recovers,
            "channel": None if m is None else (-m.ch if m.pinned else m.ch),
            "channel_note": None if m is None else m.channel_note(self._ticks_ms()),
            "error": self.error or (m.error if m is not None and m.error else None),
            "lanes": self._lanes(),
            "lobby": None if lob is None else {
                "role": ("none", "host", "guest")[lob.role] if lob.role < 3 else lob.role,
                "id": lob.id,
                "has_guest": lob.has_guest,
                "guest_ready": lob.guest_ready,
                "joined": lob.joined,
                "closed": lob.closed,
                "host": lob.host_name,
                "guest": lob.guest_name,
                "note": lob.note,
            },
            "match": None if s is None else {
                "index": s.index, "frame": s.frame, "stalls": s.stalls,
                "stall_ticks": s.stall_ticks, "delay": s.delay, "hz": s.tick_hz,
                "raises": s.raises, "lowers": s.lowers, "peer_margin": s.peer_margin,
                "step_from": s.step_from,
                "m_ema": s._m_ema, "waiting": s.waiting, "in": s.packets_in,
                "out": s.packets_out, "peer_frame": s.last_peer_frame,
                "stall_ms": s.stall_ms, "late_ms": s.late_ms,
                "checks": s.checks, "desync": None if s.desync < 0 else s.desync,
                "desync_kind": ("inputs", "worlds")[s.desync_kind - 1]
                if s.desync >= 0 else None,
                "local_paused": s.local_paused, "peer_paused": s.peer_paused,
            },
            "world_check": bool(m.world_check) if m is not None else None,
            "beam": None if self._beam is None else self._beam.stats(),
        }


def match_rate(fps):
    """The tick a console says it holds for a cart paced `fps` (its
    manifest's): 60 for a cart whose logic runs at 60 or is dt-scaled
    ("free"), else 30. A match that cannot keep 60 steps down."""
    if fps == "free":
        return TICK_FAST
    try:
        return TICK_FAST if int(fps) >= TICK_FAST else TICK_HZ
    except (TypeError, ValueError):
        return TICK_HZ


def _cart_buttons():
    from cart_api import CART_BUTTONS
    return CART_BUTTONS


def cart_titled(ws, title):
    """(its place, the shelf's entry of the cart titled `title`), the one a
    match's START names; (None, None) for none."""
    want = (title or "").lower()
    items = getattr(getattr(ws, "launcher", None), "items", ())
    for i in range(len(items)):
        it = items[i]
        if it.get("path") and want and want == str(it.get("title") or "").lower():
            return i, it
    return None, None


def start_players(ws):
    """The players a run starts with, which `players()` answers in its
    `_init`: a match's two, else the router's."""
    run = getattr(ws, "run", None)
    if getattr(getattr(run, "player", None), "netplay", None) is not None:
        return 2
    pr = getattr(getattr(ws, "input", None), "players", None)
    return max(1, pr.count()) if pr is not None else 1


def launch_cart(ws, title, path=None):
    """The guest's half: open the cart the host named, opened with this
    console's copy of the lobby's file at `path` where it names one
    (link_file.py; its module's run, runtime/system/cart_modules.py). The
    kid may already be playing it -- a match start or host restart re-runs
    it from frame zero, where it shows, and a module's run that takes the
    place of its cart's own main ends there (cart_modules.follows: the
    guest joined from the library). A cart that is only the open project
    (its run ended to its caller, which on the desk closes its window) is
    opened again: a re-run there has no place on screen, and nothing ticks
    its match."""
    want = (title or "").lower()
    if not want:
        return False
    ps = getattr(ws, "play_sheet", None)
    if ps is not None and ps.open:
        ps.close()
    open_now = getattr(ws, "cart", None)
    procs = getattr(ws, "procs", None)
    if open_now and str(open_now.get("title") or "").lower() == want \
            and open_now.get("opened") == path \
            and (procs is None or procs.front_shown()):
        return bool(ws.start(plan="nearby"))
    i, it = cart_titled(ws, title)
    if it is None:
        return False
    if path is not None:
        import cart_modules
        import intents
        it = cart_modules.run_of(it, intents.mime_of(path), path)
        if it is None:
            return False
        if procs is None or procs.front_shown():
            cart_modules.follows(it, open_now)
    ws.launcher.sel = i
    ws.open(it, plan="nearby")
    return True


def on_match_lobby(ws, title, why):
    """Return to the lobby screen when the partner picked Back to Lobby or
    START went unanswered."""
    ps = getattr(ws, "play_sheet", None)
    if ps is not None and hasattr(ps, "reopen_lobby"):
        ps.reopen_lobby(ws, title, why)


def on_match_end(ws, title, why):
    """Open the End card when the partner left (BYE) or went silent (GIVE_UP)."""
    ps = getattr(ws, "play_sheet", None)
    if ps is not None and hasattr(ps, "open_end"):
        ps.open_end(ws, title, why)


def __getattr__(name):              # CPython's module hook; a VM never asks
    if name == "CART_BUTTONS":
        return _cart_buttons()
    raise AttributeError(name)


def make_link(board="", name=""):
    """The board's link: `ws.link`."""
    return EspNowLink(board=board, name=name, launch=launch_cart,
                      on_lobby=on_match_lobby, on_end=on_match_end)
