# Netplay v1 — the two-console lockstep contract

**Status: SHIPPED and BINDING (last amended 2026-11-29).** A two-player cart
starts as a one-player run with no radio, and its own menu opens the console's
Multiplayer screen (`moybyte.lobby()`, `runtime/shell/play_sheet.py`): Same
Screen shares one console across two controllers, and Nearby opens a lobby over
ESP-NOW where one console hosts, another joins, and the host starts the match
from frame zero (`docs/netplay_lobby_2026-12.md`, **#350**).
Once started, the two boards simulate one game on two screens from a shared 30
or 60 Hz tape of button masks.

**The campaigns are archived.** `docs/history/espnow_multiplayer_2026-08.md` is
the S3 transport ledger (the 26× that sat in a rate default, the RTT floor, the
four bugs the desk found that host tests could not, the input-latency hunt);
`docs/history/espnow_p4_2026-08.md` is the C6-shim track (phases A–G, the BLE
regression, the stall-rate hunt, the slave-image pipeline). Those are the
RECORD; this file BINDS — the rules a change must not break, each with its date
and the measurement that settled it. Trackers **#65**, **#7**, **#99**, **#350**.

## 1. The bodies

`native/moy_play/moy_match.c` is the deterministic core — tick clock, input
tape, `advance()` — and the link's protocol, in C (#224, sprint 4): the kernel's
one instance owns the radio's receive ring for the whole console (ESP-NOW has
one firmware-wide receive slot, held by `native/moy_net/moy_link.c`), dispatches
by frame type and is polled from the loop's tail with no crossing into Python;
every frame it sends leaves through the radio service's two lanes (§2, a lost
input is answered on the radio's clock).
`runtime/run/players.py` is the console's view of it: the radio's bring-up, the
session's player slots, the cart it asks the console to open.
`runtime/run/player.py` adopts a session, feeds it and lets go; a Lua run's
lockstep frame is the kernel Player's (`moy_play_lockstep`). The same link
beams a cart from one console to another (§7); `runtime/run/link_beam.py` is
the console's half of that. The browser a Zero serves runs the same link over
its board's radio (§5).

## 2. Lockstep: what crosses the air, and when a console may simulate

**Inputs cross; state never does.** On glass 2026-08-20: a 16-byte input frame
round-trips in 5.0 ms median, a 250-byte state blob in 15.0 ms — triple the
price for the larger and lossier idea, the round trip at these sizes being
interpreter and scheduler rather than airtime. Rollback is refused separately:
re-simulating the world several times a frame is not something kid-authored
`.moy` code can promise.

**Without the input it owes, a console STOPS** — it never predicts. A guessed
frame parts the two worlds permanently and with no symptom: both screens keep
painting something plausible, and the two games differ. Link-cable handhelds
show this as "waiting for player"; do not soften it.

**A frame's local input is sampled ONCE** (2026-11-06). A stalled tick
retries every loop frame (below), and each retry used to write the buttons
held by then over the frame it had already put on the air; the peer keeps the
first copy it hears, so a press or a release during a stall played one way on
one screen and the other way on the other, for good. That was the owner's
Brick Siege desync, and the host's two-console harness
(`tests/test_espnow_link.py`) parted the two worlds at frame 34 with a third of
the packets lost. The tape is first-write-wins at both ends, and every frame up
to the sampling lead is written before a packet carries it.

**Redundancy instead of retransmit, and the window must chase the peer.** Every
packet repeats the last few frames of input (a mask is two bytes, a cart's thirteen
buttons in SPEC.md 7.3's order, and above them the row its player chose on the
pause card, so it is free, and a drop heals on the next packet rather than a round trip — the
acknowledgement lies, §4) and states **the frame its sender is still stuck on**.
Fixed span is a deadlock: a console stalled past it drops out, and then each
side waits on a frame the other has scrolled past. Two boards ran to frame ~150
and froze solid with packets flowing both ways (2026-08-22) before that field
existed.

**A lost input is answered on the radio's clock** (2026-12-16, #350). Every
frame the link sends goes on one of the radio service's two lanes
(`native/moy_net/moy_radio.h`), and the service's own task hands the radio
the frame they choose (`native/moy_net/moy_link.c`, THE SERVICE): an input
packet is the real-time lane's one frame, the newest replacing one not yet
sent, ahead of every other frame, which waits on the reliable lane. A packet
whose sender lacks the peer's input for the frame it waits for says so
(`MOY_MATCH_IN_WANT`): it is a poll, and the peer's service answers it at
once with its own newest input packet, from the frame heard, without waiting
for the peer's frame; while its own packet wants, the service resends it a
few times on its own clock. A lost input then costs a round trip rather than
the next tick of a console whose frame is slow (a collection, a heavy Python
frame). What crosses is still the inputs, and a console still stalls without
the one it owes.

**Input delay is ADAPTIVE: it opens at one tick (33 ms at 30 Hz; a match
across a page higher, below), rises under
stall pressure (2026-08-25) and comes back down when the peer has a tick to
spare (2026-11-06).** Delay is each console's private sampling lead over its
own tape, needs no agreement on the wire, and may differ between the sides — a
verification match held the T-Deck at 1 against the P4 at 2 throughout, 29.5
ticks/s and 2.0% stalls. Neither direction can rewrite an input the peer may
already hold, because a frame is sampled once and the tape is first-write-wins:
a raise writes the frame it skips with the same sample, and a drop finds the
next frame already sampled and plays it.

