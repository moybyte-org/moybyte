// Moybyte moy_alloc: memory OUTSIDE the MicroPython gc heap, in two shapes.
//
// malloc_dma(size, caps) -> a writable memoryview of cache-line-aligned
// heap_caps memory that is never freed: the panel and the PPA DMA out of these
// buffers, and a device-lifetime allocation is what a scan buffer, a paint
// buffer and a layer are (device/dsi_panel.py, device/device_canvas.py).
//
// alloc/free (#186) is the registry-backed pair beside it, for payloads that
// must not be walked by every gc mark phase; runtime/toolkit/moybuf.py is the Python
// discipline over it. See the moy_buf block below for what the registry buys.

#include "moy_alloc.h"

#include "py/obj.h"
#include "py/runtime.h"
#include "py/objarray.h"
#include "py/binary.h"

#ifdef ESP_IDF_VERSION
#include "sdkconfig.h"
#include "esp_heap_caps.h"
#include <string.h>
#include "moy_pages.h"
#define MOY_HAVE_HEAP_CAPS 1
#else
#define MOY_HAVE_HEAP_CAPS 0
#ifndef MALLOC_CAP_DMA
#define MALLOC_CAP_DMA 0
#endif
#ifndef MALLOC_CAP_INTERNAL
#define MALLOC_CAP_INTERNAL 0
#endif
#ifndef MALLOC_CAP_SPIRAM
#define MALLOC_CAP_SPIRAM 0
#endif
#endif

// malloc_dma(size, caps=DMA|INTERNAL) -> writable memoryview of `size` bytes.
// The memoryview is marked writable (typecode |= 0x80). There is no free for
// it: a caller that needs one allocates through alloc() instead, and the layer
// pool in device/device_canvas.py is what recycles these.
static mp_obj_t moy_alloc_malloc_dma(size_t n_args, const mp_obj_t *args) {
    mp_int_t size = mp_obj_get_int(args[0]);
    if (size <= 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("size must be positive"));
    }
#if MOY_HAVE_HEAP_CAPS
    uint32_t caps = (n_args > 1)
        ? (uint32_t)mp_obj_get_int(args[1])
        : (MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    /* Moybyte #43: 64-byte (cache-line) aligned. PSRAM framebuffers are now DMA'd
     * directly by the SPI master (no internal bounce), and GDMA-from-PSRAM +
     * esp_cache_msync want a cache-line-aligned base; an unaligned base glitched the
     * frame tail (the Beeper bottom artifact). 64 covers the S3 32/64B line either way. */
    void *buf = heap_caps_aligned_calloc(64, 1, (size_t)size, caps);
#else
    (void)n_args;
    void *buf = m_malloc0((size_t)size);
#endif
    if (buf == NULL) {
        mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT("moy_alloc: out of memory"));
    }
    mp_obj_array_t *view = MP_OBJ_TO_PTR(
        mp_obj_new_memoryview(BYTEARRAY_TYPECODE, (size_t)size, buf));
    view->typecode |= 0x80;  // mark writable
    return MP_OBJ_FROM_PTR(view);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_alloc_malloc_dma_obj, 1, 2, moy_alloc_malloc_dma);

// -- moy_buf (#186): GC-invisible byte storage with an explicit free ---------
//
// MicroPython's GC mark phase conservatively scans every word of every live
// gc-heap block, so warm byte caches (cover runs/bitmaps, RGB565 bakes) tax
// EVERY collect: measured on the T-Deck, live 638KB -> ~114ms a collect,
// live 1427KB -> ~243ms. alloc() places such payloads outside the gc heap
// (PSRAM by default); free() returns them. A registry of live allocations
// makes free() refuse any pointer this module did not hand out -- a wrong
// free raises ValueError instead of corrupting the heap -- and a freed view
// is neutered (len 0, items NULL) so a stale read raises instead of reading
// freed memory. Python-side discipline lives in runtime/toolkit/moybuf.py.

#if MOY_HAVE_HEAP_CAPS
typedef struct _moy_buf_node_t {
    void *ptr;
    size_t size;
    struct _moy_buf_node_t *next;
} moy_buf_node_t;

