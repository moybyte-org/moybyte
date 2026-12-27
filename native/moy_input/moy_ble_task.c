// moy_input's BLE HID central on NimBLE: the kernel owns the host's lifecycle
// and drives moy_hid's machine from its host task (moy_hid.h has the machine).
//
// A board takes it with MOY_INPUT_BLE in mpconfigboard.h (and MOY_INPUT_BLE_HOSTED
// where the radio is a companion chip over ESP-Hosted, the P4s'). MicroPython's
// own `bluetooth` module is not in these images: nothing above the kernel
// touches the NimBLE host, so a soft reset leaves it, the bond and the link up.
//
// ONE TASK. Every GAP and GATT callback, the half-second tick and every verb the
// frame asks for run on NimBLE's host task (a verb is queued and an event
// posted to the host's default queue), so the machine is single-threaded; the
// only shared state is the report latch, moy_hid's lock.
//
// THE GAP MASTER IS SHARED with the `ble` API (moy_gatt.h) through moy_scan.h:
// one discovery on the air for the keyboard's scan and the app's, each
// advertisement to the scans on it, and a connection attempt of either
// pausing it. Its state rides the machine's allocation (ble_t), so the
// sharing costs the S3s no internal SRAM.
//
// PERSISTENCE is NVS: the bonds are NimBLE's own store (CONFIG_BT_NIMBLE_NVS_PERSIST),
// and the machine's settings -- enabled, and each paired peripheral's address
// and name -- are namespace "moy_ble": the first peripheral's under "pref" and
// "name", peripheral i's under "pref<i>" and "name<i>".
//
// THE BUDGET is NimBLE's configuration: as many links as it holds
// connections (CONFIG_BT_NIMBLE_MAX_CONNECTIONS; the `ble` API's connections
// share them), capped by a companion controller's own limit where the board
// names one (MOY_INPUT_BLE_LINKS), and as many peripherals paired as it
// keeps bonds (CONFIG_BT_NIMBLE_MAX_BONDS), so no pairing evicts a paired
// peripheral's bond.

#include "moy_kmem.h"
#include "moy_tasks.h"

#include "py/mpconfig.h"

#include "moy_ble.h"
#include "moy_platform.h"
#include "moy_gatt.h"
#include "moy_scan.h"

#if defined(MOY_ON_BOARD) && defined(MOY_INPUT_BLE)

// NimBLE's headers find their configuration (esp_nimble_cfg.h) under
// ESP_PLATFORM, which a usermod's sources are not compiled with on this port.
#ifndef ESP_PLATFORM
#define ESP_PLATFORM 1
#endif

#include <stdio.h>
#include <string.h>

#include "esp_heap_caps.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "host/ble_hs.h"
#include "host/util/util.h"
#include "nimble/nimble_port.h"
#include "nimble/nimble_port_freertos.h"
#include "moy_nvs.h"
#include "services/gap/ble_svc_gap.h"
#if defined(MOY_INPUT_BLE_HOSTED)
#include "esp_hosted.h"
#include "freertos/idf_additions.h"
// hosted's transport state (drivers/transport/transport_drv.h, not exported)
uint8_t is_transport_tx_ready(void);
#endif

void ble_store_config_init(void);

// The machine is PSRAM: nothing an ISR touches is in it, and its ~800 bytes are
// internal SRAM the share does not have. The shared master rides with it.
typedef struct {
    moy_hid_t h;                        // first: s_h is the block
    moy_scan_t scan;
    struct ble_npl_callout scan_due;    // the next scan's end
    struct ble_npl_event app_ev;
    // the app's requests, under s_verb_lock, run by app_run on the host task
    uint8_t app_req;
    uint32_t app_ms;
    ble_addr_t app_peer;
    uint16_t app_conn;
    // a read's value as its pieces come (op_read), the report map the longest:
    // one for every link, as the machine has one read out at a time (moy_hid.h,
    // THE MAP); `rconn` the link it is for
    uint8_t rbuf[512];
    uint16_t rn;
    uint16_t rconn;
} ble_t;
static moy_hid_t *s_h;
#define B ((ble_t *)s_h)
static bool s_up;                   // the host runs
static volatile bool s_synced;
static uint8_t s_own_type;
static struct ble_npl_callout s_tick;
static struct ble_npl_event s_verb_ev;
static struct ble_npl_event s_scan_done_ev;
static moy_drv_lock_t s_verb_lock = portMUX_INITIALIZER_UNLOCKED;

// -- the verbs the frame queues ---------------------------------------------------

enum { V_NONE, V_ENABLE, V_DISABLE, V_DISCOVER, V_PICK, V_FORGET, V_SCAN, V_FORGET_ONE };
#define VERBS 4
static struct {
    uint8_t v;
    moy_hid_addr_t addr;
} s_verbs[VERBS];
static uint8_t s_nverbs;