**The PEER's reports steer a console's delay** (2026-11-06), because a
console's lead is what the peer waits on: its delay sets the peer's stalls,
not its own. On glass the host of a Guition S3 <-> P4 match stalled on 4.6% of
its ticks behind the guest's one-tick lead while raising its OWN delay — which
served the guest — and lowering it again, four times in 90 s. Every input
packet carries the sender's stalled-tick count over its last settled window
and its arrival-margin EMA of the other side's inputs (how many ms before it
needed them they landed). A console raises a tick when the peer's last window
stalled ≥12 distinct ticks of a 3 s window at 30 Hz (24 at 60; each side's
first window is formation grace), up to 66 ms (two ticks at 30 Hz, four at 60),
and says so on serial; an earlier bar of 5 with no grace escalated every match
always, because ambient-RF loss arrives in bursts. It lowers a tick — the way
down is a design choice beside the 60 Hz tick — when the peer's last window
was clean (at most a quarter of the raise's bar), the lowest margin the peer
reported through this console's window was at least a tick plus 8 ms
(`MOY_MATCH_LOWER_GUARD_MS`), and two windows have passed since its last change
(`MOY_MATCH_LOWER_HOLD`), so a match that escalated on a burst of loss returns
to one tick once the air clears instead of keeping the higher delay for good.

**A match across a page opens at 50 ms of delay** (2026-11-25, #256),
rounded up to the tick: two at 30 Hz, three at 60 (`MOY_MATCH_PAGE_DELAY_MS`).
Both sides do it, the page by its own board name and a console by its peer's
(`web`, which the browser console announces: `MOY_MATCH_PAGE_BOARD`), since
each side's inputs cross the board's socket, whose jitter one tick does not
cover. The escalation cannot be left to find it: the first window and the
first after a step are grace, so a match of a few windows ends before a raise
lands. The way down still applies, so a page on a quiet link comes back to
one tick.

**A cart paced 60 or "free" ticks at 60 Hz in a match when both consoles hold
it** (owner, 2026-11-06: "i dont want a higher delay"), so one tick of delay is
16.7 ms. Each console says the tick it holds for the cart in its beacon and its
JOIN (`players.match_rate` of the cart's pace: 60 for a cart paced 60 or
"free", else 30), and the host starts the match at the lower of the two, in
START; the guest takes it. `link rate 30|60|auto` on a console's dev channel
forces its own word, and a forced host never steps down. What is a time stays a
time at either rate: the delay's ceiling (`MOY_MATCH_DELAY_MAX_MS`) and the
escalation window are milliseconds and seconds, their tick counts scaled by the
rate.

**A 60 Hz match that cannot keep its rate steps down, to the highest of 50, 45,
40 and 30 it does tick at** (owner, 2026-11-06, to 30 alone; the rates between
2026-12-26). Lockstep ticks both consoles at the slower one's pace, and every
tick is a drawn frame, so a game whose frame takes a Guition S3 19 ms played at
88% speed at 60 and plays at its own at 50. The host reads the rate by the
clock: a second to settle after the match's first tick
(`MOY_MATCH_STEP_SETTLE_MS`), then windows of 1.5 s
(`MOY_MATCH_STEP_WINDOW_MS`), each with its longest tick left out, so that one
hitch is no rate. After a window under 93% of the rate (`MOY_MATCH_STEP_BAR`)
it names a frame 32 on (`MOY_MATCH_STEP_LEAD`) and every input packet carries
it; the guest cannot simulate that frame before it holds the host's input for
it, which travels in a packet that carries the notice, so both consoles tick
every frame from there at the new rate, a tick's `dt` being 1/50, 1/45, 1/40 or
1/30 (`moy_lockstep_hz_at`). The match's clock runs on without a jump
(`moy_lockstep_ms`: time() is the ms of the ticks at each rate), each console's
delay keeps its milliseconds rounded up to the new tick, and the first window
at the new rate is grace, like formation's. The sound's clock is the console's
own, so a stepped game sounds as it did.

A scene that grows heavier later steps the match again, by the same rule; a
match never steps back up. A console says that it takes a step after a step,
and one to a rate between, in its input packets' flags (`MOY_MATCH_IN_STEPS`);
a guest that does not say so, of a release before it, is named 30 once. A
match on a file (a ROM) goes to 30 at once too: an emulator's tick is one or
two whole frames, and at 50 it would run 50 of them a second. The step
replaced a draw divisor (2026-11-06), which kept the 60 Hz tick and drew every
other one, and still ticked at 93%.

**The 2026-08-22 "DELAY=1 measured and REJECTED at 14%" verdict was the PACING's
fault, not the radio's**, and is reversed. Tick debt was repaid as a burst at
the loop rate, which outruns a peer emitting at 30 Hz, so both consoles
self-hastened to the edge of input availability (margin p5 ≈ 0 ms even at delay
2) and one stall became a coupled oscillation. Three changes fixed it: debt is
DROPPED, never burst-repaid; a stalled tick retries every LOOP frame instead of
sleeping out a whole one (a 5 ms miss used to cost 34 ms); and the GUEST slews
its phase toward 12 ms of margin, the host's clock being the anchor. The S3 pair
then measures 1.8–2.3% stalls at 29.5 ticks/s on delay 1.

**Determinism is a precondition, enforced here rather than asked of carts:** a
fixed `dt`, a re-seed each logic frame from (seed, frame) since drawing consumes
the stream too, the HOST's cart config winning for the match (the hosted
cart's own `config.json` when the lobby was hosted from outside it, the
running copy's live config when from inside), and a cart's
`_draw` running exactly once for each tick it simulates (2026-11-06): a kid's
`_draw` keeps state as often as not, and a "free"-paced cart such as Brick
Siege drew every loop frame of a match, a count no two boards share. The
frame's plan (`Player.frame_plan`) decides whether a tick may start, and a
frame planned between ticks starts none even when the board's clock reaches
one before its lockstep step (2026-11-07): with a millisecond between the
two on a 4 ms loop, the host's harness simulated a fifth of the ticks in
frames that drew nothing. A cart's
`time()` reads the match's clock (frame × tick) and `key()` reads nothing,
because a board's wall clock and keyboard bytes are its own. A Lua tick's `dt`
is the C float of the match's tick whichever path runs it (2026-11-06): the
Guition S3 ran Brick Siege Lua on the console's path, handing the kernel a
`dt` that had crossed the VM as REPR_C's 30-bit float, while the P4 ran it in
the kernel's front frame at the full float, and the world check parted them
at its first checkpoint. CPython and
MicroPython ship different PRNGs, so only device↔device agrees. And the Player
drains the radio BEFORE deciding a tick (`drain_input`): tail-draining left the
peer's input a loop frame stale, worth 8.0% → 6.4% stalls on the P4 pair.

**A desync is SAID, never painted** (2026-11-06). Every 32 frames
(`MOY_MATCH_CHECK_EVERY`) each console stamps a checkpoint, the state entering
that frame: a hash of every input it applied, and a digest of the cart's world
when its tier gave one. Every input packet carries the sender's newest stamp,
and the first that disagrees prints `Moybyte link: OUT OF SYNC at frame N
(inputs|worlds differ)` and puts "Out of sync" over whatever screen is up (the
kernel's notice for a run it drives, the console's otherwise); the match plays
on. The input half is always on and is C alone. The world half is the
frame-aligned probe of §5 built in, and for a Python or a Lua cart a diag:
`link check on` on the dev channel of BOTH consoles, a digest only being
compared against another (a Python cart's data globals as text,
`players.world_text`, a world cart's `stage` and a digest of its actors with
them; a Lua cart's by `moycore_lua_digest`). A game that knows
its own world says it with no diag asked for, a compiled one as any other:
`moybyte.match_digest(ticks, digest)`, a word over its state after `ticks` of
the match (`docs/moy_cart_api.md`), which the checkpoint takes for the tick
`MOY_MATCH_TOLD_LAG` before it. The checkpoint takes a game's UI tree pages for
the same tick, with no diag either: `uit_digest` over their state, the focused
stop, the item grids' cells and lift, the pages open and the timers pending
(`moy_lockstep_tree`), mixed with the word the game said. A cart that reads local
state on purpose -- Harpoon Pop's high score is each console's own `pmem` --
reads as a world desync there. The check rides the input packet, so
`MOY_MATCH_PROTO` went to 2 with it (3 with the step down's notice), and
consoles on different protocols do not see each other.

**A game's page in a match is both players'** (`docs/app_api_v1.md`, A game's
pages). It steps inside the tick, from the two players' presses as the match
applied them: a pass of the page for the first player, and one for the second
where that one pressed. So either player opens it, works it and closes it, and
nothing of it goes on the air. Focus moves through what the pass before drew,
so each tick lays the page out on both consoles alike: as keys, with no tap
floor, at scale 1, with no typed key, repeat or pointer.

**Two consoles meet on one channel** (2026-11-06). ESP-NOW is heard only on
the channel it is sent on, and a station associated to an AP -- SSH's while it
serves, the store's, a sync -- is pinned to the AP's channel: a Guition S3
serving SSH sat on 6 while the P4 sat on 1, and no match formed. Each beacon
says its sender's channel, negative when pinned. A console whose station is
free sits on `MOY_MATCH_HOME_CH`; while it hears no peer on its cart it spends
one beacon tick in `MOY_MATCH_PROBE_EVERY` on the next channel of a probe list
(6 and 11 first), and a pinned peer heard there is followed to its channel
until it has been silent `MOY_MATCH_FOLLOW_HOLD_MS`, so the match forms there
with the station still associated, and then the console goes home. The hold
is longer than a peer's lifetime (`MOY_MATCH_PEER_TTL_MS`) because a console
that leaves the channel hears nothing more of the peer there (2026-12-03): a
free T-Deck hosting heard 3 to 7 of ~33 frames in each 12 s of a page a Zero
relayed, went home in the gaps and lost the page's channel, and the page
never joined. A console one of whose open ports heard a frame in the last
`MOY_MATCH_PORT_HOLD_MS` probes nothing (2026-12-02, #353): a Party Pack
host was deaf to the Zero buttons on its channel for a probe's tick, and
every press sent then was lost. Only a sender that beacons no console holds
it so (a Zero button); consoles move with their group.

**Three consoles or more gather on the pinned one's channel** (2026-12-05):
a T-Deck and a CoreS3 at home heard each other's Party Pack ports, so neither
probed, and a Waveshare P4 associated to its AP on 6 was never found. A free
console whose ports hear only consoles, resting at home or following,
glances instead of probing while one of its ports' games still takes
players: every `MOY_MATCH_GLANCE_EVERY_MS`, plus up to a beacon tick so a
cart's own period never meets its glances for good, it spends
`MOY_MATCH_GLANCE_MS` on the next channel of a glance list (every channel,
6 and 11 first, shared out among the free consoles heard by their MACs'
order) and beacons there. What its own ports and game send meanwhile is held
and sent on its channel when it is back. A glance deafens the console to its
own channel for its dwell, so a game under way glances no more, as a live
match never tunes: a port opens taking players, and its owner says when its
game takes no more and when it takes them again (`dev_set(h, "gather=0")`,
`"gather=1"`: `docs/app_api_v1.md` §10, `moy_match_port_gather`); Moy Party
Pack says so as each game starts and ends. The console never reads a
cart's own frames for it. A page a Zero serves is found the same way: its
link is always pinned to the board's channel and beacons as a console's
does. A pinned console with a port open answers a free
one that arrives at once, as it answers one on its cart. A free console's
beacon names the pinned channel it follows, heard itself; the one whose
glance found it says so where it rests before it goes, and a free console
that hears that follows. Two consoles pinned to two channels cannot meet:
the lower channel gathers the free ones, a free console that heard both
names the other in its beacon, and each console then says, as a notice,
which console another Wi-Fi network's channel holds; a pinned console that
has heard nobody for `MOY_MATCH_ALONE_MS` with a port open or a cart says
which channel holds it (`moy_match_channel_note`, `players.EspNowLink`).
`moy_match.h`'s THE GATHER is the mechanism and
`tests/test_espnow_link.py` its net, with the gather's bound.

A pinned console answers a free one on its cart that arrives
with its beacon at once (2026-12-01): its own tick can fall outside the
probe's one tick or be lost. A pinned console never moves, and a live match never tunes
(`moy_link_channel`, the io's `channel`). A station that loses its AP while the link
is up goes back to that one, never to another of the same name, whose channel
may differ (`moy_wifi_near_t`, `native/moy_net/moy_net.h`). A console in a beam's receive
state (§7) has a person watching it, so while it listens it walks the list
a channel every `MOY_MATCH_BEAM_PROBE_MS`, back where it rests each
`MOY_MATCH_BEAM_PROBE_HOME`-th dwell, and an offer is said again every
`MOY_MATCH_BEAM_OFFER_MS`, inside one dwell; the sender's own walk keeps the
match's pace, which is what a free sender takes to reach a listener pinned
to its AP's channel.

**The handshake is BROADCAST, addressed in the payload** — START and JOIN carry
the destination MAC as six bytes. Unicast was the protocol's only such frame and
kept vanishing: 376 input frames and 20 beacons arrived against **zero**
invites, while a hand-sent unicast to the same MAC in that session was fine
(2026-08-22). ESP-NOW delivers unicast only from a REGISTERED peer, an
`active()` cycle wipes that table, and it races the first beacon. Do not tidy it
back. The invite re-sends until the guest's first input frame lands; one dropped
START used to deadlock both consoles for good.

**A match hears only its peer, and forms only from a lobby** (2026-11-09,
protocol 4 lobby 2026-11-29). Frames are neither signed nor encrypted, so the
sender's MAC and the lobby id are the check (`moy_match.h`, WHO IS HEARD):
a live match is bound to its peer's address, and an input frame, a BYE or a
`net` message from any other console is dropped; outside a match a `net`
message is taken from a console heard beaconing this cart. A START or ROSTER is
taken only from the host whose lobby this console joined and only with that
lobby's id; sitting on the same cart never auto-pairs, and the beacons of an
older protocol (from `MOY_MATCH_PROTO_OLD` on) are listed in Nearby as `"needs an update"` and never
answered. A paused console sets `MOY_MATCH_IN_PAUSED` on its input packets (and
resends every beacon tick while paused): the peer stalls without counting toward
`MOY_MATCH_GIVE_UP`, while real silence past `MOY_MATCH_PEER_TTL_MS` clears the
paused flag and triggers give-up normally.

**A row of the game's own on the pause card is an input** (2026-12-24, #461).
The card is outside the lockstep, so the row a player chooses (`menuitem`,
`docs/moy_cart_api.md`) is not acted on there: the next frame that console
samples carries it in the mask's three bits above the thirteen buttons
(`MOY_MATCH_ROW_SHIFT`, `moy_lockstep_choose`), once, where a delay raised in
that frame samples two. Both consoles' games hear it as that frame starts,
player 0's row first where both chose. The packet is as long as it was; the
protocol went to 7 with it, since a console that did not know the bits would
play on without the row.

**A native game plays a match one tick a message** (2026-12-22, #467). Its
game runs on its own thread, and the console hands it frames as it takes
them (`runtime/run/elf_run.py`), so in a match a tick waits until the game
has read the last one (`ElfGame.lockstep_ready`): the console stalls as for
a missing input (`moy_lockstep_hold`, counted toward `MOY_MATCH_GIVE_UP`,
so a game that never reads its tick ends the match on both consoles), its
frame loop, pause card and stop going on, and it still takes the game's
presents (`moy_os_game_serve`). Each message carries every player's buttons
and the frame's seed (`sdk/include/moybyte/frame.h`, THE SEATS), its
milliseconds the tick's to the microsecond carried over, so both consoles'
games read the same frames (`tests/test_elf_seats.py`, one of them slow).

**A lobby holds a quiet member as long as a channel is followed**
(2026-12-03). A host keeps its guest, and a guest its host, until no frame of
it has been heard for `MOY_MATCH_LOBBY_HOLD_MS`, which is
`MOY_MATCH_FOLLOW_HOLD_MS`. Across the lossy link that hold is sized from
(§2, two consoles meet on one channel), a host that let its guest go at a
peer's lifetime showed "Lost" and took the guest back a moment later; past
the follow hold a free console has gone home and hears a pinned member no
more, so a longer hold would keep a member it cannot hear. Through the hold
the Multiplayer screen shows the roster as it was, and "Lost" only once the
hold ends; a member that leaves says so (LEAVE, CLOSE) and goes at once. A
live match keeps its own give-up (§3).

**Ports: the link is a device any process opens** (owner, 2026-11-09,
recorded on #246). Like a socket, the link belongs to no one game: the
lockstep match stays the game in front's, and messages are delivered to each
holder by port. A process opens a port 1..65535
by a `net` handle (`runtime/system/dev_handles.py`, under `multiplayer`;
`docs/app_api_v1.md` §10), one holder a port, and a port's message is
`T_PORT` (`MOY_MATCH_T_PORT`, 7): the port as two little-endian bytes after
the type, then at most 240 bytes. A new frame type left `MOY_MATCH_PROTO` at
3: a console without ports drops a `T_PORT` as an unknown type and still
plays. Protocol 4 left the port's wire as it was, so a
`T_PORT` says 3 (`MOY_MATCH_PORT_PROTO`) and one saying 3 or 4 is heard
(2026-12-03): a Zero's page runs the page its image names, which can be a
protocol older than the console beside it, and Moy Party Pack between a
protocol-3 page and a protocol-4 T-Deck heard nothing either way. Each open port keeps its own queue
(`MOY_MATCH_PORT_DEPTH` deep, the newest dropped and counted while it is
full), a message for a port nobody opened is dropped, and a read takes whole
records carrying the sender's MAC. Who a port hears is chosen per port: port
0 keeps the rule above (the match's peer, else a console beaconing this
cart); an open port (`from=any`, the default) hears every console in range,
a datagram socket's rule, its holder judging the sender (radio input is
untrusted: `docs/os_2026-11/threat_model.md` §5); a `from=match` port hears
only the live match's peer and nothing outside a match. No port reaches the
session: an input frame is `T_INPUT` and a `T_PORT` never is, whatever its
bytes. A port sends while it is open and within its send budget (2026-11-09):
token buckets in `moy_match_port_send`, the port's own (`MOY_MATCH_PORT_RATE`
frames a second, a burst of a reader's queue) and the console's, which every
port's send also spends, tighter while a match is live (`MOY_MATCH_LIVE_*`).
A send past either answers BUSY (`MOY_MATCH_PORT_AGAIN`) and nothing goes on
air; the handle's `sent` and `refused` count both. The numbers come from the
link's cadence (`moy_match.h`, THE SEND BUDGET, has them and the
arithmetic): lockstep sends at most one frame per `MOY_MATCH_LOCK_MS`, and
the P4's transport clears one per ~10 ms in one queue with the inputs, so a
live match lets at most one port frame sit ahead of an input. The radio is up while the game holds it, any port is open or a beam is under
way (`EspNowLink`'s three holders; a process's radio lease is `net`, a
beam's `link`); a game's end with a port open ends the match and leaves the
radio beaconing the launcher's state, and the last holder's let-go takes it
down. A process holds
four ports and the console `MOY_MATCH_PORTS` (8); the process's end closes
what it left open.

## 3. Nothing waits forever — every exit is explicit

A frozen screen with no explanation is what this removes. Every match end
funnels through explicit actions in `native/moy_play/moy_match.c`:

- **`MOY_MATCH_ACT_END` (BYE or GIVE_UP):** ends the session, clears
  `ws.netplay` and releases its player slots, and opens the End card
  (`Play solo`, `Back to lobby`, `Quit`) naming who left or went silent.
- **`MOY_MATCH_ACT_LOBBY` (`Back to Lobby` or unanswered START):** ends the
  lockstep session without sending `BYE` and returns both consoles to their
  lobby with slots intact (or returns the host to an open lobby if START went
  unanswered after `MOY_MATCH_START_TRIES`).
- **`MOY_MATCH_ACT_LAUNCH` (START or Host `Restart Match`):** opens or restarts
  the cart from frame zero with the new session id and seed inside the same
  lobby; guests have no restart row in `PauseMenu` (owner, 2026-11-29).

**`Player.start` refuses to adopt a session that has declared itself dead** or
a live session its own run already plays, while preserving a freshly created
session on `ws.netplay` (a host `Restart Match` or guest `START`) across
`release_world`.

**A console that leaves says so** (2026-11-27). Closing a live, bound session
(the pause menu's Quit, a `leave`, a stopped link) sends T_BYE naming the
session, `MOY_MATCH_BYE_SENDS` times since the air has no ack, and the peer
opens the End card on its next poll instead of waiting for `MOY_MATCH_GIVE_UP`
stalled retries. A BYE naming another session is dropped. A console whose
cart did not load at the match's start (no memory for it, a load that
raised) leaves the same way, its BYE carrying one more byte
(`MOY_MATCH_BYE_NO_START`, 2026-12-22): its own screen shows the cart's
panel, and the peer's End card reads "<name> couldn't start the game". One
whose cart raises or is ended by the runaway watch in the match does too
(`MOY_MATCH_BYE_STOPPED`, 2026-12-23): "<name>'s game stopped". A console
that does not know the byte reads a leave.

**The match's player slots go with it** (2026-11-27). A session registers
both of its players' slots on the console's router, and a registered slot
wins at its index, the local kid's slot 0 included. The link drops its view
of a session the C side ended and gives those slots back
(`LockstepSession.release`) before any End card or lobby return runs.

**A stopped link asks nothing of the next run** (2026-11-06). `moy_match_stop`
clears any pending action and lobby state so a request that landed in the
kernel tail before stop never fires into the next run.

**Solo runs arm no radio** (2026-11-29). A bench running two-player seed carts
in solo mode meets nobody, so a board pass needs no lock between boards; a hosted match on a bench is driven explicitly through the
`link host|look|join|start|back|leave` dev verbs (`runtime/boot/devch_links.py`).

**The PERF line names a match eating frames** (`13c3d9e`, 2026-08-27):
`net=<ticks/s>` on both emitters, right after `fps=`, because for a linked game
the drawn rate IS the tick rate — the world moves only on the shared tick and
`Player.frame_plan` gates every frame that tick is not due for (a genuine rate
lock; the tick model's draw divisor stays 1 under a session, #217). **A console with no
session prints `-`, never 0**: 0 is a real reading, matched but not advancing,
and a frozen 0 is what a broken meter looks like — the lesson `fold=` taught by
lying for a month.

**`lock=late/stall/slew/delay/margin` says where the rate went** (2026-11-07,
the line's last field, `-` with no session). The first three are ms of the
tick schedule given up per second, so their sum over the tick's ms is what
`net=` fell short by: `late` is a tick that came due a whole period late with
nothing stalled (this console's own frame: a collection, a heavy frame; read
it beside `gc=`), `stall` a slot that passed while a tick waited on the peer's
input, `slew` the guest's phase moved later. Then the input
delay in ms and the margin the peer's inputs land with (`-` before one is
timed). One console's `late` shows up as the other's `stall`. While a kernel
run plays the match in front (a Lua cart), no console frame runs to push
either field, and the kernel's loop writes both from its own match
(`moy_match_kernel_perf`).

## 4. Radio facts, one session each

- **A restart must not stop the link.** `Player.release_world` stops it only
  when `ws.netplay` is None, and the stop leaves the radio up while a
  process's port or a beam holds it (§2, Ports; §7). A match forms by a peer's invite reaching a console
  already playing, which re-runs the cart from frame zero; the dying run used to
  tear down the session that caused the restart, presenting as a host frozen at
  frame 0 showing a tank nobody drove.
- **The tuning recipe is ORDER-SENSITIVE and the ack LIES.** `rxbuf=32768` goes
  in BEFORE `active(True)` — reconfiguring the ring live desyncs it until a full
  activation cycle — and the PHY rate after. At the 526-byte default, 64 of 200
  messages arrived while `send(sync=True)` answered True for every one.
- **Every frame leaves at 12M** (`players.LINK_RATE`, 2026-12-23, on glass).
  Above it whether a frame arrives depends on its bytes. A Guition S3's 54M
  frames reach a T-Deck and a Waveshare P4 by content: a given full frame
  arrives nearly every time or never, whatever the number of sends, and the
  same frames all arrive at 12M and at 6M (2026-11-19, #7). At 24M a match
  between that S3 and that P4 ended "Lost" in four of eight: two consoles that
  wait for each other repeat the same few bytes, the S3's no longer arrived
  while its beacons did and it heard the P4 throughout, and the match gave up
  some five seconds later; the S3's rate changed to 12M in such a stall, the
  match went on within 0.3 s. Between a T-Deck and a CoreS3 varied 26-byte
  frames arrived 97% of the time at 12M against 99–100% at 24M (2026-11-27),
  a loss the inputs' redundancy heals, and between a CoreS3 and a Waveshare
  P4 no PHY rate from 1M to 54M and no transmit ceiling from 8.5 to 20 dBm
  moved delivery past the bench's spread (2026-12-16, #350's table,
  `tools/link_bench.py`). **A station at its board's cap
  sends at 1M** whatever either asks (2026-11-30, on glass,
  `moy_link_rate`): a C3 Super Mini that had joined below full power sent
  24M and 12M frames a T-Deck on its channel all but never heard while its
  1M frames arrived, so the page its relay serves could not be heard by a
  console. Its power garbles them too: at 15 dBm most of its 1M frames never
  reached the T-Deck, at 11 dBm they all did (2026-12-03). The C3 Zero's
  image caps its station at 8.5 dBm (2026-12-11, `moy_net.h`'s THE BOARD'S
  CAP), where nearly all its 1M frames reached the T-Deck too. **The XIAO
  ESP32-S3 Zero sends at 1M at its full power** (2026-12-17, on glass,
  `MOY_LINK_DSSS` in its `mpconfigboard.cmake`, THE BOARD'S RATE in
  `native/moy_net/moy_link.c`): from the bench XIAO on its router's channel,
  a T-Deck heard none of its 1000- and 1400-byte 12M frames at 20 or 18 dBm
  and under half at 17 and 16, all of them from 15 dBm down, and its 1M
  frames all arrived at 20 dBm; so a page it served could beam to no
  console. Its station keeps full power, which its router needs.
- **A receiver can be deaf to one strength** (`tests/glass/link_ears.py`). On
  2026-12-31 the XIAO heard 0 to 2% of the 1M frames a CoreS3 beside it sent
  at 14 and 15 dBm and 82 to 100% of those at 8, 11, 12, 13, 17 and 20, while
  a C3 as a third ear heard 79 to 97% at every one. The day before, 20 dBm
  was the deaf one (2 to 5%) and 14 and below were heard: the band is a few
  dB wide and which power falls in it goes by where the two stand. So a beam
  finds its power (§7), and nothing else on the link changes it.
- **The receive ring is the kernel's** (`native/moy_net/moy_link.c`, since
  2026-10-07). The port's modespnow committed a record in three ring puts while
  its reader waited only for the header, so a busy drain catching one
  mid-write raised `buffer error` on a healthy ring that was then really
  desynced (about once a second under load). The kernel's callback latches a
  whole record under a spinlock and the frame takes whole records.
  `_recover()` re-applies the PHY rate, which an activation cycle resets to
  1 Mbps, and counts itself in `stats()`.
- **Most of a radio board's packet loss was its own BLE keyboard hunting.**
  `gap_scan(5000, 30000, 30000)` is interval == window: continuous, 5 s on and 5
  s off forever with no keyboard connected. At an idle desk the P4 got 19.2/s of
  32.5 offered with it running, 29.5/s once stopped. Rescans are 30 ms in every
  300 ms now, and passive; only the picker scans continuously. **Suspect the
  scan first when a radio symptom shows up only while the frame loop RUNS** — a
  stalled loop stops re-arming it, so blocking benches read clean.

## 5. Hardware terms of the contract

**FLOAT WIDTH IS PART OF THE LOCKSTEP CONTRACT** (2026-08-24, owner-felt on the
first cross-architecture match). A frame-aligned world-checksum probe read **0
of 1105 frames agreeing**, and one dump line explained it: an accumulator
printing `0.21666668` on the T-Deck against `0.216666668` on the P4. The S3s run
REPR_C's 30-bit truncated floats, the P4 ran REPR_A's boxed singles — one
arithmetic at two precisions, which chaos amplifies into flipped branches in
seconds. The P4 took `moybyte_patch_repr_c` and the probe re-read **1106 of 1106
bit-identical**. Every board that can hold a link runs REPR_C, and so does the
browser's wasm (`firmware/web_runner/variant/mpconfigvariant.h`: 32-bit words,
REPR_C, single floats), so a page plays a console's Python cart;
`tests/test_web_lockstep_floats.py` runs each two-player seed cart in the wasm
and in the host's board-model MicroPython and holds every frame's world to
agree. A board that cannot take it cannot join a match. The C libraries'
float functions part too (a T-Deck's `atan2(1.0, 2.5)` was a bit away from
the wasm's), so every tier computes `math` with the kernel's one set
(`native/moy_kernel/README.md`, THE FLOAT FUNCTIONS). So do their number
parsers: a T-Deck read Lua numerals near a float's halfway point a bit away
from the wasm (2026-11-25), so the Lua VM reads every numeral with
one parser of its own (`native/moy_lua/moy_strtof.c`).

**Board scope is four consoles and the browser a Zero serves**: the
T-Deck, the Guition S3, the CoreS3 SE, the Waveshare P4, and the page either Zero serves,
which plays on its board's radio (below). The Guition P4's C6 runs Guition's
factory slave with no ESP-NOW shim, so its link comes up inactive (its
README) and Multiplayer says "This console can't play over the radio". The three S3s talk to their own silicon. The Waveshare P4 has none of its
own and reaches the C6 over ESP-Hosted 2.12.12's custom RPC through
`native/p4/moy_c6` — seventeen
`esp_now_*` wrappers plus the rate lever, under the same link protocol the S3s
run — against a shimmed C6 slave the console
flashes itself over SDIO. One rule is load-bearing there: `WLAN.active(True)`
before the radio, because the C6's radio starts with the host's WLAN. Its send
began as a synchronous RPC costing **10.2 ms blocked on the VM core per send**
against ~60 µs on an S3; a 12-deep TX queue plus sender task took that to **20
µs**, and the pair to 0.7–2.8% at 29.6 ticks/s.

**The browser a Zero serves plays on its board's radio** (owner,
2026-11-24). The page runs the cart and the match as a console does: its
link is the kernel's `moy_match` over `native/moy_net/moy_link_web.c`, and
its frames ride the live socket's link channel (`native/moy_net/moy_live.h`,
#256) to the board, which sends them on its ESP-NOW and returns what it
hears, unchanged; the board runs no game. The page's address on the air is
its board's MAC, and its channel the board's station's, always pinned (a
Zero serves its page on that channel), so a free console finds it by the
probes above. The socket is served on a task of the board's own and moved
between the page's frames, so neither side's frame waits on it. A socket
that drops takes the board's radio down with it; the page reopens it and
says so, and the match waits meanwhile, as it does for a lost input. A
page that goes (its tab closed, navigated away) is a console that quits:
it left its goodbye with the board beforehand, and the board says it as
the page's end of the socket closes (`native/moy_net/moy_live.c`, THE
GOODBYE). Each frame the board relays carries the signal its radio heard it
at, so the page's lobby shows a peer's as a console's does; a console
measures the page's frames at the board's radio, which sends them. A
page whose frames stop (a tab the browser throttles in the background) is
a peer whose inputs stop: the other side stalls, and the page says the
match waited once its frames run again. It plays a Python cart's match as
a Lua one's: its VM computes floats as a board's (the paragraph above). What
the C3 Zero can afford of it is its README's.

## 6. One cart API — over the radio, or over a second keyboard

A cart sees `players()` and `btn(name, i)` and nothing else: it never learns
whether pad two is a keyboard beside it or a console across the room. The
two-player seeds `system_carts/moybyte.brick_siege.moy` and `moybyte.harpoon_pop.moy` read that
API, and their Lua twins are ported in step — both tiers have fed player two
since 2026-08-22 (libmoy's snapshot had the slots and nothing filled them, so a
faithful twin fielded one tank against the original's two). Brick Siege's roster
global had to be renamed `players` → `tanks`: a list under that name shadows the
verb, so the cart indexed its own roster where it meant to count pads. Touch and
mouse are refused for a match's duration: only buttons cross the air.

**LOCAL 2P (Same Screen) is that same API with no radio** (#65 Phase 1; #350).
Picking Same screen on the Multiplayer screen assigns player 0 to whichever controller chose it and
player 1 to another connected controller (`play_sheet.controllers`: a board's
own buttons, every pad, a connected Bluetooth keyboard) for that run only, and
returns every source to player 0 on exit. There is no console-wide setting
(owner, 2026-11-29): the screen asks per run and greys Same screen with a
reason when fewer than two controllers are connected. **Dividing the T-Deck's built-in keyboard between two kids shipped
and was pulled inside a day** (owner, 2026-08-22): it worked, and that thumb
keyboard is five centimetres wide.

## 7. Beaming a file (2026-11-18, #7; streamed 2026-11-19)

A person on one console sends a cart from its shelf, or one of their files,
to a console nearby, and a cart that crosses is one the two can then meet on
as any two consoles do. The C carries it (`native/moy_play/moy_match.h`,
BEAMING A FILE, which has the frames and every number), the console feeds
and empties it, asks and lands it (`runtime/run/link_beam.py`). The owner's
four terms (2026-11-19, #7): no size limit and RAM that does not grow with
what is carried, any file and not only a cart, as fast as the link allows,
and both consoles showing how far along it is and the time left, either side
able to stop it at any moment.

**What crosses is one stream**: a person's file as it is, or a cart's
files, each as it is, behind a head naming each one's path and size in the
order the store's packer walks the folder (2026-11-19: a cart is no longer
packed into a `.moy` archive first, which held a multi-megabyte cart's
frame for seconds and needed its size free twice on each side). One frame type, `T_BEAM` (8),
carries the beam's six kinds; like `T_PORT` it left `MOY_MATCH_PROTO` at 3,
since no release carried the first cut's layout, and a console without it
drops the frames as an unknown type. Every frame is broadcast, and every one
but the offer names its destination in the payload, as the handshake does
(§2). A size and a chunk's index are 32 bits, so what bounds a beam is the
receiver's free space, checked before it asks: an offer it has no room for
is refused with a NO that carries why, and its sender says so.

**The bytes go through a window, one store op a frame.** They ride the
radio service's reliable lane as its stream (`native/moy_net/moy_radio.h`,
A STREAM; #350): the beam keeps its session (the offer, the answer, the
hash, the verdict) and the stream holds the window, the acks, the resend
and the pace, one body any reliable sender of the lane takes. Each side's
link holds one ring of `MOY_MATCH_BEAM_RING` bytes whatever the size; the
sender's console reads into it, and the receiver's writes what it holds in
order into the arrival's temporary (a file's, or the cart's staged folder),
`link_beam.BLOCK` at a time at block-aligned offsets of each file, in one
store op a frame that ends when the ring is full (or empty) or after
`link_beam.STORE_MS`, the file it is on held open from frame to frame. A
beam's RAM is fixed: the ring, one block and a cart's head. **A chunk is as
long as both links carry**: a beam's frames are the only ones longer than
250 bytes, ESP-NOW v2's 1470 between two consoles whose radio carries v2
(`moy_link_frame_max`: the chip's own, or a P4's C6 from shim 4 on); the offer
names the sender's chunk and the receiver takes the smaller of it and its own,
so a P4 whose C6 runs an older shim sends and takes chunks that fit 250 bytes.
From shim 4 a P4's queued sends also leave as one SEND_BATCH RPC to its C6,
not one RPC a frame (`native/p4/moy_c6/espnow_shim_proto.h`), and leave at the
link's rate: the C6 is a Wi-Fi 6 chip, where `esp_wifi_config_espnow_rate`
fails, so its shim sets the rate per peer, and below shim 4 every frame leaves
at 1M.

**The receiver drives completion, because the ack lies** (§4). The sender
offers on the air until a console answers; the receiver's yes binds the two
by address and beam id, and from then on its stream acks (the beam's NEED),
every `MOY_RADIO_ACK_MS` and as soon as its console has taken a quarter of
the window's room, with the lowest chunk it lacks, the top of what it
holds, the end of its room and which of the window's chunks it lacks. The
sender sends what its console filled up to that room, then again what an
ack names lost. **The pace is found**: it starts at
`MOY_RADIO_PACE` and each ack moves it, down where a send was
refused (the Waveshare P4's queue, §5) or the receiver's holes grew, up
where the rate held the sender back. **The hash is streamed**: FNV-1a over
the bytes as the sender's console fills them and as the receiver's takes
them; the sender answers a report of everything in with its hash (SUM), the
receiver says DONE, whole or damaged, and answers a SUM of that beam from
its verdict for `MOY_MATCH_BEAM_KEEP_MS` after, so a sender whose DONEs were
all lost still hears it. A copy that fails is dropped whole and both
consoles say it arrived damaged.

**The power is found.** Two consoles close together may not hear one another
at one power (§4), and a low one does not reach across a garden, so a beam
starts where it is safe and changes when nothing gets through. A free station
starts at `MOY_LINK_QUIET`; one that has joined a network starts at full, for
its page's sake. Each side then takes the other power in turn while what it
says goes unanswered, the two 9 dB apart on a board that sends at 20 dBm,
wider than the deaf band: an offer every `MOY_MATCH_BEAM_POWER_ACKS_MS`, a
receiver every `MOY_MATCH_BEAM_POWER_MS`, and once bound a sender only when
the acks show that less than a quarter of its chunks arrive, a receiver only
when no chunk comes. `native/moy_play/moy_match.h` has the rule (THE
POWER IS FOUND). The power never exceeds the board's own ceiling, comes back
in one place whatever ends the beam, and again at the link's stop. A page a
Zero serves asks its board for it. The signal strength is no guide: the
CoreS3 the XIAO did not hear heard it at about −30 dBm. Matches and an app's
ports stay at the board's power.

**A beam is taken only by a person who asked for one.** Frames are neither
signed nor encrypted (§2), so an offer is heard only while a person on the
receiving console has opened the receive state (the system menu's RECEIVE
NEARBY), and is asked about in the console's one dialog ("Receive
<title>?", the console it comes from and its size, No and Receive) before a
byte is written. The receiver checks every path a cart's head names
(`link_beam.rel_ok`: nothing outside the cart's folder, nothing the packer
skips) before it writes a byte of it, and a head that fails reads as a
damaged copy. A cart lands on the shelf by the adopt a dropped `.moy` lands
by (`moy_carts.install_staged`), its staged folder moved whole by one
rename once the hash passes: a cart that arrived as files, whose first run
asks with the install prompt's lines (`docs/os_2026-11/processes.md` §2), so
a received cart never runs before its person says yes. A file lands in the
shared folder Downloads (`docs/os_2026-11/between_apps.md` §2) under its own
name made safe (no folder, no reserved character, nothing hidden), beside
any file of that name rather than over it, and nothing runs it. The sender's
SEND is a verb of a cart's card (its menu: a long press, a pad's X, the
system menu's card group) and of a project's or a file's row in Files
(`intents.Intents.send`), wherever the console's link can come up: a link
whose bring-up failed (the Guition P4's C6 without its shim, §5) offers
neither, and a first attempt there refuses at once.

**Nothing waits forever, and a match outranks a beam.** An offer nobody takes
and a receive state nothing reaches end after `MOY_MATCH_BEAM_WAIT_MS`; a
bound side that hears nothing from its peer for `MOY_MATCH_BEAM_SILENT_MS`
ends; a beam its console stops looking at for `MOY_MATCH_BEAM_TEND_MS` (a VM
that went away) ends and tells its peer; a no, a refusal, a stop on either
side and a damaged copy each end both, every end is said on whatever screen
is up, and none leaves a temporary behind (each beam's start sweeps one a
reset left). A no is said as often as a DONE (`MOY_MATCH_BEAM_DONES`) and
kept as a verdict is: an offering sender spends one beacon tick in
`MOY_MATCH_PROBE_EVERY` off its channel and hears none of the copies said
meanwhile, so for `MOY_MATCH_BEAM_KEEP_MS` the console that said no answers
every frame of that beam its peer still sends (its next offer, a report, a
chunk) with the no again, from the channel it said it on. The console keeps
its radio up `link_beam.PART_MS` after a beam ends, because the Waveshare
P4's sends are queued (§5) and a radio stopped in the same call never sends
them, and `link_beam.KEEP_MS` after a receive it finished and after a no it
keeps. No beam starts while a match is live or a
game holds the radio, a beam under way ends when a match goes live (in C) or
a game takes the radio (`EspNowLink.start`), and a beam holds the channel
while it is bound, as a peer on the cart does (§2's probes): a free station
goes to the channel its beam's peer says it rests on, before that of a pinned
console it follows, and with none said stays where the peer was last heard
(`MOY_MATCH_BEAM_HERE_MS`), which is where an offer taken on a probe tick
came from. A receiver pinned to its router's channel (the page a Zero
serves) cannot walk to an offer, so the receive state says itself in the
console's beacon while it listens and while it asks, and a sender offers
on the channel of the pinned receiver it heard last; one that follows
another pinned console keeps probing while it offers, so it hears the
receiver (2026-12-16, #350: a CoreS3 following a P4 pinned to channel 4
never reached a page on its Zero's channel). A free receiver that follows
one keeps walking the same way, so it finds a pinned sender on another
channel. While a bound beam's peer is heard where it rests the link
asks the radio nothing (`tune`, 2026-11-19): on the Waveshare P4 the
channel's read is two round trips to the C6 over the link the chunks arrive
by, and with them a beam into that console stopped the C6 answering a few
seconds in, until the console's watchdog restarted it. A game's stop takes its cart out of the beacon
(`EspNowLink.stop`), so the radio a beam brings up at the home invites
nobody to the last game.

A lobby's file (`docs/netplay_lobby_2026-12.md` §3.7) crosses as a beam
between the lobby's host and the guest that lacks it, each dealing with the
other alone: the offer is marked as made to one console, so a console in a
receive state its person opened never holds it, and the guest's person is
asked ("Get <name>?") before a byte crosses; it lands where the host keeps
it among the person's files, beside a different file of that name
(`tests/test_lobby_file.py`).

**The file's module is the same on both consoles, or there is no match**
(2026-12-23). Equal bytes are one game only where what plays them is one
too: two versions of an emulator's module differ by a few cycles, and the
two games drift apart with nothing said. So a module states a number in its
cart's manifest (`match`, `runtime/system/cart_modules.py`), one for all its
builds, and the ROSTER ends with the number of the host's module for the
file. A guest compares it with its own module's for that file as the ROSTER
first names it, before it looks for the file or is asked about one, and
where they differ, or only one of the two states a number, it leaves the
lobby: "Both consoles need the same version of <title>", which its LEAVE has the
host's lobby say too. Two carts that
state none are matched by the file alone. A console before protocol 6 has
no such field and never reaches it: its beacon is listed as "needs an
update", and it ignores a protocol 6 one. So two consoles of
different protocols play no game together, the ones with no file included,
until both are updated: a refusal that says so is the price of never drifting
apart in silence.

`tests/test_link_beam.py` is the net: two consoles over a lossy, reordering
air, a file of several megabytes against the beam's fixed RAM and one
store op a frame, a cart's folders and empty files crossing with nothing
packed, a head naming a path outside the cart, a chunk as long as both
links carry, a damaged
chunk, a receiver with no room, a name already taken, a stop from either
side, a stale temporary, a refusing send queue and the pace, the lost DONEs
over forty seeds, a console not receiving, a decline, a sender gone
mid-transfer, a beam nobody tends, the receive state's give-up, the game's
precedence, an inert link, and the shell's half (the system menu's row, the
dialog's keys, the shelf, the first-run ask, Files' Send). The stream under
it, over two consoles' lanes, is `tests/test_radio_lanes.py`'s. On glass,
the pair stage (`tests/glass/test_pair.py`) beams a file from the console
to its Zero's page and back, and a cart from the page to the console.

## 8. Where the numbers live

Per-cart fps and frame ms in `docs/perf/ledger.md` (generated; the stories in
**#66**), P4 figures in **#58**; both win over any number here. The full ledgers — latency tables, phase-by-phase P4 verdicts,
refuted avenues, the unbuilt levers (more players, range, power)
— stay in the campaigns above.
