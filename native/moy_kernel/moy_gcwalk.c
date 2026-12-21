// THE GC WALK's C half, one body for every port that builds it: on a board
// the module `moy_kernel` names its three reads (modmoy_kernel.c, tools/board.py
// BOARD gcwalk); off a board the module `moy_gcwalk` holds them with the host's
// own reads, the ones the lasting-state test takes (tests/test_lasting_state.py):
//
//   moy_gcwalk.islands(min_free=4096)  moy_kernel.gc_islands
//   moy_gcwalk.objs(at, bytes)         moy_kernel.gc_objs
//   moy_gcwalk.refs(at, most=8)        moy_kernel.gc_refs
//   moy_gcwalk.at(obj)                 the address of the block `obj` is, as
//                                      `at` (its sixteenth), None for a value
//                                      that is no heap block (id() is a big
//                                      int for a host heap's high addresses)
//   moy_gcwalk.obj(at)                 the object heading the live block at
//                                      `at`, where its first word names a type;
//                                      None for any other block
//   moy_gcwalk.census()                (blocks, bytes, largest free run, free
//                                      bytes) of the heap, after a collect
//   moy_gcwalk.types()                 ((type name or None, blocks, bytes), ...):
//                                      the live blocks by the type their first
//                                      word names, after a collect
//   moy_gcwalk.snap()                  the live blocks now, remembered off the
//                                      heap
//   moy_gcwalk.born(most=48, type=None)  (count, bytes, ((at, bytes, type),
//                                      ...)): the live blocks that headed no
//                                      live block at the snap, the `most`
//                                      largest first; of one type where `type`
//                                      names it ("" for the blocks no type
//                                      names). A block made where one the snap
//                                      saw stood is not among them.
//
// census, types and born leave out THE HOST'S OWN BLOCKS (below).
//
// Not in a browser's build: its heap has no executable image to bound a type
// read by.

#include "moy_platform.h"

#if !defined(__EMSCRIPTEN__)

#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "py/gc.h"
#include "py/runtime.h"

#ifdef MOY_ON_BOARD
#include "esp_memory_utils.h"
#endif

#include "moy_gcwalk.h"
#include "moy_kmem.h"

// THE GC WALK (tools/board.py BOARD gcwalk): the gc heap read block by block,
// a diagnosis on the bench that nothing on the console calls. Each read
// collects first, so what it reads is what lives, and keeps what it finds on
// its own stack until the walk is done, so its answer's objects are never
// part of what it read. A block's kind is the allocation table's (py/gc.c's
// ATB): 0 free, 1 a head, 2 a tail. An address crosses as its sixteenth
// (`at` below), a small int: a big int would hold the address itself in its
// digits, which the walk would then find as one more holder.
#define GW_BLOCK ((size_t)MICROPY_BYTES_PER_GC_BLOCK)
#define GW_MAX 48
#define GW_AREAS 24

static unsigned gw_kind(const mp_state_mem_area_t *a, size_t b) {
    return (a->gc_alloc_table_start[b / 4u] >> (2u * (b & 3u))) & 3u;
}

static size_t gw_count(const mp_state_mem_area_t *a) {
    return (size_t)(a->gc_pool_end - a->gc_pool_start) / GW_BLOCK;
}

static const mp_state_mem_area_t *gw_next(const mp_state_mem_area_t *a) {
    #if MICROPY_GC_SPLIT_HEAP
    return a->next;
    #else
    (void)a;
    return NULL;
    #endif
}

static size_t gw_len(const mp_state_mem_area_t *a, size_t b) {
    size_t n = gw_count(a), e = b + 1u;
    while (e < n && gw_kind(a, e) == 2u) {
        e++;
    }
    return e - b;
}

// The type a block's first word names, where it names one: the block is an
// object's. A type is the image's read-only data, or RAM a load may read (a
// class the heap holds among it); any other word is no type, and is never
// read through.
#ifdef MOY_ON_BOARD
extern int _rodata_start, _rodata_end;

static bool gw_readable(const void *t) {
    return ((uintptr_t)t >= (uintptr_t)&_rodata_start && (uintptr_t)t < (uintptr_t)&_rodata_end)
           || esp_ptr_byte_accessible(t);
}
#else
// Off a board: the executable's own image, or a live block of the heap.
extern char __executable_start[], _end[];
static const mp_state_mem_area_t *gw_find(uintptr_t p, size_t *head);

