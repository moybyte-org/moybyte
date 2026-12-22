// moy_mem's MicroPython binding: the PSRAM ledger (moy_mem.h) as the module
// `moy_mem`, its names those face.json lists, every row generated into
// modmoy_mem_face.h.
//
//   stats()            (psram_free, psram_largest, table_cap, table_used,
//                      table_high, rows, rows_high, refused, over,
//                      cache_refused, drops, drop_bytes, strays, stale,
//                      caches, cache_bytes, posts, reserved, runs,
//                      reserve, step, spare_bytes, spare_pages)
//   held(kind)         a kind's rows: their blocks and charges, in bytes
//   why()              the last refusal, with its fix
//   kind_name(kind)
//   buf(n), free(buf), bufs(), Buf THE BUFFERS, below
//   cache(n, order)    a Buf the ledger may drop: THE CACHES, below
//   epoch(), chaos(mode)
//   need(total, block) the run in front reserves its need: THE RUNS, below
//   need_end()
//   mark()             THE MARK (moy_kmem.h): the console's start ends here,
//                      where its first frame proved it; off a board it arms
//                      THE LATE CHECK
//   PROCS .. CACHE, KINDS, ROW_MIN, GC_BIG, POOL .. COVER, CHAOS_*

#include <string.h>

#include "py/binary.h"
#include "py/gc.h"
#include "py/objarray.h"
#include "py/runtime.h"

#ifdef ESP_PLATFORM
#include "sdkconfig.h"
#endif

#include "moy_kmem.h"
#include "moy_mem.h"

#include "modmoy_mem_face.h"

// THE BUFFERS (memory_budget.md, decision 8): buf(n) is a Buf, a handle on a
// zeroed block of the VM's BUFS row, off the gc heap, aligned to a cache
// line, one heap block where PSRAM has one and pages where only the board's
// window has room (MOY_KMEM_SPILL). The handle owns the block: made with a
// finaliser, it gives the block back when the collector frees it, so the
// bytes live exactly as long as anything references the handle. A Buf reads
// and writes as a bytearray of fixed length (an index, a slice, len, ==, the
// buffer protocol, and extent(byte)); a slice read is a copy, so no view
// outlives the handle.
// free(buf) gives the block back now, and the handle is dead after: a read
// raises naming the fix. A finaliser runs at a collection, so a refused take
// collects once and asks again before it raises. The VM's end gives back
// whatever its sweep left (moy_mem_give_row from the kernel's teardown).

// A P4's GDMA and PPA read and write PSRAM by whole cache lines, so a buffer
// there starts and ends on one.
#if defined(ESP_PLATFORM) && defined(CONFIG_CACHE_L2_CACHE_LINE_SIZE) \
    && CONFIG_CACHE_L2_CACHE_LINE_SIZE > 64
#define BUF_LINE CONFIG_CACHE_L2_CACHE_LINE_SIZE
#else
#define BUF_LINE 64
#endif

// THE CACHES (moy_mem.h): cache(n, order) is a Buf whose block is a ledger
// cache of `order`, made only from headroom. A refused one, and one the
// ledger dropped, is not live: `live` is False, len() is 0, free() does
// nothing, the buffer protocol gives no bytes (a C verb draws nothing from
// it), and an index or a slice raises MemoryError naming the fix. hold()
// keeps it from the drops until unhold(); `with c.hold():` holds for the
// block.

typedef struct {
    mp_obj_base_t base;
    uint8_t *p;                 // NULL once freed or dropped
    size_t n;
    bool cache;                 // made by cache(): its loss is a drop, not a free
} buf_obj_t;

static const mp_obj_type_t buf_type;

static buf_obj_t *live(mp_obj_t self_in) {
    buf_obj_t *b = MP_OBJ_TO_PTR(self_in);
    if (b->p == NULL) {
        if (b->cache) {
            mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT(
                "moy_mem: this cache is not live (refused, or dropped to make room): test "
                "`live` before using it and make it again with moy_mem.cache"));
        }
        mp_raise_ValueError(MP_ERROR_TEXT("moy_mem: this Buf was freed (moy_mem.free): "
                                          "take a new one with moy_mem.buf"));
    }
    return b;
}

#define BUF_FLAGS (MOY_KMEM_PSRAM | MOY_KMEM_SPILL | MOY_KMEM_ZERO)

