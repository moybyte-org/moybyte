// moy_match: two-console play below the VM (docs/history/kernel_cartpath_2026-10.md
// §3.6, docs/netplay_v1.md). The radio link's protocol -- beacons, the peer
// table, the same-cart handshake (offer, join, start, the host's chase), the
// match's end -- and the lockstep session it forms: inputs, never state; a
// missing input STALLS, never extrapolates.
//
// WHY LOCKSTEP, AND ITS THREE RULES. Measured on glass, T-Deck <-> Guition:
// a 16-byte input frame round-trips in 5.0 ms median / 14.2 ms
// p99, a 250-byte state blob in 15.0 / 17.1 ms, so the payload is the inputs
// and both consoles run the same simulation from them.
//   1. INPUT DELAY: frame N's input is sent during N-delay and played on N.
//      The delay starts at one tick (PAGE_DELAY_MS across a page), rises a
//      tick under the PEER's stall
//      pressure (ESCALATE_*: this console's lead is what the peer waits on)
//      and comes back down a tick when the peer reports a tick's slack to
//      spare (LOWER_*). A frame is sampled once and the tape
//      is first-write-wins, so neither direction can rewrite a frame the peer
//      may already hold: a drop only skips one sample. Delay is each
//      console's own sampling lead, so the two sides may run different
//      values.
//   2. REDUNDANCY, NOT RETRANSMIT: every packet carries the last REDUNDANCY
//      frames of input (two bytes each), and the frame its sender is waiting
//      for, so a stalled peer is served the frame it is stuck on (the fixed
//      window deadlocked two consoles on a desk). The radio's ack
//      lies (64 of 200 messages arrived while every send said True).
//   3. A MISSING INPUT STALLS THE SIM. Advancing on a guess desyncs the two
//      consoles permanently and invisibly.
// A DESYNC IS SAID: every CHECK_EVERY frames each console stamps the hash of
// the inputs it applied (and its world's digest: the game's own where it says
// one, moy_lockstep_told, else its tier's while the world check is
// armed), every input packet carries the newest stamp, and the first that
// disagrees is printed and noticed on the screen.
// Determinism: every frame's tick is the match's (TICK_FAST when both consoles
// say they hold it, else TICK_HZ, the host's choice in START; from a step
// down's agreed frame on, TICK_HZ), and each logic frame starts from
// a seed derived from (seed, frame), so drawing, which consumes the random
// stream at each board's own rate, cannot move it. The session
// paces itself and drops any debt of a full tick by re-basing (burst
// catch-up coupled two consoles into a 30% stall); a stalled tick
// retries every loop frame, and between ticks the newest packet is resent.
// The guest (index 1) slews its phase 1 ms a tick toward SLEW_TARGET_MS of
// measured arrival margin while the delay is one; the host is the anchor.
//
// THE LINK. One instance owns the radio's one receive path. Pairing is
// same-cart: two consoles sitting on the same title find each other through
// beacons, and the LOWER MAC hosts -- symmetric, so two never both host. The
// handshake is broadcast with the destination in the payload (a unicast from
// an unregistered peer is dropped). The host resends START until
// the guest's first input arrives and gives up after START_TRIES; a match
// whose session declares itself dead, a peer's BYE and an unanswered START
// all end the match and ask the console to re-run the cart solo. A console
// that lets go of a live match itself (its cart left, its link stopped)
// says BYE, naming the session, BYE_SENDS times.
//
// WHO IS HEARD. Frames are neither signed nor encrypted, so the sender's
// address is the one check: a live match is bound to its peer's MAC, and an
// INPUT or a BYE from anyone else is dropped. A START is taken only for the
// cart this console sits on (announce) and from a console heard beaconing, so it can re-run that cart and open nothing else.
// A PORT's message is taken from the console its port names: FROM_ANY any
// console in range (a datagram socket's rule: its record carries the sender
// for the process to judge), FROM_MATCH only the live match's peer.
//
// PORTS. A process opens a port 1..65535 (one opener a port), and T_PORT
// carries its number; a message for a port nobody opened is dropped, and
// each open port keeps its own queue, PORT_DEPTH records deep, the newest
// dropped and counted while it is full. A port never sees an INPUT frame,
// and a port's frame never reaches the session. A port sends only while it is
// open and within its SEND BUDGET (below).
//   THE PORT WIRE is protocol 3's, which protocol 4 left as it was: a port's
// frame says PORT_PROTO (3), and one saying 3 or 4 is heard. A port is a
// datagram socket between programs, not a match, so a console a protocol
// apart still talks on it: a Zero's page runs the page its image names,
// which can be a protocol older than the console beside it, and Moy Party
// Pack between them heard nothing either way (2026-12-03).
//
// BEAMING A FILE. A console sends one stream of bytes -- a person's file, or
// a cart's files behind a head that names them (runtime/run/link_beam.py) --
// to one console nearby that is not playing a match
// (T_BEAM, BEAM_* below). The sender OFFERS it on the air (its id, size,
// what it is, its console's name and the item's title) every BEAM_OFFER_MS
// (never from a probe channel: a console that took it there would answer
// where its sender is not);
// a console takes an offer only while a person on it has opened the receive
// state (moy_match_beam_listen), holds the first one it hears and asks its
// person, or refuses it (moy_match_beam_refuse: no room). Its accept is a
// NEED, which binds the two by MAC and beam id. A free receiver walks the
// channels to find an offer; a pinned one (a page a Zero serves, on its
// router's channel) cannot, so a console in the receive state says so in
// its beacon ("|r") while it listens and while it asks, and an offering
// sender goes to the channel of the pinned one heard last saying it. To hear
// one, a sender that follows another pinned console keeps probing while it
// offers, and a free receiver that follows one keeps walking while it listens
// (THE CHANNEL's follow would otherwise hold either there).
//   THE BYTES RIDE THE RELIABLE LANE'S STREAM (native/moy_net/moy_radio.h,
// A STREAM: the window, the receiver's acks, the resend and the found pace
// are its, #350). Each side holds one ring of BEAM_RING bytes whatever the
// size: the sender's console fills it from its store as room opens
// (moy_match_beam_room, _fill: what it fills leaves at once, within the
// pace) and the receiver's empties it into its store (moy_match_beam_held,
// _take), so a beam's RAM is fixed. The stream's ack is the beam's NEED and
// its chunk the beam's DATA. A bound receiver's poll drains up to
// BEAM_DRAIN frames, a window's worth, where any other poll drains
// DRAIN_MAX.
//   THE POWER IS FOUND. A console beside another's antenna deafens it at full
// power: it hears one frame in thirty, so its answers never come. One a
// garden away does not hear the low power that beam needs. A beam starts
// where it is safe and changes when nothing gets through: a free station
// starts low (the io's `quiet`), one that has joined a network at full, for
// its page's sake, and each side takes the other power in turn while what it
// says gets no answer. The offer and the receive state, unanswered by
// nature, change by the clock. A bound sender knows from the acks how many
// of the chunks it sent arrived: when they show less than a quarter over
// BEAM_POWER_ACKS_MS it changes (a deafened console still hears one in ten,
// a poor link two in three). When no ack reaches it at all the receiver's
// power is wrong, not its own: it keeps its own and holds its chunks. The
// receiver cannot tell that its acks are unheard, so it goes by that
// silence: no chunk for BEAM_POWER_MS and it changes, saying its ack at
// once. The sender's time is the shorter, so it has found its power before
// the receiver changes again. A kept verdict or NO changes when it is asked
// for again. The power is derived from the beam's state at each
// poll and is the board's own whenever no beam or kept word needs it.
//   THE HASH IS STREAMED. The sender folds FNV-1a over the bytes as its
// console fills them and the receiver over the bytes as its console takes
// them; once the receiver holds every chunk its NEED says so, the sender
// answers SUM (its hash, again every BEAM_NEED_MS until DONE), and the
// receiver whose console has taken the last byte answers DONE, good or
// damaged, BEAM_DONES times, and keeps answering a SUM of that beam with
// its verdict for BEAM_KEEP_MS after, whatever it ended since, so a sender
// whose DONEs were all lost still hears it.
//   NOTHING WAITS FOREVER. An offer or a receive state that nobody answers
// ends after BEAM_WAIT_MS; a bound side that hears nothing from its peer for
// BEAM_SILENT_MS ends with GONE; a beam its console stops looking at
// (moy_match_beam_info, every frame) for BEAM_TEND_MS ends with STOPPED and
// tells its peer, which is what a VM that went away leaves. A decline, a
// refusal and either side's stop is NO, carrying why, said BEAM_DONES times
// and kept as a verdict is: for BEAM_KEEP_MS the console answers NO to every
// frame of that beam its peer still sends (an offer again, a NEED, a chunk),
// on the channel it was said on, so a peer that missed each copy (it was on
// a probe tick) hears it at its next frame. A match outranks a
// beam: none starts while a match is live, and one going on ends when one
// begins.
//
// THE CONSOLE'S HALF. What the link cannot do itself -- open the cart a host
// named, re-run the cart from frame zero -- it leaves as one ACTION the
// console takes (moy_match_action): a VM's console on its frame, the kernel's
// run by ending with why LINK. The host's tuning rides START (at most
// MOY_MATCH_CFG bytes of JSON, else "{}": wrong together beats wrong apart).
//   THE LOBBY'S FILE. A cart the host runs opened with a file (a ROM its
// module plays: runtime/system/cart_modules.py) hosts a lobby for that file
// too (moy_match_lobby_file): its path in the console's files, its size and
// its SHA-256 ride the ROSTER, and the hash's first MOY_MATCH_START_HASH bytes
// ride START, so the guest's launch opens the cart with its own copy of the
// same bytes or not at all. The guest says in its JOIN and READY
// whether it holds them (moy_match_lobby_has), and is ready only once it
// does; one that lacks them is beamed the file by its host (BEAMING A FILE,
// each side dealing with the other alone: moy_match_beam_send_to,
// _listen_from), the JOIN being the guest's consent. The ROSTER ends with the
// number of the module that plays the file (cart_modules.py's `match`, 0 where
// the cart states none): a guest whose own module for the file has another
// leaves before it looks for the file, since the two would not stay in step.
//
// INSTANCES. The protocol is an instance so the host's tests run two consoles
// in one process; a board has one, the kernel's (moy_match_kernel), allocated
// from the loop's allocator (PSRAM) and wired to native/moy_net's link.

