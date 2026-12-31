// The radio link's owner (moy_link.h).

#include "moy_platform.h"

#include "moy_kmem.h"

#include "moy_link.h"

// The radio half; the ring is moy_link.h's, inline, so a build that compiles
// this file twice (the port links usermods into the elf and into main) never
// sees it defined twice.

#if defined(MOY_NET_LINK) && MOY_NET_LINK

#include "sdkconfig.h"
#include "esp_heap_caps.h"
#include "esp_now.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "moy_radio.h"
#include "moy_tasks.h"

// The ring and the latch over it: the WiFi task's callback writes, the frame
// reads, and neither holds the latch for more than one record's copy. The
// ring's bytes are PSRAM by the kernel's rule; the statics are the kernel's,
// so a VM stop or a soft reset leaves the callback a live ring.
static moy_link_ring_t s_ring;
static portMUX_TYPE s_latch = portMUX_INITIALIZER_UNLOCKED;
static int s_up;
// The records' signals, in the link's block below: 64 entries, each naming
// the record it belongs to by its number among the ring's puts, so a
// record put while the entries were full (more than 64 waiting) reads no
// signal rather than a later record's. A frame with no `rx_ctrl` (a C6
// shim without RSSI) records `has = 0`, so callers see None.
#define RSSI_CAP 64u
static uint8_t s_rssi_head, s_rssi_n;
static uint16_t s_rssi_put, s_rssi_got;   // records put, records taken
static int8_t s_last_rssi;
static bool s_last_has;

// THE SERVICE (docs/os_2026-11/between_apps.md §6, #350). Every frame the
// link sends goes on one of moy_radio.h's two lanes under the latch, and the
// service's task hands the radio the frame the lanes choose: woken by a
// send, by a frame heard that a reply answers (the callback peeks every
// frame), and by the real-time lane's resend clock. It runs on core 0 above
// lwIP's task (and below the WiFi driver's), so a TCP burst never holds a
// match's input, and it is the radio's one sender, which the P4s' C6 shim
// asks of esp_now_send. It is made at the link's first start and lives for
// good, idle while the link is down; its stack is PSRAM (moy_tasks.h's RADIO
// row): it touches no flash and the radio copies every frame it is handed.
// The lanes, their ring, the frame the task hands out and the RSSI ring are
// one block made with the receive ring and given back with it at the stop
// (the lanes' counts go with it), so the link's statics are a few words: a
// C3 Zero pins its static DRAM.
#ifdef MOY_HAS_PSRAM
#define LINK_QUEUE (16u * 1024u)        // the reliable lane's ring: eleven v2 frames
#else
#define LINK_QUEUE (4u * 1024u)         // internal SRAM: two v2 frames, sixteen v1
#endif
typedef struct {
    moy_radio_t lanes;
    uint8_t queue[LINK_QUEUE];
    uint8_t tx[MOY_LINK_MAX];           // the frame the task hands the radio
    int8_t rssi_val[RSSI_CAP];
    uint8_t rssi_has[RSSI_CAP];
    uint16_t rssi_seq[RSSI_CAP];        // the record's number (s_rssi_put's)
    // The station's power (moy_link_quiet): asked for, and the radio's --
    // low, and the ceiling it goes back to, 0 where the low one took nothing
    // off it.
    volatile bool quiet;
    bool low;
    int8_t ceiling;
} lane_block_t;
static lane_block_t *s_lb;
static TaskHandle_t s_task;
static int (*s_peek)(const uint8_t *, size_t, struct moy_radio_rt *);
static volatile bool s_busy;            // the task holds a frame between next and sent
static bool s_rt_off;                   // moy_link_realtime(false)
static volatile uint32_t s_rt_at;       // the last real-time packet put, ms | 1; 0: none

static void power(lane_block_t *lb, bool low) {
    int8_t q = 0;
    if (low) {
        bool less = esp_wifi_get_max_tx_power(&q) == ESP_OK && q > MOY_LINK_QUIET
                    && esp_wifi_set_max_tx_power(MOY_LINK_QUIET) == ESP_OK;
        lb->ceiling = less ? q : 0;
    } else if (lb->ceiling != 0) {
        (void)esp_wifi_set_max_tx_power(lb->ceiling);
        lb->ceiling = 0;
    }
    lb->low = low;
}

