// The pointer's compositor plane (moy_cursor.h) inside the DSI and rotated
// compositors' bindings: the console binds its Pointer and hands the sprite;
// the bindings stamp at each show, put the stamp back where a buffer is
// claimed for painting, scrub what a copy carries, and the plane's follower
// (FOLLOW: a task woken by the mice's motion on a board, the kernel's loop
// everywhere) stamps the scanned buffer again when the pointer moved between
// shows.

#include "modmoy_glass_int.h"

#if MOY_GLASS_PRESENT

#include "moy_kmem.h"

#if __has_include("moy_input.h")
#include "moy_input.h"
#else
void moy_input_watch_motion(void (*moved)(void));
bool moy_input_pointer_at(mp_obj_t o, int32_t *x, int32_t *y, bool *shown);
bool moy_input_pointer_ahead(mp_obj_t o, int32_t *x, int32_t *y, bool *shown);
#endif
// The touch pad's stick on top of a game (native/moy_input's moy_tpad.h).
#if __has_include("moy_tpad.h")
#include "moy_tpad.h"
#else
bool moy_tpad_ring(moy_ring_t *o);
#endif
#pragma weak moy_tpad_ring
#pragma weak moy_input_watch_motion
#pragma weak moy_input_pointer_at
#pragma weak moy_input_pointer_ahead

#ifdef MOY_ON_BOARD
#include "esp_cache.h"
#include "moy_tasks.h"

static void plane_sync(uint16_t *fb, size_t lo, size_t hi) {
    esp_cache_msync(fb + lo, (hi - lo) * 2u,
                    ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_INVALIDATE
                    | ESP_CACHE_MSYNC_FLAG_UNALIGNED);
}
#endif

// THE PLANE'S LOCK, and the plane FOLLOW stamps: the last one a console bound
// a pointer to, until its compositor is swept.
static moy_mutex_t s_mu = MOY_RMUTEX_INIT;
static glass_plane_t *s_follow;

void glass_plane_lock(void) {
    moy_mutex_lock(&s_mu);
}

void glass_plane_unlock(void) {
    moy_mutex_unlock(&s_mu);
}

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

// Where the bound pointer will be at the next frame and whether it shows
// (moy_input_pointer_ahead): (0, 0) and hidden with none bound; false while
// the loop's pointer stage is moving it.
static bool where(glass_plane_t *p, int *x, int *y, bool *show) {
    int32_t px = 0, py = 0;
    *show = false;
    if (p->ptr != MP_OBJ_NULL && moy_input_pointer_ahead != NULL
            && !moy_input_pointer_ahead(p->ptr, &px, &py, show)) {
        return false;
    }
    *x = (int)px;
    *y = (int)py;
    *show = *show && p->ptr != MP_OBJ_NULL;
    return true;
}

void glass_plane_init(glass_plane_t *p, bool (*front)(void *ctx, int *n, int *angle),
                      void *ctx) {
    memset(p, 0, sizeof(*p));
    p->ptr = MP_OBJ_NULL;
    p->scrub_slot = -1;
    p->scrub_dst = MP_OBJ_NULL;
    p->carry_to = -1;
    p->front = front;
    p->ctx = ctx;
}

// The compositor's finaliser: the plane's block is off the VM's heap and
// outlives a soft reset, so the object that made it gives it back, and FOLLOW
// lets the plane go first.
void glass_plane_free(glass_plane_t *p) {
    glass_plane_lock();
    if (s_follow == p) {
        s_follow = NULL;
    }
    p->ptr = MP_OBJ_NULL;
    moy_kfree(p->c);
    p->c = NULL;
    glass_plane_unlock();
}

static void slot_buf(glass_plane_t *p, int n, uint16_t *px) {
    if (n >= 0 && n < MOY_CURSOR_SLOTS) {
        p->px[n] = px;
    }
}

void glass_plane_show(glass_plane_t *p, int n, mp_obj_t fb, int angle) {
    if (p->c == NULL) {
        return;
    }
    glass_plane_lock();
    uint16_t *px = px_of(fb, NULL);
    slot_buf(p, n, px);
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
    p->c->ring_on = moy_tpad_ring != NULL && moy_tpad_ring(&p->c->ring);
    moy_cursor_stamp(p->c, n, px, angle, x, y, show);
    p->stamps++;
    glass_plane_unlock();
}

