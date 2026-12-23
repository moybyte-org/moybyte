// moy_conline: the console's lines (moy_conline.h).

#include "moy_conline.h"

#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_attr.h"
#include "esp_log.h"
#include "esp_rom_sys.h"
#include "esp_rom_uart.h"
#include "esp_private/cache_utils.h"
#include "sdkconfig.h"
#if CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG
#include "hal/usb_serial_jtag_ll.h"
#endif

#include "extmod/misc.h"
#include "py/mphal.h"
#include "py/mpthread.h"
#include "py/runtime.h"

_Static_assert((MOY_CONLINE_RING & (MOY_CONLINE_RING - 1u)) == 0, "the ring is a power of two");

static DRAM_ATTR char s_ring[MOY_CONLINE_RING];
// s_len bytes from s_head; the first s_done of them end with a newline.
static DRAM_ATTR uint32_t s_head, s_len, s_done, s_dropped;
// The console's line is open (since s_opened); the wire is being written.
static DRAM_ATTR bool s_open, s_busy, s_up;
static DRAM_ATTR int64_t s_opened;
static DRAM_ATTR portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;

static IRAM_ATTR bool held_back(int64_t now) {
    return s_open && now - s_opened < (int64_t)MOY_CONLINE_STALE_US;
}

// Up to `cap` bytes off the ring's front into `b`: whole lines, or (`all`)
// everything. Under the lock.
static inline __attribute__((always_inline)) size_t take(char *b, size_t cap, bool all) {
    size_t n = all ? s_len : s_done;
    n = n < cap ? n : cap;
    for (size_t i = 0; i < n; i++) {
        b[i] = s_ring[(s_head + i) & (MOY_CONLINE_RING - 1u)];
    }
    s_head = (s_head + n) & (MOY_CONLINE_RING - 1u);
    s_len -= n;
    s_done = s_done > n ? s_done - n : 0;
    return n;
}

// ROM's own putc: what a foreign line used before the hooks, and the panic's.
static IRAM_ATTR void rom_wire(const char *b, size_t n) {
    for (size_t i = 0; i < n; i++) {
        esp_rom_output_putc(b[i]);
    }
}

// The wire, from flash: a foreign writer drains only while the cache is on,
// and what it leaves waits for the console or the loop. A UART drains at its
// baud, so ROM's putc waits a bounded time; a USB-Serial/JTAG FIFO drains
// only while a host reads it, so its bytes go in as the console's own writer
// puts them, given up while no host takes them.
#if CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG
static bool s_gone;

static void wire(const char *b, size_t n) {
    while (n > 0) {
        for (int us = 0; !usb_serial_jtag_ll_txfifo_writable(); us += 10) {
            if (s_gone || us > 5000) {
                s_gone = true;
                return;
            }
            esp_rom_delay_us(10);
        }
        s_gone = false;
        uint32_t k = (uint32_t)usb_serial_jtag_ll_write_txfifo((const uint8_t *)b, (uint32_t)n);
        b += k;
        n -= k;
        usb_serial_jtag_ll_txfifo_flush();
    }
}
#else
static void wire(const char *b, size_t n) {
    rom_wire(b, n);
}
#endif

// The ring's whole lines out, by the caller that holds s_busy.
static __attribute__((noinline)) void drain(void) {
    char b[64];
    for (;;) {
        portENTER_CRITICAL_SAFE(&s_mux);
        size_t n = take(b, sizeof(b), false);
        portEXIT_CRITICAL_SAFE(&s_mux);
        if (n == 0) {
            return;
        }
        wire(b, n);
    }
}

IRAM_ATTR void moy_conline_foreign(const char *s, size_t n) {
    if (!s_up) {
        rom_wire(s, n);
        return;
    }
    int64_t now = moy_now_us();
    portENTER_CRITICAL_SAFE(&s_mux);
    for (size_t i = 0; i < n; i++) {
        if (s_len == MOY_CONLINE_RING) {
            // A full ring with no newline in it goes out as it is, or a line
            // that never ends would hold every later one.
            s_done = s_done > 0 ? s_done : s_len;
            s_dropped += (uint32_t)(n - i);
            break;
        }
        s_ring[(s_head + s_len) & (MOY_CONLINE_RING - 1u)] = s[i];
        s_len++;
        if (s[i] == '\n') {
            s_done = s_len;
        }
    }
    bool go = s_done > 0 && !s_busy && !held_back(now) && spi_flash_cache_enabled();
    s_busy = s_busy || go;
    portEXIT_CRITICAL_SAFE(&s_mux);
    if (go) {
        drain();
        portENTER_CRITICAL_SAFE(&s_mux);
        s_busy = false;
        portEXIT_CRITICAL_SAFE(&s_mux);
    }
}

