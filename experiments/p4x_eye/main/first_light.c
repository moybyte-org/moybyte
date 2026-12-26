// The ESP32-P4X-EYE's first light: what the board is, on its debug port, and
// Moy on its screen, then each button and encoder step as it comes. No radio,
// no card, no camera, nothing written to flash.
//
// Pins: Espressif's BSP (esp-bsp, bsp/esp32_p4_eye) and factory demo
// (esp-dev-kits, examples/esp32-p4-eye), both of them the ESP32-P4-EYE's. The
// P4X-EYE's guide names the chip's revision as the one difference.

#include <stdio.h>
#include <string.h>

#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "driver/spi_master.h"
#include "esp_chip_info.h"
#include "esp_clk_tree.h"
#include "esp_flash.h"
#include "esp_heap_caps.h"
#include "esp_ldo_regulator.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_st7789.h"
#include "esp_psram.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "moy_kmem.h"
#include "moy_scr.h"

enum {
    LCD_W = 240, LCD_H = 240,
    PIN_LCD_MOSI = 16, PIN_LCD_CLK = 17, PIN_LCD_CS = 18, PIN_LCD_DC = 19, PIN_LCD_RST = 15,
    PIN_LCD_LIGHT = 20,             // low is on: it gates a P-channel MOSFET
    PIN_SCREEN_POWER = 12,          // the camera's too
    PIN_SDA = 14, PIN_SCL = 13,
};

static const struct {
    int pin;
    const char *name;
} KEYS[] = {
    { 3, "button 1" }, { 4, "button 2" }, { 5, "button 3" }, { 2, "encoder press" },
    { 35, "Boot" }, { 48, "encoder A" }, { 47, "encoder B" },
};
#define NKEYS (sizeof KEYS / sizeof KEYS[0])

// The kernel's allocator, which the splash's faces use, asks the console's own
// region first; there is none here (native/moy_installer does the same).
void *moy_kpool_alloc(size_t n) {
    (void)n;
    return NULL;
}

bool moy_kpool_free(void *p) {
    (void)p;
    return false;
}

size_t moy_kpool_size(const void *p) {
    (void)p;
    return 0u;
}

static void say_the_board(char *line, size_t n) {
    esp_chip_info_t c;
    esp_chip_info(&c);
    uint32_t flash = 0, hz = 0;
    esp_flash_get_size(NULL, &flash);
    esp_clk_tree_src_get_freq_hz(SOC_MOD_CLK_CPU, ESP_CLK_TREE_SRC_FREQ_PRECISION_EXACT, &hz);
    unsigned psram = esp_psram_is_initialized() ? (unsigned)(esp_psram_get_size() >> 20) : 0;
    printf("chip: ESP32-P4 v%d.%d, %d cores, %u MHz\n", c.revision / 100, c.revision % 100,
           c.cores, (unsigned)(hz / 1000000));
    printf("flash: %u MB\npsram: %u MB\ninternal free: %u KB\n", (unsigned)(flash >> 20), psram,
           (unsigned)(heap_caps_get_free_size(MALLOC_CAP_INTERNAL) >> 10));
    snprintf(line, n, "P4 v%d.%d, %u MB, %u MB", c.revision / 100, c.revision % 100,
             (unsigned)(flash >> 20), psram);
}

