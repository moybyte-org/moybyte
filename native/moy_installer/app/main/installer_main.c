// The installer: the factory partition's app (native/moy_installer/README.md).
// Its decisions are moy_install.c's; this file is their port onto ESP-IDF --
// the slot, the boot target, the sources (the PSRAM hand-off, the card), the
// boot count, the console and the screen.

#include <stdarg.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "driver/usb_serial_jtag.h"
#include "driver/usb_serial_jtag_vfs.h"
#include "esp_heap_caps.h"
#include "esp_image_format.h"
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "esp_partition.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "mbedtls/sha256.h"
#include "nvs.h"
#include "nvs_flash.h"

#include "installer.h"
#include "moy_install.h"
#include "moy_kmem.h"
#include "moy_net.h"
#include "moy_ota.h"

#define BOARD MOY_INSTALLER_BOARD
#define MANIFEST_MAX 4096
#define ERASE_STEP 0x100000u         // an erase call's span: the screen moves between them
#define POLL_MS 2000
#define NET_RETRY_MS 30000          // a network that could not be reached, tried again
#define NET_TRIES 3                  // ... this many times before a working slot boots back
#define NVS_NS "moy_inst"
#define NVS_GIVEN "given"

void inst_log(const char *fmt, ...) {
    char line[160];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(line, sizeof(line), fmt, ap);
    va_end(ap);
    printf("MOYINST %s\n", line);
    fflush(stdout);
}

static uint32_t ms(void) {
    return (uint32_t)(esp_timer_get_time() / 1000);
}

// ---- what the shared C needs of its hosts ------------------------------------------

#if !MOY_INSTALLER_HAS_NET
// moy_ota.c's three from its net layer, which a board with a network source
// links whole (native/moy_net/moy_net_port.c).
void *moy_net_alloc(size_t n) {
    return calloc(1, n);
}

void moy_net_free(void *p) {
    free(p);
}

void moy_net_sha256(const void *p, size_t n, uint8_t out[32]) {
    mbedtls_sha256(p, n, out, 0);
}
#endif