#ifndef MOY_MATCH_H
#define MOY_MATCH_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define MOY_MATCH_PROTO 7
#define MOY_MATCH_ROW_SHIFT 13          // an input frame's mask: thirteen buttons, then the row chosen
#define MOY_MATCH_PROTO_OLD 4           // from this one on, an older beacon is parsed to list "needs an update", never answered
#define MOY_MATCH_PORT_PROTO 3          // THE PORT WIRE: what a T_PORT says
enum {
    MOY_MATCH_T_BEACON = 1, MOY_MATCH_T_JOIN = 2, MOY_MATCH_T_START = 3,
    MOY_MATCH_T_INPUT = 4, MOY_MATCH_T_BYE = 6,    // 5 was a cart's message: never reused
    MOY_MATCH_T_PORT = 7,               // [proto, 7, port lo, port hi, body]
    MOY_MATCH_T_BEAM = 8,               // [proto, 8, kind, id (4), ...] BEAMING A FILE
    MOY_MATCH_T_LOBBY = 9,              // [proto, 9, kind, lobby_id (4), ...] (#350)
    MOY_MATCH_T_INVITE = 10,            // reserved for Phase D invitations
};
enum {
    MOY_LOBBY_ROSTER = 1,
    MOY_LOBBY_FULL   = 2,
    MOY_LOBBY_READY  = 3,
    MOY_LOBBY_LEAVE  = 4,
    MOY_LOBBY_CLOSE  = 5,
    MOY_LOBBY_BACK   = 6,
};
// Why a guest leaves, a byte after LEAVE's MAC where it is not its person's
// wish: its module for the lobby's file is another version of the host's.
enum { MOY_LEAVE_PLAIN = 0, MOY_LEAVE_MODULE = 1 };
enum { MOY_LOBBY_NONE = 0, MOY_LOBBY_HOST = 1, MOY_LOBBY_GUEST = 2 };

