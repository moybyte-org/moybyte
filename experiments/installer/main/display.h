// The installer's text screen (INSTALLER_DISPLAY, the Guition P4 only).
#pragma once
#include <stddef.h>
#include <stdint.h>

// The panel up, its framebuffer in the top of the mapped PSRAM `ps`: 0, or -1.
int display_up(uint8_t *ps, size_t ps_size);
// Line `row` replaced by `text`.
void display_line(int row, const char *text);