static moy_buf_node_t *moy_buf_live = NULL;
static size_t moy_buf_count = 0;
static size_t moy_buf_bytes = 0;

// A buffer back where it came from: its pages, or its heap block.
static void buf_release(void *p) {
    if (!moy_pages_free(p)) {
        heap_caps_free(p);
    }
}
#endif

// alloc(size, caps=SPIRAM) -> zeroed writable memoryview outside the gc heap.
// 64-byte aligned like malloc_dma above, and a P4's PSRAM buffer to its
// cache line as well, so a layer buffer from here is a legal GDMA / PPA
// source or destination as well as a byte cache. A PSRAM buffer of
// MOY_PAGES_MIN or more is one heap block where the heap has one, else
// PSRAM pages (native/moy_pages/moy_pages.h), so a heap cut into pieces
// still gives it while the pieces add up; only a buffer the heap could not
// give pays the window's mapping on its reads.
static mp_obj_t moy_alloc_alloc(size_t n_args, const mp_obj_t *args) {
    mp_int_t size = mp_obj_get_int(args[0]);
    if (size <= 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("size must be positive"));
    }
#if MOY_HAVE_HEAP_CAPS
    uint32_t caps = (n_args > 1)
        ? (uint32_t)mp_obj_get_int(args[1])
        : MALLOC_CAP_SPIRAM;
#if CONFIG_IDF_TARGET_ESP32P4
    if (caps & MALLOC_CAP_SPIRAM) {
        caps |= MALLOC_CAP_CACHE_ALIGNED;
    }
#endif
    void *buf = heap_caps_aligned_calloc(64, 1, (size_t)size, caps);
    if (buf == NULL && (caps & MALLOC_CAP_SPIRAM)) {
        buf = moy_pages_alloc((size_t)size);
        if (buf != NULL) {
            memset(buf, 0, (size_t)size);
        }
    }
    if (buf == NULL) {
        mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT("moy_alloc: out of memory"));
    }
    // The node is PSRAM like its buffer: a desk holds dozens, and in internal
    // SRAM each one's 16 B came off the front of the largest free block.
    moy_buf_node_t *node = heap_caps_malloc(sizeof(moy_buf_node_t), MALLOC_CAP_SPIRAM);
    if (node == NULL) {
        node = heap_caps_malloc(sizeof(moy_buf_node_t), MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    }
    if (node == NULL) {
        buf_release(buf);
        mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT("moy_alloc: out of memory"));
    }
    node->ptr = buf;
    node->size = (size_t)size;
    node->next = moy_buf_live;
    moy_buf_live = node;
    moy_buf_count += 1;
    moy_buf_bytes += (size_t)size;
#else
    (void)n_args;
    void *buf = m_malloc0((size_t)size);   // non-IDF build: gc heap, free() no-ops
#endif
    mp_obj_array_t *view = MP_OBJ_TO_PTR(
        mp_obj_new_memoryview(BYTEARRAY_TYPECODE, (size_t)size, buf));
    view->typecode |= 0x80;  // mark writable
    return MP_OBJ_FROM_PTR(view);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_alloc_alloc_obj, 1, 2, moy_alloc_alloc);

// free(view): release an alloc() buffer, matched by its base pointer. (A
// SLICE of the view carries the same base -- mp memoryview slicing offsets a
// separate field -- so a slice would free the whole buffer too; the Python
// owner discipline only ever passes the original view.)
static mp_obj_t moy_alloc_free(mp_obj_t view_in) {
#if MOY_HAVE_HEAP_CAPS
    if (!mp_obj_is_type(view_in, &mp_type_memoryview)) {
        mp_raise_TypeError(MP_ERROR_TEXT("moy_alloc: free() wants a memoryview"));
    }
    mp_obj_array_t *view = MP_OBJ_TO_PTR(view_in);
    void *ptr = view->items;
    moy_buf_node_t **link = &moy_buf_live;
    while (*link != NULL) {
        moy_buf_node_t *node = *link;
        if (node->ptr == ptr) {
            *link = node->next;
            moy_buf_count -= 1;
            moy_buf_bytes -= node->size;
            buf_release(node->ptr);
            heap_caps_free(node);
            view->len = 0;      // neuter: a stale read raises, never reads freed RAM
            view->items = NULL;
            return mp_const_none;
        }
        link = &node->next;
    }
    mp_raise_ValueError(MP_ERROR_TEXT("moy_alloc: not a live alloc() buffer"));
#else
    (void)view_in;             // gc-heap fallback storage: the collector owns it
    return mp_const_none;
#endif
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_alloc_free_obj, moy_alloc_free);