// The lockstep clock and its levers (configuration; docs/netplay_v1.md has
// the measurements behind each).
#define MOY_MATCH_TICK_HZ 30            // a match's tick unless its host asks 60
#define MOY_MATCH_TICK_FAST 60          // a cart paced 60 or "free"
#define MOY_MATCH_DELAY 1
// A match across a page (either side's board is PAGE_BOARD, the name the
// browser console announces) starts at PAGE_DELAY_MS, rounded up to the tick:
// its inputs cross the board's socket, whose jitter one tick does not cover,
// and a short match ends before the escalation's windows raise it.
#define MOY_MATCH_PAGE_BOARD "web"
#define MOY_MATCH_PAGE_DELAY_MS 50      // 2 ticks at 30 Hz, 3 at 60
#define MOY_MATCH_DELAY_MAX_MS 66       // the delay's ceiling: 2 ticks at 30 Hz, 4 at 60
#define MOY_MATCH_ESCALATE_S 3          // the escalation window
#define MOY_MATCH_ESCALATE_AT 12        // distinct stalled ticks in a window, per 30 Hz
// At 30 Hz (the default rate) the window in ticks and the delay's ceiling.
#define MOY_MATCH_ESCALATE_TICKS (MOY_MATCH_ESCALATE_S * MOY_MATCH_TICK_HZ)
#define MOY_MATCH_DELAY_MAX 2
#define MOY_MATCH_REDUNDANCY 4
#define MOY_MATCH_MAX_SPAN 24
#define MOY_MATCH_GIVE_UP 300           // stalled advances in a row: dead
#define MOY_MATCH_TAPE 256
// A stalled tick's retry (until its input arrives) and the resend between
// ticks go out at most every LOCK_MS, whatever the loop's rate: a loop whose
// frames between ticks are cheap sent every pass and flooded the air
// (moy_lockstep_gate).
#define MOY_MATCH_LOCK_MS 16
#define MOY_MATCH_SLEW_TARGET_MS 12
#define MOY_MATCH_SLEW_BAND_MS 4
// The desync check: every CHECK_EVERY frames each console stamps a checkpoint
// (the hash of every input it applied, and the world digest its game or its
// tier gave it), and every input packet carries the sender's newest one.
#define MOY_MATCH_CHECK_EVERY 32
#define MOY_MATCH_CHECKS 4
#define MOY_MATCH_IN_HDR 23             // an input packet's header (22 + flags byte)
#define MOY_MATCH_IN_PAUSED 1u          // flags bit 0: sender is paused (§3.5)
// flags bit 1: the sender lacks the peer's input for the frame it waits for,
// so the packet is a poll the peer's radio answers at once (POLL AND REPLY,
// native/moy_net/moy_radio.h). A console that predates it reads past it.
#define MOY_MATCH_IN_WANT 2u
// flags bit 2: the sender takes a step after a step, and to any rate below
// its own. A console that predates it never says so and takes one.
#define MOY_MATCH_IN_STEPS 4u
// A 60 Hz match that cannot keep its rate steps down, and never back up: the
// host reads the rate over STEP_WINDOW_MS, STEP_SETTLE_MS after the match's
// first tick and after a step's or a pause's, the window's longest tick left
// out (one hitch is no rate). Under STEP_BAR percent it takes the highest of
// 50, 45, 40 and 30 the match does tick at, and names the frame the step
// takes, STEP_LEAD frames on, in every packet. The guest cannot simulate that
// frame before it holds the host's input for it, which travels in a packet
// that carries the notice, so both consoles tick the same frames at the same
// dt. A match on a file (an emulator, whose ticks are whole sixtieths of a
// second) and one with a guest that takes one step go to 30 at once.
#define MOY_MATCH_STEP_BAR 93
#define MOY_MATCH_STEP_LEAD 32
#define MOY_MATCH_STEP_SETTLE_MS 1000
#define MOY_MATCH_STEP_WINDOW_MS 1500
// A console's delay sets the PEER's stalls, so the peer's reports steer it:
// up a tick when the peer's last window stalled ESCALATE_AT ticks, down a
// tick when the peer's last window was clean (a quarter of that) and every
// margin it reported through this console's window was at least a tick plus
// LOWER_GUARD_MS; down never within LOWER_HOLD windows of a change.
#define MOY_MATCH_LOWER_GUARD_MS 8
#define MOY_MATCH_LOWER_HOLD 2
// The link's.
#define MOY_MATCH_BEACON_MS 400
// THE CHANNEL: ESP-NOW is heard only on the channel it is sent on, and a
// station associated to an AP is pinned to the AP's. A console whose station
// is free sits on HOME_CH; with no peer on its cart heard, no beam bound and
// no guest joined to the lobby it hosts, every PROBE_EVERY-th beacon tick it visits the next channel of the probe
// list for one tick, and a pinned peer heard there is followed to its
// channel until it has been silent FOLLOW_HOLD_MS, then the console goes
// home. A pinned console never moves; a live match never tunes.
// The hold is not the peer's lifetime (PEER_TTL_MS): a frame from a pinned
// peer across a lossy link is a rare thing, and a console that went home
// hears none of them, so it forgets the channel until a probe returns to it
// (2026-12-03: a T-Deck heard 3 to 7 of ~33 frames of a Zero's page in each
// 12 s and fell back home between them, and the page never joined).
// A console one of whose open ports heard a frame in the last PORT_HOLD_MS
// has company where it is and probes nothing: a probe's tick deafened a
// Party Pack host to the Zero buttons pressed on its channel, and a press
// sent then was lost (2026-12-02, #353).
// THE GATHER. A group larger than two meets where its pinned member is
// (2026-12-05: a T-Deck and a CoreS3 at home heard each other's ports, so
// neither probed, and a P4 pinned to its AP's 6 was never found). A port's
// frame from a console heard beaconing, which moves with the group, does not
// hold a console as a Zero button's does (one whose first beacon comes after
// its first frame takes the hold back): such a console, resting at home or
// following, while one of its ports' games still takes players (a Party
// Pack lobby, not a game under way: moy_match_port_gather), glances every
// GLANCE_EVERY_MS plus up to a beacon tick (so a
// cart's own period never falls in its glances for good) at the next channel
// of the glance list (every channel, 6 and 11 first; the free consoles heard
// share it out by their MACs' order), beacons where it rests and there, and is
// back after GLANCE_MS; what its own ports and game send meanwhile is held
// (GLANCE_HELD frames, past which the glance ends) and sent where it rests
// when it is back. A pinned
// console with a port open answers a free one that arrives at once, as it
// does one on its cart. A free console's beacon names the pinned channel it
// follows, heard itself (`g`), and one that found it says so where it rests
// before it goes; a free console that hears it follows. Two pinned consoles
// on two channels cannot meet: the lower channel gathers the free ones, and
// a free console that heard both names the other in its beacon (`x`), so
// every console of either group says which console another network's channel
// holds (moy_match_channel_note). A pinned console that has heard nobody for
// ALONE_MS with a port open or a cart says which channel holds it.
// A pinned console answers a free one on its cart that arrives with its beacon
// at once, so a probe's one tick hears it whatever its own tick's phase.
// A beacon says the channel its sender rests on, also while it probes or
// glances, and a console holding a beam goes where its peer's beacons say: a
// frame is heard a channel away at times, and an answer sent there reaches
// nobody.
// A console whose person opened the receive state (BEAMING A FILE) is being
// watched: while it listens it walks the list a channel every BEAM_PROBE_MS,
// where it rests (home, or the channel it follows) every BEAM_PROBE_HOME-th,
// each dwell longer than an offer's resend.
#define MOY_MATCH_HOME_CH 1
#define MOY_MATCH_PROBE_EVERY 3
#define MOY_MATCH_BEAM_PROBE_MS 150
#define MOY_MATCH_BEAM_PROBE_HOME 4
#define MOY_MATCH_PEER_TTL_MS 2000
#define MOY_MATCH_PORT_HOLD_MS 5000     // two of a Zero button's keepalives, and some
#define MOY_MATCH_FOLLOW_HOLD_MS 12000  // three of the gaps between frames heard at 3 of 33
#define MOY_MATCH_GLANCE_EVERY_MS 1200  // three beacon ticks
#define MOY_MATCH_GLANCE_MS 70          // a pinned console's answer: a frame of its loop, and the air
#define MOY_MATCH_ALONE_MS 8000
#define MOY_MATCH_GLANCE_HELD 4         // a press and its repeat, a release, a hello
#define MOY_MATCH_SPLIT_HOLD_MS 60000   // past a glance list's walk by one console
// A lobby keeps its member (a host its guest, a guest its host) until a frame
// of it has not been heard for LOBBY_HOLD_MS, the hold a free console follows
// a pinned peer's channel by: across the lossy link that hold is sized from,
// a lobby that let its member go at PEER_TTL_MS showed "Lost" and took it back
// a moment later (2026-12-03), and past the follow hold a free console has
// gone home and hears the member no more. A live match's give-up is its own
// (docs/netplay_v1.md section 3).
#define MOY_MATCH_LOBBY_HOLD_MS MOY_MATCH_FOLLOW_HOLD_MS
#define MOY_MATCH_DRAIN_MAX 24
#define MOY_MATCH_START_TRIES 12
#define MOY_MATCH_BYE_SENDS 3
#define MOY_MATCH_PEERS 8
#define MOY_MATCH_FRAME 250             // ESP-NOW's frame
#define MOY_MATCH_FRAME_MAX 1470        // ...ESP-NOW v2's, which only a beam's chunk uses
#define MOY_MATCH_MSG_MAX 240           // a port's message
#define MOY_MATCH_CFG 100               // the host's tuning carried by START
#define MOY_MATCH_CART 120              // the title START carries
#define MOY_MATCH_FILE 160              // the lobby's file: its path the ROSTER carries (what its frame holds)
#define MOY_MATCH_FILE_HASH 32          // ...and its SHA-256
#define MOY_MATCH_START_HASH 8          // ...whose first bytes START carries
#define MOY_MATCH_DEFER 8               // non-input frames a mid-frame drain parks
#define MOY_MATCH_PORTS 8               // ports open on this console at once
#define MOY_MATCH_PORT_DEPTH 4          // records a port keeps unread
#define MOY_MATCH_PORT_HDR 4
// THE SEND BUDGET. A port's frame shares the air and the transport with the
// match's inputs, and a late input stalls both consoles, so ports send from
// token buckets refilled by the clock: each port's own (fair between
// holders) and the console's, which every port's send also spends. A send
// past either answers MOY_MATCH_PORT_AGAIN and nothing goes on air.
//   Lockstep's cadence: a tick's input (30 or 60 Hz) and a stalled tick's
// retries or the resend between ticks, together at most one per LOCK_MS:
// 62.5 frames/s, about 45/s measured in a linked match; beacons 2.5/s.
//   The tightest transport is the Waveshare P4's: one FIFO, 12 deep, whose
// one consumer clears a frame per ~10 ms RPC (native/p4/moy_c6), about 100
// frames/s, so every frame queued ahead of an input delays it ~10 ms (an
// S3 sends in ~60 us).
//   While a match is live the console's bucket is LIVE_RATE/s with a burst of
// LIVE_BURST: one port frame per 100 ms, so an input waits behind at most one
// (~10 ms on the P4, under a 60 Hz tick's 16.7 ms), and inputs, beacons and
// ports together use at most 75 of the ~100 frames/s the P4 clears.
//   Outside a match it is PORTS_RATE/s with a burst of PORTS_BURST, under
// the P4 queue's 12 so a beacon or a START is never refused behind ports,
// and kind to a match nearby: eight consoles in range at their cap add eight
// frames a 30 Hz tick to its receive ring, which a drain takes DRAIN_MAX at
// a time.
//   A port's own bucket is PORT_RATE/s with a burst of PORT_BURST, the
// receiving queue's PORT_DEPTH: a burst fills a reader's queue and no more.
#define MOY_MATCH_PORT_RATE 10          // frames/s, each port
#define MOY_MATCH_PORT_BURST 4
#define MOY_MATCH_PORTS_RATE 30         // frames/s, every port together
#define MOY_MATCH_PORTS_BURST 8
#define MOY_MATCH_LIVE_RATE 10          // ...while a match is live
#define MOY_MATCH_LIVE_BURST 1
enum { MOY_MATCH_FROM_ANY = 0, MOY_MATCH_FROM_MATCH = 1 };
// BEAMING A FILE. Every frame is [proto, 8, kind, id (4)] and, but for the
// offer, the destination (6); the stream's chunk and ack follow it
// (moy_radio.h's wire). The payloads: OFFER size (4), what (1), the sender's
// chunk (2), "name|board|title"; NEED the stream's ack; DATA the stream's
// chunk, its index (4) and its bytes; NO why (1); DONE good (1); SUM hash
// (4). A size and a chunk's index are 32 bits, so a beam carries up to
// BEAM_MAX bytes and what bounds one is the receiver's free space.
//   A CHUNK IS AS LONG AS BOTH LINKS CARRY. Each console's link says the
// largest frame it carries (moy_match_set_frame: MOY_MATCH_FRAME unless its
// radio takes ESP-NOW v2's FRAME_MAX); the offer names the sender's chunk,
// the receiver's accept takes the smaller of it and its own and every NEED
// names that, which the sender adopts at its first. Each side's ring is
// BEAM_RING bytes whatever the chunk, so it holds BEAM_RING / chunk chunks,
// the stream's WINDOW at most. RING and DRAIN name moy_radio.h's WINDOW, so
// only a file that includes it (moy_match.c) reads them.
#define MOY_MATCH_BEAM_MAX 0xFFFF0000u  // the size field's ceiling
#define MOY_MATCH_BEAM_HDR 17
#define MOY_MATCH_BEAM_CHUNK (MOY_MATCH_FRAME - MOY_MATCH_BEAM_HDR)      // every link's
#define MOY_MATCH_BEAM_CHUNK_MAX (MOY_MATCH_FRAME_MAX - MOY_MATCH_BEAM_HDR)
#define MOY_MATCH_BEAM_RING (MOY_RADIO_WINDOW * MOY_MATCH_BEAM_CHUNK)
#define MOY_MATCH_BEAM_OFFER_MS 100     // an offer's resend
#define MOY_MATCH_BEAM_NEED_MS 200      // a sender's SUM, and a NO said again
#define MOY_MATCH_BEAM_WAIT_MS 60000    // an offer or a receive state nobody answers
#define MOY_MATCH_BEAM_SILENT_MS 5000   // a bound peer heard from
#define MOY_MATCH_BEAM_TEND_MS 3000     // a beam's console looked at it
#define MOY_MATCH_BEAM_KEEP_MS 5000     // a receiver answers a finished beam's SUM
#define MOY_MATCH_BEAM_POWER_MS 1000    // unanswered at one power: the other is tried...
#define MOY_MATCH_BEAM_POWER_ACKS_MS 400  // ...by a sender
#define MOY_MATCH_BEAM_HERE_MS 1500     // a free station stays where its beam's peer was heard
#define MOY_MATCH_BEAM_DRAIN (MOY_RADIO_WINDOW + 32u)  // a bound receiver's poll, frames
#define MOY_MATCH_BEAM_DONES 3          // a receiver's DONE and either side's NO, sent this many times
enum { MOY_MATCH_BEAM_OFFER = 1, MOY_MATCH_BEAM_NEED = 2, MOY_MATCH_BEAM_DATA = 3,
       MOY_MATCH_BEAM_NO = 4, MOY_MATCH_BEAM_DONE = 5, MOY_MATCH_BEAM_SUM = 6 };
