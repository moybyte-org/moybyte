// moy_cores3: the CoreS3 SE's power chips in plain C (moy_cores3_power.c), the
// AXP2101 power manager and the AW9523 IO expander on the kernel's I2C bus
// (native/moy_kernel/moy_bus.h). The OS's module (modmoy_cores3.c) and the
// installer (native/moy_installer, board.toml's [installer] board_c) both
// take it: the rails before the panel, the light, the USB port's power and the
// battery.
//
// What the shared modules ask of it:
//   moy_lcd_board_up      native/moy_lcd's bring-up (MOY_LCD_BOARD_HOOKS) and
//                         the installer's panel: the rails, the expander's
//                         outputs and the panel's reset, before the bus
//                         exists; the light stays off
//   moy_lcd_board_light   the backlight, which is the AXP2101's DLDO1 voltage
//   moy_board_usb_vbus    the USB-C port's 5 V for a device on the USB host
//                         (native/moy_usb/moy_usb.h)
//   moy_board_power       whether the cable powers the board, and the cell's
//                         voltage: the installer's battery check

#ifndef MOY_CORES3_H
#define MOY_CORES3_H

#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"

#define MOY_CORES3_AXP 0x34
#define MOY_CORES3_AW 0x58

// A chip at `addr` on the kernel's bus, its handle kept in `*dev` (0xff: not
// yet added): 0, or -1 when it does not answer.
int moy_cores3_dev(uint8_t addr, uint8_t *dev);
int moy_cores3_rd(uint8_t addr, uint8_t *dev, uint8_t reg, uint8_t *out, size_t n);
int moy_cores3_wr(uint8_t addr, uint8_t *dev, uint8_t reg, uint8_t v);
// The AXP2101's registers from `reg`, through the one handle.
int moy_cores3_axp(uint8_t reg, uint8_t *out, size_t n);

esp_err_t moy_lcd_board_up(void);
int moy_lcd_board_light(int level);
int moy_board_usb_vbus(int on);
// 0 with whether the cable powers the board (VBUS) and the cell's mV (-1:
// no cell reads), or -1 when the AXP2101 does not answer.
int moy_board_power(int *vbus, int *cell_mv);
// The light's DLDO1 code now, 0 off.
int moy_cores3_light(void);

// The Faces Bottom3's bar written dark on both its pins, the bring-up's last
// step: the OS's module defines it (the bar is a MicroPython bitstream); weak,
// so the installer, which has none, leaves the bar as the boost found it.
void moy_cores3_bar_dark(void);

#endif // MOY_CORES3_H
