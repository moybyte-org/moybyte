// moy_usb's class drivers over ESP-IDF's USB Host Library (moy_usb.h): the
// board half, on the OTG port the host library takes by default (a P4's
// high-speed one, run at full speed at most: moy_usb.h's THE BUS; an S3's
// full-speed one on the PHY moy_usb_phy.h hands it, switched from
// USB-Serial/JTAG while the host runs).
//
// TWO TASKS, made at the start: the library's daemon, which runs the bus
// (enumeration, the root port's power, an external hub), and this file's
// client, which takes each new device and lets each gone one go. A new
// device's configuration is walked: a HID device's every HID interface (up
// to IFS), else its first CDC-ACM or USB-MIDI interface, and their
// endpoints; the interfaces are claimed. Each HID interface's report map is
// read (GET_DESCRIPTOR), and an interface whose map the console reads
// (moy_usb_on_hid) is put in its report protocol, a keyboard's reports only
// on change (SET_IDLE 0); a boot keyboard or mouse whose map is not read goes
// to its boot protocol and is read through the boot layout. An IN transfer
// is kept submitted on each interface's IN endpoint. A gone device's
// endpoints are halted and flushed, and once none of its transfers is in
// flight they are freed, its interfaces released and the device closed.
// Every transfer callback runs on the client task, and so does the
// enumeration's control traffic, which pumps the client's events while it
// waits.
//
// THE STOP (the drive's turn at the port, moy_usb_yield, or the console's
// input off on an S3): the client closes every device and deregisters, the
// daemon frees what the library holds and uninstalls it, and both tasks end;
// a start installs it all again. On a P4, whose host runs from the boot, what
// the library frees at a stop is kept for the start after (moy_usb_keep.h).
//
// THE PORT'S 5 V is the board's (moy_board_usb_vbus, weak: a board with no
// switch has none, and a device there is powered by whatever powers the
// port). It is asked for once the library is up, and again each second while
// the board answers that it is not driving it (the port already had 5 V from
// outside); it is let go when the host stops.
//
// The state is one PSRAM allocation, and so are the two tasks' stacks (the
// kernel's table, moy_tasks.h). Every transfer's buffer and descriptor list
// is the controller's DMA memory: in PSRAM on a P4, by its sdkconfig
// (USB_HOST_DWC_DMA_CAP_MEMORY_IN_PSRAM); internal on an S3, whose DWC cannot
// reach PSRAM, for as long as the host runs.

#ifdef MOY_USB_DEBUG_LOG
#define LOG_LOCAL_LEVEL 4                   // DEBUG, the bench build's (micropython.cmake)
#endif

#include "moy_platform.h"
#include "moy_usb.h"

#include <string.h>

#if defined(MOY_ON_BOARD) && defined(__has_include)
#if __has_include("usb/usb_host.h")
#define USB_ON_BOARD 1
#endif
#endif

#if defined(USB_ON_BOARD)

#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "moy_kmem.h"
#include "moy_tasks.h"
#include "usb/usb_host.h"

#include "moy_usb_phy.h"

#define IN_BYTES 512
#define OUT_BYTES 512
#define MAP_BYTES 1024                  // a report map read whole, at most
#define IFS 3                           // HID interfaces of one device driven
#define CTL_TICKS 50                    // a control transfer's wait, in 10 ms steps
#define MOY_USB_STOP_MS 3000            // a stop's wait for the library to let go

struct dev;

typedef struct {
    struct dev *d;
    uint8_t num, sub, proto;
    uint8_t ep;
    uint16_t mps, map_len;
    usb_transfer_t *in;
} hidif_t;

typedef struct dev {
    usb_device_handle_t h;
    uint8_t used, addr, cls, closing;
    uint8_t ifs[IFS], nif, comm_if;
    uint8_t ep_in, ep_out;
    uint16_t mps_in;
    hidif_t hid[IFS];
    uint8_t nhid;
    usb_transfer_t *in, *out, *ctl;
    volatile uint8_t inflight, out_busy;
    volatile uint8_t ctl_done, ctl_lost;
    volatile int ctl_status, ctl_n;
} usbdev_t;

