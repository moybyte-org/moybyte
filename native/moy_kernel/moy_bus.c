// moy_bus: the kernel's I2C master bus. moy_bus.h has the contract.

#include "moy_platform.h"

#include "moy_bus.h"

#ifdef MOY_ON_BOARD
#include "py/mpconfig.h"        // MOY_HAS_I2C0_SDA: the board has the i2c0 row
#endif

#if defined(MOY_ON_BOARD) && defined(MOY_HAS_I2C0_SDA)

#include <stdbool.h>
#include <stdio.h>

#include "driver/gpio.h"
#include "driver/i2c.h"
#include "esp_rom_sys.h"
#include "esp_clk_tree.h"
#include "freertos/FreeRTOS.h"
#include "hal/i2c_ll.h"
#include "moy_board.h"
#include "freertos/semphr.h"

typedef struct {
    uint8_t addr;
    TickType_t timeout;
} moy_bus_dev_t;

static moy_bus_dev_t s_dev[MOY_BUS_DEVICES];
static uint8_t s_ndev;
static bool s_up;
static portMUX_TYPE s_lock = portMUX_INITIALIZER_UNLOCKED;

static i2c_port_t s_port;

// THE BUS AT START. A reset is the SoC's, never its devices': one that lands
// in a transfer (a panic, a watchdog, a cable reset) leaves the device that
// was sending holding SDA low, waiting for clocks that never come. The driver
// reads that as a busy bus and resets its FSM and clears the bus inside its
// first transfer, a path that can stall the core it runs on until the
// interrupt watchdog resets the board, mid-transfer again, boot after boot.
// So before the driver has the pins, the bus is let go by hand: clocks until
// SDA reads high (nine at most, a byte and its ack), then a STOP, and a line
// that says so. A bus that is idle gets no clock.
#define BUS_HALF_US 5

static void bus_free(int sda, int scl) {
    if (sda < 0 || scl < 0) {
        return;
    }
    gpio_config_t io = {
        .pin_bit_mask = (1ULL << sda) | (1ULL << scl),
        .mode = GPIO_MODE_INPUT_OUTPUT_OD,
        .pull_up_en = GPIO_PULLUP_ENABLE,
    };
    gpio_set_level(sda, 1);
    gpio_set_level(scl, 1);
    if (gpio_config(&io) != ESP_OK) {
        return;
    }
    esp_rom_delay_us(BUS_HALF_US);
    if (gpio_get_level(sda) && gpio_get_level(scl)) {
        return;
    }
    int clocks = 0;
    while (!gpio_get_level(sda) && clocks < 9) {
        gpio_set_level(scl, 0);
        esp_rom_delay_us(BUS_HALF_US);
        gpio_set_level(scl, 1);
        esp_rom_delay_us(BUS_HALF_US);
        clocks++;
    }
    gpio_set_level(scl, 0);
    esp_rom_delay_us(BUS_HALF_US);
    gpio_set_level(sda, 0);
    esp_rom_delay_us(BUS_HALF_US);
    gpio_set_level(scl, 1);
    esp_rom_delay_us(BUS_HALF_US);
    gpio_set_level(sda, 1);
    esp_rom_delay_us(BUS_HALF_US);
    printf("KERNEL i2c bus held at start: %d clocks, sda=%d scl=%d\n", clocks,
           gpio_get_level(sda), gpio_get_level(scl));
}