static IRAM_ATTR void rom_putc(char c) {
    moy_conline_foreign(&c, 1);
}

int moy_conline_vprintf(const char *fmt, va_list ap) {
    char b[192];
    int n = vsnprintf(b, sizeof(b), fmt, ap);
    if (n < 0) {
        return n;
    }
    size_t k = (size_t)n < sizeof(b) ? (size_t)n : sizeof(b) - 1;
    if ((size_t)n >= sizeof(b)) {
        b[k - 1] = '\n';                    // a cut line still ends
    }
    moy_conline_foreign(b, k);
    return n;
}

size_t moy_conline_console(const char *s, size_t n, size_t (*write)(const char *, size_t)) {
    if (!s_up || n == 0) {
        return write(s, n);
    }
    // The wire, once a foreign burst on it ends: a spin while it is the other
    // core's, a tick while a task below this one holds it on this core.
    for (int spins = 0;; spins++) {
        portENTER_CRITICAL_SAFE(&s_mux);
        bool got = !s_busy;
        s_busy = true;
        portEXIT_CRITICAL_SAFE(&s_mux);
        if (got) {
            break;
        }
        if (spins < 200) {
            esp_rom_delay_us(10);
        } else {
            vTaskDelay(1);
        }
    }
    if (!s_open || !held_back(moy_now_us())) {
        drain();
    }
    size_t wrote = write(s, n);
    bool open = s[n - 1] != '\n';
    portENTER_CRITICAL_SAFE(&s_mux);
    if (open && !s_open) {
        s_opened = moy_now_us();
    }
    s_open = open;
    portEXIT_CRITICAL_SAFE(&s_mux);
    if (!open) {
        drain();
    }
    portENTER_CRITICAL_SAFE(&s_mux);
    s_busy = false;
    portEXIT_CRITICAL_SAFE(&s_mux);
    return wrote;
}

void moy_conline_tick(void) {
    if (!s_up) {
        return;
    }
    int64_t now = moy_now_us();
    portENTER_CRITICAL_SAFE(&s_mux);
    bool go = s_done > 0 && !s_busy && !held_back(now);
    s_busy = s_busy || go;
    portEXIT_CRITICAL_SAFE(&s_mux);
    if (go) {
        drain();
        portENTER_CRITICAL_SAFE(&s_mux);
        s_busy = false;
        portEXIT_CRITICAL_SAFE(&s_mux);
    }
}

IRAM_ATTR void moy_conline_panic(void) {
    if (!s_up) {
        return;
    }
    s_up = false;                           // the panic's own prints go straight out
    char b[64];
    size_t n;
    while ((n = take(b, sizeof(b), true)) > 0) {
        rom_wire(b, n);
    }
}

uint32_t moy_conline_dropped(void) {
    return s_dropped;
}

void moy_conline_init(void) {
    s_up = true;
    esp_rom_install_channel_putc(1, rom_putc);
    esp_log_set_vprintf(moy_conline_vprintf);
}

// Python's stdout: every `print`, every reply of the dev channel's. The port's
// own body, but for where it lets the GIL go (moy_conline.h, THE GIL).
mp_uint_t __wrap_mp_hal_stdout_tx_strn(const char *str, size_t len) {
    bool long_one = len > MICROPY_PY_STRING_TX_GIL_THRESHOLD;
    if (long_one) {
        MP_THREAD_GIL_EXIT();
    }
    mp_uint_t n = (mp_uint_t)moy_conline_console(str, len, moy_k_wire);
    if (long_one) {
        MP_THREAD_GIL_ENTER();
    }
    int dup = mp_os_dupterm_tx_strn(str, len);
    return dup >= 0 && (mp_uint_t)dup < n ? (mp_uint_t)dup : n;
}
