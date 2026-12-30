// moy_glass's MicroPython binding: the glass's tables (moy_buf.h, moy_canvas.h)
// as the module `moy_glass`, the same names the host's ctypes
// binding (runtime/host/glass_binding.py) gives CPython.
//
//   buf(nbytes, role, owner=0) -> Buf        a BUF row and its bytes
//   cache(nbytes, order, role=ROLE_LAYER) -> Buf     a row the ledger may drop
//   Canvas(w, h, caps=0, owner=0)         a CANVAS row
//   owner(tag, cls=CLASS_CART) -> h       an OWNER row
//   reclaim(owner, roles=0), owner_end(owner)
//   row(h), loans(owner), pool(), stats(), set_pool_bound(n), evict()
//   kernel_epoch(), kernel_bump()
//
// A Buf holds its row: `view` is a writable memoryview of its bytes, and when
// the row goes -- release(), its owner's end or reclaim, or the Buf's own
// collection -- the view is neutered (length 0, no items) in that same call, so
// a draw through a view a canvas still holds writes nothing instead of writing
// memory the pool has lent again. A slice taken of the view is a view of its
// own and is not neutered: nothing keeps one. A cache row's Buf is neutered
// the same way when the ledger drops it (buf_dropped); hold(), unhold() and
// keep(order) are its holds and its class. A HEAP row's bytes are a bytearray
// the Buf holds: the last resort when PSRAM refuses even after the ledger's
// drops, counted so the gate sees it.
//
// A Canvas holds its row: `state` and `pal` are views of the row's draw state
// and colour table, which the draw gates read in C (native/moy_gfx), and
// point(buf) is where it draws. Every table byte is PSRAM on a board
// (native/moy_kernel/moy_kernel.h); pixels are DMA-reachable PSRAM.
//
// The compositors' bindings are files of their own, one per moy_present_*.c
// (modmoy_glass_banded.c, modmoy_glass_dsi.c, modmoy_glass_rot.c), sharing
// modmoy_glass_int.h with this one.

#include "moy_glass_loop.h"

#include <string.h>

#include "moy_kmem.h"
#include "moy_mem.h"

#include "modmoy_glass_int.h"

#ifndef MOY_GLASS_POOL_BYTES
#define MOY_GLASS_POOL_BYTES (4u * 1024u * 1024u)
#endif

// A gc-heap fallback this big collects first: the run it needs is contiguous.
#define HEAP_COMPACT_BYTES (128u * 1024u)

// -- the allocators -------------------------------------------------------------

// PSRAM.
static void *tab_alloc(size_t n) {
    return moy_kalloc(n ? n : 1u, MOY_LIFE_KEPT,
                      MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_IF_NONE | MOY_KMEM_ZERO);
}

static void tab_release(void *p, size_t n) {
    (void)n;
    moy_kfree(p);
}

// Every buffer is booked in the PSRAM ledger (moy_buf.h, THE LEDGER): its use
// names the standing row of its kind.
static uint32_t row_of(uint8_t use) {
    return moy_mem_kind_row(use == MOY_USE_CART ? MOY_MEM_PROCS
                            : use == MOY_USE_KERNEL ? MOY_MEM_GLASS : MOY_MEM_CACHE);
}

// A big buffer is PSRAM pages mapped side by side (moy_pages.h), which a
// heap cut into pieces still gives while it has the pages free; the heap's
// own block where the window has no room or the buffer is small.
#ifdef MOY_ON_BOARD
#define PX_FLAGS (MOY_KMEM_PSRAM | MOY_KMEM_DMA | MOY_KMEM_ZERO | MOY_KMEM_PAGES)

static size_t px_free_total(void) {
    return heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
}

static size_t px_largest(void) {
    return heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM);
}
#else
#define PX_FLAGS (MOY_KMEM_PSRAM | MOY_KMEM_DMA | MOY_KMEM_ZERO)
#endif

static void *px_alloc(size_t n, uint8_t use) {
    return moy_mem_take(row_of(use), n, 64u, PX_FLAGS);
}

static void px_release(void *p, size_t n) {
    (void)n;
    (void)moy_mem_give(p);
}

// A cache made required again is uncached; any other buffer moves rows.
static void px_reuse(void *p, uint8_t use) {
    if (moy_mem_uncache(p, row_of(use)) != MOY_MEM_OK) {
        (void)moy_mem_move(p, row_of(use));
    }
}

static void *px_cache(size_t n, uint8_t order, void *ctx) {
    return moy_mem_cache(order, n, PX_FLAGS, moy_glass_dropped, ctx);
}

static int px_keep(void *p, uint8_t order, void *ctx) {
    return moy_mem_cache_of(p, order, moy_glass_dropped, ctx) == MOY_MEM_OK ? MOY_GLASS_OK
                                                                            : MOY_GLASS_FULL;
}

_Static_assert(MOY_GLASS_POOL_ORDER == MOY_MEM_POOL, "the pool is the ledger's first order");

static const moy_htab_mem_t glass_mem = { tab_alloc, tab_release };
#ifdef MOY_ON_BOARD
static const moy_glass_px_t glass_px = { px_alloc, px_release, px_reuse, px_cache, px_keep,
                                         px_free_total, px_largest };
#else
static const moy_glass_px_t glass_px = { px_alloc, px_release, px_reuse, px_cache, px_keep,
                                         NULL, NULL };
#endif

static void buf_dropped(uint32_t h);
static glass_buf_obj_t **buf_at;        // below, at the Buf

static void ready(void) {
    if (buf_at == NULL) {
        buf_at = tab_alloc(MOY_GLASS_ROWS * sizeof(*buf_at));
        if (buf_at == NULL) {
            mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT("glass: no tables"));
        }
    }
    if (!moy_glass_ready()) {
        if (moy_glass_init(&glass_mem, &glass_px, MOY_GLASS_POOL_BYTES) != MOY_GLASS_OK) {
            mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT("glass: no tables"));
        }
        moy_glass_on_gone(buf_dropped);
    }
}

static MP_NORETURN void raise_rc(int rc, const char *what) {
    if (rc == MOY_GLASS_STALE) {
        mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("stale %s handle"), what);
    }
    if (rc == MOY_GLASS_FULL) {
        mp_raise_msg_varg(&mp_type_MemoryError, MP_ERROR_TEXT("the glass's %s table is full"),
                          what);
    }
    if (rc == MOY_GLASS_BAD) {
        mp_raise_ValueError(MP_ERROR_TEXT("glass: bad argument"));
    }
    mp_raise_type(&mp_type_MemoryError);
}

static uint32_t h_arg(mp_obj_t o) {
    mp_int_t v = mp_obj_get_int(o);
    return (v > 0 && v < ((mp_int_t)1 << 30)) ? (uint32_t)v : 0u;
}

static void neuter(mp_obj_t view) {
    if (view != MP_OBJ_NULL && mp_obj_is_type(view, &mp_type_memoryview)) {
        mp_obj_array_t *v = MP_OBJ_TO_PTR(view);
        v->len = 0;
        v->items = NULL;
    }
}

// -- Buf ------------------------------------------------------------------------

static const mp_obj_type_t glass_buf_type;

#if !MICROPY_ENABLE_FINALISER
#error "moy_glass: a Buf's finaliser takes it out of buf_at before it is freed"
#endif

// buf_at: the Buf holding each BUF slot's row (MOY_GLASS_ROWS of them, made with
// the glass's tables), so an owner's end or reclaim neuters the views of the
// rows it returned before anything can draw through them. Not a gc root: a
// Buf's finaliser takes it out (buf_drop) before it is freed.

static uint32_t buf_slot(uint32_t h) {
    return h & (MOY_GLASS_ROWS - 1u);
}

static void buf_gone(glass_buf_obj_t *b) {
    if (b->h != 0u && buf_at[buf_slot(b->h)] == b) {
        buf_at[buf_slot(b->h)] = NULL;
    }
    b->h = 0u;
    neuter(b->view);
    b->heap = MP_OBJ_NULL;
}

static void buf_hold(glass_buf_obj_t *b, uint32_t h) {
    glass_buf_obj_t *was = buf_at[buf_slot(h)];
    if (was != NULL) {
        buf_gone(was);          // its row went without a sweep: the slot is reused
    }
    b->h = h;
    buf_at[buf_slot(h)] = b;
}

// After an owner's end or reclaim: every Buf whose row went is neutered now.
static void bufs_sweep(void) {
    for (uint32_t s = 0u; s < MOY_GLASS_ROWS; s++) {
        glass_buf_obj_t *b = buf_at[s];
        moy_buf_row_t *r;
        if (b != NULL && moy_buf_get(b->h, &r) != MOY_GLASS_OK) {
            buf_gone(b);
        }
    }
}

// The ledger dropped a cache row (moy_glass_dropped): its Buf's view is
// neutered now, on the VM's task, allocating nothing.
static void buf_dropped(uint32_t h) {
    glass_buf_obj_t *b = buf_at[buf_slot(h)];
    if (b != NULL && b->h == h) {
        buf_gone(b);
    }
}

static void buf_drop(glass_buf_obj_t *b) {
    uint32_t h = b->h;
    buf_gone(b);
    if (h != 0u) {
        moy_buf_release(h);
    }
}

