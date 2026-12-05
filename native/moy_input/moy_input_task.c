// moy_input's board half: the bus adapter, the pins and ISRs, and the input
// task. moy_drivers.h has the drivers; this file is what a board selects them
// with, its pins from board.toml's rows (board_config.hw_defines) and the rest
// from its mpconfigboard.h:
//
//   MOY_INPUT_KBD_TDECK            the T-Deck's C3 keyboard on the kernel's bus
//   MOY_HW_TRACKBALL_UP/_DOWN/_LEFT/_RIGHT, MOY_HW_TRACKBALL_CLICK
//                                  the trackball's pulse pins and its click
//   MOY_INPUT_PAD3                 the Faces Gamepad3 on the kernel's bus, its
//                                  IRQ the i2c0 row's MOY_HW_I2C0_PAD_INT
//   MOY_INPUT_TOUCH_KIND           MOY_TOUCH_GT911, _GSL3680, _AXS or _FT6X36, and its
//     _ADDR, _YX, _CLEAR_FIRST, _SWAP, _FLIP_X, _FLIP_Y, _RAW_W, _RAW_H,
//     _RAW_X0, _RAW_Y0, _EDGE_W, _EDGE_H, _EDGES, _EXTRAPOLATE, _HOLD_MS, _FW and _FW_LEN (the GSL3680's
//     firmware), the palm rejection's _SMALL, _LARGE (the chip's size
//     unit) and _NEAR (px), measured per board, none where undefined
//     (moy_touch.h), and THE HAND's _HAND_BOUNCE_MS, _HAND_QUIET_MS,
//     _HAND_NEAR (px), _HAND_BOUNCES and _HAND_CROWD, off where undefined;
//     its pins are the i2c0 row's MOY_HW_I2C0_TOUCH_INT (the
//     GT911's gate, or the GSL's address strap) and _TOUCH_RST
//   MOY_INPUT_TASK                 the drivers' passes run on a core-0 task of
//                                  MOY_INPUT_TASK_STACK bytes, one per kick;
//                                  without it a kick runs the pass inline
//
// The task exists for the T-Deck (#69): its keyboard clock-stretches for tens
// of milliseconds on a bus it shares with the GT911, and a stall must block
// this task, never a frame. A board without it pays no stack.
//
// The ISRs are IRAM and touch only their counters, which are internal RAM.
// The VM's soft reset sweeps only the pins a Python handler holds
// (moy_kernel.c), so these survive it, and so does the task.

#include "moy_tasks.h"

#include "moy_platform.h"

#include "py/mpconfig.h"

#include "moy_drivers.h"

#if defined(MOY_ON_BOARD) && (defined(MOY_INPUT_KBD_TDECK) || defined(MOY_INPUT_TOUCH_KIND) \
    || defined(MOY_HW_TRACKBALL_UP) || defined(MOY_INPUT_PAD3))

#include <string.h>

#include "driver/gpio.h"
#include "esp_attr.h"
#include "esp_rom_sys.h"
#include "esp_task.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/task.h"

#include "moy_bus.h"

// -- the bus -----------------------------------------------------------------------

#define BUS_TIMEOUT_MS 50

static uint8_t dev_of(uint8_t addr, uint8_t *dev) {
    return moy_bus_add(addr, BUS_TIMEOUT_MS, dev) == MOY_BUS_OK;
}

static int bus_write(void *ctx, uint8_t addr, const uint8_t *src, size_t n) {
    (void)ctx;
    uint8_t d;
    return dev_of(addr, &d) && moy_bus_write(d, src, n) == MOY_BUS_OK ? 0 : -1;
}

static int bus_read(void *ctx, uint8_t addr, uint8_t *dst, size_t n) {
    (void)ctx;
    uint8_t d;
    return dev_of(addr, &d) && moy_bus_read(d, dst, n) == MOY_BUS_OK ? 0 : -1;
}

static int bus_write_read(void *ctx, uint8_t addr, const uint8_t *src, size_t ns, uint8_t *dst,
                          size_t nd) {
    (void)ctx;
    uint8_t d;
    return dev_of(addr, &d) && moy_bus_write_read(d, src, ns, dst, nd) == MOY_BUS_OK ? 0 : -1;
}

