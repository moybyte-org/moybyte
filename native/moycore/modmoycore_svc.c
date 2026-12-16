// modmoycore_svc.c -- the `moycore` module's service rows (modmoycore_svc.h).
//
// A whole moycore's table (modmoycore.c) holds these rows beside the cart
// runtime's. A services-only build (board.toml's `part = "services"` on its
// moycore take) compiles this file without modmoycore.c, and
// modmoycore_services.c's table of these rows alone is then `moycore`: a board
// that runs apps' services and no cart (the C3 Zero, owner 2026-12-07, #320)
// carries no raster, PICO-8 machine or cart runtime for code that never runs.

#include <string.h>

#include "py/runtime.h"
#include "py/mperrno.h"

#include "moycore_svc.h"
#include "modmoycore_svc.h"

#if defined(__has_include)
#if __has_include("moy_app_run.h")
#include "moy_app_run.h"            // an app's run (native/moy_app)
#define MOYCORE_SVC_APP 1
#endif
#endif

#if __has_include("moy_code.h")
#include "moy_code.h"
#else
typedef struct moy_code_uses {
    uint32_t at[16];
    uint8_t n;
} moy_code_uses_t;
bool moy_code_chunk(uint32_t at, const uint8_t **p, size_t *n, moy_code_uses_t *u);
int moy_code_image(uint32_t at, const uint32_t *after, int nafter, const void **img,
                   moy_code_uses_t *u);
void moy_code_uses_end(moy_code_uses_t *u);
#endif
#pragma weak moy_code_chunk
#pragma weak moy_code_image
#pragma weak moy_code_uses_end

// The extents the scripts of the service being started lie in, kept for it
// (moycore_svc_code_next): its end gives them back.
static moy_code_uses_t s_code;

// s_code given back: the start it was kept for failed.
static void code_drop(void)
{
    if (s_code.n != 0u && moy_code_uses_end != NULL) {
        moy_code_uses_end(&s_code);
    }
    s_code.n = 0;
}

// One script as svc_start takes it: its text, or an installed Lua extent's
// offset, resolved to its chunk where it lies and its image where it has one
// (moycore_svc.h's `fixed` and `rom`).
static void svc_chunk(moycore_svc_chunk_t *c, mp_obj_t src)
{
    c->fixed = mp_obj_is_int(src);
    c->rom = NULL;
    if (!c->fixed) {
        c->src = mp_obj_str_get_data(src, &c->n);
        return;
    }
    const uint8_t *p;
    if (moy_code_chunk == NULL
        || !moy_code_chunk((uint32_t)mp_obj_get_int(src), &p, &c->n, &s_code)) {
        code_drop();
        mp_raise_ValueError(MP_ERROR_TEXT("moycore: no installed chunk there"));
    }
    c->src = (const char *)p;
    const void *img;
    if (moy_code_image != NULL
        && moy_code_image((uint32_t)mp_obj_get_int(src), NULL, 0, &img, &s_code) == 0) {
        c->rom = img;                       // MOY_CODE_IMAGE_OK
    }
}

const struct moy_app_run *moycore_app_run(mp_obj_t o)
{
    if (o == mp_const_none) return NULL;
#if MOYCORE_SVC_APP
    mp_buffer_info_t bi;
    mp_get_buffer_raise(o, &bi, MP_BUFFER_READ);
    if (bi.len != sizeof(moy_app_run_t))
        mp_raise_ValueError(MP_ERROR_TEXT("moycore: not an app run"));
    return (const struct moy_app_run *)bi.buf;
#else
    return NULL;
#endif
}

// -- the Lua tier's services (moycore_svc.h) ---------------------------------
//   svc_start(pid, name, src[, env[, app[, start_ms]]]) -> h   svc_stop(h)   svc_reap(h)
//                                 (src: its one script, or its scripts as
//                                  (text, chunkname) pairs in load order,
//                                  a None chunkname the service's own; an
//                                  int in place of a text is an installed
//                                  Lua extent's offset, its chunk loaded
//                                  where it lies, ValueError for any other;
//                                  app: its app's run, moy_app's `run()`)
//   svc_info(h) -> (state, exit, heap, cpu_us, strikes, why, wakes, mail, need), None when stale
//   svc_tasks() -> bool   svc_step() -> ms to the next deadline   svc_reset()
//   svc_budget() -> (budget, held)   the board's budget for every service's
//                                 state (None where it sets none) and the
//                                 bytes they hold now (moycore_svc.h, THE BUDGET)
//   svc_room() -> (free, floor, cost, first) | None   THE FLOOR: the internal
//                                 heap's free bytes, the floor, a service's
//                                 COST and FIRST; None where the board sets
//                                 no floor (moycore_svc.h)

static void svc_check(int rc)
{
    static const int err[] = { 0, MP_EBADF, MP_ENOSPC, MP_ENOMEM, MP_EINVAL };
    if (rc != MOYCORE_SVC_OK) {
        mp_raise_OSError(rc > 0 && rc < (int)(sizeof(err) / sizeof(err[0])) ? err[rc] : MP_EIO);
    }
}