static void verb_run(struct ble_npl_event *ev) {
    (void)ev;
    for (;;) {
        uint8_t v;
        moy_hid_addr_t addr;
        MOY_DRV_LOCK(&s_verb_lock);
        if (s_nverbs == 0) {
            MOY_DRV_UNLOCK(&s_verb_lock);
            return;
        }
        v = s_verbs[0].v;
        addr = s_verbs[0].addr;
        memmove(&s_verbs[0], &s_verbs[1], (VERBS - 1) * sizeof(s_verbs[0]));
        s_nverbs--;
        MOY_DRV_UNLOCK(&s_verb_lock);
        switch (v) {
            case V_ENABLE: moy_hid_set_enabled(s_h, true); break;
            case V_DISABLE: moy_hid_set_enabled(s_h, false); break;
            case V_DISCOVER: moy_hid_discover(s_h); break;
            case V_PICK: moy_hid_pick(s_h, &addr); break;
            case V_FORGET: moy_hid_forget(s_h); break;
            case V_SCAN: moy_hid_scan(s_h); break;
            case V_FORGET_ONE: moy_hid_forget_peer(s_h, &addr); break;
        }
    }
}

static bool post(uint8_t v, const moy_hid_addr_t *addr) {
    if (!s_up) {
        return false;
    }
    bool ok = false;
    MOY_DRV_LOCK(&s_verb_lock);
    if (s_nverbs < VERBS) {
        s_verbs[s_nverbs].v = v;
        if (addr) {
            s_verbs[s_nverbs].addr = *addr;
        }
        s_nverbs++;
        ok = true;
    }
    MOY_DRV_UNLOCK(&s_verb_lock);
    if (ok) {
        ble_npl_eventq_put(nimble_port_get_dflt_eventq(), &s_verb_ev);
    }
    return ok;
}

// -- the stack, as the machine's ops ---------------------------------------------

static int gap_event(struct ble_gap_event *event, void *arg);

static void addr_to_ble(const moy_hid_addr_t *a, ble_addr_t *b) {
    b->type = a->type;
    memcpy(b->val, a->a, 6);
}

static void addr_from_ble(const ble_addr_t *b, moy_hid_addr_t *a) {
    a->type = b->type;
    memcpy(a->a, b->val, 6);
}


// The next scan's end, armed after every change to the master.
static void arm(void) {
    int32_t due = moy_scan_due(&B->scan, (uint32_t)moy_now_ms());
    if (due < 0) {
        ble_npl_callout_stop(&B->scan_due);
    } else {
        ble_npl_callout_reset(&B->scan_due, ble_npl_time_ms_to_ticks32((uint32_t)due + 1u));
    }
}

static void scan_due_run(struct ble_npl_event *ev) {
    (void)ev;
    moy_scan_tick(&B->scan, (uint32_t)moy_now_ms());
    arm();
}

static int scan_event(struct ble_gap_event *event, void *arg);

static int disc(void *ctx, int flags) {
    (void)ctx;
    // Background scans are PASSIVE at 10% duty (30 ms in every 300 ms): the
    // radio is shared with WiFi and ESP-NOW (#7). The picker's and an app's
    // are active and continuous: user-facing, brief, and they want the names.
    struct ble_gap_disc_params p = {
        .itvl = (flags & MOY_SCAN_DENSE) ? 48 : 480,        // 0.625 ms units
        .window = 48,
        .passive = (flags & MOY_SCAN_ACTIVE) ? 0 : 1,
        .filter_duplicates = 0,
    };
    return ble_gap_disc(s_own_type, BLE_HS_FOREVER, &p, scan_event, NULL);
}

static int disc_cancel(void *ctx) {
    (void)ctx;
    return ble_gap_disc_cancel();
}

static int gatt_err(int rc) {
    return rc == 0 ? 0
         : rc == BLE_HS_EALREADY || rc == BLE_HS_EBUSY ? -MOY_GATT_EBUSY : -MOY_GATT_EIO;
}

static void scan_done(void *ctx, int client, int err) {
    (void)ctx;
    if (client == MOY_SCAN_KBD) {
        // The machine hears its scan's end after the call that ended it.
        ble_npl_eventq_put(nimble_port_get_dflt_eventq(), &s_scan_done_ev);
    } else {
        moy_gatt_on_scan_done(gatt_err(err));
    }
}

static const moy_scan_ops_t s_scan_ops = { disc, disc_cancel, scan_done };

static int op_scan(void *ctx, bool picker) {
    (void)ctx;
    int rc = moy_scan_start(&B->scan, MOY_SCAN_KBD,
                            picker ? MOY_SCAN_ACTIVE | MOY_SCAN_DENSE : 0, MOY_HID_SCAN_MS,
                            (uint32_t)moy_now_ms());
    arm();
    return rc == 0 ? 0 : -1;
}

static void scan_done_run(struct ble_npl_event *ev) {
    (void)ev;
    moy_hid_on_scan_done(s_h);
}

static int op_scan_stop(void *ctx) {
    (void)ctx;
    if (!moy_scan_on(&B->scan, MOY_SCAN_KBD)) {
        return -1;
    }
    moy_scan_stop(&B->scan, MOY_SCAN_KBD);
    arm();
    return 0;
}

int moy_gatt_gap_event(struct ble_gap_event *e, void *arg);

