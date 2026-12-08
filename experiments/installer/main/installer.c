// The installer spike (#111): a minimal IDF app for the factory partition that
// copies a staged, signed image into the one app slot (ota_0).
//
// Sources, in order: the PSRAM hand-off (stage.h), then the card's
// update/new.bin and its manifest update/new.json (INSTALLER_CARD). The
// manifest is judged under the baked keys by native/moy_net/moy_ota.c's pure
// half and the image's sha256 must be the manifest's before anything is
// erased. Order of operations: the next boot points at this partition before
// the slot is erased, and at ota_0 only after the written image reads back
// with the manifest's sha256 and passes esp_image_verify.
//
// SPIKE_BENCH adds a line console over the USB-Serial/JTAG (lines "PSK ...")
// with the PSRAM retention bench: fill/check every physical byte of PSRAM
// with a pattern, restart by a chosen reset kind, and run the installer by
// hand. Nothing here is the product; experiments/installer/README.md says
// what it measured.

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_attr.h"
#include "esp_cache.h"
#include "esp_image_format.h"
#include "esp_mmu_map.h"
#include "esp_ota_ops.h"
#include "esp_partition.h"
#include "esp_psram.h"
#include "esp_rom_sys.h"
#include "esp_system.h"
#include "esp_timer.h"

#include "mbedtls/sha256.h"
#include "moy_codec.h"
#include "moy_json.h"
#include "moy_ota.h"
#include "stage.h"

#if INSTALLER_DISPLAY
#include "display.h"
#else
#define display_line(row, text) ((void)0)
#endif

#if INSTALLER_CARD
#include "esp_vfs_fat.h"
#include "sdmmc_cmd.h"
#if CONFIG_IDF_TARGET_ESP32S3
#include "driver/sdspi_host.h"
#include "driver/spi_common.h"
#else
#include "driver/sdmmc_host.h"
#endif
#endif

#if SPIKE_BENCH
#include "driver/usb_serial_jtag.h"
#include "esp_sleep.h"
#include "hal/wdt_hal.h"
#include "soc/rtc.h"
#endif

#if CONFIG_IDF_TARGET_ESP32S3
#define BOARD_ID "guition_s3"
#else
#define BOARD_ID "guition_p4"
#endif

#define PAGE 0x10000u                // the MMU's page
#define CHUNK 0x10000u

static uint8_t *s_ps;               // physical PSRAM, linearly mapped (NULL: none)
static size_t s_ps_size;

static uint32_t ms(void) {
    return (uint32_t)(esp_timer_get_time() / 1000);
}

// -- PSRAM, by physical address ---------------------------------------------------

static void ps_map(void) {
    s_ps_size = esp_psram_is_initialized() ? esp_psram_get_size() : 0;
    void *v0 = NULL;
    if (s_ps_size == 0
        || esp_mmu_paddr_to_vaddr(0, MMU_TARGET_PSRAM0, MMU_VADDR_DATA, &v0) != ESP_OK) {
        printf("PSK map none\n");
        s_ps_size = 0;
        return;
    }
    for (uint32_t p = 0; p < s_ps_size; p += PAGE) {
        void *v = NULL;
        if (esp_mmu_paddr_to_vaddr(p, MMU_TARGET_PSRAM0, MMU_VADDR_DATA, &v) != ESP_OK
            || (uint8_t *)v != (uint8_t *)v0 + p) {
            printf("PSK map nonlinear at 0x%lx\n", (unsigned long)p);
            s_ps_size = p;
            break;
        }
    }
    s_ps = v0;
    printf("PSK map base=%p size=%u\n", v0, (unsigned)s_ps_size);
}

// -- the manifest -----------------------------------------------------------------

typedef struct {
    uint32_t size;
    uint8_t sha[32];
} want_t;

static int unhex(const char *s, uint8_t *out, size_t n) {
    for (size_t i = 0; i < n; i++) {
        int hi = moy_hex_value((unsigned char)s[2 * i]), lo = moy_hex_value((unsigned char)s[2 * i + 1]);
        if (hi < 0 || lo < 0) {
            return -1;
        }
        out[i] = (uint8_t)(hi << 4 | lo);
    }
    return 0;
}

