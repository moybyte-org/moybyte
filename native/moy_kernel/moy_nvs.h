// moy_nvs: the kernel's one door to NVS.
//
// NVS is flash, and a flash read or write turns the cache off. A task with its
// stack in PSRAM (moy_tasks.h) then stands on a stack that is not there: an
// interrupt inside that moment saves onto it and the core hangs until the
// interrupt watchdog. So such a task is refused, and the console line says so.
// Its caller asks on the VM's task instead, or takes the value along.
//
// Nothing in native/ calls nvs_open but this (tests/test_flash_doors.py).

#ifndef MOY_NVS_H
#define MOY_NVS_H

#include <stdbool.h>

#include "esp_cpu.h"
#include "esp_memory_utils.h"
#include "esp_rom_sys.h"
#include "nvs.h"

// Whether the running task may use flash: its stack is internal.
static inline bool moy_nvs_here(void) {
    return !esp_ptr_external_ram((const void *)esp_cpu_get_sp());
}

static inline esp_err_t moy_nvs_open(const char *ns, nvs_open_mode_t mode, nvs_handle_t *h) {
    if (!moy_nvs_here()) {
        esp_rom_printf("KERNEL nvs: %s refused, asked on a stack in PSRAM\r\n", ns);
        return ESP_ERR_INVALID_STATE;
    }
    return nvs_open(ns, mode, h);
}

#endif // MOY_NVS_H