// `game`: what is painted into it next has the full-screen game in it, whole:
// where the touch pad's outlines stand on one, its pixels under them are the
// paint's.
void glass_plane_claim(glass_plane_t *p, int n, mp_obj_t fb, int angle, bool game) {
    if (p->c != NULL && n >= 0 && n < MOY_CURSOR_SLOTS
            && (p->c->slot[n].w > 0 || p->c->slot[n].nring > 0)) {
        glass_plane_lock();
        uint16_t *px = px_of(fb, NULL);
        slot_buf(p, n, px);
        moy_ring_t g;
        if (game && moy_tpad_ring != NULL && moy_tpad_ring(&g)) {
            memcpy(p->c->whole, g.game, sizeof(p->c->whole));
        }
        moy_cursor_put_back(p->c, n, px, angle);
        memset(p->c->whole, 0, sizeof(p->c->whole));
        glass_plane_unlock();
    }
}

// FOLLOW's one look, under the lock: the scanned buffer stamped again where
// the pointer moved since its stamp. MOY_FOLLOW_BUSY while the loop's pointer
// stage is moving the pointer.
enum { MOY_FOLLOW_SAME, MOY_FOLLOW_MOVED, MOY_FOLLOW_BUSY };

static int follow(glass_plane_t *p) {
    int n, angle;
    if (p->c == NULL || p->scrub_slot >= 0 || p->carry_to >= 0 || p->front == NULL
            || !p->front(p->ctx, &n, &angle) || n < 0 || n >= MOY_CURSOR_SLOTS
            || p->px[n] == NULL) {
        return MOY_FOLLOW_SAME;
    }
    int x, y;
    bool show;
    if (!where(p, &x, &y, &show)) {
        return MOY_FOLLOW_BUSY;
    }
    if (!moy_cursor_stale(p->c, n, x, y, show)) {
        return MOY_FOLLOW_SAME;
    }
    moy_cursor_stamp(p->c, n, p->px[n], angle, x, y, show);
    return MOY_FOLLOW_MOVED;
}

void glass_plane_tick(glass_plane_t *p) {
    if (p->c == NULL) {
        return;
    }
    glass_plane_lock();
    p->ticks++;
    if (follow(p) == MOY_FOLLOW_MOVED) {
        p->moves++;
    }
    glass_plane_unlock();
}

// The follower's look from outside the VM's frame: nothing while the VM holds
// the lock (it shows, claims or copies), to look again.
static int follow_now(void) {
    if (!moy_mutex_trylock(&s_mu)) {
        return MOY_FOLLOW_BUSY;
    }
    int r = MOY_FOLLOW_SAME;
    glass_plane_t *p = s_follow;
    if (p != NULL) {
        r = follow(p);
        if (r == MOY_FOLLOW_MOVED) {
            p->follows++;
        }
    }
    moy_mutex_unlock(&s_mu);
    return r;
}

// cursor_follow() -> True (stamped), False (nothing moved) or None (the
// plane was busy): one of the follower's looks, as its task takes it.
mp_obj_t glass_plane_follow_once(void) {
    int r = follow_now();
    return r == MOY_FOLLOW_BUSY ? mp_const_none : mp_obj_new_bool(r == MOY_FOLLOW_MOVED);
}

#ifdef MOY_ON_BOARD
// portYIELD_FROM_ISR expands this IDF trace hook, whose empty default sits
// past where a usermod's include order reaches on the S3s (moy_lora.c and
// moy_flush.h carry the same default).
#ifndef traceISR_EXIT_TO_SCHEDULER
#define traceISR_EXIT_TO_SCHEDULER()
#endif
// THE FOLLOWER's task: woken by a mouse's motion, it looks; a busy plane is
// looked at again a tick later, and after a stamp it rests until the panel
// has had time to scan it (MOY_CURSOR_FOLLOW_MS), the motion meanwhile
// gathered into the next look.
static TaskHandle_t s_task;

static void follow_wake(void) {
    TaskHandle_t t = __atomic_load_n(&s_task, __ATOMIC_ACQUIRE);
    if (t == NULL) {
        return;
    }
    if (xPortInIsrContext()) {
        BaseType_t woke = pdFALSE;
        vTaskNotifyGiveFromISR(t, &woke);
        portYIELD_FROM_ISR(woke);
    } else {
        xTaskNotifyGive(t);
    }
}

static void follow_task(void *arg) {
    (void)arg;
    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        int r;
        while ((r = follow_now()) == MOY_FOLLOW_BUSY) {
            vTaskDelay(1);
        }
        if (r == MOY_FOLLOW_MOVED) {
            vTaskDelay(pdMS_TO_TICKS(MOY_CURSOR_FOLLOW_MS));
        }
    }
}

static void follow_start(void) {
    if (s_task != NULL || moy_input_watch_motion == NULL) {
        return;
    }
    TaskHandle_t t;
    if (moy_task_spawn(MOY_TASK_CURSOR, follow_task, NULL, &t)) {
        __atomic_store_n(&s_task, t, __ATOMIC_RELEASE);
        moy_input_watch_motion(follow_wake);
    }
}
#else
static void follow_start(void) {
}
#endif

