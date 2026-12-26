// What the first image of a new board says and hears, whichever board it is
// (README.md beside this file).
#pragma once

#include <stddef.h>

#include "driver/i2c_master.h"

typedef struct {
    int pin;
    const char *name;
} first_key_t;

// A line for the console, kept: a reset drops the USB port, and what was
// printed before the PC has it open again is lost, so first_watch says it all
// again until a key moves.
void first_say(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
// The chip, its flash and PSRAM on the console, and in `line` for the screen.
void first_say_the_board(const char *board, char *line, size_t n);
// The I2C bus on these pins, its answering addresses printed. NULL: no bus.
i2c_master_bus_handle_t first_bus(int sda, int scl);
// Each key's change printed as it comes, forever, and `pressed` called with a
// key's place in `keys` when it goes low.
void first_watch(const first_key_t *keys, size_t n, void (*pressed)(size_t i));
