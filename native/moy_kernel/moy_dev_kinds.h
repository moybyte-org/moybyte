// The handle table's parts (moy_dev.h has the contract): moy_dev.c keeps the
// rows, the leases and the buses; moy_dev_kinds.c names the device APIs and
// hands each call to its driver module's verbs (moy_lora_dev.c, moy_mic_dev.c,
// moy_media_dev.c, ...), which keep their handles' state by the row's slot. Every call runs
// under the lease table's lock, which moy_dev.c holds for the whole call.

#ifndef MOY_DEV_KINDS_H
#define MOY_DEV_KINDS_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// The grammar (moy_dev.h's THE GRAMMAR).
typedef struct {
    const char *p, *end;
} words_t;

typedef struct {
    const char *k, *v;
    size_t kn, vn;
} word_t;

bool moy_dev_is(const char *p, size_t n, const char *s);
// The next word into *w: 1, 0 at the end, -1 for a word that is no key=value.
int moy_dev_word(words_t *it, word_t *w);
// A value as a number (decimal or 0x.. hex, with a sign): false for none.
bool moy_dev_number(const char *v, size_t n, int64_t *out);
// A value as a number in [lo, hi]: false for none or one outside.
bool moy_dev_in_range(const word_t *w, int64_t lo, int64_t hi, int64_t *out);

// A value's text into `out`, each %xx its byte: how many bytes, -1 for one that
// does not read or has no room.
int moy_dev_text(const word_t *w, char *out, size_t cap);

// A driver's -errno as the table's answer (moy_dev.h's THE ANSWERS).
int32_t moy_dev_errno(int rc);
// `v` (n chars, a 0x.. prefix or not) as exactly `len` bytes: false for
// anything else.
bool moy_dev_hex(const char *v, size_t n, uint8_t *out, size_t len);

// A device API's per-handle table, *t: MOY_DEV_HANDLES rows of `row` bytes,
// zeroed, made at its first open and kept, from PSRAM where there is any
// (moy_sync.h's THE TABLE), so the idle desk pays no internal RAM for a kind
// no program opened. NULL where there is no memory (the open answers
// ENOMEM); a reader of every row takes a NULL table as one with none.
void *moy_dev_rows(void **t, size_t row);
#define MOY_DEV_ROWS(t) ((__typeof__(t))moy_dev_rows((void **)&(t), sizeof *(t)))

// A UART row (`lease:<row>`, `row` n chars) for a device API's port: leased
// to `pid` under `perms` and its driver up at `baud`, 8N1, with a 512-byte
// transmit buffer (a write of up to that is taken whole): 0 with its lease
// and unit, or a code (BAD for a row that is no UART the board offers,
// DENIED without its permission, BUSY). Given back: the driver down, then
// the lease.
int32_t moy_dev_uart_take(uint32_t pid, uint32_t perms, const char *row, size_t n,
                          uint32_t baud, uint32_t *lease, uint8_t *unit);
void moy_dev_uart_give(uint32_t lease, uint8_t unit);

// A device API's verbs, its driver module's (moy_<driver>_dev.c): each is
// called for row `slot` of process `pid`, under the lease table's lock; open
// answers 0 or a MOY_DEV_E* code, which leaves the row free again
// (MOY_DEV_PASS among them: the console's Python serves that cfg). A NULL
// verb is BAD. A get's number goes into `v` (moy_dev_value), its answer 0.
static inline int32_t moy_dev_value(int32_t *v, int32_t n) {
    *v = n;
    return 0;
}
typedef struct {
    int32_t (*open)(uint32_t slot, uint32_t pid, uint32_t perms, const char *cfg, size_t cn);
    void (*close)(uint32_t slot, uint32_t pid);
    int32_t (*read)(uint32_t slot, uint32_t pid, uint8_t *out, size_t cap);
    int32_t (*write)(uint32_t slot, uint32_t pid, const uint8_t *data, size_t n);
    int32_t (*xfer)(uint32_t slot, uint32_t pid, const uint8_t *data, size_t n, uint8_t *out,
                    size_t cap);
    int32_t (*set)(uint32_t slot, uint32_t pid, const char *cfg, size_t n);
    int32_t (*get)(uint32_t slot, uint32_t pid, const char *what, size_t n, int32_t *v);
    // The device lease class (moy_lease.h) the row's handle took beside its
    // kind's own, 0 for none: kept through the VM's end as the kind's is.
    uint8_t (*holds)(uint32_t slot);
    // Whether this board has the device (a driver linked on a board without
    // it, the C3's lora), NULL: it has. A kind relayed to a page counts only
    // where it has (moy_dev_relayed).
    int (*present)(void);
} moy_dev_ops_t;

