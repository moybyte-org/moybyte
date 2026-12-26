// The P4's L2 cache: its size and its line are this start's, not the image's.
//
// The image is linked for 512 KB, the largest cache there is: a line of 128
// bytes, and no static data in the 256 KB from MOY_L2_SPARE_AT, which are the
// cache at 512 KB and SRAM at 256 KB. ESP-IDF takes the size from the same
// config value as the linker script does, so a console's start puts it right in
// the two places it is read: the cache is set to 256 KB of 64-byte lines as the
// app turns it on, and the spare is one more of the heap's SRAM regions, beside
// the one the ROM's data ends, as an image linked for 256 KB has it.
//
// The bootloader's own size matters to neither: a P4's app loads below its
// bootloader, away from the cache at any size.
#include "moy_platform.h"

#if defined(MOY_ON_BOARD) && CONFIG_IDF_TARGET_ESP32P4 && CONFIG_CACHE_L2_CACHE_512KB
#include <string.h>

#include "esp_attr.h"
#include "heap_memory_layout.h"
#include "rom/cache.h"

#define MOY_L2_SPARE_AT 0x4ff40000
#define MOY_L2_SPARE_N 0x40000

#if !CONFIG_ESP32P4_SELECTS_REV_LESS_V3
#error "from revision 3 on a P4's cache lies at the other end of its SRAM: this file is for the ones before"
#endif

void __real_cache_hal_init(void);
void __wrap_cache_hal_init(void);
void IRAM_ATTR __wrap_cache_hal_init(void) {
    __real_cache_hal_init();
    Cache_Set_L2_Cache_Mode(CACHE_SIZE_256K, 8, CACHE_LINE_SIZE_64B);
    Cache_Invalidate_All(CACHE_MAP_L2_CACHE);
}

size_t __real_soc_get_available_memory_regions(soc_memory_region_t *regions);
size_t __wrap_soc_get_available_memory_regions(soc_memory_region_t *regions);
size_t __wrap_soc_get_available_memory_regions(soc_memory_region_t *regions) {
    size_t n = __real_soc_get_available_memory_regions(regions);
    for (size_t i = 0; i < n && n < soc_get_available_memory_region_max_count(); i++) {
        if (regions[i].startup_stack) {
            // Its type, and like it the heap's once the start is over.
            memmove(&regions[i + 2], &regions[i + 1], (n - i - 1) * sizeof regions[0]);
            regions[i + 1] = regions[i];
            regions[i + 1].start = regions[i + 1].iram_address = MOY_L2_SPARE_AT;
            regions[i + 1].size = MOY_L2_SPARE_N;
            return n + 1;
        }
    }
    return n;
}
#endif
