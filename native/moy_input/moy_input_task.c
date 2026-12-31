// moy_input's board half: the bus adapter, the pins and ISRs, and the input
// task. moy_drivers.h has the drivers; this file is what a board selects them
// with. Which are compiled in is its board.toml's rows (MOY_HAS_<ROW>_<PIN>,
// board_config.hw_defines) and its mpconfigboard.h; their pins and the touch
// controller are its profile (native/moy_kernel/moy_board.h), read at each
// driver's bring-up:
//
//   MOY_INPUT_KBD_TDECK            the T-Deck's C3 keyboard on the kernel's bus
//   trackball {up, down, left, right, click}
//                                  the trackball's pulse pins and its click
//   MOY_INPUT_PAD3                 an M5Stack face on the kernel's bus: a
//                                  Gamepad3 or a Keyboard3, its IRQ the i2c0
//                                  row's pad_int
//   [profile.touch]                the touch controller on the kernel's bus
//                                  (an i2c0 row compiles it): its kind
//                                  (MOY_TOUCH_GT911, _GSL3680, _AXS or
//                                  _FT6X36), address and mapping, and the palm
//                                  rejection's palm_small, palm_large (the
//                                  chip's size unit) and palm_near (px),
//                                  measured per board, none where left out, a
//                                  palm rejected with no stylus too where they
//                                  are (moy_touch.h, `always`); its pins are
//                                  the i2c0 row's touch_int (the GT911's gate,
//                                  or the GSL's address strap) and touch_rst
//   MOY_INPUT_TOUCH_FW, _FW_LEN, _FW_PAGES
//                                  the GSL3680's firmware, compiled in
//   MOY_INPUT_TASK                 a kick's pass runs on the input task too
//
// Every board has the input task, on core 0 with MOY_INPUT_TASK_STACK bytes:
// it passes the drivers by its own clock in a long frame (OWN_MS). A kick's
// pass runs where the kick is, so its report is the frame's own; a board that
// says MOY_INPUT_TASK gives it to the task and reads it a frame later. The
// T-Deck does (#69): its keyboard clock-stretches for tens of milliseconds on
// a bus it shares with the GT911, and a stall must block the task, never a
// frame. So does the CoreS3: a native game's threads have the console's rank on
// an S3, and each wait for the bus there can lose it a tick.
//
// The ISRs are IRAM and touch only their counters, which are internal RAM.
// The VM's soft reset sweeps only the pins a Python handler holds
// (moy_kernel.c), so these survive it, and so does the task.

#include "moy_tasks.h"

#include "moy_platform.h"

#include "py/mpconfig.h"

#include "moy_drivers.h"

// The touch controller is compiled in where the kernel's bus can be.
#if defined(MOY_HAS_I2C0_SDA)
#define TOUCH_BUILT 1
#endif

#if defined(MOY_ON_BOARD) && (defined(MOY_INPUT_KBD_TDECK) || defined(TOUCH_BUILT) \
    || defined(MOY_HAS_TRACKBALL_UP) || defined(MOY_INPUT_PAD3))

#include <string.h>

#include "driver/gpio.h"
#include "esp_attr.h"
#include "esp_rom_sys.h"
#include "esp_task.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/task.h"

#include "moy_board.h"
#include "moy_loop.h"            // the idle ladder: is the panel dark
#include "moy_screen.h"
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
static moy_face_t s_face;
static bool s_face_up;
static int s_face_int = -1;         // the i2c0 row's pad_int, at the bring-up
#endif

#ifdef TOUCH_BUILT
static moy_touchdev_t s_touch;
static bool s_touch_up;
static int s_touch_int = -1;        // the i2c0 row's touch_int and touch_rst, at the bring-up
static int s_touch_rst = -1;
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
    uint8_t *out = moy_kalloc(*n + 1u, MOY_LIFE_KEPT, MOY_KMEM_PSRAM);
    uzlib_uncomp_t *z = moy_kalloc(sizeof(*z), MOY_LIFE_BRIEF, MOY_KMEM_PSRAM);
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

#ifdef MOY_HAS_TRACKBALL_UP
static moy_ball_t s_ball;
static bool s_ball_up;
static const char *const BALL_PIN_NAMES[4] = {"up", "down", "left", "right"};
static int8_t BALL_PINS[4];         // the trackball row's, at the bring-up
static int s_ball_click = -1;

static void IRAM_ATTR ball_isr(void *arg) {
    s_ball.counts[(uintptr_t)arg]++;
}
#endif

