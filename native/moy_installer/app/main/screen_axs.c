// The installer's panel on the Guition S3: the AXS15231B over QSPI
// (moy_axs_panel.h, the OS's own facts: its opcodes and the init sequence
// proven on this glass), its pins the board profile's. The framebuffer is the
// kernel screens' one in the board's own orientation (MOY_KERNEL_PANEL_W x
// H, unturned: MOY_KERNEL_PANEL_ROT 0) in PSRAM, and goes out whole at each
// present a band at a time through internal memory the SPI's DMA reaches:
// straight onto the portrait glass, or a landscape one turned as
// modmoy_axs.c's rotate_band turns it at its default angle (TURNED). No
// flush engine, because the installer draws a few frames a second at most.

#include "moy_platform.h"

#include <string.h>

#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "installer.h"
#include "moy_axs_panel.h"
#include "moy_board.h"

#define HOST SPI2_HOST
#define BAND_ROWS 32
#define ROW_BYTES (MOY_AXS_PANEL_W * 2)
#define BAND_BYTES (BAND_ROWS * ROW_BYTES)
#define W MOY_KERNEL_PANEL_W
#define TURNED (MOY_KERNEL_PANEL_W != MOY_AXS_PANEL_W)
#define FB_BYTES ((size_t)MOY_AXS_PANEL_W * MOY_AXS_PANEL_H * 2)

static spi_device_handle_t s_dev;
static uint16_t *s_fb;
static uint8_t *s_band;

// A command over the 1-line opcode path, its parameters copied to the DMA's
// reach first.
static esp_err_t cmd(uint8_t c, const uint8_t *data, size_t len) {
    uint8_t hdr[4] = {AXS_OP_CMD1, 0x00, c, 0x00};
    spi_transaction_t t = {.length = 32, .tx_buffer = hdr};
    if (len) {
        t.flags = SPI_TRANS_CS_KEEP_ACTIVE;
    }
    esp_err_t err = spi_device_polling_transmit(s_dev, &t);
    if (err == ESP_OK && len) {
        memcpy(s_band, data, len);
        spi_transaction_t d = {.length = len * 8, .tx_buffer = s_band};
        err = spi_device_polling_transmit(s_dev, &d);
    }
    return err;
}

int panel_up(uint16_t **fb, const char **what) {
    _Static_assert(MOY_KERNEL_PANEL_W * MOY_KERNEL_PANEL_H == MOY_AXS_PANEL_W * MOY_AXS_PANEL_H,
                   "the kernel's screen is this panel's");
    int bl = moy_board_pin("backlight", "bl");
    if (bl >= 0) {
        gpio_set_direction(bl, GPIO_MODE_OUTPUT);
        gpio_set_level(bl, 0);       // dark until the first picture: power-on GRAM is noise
    }
    s_fb = moy_kalloc(FB_BYTES, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
    s_band = moy_kalloc(BAND_BYTES, MOY_LIFE_KEPT, MOY_KMEM_INTERNAL | MOY_KMEM_DMA);
    if (s_fb == NULL || s_band == NULL) {
        *what = "no framebuffer";
        return -1;
    }
    spi_bus_config_t bus = {
        .sclk_io_num = moy_board_pin("panel", "clk"),
        .data0_io_num = moy_board_pin("panel", "d0"),
        .data1_io_num = moy_board_pin("panel", "d1"),
        .data2_io_num = moy_board_pin("panel", "d2"),
        .data3_io_num = moy_board_pin("panel", "d3"),
        .max_transfer_sz = BAND_BYTES + 64,
        .flags = SPICOMMON_BUSFLAG_MASTER | SPICOMMON_BUSFLAG_QUAD,
    };
    if (spi_bus_initialize(HOST, &bus, SPI_DMA_CH_AUTO) != ESP_OK) {
        *what = "spi bus";
        return -1;
    }
    spi_device_interface_config_t dev = {
        .clock_speed_hz = MOY_AXS_PCLK_HZ,
        .spics_io_num = moy_board_pin("panel", "cs"),
        .queue_size = 2,
        .flags = SPI_DEVICE_HALFDUPLEX,
    };
    if (spi_bus_add_device(HOST, &dev, &s_dev) != ESP_OK) {
        *what = "spi device";
        return -1;
    }
    vTaskDelay(pdMS_TO_TICKS(10));
    // A command's header holds CS for its parameters, which takes the bus.
    if (spi_device_acquire_bus(s_dev, portMAX_DELAY) != ESP_OK) {
        *what = "spi acquire";
        return -1;
    }
    for (size_t i = 0; i < sizeof(MOY_AXS_INIT) / sizeof(MOY_AXS_INIT[0]); i++) {
        const moy_axs_cmd_t *c = &MOY_AXS_INIT[i];
        if (cmd(c->cmd, c->data, c->len) != ESP_OK) {
            spi_device_release_bus(s_dev);
            *what = "init";
            return -1;
        }
        if (c->delay_ms) {
            vTaskDelay(moy_ticks(c->delay_ms));
        }
    }
    uint8_t p[4] = {0, 0, (MOY_AXS_PANEL_W - 1) >> 8, (MOY_AXS_PANEL_W - 1) & 0xFF};
    cmd(0x2A, p, 4);                 // CASET: the whole panel, set once
    p[2] = (MOY_AXS_PANEL_H - 1) >> 8;
    p[3] = (MOY_AXS_PANEL_H - 1) & 0xFF;
    cmd(0x2B, p, 4);                 // RASET
    spi_device_release_bus(s_dev);
    panel_present();
    if (bl >= 0) {
        gpio_set_level(bl, 1);
    }
    *fb = s_fb;
    return 0;
}

// The framebuffer out: the pixel header, then every band on four lines with
// CS held to the last.
void panel_present(void) {
    if (s_fb == NULL || spi_device_acquire_bus(s_dev, portMAX_DELAY) != ESP_OK) {
        return;
    }
    static uint8_t hdr[4] = {AXS_OP_PIX4, 0x00, CMD_RAMWR, 0x00};
    memcpy(s_band, hdr, sizeof(hdr));
    spi_transaction_t t = {.length = 32, .tx_buffer = s_band, .flags = SPI_TRANS_CS_KEEP_ACTIVE};
    esp_err_t err = spi_device_polling_transmit(s_dev, &t);
    for (int y = 0; err == ESP_OK && y < MOY_AXS_PANEL_H; y += BAND_ROWS) {
        int rows = MOY_AXS_PANEL_H - y < BAND_ROWS ? MOY_AXS_PANEL_H - y : BAND_ROWS;
        uint16_t *d = (uint16_t *)s_band;
        if (!TURNED) {
            memcpy(d, s_fb + (size_t)y * W, (size_t)rows * ROW_BYTES);
        } else {
            // Panel (px, py) is landscape (MOY_AXS_PANEL_H - 1 - py, px).
            for (int px = 0; px < MOY_AXS_PANEL_W; px++) {
                const uint16_t *srow = s_fb + (size_t)px * W + (MOY_AXS_PANEL_H - 1 - y);
                for (int r = 0; r < rows; r++) {
                    d[r * MOY_AXS_PANEL_W + px] = srow[-r];
                }
            }
        }
        spi_transaction_t b = {
            .length = (size_t)rows * ROW_BYTES * 8,
            .tx_buffer = s_band,
            .flags = SPI_TRANS_MODE_QIO | (y + rows < MOY_AXS_PANEL_H ? SPI_TRANS_CS_KEEP_ACTIVE : 0),
        };
        err = spi_device_polling_transmit(s_dev, &b);
    }
    spi_device_release_bus(s_dev);
}
