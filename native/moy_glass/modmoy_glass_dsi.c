// moy_glass's binding of the DSI compositor (moy_present_dsi.c):
// DsiCompositor over moy_dsi's scan buffers and the PPA's fences.

#include "modmoy_glass_int.h"

#if MOY_GLASS_PRESENT

// -- present: the DSI compositor (moy_present.h) ------------------------------------
//
// DsiCompositor(dsi, ppa=None): the Waveshare P4's compositor -- the backend
// contract of docs/surface_model_v1.md §4 plus the deferred present -- with the
// frame state machine in C over moy_dsi's scan buffers and the PPA's fences,
// reached through the two modules passed in (the boards' moy_dsi and moy_ppa,
// a test's doubles on the desktop). The canvas's word that this frame's
// composite flies is `_composite_pending`, and a window stamp it defers is
// `_stamp_pending`: the arguments of moy_ppa.blit_async, kicked here, as the
// frame's first op, at the next present. `_strokes_pending` is the moving
// wallpaper's part of the frame, moy_ppa.strokes' arguments, kicked behind it.

mp_obj_t glass_dsi_call0(mp_obj_t mod, qstr verb) {
    return mp_call_function_0(mp_load_attr(mod, verb));
}

static mp_obj_t dsi_fb(glass_dsi_obj_t *c, int n) {
    return mp_obj_subscr(c->fbs, MP_OBJ_NEW_SMALL_INT(n), MP_OBJ_SENTINEL);
}

// The pointer's plane goes on at each show (moy_cursor.h); the show's own
// msync writes it back with the frame.
static void dsi_show(void *ctx, int n) {
    glass_dsi_obj_t *c = ctx;
    if (c->plane.c != NULL) {
        glass_plane_show(&c->plane, n, dsi_fb(c, n), 0);
    }
    mp_call_function_1(mp_load_attr(c->dsi, MP_QSTR_show), MP_OBJ_NEW_SMALL_INT(n));
}

static void dsi_claim(void *ctx, int n) {
    glass_dsi_obj_t *c = ctx;
    if (c->plane.c != NULL) {
        glass_plane_claim(&c->plane, n, dsi_fb(c, n), 0, true);
    }
}

// A shift still flying lands, and what it carried of the plane's stamp is
// scrubbed from it.
static void dsi_fence(glass_dsi_obj_t *c) {
    glass_shift_fence(c->ppa, &c->shift_fly);
    glass_plane_landed(&c->plane);
}

// FOLLOW's word (moy_cursor.h): the scanned buffer while no show waits and
// the next frame paints another.
static bool dsi_front(void *ctx, int *n, int *angle) {
    const moy_dsi_t *d = &((glass_dsi_obj_t *)ctx)->d;
    if (d->nfbs < 2 || d->npend || d->pending >= 0 || d->front == d->back) {
        return false;
    }
    *n = d->front;
    *angle = 0;
    return true;
}

static void dsi_msync(void *ctx) {
    glass_dsi_call0(((glass_dsi_obj_t *)ctx)->dsi, MP_QSTR_flush);
}

// The PPA's method `verb`, called; NULL where this one has none.
static mp_obj_t dsi_ppa_ask(glass_dsi_obj_t *c, qstr verb) {
    mp_obj_t dest[2];
    if (c->ppa == mp_const_none) {
        return MP_OBJ_NULL;
    }
    mp_load_method_maybe(c->ppa, verb, dest);
    return dest[0] == MP_OBJ_NULL ? MP_OBJ_NULL : mp_call_method_n_kw(0, 0, dest);
}

// A buffer's writers are the scaler's and the block copy's (`sync`) and the
// wallpaper's strokes (`table_sync`), which no fence of a frame's own waits for.
static void dsi_ppa_sync(void *ctx) {
    glass_dsi_obj_t *c = ctx;
    if (c->ppa != mp_const_none) {
        glass_dsi_call0(c->ppa, MP_QSTR_sync);
        dsi_ppa_ask(c, MP_QSTR_table_sync);
    }
}

