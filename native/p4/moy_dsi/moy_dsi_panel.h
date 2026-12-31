// moy_dsi_panel: the MIPI-DSI panels the P4 boards carry, as facts: what a
// board's glass decides and nothing of the silicon. modmoy_dsi.c drives them
// for the OS and native/moy_installer for the installer's screen; a board
// names ONE panel (MOY_DSI_PANEL_*) in its mpconfigboard.cmake, which both
// builds read.

#ifndef MOY_DSI_PANEL_H
#define MOY_DSI_PANEL_H

// ---------------------------------------------------------------------------
// The panel: everything a board's glass decides, and nothing else. A board
// names ONE of these in mpconfigboard.cmake (list(APPEND MICROPY_DEF_BOARD
// MOY_DSI_PANEL_xxx=1)).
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
// Settings' Screen the other way up turns either choice over (moy_kernel_flipped).
// Board README carries the portrait-vs-landscape decision; this file only
// knows the glass is 800 wide.
#include "esp_lcd_jd9365.h"
#define MOY_DSI_H_RES        800
#define MOY_DSI_V_RES        1280
#define MOY_DSI_LCD_RST_GPIO 27
#ifndef MOY_DSI_MIRROR_XY
#define MOY_DSI_MIRROR_XY    1
#endif
typedef jd9365_vendor_config_t moy_dsi_vendor_config_t;
#define MOY_DSI_BUS_CONFIG()      JD9365_PANEL_BUS_DSI_2CH_CONFIG()
#define MOY_DSI_DBI_CONFIG()      JD9365_PANEL_IO_DBI_CONFIG()
#define MOY_DSI_DPI_CONFIG(fmt)   JD9365_800_1280_PANEL_60HZ_DPI_CONFIG(fmt)
#define MOY_DSI_DPI_MHZ           60
#define moy_dsi_new_panel         esp_lcd_new_panel_jd9365
#else
#error "moy_dsi: the board must name its panel in mpconfigboard.cmake (MICROPY_DEF_BOARD MOY_DSI_PANEL_EK79007=1 or MOY_DSI_PANEL_JD9365=1)"
#endif

// The clocks a line takes more in a game's own start (native/moy_kernel, "A
// game's start"), for 60 refreshes a second: a game makes 60 pictures at most,
// and each refresh reads a whole frame of the PSRAM the game runs from. None
// where the panel is no faster than that. The console keeps the panel's own
// rate, which a window drag is as fast as; each start sets its own.
#define MOY_DSI_GAME_HZ 60u
static inline uint32_t moy_dsi_line_more(const esp_lcd_video_timing_t *t, uint32_t clock_hz) {
    uint32_t line = t->h_size + t->hsync_pulse_width + t->hsync_back_porch + t->hsync_front_porch;
    uint32_t lines = t->v_size + t->vsync_pulse_width + t->vsync_back_porch + t->vsync_front_porch;
    uint32_t most = clock_hz / (MOY_DSI_GAME_HZ * lines);
    return most > line ? most - line : 0u;
}

#define MOY_DSI_PHY_LDO_CHAN 3    // MIPI DSI PHY power rail (both boards)
#define MOY_DSI_PHY_LDO_MV   2500

#endif // MOY_DSI_PANEL_H