// A connection's events: the attempt's end gives the master back, and every
// event goes on to the side that made it, for the connection's life.
static int conn_event(struct ble_gap_event *event, void *arg) {
    int client = (int)(intptr_t)arg;
    // Only an attempt's CONNECT ends it: another link's DISCONNECT may come
    // while the next attempt is out.
    if (event->type == BLE_GAP_EVENT_CONNECT) {
        moy_scan_connected(&B->scan, client);
        arm();
    }
    return client == MOY_SCAN_KBD ? gap_event(event, NULL) : moy_gatt_gap_event(event, NULL);
}

static int op_connect(void *ctx, const moy_hid_addr_t *peer) {
    (void)ctx;
    ble_addr_t a;
    addr_to_ble(peer, &a);
    // The low-latency range BLE allows; the keyboard may settle on another.
    struct ble_gap_conn_params cp = {
        .scan_itvl = 0x30, .scan_window = 0x30,
        .itvl_min = 6, .itvl_max = 12,      // 7.5 .. 15 ms
        .latency = 0, .supervision_timeout = 400,
        .min_ce_len = 0, .max_ce_len = 0,
    };
    if (moy_scan_connect(&B->scan, MOY_SCAN_KBD) != 0) {
        return -1;                      // the app's attempt holds the master
    }
    int rc = ble_gap_connect(s_own_type, &a, MOY_HID_CONNECT_MS, &cp, conn_event,
                             (void *)(intptr_t)MOY_SCAN_KBD);
    if (rc != 0) {
        moy_scan_connected(&B->scan, MOY_SCAN_KBD);
    }
    arm();
    return rc == 0 ? 0 : -1;
}

static int op_disconnect(void *ctx, uint16_t conn) {
    (void)ctx;
    return ble_gap_terminate(conn, BLE_ERR_REM_USER_CONN_TERM) == 0 ? 0 : -1;
}

// A bonded peripheral that sends a Security Request as it connects (the
// Orochi V2) has the host restore the bond before the connection's CONNECT is
// delivered: a second Start Encryption on the encrypted link is an encryption
// pause that link never completes, its data held until the LL timeout.
static int op_pair(void *ctx, uint16_t conn) {
    (void)ctx;
    struct ble_gap_conn_desc d;
    if (ble_gap_conn_find(conn, &d) == 0 && d.sec_state.encrypted) {
        return 0;
    }
    int rc = ble_gap_security_initiate(conn);
    return rc == 0 || rc == BLE_HS_EALREADY ? 0 : -1;
}

static int svc_cb(uint16_t conn, const struct ble_gatt_error *err, const struct ble_gatt_svc *svc,
                  void *arg) {
    (void)arg;
    if (err->status == 0 && svc != NULL) {
        moy_hid_on_svc(s_h, conn, svc->start_handle, svc->end_handle,
                       ble_uuid_u16(&svc->uuid.u));
    } else {
        moy_hid_on_svc_done(s_h, conn, err->status == BLE_HS_EDONE ? 0 : err->status);
    }
    return 0;
}

static int op_disc_svcs(void *ctx, uint16_t conn) {
    (void)ctx;
    static const ble_uuid16_t HID = BLE_UUID16_INIT(MOY_HID_UUID_SERVICE);
    return ble_gattc_disc_svc_by_uuid(conn, &HID.u, svc_cb, NULL) == 0 ? 0 : -1;
}

static int chr_cb(uint16_t conn, const struct ble_gatt_error *err, const struct ble_gatt_chr *chr,
                  void *arg) {
    (void)arg;
    if (err->status == 0 && chr != NULL) {
        moy_hid_on_chr(s_h, conn, chr->def_handle, chr->val_handle, chr->properties,
                       ble_uuid_u16(&chr->uuid.u));
    } else {
        moy_hid_on_chr_done(s_h, conn, err->status == BLE_HS_EDONE ? 0 : err->status);
    }
    return 0;
}

static int op_disc_chrs(void *ctx, uint16_t conn, uint16_t start, uint16_t end) {
    (void)ctx;
    return ble_gattc_disc_all_chrs(conn, start, end, chr_cb, NULL) == 0 ? 0 : -1;
}

static int dsc_cb(uint16_t conn, const struct ble_gatt_error *err, uint16_t chr_val_handle,
                  const struct ble_gatt_dsc *dsc, void *arg) {
    (void)arg;
    (void)chr_val_handle;
    if (err->status == 0 && dsc != NULL) {
        moy_hid_on_dsc(s_h, conn, dsc->handle, ble_uuid_u16(&dsc->uuid.u));
    } else {
        moy_hid_on_dsc_done(s_h, conn, err->status == BLE_HS_EDONE ? 0 : err->status);
    }
    return 0;
}

static int op_disc_dscs(void *ctx, uint16_t conn, uint16_t start, uint16_t end) {
    (void)ctx;
    return ble_gattc_disc_all_dscs(conn, start, end, dsc_cb, NULL) == 0 ? 0 : -1;
}

static int write_cb(uint16_t conn, const struct ble_gatt_error *err, struct ble_gatt_attr *attr,
                    void *arg) {
    (void)arg;
    moy_hid_on_write_done(s_h, conn, attr ? attr->handle : 0, err->status);
    return 0;
}

