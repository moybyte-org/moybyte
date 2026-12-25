#ifndef MOY_WASM_THREAD_H
#define MOY_WASM_THREAD_H

#include <stdbool.h>
#include <stdint.h>
#include <pthread.h>

// A joinable pthread named "moy_wasm" with its stack of `stack_bytes` in PSRAM
// or internal SRAM, pinned to `core` at `prio`. 0, or an errno.
int moy_wasm_spawn(pthread_t *tid, void *(*fn)(void *), void *arg,
                   uint32_t stack_bytes, bool psram, int core, int prio);

// MADE AT THE BOOT, on the VM's task and before its heap: what the first run
// makes once and never gives back -- that task's pthread configuration,
// ESP-IDF's thread list's lock and the runtime's own -- 128 bytes that would
// else land wherever the heap has room in the middle of a session and part its
// free space for good. A thread starts the runtime on a small pool and stops
// it, as a run does.
void moy_wasm_ready(void);

// What the runtime's native-stack check reads: off the exec env, the
// boundary it compares against, the one the embedder handed it and the thread
// that last entered it; off its AOT module, the largest entry of the stack
// sizes each function's entry check subtracts (0 for an interpreted one).
void moy_wasm_env_stack(void *env, void **bound, void **user, pthread_t *by,
                        uint32_t *size_max);

#endif
