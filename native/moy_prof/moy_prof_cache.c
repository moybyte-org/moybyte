// moy_prof.cache(): the cache controller's own hit and miss counters.
//
// The cache a flash-bound frame waits on is Espressif's, outside the core, so
// the core's performance monitor (PERFCNT) cannot see its misses: the S3's
// Xtensa declares no cache of its own and its miss events read ~0, and the
// P4's RISC-V counts cycles and retired instructions only. The cache
// controller counts its own traffic, and that is the reading that says whether
// a frame misses on CODE (the instruction bus) or on DATA (the data bus).
//
//   S3  EXTMEM: ibus accesses and misses, dbus accesses and misses.
//       Free-running; arming clears them. The dbus miss is the register named
//       for PSRAM: it counts a data miss to flash too (a 1 MB scan of rodata
//       adds one per 32-byte line), and the one named for flash stays 0
//       (measured on a T-Deck, 2026-12-18), so the S3 cannot say which of the
//       two a data miss went to.
//   P4  L1: each core's ICache and the DCache's two core buses, hits and
//       misses; L2: the same buses' hits, misses and next-level reads (the
//       lines filled from flash or PSRAM). Counting only while enabled.
//
// The registers are 32 bits and an L1 counter on the P4 can pass 2^32 in
// seconds, so while armed a one-second esp_timer folds each register's
// difference into a 64-bit total; a read folds once more. Each name is
// `group.field`, and a group's total is its `acs`, or `hit` + `miss`.
//
// cache(1) arms and zeroes, cache(0) disarms, cache() returns the totals as a
// tuple of (name, count). On a chip without counters each returns None.

#include "py/obj.h"
#include "py/runtime.h"

#ifdef ESP_IDF_VERSION
#include "sdkconfig.h"
#endif

#if defined(ESP_IDF_VERSION) && (CONFIG_IDF_TARGET_ESP32S3 || CONFIG_IDF_TARGET_ESP32P4)

#include <string.h>
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "soc/soc.h"

typedef struct {
    const char *name;
    uint32_t reg[2];    // summed; 0 ends the list
} moy_cc_t;

#if CONFIG_IDF_TARGET_ESP32S3
#include "soc/extmem_reg.h"

static const moy_cc_t k_cc[] = {
    { "i.acs",   { EXTMEM_IBUS_ACS_CNT_REG, 0 } },
    { "i.miss",  { EXTMEM_IBUS_ACS_MISS_CNT_REG, 0 } },
    { "d.acs",   { EXTMEM_DBUS_ACS_CNT_REG, 0 } },
    { "d.miss",  { EXTMEM_DBUS_ACS_SPIRAM_MISS_CNT_REG, 0 } },
};

static void moy_cc_hw(bool on) {
    if (on) {
        REG_WRITE(EXTMEM_CACHE_ACS_CNT_CLR_REG,
                  EXTMEM_ICACHE_ACS_CNT_CLR | EXTMEM_DCACHE_ACS_CNT_CLR);
    }
}

#else   // ESP32-P4
#include "soc/cache_reg.h"

static const moy_cc_t k_cc[] = {
    { "i.hit",    { CACHE_L1_IBUS0_ACS_HIT_CNT_REG,  CACHE_L1_IBUS1_ACS_HIT_CNT_REG } },
    { "i.miss",   { CACHE_L1_IBUS0_ACS_MISS_CNT_REG, CACHE_L1_IBUS1_ACS_MISS_CNT_REG } },
    { "d.hit",    { CACHE_L1_DBUS0_ACS_HIT_CNT_REG,  CACHE_L1_DBUS1_ACS_HIT_CNT_REG } },
    { "d.miss",   { CACHE_L1_DBUS0_ACS_MISS_CNT_REG, CACHE_L1_DBUS1_ACS_MISS_CNT_REG } },
    { "l2i.hit",  { CACHE_L2_IBUS0_ACS_HIT_CNT_REG,  CACHE_L2_IBUS1_ACS_HIT_CNT_REG } },
    { "l2i.miss", { CACHE_L2_IBUS0_ACS_MISS_CNT_REG, CACHE_L2_IBUS1_ACS_MISS_CNT_REG } },
    { "l2i.fill", { CACHE_L2_IBUS0_ACS_NXTLVL_RD_CNT_REG, CACHE_L2_IBUS1_ACS_NXTLVL_RD_CNT_REG } },
    { "l2d.hit",  { CACHE_L2_DBUS0_ACS_HIT_CNT_REG,  CACHE_L2_DBUS1_ACS_HIT_CNT_REG } },
    { "l2d.miss", { CACHE_L2_DBUS0_ACS_MISS_CNT_REG, CACHE_L2_DBUS1_ACS_MISS_CNT_REG } },
    { "l2d.fill", { CACHE_L2_DBUS0_ACS_NXTLVL_RD_CNT_REG, CACHE_L2_DBUS1_ACS_NXTLVL_RD_CNT_REG } },
};

#define MOY_CC_L1_ENA (CACHE_L1_IBUS0_CNT_ENA | CACHE_L1_IBUS1_CNT_ENA \
                       | CACHE_L1_DBUS0_CNT_ENA | CACHE_L1_DBUS1_CNT_ENA)
