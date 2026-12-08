// moy_dsi: the ESP32-P4 MIPI-DSI panel module -- the P4 silicon tier
// (native/p4), parameterized by the PANEL the board's mpconfigboard.cmake
// names. Born as the Waveshare 7B's EK79007 backend (#58); the Guition
// JC8012P4A1C's JD9365 became its second panel on 2026-09-06, which is when
// the panel facts moved behind the #if ladder below and the module moved out
// of the Waveshare's tree.
//
// DPI mode on either panel: the DSI peripheral continuously scans out a PSRAM
// framebuffer -- there is no per-frame flush transfer (the T-Deck's ~28ms
// tx_color ceiling does not exist here). Python draws into the framebuffer
// returned by fb() and calls flush()/show() so the DPI DMA sees the CPU's
// cached writes.

#include "py/runtime.h"
#include "py/objarray.h"

#include "esp_ldo_regulator.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_mipi_dsi.h"
#include "esp_cache.h"
#include "esp_attr.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"
#include "driver/gpio.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "moy_light_ledc.h"

// ---------------------------------------------------------------------------
// The panel: everything a board's glass decides, and nothing else. A board
// names ONE of these in mpconfigboard.cmake (list(APPEND MICROPY_DEF_BOARD
// MOY_DSI_PANEL_xxx=1)); the rest of this file is the silicon's.
// ---------------------------------------------------------------------------
#if defined(MOY_DSI_PANEL_EK79007)
// Waveshare ESP32-P4-WIFI6-Touch-LCD-7B: EK79007, 7" 1024x600 landscape,
// 2-lane DSI @ 900Mbps (the vendored component's own bus config), LCD reset
// GPIO33, DSI PHY on LDO channel 3 @ 2.5V. Panel mounted 180 degrees --
// handled on the TOUCH side (the board profile's touch flip_x and flip_y), never here.
#include "esp_lcd_ek79007.h"
#define MOY_DSI_H_RES        1024
#define MOY_DSI_V_RES        600
// The reset line is the board's (the Elecrow P4's is GPIO41), named in
// mpconfigboard.cmake; the 7B's is the default.
#ifndef MOY_DSI_LCD_RST_GPIO
#define MOY_DSI_LCD_RST_GPIO 33
#endif
#define MOY_DSI_MIRROR_XY    0
#define MOY_DSI_PANEL_QSTR   MP_QSTR_ek79007
typedef ek79007_vendor_config_t moy_dsi_vendor_config_t;
#define MOY_DSI_BUS_CONFIG()      EK79007_PANEL_BUS_DSI_2CH_CONFIG()
#define MOY_DSI_DBI_CONFIG()      EK79007_PANEL_IO_DBI_CONFIG()
#define MOY_DSI_DPI_CONFIG(fmt)   EK79007_1024_600_PANEL_60HZ_CONFIG(fmt)
// A board whose glass has its own blanking names MOY_DSI_HSYNC_PW /
// MOY_DSI_VSYNC_PW and MOY_DSI_DPI_MHZ in mpconfigboard.cmake; these are the
// 7B's, 60 MHz: a 69.7 Hz refresh over the 1354x636 timing. The vendor's 52 MHz is
// no whole divisor of the 240 MHz PLL: ESP-IDF v5.5.6 clocks it at 48 MHz and
// stretches the line timing back to 52's 60.4 Hz, where the drag's two-refresh
// frame is 33 ms, not 28.7.
#ifndef MOY_DSI_DPI_MHZ
#define MOY_DSI_DPI_MHZ           60
#endif
#define moy_dsi_new_panel         esp_lcd_new_panel_ek79007
#elif defined(MOY_DSI_PANEL_JD9365)
// Guition JC8012P4A1C: JD9365, 10.1" 800x1280 PORTRAIT-native glass, 2-lane
// DSI @ 1500Mbps + DPI 60MHz (the factory demo's numbers, verbatim), LCD
// reset GPIO27, DSI PHY on LDO channel 3 @ 2.5V. The factory demo mirrors
// both axes after init (MADCTL GS|SS) -- a 180-degree image, which is the
// orientation its LVGL demo ran in and what MOY_DSI_MIRROR_XY reproduces.
// Board README carries the portrait-vs-landscape decision; this file only
// knows the glass is 800 wide.
#include "esp_lcd_jd9365.h"
#define MOY_DSI_H_RES        800
#define MOY_DSI_V_RES        1280
#define MOY_DSI_LCD_RST_GPIO 27
#ifndef MOY_DSI_MIRROR_XY
#define MOY_DSI_MIRROR_XY    1
#endif
#define MOY_DSI_PANEL_QSTR   MP_QSTR_jd9365
typedef jd9365_vendor_config_t moy_dsi_vendor_config_t;
#define MOY_DSI_BUS_CONFIG()      JD9365_PANEL_BUS_DSI_2CH_CONFIG()
#define MOY_DSI_DBI_CONFIG()      JD9365_PANEL_IO_DBI_CONFIG()
#define MOY_DSI_DPI_CONFIG(fmt)   JD9365_800_1280_PANEL_60HZ_DPI_CONFIG(fmt)
#define MOY_DSI_DPI_MHZ           60
#define moy_dsi_new_panel         esp_lcd_new_panel_jd9365
#else
#error "moy_dsi: the board must name its panel in mpconfigboard.cmake (MICROPY_DEF_BOARD MOY_DSI_PANEL_EK79007=1 or MOY_DSI_PANEL_JD9365=1)"
#endif

