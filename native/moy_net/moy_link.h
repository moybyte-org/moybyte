// The radio link's owner (docs/history/kernel_survival_2026-10.md section 6.1): the one
// ESP-NOW receive callback the firmware has, feeding a receive ring the kernel
// owns, so a VM stop or a soft reset neither orphans the callback nor frees
// what it writes into.
//
// The ring is pure and builds on every tier (fuzz_net.c drives it); the radio
// half compiles where a board defines MOY_NET_LINK: on-die on the S3 consoles
// and the Zeros, on the P4s through native/p4/moy_c6's esp_now_* shim over
// the C6, in the browser console over its board's radio (moy_link_web.c,
// MOY_NET_LIVE_PAGE) and in a host twin over a test's air (moy_link_host.c).

#ifndef MOY_LINK_H
#define MOY_LINK_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

// A board says it has the link in its mpconfigboard.h (MOY_NET_LINK), which
// the port's configuration header includes; nothing else of the VM's is read.
#ifdef ESP_PLATFORM
#include "py/mpconfig.h"
#endif

// The most a frame carries (ESP_NOW_MAX_DATA_LEN_V2: ESP-NOW v2 frames; a
// v1 frame carries 250).
#define MOY_LINK_MAX 1470u
// The bytes a ring record costs beyond its payload: its length (2) and its MAC.
#define MOY_LINK_REC 8u
// The longest goodbye a Zero keeps for its page (moy_live.c, THE GOODBYE;
// moy_match_goodbye's records fit).
#define MOY_LINK_WILL 128u

typedef struct {
    uint8_t *buf;
    uint32_t cap;       // bytes
    uint32_t head;      // the next record's first byte, mod cap
    uint32_t used;      // bytes held
    uint32_t rx;        // records taken in
    uint32_t drops;     // records refused for want of room or for size
    uint32_t peak;      // the most bytes ever held
} moy_link_ring_t;

static inline void moy_link_ring_init(moy_link_ring_t *r, uint8_t *buf, uint32_t cap) {
    memset(r, 0, sizeof(*r));
    r->buf = buf;
    r->cap = cap;
}

static inline void moy_link_copy_in(moy_link_ring_t *r, uint32_t at, const uint8_t *p,
                    uint32_t n) {
    at %= r->cap;
    uint32_t first = r->cap - at < n ? r->cap - at : n;
    memcpy(r->buf + at, p, first);
    memcpy(r->buf, p + first, n - first);
}

static inline void moy_link_copy_out(const moy_link_ring_t *r, uint32_t at, uint8_t *p,
                     uint32_t n) {
    at %= r->cap;
    uint32_t first = r->cap - at < n ? r->cap - at : n;
    memcpy(p, r->buf + at, first);
    memcpy(p + first, r->buf, n - first);
}

// 1 when the record went in, 0 when it was dropped (and counted).
static inline int moy_link_ring_put(moy_link_ring_t *r, const uint8_t mac[6],
                      const uint8_t *data, uint32_t len) {
    uint32_t need = len + MOY_LINK_REC;
    if (r->buf == NULL || len > MOY_LINK_MAX || need > r->cap - r->used) {
        r->drops++;
        return 0;
    }
    uint32_t tail = r->head + r->used;
    uint8_t n[2] = { (uint8_t)len, (uint8_t)(len >> 8) };
    moy_link_copy_in(r, tail, n, 2);
    moy_link_copy_in(r, tail + 2, mac, 6);
    moy_link_copy_in(r, tail + MOY_LINK_REC, data, len);
    r->used += need;
    r->rx++;
    if (r->used > r->peak) {
        r->peak = r->used;
    }
    return 1;
}

// The oldest record's MAC into `mac` and its payload into `data`: the bytes
// copied (at most `cap`; the rest goes with it), or -1 when empty.
static inline int moy_link_ring_get(moy_link_ring_t *r, uint8_t mac[6], uint8_t *data,
                      uint32_t cap) {
    if (r->used == 0) {
        return -1;
    }
    uint8_t b[2];
    moy_link_copy_out(r, r->head, b, 2);
    uint32_t n = (uint32_t)b[0] | ((uint32_t)b[1] << 8);
    moy_link_copy_out(r, r->head + 2, mac, 6);
    moy_link_copy_out(r, r->head + MOY_LINK_REC, data, n < cap ? n : cap);
    r->head = (r->head + MOY_LINK_REC + n) % r->cap;
    r->used -= MOY_LINK_REC + n;
    return (int)(n < cap ? n : cap);
}

#if defined(MOY_NET_LINK) && MOY_NET_LINK