// The manifest judged (board, signature under the baked keys) and its size and
// sha256: 0, or -1 with the reason printed.
static int judge(const char *text, size_t n, want_t *w) {
    char why[64] = "";
    if (moy_ota_judge(text, n, BOARD_ID, 1, moy_ota_key(0), moy_ota_keys(), why, sizeof(why)) != MOY_OTA_OK) {
        printf("PSK manifest refused: %s\n", why);
        return -1;
    }
    const char *v, *ve;
    const char *o = moy_json_ws(text, text + n);
    const char *oe = moy_json_value(o, text + n, 0);
    if (!moy_json_get(o, oe, "size", &v, &ve) || moy_json_kind(v, ve) != MOY_JSON_INT) {
        printf("PSK manifest: no size\n");
        return -1;
    }
    w->size = (uint32_t)strtoul(v, NULL, 10);
    if (!moy_json_get(o, oe, "sha256", &v, &ve) || ve - v != 66 || unhex(v + 1, w->sha, 32) != 0) {
        printf("PSK manifest: no sha256\n");
        return -1;
    }
    return 0;
}

// -- a source: the bytes of a staged image ----------------------------------------

typedef struct source {
    const char *name;
    want_t want;
    // `n` bytes at `off` into `buf`, or a pointer to them (PSRAM): NULL on a
    // read that failed.
    const uint8_t *(*read)(struct source *s, uint32_t off, uint8_t *buf, size_t n);
    void (*consume)(struct source *s);
    const uint8_t *ps;
#if INSTALLER_CARD
    FILE *f;
#endif
} source_t;

static int sha_of(source_t *s, uint8_t *buf, uint8_t out[32]) {
    mbedtls_sha256_context h;
    mbedtls_sha256_init(&h);
    mbedtls_sha256_starts(&h, 0);
    for (uint32_t off = 0; off < s->want.size; off += CHUNK) {
        size_t n = s->want.size - off < CHUNK ? s->want.size - off : CHUNK;
        const uint8_t *p = s->read(s, off, buf, n);
        if (p == NULL) {
            mbedtls_sha256_free(&h);
            return -1;
        }
        mbedtls_sha256_update(&h, p, n);
    }
    mbedtls_sha256_finish(&h, out);
    mbedtls_sha256_free(&h);
    return 0;
}

// Copied into the internal buffer: a flash write from a PSRAM source goes
// through the flash driver's small bounce buffer, and is slower than the
// copy and the write together.
static const uint8_t *ps_read(source_t *s, uint32_t off, uint8_t *buf, size_t n) {
    memcpy(buf, s->ps + off, n);
    return buf;
}

static void ps_consume(source_t *s) {
    moy_stage_t *h = (moy_stage_t *)(s->ps - MOY_STAGE_IMAGE);
    memset(h->magic, 0, sizeof(h->magic));
    esp_cache_msync((void *)((uintptr_t)h & ~63u), 64, ESP_CACHE_MSYNC_FLAG_DIR_C2M);
}