static uint32_t bus_ms(void *ctx) {
    (void)ctx;
    return (uint32_t)(moy_now_us() / 1000) & (MOY_INPUT_TICKS_PERIOD - 1u);
}

static uint32_t bus_us(void *ctx) {
    (void)ctx;
    return (uint32_t)moy_now_us();
}

static void bus_sleep(void *ctx, uint32_t ms) {
    (void)ctx;
    vTaskDelay(moy_drv_sleep_ticks(ms, portTICK_PERIOD_MS));
}

static const moy_i2c_t s_bus = {
    bus_write, bus_read, bus_write_read, bus_ms, bus_us, bus_sleep, NULL,
};

// -- the devices -------------------------------------------------------------------

#ifdef MOY_INPUT_KBD_TDECK
static moy_kbd_t s_kbd;
static bool s_kbd_up;
#endif

#ifdef MOY_INPUT_PAD3
static moy_pad3_t s_pad;
static bool s_pad_up;
#endif

#ifdef MOY_INPUT_TOUCH_KIND
static moy_touchdev_t s_touch;
static bool s_touch_up;
#ifdef MOY_INPUT_TOUCH_FW
#include "lib/uzlib/uzlib.h"
#include "moy_kmem.h"
extern const uint8_t MOY_INPUT_TOUCH_FW[];
extern const size_t MOY_INPUT_TOUCH_FW_LEN;
extern const size_t MOY_INPUT_TOUCH_FW_PAGES;

// The board's firmware, raw deflate (tools/gen_gsl_fw.py), inflated with the
// image's uzlib into a PSRAM block of its MOY_GSL_PAGE-byte pages, which the
// bring-up frees: NULL when it does not inflate to exactly them. The block
// has a byte over, which the call that finds the end may write.
static uint8_t *touch_fw(size_t *n) {
    *n = MOY_INPUT_TOUCH_FW_PAGES * MOY_GSL_PAGE;
    uint8_t *out = moy_kalloc(*n + 1u, MOY_KMEM_PSRAM);
    uzlib_uncomp_t *z = moy_kalloc(sizeof(*z), MOY_KMEM_PSRAM);
    int st = UZLIB_DATA_ERROR;
    if (out != NULL && z != NULL) {
        uzlib_uncompress_init(z, NULL, 0);
        z->source = MOY_INPUT_TOUCH_FW;
        z->source_limit = MOY_INPUT_TOUCH_FW + MOY_INPUT_TOUCH_FW_LEN;
        z->source_read_cb = NULL;
        z->dest_start = z->dest = out;
        z->dest_limit = out + *n;
        do {
            st = uzlib_uncompress(z);
        } while (st == UZLIB_OK && z->dest < z->dest_limit);
        st = z->dest == z->dest_limit ? uzlib_uncompress(z) : UZLIB_DATA_ERROR;
    }
    moy_kfree(z);
    if (st != UZLIB_DONE) {
        moy_kfree(out);
        *n = 0;
        return NULL;
    }
    return out;
}
#endif
#endif

#ifdef MOY_HW_TRACKBALL_UP
static moy_ball_t s_ball;
static bool s_ball_up;
static const int8_t BALL_PINS[4] = {
    MOY_HW_TRACKBALL_UP, MOY_HW_TRACKBALL_DOWN, MOY_HW_TRACKBALL_LEFT, MOY_HW_TRACKBALL_RIGHT,
};

static void IRAM_ATTR ball_isr(void *arg) {
    s_ball.counts[(uintptr_t)arg]++;
}
#endif

// The GT911's INT gates its reads; the GSL3680 takes INT as its address strap,
// and the AXS15231B's is not read.
#if defined(MOY_INPUT_TOUCH_KIND) && MOY_INPUT_TOUCH_KIND == 1 && defined(MOY_HW_I2C0_TOUCH_INT)
static void IRAM_ATTR touch_int_isr(void *arg) {
    (void)arg;
    s_touch.int_count++;
}
#define TOUCH_INT_GATE 1
#endif

static bool s_isr_service;

