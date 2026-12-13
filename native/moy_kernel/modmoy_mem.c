// moy_mem's MicroPython binding: the PSRAM ledger (moy_mem.h) as the module
// `moy_mem`, its names those face.json lists, every row generated into
// modmoy_mem_face.h.
//
//   stats()            (psram_free, psram_largest, table_cap, table_used,
//                      table_high, rows, rows_high, refused, over,
//                      cache_refused, drops, drop_bytes, strays, stale)
//   held(kind)         a kind's rows: their blocks and charges, in bytes
//   why()              the last refusal, with its fix
//   kind_name(kind)
//   buf(n), free(view), bufs() THE BUFFERS, below
//   PROCS .. CACHE, KINDS, ROW_MIN, GC_BIG

#include "py/binary.h"
#include "py/objarray.h"
#include "py/runtime.h"

#ifdef ESP_PLATFORM
#include "sdkconfig.h"
#endif

#include "moy_kmem.h"
#include "moy_mem.h"

#include "modmoy_mem_face.h"

// THE BUFFERS (memory_budget.md, decision 8): buf(n) is a zeroed writable
// memoryview of a block of the VM's BUFS row, off the gc heap, 64-byte
// aligned, one heap block where PSRAM has one and pages where only the
// board's window has room (MOY_KMEM_SPILL); free(view) gives it
// back and neuters the view (len 0), so a kept view raises instead of
// reading freed memory. The VM's end gives back every buffer it left
// (moy_mem_give_row from the kernel's teardown).
// A P4's GDMA and PPA read and write PSRAM by whole cache lines, so a buffer
// there starts and ends on one.
#if defined(ESP_PLATFORM) && defined(CONFIG_CACHE_L2_CACHE_LINE_SIZE) \
    && CONFIG_CACHE_L2_CACHE_LINE_SIZE > 64
#define BUF_LINE CONFIG_CACHE_L2_CACHE_LINE_SIZE
#else
#define BUF_LINE 64
#endif

static mp_obj_t mem_buf(mp_obj_t n_in) {
    mp_int_t n = mp_obj_get_int(n_in);
    if (n <= 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("moy_mem.buf: a buffer holds 1 byte or more"));
    }
    size_t whole = ((size_t)n + BUF_LINE - 1u) & ~(size_t)(BUF_LINE - 1u);
    void *p = moy_mem_take(moy_mem_kind_row(MOY_MEM_BUFS), whole, BUF_LINE,
                           MOY_KMEM_PSRAM | MOY_KMEM_SPILL | MOY_KMEM_ZERO);
    if (p == NULL) {
        mp_raise_msg_varg(&mp_type_MemoryError, MP_ERROR_TEXT("moy_mem.buf(%d): %s"),
                          (int)n, moy_mem_why());
    }
    mp_obj_array_t *view = MP_OBJ_TO_PTR(mp_obj_new_memoryview(BYTEARRAY_TYPECODE, (size_t)n, p));
    view->typecode |= 0x80;     // writable
    return MP_OBJ_FROM_PTR(view);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mem_buf_obj, mem_buf);

static mp_obj_t mem_free(mp_obj_t view_in) {
    if (!mp_obj_is_type(view_in, &mp_type_memoryview)) {
        mp_raise_TypeError(MP_ERROR_TEXT("moy_mem.free: pass the memoryview moy_mem.buf gave"));
    }
    mp_obj_array_t *view = MP_OBJ_TO_PTR(view_in);
    if (view->items == NULL || view->free != 0
        || moy_mem_row_of(view->items) != moy_mem_kind_row(MOY_MEM_BUFS)) {
        mp_raise_ValueError(MP_ERROR_TEXT("moy_mem.free: not a live moy_mem.buf view (a slice, "
                                          "one freed already, or another owner's memory): "
                                          "free the view moy_mem.buf returned, once"));
    }
    (void)moy_mem_give(view->items);
    view->len = 0;
    view->items = NULL;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mem_free_obj, mem_free);

// bufs() -> [(address, bytes), ...] of every live buffer: what the memory
// census (device/mem_census.py) names by owner. The walk runs under the
// ledger's lock, so it only copies into memory taken before it.
typedef struct {
    uint32_t row, n, cap;
    mp_uint_t *out;
} bufs_walk_t;

static void bufs_each(const moy_mem_block_t *b, void *ctx) {
    bufs_walk_t *w = ctx;
    if (b->row != w->row) {
        return;
    }
    if (w->out != NULL && w->n < w->cap) {
        w->out[2u * w->n] = (mp_uint_t)b->addr;
        w->out[2u * w->n + 1u] = (mp_uint_t)b->bytes;
    }
    w->n++;
}

static mp_obj_t mem_bufs(void) {
    bufs_walk_t w = { moy_mem_kind_row(MOY_MEM_BUFS), 0u, 0u, NULL };
    moy_mem_each(bufs_each, &w);
    w.cap = w.n;
    w.n = 0u;
    w.out = m_new(mp_uint_t, 2u * (w.cap + 1u));
    moy_mem_each(bufs_each, &w);
    mp_obj_t list = mp_obj_new_list(0, NULL);
    for (uint32_t i = 0u; i < w.n && i < w.cap; i++) {
        mp_obj_t t[2] = { mp_obj_new_int_from_uint(w.out[2u * i]),
                          mp_obj_new_int_from_uint(w.out[2u * i + 1u]) };
        mp_obj_list_append(list, mp_obj_new_tuple(2, t));
    }
    m_del(mp_uint_t, w.out, 2u * (w.cap + 1u));
    return list;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mem_bufs_obj, mem_bufs);

static const mp_rom_map_elem_t mem_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_mem) },
    { MP_ROM_QSTR(MP_QSTR_buf), MP_ROM_PTR(&mem_buf_obj) },
    { MP_ROM_QSTR(MP_QSTR_free), MP_ROM_PTR(&mem_free_obj) },
    { MP_ROM_QSTR(MP_QSTR_bufs), MP_ROM_PTR(&mem_bufs_obj) },
    MOY_FACE_MOY_MEM_ROWS
};
static MP_DEFINE_CONST_DICT(mem_globals, mem_globals_table);

const mp_obj_module_t moy_mem_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&mem_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_mem, moy_mem_module);
