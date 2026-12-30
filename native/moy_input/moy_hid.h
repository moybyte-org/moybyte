// moy_hid: the BLE HID central's protocol -- scan, connect, pair, discover
// the HID service, subscribe to its input reports, decode them into the
// kernel table's "ble" source: a keyboard, a mouse or a pad -- as a state
// machine over events,
// with no radio in it (docs/history/kernel_survival_2026-10.md section 4.2).
//
// moy_ble_task.c drives it from NimBLE's host task: every GAP and GATT event
// arrives as a moy_hid_on_* call, every request it makes goes out through
// moy_hid_ops_t, and a verb from the frame is posted to that task, so the
// machine runs on one task and needs no lock but the report latch's. The host
// drives the same machine over a fake stack (runtime/host/moy_input.py, the tests).
//
// THE PROFILE (HOGP). A Boot Keyboard Input characteristic is preferred: the
// host writes Protocol Mode = 0 and takes its keys from the fixed eight-byte
// boot report alone. A Report-only device's Reports are subscribed and read
// through its map (THE MAP below); until the map is in, an eight-byte one is
// decoded as the boot report is. A mouse alone (a Boot Mouse Input and no Boot
// Keyboard Input) with a Report Map is a Report-only device whose reports are
// the map's alone: a mouse may ignore Protocol Mode and notify its Reports
// only (the Razer Orochi V2). Its Boot Mouse Input is read where it has no map,
// and where its map, once read, gives no mouse. MEDIA KEYS come in a
// Consumer Control report: a two-byte report holding one consumer-page usage
// (little-endian, 0 when nothing is down), the shape most keyboards give
// their media keys, read from any Report characteristic a keyboard report
// does not decode from. Beside a Boot Keyboard Input every notifying Report
// characteristic is subscribed for such reports alone, and a CCCD write it
// refuses is skipped rather than ending the link. A usage going down or up is
// a MEDIA record on the source's ring (moy_event.h: `a` the usage, `b` 1 down
// and 0 up), which the media service answers (native/moy_media/moy_media.h,
// MEDIA KEYS).
//
// THE MAP. Once the reports are subscribed and the link is encrypted (a
// device may refuse the read before), the Report Map is read whole and
// parsed (moy_hidrep.h), then each subscribed Report's Report Reference for
// its report ID. From then on a Report characteristic's report is decoded
// through the map, its ID put back in front as a USB report carries it: a
// bitmap keyboard, an array of media keys, a report-protocol mouse and a PAD,
// whose buttons THE PAD below makes the console's (the ANDROID layout: BLE
// reads no VID or PID). Until then, or for a device whose map does not read,
// the shapes above are what is decoded. A boot report is never the map's.
// A read refused before encryption is tried once more when the link is
// encrypted. Each link reads its own map, one read at a time across the
// links (`reader`): the stack gathers a long read into one buffer
// (moy_ble_task.c), and a map is read once a connection. Security is Just Works
// with bonding; a CCCD write the keyboard rejects before encryption is
// retried once, when the link is encrypted. A report is input only once the
// link is encrypted, and a link whose encryption fails is dropped with the
// error saying so (a keyboard that lost its bond is forgotten and picked
// again).
//
// THE KEYMAP is the arrow-key hosts' (owner call, 2026-08-14): arrows are the
// d-pad, W A S D too, Z and SPACE are A, X is B, ENTER is `run`, ESC `stop`,
// BACKSPACE a plain key; the GUI key is Super, which a tap makes `start`,
// the console's (its release, when no other key went down while it was
// held), so Super leads chords. The letters alias buttons only while a cart
// owns the keys; a text surface gets the key and no alias but the arrows.
// A key event carries the report's modifiers (moy_input.h).
//
// SEVERAL PERIPHERALS. The machine keeps a list of paired peripherals -- a
// keyboard, a mouse, a gamepad, each picked in Settings (the picker's scan,
// then a pick) -- and holds a link to each it hears, up to the board's
// budget (moy_hid_budget: links at once, peers paired; a board's are its
// NimBLE configuration's, moy_ble_task.c). Every link's reports but a pad's
// buttons (A PAD) go into the one `in` (each report stream its own slot), so
// two keyboards' keys never undo each other's and the "ble" source is their
// union. Only a paired
// address is ever connected, and the list's addresses and names are saved, so
// each reconnects after a reboot. With none paired the machine waits in
// `choose` and scans for nothing: a peripheral nobody picked is never
// connected. Background scans look only for the paired peripherals without a
// link, passive and 10% duty (the radio is shared with WiFi and ESP-NOW, #7),
// and only while a link is free; the picker's scan is active and continuous,
// leaves the links up, and waits for an explicit pick. A pick with every link
// taken drops the oldest link for it; a pick with the list full is refused.
// Forgetting one peripheral drops its link, its bond and its row.
//
// A PAD (a link whose map holds a pad, THE MAP) is a source of its own, as
// the USB host's are (native/moy_usb/moy_usb.h, A PAD), so two pads are
// two players' (the play sheet's SAME SCREEN seats each on a slot): the first
// pad linked writes "blepad", the second "blepad2", each through its own
// moy_hidin_t; the source is made when its first pad comes. A pad's other
// reports (its keys, its media keys) stay the "ble" source's, and a pad with
// no pad source free (a third, or a table with no room) is read into "ble"
// as a keyboard is. moy_hid_pads says which are linked, which the console's
// Python joins as inputs of the pad kind (device/wire_input.PadWatch); the
// slot moy_hid_set_player asks for is the pad sources' too, so a board
// whose second controller is "the BLE one" seats its pad there.

