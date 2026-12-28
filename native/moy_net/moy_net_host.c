// The host build's shim for runtime/host/net_binding.py: what moy_net.h keeps
// inline, exported for ctypes.

#include "moy_net.h"
#include "moy_rxref.h"

int moy_net_host_use_stored(size_t password_n, size_t stored_n) {
    return moy_wifi_use_stored(password_n, stored_n);
}

int moy_net_host_remember(int ok, const char *password, size_t password_n,
                          const char *stored, size_t stored_n) {
    return moy_wifi_remember(ok, password, password_n, stored, stored_n);
}

int moy_net_host_say_due(uint32_t since, uint32_t said) {
    return moy_wifi_say_due(since, said);
}

int moy_net_host_lost_line(char *out, size_t cap, uint32_t since, int why, int rssi) {
    return moy_wifi_lost_line(out, cap, since, why, rssi);
}

int moy_net_host_scan_count(int n, int cut) {
    return moy_wifi_scan_count(n, cut);
}

int moy_net_host_scan_errno(int n) {
    return moy_wifi_scan_errno(n);
}

unsigned moy_net_host_txp_start(unsigned kept) {
    return moy_wifi_txp_start(kept);
}

unsigned moy_net_host_txp_next(int reason, unsigned cur, int first, int search) {
    return moy_wifi_txp_next(reason, cur, first, search);
}

// The per-network table as the bytes a test holds (MOY_WIFI_TXP_SLOTS slots).
size_t moy_net_host_txp_table_size(void) {
    return sizeof(moy_wifi_txp_slot_t) * MOY_WIFI_TXP_SLOTS;
}

unsigned moy_net_host_txp_recall(const void *t, const char *ssid) {
    return moy_wifi_txp_recall((const moy_wifi_txp_slot_t *)t, ssid);
}

int moy_net_host_txp_learn(void *t, const char *ssid, unsigned txp) {
    return moy_wifi_txp_learn((moy_wifi_txp_slot_t *)t, ssid, txp);
}

// The packet references' slots, as the words a test holds.
void moy_net_host_rxref_init(uint32_t *freed) {
    moy_rxref_init(freed);
}

int moy_net_host_rxref_take(uint32_t *freed) {
    return moy_rxref_take(freed);
}

void moy_net_host_rxref_give(uint32_t *freed, int slot) {
    moy_rxref_give(freed, slot);
}

uint32_t moy_net_host_wifi_pause(uint32_t since, unsigned n) {
    return moy_wifi_pause(since, n);
}

// Which access point (moy_wifi_near_t), as the bytes a test holds.
size_t moy_net_host_near_size(void) {
    return sizeof(moy_wifi_near_t);
}

void moy_net_host_near_ask(void *n, int same, uint32_t now) {
    moy_wifi_near_ask((moy_wifi_near_t *)n, same, now);
}

// The attempt's way: 0 a sweep, else the last byte of the access point.
int moy_net_host_near_next(void *n, int match) {
    moy_wifi_near_t *p = (moy_wifi_near_t *)n;
    return moy_wifi_near_sweeps(p, match) ? 0 : p->ap[5];
}

void moy_net_host_near_joined(void *n, const char *ap, int ch, uint32_t now) {
    moy_wifi_near_joined((moy_wifi_near_t *)n, (const uint8_t *)ap, (uint8_t)ch, now);
}

void moy_net_host_near_lost(void *n, int was, int why, const char *ap) {
    moy_wifi_near_lost((moy_wifi_near_t *)n, was, why, (const uint8_t *)ap);
}

void moy_net_host_near_stalled(void *n) {
    moy_wifi_near_stalled((moy_wifi_near_t *)n);
}

// The join (moy_wifi_join_t) as the bytes a test holds.
size_t moy_net_host_join_size(void) {
    return sizeof(moy_wifi_join_t);
}

void moy_net_host_join_ask(void *j, const char *ssid, int fresh) {
    moy_wifi_join_ask((moy_wifi_join_t *)j, ssid, fresh);
}

int moy_net_host_join_on(void *j, const char *ssid, size_t n) {
    return moy_wifi_join_on((moy_wifi_join_t *)j, (const uint8_t *)ssid, n);
}

void moy_net_host_join_lost(void *j) {
    moy_wifi_join_lost((moy_wifi_join_t *)j);
}

void moy_net_host_join_drop(void *j) {
    ((moy_wifi_join_t *)j)->want = 0;
}

int moy_net_host_join_right(const void *j) {
    return moy_wifi_join_right((const moy_wifi_join_t *)j);
}

// -- what the image links beside the webhost, standing in for its tests ----------

#include <stdbool.h>
#include <stdio.h>
#include <string.h>

