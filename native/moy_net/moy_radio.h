// moy_radio: the radio service's two lanes (docs/os_2026-11/between_apps.md
// §6, #350). Every frame the board's ESP-NOW link sends goes through one of
// them, and the link's own task (moy_link.c, THE SERVICE) is what hands each
// to the radio, woken by a send, by a frame heard and by its resend clock.
// This half is pure: the lanes' state and every choice, which the link calls
// under its latch, and which tests/test_radio_lanes.py drives on the host.
//
// THE REAL-TIME LANE carries a match's inputs: one frame, the newest, no
// queue. A frame put there replaces an older one not yet sent, and leaves
// before anything on the other lane. What makes a frame real-time is the
// link's PEEK (moy_link_peek: the match's moy_match_rt_peek), which reads a
// frame's session, the newest frame of input it carries, the frame its
// sender waits for and whether its sender lacks that one (WANT).
//   POLL AND REPLY. A frame heard whose sender WANTS a frame this lane's
// frame carries is answered at once with this lane's frame, on the radio's
// clock, so a lost input costs the peer a round trip, not this console's next
// frame (a GC, a slow cart frame). A poll heard within REPLY_MS of the
// lane's last frame crossed that frame on the air and is not answered: the
// peer's next poll is, if the frame was lost. While this lane's own frame WANTS, it is resent every
// RESEND_MS, at most RESEND_MAX times a frame put, until a frame heard
// carries what it waits for: the console's next frame puts a new one.
//
// THE RELIABLE LANE carries everything else (beacons, the lobby, a port's
// messages, a beam), in order, through a ring of records of a fixed size,
// and a frame leaves it only while the real-time lane has nothing to send. A
// put that finds the ring full is refused (the sender's own backpressure,
// as ESP-NOW's full TX buffers are).
//   A STREAM rides it where bytes must all arrive (a beam, docs/netplay_v1.md
// §7): one sender and one receiver, bound by their user, which frames each
// of the stream's pieces behind a head of its own (the beam's kind, id and
// destination) and carries them. The bytes move through a ring of a fixed
// size each end gives it, so a stream's RAM does not grow with what it
// carries, cut into chunks of 32-bit index, a chunk as long as both links
// carry (the smaller of the two ends' moy_link_frame_max, less the head).
// The ack lies (docs/netplay_v1.md §4), so the RECEIVER DRIVES it: every
// ACK_MS, and at once when its user has taken a quarter of the window's room
// since the last, it acks with the lowest chunk it lacks, the top of what it
// holds, the end of its room (the window past what its user took) and which
// of the WINDOW chunks from the lowest it lacks. The sender sends what its
// user filled up to that room, then again the chunks an ack names lost below
// its top (everything the receiver lacks once nothing else is left).
//   THE PACE IS FOUND, not fixed: a stream starts at PACE chunks a second and
// each ack moves it -- down by a quarter where a send was refused since the
// last one (the lane's ring full, a P4's C6 queue) or the receiver's holes
// grew by more than a quarter of what was sent, else up by a quarter where
// the rate held the sender back -- between PACE_MIN and PACE_MAX, its bucket
// BURST_MS of the rate deep. A stream is clocked by its user (the match's
// poll, on every tier: the browser's page has its board's radio and not this
// service), so its body (moy_radio_stream.c) is pure and compiled wherever
// its user is.

#ifndef MOY_RADIO_H
#define MOY_RADIO_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "moy_link.h"

// The longest real-time frame: an input packet's header and its widest span
// (moy_match.h's IN_HDR + MAX_SPAN).
#define MOY_RADIO_RT_MAX 72u
#define MOY_RADIO_REPLY_MS 8u
#define MOY_RADIO_RESEND_MS 8u
#define MOY_RADIO_RESEND_MAX 4u

// What the peek reads of a real-time frame. Frames are the wire's 16 bits.
typedef struct moy_radio_rt {
    uint8_t session;
    bool want;                          // its sender lacks the frame `wait`
    uint16_t newest;                    // the newest frame of input it carries
    uint16_t wait;                      // the frame its sender waits for
} moy_radio_rt_t;

