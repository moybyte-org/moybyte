// The pointer's compositor plane (moy_cursor.h) inside the DSI and rotated
// compositors' bindings: the console binds its Pointer and hands the sprite;
// the bindings stamp at each show, put the stamp back where a buffer is
// claimed for painting, scrub what a copy carries, and the kernel's loop
// stamps the scanned buffer again when the pointer moved between shows.

#include "modmoy_glass_int.h"

#if MOY_GLASS_PRESENT

#include "moy_kmem.h"

#if __has_include("moy_input.h")
#include "moy_input.h"
#else
bool moy_input_pointer_at(mp_obj_t o, int32_t *x, int32_t *y, bool *shown);
#endif
#pragma weak moy_input_pointer_at

#ifdef MOY_ON_BOARD
#include "esp_cache.h"

static void plane_sync(uint16_t *fb, size_t lo, size_t hi) {
    esp_cache_msync(fb + lo, (hi - lo) * 2u,
                    ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_INVALIDATE
                    | ESP_CACHE_MSYNC_FLAG_UNALIGNED);
}
#endif

static uint16_t *px_in(mp_obj_t buf, size_t *n, mp_uint_t how) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(buf, &b, how);
    if (n != NULL) {
        *n = b.len / 2u;
    }
    return (uint16_t *)b.buf;
}

static uint16_t *px_of(mp_obj_t buf, size_t *n) {
    return px_in(buf, n, MP_BUFFER_RW);
}

// Where the bound pointer is and whether it shows: false with none bound.
static bool where(glass_plane_t *p, int *x, int *y, bool *show) {
    int32_t px, py;
    if (p->c == NULL || p->ptr == MP_OBJ_NULL || moy_input_pointer_at == NULL
            || !moy_input_pointer_at(p->ptr, &px, &py, show)) {
        return false;
    }
    *x = (int)px;
    *y = (int)py;
    return true;
}

void glass_plane_init(glass_plane_t *p) {
    p->c = NULL;
    p->ptr = MP_OBJ_NULL;
    p->scrub_slot = -1;
    p->carry_to = -1;
    p->ncarry = 0;
    p->stamps = p->moves = p->ticks = 0;
}

// The compositor's finaliser: the plane's block is off the VM's heap and
// outlives a soft reset, so the object that made it gives it back.
void glass_plane_free(glass_plane_t *p) {
    p->ptr = MP_OBJ_NULL;
    moy_kfree(p->c);
    p->c = NULL;
}

void glass_plane_show(glass_plane_t *p, int n, mp_obj_t fb, int angle) {
    if (p->c == NULL) {
        return;
    }
    uint16_t *px = px_of(fb, NULL);
    if (p->carry_to == n) {
        moy_cursor_scrub_carried(p->c, p->carry_from, px, angle,
                                 p->ncarry > GLASS_PLANE_CARRY ? NULL : p->carry,
                                 p->ncarry);
        p->carry_to = -1;
        p->ncarry = 0;
    }
    int x = 0, y = 0;
    bool show = false;
    where(p, &x, &y, &show);
    moy_cursor_stamp(p->c, n, px, angle, x, y, show && p->ptr != MP_OBJ_NULL);
    p->stamps++;
}

void glass_plane_claim(glass_plane_t *p, int n, mp_obj_t fb, int angle) {
    if (p->c != NULL && n >= 0 && n < MOY_CURSOR_SLOTS && p->c->slot[n].w > 0) {
        moy_cursor_put_back(p->c, n, px_of(fb, NULL), angle);
    }
}

void glass_plane_tick(glass_plane_t *p, int n, mp_obj_t fb, int angle) {
    if (p->c == NULL || p->scrub_slot >= 0 || p->carry_to >= 0) {
        return;
    }
    p->ticks++;
    int x = 0, y = 0;
    bool show = false;
    if (!where(p, &x, &y, &show)) {
        show = false;
    }
    if (moy_cursor_stale(p->c, n, x, y, show)) {
        moy_cursor_stamp(p->c, n, px_of(fb, NULL), angle, x, y, show);
        p->moves++;
    }
}

void glass_plane_scrub(glass_plane_t *p, int n, mp_obj_t dst, int stride, const int *b) {
    if (p->c == NULL || n < 0 || stride <= 0) {
        return;
    }
    size_t len;
    uint16_t *px = px_of(dst, &len);
    moy_cursor_scrub(p->c, n, px, stride, (int)(len / (size_t)stride), b);
}

void glass_plane_defer(glass_plane_t *p, int n, mp_obj_t dst, int stride, const int *b) {
    if (p->c == NULL) {
        return;
    }
    p->scrub_slot = (int8_t)n;
    p->scrub_dst = dst;
    p->scrub_stride = stride;
    memcpy(p->scrub_b, b, sizeof(p->scrub_b));
}