#ifndef MOY_HID_H
#define MOY_HID_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "moy_drivers.h"
#include "moy_hidrep.h"

#define MOY_HID_DEVICES 8
#define MOY_HID_LINKS 4            // the most links a board's budget can name
#define MOY_HID_PEERS 4            // the most paired peripherals it can name
#define MOY_HID_PADS 2             // pads each read into a source of its own
#define MOY_HID_CHRS 16
#define MOY_HID_DSCS 24
#define MOY_HID_INPUTS 6
#define MOY_HID_REPORT_MAX 64           // a report's bytes a map decode reads
#define MOY_HID_MEDIA_Q 8          // media key changes held for the next frame
#define MOY_HID_NAME 24
#define MOY_HID_ERROR 48

#define MOY_HID_SCAN_MS 5000
#define MOY_HID_RETRY_MS 5000
#define MOY_HID_CONNECT_MS 12000
#define MOY_HID_DISCOVERY_MS 15000

#define MOY_HID_UUID_SERVICE 0x1812
#define MOY_HID_UUID_BOOT_KBD 0x2A22
#define MOY_HID_UUID_BOOT_MOUSE 0x2A33
#define MOY_HID_UUID_REPORT 0x2A4D
#define MOY_HID_UUID_PROTOCOL 0x2A4E
#define MOY_HID_UUID_CCCD 0x2902
#define MOY_HID_UUID_REPORT_MAP 0x2A4B
#define MOY_HID_UUID_REPORT_REF 0x2908
#define MOY_HID_PROP_NOTIFY 0x10

enum {
    MOY_HID_OFF = 0,
    MOY_HID_DISABLED,
    MOY_HID_IDLE,
    MOY_HID_SCANNING,
    MOY_HID_FOUND,
    MOY_HID_CONNECTING,
    MOY_HID_PAIRING,
    MOY_HID_DISCOVERING,
    MOY_HID_SUBSCRIBE_RETRY,
    MOY_HID_READY,
    MOY_HID_CHOOSE,
};

extern const char *const MOY_HID_STATES[];

typedef struct {
    uint8_t type;
    uint8_t a[6];
} moy_hid_addr_t;

typedef struct moy_hid moy_hid_t;