static mp_obj_t mem_buf(mp_obj_t n_in) {
    mp_int_t n = mp_obj_get_int(n_in);
    if (n <= 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("moy_mem.buf: a buffer holds 1 byte or more"));
    }
    size_t whole = ((size_t)n + BUF_LINE - 1u) & ~(size_t)(BUF_LINE - 1u);
    // The handle first: a gc allocation that collects runs its finalisers
    // before the block is asked for.
    buf_obj_t *b = mp_obj_malloc_with_finaliser(buf_obj_t, &buf_type);
    b->p = NULL;
    b->n = 0;
    b->cache = false;
    uint32_t row = moy_mem_kind_row(MOY_MEM_BUFS);
    void *p = moy_mem_try(row, whole, BUF_LINE, BUF_FLAGS);
    if (p == NULL) {
        gc_collect();           // the Bufs nothing references give theirs back
        p = moy_mem_take(row, whole, BUF_LINE, BUF_FLAGS);
    }
    if (p == NULL) {
        mp_raise_msg_varg(&mp_type_MemoryError, MP_ERROR_TEXT("moy_mem.buf(%d): %s"),
                          (int)n, moy_mem_why());
    }
    b->p = p;
    b->n = (size_t)n;
    return MP_OBJ_FROM_PTR(b);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mem_buf_obj, mem_buf);

// The ledger's drop: the handle reads as dropped from now on, allocating
// nothing; the ledger frees the block.
static void cache_dropped(void *ctx) {
    buf_obj_t *b = ctx;
    b->p = NULL;
    b->n = 0;
}

static mp_obj_t mem_cache(mp_obj_t n_in, mp_obj_t order_in) {
    mp_int_t n = mp_obj_get_int(n_in);
    mp_int_t order = mp_obj_get_int(order_in);
    if (n <= 0 || order < 0 || order >= MOY_MEM_ORDERS) {
        mp_raise_ValueError(MP_ERROR_TEXT("moy_mem.cache: a size of 1 or more and one of "
                                          "moy_mem's drop orders (POOL .. COVER)"));
    }
    size_t whole = ((size_t)n + BUF_LINE - 1u) & ~(size_t)(BUF_LINE - 1u);
    buf_obj_t *b = mp_obj_malloc_with_finaliser(buf_obj_t, &buf_type);
    b->p = NULL;
    b->n = 0;
    b->cache = true;
    b->p = moy_mem_cache((uint8_t)order, whole, BUF_FLAGS, cache_dropped, b);
    b->n = b->p != NULL ? (size_t)n : 0u;
    return MP_OBJ_FROM_PTR(b);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mem_cache_obj, mem_cache);

static mp_obj_t buf_hold(mp_obj_t self_in) {
    buf_obj_t *b = MP_OBJ_TO_PTR(self_in);
    if (b->cache && b->p != NULL) {
        moy_mem_hold(b->p);
    }
    return self_in;
}
static MP_DEFINE_CONST_FUN_OBJ_1(buf_hold_obj, buf_hold);

