// The installer's text screen on the Guition P4 (INSTALLER_DISPLAY): the
// JD9365 over MIPI-DSI as native/p4/moy_dsi brings it up, one RGB565
// framebuffer, and lines of a 6x11 bitmap font at 4x. The framebuffer comes
// from a heap made of the TOP of physical PSRAM only, so a hand-off staged
// below it keeps its bytes.

#include <string.h>

#include "driver/gpio.h"
#include "esp_heap_caps.h"
#include "esp_heap_caps_init.h"
#include "esp_lcd_jd9365.h"
#include "esp_lcd_mipi_dsi.h"
#include "esp_lcd_panel_ops.h"
#include "esp_ldo_regulator.h"
#include "esp_cache.h"

#include "display.h"
#include "font.h"

#define W 800
#define H 1280
#define SCALE 4
#define FB_HEAP (4u << 20)          // the top of PSRAM the screen may use

static uint16_t *s_fb;

int display_up(uint8_t *ps, size_t ps_size) {
    if (ps == NULL || ps_size < FB_HEAP * 2) {
        return -1;
    }
    uint8_t *top = ps + ps_size - FB_HEAP;
    if (heap_caps_add_region((intptr_t)top, (intptr_t)(top + FB_HEAP)) != ESP_OK) {
        return -1;
    }
    esp_ldo_channel_handle_t ldo;
    esp_ldo_channel_config_t lc = {.chan_id = 3, .voltage_mv = 2500};
    esp_lcd_dsi_bus_handle_t bus;
    esp_lcd_panel_io_handle_t io;
    esp_lcd_panel_handle_t panel;
    esp_lcd_dsi_bus_config_t bc = JD9365_PANEL_BUS_DSI_2CH_CONFIG();
    esp_lcd_dbi_io_config_t ic = JD9365_PANEL_IO_DBI_CONFIG();
    esp_lcd_dpi_panel_config_t dc = JD9365_800_1280_PANEL_60HZ_DPI_CONFIG(LCD_COLOR_PIXEL_FORMAT_RGB565);
    dc.dpi_clk_src = MIPI_DSI_DPI_CLK_SRC_PLL_F240M;
    dc.dpi_clock_freq_mhz = 60;
    dc.num_fbs = 1;
    jd9365_vendor_config_t vc = {.mipi_config = {.dsi_bus = NULL, .dpi_config = &dc, .lane_num = 2}};
    esp_lcd_panel_dev_config_t pc = {.reset_gpio_num = 27, .rgb_ele_order = LCD_RGB_ELEMENT_ORDER_RGB,
                                     .bits_per_pixel = 16, .vendor_config = &vc};
    if (esp_ldo_acquire_channel(&lc, &ldo) != ESP_OK || esp_lcd_new_dsi_bus(&bc, &bus) != ESP_OK
        || esp_lcd_new_panel_io_dbi(bus, &ic, &io) != ESP_OK) {
        return -1;
    }
    vc.mipi_config.dsi_bus = bus;
    if (esp_lcd_new_panel_jd9365(io, &pc, &panel) != ESP_OK || esp_lcd_panel_reset(panel) != ESP_OK
        || esp_lcd_panel_init(panel) != ESP_OK
        || esp_lcd_dpi_panel_get_frame_buffer(panel, 1, (void **)&s_fb) != ESP_OK) {
        return -1;
    }
    memset(s_fb, 0, W * H * 2);
    esp_cache_msync(s_fb, W * H * 2, ESP_CACHE_MSYNC_FLAG_DIR_C2M);
    gpio_set_direction(23, GPIO_MODE_OUTPUT);       // the backlight, active high
    gpio_set_level(23, 1);
    return 0;
}

// Line `row` of the screen (rows of the font at SCALE, across the portrait
// glass's 800 pixels) replaced by `text`.
void display_line(int row, const char *text) {
    if (s_fb == NULL) {
        return;
    }
    int y0 = 32 + row * (FONT_H + 3) * SCALE;
    if (y0 + FONT_H * SCALE > H) {
        return;
    }
    uint16_t *band = s_fb + (size_t)y0 * W;
    memset(band, 0, (size_t)FONT_H * SCALE * W * 2);
    for (int i = 0; text[i] != 0 && 32 + (i + 1) * FONT_W * SCALE <= W; i++) {
        unsigned c = (unsigned char)text[i];
        const uint8_t *g = FONT[c >= 32 && c < 127 ? c - 32 : 0];
        for (int y = 0; y < FONT_H * SCALE; y++) {
            uint8_t bits = g[y / SCALE];
            uint16_t *p = band + (size_t)y * W + 32 + i * FONT_W * SCALE;
            for (int x = 0; x < FONT_W * SCALE; x++) {
                p[x] = bits & (0x80 >> (x / SCALE)) ? 0xFFFF : 0;
            }
        }
    }
    esp_cache_msync(band, (size_t)FONT_H * SCALE * W * 2, ESP_CACHE_MSYNC_FLAG_DIR_C2M);
}