// The drivers' verbs (weak: an image without the driver answers ABSENT).
extern const moy_dev_ops_t moy_dev_lora;
extern const moy_dev_ops_t moy_dev_mic;
extern const moy_dev_ops_t moy_dev_midi;
extern const moy_dev_ops_t moy_dev_http;
extern const moy_dev_ops_t moy_dev_socket;
extern const moy_dev_ops_t moy_dev_house;
extern const moy_dev_ops_t moy_dev_usb;
extern const moy_dev_ops_t moy_dev_ble;
extern const moy_dev_ops_t moy_dev_media;
extern const moy_dev_ops_t moy_dev_leds;

// THE RELAY (#256; native/moy_net/moy_live_dev.c the board's half,
// moy_dev_web.c the page's): a board relays a device API to the browser
// console it serves over the live socket, where the kind has a RELAY LIST,
// its driver is linked and the board has the device. The list is the
// kind's gets the page answers from what the board pushed, since the page's
// call cannot wait on the socket: `packet:state`, each comma-separated --
// the packet gets the board reads with each record it reads for the page
// (lora's rssi, snr and port: "of the packet read last"), the state gets it
// reads after each answer and each event (lora's joined, fcnt, busy). A kind
// with no list is not relayed, and on the page stays ABSENT.
//
// A board builds the board's half only where it can relay: where a class
// row of its board.toml names the API of a kind with a list (its MOY_API_
// define, board_config.hw_defines), each such kind named here
// (tests/test_live_dev.py holds the two lists equal). A board with none
// (the C3 Zero) links none of the kinds' half.
#ifndef MOY_DEV_RELAYS
#if defined(MOY_API_LORA)
#define MOY_DEV_RELAYS 1
#endif
#endif
//
// The pins (moy_live_dev.c's THE PINS) are relayed on the same channel where
// a board serves them to its page over /gpio (MOY_NET_GPIO_ROUTE: the
// Zeros), with or without a kind: their ops are the webhost's (moy_gpio.c),
// not this table's, so a board relaying only its pins (the C3 Zero) links
// the channel and none of the kinds.
#if !defined(MOY_DEV_PINS) && defined(MOY_NET_GPIO_ROUTE) && MOY_NET_GPIO_ROUTE
#define MOY_DEV_PINS 1
#endif
//
// The kinds this board relays, "name:packet:state" each, split by ';', into
// `out` (cap bytes, NUL-terminated): its length, 0 for none.
size_t moy_dev_relayed(char *out, size_t cap);
// The relay list of kind `name` (n bytes), NULL for a kind not relayed here.
const char *moy_dev_relay_of(const char *name, size_t n);

// The page's half (moy_dev_web.c, the browser console's build; weak): a kind
// whose driver this image lacks and that the page's board relays opens as a
// remote row, its verbs the relay's.
bool moy_dev_web_has(const char *name);
int32_t moy_dev_web_open(uint32_t slot, const char *name, uint32_t pid, const char *cfg,
                         size_t cn);
extern const moy_dev_ops_t moy_dev_web;

// moy_dev.c's half: the device API `name` names, its kind (> 0) or 0.
int moy_dev_kind(const char *name, size_t n);
int32_t moy_dev_kind_open(uint32_t slot, int kind, uint32_t pid, uint32_t perms,
                          const char *cfg, size_t cn);
void moy_dev_kind_close(uint32_t slot);
int32_t moy_dev_kind_read(uint32_t slot, uint8_t *out, size_t cap);
int32_t moy_dev_kind_write(uint32_t slot, const uint8_t *data, size_t n);
int32_t moy_dev_kind_xfer(uint32_t slot, const uint8_t *data, size_t n, uint8_t *out,
                          size_t cap);
int32_t moy_dev_kind_set(uint32_t slot, const char *cfg, size_t n);
int32_t moy_dev_kind_get(uint32_t slot, const char *what, size_t n, int32_t *v);

#endif // MOY_DEV_KINDS_H