static int op_write(void *ctx, uint16_t conn, uint16_t handle, const uint8_t *src, size_t n,
                    bool response) {
    (void)ctx;
    int rc = response ? ble_gattc_write_flat(conn, handle, src, (uint16_t)n, write_cb, NULL)
                      : ble_gattc_write_no_rsp_flat(conn, handle, src, (uint16_t)n);
    return rc == 0 ? 0 : -1;
}

// A long read's pieces gathered, the machine told once it is whole (a value
// past rbuf keeps its first bytes). A read whose link the machine let go of
// while it was out, another link's read since, is left to end unheard.
static int read_cb(uint16_t conn, const struct ble_gatt_error *err, struct ble_gatt_attr *attr,
                   void *arg) {
    uint16_t handle = (uint16_t)(uintptr_t)arg;
    if (conn != B->rconn) {
        return 1;                       // nonzero: the procedure ends here
    }
    if (err->status == 0 && attr != NULL) {
        uint16_t len = OS_MBUF_PKTLEN(attr->om), room = (uint16_t)(sizeof(B->rbuf) - B->rn);
        uint16_t take = len < room ? len : room;
        ble_hs_mbuf_to_flat(attr->om, B->rbuf + B->rn, take, NULL);
        B->rn = (uint16_t)(B->rn + take);
        return 0;
    }
    int status = err->status == BLE_HS_EDONE ? 0 : err->status;
    moy_hid_on_read(s_h, conn, handle, B->rbuf, B->rn, status);
    return 0;
}

static int op_read(void *ctx, uint16_t conn, uint16_t handle) {
    (void)ctx;
    B->rn = 0;
    B->rconn = conn;
    return ble_gattc_read_long(conn, handle, 0, read_cb, (void *)(uintptr_t)handle) == 0 ? 0 : -1;
}

static void op_forget(void *ctx) {
    (void)ctx;
    ble_store_clear();
}

static void op_forget_bond(void *ctx, const moy_hid_addr_t *peer) {
    (void)ctx;
    ble_addr_t a;
    addr_to_ble(peer, &a);
    ble_store_util_delete_peer(&a);
}

// Peripheral i's NVS keys: "pref" and "name" for the first, "pref<i>" and
// "name<i>" after it.
static void peer_keys(int i, char *pref, char *name) {
    if (i == 0) {
        strcpy(pref, "pref");
        strcpy(name, "name");
    } else {
        snprintf(pref, 8, "pref%d", i);
        snprintf(name, 8, "name%d", i);
    }
}

static void op_save(void *ctx, const moy_hid_t *h) {
    (void)ctx;
    nvs_handle_t nv;
    if (moy_nvs_open("moy_ble", NVS_READWRITE, &nv) != ESP_OK) {
        return;
    }
    nvs_set_u8(nv, "on", h->enabled);
    for (int i = 0; i < MOY_HID_PEERS; i++) {
        char kp[8], kn[8];
        peer_keys(i, kp, kn);
        if (i < h->npeers) {
            uint8_t blob[7] = {h->peers[i].addr.type};
            memcpy(&blob[1], h->peers[i].addr.a, 6);
            nvs_set_blob(nv, kp, blob, sizeof(blob));
            nvs_set_str(nv, kn, h->peers[i].name);
        } else {
            nvs_erase_key(nv, kp);
            nvs_erase_key(nv, kn);
        }
    }
    nvs_commit(nv);
    nvs_close(nv);
}

static void load(moy_hid_t *h) {
    nvs_handle_t nv;
    if (moy_nvs_open("moy_ble", NVS_READONLY, &nv) != ESP_OK) {
        return;
    }
    uint8_t on = 1;
    nvs_get_u8(nv, "on", &on);
    moy_hid_peer_t peers[MOY_HID_PEERS];
    uint8_t n = 0;
    for (int i = 0; i < MOY_HID_PEERS; i++) {
        char kp[8], kn[8];
        peer_keys(i, kp, kn);
        uint8_t blob[7];
        size_t bn = sizeof(blob);
        if (nvs_get_blob(nv, kp, blob, &bn) != ESP_OK || bn != sizeof(blob)) {
            continue;
        }
        moy_hid_peer_t *p = &peers[n++];
        p->addr.type = blob[0];
        memcpy(p->addr.a, &blob[1], 6);
        size_t len = sizeof(p->name);
        p->name[0] = 0;
        nvs_get_str(nv, kn, p->name, &len);
    }
    nvs_close(nv);
    moy_hid_load(h, on != 0, peers, n);
}

static uint32_t op_ms(void *ctx) {
    (void)ctx;
    return (uint32_t)(moy_now_us() / 1000) & (MOY_INPUT_TICKS_PERIOD - 1u);
}

static const moy_hid_ops_t s_ops = {
    op_scan, op_scan_stop, op_connect, op_disconnect, op_pair, op_disc_svcs, op_disc_chrs,
    op_disc_dscs, op_write, op_read, op_forget, op_forget_bond, op_save, op_ms, NULL,
};