static bool isr_service(void) {
    if (!s_isr_service) {
        esp_err_t e = gpio_install_isr_service(0);
        s_isr_service = e == ESP_OK || e == ESP_ERR_INVALID_STATE;
    }
    return s_isr_service;
}

bool moy_input_board_owns_pin(int gpio) {
    #ifdef MOY_HW_TRACKBALL_UP
    if (s_ball_up) {
        for (int i = 0; i < 4; i++) {
            if (BALL_PINS[i] == gpio) {
                return true;
            }
        }
    }
    #endif
    #ifdef TOUCH_INT_GATE
    if (s_touch.gate && gpio == MOY_HW_I2C0_TOUCH_INT) {
        return true;
    }
    #endif
    #if defined(MOY_INPUT_PAD3) && defined(MOY_HW_I2C0_PAD_INT)
    if (s_pad.gate && gpio == MOY_HW_I2C0_PAD_INT) {
        return true;
    }
    #endif
    (void)gpio;
    return false;
}

// -- the task ----------------------------------------------------------------------

static void one_pass(void) {
    #ifdef MOY_INPUT_KBD_TDECK
    if (s_kbd_up) {
        moy_kbd_pass(&s_kbd, &s_bus);
    }
    #endif
    #ifdef MOY_INPUT_TOUCH_KIND
    if (s_touch_up) {
        moy_touchdev_pass(&s_touch, &s_bus);
    }
    #endif
    #ifdef MOY_INPUT_PAD3
    if (s_pad_up) {
        #ifdef MOY_HW_I2C0_PAD_INT
        s_pad.int_low = gpio_get_level(MOY_HW_I2C0_PAD_INT) == 0;
        #endif
        moy_pad3_pass(&s_pad, &s_bus);
    }
    #endif
}

#ifdef MOY_INPUT_TASK
static TaskHandle_t s_task;

static void input_task(void *arg) {
    (void)arg;
    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        one_pass();
    }
}

static void task_up(void) {
    if (s_task == NULL) {
        moy_task_spawn(MOY_TASK_INPUT, input_task, NULL, &s_task);
    }
}

uint32_t moy_input_board_stack_free(void) {
    return s_task ? (uint32_t)uxTaskGetStackHighWaterMark(s_task) : 0;
}
#else
static void task_up(void) {
}

uint32_t moy_input_board_stack_free(void) {
    return 0;
}
#endif

void moy_input_board_kick(void) {
    #ifdef MOY_INPUT_TASK
    if (s_task != NULL) {
        xTaskNotifyGive(s_task);
    }
    #else
    one_pass();
    #endif
}

// -- bring-up ----------------------------------------------------------------------

bool moy_input_board_kbd(moy_kbd_t **k) {
    #ifdef MOY_INPUT_KBD_TDECK
    if (!s_kbd_up) {
        moy_input_t *t = moy_input_kernel();
        uint32_t h;
        if (t == NULL || moy_input_source(t, "kbd", 0, &h) != MOY_INPUT_OK) {
            return false;
        }
        moy_kbd_init(&s_kbd, &s_bus, t, h);
        s_kbd_up = true;
        task_up();
    }
    *k = &s_kbd;
    return true;
    #else
    (void)k;
    return false;
    #endif
}

bool moy_input_board_pad3(moy_pad3_t **p) {
    #ifdef MOY_INPUT_PAD3
    if (!s_pad_up) {
        moy_input_t *t = moy_input_kernel();
        uint32_t h;
        if (t == NULL || moy_input_source(t, "pad", 0, &h) != MOY_INPUT_OK) {
            return false;
        }
        moy_pad3_init(&s_pad, t, h);
        moy_pad3_probe(&s_pad, &s_bus);
        #ifdef MOY_HW_I2C0_PAD_INT
        gpio_config_t io = {
            .pin_bit_mask = 1ULL << MOY_HW_I2C0_PAD_INT,
            .mode = GPIO_MODE_INPUT,
            .pull_up_en = GPIO_PULLUP_ENABLE,
            .intr_type = GPIO_INTR_DISABLE,
        };
        s_pad.gate = gpio_config(&io) == ESP_OK;
        #endif
        s_pad_up = true;
        task_up();
    }
    *p = &s_pad;
    return true;
    #else
    (void)p;
    return false;
    #endif
}