enum { MOY_RADIO_NONE = 0, MOY_RADIO_RT = 1, MOY_RADIO_REL = 2 };

typedef struct {
    // the real-time lane
    uint8_t rt[MOY_RADIO_RT_MAX];
    uint8_t rt_mac[6];
    uint16_t rt_len;                    // 0: none
    moy_radio_rt_t rt_meta;
    bool rt_due;                        // to leave now: a put, or a reply
    bool rt_wanting;                    // it WANTS and nothing heard has given it
    uint8_t rt_resends;                 // since the put
    bool rt_has_at;
    uint32_t rt_at;                     // when it last left
    // the reliable lane
    moy_link_ring_t q;
    // counts
    uint32_t rt_puts, rt_sent, rt_replaced, rt_replies, rt_resent, rt_failed;
    uint32_t rel_sent, rel_full, rel_failed;
} moy_radio_t;

void moy_radio_init(moy_radio_t *r, uint8_t *qbuf, uint32_t qcap);
// A real-time frame put: 1, 0 when it is longer than the lane holds.
int moy_radio_put_rt(moy_radio_t *r, const uint8_t mac[6], const uint8_t *p, size_t n,
                     const moy_radio_rt_t *meta);
// A frame put on the reliable lane: 1, 0 when the ring has no room for it.
int moy_radio_put(moy_radio_t *r, const uint8_t mac[6], const uint8_t *p, size_t n);
// A real-time frame heard at `now`: 1 when it asks the lane's frame to leave
// now (a reply), else 0.
int moy_radio_heard(moy_radio_t *r, const moy_radio_rt_t *heard, uint32_t now);
// The lane whose frame leaves next at `now` (MOY_RADIO_NONE: nothing yet),
// its frame copied into `mac` and `out` (cap bytes, at least MOY_LINK_MAX)
// and its length into *n. The reliable lane's frame is taken off its ring;
// the real-time lane's stays, to be resent or replaced.
int moy_radio_next(moy_radio_t *r, uint32_t now, uint8_t mac[6], uint8_t *out, uint32_t cap,
                   uint32_t *n);
// What became of the frame moy_radio_next gave (`ok`: the radio took it). A
// real-time frame the radio refused is due again; a reliable one is counted
// and gone.
void moy_radio_sent(moy_radio_t *r, int lane, bool ok, uint32_t now);
// The ms from `now` until the lane's resend clock asks for a frame, or
// UINT32_MAX when it asks for none; 0 when a frame is due now.
uint32_t moy_radio_wait_ms(const moy_radio_t *r, uint32_t now);
// Nothing left to hand the radio but resends.
bool moy_radio_idle(const moy_radio_t *r);

// -- the reliable lane's stream (A STREAM above) --------------------------------

#define MOY_RADIO_WINDOW 512u           // a stream's chunks in flight at most: its ack's bitmap
#define MOY_RADIO_ACK_LEN (14u + MOY_RADIO_WINDOW / 8u)  // an ack's bytes
#define MOY_RADIO_ACK_MS 200u           // a receiver's ack, at the least
#define MOY_RADIO_PACE 60u              // chunks/s a stream starts at
#define MOY_RADIO_PACE_MIN 20u
#define MOY_RADIO_PACE_MAX 4000u
#define MOY_RADIO_BURST 6u              // the bucket's floor, chunks
#define MOY_RADIO_BURST_MS 100u         // ...and its depth in time at the rate
enum { MOY_RADIO_SEND = 1, MOY_RADIO_TAKE = 2 };

