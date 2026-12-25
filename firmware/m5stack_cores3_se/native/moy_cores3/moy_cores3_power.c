// moy_cores3_power: the CoreS3 SE's power chips in plain C, no MicroPython:
// the AXP2101 power manager (0x34) and the AW9523 IO expander (0x58) that
// holds the panel's reset and the amplifier's enable, on the kernel's I2C bus
// (native/moy_kernel/moy_bus.h). moy_cores3.h says who asks what of it.
//
// The sequences are M5Stack's, MIT: M5Unified's Power_Class::begin for the
// CoreS3 (the AXP2101's rails, its power key, charge voltage and TS pin) and
// M5GFX's board_detect pmic_ops (the expander's outputs and modes) and
// Light_M5StackCoreS3 (the DLDO1 light); the register maps are the parts'
// datasheets. README.md beside this tree lists each step with its source.

#include "driver/gpio.h"
#include "esp_err.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "moy_bus.h"
#include "moy_cores3.h"

#define AXP_ADDR MOY_CORES3_AXP
#define AW_ADDR MOY_CORES3_AW
#define BUS_MS 50

#pragma weak moy_cores3_bar_dark

// The AW9523's ports: P0 output 0x02, P1 output 0x03, P0/P1 direction 0x04/0x05
// (1 an input), the global control 0x11 (bit 4: P0 push-pull) and the LED-mode
// switches 0x12/0x13 (1 a GPIO).
//   P0: 0 touch reset, 1 BUS_OUT_EN (the M-Bus 5 V out), 2 the amplifier's
//       enable, 3 and 4 inputs, 5 USB_OTG_EN (the boost's 5 V out of the
//       USB-C port, which then no longer feeds the AXP2101)
//   P1: 0 the camera's reset (the SE has none), 1 the panel's reset, 2 the
//       touch INT and 3 the amplifier's INT as inputs, 7 the SY7088 boost
#define AW_P0 0x02
#define AW_P1 0x03
#define AW_P0_TOUCH_RST 0x01
#define AW_P0_BUS_OUT 0x02
#define AW_P0_AMP 0x04
#define AW_P0_USB_OTG 0x20
#define AW_P1_LCD_RST 0x02
#define AW_P1_BOOST 0x80

static uint8_t s_axp = 0xff, s_aw = 0xff;
static uint8_t s_ldo;               // AXP2101 0x90, as last written
static int s_step;                  // the light's code, 0 off

int moy_cores3_dev(uint8_t addr, uint8_t *d) {
    if (*d == 0xff && moy_bus_add(addr, BUS_MS, d) != MOY_BUS_OK) {
        return -1;
    }
    return 0;
}

int moy_cores3_wr(uint8_t addr, uint8_t *d, uint8_t reg, uint8_t v) {
    uint8_t b[2] = {reg, v};
    return moy_cores3_dev(addr, d) == 0 && moy_bus_write(*d, b, 2) == MOY_BUS_OK ? 0 : -1;
}

int moy_cores3_rd(uint8_t addr, uint8_t *d, uint8_t reg, uint8_t *out, size_t n) {
    return moy_cores3_dev(addr, d) == 0 && moy_bus_write_read(*d, &reg, 1, out, n) == MOY_BUS_OK ? 0 : -1;
}

static int bits(uint8_t addr, uint8_t *d, uint8_t reg, uint8_t set, uint8_t clear) {
    uint8_t v;
    if (moy_cores3_rd(addr, d, reg, &v, 1) != 0) {
        return -1;
    }
    return moy_cores3_wr(addr, d, reg, (uint8_t)((v | set) & ~clear));
}

#define AXP(reg, v) moy_cores3_wr(AXP_ADDR, &s_axp, (reg), (v))
#define AW(reg, v) moy_cores3_wr(AW_ADDR, &s_aw, (reg), (v))

int moy_cores3_axp(uint8_t reg, uint8_t *out, size_t n) {
    return moy_cores3_rd(AXP_ADDR, &s_axp, reg, out, n);
}