#if !defined(MOY_DSI_BL_GPIO) || !defined(MOY_DSI_BL_ACTIVE_LOW)
#error "moy_dsi: the board names its backlight in mpconfigboard.cmake (MOY_DSI_BL_GPIO, MOY_DSI_BL_ACTIVE_LOW)"
#endif

#define MOY_DSI_FB_BYTES     (MOY_DSI_H_RES * MOY_DSI_V_RES * 2) // RGB565
#define MOY_DSI_PHY_LDO_CHAN 3    // MIPI DSI PHY power rail (both boards)
#define MOY_DSI_PHY_LDO_MV   2500
#define MOY_DSI_NUM_FBS      3    // TRIPLE-BUFFER (#58 render overlap), see below

static esp_ldo_channel_handle_t s_phy_ldo;
#ifdef MOY_DSI_IO_LDO_MV
static esp_ldo_channel_handle_t s_io_ldo;
#endif
static esp_lcd_dsi_bus_handle_t s_bus;
static esp_lcd_panel_io_handle_t s_io;
static esp_lcd_panel_handle_t s_panel;
static void *s_fb;          // fb 0 (kept for the single-buffer flush() compat path)
static void *s_fbs[MOY_DSI_NUM_FBS]; // TRIPLE-BUFFER (#58 render overlap): the DPI
                            // panel owns 3 framebuffers -- scan / DMA-pending /
                            // paint -- so a deferred async composite never blocks
static int s_nfbs;          // the next paint; show(n) switches scan-out zero-copy
                            // (draw_bitmap with an internal fb pointer), so a full
                            // redraw never races the scan (the "everything visibly
                            // refreshes" tearing).
static volatile uint32_t s_underruns;
// Panel refreshes: the DPI driver's "refresh done" event, raised from the
// DW-GDMA transfer-done ISR that also restarts the frame -- so a count that
// moved is the proof a scan-out switch (show) has TAKEN EFFECT, and the buffer
// it left is off glass. The rotated compositor picks its paint target by it.
static volatile uint32_t s_refreshes;

// A task asleep until the next refresh (moy_dsi_kshow), woken by it.
static TaskHandle_t volatile s_show_waiter;

IRAM_ATTR static bool moy_dsi_on_refresh_done(esp_lcd_panel_handle_t panel,
                                              esp_lcd_dpi_panel_event_data_t *edata,
                                              void *user_ctx) {
    (void)panel; (void)edata; (void)user_ctx;
    s_refreshes++;
    TaskHandle_t t = s_show_waiter;
    if (t == NULL) {
        return false;
    }
    BaseType_t woken = pdFALSE;
    vTaskNotifyGiveFromISR(t, &woken);
    return woken == pdTRUE;
}

// Strong implementation of ESP-IDF's P4-build weak diagnostic hook
// (patches/p4_esp_lcd_dsi_underrun_hook.patch). ISR-safe: one internal-RAM
// counter increment, with all Python/serial work deferred.
IRAM_ATTR void moy_dsi_note_underrun(void) {
    s_underruns++;
}

static void moy_dsi_check(esp_err_t err, const char *what) {
    if (err != ESP_OK) {
        mp_raise_msg_varg(&mp_type_OSError, MP_ERROR_TEXT("moy_dsi %s: err 0x%x"), what, (unsigned)err);
    }
}

// ---- the kernel's entry points (native/moy_kernel: the recovery floor) ------
// The bodies the binding calls too. None raises or needs the VM: the floor
// draws on a boot no VM has run in. `what` names the step that failed.

