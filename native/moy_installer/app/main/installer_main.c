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
#include "sdkconfig.h"
#if CONFIG_ESP_CONSOLE_UART
#include "driver/uart.h"
#include "driver/uart_vfs.h"
#endif
#include "esp_image_format.h"
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "esp_partition.h"
#include "esp_system.h"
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
#define NVS_GIVEN MOY_INSTALLER_GIVEN
#define NVS_RESTORED MOY_INSTALLER_RESTORED     // the tag of the previous image last written back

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
    return (uint32_t)moy_now_ms();
}

// ---- what the shared C needs of its hosts ------------------------------------------

#if !MOY_INSTALLER_HAS_NET
// moy_ota.c's four from its net layer, which a board with a network source
// links whole (native/moy_net/moy_net_port.c).
void *moy_net_alloc(size_t n) {
    return moy_kalloc(n, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK | MOY_KMEM_ZERO);
}

void *moy_net_alloc_lasting(size_t n) {
    return moy_kalloc(n, MOY_LIFE_BOARD, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK | MOY_KMEM_ZERO);
}

void *moy_net_alloc_body(size_t n) {
    return moy_net_alloc(n);
}

void moy_net_free(void *p) {
    moy_kfree(p);
}

void moy_net_sha256(const void *p, size_t n, uint8_t out[32]) {
    mbedtls_sha256(p, n, out, 0);
}
#endif

// The allocator is the kernel's (native/moy_kernel/moy_kmem.c, its blocks
// booked in the PSRAM ledger, moy_mem.c), which asks the kernel's region
// first for a block that lasts (moy_kmem.h, THE REGION); the installer keeps
// no region, so that ask always goes to the heap.
void *moy_kpool_alloc(size_t n) {
    (void)n;
    return NULL;
}

bool moy_kpool_free(void *p) {
    (void)p;
    return false;
}

size_t moy_kpool_size(const void *p) {
    (void)p;
    return 0u;
}

// ---- the sources --------------------------------------------------------------------

