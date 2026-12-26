// moy_install: the installer's decisions, in pure C over a port's operations
// (README.md has the design; native/moy_installer/app is the ESP-IDF port).
//
// THE ORDER IS THE INVARIANT. moy_install_run takes an image to the one app
// slot in this order, and stops at the first step that fails:
//
//   1. the manifest judged (board, signature under the baked keys), its size
//      the source's and inside the slot, the battery not low (where a board
//      has a gauge), and, from a card, the staged bytes hashing to its sha256;
//   2. the next boot pointed at the installer (MOY_INST_TO_INSTALLER) and
//      checked to;
//   3. the slot's span erased, the image written (from the network, read as
//      it streams), read back and hashed against the manifest, and the slot
//      verified as an app image;
//   4. the boot count for the new image forgotten, then the next boot pointed
//      at the slot (MOY_INST_TO_SLOT); the source consumed.
//
// A failure or a power cut anywhere before 4 leaves the next boot the
// installer's, which finds its source again and starts over; nothing before 2
// touches flash. A card's image is whole before the erase, so a bad one is
// refused with the slot untouched. A streamed one cannot be (`stream`): a
// download that breaks, or bytes that are not the manifest's, are found
// after the erase, and the boot stays the installer's until a download
// verifies. tests/test_moy_installer.py cuts the run after every operation,
// fails each one in turn, and holds this for both.

// THE BOOT LADDER (moy_install_settle): with nothing to install, the slot's
// image boots when it verifies and was not ABORTED or INVALID; an ABORTED one
// that verifies gets more boots, counted where a power cut keeps the count;
// anything else waits for a source. Any reset before the new OS confirms
// itself marks it ABORTED, a person's, a power cut's or a tool's (two in one
// first boot stranded a good image on 2026-12-08), so the reset that brought
// the installer up says what each boot costs: one the image made (a panic, a
// watchdog, a brownout, its own restart: `fault`) costs MOY_INST_FAULT, one
// from outside (power-on, the reset pin, USB or JTAG) costs 1, out of
// MOY_INST_RETRIES * MOY_INST_FAULT. An image that crashes at boot gets
// MOY_INST_RETRIES more boots; a good one survives that many resets from
// outside, and one that hangs where no watchdog sees it still reaches the
// wait after as many power cycles. A boot the ladder gives to a slot that was
// not ABORTED (a cable install's first, an image that confirmed itself)
// starts the count again.
//
// THE PREVIOUS IMAGE (moy_install_restore; owner, 2026-12-09): where the
// ladder says wait and nothing is staged, the installer writes the previous
// image back from the card (update/old.bin, installed before the image in
// the slot, with its manifest update/old.json), judged and hashed before the
// erase as any card install. Once per previous image: the tag of the one
// written back is kept, so an image that fails after its restore waits for a
// staged image, the network or a cable, never a loop between two bad ones;
// a staged install starts that again.
//
// THE CHANNEL'S IMAGE (moy_install_offer, 2026-12-18): where the
// ladder says wait, no request is pending and no previous image is written
// back (no card in use, or none on it), a console whose installer speaks the
// network fetches its channel's manifest itself -- the store's
// update/ota.json where one names the channel, as the OS reads it, else the
// release's (moy_ota_release_url) -- and installs that image when it judges,
// fits this partition table and is not the image already in the slot: the
// same image would only fail again. A boot tries it a bounded number of
// times, then says what else installs an OS (a card or a cable) and waits.

#ifndef MOY_INSTALL_H
#define MOY_INSTALL_H

#include <stddef.h>
#include <stdint.h>

#include "moy_ota.h"

#define MOY_INST_CHUNK 0x10000u      // a read, a write and a hash step
#define MOY_INST_SECTOR 0x1000u      // the erase's unit

enum { MOY_INST_TO_INSTALLER = 0, MOY_INST_TO_SLOT = 1 };

// What moy_install_run did.
enum {
    MOY_INST_DONE = 0,              // installed: restart into the slot
    MOY_INST_REFUSED = 1,           // refused before anything was touched
    MOY_INST_FAILED = 2,            // failed after: the next boot is the installer's
    MOY_INST_BAD = 3,               // the manifest's bytes, but no app this slot boots:
                                    // the source is not taken up again
    MOY_INST_LOW = 4,               // the battery too low to start: nothing touched, and
                                    // the source is taken up again once it is not
};

// The stage a progress call reports.
enum { MOY_INST_CHECKING = 0, MOY_INST_WRITING = 1, MOY_INST_VERIFYING = 2 };

typedef struct {
    void *ctx;
    uint32_t slot_size;
    // 1: the source is read once, in order, as the write needs it (the
    // network); 0: it can be read twice, hashed whole before the erase (a card).
    int stream;
    // The source's `n` bytes at `off` into `buf`: 0, or -1.
    int (*src_read)(void *ctx, uint32_t off, uint8_t *buf, size_t n);
    // The slot: 0, or -1.
    int (*erase)(void *ctx, uint32_t off, uint32_t n);
    int (*write)(void *ctx, uint32_t off, const uint8_t *buf, size_t n);
    int (*read)(void *ctx, uint32_t off, uint8_t *buf, size_t n);
    // The slot's first `len` bytes verified as an app image: 0, or -1.
    int (*verify)(void *ctx, uint32_t len);
    // The next boot pointed at MOY_INST_TO_*, and checked: 0, or -1.
    int (*boot)(void *ctx, int to);
    // The source used up: a card's update/new.* renamed update/cur.* (cur.* to old.*), its
    // previous image written back renamed cur.*, a
    // network install's request forgotten.
    void (*consume)(void *ctx);
    // The ABORTED image's boot count set to zero: 0, or -1. NULL: none kept.
    int (*fresh)(void *ctx);
    // 1 when the battery is too low to install; NULL where there is no gauge.
    int (*power_low)(void *ctx);
    // SHA-256 over the hash steps: the chip's engine on a board.
    void (*hash_start)(void *ctx);
    void (*hash_add)(void *ctx, const uint8_t *p, size_t n);
    void (*hash_end)(void *ctx, uint8_t out[32]);
    // Where the run is, NULL for silence.
    void (*progress)(void *ctx, int stage, int permille);
    // A chunk's buffer, MOY_INST_CHUNK bytes the port reaches fast.
    uint8_t *buf;
} moy_inst_ops_t;