void glass_plane_scrub(glass_plane_t *p, int n, mp_obj_t dst, int stride, const int *b) {
    if (p->c == NULL || n < 0 || stride <= 0) {
        return;
    }
    size_t len;
    uint16_t *px = px_of(dst, &len);
    glass_plane_lock();
    moy_cursor_scrub(p->c, n, px, stride, (int)(len / (size_t)stride), b);
    glass_plane_unlock();
}

void glass_plane_defer(glass_plane_t *p, int n, mp_obj_t dst, int stride, const int *b) {
    if (p->c == NULL) {
        return;
    }
    glass_plane_lock();
    p->scrub_slot = (int8_t)n;
    p->scrub_dst = dst;
    p->scrub_stride = stride;
    memcpy(p->scrub_b, b, sizeof(p->scrub_b));
    glass_plane_unlock();
}

void glass_plane_landed(glass_plane_t *p) {
    if (p->scrub_slot >= 0) {
        glass_plane_lock();
        int n = p->scrub_slot;
        glass_plane_scrub(p, n, p->scrub_dst, p->scrub_stride, p->scrub_b);
        p->scrub_slot = -1;
        p->scrub_dst = MP_OBJ_NULL;
        glass_plane_unlock();
    }
}

void glass_plane_carry(glass_plane_t *p, int dst, int src, int x, int y, int w, int h) {
    if (p->c == NULL) {
        return;
    }
    glass_plane_lock();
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
    glass_plane_unlock();
}

// -- the console's verbs, the same on both compositors ------------------------

// cursor_on(pointer, w, h): the plane follows `pointer` (a moy_input Pointer)
// over a w x h desk; None turns it off, every stamp then put back at its
// buffer's next show or by the loop's tick.
mp_obj_t glass_plane_on(glass_plane_t *p, mp_obj_t ptr, int w, int h) {
    if (ptr == mp_const_none) {
        glass_plane_lock();
        p->ptr = MP_OBJ_NULL;
        if (p->c != NULL) {
            p->c->on = false;
        }
        glass_plane_unlock();
        return mp_const_false;
    }
    int32_t x, y;
    bool shown;
    if (moy_input_pointer_at == NULL || !moy_input_pointer_at(ptr, &x, &y, &shown)) {
        mp_raise_TypeError(MP_ERROR_TEXT("cursor_on: a Pointer"));
    }
    if (p->c == NULL) {
        moy_cursor_t *c = moy_kalloc(sizeof(moy_cursor_t), MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
        if (c == NULL) {
            mp_raise_msg(&mp_type_MemoryError, MP_ERROR_TEXT("cursor plane"));
        }
        moy_cursor_init(c, w, h);
        #ifdef MOY_ON_BOARD
        c->sync = plane_sync;
        #endif
        p->c = c;
    }
    glass_plane_lock();
    p->ptr = ptr;
    p->c->on = true;
    s_follow = p;
    glass_plane_unlock();
    follow_start();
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
    int hx = (int)mp_obj_get_int(a[5]), hy = (int)mp_obj_get_int(a[6]);
    bool swap = mp_obj_is_true(a[7]);
    glass_plane_lock();
    moy_cursor_sprite(p->c, o0, o1, (int)stride, (int)w, (int)h, hx, hy, swap);
    glass_plane_unlock();
    return mp_const_true;
}

// cursor_state() -> (bound, shown, x, y, stamps, moves, ticks, follows): the
// scanned buffer's stamp and the plane's counts (shows, stamps the loop
// moved, the loop's looks, stamps the follower moved), for the checks.
mp_obj_t glass_plane_state(glass_plane_t *p, int n) {
    bool shown = false;
    int x = 0, y = 0;
    glass_plane_lock();
    if (p->c != NULL && n >= 0 && n < MOY_CURSOR_SLOTS) {
        const moy_cursor_slot_t *s = &p->c->slot[n];
        shown = s->shown && s->w > 0;
        x = s->px;
        y = s->py;
    }
    glass_plane_unlock();
    mp_obj_t t[8] = { mp_obj_new_bool(p->ptr != MP_OBJ_NULL), mp_obj_new_bool(shown),
                      MP_OBJ_NEW_SMALL_INT(x), MP_OBJ_NEW_SMALL_INT(y),
                      mp_obj_new_int_from_uint(p->stamps), mp_obj_new_int_from_uint(p->moves),
                      mp_obj_new_int_from_uint(p->ticks), mp_obj_new_int_from_uint(p->follows) };
    return mp_obj_new_tuple(8, t);
}

#endif // MOY_GLASS_PRESENT
