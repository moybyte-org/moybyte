// moy_sd: the board's card, in C with no VM (docs/os_2026-11/system.md §2).
//
// The board names its card in its board.toml [hardware] table: which rows it
// has picks the card's driver at build time (MOY_HAS_<ROW>_<PIN>,
// tools/board_config.py's hw_defines), and their pins are the board's profile
// (native/moy_kernel/moy_board.h), read at the bring-up. moy_sd_card_up
// brings the card up from those alone, so the kernel can reach the
// card on a boot no VM has run in (the recovery floor's shell) and the
// console's Python (`moy_sd.up()`) calls the same C:
//
//   sdmmc0 {clk, cmd, d0[, d1..d3]}  an SDMMC card on slot 0 (the P4s; a row
//                               with no d1 is a 1-bit bus), its LDO
//                               switched on first where the profile names
//                               the register ([profile.card] ldo_reg, the P4s' LDO4)
//   spi2 {sd_cs, radio_cs}      an sdspi card ATTACHED to the panel's SPI2 (the
//                               T-Deck): the bus is esp_lcd's and is never
//                               initialised here, so the card comes up only
//                               after the panel, the radio's CS held high first
//   spi3 {sclk, mosi, miso, cs} an sdspi card on SPI3, whose bus is initialised
//                               here once (the Guition S3)
//
// The card is brought up once and never torn down (a teardown between ops is
// what hangs the T-Deck); only a failed bring-up gives back what it took. Its
// state is PSRAM. What a transfer moves through is made at bring-up and kept,
// so a transfer never allocates (moy_sd.c's header).

#ifndef MOY_SD_H
#define MOY_SD_H

#include <stdint.h>

// The board's card up: 0 and its sectors (a second call answers the card
// already up), else an esp_err_t with the step that failed in `*what`
// ("host_init", "card_init", ...). ESP_ERR_NOT_SUPPORTED where the board
// names no card.
int moy_sd_card_up(uint32_t *sectors, const char **what);

// A card on the panel's bus told to speak SPI, before the panel's first pixel:
// at least `ms`, what the panel's reset waits anyway (moy_sd.c, THE CARD'S
// FIRST WORD). Nothing where the card has a bus of its own.
void moy_sd_spi_mode(int ms);

// The card's sectors, 0 while it is not up.
uint32_t moy_sd_card_sectors(void);

// `count` sectors moved from or to `buf`, raising nothing: ESP_OK or the
// driver's error. What native/moy_store's card volume reads through.
int moy_sd_card_io(uint32_t start, uint8_t *buf, uint32_t count, int write);

// What the transfers met since boot (or the last reset): moy_sd.stats().
#define MOY_SD_HOLD_UNSTICK 255u
typedef struct {
    uint32_t calls, sectors;
    uint32_t errors;            // transfers that failed
    uint32_t nomem;             // of them, for want of memory (never, by design)
    uint32_t psram_stack;       // SPI transfers asked on a PSRAM stack (sdspi's bounce)
    uint32_t writes, written;   // of calls and sectors
    uint32_t read_us, write_us; // the transfers' time, the panel's turn waited for in it
    uint32_t hold_us;           // the longest one command held the SPI bus, 0 on SDMMC
    uint8_t hold_cmd;           // which: 17, 18 a read, 24, 25 a write, 0, 8, 55, 41 the init,
                                // MOY_SD_HOLD_UNSTICK the pass after a failed one
} moy_sd_stats_t;
const moy_sd_stats_t *moy_sd_stats(int reset);

// What the card took given back (a failed mount's): the device, the sdspi
// driver or the SDMMC slot; never the panel's bus.
void moy_sd_card_release(void);

#endif // MOY_SD_H
