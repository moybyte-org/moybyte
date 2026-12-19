// moy_axs_panel: the Guition JC3248W535's AXS15231B as facts -- its
// geometry, its QSPI opcodes and the init sequence proven on this glass.
// modmoy_axs.c drives it for the OS (its header has THE QSPI PROTOCOL and
// INIT) and native/moy_installer for the installer's screen.

#ifndef MOY_AXS_PANEL_FACTS_H
#define MOY_AXS_PANEL_FACTS_H

#include <stdint.h>

// PHYSICAL geometry (what the panel scans; the window + the bands): portrait.
#define MOY_AXS_PANEL_W      320
#define MOY_AXS_PANEL_H      480
// LOGICAL geometry (what the console draws; WIDTH/HEIGHT exports): the
// board's kernel screen (MOY_KERNEL_PANEL_W x H, mpconfigboard.h). The
// glass's own portrait ships straight; landscape is turned in the band copy
// (MOY_AXS_TURNED).
#define MOY_AXS_W            MOY_KERNEL_PANEL_W
#define MOY_AXS_H            MOY_KERNEL_PANEL_H
#define MOY_AXS_TURNED       (MOY_AXS_W != MOY_AXS_PANEL_W)

// 40 MHz -- the ESPHome data_rate proven on this glass. The QSPI bridge's
// ceiling is unpublished; do not raise without an on-glass A/B.
#define MOY_AXS_PCLK_HZ      (40 * 1000 * 1000)

// The QSPI opcodes (see THE QSPI PROTOCOL above).
#define AXS_OP_CMD1          0x02   // header byte 0: params follow on 1 line
#define AXS_OP_PIX4          0x32   // header byte 0: data follows on 4 lines
#define CMD_INVOFF           0x20
#define CMD_SLPOUT           0x11
#define CMD_DISPON           0x29
#define CMD_MADCTL           0x36
#define CMD_COLMOD           0x3A
#define CMD_RAMWR            0x2C

typedef struct {
    uint8_t cmd;
    uint8_t len;
    uint16_t delay_ms;
    uint8_t data[8];
} moy_axs_cmd_t;

// ESPHome's AXS15231 model init, verbatim, plus the DCS tail its display.py
// appends (PIXFMT/MADCTL/INVOFF/SLPOUT/DISPON) -- the sequence proven on this
// exact glass by the owner's working ESPHome build. See INIT in modmoy_axs.c.
static const moy_axs_cmd_t MOY_AXS_INIT[] = {
    { 0xBB, 8,   0, {0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x5A, 0xA5} },
    { 0xC1, 1,   0, {0x33} },
    { 0xBB, 8,   0, {0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00} },
    { CMD_COLMOD, 1, 0, {0x55} },      // RGB565
    { CMD_MADCTL, 1, 0, {0x00} },      // portrait-native, RGB order, no flips
    { CMD_INVOFF, 0, 0, {0} },
    { CMD_SLPOUT, 0, 130, {0} },
    { CMD_DISPON, 0, 20, {0} },
};

#endif // MOY_AXS_PANEL_FACTS_H