// The hand-off in PSRAM: 1 and the source when a header is found whose
// manifest judges, 0 when there is none, -1 when every one found is refused.
// A stale header (a staging the OS abandoned, its bytes since reused) is
// passed over: the scan goes on to the next.
static int find_psram(source_t *s) {
    if (s_ps == NULL) {
        return 0;
    }
    uint32_t t0 = ms();
    int refused = 0;
    for (uint32_t off = 0; off + MOY_STAGE_IMAGE <= s_ps_size; off += MOY_STAGE_ALIGN) {
        const moy_stage_t *h = (const moy_stage_t *)(s_ps + off);
        if (memcmp(h->magic, MOY_STAGE_MAGIC, 8) != 0) {
            continue;
        }
        printf("PSK stage at 0x%lx manifest=%lu image=%lu (scan %lu ms)\n", (unsigned long)off,
               (unsigned long)h->manifest_len, (unsigned long)h->image_len, (unsigned long)(ms() - t0));
        refused++;
        if (h->version != MOY_STAGE_VERSION || h->manifest_len > MOY_STAGE_MANIFEST_MAX
            || h->image_len > s_ps_size - off - MOY_STAGE_IMAGE) {
            printf("PSK stage header refused\n");
            continue;
        }
        if (judge((const char *)(h + 1), h->manifest_len, &s->want) != 0) {
            continue;
        }
        if (s->want.size != h->image_len) {
            printf("PSK stage: image %lu is not the manifest's %lu\n", (unsigned long)h->image_len,
                   (unsigned long)s->want.size);
            continue;
        }
        s->name = "psram";
        s->ps = s_ps + off + MOY_STAGE_IMAGE;
        s->read = ps_read;
        s->consume = ps_consume;
        return 1;
    }
    printf("PSK stage none good (%d refused, scan %lu ms)\n", refused, (unsigned long)(ms() - t0));
    return refused ? -1 : 0;
}

#if INSTALLER_CARD
static sdmmc_card_t *s_card;

static int card_up(void) {
    if (s_card != NULL) {
        return 0;
    }
    uint32_t t0 = ms();
    esp_vfs_fat_mount_config_t mc = {.format_if_mount_failed = false, .max_files = 2};
    esp_err_t err;
#if CONFIG_IDF_TARGET_ESP32S3
    static int bus;
    if (!bus) {
        spi_bus_config_t bc = {.mosi_io_num = 11, .miso_io_num = 13, .sclk_io_num = 12,
                               .quadwp_io_num = -1, .quadhd_io_num = -1, .max_transfer_sz = 4096};
        if (spi_bus_initialize(SPI3_HOST, &bc, SDSPI_DEFAULT_DMA) != ESP_OK) {
            printf("PSK card bus failed\n");
            return -1;
        }
        bus = 1;
    }
    sdmmc_host_t host = SDSPI_HOST_DEFAULT();
    host.slot = SPI3_HOST;
    host.max_freq_khz = 20000;
    sdspi_device_config_t dev = SDSPI_DEVICE_CONFIG_DEFAULT();
    dev.gpio_cs = 10;
    dev.host_id = SPI3_HOST;
    err = esp_vfs_fat_sdspi_mount("/sd", &host, &dev, &mc, &s_card);
#else
    volatile uint32_t *ldo = (volatile uint32_t *)0x501151D8;   // LDO4, the card's power
    *ldo |= (1u << 7) | (1u << 14);
    *ldo |= 1u << 8;
    vTaskDelay(pdMS_TO_TICKS(10));
    sdmmc_host_t host = SDMMC_HOST_DEFAULT();
    host.slot = 0;
    host.max_freq_khz = 20000;
    sdmmc_slot_config_t sc = SDMMC_SLOT_CONFIG_DEFAULT();
    sc.clk = 43;
    sc.cmd = 44;
    sc.d0 = 39;
    sc.d1 = 40;
    sc.d2 = 41;
    sc.d3 = 42;
    sc.width = 4;
    err = esp_vfs_fat_sdmmc_mount("/sd", &host, &sc, &mc, &s_card);
#endif
    if (err != ESP_OK) {
        printf("PSK card none (%s, %lu ms)\n", esp_err_to_name(err), (unsigned long)(ms() - t0));
        s_card = NULL;
        return -1;
    }
    printf("PSK card up %lu ms\n", (unsigned long)(ms() - t0));
    return 0;
}

static void card_down(void) {
    if (s_card != NULL) {
        esp_vfs_fat_sdcard_unmount("/sd", s_card);
        s_card = NULL;
    }
}

#if SPIKE_BENCH
static uint32_t s_card_fail_at = UINT32_MAX;     // the bench's card pulled at this byte
static int s_in_write;                           // ... of the copy, not of the check
#endif