static bool gw_readable(const void *t) {
    size_t head;
    return ((uintptr_t)t >= (uintptr_t)__executable_start && (uintptr_t)t < (uintptr_t)_end)
           || gw_find((uintptr_t)t, &head) != NULL;
}
#endif

static qstr gw_type(const void *p) {
    const mp_obj_type_t *t = *(const mp_obj_type_t *const *)p;
    if (((uintptr_t)t & 3u) != 0u || !gw_readable(t)) {
        return MP_QSTRnull;
    }
    return t->base.type == &mp_type_type ? (qstr)t->name : MP_QSTRnull;
}

static mp_obj_t gw_name(qstr q) {
    return q == MP_QSTRnull ? mp_const_none : MP_OBJ_NEW_QSTR(q);
}

// The head block holding `p` and its area, or NULL where `p` is not in the
// heap or lies in a free block.
static const mp_state_mem_area_t *gw_find(uintptr_t p, size_t *head) {
    for (const mp_state_mem_area_t *a = &MP_STATE_MEM(area); a != NULL; a = gw_next(a)) {
        if (p >= (uintptr_t)a->gc_pool_start && p < (uintptr_t)a->gc_pool_end) {
            size_t b = (p - (uintptr_t)a->gc_pool_start) / GW_BLOCK;
            while (b > 0u && gw_kind(a, b) == 2u) {
                b--;
            }
            if (gw_kind(a, b) != 1u) {
                return NULL;
            }
            *head = b;
            return a;
        }
    }
    return NULL;
}

typedef struct {
    uintptr_t at;
    uint32_t bytes, below, above, area;
} gw_island_t;

// gc_islands(min_free) -> (((at, bytes, largest free, the block below it,
// the block above it), ...),
// ((area, at, bytes, free below, free above), ...)): each area, and the runs
// of live blocks with at least `min_free` free bytes on both sides, the
// GW_MAX that split the most free bytes.
static mp_obj_t moy_gcwalk_islands(size_t n_args, const mp_obj_t *args) {
    size_t min_free = n_args > 0 ? (size_t)mp_obj_get_int(args[0]) : 4096u;
    gc_collect();
    gw_island_t keep[GW_MAX];
    uint32_t areas[GW_AREAS][5];
    int kept = 0, na = 0;
    uint32_t ai = 0;
    for (const mp_state_mem_area_t *a = &MP_STATE_MEM(area); a != NULL; a = gw_next(a), ai++) {
        size_t n = gw_count(a), b = 0, below = 0, largest = 0, lo = 0, hi = 0;
        while (b < n) {
            size_t s = b;
            if (gw_kind(a, b) == 0u) {
                while (b < n && gw_kind(a, b) == 0u) {
                    b++;
                }
                below = (b - s) * GW_BLOCK;
                if (below > largest) {
                    largest = below;
                    lo = s;
                    hi = b;
                }
                continue;
            }
            while (b < n && gw_kind(a, b) != 0u) {
                b++;
            }
            size_t e = b;
            while (e < n && gw_kind(a, e) == 0u) {
                e++;
            }
            size_t above = (e - b) * GW_BLOCK;
            if (below >= min_free && above >= min_free) {
                gw_island_t it = { (uintptr_t)(a->gc_pool_start + s * GW_BLOCK),
                                   (uint32_t)((b - s) * GW_BLOCK), (uint32_t)below,
                                   (uint32_t)above, ai };
                int at = kept;
                if (kept == GW_MAX) {
                    at = 0;
                    for (int i = 1; i < kept; i++) {
                        if (keep[i].below + keep[i].above < keep[at].below + keep[at].above) {
                            at = i;
                        }
                    }
                    if (keep[at].below + keep[at].above >= it.below + it.above) {
                        at = -1;
                    }
                } else {
                    kept++;
                }
                if (at >= 0) {
                    keep[at] = it;
                }
            }
            below = 0;
        }
        if (na < GW_AREAS) {
            areas[na][0] = (uint32_t)(uintptr_t)a->gc_pool_start;
            areas[na][1] = (uint32_t)(n * GW_BLOCK);
            areas[na][2] = (uint32_t)largest;
            // the blocks either side of the largest free run (0: none)
            size_t h = lo;
            while (h > 0u && gw_kind(a, h - 1u) == 2u) {
                h--;
            }
            areas[na][3] = lo > 0u ? (uint32_t)(uintptr_t)(a->gc_pool_start + (h - 1u) * GW_BLOCK) : 0u;
            areas[na][4] = hi < n ? (uint32_t)(uintptr_t)(a->gc_pool_start + hi * GW_BLOCK) : 0u;
            na++;
        }
    }
    mp_obj_t al = mp_obj_new_tuple(na, NULL);
    for (int i = 0; i < na; i++) {
        mp_obj_t t[5] = { MP_OBJ_NEW_SMALL_INT(areas[i][0] >> 4),
                          mp_obj_new_int_from_uint(areas[i][1]),
                          mp_obj_new_int_from_uint(areas[i][2]),
                          MP_OBJ_NEW_SMALL_INT(areas[i][3] >> 4),
                          MP_OBJ_NEW_SMALL_INT(areas[i][4] >> 4) };
        ((mp_obj_tuple_t *)MP_OBJ_TO_PTR(al))->items[i] = mp_obj_new_tuple(5, t);
    }
    mp_obj_t il = mp_obj_new_tuple(kept, NULL);
    for (int i = 0; i < kept; i++) {
        mp_obj_t t[5] = { mp_obj_new_int_from_uint(keep[i].area),
                          MP_OBJ_NEW_SMALL_INT(keep[i].at >> 4),
                          mp_obj_new_int_from_uint(keep[i].bytes),
                          mp_obj_new_int_from_uint(keep[i].below),
                          mp_obj_new_int_from_uint(keep[i].above) };
        ((mp_obj_tuple_t *)MP_OBJ_TO_PTR(il))->items[i] = mp_obj_new_tuple(5, t);
    }
    mp_obj_t r[2] = { al, il };
    return mp_obj_new_tuple(2, r);
}
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gcwalk_islands_obj, 0, 1, moy_gcwalk_islands);