// What the machine asks of the stack; each returns 0 when the request went out.
typedef struct {
    int (*scan)(void *ctx, bool picker);
    int (*scan_stop)(void *ctx);
    int (*connect)(void *ctx, const moy_hid_addr_t *peer);
    int (*disconnect)(void *ctx, uint16_t conn);
    int (*pair)(void *ctx, uint16_t conn);
    int (*disc_svcs)(void *ctx, uint16_t conn);
    int (*disc_chrs)(void *ctx, uint16_t conn, uint16_t start, uint16_t end);
    int (*disc_dscs)(void *ctx, uint16_t conn, uint16_t start, uint16_t end);
    int (*write)(void *ctx, uint16_t conn, uint16_t handle, const uint8_t *src, size_t n,
                 bool response);
    int (*read)(void *ctx, uint16_t conn, uint16_t handle);     // the whole value, however long
    void (*forget_bonds)(void *ctx);
    void (*forget_bond)(void *ctx, const moy_hid_addr_t *peer);
    void (*save)(void *ctx, const moy_hid_t *h);   // enabled and the paired list
    uint32_t (*ms)(void *ctx);
    void *ctx;
} moy_hid_ops_t;

typedef struct {
    moy_hid_addr_t addr;
    char name[MOY_HID_NAME];
    int8_t rssi;
} moy_hid_dev_t;

typedef struct {
    uint16_t def, val;
    uint8_t props;
    uint16_t uuid;
} moy_hid_chr_t;

typedef struct {
    uint16_t handle;            // its input characteristic's value handle
    bool mouse;                 // a Boot Mouse Input: buttons and deltas
    bool media;                 // a Report beside a boot keyboard: consumer reports alone
    uint16_t ref;               // a Report's Report Reference descriptor, 0 none
    uint8_t id;                 // the report ID that reference names
    bool has_id;
} moy_hid_report_t;

// THE INPUT A HID DEVICE HOLDS, whatever carries it (this machine's BLE
// peripherals, the USB host's devices in native/moy_usb): what its reports
// held down and moved, written by the transport's task under `lock` and
// taken by the frame into a source of the table. Each report stream is a
// slot named by the transport's tag (a BLE link and its report's index; a
// USB device's address and interface), so two keyboards' keys, or a
// composite receiver's keyboard and mouse, never undo each other's: as many
// as four links' keyboard and media reports. A key that goes down and up
// between two frames is kept for one; Caps Lock toggles on its make; the GUI
// key is Super, whose tap is `start` (THE KEYMAP above).
#define MOY_HIDIN_SLOTS 16

typedef struct {
    uint16_t tag;               // 0: free
    uint8_t mods;
    uint8_t keys[MOY_HIDREP_KEYS];
    uint8_t nkeys;
    uint16_t usage;             // the consumer usage it holds down, 0 none
    uint32_t pad;               // a pad's held buttons (MOY_INPUT_NAMES bits)
} moy_hidin_slot_t;

typedef struct {
    moy_drv_lock_t lock;
    moy_hidin_slot_t slot[MOY_HIDIN_SLOTS];
    uint8_t pend_usage[32];     // makes seen since the last frame, a bitmap
    uint8_t typed[32];          // the keys down that went down in text mode
    uint8_t pend_mods;
    uint16_t pend_media[MOY_HID_MEDIA_Q];  // consumer usages that went down or up
    uint8_t pend_down;          // bit i: pend_media[i] went down
    uint8_t npend_media;
    bool caps;
    bool level_idle;
    bool gui_seen;              // a GUI key was down since the last frame
    bool gui_chord;             // another key went down while it was held
    int32_t mdx, mdy;           // the pointer's motion since the frame took it
    int32_t mwheel, mpan;       // and its notches: away from the user, right
    uint8_t mbuttons;           // bit i: button i+1
    uint8_t ptr_held;           // MOY_INPUT_PB_* at the frame's last apply
    uint32_t pend_pad;          // a pad's buttons gone down since the last frame
} moy_hidin_t;