// What a beam carries: a cart's `.moy` archive, or a person's file; an
// offer's kind byte marks one made to one console with MOY_BEAM_TO_ONE.
enum { MOY_BEAM_CART = 1, MOY_BEAM_FILE = 2, MOY_BEAM_TO_ONE = 0x80 };
// A beam's role, state and why it failed (moy_match_beam_info).
enum { MOY_BEAM_SEND = 1, MOY_BEAM_RECEIVE = 2 };
enum {
    MOY_BEAM_NONE = 0,
    MOY_BEAM_OFFERING = 2,              // send: the offer on the air, nobody bound
    MOY_BEAM_LISTENING = 3,             // receive: waiting for an offer
    MOY_BEAM_OFFERED = 4,               // receive: an offer held, its person asked
    MOY_BEAM_MOVING = 5,                // bound: chunks crossing
    MOY_BEAM_DONE = 6,                  // send: the receiver has it; receive: whole and checked
    MOY_BEAM_FAILED = 7,
};
enum {
    MOY_BEAM_WHY_NOBODY = 1,            // BEAM_WAIT_MS passed unanswered
    MOY_BEAM_WHY_GONE = 2,              // the peer fell silent
    MOY_BEAM_WHY_DECLINED = 3,          // the receiver said no
    MOY_BEAM_WHY_STOPPED = 4,           // the peer stopped
    MOY_BEAM_WHY_DAMAGED = 5,           // the whole failed its hash
    MOY_BEAM_WHY_MATCH = 6,             // a match began
    MOY_BEAM_WHY_ROOM = 7,              // the receiver has no room for it
};
// What the beam calls answer where they fail.
enum {
    MOY_BEAM_E_SIZE = -1,               // 0 bytes, or more than BEAM_MAX
    MOY_BEAM_E_LIVE = -2,               // a match is live
    MOY_BEAM_E_ROOM = -3,               // no block for the ring
    MOY_BEAM_E_DOWN = -4,               // the link is down
    MOY_BEAM_E_STATE = -5,              // not in the state the call needs
};

// A beam as the console reads it: the peer's console name is the offer's
// (receive) or the binding NEED's sender's beacon name (send). `done` is the
// bytes across: those the receiver holds in order (send), those its console
// took (receive). `sent`, `resent` and `refused` count DATA frames, `rate` is
// the pace now (chunks/s, send) and `ram` the bytes the beam holds.
typedef struct {
    uint8_t role, state, why, what;
    uint32_t size, done;
    uint32_t sent, resent, refused, rate, ram;
    char title[MOY_MATCH_CART + 1];
    char peer[24];
} moy_match_beam_info_t;

struct moy_beam;
// What the port calls answer where they fail.
enum {
    MOY_MATCH_PORT_BAD = -1,            // port 0 or out of range, a body too big
    MOY_MATCH_PORT_FULL = -2,           // no port free; a take's `cap` short of the record
    MOY_MATCH_PORT_BUSY = -3,           // the port is open already
    MOY_MATCH_PORT_ABSENT = -4,         // the port is not open
    MOY_MATCH_PORT_DOWN = -5,           // the link is down or the radio refused the send
    MOY_MATCH_PORT_AGAIN = -6,          // past the send budget: nothing sent, try later
};

