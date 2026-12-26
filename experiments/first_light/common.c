#include "common.h"

#include <stdarg.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "driver/gpio.h"
#include "esp_chip_info.h"
#include "esp_clk_tree.h"
#include "esp_flash.h"
#include "esp_heap_caps.h"
#include "esp_psram.h"
#include "esp_rom_sys.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "moy_kmem.h"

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

static char s_said[1024];

void first_say(const char *fmt, ...) {
    size_t at = strlen(s_said);
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(s_said + at, sizeof s_said - at, fmt, ap);
    va_end(ap);
    printf("%s", s_said + at);
}

void first_say_the_board(const char *board, char *line, size_t n) {
    esp_chip_info_t c;
    esp_chip_info(&c);
    uint32_t flash = 0, hz = 0;
    esp_flash_get_size(NULL, &flash);
    esp_clk_tree_src_get_freq_hz(SOC_MOD_CLK_CPU, ESP_CLK_TREE_SRC_FREQ_PRECISION_EXACT, &hz);
    unsigned psram = esp_psram_is_initialized() ? (unsigned)(esp_psram_get_size() >> 20) : 0;
    first_say("\nMoybyte first light: %s\n", board);
    first_say("chip: %s v%d.%d, %d cores, %u MHz\n", CONFIG_IDF_TARGET, c.revision / 100,
           c.revision % 100, c.cores, (unsigned)(hz / 1000000));
    first_say("flash: %u MB\npsram: %u MB\ninternal free: %u KB\n", (unsigned)(flash >> 20), psram,
           (unsigned)(heap_caps_get_free_size(MALLOC_CAP_INTERNAL) >> 10));
    snprintf(line, n, "v%d.%d, %u MB, %u MB", c.revision / 100, c.revision % 100,
             (unsigned)(flash >> 20), psram);
}

i2c_master_bus_handle_t first_bus(int sda, int scl) {
    i2c_master_bus_handle_t bus;
    i2c_master_bus_config_t bc = {
        .i2c_port = -1, .sda_io_num = sda, .scl_io_num = scl,
        .clk_source = I2C_CLK_SRC_DEFAULT, .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = true,
    };
    if (i2c_new_master_bus(&bc, &bus) != ESP_OK) {
        first_say("i2c: no bus\n");
        return NULL;
    }
    first_say("i2c:");
    for (int a = 0x08; a < 0x78; a++) {
        if (i2c_master_probe(bus, a, 20) == ESP_OK) {
            first_say(" 0x%02x", a);
        }
    }
    first_say("\n");
    return bus;
}

void first_watch(const first_key_t *keys, size_t n, void (*pressed)(size_t i)) {
    int was[16];
    n = n > 16 ? 16 : n;
    for (size_t i = 0; i < n; i++) {
        gpio_config_t in = { .pin_bit_mask = BIT64(keys[i].pin), .mode = GPIO_MODE_INPUT,
                             .pull_up_en = GPIO_PULLUP_ENABLE };
        gpio_config(&in);
        esp_rom_delay_us(20);
        was[i] = gpio_get_level(keys[i].pin);
    }
    first_say("ready: press each button\n");
    bool moved = false;
    for (int turn = 1;; turn++) {
        if (!moved && turn % 2000 == 0) {
            printf("%s", s_said);
        }
        for (size_t i = 0; i < n; i++) {
            int v = gpio_get_level(keys[i].pin);
            if (v != was[i]) {
                was[i] = v;
                moved = true;
                printf("%s (GPIO %d): %d\n", keys[i].name, keys[i].pin, v);
                if (v == 0 && pressed != NULL) {
                    pressed(i);
                }
            }
        }
        vTaskDelay(pdMS_TO_TICKS(2));
    }
}
