// moy_boot's MicroPython binding, for a tier with no kernel of its own (the
// browser's console, and the desktop's MicroPython that tests it): the boot
// animation (moy_boot_anim.h) and its chime (moy_chime.h), which a board's
// kernel plays itself (moy_boot.h's THE BOOT ANIMATION) and this tier's
// start plays through them (firmware/web_runner/web_boot.py).
//
//   frame(buf, w, h, swap, t_ms, pal)  the animation at t_ms into `buf`, a
//                      w x h unturned RGB565 frame (high byte first where
//                      `swap`), its last picture the splash in `pal` (the
//                      console's splash_pal bytes); the draws that failed
//   chime(rate)        the chime started in the mix's background stream
//                      (moy_aud.h), at the output's `rate`, its first frame in
//                      the next render: False where the mix has none
//   chime_over()       whether it has played out; it is let go then
//   DURATION, CHIME, STILL   the timeline's ends, ms (moy_boot_anim.h)

#include <string.h>

#include "py/runtime.h"

#include "moy_boot_anim.h"
#include "moy_chime.h"

#if __has_include("moy_aud.h")
#include "moy_aud.h"
#define BOOT_AUD 1
#else
#define BOOT_AUD 0
#endif

static mp_obj_t mod_frame(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    mp_buffer_info_t b;
    mp_get_buffer_raise(a[0], &b, MP_BUFFER_WRITE);
    int w = mp_obj_get_int(a[1]), h = mp_obj_get_int(a[2]);
    if (w <= 0 || h <= 0 || b.len < (size_t)w * (size_t)h * 2u) {
        mp_raise_ValueError(MP_ERROR_TEXT("frame size"));
    }
    moy_rgeom_t g;
    memset(&g, 0, sizeof g);
    g.w = g.fb_w = w;
    g.h = g.fb_h = h;
    g.swap = mp_obj_is_true(a[3]);
    mp_buffer_info_t p;
    mp_get_buffer_raise(a[5], &p, MP_BUFFER_READ);
    if (p.len != MOY_SPLASH_PAL * sizeof(uint16_t)) {
        mp_raise_ValueError(MP_ERROR_TEXT("splash palette"));
    }
    uint16_t pal[MOY_SPLASH_PAL];
    memcpy(pal, p.buf, sizeof pal);
    return MP_OBJ_NEW_SMALL_INT(moy_boot_anim_frame((uint16_t *)b.buf, &g, pal,
                                                    (uint32_t)mp_obj_get_int(a[4])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_frame_obj, 6, 6, mod_frame);

#if BOOT_AUD
static moy_chime_t s_chime;
static volatile bool s_over;

static void chime_mix(int16_t *out, int n, int console, int duck) {
    (void)duck;
    if (!moy_chime_mix(&s_chime, out, n, moy_aud_out_channels(), console)) {
        s_over = true;
    }
}
#endif

static mp_obj_t mod_chime(mp_obj_t rate) {
    #if BOOT_AUD
    moy_chime_start(&s_chime, mp_obj_get_int(rate));
    s_over = false;
    moy_aud_bg(chime_mix);
    return mp_const_true;
    #else
    (void)rate;
    return mp_const_false;
    #endif
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_chime_obj, mod_chime);

static mp_obj_t mod_chime_over(void) {
    #if BOOT_AUD
    if (s_over) {
        moy_aud_bg_end(chime_mix);
    }
    return mp_obj_new_bool(s_over);
    #else
    return mp_const_true;
    #endif
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_chime_over_obj, mod_chime_over);

static const mp_rom_map_elem_t moy_boot_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_boot) },
    { MP_ROM_QSTR(MP_QSTR_frame), MP_ROM_PTR(&mod_frame_obj) },
    { MP_ROM_QSTR(MP_QSTR_chime), MP_ROM_PTR(&mod_chime_obj) },
    { MP_ROM_QSTR(MP_QSTR_chime_over), MP_ROM_PTR(&mod_chime_over_obj) },
    { MP_ROM_QSTR(MP_QSTR_DURATION), MP_ROM_INT(MOY_BOOT_ANIM_DURATION_MS) },
    { MP_ROM_QSTR(MP_QSTR_CHIME), MP_ROM_INT(MOY_BOOT_ANIM_CHIME_MS) },
    { MP_ROM_QSTR(MP_QSTR_STILL), MP_ROM_INT(MOY_BOOT_ANIM_STILL_MS) },
};
static MP_DEFINE_CONST_DICT(moy_boot_globals, moy_boot_globals_table);

const mp_obj_module_t moy_boot_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&moy_boot_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_boot, moy_boot_module);