// -- the GAP events ----------------------------------------------------------------

static int gap_event(struct ble_gap_event *event, void *arg) {
    (void)arg;
    struct ble_gap_conn_desc desc;
    switch (event->type) {
        case BLE_GAP_EVENT_DISC: {
            moy_hid_addr_t a;
            addr_from_ble(&event->disc.addr, &a);
            moy_hid_on_scan_result(s_h, &a, event->disc.rssi, event->disc.data,
                                   event->disc.length_data);
            return 0;
        }
        case BLE_GAP_EVENT_DISC_COMPLETE:
            moy_hid_on_scan_done(s_h);
            return 0;
        case BLE_GAP_EVENT_CONNECT:
            if (event->connect.status == 0
                && ble_gap_conn_find(event->connect.conn_handle, &desc) == 0) {
                moy_hid_addr_t a;
                addr_from_ble(&desc.peer_id_addr, &a);
                moy_hid_on_connect(s_h, event->connect.conn_handle, &a);
            } else {
                moy_hid_on_connect_failed(s_h);
            }
            return 0;
        case BLE_GAP_EVENT_DISCONNECT:
            moy_hid_on_disconnect(s_h, event->disconnect.conn.conn_handle);
            return 0;
        case BLE_GAP_EVENT_NOTIFY_RX: {
            uint8_t buf[16];
            uint16_t n = OS_MBUF_PKTLEN(event->notify_rx.om);
            if (n <= sizeof(buf) && ble_hs_mbuf_to_flat(event->notify_rx.om, buf, n, &n) == 0) {
                moy_hid_on_notify(s_h, event->notify_rx.conn_handle, event->notify_rx.attr_handle,
                                  buf, n);
            }
            return 0;
        }
        case BLE_GAP_EVENT_CONN_UPDATE:
            if (ble_gap_conn_find(event->conn_update.conn_handle, &desc) == 0) {
                moy_hid_on_conn_update(s_h, event->conn_update.conn_handle, desc.conn_itvl,
                                       event->conn_update.status);
            }
            return 0;
        case BLE_GAP_EVENT_ENC_CHANGE:
            if (ble_gap_conn_find(event->enc_change.conn_handle, &desc) == 0) {
                moy_hid_on_enc_change(s_h, event->enc_change.conn_handle,
                                      desc.sec_state.encrypted, desc.sec_state.bonded);
            }
            return 0;
        case BLE_GAP_EVENT_PASSKEY_ACTION: {
            // Just Works is the policy; a keyboard that insists is answered.
            struct ble_sm_io io = {.action = event->passkey.params.action};
            if (io.action == BLE_SM_IOACT_NUMCMP) {
                io.numcmp_accept = 1;
            } else if (io.action == BLE_SM_IOACT_DISP) {
                io.passkey = (uint32_t)(moy_now_us() % 1000000);
            } else {
                return 0;
            }
            ble_sm_inject_io(event->passkey.conn_handle, &io);
            return 0;
        }
        case BLE_GAP_EVENT_REPEAT_PAIRING:
            // The keyboard lost its bond: forget ours and pair again.
            if (ble_gap_conn_find(event->repeat_pairing.conn_handle, &desc) == 0) {
                ble_store_util_delete_peer(&desc.peer_id_addr);
            }
            return BLE_GAP_REPEAT_PAIRING_RETRY;
        default:
            return 0;
    }
}

// The shared discovery's events: each advertisement to every scan on it.
static int scan_event(struct ble_gap_event *event, void *arg) {
    (void)arg;
    if (event->type == BLE_GAP_EVENT_DISC) {
        if (moy_scan_on(&B->scan, MOY_SCAN_KBD)) {
            moy_hid_addr_t a;
            addr_from_ble(&event->disc.addr, &a);
            moy_hid_on_scan_result(s_h, &a, event->disc.rssi, event->disc.data,
                                   event->disc.length_data);
        }
        if (moy_scan_on(&B->scan, MOY_SCAN_APP)) {
            moy_gatt_on_adv(event->disc.addr.val, event->disc.addr.type, event->disc.rssi,
                            event->disc.data, event->disc.length_data);
        }
    } else if (event->type == BLE_GAP_EVENT_DISC_COMPLETE) {
        moy_scan_lost(&B->scan, event->disc_complete.reason);
        arm();
    }
    return 0;
}

// -- the app's GAP master procedures (moy_ble.h) -------------------------------------

enum { REQ_SCAN = 1, REQ_STOP = 2, REQ_CONNECT = 4, REQ_CANCEL = 8 };

