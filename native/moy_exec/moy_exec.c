// moy_exec: the P4's publish of code a module wrote (moy_exec.h).

#include "esp_cache.h"
#include "esp_private/esp_cache_private.h"
#include "hal/cache_ll.h"
#include "sdkconfig.h"

#include "moy_exec.h"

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
