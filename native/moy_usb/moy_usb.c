// moy_usb: the `usb` device API's machine and the host's stand-in (moy_usb.h).

#include "moy_platform.h"  // first: it sets the host's POSIX clock
#include "moy_usb.h"

#include <stdlib.h>
#include <string.h>

#include "moy_drivers.h"
#include "moy_input.h"
#include "moy_kmem.h"
#include "moy_midi.h"
#include "moy_usb_phy.h"

#if defined(MOY_ON_BOARD)
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#endif
#if defined(MOY_ON_BOARD)
static moy_drv_lock_t s_lock = portMUX_INITIALIZER_UNLOCKED;
#else
static moy_drv_lock_t s_lock;
#endif

static volatile uint32_t s_owner;

// What the API keeps, taken at the first open (a board's PSRAM).
typedef struct {
    moy_usb_dev_t dev[MOY_USB_DEVS];
    uint8_t ndev;
    struct {
        uint8_t report[MOY_USB_REPORT];
        uint8_t report_n;
        uint8_t rx[MOY_USB_RX];
        uint16_t head, n;
    } io[MOY_USB_DEVS];
    uint32_t src;
    int started;
} usb_t;
static usb_t *U;

// The console's own input (moy_usb.h): the HID interfaces' maps and the one
// input they write, taken at the console's start (a board's PSRAM). The maps
// are written and read on the class drivers' task alone.
typedef struct {
    moy_hidin_t in;
    struct {
        uint8_t addr, iface, has;       // addr 0: free
        int8_t pad;                     // its pad's slot, -1 none
        uint8_t layout;                 // its pad's MOY_HIDPAD_*
        bool typed;                     // a key of its own has come
        int64_t held_us;                // the device's own reports unread until (moy_usb_inject)
        moy_hidrep_map_t map;
    } hid[MOY_USB_HIDS];
    moy_hidin_t pad[MOY_USB_PADS];
    uint32_t pad_src[MOY_USB_PADS];
    struct {
        uint8_t addr, iface;
        uint16_t n;
        uint8_t d[MOY_USB_MAP_KEEP];
    } maps[MOY_USB_MAPS];               // the report maps read last, for moy_usb_hid_map
    uint8_t maps_next;
    uint32_t src;
    volatile uint32_t mice;
    bool typed;                         // ...as moy_usb_inject's keyboard sent one
    uint32_t stats[MOY_USB_STATS];
    volatile int64_t pend_us;           // the first report the frame has yet to take
} console_t;
static console_t *C;
static void arrived(void);
static int s_console;                   // the console's input is wanted

static const moy_usb_ops_t *sim_ops(void);

__attribute__((weak)) const moy_usb_ops_t *moy_usb_board_ops(void) {
    return NULL;
}

__attribute__((weak)) void moy_usb_trace(int level) {
    (void)level;
}

__attribute__((weak)) int moy_usb_vbus(void) {
    return -1;
}

// The port is the dev channel's (moy_usb.h's THE DEV CHANNEL'S PORT): an S3's
// one PHY, or the stand-in told so.
static int s_dev_port = MOY_USB_PHY_SERIAL;

int moy_usb_dev_port(void) {
    return s_dev_port;
}

static const moy_usb_ops_t *ops(void) {
    const moy_usb_ops_t *o = moy_usb_board_ops();
    return o != NULL ? o : sim_ops();
}

static int s_sim_on;

int moy_usb_present(void) {
    return moy_usb_board_ops() != NULL || s_sim_on;
}

// The holder told its records wait (moy_evq.h): weak, for an image without it.
#include "moy_evq.h"
#pragma weak moy_evq_tell

static void post(uint8_t ev, uint8_t addr, int32_t b) {
    moy_input_t *t = moy_input_kernel();
    if (t != NULL && U != NULL && U->src != 0) {
        moy_input_post(t, U->src, MOY_EV_USB, addr, ev, (uint32_t)b);
        if (moy_evq_tell != NULL && s_owner != 0) {
            moy_evq_tell(s_owner, "usb");
        }
    }
}

static int held(uint32_t owner) {
    return owner != 0 && owner == s_owner;
}

static int find(uint8_t addr) {
    for (int i = 0; i < U->ndev; i++) {
        if (U->dev[i].addr == addr) {
            return i;
        }
    }
    return -1;
}

