// The installer's port: what installer_main.c takes from the card and the
// screen. native/moy_installer/README.md has the design.

#ifndef INSTALLER_H
#define INSTALLER_H

#include "moy_kmem.h"
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// A line on the console, "MOYINST " first: the vocabulary the on-glass tools
// read (README.md, THE CONSOLE).
void inst_log(const char *fmt, ...) __attribute__((format(printf, 1, 2)));

// ---- the card (installer_card.c) ---------------------------------------------------
// update/<stem>.json read into `manifest` (`cap` bytes) and update/<stem>.bin's
// size, the image open for card_read: 1, or 0 with no card, no folder or no
// files (`why` says which). `stem`: "new" (staged) or "old" (the previous).
int card_find(const char *stem, char *manifest, size_t cap, size_t *mn, uint32_t *bin_len,
              const char **why);
// A tag for the staged pair, unchanged until a file of it changes: a refusal
// is not judged again for the same files.
uint32_t card_tag(void);
int card_read(uint32_t off, uint8_t *buf, size_t n);
// The staged pair installed: update/cur.* (the image before) become update/old.*,
// update/new.* become update/cur.*. `previous`: update/old.* was, and becomes
// update/cur.* (moy_install.h, THE CARD'S PAIRS).
void card_consume(bool previous);
// update/cur.* is an image that failed: its manifest goes, and with it the
// name (moy_install_consume).
void card_disown(void);
// The card let go: the next card_find brings it up again (a card swapped
// meanwhile included).
void card_down(void);

// `name` (from the card's root) into `buf`: 0 and its length, or -1.
int card_file(const char *name, char *buf, size_t cap, size_t *n);

// The battery too low to install: 1 (installer_power.c). A board without a
// floor (board.toml's [installer] battery_floor_mv) has no gauge here
// (MOY_INSTALLER_GAUGE 0), and nothing refuses.
#if defined(MOY_INSTALLER_BATTERY_FLOOR_MV)
#define MOY_INSTALLER_GAUGE 1
int moy_installer_power_low(void);
#else
#define MOY_INSTALLER_GAUGE 0
static inline int moy_installer_power_low(void) { return 0; }
#endif

// ---- the network (installer_net.c, where board.toml's [installer] names one) ---------
#if MOY_INSTALLER_HAS_NET
// The OS's request, the manifest it judged: 1 and its text, or 0.
int net_request(char *manifest, size_t cap, size_t *n);
// The request forgotten: the image it named is the boot's.
void net_forget(void);
// The station joined to a network the OS saved: 0, or -1 with why not.
int net_up(const char **why);
// The manifest's image opened from its start: 0 and its length, or -1.
int net_open(const char *manifest, size_t n, uint32_t *len, const char **why);
// The next `n` bytes (`off` where the last read ended), resumed by range
// requests across a dropped link: 0, or -1.
int net_read(uint32_t off, uint8_t *buf, size_t n);
void net_close(void);
// The channel's manifest, fetched over the joined station: the url the
// store's update/ota.json names for the channel, else the release's
// (moy_ota_release_url). 0 and its text, or -1 with why not.
int net_offer(char *manifest, size_t cap, size_t *n, const char **why);
#else
static inline int net_request(char *m, size_t cap, size_t *n) { (void)m, (void)cap, (void)n; return 0; }
static inline void net_forget(void) {}
static inline int net_up(const char **why) { *why = "no network"; return -1; }
static inline int net_open(const char *m, size_t n, uint32_t *len, const char **why) {
    (void)m, (void)n, (void)len;
    *why = "no network";
    return -1;
}
static inline int net_read(uint32_t off, uint8_t *buf, size_t n) { (void)off, (void)buf, (void)n; return -1; }
static inline void net_close(void) {}
static inline int net_offer(char *m, size_t cap, size_t *n, const char **why) {
    (void)m, (void)cap, (void)n;
    *why = "no network";
    return -1;
}
#endif

// ---- the screen (installer_screen.c over a panel's screen_*.c) ----------------------
#if MOY_INSTALLER_SCREEN
// The panel up: 0, or -1 with the step in `what`.
int screen_up(const char **what);
// The kernel's splash with a status line and, for `permille` >= 0, a track.
void screen_show(const char *status, int permille);
// The framebuffer as the console's `shot` prints it.
void screen_shot(void);
// The status line for a network that cannot be reached (`why`), into `line`.
void screen_trouble(char *line, size_t cap, const char *why);
#else
static inline int screen_up(const char **what) { *what = "no screen"; return -1; }
static inline void screen_show(const char *status, int permille) { (void)status; (void)permille; }
static inline void screen_shot(void) { inst_log("shot none"); }
static inline void screen_trouble(char *line, size_t cap, const char *why) {
    (void)cap, (void)why;
    line[0] = 0;
}
#endif

// Whether the console keeps its screen the other way up (native/moy_kernel/moy_screen.h).
bool screen_flipped(void);

// A panel's driver (screen_axs.c, screen_dsi.c): its framebuffer, panel-native,
// MOY_KERNEL_PANEL_W x _H turned by _ROT.
int panel_up(uint16_t **fb, const char **what);
// What the CPU wrote into the framebuffer made seen.
void panel_present(void);

#endif // INSTALLER_H
