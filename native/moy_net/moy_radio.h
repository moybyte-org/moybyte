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
// as ESP-NOW's full TX buffers are). Its acknowledgement and resend are a
// beam's own (docs/netplay_v1.md §7) until they move here (#350 step 2).

#ifndef MOY_RADIO_H
#define MOY_RADIO_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "moy_link.h"

// The longest real-time frame: an input packet's header and its widest span
// (moy_match.h's IN_HDR + MAX_SPAN).
#define MOY_RADIO_RT_MAX 48u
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

#endif // MOY_RADIO_H