typedef struct {
    uintptr_t at;
    uint32_t bytes;
    qstr type;
} gw_block_t;

static mp_obj_t gw_blocks(const gw_block_t *k, int n) {
    mp_obj_t l = mp_obj_new_tuple(n, NULL);
    for (int i = 0; i < n; i++) {
        mp_obj_t t[3] = { MP_OBJ_NEW_SMALL_INT(k[i].at >> 4),
                          mp_obj_new_int_from_uint(k[i].bytes), gw_name(k[i].type) };
        ((mp_obj_tuple_t *)MP_OBJ_TO_PTR(l))->items[i] = mp_obj_new_tuple(3, t);
    }
    return l;
}

// gc_objs(at, bytes) -> ((at, bytes, type name or None), ...): the blocks
// that start in [at, at + bytes), the first GW_MAX.
static mp_obj_t moy_gcwalk_objs(mp_obj_t at_in, mp_obj_t bytes_in) {
    uintptr_t lo = (uintptr_t)mp_obj_get_int(at_in) << 4;
    uintptr_t hi = lo + (uintptr_t)mp_obj_get_int(bytes_in);
    gc_collect();
    gw_block_t k[GW_MAX];
    int n = 0;
    size_t head;
    const mp_state_mem_area_t *a = gw_find(lo, &head);
    if (a != NULL) {
        size_t cnt = gw_count(a);
        for (size_t b = head; b < cnt && n < GW_MAX; b++) {
            uintptr_t p = (uintptr_t)(a->gc_pool_start + b * GW_BLOCK);
            if (p >= hi) {
                break;
            }
            if (gw_kind(a, b) == 1u) {
                k[n++] = (gw_block_t){ p, (uint32_t)(gw_len(a, b) * GW_BLOCK), gw_type((void *)p) };
            }
        }
    }
    return gw_blocks(k, n);
}
MP_DEFINE_CONST_FUN_OBJ_2(moy_gcwalk_objs_obj, moy_gcwalk_objs);