static mp_obj_t buf_release(mp_obj_t self_in) {
    buf_drop(MP_OBJ_TO_PTR(self_in));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(buf_release_obj, buf_release);

static moy_buf_row_t *buf_row(glass_buf_obj_t *b);

// A cache's holds (moy_mem.h, THE CACHES): hold() keeps it from the ledger's
// drops until unhold(); `with buf.hold():` holds for the block. Nothing on a
// Buf that is no cache, or no longer live.
static mp_obj_t buf_hold_by(mp_obj_t self_in, int d) {
    moy_buf_row_t *r = buf_row(MP_OBJ_TO_PTR(self_in));
    if (r != NULL && r->px != NULL) {
        if (d > 0) {
            moy_mem_hold(r->px);
        } else {
            moy_mem_unhold(r->px);
        }
    }
    return self_in;
}

static mp_obj_t buf_hold_fn(mp_obj_t self_in) {
    return buf_hold_by(self_in, 1);
}
static MP_DEFINE_CONST_FUN_OBJ_1(buf_hold_obj, buf_hold_fn);

static mp_obj_t buf_unhold_fn(mp_obj_t self_in) {
    buf_hold_by(self_in, -1);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(buf_unhold_obj, buf_unhold_fn);

static mp_obj_t buf_enter(mp_obj_t self_in) {
    return self_in;
}
static MP_DEFINE_CONST_FUN_OBJ_1(buf_enter_obj, buf_enter);

static mp_obj_t buf_exit(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    buf_hold_by(a[0], -1);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(buf_exit_obj, 4, 4, buf_exit);

// keep(order) -> live: the buffer made a ledger cache of `order` where it
// stands; keep(-1) makes a cache required again. False where the row went
// (a dropped cache) or no cache slot is left.
static mp_obj_t buf_keep(mp_obj_t self_in, mp_obj_t order) {
    glass_buf_obj_t *b = MP_OBJ_TO_PTR(self_in);
    if (buf_row(b) == NULL) {
        return mp_const_false;
    }
    return mp_obj_new_bool(moy_buf_keep(b->h, (int)mp_obj_get_int(order)) == MOY_GLASS_OK);
}
static MP_DEFINE_CONST_FUN_OBJ_2(buf_keep_obj, buf_keep);

static moy_buf_row_t *buf_row(glass_buf_obj_t *b) {
    moy_buf_row_t *r;
    if (b->h == 0u || moy_buf_get(b->h, &r) != MOY_GLASS_OK) {
        buf_gone(b);
        return NULL;
    }
    return r;
}

static void buf_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    glass_buf_obj_t *b = MP_OBJ_TO_PTR(self_in);
    if (dest[0] != MP_OBJ_NULL) {
        return;
    }
    moy_buf_row_t *r = buf_row(b);
    switch (attr) {
        case MP_QSTR_h:
            dest[0] = mp_obj_new_int_from_uint(b->h);
            break;
        case MP_QSTR_view:
            dest[0] = b->view;
            break;
        case MP_QSTR_live:
            dest[0] = mp_obj_new_bool(r != NULL);
            break;
        case MP_QSTR_nbytes:
            dest[0] = MP_OBJ_NEW_SMALL_INT(r ? (mp_int_t)r->nbytes : 0);
            break;
        case MP_QSTR_origin:
            dest[0] = MP_OBJ_NEW_SMALL_INT(r ? r->origin : -1);
            break;
        case MP_QSTR_role:
            dest[0] = MP_OBJ_NEW_SMALL_INT(r ? r->role : -1);
            break;
        case MP_QSTR_release:
            dest[0] = MP_OBJ_FROM_PTR(&buf_release_obj);
            dest[1] = self_in;
            break;
        case MP_QSTR_hold:
            dest[0] = MP_OBJ_FROM_PTR(&buf_hold_obj);
            dest[1] = self_in;
            break;
        case MP_QSTR_unhold:
            dest[0] = MP_OBJ_FROM_PTR(&buf_unhold_obj);
            dest[1] = self_in;
            break;
        case MP_QSTR___enter__:
            dest[0] = MP_OBJ_FROM_PTR(&buf_enter_obj);
            dest[1] = self_in;
            break;
        case MP_QSTR___exit__:
            dest[0] = MP_OBJ_FROM_PTR(&buf_exit_obj);
            dest[1] = self_in;
            break;
        case MP_QSTR_keep:
            dest[0] = MP_OBJ_FROM_PTR(&buf_keep_obj);
            dest[1] = self_in;
            break;
        case MP_QSTR___del__:
            dest[0] = MP_OBJ_FROM_PTR(&buf_release_obj);
            dest[1] = self_in;
            break;
        default:
            break;
    }
}

static MP_DEFINE_CONST_OBJ_TYPE(
    glass_buf_type, MP_QSTR_Buf, MP_TYPE_FLAG_NONE,
    attr, buf_attr
    );

// buf(nbytes, role, owner=0) -> Buf. A compiled cart's frame scratch is one,
// made before its run's load inside the room the run reserved (moy_mem.h,
// THE RUNS).
mp_obj_t glass_buf(size_t n_args, const mp_obj_t *a) {
    ready();
    mp_int_t n = mp_obj_get_int(a[0]);
    mp_int_t role = mp_obj_get_int(a[1]);
    uint32_t owner = n_args > 2 ? h_arg(a[2]) : 0u;
    if (n <= 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("size must be positive"));
    }
    uint32_t h;
    int rc = moy_buf_new(&h, (size_t)n, (uint8_t)role, owner);
    if (rc == MOY_GLASS_FULL) {
        gc_collect();           // a dead Buf's finaliser gives its row back
        rc = moy_buf_new(&h, (size_t)n, (uint8_t)role, owner);
    }
    glass_buf_obj_t *b = mp_obj_malloc_with_finaliser(glass_buf_obj_t, &glass_buf_type);
    b->h = 0u;
    b->view = MP_OBJ_NULL;
    b->heap = MP_OBJ_NULL;
    if (rc == MOY_GLASS_OK) {
        moy_buf_row_t *r;
        moy_buf_get(h, &r);
        buf_hold(b, h);
        mp_obj_array_t *v = MP_OBJ_TO_PTR(
            mp_obj_new_memoryview(BYTEARRAY_TYPECODE, (size_t)n, r->px));
        v->typecode |= 0x80;
        b->view = MP_OBJ_FROM_PTR(v);
        return MP_OBJ_FROM_PTR(b);
    }
    if (rc != MOY_GLASS_NOMEM) {
        raise_rc(rc, "buffer");
    }
    // PSRAM refused twice: the gc heap, after the compact a big buffer needs.
    if ((size_t)n >= HEAP_COMPACT_BYTES) {
        gc_collect();
    }
    mp_obj_t ba = mp_call_function_1(MP_OBJ_FROM_PTR(&mp_type_bytearray),
                                     MP_OBJ_NEW_SMALL_INT(n));
    rc = moy_buf_heap(&h, (size_t)n, (uint8_t)role, owner);
    if (rc != MOY_GLASS_OK) {
        raise_rc(rc, "buffer");
    }
    mp_buffer_info_t bi;
    mp_get_buffer_raise(ba, &bi, MP_BUFFER_RW);
    buf_hold(b, h);
    b->heap = ba;
    mp_obj_array_t *v = MP_OBJ_TO_PTR(
        mp_obj_new_memoryview(BYTEARRAY_TYPECODE, (size_t)n, bi.buf));
    v->typecode |= 0x80;
    b->view = MP_OBJ_FROM_PTR(v);
    return MP_OBJ_FROM_PTR(b);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(glass_buf_obj, 2, 3, glass_buf);

// cache(nbytes, order, role=ROLE_LAYER) -> Buf: a buffer the kernel holds as
// a ledger cache of `order` (moy_mem.h's drop order). Where the ledger
// refuses it for want of headroom the Buf is not live and its view is empty.
static mp_obj_t glass_cache(size_t n_args, const mp_obj_t *a) {
    ready();
    mp_int_t n = mp_obj_get_int(a[0]);
    mp_int_t order = mp_obj_get_int(a[1]);
    mp_int_t role = n_args > 2 ? mp_obj_get_int(a[2]) : MOY_ROLE_LAYER;
    if (n <= 0 || order < 0 || order >= MOY_MEM_ORDERS) {
        mp_raise_ValueError(MP_ERROR_TEXT("moy_glass.cache: a size of 1 or more and one of "
                                          "moy_mem's drop orders"));
    }
    glass_buf_obj_t *b = mp_obj_malloc_with_finaliser(glass_buf_obj_t, &glass_buf_type);
    b->h = 0u;
    b->heap = MP_OBJ_NULL;
    uint32_t h;
    int rc = moy_buf_cache(&h, (size_t)n, (uint8_t)role, (uint8_t)order);
    if (rc != MOY_GLASS_OK && rc != MOY_GLASS_NOMEM) {
        raise_rc(rc, "buffer");
    }
    moy_buf_row_t *r = NULL;
    if (rc == MOY_GLASS_OK) {
        moy_buf_get(h, &r);
        buf_hold(b, h);
    }
    mp_obj_array_t *v = MP_OBJ_TO_PTR(
        mp_obj_new_memoryview(BYTEARRAY_TYPECODE, r ? (size_t)n : 0u, r ? r->px : NULL));
    v->typecode |= 0x80;
    b->view = MP_OBJ_FROM_PTR(v);
    return MP_OBJ_FROM_PTR(b);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(glass_cache_obj, 2, 3, glass_cache);

// -- owners and rows ------------------------------------------------------------

static mp_obj_t glass_owner(size_t n_args, const mp_obj_t *a) {
    ready();
    const char *tag = mp_obj_str_get_str(a[0]);
    uint8_t cls = n_args > 1 ? (uint8_t)mp_obj_get_int(a[1]) : MOY_CLASS_CART;
    uint32_t h;
    int rc = moy_owner_new(&h, tag, cls);
    if (rc != MOY_GLASS_OK) {
        raise_rc(rc, "owner");
    }
    return mp_obj_new_int_from_uint(h);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(glass_owner_obj, 1, 2, glass_owner);

static mp_obj_t glass_reclaim(size_t n_args, const mp_obj_t *a) {
    ready();
    uint32_t roles = n_args > 1 ? (uint32_t)mp_obj_get_int(a[1]) : 0u;
    int rc = moy_owner_reclaim(h_arg(a[0]), roles);
    bufs_sweep();
    if (rc != MOY_GLASS_OK) {
        raise_rc(rc, "owner");
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(glass_reclaim_obj, 1, 2, glass_reclaim);

static mp_obj_t glass_owner_end(mp_obj_t h) {
    ready();
    int rc = moy_owner_end(h_arg(h));
    bufs_sweep();
    if (rc != MOY_GLASS_OK) {
        raise_rc(rc, "owner");
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(glass_owner_end_obj, glass_owner_end);

// row(h) -> (nbytes, role, origin, owner, holder, cls): `cls` its owner's
// class, the kernel's for a row on loan to none.
static mp_obj_t glass_row(mp_obj_t h) {
    ready();
    moy_buf_row_t *r;
    if (moy_buf_get(h_arg(h), &r) != MOY_GLASS_OK) {
        raise_rc(MOY_GLASS_STALE, "buffer");
    }
    moy_owner_row_t *o;
    uint8_t cls = r->owner != 0u && moy_owner_get(r->owner, &o) == MOY_GLASS_OK
        ? o->cls : MOY_CLASS_KERNEL;
    mp_obj_t t[6] = {
        mp_obj_new_int_from_uint(r->nbytes), MP_OBJ_NEW_SMALL_INT(r->role),
        MP_OBJ_NEW_SMALL_INT(r->origin), mp_obj_new_int_from_uint(r->owner),
        mp_obj_new_int_from_uint(r->holder), MP_OBJ_NEW_SMALL_INT(cls),
    };
    return mp_obj_new_tuple(6, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(glass_row_obj, glass_row);

static mp_obj_t glass_set_holder(mp_obj_t h, mp_obj_t holder) {
    ready();
    if (moy_buf_set_holder(h_arg(h), (uint32_t)mp_obj_get_int(holder)) != MOY_GLASS_OK) {
        raise_rc(MOY_GLASS_STALE, "buffer");
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(glass_set_holder_obj, glass_set_holder);

// rows(owner=None) -> [h]: every live loan in slot order (the pool's free rows
// when owner is -1), or one owner's.
static mp_obj_t glass_rows(size_t n_args, const mp_obj_t *a) {
    ready();
    mp_obj_t out = mp_obj_new_list(0, NULL);
    bool all = n_args == 0 || a[0] == mp_const_none;
    mp_int_t want = all ? 0 : mp_obj_get_int(a[0]);
    for (uint32_t s = 0; s < moy_buf_slots(); s++) {
        uint32_t h = moy_buf_at(s);
        moy_buf_row_t *r;
        if (h == 0u || moy_buf_get(h, &r) != MOY_GLASS_OK) {
            continue;
        }
        bool pooled = r->role == MOY_ROLE_POOL;
        if (all ? !pooled
                : (want < 0 ? pooled : (!pooled && r->owner == (uint32_t)want))) {
            mp_obj_list_append(out, mp_obj_new_int_from_uint(h));
        }
    }
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(glass_rows_obj, 0, 1, glass_rows);

static mp_obj_t glass_stats(void) {
    ready();
    moy_glass_stats_t s;
    moy_glass_stats(&s);
    mp_obj_t t[11] = {
        MP_OBJ_NEW_SMALL_INT(s.rows), MP_OBJ_NEW_SMALL_INT(s.peak),
        MP_OBJ_NEW_SMALL_INT(s.pool_rows), mp_obj_new_int_from_uint(s.pool_bytes),
        mp_obj_new_int_from_uint(s.pool_bound), MP_OBJ_NEW_SMALL_INT(s.heap_rows),
        mp_obj_new_int_from_uint(s.heap_bytes), MP_OBJ_NEW_SMALL_INT(s.owners),
        mp_obj_new_int_from_uint(s.px_free), mp_obj_new_int_from_uint(s.px_largest),
        MP_OBJ_NEW_SMALL_INT(moy_canvas_count()),
    };
    return mp_obj_new_tuple(11, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(glass_stats_obj, glass_stats);

static mp_obj_t glass_set_pool_bound(mp_obj_t n) {
    ready();
    moy_glass_set_pool_bound((uint32_t)mp_obj_get_int(n));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(glass_set_pool_bound_obj, glass_set_pool_bound);

static mp_obj_t glass_evict(void) {
    ready();
    moy_glass_evict();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(glass_evict_obj, glass_evict);

// -- Canvas ---------------------------------------------------------------------

typedef struct {
    mp_obj_base_t base;
    uint32_t h;
    mp_obj_t target;            // what it draws into, held for the collector
    mp_obj_t state;             // views of the row
    mp_obj_t pal;
} glass_canvas_obj_t;

static const mp_obj_type_t glass_canvas_type;

static mp_obj_t row_view(char typecode, size_t n, void *p) {
    mp_obj_array_t *v = MP_OBJ_TO_PTR(mp_obj_new_memoryview(typecode, n, p));
    v->typecode |= 0x80;
    return MP_OBJ_FROM_PTR(v);
}

static mp_obj_t canvas_make_new(const mp_obj_type_t *type, size_t n_args,
                                size_t n_kw, const mp_obj_t *a) {
    mp_arg_check_num(n_args, n_kw, 2, 4, false);
    ready();
    mp_int_t w = mp_obj_get_int(a[0]);
    mp_int_t hp = mp_obj_get_int(a[1]);
    uint32_t caps = n_args > 2 ? (uint32_t)mp_obj_get_int(a[2]) : 0u;
    uint32_t owner = n_args > 3 ? h_arg(a[3]) : 0u;
    if (w < 0 || hp < 0 || w > 0xffff || hp > 0xffff) {
        mp_raise_ValueError(MP_ERROR_TEXT("canvas size"));
    }
    uint32_t h;
    int rc = moy_canvas_new(&h, (uint16_t)w, (uint16_t)hp, caps, owner);
    if (rc == MOY_GLASS_FULL) {
        gc_collect();
        rc = moy_canvas_new(&h, (uint16_t)w, (uint16_t)hp, caps, owner);
    }
    if (rc != MOY_GLASS_OK) {
        raise_rc(rc, "canvas");
    }
    moy_canvas_row_t *r;
    moy_canvas_get(h, &r);
    glass_canvas_obj_t *c = mp_obj_malloc_with_finaliser(glass_canvas_obj_t, type);
    c->h = h;
    c->target = mp_const_none;
    c->state = row_view('i', MOY_ST_LEN, r->st);
    c->pal = row_view('H', 64, r->pal);
    return MP_OBJ_FROM_PTR(c);
}

static mp_obj_t canvas_release(mp_obj_t self_in) {
    glass_canvas_obj_t *c = MP_OBJ_TO_PTR(self_in);
    if (c->h != 0u) {
        moy_canvas_release(c->h);
        c->h = 0u;
        neuter(c->state);
        neuter(c->pal);
        c->target = mp_const_none;
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(canvas_release_obj, canvas_release);

// point(buf, buf_h=0): draw into `buf` from now on.
static mp_obj_t canvas_point(size_t n_args, const mp_obj_t *a) {
    glass_canvas_obj_t *c = MP_OBJ_TO_PTR(a[0]);
    mp_buffer_info_t bi;
    mp_get_buffer_raise(a[1], &bi, MP_BUFFER_RW);
    uint32_t bh = n_args > 2 ? h_arg(a[2]) : 0u;
    if (moy_canvas_point(c->h, (uint16_t *)bi.buf, (uint32_t)(bi.len / 2u), bh)
        != MOY_GLASS_OK) {
        raise_rc(MOY_GLASS_STALE, "canvas");
    }
    c->target = a[1];
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(canvas_point_obj, 2, 3, canvas_point);

static const mp_rom_map_elem_t canvas_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_point), MP_ROM_PTR(&canvas_point_obj) },
    { MP_ROM_QSTR(MP_QSTR_release), MP_ROM_PTR(&canvas_release_obj) },
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&canvas_release_obj) },
};
static MP_DEFINE_CONST_DICT(canvas_locals, canvas_locals_table);

static void canvas_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    glass_canvas_obj_t *c = MP_OBJ_TO_PTR(self_in);
    if (dest[0] != MP_OBJ_NULL) {
        return;
    }
    if (attr == MP_QSTR_h) {
        dest[0] = mp_obj_new_int_from_uint(c->h);
    } else if (attr == MP_QSTR_state) {
        dest[0] = c->state;
    } else if (attr == MP_QSTR_pal) {
        dest[0] = c->pal;
    } else {
        dest[1] = MP_OBJ_SENTINEL;      // the locals dict
    }
}

static MP_DEFINE_CONST_OBJ_TYPE(
    glass_canvas_type, MP_QSTR_Canvas, MP_TYPE_FLAG_NONE,
    make_new, canvas_make_new,
    attr, canvas_attr,
    locals_dict, &canvas_locals
    );

// -- the kernel epoch -----------------------------------------------------------

static mp_obj_t glass_kernel_epoch(void) {
    ready();
    return mp_obj_new_int_from_uint(moy_glass_kernel_epoch());
}
static MP_DEFINE_CONST_FUN_OBJ_0(glass_kernel_epoch_obj, glass_kernel_epoch);

static mp_obj_t glass_kernel_bump(void) {
    ready();
    moy_glass_kernel_bump();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(glass_kernel_bump_obj, glass_kernel_bump);

// -- the theme's block and the cart boundary (moy_canvas.h) --------------------

// block(words): the live theme's 64 RGB565 words, in this build's wire order,
// into every canvas row's entries 64..127; None clears it.
static mp_obj_t glass_block(mp_obj_t words) {
    if (words == mp_const_none) {
        moy_canvas_block(NULL);
        return mp_const_none;
    }
    mp_buffer_info_t bi;
    mp_get_buffer_raise(words, &bi, MP_BUFFER_READ);
    if (bi.len != MOY_CANVAS_BLOCK * 2) {
        mp_raise_ValueError(MP_ERROR_TEXT("block"));
    }
    moy_canvas_block((const uint16_t *)bi.buf);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(glass_block_obj, glass_block);

// cart(on): the cart boundary's colour mask, 63 while a cart's code runs.
static mp_obj_t glass_cart(mp_obj_t on) {
    moy_canvas_cart(mp_obj_is_true(on));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(glass_cart_obj, glass_cart);

// cmask(): a one-byte view of the mask, which the canvas class's Python verbs read.
static mp_obj_t glass_cmask(void) {
    return mp_obj_new_bytearray_by_ref(1, &moy_canvas_cmask);
}
static MP_DEFINE_CONST_FUN_OBJ_0(glass_cmask_obj, glass_cmask);

// block_view(): the block's 64 words as a view.
static mp_obj_t glass_block_view(void) {
    return row_view('H', MOY_CANVAS_BLOCK, moy_canvas_block_words());
}
static MP_DEFINE_CONST_FUN_OBJ_0(glass_block_view_obj, glass_block_view);

// -- the panel's backlight -------------------------------------------------------
//
// backlight(x=True): the panel entry the recovery floor lights with
// (MOY_KERNEL_PANEL), on every console -- True (Settings' Brightness as the
// kernel keeps it, moy_boot.h's THE LIGHT), False or a level (moy_light.h).

#ifdef MOY_KERNEL_PANEL
#include "moy_boot.h"
static mp_obj_t glass_backlight(size_t n_args, const mp_obj_t *a) {
    MOY_KERNEL_PANEL(backlight)(n_args < 1 || a[0] == mp_const_true ? moy_kernel_light()
                                : moy_light_arg(a[0]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(glass_backlight_obj, 0, 1, glass_backlight);
#endif

#if MOY_GLASS_PRESENT

// -- shift_last and copy_last_into: every compositor's ---------------------------
//
// shift_last(x, y, w, h, dx, dy) -> True once the rect of the buffer the last
// presented frame drew into is in the one this frame draws into, moved by
// (dx, dy) inside the rect (moy_gfx's mg_shift_rect: pixels that would leave
// it are dropped, the band the move exposes keeps what this buffer held, the
// caller draws it). Buffer coordinates. Across two buffers the 2D-DMA moves it
// where the transport has one (moy_ppa.fbcpy), queued, and every verb that
// reads or presents this buffer fences it first, as shift_fence() does; the
// CPU otherwise. With one buffer the last frame's is this one: in place on the
// CPU. False when there is no last frame to shift from (or the engine is busy
// with what the shift must not wait behind), and the caller draws the rect.
//
// copy_last_into(buf, stride, x, y, w, h[, lx, ly]) -> True once the rect of
// that buffer is at (lx, ly) of `buf`, an RGB565 picture `stride` px a row (a
// window's layer), clipped to both: blocking, the 2D-DMA where it takes the
// block, else the CPU.

// moy_gfx_kernels.h (moy_gfx is in every console).
void mg_shift_rect(uint16_t *dst, const uint16_t *src, size_t cap, int stride,
                   int rx, int ry, int rw, int rh, int dx, int dy);
int mg_shift_clip(int stride, int rows, int rx, int ry, int rw, int rh,
                  int dx, int dy, int *b);
void mg_copy_block(uint16_t *dst, size_t dcap, int dstride,
                   const uint16_t *src, size_t scap, int sstride,
                   int dx, int dy, int sx, int sy, int w, int h);
int mg_block_clip(int dw, int dh, int sw, int sh, int *b);

// The transport's 2D-DMA block copy (moy_ppa.fbcpy): True when it took it.
bool glass_fbcpy(mp_obj_t ppa, mp_obj_t dst, mp_int_t dw, mp_int_t dh, mp_obj_t src,
                 mp_int_t sw, mp_int_t sh, const int *b, bool nb) {
    if (ppa == MP_OBJ_NULL || ppa == mp_const_none) {
        return false;
    }
    mp_obj_t m[15];
    mp_load_method_maybe(ppa, MP_QSTR_fbcpy, m);
    if (m[0] == MP_OBJ_NULL) {
        return false;
    }
    m[2] = dst;
    m[3] = mp_obj_new_int(dw);
    m[4] = mp_obj_new_int(dh);
    m[5] = mp_obj_new_int(b[0]);
    m[6] = mp_obj_new_int(b[1]);
    m[7] = src;
    m[8] = mp_obj_new_int(sw);
    m[9] = mp_obj_new_int(sh);
    m[10] = mp_obj_new_int(b[2]);
    m[11] = mp_obj_new_int(b[3]);
    m[12] = mp_obj_new_int(b[4]);
    m[13] = mp_obj_new_int(b[5]);
    m[14] = mp_obj_new_bool(nb);
    return mp_obj_is_true(mp_call_method_n_kw(13, 0, m));
}

// A shift still flying has landed and its rows are out of the CPU's cache.
void glass_shift_fence(mp_obj_t ppa, bool *fly) {
    if (*fly) {
        *fly = false;
        mp_obj_t m[2];
        mp_load_method_maybe(ppa, MP_QSTR_fbcpy_wait, m);
        if (m[0] != MP_OBJ_NULL) {
            mp_call_method_n_kw(0, 0, m);
        }
    }
}

// shift_last's body over `dst` (this frame's buffer) and `src` (the last
// frame's), both W x H: the block it moved in `b` (x, y, sx, sy, w, h); false
// when nothing moves. `fly`: the copy is queued.
bool glass_shift(mp_obj_t ppa, mp_obj_t dst, mp_obj_t src, mp_int_t W, mp_int_t H,
                 const mp_obj_t *a, bool *fly, int *b) {
    mp_buffer_info_t db, sb;
    mp_get_buffer_raise(dst, &db, MP_BUFFER_WRITE);
    mp_get_buffer_raise(src, &sb, MP_BUFFER_READ);
    size_t need = (size_t)W * (size_t)H * 2u;
    if (db.len < need || sb.len < need) {
        mp_raise_ValueError(MP_ERROR_TEXT("shift_last buffers"));
    }
    int x = (int)mp_obj_get_int(a[0]), y = (int)mp_obj_get_int(a[1]);
    int w = (int)mp_obj_get_int(a[2]), h = (int)mp_obj_get_int(a[3]);
    int dx = (int)mp_obj_get_int(a[4]), dy = (int)mp_obj_get_int(a[5]);
    if (!mg_shift_clip((int)W, (int)H, x, y, w, h, dx, dy, b)) {
        return false;
    }
    if (db.buf != sb.buf && glass_fbcpy(ppa, dst, W, H, src, W, H, b, true)) {
        *fly = true;
        return true;
    }
    mg_shift_rect(db.buf, sb.buf, (size_t)W * (size_t)H, (int)W, x, y, w, h, dx, dy);
    return true;
}

// copy_last_into's body: the rect of `src` (W x H) into the picture a[0],
// the block it moved in `b` (x, y, sx, sy, w, h); false when nothing moves.
bool glass_copy_into(mp_obj_t ppa, mp_obj_t src, mp_int_t W, mp_int_t H,
                     size_t n_args, const mp_obj_t *a, int *b) {
    mp_buffer_info_t db, sb;
    mp_get_buffer_raise(a[0], &db, MP_BUFFER_WRITE);
    mp_get_buffer_raise(src, &sb, MP_BUFFER_READ);
    mp_int_t stride = mp_obj_get_int(a[1]);
    if (stride <= 0 || sb.len < (size_t)W * (size_t)H * 2u) {
        mp_raise_ValueError(MP_ERROR_TEXT("copy_last_into buffers"));
    }
    mp_int_t rows = (mp_int_t)(db.len / 2u / (size_t)stride);
    b[0] = n_args > 6 ? (int)mp_obj_get_int(a[6]) : 0;
    b[1] = n_args > 7 ? (int)mp_obj_get_int(a[7]) : 0;
    b[2] = (int)mp_obj_get_int(a[2]);
    b[3] = (int)mp_obj_get_int(a[3]);
    b[4] = (int)mp_obj_get_int(a[4]);
    b[5] = (int)mp_obj_get_int(a[5]);
    if (!mg_block_clip((int)stride, (int)rows, (int)W, (int)H, b)) {
        return false;
    }
    if (db.buf != sb.buf && glass_fbcpy(ppa, a[0], stride, rows, src, W, H, b, false)) {
        return true;
    }
    mg_copy_block(db.buf, db.len / 2u, (int)stride, sb.buf, sb.len / 2u, (int)W,
                  b[0], b[1], b[2], b[3], b[4], b[5]);
    return true;
}

// A game's scale from Python in sixteenths: a whole number, or a float of
// whole sixteenths (`WM.viewport`'s, where the glass holds no whole scale
// that fills it).
int glass_s16(mp_obj_t scale) {
    return mp_obj_is_float(scale) ? (int)(mp_obj_get_float(scale) * 16)
                                  : (int)mp_obj_get_int(scale) * 16;
}

// The game composite (moy_present_game.c) of the RGB565 picture `src`, sw x
// sh, scaled by `s16` sixteenths into `dst` (dw x dh) at (dx, dy): every caller's, which
// says so once when a PPA error demotes it.
int glass_game(mp_obj_t dst, int dw, int dh, int dx, int dy, mp_obj_t src, int sw, int sh,
               int s16, bool defer, bool frame) {
    mp_buffer_info_t db, sb;
    mp_get_buffer_raise(dst, &db, MP_BUFFER_WRITE);
    mp_get_buffer_raise(src, &sb, MP_BUFFER_READ);
    int r = moy_game_composite(db.buf, db.len / 2u, dw, dh, dx, dy, sb.buf, sb.len / 2u, sw,
                               sh, s16, defer, frame);
    if (r == MOY_GAME_DEMOTED) {
        mp_printf(&mp_plat_print, "Moybyte P4 PPA composite failed -> CPU\n");
    }
    return r;
}

// game_composite(dst, dw, dh, dx, dy, src, sw, sh, scale, defer) -> 0 done,
// 1 a PPA op still writes dst (the caller defers the show), -1 the PPA
// failed and is demoted (composited on the CPU).
static mp_obj_t glass_game_composite(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    return MP_OBJ_NEW_SMALL_INT(glass_game(
        a[0], (int)mp_obj_get_int(a[1]), (int)mp_obj_get_int(a[2]), (int)mp_obj_get_int(a[3]),
        (int)mp_obj_get_int(a[4]), a[5], (int)mp_obj_get_int(a[6]), (int)mp_obj_get_int(a[7]),
        glass_s16(a[8]), mp_obj_is_true(a[9]), false));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(glass_game_composite_obj, 10, 10,
                                           glass_game_composite);

// game_crisp(on): Settings' Game picture, Sharp, for every game composite.
static mp_obj_t glass_game_crisp(mp_obj_t on) {
    moy_game_crisp(mp_obj_is_true(on));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(glass_game_crisp_obj, glass_game_crisp);

#if !defined(MOY_ON_BOARD) && defined(MOY_GLASS_BANDED_TYPE)
// vm_stop(): the desktop MicroPython's stand-in for a board's teardown.
static mp_obj_t glass_vm_stop(void) {
    glass_banded_vm_stop();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(glass_vm_stop_obj, glass_vm_stop);
#endif

#endif // MOY_GLASS_PRESENT

// -- the VM's teardown (moy_kernel.c's soft-reset exit) -----------------------------

#ifdef MOY_ON_BOARD
#if MOY_GLASS_BANDED
#include "moy_fold.h"
#endif

bool moy_gfx_k_copy_wait(void);
#if __has_include("moy_ppa.h")
#include "moy_ppa.h"         // the P4s' PPA
#else
void moy_ppa_k_sync(void);
#endif
#pragma weak moy_ppa_k_sync

// Before the sweep: the feeder drained, the fold's snapshot landed and its
// latches cleared, the async layer copy waited out -- nothing the kernel's
// present started still reads a buffer the sweep frees. The next present
// after the restart is the kernel's own; nothing of the old VM's is held.
void moy_glass_vm_stop(void) {
    #ifdef MOY_GLASS_BANDED_TYPE
    glass_banded_vm_stop();
    #endif
    #if MOY_GLASS_BANDED
    MOY_KERNEL_PANEL(wait)();
    moy_fold_fence();
    moy_fold_reset();
    #endif
    if (moy_ppa_k_sync != NULL) {
        moy_ppa_k_sync();
    }
    moy_gfx_k_copy_wait();
}

// After the sweep: every Buf and Canvas the VM held was finalised (its row
// given back, its buf_at entry gone); the lifetimes it named are ended, and
// buf_at names nothing of the freed heap.
void moy_glass_vm_swept(void) {
    if (buf_at != NULL) {
        memset(buf_at, 0, MOY_GLASS_ROWS * sizeof(*buf_at));
    }
    if (moy_glass_ready()) {
        moy_glass_end_owners();
    }
}
#endif

// -- the kernel's frame (native/moy_kernel/moy_loop.c) ------------------------------
//
// loop_bind(comp): the compositor the loop's stages drive -- present_pending
// before the console's upcalls, the fence before first light and on a frame
// that drew nothing, the panel light, the overlap counters PERF reads. A root
// pointer for the VM's life, like every VM object the kernel reaches.

MP_REGISTER_ROOT_POINTER(mp_obj_t moy_glass_loop_comp);

#ifdef MOY_GLASS_BANDED_TYPE
#define LOOP_BANDED(c) mp_obj_is_type((c), &glass_banded_type)
#else
#define LOOP_BANDED(c) false
#endif

static mp_obj_t glass_loop_bind(mp_obj_t comp) {
    MP_STATE_VM(moy_glass_loop_comp) = comp;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(glass_loop_bind_obj, glass_loop_bind);

void moy_glass_loop_clear(void) {
    MP_STATE_VM(moy_glass_loop_comp) = MP_OBJ_NULL;
}

static mp_obj_t loop_comp(void) {
    mp_obj_t c = MP_STATE_VM(moy_glass_loop_comp);
    return c == mp_const_none ? MP_OBJ_NULL : c;
}

void moy_glass_loop_present(void) {
    mp_obj_t c = loop_comp();
    if (c == MP_OBJ_NULL) {
        return;
    }
    #if MOY_GLASS_PRESENT
    if (mp_obj_is_type(c, &glass_dsi_type)) {
        moy_dsi_present_pending(&((glass_dsi_obj_t *)MP_OBJ_TO_PTR(c))->d);
    } else if (mp_obj_is_type(c, &glass_rot_type)) {
        moy_rot_present_pending(&((glass_rot_obj_t *)MP_OBJ_TO_PTR(c))->r);
    }
    #endif
}

// Before the console draws: a queued window stamp that has landed since
// present_pending is shown now, a frame's work before the flush would show
// it, so the refresh that takes it on glass comes before the next frame
// claims the buffer it leaves.
void moy_glass_loop_landed(void) {
    mp_obj_t c = loop_comp();
    if (c == MP_OBJ_NULL) {
        return;
    }
    #if MOY_GLASS_PRESENT
    if (mp_obj_is_type(c, &glass_dsi_type)) {
        moy_dsi_show_landed(&((glass_dsi_obj_t *)MP_OBJ_TO_PTR(c))->d);
    }
    #endif
}

// A run is about to write its canvas (native/moy_ui/moy_ui_run.c): the copy of
// its last frame onto the glass has landed, and the frame is shown.
void moy_glass_page_land(void) {
    #if MOY_GLASS_PRESENT
    mp_obj_t c = loop_comp();
    if (c != MP_OBJ_NULL && mp_obj_is_type(c, &glass_dsi_type)) {
        moy_dsi_land_stamp(&((glass_dsi_obj_t *)MP_OBJ_TO_PTR(c))->d);
    }
    #endif
}

void moy_glass_loop_fence(void) {
    mp_obj_t c = loop_comp();
    if (c == MP_OBJ_NULL) {
        return;
    }
    #ifdef MOY_GLASS_BANDED_TYPE
    if (LOOP_BANDED(c)) {
        moy_banded_fence(&((glass_banded_obj_t *)MP_OBJ_TO_PTR(c))->b);
        return;
    }
    #endif
    #if MOY_GLASS_PRESENT
    if (mp_obj_is_type(c, &glass_dsi_type)) {
        moy_dsi_fence(&((glass_dsi_obj_t *)MP_OBJ_TO_PTR(c))->d);
    } else if (mp_obj_is_type(c, &glass_rot_type)) {
        moy_rot_fence(&((glass_rot_obj_t *)MP_OBJ_TO_PTR(c))->r);
    }
    #endif
}

// Every loop, after the frame: the pointer's plane follows the pointer into
// the scanned buffer where nothing was shown since it moved (moy_cursor.h).
void moy_glass_loop_cursor(void) {
    #if MOY_GLASS_PRESENT
    mp_obj_t c = loop_comp();
    if (c == MP_OBJ_NULL) {
        return;
    }
    if (mp_obj_is_type(c, &glass_dsi_type)) {
        glass_dsi_cursor_tick(MP_OBJ_TO_PTR(c));
    } else if (mp_obj_is_type(c, &glass_rot_type)) {
        glass_rot_cursor_tick(MP_OBJ_TO_PTR(c));
    }
    #endif
}

// A frame that drew nothing: a banded panel's queued bands drained.
void moy_glass_loop_idle(void) {
    mp_obj_t c = loop_comp();
    #ifdef MOY_GLASS_BANDED_TYPE
    if (c != MP_OBJ_NULL && LOOP_BANDED(c)) {
        moy_banded_fence(&((glass_banded_obj_t *)MP_OBJ_TO_PTR(c))->b);
    }
    #else
    (void)c;
    #endif
}

// The light at `level` (moy_light.h). A console's panel entry takes the level
// and answers true; the desktop build's compositors take on or off, so a level
// between shows as on and it answers false.
bool moy_glass_loop_light(int level) {
    mp_obj_t c = loop_comp();
    if (c == MP_OBJ_NULL) {
        return false;
    }
    #ifdef MOY_KERNEL_PANEL
    MOY_KERNEL_PANEL(backlight)(level);
    return true;
    #else
    bool on = level > 0;
    #ifdef MOY_GLASS_BANDED_TYPE
    if (LOOP_BANDED(c)) {
        glass_banded_light(((glass_banded_obj_t *)MP_OBJ_TO_PTR(c))->panel, on);
        return false;
    }
    #endif
    mp_call_function_1(mp_load_attr(c, MP_QSTR_set_backlight), mp_obj_new_bool(on));
    return false;
    #endif
}

// The DSI compositors' overlap counters (moy_present.h's order); false on a
// compositor that has none. `has` a bit per slot measured.
bool moy_glass_loop_overlap(uint32_t v[7], uint8_t *has) {
    mp_obj_t c = loop_comp();
    if (c == MP_OBJ_NULL) {
        return false;
    }
    mp_obj_t t;
    #if MOY_GLASS_PRESENT
    if (mp_obj_is_type(c, &glass_dsi_type)) {
        t = glass_dsi_overlap_stats(c);
    } else if (mp_obj_is_type(c, &glass_rot_type)) {
        t = glass_rot_overlap_stats(c);
    } else
    #endif
    {
        return false;
    }
    size_t n;
    mp_obj_t *items;
    mp_obj_tuple_get(t, &n, &items);
    *has = 0;
    for (size_t i = 0; i < n && i < 7; i++) {
        if (items[i] != mp_const_none) {
            v[i] = (uint32_t)mp_obj_get_int_truncated(items[i]);
            *has |= (uint8_t)(1u << i);
        }
    }
    return true;
}

// -- the module -----------------------------------------------------------------

// -- the kernel run in front (native/moy_play's moy_play.h) ------------------------

#if MOY_GLASS_PRESENT
//
// front(comp[, game[, frames]]) gives the kernel's Player this compositor as
// the two ends of a run in the loop's foreground: where the run's frame is
// drawn and how it reaches the glass. A banded compositor's game canvas IS the
// panel, drawn straight into the back buffer and presented as the console
// presents it (`game` None). A DSI compositor's run draws into its canvas, of
// any size, `game` -- (buf, w, h, ox, oy, scale, bezel, keep, vw, vh) -- which each present
// composites into the back buffer (the game composite, moy_present_game.c:
// Sharp's or the PPA's bilinear scale, the CPU kernel where the PPA does
// not take it), then the switch; the rotated compositor takes the same tuple.
// `bezel` is the console's letterbox colour as the glass holds it (the
// theme's desktop, wm.bezel), which every scan buffer is cleared to once,
// unless `keep`: the glass around the game is the console's to keep (a
// full-screen window on the desk, every scan buffer already holding it).
// `vw` x `vh` is the cart's declared view (0 x 0 for none), of which the
// console shows every row here: the front keeps the run while it declares it. A
// banded panel larger than its game canvas (the Guition S3's) takes `game`
// and the fold's `scratch` -- (buf, w, h, ox, oy, scale, scratch, bezel,
// keep[, vw, vh, sy, rows]) -- and each present snapshots the canvas into the
// scratch, which the flush resolves band by band with `bezel` around it
// (moy_fold.h, moy_fold_bezel), as the console's blit_game does; with `keep`
// the glass around the game is the frame the console last presented (its
// touch pad standing in it), which the fold keeps (moy_fold_keep), the pad's
// changes drawn into it (moy_tpad_paint). So does a small canvas on the
// 320x240 panels, whose fold scales it into console mode's rect. The last
// four are the cart's declared view (vw x vh, 0 x 0 for none) and the rows of
// the canvas the console shows for it, [sy, sy + rows): a trim the console
// honours (the p8 importer's 128x120 of 128x128) snapshots those rows alone,
// and the front keeps the run only while it declares that view (moy_play.h's
// `view` op). Without them the bind is for no view and the whole canvas.
//
// `frames`, a 64-aligned PSRAM buffer (the run's CartFrame scratch), lets a
// compiled run's frame go to the glass from the cart's memory, as the
// console's present_frame sends it: on a DSI board the PPA scales it into the
// back buffer and the GDMA copies it into `frames`; on a banded one the frame
// fold snapshots it into `frames` and the flush resolves it band by band
// (moy_fold_arm_frame). The copy is the frame the binding writes into the
// canvas if the cart draws before its next blit. None: the board shows only
// its canvas, and the Player keeps a compiled run in the console's frame.
// front(None) withdraws.

#if !__has_include("moy_play.h")
typedef struct {
    uint16_t *(*canvas)(void *ctx, int *w, int *h);
    void (*present)(void *ctx, bool drew);
    bool (*map)(void *ctx, int32_t *x, int32_t *y);
    void *ctx;
    bool (*frame)(void *ctx, const uint8_t *px, const uint16_t *lut, const uint8_t **kept);
    void (*frame_fence)(void *ctx);
    bool (*view)(void *ctx, int w, int h, int *sy, int *vh);
    void (*frame_show)(void *ctx);
    bool (*frame_sized)(void *ctx, const uint8_t *px, const int *g, const uint8_t **kept);
    int sized_s16;
    uint16_t *(*cover)(void *ctx);
    uint16_t *(*over)(void *ctx, bool sure);
    bool (*frame_held)(void *ctx, const uint8_t *px, const uint16_t *lut);
    void (*held_done)(void *ctx);
} moy_front_ops_t;                      // moy_play.h's, field for field
#endif

#if __has_include("moy_play.h")
#include "moy_play.h"
#else
void moy_play_front_ops(const moy_front_ops_t *ops);
bool moy_play_front_back(void);
#endif
#pragma weak moy_play_front_ops
#pragma weak moy_play_front_back
#if __has_include("moy_ppa.h")
#include "moy_ppa.h"
#else
int moy_ppa_k_scale_nb(uint16_t *dst, int dw, int dh, int dx, int dy, const void *src, int sw, int sh, int s16);
long moy_ppa_k_snap(uint8_t *scr, size_t len, const uint8_t *frame, size_t n);
long moy_ppa_k_copy_scale(uint16_t *dst, int dw, int dh, int dx, int dy, uint8_t *scr, size_t len, const uint8_t *frame, int sw, int sh, int s16x, int s16y);
void moy_ppa_k_copied(void);
void moy_ppa_k_sync(void);
#endif
#pragma weak moy_ppa_k_scale_nb
#pragma weak moy_ppa_k_snap
#pragma weak moy_ppa_k_copy_scale
#pragma weak moy_ppa_k_copied
#pragma weak moy_ppa_k_sync
// The console's touch pad beside the game (native/moy_input's moy_tpad.h):
// what changed of it, drawn into the buffer a present is about to show.
#if __has_include("moy_tpad.h")
#include "moy_tpad.h"
#else
int moy_tpad_paint(uint16_t *fb, int stride, int rows, int nbufs, int16_t *out);
#endif
#pragma weak moy_tpad_paint
// moy_gfx_kernels.h's nearest-neighbour upscale (moy_gfx is in every console).
void mg_blit565_scale(uint16_t *dst, size_t dcap, int dw, int dh, int dx, int dy,
                      const uint16_t *src, size_t scap, int sw, int sh, int scale);
void mg_fill(uint16_t *px, size_t cap, int npix, int color);

static struct {
    moy_front_ops_t ops;
    void *comp;                         // the compositor object (rooted below)
    bool dsi;
    uint16_t *game;
    int gw, gh, ox, oy, scale, s16;     // s16: `scale` in sixteenths, a fraction's own
    int vsy, vgh;                       // the rows of the canvas the glass shows
    int dw, dh;                         // ...for this declared view (0 x 0: none)
    bool viewed;                        // the bind was told the view (the `view` op)
    uint8_t *scr;                       // the fold's scratch (a banded game canvas)
    uint16_t *kept;                     // the glass around it the fold keeps, or NULL
    size_t scr_len;
    uint8_t *fr;                        // `frames`: a compiled frame's copy
    size_t fr_len;
    uint32_t shown;                     // frames shown from the cart's memory
    size_t kept_off;                    // where the last one's copy sits in `frames`
    uint8_t kept_fmt;                   // ...and its layout: moy_fold's LE565 1, IDX8 2,
                                        // a sized frame's own 3
    bool padded;                        // this present's buffer has the pad drawn
    uint8_t boxed;                      // front_dsi_frame_sized's THE BOX AROUND IT: the
    moy_sized_t sized;                  // buffers painted (the rotated compositor's paint
                                        // buffers), and where the picture is
    uint16_t bezel;                     // the letterbox, as the glass holds it
} G;
// A game's SIZED frame past the room of `frames`: the bytes it takes. The
// front gives the run back (moy_play_front_back) once a size, the console
// binds again with that room (front_want) or without it, and until then, or
// where there is none to be had, the slot's own copy of the frame is shown.
static size_t s_want, s_refused;
MP_REGISTER_ROOT_POINTER(mp_obj_t moy_glass_front_frames);
MP_REGISTER_ROOT_POINTER(mp_obj_t moy_glass_front_scr);
MP_REGISTER_ROOT_POINTER(mp_obj_t moy_glass_front_comp);
MP_REGISTER_ROOT_POINTER(mp_obj_t moy_glass_front_game);

static uint16_t *view_px(mp_obj_t view, size_t *n) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(view, &b, MP_BUFFER_RW);
    *n = b.len / 2u;
    return (uint16_t *)b.buf;
}

#ifdef MOY_GLASS_BANDED_TYPE
static uint16_t *front_banded_canvas(void *ctx, int *w, int *h) {
    glass_banded_obj_t *c = ctx;
    *w = (int)c->w;
    *h = (int)c->h;
    glass_banded_frame(c, 0, 0);
    return c->px[c->b.back];
}

static uint16_t *front_banded_cover(void *ctx) {
    glass_banded_obj_t *c = ctx;
    moy_banded_cover(&c->b);
    return c->px[c->b.back];
}

static uint16_t *front_banded_over(void *ctx, bool sure) {
    glass_banded_obj_t *c = ctx;
    moy_banded_over(&c->b, sure);
    return c->px[c->b.back];
}

static void front_banded_present(void *ctx, bool drew) {
    glass_banded_obj_t *c = ctx;
    if (drew) {
        moy_banded_present(&c->b);      // a transport error is the next frame's
    }
}

static bool front_identity(void *ctx, int32_t *x, int32_t *y) {
    glass_banded_obj_t *c = ctx;
    return *x >= 0 && *y >= 0 && *x < c->w && *y < c->h;
}

#if MOY_GLASS_BANDED
// The touch pad's changes into the kept glass (the one frame the fold keeps,
// with the last flush done reading it): whether it changed.
static bool front_kept_pad(glass_banded_obj_t *c) {
    int16_t out[4 * 3];                 // moy_tpad.h's MOY_TPAD_RECTS
    return G.kept != NULL && moy_tpad_paint != NULL
           && moy_tpad_paint(G.kept, (int)c->w, (int)c->h, 1, out) > 0;
}

// The run draws once the last snapshot has read the canvas.
static uint16_t *front_fold_canvas(void *ctx, int *w, int *h) {
    (void)ctx;
    moy_fold_snap_fence();
    *w = G.gw;
    *h = G.gh;
    return G.game;
}

static void front_fold_present(void *ctx, bool drew) {
    glass_banded_obj_t *c = ctx;
    if (!drew) {
        return;
    }
    moy_fold_fence();                   // the last flush has read the scratch
    bool pad = front_kept_pad(c);
    bool async_copy = false;
    if (moy_fold_arm_snap((const uint8_t *)G.game, (size_t)G.gw * (size_t)G.gh * 2u,
                          (size_t)G.vsy * (size_t)G.gw * 2u, G.scr, G.scr_len,
                          G.gw, G.vgh, 0, G.gw, G.ox, G.oy, G.scale,
                          (int)c->w, (int)c->h, &async_copy)) {
        moy_fold_keep(G.kept, (int)c->w, pad);
    } else {
        // Geometry the fold cannot express: the bezel (or the kept glass)
        // and the scale on the CPU.
        size_t n;
        uint16_t *dst = view_px(c->fbs[c->b.back], &n);
        if (G.kept == NULL) {
            mg_fill(dst, n, (int)n, G.bezel);
        } else if (G.kept != dst) {
            memcpy(dst, G.kept, n * 2u);
        }
        mg_blit565_scale(dst, n, (int)c->w, (int)c->h, G.ox, G.oy,
                         G.game + (size_t)G.vsy * (size_t)G.gw,
                         (size_t)G.gw * (size_t)G.vgh, G.gw, G.vgh, G.scale);
    }
    moy_banded_present(&c->b);
}

// A compiled run's frame, from the cart's memory: the frame fold snapshots it
// into `frames` and the flush resolves it band by band -- the palette or the
// byte order, the scale and the bezel -- so no canvas holds it (moy_fold.h).
// The snapshot reads the cart's memory until the next frame's fence; the
// flush reads only the copy.
static bool front_banded_frame(void *ctx, const uint8_t *px, const uint16_t *lut,
                               const uint8_t **kept) {
    glass_banded_obj_t *c = ctx;
    if (G.fr == NULL) {
        return false;
    }
    size_t n = (size_t)G.gw * (size_t)G.gh * (lut != NULL ? 1u : 2u);
    size_t off = 0;
    bool async_copy = false;
    moy_fold_fence();                   // the last flush has read the copy
    bool pad = front_kept_pad(c);
    if (!moy_fold_arm_frame(px, n, lut != NULL ? MOY_FOLD_IDX8 : MOY_FOLD_LE565, lut,
                            G.fr, G.fr_len, G.gw, G.gh, 0, G.vsy, G.gw, G.vgh, G.ox, G.oy,
                            G.scale, (int)c->w, (int)c->h, NULL, 0, NULL, 0, &off,
                            &async_copy)) {
        return false;
    }
    moy_fold_keep(G.kept, (int)c->w, pad);
    moy_banded_shell(&c->b);            // the frame is not in the buffer shown
    moy_banded_present(&c->b);
    G.shown++;
    G.kept_off = off;
    G.kept_fmt = lut != NULL ? 2 : 1;
    *kept = G.fr + off;
    return true;
}

// A frame its game holds (moy_screen_slot.h's THE HOLD): the bands read it
// where it lies, so nothing is copied and no snapshot shares the memory's bus
// with the game's next frame.
static bool front_banded_held(void *ctx, const uint8_t *px, const uint16_t *lut) {
    glass_banded_obj_t *c = ctx;
    if (G.fr == NULL) {
        return false;
    }
    size_t n = (size_t)G.gw * (size_t)G.gh * (lut != NULL ? 1u : 2u);
    moy_fold_fence();                   // the last flush has read its frame
    bool pad = front_kept_pad(c);
    if (!moy_fold_arm_held(px, n, lut != NULL ? MOY_FOLD_IDX8 : MOY_FOLD_LE565, lut,
                           G.fr, G.fr_len, G.gw, G.gh, G.vsy, G.vgh, G.ox, G.oy, G.scale,
                           (int)c->w, (int)c->h)) {
        return false;
    }
    moy_fold_keep(G.kept, (int)c->w, pad);
    moy_banded_shell(&c->b);            // the frame is not in the buffer shown
    moy_banded_present(&c->b);
    G.shown++;
    G.kept_fmt = 0;
    return true;
}

static void front_banded_held_done(void *ctx) {
    (void)ctx;
    moy_fold_let_go();
}

static void front_banded_frame_fence(void *ctx) {
    (void)ctx;
    moy_fold_snap_fence();
}
#endif
#endif

static uint16_t *front_dsi_canvas(void *ctx, int *w, int *h) {
    (void)ctx;
    *w = G.gw;
    *h = G.gh;
    return G.game;
}

// The touch pad's changes into buffer `fb` (w x h) of a compositor keeping
// `nbufs`: the rects written into `out`, their count.
static int front_pad(mp_obj_t fb, int w, int h, int nbufs, int16_t *out) {
    size_t n;
    uint16_t *px = view_px(fb, &n);
    return moy_tpad_paint != NULL && n >= (size_t)w * (size_t)h
           ? moy_tpad_paint(px, w, h, nbufs, out) : 0;
}

// ...into DSI buffer `fb`, once a present: before the game's composite,
// whose PPA submit writes back the rows it lands on.
static void front_dsi_pad(glass_dsi_obj_t *c, mp_obj_t fb) {
    int16_t out[4 * 3];                 // moy_tpad.h's MOY_TPAD_RECTS
    if (!G.padded) {
        G.padded = true;
        if (front_pad(fb, (int)c->w, (int)c->h, c->d.nfbs, out) > 0) {
            G.boxed = 0;
        }
    }
}

static void front_dsi_present(void *ctx, bool drew) {
    glass_dsi_obj_t *c = ctx;
    if (!drew) {
        return;
    }
    mp_obj_t fb = mp_obj_subscr(c->fbs, MP_OBJ_NEW_SMALL_INT(c->d.back), MP_OBJ_SENTINEL);
    front_dsi_pad(c, fb);
    G.padded = false;
    G.boxed = 0;
    glass_game(fb, (int)c->w, (int)c->h, G.ox, G.oy, MP_STATE_VM(moy_glass_front_game), G.gw,
               G.gh, G.s16, false, false);
    moy_dsi_present(&c->d, false);
}

// A compiled run's frame, from the cart's memory. THE COPY FIRST: the
// worker's GDMA copies the frame into the scratch and the PPA scales the
// COPY into the back buffer (moy_ppa_k_copy_scale), the show queued behind
// the scale as a late game show (moy_present.h). The cart's memory is read
// until the copy lands, which is all front_dsi_frame_fence waits for: the
// cart is let go to its next frame while the scale runs. The scratch is the
// kept copy from then: the engine reads it until the scale lands
// (front_dsi_frame_show, or the next copy's job, which waits for every
// earlier transaction), and the front's readers of it only read.
//
// Where the worker does not take the frame, the scale is from the cart's
// memory, queued, then the GDMA's copy into the scratch: the scale first,
// its submit writing back the frame's cache lines the copy then reads. Both
// read the cart's memory until the fence, which waits for both.
static bool s_dsi_copied;               // the last frame's scale reads the scratch

static bool front_dsi_frame(void *ctx, const uint8_t *px, const uint16_t *lut,
                            const uint8_t **kept) {
    glass_dsi_obj_t *c = ctx;
    if (lut != NULL || G.fr == NULL || moy_ppa_k_scale_nb == NULL || moy_ppa_k_snap == NULL) {
        return false;                   // a palette frame: ESP-IDF has no palette scale
    }
    size_t n;
    mp_obj_t fb = mp_obj_subscr(c->fbs, MP_OBJ_NEW_SMALL_INT(c->d.back), MP_OBJ_SENTINEL);
    uint16_t *dst = view_px(fb, &n);
    front_dsi_pad(c, fb);               // a scale the PPA refuses: the present's, kept
    G.boxed = 0;
    long off = -1;
    if (moy_ppa_k_copy_scale != NULL && moy_ppa_k_copied != NULL && c->d.nfbs >= 3) {
        off = moy_ppa_k_copy_scale(dst, (int)c->w, (int)c->h, G.ox, G.oy, G.fr, G.fr_len, px,
                                   G.gw, G.gh, G.s16, G.s16);
    }
    s_dsi_copied = off >= 0;
    if (!s_dsi_copied) {
        if (moy_ppa_k_scale_nb(dst, (int)c->w, (int)c->h, G.ox, G.oy, px, G.gw, G.gh,
                               G.s16) != 0) {
            return false;
        }
        off = moy_ppa_k_snap(G.fr, G.fr_len, px, (size_t)G.gw * (size_t)G.gh * 2u);
    }
    G.padded = false;
    c->d.composite_pending = true;
    c->d.game_late = s_dsi_copied;
    moy_dsi_present(&c->d, false);
    G.shown++;
    G.kept_off = (size_t)off;
    G.kept_fmt = 1;
    *kept = G.fr + off;                 // the bind sized and aligned it: never -1
    return true;
}

static void front_dsi_frame_fence(void *ctx) {
    (void)ctx;
    if (s_dsi_copied) {
        moy_ppa_k_copied();
    } else if (moy_ppa_k_sync != NULL) {
        moy_ppa_k_sync();
    }
}

#define FRONT_FRAMES_SLACK 640u         // the span's slack and moy_fold's LUT bytes
// Whether `frames` holds the copy of a sized frame of `n` bytes; where it does
// not, the room is asked for (s_want).
static bool front_holds(size_t n) {
    n += FRONT_FRAMES_SLACK;
    if (n <= G.fr_len) {
        return true;
    }
    if (n > s_refused && moy_play_front_back != NULL && moy_play_front_back()) {
        s_want = n;
    }
    return false;
}

// A game's SIZED frame (moy_play.h's frame_sized), by the copy-first route
// alone: the PPA scales the frame's own pixels into its rectangle of the
// game's box on the glass, each way by the largest step of a sixteenth that
// fits it, centred (moy_sized_place). THE BOX AROUND IT is black: a buffer comes to a frame with
// whatever was last drawn in it (a canvas frame under a banner, the console's
// own frame, another size's picture), so the box around the picture is
// painted before the job is queued, in each buffer once (`G.boxed`, a bit a
// buffer) until something else draws into the buffers: the present from the
// canvas, a frame of the canvas's size, the touch pad, another picture's
// place, or the console, whose every return to the front binds it anew.
static bool front_dsi_frame_sized(void *ctx, const uint8_t *px, const int *g,
                                  const uint8_t **kept) {
    glass_dsi_obj_t *c = ctx;
    if (G.fr == NULL || moy_ppa_k_copy_scale == NULL || moy_ppa_k_copied == NULL
            || c->d.nfbs < 3 || !front_holds((size_t)g[0] * (size_t)g[1] * 2u)) {
        return false;
    }
    moy_sized_t p;
    if (!moy_sized_place(g, G.ox, G.oy, G.s16, &p)) {
        return false;
    }
    size_t n;
    mp_obj_t fb = mp_obj_subscr(c->fbs, MP_OBJ_NEW_SMALL_INT(c->d.back), MP_OBJ_SENTINEL);
    uint16_t *dst = view_px(fb, &n);
    front_dsi_pad(c, fb);
    int W = (int)c->w;
    if (memcmp(&p, &G.sized, sizeof p) != 0) {
        G.sized = p;
        G.boxed = 0;
    }
    uint8_t bit = (uint8_t)(1u << (c->d.back & 7u));
    if (!(G.boxed & bit)) {
        moy_sized_box(dst, W, G.ox, G.oy, G.gw * G.s16 / 16, G.gh * G.s16 / 16, &p);
        G.boxed |= bit;
    }
    long off = moy_ppa_k_copy_scale(dst, W, (int)c->h, p.x, p.y, G.fr, G.fr_len, px, g[0], g[1],
                                    p.sx, p.sy);
    if (off < 0) {
        return false;                   // the canvas's present draws the box
    }
    s_dsi_copied = true;
    G.padded = false;
    c->d.composite_pending = true;
    c->d.game_late = true;
    moy_dsi_present(&c->d, false);
    G.shown++;
    G.kept_off = (size_t)off;
    G.kept_fmt = 3;                     // a sized frame: not the canvas's layout
    *kept = G.fr + off;
    return true;
}

// The late game show's end (moy_play.h's frame_show).
static void front_dsi_frame_show(void *ctx) {
    glass_dsi_obj_t *c = ctx;
    moy_dsi_show_game(&c->d);
}

// The rotated compositor (the Guition P4): every front frame is a quiet game
// frame of moy_rot_flush, as the console's quiet play frames go. A compiled
// frame's snapshot in `frames`, and the game canvas where the PPA's bilinear
// scale takes it (moy_game_direct), are scaled and rotated straight into a
// scan buffer by queued PPA ops; a crisp game canvas is composited into the
// paint buffer (the game composite, rot_paint) and rotated from there. The
// show is at the loop's pre-frame hook (moy_rot_present_pending). A buffer
// the stale lists bring current with a full rotate reads the paint buffer,
// which the game is composited into first. The snapshot is read by the
// queued op, never the cart's memory, so the fence before the cart's next
// hook is the snapshot's alone.
#if __has_include("moy_ppa.h")
#include "moy_ppa.h"
#else
void moy_ppa_k_snap_wait(void);
#endif
#pragma weak moy_ppa_k_snap_wait
static mp_obj_array_t front_rot_kept;   // the snapshot, as the queued op's source

// Whether nothing but the game changed: not on a sized frame whose box this
// paint buffer has just taken (front_rot_frame_sized), which is on the glass
// with a whole rotate alone.
static bool s_rot_loud;

static mp_obj_t front_rot_quiet(void) {
    return mp_obj_new_bool(!s_rot_loud);
}
static MP_DEFINE_CONST_FUN_OBJ_0(front_rot_quiet_obj, front_rot_quiet);

static void front_rot_flush(glass_rot_obj_t *c, mp_obj_t src, bool frame, const int *fg,
                            const moy_sized_t *p) {
    s_rot_loud = p != NULL && s_rot_loud;
    // The touch pad's changes into the paint buffer this flush rotates from,
    // each a rect beside the game's quiet one (two paint buffers in turn).
    int16_t out[4 * 3];                 // moy_tpad.h's MOY_TPAD_RECTS
    int np = front_pad(c->bufs[MOY_ROT_PAINT0 + c->r.pi], c->r.w, c->r.h, 2, out);
    for (int i = 0; i < np; i++) {
        const int16_t *o = out + 4 * i;
        moy_rot_note_beside(&c->r, o[0], o[1], o[2], o[3]);
    }
    moy_rot_game_t *g = &c->r.game;
    moy_rot_place(&c->r, G.gw, G.gh, G.ox, G.oy, G.s16,
                  frame || moy_game_direct((int)c->r.w, (int)c->r.h, G.ox, G.oy, G.gw, G.gh,
                                           G.s16));
    if (p != NULL) {                    // a sized frame: its own size, place and scales
        g->sw = fg[0];
        g->sh = fg[1];
        g->ox = p->x;
        g->oy = p->y;
        g->sx = p->sx;
        g->sy = p->sy;
    }
    g->frame = frame;
    g->bx = 0;
    g->by = 0;
    g->bw = (int16_t)G.gw;
    g->bh = (int16_t)G.gh;
    g->rows = 0;
    g->npatch = 0;
    c->bufs[MOY_ROT_GAME] = src;
    c->bufs[MOY_ROT_PIC] = mp_const_none;
    c->paint = mp_const_none;           // the game composite (rot_paint)
    c->quiet = MP_OBJ_FROM_PTR(&front_rot_quiet_obj);
    c->r.has_game = true;
    glass_shift_fence(c->ppa, &c->shift_fly);
    moy_rot_flush(&c->r);
    c->paint = c->quiet = mp_const_none;
}

static void front_rot_present(void *ctx, bool drew) {
    if (drew) {
        G.boxed = 0;
        front_rot_flush(ctx, MP_STATE_VM(moy_glass_front_game), false, NULL, NULL);
    }
}

// A frame's snapshot, `n` bytes `off` into `frames`, as the queued op's source.
static mp_obj_t front_rot_snap(long off, size_t n) {
    mp_obj_array_t *v = &front_rot_kept;
    v->base.type = &mp_type_memoryview;
    v->typecode = 'B';
    v->free = 0;
    v->len = n;
    v->items = G.fr + off;
    return MP_OBJ_FROM_PTR(v);
}

static bool front_rot_frame(void *ctx, const uint8_t *px, const uint16_t *lut,
                            const uint8_t **kept) {
    if (lut != NULL || G.fr == NULL || moy_ppa_k_snap == NULL) {
        return false;                   // a palette frame: ESP-IDF has no palette scale
    }
    size_t n = (size_t)G.gw * (size_t)G.gh * 2u;
    if (moy_ppa_k_sync != NULL) {
        moy_ppa_k_sync();               // nothing reads the last copy now
    }
    long off = moy_ppa_k_snap(G.fr, G.fr_len, px, n);
    G.boxed = 0;
    front_rot_flush(ctx, front_rot_snap(off, n), true, NULL, NULL);
    G.shown++;
    G.kept_off = (size_t)off;
    G.kept_fmt = 1;
    *kept = G.fr + off;
    return true;
}

// A game's SIZED frame (moy_play.h's frame_sized; moy_present.h's THE SIZED
// FRAME): its snapshot is scaled and turned into the scan buffer in one PPA
// op, as a frame of the canvas's size is, the game let go as the copy lands.
// THE BOX AROUND IT is black: each paint buffer takes the box once (`G.boxed`,
// a bit a paint buffer) until the canvas's own frame is drawn over it, the
// picture's place changes or the console has the glass, and a frame that
// puts it there is no quiet one, so its whole rotate carries the box to the
// glass and leaves the other scan buffers to be brought current whole.
static bool front_rot_frame_sized(void *ctx, const uint8_t *px, const int *g,
                                  const uint8_t **kept) {
    glass_rot_obj_t *c = ctx;
    moy_sized_t p;
    if (!moy_sized_place(g, G.ox, G.oy, G.s16, &p)) {
        return false;
    }
    size_t n = (size_t)g[0] * (size_t)g[1] * 2u;
    if (!front_holds(n)) {
        return false;
    }
    moy_ppa_k_sync();                   // nothing reads the last copy now
    long off = moy_ppa_k_snap(G.fr, G.fr_len, px, n);
    if (off < 0) {
        return false;                   // a frame past the copy's room
    }
    if (memcmp(&p, &G.sized, sizeof p) != 0) {
        G.sized = p;
        G.boxed = 0;
    }
    uint8_t bit = (uint8_t)(1u << c->r.pi);
    s_rot_loud = !(G.boxed & bit);
    if (s_rot_loud) {
        size_t k;
        uint16_t *d = view_px(c->bufs[MOY_ROT_PAINT0 + c->r.pi], &k);
        moy_sized_box(d, c->r.w, G.ox, G.oy, G.gw * G.s16 / 16, G.gh * G.s16 / 16, &p);
        G.boxed |= bit;
    }
    front_rot_flush(c, front_rot_snap(off, n), true, g, &p);
    s_rot_loud = false;
    G.shown++;
    G.kept_off = (size_t)off;
    G.kept_fmt = 3;                     // a sized frame: not the canvas's layout
    *kept = G.fr + off;
    return true;
}

static void front_rot_frame_fence(void *ctx) {
    (void)ctx;
    if (moy_ppa_k_snap_wait != NULL) {
        moy_ppa_k_snap_wait();
    }
}

// front_want(new) -> the bytes a run's sized frame wants of `frames`, 0 for
// none; asked, it is wanted no more, and a bind that gives less is not asked
// for it again. `new`: a run begins, and what the last one wanted is gone.
static mp_obj_t glass_front_want(mp_obj_t begins) {
    size_t n = s_want;
    s_want = 0;
    s_refused = mp_obj_is_true(begins) ? 0 : n > s_refused ? n : s_refused;
    return mp_obj_new_int_from_uint(mp_obj_is_true(begins) ? 0 : n);
}
static MP_DEFINE_CONST_FUN_OBJ_1(glass_front_want_obj, glass_front_want);

// `frames` (the third argument) taken: a 64-aligned buffer with room for
// the gw x gh frame's 64-aligned span at `bpp` bytes a pixel, the least a
// frame this compositor shows has, and a palette frame's colours. False:
// none given, or one too small, and the compositor shows only its canvas. A
// fold's is a palette frame's, 1: a direct-colour frame is held to its own
// size as it is armed (moy_fold_arm_frame), and one past it is drawn.
static bool front_frames(size_t n_args, const mp_obj_t *a, size_t bpp) {
    if (n_args < 3 || a[2] == mp_const_none) {
        return false;
    }
    mp_buffer_info_t b;
    mp_get_buffer_raise(a[2], &b, MP_BUFFER_WRITE);
    if (((uintptr_t)b.buf & 63u) != 0
            || b.len < (size_t)G.gw * (size_t)G.gh * bpp + FRONT_FRAMES_SLACK) {
        return false;
    }
    G.fr = b.buf;
    G.fr_len = b.len;
    MP_STATE_VM(moy_glass_front_frames) = a[2];
    return true;
}

static bool front_game_map(void *ctx, int32_t *x, int32_t *y) {
    (void)ctx;
    int32_t gx = (*x - G.ox) * 16 / G.s16, gy = (*y - G.oy) * 16 / G.s16;
    bool in = *x >= G.ox && *y >= G.oy && gx < G.gw && gy < G.vgh;
    *x = gx;
    *y = gy + G.vsy;
    return in;
}

static bool front_game_view(void *ctx, int w, int h, int *sy, int *vh) {
    (void)ctx;
    *sy = G.vsy;
    *vh = G.vgh;
    return w == G.dw && h == G.dh;
}

// The view the bind is made for: `v`, its width and height (0 x 0 none).
static void front_viewed(const mp_obj_t *v) {
    G.dw = (int)mp_obj_get_int(v[0]);
    G.dh = (int)mp_obj_get_int(v[1]);
    G.ops.view = front_game_view;
}

static mp_obj_t glass_front(size_t n_args, const mp_obj_t *a) {
    if (moy_play_front_ops == NULL) {
        return mp_const_false;          // no Player in this image
    }
    if (a[0] == mp_const_none) {
        moy_play_front_ops(NULL);
        MP_STATE_VM(moy_glass_front_comp) = MP_OBJ_NULL;
        MP_STATE_VM(moy_glass_front_game) = MP_OBJ_NULL;
        MP_STATE_VM(moy_glass_front_scr) = MP_OBJ_NULL;
        MP_STATE_VM(moy_glass_front_frames) = MP_OBJ_NULL;
        return mp_const_true;
    }
    memset(&G, 0, sizeof(G));
    MP_STATE_VM(moy_glass_front_frames) = MP_OBJ_NULL;
    if (false) {
#if MOY_GLASS_BANDED
    } else if (mp_obj_is_type(a[0], &glass_banded_type) && n_args > 1
               && a[1] != mp_const_none) {
        mp_obj_t *g;
        size_t ng;
        mp_obj_get_array(a[1], &ng, &g);
        if (ng != 9 && ng != 13) {
            mp_raise_ValueError(MP_ERROR_TEXT("front: game"));
        }
        size_t n;
        G.game = view_px(g[0], &n);
        G.gw = (int)mp_obj_get_int(g[1]);
        G.gh = (int)mp_obj_get_int(g[2]);
        G.ox = (int)mp_obj_get_int(g[3]);
        G.oy = (int)mp_obj_get_int(g[4]);
        G.scale = (int)mp_obj_get_int(g[5]);
        G.s16 = G.scale * 16;
        G.vgh = G.gh;
        if (ng == 13) {
            G.dw = (int)mp_obj_get_int(g[9]);
            G.dh = (int)mp_obj_get_int(g[10]);
            G.vsy = (int)mp_obj_get_int(g[11]);
            G.vgh = (int)mp_obj_get_int(g[12]);
            G.viewed = true;
        }
        mp_buffer_info_t sb;
        mp_get_buffer_raise(g[6], &sb, MP_BUFFER_WRITE);
        G.scr = sb.buf;
        G.scr_len = sb.len;
        glass_banded_obj_t *c = MP_OBJ_TO_PTR(a[0]);
        if (G.scale < 1 || n < (size_t)G.gw * (size_t)G.gh || G.ox < 0 || G.oy < 0
                || G.vsy < 0 || G.vgh < 1 || G.vsy + G.vgh > G.gh
                || G.ox + G.gw * G.scale > c->w || G.oy + G.vgh * G.scale > c->h) {
            mp_raise_ValueError(MP_ERROR_TEXT("front: game"));
        }
        // `keep`: the glass around the game is the frame on the panel now
        // (the console's last present, its touch pad standing in it), which
        // the fold keeps instead of drawing the bezel (moy_fold_keep).
        G.bezel = (uint16_t)mp_obj_get_int(g[7]);
        moy_fold_bezel(G.bezel);
        int last = moy_banded_last(&c->b);
        if (mp_obj_is_true(g[8]) && last >= 0) {
            size_t kn;
            uint16_t *k = view_px(c->fbs[last], &kn);
            G.kept = kn >= (size_t)c->w * (size_t)c->h ? k : NULL;
        }
        G.ops.canvas = front_fold_canvas;
        G.ops.present = front_fold_present;
        G.ops.map = front_game_map;
        if (G.viewed) {
            G.ops.view = front_game_view;
        }
        if (front_frames(n_args, a, 1u)) {
            G.ops.frame = front_banded_frame;
            G.ops.frame_fence = front_banded_frame_fence;
            G.ops.frame_held = front_banded_held;
            G.ops.held_done = front_banded_held_done;
        }
        MP_STATE_VM(moy_glass_front_game) = g[0];
        MP_STATE_VM(moy_glass_front_scr) = g[6];
#endif
#ifdef MOY_GLASS_BANDED_TYPE
    } else if (mp_obj_is_type(a[0], &glass_banded_type)) {
        glass_banded_obj_t *c = MP_OBJ_TO_PTR(a[0]);
        G.ops.canvas = front_banded_canvas;
        G.ops.present = front_banded_present;
        G.ops.cover = front_banded_cover;
        G.ops.over = front_banded_over;
        G.ops.map = front_identity;
#if MOY_GLASS_BANDED
        G.gw = (int)c->w;
        G.gh = (int)c->h;
        G.scale = 1;
        if (front_frames(n_args, a, 1u)) {
            G.ops.frame = front_banded_frame;
            G.ops.frame_fence = front_banded_frame_fence;
            G.ops.frame_held = front_banded_held;
            G.ops.held_done = front_banded_held_done;
        }
#else
        (void)c;
#endif
#endif
    } else if (mp_obj_is_type(a[0], &glass_dsi_type) && n_args > 1) {
        mp_obj_t *g;
        size_t ng;
        mp_obj_get_array(a[1], &ng, &g);
        if (ng != 10) {
            mp_raise_ValueError(MP_ERROR_TEXT("front: game"));
        }
        size_t n;
        G.game = view_px(g[0], &n);
        G.gw = (int)mp_obj_get_int(g[1]);
        G.gh = (int)mp_obj_get_int(g[2]);
        G.ox = (int)mp_obj_get_int(g[3]);
        G.oy = (int)mp_obj_get_int(g[4]);
        G.s16 = glass_s16(g[5]);
        G.scale = G.s16 / 16;
        G.bezel = (uint16_t)mp_obj_get_int(g[6]);
        if (G.scale < 1 || n < (size_t)G.gw * (size_t)G.gh) {
            mp_raise_ValueError(MP_ERROR_TEXT("front: game"));
        }
        G.dsi = true;
        glass_dsi_obj_t *c = MP_OBJ_TO_PTR(a[0]);
        if (G.ox < 0 || G.oy < 0 || G.ox + G.gw * G.s16 / 16 > c->w
                || G.oy + G.gh * G.s16 / 16 > c->h) {
            mp_raise_ValueError(MP_ERROR_TEXT("front: game"));
        }
        if (moy_ppa_k_snap != NULL && front_frames(n_args, a, 2u)) {
            G.ops.frame = front_dsi_frame;
            G.ops.frame_fence = front_dsi_frame_fence;
            G.ops.frame_show = front_dsi_frame_show;
            G.ops.frame_sized = front_dsi_frame_sized;
            G.ops.sized_s16 = G.s16;
        }
        // The bezel: every scan buffer in its colour once, so none shows
        // what the screen before the run left around the game -- unless the
        // console keeps it.
        moy_dsi_fence(&c->d);
        if (!mp_obj_is_true(g[7])) {
            size_t nf;
            mp_obj_t *fv;
            mp_obj_get_array(c->fbs, &nf, &fv);
            for (size_t i = 0; i < nf; i++) {
                size_t k;
                uint16_t *p = view_px(fv[i], &k);
                mg_fill(p, k, (int)k, G.bezel);
            }
        }
        G.ops.canvas = front_dsi_canvas;
        G.ops.present = front_dsi_present;
        G.ops.map = front_game_map;
        front_viewed(g + 8);
        MP_STATE_VM(moy_glass_front_game) = g[0];
    } else if (mp_obj_is_type(a[0], &glass_rot_type) && n_args > 1) {
        mp_obj_t *g;
        size_t ng;
        mp_obj_get_array(a[1], &ng, &g);
        if (ng != 10) {
            mp_raise_ValueError(MP_ERROR_TEXT("front: game"));
        }
        size_t n;
        G.game = view_px(g[0], &n);
        G.gw = (int)mp_obj_get_int(g[1]);
        G.gh = (int)mp_obj_get_int(g[2]);
        G.ox = (int)mp_obj_get_int(g[3]);
        G.oy = (int)mp_obj_get_int(g[4]);
        G.s16 = glass_s16(g[5]);
        G.scale = G.s16 / 16;
        G.bezel = (uint16_t)mp_obj_get_int(g[6]);
        glass_rot_obj_t *c = MP_OBJ_TO_PTR(a[0]);
        if (G.scale < 1 || n < (size_t)G.gw * (size_t)G.gh || G.ox < 0 || G.oy < 0
                || G.ox + G.gw * G.s16 / 16 > c->r.w || G.oy + G.gh * G.s16 / 16 > c->r.h) {
            mp_raise_ValueError(MP_ERROR_TEXT("front: game"));
        }
        if (front_frames(n_args, a, 2u)) {
            G.ops.frame = front_rot_frame;
            G.ops.frame_fence = front_rot_frame_fence;
            if (moy_ppa_k_snap != NULL && moy_ppa_k_sync != NULL && c->ops.rotate_sized != NULL) {
                G.ops.frame_sized = front_rot_frame_sized;
                G.ops.sized_s16 = G.s16;
            }
        }
        // The bezel: every scan and paint buffer in its colour once, every
        // scan buffer then current -- unless the console keeps the glass.
        glass_shift_fence(c->ppa, &c->shift_fly);
        moy_rot_fence(&c->r);
        if (moy_ppa_k_sync != NULL) {
            moy_ppa_k_sync();
        }
        if (!mp_obj_is_true(g[7])) {
            for (int i = 0; i < MOY_ROT_PAINT0 + 2; i++) {
                size_t k;
                uint16_t *p = view_px(c->bufs[i], &k);
                mg_fill(p, k, (int)k, G.bezel);
            }
            for (int i = 0; i < 3; i++) {
                c->r.stale_full[i] = false;
                c->r.nstale[i] = 0;
            }
        }
        G.ops.canvas = front_dsi_canvas;
        G.ops.present = front_rot_present;
        G.ops.map = front_game_map;
        front_viewed(g + 8);
        MP_STATE_VM(moy_glass_front_game) = g[0];
    } else {
        return mp_const_false;
    }
    if (G.vgh == 0) {
        G.vgh = G.gh;                   // no view: every row reaches the glass
    }
    G.ops.ctx = MP_OBJ_TO_PTR(a[0]);
    MP_STATE_VM(moy_glass_front_comp) = a[0];
    moy_play_front_ops(&G.ops);
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(glass_front_obj, 1, 3, glass_front);

// front_stats() -> (frames the front showed from the cart's memory since the
// bind, where the last one's copy sits in `frames`, its layout: 1 RGB565, 2
// indices, 0 for a held one, which has no copy), or None with no `frames` bound: the on-glass suites' proof that a
// compiled front shows its frames.
static mp_obj_t glass_front_stats(void) {
    if (G.fr == NULL) {
        return mp_const_none;
    }
    mp_obj_t t[3] = { mp_obj_new_int_from_uint(G.shown),
                      mp_obj_new_int_from_uint((mp_uint_t)G.kept_off),
                      MP_OBJ_NEW_SMALL_INT(G.kept_fmt) };
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(glass_front_stats_obj, glass_front_stats);

#endif // MOY_GLASS_PRESENT

static const mp_rom_map_elem_t glass_globals_table[] = {
    #if MOY_GLASS_PRESENT
    { MP_ROM_QSTR(MP_QSTR_front), MP_ROM_PTR(&glass_front_obj) },
    { MP_ROM_QSTR(MP_QSTR_front_stats), MP_ROM_PTR(&glass_front_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_front_want), MP_ROM_PTR(&glass_front_want_obj) },
    { MP_ROM_QSTR(MP_QSTR_game_composite), MP_ROM_PTR(&glass_game_composite_obj) },
    { MP_ROM_QSTR(MP_QSTR_game_crisp), MP_ROM_PTR(&glass_game_crisp_obj) },
    #endif
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_glass) },
    { MP_ROM_QSTR(MP_QSTR_buf), MP_ROM_PTR(&glass_buf_obj) },
    { MP_ROM_QSTR(MP_QSTR_cache), MP_ROM_PTR(&glass_cache_obj) },
    { MP_ROM_QSTR(MP_QSTR_loop_bind), MP_ROM_PTR(&glass_loop_bind_obj) },
    { MP_ROM_QSTR(MP_QSTR_Canvas), MP_ROM_PTR(&glass_canvas_type) },
    { MP_ROM_QSTR(MP_QSTR_owner), MP_ROM_PTR(&glass_owner_obj) },
    { MP_ROM_QSTR(MP_QSTR_reclaim), MP_ROM_PTR(&glass_reclaim_obj) },
    { MP_ROM_QSTR(MP_QSTR_owner_end), MP_ROM_PTR(&glass_owner_end_obj) },
    { MP_ROM_QSTR(MP_QSTR_row), MP_ROM_PTR(&glass_row_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_holder), MP_ROM_PTR(&glass_set_holder_obj) },
    { MP_ROM_QSTR(MP_QSTR_rows), MP_ROM_PTR(&glass_rows_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&glass_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_pool_bound), MP_ROM_PTR(&glass_set_pool_bound_obj) },
    { MP_ROM_QSTR(MP_QSTR_evict), MP_ROM_PTR(&glass_evict_obj) },
    { MP_ROM_QSTR(MP_QSTR_kernel_epoch), MP_ROM_PTR(&glass_kernel_epoch_obj) },
    { MP_ROM_QSTR(MP_QSTR_kernel_bump), MP_ROM_PTR(&glass_kernel_bump_obj) },
    { MP_ROM_QSTR(MP_QSTR_block), MP_ROM_PTR(&glass_block_obj) },
    { MP_ROM_QSTR(MP_QSTR_cart), MP_ROM_PTR(&glass_cart_obj) },
    { MP_ROM_QSTR(MP_QSTR_cmask), MP_ROM_PTR(&glass_cmask_obj) },
    { MP_ROM_QSTR(MP_QSTR_block_view), MP_ROM_PTR(&glass_block_view_obj) },
    #ifdef MOY_KERNEL_PANEL
    { MP_ROM_QSTR(MP_QSTR_backlight), MP_ROM_PTR(&glass_backlight_obj) },
    #endif
    #if MOY_GLASS_PRESENT
    { MP_ROM_QSTR(MP_QSTR_DsiCompositor), MP_ROM_PTR(&glass_dsi_type) },
    { MP_ROM_QSTR(MP_QSTR_RotatedCompositor), MP_ROM_PTR(&glass_rot_type) },
    #endif
    #ifdef MOY_GLASS_BANDED_TYPE
    { MP_ROM_QSTR(MP_QSTR_BandedCompositor), MP_ROM_PTR(&glass_banded_type) },
    #ifndef MOY_ON_BOARD
    { MP_ROM_QSTR(MP_QSTR_vm_stop), MP_ROM_PTR(&glass_vm_stop_obj) },
    #endif
    #endif
    { MP_ROM_QSTR(MP_QSTR_ROLE_LAYER), MP_ROM_INT(MOY_ROLE_LAYER) },
    { MP_ROM_QSTR(MP_QSTR_ROLE_BAKE), MP_ROM_INT(MOY_ROLE_BAKE) },
    { MP_ROM_QSTR(MP_QSTR_ROLE_SCRATCH), MP_ROM_INT(MOY_ROLE_SCRATCH) },
    { MP_ROM_QSTR(MP_QSTR_ROLE_CACHE), MP_ROM_INT(MOY_ROLE_CACHE) },
    { MP_ROM_QSTR(MP_QSTR_ROLE_PAINT), MP_ROM_INT(MOY_ROLE_PAINT) },
    { MP_ROM_QSTR(MP_QSTR_ROLE_POOL), MP_ROM_INT(MOY_ROLE_POOL) },
    { MP_ROM_QSTR(MP_QSTR_ORIGIN_HEAP), MP_ROM_INT(MOY_ORIGIN_HEAP) },
    { MP_ROM_QSTR(MP_QSTR_ORIGIN_POOL), MP_ROM_INT(MOY_ORIGIN_POOL) },
    { MP_ROM_QSTR(MP_QSTR_ORIGIN_ALLOC), MP_ROM_INT(MOY_ORIGIN_ALLOC) },
    { MP_ROM_QSTR(MP_QSTR_CLASS_KERNEL), MP_ROM_INT(MOY_CLASS_KERNEL) },
    { MP_ROM_QSTR(MP_QSTR_CLASS_CART), MP_ROM_INT(MOY_CLASS_CART) },
    { MP_ROM_QSTR(MP_QSTR_ROWS), MP_ROM_INT(MOY_GLASS_ROWS) },
};
static MP_DEFINE_CONST_DICT(glass_globals, glass_globals_table);

const mp_obj_module_t mp_module_moy_glass = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&glass_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_glass, mp_module_moy_glass);