static bool dsi_ppa_done(void *ctx) {
    glass_dsi_obj_t *c = ctx;
    mp_obj_t r = dsi_ppa_ask(c, MP_QSTR_done);
    if (r != MP_OBJ_NULL && !mp_obj_is_true(r)) {
        return false;
    }
    r = dsi_ppa_ask(c, MP_QSTR_table_done);
    return r == MP_OBJ_NULL || mp_obj_is_true(r);
}

static void dsi_snap_wait(void *ctx) {
    glass_dsi_obj_t *c = ctx;
    mp_obj_t dest[2];
    if (c->ppa == mp_const_none) {
        return;
    }
    mp_load_method_maybe(c->ppa, MP_QSTR_snap_wait, dest);
    if (dest[0] != MP_OBJ_NULL) {
        mp_call_method_n_kw(0, 0, dest);
    }
}

uint32_t glass_dsi_ticks(void *ctx) {
    (void)ctx;
    return (uint32_t)mp_hal_ticks_us();
}

static int32_t dsi_refreshes(void *ctx) {
    return (int32_t)mp_obj_get_int(mp_call_function_0(((glass_dsi_obj_t *)ctx)->refreshes));
}

// The kernel's first light (native/moy_kernel/moy_boot.h); none off a board.
#include "moy_boot.h"
#pragma weak moy_boot_lit
#pragma weak moy_boot_play_holds

bool glass_kernel_lit(void) {
    return moy_boot_lit != NULL && moy_boot_lit();
}

static mp_obj_t dsi_make_new(const mp_obj_type_t *type, size_t n_args,
                             size_t n_kw, const mp_obj_t *args) {
    mp_arg_check_num(n_args, n_kw, 1, 2, false);
    mp_obj_t dsi = args[0];
    glass_dsi_obj_t *c = mp_obj_malloc_with_finaliser(glass_dsi_obj_t, type);
    c->shift_fly = false;
    glass_plane_init(&c->plane, dsi_front, c);
    c->dsi = dsi;
    c->ppa = n_args > 1 ? args[1] : mp_const_none;
    c->stamp = mp_const_none;
    c->strokes = mp_const_none;
    // Dark until the first composed frame: a fresh panel scans noise. One the
    // kernel lit with the logo (moy_boot.h) scans the logo and stays lit.
    if (!glass_kernel_lit()) {
        mp_call_function_1(mp_load_attr(dsi, MP_QSTR_backlight), mp_const_false);
    }
    glass_dsi_call0(dsi, MP_QSTR_init);
    c->w = mp_obj_get_int(mp_load_attr(dsi, MP_QSTR_WIDTH));
    c->h = mp_obj_get_int(mp_load_attr(dsi, MP_QSTR_HEIGHT));
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        c->gfx = mp_import_name(MP_QSTR_moy_gfx, mp_const_none, MP_OBJ_NEW_SMALL_INT(0));
        nlr_pop();
    } else {
        c->gfx = mp_const_none;
    }
    mp_obj_t dest[2];
    mp_int_t n = 1;
    mp_load_method_maybe(dsi, MP_QSTR_nfbs, dest);
    if (dest[0] != MP_OBJ_NULL) {
        n = mp_obj_get_int(mp_call_method_n_kw(0, 0, dest));
    }
    if (n < 1 || n > MOY_PRESENT_MAX_FBS) {
        mp_raise_ValueError(MP_ERROR_TEXT("panel framebuffers"));
    }
    c->fbs = mp_obj_new_list(0, NULL);
    mp_obj_t fb = mp_load_attr(dsi, MP_QSTR_fb);
    for (mp_int_t i = 0; i < n; i++) {
        mp_obj_t v = n > 1 ? mp_call_function_1(fb, MP_OBJ_NEW_SMALL_INT(i))
                           : mp_call_function_0(fb);
        mp_obj_list_append(c->fbs, v);
        // Black, but where the boot animation plays in them, which leaves
        // them black when it hands the glass back (moy_boot.h).
        if (c->gfx != mp_const_none && (moy_boot_play_holds == NULL || !moy_boot_play_holds())) {
            mp_obj_t a[3] = { v, MP_OBJ_NEW_SMALL_INT(c->w * c->h), MP_OBJ_NEW_SMALL_INT(0) };
            mp_call_function_n_kw(mp_load_attr(c->gfx, MP_QSTR_fill), 3, 0, a);
        }
    }
    c->ops.show = dsi_show;
    c->ops.msync = dsi_msync;
    c->ops.ppa_sync = dsi_ppa_sync;
    c->ops.ppa_done = dsi_ppa_done;
    c->ops.snap_wait = dsi_snap_wait;
    c->ops.ticks_us = glass_dsi_ticks;
    mp_load_method_maybe(dsi, MP_QSTR_refreshes, dest);
    c->refreshes = dest[0] == MP_OBJ_NULL ? mp_const_none
                 : (dest[1] == MP_OBJ_NULL ? dest[0] : mp_obj_new_bound_meth(dest[0], dest[1]));
    c->ops.refreshes = c->refreshes == mp_const_none ? NULL : dsi_refreshes;
    c->ops.claim = dsi_claim;
    c->ops.ctx = c;
    moy_dsi_init(&c->d, &c->ops, (int)n);
    return MP_OBJ_FROM_PTR(c);
}