static void app_run(struct ble_npl_event *ev) {
    (void)ev;
    MOY_DRV_LOCK(&s_verb_lock);
    uint8_t req = B->app_req;
    uint32_t ms = B->app_ms;
    ble_addr_t peer = B->app_peer;
    uint16_t conn = B->app_conn;
    B->app_req = 0;
    MOY_DRV_UNLOCK(&s_verb_lock);
    if (req & REQ_STOP) {
        moy_scan_stop(&B->scan, MOY_SCAN_APP);
    }
    if (req & REQ_SCAN) {
        int rc = moy_scan_start(&B->scan, MOY_SCAN_APP, MOY_SCAN_ACTIVE | MOY_SCAN_DENSE, ms,
                                (uint32_t)moy_now_ms());
        if (rc != 0) {
            moy_gatt_on_scan_done(gatt_err(rc));
        }
    }
    if (req & REQ_CANCEL) {
        if (moy_scan_connecting(&B->scan) == MOY_SCAN_APP) {
            ble_gap_conn_cancel();      // its CONNECT event ends the attempt
        } else {
            moy_gatt_on_disconnect(conn);
        }
    }
    if (req & REQ_CONNECT) {
        int rc = moy_scan_connect(&B->scan, MOY_SCAN_APP);
        if (rc == 0) {
            rc = ble_gap_connect(s_own_type, &peer, 5000, NULL, conn_event,
                                 (void *)(intptr_t)MOY_SCAN_APP);
            if (rc != 0) {
                moy_scan_connected(&B->scan, MOY_SCAN_APP);
                rc = gatt_err(rc);
            }
        }
        if (rc != 0) {
            moy_gatt_on_connect(rc, 0);
        }
    }
    arm();
}

static void app_request(uint8_t req, uint32_t ms, const uint8_t *addr, uint8_t type,
                        uint16_t conn) {
    if (!s_up || s_h == NULL) {
        return;
    }
    MOY_DRV_LOCK(&s_verb_lock);
    if (req & (REQ_SCAN | REQ_STOP)) {
        B->app_req &= (uint8_t)~(REQ_SCAN | REQ_STOP);
        B->app_ms = ms;
    }
    if (req & REQ_CONNECT) {
        B->app_req &= (uint8_t)~REQ_CANCEL;
        B->app_peer.type = type;
        memcpy(B->app_peer.val, addr, 6);
    }
    if (req & REQ_CANCEL) {
        B->app_req &= (uint8_t)~REQ_CONNECT;    // an attempt not yet started never starts
        B->app_conn = conn;
    }
    B->app_req |= req;
    MOY_DRV_UNLOCK(&s_verb_lock);
    ble_npl_eventq_put(nimble_port_get_dflt_eventq(), &B->app_ev);
}

void moy_ble_app_scan(uint32_t ms) {
    app_request(ms ? REQ_SCAN : REQ_STOP, ms, NULL, 0, 0);
}

void moy_ble_app_connect(const uint8_t addr[6], uint8_t type) {
    app_request(REQ_CONNECT, 0, addr, type, 0);
}

void moy_ble_app_cancel(uint16_t conn) {
    app_request(REQ_CANCEL, 0, NULL, 0, conn);
}

// -- the host's lifecycle -------------------------------------------------------------

static void tick_run(struct ble_npl_event *ev) {
    (void)ev;
    moy_hid_tick(s_h);
    ble_npl_callout_reset(&s_tick, ble_npl_time_ms_to_ticks32(500));
}

static void on_sync(void) {
    ble_hs_util_ensure_addr(0);
    ble_hs_id_infer_auto(0, &s_own_type);
    s_synced = true;
    moy_hid_started(s_h, true, NULL);
    ble_npl_callout_reset(&s_tick, ble_npl_time_ms_to_ticks32(500));
}

static void on_reset(int reason) {
    s_synced = false;
    moy_input_radio(s_h->table, MOY_EV_BLE, false, (uint32_t)reason, NULL);
}

#if defined(MOY_INPUT_BLE_HOSTED)
// THE HOST TASK on a P4 is made with the console's lasting blocks
// (moy_kernel_reserve) and never deleted. Made at the first start its stack
// landed under internal SRAM's largest free block and split it (the start
// probe's heap sram largest). Between a stop and the next start it waits for
// its notification, so a quick stop and start never makes a task over a TCB
// the old one still holds (a self-deleted task's TCB stays on FreeRTOS's
// termination list until the idle task takes it off).
static TaskHandle_t s_host_task;

static void host_task(void *param) {
    (void)param;
    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        nimble_port_run();
    }
}

void moy_ble_reserve(void) {
    if (s_host_task == NULL) {
        (void)moy_task_spawn(MOY_TASK_NIMBLE, host_task, NULL, &s_host_task);
    }
}

static void host_spawn(void) {
    moy_ble_reserve();
    if (s_host_task != NULL) {
        xTaskNotifyGive(s_host_task);
    }
}
#else
static void host_task(void *param) {
    (void)param;
    nimble_port_run();
    nimble_port_freertos_deinit();
}

static void host_spawn(void) {
    nimble_port_freertos_init(host_task);
}
#endif

static bool s_inited;