static const uint8_t *card_read(source_t *s, uint32_t off, uint8_t *buf, size_t n) {
#if SPIKE_BENCH
    if (s_in_write && off + n > s_card_fail_at) {
        printf("PSK card read failed at %lu (injected)\n", (unsigned long)off);
        return NULL;
    }
#endif
    if (fseek(s->f, (long)off, SEEK_SET) != 0 || fread(buf, 1, n, s->f) != n) {
        printf("PSK card read failed at %lu\n", (unsigned long)off);
        return NULL;
    }
    return buf;
}

static void card_consume(source_t *s) {
    fclose(s->f);
    s->f = NULL;
    remove("/sd/update/old.bin");
    if (rename("/sd/update/new.bin", "/sd/update/old.bin") != 0) {
        remove("/sd/update/new.bin");
    }
    remove("/sd/update/new.json");
}

static int find_card(source_t *s) {
    if (card_up() != 0) {
        return 0;
    }
    FILE *m = fopen("/sd/update/new.json", "rb");
    if (m == NULL) {
        printf("PSK card: no update/new.json\n");
        return 0;
    }
    static char text[MOY_STAGE_MANIFEST_MAX];
    size_t n = fread(text, 1, sizeof(text), m);
    fclose(m);
    if (judge(text, n, &s->want) != 0) {
        return -1;
    }
    struct stat st;
    if (stat("/sd/update/new.bin", &st) != 0 || (uint32_t)st.st_size != s->want.size) {
        printf("PSK card: update/new.bin is not the manifest's size\n");
        return -1;
    }
    s->f = fopen("/sd/update/new.bin", "rb");
    if (s->f == NULL) {
        return -1;
    }
    s->name = "card";
    s->read = card_read;
    s->consume = card_consume;
    return 1;
}
#endif

// -- the install -------------------------------------------------------------------

static const esp_partition_t *app(esp_partition_subtype_t sub) {
    return esp_partition_find_first(ESP_PARTITION_TYPE_APP, sub, NULL);
}