// moy_kmem.h's allocator for the shared C taken here: PSRAM where it asks
// for it and the board has it, else the internal heap.
void *moy_kalloc(size_t n, unsigned flags) {
    void *p = NULL;
    if (flags & MOY_KMEM_PSRAM) {
        p = heap_caps_malloc(n, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    }
    if (p == NULL) {
        p = heap_caps_malloc(n, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    }
    if (p != NULL && (flags & MOY_KMEM_ZERO)) {
        memset(p, 0, n);
    }
    return p;
}

void *moy_krealloc(void *p, size_t n, unsigned flags) {
    (void)flags;
    return heap_caps_realloc(p, n, MALLOC_CAP_8BIT);
}

void moy_kfree(void *p) {
    heap_caps_free(p);
}

// A board with a battery gauge defines this (1: too low to install); a board
// without one has no refusal.
int moy_installer_power_low(void) __attribute__((weak));

// ---- the sources --------------------------------------------------------------------

typedef struct {
    const char *name;
    moy_inst_want_t want;
    uint32_t len;
    bool net;                       // streamed from the network, else the card's
} source_t;

static source_t s_src;

// What was refused, so it is not judged again until it changes.
static uint32_t s_card_refused;     // card_tag() of a refused pair (0: none)

// The network's turn: not before s_net_next, and the tries this boot that
// could not reach it (a request whose slot still verifies boots it back
// after NET_TRIES: nothing was erased, and the OS forgets the request).
static uint32_t s_net_next;
static int s_net_failed;
static bool s_net_wanted;

static int src_read(void *ctx, uint32_t off, uint8_t *buf, size_t n) {
    (void)ctx;
    return s_src.net ? net_read(off, buf, n) : card_read(off, buf, n);
}

static void src_consume(void *ctx) {
    (void)ctx;
    if (s_src.net) {
        net_close();
        net_forget();
    } else {
        card_consume();
    }
}

static int judge(const char *text, size_t n) {
    char why[96] = "";
    if (moy_install_judge(text, n, BOARD, moy_ota_key(0), moy_ota_keys(), &s_src.want, why,
                          sizeof(why)) != 0) {
        inst_log("refused %s: %s", s_src.name, why);
        return -1;
    }
    return 0;
}

static int find_card(void) {
    static char text[MANIFEST_MAX];
    size_t n;
    const char *why = "";
    s_src.name = "card";
    if (card_find(text, sizeof(text), &n, &s_src.len, &why) != 1) {
        static const char *said;
        if (why != said) {
            inst_log("card: %s", why);
            said = why;
        }
        return 0;
    }
    if (card_tag() == s_card_refused) {
        return 0;
    }
    if (judge(text, n) != 0) {
        s_card_refused = card_tag();
        return 0;
    }
    return 1;
}

// The status line for a network that cannot be reached: what happened, and
// what else installs.
static void net_trouble(const char *why) {
    char line[96];
    snprintf(line, sizeof(line), "%c%s: use a card or a cable", why[0] - 32 * (why[0] >= 'a'),
             why + 1);
    screen_show(line, -1);
    s_net_failed++;
    s_net_next = ms() + NET_RETRY_MS;
}

// The OS's request, judged, with the station up and the image opened: 1.
static int find_net(void) {
    static char text[MANIFEST_MAX];
    size_t n;
    s_net_wanted = net_request(text, sizeof(text), &n);
    if (!s_net_wanted || (int32_t)(ms() - s_net_next) < 0) {
        return 0;
    }
    s_src.name = "network";
    if (judge(text, n) != 0) {
        net_forget();               // a request that does not judge is none
        s_net_wanted = false;
        return 0;
    }
    const char *why = "";
    screen_show("Joining the network", -1);
    if (net_up(&why) != 0) {
        inst_log("network: %s", why);
        net_trouble(why);
        return 0;
    }
    screen_show("Fetching the update", -1);
    uint32_t len = 0;
    if (net_open(text, n, &len, &why) != 0) {
        inst_log("network: %s", why);
        net_trouble(why);
        return 0;
    }
    s_src.net = true;
    s_src.len = len != 0 ? len : s_src.want.size;
    return 1;
}

// ---- the slot and the boot ---------------------------------------------------------

static const esp_partition_t *app(esp_partition_subtype_t sub) {
    return esp_partition_find_first(ESP_PARTITION_TYPE_APP, sub, NULL);
}

static const esp_partition_t *s_slot, *s_factory;
static mbedtls_sha256_context s_sha;
static int s_tenth;
static uint32_t s_shown;

static int op_erase(void *ctx, uint32_t off, uint32_t n) {
    (void)ctx;
    for (uint32_t at = 0; at < n; at += ERASE_STEP) {
        uint32_t k = n - at < ERASE_STEP ? n - at : ERASE_STEP;
        if (esp_partition_erase_range(s_slot, off + at, k) != ESP_OK) {
            return -1;
        }
        char line[48];
        snprintf(line, sizeof(line), "Making room %lu%%", (unsigned long)((uint64_t)(at + k) * 100 / n));
        screen_show(line, -1);
    }
    return 0;
}

static int op_write(void *ctx, uint32_t off, const uint8_t *buf, size_t n) {
    (void)ctx;
    return esp_partition_write(s_slot, off, buf, n) == ESP_OK ? 0 : -1;
}

static int op_read(void *ctx, uint32_t off, uint8_t *buf, size_t n) {
    (void)ctx;
    return esp_partition_read(s_slot, off, buf, n) == ESP_OK ? 0 : -1;
}

static int slot_verifies(void) {
    esp_partition_pos_t pos = {.offset = s_slot->address, .size = s_slot->size};
    esp_image_metadata_t meta;
    return esp_image_verify(ESP_IMAGE_VERIFY_SILENT, &pos, &meta) == ESP_OK;
}

static int op_verify(void *ctx, uint32_t len) {
    (void)ctx;
    (void)len;
    return slot_verifies() ? 0 : -1;
}

static int op_boot(void *ctx, int to) {
    (void)ctx;
    const esp_partition_t *p = to == MOY_INST_TO_SLOT ? s_slot : s_factory;
    if (esp_ota_get_boot_partition() != p || to == MOY_INST_TO_SLOT) {
        if (esp_ota_set_boot_partition(p) != ESP_OK) {
            return -1;
        }
    }
    return esp_ota_get_boot_partition() == p ? 0 : -1;
}

static int given_get(void) {
    nvs_handle_t h;
    uint8_t v = 1;                  // unread: no more boots, the safe side
    if (nvs_open(NVS_NS, NVS_READONLY, &h) == ESP_OK) {
        if (nvs_get_u8(h, NVS_GIVEN, &v) != ESP_OK) {
            v = 0;
        }
        nvs_close(h);
    } else {
        v = 0;                      // no namespace yet: nothing given
    }
    return v;
}

static int given_set(uint8_t v) {
    nvs_handle_t h;
    if (nvs_open(NVS_NS, NVS_READWRITE, &h) != ESP_OK) {
        return -1;
    }
    esp_err_t e = nvs_set_u8(h, NVS_GIVEN, v);
    if (e == ESP_OK) {
        e = nvs_commit(h);
    }
    nvs_close(h);
    return e == ESP_OK ? 0 : -1;
}

static int op_fresh(void *ctx) {
    (void)ctx;
    return given_set(0);
}

static int op_power_low(void *ctx) {
    (void)ctx;
    return moy_installer_power_low();
}

static void op_hash_start(void *ctx) {
    (void)ctx;
    mbedtls_sha256_init(&s_sha);
    mbedtls_sha256_starts(&s_sha, 0);
}

static void op_hash_add(void *ctx, const uint8_t *p, size_t n) {
    (void)ctx;
    mbedtls_sha256_update(&s_sha, p, n);
}

static void op_hash_end(void *ctx, uint8_t out[32]) {
    (void)ctx;
    mbedtls_sha256_finish(&s_sha, out);
    mbedtls_sha256_free(&s_sha);
}

static void op_progress(void *ctx, int stage, int permille) {
    (void)ctx;
    static const char *const WHAT[] = {"Checking the update", "Installing the update",
                                       "Checking what was written"};
    int tenth = stage * 11 + permille / 100;
    if (tenth != s_tenth) {
        s_tenth = tenth;
        inst_log("progress %d %d", stage, permille);
    }
    uint32_t now = ms();
    if (now - s_shown >= 250 || permille == 1000) {
        s_shown = now;
        screen_show(WHAT[stage], permille);
    }
}

// What the boot has: 1 installed (restart into the slot), 0 nothing to do.
static int run(void) {
    memset(&s_src, 0, sizeof(s_src));
    if (find_card() == 0 && find_net() == 0) {
        return 0;
    }
    static uint8_t buf[MOY_INST_CHUNK];
    moy_inst_ops_t o = {
        .slot_size = (uint32_t)s_slot->size,
        .stream = s_src.net,
        .src_read = src_read, .erase = op_erase, .write = op_write, .read = op_read,
        .verify = op_verify, .boot = op_boot, .consume = src_consume, .fresh = op_fresh,
        .power_low = moy_installer_power_low != NULL ? op_power_low : NULL,
        .hash_start = op_hash_start, .hash_add = op_hash_add, .hash_end = op_hash_end,
        .progress = op_progress, .buf = buf,
    };
    char why[96] = "";
    uint32_t t0 = ms();
    s_tenth = -1;
    int rc = moy_install_run(&o, &s_src.want, s_src.len, why, sizeof(why));
    if (rc == MOY_INST_DONE) {
        inst_log("installed %s %lu B in %lu ms", s_src.name, (unsigned long)s_src.len,
                 (unsigned long)(ms() - t0));
        return 1;
    }
    inst_log("%s %s: %s", rc == MOY_INST_REFUSED ? "refused" : "failed", s_src.name, why);
    if (s_src.net) {
        net_close();
        if (rc == MOY_INST_REFUSED) {
            net_forget();
        } else {
            net_trouble("the download did not finish");
        }
    } else {
        if (rc == MOY_INST_REFUSED) {
            s_card_refused = card_tag();
        }
        card_down();                // a card that failed a read is brought up afresh
    }
    screen_show(rc == MOY_INST_REFUSED ? "The update was refused" : "The update did not install",
                -1);
    return 0;
}

static int slot_state(void) {
    esp_ota_img_states_t st;
    if (esp_ota_get_state_partition(s_slot, &st) != ESP_OK) {
        return MOY_SLOT_NONE;
    }
    switch (st) {
    case ESP_OTA_IMG_NEW: return MOY_SLOT_NEW;
    case ESP_OTA_IMG_PENDING_VERIFY: return MOY_SLOT_PENDING;
    case ESP_OTA_IMG_VALID: return MOY_SLOT_VALID;
    case ESP_OTA_IMG_INVALID: return MOY_SLOT_INVALID;
    case ESP_OTA_IMG_ABORTED: return MOY_SLOT_ABORTED;
    default: return MOY_SLOT_NONE;
    }
}

// Nothing to install: back to the slot where the ladder says so, else wait.
static void settle(void) {
    int state = slot_state(), ok = slot_verifies(), given = given_get();
    int to = moy_install_settle(state, ok, given);
    static int said = -1;
    if (s_net_wanted && s_net_failed < NET_TRIES && to != MOY_SETTLE_WAIT) {
        return;                     // the network's turn first: the request is the OS's
    }
    if (to != MOY_SETTLE_WAIT) {
        if (to == MOY_SETTLE_RETRY && given_set((uint8_t)(given + 1)) != 0) {
            to = MOY_SETTLE_WAIT;
        } else if (op_boot(NULL, MOY_INST_TO_SLOT) == 0) {
            inst_log("boot slot state=%d%s", state, to == MOY_SETTLE_RETRY ? " retry" : "");
            esp_restart();
        }
    }
    if (said != state * 2 + ok && !s_net_wanted) {
        said = state * 2 + ok;
        inst_log("waiting: slot state=%d image=%s given=%d", state, ok ? "valid" : "invalid", given);
        screen_show("Needs a card with update/new.bin, or a cable", -1);
    }
}

// ---- the console ---------------------------------------------------------------------

static const char *s_screen = "";   // the screen's state, for `state`

static void console_up(void) {
    usb_serial_jtag_driver_config_t cfg = {.rx_buffer_size = 256, .tx_buffer_size = 1024};
    if (usb_serial_jtag_driver_install(&cfg) == ESP_OK) {
        usb_serial_jtag_vfs_use_driver();   // stdout waits for the host, never drops
    }
}

// `ms` of the console's lines: `shot` prints the screen, `state` the slot.
static void console_wait(uint32_t wait) {
    static char line[32];
    static int n;
    uint32_t until = ms() + wait;
    while ((int32_t)(until - ms()) > 0) {
        char c;
        if (usb_serial_jtag_read_bytes(&c, 1, pdMS_TO_TICKS(100)) != 1) {
            continue;
        }
        if (c != '\n' && c != '\r') {
            if (n < (int)sizeof(line) - 1) {
                line[n++] = c;
            }
            continue;
        }
        line[n] = 0;
        n = 0;
        if (strcmp(line, "shot") == 0) {
            screen_shot();
        } else if (strcmp(line, "state") == 0) {
            inst_log("state slot=%d image=%s given=%d screen=%s", slot_state(),
                     slot_verifies() ? "valid" : "invalid", given_get(), s_screen);
        }
    }
}

void app_main(void) {
    console_up();
    // moy_sd brings an SPI card's bus up at each try and takes "already
    // initialised" for an answer, which ESP-IDF logs as an error every poll.
    esp_log_level_set("spi", ESP_LOG_NONE);
    s_slot = app(ESP_PARTITION_SUBTYPE_APP_OTA_0);
    s_factory = app(ESP_PARTITION_SUBTYPE_APP_FACTORY);
    inst_log("boot %s reason=%d", BOARD, (int)esp_reset_reason());
    if (s_slot == NULL || s_factory == NULL) {
        inst_log("no slot: this table has no factory and ota_0");
        for (;;) {
            vTaskDelay(pdMS_TO_TICKS(1000));
        }
    }
    nvs_flash_init();
    const char *what = "";
    if (screen_up(&what) == 0) {
        s_screen = "up";
        inst_log("screen up");
        screen_show("Starting", -1);
    } else {
        s_screen = what;
        inst_log("screen none: %s", what);
    }
    for (;;) {
        if (run() == 1) {
            screen_show("Restarting", 1000);
            esp_restart();
        }
        settle();
        console_wait(POLL_MS);
    }
}