// The profile's bus (moy_board.h), read once: its port, clock and stretch,
// its pins the i2c0 row's.
static int bus_up(void) {
    if (s_up) {
        return MOY_BUS_OK;
    }
    const moy_board_t *b = moy_board();
    if (b->bus.port < 0) {
        return MOY_BUS_NONE;
    }
    s_port = (i2c_port_t)b->bus.port;
    bus_free(moy_board_pin("i2c0", "sda"), moy_board_pin("i2c0", "scl"));
    i2c_config_t conf = {
        .mode = I2C_MODE_MASTER,
        .sda_io_num = moy_board_pin("i2c0", "sda"),
        .scl_io_num = moy_board_pin("i2c0", "scl"),
        .sda_pullup_en = GPIO_PULLUP_ENABLE,
        .scl_pullup_en = GPIO_PULLUP_ENABLE,
        .master.clk_speed = b->bus.hz,
    };
    if (i2c_param_config(s_port, &conf) != ESP_OK) {
        return MOY_BUS_ERR;
    }
    if (b->bus.stretch_us != 0) {
        uint32_t sclk = 0;
        esp_clk_tree_src_get_freq_hz(I2C_CLK_SRC_DEFAULT, ESP_CLK_TREE_SRC_FREQ_PRECISION_APPROX, &sclk);
        int to = i2c_ll_calculate_timeout_us_to_reg_val(sclk, b->bus.stretch_us);
        i2c_set_timeout(s_port, to > I2C_LL_MAX_TIMEOUT ? I2C_LL_MAX_TIMEOUT : to);
    }
    if (i2c_driver_install(s_port, I2C_MODE_MASTER, 0, 0, 0) != ESP_OK) {
        return MOY_BUS_ERR;
    }
    s_up = true;
    return MOY_BUS_OK;
}

int moy_bus_add(uint8_t addr, uint32_t timeout_ms, uint8_t *dev) {
    int r = bus_up();
    if (r != MOY_BUS_OK) {
        return r;
    }
    TickType_t t = pdMS_TO_TICKS(timeout_ms);
    portENTER_CRITICAL(&s_lock);
    for (uint8_t i = 0; i < s_ndev; i++) {
        if (s_dev[i].addr == addr) {
            s_dev[i].timeout = t;
            portEXIT_CRITICAL(&s_lock);
            *dev = i;
            return MOY_BUS_OK;
        }
    }
    if (s_ndev == MOY_BUS_DEVICES) {
        portEXIT_CRITICAL(&s_lock);
        return MOY_BUS_FULL;
    }
    s_dev[s_ndev].addr = addr;
    s_dev[s_ndev].timeout = t;
    *dev = s_ndev++;
    portEXIT_CRITICAL(&s_lock);
    return MOY_BUS_OK;
}

static const moy_bus_dev_t *dev_of(uint8_t dev) {
    return dev < s_ndev ? &s_dev[dev] : NULL;
}

int moy_bus_write(uint8_t dev, const uint8_t *src, size_t n) {
    const moy_bus_dev_t *d = dev_of(dev);
    if (d == NULL) {
        return MOY_BUS_ERR;
    }
    return i2c_master_write_to_device(s_port, d->addr, src, n, d->timeout)
           == ESP_OK ? MOY_BUS_OK : MOY_BUS_ERR;
}

int moy_bus_read(uint8_t dev, uint8_t *dst, size_t n) {
    const moy_bus_dev_t *d = dev_of(dev);
    if (d == NULL) {
        return MOY_BUS_ERR;
    }
    return i2c_master_read_from_device(s_port, d->addr, dst, n, d->timeout)
           == ESP_OK ? MOY_BUS_OK : MOY_BUS_ERR;
}

int moy_bus_write_read(uint8_t dev, const uint8_t *src, size_t n_src,
                       uint8_t *dst, size_t n_dst) {
    const moy_bus_dev_t *d = dev_of(dev);
    if (d == NULL) {
        return MOY_BUS_ERR;
    }
    return i2c_master_write_read_device(s_port, d->addr, src, n_src,
                                        dst, n_dst, d->timeout)
           == ESP_OK ? MOY_BUS_OK : MOY_BUS_ERR;
}

#else

int moy_bus_add(uint8_t addr, uint32_t timeout_ms, uint8_t *dev) {
    (void)addr;
    (void)timeout_ms;
    (void)dev;
    return MOY_BUS_NONE;
}

int moy_bus_write(uint8_t dev, const uint8_t *src, size_t n) {
    (void)dev;
    (void)src;
    (void)n;
    return MOY_BUS_NONE;
}

int moy_bus_read(uint8_t dev, uint8_t *dst, size_t n) {
    (void)dev;
    (void)dst;
    (void)n;
    return MOY_BUS_NONE;
}

int moy_bus_write_read(uint8_t dev, const uint8_t *src, size_t n_src,
                       uint8_t *dst, size_t n_dst) {
    (void)dev;
    (void)src;
    (void)n_src;
    (void)dst;
    (void)n_dst;
    return MOY_BUS_NONE;
}

#endif
