// moy_hot: the frame's hot code, packed at the head of the S3's flash text
// and served from PSRAM (#77).
//
// THE PACKING. The functions a frame runs in flash (the VM's calls and
// lookups, the collector, libmoy's raster, the loop, the input and present
// paths, the FreeRTOS calls they make) are about 80 KB, spread by the link
// order over most of the image's 3 MB of text, so a frame's code misses all
// over it. moy_hot.ld names them, and the linker's section ordering
// (`--section-ordering-file`, micropython.cmake) places them first in
// .flash.text, literals then code, ending at _moy_hot_text_end. A function
// the list names that ESP-IDF places in IRAM stays there: the IRAM rule
// comes first in the script. `tools/hot_code.py` writes the list from the
// sampled profile of the perf ledger's carts, and checks each build's
// placement.
//
// THE PSRAM PAGES. An instruction-cache miss refills a 32-byte line from
// flash over four lines at 120 MHz, or from the octal PSRAM over eight lines
// at both edges of the same clock, which is about twice as fast. An S3's MMU
// says, for each 64 KB page of the cached address space, which of the two a
// miss reads, one table for both buses. moy_hot_boot copies the packed
// pages into one PSRAM block taken at start, before the heap is cut, writes
// the copy back from the data cache and points each page's entry at its
// copy. The bytes are the same either way, so a line cached before the
// switch is still right and a fetch on the other core reads the same thing
// across it. The copy is never written or freed. A board takes it with
// MOY_HOT_PSRAM in its mpconfigboard.h, where its PSRAM is faster than its
// flash; the packing alone costs nothing.
//
// What reads an entry back: esp_ota_get_running_partition() finds the
// running slot from the flash address of its own code, once, and keeps the
// answer, so it is asked before the switch (a PSRAM entry names no flash).

#include "py/mpconfig.h"

#ifdef ESP_IDF_VERSION
#include "sdkconfig.h"
#endif

#if defined(ESP_IDF_VERSION) && CONFIG_IDF_TARGET_ESP32S3 && CONFIG_SPIRAM && defined(MOY_HOT_PSRAM)

#include <stdint.h>
#include <string.h>

#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "rom/cache.h"
#include "soc/ext_mem_defs.h"
#include "soc/soc.h"

#define HOT_PAGE 0x10000u

extern char _text_start[];
extern char _moy_hot_text_end[];

void moy_hot_boot(void) {
    uint32_t lo = (uint32_t)_text_start & ~(HOT_PAGE - 1);
    uint32_t hi = ((uint32_t)_moy_hot_text_end + HOT_PAGE - 1) & ~(HOT_PAGE - 1);
    uint32_t n = (hi - lo) / HOT_PAGE;
    if (n == 0) {
        return;
    }
    (void)esp_ota_get_running_partition();
    uint8_t *copy = heap_caps_aligned_alloc(HOT_PAGE, n * HOT_PAGE, MALLOC_CAP_SPIRAM);
    if (copy == NULL) {
        ESP_LOGW("moy_hot", "no PSRAM for %u pages: the hot code stays in flash", (unsigned)n);
        return;
    }
    volatile uint32_t *mmu = (volatile uint32_t *)DR_REG_MMU_TABLE;
    for (uint32_t k = 0; k < n; k++) {
        uint32_t e = ((lo & SOC_MMU_VADDR_MASK) >> 16) + k;
        uint8_t *pg = copy + k * HOT_PAGE;
        memcpy(pg, (const void *)(SOC_MMU_DBUS_VADDR_BASE + (e << 16)), HOT_PAGE);
        Cache_WriteBack_Addr((uint32_t)pg, HOT_PAGE);
        uint32_t phys = mmu[((uint32_t)pg & SOC_MMU_VADDR_MASK) >> 16] & SOC_MMU_VALID_VAL_MASK;
        mmu[e] = phys | SOC_MMU_ACCESS_SPIRAM | SOC_MMU_VALID;
    }
    ESP_LOGI("moy_hot", "%u pages of hot code from PSRAM", (unsigned)n);
}

#endif
