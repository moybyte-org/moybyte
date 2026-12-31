// The installer's panel on a P4 board: the MIPI-DSI glass its
// mpconfigboard.cmake names (native/p4/moy_dsi/moy_dsi_panel.h, the OS's own
// facts), in DPI mode over one PSRAM framebuffer the panel scans; the reset
// and backlight pins are the board profile's.

#include <string.h>

#include "driver/gpio.h"
#include "esp_cache.h"
#include "esp_lcd_mipi_dsi.h"
#include "esp_lcd_panel_ops.h"
#include "esp_ldo_regulator.h"

#include "installer.h"
#include "moy_board.h"
#include "moy_dsi_panel.h"

#define FB_BYTES ((size_t)MOY_DSI_H_RES * MOY_DSI_V_RES * 2)

static uint16_t *s_fb;

#define TRY(call, name) do { if ((call) != ESP_OK) { *what = (name); return -1; } } while (0)

int panel_up(uint16_t **fb, const char **what) {
    _Static_assert(MOY_DSI_H_RES * MOY_DSI_V_RES == MOY_KERNEL_PANEL_W * MOY_KERNEL_PANEL_H,
                   "the kernel's screen is this panel's");
    int bl = moy_board_pin("backlight", "bl");
    if (bl >= 0) {
        gpio_set_direction(bl, GPIO_MODE_OUTPUT);
        gpio_set_level(bl, MOY_DSI_BL_ACTIVE_LOW);   // dark until the first picture
    }
    esp_ldo_channel_handle_t ldo;
    esp_ldo_channel_config_t lc = {.chan_id = MOY_DSI_PHY_LDO_CHAN, .voltage_mv = MOY_DSI_PHY_LDO_MV};
    TRY(esp_ldo_acquire_channel(&lc, &ldo), "phy ldo");
    esp_lcd_dsi_bus_handle_t bus;
    esp_lcd_dsi_bus_config_t bc = MOY_DSI_BUS_CONFIG();
    TRY(esp_lcd_new_dsi_bus(&bc, &bus), "dsi bus");
    esp_lcd_panel_io_handle_t io;
    esp_lcd_dbi_io_config_t ic = MOY_DSI_DBI_CONFIG();
    TRY(esp_lcd_new_panel_io_dbi(bus, &ic, &io), "dbi io");
    esp_lcd_dpi_panel_config_t dc = MOY_DSI_DPI_CONFIG(LCD_COLOR_PIXEL_FORMAT_RGB565);
    dc.dpi_clk_src = MIPI_DSI_DPI_CLK_SRC_PLL_F240M;
    dc.dpi_clock_freq_mhz = MOY_DSI_DPI_MHZ;
    dc.num_fbs = 1;
    dc.flags.use_dma2d = false;
    moy_dsi_vendor_config_t vc = {.mipi_config = {.dsi_bus = bus, .dpi_config = &dc, .lane_num = 2}};
    int rst = moy_board_pin("panel", "lcd_rst");
    esp_lcd_panel_dev_config_t pc = {
        .reset_gpio_num = rst >= 0 ? rst : MOY_DSI_LCD_RST_GPIO,
        .rgb_ele_order = LCD_RGB_ELEMENT_ORDER_RGB,
        .bits_per_pixel = 16,
        .vendor_config = &vc,
    };
    esp_lcd_panel_handle_t panel;
    TRY(moy_dsi_new_panel(io, &pc, &panel), "panel new");
    TRY(esp_lcd_panel_reset(panel), "panel reset");
    TRY(esp_lcd_panel_init(panel), "panel init");
    const bool mirror = (MOY_DSI_MIRROR_XY != 0) != screen_flipped();
    TRY(esp_lcd_panel_mirror(panel, mirror, mirror), "panel mirror");
    void *f = NULL;
    TRY(esp_lcd_dpi_panel_get_frame_buffer(panel, 1, &f), "framebuffer");
    s_fb = f;
    memset(s_fb, 0, FB_BYTES);
    esp_cache_msync(s_fb, FB_BYTES, ESP_CACHE_MSYNC_FLAG_DIR_C2M);
    if (bl >= 0) {
        gpio_set_level(bl, !MOY_DSI_BL_ACTIVE_LOW);
    }
    *fb = s_fb;
    return 0;
}

void panel_present(void) {
    esp_cache_msync(s_fb, FB_BYTES, ESP_CACHE_MSYNC_FLAG_DIR_C2M);
}
