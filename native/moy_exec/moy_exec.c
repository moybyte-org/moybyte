// moy_exec: code a module wrote, published (moy_exec.h): a P4's and an
// ESP32-S3's.

#include "esp_cache.h"
#include "sdkconfig.h"

#include "moy_exec.h"

#if CONFIG_IDF_TARGET_ESP32S3
#include "soc/ext_mem_defs.h"

// One MMU table serves both buses, so the PSRAM a mapping lies in runs at one
// offset, where the instruction bus reads it.
uint32_t moy_exec_at(uint32_t code) {
    return code >= SOC_DRAM0_CACHE_ADDRESS_LOW && code < SOC_DRAM0_CACHE_ADDRESS_HIGH
           ? code - SOC_DRAM0_CACHE_ADDRESS_LOW + SOC_IRAM0_CACHE_ADDRESS_LOW : 0;
}

// The cores share one I-cache. esp_cache_msync holds the sync lock.
static int drop(uint32_t code, size_t n) {
    const uint32_t line = CONFIG_ESP32S3_INSTRUCTION_CACHE_LINE_SIZE;
    uint32_t x = moy_exec_at(code), lo = x & ~(line - 1u), hi = (x + (uint32_t)n + line - 1u) & ~(line - 1u);
    return x != 0 && esp_cache_msync((void *)lo, hi - lo,
                                     ESP_CACHE_MSYNC_FLAG_DIR_M2C | ESP_CACHE_MSYNC_FLAG_TYPE_INST) == ESP_OK
           ? 0 : -1;
}

int moy_exec_sync(uint32_t code, size_t n) {
    if (n == 0) {
        return 0;
    }
    if (moy_exec_at(code) == 0
        || esp_cache_msync((void *)code, n,
                           ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_UNALIGNED) != ESP_OK
        || drop(code, n) != 0) {
        return -1;
    }
    __asm__ volatile("isync" ::: "memory");
    return 0;
}

void moy_exec_drop(uint32_t code, size_t n) {
    (void)drop(code, n);
}
#else
#include "esp_private/esp_cache_private.h"
#include "hal/cache_ll.h"

int moy_exec_sync(uint32_t code, size_t n) {
    if (n == 0) {
        return 0;
    }
    if (esp_cache_msync((void *)code, n,
                        ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_UNALIGNED) != ESP_OK) {
        return -1;
    }
    // The cache has one sync engine for both cores, which ESP-IDF drives
    // from either under one lock (tests/test_native_cache_sync.py).
    const uint32_t line = CONFIG_CACHE_L1_CACHE_LINE_SIZE;
    uint32_t begin = code & ~(line - 1u);
    uint32_t end = (code + (uint32_t)n + line - 1u) & ~(line - 1u);
    esp_cache_sync_ops_enter_critical_section();
    cache_ll_l1_invalidate_icache_addr(CACHE_LL_ID_ALL, begin, end - begin);
    esp_cache_sync_ops_exit_critical_section();
    __asm__ volatile("fence.i" ::: "memory");
    return 0;
}

uint32_t moy_exec_at(uint32_t code) {
    return code;
}
#endif
