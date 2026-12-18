// moy_prof.xip(addr, on=True): one 64 KB page of the image's cached flash
// (text through the instruction bus, rodata through the data bus) served from
// a PSRAM copy instead, or back from flash. An S3's MMU entry says, per page,
// whether a cache miss refills from flash or from PSRAM, and the two share one
// table for both buses, so the switch is one word: a copy of the page, its
// lines written back, and the entry pointed at the copy's PSRAM page. The
// bytes are the same either way, so a line cached before the switch stays
// right and a fetch that crosses it reads the same thing.
//
//   xip(addr)        the page holding addr from PSRAM; True, or False if it
//                    already is
//   xip(addr, False) the page back from flash and its copy freed
//   xip()            the pages served from PSRAM, as their I-bus addresses
//
// The copy is never written after the switch, and only this file frees it.

#include "py/obj.h"
#include "py/runtime.h"

#ifdef ESP_IDF_VERSION
#include "sdkconfig.h"
#endif

#if defined(ESP_IDF_VERSION) && CONFIG_IDF_TARGET_ESP32S3 && CONFIG_SPIRAM

#include <string.h>
#include "esp_heap_caps.h"
#include "rom/cache.h"
#include "soc/soc.h"
#include "soc/ext_mem_defs.h"

#define XIP_PAGE 0x10000u
#define XIP_MAX 64

typedef struct {
    uint16_t entry;
    uint32_t was;
    void *copy;
} xip_page_t;

static xip_page_t s_xip[XIP_MAX];
static int s_xip_n;

static volatile uint32_t *xip_entry(uint32_t e) {
    return (volatile uint32_t *)(DR_REG_MMU_TABLE + e * 4);
}

static int xip_find(uint32_t e) {
    for (int i = 0; i < s_xip_n; i++) {
        if (s_xip[i].entry == e) {
            return i;
        }
    }
    return -1;
}

static mp_obj_t moy_prof_xip(size_t n_args, const mp_obj_t *args) {
    if (n_args == 0) {
        mp_obj_t l = mp_obj_new_list(0, NULL);
        for (int i = 0; i < s_xip_n; i++) {
            mp_obj_list_append(l, mp_obj_new_int_from_uint(
                SOC_MMU_IBUS_VADDR_BASE + ((uint32_t)s_xip[i].entry << 16)));
        }
        return l;
    }
    uint32_t addr = mp_obj_get_int_truncated(args[0]);
    bool on = n_args < 2 || mp_obj_is_true(args[1]);
    bool ibus = addr >= SOC_MMU_IBUS_VADDR_BASE && addr < SOC_MMU_IBUS_VADDR_BASE + 0x2000000;
    bool dbus = addr >= SOC_MMU_DBUS_VADDR_BASE && addr < SOC_MMU_DBUS_VADDR_BASE + 0x2000000;
    if (!ibus && !dbus) {
        mp_raise_ValueError(MP_ERROR_TEXT("not a cached flash address"));
    }
    uint32_t e = (addr & SOC_MMU_VADDR_MASK) >> 16;
    int at = xip_find(e);
    if (!on) {
        if (at < 0) {
            return mp_const_false;
        }
        *xip_entry(e) = s_xip[at].was;
        heap_caps_free(s_xip[at].copy);
        s_xip[at] = s_xip[--s_xip_n];
        return mp_const_true;
    }
    if (at >= 0) {
        return mp_const_false;
    }
    uint32_t was = *xip_entry(e);
    if (was & (SOC_MMU_INVALID | SOC_MMU_ACCESS_SPIRAM)) {
        mp_raise_ValueError(MP_ERROR_TEXT("not a flash page"));
    }
    if (s_xip_n == XIP_MAX) {
        mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("too many pages"));
    }
    void *copy = heap_caps_aligned_alloc(XIP_PAGE, XIP_PAGE, MALLOC_CAP_SPIRAM);
    if (copy == NULL) {
        mp_raise_type(&mp_type_MemoryError);
    }
    memcpy(copy, (const void *)(SOC_MMU_DBUS_VADDR_BASE + (e << 16)), XIP_PAGE);
    Cache_WriteBack_Addr((uint32_t)copy, XIP_PAGE);
    uint32_t ce = ((uint32_t)copy & SOC_MMU_VADDR_MASK) >> 16;
    uint32_t phys = *xip_entry(ce) & SOC_MMU_VALID_VAL_MASK;
    s_xip[s_xip_n++] = (xip_page_t){ .entry = (uint16_t)e, .was = was, .copy = copy };
    *xip_entry(e) = phys | SOC_MMU_ACCESS_SPIRAM | SOC_MMU_VALID;
    return mp_const_true;
}

#else

static mp_obj_t moy_prof_xip(size_t n_args, const mp_obj_t *args) {
    (void)n_args; (void)args;
    return mp_const_none;
}

#endif

MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_prof_xip_obj, 0, 2, moy_prof_xip);