typedef struct {
    usb_host_client_handle_t client;
    usbdev_t dev[MOY_USB_DEVS];
    uint8_t pending[MOY_USB_DEVS];      // addresses the client has yet to take
    uint8_t npending;
    volatile uint8_t stopping, client_gone;
    TaskHandle_t lib, cli;
    StackType_t lib_stack[MOY_USB_LIB_STACK / sizeof(StackType_t)];
    StackType_t cli_stack[MOY_USB_CLI_STACK / sizeof(StackType_t)];
} host_t;

static host_t *H;

// The host's own blocks of internal SRAM. A P4's host runs from the boot and
// stops only for the drive, so they are kept across a stop: made again under a
// running cart's heap, a control block stands in the middle of the free space
// once the cart goes. An S3's runs while Settings' USB gamepad is on, and
// gives them back.
typedef struct {
    StaticTask_t lib, cli;
    StaticSemaphore_t done;             // the daemon uninstalled the library
} blocks_t;

static blocks_t *B;
static SemaphoreHandle_t s_done;
static const char *TAG = "moy_usb";

// The board's switch of the port's 5 V (moy_usb.h's moy_usb_vbus): 1 driven,
// 0 not (the port has 5 V from outside, or `on` was 0), -1 no switch. A
// board with a switch defines moy_board_usb_vbus; the weak alias is the
// absence, which moy_usb_vbus tells by its address.
static int no_switch(int on) {
    (void)on;
    return -1;
}
int moy_board_usb_vbus(int on) __attribute__((weak, alias("no_switch")));

static volatile int s_vbus = -1;

// Before the host's first start: 0 where the board has a switch (off, as its
// bring-up left it), -1 where it has none.
int moy_usb_vbus(void) {
    if (s_vbus < 0 && H == NULL && moy_board_usb_vbus != no_switch) {
        return 0;
    }
    return s_vbus;
}

#if MOY_USB_PHY_SERIAL
#define moy_usb_keep(on) ((void)(on))   // an S3's stop gives it all back
#else
#include "moy_usb_keep.h"
#endif

static usbdev_t *by_addr(uint8_t addr) {
    for (int i = 0; i < MOY_USB_DEVS; i++) {
        if (H->dev[i].used && H->dev[i].addr == addr) {
            return &H->dev[i];
        }
    }
    return NULL;
}

// -- transfers ---------------------------------------------------------------------

static int resubmit(usbdev_t *d, usb_transfer_t *x) {
    if (!d->closing && (x->status == USB_TRANSFER_STATUS_COMPLETED
                        || x->status == USB_TRANSFER_STATUS_TIMED_OUT)) {
        if (usb_host_transfer_submit(x) == ESP_OK) {
            d->inflight++;
            return 1;
        }
    }
    return 0;
}

static void in_cb(usb_transfer_t *x) {
    usbdev_t *d = x->context;
    d->inflight--;
    if (x->status == USB_TRANSFER_STATUS_COMPLETED && x->actual_num_bytes > 0) {
        moy_usb_on_in(d->addr, x->data_buffer, (size_t)x->actual_num_bytes);
    }
    resubmit(d, x);
}

static void hid_in_cb(usb_transfer_t *x) {
    hidif_t *f = x->context;
    usbdev_t *d = f->d;
    d->inflight--;
    if (x->status == USB_TRANSFER_STATUS_COMPLETED && x->actual_num_bytes > 0) {
        moy_usb_on_hid_in(d->addr, f->num, x->data_buffer, (size_t)x->actual_num_bytes);
    }
    resubmit(d, x);
}

static void out_cb(usb_transfer_t *x) {
    usbdev_t *d = x->context;
    d->inflight--;
    d->out_busy = 0;
    moy_usb_on_sent(d->addr, x->status == USB_TRANSFER_STATUS_COMPLETED ? 0 : -MOY_USB_EIO);
}