// The VM's teardown, after its sweep (native/moy_kernel/moy_kernel.c): every
// view that named a registry buffer died with the heap, so every buffer still
// live is unreachable and goes back now. A cover's bytes and its decode scratch
// are what a soft reset used to strand, 46,456 B of PSRAM a cycle.
void moy_alloc_vm_swept(void) {
#if MOY_HAVE_HEAP_CAPS
    while (moy_buf_live != NULL) {
        moy_buf_node_t *node = moy_buf_live;
        moy_buf_live = node->next;
        buf_release(node->ptr);
        heap_caps_free(node);
    }
    moy_buf_count = 0;
    moy_buf_bytes = 0;
#endif
}

// stats() -> (live_buffers, live_bytes) for the MEMX diag line.
static mp_obj_t moy_alloc_stats(void) {
#if MOY_HAVE_HEAP_CAPS
    mp_obj_t items[2] = {
        mp_obj_new_int((mp_int_t)moy_buf_count),
        mp_obj_new_int((mp_int_t)moy_buf_bytes),
    };
#else
    mp_obj_t items[2] = { MP_OBJ_NEW_SMALL_INT(0), MP_OBJ_NEW_SMALL_INT(0) };
#endif
    return mp_obj_new_tuple(2, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_alloc_stats_obj, moy_alloc_stats);

// live() -> [(address, size), ...] of every alloc() buffer not yet freed,
// newest first: what the memory census (device/mem_census.py) names by owner,
// matching each to the view that holds it by uctypes.addressof.
static mp_obj_t moy_alloc_live(void) {
    mp_obj_t out = mp_obj_new_list(0, NULL);
#if MOY_HAVE_HEAP_CAPS
    for (moy_buf_node_t *node = moy_buf_live; node != NULL; node = node->next) {
        mp_obj_t t[2] = {
            mp_obj_new_int_from_uint((uintptr_t)node->ptr),
            mp_obj_new_int_from_uint(node->size),
        };
        mp_obj_list_append(out, mp_obj_new_tuple(2, t));
    }
#endif
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_alloc_live_obj, moy_alloc_live);

static const mp_rom_map_elem_t moy_alloc_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__),        MP_OBJ_NEW_QSTR(MP_QSTR_moy_alloc) },
    { MP_ROM_QSTR(MP_QSTR_malloc_dma),      MP_ROM_PTR(&moy_alloc_malloc_dma_obj) },
    { MP_ROM_QSTR(MP_QSTR_alloc),           MP_ROM_PTR(&moy_alloc_alloc_obj) },
    { MP_ROM_QSTR(MP_QSTR_free),            MP_ROM_PTR(&moy_alloc_free_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats),           MP_ROM_PTR(&moy_alloc_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_live),            MP_ROM_PTR(&moy_alloc_live_obj) },
    { MP_ROM_QSTR(MP_QSTR_MEMORY_DMA),      MP_ROM_INT(MALLOC_CAP_DMA) },
    { MP_ROM_QSTR(MP_QSTR_MEMORY_INTERNAL), MP_ROM_INT(MALLOC_CAP_INTERNAL) },
    // MEMORY_SPIRAM mirrors lcd_bus's constant so a mainline build (P4 #58, no
    // lcd_bus module) can request PSRAM layer buffers through moy_alloc alone.
    { MP_ROM_QSTR(MP_QSTR_MEMORY_SPIRAM),   MP_ROM_INT(MALLOC_CAP_SPIRAM) },
};

static MP_DEFINE_CONST_DICT(moy_alloc_globals, moy_alloc_globals_table);

const mp_obj_module_t mp_module_moy_alloc = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&moy_alloc_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_alloc, mp_module_moy_alloc);