static uint32_t now_ms(void) {
    return (uint32_t)moy_now_ms();
}

static void radio_task(void *arg) {
    (void)arg;
    uint8_t mac[6];
    for (;;) {
        uint32_t now = now_ms();
        uint32_t n = 0;
        int lane = MOY_RADIO_NONE;
        uint32_t wait = UINT32_MAX;
        uint8_t *tx = NULL;
        portENTER_CRITICAL(&s_latch);
        if (s_up && s_lb != NULL) {
            tx = s_lb->tx;
            lane = moy_radio_next(&s_lb->lanes, now, mac, tx, MOY_LINK_MAX, &n);
            wait = lane != MOY_RADIO_NONE ? 0u : moy_radio_wait_ms(&s_lb->lanes, now);
        }
        bool turn = lane == MOY_RADIO_NONE && tx != NULL && s_lb->quiet != s_lb->low;
        s_busy = lane != MOY_RADIO_NONE || turn;
        portEXIT_CRITICAL(&s_latch);
        if (turn) {
            power(s_lb, !s_lb->low);     // s_busy holds the block
            s_busy = false;
            continue;
        }
        if (lane != MOY_RADIO_NONE) {
            bool ok = esp_now_send(mac, tx, n) == ESP_OK;
            portENTER_CRITICAL(&s_latch);
            moy_radio_sent(&s_lb->lanes, lane, ok, now);
            s_busy = false;
            portEXIT_CRITICAL(&s_latch);
            if (!ok) {
                vTaskDelay(1);          // the radio's buffers are full: a tick
            }
            continue;
        }
        if (wait == 0u) {
            vTaskDelay(1);
            continue;
        }
        (void)ulTaskNotifyTake(pdTRUE, wait == UINT32_MAX ? portMAX_DELAY : moy_ticks_by(wait));
    }
}

// The task ended with the link, which holds no control block (internal SRAM)
// between two: a stop's, once the radio calls nothing here and the task has
// no frame in hand, and a start's that failed.
static void task_end(void) {
    TaskHandle_t t = s_task;
    s_task = NULL;
    if (t != NULL) {
        moy_task_delete(MOY_TASK_RADIO, t);
    }
}

static void wake(void) {
    if (s_task != NULL) {
        xTaskNotifyGive(s_task);
    }
}

#if !CONFIG_SOC_WIFI_SUPPORTED
// A SoC without a radio hands its frames to ESP-Hosted's slave from a queue
// of its own (native/p4/moy_c6): esp_now_send returns before the frame has
// left, an RPC (~10 ms) later.
bool moy_c6_tx_idle(void);
#pragma weak moy_c6_tx_idle
#endif

static bool radio_idle(void) {
#if !CONFIG_SOC_WIFI_SUPPORTED
    return moy_c6_tx_idle == NULL || moy_c6_tx_idle();
#else
    return true;
#endif
}

// Until the lanes have handed the radio all they hold, and a hosted radio
// its slave (a frame before a channel or rate move, or a stop's BYE), at
// most FLUSH_US: on a SoC's own radio the task runs on the other core above
// the VM and this is a few microseconds of yields; a hosted radio's queue
// drains an RPC a batch.
#define FLUSH_US 40000
static void flush(void) {
    int64_t end = moy_now_us() + FLUSH_US;
    wake();
    for (;;) {
        portENTER_CRITICAL(&s_latch);
        bool idle = s_lb == NULL || (moy_radio_idle(&s_lb->lanes) && !s_busy);
        portEXIT_CRITICAL(&s_latch);
        if ((idle && radio_idle()) || !s_up || moy_now_us() > end) {
            return;
        }
        if (idle) {
            vTaskDelay(1);              // the slave's RPC: a tick, not a spin
        } else {
            taskYIELD();
        }
    }
}