void glass_plane_landed(glass_plane_t *p) {
    if (p->scrub_slot >= 0) {
        int n = p->scrub_slot;
        p->scrub_slot = -1;
        glass_plane_scrub(p, n, p->scrub_dst, p->scrub_stride, p->scrub_b);
        p->scrub_dst = MP_OBJ_NULL;
    }
}

void glass_plane_carry(glass_plane_t *p, int dst, int src, int x, int y, int w, int h) {
    if (p->c == NULL) {
        return;
    }
    if (p->carry_to != dst || p->carry_from != src) {
        p->carry_to = (int8_t)dst;
        p->carry_from = (int8_t)src;
        p->ncarry = 0;
    }
    if (p->ncarry < GLASS_PLANE_CARRY) {
        int16_t *r = p->carry + 4 * p->ncarry;
        r[0] = (int16_t)x;
        r[1] = (int16_t)y;
        r[2] = (int16_t)w;
        r[3] = (int16_t)h;
    }
    if (p->ncarry <= GLASS_PLANE_CARRY) {
        p->ncarry++;                    // one past: the whole box is scrubbed
    }
}

// -- the console's verbs, the same on both compositors ------------------------

// cursor_on(pointer, w, h): the plane follows `pointer` (a moy_input Pointer)
// over a w x h desk; None turns it off, every stamp then put back at its
// buffer's next show or by the loop's tick.
mp_obj_t glass_plane_on(glass_plane_t *p, mp_obj_t ptr, int w, int h) {
    if (ptr == mp_const_none) {
        p->ptr = MP_OBJ_NULL;
        if (p->c != NULL) {
            p->c->on = false;
        }
        return mp_const_false;
    }
    int32_t x, y;
    bool shown;
    if (moy_input_pointer_at == NULL || !moy_input_pointer_at(ptr, &x, &y, &shown)) {
        mp_raise_TypeError(MP_ERROR_TEXT("cursor_on: a Pointer"));
    }
    if (p->c == NULL) {
        p->c = moy_kalloc(sizeof(moy_cursor_t), MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
        if (p->c == NULL) {
            mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT("cursor plane"));
        }
        moy_cursor_init(p->c, w, h);
        #ifdef MOY_ON_BOARD
        p->c->sync = plane_sync;
        #endif
    }
    p->ptr = ptr;
    p->c->on = true;
    return mp_const_true;
}

// cursor_sprite(over0, over1, stride, w, h, hx, hy, swapped): the pointer's
// picture, drawn over black and over white (moy_cursor_sprite).
mp_obj_t glass_plane_sprite(glass_plane_t *p, const mp_obj_t *a) {
    if (p->c == NULL) {
        return mp_const_false;
    }
    size_t n0, n1;
    const uint16_t *o0 = px_in(a[0], &n0, MP_BUFFER_READ), *o1 = px_in(a[1], &n1, MP_BUFFER_READ);
    mp_int_t stride = mp_obj_get_int(a[2]), w = mp_obj_get_int(a[3]), h = mp_obj_get_int(a[4]);
    if (stride < w || w < 0 || h < 0 || (size_t)(stride * h) > n0 || (size_t)(stride * h) > n1) {
        mp_raise_ValueError(MP_ERROR_TEXT("cursor_sprite"));
    }
    moy_cursor_sprite(p->c, o0, o1, (int)stride, (int)w, (int)h, (int)mp_obj_get_int(a[5]),
                      (int)mp_obj_get_int(a[6]), mp_obj_is_true(a[7]));
    return mp_const_true;
}

// cursor_state() -> (bound, shown, x, y, stamps, moves, ticks): the scanned
// buffer's stamp and the plane's counts (shows, stamps the loop moved, the
// loop's looks), for the checks.
mp_obj_t glass_plane_state(glass_plane_t *p, int n) {
    bool shown = false;
    int x = 0, y = 0;
    if (p->c != NULL && n >= 0 && n < MOY_CURSOR_SLOTS) {
        const moy_cursor_slot_t *s = &p->c->slot[n];
        shown = s->shown && s->w > 0;
        x = s->px;
        y = s->py;
    }
    mp_obj_t t[7] = { mp_obj_new_bool(p->ptr != MP_OBJ_NULL), mp_obj_new_bool(shown),
                      MP_OBJ_NEW_SMALL_INT(x), MP_OBJ_NEW_SMALL_INT(y),
                      mp_obj_new_int_from_uint(p->stamps), mp_obj_new_int_from_uint(p->moves),
                      mp_obj_new_int_from_uint(p->ticks) };
    return mp_obj_new_tuple(7, t);
}

#endif // MOY_GLASS_PRESENT
