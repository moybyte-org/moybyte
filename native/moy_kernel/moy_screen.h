// moy_screen: the console's screen this start, which way it is turned and which way up.
#ifndef MOY_SCREEN_H
#define MOY_SCREEN_H

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

// The console's screen this start (MOY_KERNEL_PANEL_W x H, the board's own
// orientation), turned a quarter (W and H exchanged) on a board whose
// [panel] orientations names both (moy_board()->turns) when the console
// keeps it turned (Settings' Screen, moy_kernel.screen). Read once a start:
// the panel, the kernel's screens, the touch map and the console all take
// this one answer, and a change waits for the next start.
bool moy_kernel_turned(void);
int moy_kernel_screen_w(void);
int moy_kernel_screen_h(void);
// How far that screen is turned onto the glass's own scan, in degrees
// counter-clockwise (the PPA's convention): MOY_KERNEL_PANEL_ROT, or
// MOY_KERNEL_PANEL_ROT_TURNED while it is turned. 0 on a panel whose driver
// turns the picture itself.
int moy_kernel_screen_rot(void);
#ifndef MOY_KERNEL_PANEL_ROT_TURNED
#define MOY_KERNEL_PANEL_ROT_TURNED MOY_KERNEL_PANEL_ROT
#endif
// Whether the glass's own scan is the turned screen's, whose pictures then go
// out as they are; else it is the board's own (a driver that turns the
// picture itself has the own one at 0 too).
#define MOY_KERNEL_PANEL_NATIVE_TURNED (MOY_KERNEL_PANEL_ROT != 0 && MOY_KERNEL_PANEL_ROT_TURNED == 0)
// Whether the console's screen is the other way up this start: half a turn
// more, whichever quarter it stands in, on a board whose panel scans either
// way (board.toml's [panel] flips, moy_board()->flips). The panel does it by
// its own scan direction (MADCTL), so no picture costs more; every buffer
// holds what it would the other way, and only the panel's bring-up and the
// touch map ask. A key of its own beside the turn's: a firmware from before
// it reads the turn it knows and stands the board's own way up.
bool moy_kernel_flipped(void);
int moy_kernel_flip_kept(void);
bool moy_kernel_flip_keep(bool on);
// The kept turn for the next start: 1 turned, 0 the board's own, -1 a board
// that turns not at all; keep(on) writes it (only when it changes) and says
// whether it wrote.
int moy_kernel_turn_kept(void);
bool moy_kernel_turn_keep(bool on);

#ifdef __cplusplus
}
#endif

#endif // MOY_SCREEN_H
