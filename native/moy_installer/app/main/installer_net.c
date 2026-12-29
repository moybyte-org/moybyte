// The installer's network source (native/moy_installer/README.md section
// 2): the OS's request, the network the OS saved, and the image streamed
// through the OS's own client.
//
// THE REQUEST is the manifest the OS fetched and judged, kept in NVS
// (namespace moy_inst, key want) so a power cut keeps it; it is forgotten
// only once the boot points at the image it named.
//
// THE NETWORK is the OS's saved list, wifi.json beside the store, read and
// never written: on the card where the OS's store is the card's
// (moybyte/wifi.json), else on the internal LittleFS (moy/wifi.json, the
// "vfs" partition or, where the table lists none, the flash past the last
// partition, as MicroPython's port registers it). Its networks are tried in
// order, the last joined first, as the OS's autoconnect does.
//
// THE CHANNEL'S MANIFEST (moy_install.h, THE CHANNEL'S IMAGE) is fetched
// from the url the OS's own override names (update/ota.json in the store's
// update directory, on the card where the store is the card's) for the
// installer's channel, else the release's.
//
// THE STREAM is moy_httpc with MOY_HTTPC_SIGNED: TLS without a certificate
// check, the signed manifest and the image's SHA-256 doing the work. A read
// that fails reconnects and asks for the rest with a range request.

#include "moy_platform.h"

#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "esp_event.h"
#include "esp_flash.h"
#include "esp_netif.h"
#include "esp_partition.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/task.h"
#include "nvs.h"

#include "installer.h"
#include "lfs2.h"
#include "moy_install.h"
#include "moy_json.h"
#include "moy_net.h"
#include "moy_ota.h"

#define NVS_NS "moy_inst"
#define NVS_WANT "want"
#define WIFI_JSON_MAX 4096
#define JOIN_MS 20000
#define JOIN_TRIES 2
#define RESUMES 5
#define AGENT "moybyte-installer/" MOY_INSTALLER_BOARD
#ifndef MOY_INSTALLER_CHANNEL
#define MOY_INSTALLER_CHANNEL "stable"
#endif

// ---- the request ---------------------------------------------------------------------

int net_request(char *manifest, size_t cap, size_t *n) {
    nvs_handle_t h;
    if (nvs_open(NVS_NS, NVS_READONLY, &h) != ESP_OK) {
        return 0;
    }
    size_t len = cap;
    esp_err_t e = nvs_get_blob(h, NVS_WANT, manifest, &len);
    nvs_close(h);
    if (e != ESP_OK) {
        return 0;
    }
    *n = len;
    return 1;
}

void net_forget(void) {
    nvs_handle_t h;
    if (nvs_open(NVS_NS, NVS_READWRITE, &h) == ESP_OK) {
        nvs_erase_key(h, NVS_WANT);
        nvs_commit(h);
        nvs_close(h);
    }
}

// ---- the saved networks ------------------------------------------------------------

static char s_wifi[WIFI_JSON_MAX];

static int lfs_read(const struct lfs2_config *c, lfs2_block_t b, lfs2_off_t off, void *buf,
                    lfs2_size_t n) {
    const esp_partition_t *p = c->context;
    return esp_partition_read(p, (size_t)b * c->block_size + off, buf, n) == ESP_OK ? 0
                                                                                 : LFS2_ERR_IO;
}

static int lfs_ro(const struct lfs2_config *c, lfs2_block_t b, lfs2_off_t off,
                  const void *buf, lfs2_size_t n) {
    (void)c, (void)b, (void)off, (void)buf, (void)n;
    return LFS2_ERR_IO;             // read-only: the store is the OS's
}

static int lfs_noerase(const struct lfs2_config *c, lfs2_block_t b) {
    (void)c, (void)b;
    return LFS2_ERR_IO;
}

static int lfs_sync(const struct lfs2_config *c) {
    (void)c;
    return 0;
}