// The transport. `recv` answers the payload's length, -1 when the ring is
// empty, -2 on a radio error (the link then calls `recover`).
typedef struct {
    int (*send)(void *ctx, const uint8_t mac[6], const uint8_t *data, size_t n);
    int (*recv)(void *ctx, uint8_t mac[6], uint8_t *data, uint32_t cap);
    int (*add_peer)(void *ctx, const uint8_t mac[6]);
    int (*recover)(void *ctx);          // NULL: none
    // The radio's channel: `set` > 0 moves an unassociated station there.
    // Answers the channel, negated while the station is associated (pinned
    // to its AP's); 0 unknown. NULL: the link never tunes.
    int (*channel)(void *ctx, int set);
    void (*say)(void *ctx, const char *line);   // NULL: printf
    void *ctx;
    bool (*last_rssi)(void *ctx, int8_t *out);  // NULL: no signal reading (absence, never 0)
    // The station's power low while `on`, the board's own again when not
    // (moy_link_quiet). NULL: the link never asks.
    void (*quiet)(void *ctx, bool on);
} moy_match_io_t;

#define MOY_MATCH_CART_ID 48

typedef struct {
    uint8_t mac[6];
    char name[24], board[16], cart[MOY_MATCH_CART + 1];
    char cart_id[MOY_MATCH_CART_ID];    // manifest id from hosting beacon
    uint32_t cart_version;              // manifest version from hosting beacon
    uint32_t lobby_id;                  // host's 32-bit lobby id (0 if not hosting)
    uint32_t cart_size;                 // Download Play bytes (0 if unavailable)
    uint8_t have, want;                 // lobby slots filled / total (e.g. 1/2)
    uint8_t state;                      // 0 idle, 1 looking, 2 playing, 3 hosting
    uint8_t proto;                      // MOY_MATCH_PROTO, or an older one from MOY_MATCH_PROTO_OLD on
    int8_t rssi;                        // smoothed dBm when has_rssi
    bool has_rssi;                      // false when radio reports no signal
    uint32_t seen;
    bool used;
    uint8_t hz;                         // the tick it says it can hold; 0 unsaid (30)
    uint8_t ch;                         // the channel it beacons on; 0 unsaid
    bool pinned;                        // ...an associated station's, which it cannot leave
    bool receiving;                     // its beam listens for an offer ("|r", BEAMING A FILE)
} moy_match_peer_t;

// A send budget: `credit` in thousandths of a frame, refilled from the ms
// since `at` (none before `has_at`).
typedef struct {
    uint32_t credit;
    uint32_t at;
    bool has_at;
} moy_match_budget_t;

// One open port's queue, oldest first.
typedef struct {
    uint16_t port;                      // 0: the slot is free
    uint8_t from;                       // MOY_MATCH_FROM_*
    uint8_t n, head;
    uint32_t drops;
    uint32_t sent, refused;             // frames this port sent, sends its budget refused
    uint32_t heard;                     // when it last heard a frame (has_heard)
    bool has_heard;
    uint32_t anchored;                  // ...one from a sender heard beaconing no console
    bool has_anchor;                    // (a Zero button: THE GATHER)...
    bool anchor_one;                    // ...every such frame since from one sender...
    uint8_t anchor_mac[6];              // ...the last one's
    bool closed;                        // its game takes no more players (THE GATHER)
    moy_match_budget_t budget;
    uint8_t mac[MOY_MATCH_PORT_DEPTH][6];
    uint8_t len[MOY_MATCH_PORT_DEPTH];
    uint8_t data[MOY_MATCH_PORT_DEPTH][MOY_MATCH_MSG_MAX];
} moy_match_port_t;

typedef struct {
    bool live;
    int index, peer;
    uint32_t seed;
    uint8_t session;
    uint32_t tick_ms;
    bool has_next;
    uint32_t next_ms;
    int delay, redundancy;
    int32_t frame;                      // the next frame to simulate
    uint32_t stalls, stall_ticks, packets_in, packets_out;
    bool waiting, dead;
    int32_t last_peer_frame, peer_need;
    bool has_sent;
    int32_t last_sent;
    uint32_t stall_mark;
    int32_t mine_f[MOY_MATCH_TAPE], theirs_f[MOY_MATCH_TAPE];
    uint16_t mine_m[MOY_MATCH_TAPE], theirs_m[MOY_MATCH_TAPE];
    int32_t arr_f[64];
    uint32_t arr_t[64];
    bool has_ema;
    float m_ema;
    int32_t win_mark;
    uint32_t win_stalls;
    int32_t tps_f;
    bool has_tps;
    uint32_t tps_ms;
    // The two global players' buttons as the last advance applied them.
    uint16_t held[2], prev[2], pressed[2];     // a cart's buttons, SPEC.md 7.3's order
    // A row of the game's own on the pause card (`menuitem`), 1..5 and 0 none,
    // rides the frame's mask above the thirteen buttons (ROW_SHIFT): the one
    // this console's player chose, until a frame samples it, and the two
    // players' in the frame the last advance applied.
    uint8_t choose, choice[2];
    uint32_t frame_seed;                // the seed the last advance's frame starts from
    char config[MOY_MATCH_CFG + 1];     // the host's tuning, "" for none
    // The desync check. `hist` folds every applied frame's inputs; a
    // checkpoint at frame F is the state ENTERING F: hist over 0..F-1 and the
    // world digest the tier noted for F (0: none, never compared).
    uint32_t hist;
    int32_t world_f;
    uint32_t world_d;
    int32_t told_f;                     // the ticks a game last gave a digest for, -1 none
    uint32_t told_d;
    int32_t tree_f;                     // ...and those the game's pages last did, -1 none
    uint32_t tree_d;
    int32_t ck_f[MOY_MATCH_CHECKS];
    uint32_t ck_in[MOY_MATCH_CHECKS], ck_w[MOY_MATCH_CHECKS];
    int32_t ck_last;                    // the newest checkpoint's frame, -1 none
    int32_t peer_ck_f;                  // the peer's newest heard
    uint32_t peer_ck_in, peer_ck_w;
    int32_t peer_ck_cmp;                // the peer's newest compared
    int32_t desync;                     // the first checkpoint that disagreed, -1 none
    uint8_t desync_kind;                // 1 the inputs, 2 the world
    uint32_t checks;                    // checkpoints compared and agreeing
    // The match's rate (the host's, carried by START) and what it scales.
    uint16_t tick_hz;
    uint16_t tick_rem;                  // the period's fraction of a ms, in 1/hz
    int delay_max;
    int32_t escalate_ticks;
    uint32_t escalate_at;
    // The delay's way down: the peer's report of how early this console's
    // inputs reach it (ms, its margin EMA; 255 none), the window's lowest.
    uint8_t peer_margin, rep_min;
    // Stalled ticks in the last settled window: mine (reported; 255 none
    // yet) and the peer's report of its own.
    uint8_t last_win, peer_win;
    int32_t delay_mark;                 // the frame of the last delay change
    uint32_t raises, lowers;
    // The step down (STEP_*): `hz0` from frame `base_f` on, which is
    // `base_ms` into the match (its start, or the step before the newest),
    // and from frame `step_from` on `step_hz` (0: none named). `hold` keeps
    // the host's rate (a dev force).
    uint16_t hz0;
    int32_t base_f, base_ms;
    uint8_t step_hz;
    int32_t step_from;
    bool stepped;                       // this console ticks at step_hz now
    bool hold;
    bool peer_steps;                    // the peer takes a step after a step
    bool whole;                         // the ticks are whole sixtieths: 60 or 30 alone
    // The host's reading of the rate: since `rate_ms` it settles (rate_f -1)
    // or counts the ticks from frame `rate_f`, `rate_long` the longest gap
    // between two of them and `rate_at` the last one's time.
    bool has_rate;
    int32_t rate_f;
    uint32_t rate_ms, rate_at, rate_long;
    bool has_lock;                      // the last pass that sent (LOCK_MS)
    uint32_t lock_at;
    // Where the tick rate goes, in ms of the tick schedule given up (the
    // PERF line's `lock=`, LockstepSession.lock): a tick that comes due a
    // whole period late drops its debt, `late` when nothing was stalled
    // (this console's own frame ran long: a collection, a heavy frame); a
    // slot that passes while a tick waits on the peer's input is `stall`;
    // `slew` is the guest's phase moved later.
    uint32_t late_ms, stall_ms;
    int32_t slew_ms;
    // The peer's MAC a link-formed match is bound to (WHO IS HEARD); a
    // session begun alone is not bound and the link's dispatch feeds it nothing.
    uint8_t peer_mac[6];
    bool bound;
    // Pause state (§3.5): a paused console emits its newest frame with
    // MOY_MATCH_IN_PAUSED set; while heard, the peer stalls without give-up.
    bool local_paused;
    bool peer_paused;
    uint32_t peer_heard_at;
    uint32_t lobby_id;                  // the lobby this match was started from
} moy_lockstep_t;

