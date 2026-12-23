// tests/elf_loader_harness: the loader's log, to stderr.
#pragma once
#include <stdio.h>
#define ESP_LOGE(t, f, ...) fprintf(stderr, "E %s: " f "\n", t, ##__VA_ARGS__)
#define ESP_LOGW ESP_LOGE
#define ESP_LOGI(t, ...) ((void)(t))
#define ESP_LOGD(t, ...) ((void)(t))
#define ESP_LOGV(t, ...) ((void)(t))
