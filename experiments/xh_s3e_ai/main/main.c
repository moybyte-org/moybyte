// The XH-S3E-AI's first light: what the board is, on its USB port, and Moy on
// its OLED; then each button, a quiet note, the microphone's level and the
// LED. No radio, nothing written to flash.
//
// Pins: README.md beside this folder, which says where each is from.

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "driver/gpio.h"
#include "driver/i2s_std.h"
#include "driver/rmt_tx.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_ssd1306.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "common.h"
#include "oled.h"

enum {
    PIN_SDA = 41, PIN_SCL = 42, OLED_ADDR = 0x3c,
    PIN_MIC_WS = 4, PIN_MIC_SCK = 5, PIN_MIC_DIN = 6,
    PIN_SPK_DOUT = 7, PIN_SPK_BCLK = 15, PIN_SPK_WS = 16, PIN_AMP = 17,
    PIN_LED = 48,
    RATE = 16000,
};

enum { KEY_BOOT, KEY_UP, KEY_DOWN };
static const first_key_t KEYS[] = {
    { 0, "IO0" }, { 40, "+" }, { 39, "-" }, { 43, "header TXD" }, { 47, "GPIO 47" },
};

static void light_the_screen(i2c_master_bus_handle_t bus, const char *line) {
    esp_lcd_panel_io_handle_t io;
    esp_lcd_panel_io_i2c_config_t ioc = {
        .dev_addr = OLED_ADDR, .scl_speed_hz = 400 * 1000, .control_phase_bytes = 1,
        .dc_bit_offset = 6, .lcd_cmd_bits = 8, .lcd_param_bits = 8,
    };
    esp_lcd_panel_handle_t panel;
    esp_lcd_panel_ssd1306_config_t ssd = { .height = OLED_H };
    esp_lcd_panel_dev_config_t pc = { .reset_gpio_num = -1, .bits_per_pixel = 1,
                                      .vendor_config = &ssd };
    static uint8_t pages[OLED_W * OLED_H / 8];
    int bad = oled_picture(pages, line);
    esp_err_t e = esp_lcd_new_panel_io_i2c(bus, &ioc, &io);
    e = e ? e : esp_lcd_new_panel_ssd1306(io, &pc, &panel);
    e = e ? e : esp_lcd_panel_reset(panel);
    e = e ? e : esp_lcd_panel_init(panel);
    e = e ? e : esp_lcd_panel_draw_bitmap(panel, 0, 0, OLED_W, OLED_H, pages);
    e = e ? e : esp_lcd_panel_disp_on_off(panel, true);
    first_say("screen: %s, %d draws failed\n", esp_err_to_name(e), bad);
}

// A quarter of a second of A at a twentieth of full scale, in both channels.
static void note(void) {
    i2s_chan_handle_t tx;
    i2s_chan_config_t cc = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_1, I2S_ROLE_MASTER);
    i2s_std_config_t sc = {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(RATE),
        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT,
                                                        I2S_SLOT_MODE_STEREO),
        .gpio_cfg = { .mclk = -1, .bclk = PIN_SPK_BCLK, .ws = PIN_SPK_WS, .dout = PIN_SPK_DOUT,
                      .din = -1 },
    };
    esp_err_t e = i2s_new_channel(&cc, &tx, NULL);
    if (e == ESP_OK) {
        e = i2s_channel_init_std_mode(tx, &sc);
        e = e ? e : i2s_channel_enable(tx);
        gpio_set_level(PIN_AMP, 1);
        const int n = RATE / 4;
        int16_t f[2 * 80];
        for (int at = 0; e == ESP_OK && at < n + RATE / 10; at += 80) {
            for (int i = 0; i < 80; i++) {
                int t = at + i, edge = t < n - t ? t : n - t;
                float env = edge <= 0 ? 0.f : edge < 400 ? edge / 400.f : 1.f;
                f[2 * i] = f[2 * i + 1] =
                    (int16_t)(1600.f * env * sinf(6.2831853f * 440.f * t / RATE));
            }
            size_t put;
            e = i2s_channel_write(tx, f, sizeof f, &put, 1000);
        }
        gpio_set_level(PIN_AMP, 0);
        i2s_channel_disable(tx);
        i2s_del_channel(tx);
    }
    printf("note: %s\n", esp_err_to_name(e));
}