// The GT911's INT gates its reads; the GSL3680 takes INT as its address strap,
// and the AXS15231B's is not read.
#if defined(TOUCH_BUILT) && defined(MOY_HAS_I2C0_TOUCH_INT)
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
    #ifdef MOY_HAS_TRACKBALL_UP
    if (s_ball_up) {
        for (int i = 0; i < 4; i++) {
            if (BALL_PINS[i] == gpio) {
                return true;
            }
        }
    }
    #endif
    #ifdef TOUCH_INT_GATE
    if (s_touch.gate && gpio == s_touch_int) {
        return true;
    }
    #endif
    #if defined(MOY_INPUT_PAD3)
    if (s_face.gate && gpio == s_face_int) {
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
    #ifdef TOUCH_BUILT
    if (s_touch_up) {
        moy_touchdev_pass(&s_touch, &s_bus);
    }
    #endif
    #ifdef MOY_INPUT_PAD3
    if (s_face_up) {
        if (s_face_int >= 0) {
            s_face.int_low = gpio_get_level(s_face_int) == 0;
        }
        moy_face_pass(&s_face, &s_bus);
    }
    #endif
}

static TaskHandle_t s_task;

// A frame longer than OWN_MS gets passes of the task's own that far apart, so a
// tap shorter than the frame is read. A frame that keeps a game's pace ends
// before the first: a pass still waiting for the T-Deck's keyboard at the tail
// would make the kick's own late. They stop OWN_PASSES after the last kick, so
// what a finger does during a load does not land on the screen the load ends
// at, and there are none while the panel is dark.
#define OWN_MS 30
#define OWN_PASSES 8

static bool dark(void) {
    return moy_loop_idle()->state >= MOY_IDLE_BLANK;
}

#ifdef MOY_INPUT_TASK
static void input_task(void *arg) {
    (void)arg;
    int own = 0;
    for (;;) {
        TickType_t wait = own > 0 ? pdMS_TO_TICKS(OWN_MS) : portMAX_DELAY;
        if (ulTaskNotifyTake(pdTRUE, wait) != 0) {
            own = OWN_PASSES;
        } else {
            own--;
        }
        if (dark()) {
            own = 0;
        }
        one_pass();
    }
}

void moy_input_board_kick(void) {
    if (s_task != NULL) {
        xTaskNotifyGive(s_task);
    }
}
#else
// The kick's pass and the task's take turns: the task's gives way, and a kick
// waits for one under way, a millisecond at most. A kick notes its time and
// wakes the task only from its rest, so a frame that keeps its pace costs the
// kick no switch.
static moy_mutex_t s_turn = MOY_MUTEX_INIT;
static uint32_t s_kick_n;
static uint32_t s_kick_us;
static bool s_rest = true;

static void input_task(void *arg) {
    (void)arg;
    uint32_t seen = 0;
    int own = 0;
    for (;;) {
        if (own == 0) {
            __atomic_store_n(&s_rest, true, __ATOMIC_SEQ_CST);
            if (__atomic_load_n(&s_kick_n, __ATOMIC_SEQ_CST) == seen) {
                ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
            }
            __atomic_store_n(&s_rest, false, __ATOMIC_SEQ_CST);
        }
        uint32_t n = __atomic_load_n(&s_kick_n, __ATOMIC_SEQ_CST);
        if (n != seen) {
            seen = n;
            own = OWN_PASSES;
            uint32_t age = ((uint32_t)moy_now_us() - __atomic_load_n(&s_kick_us, __ATOMIC_RELAXED)) / 1000u;
            vTaskDelay(age < OWN_MS ? moy_ticks(OWN_MS - age + 1) : 1);
            continue;
        }
        if (own == 0 || dark()) {
            own = 0;
            continue;
        }
        own--;
        if (moy_mutex_trylock(&s_turn)) {
            one_pass();
            moy_mutex_unlock(&s_turn);
        }
        vTaskDelay(pdMS_TO_TICKS(OWN_MS));
    }
}

void moy_input_board_kick(void) {
    if (s_task == NULL) {
        one_pass();
        return;
    }
    moy_mutex_lock(&s_turn);
    one_pass();
    moy_mutex_unlock(&s_turn);
    __atomic_store_n(&s_kick_us, (uint32_t)moy_now_us(), __ATOMIC_RELAXED);
    __atomic_add_fetch(&s_kick_n, 1u, __ATOMIC_SEQ_CST);
    if (__atomic_load_n(&s_rest, __ATOMIC_SEQ_CST)) {
        xTaskNotifyGive(s_task);
    }
}
#endif

static void task_up(void) {
    if (s_task != NULL) {
        return;
    }
    moy_task_spawn(MOY_TASK_INPUT, input_task, NULL, &s_task);
}