enum {
    MOY_MATCH_ACT_NONE = 0,
    MOY_MATCH_ACT_LAUNCH = 1,           // open/restart cart in match
    MOY_MATCH_ACT_LOBBY = 2,            // return to lobby (BACK TO LOBBY / unanswered START)
    MOY_MATCH_ACT_END = 3,              // match ended (BYE / lost -> End card)
};

// The host or guest lobby state (#350, docs/netplay_lobby_2026-12.md §3.3).
typedef struct {
    uint8_t role;                       // MOY_LOBBY_NONE / HOST / GUEST
    uint32_t id;                        // 32-bit lobby id
    uint8_t host_mac[6];                // host's MAC (own MAC when HOST)
    uint8_t guest_mac[6];               // guest's MAC (0 when slot 1 empty)
    bool has_guest;
    bool guest_ready;                   // guest ready to start
    bool joined;                        // GUEST: confirmed in host's ROSTER
    bool host_saw_ready;                // GUEST: host's ROSTER showed our slot ready
    bool closed;                        // lobby ended (host closed / lost / full)
    bool full;                          // GUEST: host answered LOBBY FULL
    uint8_t host_ch;                    // channel host rests on (0 unknown)
    uint8_t guest_hz;                   // guest's tick rate (30 or 60)
    char host_name[24];
    char guest_name[24];
    char cart_id[MOY_MATCH_CART_ID];
    uint32_t cart_version;
    uint32_t cart_size;
    uint32_t heard_at;                  // last packet from lobby partner
    char note[MOY_MATCH_CART + 40];     // last lobby event message, room for a title in it
    // THE LOBBY'S FILE: "" for none; the guest's from the ROSTER.
    char file[MOY_MATCH_FILE + 1];
    uint32_t file_size;
    uint8_t file_hash[MOY_MATCH_FILE_HASH];
    bool file_has, file_want;           // the guest holds it, or lacks it (HOST: as it says)
    uint32_t file_module;               // the number of the host's module that plays it, 0 unsaid
} moy_lobby_t;

typedef struct {
    const moy_match_io_t *io;
    bool active;
    uint8_t mac[6];
    char name[24], board[16], cart[MOY_MATCH_CART + 1];
    char cfg[MOY_MATCH_CFG + 1];        // this console's tuning, offered when it hosts
    uint8_t state;
    moy_match_peer_t peers[MOY_MATCH_PEERS];
    moy_lockstep_t s;
    uint8_t session_id;
    uint8_t start_frame[MOY_MATCH_FRAME];
    uint16_t start_len;                 // 0: no invite to chase
    uint8_t start_peer[6];
    uint32_t start_tries;
    bool beaconed;
    uint32_t beacon_at;
    uint32_t rx, tx, drops, recovers;
    uint32_t rng;
    // Non-input frames a mid-frame drain parked for the tail.
    uint8_t defer_n;
    uint8_t defer_mac[MOY_MATCH_DEFER][6];
    uint8_t defer_len[MOY_MATCH_DEFER];
    uint8_t defer[MOY_MATCH_DEFER][MOY_MATCH_FRAME];
    moy_match_port_t ports[MOY_MATCH_PORTS];
    // The console's pending action.
    uint8_t act;
    char act_cart[MOY_MATCH_CART + 1];
    char act_why[48];
    uint8_t bye_why;                    // what the BYE being said says (moy_match_end_why)
    uint8_t act_hash[MOY_MATCH_START_HASH];  // a LAUNCH's file, as START names it; 0s for none
    char error[48];
    moy_lobby_t lobby;
    bool world_check;                   // the tiers note world digests (a diag)
    uint8_t rate;                       // the tick this console says it can hold
    bool hold;                          // ...and takes as is when it hosts (a dev force)
    uint8_t ch;                         // the channel the radio is on (0 unknown)
    bool pinned;                        // ...an associated station's
    uint8_t probe;                      // beacon ticks since the last probe, and its place
    uint8_t probe_at;
    uint32_t tuned_at;                  // the last look at the channel
    bool away;                          // ...which left it on a probe channel
    uint8_t follow_mac[6];              // the pinned peer it follows (THE CHANNEL)...
    uint8_t follow_ch;                  // ...its channel, 0 none
    uint32_t follow_at;                 // ...and when a frame of it was last heard
    bool follow_heard;                  // ...heard itself, not told by a free console (THE GATHER)
    bool glance;                        // away on a glance, back after GLANCE_MS
    uint8_t rest;                       // the channel it rests on while away
    uint32_t glance_due;                // when the next glance is due
    uint8_t held_n;                     // the console's own frames a glance holds...
    uint8_t held_len[MOY_MATCH_GLANCE_HELD];
    uint8_t held[MOY_MATCH_GLANCE_HELD][MOY_MATCH_PORT_HDR + MOY_MATCH_MSG_MAX];
    uint8_t split_ch;                   // a pinned console on another channel than the group's...
    char split_name[24];                // ...its name...
    uint32_t split_at;                  // ...and when it was last heard of
    uint32_t company_at;                // the last frame of a console or a port's sender
    bool company_known;                 // ...counted from the first poll after a start
    moy_match_budget_t ports_budget;    // every port's sends together
    struct moy_beam *beam;              // the beam under way, NULL none (BEAMING A FILE)
    uint16_t frame_max;                 // the largest frame the link carries (moy_match_set_frame)
    uint8_t frame[MOY_MATCH_FRAME_MAX]; // the frame a drain or a poll took last
    // The last beam this console received to its end, whose SUM it answers
    // for BEAM_KEEP_MS: its id, sender and verdict (1 whole, 2 damaged) -- or
    // the last it said NO to once bound or offered (3, and the why), which it
    // says again to each frame of that beam its peer sends meanwhile,
    // BEAM_NEED_MS apart at most.
    uint32_t kept_id, kept_at, kept_said;
    uint8_t kept_peer[6];
    uint8_t kept, kept_why;
    // A beam's power (THE POWER IS FOUND): the other than the one it starts
    // at, since when or since something got through, and what the io was told.
    bool power_other, quiet;
    uint32_t power_at;
    uint32_t polled;                    // the last poll's clock
} moy_match_t;

extern const uint8_t MOY_MATCH_BROADCAST[6];

// -- the link ------------------------------------------------------------------

void moy_match_init(moy_match_t *m, const moy_match_io_t *io, const char *name,
                    const char *board, uint32_t entropy);