static void ctl_cb(usb_transfer_t *x) {
    usbdev_t *d = x->context;
    d->inflight--;
    d->ctl_status = x->status;
    d->ctl_n = x->actual_num_bytes;
    d->ctl_done = 1;
}

// A control request (`type` its bmRequestType) set up and submitted on the
// device's control transfer: 0, or a negative errno.
static int ctl_submit(usbdev_t *d, uint8_t type, uint8_t req, uint16_t value, uint16_t index,
                      const uint8_t *data, uint16_t n) {
    if (d->ctl == NULL || d->closing || d->ctl_lost || n > MAP_BYTES) {
        return -MOY_USB_ENODEV;
    }
    usb_setup_packet_t *s = (usb_setup_packet_t *)d->ctl->data_buffer;
    s->bmRequestType = type;
    s->bRequest = req;
    s->wValue = value;
    s->wIndex = index;
    s->wLength = n;
    if (n && !(type & 0x80)) {
        memcpy(d->ctl->data_buffer + sizeof(usb_setup_packet_t), data, n);
    }
    d->ctl->num_bytes = (int)(sizeof(usb_setup_packet_t) + n);
    d->ctl->device_handle = d->h;
    d->ctl->bEndpointAddress = 0;
    d->ctl->callback = ctl_cb;
    d->ctl->context = d;
    d->ctl_done = 0;
    d->inflight++;
    if (usb_host_transfer_submit_control(H->client, d->ctl) != ESP_OK) {
        d->inflight--;
        return -MOY_USB_EIO;
    }
    return 0;
}

// A class request to interface `iface` (bmRequestType 0x21) from another
// task (a serial line's), waited for by polling.
static int ctl(usbdev_t *d, uint8_t req, uint16_t value, uint8_t iface, const uint8_t *data,
               uint16_t n) {
    for (int tries = 0; d->inflight && !d->ctl_done && tries < 50; tries++) {
        vTaskDelay(1);
    }
    return ctl_submit(d, 0x21, req, value, iface, data, n);
}

// A control request on the client task, its outcome waited for by pumping
// the client's events: the bytes an IN request answered (copied to `out`),
// 0 for an OUT one, or a negative errno.
static int ctl_sync(usbdev_t *d, uint8_t type, uint8_t req, uint16_t value, uint16_t index,
                    uint8_t *out, uint16_t n) {
    int rc = ctl_submit(d, type, req, value, index, out, n);
    if (rc != 0) {
        return rc;
    }
    for (int i = 0; i < CTL_TICKS && !d->ctl_done; i++) {
        usb_host_client_handle_events(H->client, pdMS_TO_TICKS(10));
    }
    if (!d->ctl_done) {
        d->ctl_lost = 1;                // still in flight: never reused
        return -MOY_USB_EIO;
    }
    if (d->ctl_status != USB_TRANSFER_STATUS_COMPLETED) {
        return -MOY_USB_EIO;
    }
    int got = d->ctl_n - (int)sizeof(usb_setup_packet_t);
    got = got < 0 ? 0 : got > n ? n : got;
    if ((type & 0x80) && out != NULL) {
        memcpy(out, d->ctl->data_buffer + sizeof(usb_setup_packet_t), (size_t)got);
    }
    return got;
}

// -- a new device --------------------------------------------------------------------

static void name_of(const usb_str_desc_t *s, char *out) {
    out[0] = 0;
    if (s == NULL) {
        return;
    }
    int n = (s->bLength - 2) / 2, k = 0;
    for (int i = 0; i < n && k < MOY_USB_NAME; i++) {
        uint16_t c = s->wData[i];
        out[k++] = c >= 32 && c < 127 ? (char)c : '?';
    }
    out[k] = 0;
}