static mp_obj_t dsi_back(mp_obj_t self_in) {
    glass_dsi_obj_t *c = MP_OBJ_TO_PTR(self_in);
    return mp_obj_subscr(c->fbs, MP_OBJ_NEW_SMALL_INT(c->d.back), MP_OBJ_SENTINEL);
}
static MP_DEFINE_CONST_FUN_OBJ_1(dsi_back_obj, dsi_back);

static mp_obj_t dsi_size(mp_obj_t self_in) {
    glass_dsi_obj_t *c = MP_OBJ_TO_PTR(self_in);
    mp_obj_t t[2] = { MP_OBJ_NEW_SMALL_INT(c->w), MP_OBJ_NEW_SMALL_INT(c->h) };
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(dsi_size_obj, dsi_size);

static mp_obj_t dsi_gfx(mp_obj_t self_in) {
    return ((glass_dsi_obj_t *)MP_OBJ_TO_PTR(self_in))->gfx;
}
static MP_DEFINE_CONST_FUN_OBJ_1(dsi_gfx_obj, dsi_gfx);

// The wallpaper's strokes, kicked: whether any flies. The CPU lays what the
// engine refuses.
static bool dsi_strokes(glass_dsi_obj_t *c) {
    mp_obj_t st = c->strokes;
    c->strokes = mp_const_none;
    size_t n;
    mp_obj_t *items;
    mp_obj_get_array(st, &n, &items);
    if (c->ppa != mp_const_none
        && mp_obj_is_true(mp_call_function_n_kw(mp_load_attr(c->ppa, MP_QSTR_strokes), n, 0,
                                                items))) {
        return true;
    }
    mp_printf(&mp_plat_print, "Moybyte P4 strokes refused -> CPU\n");
    dsi_ppa_ask(c, MP_QSTR_table_sync);
    if (c->gfx != mp_const_none) {
        mp_call_function_n_kw(mp_load_attr(c->gfx, MP_QSTR_strokes), n, 0, items);
    }
    return false;
}

// flush: show the queued frames whose composites have landed, kick the
// deferred window stamp as the frame's first op -- the 2D-DMA's block copy,
// else the PPA's (a refused kick draws it on the CPU instead -- worst case one
// stale frame) -- then the engine's present.
static mp_obj_t dsi_flush(mp_obj_t self_in) {
    glass_dsi_obj_t *c = MP_OBJ_TO_PTR(self_in);
    bool kicked = false;
    dsi_fence(c);
    moy_dsi_show_landed(&c->d);
    if (c->stamp != mp_const_none) {
        mp_obj_t st = c->stamp;
        c->stamp = mp_const_none;
        size_t n;
        mp_obj_t *items;
        mp_obj_get_array(st, &n, &items);
        nlr_buf_t nlr;
        if (nlr_push(&nlr) == 0) {
            // (dst, dw, dh, x, y, src, sw, sh[, bx, by, bw, bh]): the layer at
            // (x, y), or its block that lies on the glass, landing where it sits.
            mp_obj_t a[13];
            for (size_t i = 0; i < 8 && i < n; i++) {
                a[i] = items[i];
            }
            a[8] = MP_OBJ_NEW_SMALL_INT(1);
            size_t na = 9;
            if (n >= 12) {
                a[3] = mp_obj_new_int(mp_obj_get_int(items[3]) + mp_obj_get_int(items[8]));
                a[4] = mp_obj_new_int(mp_obj_get_int(items[4]) + mp_obj_get_int(items[9]));
                for (size_t i = 0; i < 4; i++) {
                    a[9 + i] = items[8 + i];
                }
                na = 13;
            }
            int b[6] = { (int)mp_obj_get_int(a[3]), (int)mp_obj_get_int(a[4]), 0, 0,
                         (int)mp_obj_get_int(a[6]), (int)mp_obj_get_int(a[7]) };
            for (size_t i = 2; na == 13 && i < 6; i++) {
                b[i] = (int)mp_obj_get_int(a[7 + i]);
            }
            if (!glass_fbcpy(c->ppa, a[0], mp_obj_get_int(a[1]), mp_obj_get_int(a[2]), a[5],
                             mp_obj_get_int(a[6]), mp_obj_get_int(a[7]), b, true)) {
                mp_call_function_n_kw(mp_load_attr(c->ppa, MP_QSTR_blit_async), na, 0, a);
            }
            nlr_pop();
            kicked = true;
        } else {
            mp_printf(&mp_plat_print, "Moybyte P4 stamp kick failed -> CPU\n");
            if (c->gfx != mp_const_none && n >= 8) {
                mp_obj_t a[9];
                for (size_t i = 0; i < 8; i++) {
                    a[i] = items[i];
                }
                a[8] = MP_OBJ_NEW_SMALL_INT(-1);
                if (nlr_push(&nlr) == 0) {
                    mp_call_function_n_kw(mp_load_attr(c->gfx, MP_QSTR_blit565), 9, 0, a);
                    nlr_pop();
                }
            }
        }
    }
    if (c->strokes != mp_const_none) {
        kicked |= dsi_strokes(c);
    }
    moy_dsi_present(&c->d, kicked);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(dsi_flush_obj, dsi_flush);

static mp_obj_t dsi_present_pending(mp_obj_t self_in) {
    moy_dsi_present_pending(&((glass_dsi_obj_t *)MP_OBJ_TO_PTR(self_in))->d);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(dsi_present_pending_obj, dsi_present_pending);

// show_landed: the queued frames whose composites have landed shown now, from
// inside a frame's draw (the loop's `landed` stage does it before the draw).
static mp_obj_t dsi_show_landed(mp_obj_t self_in) {
    moy_dsi_show_landed(&((glass_dsi_obj_t *)MP_OBJ_TO_PTR(self_in))->d);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(dsi_show_landed_obj, dsi_show_landed);

static mp_obj_t dsi_sync(mp_obj_t self_in) {
    glass_dsi_obj_t *c = MP_OBJ_TO_PTR(self_in);
    dsi_fence(c);
    moy_dsi_fence(&c->d);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(dsi_sync_obj, dsi_sync);

// A compiled cart's frame snapshot has landed.
static mp_obj_t dsi_snap_fence(mp_obj_t self_in) {
    glass_dsi_call0(((glass_dsi_obj_t *)MP_OBJ_TO_PTR(self_in))->ppa, MP_QSTR_snap_wait);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(dsi_snap_fence_obj, dsi_snap_fence);

// Nothing still writes or reads a compiled cart's frame copy.
static mp_obj_t dsi_frame_fence(mp_obj_t self_in) {
    glass_dsi_obj_t *c = MP_OBJ_TO_PTR(self_in);
    dsi_fence(c);
    glass_dsi_call0(c->ppa, MP_QSTR_snap_wait);
    glass_dsi_call0(c->ppa, MP_QSTR_sync);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(dsi_frame_fence_obj, dsi_frame_fence);

// copy_last(x, y, w, h) -> True once that rect of the buffer the last frame
// drew into is in the one this frame draws into (moy_dsi_last has fenced
// what still writes it). Whole rows go through moy_ppa.copy, the AXI GDMA,
// which moves them about twice as fast as the CPU on glass; any other rect,
// or a span the engine refuses, is a row memcpy. With one buffer the last
// frame's is the drawn-into one: True, nothing copied. False when there is
// none to copy from yet.
// A rect (r[0..3], clipped here to W x H) of `src` into `dst`, two W x H
// RGB565 pictures: whole rows through ppa.copy where it takes them, else a
// row memcpy. False: the rect is empty.
bool glass_copy(mp_obj_t ppa, mp_obj_t dst, mp_obj_t src, mp_int_t W, mp_int_t H,
                mp_int_t *r) {
    if (r[0] < 0) {
        r[2] += r[0];
        r[0] = 0;
    }
    if (r[1] < 0) {
        r[3] += r[1];
        r[1] = 0;
    }
    if (r[0] + r[2] > W) {
        r[2] = W - r[0];
    }
    if (r[1] + r[3] > H) {
        r[3] = H - r[1];
    }
    if (r[2] <= 0 || r[3] <= 0) {
        return false;
    }
    if (r[0] == 0 && r[2] == W && ppa != mp_const_none) {
        mp_obj_t m[6];
        mp_load_method_maybe(ppa, MP_QSTR_copy, m);
        if (m[0] != MP_OBJ_NULL) {
            m[2] = dst;
            m[3] = src;
            m[4] = mp_obj_new_int(r[1] * W * 2);
            m[5] = mp_obj_new_int(r[3] * W * 2);
            if (mp_obj_is_true(mp_call_method_n_kw(4, 0, m))) {
                return true;
            }
        }
    }
    mp_buffer_info_t db, sb;
    mp_get_buffer_raise(dst, &db, MP_BUFFER_WRITE);
    mp_get_buffer_raise(src, &sb, MP_BUFFER_READ);
    size_t need = (size_t)W * (size_t)H * 2u;
    if (db.len < need || sb.len < need) {
        mp_raise_ValueError(MP_ERROR_TEXT("copy_last buffers"));
    }
    moy_present_copy_rect(db.buf, sb.buf, (int)(W * 2), (int)r[0], (int)r[1], (int)r[2],
                          (int)r[3]);
    return true;
}

static mp_obj_t dsi_copy_last(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    glass_dsi_obj_t *c = MP_OBJ_TO_PTR(a[0]);
    mp_int_t r[4] = { mp_obj_get_int(a[1]), mp_obj_get_int(a[2]),
                      mp_obj_get_int(a[3]), mp_obj_get_int(a[4]) };
    glass_plane_lock();
    dsi_fence(c);
    int l = moy_dsi_last(&c->d);
    if (l >= 0 && l != c->d.back
            && glass_copy(c->ppa, dsi_fb(c, c->d.back), dsi_fb(c, l), c->w, c->h, r)) {
        int b[6] = { (int)r[0], (int)r[1], (int)r[0], (int)r[1], (int)r[2], (int)r[3] };
        glass_plane_scrub(&c->plane, l, dsi_fb(c, c->d.back), (int)c->w, b);
    }
    glass_plane_unlock();
    return mp_obj_new_bool(l >= 0);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(dsi_copy_last_obj, 5, 5, dsi_copy_last);

// shift_last / copy_last_into / shift_fence (above the banded compositor);
// what each carries of the plane's stamp is scrubbed, a flying shift's at its
// fence.

static mp_obj_t dsi_shift_last(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    glass_dsi_obj_t *c = MP_OBJ_TO_PTR(a[0]);
    glass_plane_lock();
    dsi_fence(c);
    int l = moy_dsi_last(&c->d);
    int b[6];
    if (l >= 0 && glass_shift(c->ppa, dsi_fb(c, c->d.back), dsi_fb(c, l), c->w, c->h, a + 1,
                              &c->shift_fly, b)) {
        if (c->shift_fly) {
            glass_plane_defer(&c->plane, l, dsi_fb(c, c->d.back), (int)c->w, b);
        } else {
            glass_plane_scrub(&c->plane, l, dsi_fb(c, c->d.back), (int)c->w, b);
        }
    }
    glass_plane_unlock();
    return mp_obj_new_bool(l >= 0);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(dsi_shift_last_obj, 7, 7, dsi_shift_last);

static mp_obj_t dsi_shift_fence(mp_obj_t self_in) {
    glass_dsi_obj_t *c = MP_OBJ_TO_PTR(self_in);
    dsi_fence(c);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(dsi_shift_fence_obj, dsi_shift_fence);

static mp_obj_t dsi_copy_last_into(size_t n_args, const mp_obj_t *a) {
    glass_dsi_obj_t *c = MP_OBJ_TO_PTR(a[0]);
    glass_plane_lock();
    dsi_fence(c);
    int l = moy_dsi_last(&c->d);
    int b[6];
    if (l >= 0 && glass_copy_into(c->ppa, dsi_fb(c, l), c->w, c->h, n_args - 1, a + 1, b)) {
        glass_plane_scrub(&c->plane, l, a[1], (int)mp_obj_get_int(a[2]), b);
    }
    glass_plane_unlock();
    return mp_obj_new_bool(l >= 0);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(dsi_copy_last_into_obj, 7, 9, dsi_copy_last_into);

mp_obj_t glass_ppa_timeouts(mp_obj_t ppa) {
    if (ppa == mp_const_none) {
        return MP_OBJ_NEW_SMALL_INT(0);
    }
    nlr_buf_t nlr;
    mp_obj_t t = MP_OBJ_NEW_SMALL_INT(0);
    if (nlr_push(&nlr) == 0) {
        t = mp_obj_subscr(glass_dsi_call0(ppa, MP_QSTR_stats), MP_OBJ_NEW_SMALL_INT(2),
                          MP_OBJ_SENTINEL);
        nlr_pop();
    }
    return t;
}

// OVERLAP_FIELDS, cumulative since boot: (deferred, obsolete, fences,
// fence_us, game_n, game_us, ppa timeouts).
mp_obj_t glass_dsi_overlap_stats(mp_obj_t self_in) {
    glass_dsi_obj_t *c = MP_OBJ_TO_PTR(self_in);
    moy_dsi_t *d = &c->d;
    mp_obj_t t[7] = {
        mp_obj_new_int_from_uint(d->deferred), mp_obj_new_int_from_uint(d->obsolete),
        mp_obj_new_int_from_uint(d->fences), mp_obj_new_int_from_uint(d->fence_us),
        mp_obj_new_int_from_uint(d->game_n), mp_obj_new_int_from_uint(d->game_us),
        glass_ppa_timeouts(c->ppa),
    };
    return mp_obj_new_tuple(7, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(dsi_overlap_stats_obj, glass_dsi_overlap_stats);

static mp_obj_t dsi_underruns(mp_obj_t self_in) {
    glass_dsi_obj_t *c = MP_OBJ_TO_PTR(self_in);
    nlr_buf_t nlr;
    mp_obj_t r = mp_const_none;
    if (nlr_push(&nlr) == 0) {
        r = glass_dsi_call0(c->dsi, MP_QSTR_underruns);
        nlr_pop();
    }
    return r;
}
static MP_DEFINE_CONST_FUN_OBJ_1(dsi_underruns_obj, dsi_underruns);

static mp_obj_t dsi_set_backlight(size_t n_args, const mp_obj_t *a) {
    glass_dsi_obj_t *c = MP_OBJ_TO_PTR(a[0]);
    mp_call_function_1(mp_load_attr(c->dsi, MP_QSTR_backlight),
                       mp_obj_new_bool(n_args < 2 || mp_obj_is_true(a[1])));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(dsi_set_backlight_obj, 1, 2, dsi_set_backlight);

static void dsi_attr(mp_obj_t self_in, qstr attr, mp_obj_t *dest) {
    glass_dsi_obj_t *c = MP_OBJ_TO_PTR(self_in);
    if (dest[0] == MP_OBJ_SENTINEL) {           // a store
        if (attr == MP_QSTR__composite_pending) {
            c->d.composite_pending = mp_obj_is_true(dest[1]);
            dest[0] = MP_OBJ_NULL;
        } else if (attr == MP_QSTR__stamp_pending) {
            c->stamp = dest[1];
            dest[0] = MP_OBJ_NULL;
        } else if (attr == MP_QSTR__strokes_pending) {
            c->strokes = dest[1];
            dest[0] = MP_OBJ_NULL;
        }
        return;
    }
    if (dest[0] != MP_OBJ_NULL) {
        return;
    }
    switch (attr) {
        case MP_QSTR__composite_pending:
            dest[0] = mp_obj_new_bool(c->d.composite_pending);
            return;
        case MP_QSTR__stamp_pending:
            dest[0] = c->stamp;
            return;
        case MP_QSTR__strokes_pending:
            dest[0] = c->strokes;
            return;
        case MP_QSTR__fbs:
            dest[0] = c->fbs;
            return;
        case MP_QSTR__w:
            dest[0] = MP_OBJ_NEW_SMALL_INT(c->w);
            return;
        case MP_QSTR__h:
            dest[0] = MP_OBJ_NEW_SMALL_INT(c->h);
            return;
        case MP_QSTR__back:
            dest[0] = MP_OBJ_NEW_SMALL_INT(c->d.back);
            return;
        case MP_QSTR__last:
            dest[0] = c->d.last < 0 ? mp_const_none : MP_OBJ_NEW_SMALL_INT(c->d.last);
            return;
        case MP_QSTR__pending:
            dest[0] = c->d.pending < 0 ? mp_const_none : MP_OBJ_NEW_SMALL_INT(c->d.pending);
            return;
        case MP_QSTR__pend3: {
            mp_obj_t l = mp_obj_new_list(0, NULL);
            for (int i = 0; i < c->d.npend; i++) {
                mp_obj_t t[2] = { MP_OBJ_NEW_SMALL_INT(c->d.pend[i]),
                                  MP_OBJ_NEW_QSTR(c->d.kind[i] ? MP_QSTR_stamp
                                                               : MP_QSTR_game) };
                mp_obj_list_append(l, mp_obj_new_tuple(2, t));
            }
            dest[0] = l;
            return;
        }
        case MP_QSTR__busy3: {
            mp_obj_t l = mp_obj_new_list(0, NULL);
            for (int i = 0; i < c->d.nbusy; i++) {
                mp_obj_list_append(l, MP_OBJ_NEW_SMALL_INT(c->d.busy[i]));
            }
            dest[0] = l;
            return;
        }
        default:
            dest[1] = MP_OBJ_SENTINEL;
            return;
    }
}

// cursor_on(pointer) / cursor_sprite(...) / cursor_state(): the pointer's
// plane (modmoy_glass_cursor.c).
static mp_obj_t dsi_cursor_on(mp_obj_t self_in, mp_obj_t ptr) {
    glass_dsi_obj_t *c = MP_OBJ_TO_PTR(self_in);
    return glass_plane_on(&c->plane, ptr, (int)c->w, (int)c->h);
}
static MP_DEFINE_CONST_FUN_OBJ_2(dsi_cursor_on_obj, dsi_cursor_on);

// __del__: the plane's block goes with the compositor (a VM's sweep at a soft
// reset finalises it).
static mp_obj_t dsi_release(mp_obj_t self_in) {
    glass_plane_free(&((glass_dsi_obj_t *)MP_OBJ_TO_PTR(self_in))->plane);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(dsi_release_obj, dsi_release);

static mp_obj_t dsi_cursor_sprite(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    return glass_plane_sprite(&((glass_dsi_obj_t *)MP_OBJ_TO_PTR(a[0]))->plane, a + 1);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(dsi_cursor_sprite_obj, 9, 9, dsi_cursor_sprite);

static mp_obj_t dsi_cursor_state(mp_obj_t self_in) {
    glass_dsi_obj_t *c = MP_OBJ_TO_PTR(self_in);
    return glass_plane_state(&c->plane, c->d.front);
}
static MP_DEFINE_CONST_FUN_OBJ_1(dsi_cursor_state_obj, dsi_cursor_state);

// cursor_follow(): one of the plane's follower's looks (moy_cursor.h).
static mp_obj_t dsi_cursor_follow(mp_obj_t self_in) {
    (void)self_in;
    return glass_plane_follow_once();
}
static MP_DEFINE_CONST_FUN_OBJ_1(dsi_cursor_follow_obj, dsi_cursor_follow);

// The loop's tick: the scanned buffer stamped again where the pointer moved
// since its show, while no show waits. A shift the frame left flying lands
// first (its copy reads the scanned buffer's stamp).
void glass_dsi_cursor_tick(glass_dsi_obj_t *c) {
    int n, angle;
    if (c->plane.c == NULL) {
        return;
    }
    glass_plane_lock();
    if (dsi_front(c, &n, &angle)) {
        dsi_fence(c);
        glass_plane_tick(&c->plane);
    }
    glass_plane_unlock();
}

static const mp_rom_map_elem_t dsi_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&dsi_release_obj) },
    { MP_ROM_QSTR(MP_QSTR_cursor_on), MP_ROM_PTR(&dsi_cursor_on_obj) },
    { MP_ROM_QSTR(MP_QSTR_cursor_sprite), MP_ROM_PTR(&dsi_cursor_sprite_obj) },
    { MP_ROM_QSTR(MP_QSTR_cursor_follow), MP_ROM_PTR(&dsi_cursor_follow_obj) },
    { MP_ROM_QSTR(MP_QSTR_cursor_state), MP_ROM_PTR(&dsi_cursor_state_obj) },
    { MP_ROM_QSTR(MP_QSTR_size), MP_ROM_PTR(&dsi_size_obj) },
    { MP_ROM_QSTR(MP_QSTR_framebuffer), MP_ROM_PTR(&dsi_back_obj) },
    { MP_ROM_QSTR(MP_QSTR_back_buffer), MP_ROM_PTR(&dsi_back_obj) },
    { MP_ROM_QSTR(MP_QSTR_gfx), MP_ROM_PTR(&dsi_gfx_obj) },
    { MP_ROM_QSTR(MP_QSTR_flush), MP_ROM_PTR(&dsi_flush_obj) },
    { MP_ROM_QSTR(MP_QSTR_present_pending), MP_ROM_PTR(&dsi_present_pending_obj) },
    { MP_ROM_QSTR(MP_QSTR_show_landed), MP_ROM_PTR(&dsi_show_landed_obj) },
    { MP_ROM_QSTR(MP_QSTR_sync), MP_ROM_PTR(&dsi_sync_obj) },
    { MP_ROM_QSTR(MP_QSTR_copy_last), MP_ROM_PTR(&dsi_copy_last_obj) },
    { MP_ROM_QSTR(MP_QSTR_shift_last), MP_ROM_PTR(&dsi_shift_last_obj) },
    { MP_ROM_QSTR(MP_QSTR_shift_fence), MP_ROM_PTR(&dsi_shift_fence_obj) },
    { MP_ROM_QSTR(MP_QSTR_copy_last_into), MP_ROM_PTR(&dsi_copy_last_into_obj) },
    { MP_ROM_QSTR(MP_QSTR_snap_fence), MP_ROM_PTR(&dsi_snap_fence_obj) },
    { MP_ROM_QSTR(MP_QSTR_frame_fence), MP_ROM_PTR(&dsi_frame_fence_obj) },
    { MP_ROM_QSTR(MP_QSTR_overlap_stats), MP_ROM_PTR(&dsi_overlap_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_underruns), MP_ROM_PTR(&dsi_underruns_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_backlight), MP_ROM_PTR(&dsi_set_backlight_obj) },
};
static MP_DEFINE_CONST_DICT(dsi_locals, dsi_locals_table);

MP_DEFINE_CONST_OBJ_TYPE(
    glass_dsi_type, MP_QSTR_DsiCompositor, MP_TYPE_FLAG_NONE,
    make_new, dsi_make_new,
    attr, dsi_attr,
    locals_dict, &dsi_locals
    );

#endif // MOY_GLASS_PRESENT
