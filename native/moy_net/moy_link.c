// The radio link's owner (moy_link.h).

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

// The ring and the latch over it: the WiFi task's callback writes, the frame
// reads, and neither holds the latch for more than one record's copy. The
// ring's bytes are PSRAM by the kernel's rule; the statics are the kernel's,
// so a VM stop or a soft reset leaves the callback a live ring.
static moy_link_ring_t s_ring;
static portMUX_TYPE s_latch = portMUX_INITIALIZER_UNLOCKED;
static int s_up;
// Parallel per-record RSSI ring aligned with `s_ring` puts/gets (64 entries).
// When the ring wraps or drops, `s_rssi_n` stays bounded; a frame with no
// `rx_ctrl` (C6 shim without RSSI yet) records `has = 0` so callers see None.
#define RSSI_CAP 64u
static int8_t s_rssi_val[RSSI_CAP];
static uint8_t s_rssi_has[RSSI_CAP];
static uint8_t s_rssi_head, s_rssi_n;
static int8_t s_last_rssi;
static bool s_last_has;

static void on_recv(const esp_now_recv_info_t *info, const uint8_t *data,
                    int len) {
    if (info == NULL || data == NULL || len < 0) {
        return;
    }
    bool has = info->rx_ctrl != NULL;
    int8_t rssi = has ? (int8_t)info->rx_ctrl->rssi : 0;
    portENTER_CRITICAL(&s_latch);
    if (moy_link_ring_put(&s_ring, info->src_addr, data, (uint32_t)len)) {
        if (s_rssi_n < RSSI_CAP) {
            unsigned at = (unsigned)(s_rssi_head + s_rssi_n) % RSSI_CAP;
            s_rssi_val[at] = rssi;
            s_rssi_has[at] = has ? 1u : 0u;
            s_rssi_n++;
        }
    }
    portEXIT_CRITICAL(&s_latch);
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
    if (s_ring.buf == NULL || s_ring.cap != rxbuf) {
        uint8_t *buf = moy_kalloc(rxbuf, MOY_KMEM_PSRAM);
        if (buf == NULL) {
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
        return err;
    }
    err = esp_now_register_recv_cb(on_recv);
    if (err != ESP_OK) {
        esp_now_deinit();
        ring_free();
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
    esp_now_unregister_recv_cb();
    esp_now_deinit();
    s_up = 0;
    portENTER_CRITICAL(&s_latch);
    s_rssi_head = s_rssi_n = 0;
    s_last_has = false;
    portEXIT_CRITICAL(&s_latch);
    // The ring goes with the match, made again at the next (moy_link_start),
    // so no block of it outlasts the page that started it.
    ring_free();
}

bool moy_wifi_txp_lowered(void);   // the WiFi driver's (moy_net.h)

// The PHY rate a frame leaves at, but on a station whose join lowered its
// power (moy_wifi_txp_lowered: a Super Mini's mismatched antenna), whose
// frames above 1 Mbps its peers do not hear: that one sends at 1 Mbps,
// whatever a match or a beam asks (docs/netplay_v1.md §4).
int moy_link_rate(int rate) {
    if (moy_wifi_txp_lowered()) {
        rate = WIFI_PHY_RATE_1M_L;
    }
    return esp_wifi_config_espnow_rate(WIFI_IF_STA, (wifi_phy_rate_t)rate);
}

int moy_link_channel(int set) {
    wifi_ap_record_t ap;
    bool assoc = esp_wifi_sta_get_ap_info(&ap) == ESP_OK;
    if (set > 0 && !assoc) {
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
    return esp_now_send(mac, data, len);
}

int moy_link_recv(uint8_t mac[6], uint8_t *data, uint32_t cap) {
    portENTER_CRITICAL(&s_latch);
    int n = moy_link_ring_get(&s_ring, mac, data, cap);
    if (n >= 0 && s_rssi_n > 0) {
        s_last_has = s_rssi_has[s_rssi_head] != 0u;
        s_last_rssi = s_rssi_val[s_rssi_head];
        s_rssi_head = (uint8_t)((s_rssi_head + 1u) % RSSI_CAP);
        s_rssi_n--;
    } else {
        s_last_has = false;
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
