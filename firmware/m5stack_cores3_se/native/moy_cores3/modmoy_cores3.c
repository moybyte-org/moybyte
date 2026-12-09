// moy_cores3: the M5Stack CoreS3 SE's own chips, which no other board has --
// the AXP2101 power manager and the AW9523 IO expander (moy_cores3_power.c,
// plain C the installer takes too; moy_cores3.h), the BM8563 clock (0x51) and
// the Faces Bottom3's SK6812 bar -- all on the kernel's I2C bus
// (native/moy_kernel/moy_bus.h) but the bar, which is one GPIO.
//
// What the shared modules ask of this file, beside moy_cores3.h's:
//   moy_board_rtc_set     every NTP answer, kept by the BM8563
//                         (native/moy_net/moy_net.h)
//   moy_board_leds(_show) the leds device API's bar (native/moy_leds)
//   moy_cores3_bar_dark   the bar written dark, the rails' last step
//
// The clock's and the bar's sequences are M5Stack's, MIT: M5Unified's
// RTC8563_Class and M5Faces' bar; README.md beside this tree has them.
//
// The module `moy_cores3` is the console's reach to the rest: the battery and
// charger (pmic), the clock chip (rtc, rtc_set, clock_restore), the bar
// (leds), and a register read for the on-glass suite (reg).

#include <string.h>
#include <time.h>

#include "py/runtime.h"
#include "py/mphal.h"
#include "extmod/modmachine.h"

#include "driver/gpio.h"
#include "esp_err.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "moy_board.h"
#include "moy_bus.h"
#include "moy_cores3.h"
#include "moy_light.h"
#include "moy_net.h"

#define RTC_ADDR 0x51
#define BUS_MS 50

static uint8_t s_rtc = 0xff;

// The Faces Bottom3's bar: ten SK6812s, five a side, whose data line the
// base's LED IO switch (S1, its schematic A168) puts on one of two M-Bus
// pins: pin 8, G5 on the CoreS3, or pin 23, G13 -- the speaker's I2S data, so
// in that position every sound the console plays is a frame to the bar.
// `leds` drives G5 (the bar row's data), the position the README asks for;
// the bring-up writes the bar dark on both before the speaker takes G13 (the
// speaker row's dout). Both are the board's profile (moy_board.h).
static int bar_pin(void) {
    static int pin = -2;
    if (pin == -2) {
        pin = moy_board_pin("bar", "data");
    }
    return pin;
}
#define BAR_PIN bar_pin()
#define BAR_PIN_ALT moy_board_pin("speaker", "dout")
#define BAR_LEDS 10

// The bar's ten pixels, GRB, sent once on `pin`.
static void bar_show(int pin, uint8_t px[BAR_LEDS * 3]) {
    if (pin < 0) {
        return;
    }
    gpio_set_direction(pin, GPIO_MODE_OUTPUT);
    gpio_set_level(pin, 0);
    uint32_t timing_ns[4] = {400, 850, 800, 450};   // T0H T0L T1H T1L
    machine_bitstream_high_low(pin, timing_ns, px, BAR_LEDS * 3);
}

// The `leds` device API's board half (native/moy_leds/moy_leds.h): the bar on
// G5, the switch position the README asks for.
uint32_t moy_board_leds(void) {
    return BAR_LEDS;
}

void moy_board_leds_show(const uint8_t *grb, uint32_t n) {
    uint8_t px[BAR_LEDS * 3] = {0};
    memcpy(px, grb, (n < BAR_LEDS ? n : BAR_LEDS) * 3);
    bar_show(BAR_PIN, px);
}

void moy_cores3_bar_dark(void) {
    uint8_t dark[BAR_LEDS * 3] = {0};
    bar_show(BAR_PIN, dark);
    bar_show(BAR_PIN_ALT, dark);
}

// -- the clock chip ----------------------------------------------------------

static int bcd(uint8_t v) {
    return (v >> 4) * 10 + (v & 0x0F);
}

static uint8_t tobcd(int v) {
    return (uint8_t)(((v / 10) << 4) | (v % 10));
}

// The BM8563's time as Unix seconds (it keeps UTC), or -1 when it cannot be
// read or its VL bit says the time was lost.
static int64_t rtc_read(void) {
    uint8_t r[7];
    if (moy_cores3_rd(RTC_ADDR, &s_rtc, 0x02, r, 7) != 0 || (r[0] & 0x80)) {
        return -1;
    }
    struct tm t = {0};
    t.tm_sec = bcd(r[0] & 0x7F);
    t.tm_min = bcd(r[1] & 0x7F);
    t.tm_hour = bcd(r[2] & 0x3F);
    t.tm_mday = bcd(r[3] & 0x3F);
    t.tm_mon = bcd(r[5] & 0x1F) - 1;
    t.tm_year = bcd(r[6]) + ((r[5] & 0x80) ? 0 : 100);     // C: 19xx, else 20xx
    if (t.tm_year < 120) {
        return -1;          // before 2020: never set
    }
    // UTC: the board's TZ is never set, so mktime is timegm here, and newlib's
    // calendar counts from 1970 whatever the system clock's epoch.
    return (int64_t)mktime(&t);
}

