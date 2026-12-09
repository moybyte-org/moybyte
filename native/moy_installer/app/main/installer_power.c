// The installer's battery check (moy_install.h, THE ORDER, step 1): no erase
// starts on a cell below board.toml's [installer] battery_floor_mv
// (MOY_INSTALLER_BATTERY_FLOOR_MV), which says why that floor. A board without
// one compiles nothing here, and installer.h answers for it.
//
// Two gauges, as the OS reads them:
//   - a cell behind a divider on an ADC pin (the battery row's `adc` and
//     `ratio`: the T-Deck), read as device/battery.py reads it: the mean of
//     eight calibrated reads at full attenuation, times the divider. On the
//     cable the charger holds the node at or above a full cell, and a
//     voltage no cell rests at (device/battery.py's NO_CELL_MV and
//     NO_CELL_HIGH_MV) is no cell: either way nothing refuses;
//   - the board's power manager (moy_board_power, the board's own C: the
//     CoreS3's AXP2101): on the cable (VBUS) or with no cell nothing refuses.

#if defined(MOY_INSTALLER_BATTERY_FLOOR_MV)

#include <stdlib.h>

#include "installer.h"

#define NO_CELL_MV 2500
#define NO_CELL_HIGH_MV 4400

// The cell's mV the last time the console was told, so a poll that asks
// every few seconds says it once.
static int said(int mv) {
    static int last = -1000;
    if (abs(mv - last) >= 50) {
        last = mv;
        return 1;
    }
    return 0;
}

#if defined(MOY_HAS_BATTERY_ADC)

#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_adc/adc_oneshot.h"

#include "moy_board.h"

#define SAMPLES 8

int moy_installer_power_low(void) {
    static adc_oneshot_unit_handle_t unit;
    static adc_cali_handle_t cali;
    static adc_channel_t ch;
    static int up = -1;
    if (up < 0) {
        adc_unit_t id;
        up = 0;
        if (adc_oneshot_io_to_channel(moy_board_pin("battery", "adc"), &id, &ch) != ESP_OK) {
            return 0;
        }
        adc_oneshot_unit_init_cfg_t u = {.unit_id = id};
        adc_oneshot_chan_cfg_t c = {.atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT};
        adc_cali_curve_fitting_config_t k = {.unit_id = id, .chan = ch, .atten = ADC_ATTEN_DB_12,
                                             .bitwidth = ADC_BITWIDTH_DEFAULT};
        if (adc_oneshot_new_unit(&u, &unit) != ESP_OK
            || adc_oneshot_config_channel(unit, ch, &c) != ESP_OK
            || adc_cali_create_scheme_curve_fitting(&k, &cali) != ESP_OK) {
            return 0;
        }
        up = 1;
    }
    if (up == 0) {
        return 0;
    }
    int sum = 0;
    for (int i = 0; i < SAMPLES; i++) {
        int mv = 0;
        if (adc_oneshot_get_calibrated_result(unit, cali, ch, &mv) != ESP_OK) {
            return 0;
        }
        sum += mv;
    }
    int cell = sum * MOY_INSTALLER_BATTERY_RATIO / SAMPLES;
    int none = cell < NO_CELL_MV || cell > NO_CELL_HIGH_MV;
    if (said(cell)) {
        inst_log("battery %d mV%s", cell, none ? " (no cell: the cable)" : "");
    }
    return !none && cell < MOY_INSTALLER_BATTERY_FLOOR_MV;
}

#else

// The board's power manager: 0 with whether the cable powers the board and
// the cell's mV (-1: no cell), or -1 when it does not answer.
int moy_board_power(int *vbus, int *cell_mv);

int moy_installer_power_low(void) {
    int vbus = 0, cell = -1;
    if (moy_board_power(&vbus, &cell) != 0) {
        return 0;
    }
    if (said(vbus ? 10000 + cell : cell)) {
        if (cell < 0) {
            inst_log("battery: no cell%s", vbus ? " (the cable)" : "");
        } else {
            inst_log("battery %d mV%s", cell, vbus ? " (the cable)" : "");
        }
    }
    return !vbus && cell >= 0 && cell < MOY_INSTALLER_BATTERY_FLOOR_MV;
}

#endif

#endif // MOY_INSTALLER_BATTERY_FLOOR_MV