// The staged image into ota_0: 0 and a restart into it, or -1 with the slot
// left unbootable and the next boot this partition's.
static int install(source_t *s) {
    static uint8_t buf[CHUNK];
    const esp_partition_t *fac = app(ESP_PARTITION_SUBTYPE_APP_FACTORY);
    const esp_partition_t *slot = app(ESP_PARTITION_SUBTYPE_APP_OTA_0);
    if (fac == NULL || slot == NULL || s->want.size > slot->size) {
        printf("PSK install: no factory/ota_0, or the image is past the slot\n");
        return -1;
    }
    uint32_t t0 = ms();
    uint8_t got[32];
    if (sha_of(s, buf, got) != 0 || memcmp(got, s->want.sha, 32) != 0) {
        printf("PSK install: %s image is not the manifest's sha256 (%lu ms)\n", s->name,
               (unsigned long)(ms() - t0));
        return -1;
    }
    uint32_t t_sha = ms() - t0;
    // The invariant's first half: the next boot is this partition's before the
    // slot loses a byte, so a cut anywhere below lands here again.
    const esp_partition_t *boot = esp_ota_get_boot_partition();
    if (boot != fac && esp_ota_set_boot_partition(fac) != ESP_OK) {
        printf("PSK install: cannot point the boot at the installer\n");
        return -1;
    }
    if (esp_ota_get_boot_partition() != fac) {
        printf("PSK install: boot does not point at the installer\n");
        return -1;
    }
    t0 = ms();
    uint32_t span = (s->want.size + 0xFFFu) & ~0xFFFu;
    if (esp_partition_erase_range(slot, 0, span) != ESP_OK) {
        printf("PSK install: erase failed\n");
        return -1;
    }
    uint32_t t_erase = ms() - t0;
    t0 = ms();
    int tenth = -1;
#if SPIKE_BENCH && INSTALLER_CARD
    s_in_write = 1;
#endif
    for (uint32_t off = 0; off < s->want.size; off += CHUNK) {
        size_t n = s->want.size - off < CHUNK ? s->want.size - off : CHUNK;
        const uint8_t *p = s->read(s, off, buf, n);
        if (p == NULL || esp_partition_write(slot, off, p, n) != ESP_OK) {
            printf("PSK install: write failed at %lu\n", (unsigned long)off);
#if SPIKE_BENCH && INSTALLER_CARD
            s_in_write = 0;
#endif
            return -1;
        }
        int t = (int)((uint64_t)(off + n) * 10 / s->want.size);
        if (t != tenth) {
            tenth = t;
            char line[32];
            snprintf(line, sizeof(line), "Installing %d%%", t * 10);
            printf("PSK progress %d%%\n", t * 10);
            display_line(1, line);
        }
    }
    uint32_t t_write = ms() - t0;
#if SPIKE_BENCH && INSTALLER_CARD
    s_in_write = 0;
#endif
    t0 = ms();
    mbedtls_sha256_context h;
    mbedtls_sha256_init(&h);
    mbedtls_sha256_starts(&h, 0);
    for (uint32_t off = 0; off < s->want.size; off += CHUNK) {
        size_t n = s->want.size - off < CHUNK ? s->want.size - off : CHUNK;
        if (esp_partition_read(slot, off, buf, n) != ESP_OK) {
            printf("PSK install: read back failed\n");
            mbedtls_sha256_free(&h);
            return -1;
        }
        mbedtls_sha256_update(&h, buf, n);
    }
    mbedtls_sha256_finish(&h, got);
    mbedtls_sha256_free(&h);
    if (memcmp(got, s->want.sha, 32) != 0) {
        printf("PSK install: the slot does not read back as the image\n");
        return -1;
    }
    uint32_t t_back = ms() - t0;
    t0 = ms();
    esp_partition_pos_t pos = {.offset = slot->address, .size = slot->size};
    esp_image_metadata_t meta;
    if (esp_image_verify(ESP_IMAGE_VERIFY, &pos, &meta) != ESP_OK) {
        printf("PSK install: esp_image_verify refused the slot\n");
        return -1;
    }
    uint32_t t_img = ms() - t0;
    // The second half: the slot boots only now.
    if (esp_ota_set_boot_partition(slot) != ESP_OK) {
        printf("PSK install: cannot point the boot at ota_0\n");
        return -1;
    }
    printf("PSK installed %s %lu B: sha %lu ms, erase %lu ms, write %lu ms, read back %lu ms, "
           "image verify %lu ms\n", s->name, (unsigned long)s->want.size, (unsigned long)t_sha,
           (unsigned long)t_erase, (unsigned long)t_write, (unsigned long)t_back,
           (unsigned long)t_img);
    s->consume(s);
    return 0;
}

// What the boot has: 1 installed (restart into ota_0), 0 nothing staged, -1 a
// staged image refused or a failed install.
static int run(void) {
    source_t s;
    memset(&s, 0, sizeof(s));
    int got = find_psram(&s);
#if INSTALLER_CARD
    if (got <= 0) {
        memset(&s, 0, sizeof(s));
        int c = find_card(&s);
        got = c != 0 ? c : got;
    }
#endif
    if (got <= 0) {
        return got;
    }
    return install(&s) == 0 ? 1 : -1;
}

// Nothing staged, or a stage refused: back to ota_0 when it holds an image
// this boot did not come here to replace, else wait for one.
static void settle(void) {
    const esp_partition_t *slot = app(ESP_PARTITION_SUBTYPE_APP_OTA_0);
    esp_ota_img_states_t st = ESP_OTA_IMG_UNDEFINED;
    esp_err_t se = esp_ota_get_state_partition(slot, &st);
    esp_partition_pos_t pos = {.offset = slot->address, .size = slot->size};
    esp_image_metadata_t meta;
    int ok = esp_image_verify(ESP_IMAGE_VERIFY_SILENT, &pos, &meta) == ESP_OK;
    printf("PSK ota_0 image=%s state=%s%d\n", ok ? "valid" : "invalid", se == ESP_OK ? "" : "none/",
           (int)st);
    if (ok && st != ESP_OTA_IMG_ABORTED && st != ESP_OTA_IMG_INVALID) {
        if (esp_ota_set_boot_partition(slot) == ESP_OK) {
            printf("PSK back to ota_0\n");
            esp_restart();
        }
    }
    printf("PSK waiting: no bootable OS and nothing staged\n");
    display_line(1, "No system to start.");
    display_line(2, "Put update/new.bin on a card,");
    display_line(3, "or install by cable.");
}

