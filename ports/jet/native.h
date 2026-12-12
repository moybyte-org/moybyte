// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Nikola Jovicic
//
// Included after moybyte/cart.h in a Jet cart's native module (native.cpp):
// the clock the cart reads is a live one, as a wasm run's is, where the
// SDK adapter's moy_time is the frame's. The teapot times its render with it.
#ifndef JET_NATIVE_H
#define JET_NATIVE_H
#include <stdint.h>
#undef moy_time
#define moy_time jet_native_ms
#ifdef __cplusplus
extern "C"
#endif
int32_t jet_native_ms(void);
#endif
