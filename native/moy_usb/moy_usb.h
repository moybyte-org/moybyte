// moy_usb: the `usb` device API's driver (docs/os_2026-11/hardware.md section
// 1, #83): the USB host on a board's OTG port, for one process at a time.
//
// THE CLASSES the OS drives: HID (every HID interface of a device, each in
// its report protocol with its report map read, or a boot keyboard or mouse
// whose map cannot be read in its boot protocol: each report as it comes),
// CDC-ACM serial (line coding, bytes both ways) and USB-MIDI (the class's
// 4-byte event packets both ways; a device's packets also reach the `midi`
// API's port on it, native/moy_input/moy_midi.h's moy_midi_usb_in). Another device is listed, its class named,
// and not driven.
//
// Every device the host enumerates is in a table of MOY_USB_DEVS (its bus
// address, class, VID, PID and product name). What a device sends is kept
// for the holder: a HID device's latest report, and a serial or MIDI
// device's bytes in a ring of MOY_USB_RX. Every change is a USB record on
// the ring source "usb" (moy_input.h): `id` the event (MOY_USB_EV_*), `a` the
// device's address, `b` a length or a status (0, or a negative errno).
//
// THE CONSOLE'S OWN INPUT (#83). With it on (moy_usb_console, at boot) the
// host runs with no holder, and every HID interface whose report map
// (native/moy_input/moy_hidrep.h) or boot layout carries keys, a pointer or
// media keys writes the kernel table's "usbhid" source through one
// moy_hidin_t (native/moy_input/moy_hid.h): its keys are the key events a
// BLE keyboard's are, its pointer the console's pointer with its three
// buttons and its wheel, its media keys MEDIA records. A composite receiver's
// keyboard and mouse are two interfaces and two streams; every keyboard and
// mouse on the bus drive the one source. The kernel's frame
// takes it (modmoy_input.c, moy_usb_hidin). A process holding the API still
// gets every report; the console types them too.
//
// A PAD (an interface whose map holds a joystick's or a gamepad's
// collection, moy_hidrep.h's A PAD) is a source of its own, so two pads are
// two players' (the play sheet's SAME SCREEN seats each on a slot): the
// first pad attached writes "usbpad", the second "usbpad2", each through its
// own moy_hidin_t and moy_hid.h's THE PAD, its layout named by the device's
// VID and PID (moy_hidpad_layout). Each source is made when its first pad
// comes (the kernel table holds MOY_INPUT_SOURCES, and a console with no pad
// spends none); a third pad, or one the table has no room for, is not read,
// and goes to a holder alone. moy_usb_pads says
// which are attached, which the console's Python joins as inputs of the pad
// kind and lets go when they leave (wire_input.PadWatch). Every report map
// read is kept for moy_usb_hid_map, the last MOY_USB_MAPS of them, whether
// the console reads the interface or not: what a pad nobody reads sends.
//
// THE PORT is shared with USB mass storage (native/moy_usbdisk), which runs
// the OTG controller as a device: while a process holds the API the drive
// refuses; a drive that starts stops the host (moy_usb_yield: the console's
// USB input pauses, every device detaches) and the host comes back when it
// stops (moy_usb_resume). While the drive is on, the API refuses. The PHY
// under both is moy_usb_phy.h's.
//
// THE DEV CHANNEL'S PORT (moy_usb_dev_port). On an ESP32-S3 the OTG port's
// PHY is USB-Serial/JTAG's, the console's serial and its dev channel, so the
// host is the console's alone and runs only while the console's input is on:
// the console turns it on for Settings' USB gamepad (runtime/system/
// usb_gamepad.py), never at its start, and turning it off stops the host and
// hands the PHY back (a restart hands it back too). A process's open answers
// -EBUSY there. The board's switch of the port's 5 V, where it has one, is
// moy_board_usb_vbus (moy_usb_host.c's THE PORT'S 5 V).
//
// THE BUS runs full speed at most (the P4's patched host,
// patches/p4_usb_host_fsls_only.patch and p4_usb_host_fsls_reset.patch, at
// power-on and at each port reset): ESP-IDF's host driver makes no split
// transactions, though the P4's controller can (its GHWCFG2 has SingPnt
// clear), so a full-speed keyboard behind a high-speed hub would never be
// reached. ESP-IDF's external hub driver takes a hub itself (no client sees
// it), and its devices come to this driver as any device does. A hub's empty
// port may claim a low-speed device (wPortStatus 0x0301) that no reset
// enables: the LC-Power LC-HUB-U3-4-C's do. On the Elecrow P4 the hub driver
// gives such a port up and goes on to the next, and a Logitech receiver
// (046d:c53f) on that hub's port 3 is read (2026-12-22). Every port of the
// same hub, the receiver's too, claimed one on the Guition P4 (2026-12-01)
// and on the Elecrow until the hub was unplugged and plugged in again. On the
// Waveshare a USB 2.0 hub comes up at full speed and its
// Logitech receiver (046d:c53f) is read behind it (2026-12-05). An S3's OTG
// controller is full speed alone, so a hub on it is at full speed unpatched.
//
// The machine and the host's stand-in are this file's moy_usb.c; the board's
// class drivers over ESP-IDF's USB Host Library are moy_usb_host.c, started at
// the first open or the console's start (the host library's tasks and the
// table's one PSRAM allocation), present on every board that takes this
// module (its board.toml's [[native.shared.take]]).