typedef struct {
    const char *name;
    moy_inst_want_t want;
    uint32_t len;
    bool net;                       // streamed from the network, else the card's
    bool previous;                  // the card's previous image, written back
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

// The reset that brought the installer up was the slot's image's own: a
// panic, a watchdog, a brownout, its own restart (moy_install.h, THE BOOT
// LADDER). Power-on, the reset pin, USB and JTAG are resets from outside.
static bool s_fault;

static bool image_reset(esp_reset_reason_t r) {
    switch (r) {
    case ESP_RST_POWERON:
    case ESP_RST_EXT:
    case ESP_RST_USB:
    case ESP_RST_JTAG:
        return false;
    default:
        return true;
    }
}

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
        card_consume(s_src.previous);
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
    if (card_find("new", text, sizeof(text), &n, &s_src.len, &why) != 1) {
        static char said[48];
        if (strcmp(why, said) != 0) {
            inst_log("card: %s", why);
            snprintf(said, sizeof(said), "%s", why);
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

// A network that cannot be reached: said, and tried again later.
static void net_trouble(const char *why) {
    char line[96];
    screen_trouble(line, sizeof(line), why);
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

// The count, and with one the note beside it: whether `restore` has an image to
// write back once the count is spent (moy_ota.h, MOY_INSTALLER_BACK).
static int given_set(uint8_t v, bool back) {
    nvs_handle_t h;
    if (nvs_open(NVS_NS, NVS_READWRITE, &h) != ESP_OK) {
        return -1;
    }
    esp_err_t e = nvs_set_u8(h, NVS_GIVEN, v);
    if (v != 0) {
        nvs_set_u8(h, MOY_INSTALLER_BACK, back);
    } else {
        nvs_erase_key(h, MOY_INSTALLER_BACK);
    }
    if (e == ESP_OK) {
        e = nvs_commit(h);
    }
    nvs_close(h);
    return e == ESP_OK ? 0 : -1;
}

static int op_fresh(void *ctx) {
    (void)ctx;
    return given_set(0, false);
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

static uint32_t restored_get(void) {
    nvs_handle_t h;
    uint32_t v = 0;
    if (nvs_open(NVS_NS, NVS_READONLY, &h) == ESP_OK) {
        nvs_get_u32(h, NVS_RESTORED, &v);
        nvs_close(h);
    }
    return v;
}

static void restored_set(uint32_t v) {
    nvs_handle_t h;
    if (nvs_open(NVS_NS, NVS_READWRITE, &h) == ESP_OK) {
        if (nvs_set_u32(h, NVS_RESTORED, v) == ESP_OK) {
            nvs_commit(h);
        }
        nvs_close(h);
    }
}

// The last install stopped for the battery (MOY_INST_LOW): its source tried
// again every poll, and the slot not booted back meanwhile (the screen asks
// for a charger). s_low_said: the console has said so.
static bool s_low, s_low_said;

// The source in s_src installed: 1 (restart into the slot), or 0.
static int install(void) {
    static uint8_t buf[MOY_INST_CHUNK];
    moy_inst_ops_t o = {
        .slot_size = (uint32_t)s_slot->size,
        .stream = s_src.net,
        .src_read = src_read, .erase = op_erase, .write = op_write, .read = op_read,
        .verify = op_verify, .boot = op_boot, .consume = src_consume, .fresh = op_fresh,
        .power_low = MOY_INSTALLER_GAUGE ? op_power_low : NULL,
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
        if (!s_src.previous && restored_get() != 0) {
            restored_set(0);        // a staged install: a later failure may restore again
        }
        return 1;
    }
    s_low = rc == MOY_INST_LOW;
    if (s_low) {
        // Nothing touched and nothing given up: the same source, once charged.
        if (!s_low_said) {
            inst_log("waiting %s: %s", s_src.name, why);
        }
        s_low_said = true;
        if (s_src.net) {
            net_close();
            s_net_next = ms() + NET_RETRY_MS;
        }
        screen_show("The battery is too low to install\nConnect a charger to go on", -1);
        return 0;
    }
    s_low_said = false;
    inst_log("%s %s: %s", rc == MOY_INST_FAILED ? "failed" : "refused", s_src.name, why);
    if (s_src.net) {
        net_close();
        if (rc != MOY_INST_FAILED) {
            net_forget();
        } else {
            net_trouble("the download did not finish");
        }
    } else {
        if (rc != MOY_INST_FAILED && !s_src.previous) {
            s_card_refused = card_tag();
        }
        card_down();                // a card that failed a read is brought up afresh
    }
    screen_show(rc == MOY_INST_FAILED ? "The update did not install" : "The update was refused",
                -1);
    return 0;
}

// The slot's first `size` bytes hashed: 0, or -1 where the slot is smaller.
static int slot_sha(uint32_t size, uint8_t out[32]) {
    static uint8_t buf[MOY_INST_CHUNK / 4];
    if (size > s_slot->size) {
        return -1;
    }
    mbedtls_sha256_init(&s_sha);
    mbedtls_sha256_starts(&s_sha, 0);
    for (uint32_t off = 0; off < size; off += sizeof(buf)) {
        uint32_t k = size - off < sizeof(buf) ? size - off : sizeof(buf);
        if (esp_partition_read(s_slot, off, buf, k) != ESP_OK) {
            mbedtls_sha256_free(&s_sha);
            return -1;
        }
        mbedtls_sha256_update(&s_sha, buf, k);
    }
    mbedtls_sha256_finish(&s_sha, out);
    mbedtls_sha256_free(&s_sha);
    return 0;
}

// Whether the card's pair `stem` is the image in the slot: 1, 0, or -1 where no
// pair reads.
static int pair_in_slot(const char *stem) {
    static char text[MANIFEST_MAX];
    size_t n;
    uint32_t len;
    const char *no = "";
    char why[96];
    moy_inst_want_t w;
    uint8_t sha[32];
    if (card_find(stem, text, sizeof(text), &n, &len, &no) != 1) {
        return -1;
    }
    if (moy_install_judge(text, n, BOARD, moy_ota_key(0), moy_ota_keys(), &w, why,
                          sizeof(why)) != 0) {
        return 0;
    }
    uint32_t t0 = ms();
    int is = slot_sha(w.size, sha) == 0 && memcmp(sha, w.sha, sizeof(sha)) == 0;
    inst_log("the card's %s is%s the slot's image (%lu ms)", stem, is ? "" : " not",
             (unsigned long)(ms() - t0));
    return is;
}

// The previous image written back, and the power cut before it was named `cur`
// (moy_install_restored): the slot holds it. Asked before anything is
// installed over it, once a boot and again while no pair reads.
static void names_right(void) {
    static int is = -1;
    if (is < 0) {
        is = pair_in_slot("old");
        if (is == 1) {
            card_consume(true);
        }
    }
}

// What the boot has: 1 installed (restart into the slot), 0 nothing to do.
static int run(void) {
    memset(&s_src, 0, sizeof(s_src));
    s_low = false;
    names_right();
    if (find_card() == 0 && find_net() == 0) {
        return 0;
    }
    return install();
}

// The tag of the previous image on the card, its manifest in `text`: 0, none.
static uint32_t old_tag(char *text, size_t cap, size_t *n, uint32_t *len) {
    const char *why = "";
    if (card_find("old", text, cap, n, len, &why) != 1) {
        return 0;
    }
    uint32_t tag = 2166136261u;     // FNV-1a over the manifest: the image it names
    for (size_t i = 0; i < *n; i++) {
        tag = (tag ^ (uint8_t)text[i]) * 16777619u;
    }
    return tag | 1u;
}

// Whether the ladder's end would write a previous image back.
static bool way_back(void) {
    static char text[MANIFEST_MAX];
    size_t n;
    uint32_t len;
    return moy_install_restore(MOY_SETTLE_WAIT, old_tag(text, sizeof(text), &n, &len),
                               restored_get());
}

// The previous image on the card, where the ladder says wait: 1 when it was
// written back (restart into the slot), else 0.
static int restore(int settled) {
    static char text[MANIFEST_MAX];
    size_t n;
    memset(&s_src, 0, sizeof(s_src));
    s_src.name = "previous";
    s_src.previous = true;
    uint32_t tag = old_tag(text, sizeof(text), &n, &s_src.len);
    if (!moy_install_restore(settled, tag, restored_get())) {
        return 0;
    }
    inst_log("restoring the previous image");
    screen_show("Putting the previous version back", -1);
    if (judge(text, n) != 0) {
        restored_set(tag);          // a refused one is not judged again
        return 0;
    }
    if (install() != 1) {
        if (!s_low) {
            restored_set(tag);
        }
        return 0;
    }
    restored_set(tag);
    return 1;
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

// The card's `cur` is the image in the slot, which the ladder gave up:
// disowned, so no later install keeps it as the one to go back to. Asked once
// a boot, and again while no pair reads.
static void cur_failed(void) {
    static int is = -1;
    if (is < 0) {
        is = pair_in_slot("cur");
        if (is == 1) {
            card_disown();
        }
    }
}

// ---- the channel's image (moy_install.h, THE CHANNEL'S IMAGE) --------------------------

static int s_offer_tries;           // this boot's tries at the channel
static bool s_offer_done;           // nothing to take from it this boot, or the tries spent
static uint32_t s_offer_next;


// A try that did not reach the channel: again later, or the tries spent.
static int offer_again(const char *why) {
    char line[96];
    screen_trouble(line, sizeof(line), why);
    screen_show(line, -1);
    s_offer_next = ms() + NET_RETRY_MS;
    s_offer_done = s_offer_tries >= NET_TRIES;
    return 0;
}

// Where the slot waits and no request is pending: the channel's image when
// it is one to install, 1 when it installed (restart into the slot), else 0.
static int offer(void) {
#if MOY_INSTALLER_HAS_NET
    static char text[MANIFEST_MAX];
    static uint8_t table[MOY_OTA_TABLE_MAX];
    if (s_offer_done || (s_offer_tries > 0 && (int32_t)(ms() - s_offer_next) < 0)) {
        return 0;
    }
    s_offer_tries++;
    memset(&s_src, 0, sizeof(s_src));
    s_src.name = "channel";
    size_t n = 0;
    const char *why = "";
    screen_show("Joining the network", -1);
    if (net_up(&why) != 0) {
        inst_log("channel: %s", why);
        return offer_again(why);
    }
    screen_show("Looking for an update", -1);
    if (net_offer(text, sizeof(text), &n, &why) != 0) {
        inst_log("channel: %s", why);
        return offer_again(why);
    }
    if (judge(text, n) != 0) {
        s_offer_done = true;
        screen_show("The update was refused\nUse a card or a cable", -1);
        return 0;
    }
    if (moy_table_read(0, table, sizeof(table)) != 0) {
        inst_log("channel: the partition table does not read");
        return offer_again("the partition table does not read");
    }
    uint8_t sha[32];
    char no[96] = "";
    int take = moy_install_offer(text, n, &s_src.want, table, sizeof(table),
                                 slot_sha(s_src.want.size, sha) == 0 ? sha : NULL, no, sizeof(no));
    if (take != MOY_OFFER_TAKE) {
        inst_log("channel: %s", no);
        s_offer_done = true;
        if (take == MOY_OFFER_SAME) {
            screen_show("This version does not start\nUse a card or a cable", -1);
        } else {
            screen_show("The update installs by cable", -1);
        }
        return 0;
    }
    screen_show("Fetching the update", -1);
    uint32_t len = 0;
    if (net_open(text, n, &len, &why) != 0) {
        inst_log("channel: %s", why);
        return offer_again(why);
    }
    s_src.net = true;
    s_src.len = len != 0 ? len : s_src.want.size;
    if (install() == 1) {
        return 1;
    }
    if (!s_low) {
        s_offer_next = ms() + NET_RETRY_MS;
        s_offer_done = s_offer_tries >= NET_TRIES;
    }
    return 0;
#else
    return 0;
#endif
}

// Nothing to install: back to the slot where the ladder says so, else wait.
static void settle(void) {
    if (s_low) {
        return;                     // a source waits for the charger, not the old slot
    }
    int state = slot_state(), ok = slot_verifies(), had = given_get(), given = had;
    int to = moy_install_settle(state, ok, s_fault, &given);
    static int said = -1;
    if (s_net_wanted && s_net_failed < NET_TRIES && to != MOY_SETTLE_WAIT) {
        return;                     // the network's turn first: the request is the OS's
    }
    if (to != MOY_SETTLE_WAIT) {
        bool back = to == MOY_SETTLE_RETRY && way_back();
        if (given != had && given_set((uint8_t)given, back) != 0 && to == MOY_SETTLE_RETRY) {
            to = MOY_SETTLE_WAIT;       // a retry whose count cannot be kept is not given
        } else if (op_boot(NULL, MOY_INST_TO_SLOT) == 0) {
            inst_log("boot slot state=%d%s given=%d back=%d", state,
                     to == MOY_SETTLE_RETRY ? " retry" : "", given, back);
            esp_restart();
        }
    }
    // the network's request first, then the card's previous image
    if (!(s_net_wanted && s_net_failed < NET_TRIES) && restore(to) == 1) {
        screen_show("Restarting", 1000);
        esp_restart();
    }
    if (to == MOY_SETTLE_WAIT) {
        cur_failed();
    }
    // then the channel's image, over the network where the installer speaks it
    if (!s_net_wanted && offer() == 1) {
        screen_show("Restarting", 1000);
        esp_restart();
    }
    if (said != state * 2 + ok && !s_net_wanted) {
        said = state * 2 + ok;
        inst_log("waiting: slot state=%d image=%s given=%d (a card's update/new.bin or a cable)",
                 state, ok ? "valid" : "invalid", given);
        if (s_offer_tries == 0) {
            screen_show("Insert a card with the update, or use a cable", -1);
        }
    }
}

// ---- the console ---------------------------------------------------------------------

static const char *s_screen = "";   // the screen's state, for `state`

// The lines go out on every console the image has, and come in on the
// USB-Serial/JTAG and, where the image's console is a UART (the Waveshare
// P4's CH343), on that UART too.
static void console_up(void) {
    usb_serial_jtag_driver_config_t cfg = {.rx_buffer_size = 256, .tx_buffer_size = 1024};
    if (usb_serial_jtag_driver_install(&cfg) == ESP_OK) {
        usb_serial_jtag_vfs_use_driver();   // stdout waits for the host, never drops
    }
#if CONFIG_ESP_CONSOLE_UART
    if (uart_driver_install(CONFIG_ESP_CONSOLE_UART_NUM, 256, 0, 0, NULL, 0) == ESP_OK) {
        uart_vfs_dev_use_driver(CONFIG_ESP_CONSOLE_UART_NUM);
    }
#endif
}

// One byte of a console line within about 100 ms: true when one came.
static bool console_byte(char *c) {
#if CONFIG_ESP_CONSOLE_UART
    if (uart_read_bytes(CONFIG_ESP_CONSOLE_UART_NUM, c, 1, pdMS_TO_TICKS(50)) == 1) {
        return true;
    }
    return usb_serial_jtag_read_bytes(c, 1, pdMS_TO_TICKS(50)) == 1;
#else
    return usb_serial_jtag_read_bytes(c, 1, pdMS_TO_TICKS(100)) == 1;
#endif
}

// `ms` of the console's lines: `shot` prints the screen, `state` the slot.
static void console_wait(uint32_t wait) {
    static char line[32];
    static int n;
    uint32_t until = ms() + wait;
    while ((int32_t)(until - ms()) > 0) {
        char c;
        if (!console_byte(&c)) {
            continue;
        }
        if (c != '\n' && c != '\r') {
            // a UART's open can deliver a byte of noise first: a line is text
            if (c >= 0x20 && c < 0x7f && n < (int)sizeof(line) - 1) {
                line[n++] = c;
            }
            continue;
        }
        line[n] = 0;
        n = 0;
        if (strcmp(line, "shot") == 0) {
            screen_shot();
        } else if (strcmp(line, "state") == 0) {
            inst_log("state slot=%d image=%s given=%d restored=%08lx screen=%s", slot_state(),
                     slot_verifies() ? "valid" : "invalid", given_get(),
                     (unsigned long)restored_get(), s_screen);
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
    s_fault = image_reset(esp_reset_reason());
    inst_log("boot %s reason=%d%s", BOARD, (int)esp_reset_reason(),
             s_fault ? " (the image's)" : "");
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