// The configuration walked: a HID device's HID interfaces, else the first
// interface of a class the OS drives, and their endpoints. Returns the first
// HID interface's boot kind.
static uint8_t walk(usbdev_t *d, const usb_config_desc_t *cd, moy_usb_dev_t *info) {
    const uint8_t *p = (const uint8_t *)cd, *end = p + cd->wTotalLength;
    int cur = -1;
    hidif_t *hf = NULL;
    uint8_t kind = MOY_USB_KIND_NONE;
    while (p + 2 <= end && p[0] >= 2 && p + p[0] <= end) {
        if (p[1] == USB_B_DESCRIPTOR_TYPE_INTERFACE && p[0] >= 9) {
            const usb_intf_desc_t *it = (const usb_intf_desc_t *)p;
            cur = -1;
            hf = NULL;
            if (it->bAlternateSetting == 0) {
                int c = it->bInterfaceClass, sub = it->bInterfaceSubClass;
                if (info->iface_class == 0xff) {
                    info->iface_class = (uint8_t)c;
                }
                int want = c == 3 ? MOY_USB_HID
                         : c == 0x0a ? MOY_USB_CDC
                         : c == 1 && sub == 3 ? MOY_USB_MIDI : 0;
                if (c == 2 && d->cls == 0) {
                    d->comm_if = it->bInterfaceNumber;
                }
                if (want == MOY_USB_HID && (d->cls == 0 || d->cls == MOY_USB_HID) && d->nhid < IFS) {
                    d->cls = MOY_USB_HID;
                    hf = &d->hid[d->nhid++];
                    hf->d = d;
                    hf->num = it->bInterfaceNumber;
                    hf->sub = (uint8_t)sub;
                    hf->proto = it->bInterfaceProtocol;
                    d->ifs[d->nif++] = hf->num;
                    if (kind == MOY_USB_KIND_NONE && sub == 1) {
                        kind = hf->proto == 1 ? MOY_USB_KIND_KEYBOARD
                             : hf->proto == 2 ? MOY_USB_KIND_MOUSE : MOY_USB_KIND_NONE;
                    }
                } else if (want && want != MOY_USB_HID && (d->cls == 0 || d->cls == want)
                           && d->nif < 2) {
                    d->cls = (uint8_t)want;
                    cur = it->bInterfaceNumber;
                    d->ifs[d->nif++] = (uint8_t)cur;
                }
            }
        } else if (p[1] == 0x21 && p[0] >= 9 && hf != NULL && p[6] == 0x22) {
            hf->map_len = (uint16_t)(p[7] | p[8] << 8);     // HID: the report map's length
        } else if (p[1] == USB_B_DESCRIPTOR_TYPE_ENDPOINT && p[0] >= 7) {
            const usb_ep_desc_t *ep = (const usb_ep_desc_t *)p;
            int type = ep->bmAttributes & 3;
            int is_in = (ep->bEndpointAddress & 0x80) != 0;
            if (hf != NULL) {
                if (is_in && type == 3 && hf->ep == 0) {
                    hf->ep = ep->bEndpointAddress;
                    hf->mps = ep->wMaxPacketSize & 0x7ff;
                }
            } else if (cur >= 0) {
                if (is_in && d->ep_in == 0 && (type == 2 || type == 3)) {
                    d->ep_in = ep->bEndpointAddress;
                    d->mps_in = ep->wMaxPacketSize & 0x7ff;
                } else if (!is_in && d->ep_out == 0 && type == 2) {
                    d->ep_out = ep->bEndpointAddress;
                }
            }
        }
        p += p[0];
    }
    return kind;
}

static void submit_in(usbdev_t *d, usb_transfer_t **x, uint8_t ep, int n, usb_transfer_cb_t cb,
                      void *ctx) {
    if (usb_host_transfer_alloc((size_t)n, 0, x) != ESP_OK) {
        *x = NULL;
        return;
    }
    (*x)->num_bytes = n;
    (*x)->device_handle = d->h;
    (*x)->bEndpointAddress = ep;
    (*x)->callback = cb;
    (*x)->context = ctx;
    d->inflight++;
    if (usb_host_transfer_submit(*x) != ESP_OK) {
        d->inflight--;
    }
}