// The OS's internal store's partition: "vfs", or the flash past the table's
// last partition (MicroPython's port's rule, registered the same way).
static const esp_partition_t *vfs_part(void) {
    const esp_partition_t *p = esp_partition_find_first(ESP_PARTITION_TYPE_DATA,
                                                        ESP_PARTITION_SUBTYPE_ANY, "vfs");
    if (p != NULL) {
        return p;
    }
    size_t end = 0;
    esp_partition_iterator_t it = esp_partition_find(ESP_PARTITION_TYPE_ANY,
                                                     ESP_PARTITION_SUBTYPE_ANY, NULL);
    for (; it != NULL; it = esp_partition_next(it)) {
        const esp_partition_t *q = esp_partition_get(it);
        if (q->address + q->size > end) {
            end = q->address + q->size;
        }
    }
    if (end == 0 || esp_flash_default_chip->size <= end
        || esp_partition_register_external(esp_flash_default_chip, end,
                                           esp_flash_default_chip->size - end, "vfs",
                                           ESP_PARTITION_TYPE_DATA,
                                           ESP_PARTITION_SUBTYPE_DATA_FAT, &p) != ESP_OK) {
        return NULL;
    }
    return p;
}

// `path` from the internal LittleFS, with the OS's geometry
// (native/moy_store/moy_kvfs.c): 0 and its length, or -1.
static int flash_file(const char *path, char *buf, size_t cap, size_t *n) {
    static uint8_t rd[32], pr[32], look[32], fbuf[128];
    const esp_partition_t *p = vfs_part();
    if (p == NULL) {
        return -1;
    }
    struct lfs2_config c = {
        .context = (void *)p, .read = lfs_read, .prog = lfs_ro, .erase = lfs_noerase,
        .sync = lfs_sync, .read_size = 32, .prog_size = 32, .block_size = 4096,
        .block_count = 0, .block_cycles = 100, .cache_size = 128, .lookahead_size = 32,
        .read_buffer = rd, .prog_buffer = pr, .lookahead_buffer = look,
    };
    lfs2_t lfs;
    if (lfs2_mount(&lfs, &c) < 0) {
        return -1;
    }
    lfs2_file_t f;
    struct lfs2_file_config fc = {.buffer = fbuf};
    int rc = -1;
    if (lfs2_file_opencfg(&lfs, &f, path, LFS2_O_RDONLY, &fc) >= 0) {
        lfs2_ssize_t got = lfs2_file_read(&lfs, &f, buf, cap);
        if (got >= 0) {
            *n = (size_t)got;
            rc = 0;
        }
        lfs2_file_close(&lfs, &f);
    }
    lfs2_unmount(&lfs);
    return rc;
}

// The saved list's text: 0, or -1 when neither store has one.
static int saved(size_t *n) {
    if (card_file("moybyte/wifi.json", s_wifi, sizeof(s_wifi), n) == 0) {
        return 0;
    }
    return flash_file("moy/wifi.json", s_wifi, sizeof(s_wifi), n);
}

// ---- the station ---------------------------------------------------------------------

#define GOT_IP BIT0
#define LOST BIT1

static EventGroupHandle_t s_ev;
static volatile int s_reason;
static bool s_up;

static void on_event(void *arg, esp_event_base_t base, int32_t id, void *data) {
    (void)arg;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        s_reason = ((wifi_event_sta_disconnected_t *)data)->reason;
        s_up = false;
        xEventGroupSetBits(s_ev, LOST);
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        xEventGroupSetBits(s_ev, GOT_IP);
    }
}

static int station(void) {
    static int done = -1;
    if (done >= 0) {
        return done;
    }
    done = 1;
    s_ev = xEventGroupCreate();
    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    if (s_ev == NULL || esp_netif_init() != ESP_OK || esp_event_loop_create_default() != ESP_OK
        || esp_netif_create_default_wifi_sta() == NULL || esp_wifi_init(&cfg) != ESP_OK
        || esp_wifi_set_storage(WIFI_STORAGE_RAM) != ESP_OK
        || esp_wifi_set_mode(WIFI_MODE_STA) != ESP_OK
        || esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, on_event, NULL) != ESP_OK
        || esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, on_event, NULL) != ESP_OK
        || esp_wifi_start() != ESP_OK) {
        return done;
    }
    done = 0;
    return done;
}