// What a manifest promises, judged.
typedef struct {
    uint32_t size;
    uint8_t sha[32];
} moy_inst_want_t;

// A manifest judged for `board` under `keys` (moy_ota_judge, the signature
// required; a board passes its baked keys) and its size and sha256 read: 0,
// or -1 with the reason in `why`.
int moy_install_judge(const char *text, size_t n, const char *board, const moy_ota_key_t *keys,
                      int nkeys, moy_inst_want_t *want, char *why, size_t cap);

// The image (`image_len` bytes behind ops->src_read) installed under
// its judged manifest: MOY_INST_*, with the reason in `why` for any other
// than DONE.
int moy_install_run(const moy_inst_ops_t *o, const moy_inst_want_t *want, uint32_t image_len,
                    char *why, size_t cap);

// The slot's state, as the bootloader's otadata has it.
enum {
    MOY_SLOT_NONE = 0,              // no otadata entry (a cable install's first boot)
    MOY_SLOT_NEW, MOY_SLOT_PENDING, MOY_SLOT_VALID, MOY_SLOT_INVALID, MOY_SLOT_ABORTED,
};

// What the installer does with the slot when nothing installs.
enum {
    MOY_SETTLE_BOOT = 0,            // point the boot at it and restart
    MOY_SETTLE_RETRY = 1,           // the same, one more of its boots counted first
    MOY_SETTLE_WAIT = 2,            // wait for a card or a cable
};

// The more boots an ABORTED image that verifies is given after resets it
// made, and what one of those costs beside a reset from outside (1).
#define MOY_INST_RETRIES 3
#define MOY_INST_FAULT 3

// `state` a MOY_SLOT_*, `verifies` whether the slot's image verifies,
// `fault` whether the reset that ended its last boot was the image's own,
// `*given` what its more boots have cost so far, set to what the port keeps
// before it acts (the count only changes on BOOT and RETRY).
int moy_install_settle(int state, int verifies, int fault, int *given);

// Whether to write the previous image back: `settled` the ladder's answer,
// `old_tag` the previous image's tag on the card (0: none), `restored` the
// tag of the last one written back (0: none).
int moy_install_restore(int settled, uint32_t old_tag, uint32_t restored);

// THE CARD'S PAIRS after an install from it: update/cur.* (the image that ran)
// becomes old.*, and new.* becomes cur.*, one name at a time, each target
// dropped only when its source is there. A power cut can stop it after any
// step, and the installer, or an OS that finishes it, may run it again from
// there: a pair half moved is moved on, and what has its name already stays.
// `cur.bin` with no `cur.json` is the new image's, moved before the cut, and
// never becomes old.bin. A name that cannot be renamed is dropped, so a
// staged image is not taken up twice.
typedef struct {
    void *ctx;
    int (*has)(void *ctx, const char *name);                    // 1 when the folder has it
    int (*drop)(void *ctx, const char *name);                   // 0, or -1
    int (*rename)(void *ctx, const char *from, const char *to); // onto no file: 0, or -1
} moy_inst_card_t;
void moy_install_consume(const moy_inst_card_t *o);

// The same after the previous image was written back: old.* is the image that
// runs, so it takes the name cur.* and the one that failed goes, else the next
// install would keep the failed one as the image to go back to. The manifest
// moves before the image: from wherever a cut stops it, moy_install_consume
// leaves the good pair whole as old.*.
void moy_install_restored(const moy_inst_card_t *o);

// The url of `channel`'s manifest in an ota.json's text (`{"channels":
// {"stable": url, ...}}`): the channel's, else "stable"'s, else the first,
// as device/moy_ota.py's _manifest_source reads it. 0 with the url in `out`,
// or -1.
int moy_install_channel_url(const char *text, size_t n, const char *channel, char *out,
                            size_t cap);

// Whether a judged manifest is an image to install over the slot: it fits
// `table` (the running partition table's `tn` bytes: its layout, with the
// store's code area or without, when the manifest names one) and is not the
// image already there (`slot_sha`, the slot's first want.size bytes hashed;
// NULL where the slot cannot hold them). MOY_OFFER_*, with the reason in `why`
// for any other than TAKE.
enum {
    MOY_OFFER_TAKE = 0,
    MOY_OFFER_TABLE = 1,            // built for another partition table: a cable's
    MOY_OFFER_SAME = 2,             // the slot's own image, which does not start
};
int moy_install_offer(const char *text, size_t n, const moy_inst_want_t *want,
                      const uint8_t *table, size_t tn, const uint8_t *slot_sha, char *why,
                      size_t cap);

#endif // MOY_INSTALL_H