void moy_board_rtc_set(int64_t unix_s) {
    time_t s = (time_t)unix_s;         // the calendar's 1970, not the clock's 2000
    struct tm t;
    gmtime_r(&s, &t);
    int year = t.tm_year + 1900;
    uint8_t b[8] = {
        0x02, tobcd(t.tm_sec), tobcd(t.tm_min), tobcd(t.tm_hour), tobcd(t.tm_mday),
        (uint8_t)t.tm_wday, (uint8_t)(tobcd(t.tm_mon + 1) | (year < 2000 ? 0x80 : 0)),
        tobcd(year % 100),
    };
    if (moy_cores3_dev(RTC_ADDR, &s_rtc) == 0) {
        moy_bus_write(s_rtc, b, sizeof(b));
    }
}

// -- the module ----------------------------------------------------------------

// The charger's watch, off the VM task. On USB with the socket empty the
// charger holds BAT at its own 4.1 V, and the gauge reads a cell present at
// 100 % and charging, while the charge state (0x01 bits 2:0) steps constant
// current, constant voltage, stopped (101) and round again, each state held 5
// to 20 ms; a fitted cell's holds. Register 0x00's present bit is set either
// way. A watch reads 0x01 every WATCH_US on the esp_timer task, WATCH_READS
// times or to a stop or a change: `s_cycling` 1 for a cycling charger (no
// cell), 0 for a state that held, -1 before a watch has ended since USB came.
#define WATCH_READS 10
#define WATCH_US 3000
static esp_timer_handle_t s_watch;
static volatile int8_t s_cycling = -1;
static uint8_t s_first;
static int s_reads;

static void watch_stop(int8_t verdict) {
    esp_timer_stop(s_watch);
    s_cycling = verdict;
}

static void watch_tick(void *arg) {
    (void)arg;
    uint8_t now;
    if (moy_cores3_axp(0x01, &now, 1) != 0) {
        esp_timer_stop(s_watch);
        return;
    }
    if (s_reads++ == 0) {
        s_first = now;
    }
    if ((now & 0x07) == 5 || (now & 0x07) != (s_first & 0x07)) {
        watch_stop(1);
    } else if (s_reads == WATCH_READS) {
        watch_stop(0);
    }
}

// A watch begun where none runs: its verdict is the next pmic()'s.
static void watch_start(void) {
    if (s_watch == NULL) {
        const esp_timer_create_args_t args = {.callback = watch_tick, .name = "axp_watch"};
        if (esp_timer_create(&args, &s_watch) != ESP_OK) {
            return;
        }
    }
    if (!esp_timer_is_active(s_watch)) {
        s_reads = 0;
        esp_timer_start_periodic(s_watch, WATCH_US);
    }
}

// pmic() -> (level, charging, vbus, mv): the fuel gauge's percent, whether
// the charger is charging the cell, whether USB powers the board, and the
// cell's voltage in mV; the level, charging and voltage None with no cell.
// None when the AXP2101 does not answer.
static mp_obj_t cores3_pmic(void) {
    uint8_t st[2], pct, v[2];
    if (moy_cores3_axp(0x00, st, 2) != 0 || moy_cores3_axp(0xA4, &pct, 1) != 0
        || moy_cores3_axp(0x34, v, 2) != 0) {
        return mp_const_none;
    }
    // The SE has no cell of its own; one reads through the M-Bus where a base
    // carries it. A present bit over a voltage no cell rests at is no cell,
    // and so, on USB, is a stopped charger or one the last watch saw cycle;
    // until a watch has ended the board shows none.
    int mv = ((v[0] & 0x3F) << 8) | v[1];
    bool vbus = st[0] & 0x20;
    bool cell = (st[0] & 0x08) && mv >= 2500;
    if (!vbus) {
        s_cycling = -1;
    } else if (cell) {
        cell = (st[1] & 0x07) != 5 && s_cycling == 0;
        watch_start();
    }
    mp_obj_t out[4] = {
        cell ? MP_OBJ_NEW_SMALL_INT(pct > 100 ? 100 : pct) : mp_const_none,
        cell ? mp_obj_new_bool(((st[1] >> 5) & 3) == 1) : mp_const_none,
        mp_obj_new_bool(vbus),
        cell ? MP_OBJ_NEW_SMALL_INT(mv) : mp_const_none,
    };
    return mp_obj_new_tuple(4, out);
}
static MP_DEFINE_CONST_FUN_OBJ_0(cores3_pmic_obj, cores3_pmic);