moy_hid_t *moy_ble_hid(void) {
    if (!s_inited) {
        moy_input_t *t = moy_input_kernel();
        if (s_h == NULL) {
            s_h = moy_kalloc(sizeof(ble_t), MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK | MOY_KMEM_ZERO);
            if (s_h == NULL) {
                return NULL;
            }
        }
        uint32_t h;
        if (t == NULL || moy_input_source(t, "ble", 0, &h) != MOY_INPUT_OK) {
            return NULL;
        }
        // a report is stamped as the host task takes it off the controller's queue
        moy_input_source_events(t, h, MOY_EV_FIFO, MOY_EV_DEPTH);
        moy_hid_init(s_h, &s_ops, t, h);
        int links = MYNEWT_VAL(BLE_MAX_CONNECTIONS);
        #if defined(MOY_INPUT_BLE_LINKS)
        links = links < MOY_INPUT_BLE_LINKS ? links : MOY_INPUT_BLE_LINKS;
        #endif
        moy_hid_budget(s_h, (uint8_t)links, (uint8_t)MYNEWT_VAL(BLE_STORE_MAX_BONDS));
        load(s_h);
        s_inited = true;
    }
    return s_h;
}

// THE START'S ROOM (moy_ble.h). Every way in is this one start: the boot's for
// a paired peripheral, Settings' and the shell's; a cart's `ble` device needs
// the host up already (moy_gatt.h).
static bool s_waits;                    // refused for memory, wanted still
static bool s_beside;                   // it came up beside a game (THE MOVE)
static bool s_page;                     // Settings' pairing page is open
static uint32_t s_asked_ms;             // the last time it was asked
#define START_AGAIN_MS 1000u

#if !defined(MOY_INPUT_BLE_HOSTED)
#pragma weak moy_sram_start
#pragma weak moy_sram_free
bool moy_sram_start(uint8_t row, uint32_t free_, const char *what, const char *help, bool waits,
                    bool *told);
uint32_t moy_sram_free(void);

static bool room(void) {
    static bool told;
    s_waits = moy_sram_start != NULL && moy_sram_free != NULL
              && !moy_sram_start(6u /* MOY_SRAM_BLE */, moy_sram_free(), "Bluetooth",
                                 "Close an app, or turn off Wi-Fi, and it starts by itself.",
                                 true, &told);
    s_asked_ms = (uint32_t)moy_now_ms();
    return !s_waits;
}

// THE MOVE. A start beside a game takes its blocks between the game's, and
// they part the free internal SRAM once the game's are gone. The host stops
// and starts again then, once, where nobody uses it (moy_hid_moves).
#pragma weak moy_play_title
const char *moy_play_title(void);

static bool game(void) {
    return moy_play_title != NULL && moy_play_title()[0] != 0;
}

static void move(moy_hid_t *h) {
    if (s_beside && s_up && s_nverbs == 0 && moy_gatt_owner() == 0
        && moy_hid_moves(h, s_beside, game(), s_page)) {
        s_beside = false;
        if (moy_ble_stop()) {
            (void)moy_ble_start();
        }
    }
}
#else
static bool room(void) {
    return true;
}

static bool game(void) {
    return false;                       // the radio's memory is the C6's
}

static void move(moy_hid_t *h) {
    (void)h;
}
#endif

void moy_ble_frame(moy_hid_t *h) {
    if (s_waits && (uint32_t)moy_now_ms() - s_asked_ms >= START_AGAIN_MS) {
        if (!h->enabled || s_up) {
            s_waits = false;
        } else if (room()) {
            (void)moy_ble_start();
        }
    }
    move(h);
    moy_hid_frame(h);
}

bool moy_ble_start(void) {
    if (moy_ble_hid() == NULL) {
        return false;
    }
    if (s_up) {
        if (s_h->enabled && s_h->state == MOY_HID_DISABLED) {
            post(V_ENABLE, NULL);
        }
        return true;
    }
    if (!s_h->enabled) {
        // Keyboard input is off in Settings: the controller and the host stay
        // down until it is turned on (modmoy_input.c's set_enabled starts
        // them), which keeps their internal SRAM free on an S3 (THE SRAM BUDGET's BLE row).
        s_h->state = MOY_HID_DISABLED;
        return true;
    }
    if (!room()) {
        moy_hid_started(s_h, false, "not enough memory");
        return false;
    }
    #if defined(MOY_INPUT_BLE_HOSTED)
    // Since hosted ~2.8 the companion's BT controller is not initialised or
    // enabled by default: the host does both, with the transport up first,
    // before NimBLE's first HCI command (esp-hosted-mcu#212). A companion that
    // does not answer these RPCs -- the Guition P4's factory C6 slave -- runs
    // its controller already, so their results are not a verdict: NimBLE's own
    // start is. A companion whose transport never comes up is: NimBLE's start
    // runs hosted's ble_transport_ll_init, whose ESP_ERROR_CHECK aborts on it,
    // so a C6 that does not boot would restart the console at every boot.
    esp_hosted_connect_to_slave();
    if (!is_transport_tx_ready()) {
        moy_hid_started(s_h, false, "the radio did not answer");
        return false;
    }
    esp_hosted_bt_controller_init();
    esp_hosted_bt_controller_enable();
    #endif
    if (nimble_port_init() != ESP_OK) {
        moy_hid_started(s_h, false, "NimBLE did not start");
        return false;
    }
    ble_hs_cfg.reset_cb = on_reset;
    ble_hs_cfg.sync_cb = on_sync;
    ble_hs_cfg.store_status_cb = ble_store_util_status_rr;
    ble_hs_cfg.sm_io_cap = BLE_SM_IO_CAP_NO_IO;
    ble_hs_cfg.sm_bonding = 1;
    ble_hs_cfg.sm_mitm = 0;
    ble_hs_cfg.sm_sc = 0;
    ble_hs_cfg.sm_our_key_dist = BLE_SM_PAIR_KEY_DIST_ENC | BLE_SM_PAIR_KEY_DIST_ID;
    ble_hs_cfg.sm_their_key_dist = BLE_SM_PAIR_KEY_DIST_ENC | BLE_SM_PAIR_KEY_DIST_ID;
    ble_svc_gap_init();
    ble_svc_gap_device_name_set("Moybyte");
    ble_store_config_init();
    ble_npl_callout_init(&s_tick, nimble_port_get_dflt_eventq(), tick_run, NULL);
    ble_npl_event_init(&s_verb_ev, verb_run, NULL);
    ble_npl_event_init(&s_scan_done_ev, scan_done_run, NULL);
    ble_npl_callout_init(&B->scan_due, nimble_port_get_dflt_eventq(), scan_due_run, NULL);
    ble_npl_event_init(&B->app_ev, app_run, NULL);
    B->app_req = 0;
    moy_scan_init(&B->scan, &s_scan_ops, NULL);
    s_beside = game();
    host_spawn();
    s_up = true;
    return true;
}