// A HID interface's protocol chosen (THE BUS's header above) and its IN
// transfer started.
static void hid_up(usbdev_t *d, hidif_t *f, uint8_t *buf) {
    uint8_t has = 0;
    if (f->map_len > 0 && f->map_len <= MAP_BYTES) {
        int got = ctl_sync(d, 0x81, 0x06, 0x2200, f->num, buf, f->map_len);  // GET_DESCRIPTOR: report
        if (got > 0) {
            has = moy_usb_on_hid(d->addr, f->num, MOY_USB_KIND_NONE, buf, (size_t)got);
        }
    }
    uint8_t kind = f->sub != 1 ? MOY_USB_KIND_NONE
                 : f->proto == 1 ? MOY_USB_KIND_KEYBOARD
                 : f->proto == 2 ? MOY_USB_KIND_MOUSE : MOY_USB_KIND_NONE;
    if (has != 0 && kind != MOY_USB_KIND_NONE) {
        ctl_sync(d, 0x21, 0x0b, 1, f->num, NULL, 0);        // SET_PROTOCOL: report
    } else if (has == 0 && kind != MOY_USB_KIND_NONE) {
        ctl_sync(d, 0x21, 0x0b, 0, f->num, NULL, 0);        // SET_PROTOCOL: boot
        has = moy_usb_on_hid(d->addr, f->num, kind, NULL, 0);
    }
    if (has & MOY_HIDREP_HAS_KEYS) {
        ctl_sync(d, 0x21, 0x0a, 0, f->num, NULL, 0);        // SET_IDLE: on change only
    }
    ESP_LOGI(TAG, "dev %d if %d sub %d proto %d map %d: reads %d, ep %02x", d->addr, f->num,
             f->sub, f->proto, f->map_len, has, f->ep);
    if (f->ep != 0 && f->mps != 0) {
        submit_in(d, &f->in, f->ep, f->mps, hid_in_cb, f);
    }
}

static void take(uint8_t addr) {
    usbdev_t *d = NULL;
    for (int i = 0; i < MOY_USB_DEVS && d == NULL; i++) {
        if (!H->dev[i].used) {
            d = &H->dev[i];
        }
    }
    if (d == NULL) {
        return;
    }
    memset(d, 0, sizeof(*d));
    if (usb_host_device_open(H->client, addr, &d->h) != ESP_OK) {
        ESP_LOGW(TAG, "dev %d: open failed", addr);
        return;
    }
    d->used = 1;
    d->addr = addr;
    moy_usb_dev_t info;
    memset(&info, 0, sizeof(info));
    info.addr = addr;
    info.iface_class = 0xff;
    const usb_device_desc_t *dd;
    const usb_config_desc_t *cd;
    usb_device_info_t di;
    if (usb_host_get_device_descriptor(d->h, &dd) == ESP_OK) {
        info.vid = dd->idVendor;
        info.pid = dd->idProduct;
    }
    int speed = -1;
    if (usb_host_device_info(d->h, &di) == ESP_OK) {
        name_of(di.str_desc_product, info.name);
        speed = di.speed;
    }
    if (usb_host_get_active_config_descriptor(d->h, &cd) == ESP_OK) {
        info.kind = walk(d, cd, &info);
    }
    info.cls = d->cls;
    ESP_LOGI(TAG, "dev %d %04x:%04x speed %d (0 low, 1 full) class %d, %d HID interfaces", addr,
             info.vid, info.pid, speed, info.cls, d->nhid);
    for (int i = 0; i < d->nif; i++) {
        usb_host_interface_claim(H->client, d->h, d->ifs[i], 0);
    }
    if (d->cls == MOY_USB_CDC && d->comm_if != d->ifs[0]) {
        usb_host_interface_claim(H->client, d->h, d->comm_if, 0);
    }
    usb_host_transfer_alloc(sizeof(usb_setup_packet_t) + MAP_BYTES, 0, &d->ctl);
    moy_usb_on_attach(&info);
    if (d->cls == MOY_USB_HID) {
        uint8_t *buf = moy_kalloc(MAP_BYTES, MOY_LIFE_BRIEF, MOY_KMEM_PSRAM);
        for (int i = 0; i < d->nhid && buf != NULL; i++) {
            hid_up(d, &d->hid[i], buf);
        }
        moy_kfree(buf);
    } else if (d->ep_in != 0 && d->mps_in != 0) {
        submit_in(d, &d->in, d->ep_in, IN_BYTES - IN_BYTES % d->mps_in, in_cb, d);
    }
    if (d->ep_out != 0) {
        usb_host_transfer_alloc(OUT_BYTES, 0, &d->out);
    }
}