// The rails and the expander, then the panel's reset pulse. The light (DLDO1)
// stays off: it powers up at 3.3 V, full, so it is left to the first frame.
esp_err_t moy_lcd_board_up(void) {
    int e = 0;
    // A DCDC dip below 85% (inrush on a weak USB supply) latches the AXP2101
    // off until its key; let the S3 brown out and restart instead.
    e |= bits(AXP_ADDR, &s_axp, 0x23, 0, 0x1F);
    // The expander: outputs written before the directions, so every pin
    // switched to an output comes up at its level.
    // BUS_OUT_EN puts 5 V on the M-Bus: without it a base's parts (the
    // Bottom3's LED bar) have no supply on USB power.
    // USB_OTG_EN off: the port is the board's input at every start, whatever
    // the expander kept through the reset (moy_board_usb_vbus).
    e |= bits(AW_ADDR, &s_aw, AW_P0, AW_P0_TOUCH_RST | AW_P0_BUS_OUT | AW_P0_AMP, AW_P0_USB_OTG);
    e |= bits(AW_ADDR, &s_aw, AW_P1, 0x01 | AW_P1_LCD_RST | AW_P1_BOOST, 0);
    e |= AW(0x04, 0x18);
    e |= AW(0x05, 0x0C);
    e |= AW(0x11, 0x10);
    e |= AW(0x12, 0xFF);
    e |= AW(0x13, 0xFF);
    // The LDOs: ALDO1 1.8 V (the AW88298), ALDO2 3.3 V (the ES7210), ALDO3
    // 3.3 V (the camera's, on no SE), ALDO4 3.3 V (the TF slot), BLDO1 and 2;
    // DLDO1, the light, off.
    s_ldo = 0x3F;
    e |= AXP(0x92, 18 - 5);
    e |= AXP(0x93, 33 - 5);
    e |= AXP(0x94, 33 - 5);
    e |= AXP(0x95, 33 - 5);
    e |= AXP(0x90, s_ldo);
    e |= AXP(0x27, 0x00);           // the power key: hold 1 s on, 4 s off
    e |= AXP(0x69, 0x11);           // the charge LED
    e |= AXP(0x10, 0x30);           // off-discharge on
    e |= AXP(0x30, 0x0F);           // the ADCs: battery, VBUS, VSYS, TS
    // The cell is a 4.2 V one, and a unit's power-on charge voltage can be a
    // reserved code; set before TS stops reading as a cold cell.
    e |= bits(AXP_ADDR, &s_axp, 0x64, 0x03, 0x04);
    e |= bits(AXP_ADDR, &s_axp, 0x50, 0x10, 0);    // TS: an input, not the charger's
    // The panel's and the touch chip's resets, through the expander: neither
    // chip loses power over a reboot, and an FT6336U that stopped answering
    // answers again only after one.
    e |= bits(AW_ADDR, &s_aw, AW_P1, 0, AW_P1_LCD_RST);
    e |= bits(AW_ADDR, &s_aw, AW_P0, 0, AW_P0_TOUCH_RST);
    vTaskDelay(pdMS_TO_TICKS(10));
    e |= bits(AW_ADDR, &s_aw, AW_P1, AW_P1_LCD_RST, 0);
    e |= bits(AW_ADDR, &s_aw, AW_P0, AW_P0_TOUCH_RST, 0);
    vTaskDelay(pdMS_TO_TICKS(120));
    // The bar is powered from the boost just switched on and can come up lit:
    // dark on either of its pins, before the speaker's I2S takes G13.
    if (moy_cores3_bar_dark != NULL) {
        moy_cores3_bar_dark();
    }
    s_step = 0;
    return e == 0 ? ESP_OK : ESP_FAIL;
}

// The USB-C port's 5 V for the USB host (native/moy_usb/moy_usb.h), the
// schematic's (Sch_M5_CoreS3_SE_v1.0, page 6): the SY7088 boost (P1 7) feeds
// BUS_OUT through U14 (BUS_OUT_EN, P0 1, on since the bring-up), and
// USB_OTG_EN (P0 5) turns U17 on, BUS_OUT to the port, and U18 off, the port
// to the AXP2101's VBUS input. So it is never driven while the AXP2101 sees
// VBUS (0x00 bit 5): the port already has 5 V from a computer, a charger or a
// powered adapter, which the boost would push against, and on no battery the
// board would cut its own supply. M5Unified's setUsbOutput is the same bit.
int moy_board_usb_vbus(int on) {
    if (!on) {
        bits(AW_ADDR, &s_aw, AW_P0, 0, AW_P0_USB_OTG);
        return 0;
    }
    uint8_t st;
    if (moy_cores3_rd(AXP_ADDR, &s_axp, 0x00, &st, 1) != 0 || (st & 0x20)) {
        return 0;
    }
    if (bits(AW_ADDR, &s_aw, AW_P1, AW_P1_BOOST, 0) != 0
        || bits(AW_ADDR, &s_aw, AW_P0, AW_P0_USB_OTG, 0) != 0) {
        return 0;
    }
    return 1;
}

// DLDO1's voltage is the light: 0.5 V + 0.1 V a code, lit from code 20 (2.5 V)
// to 28 (3.3 V), M5GFX's (level + 641) >> 5 over its 0..255 brightness, which
// is MOY_LIGHT_FULL's scale. Answers the step, 1..9, or 0 off.
int moy_lcd_board_light(int level) {
    int code = level <= 0 ? 0 : (level + 641) >> 5;
    if (code == s_step) {
        return code ? code - 19 : 0;
    }
    if (code) {
        AXP(0x99, (uint8_t)code);
        if (!(s_ldo & 0x80)) {
            s_ldo |= 0x80;
            AXP(0x90, s_ldo);
        }
    } else if (s_ldo & 0x80) {
        s_ldo &= (uint8_t)~0x80;
        AXP(0x90, s_ldo);
    }
    s_step = code;
    return code ? code - 19 : 0;
}

int moy_cores3_light(void) {
    return s_step;
}

// Register 0x00: bit 5 VBUS, bit 3 a cell present; 0x34..0x35 the cell's
// voltage in mV (14 bits). A present bit over a voltage no cell rests at is
// no cell (the SE has none of its own; a battery base carries one).
int moy_board_power(int *vbus, int *cell_mv) {
    uint8_t st, v[2];
    if (moy_cores3_axp(0x00, &st, 1) != 0 || moy_cores3_axp(0x34, v, 2) != 0) {
        return -1;
    }
    int mv = ((v[0] & 0x3F) << 8) | v[1];
    *vbus = (st & 0x20) != 0;
    *cell_mv = (st & 0x08) && mv >= 2500 ? mv : -1;
    return 0;
}