// -- the bench ---------------------------------------------------------------------

#if SPIKE_BENCH
static inline uint32_t pat(uint32_t seed, uint32_t i) {
    uint32_t x = i * 0x9E3779B9u ^ seed;
    x ^= x >> 16;
    x *= 0x7feb352du;
    x ^= x >> 15;
    x *= 0x846ca68bu;
    x ^= x >> 16;
    return x;
}

static void fill(uint32_t seed, int wb) {
    uint32_t t0 = ms();
    uint32_t *w = (uint32_t *)s_ps;
    for (uint32_t i = 0; i < s_ps_size / 4; i++) {
        w[i] = pat(seed, i);
    }
    if (wb) {
        esp_cache_msync(s_ps, s_ps_size, ESP_CACHE_MSYNC_FLAG_DIR_C2M);
    }
    printf("PSK filled seed=%lu size=%u wb=%d %lu ms\n", (unsigned long)seed, (unsigned)s_ps_size, wb,
           (unsigned long)(ms() - t0));
}

static void check(uint32_t seed) {
    uint32_t t0 = ms();
    const volatile uint32_t *w = (const uint32_t *)s_ps;
    uint32_t bad = 0, runs = 0, rs = 0, re = 0;
    char line[512];
    int at = 0;
    for (uint32_t i = 0; i < s_ps_size / 4; i++) {
        if (w[i] == pat(seed, i)) {
            continue;
        }
        bad++;
        uint32_t a = i * 4;
        if (runs > 0 && a <= re + 64) {
            re = a + 4;
            continue;
        }
        if (runs > 0 && at < (int)sizeof(line) - 32) {
            at += snprintf(line + at, sizeof(line) - at, " [%lx,%lx)", (unsigned long)rs, (unsigned long)re);
        }
        runs++;
        rs = a;
        re = a + 4;
    }
    if (runs > 0 && at < (int)sizeof(line) - 32) {
        at += snprintf(line + at, sizeof(line) - at, " [%lx,%lx)", (unsigned long)rs, (unsigned long)re);
    }
    line[at] = 0;
    printf("PSK check seed=%lu bad_words=%lu runs=%lu %lu ms%s\n", (unsigned long)seed,
           (unsigned long)bad, (unsigned long)runs, (unsigned long)(ms() - t0), line);
}

// The RTC watchdog armed to reset the chip and its RTC domain `ms` from now,
// whatever the code is doing then: the bench's stand-in for a power cut.
static void arm_cut(uint32_t ms) {
    wdt_hal_context_t c = RWDT_HAL_CONTEXT_DEFAULT();
    uint32_t ticks = (uint32_t)((uint64_t)rtc_clk_slow_freq_get_hz() * ms / 1000);
    wdt_hal_write_protect_disable(&c);
    wdt_hal_config_stage(&c, WDT_STAGE0, ticks, WDT_STAGE_ACTION_RESET_RTC);
    wdt_hal_enable(&c);
    wdt_hal_write_protect_enable(&c);
    printf("PSK cut armed %lu ms (%lu ticks)\n", (unsigned long)ms, (unsigned long)ticks);
}