static void *zalloc(size_t n) {
    return moy_kalloc(n, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
}

static int alloc(void) {
    if (U == NULL) {
        U = zalloc(sizeof(*U));
    }
    return U != NULL;
}

// The host up, once (the holder's open and the console's start share it).
static int up(void) {
    if (!alloc()) {
        return -MOY_USB_ENODEV;
    }
    if (!U->started) {
        int rc = ops()->start();
        if (rc != 0) {
            return rc;
        }
        U->started = 1;
    }
    return 0;
}

static int open_(uint32_t owner) {
    if (owner == 0 || !moy_usb_present()) {
        return -MOY_USB_ENODEV;
    }
    if (s_dev_port) {
        return -MOY_USB_EBUSY;          // the console's alone
    }
    if (s_owner == owner) {
        return 0;
    }
    if (s_owner != 0) {
        return -MOY_USB_EBUSY;
    }
    if (!alloc()) {
        return -MOY_USB_ENODEV;
    }
    moy_input_t *t = moy_input_kernel();
    char was[8];
    if (U->src != 0 && (t == NULL || moy_input_source_name(t, U->src, was, sizeof(was)) != MOY_INPUT_OK
                        || strcmp(was, "usb") != 0)) {
        U->src = 0;                     // the table it was opened on is gone
    }
    if (U->src == 0) {
        uint32_t src;
        if (t != NULL && moy_input_ring_open(t, "usb", MOY_EV_FIFO, 32, &src) == MOY_INPUT_OK) {
            U->src = src;
        }
    }
    int rc = up();
    if (rc != 0) {
        return rc;
    }
    MOY_DRV_LOCK(&s_lock);
    for (int i = 0; i < MOY_USB_DEVS; i++) {
        U->io[i].report_n = 0;
        U->io[i].head = U->io[i].n = 0;
    }
    MOY_DRV_UNLOCK(&s_lock);
    s_owner = owner;
    return 0;
}

static int close_(uint32_t owner) {
    if (!held(owner)) {
        return -MOY_USB_EBADF;
    }
    s_owner = 0;
    return 0;
}

// Open and close hold the lease table's lock (weak: an image without the
// kernel's table has one task at the holder), so the face on the VM's task
// and a compiled program's handle on its own (moy_usb_dev.c) share the one
// holder.
#include "moy_lease.h"
#pragma weak moy_lease_lock
#pragma weak moy_lease_unlock

int moy_usb_open(uint32_t owner) {
    if (moy_lease_lock != NULL) {
        moy_lease_lock();
    }
    int r = open_(owner);
    if (moy_lease_unlock != NULL) {
        moy_lease_unlock();
    }
    return r;
}

int moy_usb_close(uint32_t owner) {
    if (moy_lease_lock != NULL) {
        moy_lease_lock();
    }
    int r = close_(owner);
    if (moy_lease_unlock != NULL) {
        moy_lease_unlock();
    }
    return r;
}

uint32_t moy_usb_sweep(uint32_t owner) {
    return moy_usb_close(owner) == 0 ? 1u : 0u;
}

uint32_t moy_usb_owner(void) {
    return s_owner;
}

uint32_t moy_usb_source(void) {
    return U != NULL ? U->src : 0;
}

uint32_t moy_usb_count(void) {
    return U != NULL ? U->ndev : 0;
}

uint32_t moy_usb_bus(void) {
    if (U == NULL || !U->started) {
        return 0;
    }
    const moy_usb_ops_t *o = ops();
    return o->bus != NULL ? (uint32_t)o->bus() : U->ndev;
}

int moy_usb_device(uint32_t i, moy_usb_dev_t *out) {
    if (U == NULL) {
        return -MOY_USB_ENOENT;
    }
    MOY_DRV_LOCK(&s_lock);
    int ok = i < U->ndev;
    if (ok) {
        *out = U->dev[i];
    }
    MOY_DRV_UNLOCK(&s_lock);
    return ok ? 0 : -MOY_USB_ENOENT;
}

int moy_usb_class_of(uint8_t addr) {
    if (U == NULL) {
        return -MOY_USB_ENOENT;
    }
    MOY_DRV_LOCK(&s_lock);
    int r = -MOY_USB_ENOENT;
    for (uint32_t i = 0; i < U->ndev; i++) {
        if (U->dev[i].addr == addr) {
            r = U->dev[i].cls;
        }
    }
    MOY_DRV_UNLOCK(&s_lock);
    return r;
}

// The holder's device at `addr` of class `cls` (any class: 0xff): its index.
static int device(uint32_t owner, uint8_t addr, int cls) {
    if (!held(owner)) {
        return -MOY_USB_EBADF;
    }
    int i = find(addr);
    if (i < 0) {
        return -MOY_USB_ENODEV;
    }
    if (cls != 0xff && U->dev[i].cls != cls) {
        return -MOY_USB_EINVAL;
    }
    return i;
}

int moy_usb_report(uint32_t owner, uint8_t addr, uint8_t *out, size_t cap) {
    int i = device(owner, addr, MOY_USB_HID);
    if (i < 0) {
        return i;
    }
    MOY_DRV_LOCK(&s_lock);
    size_t n = U->io[i].report_n;
    n = n < cap ? n : cap;
    memcpy(out, U->io[i].report, n);
    MOY_DRV_UNLOCK(&s_lock);
    return (int)n;
}

int moy_usb_serial(uint32_t owner, uint8_t addr, uint32_t baud) {
    int i = device(owner, addr, MOY_USB_CDC);
    if (i < 0) {
        return i;
    }
    if (baud < 300 || baud > 4000000) {
        return -MOY_USB_EINVAL;
    }
    return ops()->line(addr, baud);
}

int moy_usb_write(uint32_t owner, uint8_t addr, const uint8_t *d, size_t n) {
    int i = device(owner, addr, 0xff);
    if (i < 0) {
        return i;
    }
    if (U->dev[i].cls != MOY_USB_CDC && U->dev[i].cls != MOY_USB_MIDI) {
        return -MOY_USB_EINVAL;
    }
    if (n == 0 || n > 512) {
        return -MOY_USB_EINVAL;
    }
    return ops()->send(addr, d, n);
}

int moy_usb_read(uint32_t owner, uint8_t addr, uint8_t *out, size_t cap) {
    int i = device(owner, addr, 0xff);
    if (i < 0) {
        return i;
    }
    MOY_DRV_LOCK(&s_lock);
    size_t n = U->io[i].n < cap ? U->io[i].n : cap;
    for (size_t k = 0; k < n; k++) {
        out[k] = U->io[i].rx[(U->io[i].head + k) % MOY_USB_RX];
    }
    U->io[i].head = (uint16_t)((U->io[i].head + n) % MOY_USB_RX);
    U->io[i].n = (uint16_t)(U->io[i].n - n);
    MOY_DRV_UNLOCK(&s_lock);
    return (int)n;
}

// -- what the bus reports ------------------------------------------------------------

void moy_usb_on_attach(const moy_usb_dev_t *d) {
    if (U == NULL) {
        return;
    }
    MOY_DRV_LOCK(&s_lock);
    int i = find(d->addr);
    if (i < 0 && U->ndev < MOY_USB_DEVS) {
        i = U->ndev++;
    }
    if (i >= 0) {
        U->dev[i] = *d;
        U->io[i].report_n = 0;
        U->io[i].head = U->io[i].n = 0;
    }
    MOY_DRV_UNLOCK(&s_lock);
    if (i >= 0) {
        post(MOY_USB_EV_ATTACH, d->addr, d->cls);
    }
}

static void hid_drop(uint8_t addr);

void moy_usb_on_detach(uint8_t addr) {
    hid_drop(addr);
    if (U == NULL) {
        return;
    }
    MOY_DRV_LOCK(&s_lock);
    int i = find(addr);
    if (i >= 0) {
        for (int k = i; k + 1 < U->ndev; k++) {
            U->dev[k] = U->dev[k + 1];
            U->io[k] = U->io[k + 1];
        }
        U->ndev--;
    }
    MOY_DRV_UNLOCK(&s_lock);
    if (i >= 0) {
        post(MOY_USB_EV_DETACH, addr, 0);
    }
}

void moy_usb_on_in(uint8_t addr, const uint8_t *d, size_t n) {
    if (U == NULL || n == 0) {
        return;
    }
    MOY_DRV_LOCK(&s_lock);
    int i = find(addr);
    int cls = i >= 0 ? U->dev[i].cls : -1;
    int32_t b = 0;
    if (cls == MOY_USB_HID) {
        size_t k = n < MOY_USB_REPORT ? n : MOY_USB_REPORT;
        memcpy(U->io[i].report, d, k);
        U->io[i].report_n = (uint8_t)k;
        b = (int32_t)k;
    } else if (cls >= 0 && s_owner != 0) {
        for (size_t k = 0; k < n; k++) {
            if (U->io[i].n == MOY_USB_RX) {         // the oldest byte goes
                U->io[i].head = (uint16_t)((U->io[i].head + 1) % MOY_USB_RX);
                U->io[i].n--;
            }
            U->io[i].rx[(U->io[i].head + U->io[i].n) % MOY_USB_RX] = d[k];
            U->io[i].n++;
        }
        b = U->io[i].n;
    }
    MOY_DRV_UNLOCK(&s_lock);
    if (cls == MOY_USB_MIDI) {
        moy_midi_usb_in(addr, d, n);    // the `midi` API's port on it, if one is open
    }
    if (cls >= 0 && s_owner != 0) {
        post(cls == MOY_USB_HID ? MOY_USB_EV_REPORT : MOY_USB_EV_DATA, addr, b);
    }
}

void moy_usb_on_sent(uint8_t addr, int err) {
    if (s_owner != 0) {
        post(MOY_USB_EV_SENT, addr, err);
    }
}

// -- the console's own input -----------------------------------------------------------

static int console_up(void) {
    moy_input_t *t = moy_input_kernel();
    if (t == NULL) {
        return -MOY_USB_ENODEV;
    }
    if (C == NULL) {
        C = zalloc(sizeof(*C));
        if (C == NULL) {
            return -MOY_USB_ENODEV;
        }
        moy_hidin_init(&C->in);
        for (int k = 0; k < MOY_USB_PADS; k++) {
            moy_hidin_init(&C->pad[k]);
        }
    }
    char was[8];
    if (C->src != 0 && (moy_input_source_name(t, C->src, was, sizeof(was)) != MOY_INPUT_OK
                        || strcmp(was, "usbhid") != 0)) {
        C->src = 0;                     // the table it was opened on is gone
    }
    if (C->src == 0) {
        uint32_t h;
        if (moy_input_source(t, "usbhid", 0, &h) != MOY_INPUT_OK) {
            return -MOY_USB_ENODEV;
        }
        moy_input_source_events(t, h, MOY_EV_FIFO, MOY_EV_DEPTH);
        C->src = h;
        memset(C->pad_src, 0, sizeof(C->pad_src));  // made again as pads come
    }
    return 0;
}

// Pad `k`'s source, made with its first pad (the table holds MOY_INPUT_SOURCES
// and a board without a pad spends none on it): false where the table is full.
static bool pad_source(int k) {
    uint32_t h;
    moy_input_t *t = moy_input_kernel();
    if (C->pad_src[k] == 0 && t != NULL
        && moy_input_source(t, MOY_USB_PAD_NAMES[k], 0, &h) == MOY_INPUT_OK) {
        moy_input_source_events(t, h, MOY_EV_FIFO, MOY_EV_DEPTH);
        C->pad_src[k] = h;
    }
    return C->pad_src[k] != 0;
}

const char *const MOY_USB_PAD_NAMES[MOY_USB_PADS] = {"usbpad", "usbpad2"};

int moy_usb_console(int on) {
    if (!moy_usb_present()) {
        return -MOY_USB_ENODEV;
    }
    if (!on) {
        s_console = 0;
        if (C != NULL && C->src != 0) {
            // no frame steps its mice from here on: their buttons let go now
            moy_hidin_pointer(&C->in, false, moy_input_kernel(), C->src, NULL, 0);
            moy_hidin_clear(&C->in, moy_input_kernel(), C->src);
            for (int k = 0; k < MOY_USB_PADS; k++) {
                if (C->pad_src[k] != 0) {
                    moy_hidin_clear(&C->pad[k], moy_input_kernel(), C->pad_src[k]);
                }
            }
        }
        if (s_dev_port) {
            moy_usb_yield();            // the PHY back to the dev channel
        }
        return 0;
    }
    int rc = console_up();
    if (rc != 0) {
        return rc;
    }
    s_console = 1;
    return up();
}

int moy_usb_console_on(void) {
    return s_console && U != NULL && U->started;
}

moy_hidin_t *moy_usb_hidin(void) {
    return s_console && C != NULL && C->src != 0 ? &C->in : NULL;
}

uint32_t moy_usb_hidin_source(void) {
    return C != NULL ? C->src : 0;
}

uint32_t moy_usb_hidin_mice(void) {
    return C != NULL ? C->mice : 0;
}

moy_hidin_t *moy_usb_pad(int k, uint32_t *src) {
    if (moy_usb_hidin() == NULL || k < 0 || k >= MOY_USB_PADS || C->pad_src[k] == 0) {
        return NULL;
    }
    *src = C->pad_src[k];
    return &C->pad[k];
}

uint32_t moy_usb_pads(void) {
    uint32_t m = 0;
    for (int i = 0; C != NULL && i < MOY_USB_HIDS; i++) {
        if (C->hid[i].addr != 0 && C->hid[i].pad >= 0) {
            m |= 1u << C->hid[i].pad;
        }
    }
    return m;
}

uint32_t moy_usb_keyboards(void) {
    uint32_t n = C != NULL && C->typed;
    for (int i = 0; C != NULL && i < MOY_USB_HIDS; i++) {
        n += C->hid[i].addr != 0 && C->hid[i].typed;
    }
    return n;
}

int moy_usb_hid_map(int i, uint8_t *addr, uint8_t *iface, uint8_t *out, size_t cap) {
    if (C == NULL || i < 0 || i >= MOY_USB_MAPS || C->maps[i].addr == 0) {
        return -MOY_USB_ENOENT;
    }
    *addr = C->maps[i].addr;
    *iface = C->maps[i].iface;
    size_t n = C->maps[i].n < cap ? C->maps[i].n : cap;
    memcpy(out, C->maps[i].d, n);
    return (int)C->maps[i].n;
}

uint32_t moy_usb_hidin_stat(int which) {
    return C != NULL && which >= 0 && which < MOY_USB_STATS ? C->stats[which] : 0;
}

void moy_usb_hidin_stats_clear(void) {
    if (C != NULL) {
        memset(C->stats, 0, sizeof(C->stats));
    }
}

// A report applied: the wait the frame's take ends starts now, unless one
// is already waiting.
static void arrived(void) {
    if (C->pend_us == 0) {
        C->pend_us = moy_now_us();
    }
}

void moy_usb_hidin_taken(void) {
    int64_t at = C != NULL ? C->pend_us : 0;
    if (at == 0) {
        return;
    }
    C->pend_us = 0;
    uint32_t lag = (uint32_t)(moy_now_us() - at);
    C->stats[7]++;
    C->stats[8] += lag;
    if (lag > C->stats[9]) {
        C->stats[9] = lag;
    }
}

#if defined(MOY_ON_BOARD)
// The bench's mouse: `n` reports at `hz`, 64 moving `dx` then 64 back, the
// buttons `b` held through them and a wheel of `wheel` notches each, then one
// report with nothing held, each applied as a report is, from a periodic
// esp_timer (the FreeRTOS tick is 10 ms, too coarse for a mouse's rate). A
// run while the last one is live is refused.
static struct {
    esp_timer_handle_t t;
    uint32_t left, i;
    int32_t dx, wheel;
    uint8_t b;
} s_bench;

static void bench_tick(void *arg) {
    (void)arg;
    if (C == NULL || s_bench.left == 0) {
        esp_timer_stop(s_bench.t);
        if (C != NULL && s_bench.b) {
            moy_hidin_mouse(&C->in, 0, 0, 0, 0, 0);     // the buttons let go
            arrived();
        }
        if (C != NULL && C->mice > 0) {
            C->mice--;
        }
        return;
    }
    s_bench.left--;
    moy_hidin_mouse(&C->in, s_bench.b, (s_bench.i++ / 64) & 1 ? -s_bench.dx : s_bench.dx, 0,
                    s_bench.wheel, 0);
    arrived();
    C->stats[1]++;
}

int moy_usb_bench(uint32_t hz, uint32_t n, int32_t dx, uint8_t buttons, int32_t wheel) {
    if (C == NULL || hz == 0 || hz > 1000 || n == 0) {
        return -MOY_USB_EINVAL;
    }
    if (s_bench.t == NULL) {
        const esp_timer_create_args_t a = {.callback = bench_tick, .name = "usb_bench"};
        if (esp_timer_create(&a, &s_bench.t) != ESP_OK) {
            return -MOY_USB_ENODEV;
        }
    }
    if (esp_timer_is_active(s_bench.t)) {
        return -MOY_USB_EBUSY;
    }
    s_bench.left = n;
    s_bench.i = 0;
    s_bench.dx = dx;
    s_bench.b = buttons;
    s_bench.wheel = wheel;
    C->mice++;                          // a pointer while it runs
    return esp_timer_start_periodic(s_bench.t, 1000000u / hz) == ESP_OK ? 0 : -MOY_USB_ENODEV;
}
#else
int moy_usb_bench(uint32_t hz, uint32_t n, int32_t dx, uint8_t buttons, int32_t wheel) {
    (void)hz, (void)n, (void)dx, (void)buttons, (void)wheel;
    return -MOY_USB_ENODEV;
}
#endif

static int hid_at(uint8_t addr, uint8_t iface) {
    for (int i = 0; i < MOY_USB_HIDS; i++) {
        if (C->hid[i].addr == addr && C->hid[i].iface == iface) {
            return i;
        }
    }
    return -1;
}

static uint16_t tag_of(uint8_t addr, uint8_t iface) {
    return (uint16_t)((uint16_t)addr << 8 | iface);
}

// The device at `addr` in the API's table, NULL for none.
static const moy_usb_dev_t *dev_at(uint8_t addr) {
    int i = U != NULL ? find(addr) : -1;
    return i >= 0 ? &U->dev[i] : NULL;
}

// A report map read: kept for moy_usb_hid_map as the newest, over the
// oldest, the same interface's earlier one dropped.
static void keep_map(uint8_t addr, uint8_t iface, const uint8_t *map, size_t n) {
    for (int k = 0; k < MOY_USB_MAPS; k++) {
        if (C->maps[k].addr == addr && C->maps[k].iface == iface) {
            C->maps[k].addr = 0;
        }
    }
    int at = C->maps_next;
    C->maps_next = (uint8_t)((C->maps_next + 1) % MOY_USB_MAPS);
    C->maps[at].addr = addr;
    C->maps[at].iface = iface;
    C->maps[at].n = (uint16_t)(n < MOY_USB_MAP_KEEP ? n : MOY_USB_MAP_KEEP);
    memcpy(C->maps[at].d, map, C->maps[at].n);
}

static void count_mice(void) {
    uint32_t n = 0;
    for (int i = 0; i < MOY_USB_HIDS; i++) {
        n += C->hid[i].addr != 0 && (C->hid[i].has & MOY_HIDREP_HAS_MOUSE);
    }
    C->mice = n;
}

uint8_t moy_usb_on_hid(uint8_t addr, uint8_t iface, uint8_t kind, const uint8_t *map, size_t n) {
    if (C == NULL || addr == 0) {
        return 0;
    }
    int i = hid_at(addr, iface);
    if (i < 0) {
        i = hid_at(0, 0);
    }
    if (i < 0) {
        return 0;                       // every stream is taken
    }
    moy_hidrep_map_t *m = &C->hid[i].map;
    if (n > 0) {
        keep_map(addr, iface, map, n);
        if (moy_hidrep_parse(map, n, m) < 0) {
            m->has = 0;
        }
    } else if (kind == MOY_USB_KIND_KEYBOARD || kind == MOY_USB_KIND_MOUSE) {
        moy_hidrep_boot(m, kind == MOY_USB_KIND_KEYBOARD ? MOY_HIDREP_HAS_KEYS : MOY_HIDREP_HAS_MOUSE);
    } else {
        m->has = 0;
    }
    if (m->has == 0) {
        C->hid[i].addr = 0;
        C->hid[i].iface = 0;
        return 0;
    }
    C->hid[i].pad = -1;
    C->hid[i].held_us = 0;
    C->hid[i].typed = false;
    if (m->has & MOY_HIDREP_HAS_PAD) {
        uint32_t taken = moy_usb_pads();
        for (int k = 0; k < MOY_USB_PADS && C->hid[i].pad < 0; k++) {
            if (!(taken & (1u << k)) && pad_source(k)) {
                C->hid[i].pad = (int8_t)k;
            }
        }
        const moy_usb_dev_t *d = dev_at(addr);
        C->hid[i].layout = moy_hidpad_layout(d ? d->vid : 0, d ? d->pid : 0);
    }
    C->hid[i].addr = addr;
    C->hid[i].iface = iface;
    C->hid[i].has = m->has;
    C->stats[6]++;
    count_mice();
    return m->has;
}

// A report into the console's input, through interface `i`'s map.
static void console_in(int i, uint8_t addr, uint8_t iface, const uint8_t *d, size_t n) {
    moy_hidrep_in_t in;
    if (!moy_hidrep_decode(&C->hid[i].map, d, n, &in)) {
        return;
    }
    int k = C->hid[i].pad;
    if ((in.has & MOY_HIDREP_HAS_PAD) && k >= 0) {
        moy_hidin_pad(&C->pad[k], tag_of(addr, iface), &in, C->hid[i].layout);
        C->stats[10]++;
    }
    in.has &= (uint8_t)~MOY_HIDREP_HAS_PAD;
    if ((in.has & MOY_HIDREP_HAS_KEYS) && (in.nkeys > 0 || in.mods != 0)) {
        C->hid[i].typed = true;         // before the key is news
    }
    moy_hidin_apply(&C->in, tag_of(addr, iface), &in, 0);
    arrived();
    uint32_t *st = C->stats;
    st[0] += (in.has & MOY_HIDREP_HAS_KEYS) != 0;
    st[1] += (in.has & MOY_HIDREP_HAS_MOUSE) != 0;
    st[2] += (in.has & MOY_HIDREP_HAS_CONSUMER) != 0;
    st[3] |= in.buttons;
    st[4] += (uint32_t)(in.wheel < 0 ? -in.wheel : in.wheel);
    st[5] += in.nkeys;
}

void moy_usb_on_hid_in(uint8_t addr, uint8_t iface, const uint8_t *d, size_t n) {
    int i = C != NULL && addr != 0 ? hid_at(addr, iface) : -1;
    if (i >= 0 && s_console && moy_now_us() >= C->hid[i].held_us) {
        console_in(i, addr, iface, d, n);
    }
    moy_usb_on_in(addr, d, n);
}

int moy_usb_inject(uint8_t addr, uint8_t iface, const uint8_t *d, size_t n, uint32_t hold_ms) {
    uint8_t mods = 0, keys[6] = { 0 }, nkeys = 0;
    if (addr == 0 && C != NULL && s_console && (n == 0 || moy_hid_decode(d, n, &mods, keys, &nkeys))) {
        moy_hidin_keys(&C->in, 0xFFFE, mods, keys, nkeys);   // no device's tag
        C->typed = n > 0 && (C->typed || nkeys > 0 || mods != 0);
        return 0;
    }
    int i = C != NULL && addr != 0 ? hid_at(addr, iface) : -1;
    if (i < 0 || !s_console) {
        return -MOY_USB_ENOENT;
    }
    C->hid[i].held_us = moy_now_us() + (int64_t)hold_ms * 1000;
    console_in(i, addr, iface, d, n);
    return 0;
}

static void hid_drop(uint8_t addr) {
    if (C == NULL) {
        return;
    }
    for (int i = 0; i < MOY_USB_HIDS; i++) {
        if (C->hid[i].addr == addr && addr != 0) {
            moy_hidin_drop(&C->in, tag_of(addr, C->hid[i].iface));
            if (C->hid[i].pad >= 0) {
                moy_hidin_drop(&C->pad[C->hid[i].pad], tag_of(addr, C->hid[i].iface));
                C->hid[i].pad = -1;
            }
            C->hid[i].addr = 0;
            C->hid[i].iface = 0;
        }
    }
    count_mice();
}

// -- the drive's turn at the port --------------------------------------------------------

int moy_usb_yield(void) {
    if (s_owner != 0) {
        return -MOY_USB_EBUSY;
    }
    if (U != NULL && U->started) {
        if (ops()->stop != NULL) {
            ops()->stop();
        }
        U->started = 0;
    }
    return 0;
}

void moy_usb_resume(void) {
    if (s_console) {
        up();
    }
}

// -- the host's stand-in ---------------------------------------------------------------
// Devices a test declares: what the console sends one is kept, and a line's
// baud; each op completes before it returns.

#if !defined(MOY_ON_BOARD)

#define SIM_OUT 512
static struct {
    uint8_t addr;
    uint8_t out[SIM_OUT];
    uint16_t n;
    uint32_t baud;
} s_sim[MOY_USB_DEVS];

static int sim_at(uint8_t addr) {
    for (int i = 0; i < MOY_USB_DEVS; i++) {
        if (s_sim[i].addr == addr) {
            return i;
        }
    }
    return -1;
}

static int sim_start(void) {
    return s_sim_on ? 0 : -MOY_USB_ENODEV;
}

static int sim_line(uint8_t addr, uint32_t baud) {
    int i = sim_at(addr);
    if (i < 0) {
        return -MOY_USB_ENODEV;
    }
    s_sim[i].baud = baud;
    return 0;
}

static int sim_send(uint8_t addr, const uint8_t *d, size_t n) {
    int i = sim_at(addr);
    if (i < 0) {
        return -MOY_USB_ENODEV;
    }
    size_t k = n < SIM_OUT - s_sim[i].n ? n : (size_t)(SIM_OUT - s_sim[i].n);
    memcpy(s_sim[i].out + s_sim[i].n, d, k);
    s_sim[i].n = (uint16_t)(s_sim[i].n + k);
    moy_usb_on_sent(addr, 0);
    return 0;
}

// The bus gone: every stand-in device detaches.
static void sim_stop(void) {
    for (int i = 0; i < MOY_USB_DEVS; i++) {
        if (s_sim[i].addr != 0) {
            uint8_t a = s_sim[i].addr;
            s_sim[i].addr = 0;
            moy_usb_on_detach(a);
        }
    }
}

static const moy_usb_ops_t s_sim_ops = {sim_start, sim_stop, sim_line, sim_send};

static const moy_usb_ops_t *sim_ops(void) {
    return &s_sim_ops;
}

void moy_usb_sim(int on) {
    s_sim_on = on;
}

void moy_usb_sim_dev_port(int on) {
    s_dev_port = on;
}

int moy_usb_sim_attach(uint8_t addr, uint8_t cls, uint8_t kind, uint16_t vid, uint16_t pid,
                       const char *name) {
    int i = sim_at(0);
    if (addr == 0 || i < 0 || !alloc()) {
        return -MOY_USB_EINVAL;
    }
    memset(&s_sim[i], 0, sizeof(s_sim[i]));
    s_sim[i].addr = addr;
    moy_usb_dev_t d;
    memset(&d, 0, sizeof(d));
    d.addr = addr;
    d.cls = cls;
    d.kind = kind;
    d.iface_class = cls == MOY_USB_HID ? 3 : cls == MOY_USB_CDC ? 2 : cls == MOY_USB_MIDI ? 1 : 0xff;
    d.vid = vid;
    d.pid = pid;
    strncpy(d.name, name ? name : "", MOY_USB_NAME);
    moy_usb_on_attach(&d);
    return 0;
}

void moy_usb_sim_detach(uint8_t addr) {
    int i = sim_at(addr);
    if (i >= 0) {
        s_sim[i].addr = 0;
    }
    moy_usb_on_detach(addr);
}

void moy_usb_sim_in(uint8_t addr, const uint8_t *d, size_t n) {
    moy_usb_on_in(addr, d, n);
}

uint8_t moy_usb_sim_hid(uint8_t addr, uint8_t iface, uint8_t kind, const uint8_t *map, size_t n) {
    return sim_at(addr) >= 0 ? moy_usb_on_hid(addr, iface, kind, map, n) : 0;
}

void moy_usb_sim_hid_in(uint8_t addr, uint8_t iface, const uint8_t *d, size_t n) {
    if (sim_at(addr) >= 0) {
        moy_usb_on_hid_in(addr, iface, d, n);
    }
}

int moy_usb_sim_out(uint8_t addr, uint8_t *out, size_t cap, uint32_t *baud) {
    int i = sim_at(addr);
    if (i < 0) {
        return -MOY_USB_ENODEV;
    }
    size_t n = s_sim[i].n < cap ? s_sim[i].n : cap;
    memcpy(out, s_sim[i].out, n);
    s_sim[i].n = 0;
    *baud = s_sim[i].baud;
    return (int)n;
}

#else

static int sim_none(void) {
    return -MOY_USB_ENODEV;
}

static const moy_usb_ops_t *sim_ops(void) {
    static const moy_usb_ops_t none = {sim_none, NULL, NULL, NULL};
    return &none;
}

void moy_usb_sim(int on) {
    (void)on;
}

void moy_usb_sim_dev_port(int on) {
    (void)on;
}

int moy_usb_sim_attach(uint8_t addr, uint8_t cls, uint8_t kind, uint16_t vid, uint16_t pid,
                       const char *name) {
    (void)addr, (void)cls, (void)kind, (void)vid, (void)pid, (void)name;
    return -MOY_USB_ENODEV;
}

void moy_usb_sim_detach(uint8_t addr) {
    (void)addr;
}

void moy_usb_sim_in(uint8_t addr, const uint8_t *d, size_t n) {
    (void)addr, (void)d, (void)n;
}

uint8_t moy_usb_sim_hid(uint8_t addr, uint8_t iface, uint8_t kind, const uint8_t *map, size_t n) {
    (void)addr, (void)iface, (void)kind, (void)map, (void)n;
    return 0;
}

void moy_usb_sim_hid_in(uint8_t addr, uint8_t iface, const uint8_t *d, size_t n) {
    (void)addr, (void)iface, (void)d, (void)n;
}

int moy_usb_sim_out(uint8_t addr, uint8_t *out, size_t cap, uint32_t *baud) {
    (void)addr, (void)out, (void)cap, (void)baud;
    return -MOY_USB_ENODEV;
}

#endif

void moy_usb_reset(void) {
    s_owner = 0;
    s_console = 0;
    s_dev_port = MOY_USB_PHY_SERIAL;
    if (C != NULL) {
        memset(C->hid, 0, sizeof(C->hid));
        memset(C->stats, 0, sizeof(C->stats));
        C->mice = 0;
        moy_hidin_init(&C->in);
        C->src = 0;
    }
    #if !defined(MOY_ON_BOARD)
    memset(s_sim, 0, sizeof(s_sim));
    #endif
    if (U != NULL) {
        U->ndev = 0;
        U->started = 0;
        if (U->src != 0) {
            moy_input_ring_close(moy_input_kernel(), U->src);
            U->src = 0;
        }
    }
}