// THE PAD: a pad's decoded report (moy_hidrep.h) as the console's buttons,
// the one mapping of every pad source -- the browser page's (page_tail.js's
// GP_BTN) and the simulator's (simulate_desktop.PAD_BUTTONS). The face
// buttons go by PLACE, as the Gamepad API's standard mapping does: the bottom
// one is `a`, the right `b`, the left `x`, the top `y`, whatever the pad
// prints on them; Back/Select/View is `select`, Start/Menu/Options `start`
// (the console's key), the centre button `home`; the d-pad (a hat, or
// buttons) and the left stick past half its travel are the directions; the
// shoulders are `l` and `r`, buttons the router makes the tab keys outside a
// game (runtime/shell/console_input.py's `_tab_key`; with Start they step the
// screens, runtime/shell/screens.py).
// Which HID button sits where is the maker's, a LAYOUT:
//   ANDROID   1 bottom, 2 right, 4 left, 5 top, 7 L, 8 R, 11 Back, 12 Start,
//             13 centre: the order Linux and Android give a HID gamepad's
//             buttons (BTN_GAMEPAD onwards), which pads made for Android
//             follow -- the Xbox Wireless Controller over BLE, 8BitDo's
//             D-input modes of its Xbox-labelled pads, the Stadia, the Luna;
//             every pad no row below names
//   NINTENDO  the same numbers on a Nintendo-labelled face (A right, B
//             bottom, X top, Y left): 1 right, 2 bottom, 4 top, 5 left --
//             8BitDo's D-input mode on such a pad (the Micro, 2dc8:9020)
//   SONY      1 left, 2 bottom, 3 right, 4 top, 5 L1, 6 R1, 9 Create/Share,
//             10 Options, 13 PS: the DualShock 4 and the DualSense by cable
//             (054c, any product)
// A pad the transport cannot name (BLE, which reads no PnP ID) is ANDROID.
enum { MOY_HIDPAD_ANDROID = 0, MOY_HIDPAD_NINTENDO, MOY_HIDPAD_SONY };
uint8_t moy_hidpad_layout(uint16_t vid, uint16_t pid);
// The report's held buttons (MOY_INPUT_NAMES bits).
uint32_t moy_hidpad_held(const moy_hidrep_in_t *in, uint8_t layout);

void moy_hidin_init(moy_hidin_t *s);
// A report's keys (`tag`'s slot, taken if new), consumer usage and pointer.
void moy_hidin_keys(moy_hidin_t *s, uint16_t tag, uint8_t mods, const uint8_t *keys, uint8_t n);
void moy_hidin_consumer(moy_hidin_t *s, uint16_t tag, uint16_t usage);
void moy_hidin_mouse(moy_hidin_t *s, uint8_t buttons, int32_t dx, int32_t dy, int32_t wheel,
                     int32_t pan);
// A pad's report on `tag`'s slot, through `layout` (THE PAD).
void moy_hidin_pad(moy_hidin_t *s, uint16_t tag, const moy_hidrep_in_t *in, uint8_t layout);
// A decoded report (moy_hidrep.h): whichever of the four it carried, a pad's
// through `layout`.
void moy_hidin_apply(moy_hidin_t *s, uint16_t tag, const moy_hidrep_in_t *in, uint8_t layout);
// `tag`'s stream gone: its keys let go and its media key up.
void moy_hidin_drop(moy_hidin_t *s, uint16_t tag);
// Every slot and everything pending let go, and the source's level with them.
void moy_hidin_clear(moy_hidin_t *s, moy_input_t *table, uint32_t src);
// The frame: the keys, the pads' buttons and the media keys since the last
// frame into the source, and a shoulder gone down its tab key.
void moy_hidin_frame(moy_hidin_t *s, moy_input_t *table, uint32_t src);
// THE POINTER AHEAD: where the frame's pointer step (moy_hidin_pointer) over
// the `n` mice `in` (a NULL one skipped) will put `p`, and whether it will
// show it: its place plus their motion not yet taken, clamped as a move is;
// shown while it shows, or when that motion moves it. From any task.
void moy_hidin_ahead(moy_hidin_t *const *in, int n, const moy_input_ptr_t *p, int32_t *x,
                     int32_t *y, bool *shown);
// The pointer's motion, notches and buttons since the last take.
void moy_hidin_take_mouse(moy_hidin_t *s, int32_t *dx, int32_t *dy, int32_t *wheel,
                          int32_t *pan, uint8_t *buttons);