// A second of the microphone: each channel's loudest sample and its mean
// distance from its own middle, of 24 bits. A pin nothing drives reads 0, or
// the same whatever you say to it.
static void listen(void) {
    i2s_chan_handle_t rx;
    i2s_chan_config_t cc = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
    i2s_std_config_t sc = {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(RATE),
        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_32BIT,
                                                        I2S_SLOT_MODE_STEREO),
        .gpio_cfg = { .mclk = -1, .bclk = PIN_MIC_SCK, .ws = PIN_MIC_WS, .dout = -1,
                      .din = PIN_MIC_DIN },
    };
    static int32_t f[2 * 160];
    int32_t mid[2] = { 0, 0 }, top[2] = { 0, 0 };
    int64_t sum[2] = { 0, 0 };
    int n = 0;
    esp_err_t e = i2s_new_channel(&cc, NULL, &rx);
    if (e == ESP_OK) {
        e = i2s_channel_init_std_mode(rx, &sc);
        e = e ? e : i2s_channel_enable(rx);
        printf("listening for a second\n");
        for (int at = 0; e == ESP_OK && at < RATE * 5 / 4; at += 160) {
            size_t got = 0;
            e = i2s_channel_read(rx, f, sizeof f, &got, 1000);
            for (size_t i = 0; i < got / 4; i++) {
                int c = i & 1;
                int32_t v = f[i] >> 8;
                mid[c] += (v - mid[c]) / 64;
                if (at < RATE / 4) {        // it settles
                    continue;
                }
                int32_t d = abs(v - mid[c]);
                top[c] = d > top[c] ? d : top[c];
                sum[c] += d;
                n += c;
            }
        }
        i2s_channel_disable(rx);
        i2s_del_channel(rx);
    }
    n = n ? n : 1;
    printf("microphone: %s, left top %ld mean %ld, right top %ld mean %ld\n", esp_err_to_name(e),
           (long)top[0], (long)(sum[0] / n), (long)top[1], (long)(sum[1] / n));
}

// The LED (a WS2812 by its look): off, red, green, blue, each dim.
static void next_colour(void) {
    static rmt_channel_handle_t ch;
    static rmt_encoder_handle_t enc;
    static int turn;
    if (ch == NULL) {
        rmt_tx_channel_config_t tc = { .gpio_num = PIN_LED, .clk_src = RMT_CLK_SRC_DEFAULT,
                                       .resolution_hz = 10000000, .mem_block_symbols = 48,
                                       .trans_queue_depth = 1 };
        rmt_bytes_encoder_config_t bc = {
            .bit0 = { .level0 = 1, .duration0 = 3, .level1 = 0, .duration1 = 9 },
            .bit1 = { .level0 = 1, .duration0 = 9, .level1 = 0, .duration1 = 3 },
            .flags.msb_first = 1,
        };
        ESP_ERROR_CHECK(rmt_new_tx_channel(&tc, &ch));
        ESP_ERROR_CHECK(rmt_new_bytes_encoder(&bc, &enc));
        ESP_ERROR_CHECK(rmt_enable(ch));
    }
    static const char *const NAMES[] = { "off", "red", "green", "blue" };
    static const uint8_t GRB[][3] = { { 0, 0, 0 }, { 0, 10, 0 }, { 10, 0, 0 }, { 0, 0, 10 } };
    turn = (turn + 1) % 4;
    rmt_transmit_config_t t = { 0 };
    rmt_transmit(ch, enc, GRB[turn], 3, &t);
    rmt_tx_wait_all_done(ch, 100);
    printf("led: %s\n", NAMES[turn]);
}

static void pressed(size_t key) {
    switch (key) {
    case KEY_BOOT: next_colour(); break;
    case KEY_UP: note(); break;
    case KEY_DOWN: listen(); break;
    default: break;
    }
}

void app_main(void) {
    gpio_config_t out = { .pin_bit_mask = BIT64(PIN_AMP), .mode = GPIO_MODE_OUTPUT };
    gpio_set_level(PIN_AMP, 0);
    gpio_config(&out);
    char line[48];
    first_say_the_board("XH-S3E-AI", line, sizeof line);
    i2c_master_bus_handle_t bus = first_bus(PIN_SDA, PIN_SCL);
    if (bus != NULL) {
        light_the_screen(bus, line);
    }
    first_watch(KEYS, sizeof KEYS / sizeof KEYS[0], pressed);
}