#define MOY_DSI_TRY(call, name) do { esp_err_t e_ = (call); if (e_ != ESP_OK) { *what = (name); return e_; } } while (0)

static esp_err_t moy_dsi_bringup(const char **what) {
    if (s_panel != NULL) {
        return ESP_OK;
    }

    s_underruns = 0;
    s_refreshes = 0;

    esp_ldo_channel_config_t ldo_cfg = {
        .chan_id = MOY_DSI_PHY_LDO_CHAN,
        .voltage_mv = MOY_DSI_PHY_LDO_MV,
    };
    MOY_DSI_TRY(esp_ldo_acquire_channel(&ldo_cfg, &s_phy_ldo), "phy ldo");
#ifdef MOY_DSI_IO_LDO_MV
    // A board whose GPIO pad domain and I2C pull-ups ride LDO channel 4 (the
    // Elecrow P4) names its voltage in mpconfigboard.cmake; the panel comes up
    // first on every boot, so the bus is powered before anything probes it.
    esp_ldo_channel_config_t io_cfg = {
        .chan_id = 4,
        .voltage_mv = MOY_DSI_IO_LDO_MV,
    };
    MOY_DSI_TRY(esp_ldo_acquire_channel(&io_cfg, &s_io_ldo), "io ldo");
#endif

    esp_lcd_dsi_bus_config_t bus_cfg = MOY_DSI_BUS_CONFIG();
    MOY_DSI_TRY(esp_lcd_new_dsi_bus(&bus_cfg, &s_bus), "dsi bus");

    esp_lcd_dbi_io_config_t dbi_cfg = MOY_DSI_DBI_CONFIG();
    MOY_DSI_TRY(esp_lcd_new_panel_io_dbi(s_bus, &dbi_cfg, &s_io), "dbi io");

    esp_lcd_dpi_panel_config_t dpi_cfg = MOY_DSI_DPI_CONFIG(LCD_COLOR_PIXEL_FORMAT_RGB565);
    // The scan-out clock is the panel's, set here as a whole divisor of the
    // 240 MHz PLL so the driver's divider has nothing to round.
    dpi_cfg.dpi_clk_src = MIPI_DSI_DPI_CLK_SRC_PLL_F240M;
    dpi_cfg.dpi_clock_freq_mhz = MOY_DSI_DPI_MHZ;
    _Static_assert(240 % MOY_DSI_DPI_MHZ == 0, "the DPI clock divides the 240 MHz PLL");
    dpi_cfg.num_fbs = 3;    // triple-buffer: 3x the frame in PSRAM (both boards
                            // have 32MB) -- scan + DMA-pending + paint (#58)
    // Nothing here ever draw_bitmaps a FOREIGN buffer -- show() hands the DPI
    // driver one of its own framebuffers, which it switches zero-copy -- so the
    // JD9365 vendor config's DMA2D copy engine has no work and stays off.
    dpi_cfg.flags.use_dma2d = false;
#ifdef MOY_DSI_HSYNC_PW
    dpi_cfg.video_timing.hsync_pulse_width = MOY_DSI_HSYNC_PW;
#endif
#ifdef MOY_DSI_VSYNC_PW
    dpi_cfg.video_timing.vsync_pulse_width = MOY_DSI_VSYNC_PW;
#endif
    moy_dsi_vendor_config_t vendor_cfg = {
        .mipi_config = {
            .dsi_bus = s_bus,
            .dpi_config = &dpi_cfg,
            .lane_num = 2,
        },
    };
    esp_lcd_panel_dev_config_t panel_cfg = {
        .reset_gpio_num = MOY_DSI_LCD_RST_GPIO,
        .rgb_ele_order = LCD_RGB_ELEMENT_ORDER_RGB,
        .bits_per_pixel = 16,
        .vendor_config = &vendor_cfg,
    };
    MOY_DSI_TRY(moy_dsi_new_panel(s_io, &panel_cfg, &s_panel), "panel new");
    MOY_DSI_TRY(esp_lcd_panel_reset(s_panel), "panel reset");
    MOY_DSI_TRY(esp_lcd_panel_init(s_panel), "panel init");
    esp_lcd_dpi_panel_event_callbacks_t cbs = {
        .on_refresh_done = moy_dsi_on_refresh_done,
    };
    MOY_DSI_TRY(esp_lcd_dpi_panel_register_event_callbacks(s_panel, &cbs, NULL),
                "refresh callback");
#if MOY_DSI_MIRROR_XY
    MOY_DSI_TRY(esp_lcd_panel_mirror(s_panel, true, true), "panel mirror");
#endif
    MOY_DSI_TRY(esp_lcd_dpi_panel_get_frame_buffer(s_panel, MOY_DSI_NUM_FBS,
                                                   &s_fbs[0], &s_fbs[1], &s_fbs[2]), "get fbs");
    s_nfbs = MOY_DSI_NUM_FBS;
    s_fb = s_fbs[0];
    return ESP_OK;
}