// What native/moy_web generates for an image (moy_web_blob.h): the host names no
// page unless a test does (moy_page_name), and its stamp, its loader and
// whether its console is online are a test's.
const unsigned char moy_web_named;
const unsigned char moy_web_want[32];
const unsigned char moy_web_pack_sha[32];
char moy_web_stamp[64];
unsigned char moy_web_online;
// A test's loader: room for the real one (gen_web_blob.loader_gz, about 17 KB
// gzipped) several times over; a larger one is refused, never cut.
unsigned char moy_web_loader[65536];
unsigned int moy_web_loader_len;

// The app folder whose prefs its service keeps (moy_sync_apply.c's
// moy_prefs_service_owns), as a test names it; "" none.
static char host_served[64];

void moy_net_host_serve_prefs(const char *id) {
    snprintf(host_served, sizeof(host_served), "%s", id ? id : "");
}

int moy_prefs_service_owns(const char *id, size_t n) {
    return host_served[0] && strlen(host_served) == n && memcmp(host_served, id, n) == 0;
}

void moy_net_host_stamp(const char *stamp) {
    snprintf(moy_web_stamp, sizeof(moy_web_stamp), "%s", stamp ? stamp : "");
}

int moy_net_host_loader(const unsigned char *gz, size_t n, int online) {
    if (n > sizeof(moy_web_loader)) {
        return -1;
    }
    memcpy(moy_web_loader, gz, n);
    moy_web_loader_len = (unsigned int)n;
    moy_web_online = online != 0;
    return 0;
}

// The panel feeder's drain (native/moy_flush), counted: every store touch the
// webhost makes waits out a band in flight first.
long moy_net_host_drains;

bool moy_flush_drain(void) {
    moy_net_host_drains++;
    return true;
}

// The companion radio's sink, standing in for native/p4/moy_c6: off unless a
// test turns it on; it records what it was given.
#include <stdlib.h>
#include <string.h>

int moy_net_host_c6_on;
int moy_net_host_c6_fail_at = -1;
int moy_net_host_c6_ver = -1;
uint8_t *moy_net_host_c6_data;
uint32_t moy_net_host_c6_n;
int moy_net_host_c6_ended, moy_net_host_c6_active, moy_net_host_c6_writes;

int moy_c6_ota_begin(void) {
    if (!moy_net_host_c6_on) {
        return 0x103;
    }
    free(moy_net_host_c6_data);
    moy_net_host_c6_data = malloc(4u << 20);
    moy_net_host_c6_n = 0;
    moy_net_host_c6_ended = 0;
    moy_net_host_c6_active = 0;
    moy_net_host_c6_writes = 0;
    return 0;
}

int moy_c6_ota_write(const void *p, size_t n) {
    if (moy_net_host_c6_writes++ == moy_net_host_c6_fail_at || n > 1500
        || moy_net_host_c6_n + n > (4u << 20)) {
        return 0x103;
    }
    memcpy(moy_net_host_c6_data + moy_net_host_c6_n, p, n);
    moy_net_host_c6_n += (uint32_t)n;
    return 0;
}

int moy_c6_ota_end(void) {
    moy_net_host_c6_ended = 1;
    return 0;
}

int moy_c6_ota_activate(void) {
    moy_net_host_c6_active = 1;
    return 0;
}

int moy_c6_version(void) {
    return moy_net_host_c6_ver;
}

// The kernel's link, standing in for the WiFi driver: an address in network
// order once a test says the link came up, 0 before.
uint32_t moy_net_host_link_ip;

int moy_net_link(uint32_t *ip) {
    *ip = moy_net_host_link_ip;
    return *ip != 0;
}

// No station dials on the host: a request never waits for one.
int moy_net_dialing(void) {
    return 0;
}

// THE NETWORK'S GATE (moy_net.h): the host's network is the machine's, open,
// unless a test models a station, whose link moy_net_host_link_ip is.
int moy_net_host_station;

int moy_net_online(void) {
    return !moy_net_host_station || moy_net_host_link_ip != 0;
}

// The board's pins, standing in for the Zero's: a table a test sets, the
// levels driven, and an input that reads its pull-up.
uint8_t moy_net_host_pins[16];
int moy_net_host_npins;
int moy_net_host_level[64];
int moy_net_host_mode[64];              // 0 untouched, 1 input, 2 output

int moy_gpio_pins(const uint8_t **pins) {
    *pins = moy_net_host_pins;
    return moy_net_host_npins;
}

int moy_gpio_drive(int pin, int level) {
    if (pin < 0 || pin >= 64) {
        return -1;
    }
    moy_net_host_mode[pin] = 2;
    moy_net_host_level[pin] = level;
    return 0;
}

void moy_gpio_reset(int pin) {
    if (pin >= 0 && pin < 64) {
        moy_net_host_mode[pin] = 0;
    }
}

int moy_gpio_sense(int pin) {
    if (pin < 0 || pin >= 64) {
        return -1;
    }
    if (moy_net_host_mode[pin] == 0) {
        moy_net_host_mode[pin] = 1;
        moy_net_host_level[pin] = 1;    // the pull-up
    }
    return moy_net_host_level[pin];
}