#ifndef MOY_USB_H
#define MOY_USB_H

#include <stddef.h>
#include <stdint.h>

#include "moy_hid.h"

#define MOY_USB_DEVS 8
#define MOY_USB_HIDS 12                 // HID interfaces whose maps the console keeps
#define MOY_USB_PADS 2                  // pads the console reads, each its own source
#define MOY_USB_MAPS 4                  // report maps kept as read
#define MOY_USB_MAP_KEEP 512            // a kept map's bytes, at most
#define MOY_USB_NAME 24
#define MOY_USB_REPORT 64               // a HID report kept
#define MOY_USB_RX 1024                 // a serial or MIDI device's bytes kept

#define MOY_USB_EIO 5
#define MOY_USB_EBADF 9
#define MOY_USB_EBUSY 16
#define MOY_USB_ENODEV 19
#define MOY_USB_EINVAL 22
#define MOY_USB_ENOENT 2

enum {
    MOY_USB_OTHER = 0,
    MOY_USB_HID,
    MOY_USB_CDC,
    MOY_USB_MIDI,
};

enum {
    MOY_USB_KIND_NONE = 0,
    MOY_USB_KIND_KEYBOARD = 1,          // a HID boot keyboard
    MOY_USB_KIND_MOUSE = 2,             // a HID boot mouse
};

enum {
    MOY_USB_EV_ATTACH = 1,              // a: the address, b: the class
    MOY_USB_EV_DETACH,
    MOY_USB_EV_REPORT,                  // b: the report's length
    MOY_USB_EV_DATA,                    // b: the bytes waiting
    MOY_USB_EV_SENT,                    // b: 0 or -errno
};

typedef struct {
    uint8_t addr;
    uint8_t cls;                        // MOY_USB_HID, _CDC, _MIDI, _OTHER
    uint8_t kind;                       // MOY_USB_KIND_*
    uint8_t iface_class;                // the first interface's USB class code
    uint16_t vid, pid;
    char name[MOY_USB_NAME + 1];
} moy_usb_dev_t;

// What drives the bus: each call starts a transfer and answers 0 or a
// negative errno; its outcome comes back through moy_usb_on_*.
typedef struct {
    int (*start)(void);                 // the host up: 0, or -ENODEV
    void (*stop)(void);                 // the host down, every device let go
    int (*line)(uint8_t addr, uint32_t baud);   // a serial device's line coding
    int (*send)(uint8_t addr, const uint8_t *d, size_t n);
    int (*bus)(void);                   // the devices enumerated, hubs too (NULL: the table's)
} moy_usb_ops_t;