int moy_dsi_kinit(void) {
    const char *what = "";
    return moy_dsi_bringup(&what);
}

uint16_t *moy_dsi_kfb(void) {
    return (uint16_t *)s_fbs[0];
}

// Framebuffer 0 on glass: the CPU's cached writes pushed out, then the
// zero-copy switch show() makes.
int moy_dsi_kpresent(void) {
    if (s_panel == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    esp_err_t e = esp_cache_msync(s_fbs[0], MOY_DSI_FB_BYTES, ESP_CACHE_MSYNC_FLAG_DIR_C2M);
    if (e == ESP_OK) {
        e = esp_lcd_panel_draw_bitmap(s_panel, 0, 0, MOY_DSI_H_RES, MOY_DSI_V_RES, s_fbs[0]);
    }
    return e;
}

// ---- the boot animation's hold on the glass (native/moy_kernel/moy_boot.h) ----
// lend() gives the scan-out to the calling task: another task's show(n) then
// switches nothing and keeps n as the frame owed to the glass; back() hands
// the owed buffer back once (NULL: none owed, and the lend ends, in the same
// critical section a show records in). The animation draws into buffers 1
// and 2 and ends in 0, which the console's compositor shows first.
static TaskHandle_t volatile s_lend_to;
static int s_owed = -1;
static portMUX_TYPE s_lend_mux = portMUX_INITIALIZER_UNLOCKED;

static bool moy_dsi_lend_keep(int n) {
    if (s_lend_to == NULL) {
        return false;
    }
    bool kept = false;
    portENTER_CRITICAL(&s_lend_mux);
    if (s_lend_to != NULL && s_lend_to != xTaskGetCurrentTaskHandle()) {
        s_owed = n;
        kept = true;
    }
    portEXIT_CRITICAL(&s_lend_mux);
    return kept;
}

void moy_dsi_klend(void) {
    portENTER_CRITICAL(&s_lend_mux);
    s_owed = -1;
    s_lend_to = xTaskGetCurrentTaskHandle();
    portEXIT_CRITICAL(&s_lend_mux);
}

const uint16_t *moy_dsi_kback(void) {
    portENTER_CRITICAL(&s_lend_mux);
    int n = s_owed;
    s_owed = -1;
    if (n < 0) {
        s_lend_to = NULL;
    }
    portEXIT_CRITICAL(&s_lend_mux);
    return n >= 0 && n < s_nfbs ? (const uint16_t *)s_fbs[n] : NULL;
}

uint16_t *moy_dsi_kfbn(int n) {
    return n >= 0 && n < s_nfbs ? (uint16_t *)s_fbs[n] : NULL;
}

// `src`, one of the panel's buffers, scanned from the next refresh: its
// writes pushed out, the zero-copy switch, and when `wait` the refresh that
// takes it waited out (bounded), after which the buffer it left is off glass.
// The count is read once the switch is made, as the compositors read it
// (moy_present_dsi.c's show_fb): a refresh during draw_bitmap restarted the
// scan on the buffer being left, and taken as the switch it let the next
// frame be drawn into the buffer still on glass -- a torn band for a frame.
int moy_dsi_kblit(const uint16_t *src, bool wait) {
    if (s_panel == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    esp_err_t e = esp_cache_msync((void *)src, MOY_DSI_FB_BYTES, ESP_CACHE_MSYNC_FLAG_DIR_C2M);
    if (e == ESP_OK) {
        e = esp_lcd_panel_draw_bitmap(s_panel, 0, 0, MOY_DSI_H_RES, MOY_DSI_V_RES, src);
    }
    uint32_t r0 = s_refreshes;
    // Polled: the refresh is under 17 ms away and the tick is 10 ms.
    for (int i = 0; wait && e == ESP_OK && s_refreshes == r0 && i < 250; i++) {
        esp_rom_delay_us(200);
    }
    return e;
}

// `fb`, one of the panel's buffers that only an engine wrote (the DMA, the
// PPA: nothing of it in the cache), scanned from the next refresh and that
// refresh waited out (bounded, 50 ms), as kblit does, but asleep: the core
// is the rest of the system's meanwhile. Without kblit's push of the whole
// buffer through the cache, which the switch's own draw_bitmap makes again:
// a band of one row switches as the whole buffer does.
int moy_dsi_kshow(const uint16_t *fb) {
    if (s_panel == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    s_show_waiter = xTaskGetCurrentTaskHandle();
    esp_err_t e = esp_lcd_panel_draw_bitmap(s_panel, 0, 0, MOY_DSI_H_RES, 1, fb);
    uint32_t r0 = s_refreshes;
    int64_t until = esp_timer_get_time() + 50000;
    while (e == ESP_OK && s_refreshes == r0 && esp_timer_get_time() < until) {
        (void)ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(20));
    }
    s_show_waiter = NULL;
    return e;
}

// The backlight is the BOARD's (MOY_DSI_BL_GPIO and its polarity, beside the
// panel define in mpconfigboard.cmake), an LEDC PWM channel at the kernel's
// level (moy_light.h: 0 off, 255 full).
void moy_dsi_kbacklight(int level) {
    moy_light_ledc_set(MOY_DSI_BL_GPIO, MOY_DSI_BL_ACTIVE_LOW != 0, level);
}

// The light's hardware setting now: the channel's duty (moy_light_ledc_duty).
int moy_dsi_klight(void) {
    return moy_light_ledc_duty();
}

static mp_obj_t moy_dsi_init(void) {
    const char *what = "";
    moy_dsi_check(moy_dsi_bringup(&what), what);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_dsi_init_obj, moy_dsi_init);

static mp_obj_t moy_dsi_deinit(void) {
    if (s_panel) {
        esp_lcd_panel_del(s_panel);
        s_panel = NULL;
        s_fb = NULL;
        s_fbs[0] = s_fbs[1] = s_fbs[2] = NULL;
        s_nfbs = 0;
    }
    if (s_io) {
        esp_lcd_panel_io_del(s_io);
        s_io = NULL;
    }
    if (s_bus) {
        esp_lcd_del_dsi_bus(s_bus);
        s_bus = NULL;
    }
    if (s_phy_ldo) {
        esp_ldo_release_channel(s_phy_ldo);
        s_phy_ldo = NULL;
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_dsi_deinit_obj, moy_dsi_deinit);

// fb([n]) -> writable memoryview over framebuffer n (default 0).
static mp_obj_t moy_dsi_fb(size_t n_args, const mp_obj_t *a) {
    if (s_nfbs == 0) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("moy_dsi not initialized"));
    }
    mp_int_t n = (n_args > 0) ? mp_obj_get_int(a[0]) : 0;
    if (n < 0 || n >= s_nfbs) {
        mp_raise_ValueError(MP_ERROR_TEXT("fb index"));
    }
    return mp_obj_new_memoryview('B' | MP_OBJ_ARRAY_TYPECODE_FLAG_RW, MOY_DSI_FB_BYTES, s_fbs[n]);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_dsi_fb_obj, 0, 1, moy_dsi_fb);

static mp_obj_t moy_dsi_nfbs(void) {
    return MP_OBJ_NEW_SMALL_INT(s_nfbs);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_dsi_nfbs_obj, moy_dsi_nfbs);

static mp_obj_t moy_dsi_underruns(void) {
    return mp_obj_new_int_from_uint(s_underruns);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_dsi_underruns_obj, moy_dsi_underruns);

// refreshes() -> panel frames scanned out since init. A show(n) takes effect at
// the first refresh after it; until the count moves, the buffer show() left is
// still on glass and must not be written.
static mp_obj_t moy_dsi_refreshes(void) {
    return mp_obj_new_int_from_uint(s_refreshes);
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_dsi_refreshes_obj, moy_dsi_refreshes);

// show(n): make framebuffer n the scan-out source -- msync its CPU-cached writes,
// then a zero-copy draw_bitmap (the DPI driver recognizes its own fb pointer and
// just switches buffers at the next VSYNC; no pixel copy).
static mp_obj_t moy_dsi_show(mp_obj_t n_in) {
    if (s_panel == NULL) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("moy_dsi not initialized"));
    }
    mp_int_t n = mp_obj_get_int(n_in);
    if (n < 0 || n >= s_nfbs) {
        mp_raise_ValueError(MP_ERROR_TEXT("fb index"));
    }
    if (moy_dsi_lend_keep((int)n)) {
        return mp_const_none;       // the boot animation holds the glass
    }
    moy_dsi_check(esp_cache_msync(s_fbs[n], MOY_DSI_FB_BYTES, ESP_CACHE_MSYNC_FLAG_DIR_C2M), "msync");
    moy_dsi_check(esp_lcd_panel_draw_bitmap(s_panel, 0, 0, MOY_DSI_H_RES, MOY_DSI_V_RES, s_fbs[n]),
                  "show");
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_dsi_show_obj, moy_dsi_show);

