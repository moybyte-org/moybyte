"""ESP-IDF's lines never land inside a console line (native/moy_kernel/moy_conline.h).

The dev channel's reply is one line the harness parses whole, and `print`
writes its text and its newline as two writes. A foreign line (ESP-IDF's ROM
printf or log, the wasm engine's prints, from any task) written between them
broke the reply. This compiles the kernel's moy_conline.c on the host over
stub ESP-IDF headers, its wire a buffer, and plays the console and the
foreign writers against it.
"""

import os
import subprocess

import pytest

from runtime import native_build

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KERNEL = os.path.join(ROOT, "native", "moy_kernel")
SOURCE = os.path.join(KERNEL, "moy_conline.c")

if native_build.cc() is None:
    pytest.skip("no C compiler", allow_module_level=True)

STUBS = {
    "freertos/FreeRTOS.h": """
        #pragma once
        typedef int portMUX_TYPE;
        #define portMUX_INITIALIZER_UNLOCKED 0
        #define portENTER_CRITICAL_SAFE(m) ((void)(m))
        #define portEXIT_CRITICAL_SAFE(m) ((void)(m))
    """,
    "freertos/task.h": "#pragma once\nvoid vTaskDelay(int ticks);\n",
    "esp_attr.h": "#pragma once\n#define IRAM_ATTR\n#define DRAM_ATTR\n",
    "esp_log.h": """
        #pragma once
        #include <stdarg.h>
        typedef int (*vprintf_like_t)(const char *, va_list);
        vprintf_like_t esp_log_set_vprintf(vprintf_like_t f);
    """,
    "esp_rom_sys.h": """
        #pragma once
        void esp_rom_install_channel_putc(int channel, void (*putc)(char c));
        void esp_rom_delay_us(unsigned us);
    """,
    "esp_rom_uart.h": "#pragma once\nvoid esp_rom_output_putc(char c);\n",
    "sdkconfig.h": "#pragma once\n",
    "esp_private/cache_utils.h": "#pragma once\n#include <stdbool.h>\n"
                                 "static inline bool spi_flash_cache_enabled(void) { return true; }\n",
    "py/mphal.h": "#pragma once\n#include <stddef.h>\ntypedef size_t mp_uint_t;\n",
    "py/runtime.h": "#pragma once\n#define MICROPY_PY_STRING_TX_GIL_THRESHOLD (20)\n",
    "py/mpthread.h": "#pragma once\nvoid gil_exit(void);\nvoid gil_enter(void);\n"
                     "#define MP_THREAD_GIL_EXIT() gil_exit()\n#define MP_THREAD_GIL_ENTER() gil_enter()\n",
    "extmod/misc.h": "#pragma once\n#define mp_os_dupterm_tx_strn(s, n) (-1)\n",
}