static void reset(const char *kind) {
    printf("PSK reset %s\n", kind);
    fflush(stdout);
    vTaskDelay(pdMS_TO_TICKS(50));
    if (strcmp(kind, "sw") == 0) {
        esp_restart();
    } else if (strcmp(kind, "panic") == 0) {
        abort();
    } else if (strcmp(kind, "iwdt") == 0) {
        portDISABLE_INTERRUPTS();
        for (;;) {
        }
    } else if (strncmp(kind, "busy_", 5) == 0 || strcmp(kind, "mwdt") == 0 || strcmp(kind, "rwdt_sys") == 0
               || strcmp(kind, "rwdt_rtc") == 0) {
        // busy_KIND: the watchdog fires while the CPU streams PSRAM (each word
        // read and written back unchanged), not while it spins.
        int busy = strncmp(kind, "busy_", 5) == 0;
        if (busy) {
            kind += 5;
        }
        wdt_hal_context_t c;
        uint32_t ticks;
        wdt_stage_action_t act = WDT_STAGE_ACTION_RESET_SYSTEM;
        if (kind[0] == 'm') {
            wdt_hal_init(&c, WDT_MWDT0, 40000, false);
            ticks = 400;
        } else {
            c = (wdt_hal_context_t)RWDT_HAL_CONTEXT_DEFAULT();
            ticks = 60000;
            if (strcmp(kind, "rwdt_rtc") == 0) {
                act = WDT_STAGE_ACTION_RESET_RTC;
            }
        }
        portDISABLE_INTERRUPTS();
        wdt_hal_write_protect_disable(&c);
        wdt_hal_config_stage(&c, WDT_STAGE0, ticks, act);
        wdt_hal_enable(&c);
        wdt_hal_write_protect_enable(&c);
        volatile uint32_t *w = (volatile uint32_t *)s_ps;
        for (uint32_t i = 0;; i = (i + 1) % (s_ps_size / 4)) {
            if (busy) {
                w[i] = w[i];
            }
        }
    } else if (strcmp(kind, "deepsleep") == 0) {
        esp_deep_sleep(500000);
    }
    printf("PSK unknown reset kind\n");
}

// The staged image against ota_0, byte for byte, whatever its manifest says:
// where the hand-off lost bytes when the OS staged the image it runs.
static void diff_staged(void) {
    static uint8_t buf[CHUNK];
    const esp_partition_t *slot = app(ESP_PARTITION_SUBTYPE_APP_OTA_0);
    for (uint32_t off = 0; off + MOY_STAGE_IMAGE <= s_ps_size; off += MOY_STAGE_ALIGN) {
        const moy_stage_t *h = (const moy_stage_t *)(s_ps + off);
        if (memcmp(h->magic, MOY_STAGE_MAGIC, 8) != 0) {
            continue;
        }
        uint32_t len = h->image_len, bad = 0, runs = 0, rs = 0, re = 0;
        const uint8_t *img = s_ps + off + MOY_STAGE_IMAGE;
        char line[400];
        int at = 0;
        for (uint32_t o = 0; o < len && len <= slot->size; o += CHUNK) {
            size_t n = len - o < CHUNK ? len - o : CHUNK;
            esp_partition_read(slot, o, buf, n);
            for (size_t i = 0; i < n; i++) {
                if (img[o + i] == buf[i]) {
                    continue;
                }
                bad++;
                uint32_t x = o + i;
                if (runs > 0 && x <= re + 64) {
                    re = x + 1;
                    continue;
                }
                if (runs > 0 && at < (int)sizeof(line) - 32) {
                    at += snprintf(line + at, sizeof(line) - at, " [%lx,%lx)", (unsigned long)rs, (unsigned long)re);
                }
                runs++;
                rs = x;
                re = x + 1;
            }
        }
        if (runs > 0 && at < (int)sizeof(line) - 32) {
            at += snprintf(line + at, sizeof(line) - at, " [%lx,%lx)", (unsigned long)rs, (unsigned long)re);
        }
        line[at] = 0;
        printf("PSK diff stage at paddr 0x%lx image=%lu bad_bytes=%lu runs=%lu%s\n", (unsigned long)off,
               (unsigned long)len, (unsigned long)bad, (unsigned long)runs, line);
    }
    printf("PSK diff end\n");
}

