// moy_prof.xip(addr_or_list, on=True): 64 KB pages of the image's cached
// flash (text through the instruction bus, rodata through the data bus)
// served from a PSRAM copy instead (a block of the ledger's KERNEL row,
// moy_mem.h), or back from flash, while the console runs: the A/B of a
// placement, run against run, on one image. An S3's MMU entry says, per
// page, whether a cache miss refills from flash or from PSRAM, one table for
// both buses, so the switch is a copy of the page, its lines written back,
// and the entry pointed at the copy. The bytes are the same either way, so a
// line cached before the switch stays right and a fetch that crosses it
// reads the same thing. The shipped placement is the kernel's
// (native/moy_kernel/moy_hot.c), whose pages this does not touch.
//
//   xip(addr)        the page holding addr from PSRAM
//   xip([a, b, ...]) those pages, copied into one PSRAM block
//   xip(x, False)    the pages back from flash, each block freed once all of
//                    its pages are back
//   xip()            the pages served from PSRAM, as their I-bus addresses
//
// A copy is never written while its pages are mapped. None on a chip
// without the table.

#include "py/obj.h"
#include "py/runtime.h"

#ifdef ESP_IDF_VERSION
#include "sdkconfig.h"
#endif

#if defined(ESP_IDF_VERSION) && CONFIG_IDF_TARGET_ESP32S3 && CONFIG_SPIRAM

#include <string.h>
#include "rom/cache.h"
#include "soc/soc.h"
#include "soc/ext_mem_defs.h"

#include "moy_kmem.h"
#include "moy_mem.h"

#define XIP_PAGE 0x10000u
#define XIP_MAX 128

typedef struct {
    uint16_t entry;
    uint32_t was;       // the flash entry; UINT32_MAX once it is back
    void *block;        // the PSRAM block the copy lies in
} xip_page_t;

// The pages served from PSRAM: made at the first switch, in the region, so a
// profiling tool costs internal SRAM nothing.
static xip_page_t *s_xip;
static int s_xip_n;

static volatile uint32_t *xip_entry(uint32_t e) {
    return (volatile uint32_t *)(DR_REG_MMU_TABLE + e * 4);
}

static int xip_find(uint32_t e) {
    for (int i = 0; i < s_xip_n; i++) {
        if (s_xip[i].entry == e && s_xip[i].was != UINT32_MAX) {
            return i;
        }
    }
    return -1;
}

static uint32_t xip_page_entry(mp_obj_t a) {
    uint32_t addr = mp_obj_get_int_truncated(a);
    bool ibus = addr >= SOC_MMU_IBUS_VADDR_BASE && addr < SOC_MMU_IBUS_VADDR_BASE + 0x2000000;
    bool dbus = addr >= SOC_MMU_DBUS_VADDR_BASE && addr < SOC_MMU_DBUS_VADDR_BASE + 0x2000000;
    if (!ibus && !dbus) {
        mp_raise_ValueError(MP_ERROR_TEXT("not a cached flash address"));
    }
    return (addr & SOC_MMU_VADDR_MASK) >> 16;
}

static mp_obj_t moy_prof_xip(size_t n_args, const mp_obj_t *args) {
    if (n_args == 0) {
        mp_obj_t l = mp_obj_new_list(0, NULL);
        for (int i = 0; i < s_xip_n; i++) {
            if (s_xip[i].was == UINT32_MAX) {
                continue;
            }
            mp_obj_list_append(l, mp_obj_new_int_from_uint(
                SOC_MMU_IBUS_VADDR_BASE + ((uint32_t)s_xip[i].entry << 16)));
        }
        return l;
    }
    size_t n;
    mp_obj_t *items;
    mp_obj_t one = args[0];
    if (mp_obj_is_int(args[0])) {
        n = 1;
        items = &one;
    } else {
        mp_obj_get_array(args[0], &n, &items);
    }
    bool on = n_args < 2 || mp_obj_is_true(args[1]);
    if (!on) {
        // back from flash: every entry of the list first, then each block
        // whose pages are all back
        for (size_t k = 0; k < n; k++) {
            int at = xip_find(xip_page_entry(items[k]));
            if (at >= 0) {
                *xip_entry(s_xip[at].entry) = s_xip[at].was;
                s_xip[at].was = UINT32_MAX;
            }
        }
        for (int i = 0; i < s_xip_n; i++) {
            void *b = s_xip[i].block;
            bool held = false;
            for (int j = 0; j < s_xip_n && !held; j++) {
                held = s_xip[j].block == b && s_xip[j].was != UINT32_MAX;
            }
            if (b != NULL && !held) {
                (void)moy_mem_give(b);
                for (int j = 0; j < s_xip_n; j++) {
                    if (s_xip[j].block == b) {
                        s_xip[j].block = NULL;
                    }
                }
            }
        }
        for (int i = 0; i < s_xip_n;) {
            if (s_xip[i].was == UINT32_MAX && s_xip[i].block == NULL) {
                s_xip[i] = s_xip[--s_xip_n];
            } else {
                i++;
            }
        }
        return mp_const_true;
    }
    uint32_t want[XIP_MAX];
    size_t m = 0;
    for (size_t k = 0; k < n; k++) {
        uint32_t e = xip_page_entry(items[k]);
        bool dup = xip_find(e) >= 0;
        for (size_t j = 0; j < m && !dup; j++) {
            dup = want[j] == e;
        }
        if (dup) {
            continue;
        }
        if (*xip_entry(e) & (SOC_MMU_INVALID | SOC_MMU_ACCESS_SPIRAM)) {
            mp_raise_ValueError(MP_ERROR_TEXT("not a flash page"));
        }
        if (m + s_xip_n == XIP_MAX) {
            mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("too many pages"));
        }
        want[m++] = e;
    }
    if (m == 0) {
        return mp_const_false;
    }
    if (s_xip == NULL && (s_xip = moy_kalloc(XIP_MAX * sizeof *s_xip, MOY_LIFE_BOARD,
                                             MOY_KMEM_PSRAM)) == NULL) {
        mp_raise_type(&mp_type_MemoryError);
    }
    uint8_t *copy = moy_mem_take(moy_mem_kind_row(MOY_MEM_KERNEL), XIP_PAGE * m, XIP_PAGE,
                                 MOY_KMEM_PSRAM);
    if (copy == NULL) {
        mp_raise_type(&mp_type_MemoryError);
    }
    for (size_t j = 0; j < m; j++) {
        uint8_t *pg = copy + j * XIP_PAGE;
        memcpy(pg, (const void *)(SOC_MMU_DBUS_VADDR_BASE + (want[j] << 16)), XIP_PAGE);
        Cache_WriteBack_Addr((uint32_t)pg, XIP_PAGE);
        uint32_t phys = *xip_entry(((uint32_t)pg & SOC_MMU_VADDR_MASK) >> 16) & SOC_MMU_VALID_VAL_MASK;
        s_xip[s_xip_n++] = (xip_page_t){
            .entry = (uint16_t)want[j], .was = *xip_entry(want[j]), .block = copy,
        };
        *xip_entry(want[j]) = phys | SOC_MMU_ACCESS_SPIRAM | SOC_MMU_VALID;
    }
    return mp_const_true;
}

#else

static mp_obj_t moy_prof_xip(size_t n_args, const mp_obj_t *args) {
    (void)n_args; (void)args;
    return mp_const_none;
}

#endif

MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_prof_xip_obj, 0, 2, moy_prof_xip);