// The radio is up (the caller started it with the measured recipe): the link
// takes `mac` as its own and listens. Idempotent.
void moy_match_start(moy_match_t *m, const uint8_t mac[6]);
// The largest frame this console's link carries, MOY_MATCH_FRAME (every
// link's, and the default) up to MOY_MATCH_FRAME_MAX: what a beam's chunk
// may be (BEAMING A FILE). Clamped to that range.
void moy_match_set_frame(moy_match_t *m, uint32_t n);
// The match ends and the peers are forgotten; the caller takes the radio down.
void moy_match_stop(moy_match_t *m);
// THE GOODBYE: what moy_match_stop would say now -- the lobby's CLOSE (a
// host) or LEAVE (a guest whose host has not closed), then a live, bound
// match's BYE -- each MOY_MATCH_BYE_SENDS times, as records {len(2)
// little-endian, mac(6), frame} to the broadcast address in out[0, cap):
// their bytes, 0 with nothing to say (MOY_MATCH_GOODBYE_MAX hold them all).
// A page a Zero serves leaves them with its board, which says them for it
// if the page goes without stopping its link (native/moy_net/moy_live.c,
// THE GOODBYE).
size_t moy_match_goodbye(const moy_match_t *m, uint8_t *out, size_t cap);
#define MOY_MATCH_GOODBYE_MAX (MOY_MATCH_BYE_SENDS * (8 + 13 + 8 + 3))
// What this console sits on: `cart` ("" at the launcher) and `state` (0 idle,
// 1 in a cart; a live match reads 2 whatever is asked). Beacons at once.
void moy_match_announce(moy_match_t *m, const char *cart, int state);
// The tuning this console offers when it hosts: a JSON object of at most
// MOY_MATCH_CFG bytes, else "{}".
void moy_match_set_config(moy_match_t *m, const char *cfg);
// The tick this console says it can hold (MOY_MATCH_TICK_HZ or
// MOY_MATCH_TICK_FAST), in its beacon. A host starts the match at the lower
// of its own and the peer's and may step it down; `hold` starts it at this
// console's own and never steps (a dev force). The guest takes START's.
void moy_match_set_rate(moy_match_t *m, int hz, bool hold);
// The lobby (#350, docs/netplay_lobby_2026-12.md §3.3): a match forms ONLY from
// a host's lobby that a guest joins, never by sitting on the same cart.
int moy_match_lobby_host(moy_match_t *m, const char *title, const char *cart_id,
                         uint32_t version, uint32_t size, uint32_t now);
int moy_match_lobby_join(moy_match_t *m, const uint8_t host_mac[6], uint32_t lobby_id,
                         const char *title, const char *cart_id, uint32_t version,
                         uint8_t host_ch, uint32_t now);
void moy_match_lobby_ready(moy_match_t *m, bool ready);
// THE LOBBY'S FILE. The host's: `file` ("" or NULL for none, cut to
// MOY_MATCH_FILE bytes), its `size` and `hash` (MOY_MATCH_FILE_HASH bytes),
// said in the next ROSTER; its guest is ready only once it says it holds
// them. The guest's: whether it holds the file the ROSTER named (false: it
// lacks it, and wants it), said in its READY.
void moy_match_lobby_file(moy_match_t *m, const char *file, uint32_t size, const uint8_t *hash,
                          uint32_t module);
void moy_match_lobby_has(moy_match_t *m, bool has);
// Host starts the match (or restarts a live match from frame zero: RESTART MATCH).
// Returns 1 if started, 0 if not ready or not host.
int moy_match_lobby_start(moy_match_t *m, uint32_t now, bool has_seed, uint32_t seed);
// Either side in a match: return both consoles to the lobby with slots intact.
void moy_match_lobby_back(moy_match_t *m);
// Leave or cancel the lobby (host says CLOSE, guest says LEAVE and `why`, a
// MOY_LEAVE_*, which the host's lobby then shows).
void moy_match_lobby_leave(moy_match_t *m, uint8_t why);
// Pause / resume this console in a live match (§3.5).
void moy_lockstep_pause(moy_match_t *m, bool on);
// The frame's tail: the parked frames, the ring, and on the beacon tick the
// beacon, the peers' expiry and the lobby's re-sends/timeouts. The frames it took.
int moy_match_poll(moy_match_t *m, uint32_t now);
// Before a lockstep tick: the ring's input frames to the session, everything
// else parked for the tail (a START or a BYE must not land mid-frame).
int moy_match_drain_input(moy_match_t *m, uint32_t now, int budget);
// Drop the match; the link stays up.
void moy_match_end(moy_match_t *m);
// The same, its BYE saying why (MOY_MATCH_BYE_*): a byte after the session
// the BYE names, which a console that does not know it reads as a leave.
#define MOY_MATCH_BYE_LEFT 0            // the console left: no byte
#define MOY_MATCH_BYE_NO_START 1        // its cart did not load at the match's start
#define MOY_MATCH_BYE_STOPPED 2         // its cart raised, or the runaway watch ended it
void moy_match_end_why(moy_match_t *m, uint8_t why);
// One frame to every console in range: false when the link is down or the
// radio refused it.
bool moy_match_broadcast(moy_match_t *m, const uint8_t *p, size_t n);
// THE GATHER's word for the lobby at `now`: 0 none; 1 the console `name` is
// held on another network's channel `*ch`; 2 this console is held on
// channel `*ch` and has heard nobody for ALONE_MS.
int moy_match_channel_note(moy_match_t *m, uint32_t now, char *name, size_t cap, int *ch);
// THE GATHER: whether open `port`'s game still takes players (a port opens
// taking them): 0, or MOY_MATCH_PORT_ABSENT.
int moy_match_port_gather(moy_match_t *m, uint16_t port, bool on);
// PORTS: `port` 1..65535 opened, its sender rule `from` (MOY_MATCH_FROM_*):
// 0, or MOY_MATCH_PORT_BAD, _FULL (every slot taken), _BUSY (open already).
// The port stays open across the link's stop and start; its close drops
// what waits.
int moy_match_port_open(moy_match_t *m, uint16_t port, int from);
int moy_match_port_close(moy_match_t *m, uint16_t port);
// One broadcast T_PORT carrying `body` on open `port` at `now` (ms): 0, or
// _BAD (port 0, more than MOY_MATCH_MSG_MAX bytes), _ABSENT (not open),
// _DOWN, _AGAIN (past the send budget).
int moy_match_port_send(moy_match_t *m, uint16_t port, const uint8_t *body, size_t n,
                        uint32_t now);
// The oldest record waiting on `port`: its sender into `mac`, its bytes into
// `out`, and its length; -1 with none waiting, _FULL where `cap` is short
// of it (it waits on), _ABSENT where the port is not open.
int moy_match_port_take(moy_match_t *m, uint16_t port, uint8_t mac[6], uint8_t *out,
                        size_t cap);
// Records `port` dropped while its queue was full, and how many wait: -1
// where it is not open.
int32_t moy_match_port_drops(const moy_match_t *m, uint16_t port);
// Frames `port` sent, and sends its budget refused: -1 where it is not open.
int32_t moy_match_port_sent(const moy_match_t *m, uint16_t port);
int32_t moy_match_port_refused(const moy_match_t *m, uint16_t port);
int moy_match_port_waiting(const moy_match_t *m, uint16_t port);
// How many ports are open.
int moy_match_ports_open(const moy_match_t *m);
// The console's pending action, taken: ACT_LAUNCH / ACT_LOBBY / ACT_END.
int moy_match_action(moy_match_t *m, char *cart, size_t cap);
int moy_match_action_why(moy_match_t *m, char *cart, size_t cap, char *why, size_t wcap);
// ...and a LAUNCH's file hash into `hash` (MOY_MATCH_START_HASH bytes, 0s for
// none; NULL to skip), read before the action is taken.
int moy_match_action_file(moy_match_t *m, char *cart, size_t cap, char *why, size_t wcap,
                          uint8_t *hash);
int moy_match_peer_count(const moy_match_t *m, uint32_t now);
const moy_match_peer_t *moy_match_peer_at(const moy_match_t *m, int i);
// The handshake's pure halves, for the tests: a frame in, as the drain sees it.
void moy_match_dispatch(moy_match_t *m, const uint8_t mac[6], const uint8_t *msg,
                        size_t n, uint32_t now);
void moy_match_dispatch_rssi(moy_match_t *m, const uint8_t mac[6], const uint8_t *msg,
                             size_t n, uint32_t now, bool has_rssi, int8_t rssi);

// BEAMING A FILE. Each starting call ends a beam already there first. The
// sender's: `size` bytes of `what` titled `title` offered (OFFERING), whose
// bytes its console fills in order as `room` allows (`fill` takes at most
// `room`: the count taken, or MOY_BEAM_E_STATE). 0, or MOY_BEAM_E_*.
int moy_match_beam_send(moy_match_t *m, const char *title, uint8_t what, uint32_t size,
                        uint32_t now);
