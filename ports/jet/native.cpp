// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Nikola Jovicic
//
// A Jet cart's native module (tools/jet_cart.py --native): what its runtime.cpp
// is to its wasm module. The cart's C++ is compiled with moybyte/cart.h
// included first, so its moy_ verbs are the SDK adapter's (sdk/src/moycart.c),
// which calls the hooks below; this file gives those hooks the cart's own
// (cart_init, cart_update, cart_draw) and holds the live clock native.h names
// and the C++ runtime a module links none of. The heap is the SDK C library's
// malloc, which reports no peak, so the HUD's heap cells read 0. par's items
// are the SDK adapter's moy_par's (sdk/src/moycart.c): the frame's thread and
// a lane take them in turn, each on its own thread's stack.
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <time.h>

#include <new>

#include "moybyte/atomics.h"
#include "native.h"

// Jet's atomics are the counts of its shared_ptrs, made and dropped as a
// scene loads, before par has a lane.
MOYBYTE_ATOMICS_NOT_SHARED;

void cart_init(void);
void cart_update(float dt);
void cart_draw(void);

extern "C" {

void init(void) { cart_init(); }
void update(float dt) { cart_update(dt); }
void draw(void) { cart_draw(); }

struct CartJob {
    void (*fn)(int i, void *ctx);
    void *ctx;
};

void par_item(int32_t i, int32_t arg)
{
    const CartJob *job = (const CartJob *)(uintptr_t)arg;
    job->fn(i, job->ctx);
}

int32_t jet_native_ms(void)
{
    static int64_t start = -1;
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    int64_t now = (int64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
    if (start < 0) start = now;
    return (int32_t)(now - start);
}

// The loader runs the module's constructors before its entry.
void __wasm_call_ctors(void) { }

size_t cart_heap_peak(void) { return 0; }
size_t cart_heap_size(void) { return 0; }
size_t cart_item_stack_peak(void) { return 0; }

void cart_par(int n, void (*fn)(int i, void *ctx), void *ctx)
{
    CartJob job = {fn, ctx};
    moy_par(n, (int32_t)(uintptr_t)&job, nullptr, 0);
}

}  // extern "C"

void *operator new(size_t n) { return malloc(n ? n : 1); }
void *operator new[](size_t n) { return malloc(n ? n : 1); }
void *operator new(size_t n, const std::nothrow_t &) noexcept { return malloc(n ? n : 1); }
void *operator new[](size_t n, const std::nothrow_t &) noexcept { return malloc(n ? n : 1); }
void operator delete(void *p) noexcept { free(p); }
void operator delete[](void *p) noexcept { free(p); }
void operator delete(void *p, size_t) noexcept { free(p); }
void operator delete[](void *p, size_t) noexcept { free(p); }

// The library's failures, built without exceptions: the cart ends.
namespace std {
const nothrow_t nothrow{};
[[noreturn]] void __throw_length_error(const char *) { abort(); }
[[noreturn]] void __throw_bad_alloc() { abort(); }
[[noreturn]] void __throw_bad_array_new_length() { abort(); }
}  // namespace std