#if defined(MOY_INPUT_TOUCH_KIND) && defined(MOY_INPUT_TOUCH_FW)
// The GSL3680's reset: INT low across the pulse picks address 0x40, and INT is
// released to an input with its pull-up once the firmware runs.
static void gsl_reset(void *ctx, bool before) {
    (void)ctx;
    if (before) {
        gpio_reset_pin(MOY_HW_I2C0_TOUCH_INT);
        gpio_set_direction(MOY_HW_I2C0_TOUCH_INT, GPIO_MODE_OUTPUT);
        gpio_set_level(MOY_HW_I2C0_TOUCH_INT, 0);
        gpio_set_level(MOY_HW_I2C0_TOUCH_RST, 0);
        bus_sleep(NULL, 20);
        gpio_set_level(MOY_HW_I2C0_TOUCH_RST, 1);
        bus_sleep(NULL, 20);
    } else {
        gpio_set_direction(MOY_HW_I2C0_TOUCH_INT, GPIO_MODE_INPUT);
        gpio_set_pull_mode(MOY_HW_I2C0_TOUCH_INT, GPIO_PULLUP_ONLY);
    }
}
#endif

#ifndef MOY_INPUT_TOUCH_ADDR
#define MOY_INPUT_TOUCH_ADDR 0
#endif
#ifndef MOY_INPUT_TOUCH_HOLD_MS
#define MOY_INPUT_TOUCH_HOLD_MS MOY_TOUCH_HOLD_MS
#endif
#ifndef MOY_INPUT_TOUCH_EXTRAPOLATE
#define MOY_INPUT_TOUCH_EXTRAPOLATE 0
#endif
#ifndef MOY_INPUT_TOUCH_RAW_W
#define MOY_INPUT_TOUCH_RAW_W 0
#define MOY_INPUT_TOUCH_RAW_H 0
#endif
#ifndef MOY_INPUT_TOUCH_RAW_X0
#define MOY_INPUT_TOUCH_RAW_X0 0
#define MOY_INPUT_TOUCH_RAW_Y0 0
#endif
#ifndef MOY_INPUT_TOUCH_EDGE_W
#define MOY_INPUT_TOUCH_EDGE_W 0
#define MOY_INPUT_TOUCH_EDGE_H 0
#define MOY_INPUT_TOUCH_EDGES {{{0}}}
#endif