#define MOY_CC_L1_CLR (CACHE_L1_IBUS0_CNT_CLR | CACHE_L1_IBUS1_CNT_CLR \
                       | CACHE_L1_DBUS0_CNT_CLR | CACHE_L1_DBUS1_CNT_CLR)
#define MOY_CC_L2_ENA (CACHE_L2_IBUS0_CNT_ENA | CACHE_L2_IBUS1_CNT_ENA \
                       | CACHE_L2_DBUS0_CNT_ENA | CACHE_L2_DBUS1_CNT_ENA)
#define MOY_CC_L2_CLR (CACHE_L2_IBUS0_CNT_CLR | CACHE_L2_IBUS1_CNT_CLR \
                       | CACHE_L2_DBUS0_CNT_CLR | CACHE_L2_DBUS1_CNT_CLR)

static void moy_cc_hw(bool on) {
    if (on) {
        REG_SET_BIT(CACHE_L1_CACHE_ACS_CNT_CTRL_REG, MOY_CC_L1_CLR);
        REG_SET_BIT(CACHE_L2_CACHE_ACS_CNT_CTRL_REG, MOY_CC_L2_CLR);
        REG_SET_BIT(CACHE_L1_CACHE_ACS_CNT_CTRL_REG, MOY_CC_L1_ENA);
        REG_SET_BIT(CACHE_L2_CACHE_ACS_CNT_CTRL_REG, MOY_CC_L2_ENA);
    } else {
        REG_CLR_BIT(CACHE_L1_CACHE_ACS_CNT_CTRL_REG, MOY_CC_L1_ENA);
        REG_CLR_BIT(CACHE_L2_CACHE_ACS_CNT_CTRL_REG, MOY_CC_L2_ENA);
    }
}
#endif

#define MOY_CC_N (sizeof(k_cc) / sizeof(k_cc[0]))

static uint64_t s_cc_total[MOY_CC_N];
static uint32_t s_cc_last[MOY_CC_N][2];
static esp_timer_handle_t s_cc_timer = NULL;
static portMUX_TYPE s_cc_mux = portMUX_INITIALIZER_UNLOCKED;

static void moy_cc_fold(void) {
    portENTER_CRITICAL_SAFE(&s_cc_mux);
    for (size_t i = 0; i < MOY_CC_N; i++) {
        for (int j = 0; j < 2 && k_cc[i].reg[j]; j++) {
            uint32_t now = REG_READ(k_cc[i].reg[j]);
            s_cc_total[i] += (uint32_t)(now - s_cc_last[i][j]);
            s_cc_last[i][j] = now;
        }
    }
    portEXIT_CRITICAL_SAFE(&s_cc_mux);
}

static void moy_cc_tick(void *arg) {
    (void)arg;
    moy_cc_fold();
}

static void moy_cc_disarm(void) {
    if (s_cc_timer != NULL) {
        esp_timer_stop(s_cc_timer);
        esp_timer_delete(s_cc_timer);
        s_cc_timer = NULL;
        moy_cc_fold();
        moy_cc_hw(false);
    }
}

static mp_obj_t moy_prof_cache(size_t n_args, const mp_obj_t *args) {
    if (n_args == 1) {
        moy_cc_disarm();
        if (!mp_obj_is_true(args[0])) {
            return mp_const_none;
        }
        moy_cc_hw(true);
        portENTER_CRITICAL(&s_cc_mux);
        for (size_t i = 0; i < MOY_CC_N; i++) {
            s_cc_total[i] = 0;
            for (int j = 0; j < 2 && k_cc[i].reg[j]; j++) {
                s_cc_last[i][j] = REG_READ(k_cc[i].reg[j]);
            }
        }
        portEXIT_CRITICAL(&s_cc_mux);
        const esp_timer_create_args_t ta = {
            .callback = moy_cc_tick,
            .name = "moy_cachecnt",
        };
        if (esp_timer_create(&ta, &s_cc_timer) != ESP_OK) {
            s_cc_timer = NULL;
            mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("could not arm the timer"));
        }
        esp_timer_start_periodic(s_cc_timer, 1000000);
        return mp_const_true;
    }
    if (s_cc_timer != NULL) {
        moy_cc_fold();
    }
    mp_obj_t items[MOY_CC_N];
    for (size_t i = 0; i < MOY_CC_N; i++) {
        mp_obj_t pair[2] = {
            mp_obj_new_str(k_cc[i].name, strlen(k_cc[i].name)),
            mp_obj_new_int_from_ull(s_cc_total[i]),
        };
        items[i] = mp_obj_new_tuple(2, pair);
    }
    return mp_obj_new_tuple(MOY_CC_N, items);
}

#else   // no cache counters: the host, and a chip this does not name

static mp_obj_t moy_prof_cache(size_t n_args, const mp_obj_t *args) {
    (void)n_args; (void)args;
    return mp_const_none;
}

#endif

MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_prof_cache_obj, 0, 1, moy_prof_cache);