static void light_the_screen(const char *line) {
    gpio_config_t out = {
        .pin_bit_mask = BIT64(PIN_SCREEN_POWER) | BIT64(PIN_LCD_LIGHT), .mode = GPIO_MODE_OUTPUT,
    };
    gpio_set_level(PIN_LCD_LIGHT, 1);       // dark until the picture stands
    gpio_config(&out);
    gpio_set_level(PIN_SCREEN_POWER, 1);
    vTaskDelay(pdMS_TO_TICKS(50));

    size_t bytes = LCD_W * LCD_H * 2;
    spi_bus_config_t bus = {
        .mosi_io_num = PIN_LCD_MOSI, .sclk_io_num = PIN_LCD_CLK, .miso_io_num = -1,
        .quadwp_io_num = -1, .quadhd_io_num = -1, .max_transfer_sz = bytes,
    };
    ESP_ERROR_CHECK(spi_bus_initialize(SPI2_HOST, &bus, SPI_DMA_CH_AUTO));
    esp_lcd_panel_io_handle_t io;
    esp_lcd_panel_io_spi_config_t ioc = {
        .cs_gpio_num = PIN_LCD_CS, .dc_gpio_num = PIN_LCD_DC, .spi_mode = 0,
        .pclk_hz = 40 * 1000 * 1000,        // the BSP runs it at 80 MHz
        .trans_queue_depth = 4, .lcd_cmd_bits = 8, .lcd_param_bits = 8,
    };
    ESP_ERROR_CHECK(esp_lcd_new_panel_io_spi(SPI2_HOST, &ioc, &io));
    esp_lcd_panel_handle_t panel;
    esp_lcd_panel_dev_config_t pc = {
        .reset_gpio_num = PIN_LCD_RST, .rgb_ele_order = LCD_RGB_ELEMENT_ORDER_RGB,
        .bits_per_pixel = 16,
    };
    ESP_ERROR_CHECK(esp_lcd_new_panel_st7789(io, &pc, &panel));
    ESP_ERROR_CHECK(esp_lcd_panel_reset(panel));
    ESP_ERROR_CHECK(esp_lcd_panel_init(panel));
    ESP_ERROR_CHECK(esp_lcd_panel_invert_color(panel, true));

    uint16_t *px = heap_caps_calloc(1, bytes, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    if (px == NULL) {
        printf("screen: no memory for the picture\n");
        return;
    }
    int bad = moy_splash_buf(px, LCD_W * LCD_H, LCD_W, 0, 0, LCD_W, LCD_H, 1, moy_splash_day, -1,
                             line, strlen(line));
    esp_err_t e = esp_lcd_panel_draw_bitmap(panel, 0, 0, LCD_W, LCD_H, px);
    esp_lcd_panel_disp_on_off(panel, true);
    vTaskDelay(pdMS_TO_TICKS(50));
    gpio_set_level(PIN_LCD_LIGHT, 0);
    printf("screen: %s, %d draws failed\n", esp_err_to_name(e), bad);
}

static void scan_the_bus(void) {
    i2c_master_bus_handle_t bus;
    i2c_master_bus_config_t bc = {
        .i2c_port = -1, .sda_io_num = PIN_SDA, .scl_io_num = PIN_SCL,
        .clk_source = I2C_CLK_SRC_DEFAULT, .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = true,
    };
    if (i2c_new_master_bus(&bc, &bus) != ESP_OK) {
        printf("i2c: no bus\n");
        return;
    }
    printf("i2c:");
    for (int a = 0x08; a < 0x78; a++) {
        if (i2c_master_probe(bus, a, 20) == ESP_OK) {
            printf(" 0x%02x", a);
        }
    }
    printf("\n");
}

void app_main(void) {
    char line[48];
    printf("\nMoybyte: ESP32-P4X-EYE first light\n");
    say_the_board(line, sizeof line);
    light_the_screen(line);
    scan_the_bus();

    // The encoder's pull-ups (and the card's) hang from the chip's LDO 4.
    esp_ldo_channel_handle_t vo4;
    esp_ldo_channel_config_t lc = { .chan_id = 4, .voltage_mv = 3300 };
    printf("ldo 4: %s\n", esp_err_to_name(esp_ldo_acquire_channel(&lc, &vo4)));
    vTaskDelay(pdMS_TO_TICKS(10));

    uint64_t mask = 0;
    for (size_t i = 0; i < NKEYS; i++) {
        mask |= BIT64(KEYS[i].pin);
    }
    gpio_config_t in = { .pin_bit_mask = mask, .mode = GPIO_MODE_INPUT,
                         .pull_up_en = GPIO_PULLUP_ENABLE };
    gpio_config(&in);
    int was[NKEYS];
    for (size_t i = 0; i < NKEYS; i++) {
        was[i] = gpio_get_level(KEYS[i].pin);
    }
    printf("ready: press each button, turn the encoder\n");
    for (;;) {
        for (size_t i = 0; i < NKEYS; i++) {
            int v = gpio_get_level(KEYS[i].pin);
            if (v != was[i]) {
                was[i] = v;
                printf("%s (GPIO %d): %d\n", KEYS[i].name, KEYS[i].pin, v);
            }
        }
        vTaskDelay(pdMS_TO_TICKS(5));
    }
}
