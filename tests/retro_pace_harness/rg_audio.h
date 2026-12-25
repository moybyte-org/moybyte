// Retro-Go's rg_audio.h, the part port/moy_sdl.c names.
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
typedef struct {
    int16_t left, right;
} rg_audio_frame_t;
typedef struct {
    const char *name;
    bool (*init)(int device, int rate);
    bool (*deinit)(void);
    bool (*submit)(const rg_audio_frame_t *frames, size_t count);
    bool (*set_mute)(bool mute);
    bool (*set_volume)(int percent);
    bool (*set_sample_rate)(int rate);
    const char *(*get_error)(void);
} rg_audio_driver_t;