// One end of a stream. Its ack on the wire: lowest lacked (4), top (4), the
// room's end (4), the bitmap (WINDOW bits), the chunk (2); a chunk on the
// wire: its index (4), its bytes. Byte `b` of the stream lives at `b` % cap
// of the ring whatever the chunk, so the ring holds cap / chunk chunks,
// WINDOW at most (`w`).
typedef struct moy_radio_stream {
    uint8_t role;
    bool limited;                       // send: the rate held it back since the last ack
    uint32_t size, chunk, w, chunks;
    // send: the lowest chunk the receiver lacks, the next never sent and the
    // end of the receiver's room; take: the lowest chunk it lacks and one
    // past the highest it holds.
    uint32_t base, next, limit, top;
    uint32_t said;                      // take: the room's end its last ack named
    uint32_t bytes;                     // send: filled by its user; take: taken by it
    uint32_t holes, since, refused_since;  // send: the pace's last ack
    uint32_t sent, resent, refused, rate;
    uint32_t credit, credit_at, acked_at;
    bool has_credit_at, has_acked;
    uint32_t cap;
    uint8_t *ring;
    uint8_t bits[MOY_RADIO_WINDOW / 8u];  // a ring slot's chunk: pending (send), held (take)
} moy_radio_stream_t;

// A stream end of `size` bytes in `chunk`-byte chunks over `ring` (`cap`
// bytes, at least a chunk), at the starting pace.
void moy_radio_stream_init(moy_radio_stream_t *s, uint8_t role, uint8_t *ring, uint32_t cap,
                           uint32_t size, uint32_t chunk);
// The chunk changed before a byte moved: the sender's at its receiver's first ack.
void moy_radio_stream_chunk(moy_radio_stream_t *s, uint32_t chunk);
// The bytes across: what the receiver holds in order (send), what its user
// took (take).
uint32_t moy_radio_stream_across(const moy_radio_stream_t *s);

// The sender's. The bytes its user may fill now, and `n` of them filled in
// order (the count taken).
uint32_t moy_radio_stream_room(const moy_radio_stream_t *s);
uint32_t moy_radio_stream_fill(moy_radio_stream_t *s, const uint8_t *p, uint32_t n);
// The chunk an ack names (`p`, `n` bytes past its user's head), 0 for none.
uint32_t moy_radio_ack_chunk(const uint8_t *p, size_t n);
// An ack heard: the window moves, what it names lost below its top is
// pending again (everything it lacks once nothing else is left), and the
// pace moves. -1 for one not of this stream's chunk, 1 when the receiver
// holds every chunk, else 0.
int moy_radio_stream_acked(moy_radio_stream_t *s, const uint8_t *p, size_t n);
// What is due leaves, within the pace: each chunk written at `frame` + `head`
// behind the user's head and handed to `send` (false: refused, which ends
// the pump and slows the pace). `frame` holds head + 4 + a chunk.
typedef bool (*moy_radio_send_fn)(void *ctx, const uint8_t *frame, size_t n);
void moy_radio_stream_pump(moy_radio_stream_t *s, uint32_t now, uint8_t *frame, size_t head,
                           moy_radio_send_fn send, void *ctx);

// The receiver's. A chunk heard (`p`: its index and bytes): -1 for one not
// of this stream, 1 when it was the last one lacked, else 0 (held, or
// already).
int moy_radio_stream_heard(moy_radio_stream_t *s, const uint8_t *p, size_t n);
// The bytes held in order past what its user took, and `n` of them taken
// into `out` (the count): their ring room goes back to the sender.
uint32_t moy_radio_stream_held(const moy_radio_stream_t *s);
uint32_t moy_radio_stream_take(moy_radio_stream_t *s, uint8_t *out, uint32_t n);
// An ack is due at `now`: ACK_MS since the last, or a quarter of the
// window's room taken since.
bool moy_radio_stream_ack_due(const moy_radio_stream_t *s, uint32_t now);
// The ack written into `out` (ACK_LEN bytes): its length.
size_t moy_radio_stream_ack(moy_radio_stream_t *s, uint8_t *out, uint32_t now);
// Every chunk is held.
bool moy_radio_stream_whole(const moy_radio_stream_t *s);

#endif // MOY_RADIO_H
