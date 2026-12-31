#ifndef MOY_CONSOLE_H
#define MOY_CONSOLE_H

// MOY_CONSOLE: this build draws a console of its own: a board whose
// mpconfigboard.h names a panel (MOY_KERNEL_PANEL), a host or the browser. A
// Zero has no windows, routes or editors, and its page keeps a player's files:
// what only those ask for is left out of its image, which on a C3 has one
// 2.1 MB slot and no PSRAM to spare.

#include "moy_platform.h"

#if defined(MOY_ON_BOARD) && __has_include("py/mpconfig.h")
#include "py/mpconfig.h"        // the installer's app has none, and no console
#endif

#if !defined(MOY_ON_BOARD) || defined(MOY_KERNEL_PANEL)
#define MOY_CONSOLE 1
#endif

#endif