// A gone device: its endpoints stopped; the client task lets it go once
// nothing of it is in flight.
static void halt(usb_device_handle_t h, uint8_t ep) {
    if (ep != 0) {
        usb_host_endpoint_halt(h, ep);
        usb_host_endpoint_flush(h, ep);
    }
}

static void let_go(usbdev_t *d) {
    if (!d->used || d->closing) {
        return;
    }
    d->closing = 1;
    halt(d->h, d->ep_in);
    halt(d->h, d->ep_out);
    for (int k = 0; k < d->nhid; k++) {
        halt(d->h, d->hid[k].ep);
    }
    moy_usb_on_detach(d->addr);
}

static void gone(usb_device_handle_t h) {
    for (int i = 0; i < MOY_USB_DEVS; i++) {
        if (H->dev[i].used && H->dev[i].h == h) {
            let_go(&H->dev[i]);
        }
    }
}

static void reap(void) {
    for (int i = 0; i < MOY_USB_DEVS; i++) {
        usbdev_t *d = &H->dev[i];
        if (!d->used || !d->closing || d->inflight) {
            continue;
        }
        usb_transfer_t *xs[3 + IFS] = {d->in, d->out, d->ctl};
        for (int k = 0; k < d->nhid; k++) {
            xs[3 + k] = d->hid[k].in;
        }
        for (int k = 0; k < 3 + IFS; k++) {
            if (xs[k] != NULL) {
                usb_host_transfer_free(xs[k]);
            }
        }
        for (int k = 0; k < d->nif; k++) {
            usb_host_interface_release(H->client, d->h, d->ifs[k]);
        }
        if (d->cls == MOY_USB_CDC && d->comm_if != d->ifs[0]) {
            usb_host_interface_release(H->client, d->h, d->comm_if);
        }
        usb_host_device_close(H->client, d->h);
        d->used = 0;
    }
}

static void client_cb(const usb_host_client_event_msg_t *m, void *arg) {
    (void)arg;
    if (m->event == USB_HOST_CLIENT_EVENT_NEW_DEV) {
        ESP_LOGI(TAG, "new device at %d", m->new_dev.address);
        if (H->npending < MOY_USB_DEVS) {
            H->pending[H->npending++] = m->new_dev.address;
        }
    } else if (m->event == USB_HOST_CLIENT_EVENT_DEV_GONE) {
        gone(m->dev_gone.dev_hdl);
    }
}

static int any_used(void) {
    for (int i = 0; i < MOY_USB_DEVS; i++) {
        if (H->dev[i].used) {
            return 1;
        }
    }
    return 0;
}

static void client_task(void *arg) {
    (void)arg;
    while (!H->stopping) {
        usb_host_client_handle_events(H->client, pdMS_TO_TICKS(50));
        while (H->npending && !H->stopping) {
            uint8_t a = H->pending[--H->npending];
            take(a);
        }
        reap();
    }
    // the stop: every device let go, then this client
    for (int i = 0; i < MOY_USB_DEVS; i++) {
        let_go(&H->dev[i]);
    }
    for (int tries = 0; any_used() && tries < 100; tries++) {
        usb_host_client_handle_events(H->client, pdMS_TO_TICKS(10));
        reap();
    }
    usb_host_client_deregister(H->client);
    H->client_gone = 1;
    vTaskSuspend(NULL);                 // stop_done ends it
}