// Push CPU cache to memory so the DPI scan-out DMA sees the writes.
static mp_obj_t moy_dsi_flush(void) {
    if (s_fb == NULL) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("moy_dsi not initialized"));
    }
    moy_dsi_check(esp_cache_msync(s_fb, MOY_DSI_FB_BYTES, ESP_CACHE_MSYNC_FLAG_DIR_C2M), "msync");
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(moy_dsi_flush_obj, moy_dsi_flush);

// Hardware test pattern: 0 = none, 1 = vertical bars, 2 = horizontal bars.
static mp_obj_t moy_dsi_set_pattern(mp_obj_t pat_in) {
    if (s_panel == NULL) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("moy_dsi not initialized"));
    }
    mp_int_t pat = mp_obj_get_int(pat_in);
    mipi_dsi_pattern_type_t types[] = {
        MIPI_DSI_PATTERN_NONE, MIPI_DSI_PATTERN_BAR_VERTICAL, MIPI_DSI_PATTERN_BAR_HORIZONTAL,
    };
    if (pat < 0 || pat > 2) {
        mp_raise_ValueError(MP_ERROR_TEXT("pattern 0..2"));
    }
    moy_dsi_check(esp_lcd_dpi_panel_set_pattern(s_panel, types[pat]), "pattern");
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(moy_dsi_set_pattern_obj, moy_dsi_set_pattern);