static void bench(void) {
    usb_serial_jtag_driver_config_t cfg = {.rx_buffer_size = 1024, .tx_buffer_size = 1024};
    usb_serial_jtag_driver_install(&cfg);
    char line[96];
    int n = 0;
    printf("PSK ready reason=%d\n", (int)esp_reset_reason());
    for (;;) {
        uint8_t c;
        if (usb_serial_jtag_read_bytes(&c, 1, pdMS_TO_TICKS(100)) != 1) {
            continue;
        }
        if (c != '\n' && c != '\r') {
            if (n < (int)sizeof(line) - 1) {
                line[n++] = (char)c;
            }
            continue;
        }
        line[n] = 0;
        n = 0;
        char a[32] = "", b[32] = "";
        if (sscanf(line, "%31s %31s", a, b) < 1) {
            continue;
        }
        if (strcmp(a, "fill") == 0) {
            fill((uint32_t)strtoul(b, NULL, 10), strstr(line, "nowb") == NULL);
        } else if (strcmp(a, "check") == 0) {
            check((uint32_t)strtoul(b, NULL, 10));
        } else if (strcmp(a, "reset") == 0) {
            reset(b);
        } else if (strcmp(a, "run") == 0) {
            int r = run();
            printf("PSK run %d\n", r);
            if (r == 1) {
                esp_restart();
            }
        } else if (strcmp(a, "scan") == 0) {
            source_t s;
            memset(&s, 0, sizeof(s));
            int r = find_psram(&s);
            if (r == 1) {
                static uint8_t buf[CHUNK];
                uint8_t got[32];
                uint32_t t0 = ms();
                int ok = sha_of(&s, buf, got) == 0 && memcmp(got, s.want.sha, 32) == 0;
                printf("PSK scan sha %s %lu ms\n", ok ? "ok" : "BAD", (unsigned long)(ms() - t0));
            }
            printf("PSK scan %d\n", r);
        } else if (strcmp(a, "cut") == 0) {
            arm_cut((uint32_t)strtoul(b, NULL, 10));
            int r = run();
            printf("PSK run %d\n", r);
            if (r == 1) {
                esp_restart();
            }
#if INSTALLER_CARD
        } else if (strcmp(a, "cardfail") == 0) {
            s_card_fail_at = (uint32_t)strtoul(b, NULL, 10);
            int r = run();
            printf("PSK run %d\n", r);
            s_card_fail_at = UINT32_MAX;
#endif
        } else if (strcmp(a, "diff") == 0) {
            diff_staged();
        } else if (strcmp(a, "boot") == 0) {
            const esp_partition_t *p = app(strcmp(b, "ota0") == 0 ? ESP_PARTITION_SUBTYPE_APP_OTA_0
                                                                 : ESP_PARTITION_SUBTYPE_APP_FACTORY);
            printf("PSK boot %s %s\n", b, p && esp_ota_set_boot_partition(p) == ESP_OK ? "ok" : "failed");
        } else if (strcmp(a, "settle") == 0) {
            settle();
        } else if (strcmp(a, "why") == 0) {
            printf("PSK ready reason=%d raw=%d\n", (int)esp_reset_reason(), (int)esp_rom_get_reset_reason(0));
        }
        printf("PSK done %s\n", a);
    }
}
#endif

void app_main(void) {
    printf("PSK boot %s reason=%d raw=%d running=%s\n", BOARD_ID, (int)esp_reset_reason(),
           (int)esp_rom_get_reset_reason(0), esp_ota_get_running_partition()->label);
#if SPIKE_CRASH
    printf("PSK crash image: abort before confirming\n");
    abort();
#endif
    ps_map();
#if INSTALLER_DISPLAY
    uint32_t t0 = ms();
    int up = display_up(s_ps, s_ps_size);
    printf("PSK display %s %lu ms\n", up == 0 ? "up" : "failed", (unsigned long)(ms() - t0));
    display_line(0, "Moybyte installer");
#endif
#if SPIKE_BENCH
    bench();
#else
    for (;;) {
        int r = run();
        if (r == 1) {
            esp_restart();
        }
        // A stage refused before the erase leaves ota_0 as it was: back to it.
        settle();
#if INSTALLER_CARD
        card_down();
#endif
        vTaskDelay(pdMS_TO_TICKS(2000));
    }
#endif
}