// The stop's order: the root port powered down first, as the stop begins and
// while every layer of the library is up to take the disconnection its
// interrupt raises (an uninstall with the port still live took that
// interrupt after the hub driver was gone: a load fault in
// root_port_callback), its events handled; then, once the client has closed
// its devices and deregistered, every device freed and the library
// uninstalled. The port goes down before the client lets go because a
// device behind a hub kept its halted transfers in flight past the client's
// wait, the client's deregistration then failed with the device still open,
// and the free that needs no client waited for ever.
static void daemon_task(void *arg) {
    (void)arg;
    int step = 0;
    TickType_t since = 0, asked = xTaskGetTickCount();
    for (;;) {
        uint32_t flags = 0;
        usb_host_lib_handle_events(pdMS_TO_TICKS(20), &flags);
        if (s_vbus == 0 && !H->stopping && xTaskGetTickCount() - asked > pdMS_TO_TICKS(1000)) {
            s_vbus = moy_board_usb_vbus(1);
            asked = xTaskGetTickCount();
        }
        if (!H->stopping) {
            if (flags & USB_HOST_LIB_EVENT_FLAGS_NO_CLIENTS) {
                usb_host_device_free_all();
            }
        } else if (step == 0) {
            usb_host_lib_set_root_port_power(false);
            since = xTaskGetTickCount();
            step = 1;
        } else if (step == 1 && H->client_gone && xTaskGetTickCount() - since > pdMS_TO_TICKS(200)) {
            if (usb_host_device_free_all() == ESP_OK) {
                break;
            }
            step = 2;
        } else if (step == 2 && (flags & USB_HOST_LIB_EVENT_FLAGS_ALL_FREE)) {
            break;
        }
    }
    usb_host_uninstall();
    xSemaphoreGive(s_done);
    vTaskSuspend(NULL);                 // stop_done ends it
}

// -- the ops -------------------------------------------------------------------------

// USB mass storage on the same port (native/moy_usbdisk), where the image
// has it: the host does not start while it runs.
#if __has_include("moy_usbdisk.h")
#include "moy_usbdisk.h"
#else
int moy_usbdisk_on(void);
#endif
#pragma weak moy_usbdisk_on

int moy_usb_host_up(void) {
    return H != NULL;
}

static void blocks_end(void) {
    if (MOY_USB_PHY_SERIAL) {
        moy_kfree(B);
        B = NULL;
    }
}

// The stop's end: the daemon has uninstalled the library (`done`), so the
// state goes and the port's 5 V and PHY with it. 0 while the daemon has not
// got there within `wait`: the state stays, its stop still under way.
static int stop_done(TickType_t wait) {
    if (xSemaphoreTake(s_done, wait) != pdTRUE) {
        return 0;
    }
    moy_task_end_static(H->cli);
    moy_task_end_static(H->lib);
    moy_kfree(H);
    H = NULL;
    blocks_end();
    if (s_vbus >= 0) {
        moy_board_usb_vbus(0);
        s_vbus = 0;
    }
    if (MOY_USB_PHY_SERIAL) {
        moy_usb_phy_free();
    }
    return 1;
}