static mp_obj_t buf_unhold(mp_obj_t self_in) {
    buf_obj_t *b = MP_OBJ_TO_PTR(self_in);
    if (b->cache && b->p != NULL) {
        moy_mem_unhold(b->p);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(buf_unhold_obj, buf_unhold);

static mp_obj_t buf_enter(mp_obj_t self_in) {
    return self_in;
}
static MP_DEFINE_CONST_FUN_OBJ_1(buf_enter_obj, buf_enter);

static mp_obj_t buf_exit(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    return buf_unhold(a[0]);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(buf_exit_obj, 4, 4, buf_exit);

static void buf_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    if (dest[0] == MP_OBJ_NULL && attr == MP_QSTR_live) {
        dest[0] = mp_obj_new_bool(((buf_obj_t *)MP_OBJ_TO_PTR(self_in))->p != NULL);
        return;
    }
    dest[1] = MP_OBJ_SENTINEL;  // the methods: locals_dict
}

static void give(buf_obj_t *b) {
    void *p = b->p;
    b->p = NULL;
    b->n = 0;
    if (p != NULL) {
        (void)moy_mem_give(p);
    }
}

static mp_obj_t buf_del(mp_obj_t self_in) {
    give(MP_OBJ_TO_PTR(self_in));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(buf_del_obj, buf_del);

static mp_obj_t mem_free(mp_obj_t buf_in) {
    if (!mp_obj_is_type(buf_in, &buf_type)) {
        mp_raise_TypeError(MP_ERROR_TEXT("moy_mem.free: pass the Buf moy_mem.buf gave"));
    }
    buf_obj_t *b = MP_OBJ_TO_PTR(buf_in);
    if (b->cache && b->p == NULL) {
        return mp_const_none;   // refused or dropped: nothing to give
    }
    give(live(buf_in));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mem_free_obj, mem_free);

// A cache that is not live reads as no bytes through the buffer protocol, so
// a C verb handed one draws nothing, as a dropped glass cache's view does.
static uint8_t s_none[1];

static mp_int_t buf_get_buffer(mp_obj_t self_in, mp_buffer_info_t *info, mp_uint_t flags) {
    (void)flags;
    buf_obj_t *b = MP_OBJ_TO_PTR(self_in);
    if (!(b->cache && b->p == NULL)) {
        b = live(self_in);
    }
    info->buf = b->p != NULL ? b->p : s_none;
    info->len = b->n;
    info->typecode = BYTEARRAY_TYPECODE;
    return 0;
}

static mp_obj_t buf_unary_op(mp_unary_op_t op, mp_obj_t self_in) {
    buf_obj_t *b = MP_OBJ_TO_PTR(self_in);
    switch (op) {
        case MP_UNARY_OP_LEN:
            return MP_OBJ_NEW_SMALL_INT(b->cache ? b->n : live(self_in)->n);
        case MP_UNARY_OP_BOOL:
            return mp_obj_new_bool(b->n != 0);
        default:
            return MP_OBJ_NULL;
    }
}

static mp_obj_t buf_binary_op(mp_binary_op_t op, mp_obj_t lhs, mp_obj_t rhs) {
    if (op != MP_BINARY_OP_EQUAL) {
        return MP_OBJ_NULL;
    }
    buf_obj_t *b = live(lhs);
    mp_buffer_info_t other;
    if (!mp_get_buffer(rhs, &other, MP_BUFFER_READ)) {
        return mp_const_false;
    }
    return mp_obj_new_bool(other.len == b->n && memcmp(other.buf, b->p, b->n) == 0);
}

static mp_obj_t buf_subscr(mp_obj_t self_in, mp_obj_t index, mp_obj_t value) {
    if (value == MP_OBJ_NULL) {
        return MP_OBJ_NULL;     // no deletion: a Buf's length is fixed
    }
    buf_obj_t *b = live(self_in);
    if (mp_obj_is_type(index, &mp_type_slice)) {
        mp_bound_slice_t sl;
        if (!mp_seq_get_fast_slice_indexes(b->n, index, &sl)) {
            mp_raise_NotImplementedError(MP_ERROR_TEXT("moy_mem.Buf: a slice with a step"));
        }
        size_t k = sl.stop > sl.start ? (size_t)(sl.stop - sl.start) : 0u;
        if (value == MP_OBJ_SENTINEL) {
            return mp_obj_new_bytearray(k, b->p + sl.start);
        }
        mp_buffer_info_t src;
        mp_get_buffer_raise(value, &src, MP_BUFFER_READ);
        if (src.len != k) {
            mp_raise_ValueError(MP_ERROR_TEXT("moy_mem.Buf: a slice store keeps the length"));
        }
        memmove(b->p + sl.start, src.buf, k);
        return mp_const_none;
    }
    size_t i = mp_get_index(&buf_type, b->n, index, false);
    if (value == MP_OBJ_SENTINEL) {
        return MP_OBJ_NEW_SMALL_INT(b->p[i]);
    }
    b->p[i] = (uint8_t)mp_obj_get_int(value);
    return mp_const_none;
}

// Iteration holds the handle, so the block lives as long as the loop.
typedef struct {
    mp_obj_base_t base;
    mp_fun_1_t iternext;
    mp_obj_t buf;
    size_t i;
} buf_it_t;

static mp_obj_t buf_it_next(mp_obj_t it_in) {
    buf_it_t *it = MP_OBJ_TO_PTR(it_in);
    buf_obj_t *b = live(it->buf);
    if (it->i >= b->n) {
        return MP_OBJ_STOP_ITERATION;
    }
    return MP_OBJ_NEW_SMALL_INT(b->p[it->i++]);
}

static mp_obj_t buf_getiter(mp_obj_t self_in, mp_obj_iter_buf_t *iter_buf) {
    MP_STATIC_ASSERT(sizeof(buf_it_t) <= sizeof(mp_obj_iter_buf_t));
    buf_it_t *it = (buf_it_t *)iter_buf;
    it->base.type = &mp_type_polymorph_iter;
    it->iternext = buf_it_next;
    it->buf = self_in;
    it->i = 0;
    return MP_OBJ_FROM_PTR(it);
}

// extent(byte) -> one past the last byte that is not `byte` (0 when every one
// is): a sheet's painted extent without a copy.
static mp_obj_t buf_extent(mp_obj_t self_in, mp_obj_t byte_in) {
    buf_obj_t *b = live(self_in);
    uint8_t v = (uint8_t)mp_obj_get_int(byte_in);
    size_t n = b->n;
    while (n > 0u && b->p[n - 1u] == v) {
        n--;
    }
    return MP_OBJ_NEW_SMALL_INT(n);
}
static MP_DEFINE_CONST_FUN_OBJ_2(buf_extent_obj, buf_extent);

static const mp_rom_map_elem_t buf_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&buf_del_obj) },
    { MP_ROM_QSTR(MP_QSTR_extent), MP_ROM_PTR(&buf_extent_obj) },
    { MP_ROM_QSTR(MP_QSTR_hold), MP_ROM_PTR(&buf_hold_obj) },
    { MP_ROM_QSTR(MP_QSTR_unhold), MP_ROM_PTR(&buf_unhold_obj) },
    { MP_ROM_QSTR(MP_QSTR___enter__), MP_ROM_PTR(&buf_enter_obj) },
    { MP_ROM_QSTR(MP_QSTR___exit__), MP_ROM_PTR(&buf_exit_obj) },
};
static MP_DEFINE_CONST_DICT(buf_locals, buf_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    buf_type, MP_QSTR_Buf, MP_TYPE_FLAG_ITER_IS_GETITER,
    iter, buf_getiter,
    attr, buf_attr,
    unary_op, buf_unary_op,
    binary_op, buf_binary_op,
    subscr, buf_subscr,
    buffer, buf_get_buffer,
    locals_dict, &buf_locals
    );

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