void moy_link_peek(int (*peek)(const uint8_t *p, size_t n, struct moy_radio_rt *out)) {
    s_peek = peek;
}

void moy_link_realtime(bool on) {
    s_rt_off = !on;
}

bool moy_link_match(void) {
    uint32_t at = s_rt_at;
    return at != 0 && s_up && (uint32_t)(moy_now_us() / 1000) - at < MOY_LINK_MATCH_MS;
}

void moy_link_lanes(moy_link_lanes_t *out) {
    memset(out, 0, sizeof(*out));
    portENTER_CRITICAL(&s_latch);
    if (s_lb != NULL) {
        const moy_radio_t *l = &s_lb->lanes;
        out->rt_puts = l->rt_puts;
        out->rt_sent = l->rt_sent;
        out->rt_replaced = l->rt_replaced;
        out->rt_replies = l->rt_replies;
        out->rt_resent = l->rt_resent;
        out->rt_failed = l->rt_failed;
        out->rel_sent = l->rel_sent;
        out->rel_full = l->rel_full;
        out->rel_failed = l->rel_failed;
    }
    portEXIT_CRITICAL(&s_latch);
}

static void on_recv(const esp_now_recv_info_t *info, const uint8_t *data,
                    int len) {
    if (info == NULL || data == NULL || len < 0) {
        return;
    }
    bool has = info->rx_ctrl != NULL;
    int8_t rssi = has ? (int8_t)info->rx_ctrl->rssi : 0;
    moy_radio_rt_t rt;
    bool polls = s_peek != NULL && !s_rt_off && s_peek(data, (size_t)len, &rt);
    int reply = 0;
    portENTER_CRITICAL(&s_latch);
    if (moy_link_ring_put(&s_ring, info->src_addr, data, (uint32_t)len)) {
        uint16_t seq = s_rssi_put++;
        if (s_lb != NULL && s_rssi_n < RSSI_CAP) {
            unsigned at = (unsigned)(s_rssi_head + s_rssi_n) % RSSI_CAP;
            s_lb->rssi_val[at] = rssi;
            s_lb->rssi_has[at] = has ? 1u : 0u;
            s_lb->rssi_seq[at] = seq;
            s_rssi_n++;
        }
    }
    if (polls) {
        reply = s_lb != NULL && moy_radio_heard(&s_lb->lanes, &rt, now_ms());
    }
    portEXIT_CRITICAL(&s_latch);
    if (reply) {
        wake();
    }
}

// The ring off the latch, given back: a stop's, and a start's that failed.
static void ring_free(void) {
    portENTER_CRITICAL(&s_latch);
    uint8_t *buf = s_ring.buf;
    s_ring.buf = NULL;
    s_ring.cap = 0;
    s_ring.head = s_ring.used = 0;
    portEXIT_CRITICAL(&s_latch);
    moy_kfree(buf);
}

int moy_link_start(uint32_t rxbuf) {
    if (s_up) {
        return ESP_OK;
    }
    if (s_task == NULL && !moy_task_spawn(MOY_TASK_RADIO, radio_task, NULL, &s_task)) {
        s_task = NULL;
        return ESP_ERR_NO_MEM;
    }
    if (s_lb == NULL) {
        lane_block_t *lb = moy_kalloc(sizeof(lane_block_t), MOY_LIFE_KEPT, MOY_KMEM_PSRAM);
        if (lb == NULL) {
            task_end();
            return ESP_ERR_NO_MEM;
        }
        moy_radio_init(&lb->lanes, lb->queue, LINK_QUEUE);
        lb->quiet = lb->low = false;
        lb->ceiling = 0;
        portENTER_CRITICAL(&s_latch);
        s_lb = lb;
        portEXIT_CRITICAL(&s_latch);
    }
    if (s_ring.buf == NULL || s_ring.cap != rxbuf) {
        uint8_t *buf = moy_kalloc(rxbuf, MOY_LIFE_KEPT, MOY_KMEM_PSRAM);
        if (buf == NULL) {
            task_end();
            return ESP_ERR_NO_MEM;
        }
        uint8_t *old = s_ring.buf;
        portENTER_CRITICAL(&s_latch);
        moy_link_ring_init(&s_ring, buf, rxbuf);
        portEXIT_CRITICAL(&s_latch);
        moy_kfree(old);
    }
    // A radio that will not start (a C6 slave with no ESP-NOW shim) keeps no
    // ring: the start is retried whole, the ring with it.
    esp_err_t err = esp_now_init();
    if (err != ESP_OK) {
        ring_free();
        task_end();
        return err;
    }
    err = esp_now_register_recv_cb(on_recv);
    if (err != ESP_OK) {
        esp_now_deinit();
        ring_free();
        task_end();
        return err;
    }
    s_up = 1;
    return ESP_OK;
}

