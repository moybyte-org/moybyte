// The Mega Drive's PSG a level at a time (gen_psg.c).
#ifndef GEN_PSG_H
#define GEN_PSG_H

#include <stdint.h>

#include "source/psg.h"

// The chip's next `frames` samples: `level` is handed each level it holds,
// as PSG_Update's samples have it, and for how many samples, in order.
void gen_psg_run(PSG *psg, uint32_t frames, void (*level)(int32_t v, uint32_t n));

#endif