// gc_refs(at, most=8) -> ((at, bytes, type name or None), ...): the live
// blocks holding a word that points into the block at `at`, `at` 0 for the
// VM's roots (mp_state_ctx's, as the collector scans them; `bytes` is then
// the root's offset in it); None where `at` is in no live block.
static mp_obj_t moy_gcwalk_refs(size_t n_args, const mp_obj_t *args) {
    uintptr_t p = (uintptr_t)mp_obj_get_int(args[0]) << 4;
    int most = n_args > 1 ? mp_obj_get_int(args[1]) : 8;
    most = most < 1 ? 1 : most > GW_MAX ? GW_MAX : most;
    gc_collect();
    size_t head;
    const mp_state_mem_area_t *ta = gw_find(p, &head);
    if (ta == NULL) {
        return mp_const_none;
    }
    uintptr_t lo = (uintptr_t)(ta->gc_pool_start + head * GW_BLOCK);
    uintptr_t hi = lo + gw_len(ta, head) * GW_BLOCK;
    gw_block_t k[GW_MAX];
    int n = 0;
    void **roots = (void **)((uint8_t *)&mp_state_ctx + offsetof(mp_state_ctx_t, thread.dict_locals));
    void **rend = (void **)((uint8_t *)&mp_state_ctx + offsetof(mp_state_ctx_t, vm.qstr_last_chunk));
    for (void **w = roots; w < rend; w++) {
        if ((uintptr_t)*w >= lo && (uintptr_t)*w < hi) {
            k[n++] = (gw_block_t){ 0u, (uint32_t)((uint8_t *)w - (uint8_t *)&mp_state_ctx), MP_QSTRnull };
            break;
        }
    }
    for (const mp_state_mem_area_t *a = &MP_STATE_MEM(area); a != NULL && n < most; a = gw_next(a)) {
        size_t cnt = gw_count(a);
        for (size_t b = 0; b < cnt && n < most; b++) {
            if (gw_kind(a, b) != 1u) {
                continue;
            }
            size_t len = gw_len(a, b);
            uintptr_t *w = (uintptr_t *)(a->gc_pool_start + b * GW_BLOCK);
            uintptr_t *we = w + len * GW_BLOCK / sizeof(uintptr_t);
            if ((uintptr_t)w != lo) {
                for (; w < we; w++) {
                    if (*w >= lo && *w < hi) {
                        uintptr_t at = (uintptr_t)(a->gc_pool_start + b * GW_BLOCK);
                        k[n++] = (gw_block_t){ at, (uint32_t)(len * GW_BLOCK), gw_type((void *)at) };
                        break;
                    }
                }
            }
            b += len - 1u;
        }
    }
    return gw_blocks(k, n);
}
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_gcwalk_refs_obj, 1, 2, moy_gcwalk_refs);

#ifndef MOY_ON_BOARD
// THE HOST'S OWN BLOCKS. The unix port copies every native code it loads into
// a mapped region and records each in a list on the heap that it never
// shortens (ports/unix/alloc.c, mmap_region_t, whose layout this repeats); a
// board runs a cart's native code in place (moy_code_exec) and makes none.
// The host's reads leave those records out.
#if MICROPY_ENABLE_NATIVE_CODE
typedef struct gw_region {
    void *ptr;
    size_t len;
    struct gw_region *next;
} gw_region_t;

static bool gw_host_own(uintptr_t p) {
    for (const gw_region_t *r = MP_STATE_VM(mmap_region_head); r != NULL; r = r->next) {
        if ((uintptr_t)r == p) {
            return true;
        }
    }
    return false;
}
#else
static bool gw_host_own(uintptr_t p) {
    (void)p;
    return false;
}
#endif

static mp_obj_t gw_at(mp_obj_t o) {
    size_t head;
    if (!mp_obj_is_obj(o) || gw_find((uintptr_t)MP_OBJ_TO_PTR(o), &head) == NULL) {
        return mp_const_none;
    }
    return MP_OBJ_NEW_SMALL_INT((uintptr_t)MP_OBJ_TO_PTR(o) >> 4);
}
static MP_DEFINE_CONST_FUN_OBJ_1(gw_at_obj, gw_at);

static mp_obj_t gw_obj(mp_obj_t at_in) {
    uintptr_t p = (uintptr_t)mp_obj_get_int(at_in) << 4;
    size_t head;
    const mp_state_mem_area_t *a = gw_find(p, &head);
    if (a == NULL || (uintptr_t)(a->gc_pool_start + head * GW_BLOCK) != p
        || gw_type((void *)p) == MP_QSTRnull) {
        return mp_const_none;
    }
    return MP_OBJ_FROM_PTR((void *)p);
}
static MP_DEFINE_CONST_FUN_OBJ_1(gw_obj_obj, gw_obj);