// The host stops on its own task: nimble_port_stop() returns once that task
// has left nimble_port_run(). A host whose start event has not run yet answers
// BLE_HS_EALREADY and one already stopping BLE_HS_EBUSY; both settle within a
// few of the host task's turns.
static bool host_stop(void) {
    for (int tries = 0; tries < 100; tries++) {
        if (nimble_port_stop() == 0) {
            return true;
        }
        vTaskDelay(pdMS_TO_TICKS(20));
    }
    return false;
}

bool moy_ble_stop(void) {
    s_waits = false;
    if (!s_up) {
        return false;
    }
    s_up = false;
    ble_npl_callout_stop(&s_tick);
    if (!host_stop()) {
        s_up = true;
        ble_npl_callout_reset(&s_tick, ble_npl_time_ms_to_ticks32(500));
        return false;
    }
    // Our events and the tick go back to NimBLE's pools while they exist.
    // An event keeps its pool block across nimble_port_deinit(), and the next
    // start's ble_npl_event_init() REUSES a block it still points into without
    // taking it off the re-made free list: the block is then on the list and
    // in use at once, the event's memset cuts the list, and the next
    // os_memblock_get() -- an HCI event on the controller's task -- loads
    // through NULL.
    ble_npl_callout_deinit(&s_tick);
    ble_npl_event_deinit(&s_verb_ev);
    ble_npl_event_deinit(&s_scan_done_ev);
    ble_npl_callout_deinit(&B->scan_due);
    ble_npl_event_deinit(&B->app_ev);
    nimble_port_deinit();
    #if defined(MOY_INPUT_BLE_HOSTED)
    esp_hosted_bt_controller_disable();
    esp_hosted_bt_controller_deinit(false);
    #endif
    s_synced = false;
    moy_hid_stopped(s_h);
    return true;
}

bool moy_ble_up(void) {
    return s_up;
}

void moy_ble_page(bool on) {
    s_page = on;
}

bool moy_ble_verb(uint8_t verb, const moy_hid_addr_t *addr) {
    static const uint8_t MAP[] = {
        [MOY_BLE_ENABLE] = V_ENABLE, [MOY_BLE_DISABLE] = V_DISABLE,
        [MOY_BLE_DISCOVER] = V_DISCOVER, [MOY_BLE_PICK] = V_PICK,
        [MOY_BLE_FORGET] = V_FORGET, [MOY_BLE_SCAN] = V_SCAN,
        [MOY_BLE_FORGET_ONE] = V_FORGET_ONE,
    };
    if (verb >= sizeof(MAP)) {
        return false;
    }
    if (!s_up) {
        // Before the radio runs, the settings are the machine's to change here.
        moy_hid_t *h = moy_ble_hid();
        if (h == NULL) {
            return false;
        }
        if (verb == MOY_BLE_ENABLE || verb == MOY_BLE_DISABLE) {
            h->enabled = verb == MOY_BLE_ENABLE;
            op_save(NULL, h);
            return true;
        }
        if (verb == MOY_BLE_FORGET) {
            h->npeers = 0;
            h->ndev = 0;
            op_save(NULL, h);
            return true;
        }
        return false;                   // a bond is forgotten with the host up
    }
    return post(MAP[verb], addr);
}

#else

moy_hid_t *moy_ble_hid(void) {
    return NULL;
}

bool moy_ble_start(void) {
    return false;
}

bool moy_ble_stop(void) {
    return false;
}

void moy_ble_frame(moy_hid_t *h) {
    (void)h;
}

bool moy_ble_up(void) {
    return false;
}

void moy_ble_page(bool on) {
    (void)on;
}

bool moy_ble_verb(uint8_t verb, const moy_hid_addr_t *addr) {
    (void)verb;
    (void)addr;
    return false;
}

#endif