bool moy_input_board_touch(moy_touchdev_t **d, int32_t w, int32_t h) {
    #ifdef MOY_INPUT_TOUCH_KIND
    if (!s_touch_up) {
        moy_touch_map_t m = {
            .w = w, .h = h,
            .raw_w = MOY_INPUT_TOUCH_RAW_W, .raw_h = MOY_INPUT_TOUCH_RAW_H,
            .raw_x0 = MOY_INPUT_TOUCH_RAW_X0, .raw_y0 = MOY_INPUT_TOUCH_RAW_Y0,
            .swap = MOY_INPUT_TOUCH_SWAP, .flip_x = MOY_INPUT_TOUCH_FLIP_X,
            .flip_y = MOY_INPUT_TOUCH_FLIP_Y,
            .edge_w = MOY_INPUT_TOUCH_EDGE_W, .edge_h = MOY_INPUT_TOUCH_EDGE_H,
            .edges = MOY_INPUT_TOUCH_EDGES,
        };
        moy_touchdev_init(&s_touch, MOY_INPUT_TOUCH_KIND, MOY_INPUT_TOUCH_ADDR, &m,
                          MOY_INPUT_TOUCH_EXTRAPOLATE, 0.5f, MOY_INPUT_TOUCH_HOLD_MS);
        #ifdef MOY_INPUT_TOUCH_YX
        s_touch.yx = true;
        #endif
        #ifdef MOY_INPUT_TOUCH_LARGE
        s_touch.set.palm.small = MOY_INPUT_TOUCH_SMALL;
        s_touch.set.palm.large = MOY_INPUT_TOUCH_LARGE;
        s_touch.set.palm.near = MOY_INPUT_TOUCH_NEAR;
        #endif
        #ifdef MOY_INPUT_TOUCH_HAND_BOUNCE_MS
        s_touch.set.hand.bounce_ms = MOY_INPUT_TOUCH_HAND_BOUNCE_MS;
        s_touch.set.hand.quiet_ms = MOY_INPUT_TOUCH_HAND_QUIET_MS;
        s_touch.set.hand.near = MOY_INPUT_TOUCH_HAND_NEAR;
        s_touch.set.hand.bounces = MOY_INPUT_TOUCH_HAND_BOUNCES;
        s_touch.set.hand.crowd = MOY_INPUT_TOUCH_HAND_CROWD;
        #endif
        #ifdef MOY_INPUT_TOUCH_CLEAR_FIRST
        s_touch.clear_first = true;
        #endif
        #ifdef MOY_INPUT_TOUCH_FW
        uint8_t *fw = touch_fw(&s_touch.fw_len);
        s_touch.fw = fw;
        gpio_reset_pin(MOY_HW_I2C0_TOUCH_RST);
        gpio_set_direction(MOY_HW_I2C0_TOUCH_RST, GPIO_MODE_OUTPUT);
        gpio_set_level(MOY_HW_I2C0_TOUCH_RST, 1);
        #endif
        moy_touchdev_probe(&s_touch, &s_bus);
        #ifdef MOY_INPUT_TOUCH_FW
        if (fw != NULL) {
            moy_gsl_init(&s_touch, &s_bus, gsl_reset, NULL);
        }
        s_touch.fw = NULL;
        s_touch.fw_len = 0;
        moy_kfree(fw);
        #endif
        #ifdef TOUCH_INT_GATE
        if (s_touch.available && isr_service()) {
            gpio_config_t io = {
                .pin_bit_mask = 1ULL << MOY_HW_I2C0_TOUCH_INT,
                .mode = GPIO_MODE_INPUT,
                .intr_type = GPIO_INTR_ANYEDGE,
            };
            if (gpio_config(&io) == ESP_OK
                && gpio_isr_handler_add(MOY_HW_I2C0_TOUCH_INT, touch_int_isr, NULL) == ESP_OK) {
                s_touch.gate = true;
            }
        }
        #endif
        s_touch_up = true;
        task_up();
    }
    *d = &s_touch;
    return true;
    #else
    (void)d;
    (void)w;
    (void)h;
    return false;
    #endif
}

bool moy_input_board_ball(moy_ball_t **b, bool *click) {
    #ifdef MOY_HW_TRACKBALL_UP
    if (!s_ball_up) {
        if (!isr_service()) {
            return false;
        }
        for (uintptr_t i = 0; i < 4; i++) {
            gpio_config_t io = {
                .pin_bit_mask = 1ULL << BALL_PINS[i],
                .mode = GPIO_MODE_INPUT,
                .pull_up_en = GPIO_PULLUP_ENABLE,
                .intr_type = GPIO_INTR_NEGEDGE,
            };
            gpio_config(&io);
            gpio_isr_handler_add(BALL_PINS[i], ball_isr, (void *)i);
        }
        gpio_config_t io = {
            .pin_bit_mask = 1ULL << MOY_HW_TRACKBALL_CLICK,
            .mode = GPIO_MODE_INPUT,
            .pull_up_en = GPIO_PULLUP_ENABLE,
        };
        gpio_config(&io);
        s_ball_up = true;
    }
    *b = &s_ball;
    *click = gpio_get_level(MOY_HW_TRACKBALL_CLICK) == 0;
    return true;
    #else
    (void)b;
    (void)click;
    return false;
    #endif
}

#else

bool moy_input_board_kbd(moy_kbd_t **k) {
    (void)k;
    return false;
}

bool moy_input_board_touch(moy_touchdev_t **d, int32_t w, int32_t h) {
    (void)d;
    (void)w;
    (void)h;
    return false;
}

bool moy_input_board_ball(moy_ball_t **b, bool *click) {
    (void)b;
    (void)click;
    return false;
}

bool moy_input_board_pad3(moy_pad3_t **p) {
    (void)p;
    return false;
}

void moy_input_board_kick(void) {
}

bool moy_input_board_owns_pin(int gpio) {
    (void)gpio;
    return false;
}

uint32_t moy_input_board_stack_free(void) {
    return 0;
}

#endif