static const char *reason_text(int r) {
    switch (r) {
    case WIFI_REASON_NO_AP_FOUND:
    case WIFI_REASON_BEACON_TIMEOUT:
        return "the saved network is not in reach";
    case WIFI_REASON_AUTH_FAIL:
    case WIFI_REASON_4WAY_HANDSHAKE_TIMEOUT:
    case WIFI_REASON_HANDSHAKE_TIMEOUT:
    case WIFI_REASON_MIC_FAILURE:
    case WIFI_REASON_CONNECTION_FAIL:
        return "the saved network did not take its password";
    }
    return "the saved network did not answer";
}

int net_up(const char **why) {
    if (s_up) {
        return 0;
    }
    size_t n;
    if (saved(&n) != 0) {
        *why = "no saved network";
        return -1;
    }
    const char *o = moy_json_ws(s_wifi, s_wifi + n), *oe = moy_json_value(o, s_wifi + n, 0);
    const char *v, *ve;
    if (oe == NULL || !moy_json_get(o, oe, "networks", &v, &ve)) {
        *why = "no saved network";
        return -1;
    }
    if (station() != 0) {
        *why = "the radio did not start";
        return -1;
    }
    *why = "no saved network";
    moy_json_iter_t it;
    moy_json_iter(&it, v, ve);
    const char *k, *ke, *e, *ee;
    while (moy_json_next(&it, &k, &ke, &e, &ee)) {
        const char *s, *se, *p = NULL, *pe = NULL;
        if (!moy_json_get(e, ee, "ssid", &s, &se) || moy_json_kind(s, se) != MOY_JSON_STR) {
            continue;
        }
        wifi_config_t wc;
        memset(&wc, 0, sizeof(wc));
        moy_json_strcut(s, se, (char *)wc.sta.ssid, sizeof(wc.sta.ssid) - 1);
        if (moy_json_get(e, ee, "password", &p, &pe) && moy_json_kind(p, pe) == MOY_JSON_STR) {
            moy_json_strcut(p, pe, (char *)wc.sta.password, sizeof(wc.sta.password) - 1);
        }
        // A join the network did not answer is made twice: a C6 just brought
        // up over ESP-Hosted lost its first association (reason 8) on glass.
        for (int t = 0; t < JOIN_TRIES; t++) {
            inst_log("joining a saved network");  // unnamed: people paste this log
            xEventGroupClearBits(s_ev, GOT_IP | LOST);
            s_reason = 0;
            if (esp_wifi_set_config(WIFI_IF_STA, &wc) != ESP_OK || esp_wifi_connect() != ESP_OK) {
                *why = "the radio did not take the network";
                break;
            }
            EventBits_t b = xEventGroupWaitBits(s_ev, GOT_IP | LOST, pdTRUE, pdFALSE,
                                                pdMS_TO_TICKS(JOIN_MS));
            if (b & GOT_IP) {
                s_up = true;
                inst_log("joined");
                return 0;
            }
            esp_wifi_disconnect();
            *why = (b & LOST) ? reason_text(s_reason) : "the saved network did not answer";
            inst_log("join: %s (reason %d)", *why, s_reason);
            if (strcmp(*why, "the saved network did not answer") != 0) {
                break;                      // a password or a network out of reach: once
            }
        }
    }
    return -1;
}

// ---- the stream ----------------------------------------------------------------------

static int s_h;
static char s_url[512];
static uint32_t s_at;               // bytes of the image read so far
static uint32_t s_len;              // the image's length and ETag, as first served
static char s_etag[MOY_HTTPC_ETAG];

static int open_at(uint32_t start, uint32_t *clen, const char **why) {
    int status = 0;
    uint32_t len = 0;
    int h = moy_httpc_open_from(s_url, AGENT, MOY_HTTPC_SIGNED, start, &status, &len);
    if (h <= 0) {
        *why = "the update server did not answer";
        return -1;
    }
    if (status != (start ? 206 : 200)) {
        moy_httpc_close(h);
        *why = "the update server refused the image";
        inst_log("http %d at %lu", status, (unsigned long)start);
        return -1;
    }
    char tag[MOY_HTTPC_ETAG];
    moy_httpc_etag(h, tag);
    if (start == 0) {
        s_len = len;
        memcpy(s_etag, tag, sizeof(tag));
    } else if (!moy_httpc_rest_of(h, start, s_len)
               || (tag[0] != 0 && s_etag[0] != 0 && strcmp(tag, s_etag) != 0)) {
        moy_httpc_close(h);
        *why = "the image on the update server changed";
        return -1;
    }
    s_h = h;
    if (clen != NULL) {
        *clen = len;
    }
    return 0;
}

