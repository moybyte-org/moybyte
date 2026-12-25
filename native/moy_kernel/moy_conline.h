// moy_conline: the console's lines. The serial console is the dev channel's
// wire, and a reply is one line the harness parses whole; every other writer
// of that wire waits for the line to end.
//
// THE CONSOLE is what Python's stdout writes (mp_hal_stdout_tx_strn, wrapped
// at the link) and the kernel's own serial path (moy_k_out). Its line is OPEN
// from a write that ends without a newline to the write that ends with one:
// `print` writes its text and its newline as two writes, and a reply of
// kilobytes leaves the USB FIFO in 64-byte bursts, so a foreign line written
// meanwhile, unheld, lands INSIDE the reply, which no longer parses.
//
// FOREIGN LINES are ESP-IDF's: its ROM printf (the early and DRAM logs, from
// any task, an ISR or with the cache off: channel 1's putc) and its log
// (ESP_LOGx, through esp_log_set_vprintf), and the wasm engine's prints
// (WAMR's os_printf, BH_VPRINTF in native/moy_wasm/micropython.cmake). Each
// goes into a small ring in internal RAM and out to the wire as whole lines,
// written by whoever finds the console's line closed and the wire free: the
// foreign writer itself at its newline, or the console as its line ends. A
// line the console keeps open longer than MOY_CONLINE_STALE_US (a REPL
// prompt) no longer holds them back, and the loop's tail (moy_conline_tick)
// writes what waits. A full ring drops the newest bytes and counts them (a ring
// full of one unfinished line goes out as it is); the panic handler writes
// what is left before its own report.
//
// Nothing here allocates or blocks a foreign writer: the ring and the state
// are behind one spinlock, and the writer's half is IRAM-safe, so any
// context may write; it drains only while the cache is on. Only the console
// waits, for one foreign burst at most, and for another task's write.
//
// THE GIL. Python's threads print too, and one waits for the wire with the GIL
// held where its write is short. So nothing that has the wire takes the GIL: a
// long write lets it go before the wire and has it back after. Taken inside,
// as the port's own writer takes it, the two waited for each other for good.

#ifndef MOY_CONLINE_H
#define MOY_CONLINE_H

#include <stddef.h>
#include <stdint.h>
#include <stdarg.h>

#include "moy_platform.h"

// The ring's bytes (configuration): internal RAM, half of it on a board
// without PSRAM, whose every resident byte is counted.
#ifdef MOY_HAS_PSRAM
#define MOY_CONLINE_RING 512u
#else
#define MOY_CONLINE_RING 256u
#endif
// How long the console's open line holds foreign lines back.
#define MOY_CONLINE_STALE_US 250000u

// The hooks installed: ROM printf's channel and ESP-IDF's log. Once, at start.
void moy_conline_init(void);
// One write of the console's, through `write`; answers what `write` did.
size_t moy_conline_console(const char *s, size_t n, size_t (*write)(const char *, size_t));
// The console's wire itself (moy_kernel.c), which takes no lock.
size_t moy_k_wire(const char *s, size_t n);
// Foreign bytes, from any context.
void moy_conline_foreign(const char *s, size_t n);
// printf's shape, for a foreign writer that formats (the engine's BH_VPRINTF).
int moy_conline_vprintf(const char *fmt, va_list ap);
// The loop's tail: what waits, written when the console's line allows.
void moy_conline_tick(void);
// The panic handler: everything left, at once, nothing locked.
void moy_conline_panic(void);
// Bytes dropped on a full ring since boot.
uint32_t moy_conline_dropped(void);

#endif