// rtc() -> the clock chip's Unix seconds, or None (unreadable, or never set).
static mp_obj_t cores3_rtc(void) {
    int64_t t = rtc_read();
    return t < 0 ? mp_const_none : mp_obj_new_int_from_ll(t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(cores3_rtc_obj, cores3_rtc);

// rtc_set(unix_s) -> None: what every NTP answer does.
static mp_obj_t cores3_rtc_set(mp_obj_t t) {
    moy_board_rtc_set(mp_obj_get_ll(t));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(cores3_rtc_set_obj, cores3_rtc_set);

// clock_restore() -> bool: the system clock set from the chip at boot (the
// clock then reads synced), False where the chip has no time.
static mp_obj_t cores3_clock_restore(void) {
    int64_t t = rtc_read();
    if (t < 0) {
        return mp_const_false;
    }
    moy_clock_restore(t);
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_0(cores3_clock_restore_obj, cores3_clock_restore);

// leds(grb) -> None: the bar's ten SK6812s, on G5, three bytes each in the order
// green, red, blue, the first the chain's nearest; short data leaves the rest
// dark. leds(b"") is the bar off.
static mp_obj_t cores3_leds(mp_obj_t buf_in) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(buf_in, &b, MP_BUFFER_READ);
    uint8_t px[BAR_LEDS * 3] = {0};
    memcpy(px, b.buf, b.len < sizeof(px) ? b.len : sizeof(px));
    bar_show(BAR_PIN, px);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(cores3_leds_obj, cores3_leds);

// reg(addr, reg, n=1) -> bytes: n registers of a chip on the bus, or None.
// reg(addr, reg, data) -> bool: `data` (bytes, at most 15) written from `reg`.
static mp_obj_t cores3_reg(size_t n_args, const mp_obj_t *a) {
    uint8_t addr = (uint8_t)mp_obj_get_int(a[0]);
    uint8_t reg = (uint8_t)mp_obj_get_int(a[1]);
    uint8_t out[16], d;
    if (n_args > 2 && !mp_obj_is_int(a[2])) {
        mp_buffer_info_t bi;
        mp_get_buffer_raise(a[2], &bi, MP_BUFFER_READ);
        if (bi.len == 0 || bi.len >= sizeof(out) || moy_bus_add(addr, BUS_MS, &d) != MOY_BUS_OK) {
            return mp_const_false;
        }
        out[0] = reg;
        memcpy(out + 1, bi.buf, bi.len);
        return mp_obj_new_bool(moy_bus_write(d, out, bi.len + 1) == MOY_BUS_OK);
    }
    size_t n = n_args > 2 ? (size_t)mp_obj_get_int(a[2]) : 1;
    if (n == 0 || n > sizeof(out) || moy_bus_add(addr, BUS_MS, &d) != MOY_BUS_OK
        || moy_bus_write_read(d, &reg, 1, out, n) != MOY_BUS_OK) {
        return mp_const_none;
    }
    return mp_obj_new_bytes(out, n);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(cores3_reg_obj, 2, 3, cores3_reg);

// light() -> the light's DLDO1 code now, 0 off.
static mp_obj_t cores3_light(void) {
    return MP_OBJ_NEW_SMALL_INT(moy_cores3_light());
}
static MP_DEFINE_CONST_FUN_OBJ_0(cores3_light_obj, cores3_light);

static const mp_rom_map_elem_t cores3_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_cores3) },
    { MP_ROM_QSTR(MP_QSTR_pmic), MP_ROM_PTR(&cores3_pmic_obj) },
    { MP_ROM_QSTR(MP_QSTR_rtc), MP_ROM_PTR(&cores3_rtc_obj) },
    { MP_ROM_QSTR(MP_QSTR_rtc_set), MP_ROM_PTR(&cores3_rtc_set_obj) },
    { MP_ROM_QSTR(MP_QSTR_clock_restore), MP_ROM_PTR(&cores3_clock_restore_obj) },
    { MP_ROM_QSTR(MP_QSTR_leds), MP_ROM_PTR(&cores3_leds_obj) },
    { MP_ROM_QSTR(MP_QSTR_reg), MP_ROM_PTR(&cores3_reg_obj) },
    { MP_ROM_QSTR(MP_QSTR_light), MP_ROM_PTR(&cores3_light_obj) },
    { MP_ROM_QSTR(MP_QSTR_BAR_LEDS), MP_ROM_INT(BAR_LEDS) },
};
static MP_DEFINE_CONST_DICT(cores3_globals, cores3_globals_table);

const mp_obj_module_t moy_cores3_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&cores3_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_cores3, moy_cores3_module);