void net_close(void) {
    if (s_h > 0) {
        moy_httpc_close(s_h);
        s_h = 0;
    }
}

int net_open(const char *manifest, size_t n, uint32_t *len, const char **why) {
    const char *o = moy_json_ws(manifest, manifest + n), *oe = moy_json_value(o, manifest + n, 0);
    const char *v, *ve;
    if (oe == NULL || !moy_json_get(o, oe, "url", &v, &ve) || moy_json_kind(v, ve) != MOY_JSON_STR
        || moy_json_strlen(v, ve) >= sizeof(s_url)) {
        *why = "the request names no image";
        return -1;
    }
    s_url[moy_json_strcut(v, ve, s_url, sizeof(s_url) - 1)] = 0;
    net_close();
    s_at = 0;
    if (moy_httpc_init() != 0) {
        *why = "no memory for the client";
        return -1;
    }
    return open_at(0, len, why);
}

int net_read(uint32_t off, uint8_t *buf, size_t n) {
    if (off != s_at) {
        return -1;                  // a stream is read once, in order
    }
    size_t got = 0;
    int resumes = 0;
    while (got < n) {
        int r = s_h > 0 ? moy_httpc_read(s_h, buf + got, n - got) : -1;
        if (r > 0) {
            got += (size_t)r;
            continue;
        }
        // Ended early or failed: once more from here, after the link is back.
        net_close();
        if (++resumes > RESUMES) {
            inst_log("download stopped at %lu", (unsigned long)(s_at + got));
            return -1;
        }
        vTaskDelay(moy_ticks(1000u * (uint32_t)resumes));
        const char *why = "";
        if (net_up(&why) != 0 || open_at(s_at + (uint32_t)got, NULL, &why) != 0) {
            inst_log("resume at %lu: %s", (unsigned long)(s_at + got), why);
            continue;
        }
        inst_log("resumed at %lu", (unsigned long)(s_at + got));
    }
    s_at += (uint32_t)n;
    return 0;
}

// ---- the channel's manifest ----------------------------------------------------------

int net_offer(char *manifest, size_t cap, size_t *n, const char **why) {
    static char url[512], cfg[1024];
    size_t got = 0;
    if ((card_file("update/ota.json", cfg, sizeof(cfg), &got) == 0
         || flash_file("moy/update/ota.json", cfg, sizeof(cfg), &got) == 0)
        && moy_install_channel_url(cfg, got, MOY_INSTALLER_CHANNEL, url, sizeof(url)) == 0) {
        inst_log("channel %s: %s (update/ota.json)", MOY_INSTALLER_CHANNEL, url);
    } else {
        moy_ota_release_url(url, sizeof(url), MOY_INSTALLER_CHANNEL, MOY_INSTALLER_BOARD);
        inst_log("channel %s: %s", MOY_INSTALLER_CHANNEL, url);
    }
    if (moy_httpc_init() != 0) {
        *why = "no memory for the client";
        return -1;
    }
    int status = 0;
    char *body = NULL;
    size_t len = 0;
    if (moy_httpc_get_ex(url, AGENT, MOY_HTTPC_SIGNED, cap, &status, &body, &len) != 0) {
        *why = "the update server did not answer";
        return -1;
    }
    if (status != 200) {
        moy_net_free(body);
        inst_log("http %d for the channel's manifest", status);
        if (status == 404 || status == 410) {
            *why = "the channel offers no update";
        } else {
            *why = "the update server refused the manifest";
        }
        return -1;
    }
    memcpy(manifest, body, len);
    moy_net_free(body);
    *n = len;
    return 0;
}
