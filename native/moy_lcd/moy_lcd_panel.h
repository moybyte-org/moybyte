// moy_lcd_panel: the two SPI panels' facts -- the ST7789 of the T-Deck and
// the ILI9342C of the CoreS3 (MOY_LCD_PANEL_ILI9342) -- as data: the command
// bytes esp_lcd's driver does not send, each panel's vendor block and its
// MADCTL. modmoy_lcd.c drives them for the OS (its header has INIT and
// ROTATION) and native/moy_installer for the installer's screen.

#ifndef MOY_LCD_PANEL_H
#define MOY_LCD_PANEL_H

#include <stdint.h>

// The panel's size is the part's: both are 320x240 landscape as driven.
#define MOY_LCD_W            320
#define MOY_LCD_H            240

// ST7789 command bytes used directly (the ones esp_lcd's driver does not send).
#define CMD_NORON     0x13
#define CMD_NOP       0x00
#define CMD_CASET     0x2A
#define CMD_RASET     0x2B
#define CMD_RAMWR     0x2C
#define CMD_MADCTL    0x36
#define CMD_B6        0xB6   // undocumented on ST7789; proven on this glass
#define CMD_PORCTRL   0xB2
#define CMD_GCTRL     0xB7
#define CMD_VCOMS     0xBB
#define CMD_LCMCTRL   0xC0
#define CMD_VDVVRHEN  0xC2
#define CMD_VRHS      0xC3
#define CMD_VDVSET    0xC4
#define CMD_FRCTR2    0xC6
#define CMD_PWCTRL1   0xD0
#define CMD_PGC       0xE0
#define CMD_NGC       0xE1

// One init-sequence entry: command + up to 15 params + a post-delay.
typedef struct {
    uint8_t cmd;
    uint8_t len;
    uint16_t delay_ms;
    uint8_t data[15];
} moy_lcd_cmd_t;

// The vendor block IDF's esp_lcd_panel_st7789 does not send. Order and values
// follow lvgl_micropython's _st7789_init.py (MIT, modmoy_lcd.c's INIT note), minus
// the pieces esp_lcd_panel_reset/init already did (SWRESET, SLPOUT, MADCTL,
// COLMOD) and minus the I80-only RAMCTRL byte-swap branch, which does not apply
// to an SPI panel.
#ifdef MOY_LCD_PANEL_ILI9342
// The ILI9342C's vendor block (the CoreS3): M5GFX's Panel_ILI9342 list0, MIT
// (lovyan03/LovyanGFX), minus what esp_lcd_panel_init already sent (SLPOUT,
// MADCTL, COLMOD) and the INVON/DISPON its driver sends after it. The ILI9342E
// a later CoreS3 batch carries takes a different block, and an E answers the
// read-back M5GFX's identify_panel_variant uses; this build sends the C's.
static const moy_lcd_cmd_t MOY_LCD_INIT[] = {
    { 0xC8,  3,  0, {0xFF, 0x93, 0x42} },               // SETEXTC
    { 0xC0,  2,  0, {0x12, 0x12} },                     // PWCTR1
    { 0xC1,  1,  0, {0x03} },                           // PWCTR2
    { 0xC5,  1,  0, {0xF2} },                           // VMCTR1
    { 0xB0,  1,  0, {0xE0} },
    { 0xF6,  3,  0, {0x01, 0x00, 0x00} },
    { CMD_PGC, 15, 0, {0x00, 0x0C, 0x11, 0x04, 0x11, 0x08, 0x37, 0x89,
                       0x4C, 0x06, 0x0C, 0x0A, 0x2E, 0x34, 0x0F} },
    { CMD_NGC, 15, 0, {0x00, 0x0B, 0x11, 0x05, 0x13, 0x09, 0x33, 0x67,
                       0x48, 0x07, 0x0E, 0x0B, 0x2E, 0x33, 0x0F} },
    { 0xB6,  4,  0, {0x08, 0x82, 0x1D, 0x04} },         // DFUNCTR
    { 0x38,  0,  0, {0} },                              // IDMOFF
};
#else
static const moy_lcd_cmd_t MOY_LCD_INIT[] = {
    { CMD_NORON,    0,   0, {0} },
    { CMD_B6,       2,   0, {0x0A, 0x82} },
    { CMD_PORCTRL,  5,   0, {0x0C, 0x0C, 0x00, 0x33, 0x33} },
    { CMD_GCTRL,    1,   0, {0x35} },
    { CMD_VCOMS,    1,   0, {0x28} },
    { CMD_LCMCTRL,  1,   0, {0x0C} },
    { CMD_VDVVRHEN, 1,   0, {0x01} },
    { CMD_VRHS,     1,   0, {0x13} },
    { CMD_VDVSET,   1,   0, {0x20} },
    { CMD_FRCTR2,   1,   0, {0x0F} },
    { CMD_PWCTRL1,  2,   0, {0xA4, 0xA1} },
    { CMD_PGC,     14,   0, {0xD0, 0x00, 0x02, 0x07, 0x0A, 0x28, 0x32,
                             0x44, 0x42, 0x06, 0x0E, 0x12, 0x14, 0x17} },
    { CMD_NGC,     14,   0, {0xD0, 0x00, 0x02, 0x07, 0x0A, 0x28, 0x31,
                             0x54, 0x47, 0x0E, 0x1C, 0x17, 0x1B, 0x1E} },
};
#endif

#ifdef MOY_LCD_PANEL_ILI9342
// The ILI9342C is landscape-native: the BGR bit alone (M5GFX's rotation 0 on
// the CoreS3).
#define MOY_LCD_MADCTL       0x08
#else
// The ST7789 is portrait-native: MV|MX plus the BGR bit, the landscape the
// console draws (esp_lcd's swap_xy + mirror(x) on a BGR panel).
#define MOY_LCD_MADCTL       0x68
#endif

// The same screen the other way up: MY and MX, both turned over.
#define MOY_LCD_MADCTL_FLIP  0xC0

#endif // MOY_LCD_PANEL_H
