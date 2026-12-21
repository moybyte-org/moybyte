// The port's two halves (README.md): moy_sdl.c, SDL2's window, keyboard and
// audio over the cart and the cart's hooks, the same on every target; and the
// step, which runs Retro-Go's threads and lets the emulator run one frame an
// update: step_pthread.c on a chip (threads), step_coro.c in wasm
// (coroutines under Asyncify).
#ifndef MOY_RG_H
#define MOY_RG_H

void moy_rg_main(void);         // the core's entry (main_<core>.c), the emulator's thread

// The emulator's thread made (not run yet); then `n` frames of it an update
// (a batch ahead on a chip, step_pthread.c), Retro-Go's other threads
// running meanwhile.
void step_start(void);
void step_frames(int n);

// Guards what the emulator's thread hands the cart's hooks (the frame, the
// sound): a mutex natively, nothing between coroutines.
void step_lock(void);
void step_unlock(void);

#endif
