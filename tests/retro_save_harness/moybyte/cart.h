// The cart verbs experiments/retro_go/port/moy_rg_save.c calls, for a build of
// it with no console (tests/test_retro_save.py): harness.c answers each from
// the test's functions.
#ifndef RETRO_SAVE_HARNESS_CART_H
#define RETRO_SAVE_HARNESS_CART_H

#include <stdint.h>

int32_t moy_read(const char *name, int32_t name_len, int32_t offset, void *dst, int32_t len);
int32_t moy_write(const char *path, int32_t path_len, const void *data, int32_t len);
int32_t moy_erase(const char *path, int32_t path_len);
int32_t moy_list(const char *prefix, int32_t prefix_len, int32_t index, char *dst, int32_t dst_len);
int32_t moy_cfg(const char *key, int32_t key_len, char *dst, int32_t dst_len);
void moy_rect(int32_t x, int32_t y, int32_t w, int32_t h, int32_t c);
void moy_print(const char *s, int32_t len, int32_t x, int32_t y, int32_t c);

// The module's end is the test's to call (harness_end), not this process's.
int harness_atexit(void (*fn)(void));
#define atexit harness_atexit
// The writer's sleep, where the test ends its thread (harness_stop).
#include <unistd.h>
int harness_usleep(useconds_t us);
#define usleep harness_usleep

#endif