// The board's ops (moy_usb_host.c), NULL where it has no USB host.
const moy_usb_ops_t *moy_usb_board_ops(void);

int moy_usb_present(void);
int moy_usb_open(uint32_t owner);       // 0, -EBUSY, -ENODEV
int moy_usb_close(uint32_t owner);
uint32_t moy_usb_sweep(uint32_t owner);
uint32_t moy_usb_owner(void);
uint32_t moy_usb_count(void);
// The devices the bus holds while the host runs: the table's, and the hubs
// ESP-IDF's hub driver keeps to itself (and a device no client opened).
uint32_t moy_usb_bus(void);
int moy_usb_device(uint32_t i, moy_usb_dev_t *out);    // 0, or -ENOENT past the table
int moy_usb_class_of(uint8_t addr);     // the device at `addr`'s class, or -ENOENT
// A HID device's latest report: its length (0: none yet).
int moy_usb_report(uint32_t owner, uint8_t addr, uint8_t *out, size_t cap);
// A serial device's line at `baud` (8N1).
int moy_usb_serial(uint32_t owner, uint8_t addr, uint32_t baud);
int moy_usb_write(uint32_t owner, uint8_t addr, const uint8_t *d, size_t n);
// A serial or MIDI device's bytes, oldest first: how many.
int moy_usb_read(uint32_t owner, uint8_t addr, uint8_t *out, size_t cap);
uint32_t moy_usb_source(void);

// -- the console's own input --
// On: the host started with no holder (0, -ENODEV, -EBUSY while the drive is
// on, when it starts as the drive stops). Off: the source let go.
int moy_usb_console(int on);
int moy_usb_console_on(void);
// The input the console takes each frame (NULL while it is off), its source
// in the kernel's table, and how many of its streams are a pointer.
moy_hidin_t *moy_usb_hidin(void);
uint32_t moy_usb_hidin_source(void);
uint32_t moy_usb_hidin_mice(void);
// Pad `k`'s input and its source (NULL while the console's input is off).
moy_hidin_t *moy_usb_pad(int k, uint32_t *src);
extern const char *const MOY_USB_PAD_NAMES[MOY_USB_PADS];
// The pads attached: bit k, pad k.
uint32_t moy_usb_pads(void);
// How many keyboards have typed, each from its first key until it is unplugged
// (a mouse's or a pad's dongle has a keyboard's interface nobody types on): with
// one, its Python has "usbhid" among the inputs, as keys (wire_input.PadWatch).
uint32_t moy_usb_keyboards(void);
// Kept report map `i` (0 .. MOY_USB_MAPS-1): its device's address and its
// interface, up to `cap` of its bytes into `out`; its length, or -ENOENT.
int moy_usb_hid_map(int i, uint8_t *addr, uint8_t *iface, uint8_t *out, size_t cap);
// What the console's input has taken since its start (or the last clear): 0
// key reports, 1 pointer reports, 2 consumer reports, 3 the pointer buttons
// seen (a mask), 4 wheel notches either way, 5 keys held across key reports,
// 6 streams mapped (a replug maps again), and the WAIT a report sat applied
// before the frame took it: 7 the frames that took one, 8 their waits'
// sum and 9 the longest, in microseconds; 10 pad reports.
#define MOY_USB_STATS 11
uint32_t moy_usb_hidin_stat(int which);
void moy_usb_hidin_stats_clear(void);
// The kernel's frame took the input (modmoy_input.c): a wait ends.
void moy_usb_hidin_taken(void);
// The bench's mouse (a board's): `n` reports at `hz`, 64 moving `dx` then 64
// back, `buttons` held and `wheel` notches each, then one with nothing held,
// each applied as a report is; -EBUSY while the last run is live.
int moy_usb_bench(uint32_t hz, uint32_t n, int32_t dx, uint8_t buttons, int32_t wheel);
// The bench's hand on a device nobody presses: report `d` on the HID
// interface `iface` of the device at `addr`, read by the console as if the
// device sent it, through that interface's own map; the device's own reports
// there unread for `hold_ms` after, so a press holds. At address 0 a keyboard
// nobody plugged in: a boot keyboard's report, its keys down until the next,
// and plugged in until one of no bytes.
// 0, or -ENOENT for an interface the console does not read.
int moy_usb_inject(uint8_t addr, uint8_t iface, const uint8_t *d, size_t n, uint32_t hold_ms);
// The drive's turn at the port: -EBUSY while a process holds the API, else
// the host stopped (0); and the host back when the drive is done.
int moy_usb_yield(void);
void moy_usb_resume(void);