void moy_link_prime(void) {
    static bool primed;
    if (primed || s_up) {
        return;
    }
    primed = true;
    if (esp_now_init() == ESP_OK) {
        esp_now_deinit();
    }
}

void moy_link_stop(void) {
    if (!s_up) {
        return;
    }
    flush();
    esp_now_unregister_recv_cb();
    portENTER_CRITICAL(&s_latch);
    s_up = 0;
    portEXIT_CRITICAL(&s_latch);
    while (s_busy) {
        taskYIELD();                    // the task's one send in hand
    }
    if (s_lb->low) {
        power(s_lb, false);
    }
    esp_now_deinit();
    task_end();
    portENTER_CRITICAL(&s_latch);
    lane_block_t *lb = s_lb;
    s_lb = NULL;
    s_rssi_head = s_rssi_n = 0;
    s_rssi_put = s_rssi_got = 0;
    s_last_has = false;
    portEXIT_CRITICAL(&s_latch);
    // The ring goes with the match, made again at the next (moy_link_start),
    // so no block of it outlasts the page that started it.
    ring_free();
    moy_kfree(lb);
}

bool moy_wifi_txp_capped(void);   // the WiFi driver's (moy_net.h)

// THE BOARD'S RATE: a board whose OFDM frames its peers do not hear at its
// full power, where its 1 Mbps frames arrive, names MOY_LINK_DSSS 1 in its
// mpconfigboard.cmake (the XIAO ESP32-S3's: docs/netplay_v1.md §4).
#ifndef MOY_LINK_DSSS
#define MOY_LINK_DSSS 0
#endif

// The PHY rate a frame leaves at, but on a station at its board's
// cap (moy_wifi_txp_capped: a Super Mini's mismatched antenna), whose
// frames above 1 Mbps its peers do not hear, or on a board that names
// MOY_LINK_DSSS: that one sends at 1 Mbps, whatever a match or a beam asks
// (docs/netplay_v1.md §4).
int moy_link_rate(int rate) {
    flush();
    if (MOY_LINK_DSSS || moy_wifi_txp_capped()) {
        rate = WIFI_PHY_RATE_1M_L;
    }
    return esp_wifi_config_espnow_rate(WIFI_IF_STA, (wifi_phy_rate_t)rate);
}

void moy_link_quiet(bool on) {
    portENTER_CRITICAL(&s_latch);
    bool turn = s_up && s_lb != NULL && s_lb->quiet != on;
    if (turn) {
        s_lb->quiet = on;
    }
    portEXIT_CRITICAL(&s_latch);
    if (turn) {
        wake();
    }
}

int moy_link_txpower(int set) {
    if (set > 0) {
        (void)esp_wifi_set_max_tx_power((int8_t)(set > 127 ? 127 : set));
    }
    int8_t q = 0;
    return esp_wifi_get_max_tx_power(&q) == ESP_OK ? (int)q : -1;
}

int moy_link_channel(int set) {
    wifi_ap_record_t ap;
    bool assoc = esp_wifi_sta_get_ap_info(&ap) == ESP_OK;
    if (set > 0 && !assoc) {
        flush();
        (void)esp_wifi_set_channel((uint8_t)set, WIFI_SECOND_CHAN_NONE);
    }
    uint8_t ch = 0;
    wifi_second_chan_t second;
    if (esp_wifi_get_channel(&ch, &second) != ESP_OK) {
        return 0;
    }
    return assoc ? -(int)ch : (int)ch;
}