// backlight(x): this board's light, through the kernel's body -- True, False
// or a level (moy_light.h). backlight() -> moy_dsi_klight().
static mp_obj_t moy_dsi_backlight(size_t n_args, const mp_obj_t *a) {
    if (n_args == 0) {
        return MP_OBJ_NEW_SMALL_INT(moy_dsi_klight());
    }
    moy_dsi_kbacklight(moy_light_arg(a[0]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(moy_dsi_backlight_obj, 0, 1, moy_dsi_backlight);

static const mp_rom_map_elem_t moy_dsi_module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_dsi) },
    { MP_ROM_QSTR(MP_QSTR_init), MP_ROM_PTR(&moy_dsi_init_obj) },
    { MP_ROM_QSTR(MP_QSTR_deinit), MP_ROM_PTR(&moy_dsi_deinit_obj) },
    { MP_ROM_QSTR(MP_QSTR_fb), MP_ROM_PTR(&moy_dsi_fb_obj) },
    { MP_ROM_QSTR(MP_QSTR_nfbs), MP_ROM_PTR(&moy_dsi_nfbs_obj) },
    { MP_ROM_QSTR(MP_QSTR_underruns), MP_ROM_PTR(&moy_dsi_underruns_obj) },
    { MP_ROM_QSTR(MP_QSTR_refreshes), MP_ROM_PTR(&moy_dsi_refreshes_obj) },
    { MP_ROM_QSTR(MP_QSTR_show), MP_ROM_PTR(&moy_dsi_show_obj) },
    { MP_ROM_QSTR(MP_QSTR_flush), MP_ROM_PTR(&moy_dsi_flush_obj) },
    { MP_ROM_QSTR(MP_QSTR_set_pattern), MP_ROM_PTR(&moy_dsi_set_pattern_obj) },
    { MP_ROM_QSTR(MP_QSTR_backlight), MP_ROM_PTR(&moy_dsi_backlight_obj) },
    { MP_ROM_QSTR(MP_QSTR_WIDTH), MP_ROM_INT(MOY_DSI_H_RES) },
    { MP_ROM_QSTR(MP_QSTR_HEIGHT), MP_ROM_INT(MOY_DSI_V_RES) },
    { MP_ROM_QSTR(MP_QSTR_PANEL), MP_ROM_QSTR(MOY_DSI_PANEL_QSTR) },
};
static MP_DEFINE_CONST_DICT(moy_dsi_module_globals, moy_dsi_module_globals_table);

const mp_obj_module_t moy_dsi_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&moy_dsi_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_dsi, moy_dsi_module);