static int op_start(void) {
    // A stop that outlasted its wait (a hub's disconnection is slow to free)
    // is let finish here, and the start then makes the host anew.
    if (H != NULL && (!H->stopping || !stop_done(pdMS_TO_TICKS(MOY_USB_STOP_MS)))) {
        return H->stopping ? -MOY_USB_EBUSY : 0;
    }
    if (moy_usbdisk_on != NULL && moy_usbdisk_on()) {
        return -MOY_USB_EBUSY;
    }
    host_t *h = moy_kalloc(sizeof(*h), MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
    if (B == NULL) {
        B = moy_kalloc(sizeof(*B), MOY_LIFE_KEPT, MOY_KMEM_INTERNAL | MOY_KMEM_ZERO);
    }
    if (h == NULL || B == NULL) {
        moy_kfree(h);
        blocks_end();
        return -MOY_USB_ENODEV;
    }
    s_done = xSemaphoreCreateBinaryStatic(&B->done);
    // On an S3 the PHY is USB-Serial/JTAG's until this takes it (moy_usb_phy.h);
    // a P4's host library makes its own on the port's UTMI PHY.
    usb_host_config_t hc = {.skip_phy_setup = MOY_USB_PHY_SERIAL, .intr_flags = ESP_INTR_FLAG_LEVEL1};
    if ((MOY_USB_PHY_SERIAL && moy_usb_phy_otg(1) != 0)
        || usb_host_install(&hc) != ESP_OK) {
        if (MOY_USB_PHY_SERIAL) {
            moy_usb_phy_free();
        }
        moy_kfree(h);
        blocks_end();
        return -MOY_USB_ENODEV;
    }
    H = h;
    s_vbus = moy_board_usb_vbus(1);
    H->lib = moy_task_spawn_static(MOY_TASK_USBLIB, daemon_task, NULL, H->lib_stack, &B->lib);
    usb_host_client_config_t cc = {
        .is_synchronous = false,
        .max_num_event_msg = 8,
        .async = {.client_event_callback = client_cb, .callback_arg = NULL},
    };
    if (usb_host_client_register(&cc, &H->client) != ESP_OK) {
        return -MOY_USB_ENODEV;
    }
    H->cli = moy_task_spawn_static(MOY_TASK_USBCLI, client_task, NULL, H->cli_stack, &B->cli);
    moy_usb_keep(false);
    return 0;
}

static void op_stop(void) {
    if (H == NULL) {
        return;
    }
    moy_usb_keep(true);
    H->stopping = 1;
    stop_done(pdMS_TO_TICKS(MOY_USB_STOP_MS));
}

static int op_line(uint8_t addr, uint32_t baud) {
    usbdev_t *d = H != NULL ? by_addr(addr) : NULL;
    if (d == NULL) {
        return -MOY_USB_ENODEV;
    }
    uint8_t lc[7] = {(uint8_t)baud, (uint8_t)(baud >> 8), (uint8_t)(baud >> 16),
                     (uint8_t)(baud >> 24), 0, 0, 8};          // 1 stop bit, no parity, 8 bits
    int rc = ctl(d, 0x20, 0, d->comm_if, lc, sizeof(lc));      // SET_LINE_CODING
    if (rc == 0) {
        rc = ctl(d, 0x22, 3, d->comm_if, NULL, 0);             // SET_CONTROL_LINE_STATE: DTR, RTS
    }
    return rc;
}

static int op_send(uint8_t addr, const uint8_t *data, size_t n) {
    usbdev_t *d = H != NULL ? by_addr(addr) : NULL;
    if (d == NULL || d->out == NULL || d->closing) {
        return -MOY_USB_ENODEV;
    }
    if (d->out_busy || n > OUT_BYTES) {
        return -MOY_USB_EBUSY;
    }
    d->out_busy = 1;
    memcpy(d->out->data_buffer, data, n);
    d->out->num_bytes = (int)n;
    d->out->device_handle = d->h;
    d->out->bEndpointAddress = d->ep_out;
    d->out->callback = out_cb;
    d->out->context = d;
    d->inflight++;
    if (usb_host_transfer_submit(d->out) != ESP_OK) {
        d->inflight--;
        d->out_busy = 0;
        return -MOY_USB_EIO;
    }
    return 0;
}

// The devices the library holds: usbh's count, a hub among them.
static int op_bus(void) {
    usb_host_lib_info_t info;
    return usb_host_lib_info(&info) == ESP_OK ? info.num_devices : 0;
}

static const moy_usb_ops_t s_ops = {op_start, op_stop, op_line, op_send, op_bus};

void moy_usb_trace(int level) {
    static const char *const tags[] = {"HUB", "USBH", "ENUM", "HCD DWC", "USB HOST", "EXT_PORT",
                                       "EXT_HUB", "usb_phy", "moy_usb"};
    for (size_t i = 0; i < sizeof(tags) / sizeof(tags[0]); i++) {
        esp_log_level_set(tags[i], (esp_log_level_t)level);
    }
}

const moy_usb_ops_t *moy_usb_board_ops(void) {
    return &s_ops;
}

#endif