// -- what the bus reports (the class drivers' completions) --
void moy_usb_on_attach(const moy_usb_dev_t *d);
void moy_usb_on_detach(uint8_t addr);
void moy_usb_on_in(uint8_t addr, const uint8_t *d, size_t n);
void moy_usb_on_sent(uint8_t addr, int err);
// A HID interface `iface` of the device at `addr`: its report map, or (n 0)
// its boot layout, MOY_USB_KIND_KEYBOARD or _MOUSE. What the console reads
// from it (MOY_HIDREP_HAS_*), 0 for none: a map with nothing the console
// reads is an interface left to the holder.
uint8_t moy_usb_on_hid(uint8_t addr, uint8_t iface, uint8_t kind, const uint8_t *map, size_t n);
// A report on that interface: the console's input, then the holder's.
void moy_usb_on_hid_in(uint8_t addr, uint8_t iface, const uint8_t *d, size_t n);

// -- the host's stand-in: devices on the bus --
void moy_usb_sim(int on);
int moy_usb_sim_attach(uint8_t addr, uint8_t cls, uint8_t kind, uint16_t vid, uint16_t pid,
                       const char *name);
void moy_usb_sim_detach(uint8_t addr);
void moy_usb_sim_in(uint8_t addr, const uint8_t *d, size_t n);
uint8_t moy_usb_sim_hid(uint8_t addr, uint8_t iface, uint8_t kind, const uint8_t *map, size_t n);
void moy_usb_sim_hid_in(uint8_t addr, uint8_t iface, const uint8_t *d, size_t n);
// What the console sent a stand-in device, its length; its line's baud.
int moy_usb_sim_out(uint8_t addr, uint8_t *out, size_t cap, uint32_t *baud);
void moy_usb_reset(void);

// ESP-IDF's USB host log (its HUB, USBH, ENUM, HCD, EXT_HUB and EXT_PORT
// tags, and the class drivers' own "moy_usb") at `level`, an esp_log level:
// the bench's eye on an enumeration, in an image built with
// MOYBYTE_USB_DEBUG=1 (micropython.cmake); the others compile no line over
// ERROR.
void moy_usb_trace(int level);

// The host port's stack is up (moy_usb_host.c).
int moy_usb_host_up(void);

// 1 where the port is the dev channel's (THE DEV CHANNEL'S PORT).
int moy_usb_dev_port(void);
// The stand-in's port the dev channel's (`on` 1) or not; reset puts it back.
void moy_usb_sim_dev_port(int on);
// The port's 5 V: 1 the board drives it, 0 it does not (the host is down, or
// the port has 5 V from outside), -1 the board has no switch.
int moy_usb_vbus(void);
// The board's switch (weak; a board with one defines it): `on` 1 drives the
// port's 5 V where nothing outside already does, answering 1 driven or 0
// not; `on` 0 lets it go (0). -1: no switch.
int moy_board_usb_vbus(int on);

#endif // MOY_USB_H