HARNESS = r"""
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include "esp_log.h"
#include "py/mphal.h"
#include "moy_conline.h"

static char wire_buf[8192];
static size_t wire_n;
static void (*rom)(char);
static vprintf_like_t log_hook;

void esp_rom_output_putc(char c) { wire_buf[wire_n++] = c; }
void esp_rom_install_channel_putc(int ch, void (*p)(char)) { if (ch == 1) rom = p; }
vprintf_like_t esp_log_set_vprintf(vprintf_like_t f) { vprintf_like_t o = log_hook; log_hook = f; return o; }
void esp_rom_delay_us(unsigned us) { (void)us; }
void vTaskDelay(int t) { (void)t; }
// The GIL: held by whoever runs Python, let go around a long write alone, and
// never taken by a writer that has the wire.
static int gil = 1, in_wire, taken_in_wire, wrote_without;
void gil_exit(void) { gil--; taken_in_wire += in_wire; }
void gil_enter(void) { gil++; taken_in_wire += in_wire; }
size_t moy_k_wire(const char *s, size_t n) {
    in_wire = 1; wrote_without += gil == 0;
    memcpy(wire_buf + wire_n, s, n); wire_n += n;
    in_wire = 0;
    return n;
}
mp_uint_t __wrap_mp_hal_stdout_tx_strn(const char *str, size_t len);

static void say(const char *s) { __wrap_mp_hal_stdout_tx_strn(s, strlen(s)); }
static void rom_printf(const char *s) { while (*s) rom(*s++); }
static int logline(const char *fmt, ...) {
    va_list ap; va_start(ap, fmt); int n = log_hook(fmt, ap); va_end(ap); return n;
}
static int fails;
static void expect(const char *what, const char *want) {
    wire_buf[wire_n] = 0;
    if (strcmp(wire_buf, want) != 0) {
        printf("FAIL %s: wire %s\n", what, wire_buf);
        fails++;
    }
    wire_n = 0;
}

int main(void) {
    moy_conline_init();
    if (rom == NULL || log_hook == NULL) { printf("FAIL hooks\n"); return 1; }

    // THE GIL: a long write has the wire without it, a short one keeps it.
    say("short\n");
    say("a line that is longer than the threshold\n");
    if (wrote_without != 1 || taken_in_wire != 0 || gil != 1) {
        printf("FAIL the GIL: %d %d %d\n", wrote_without, taken_in_wire, gil);
        fails++;
    }
    wire_n = 0;

    // A ROM line between a reply's text and its newline waits for the newline.
    say("PY None");
    rom_printf("E (39830) cache: esp_cache_msync(102): wrong size\n");
    say("\n");
    expect("rom inside a reply",
           "PY None\nE (39830) cache: esp_cache_msync(102): wrong size\n");

    // With the console's line closed it goes out at once.
    rom_printf("W (1) x: y\n");
    expect("rom, line closed", "W (1) x: y\n");

    // ESP-IDF's log and the engine's prints, the same; a foreign line is
    // written whole, its parts gathered until its own newline.
    say("STATE {\"a\": 1");
    logline("E (%d) %s: %s\n", 7, "tag", "log");
    rom_printf("WAMR: cache sync ");
    say(", \"b\": 2}\n");
    rom_printf("failed\n");
    expect("log and a split foreign line",
           "STATE {\"a\": 1, \"b\": 2}\nE (7) tag: log\nWAMR: cache sync failed\n");

    // A line the console keeps open past the stale time holds nothing back:
    // the loop's tail writes what waits.
    say(">>> ");
    rom_printf("I (9) late: line\n");
    moy_conline_tick();
    expect("held while fresh", ">>> ");
    usleep(MOY_CONLINE_STALE_US + 50000);
    moy_conline_tick();
    expect("written once stale", "I (9) late: line\n");
    say("\n");
    wire_n = 0;

    // A full ring drops the newest bytes and counts them, and a ring full of
    // one unfinished line goes out as it is when the console's line ends.
    say("open");
    for (int i = 0; i < (int)MOY_CONLINE_RING + 10; i++) rom('x');
    if (moy_conline_dropped() != 10) { printf("FAIL dropped %u\n", moy_conline_dropped()); fails++; }
    say("\n");
    if (wire_n != 5 + MOY_CONLINE_RING) { printf("FAIL full ring held: %zu\n", wire_n); fails++; }
    wire_n = 0;
    rom_printf("next\n");
    expect("after a full ring", "next\n");

    // The panic handler writes what is left, a line unfinished or not.
    say("PY 1");
    rom_printf("E (5) task_wdt: Task watchdog got triggered.\n");
    rom_printf("half");
    moy_conline_panic();
    expect("panic", "PY 1E (5) task_wdt: Task watchdog got triggered.\nhalf");

    if (!fails) printf("ok\n");
    return fails != 0;
}
"""


def test_a_foreign_line_never_lands_inside_a_console_line(tmp_path):
    inc = tmp_path / "inc"
    for rel, text in STUBS.items():
        path = inc / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    harness = tmp_path / "harness.c"
    harness.write_text(HARNESS)
    exe = tmp_path / "harness"
    built = subprocess.run([native_build.cc(), "-std=gnu11", "-O1", "-Wall", "-Werror",
                            "-I", str(inc), "-I", KERNEL, "-o", str(exe),
                            str(harness), SOURCE],
                           capture_output=True, text=True)
    assert built.returncode == 0, built.stderr[-3000:]
    out = subprocess.run([str(exe)], capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout.strip() == "ok", out.stdout[-3000:]