uint32_t moy_input_board_stack_free(void) {
    return s_task ? (uint32_t)uxTaskGetStackHighWaterMark(s_task) : 0;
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

bool moy_input_board_face(moy_face_t **f) {
    #ifdef MOY_INPUT_PAD3
    if (!s_face_up) {
        moy_input_t *t = moy_input_kernel();
        uint32_t pad, kbd;
        if (t == NULL || moy_input_source(t, "pad", 0, &pad) != MOY_INPUT_OK
            || moy_input_source(t, "kbd", 0, &kbd) != MOY_INPUT_OK) {
            return false;
        }
        moy_face_init(&s_face, t, pad, kbd);
        moy_face_probe(&s_face, &s_bus);
        s_face_int = moy_board_pin("i2c0", "pad_int");
        if (s_face_int >= 0) {
            gpio_config_t io = {
                .pin_bit_mask = 1ULL << s_face_int,
                .mode = GPIO_MODE_INPUT,
                .pull_up_en = GPIO_PULLUP_ENABLE,
                .intr_type = GPIO_INTR_DISABLE,
            };
            s_face.gate = gpio_config(&io) == ESP_OK;
        }
        s_face_up = true;
        task_up();
    }
    *f = &s_face;
    return true;
    #else
    (void)f;
    return false;
    #endif
}

#if defined(TOUCH_BUILT) && defined(MOY_INPUT_TOUCH_FW)
// The GSL3680's reset: INT low across the pulse picks address 0x40, and INT is
// released to an input with its pull-up once the firmware runs.
static void gsl_reset(void *ctx, bool before) {
    (void)ctx;
    if (before) {
        gpio_reset_pin(s_touch_int);
        gpio_set_direction(s_touch_int, GPIO_MODE_OUTPUT);
        gpio_set_level(s_touch_int, 0);
        gpio_set_level(s_touch_rst, 0);
        bus_sleep(NULL, 20);
        gpio_set_level(s_touch_rst, 1);
        bus_sleep(NULL, 20);
    } else {
        gpio_set_direction(s_touch_int, GPIO_MODE_INPUT);
        gpio_set_pull_mode(s_touch_int, GPIO_PULLUP_ONLY);
    }
}
#endif

_Static_assert(sizeof(((moy_board_t *)0)->touch.edges) == sizeof(((moy_touch_map_t *)0)->edges),
               "the profile's edges are moy_touch.h's, band for band");

bool moy_input_board_touch(moy_touchdev_t **d, int32_t w, int32_t h) {
    #ifdef TOUCH_BUILT
    if (!s_touch_up) {
        const moy_board_t *b = moy_board();
        if (b->touch.kind == MOY_BOARD_NONE) {
            return false;
        }
        moy_touch_map_t m = {
            .w = w, .h = h,
            .raw_w = b->touch.raw_w, .raw_h = b->touch.raw_h,
            .raw_x0 = b->touch.raw_x0, .raw_y0 = b->touch.raw_y0,
            .swap = b->touch.swap, .flip_x = b->touch.flip_x,
            .flip_y = b->touch.flip_y,
            .edge_w = b->touch.edge_w, .edge_h = b->touch.edge_h,
        };
        memcpy(m.edges, b->touch.edges, sizeof m.edges);
        if (moy_kernel_turned()) {
            moy_touch_map_turn(&m);         // the screen this start (moy_screen.h)
        }
        if (moy_kernel_flipped()) {
            moy_touch_map_flip(&m);
        }
        moy_touchdev_init(&s_touch, b->touch.kind, b->touch.addr, &m,
                          b->touch.extrapolate, 0.5f,
                          b->touch.hold_ms != 0 ? b->touch.hold_ms : MOY_TOUCH_HOLD_MS);
        s_touch.yx = b->touch.yx;
        if (b->touch.palm_large != 0) {
            s_touch.set.palm.small = b->touch.palm_small;
            s_touch.set.palm.large = b->touch.palm_large;
            s_touch.set.palm.near = b->touch.palm_near;
            s_touch.set.palm.always = true;
        }
        s_touch.clear_first = b->touch.clear_first;
        s_touch_int = moy_board_pin("i2c0", "touch_int");
        s_touch_rst = moy_board_pin("i2c0", "touch_rst");
        #ifdef MOY_INPUT_TOUCH_FW
        uint8_t *fw = touch_fw(&s_touch.fw_len);
        s_touch.fw = fw;
        gpio_reset_pin(s_touch_rst);
        gpio_set_direction(s_touch_rst, GPIO_MODE_OUTPUT);
        gpio_set_level(s_touch_rst, 1);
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
        if (b->touch.kind == MOY_TOUCH_GT911 && s_touch_int >= 0 && s_touch.available
            && isr_service()) {
            gpio_config_t io = {
                .pin_bit_mask = 1ULL << s_touch_int,
                .mode = GPIO_MODE_INPUT,
                .intr_type = GPIO_INTR_ANYEDGE,
            };
            if (gpio_config(&io) == ESP_OK
                && gpio_isr_handler_add(s_touch_int, touch_int_isr, NULL) == ESP_OK) {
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
    #ifdef MOY_HAS_TRACKBALL_UP
    if (!s_ball_up) {
        if (!isr_service()) {
            return false;
        }
        for (int i = 0; i < 4; i++) {
            BALL_PINS[i] = (int8_t)moy_board_pin("trackball", BALL_PIN_NAMES[i]);
        }
        s_ball_click = moy_board_pin("trackball", "click");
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
            .pin_bit_mask = 1ULL << s_ball_click,
            .mode = GPIO_MODE_INPUT,
            .pull_up_en = GPIO_PULLUP_ENABLE,
        };
        gpio_config(&io);
        s_ball_up = true;
    }
    *b = &s_ball;
    *click = gpio_get_level(s_ball_click) == 0;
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

bool moy_input_board_face(moy_face_t **f) {
    (void)f;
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
