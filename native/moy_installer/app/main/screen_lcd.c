// The installer's panel on the SPI handhelds: the T-Deck's ST7789 and the
// CoreS3's ILI9342C (MOY_LCD_PANEL_ILI9342), on the SPI2 host the card
// shares, and on the T-Deck the LoRa radio too. The panels' facts are the
// OS's (native/moy_lcd/moy_lcd_panel.h: the vendor blocks and the MADCTL),
// the pins the board profile's spi2 row, the CoreS3's rails its own C
// (MOY_LCD_BOARD_HOOKS: moy_lcd_board_up, moy_lcd_board_light). The
// framebuffer is the kernel screens' 320x240, unturned, in PSRAM; a present
// sends it a band at a time through internal memory the SPI's DMA reaches.
//
// THE BUS IS THE INSTALLER'S ALONE. The OS's rules for this host (each one
// hung a board: .claude/rules/boards.md) hold here by construction:
//   - the bus is initialised ONCE (bus_up), by the panel's bring-up or by the
//     card's first gate, whichever comes first, and never torn down; every
//     select on it (the panel's, the card's, the radio's) parked high before
//     it exists, the radio's left so (the installer never talks to it);
//   - the card ATTACHES to that bus as a device (native/moy_sd's spi2 path),
//     never re-initialising it;
//   - one task does everything, and a present returns only once its last
//     band has gone (the NOP after it waits out every transfer it queued),
//     so no panel transfer is ever in flight beside a card's.
// The card's device itself comes and goes (moy_sd gives it back when no
// card answers, and the installer lets a card go after a failed read); with
// the bus idle and one task, that is the OS's own failed-mount path.
//
// D/C ON MISO (the CoreS3): the panel's D/C line is the card's MISO pad. A
// card transfer turns it to the card's input (moy_lcd_card_gate, which
// native/moy_sd calls around each one) and a present turns it back to the
// panel's D/C output, as native/moy_lcd's moy_lcd_dc_pad does for the OS.

#include "moy_platform.h"

#include <string.h>

#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_vendor.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#ifndef MOY_HAS_SPI2_TFT_DC
#include "esp_rom_gpio.h"
#include "soc/gpio_sig_map.h"
#include "soc/spi_periph.h"
#endif

#include "installer.h"
#include "moy_board.h"
#include "moy_lcd.h"
#include "moy_lcd_panel.h"
#include "moy_sd.h"

#define HOST SPI2_HOST
#define BAND_ROWS 32
#define ROW_BYTES (MOY_LCD_W * 2)
#define BAND_BYTES (BAND_ROWS * ROW_BYTES)
#define FB_BYTES ((size_t)MOY_LCD_W * MOY_LCD_H * 2)

#ifdef MOY_LCD_BOARD_HOOKS
esp_err_t moy_lcd_board_up(void);
int moy_lcd_board_light(int level);
#endif

static esp_lcd_panel_io_handle_t s_io;
static esp_lcd_panel_handle_t s_panel;
static uint16_t *s_fb;
static uint8_t *s_band;
static bool s_bus;
static int s_dc = -1;

#ifndef MOY_HAS_SPI2_TFT_DC
static void dc_pad(bool card) {
    if (s_dc < 0) {
        return;
    }
    if (card) {
        gpio_set_direction(s_dc, GPIO_MODE_INPUT);
        esp_rom_gpio_connect_in_signal(s_dc, spi_periph_signal[HOST].spiq_in, false);
    } else {
        gpio_set_direction(s_dc, GPIO_MODE_OUTPUT);
        esp_rom_gpio_connect_out_signal(s_dc, SIG_GPIO_OUT_IDX, false, false);
    }
}
#else
#define dc_pad(card) ((void)0)
#endif

// The host, once: the rail up and every select parked high before it exists,
// the board's rails (the CoreS3's) brought up first. The rail comes up from a
// cut of the card's power, at every start: the OS that restarted into here may
// have left the card stuck in its init, as v0.26 does after any start that
// played its boot animation (moy_sd.c, THE CARD'S FIRST WORD).
static int bus_up(const char **what) {
    if (s_bus) {
        return 0;
    }
    int miso = moy_board_pin("spi2", "miso");
#ifdef MOY_HAS_SPI2_TFT_DC
    s_dc = moy_board_pin("spi2", "tft_dc");
#else
    s_dc = miso;
#endif
    moy_lcd_rail_up(true);
    moy_lcd_park_pin(moy_board_pin("spi2", "sd_cs"), 1);
    moy_lcd_park_pin(moy_board_pin("spi2", "radio_cs"), 1);
    moy_lcd_park_pin(moy_board_pin("spi2", "tft_cs"), 1);
    moy_lcd_park_pin(moy_board_pin("backlight", "bl"), 0);   // dark until the first picture
#ifdef MOY_LCD_BOARD_HOOKS
    if (moy_lcd_board_up() != ESP_OK) {
        *what = "board rails";
        return -1;
    }
#endif
#ifdef MOY_HAS_SPI2_TFT_DC
    gpio_set_pull_mode(miso, GPIO_PULLUP_ONLY);
#endif
    spi_bus_config_t bus = {
        .sclk_io_num = moy_board_pin("spi2", "sck"),
        .mosi_io_num = moy_board_pin("spi2", "mosi"),
        .miso_io_num = miso,
        .quadwp_io_num = -1,
        .quadhd_io_num = -1,
        .max_transfer_sz = BAND_BYTES + 64,
    };
    if (spi_bus_initialize(HOST, &bus, SPI_DMA_CH_AUTO) != ESP_OK) {
        *what = "spi bus";
        return -1;
    }
    s_bus = true;
    return 0;
}