void moy_link_mac(uint8_t mac[6]) {
    if (esp_wifi_get_mac(WIFI_IF_STA, mac) != ESP_OK) {
        memset(mac, 0, 6);
    }
}

int moy_link_add_peer(const uint8_t mac[6]) {
    if (esp_now_is_peer_exist(mac)) {
        return ESP_OK;
    }
    esp_now_peer_info_t p;
    memset(&p, 0, sizeof(p));
    memcpy(p.peer_addr, mac, 6);
    p.ifidx = WIFI_IF_STA;
    return esp_now_add_peer(&p);
}

#if !CONFIG_SOC_WIFI_SUPPORTED
// A SoC without a radio reaches one over ESP-Hosted (native/p4/moy_c6), which
// says how long a frame its slave carries; a build without it carries v1's.
uint32_t moy_c6_frame_max(void);
#pragma weak moy_c6_frame_max
#endif

uint32_t moy_link_frame_max(void) {
#if defined(ESP_NOW_MAX_DATA_LEN_V2) && CONFIG_SOC_WIFI_SUPPORTED
    return ESP_NOW_MAX_DATA_LEN_V2;
#else
    return moy_c6_frame_max != NULL ? moy_c6_frame_max() : ESP_NOW_MAX_DATA_LEN;
#endif
}

int moy_link_send(const uint8_t mac[6], const uint8_t *data, size_t len) {
    if (!s_up) {
        return ESP_ERR_ESPNOW_NOT_INIT;
    }
    if (len == 0 || len > moy_link_frame_max()) {
        return ESP_ERR_ESPNOW_ARG;
    }
    moy_radio_rt_t rt;
    bool real = s_peek != NULL && !s_rt_off && s_peek(data, len, &rt);
    portENTER_CRITICAL(&s_latch);
    int took = !s_up || s_lb == NULL ? 0
               : real ? moy_radio_put_rt(&s_lb->lanes, mac, data, len, &rt)
                      : moy_radio_put(&s_lb->lanes, mac, data, len);
    portEXIT_CRITICAL(&s_latch);
    if (real) {
        s_rt_at = (uint32_t)(moy_now_us() / 1000) | 1u;
    }
    if (!took) {
        return s_up ? ESP_ERR_ESPNOW_NO_MEM : ESP_ERR_ESPNOW_NOT_INIT;
    }
    wake();
    return ESP_OK;
}

int moy_link_recv(uint8_t mac[6], uint8_t *data, uint32_t cap) {
    portENTER_CRITICAL(&s_latch);
    int n = moy_link_ring_get(&s_ring, mac, data, cap);
    s_last_has = false;
    if (n >= 0) {
        uint16_t seq = s_rssi_got++;
        if (s_rssi_n > 0 && s_lb != NULL && s_lb->rssi_seq[s_rssi_head] == seq) {
            s_last_has = s_lb->rssi_has[s_rssi_head] != 0u;
            s_last_rssi = s_lb->rssi_val[s_rssi_head];
            s_rssi_head = (uint8_t)((s_rssi_head + 1u) % RSSI_CAP);
            s_rssi_n--;
        }
    }
    portEXIT_CRITICAL(&s_latch);
    return n;
}

bool moy_link_last_rssi(int8_t *out) {
    if (!s_last_has) {
        return false;
    }
    if (out != NULL) {
        *out = s_last_rssi;
    }
    return true;
}

void moy_link_stats(moy_link_stats_t *s) {
    portENTER_CRITICAL(&s_latch);
    s->rx = s_ring.rx;
    s->drops = s_ring.drops;
    s->peak = s_ring.peak;
    s->cap = s_ring.cap;
    s->used = s_ring.used;
    portEXIT_CRITICAL(&s_latch);
    s->up = s_up;
}

#endif