// A HID pointer's frame on `table`'s source `src` -- the BLE mouse's, the USB
// host's mice's -- the one path from a report's bits to the pointer the
// simulator and the browser page drive too: its motion since the last frame
// moves `p`, which a mouse never lets expire (hovers); its left button is the
// source's pointer sample (down, and the press edge) for the merge; its
// buttons 1, 2 and 3 the source's pointer buttons PRIMARY, SECONDARY and
// MIDDLE; its notches the source's wheel (a notch away from the user, one up).
// Without a mouse (`has` false; `p` unread) the buttons it held are let go,
// its press where the source's pointer stands.
void moy_hidin_pointer(moy_hidin_t *s, bool has, moy_input_t *table, uint32_t src,
                       moy_input_ptr_t *p, uint32_t now);

// ONE LINK: a connected peripheral's connection, its discovery and its
// subscriptions. `reports` is under the machine's lock; a report's stream in
// `in` is tagged by its link and its index (moy_hid.c, tag_of).
typedef struct {
    int32_t conn;               // -1: free
    moy_hid_addr_t addr;
    uint8_t state;              // MOY_HID_PAIRING .. MOY_HID_READY
    uint32_t state_at;
    bool has_hid;
    uint16_t hid_start, hid_end;
    moy_hid_chr_t chrs[MOY_HID_CHRS];
    uint8_t nchrs;
    uint16_t dscs[MOY_HID_DSCS][2];     // handle, uuid: its CCCDs and Report References
    uint8_t ndscs;
    uint16_t protocol_handle;
    uint8_t protocol;           // 0 none, 1 boot, 2 report
    uint16_t subs[MOY_HID_INPUTS];      // the CCCDs to write
    uint8_t nsubs;
    uint8_t nsubs_core;         // the first this many are the keyboard's and mouse's
    uint8_t sub_next;
    int32_t write_pending;
    uint8_t sub_retries;
    bool encrypted;
    uint16_t interval;          // the connection interval, 1.25 ms units
    moy_hid_report_t reports[MOY_HID_INPUTS];
    uint8_t nreports;
    bool has_mouse;             // a mouse report is subscribed
    bool mouse_map;             // a mouse read through its map alone, in Report protocol
    // its report map (THE PROFILE's THE MAP): read on the encrypted link once
    // the reports are subscribed, then each Report's reference
    uint16_t map_handle;        // the Report Map characteristic's value, 0 none
    uint8_t read_step;          // 0 the map, then 1 + each report's reference
    bool reading;               // its reads are due, or out
    bool leaving;               // its disconnect is out
    int32_t read_pending;       // the handle a read waits on, -1 none
    uint8_t map_tries;
    bool map_done;              // read, or given up on
    int8_t pad;                 // its pad source (A PAD), -1 none
    moy_hidrep_map_t map;
} moy_hid_link_t;

// A paired peripheral: what persists of it beside its bond.
typedef struct {
    moy_hid_addr_t addr;
    char name[MOY_HID_NAME];
} moy_hid_peer_t;

struct moy_hid {
    const moy_hid_ops_t *ops;
    moy_input_t *table;
    uint32_t src;
    // the board's budget (moy_hid_budget): links at once, peers paired
    uint8_t nlinks_max, npeers_max;
    // what persists
    bool enabled;
    moy_hid_peer_t peers[MOY_HID_PEERS];
    uint8_t npeers;
    bool dirty;
    // the radio: one scan or one connection attempt at a time
    bool available;
    uint8_t state;              // OFF, DISABLED, IDLE, SCANNING, FOUND, CONNECTING, CHOOSE
    uint32_t state_at, retry_at;
    char error[MOY_HID_ERROR];
    moy_hid_dev_t devs[MOY_HID_DEVICES];
    uint8_t ndev;
    bool scan_picker;
    int8_t pending_scan;        // -1 none, else picker or not
    bool pending_connect;
    moy_hid_addr_t pend_addr;
    char pend_name[MOY_HID_NAME];
    bool has_cand;
    moy_hid_addr_t cand;
    char cand_name[MOY_HID_NAME];
    // the links; `lock` guards their reports and the devices
    moy_hid_link_t links[MOY_HID_LINKS];
    moy_drv_lock_t lock;
    moy_hidin_t in;
    uint32_t notify_count;
    int8_t want_player;         // -1: nobody asked
    int8_t reader;              // the link whose read is out, -1 none
    uint8_t read_rr;            // the link the next read is looked for from
    // the pads' sources (A PAD); a source made stays the table's
    moy_hidin_t pads[MOY_HID_PADS];
    uint32_t pad_src[MOY_HID_PADS];
};