// native/moy_sd's gate around each card transfer: the bus there, and on the
// CoreS3 the shared pad the card's.
void moy_lcd_card_gate(int on) {
    const char *what;
    if (on && bus_up(&what) == 0) {
        dc_pad(true);
    }
}

#define TRY(call, name)                                                                     \
    do {                                                                                    \
        if ((call) != ESP_OK) {                                                             \
            *what = (name);                                                                 \
            return -1;                                                                      \
        }                                                                                   \
    } while (0)

int panel_up(uint16_t **fb, const char **what) {
    _Static_assert(MOY_LCD_W == MOY_KERNEL_PANEL_W && MOY_LCD_H == MOY_KERNEL_PANEL_H,
                   "the kernel's screen is this panel's");
    s_fb = moy_kalloc(FB_BYTES, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
    s_band = moy_kalloc(BAND_BYTES, MOY_LIFE_KEPT, MOY_KMEM_INTERNAL | MOY_KMEM_DMA);
    if (s_fb == NULL || s_band == NULL) {
        *what = "no framebuffer";
        return -1;
    }
    if (bus_up(what) != 0) {
        return -1;
    }
    dc_pad(false);
    esp_lcd_panel_io_spi_config_t io = {
        .cs_gpio_num = moy_board_pin("spi2", "tft_cs"),
        .dc_gpio_num = s_dc,
        .spi_mode = 0,
        .pclk_hz = moy_board()->panel.pclk_hz,
        .trans_queue_depth = 4,
        .lcd_cmd_bits = 8,
        .lcd_param_bits = 8,
    };
    TRY(esp_lcd_new_panel_io_spi((esp_lcd_spi_bus_handle_t)HOST, &io, &s_io), "panel io");
    esp_lcd_panel_dev_config_t dev = {
        .reset_gpio_num = -1,       // the T-Deck wires none; the CoreS3's is the board's rails'
        .rgb_ele_order = LCD_RGB_ELEMENT_ORDER_BGR,
        .bits_per_pixel = 16,
    };
    TRY(esp_lcd_new_panel_st7789(s_io, &dev, &s_panel), "panel");
    TRY(esp_lcd_panel_reset(s_panel), "reset");
    dc_pad(true);
    moy_sd_spi_mode(100);
    dc_pad(false);
    TRY(esp_lcd_panel_init(s_panel), "init");
    uint8_t madctl = MOY_LCD_MADCTL ^ (screen_flipped() ? MOY_LCD_MADCTL_FLIP : 0);
    TRY(esp_lcd_panel_io_tx_param(s_io, CMD_MADCTL, &madctl, 1), "madctl");
    for (size_t i = 0; i < sizeof(MOY_LCD_INIT) / sizeof(MOY_LCD_INIT[0]); i++) {
        const moy_lcd_cmd_t *c = &MOY_LCD_INIT[i];
        TRY(esp_lcd_panel_io_tx_param(s_io, c->cmd, c->len ? c->data : NULL, c->len), "init cmd");
        if (c->delay_ms) {
            vTaskDelay(moy_ticks(c->delay_ms));
        }
    }
    TRY(esp_lcd_panel_invert_color(s_panel, true), "invert");
    TRY(esp_lcd_panel_disp_on_off(s_panel, true), "disp on");
    panel_present();
#ifdef MOY_LCD_BOARD_HOOKS
    moy_lcd_board_light(255);
#else
    int bl = moy_board_pin("backlight", "bl");
    if (bl >= 0) {
        gpio_set_level(bl, 1);      // raised from off: the top of its steps
    }
#endif
    *fb = s_fb;
    return 0;
}

// The framebuffer out a band at a time, each its own window, the NOP after
// it waiting the band out before the bounce is filled again.
void panel_present(void) {
    if (s_panel == NULL) {
        return;
    }
    dc_pad(false);
    for (int y = 0; y < MOY_LCD_H; y += BAND_ROWS) {
        int rows = MOY_LCD_H - y < BAND_ROWS ? MOY_LCD_H - y : BAND_ROWS;
        memcpy(s_band, s_fb + (size_t)y * MOY_LCD_W, (size_t)rows * ROW_BYTES);
        if (esp_lcd_panel_draw_bitmap(s_panel, 0, y, MOY_LCD_W, y + rows, s_band) != ESP_OK
            || esp_lcd_panel_io_tx_param(s_io, CMD_NOP, NULL, 0) != ESP_OK) {
            return;
        }
    }
}