static mp_obj_t mod_svc_start(size_t n_args, const mp_obj_t *args)
{
    moycore_svc_chunk_t one;
    moycore_svc_chunk_t *chunks = &one;
    size_t count = 1;
    code_drop();
    if (mp_obj_is_str(args[2])) {
        svc_chunk(&one, args[2]);
        one.name = NULL;
    } else {
        mp_obj_t *items;
        mp_obj_get_array(args[2], &count, &items);
        chunks = m_new(moycore_svc_chunk_t, count);
        for (size_t i = 0; i < count; i++) {
            mp_obj_t *pair;
            mp_obj_get_array_fixed_n(items[i], 2, &pair);
            svc_chunk(&chunks[i], pair[0]);
            chunks[i].name = pair[1] != mp_const_none ? mp_obj_str_get_str(pair[1]) : NULL;
        }
    }
    const char *env = NULL;
    size_t envn = 0;
    if (n_args > 3 && args[3] != mp_const_none) {
        env = mp_obj_str_get_data(args[3], &envn);
    }
    const struct moy_app_run *app = n_args > 4 ? moycore_app_run(args[4]) : NULL;
    uint32_t start_ms = n_args > 5 ? (uint32_t)mp_obj_get_int(args[5]) : 0u;
    uint32_t h;
    moycore_svc_code_next(&s_code);
    s_code.n = 0;
    int rc = moycore_svc_start((uint32_t)mp_obj_get_int(args[0]), mp_obj_str_get_str(args[1]),
                               chunks, count, env, envn, app, start_ms, &h);
    moycore_svc_code_drop();            // a start that failed: they go back
    if (chunks != &one) {
        m_del(moycore_svc_chunk_t, chunks, count);
    }
    svc_check(rc);
    return mp_obj_new_int_from_uint(h);
}
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(modmoycore_svc_start_obj, 3, 6, mod_svc_start);

static mp_obj_t mod_svc_stop(mp_obj_t h)
{
    svc_check(moycore_svc_stop((uint32_t)mp_obj_get_int(h)));
    return mp_const_none;
}
MP_DEFINE_CONST_FUN_OBJ_1(modmoycore_svc_stop_obj, mod_svc_stop);

static mp_obj_t mod_svc_info(mp_obj_t h)
{
    moycore_svc_info_t i;
    if (moycore_svc_info((uint32_t)mp_obj_get_int(h), &i) != MOYCORE_SVC_OK) {
        return mp_const_none;
    }
    mp_obj_t t[9] = {
        MP_OBJ_NEW_SMALL_INT(i.state), mp_obj_new_int(i.exit), mp_obj_new_int_from_uint(i.heap),
        mp_obj_new_int_from_uint(i.cpu_us), MP_OBJ_NEW_SMALL_INT(i.strikes),
        mp_obj_new_str(i.why, strlen(i.why)), MP_OBJ_NEW_SMALL_INT(i.wakes),
        MP_OBJ_NEW_SMALL_INT(i.mail), mp_obj_new_int_from_uint(i.need),
    };
    return mp_obj_new_tuple(9, t);
}
MP_DEFINE_CONST_FUN_OBJ_1(modmoycore_svc_info_obj, mod_svc_info);

static mp_obj_t mod_svc_reap(mp_obj_t h)
{
    svc_check(moycore_svc_reap((uint32_t)mp_obj_get_int(h)));
    return mp_const_none;
}
MP_DEFINE_CONST_FUN_OBJ_1(modmoycore_svc_reap_obj, mod_svc_reap);

static mp_obj_t mod_svc_tasks(void)
{
    return mp_obj_new_bool(moycore_svc_tasks());
}
MP_DEFINE_CONST_FUN_OBJ_0(modmoycore_svc_tasks_obj, mod_svc_tasks);

static mp_obj_t mod_svc_step(void)
{
    return mp_obj_new_int_from_uint(moycore_svc_step());
}
MP_DEFINE_CONST_FUN_OBJ_0(modmoycore_svc_step_obj, mod_svc_step);

static mp_obj_t mod_svc_reset(void)
{
    moycore_svc_reset();
    return mp_const_none;
}
MP_DEFINE_CONST_FUN_OBJ_0(modmoycore_svc_reset_obj, mod_svc_reset);

static mp_obj_t mod_svc_budget(void)
{
    uint32_t held;
    uint32_t budget = moycore_svc_budget(&held);
    mp_obj_t t[2] = {
        budget ? mp_obj_new_int_from_uint(budget) : mp_const_none,
        mp_obj_new_int_from_uint(held),
    };
    return mp_obj_new_tuple(2, t);
}
MP_DEFINE_CONST_FUN_OBJ_0(modmoycore_svc_budget_obj, mod_svc_budget);

static mp_obj_t mod_svc_room(void)
{
    uint32_t v[4];
    if (!moycore_svc_room(&v[0], &v[1], &v[2], &v[3])) {
        return mp_const_none;
    }
    mp_obj_t t[4];
    for (int i = 0; i < 4; i++) {
        t[i] = mp_obj_new_int_from_uint(v[i]);
    }
    return mp_obj_new_tuple(4, t);
}
MP_DEFINE_CONST_FUN_OBJ_0(modmoycore_svc_room_obj, mod_svc_room);