extern const char *const MOY_HID_PAD_NAMES[MOY_HID_PADS];

// -- the pure parts, for both the machine and the host's tests --
bool moy_hid_adv_has_hid(const uint8_t *adv, size_t n);
size_t moy_hid_adv_name(const uint8_t *adv, size_t n, char *out, size_t cap);
// A boot-shaped report (eight bytes, or nine with a leading report id) ->
// modifiers and up to six usages; false for any other layout.
bool moy_hid_decode(const uint8_t *r, size_t n, uint8_t *mods, uint8_t keys[6], uint8_t *nkeys);
// A Consumer Control report of one 16-bit usage (two bytes) -> its usage,
// 0 when nothing is down; false for any other length.
bool moy_hid_consumer(const uint8_t *r, size_t n, uint16_t *usage);
// A usage typed with the report's modifiers -> its key event (moy_input.h),
// 0 for a usage that is no key; moy_hid_keycode is the byte that event types.
int32_t moy_hid_event(uint8_t usage, uint8_t mods, bool caps);
int32_t moy_hid_keycode(uint8_t usage, uint8_t mods, bool caps);
// A key event (moy_input.h) -> the HID usage that types it on a US layout in
// the low byte and the modifiers in the high byte (moy_event.h's KEY field):
// moy_hid_event's inverse, the Shift a character needs added. A key no usage
// types answers usage 0 with its modifiers.
uint16_t moy_hid_usage(int32_t ev);
// The buttons a typed byte presses: Enter and Esc on every surface, the
// letters and Space only while a game owns the keys (`cart`).
uint32_t moy_hid_buttons_for_key(int32_t key, bool cart);

// -- the machine --
void moy_hid_init(moy_hid_t *h, const moy_hid_ops_t *ops, moy_input_t *table, uint32_t src);
// The radio came up (available) or could not; it went down. Each is the
// table's BLE up or down (moy_input_radio).
void moy_hid_started(moy_hid_t *h, bool ok, const char *why);
void moy_hid_stopped(moy_hid_t *h);
// THE MOVE (moy_ble_task.c): whether a host whose start came up beside a game
// (`beside`) stops and starts again now: no game lives (`game`), nothing is
// linked or on its way to a link, and nobody is pairing (the picker's scan,
// `page` Settings' pairing page open).
bool moy_hid_moves(const moy_hid_t *h, bool beside, bool game, bool page);
void moy_hid_tick(moy_hid_t *h);                    // timeouts and retries, ~2 Hz
void moy_hid_set_enabled(moy_hid_t *h, bool on);
void moy_hid_discover(moy_hid_t *h);                // the picker's scan
// A listed device paired (when the list has room) and connected; false for
// an address no scan listed, or a full list.
bool moy_hid_pick(moy_hid_t *h, const moy_hid_addr_t *addr);
void moy_hid_forget(moy_hid_t *h);                  // every peripheral and every bond
bool moy_hid_forget_peer(moy_hid_t *h, const moy_hid_addr_t *addr);   // one, its bond with it
bool moy_hid_scan(moy_hid_t *h);                    // a background scan now, for the paired ones

void moy_hid_on_scan_result(moy_hid_t *h, const moy_hid_addr_t *addr, int8_t rssi,
                            const uint8_t *adv, size_t n);
