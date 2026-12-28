// moy_trial: a new OS image on trial, put on a console from afar.
//
// An image installed the ordinary way confirms itself once it painted and kept
// looping (moy_loop_board.c, b_healthy). One a computer sent over the network
// (`update try`, device/moy_ota_trial.py) proves nothing that way: it can paint
// and have no network, and then nobody reaches the console again. So it is on
// TRIAL: it does not confirm itself, and MOY_TRIAL_S after its start it marks
// itself bad and restarts, and the installer writes the previous image back
// from the card (native/moy_installer, THE BOOT LADDER), unless the computer
// reached it, looked it over and said `update keep`. A trial that crashes or
// hangs never gets there: the ladder counts its starts.
//
// THE RECORD is one NVS blob beside the installer's own keys, written by the
// old image before the installer is asked for: which image was running, which
// one is to be tried (each by the ELF hash its app description carries, so a
// boot knows itself without reading the slot), and the previous image's hash on
// the card. A boot compares itself with the two (moy_trial_boot). Every step is
// written to the record before it is acted on, so a power cut at any write is
// taken up by the next boot.
//
// AT THE END the previous image on the card is read whole and hashed first. A
// card that failed leaves the running image where it is, unconfirmed (HELD): an
// image that runs beats a console waiting for a card.
//
// The clock is a task of its own, started before the VM and only on a trial
// (moy_tasks.h, TRIAL): a console whose Python stopped, that hung before the
// frame's watchdog was armed (moy_wd.c), or that sits on the recovery floor,
// goes back too. The decisions are moy_trial.c, compiled on the
// host too; the NVS, the boot data and the card are moy_trial_board.c.
//
// Built where the board has an installer to write an image back (MOY_TRIAL,
// from board.toml's [installer], tools/board_config.py): on the rest nothing is
// ever on trial, and moy_kernel has no `trial`.

#ifndef MOY_TRIAL_H
#define MOY_TRIAL_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define MOY_TRIAL_S 600u                    // from the image's start to going back
#define MOY_TRIAL_VER 1
#define MOY_TRIAL_BUDGET 9                  // moy_install.h's MOY_INST_RETRIES * MOY_INST_FAULT
#define MOY_TRIAL_NVS "trial"               // in MOY_INSTALLER_NVS
#define MOY_TRIAL_OLD_BIN "/sd/update/old.bin"
#define MOY_TRIAL_OLD_JSON "/sd/update/old.json"

enum {
    MOY_TRIAL_NONE = 0,                     // no trial is known
    MOY_TRIAL_ARMED = 1,                    // the record's: from `try` until a boot settles it
    MOY_TRIAL_ON = 2,                       // this image is on trial
    MOY_TRIAL_BACK = 3,                     // the trial ended and the image before it runs
    MOY_TRIAL_KEPT = 4,                     // the image was kept
    MOY_TRIAL_OTHER = 5,                    // another image took its place
    MOY_TRIAL_ENDING = 6,                   // a boot's answer: it was to go back, go back now
};

// Why a trial went back.
enum {
    MOY_TRIAL_FELL = 0,                     // it did not stay up
    MOY_TRIAL_TIME = 1,                     // nobody kept it in time
    MOY_TRIAL_STORE = 2,                    // it would change the store's format
    MOY_TRIAL_UNINSTALLED = 3,              // it was never installed
    MOY_TRIAL_ASKED = 4,                    // `update back`
};

typedef struct {
    uint8_t ver, phase, why, starts;
    uint32_t old_size;                      // the previous image on the card
    uint8_t old_sha[32];
    uint8_t old_elf[32], new_elf[32];
} moy_trial_rec_t;

// What a boot of the image `elf` is, `rec` the record (NULL, or of another
// version: none) and `restored` whether the installer wrote the previous image
// back since `try`. The record is brought up to date in place; the caller
// writes it where it moved. ON counts the start.
int moy_trial_boot(moy_trial_rec_t *rec, const uint8_t elf[32], bool restored);

// Whether the trial's time is up `s` seconds after its image started.
bool moy_trial_due(uint32_t s);

// -- the board's (moy_trial_board.c) ------------------------------------------------

typedef struct {
    int phase, why, starts;
    uint32_t s;                             // since this start
    int given;                              // of MOY_TRIAL_BUDGET, what its restarts cost so far
    bool held;                              // its time is up and the card does not read
} moy_trial_info_t;

#if MOY_TRIAL
// The boot's, before the VM starts: the record read, and on a trial its clock
// started.
void moy_trial_begin(void);
bool moy_trial_on(void);
void moy_trial_info(moy_trial_info_t *out);
// Each on the VM's task; 0, or an errno.
int moy_trial_arm(const uint8_t new_elf[32], const uint8_t old_sha[32], uint32_t old_size);
int moy_trial_disarm(void);
int moy_trial_keep(void);
// The trial ended now, for `why`: does not return where the image goes back.
int moy_trial_end(int why);
#else
static inline void moy_trial_begin(void) {
}
static inline bool moy_trial_on(void) {
    return false;
}
#endif

#endif // MOY_TRIAL_H
