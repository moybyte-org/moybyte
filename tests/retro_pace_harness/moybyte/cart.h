// The cart verbs port/moy_sdl.c calls, for tests/test_retro_pace.py.
#include <stdint.h>
enum { MOY_LEFT, MOY_RIGHT, MOY_UP, MOY_DOWN, MOY_A, MOY_B, MOY_RUN, MOY_START, MOY_SELECT };
int32_t moy_btn(int32_t b, int32_t player);
int32_t moy_pmem(int32_t cell, int32_t v, int32_t set);
int32_t moy_snd(const int16_t *s, int32_t n);
void moy_blit565(const uint16_t *px);