void moy_hid_on_scan_done(moy_hid_t *h);
void moy_hid_on_connect(moy_hid_t *h, uint16_t conn, const moy_hid_addr_t *addr);
void moy_hid_on_connect_failed(moy_hid_t *h);
void moy_hid_on_disconnect(moy_hid_t *h, uint16_t conn);
void moy_hid_on_svc(moy_hid_t *h, uint16_t conn, uint16_t start, uint16_t end, uint16_t uuid);
void moy_hid_on_svc_done(moy_hid_t *h, uint16_t conn, int status);
void moy_hid_on_chr(moy_hid_t *h, uint16_t conn, uint16_t def, uint16_t val, uint8_t props,
                    uint16_t uuid);
void moy_hid_on_chr_done(moy_hid_t *h, uint16_t conn, int status);
void moy_hid_on_dsc(moy_hid_t *h, uint16_t conn, uint16_t handle, uint16_t uuid);
void moy_hid_on_dsc_done(moy_hid_t *h, uint16_t conn, int status);
void moy_hid_on_write_done(moy_hid_t *h, uint16_t conn, uint16_t handle, int status);
// A read's value (`status` 0), whole.
void moy_hid_on_read(moy_hid_t *h, uint16_t conn, uint16_t handle, const uint8_t *d, size_t n,
                     int status);
void moy_hid_on_notify(moy_hid_t *h, uint16_t conn, uint16_t handle, const uint8_t *r, size_t n);
void moy_hid_on_conn_update(moy_hid_t *h, uint16_t conn, uint16_t interval, int status);
void moy_hid_on_enc_change(moy_hid_t *h, uint16_t conn, bool encrypted, bool bonded);

// -- the frame: the reports since the last frame into the source --
void moy_hid_frame(moy_hid_t *h);
void moy_hid_set_player(moy_hid_t *h, int8_t slot);
// The mouse's frame on the source (moy_hidin_pointer); false with no mouse.
bool moy_hid_pointer(moy_hid_t *h, moy_input_ptr_t *p, uint32_t now);
// Whether a ready link is a pad: its map, read, holds one.
bool moy_hid_is_pad(const moy_hid_t *h);
// The pads linked: bit k, pad source k (MOY_HID_PAD_NAMES); bit
// MOY_HID_PADS, a pad read into "ble" (A PAD).
uint32_t moy_hid_pads(const moy_hid_t *h);

// The board's budget: `links` connected at once and `peers` paired (its
// bonds), each clamped to 1..MOY_HID_LINKS and 1..MOY_HID_PEERS. Before load.
void moy_hid_budget(moy_hid_t *h, uint8_t links, uint8_t peers);
// What persists, read back at start: enabled, and the paired list.
void moy_hid_load(moy_hid_t *h, bool enabled, const moy_hid_peer_t *peers, uint8_t n);

// -- reads for the host's binding --
size_t moy_hid_sizeof(void);
// The machine's state as one word: off and disabled; the picker's scan;
// a link coming up, or the radio connecting; ready while any link is; else
// the radio's (idle, scanning, choose).
uint8_t moy_hid_state(const moy_hid_t *h);
// 0 the name (the first ready link's peripheral, else the first paired), 1 error
const char *moy_hid_text(const moy_hid_t *h, int which);
// 0 enabled, 1 protocol, 2 conn, 3 notifications, 4 devices, 5 available,
// 6 caps lock, 7 the connection interval (1, 2 and 7: the first ready link's,
// else the first link's),
// 8 links up, 9 the links' budget, 10 peers paired, 11 the peers' budget
int32_t moy_hid_int(const moy_hid_t *h, int which);
bool moy_hid_dev(const moy_hid_t *h, uint8_t i, moy_hid_addr_t *addr, char *name, int8_t *rssi);
// The first paired peripheral's address; false with none paired.
bool moy_hid_pref(const moy_hid_t *h, moy_hid_addr_t *addr);
// Paired peripheral `i`: its address, name and link (MOY_HID_OFF none, else
// its link's state, MOY_HID_CONNECTING while the radio connects it).
bool moy_hid_peer(const moy_hid_t *h, uint8_t i, moy_hid_addr_t *addr, char *name, uint8_t *link);

#endif // MOY_HID_H