typedef struct {
    uint32_t rx, drops, peak, cap, used;
    int up;
} moy_link_stats_t;

// Bring ESP-NOW up over the running WiFi with a ring of `rxbuf` bytes, given
// back at the stop (resized only while the link is down). Idempotent.
int moy_link_start(uint32_t rxbuf);
void moy_link_stop(void);
// ESP-NOW brought up and down once over an initialised driver, link down: its
// lock, which ESP-IDF makes at the first esp_now_init and keeps, is made with
// the station's lasting blocks rather than at a first match.
void moy_link_prime(void);
// The PHY rate the link's frames leave at; a station whose join lowered its
// power keeps 1 Mbps (moy_link.c).
int moy_link_rate(int rate);
// The station's transmit ceiling, in esp_wifi_set_max_tx_power's quarter
// dBm: `set` > 0 asks for it first. The ceiling the radio holds, or -1
// where the radio cannot say.
int moy_link_txpower(int set);
// The station's power low while `on` (MOY_LINK_QUIET, or its ceiling where
// that is less), and the ceiling it had again when not, or at the link's
// stop: two consoles close together may not hear one another at one power
// (docs/netplay_v1.md §4). The service asks the radio once the frames
// waiting have left, never the caller: a P4's asks its C6, a round trip.
void moy_link_quiet(bool on);
#define MOY_LINK_QUIET 44               // 11 dBm in quarter dBm
// The radio's channel (moy_match.h's io `channel`): `set` > 0 moves a station
// that is not associated there. The channel it is on, negated while the
// station is associated (an AP's channel, which ESP-NOW cannot leave); 0 when
// the radio cannot say.
int moy_link_channel(int set);
int moy_link_add_peer(const uint8_t mac[6]);
// The station's MAC, the address the link's frames leave from.
void moy_link_mac(uint8_t mac[6]);
// One frame for the air: on a board's radio it goes on one of the service's
// two lanes (moy_radio.h) and leaves from the service's task (moy_link.c,
// THE SERVICE), so ESP_OK says the lane took it; a full lane answers
// ESP_ERR_ESPNOW_NO_MEM and a frame past moy_link_frame_max
// ESP_ERR_ESPNOW_ARG.
int moy_link_send(const uint8_t mac[6], const uint8_t *data, size_t len);
// What makes a frame real-time (moy_radio.h, THE REAL-TIME LANE): the
// kernel's match names its input packet's peek; with none every frame takes
// the reliable lane.
struct moy_radio_rt;
void moy_link_peek(int (*peek)(const uint8_t *p, size_t n, struct moy_radio_rt *out));
// The real-time lane on (the default) or off, a bench's A/B lever
// (tools/match_bench.py): off, every frame takes the reliable lane and no
// poll is answered.
void moy_link_realtime(bool on);
// Whether a match is played over the link: it sent its input within
// MOY_LINK_MATCH_MS. Work beside it that can wait takes rests meanwhile (the
// page's requests, moy_webhost.c's pace, and its flash writes, moy_kvfs.c).
#define MOY_LINK_MATCH_MS 1000u
bool moy_link_match(void);
// The lanes' counts since the link's start (zero while it is down):
// real-time frames put, sent, replaced unsent, sent as a
// poll's reply, resent while they want, refused by the radio; reliable
// frames sent, refused for want of room, refused by the radio. Zero where
// the link has no lanes (the host's air, the page's socket).
typedef struct {
    uint32_t rt_puts, rt_sent, rt_replaced, rt_replies, rt_resent, rt_failed;
    uint32_t rel_sent, rel_full, rel_failed;
} moy_link_lanes_t;
void moy_link_lanes(moy_link_lanes_t *out);
// The longest frame this board's radio sends and takes: ESP-NOW v2's where
// the radio is the chip's own, 250 (v1) through the Waveshare and Guition
// P4s' C6, whose shim carries v1 frames; the one place a P4 says more once
// its slave image carries v2.
uint32_t moy_link_frame_max(void);
int moy_link_recv(uint8_t mac[6], uint8_t *data, uint32_t cap);
// The RSSI (dBm) of the frame `moy_link_recv` last returned, when the radio
// reported one; false otherwise (absence, never 0).
bool moy_link_last_rssi(int8_t *out);
void moy_link_stats(moy_link_stats_t *s);