static mp_obj_t gw_census(void) {
    gc_collect();
    size_t blocks = 0, bytes = 0, largest = 0, free_bytes = 0;
    for (const mp_state_mem_area_t *a = &MP_STATE_MEM(area); a != NULL; a = gw_next(a)) {
        size_t n = gw_count(a), b = 0, run = 0;
        while (b < n) {
            if (gw_kind(a, b) != 1u) {
                run++;              // free (a tail is never a walk's start)
                b++;
                continue;
            }
            size_t len = gw_len(a, b);
            b += len;
            if (gw_host_own((uintptr_t)(a->gc_pool_start + (b - len) * GW_BLOCK))) {
                run += len;         // free, as a board has it
                continue;
            }
            free_bytes += run * GW_BLOCK;
            largest = run * GW_BLOCK > largest ? run * GW_BLOCK : largest;
            run = 0;
            blocks++;
            bytes += len * GW_BLOCK;
        }
        free_bytes += run * GW_BLOCK;
        largest = run * GW_BLOCK > largest ? run * GW_BLOCK : largest;
    }
    mp_obj_t t[4] = { mp_obj_new_int_from_uint(blocks), mp_obj_new_int_from_uint(bytes),
                      mp_obj_new_int_from_uint(largest), mp_obj_new_int_from_uint(free_bytes) };
    return mp_obj_new_tuple(4, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(gw_census_obj, gw_census);

#define GW_TYPES 192

static mp_obj_t gw_types(void) {
    gc_collect();
    struct {
        qstr type;
        uint32_t blocks, bytes;
    } k[GW_TYPES];
    int kept = 0;
    for (const mp_state_mem_area_t *a = &MP_STATE_MEM(area); a != NULL; a = gw_next(a)) {
        size_t n = gw_count(a);
        for (size_t b = 0; b < n; b++) {
            if (gw_kind(a, b) != 1u) {
                continue;
            }
            size_t len = gw_len(a, b);
            if (gw_host_own((uintptr_t)(a->gc_pool_start + b * GW_BLOCK))) {
                b += len - 1u;
                continue;
            }
            qstr t = gw_type((void *)(a->gc_pool_start + b * GW_BLOCK));
            int i = 0;
            while (i < kept && k[i].type != t) {
                i++;
            }
            if (i == kept && kept < GW_TYPES) {
                k[kept].type = t;
                k[kept].blocks = 0u;
                k[kept].bytes = 0u;
                kept++;
            }
            if (i < kept) {
                k[i].blocks++;
                k[i].bytes += (uint32_t)(len * GW_BLOCK);
            }
            b += len - 1u;
        }
    }
    mp_obj_t l = mp_obj_new_tuple(kept, NULL);
    for (int i = 0; i < kept; i++) {
        mp_obj_t t[3] = { gw_name(k[i].type), mp_obj_new_int_from_uint(k[i].blocks),
                          mp_obj_new_int_from_uint(k[i].bytes) };
        ((mp_obj_tuple_t *)MP_OBJ_TO_PTR(l))->items[i] = mp_obj_new_tuple(3, t);
    }
    return l;
}
static MP_DEFINE_CONST_FUN_OBJ_0(gw_types_obj, gw_types);

// The snap: one bit a block, set where a live block heads, for each area.
static uint8_t *s_snap[GW_AREAS];
static size_t s_snap_n[GW_AREAS];

static mp_obj_t gw_snap(void) {
    gc_collect();
    uint32_t ai = 0;
    for (const mp_state_mem_area_t *a = &MP_STATE_MEM(area); a != NULL && ai < GW_AREAS;
         a = gw_next(a), ai++) {
        size_t n = gw_count(a);
        moy_kfree(s_snap[ai]);
        s_snap[ai] = moy_kalloc((n + 7u) / 8u, MOY_LIFE_KEPT, MOY_KMEM_ZERO);
        s_snap_n[ai] = s_snap[ai] != NULL ? n : 0u;
        for (size_t b = 0; b < s_snap_n[ai]; b++) {
            if (gw_kind(a, b) == 1u) {
                s_snap[ai][b / 8u] |= (uint8_t)(1u << (b & 7u));
            }
        }
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(gw_snap_obj, gw_snap);

static mp_obj_t gw_born(size_t n_args, const mp_obj_t *args) {
    int most = n_args > 0 ? mp_obj_get_int(args[0]) : GW_MAX;
    most = most < 1 ? 1 : most > GW_MAX ? GW_MAX : most;
    bool only = n_args > 1 && args[1] != mp_const_none;
    qstr want = MP_QSTRnull;
    if (only) {
        size_t len;
        const char *s = mp_obj_str_get_data(args[1], &len);
        want = len == 0u ? MP_QSTRnull : qstr_find_strn(s, len);
        if (len != 0u && want == MP_QSTRnull) {
            only = false;           // no type has that name: nothing is of it
            most = 0;
        }
    }
    gc_collect();
    gw_block_t k[GW_MAX];
    int kept = 0;
    size_t count = 0, bytes = 0;
    uint32_t ai = 0;
    for (const mp_state_mem_area_t *a = &MP_STATE_MEM(area); a != NULL && ai < GW_AREAS;
         a = gw_next(a), ai++) {
        size_t n = gw_count(a);
        for (size_t b = 0; b < n; b++) {
            if (gw_kind(a, b) != 1u) {
                continue;
            }
            size_t len = gw_len(a, b);
            bool was = b < s_snap_n[ai] && (s_snap[ai][b / 8u] & (1u << (b & 7u))) != 0u;
            uintptr_t p = (uintptr_t)(a->gc_pool_start + b * GW_BLOCK);
            gw_block_t it = { p, (uint32_t)(len * GW_BLOCK), MP_QSTRnull };
            if (!was) {
                it.type = gw_type((void *)p);
            }
            if (!was && (!only || it.type == want) && most > 0 && !gw_host_own(p)) {
                count++;
                bytes += it.bytes;
                int at = kept;
                if (kept == most) {
                    at = 0;
                    for (int i = 1; i < kept; i++) {
                        if (k[i].bytes < k[at].bytes) {
                            at = i;
                        }
                    }
                    at = k[at].bytes < it.bytes ? at : -1;
                } else {
                    kept++;
                }
                if (at >= 0) {
                    k[at] = it;
                }
            }
            b += len - 1u;
        }
    }
    for (int i = 1; i < kept; i++) {          // the largest first
        for (int j = i; j > 0 && k[j].bytes > k[j - 1].bytes; j--) {
            gw_block_t t = k[j];
            k[j] = k[j - 1];
            k[j - 1] = t;
        }
    }
    mp_obj_t t[3] = { mp_obj_new_int_from_uint(count), mp_obj_new_int_from_uint(bytes),
                      gw_blocks(k, kept) };
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(gw_born_obj, 0, 2, gw_born);

static const mp_rom_map_elem_t gw_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_gcwalk) },
    { MP_ROM_QSTR(MP_QSTR_islands), MP_ROM_PTR(&moy_gcwalk_islands_obj) },
    { MP_ROM_QSTR(MP_QSTR_objs), MP_ROM_PTR(&moy_gcwalk_objs_obj) },
    { MP_ROM_QSTR(MP_QSTR_refs), MP_ROM_PTR(&moy_gcwalk_refs_obj) },
    { MP_ROM_QSTR(MP_QSTR_at), MP_ROM_PTR(&gw_at_obj) },
    { MP_ROM_QSTR(MP_QSTR_obj), MP_ROM_PTR(&gw_obj_obj) },
    { MP_ROM_QSTR(MP_QSTR_census), MP_ROM_PTR(&gw_census_obj) },
    { MP_ROM_QSTR(MP_QSTR_types), MP_ROM_PTR(&gw_types_obj) },
    { MP_ROM_QSTR(MP_QSTR_snap), MP_ROM_PTR(&gw_snap_obj) },
    { MP_ROM_QSTR(MP_QSTR_born), MP_ROM_PTR(&gw_born_obj) },
};
static MP_DEFINE_CONST_DICT(gw_globals, gw_globals_table);

const mp_obj_module_t moy_gcwalk_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&gw_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_gcwalk, moy_gcwalk_module);
#endif // !MOY_ON_BOARD

#endif // !__EMSCRIPTEN__