// THE RUNS (moy_mem.h). need(total, block) -> bool: the run in front (the
// Player's: a compiled or native cart) reserves the footprint its load takes
// on the PROCS row, once the drops make room for it; False, with the reason
// in why(), where they cannot. need(0, 0) once its load is answered: its need
// is met. need_end() at the run's end.
static mp_obj_t mem_need(mp_obj_t total_in, mp_obj_t block_in) {
    mp_int_t total = mp_obj_get_int(total_in);
    mp_int_t block = mp_obj_get_int(block_in);
    if (total < 0 || block < 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("moy_mem.need: sizes of 0 or more: (0, 0) says "
                                          "the need is met"));
    }
    return mp_obj_new_bool(moy_mem_need(moy_mem_kind_row(MOY_MEM_PROCS), (size_t)total,
                                        (size_t)block) == MOY_MEM_OK);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mem_need_obj, mem_need);

static mp_obj_t mem_need_end(void) {
    moy_mem_need_end(moy_mem_kind_row(MOY_MEM_PROCS));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mem_need_end_obj, mem_need_end);

static mp_obj_t mem_mark(void) {
    #ifdef MOY_ON_BOARD
    moy_kmem_mark();
    #else
    moy_mem_host_mark(true);
    #endif
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mem_mark_obj, mem_mark);

static const mp_rom_map_elem_t mem_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_mem) },
    { MP_ROM_QSTR(MP_QSTR_need), MP_ROM_PTR(&mem_need_obj) },
    { MP_ROM_QSTR(MP_QSTR_need_end), MP_ROM_PTR(&mem_need_end_obj) },
    { MP_ROM_QSTR(MP_QSTR_mark), MP_ROM_PTR(&mem_mark_obj) },
    { MP_ROM_QSTR(MP_QSTR_buf), MP_ROM_PTR(&mem_buf_obj) },
    { MP_ROM_QSTR(MP_QSTR_free), MP_ROM_PTR(&mem_free_obj) },
    { MP_ROM_QSTR(MP_QSTR_cache), MP_ROM_PTR(&mem_cache_obj) },
    { MP_ROM_QSTR(MP_QSTR_bufs), MP_ROM_PTR(&mem_bufs_obj) },
    { MP_ROM_QSTR(MP_QSTR_Buf), MP_ROM_PTR(&buf_type) },
    MOY_FACE_MOY_MEM_ROWS
};
static MP_DEFINE_CONST_DICT(mem_globals, mem_globals_table);

const mp_obj_module_t moy_mem_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&mem_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_mem, moy_mem_module);