#if defined(MOY_NET_LIVE_PAGE) && MOY_NET_LIVE_PAGE
// The page's link (moy_link_web.c): what the worker moves over the live
// socket between frames.
#define MOY_LINK_WEB_DOWN 107           // ENOTCONN: a send with no socket
typedef struct {
    uint8_t open, held, board_up, state;
    int err, ch;
    uint8_t mac[6];
    uint32_t sent, refused, rx, drops, opens, states;
} moy_link_web_info_t;
// The plaintexts queued since the last take, each behind its 2-byte
// little-endian length, into `out`: the bytes, 0 when none (or `cap` short).
size_t moy_link_web_take(uint8_t *out, size_t cap);
// One plaintext the board sent: the link channel's ('n' first), the
// device channel's ('d', handed to moy_dev_web_give) or the apps' messages'
// ('m', moy_svc_web_give).
void moy_link_web_give(const uint8_t *p, size_t n);
// The socket opened (1) or closed (0).
void moy_link_web_open(int on);
void moy_link_web_info(moy_link_web_info_t *out);
// The page's goodbye (moy_match_goodbye's records, {len(2) mac(6) frame}
// each; `n` 0 none): what the board says for the page if the page goes
// without stopping its link (moy_live.c, THE GOODBYE). Said to the board
// when it changes and again on a socket that reopens, while the link is held.
void moy_link_web_will(const uint8_t *recs, size_t n);
// Room for a plaintext of `n` bytes on the queue the worker takes, any
// channel's: where its bytes go, or NULL when the queue is full.
uint8_t *moy_link_web_queue(size_t n);

// The page's device channel (moy_dev_web.c, its header the contract): the
// kinds the /live probe named ("name:packet:state" each, split by ';'), one
// 'd' plaintext the board sent, the socket opened or closed, and its counts.
typedef struct {
    uint32_t kinds, rows, opens, up, down, records, events, dropped;
    // a call's round trip, its queueing to the board's answer back here (the
    // worker's frame boundaries included): how many, and their least, most,
    // sum and last, microseconds
    uint32_t timed, rtt_min, rtt_max, rtt_sum, rtt_last;
} moy_dev_web_info_t;
void moy_dev_web_kinds(const char *spec, size_t n);
void moy_dev_web_give(const uint8_t *p, size_t n);
void moy_dev_web_socket(int on);
void moy_dev_web_info(moy_dev_web_info_t *out);
// The page's half of the apps' messages (moy_svc_web.c, its header the
// contract): one 'm' plaintext the board sent, the socket opened or closed,
// the stand-ins' messages queued (before each take), and its counts.
void moy_svc_web_give(const uint8_t *p, size_t n);
void moy_svc_web_socket(int on);
void moy_svc_web_pump(void);
void moy_svc_web_stats(uint32_t *apps, uint32_t *up, uint32_t *down, uint32_t *dropped);
// The apps whose services run on the board (its 'H', while the socket is
// open), ',' between, into `out` (cap bytes): their length.
size_t moy_svc_web_served(char *out, size_t cap);
// The board's budget for its apps' services, as its 'H' said: 1 and the
// KiB it gives them and the KiB free, or 0 where it sets none.
int moy_svc_web_budget(uint32_t *kib, uint32_t *free_kib);
// The board's report of its RAM, as its 'H' said ("" none): its length.
size_t moy_svc_web_report(char *out, size_t cap);
#endif

#if (defined(MOY_NET_LIVE) && MOY_NET_LIVE) || (defined(MOY_NET_LIVE_PAGE) && MOY_NET_LIVE_PAGE)
// An app's prefs rows shared by its service on the board and its windows
// on the page (moy_svc_prefs.c, its header the contract): the stores they
// are in (the apps' prefs, moy_settings.h's THE APPS' PREFS: the kernel's on
// a board; NULL: none cross), a session's start (the
// board forgets what was agreed, the page scans again), the rows of `apps`
// taken as agreed (the page, at the board's 'H'), the rows changed since
// the last scan sent as 'P' plaintexts through `say` (0, -1 when a say
// failed), a 'P' plaintext taken, and the rows sent and taken.
struct moy_prefs;
void moy_svc_prefs_rows(struct moy_prefs *rows);
// The table made now (THE TABLE, moy_svc_prefs.c): the board's, as it first
// serves an app, so a page's session never makes it mid-heap. 0 where it
// could not be.
int moy_svc_prefs_make(void);
void moy_svc_prefs_start(int board);
void moy_svc_prefs_baseline(const char *const *apps, int napps);
int moy_svc_prefs_scan(const char *const *apps, int napps, uint8_t *buf, size_t cap,
                       int (*say)(void *, uint8_t *, size_t), void *ctx);
void moy_svc_prefs_give(const uint8_t *p, size_t n, const char *const *apps, int napps);
void moy_svc_prefs_stats(uint32_t *sent, uint32_t *took);
#endif

#endif

#endif // MOY_LINK_H