uint32_t moy_match_beam_room(const moy_match_t *m);
int moy_match_beam_fill(moy_match_t *m, const uint8_t *p, size_t n, uint32_t now);
// The receiver's: the receive state opened (LISTENING), and its person's yes
// to the offer it holds (OFFERED -> MOVING), or the offer refused with `why`
// (MOY_BEAM_WHY_*, its sender told). 0, or MOY_BEAM_E_*.
int moy_match_beam_listen(moy_match_t *m, uint32_t now);
int moy_match_beam_accept(moy_match_t *m, uint32_t now);
int moy_match_beam_refuse(moy_match_t *m, uint8_t why);
// A beam with the console `mac` alone (a lobby's file, THE LOBBY'S FILE): an
// offer only it takes, marked so (MOY_BEAM_TO_ONE in its kind) that a console
// in the receive state a person opened never holds it; a receive state only
// its offer reaches. 0, or MOY_BEAM_E_*.
int moy_match_beam_send_to(moy_match_t *m, const uint8_t mac[6], const char *title,
                           uint8_t what, uint32_t size, uint32_t now);
int moy_match_beam_listen_from(moy_match_t *m, const uint8_t mac[6], uint32_t now);
// The bytes a MOVING receiver holds in order past what its console took, and
// the next of them copied into `out` (at most `n`: the count). What is taken
// is the console's to keep: its ring room goes back to the sender.
uint32_t moy_match_beam_held(const moy_match_t *m);
size_t moy_match_beam_take(moy_match_t *m, uint8_t *out, size_t n, uint32_t now);
// The beam ended, its ring freed: a bound peer, or a held offer's sender,
// is told NO (a decline, or a stop).
void moy_match_beam_end(moy_match_t *m);
// The beam as it stands: false with none. The console's look, every frame
// (BEAM_TEND_MS).
bool moy_match_beam_info(moy_match_t *m, moy_match_beam_info_t *out);

// -- the lockstep session ------------------------------------------------------

// A session (the link begins one; the tests and a host's loopback too).
// `cfg` is the host's tuning or NULL. 0, or -1 for a bad index.
int moy_lockstep_begin(moy_match_t *m, int index, uint32_t seed, uint8_t session,
                       const char *cfg);
void moy_lockstep_close(moy_match_t *m);
// The rate frame `f` ticks at (its dt is 1/that), and the match's clock after
// `f` ticks, in ms: the same on both consoles across a step down. Pure.
int moy_lockstep_hz_at(const moy_match_t *m, int32_t f);
int32_t moy_lockstep_ms(const moy_match_t *m, int32_t f);
// The match's tick rate in Hz (begin sets MOY_MATCH_TICK_HZ): the period, and
// the delay's ceiling and the escalation window, which are times.
void moy_lockstep_rate(moy_match_t *m, int hz);
// Is a tick due? Pure: no schedule side effect.
bool moy_lockstep_pending(const moy_match_t *m, uint32_t now);
// Is the next fixed tick due? Consumes the schedule.
bool moy_lockstep_due(moy_match_t *m, uint32_t now);
// May this pass of the console's loop send: a due tick always, a stalled
// tick whose missing input has arrived always, and any other retry or the
// resend between ticks once MOY_MATCH_LOCK_MS has passed since the last pass
// that sent. A true answer is that pass.
bool moy_lockstep_gate(moy_match_t *m, uint32_t now, bool due);
// One lockstep frame with the local console's held mask: 1 simulate (the
// players' buttons and the frame's seed are set), 0 STALL, -1 no session.
// `timed` false: no clock (the phase controller and arrival stamps idle).
int moy_lockstep_advance(moy_match_t *m, uint16_t held, uint32_t now, bool timed);
// Row `index` of the game's own chosen on this console's pause card: the next
// frame it samples carries it, and both consoles' games hear it as that frame
// starts (`choice`, player 0's first).
void moy_lockstep_choose(moy_match_t *m, int index);
// A frame this console's game has not taken its last tick by (a native
// game's frame message unread, runtime/run/elf_run.py): a STALL counted as a
// missing input's is, so a game that never takes it ends the match at
// MOY_MATCH_GIVE_UP as a peer that never answers does. 0, -1 no session.
int moy_lockstep_hold(moy_match_t *m);
void moy_lockstep_resend(moy_match_t *m);
// One inbound frame: 1 taken, 0 not this session's input.
int moy_lockstep_packet(moy_match_t *m, const uint8_t *data, size_t n, uint32_t now,
                        bool timed);
uint32_t moy_lockstep_seed_of(uint32_t seed, int32_t f);
// The desync check's world half: true when the frame about to be simulated
// is a checkpoint whose world digest is not noted yet; the tier then notes
// its digest of the world ENTERING that frame (any 32-bit value but 0).
// Only while the console's world check is armed (moy_match_world_check):
// the input half of the check is always on.
bool moy_lockstep_world_due(const moy_match_t *m);
void moy_match_world_check(moy_match_t *m, bool on);
void moy_lockstep_world(moy_match_t *m, int32_t frame, uint32_t digest);
// A game's own digest of its world after `ticks` of the match's ticks
// (`moybyte.match_digest`), with no diag asked for: checkpoint f takes the
// one said for f - MOY_MATCH_TOLD_LAG, late enough that a game on threads of
// its own has said it whenever its call comes (the match never runs more
// than a message past what the game has read). Two consoles compare the
// same tick's, whatever tier each is on.
#define MOY_MATCH_TOLD_LAG 4
bool moy_lockstep_told(moy_match_t *m, int32_t ticks, uint32_t digest);
// The digest of the UI tree pages a game holds after `ticks` (moy_uitree.h's
// uit_digest), said by the tier that hosts them: the checkpoint takes it for
// the same tick, mixed with the game's own where it said one.
void moy_lockstep_tree(moy_match_t *m, int32_t ticks, uint32_t digest);
// FNV-1a over `n` bytes, folded into `h` (start from MOY_LOCKSTEP_HASH0).
#define MOY_LOCKSTEP_HASH0 2166136261u
uint32_t moy_lockstep_hash(uint32_t h, const uint8_t *p, size_t n);
// Ticks per second since the last call (the PERF line's net=); one reader.
uint32_t moy_lockstep_tps(moy_match_t *m, uint32_t now);
int32_t moy_lockstep_expand(const moy_match_t *m, uint32_t f16);
// The radio's real-time lane's peek (native/moy_net/moy_radio.h): 1 when `p`
// is an input packet, with its session, the newest frame it carries, the
// frame its sender waits for (both the wire's 16 bits) and whether its
// sender lacks that one (MOY_MATCH_IN_WANT); else 0.
int moy_match_rt_peek(const uint8_t *p, size_t n, uint8_t *session, bool *want,
                      uint16_t *newest, uint16_t *wait);

// The layout's size and the session's offset, for a binding that maps it.
size_t moy_match_size(void);
size_t moy_match_offset_s(void);

// -- the kernel's instance -------------------------------------------------------

// The board's link over native/moy_net's ring (NULL where the image has no
// link, or before the first start); the loop's tail polls it.
moy_match_t *moy_match_kernel(void);
// A build with no link (the host, whose consoles each hold a match): `m` is the
// kernel's until the next call, NULL none.
void moy_match_kernel_use(moy_match_t *m);
// Made on first use, over the board's radio: NULL where there is none.
moy_match_t *moy_match_kernel_make(const char *name, const char *board, uint32_t entropy);
// The frame tail's poll of the kernel's link, when it is live.
void moy_match_kernel_poll(uint32_t now);
// The PERF line's net= and lock= for the kernel's match into `v` (a
// moy_perf_values_t), while a kernel run plays it in front: no console frame
// runs then to push them. Each consumes its window, as the console's do.
void moy_match_kernel_perf(void *v, uint32_t now);

#endif // MOY_MATCH_H
