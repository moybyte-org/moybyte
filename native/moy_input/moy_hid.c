// moy_hid: the BLE HID central's state machine. moy_hid.h has the contract.

#include "moy_hid.h"

#include <stdio.h>
#include <string.h>

const char *const MOY_HID_STATES[] = {
    "off", "disabled", "idle", "scanning", "found", "connecting", "pairing",
    "discovering", "subscribe-retry", "ready", "choose",
};

// -- the pure parts --------------------------------------------------------------

typedef struct {
    uint8_t type;
    const uint8_t *v;
    size_t n;
} adv_field_t;

static bool adv_next(const uint8_t *adv, size_t n, size_t *i, adv_field_t *f) {
    if (*i >= n) {
        return false;
    }
    size_t size = adv[*i];
    if (size == 0 || *i + 1 + size > n) {
        return false;
    }
    f->type = adv[*i + 1];
    f->v = &adv[*i + 2];
    f->n = size - 1;
    *i += 1 + size;
    return true;
}

bool moy_hid_adv_has_hid(const uint8_t *adv, size_t n) {
    size_t i = 0;
    adv_field_t f;
    while (adv_next(adv, n, &i, &f)) {
        if (f.type == 0x02 || f.type == 0x03) {
            for (size_t k = 0; k + 1 < f.n; k += 2) {
                if ((f.v[k] | (f.v[k + 1] << 8)) == MOY_HID_UUID_SERVICE) {
                    return true;
                }
            }
        } else if (f.type == 0x16 && f.n >= 2
                   && (f.v[0] | (f.v[1] << 8)) == MOY_HID_UUID_SERVICE) {
            return true;
        }
    }
    return false;
}

size_t moy_hid_adv_name(const uint8_t *adv, size_t n, char *out, size_t cap) {
    size_t i = 0;
    adv_field_t f;
    size_t got = 0;
    while (adv_next(adv, n, &i, &f)) {
        if (f.type == 0x08 || f.type == 0x09) {
            size_t len = f.n < cap - 1 ? f.n : cap - 1;
            memcpy(out, f.v, len);
            out[len] = 0;
            got = len;
            if (f.type == 0x09) {
                return got;
            }
        }
    }
    return got;
}

bool moy_hid_decode(const uint8_t *r, size_t n, uint8_t *mods, uint8_t keys[6], uint8_t *nkeys) {
    if (n == 9 && r[2] == 0) {
        r++;
        n = 8;
    }
    if (n != 8 || r[1] != 0) {
        return false;
    }
    *mods = r[0];
    *nkeys = 0;
    for (int i = 2; i < 8; i++) {
        uint8_t u = r[i];
        bool dup = false;
        for (uint8_t j = 0; j < *nkeys; j++) {
            dup = dup || keys[j] == u;
        }
        // 0 is empty; 1..3 are the HID error sentinels, not keys.
        if (u > 3 && !dup) {
            keys[(*nkeys)++] = u;
        }
    }
    return true;
}

bool moy_hid_consumer(const uint8_t *r, size_t n, uint16_t *usage) {
    if (n != 2) {
        return false;
    }
    *usage = (uint16_t)(r[0] | (r[1] << 8));
    return true;
}

// usage 0x2D.. 0x38 and the specials, plain and shifted.
static int32_t plain_of(uint8_t u) {
    switch (u) {
        case 0x28: return '\r';
        case 0x29: return 0x1B;
        case 0x2A: return 0x08;
        case 0x2B: return '\t';
        case 0x2C: return ' ';
        case 0x2D: return '-';
        case 0x2E: return '=';
        case 0x2F: return '[';
        case 0x30: return ']';
        case 0x31: return '\\';
        case 0x32: return '#';
        case 0x33: return ';';
        case 0x34: return '\'';
        case 0x35: return '`';
        case 0x36: return ',';
        case 0x37: return '.';
        case 0x38: return '/';
        case 0x4C: return 0x7F;
        case 0x4A: return MOY_INPUT_KEY_HOME;
        case 0x4B: return MOY_INPUT_KEY_PGUP;
        case 0x4D: return MOY_INPUT_KEY_END;
        case 0x4E: return MOY_INPUT_KEY_PGDN;
        case 0x65: return MOY_INPUT_KEY_MENU;
        default: return 0;
    }
}

static int32_t shift_of(uint8_t u) {
    static const char DIGITS[] = "!@#$%^&*()";
    if (u >= 0x1E && u <= 0x27) {
        return DIGITS[u - 0x1E];
    }
    switch (u) {
        case 0x2D: return '_';
        case 0x2E: return '+';
        case 0x2F: return '{';
        case 0x30: return '}';
        case 0x31: return '|';
        case 0x32: return '~';
        case 0x33: return ':';
        case 0x34: return '"';
        case 0x35: return '~';
        case 0x36: return '<';
        case 0x37: return '>';
        case 0x38: return '?';
        default: return 0;
    }
}

// The report's modifier byte (left and right halves) -> MOY_INPUT_MOD_*.
static uint8_t mods_of(uint8_t m) {
    m = (uint8_t)(m | (m >> 4));
    return (uint8_t)(((m & 1) ? MOY_INPUT_MOD_CTRL : 0) | ((m & 2) ? MOY_INPUT_MOD_SHIFT : 0)
                     | ((m & 4) ? MOY_INPUT_MOD_ALT : 0) | ((m & 8) ? MOY_INPUT_MOD_SUPER : 0));
}

// The report's modifier bits a chord holds: Ctrl, Alt and GUI, either side.
#define CHORD_BITS 0xDDu

int32_t moy_hid_event(uint8_t usage, uint8_t mods, bool caps) {
    bool shift = (mods & 0x22) != 0;
    int32_t k;
    if (usage >= 0x04 && usage <= 0x1D) {
        k = (shift != caps ? 'A' : 'a') + (usage - 0x04);
    } else if (usage >= 0x1E && usage <= 0x27) {
        k = shift ? shift_of(usage) : "1234567890"[usage - 0x1E];
    } else if (usage >= 0x3A && usage <= 0x45) {
        k = MOY_INPUT_KEY_F1 + (usage - 0x3A);
    } else if (usage >= 0x4F && usage <= 0x52) {
        // An arrow alone is the d-pad (`direct_button`); with Ctrl, Alt or
        // Super held it is a chord's key event, as the host's and the page's.
        static const int32_t arrows[4] = {MOY_INPUT_KEY_RIGHT, MOY_INPUT_KEY_LEFT,
                                          MOY_INPUT_KEY_DOWN, MOY_INPUT_KEY_UP};
        k = (mods & CHORD_BITS) ? arrows[usage - 0x4F] : 0;
    } else {
        k = shift ? shift_of(usage) : 0;
        k = k ? k : plain_of(usage);
    }
    return k ? MOY_INPUT_EVENT(k, mods_of(mods)) : 0;
}

int32_t moy_hid_keycode(uint8_t usage, uint8_t mods, bool caps) {
    return moy_input_typed(moy_hid_event(usage, mods, caps));
}

uint16_t moy_hid_usage(int32_t ev) {
    int32_t c = MOY_INPUT_CODE(ev);
    uint8_t mods = MOY_INPUT_MODS(ev);
    uint8_t u = 0;
    switch (c) {
        case MOY_INPUT_KEY_RIGHT: u = 0x4F; break;
        case MOY_INPUT_KEY_LEFT: u = 0x50; break;
        case MOY_INPUT_KEY_DOWN: u = 0x51; break;
        case MOY_INPUT_KEY_UP: u = 0x52; break;
        case '\n': u = 0x28; break;
        default: break;
    }
    if (u == 0 && c >= 0x01 && c <= 0x1A && c != 0x08 && c != '\t' && c != '\r') {
        u = (uint8_t)(0x04 + c - 0x01);         // a Ctrl chord typed as its control byte
        mods |= MOY_INPUT_MOD_CTRL;
    }
    // Else the usage moy_hid_event types `c` from, plain before shifted;
    // 0x32 is the non-US key, whose '#' and '~' a US keyboard types elsewhere.
    for (uint8_t v = 0x04; u == 0 && v <= 0x4E; v++) {
        if (v == 0x32) {
            continue;
        }
        if (MOY_INPUT_CODE(moy_hid_event(v, 0, false)) == c) {
            u = v;
        } else if (MOY_INPUT_CODE(moy_hid_event(v, 0x02, false)) == c) {
            u = v;
            mods |= MOY_INPUT_MOD_SHIFT;
        }
    }
    return u ? (uint16_t)(u | (uint16_t)mods << 8) : (uint16_t)((uint16_t)mods << 8);
}

enum {
    B_LEFT = 1u << 0, B_RIGHT = 1u << 1, B_UP = 1u << 2, B_DOWN = 1u << 3,
    B_A = 1u << 4, B_B = 1u << 5, B_RUN = 1u << 6, B_HOME = 1u << 7, B_X = 1u << 8,
    B_Y = 1u << 9, B_STOP = 1u << 10, B_SELECT = 1u << 13, B_START = 1u << 14,
    B_FULL = 1u << 15, B_L = 1u << 16, B_R = 1u << 17,
};

// The GUI keys (left 0x08, right 0x80): Super, the console's system key.
#define MOD_GUI 0x88u

uint32_t moy_hid_buttons_for_key(int32_t key, bool cart) {
    if (key == 0x0D) {
        return B_RUN;
    }
    if (key == 0x1B) {
        return B_STOP;
    }
    if (!cart) {
        return 0;
    }
    if (key >= 'A' && key <= 'Z') {
        key += 32;
    }
    switch (key) {
        case 'w': return B_UP;
        case 's': return B_DOWN;
        case 'a': return B_LEFT;
        case 'd': return B_RIGHT;
        case 'z': return B_A;
        case ' ': return B_A;
        case 'x': return B_B;
        // a pad's other buttons (SPEC.md 7.3), beside the ones a game has:
        // X and Y after Z and X, the shoulders beside W, Select on Tab; the
        // game's Start is Enter (runtime/run/cart_api.py)
        case 'c': return B_X;
        case 'v': return B_Y;
        case 'q': return B_L;
        case 'e': return B_R;
        case 0x09: return B_SELECT;
        default: return 0;
    }
}

static uint32_t direct_button(uint8_t usage) {
    switch (usage) {
        case 0x4F: return B_RIGHT;
        case 0x50: return B_LEFT;
        case 0x51: return B_DOWN;
        case 0x52: return B_UP;
        case 0x44: return B_FULL;       // F11: a desk window full screen, and back
        default: return 0;
    }
}

// -- the machine -----------------------------------------------------------------

static uint32_t now(moy_hid_t *h) {
    return h->ops->ms(h->ops->ctx);
}

static void set_state(moy_hid_t *h, uint8_t s) {
    h->state = s;
    h->state_at = now(h);
}

static void set_error(moy_hid_t *h, const char *why) {
    snprintf(h->error, sizeof(h->error), "%s", why ? why : "");
}

static void idle_retry(moy_hid_t *h) {
    h->state = MOY_HID_IDLE;
    h->retry_at = now(h) + MOY_HID_RETRY_MS;
}

static bool addr_eq(const moy_hid_addr_t *a, const moy_hid_addr_t *b) {
    return a->type == b->type && memcmp(a->a, b->a, 6) == 0;
}

static void copy_name(char *dst, const char *src) {
    snprintf(dst, MOY_HID_NAME, "%s", src && src[0] ? src : "BLE device");
}

// A link free: no connection, nothing out, no pad.
static void free_link(moy_hid_link_t *l) {
    memset(l, 0, sizeof(*l));
    l->conn = -1;
    l->write_pending = -1;
    l->read_pending = -1;
    l->pad = -1;
}

void moy_hid_init(moy_hid_t *h, const moy_hid_ops_t *ops, moy_input_t *table, uint32_t src) {
    memset(h, 0, sizeof(*h));
    MOY_DRV_LOCK_INIT(&h->lock);
    moy_hidin_init(&h->in);
    for (int k = 0; k < MOY_HID_PADS; k++) {
        moy_hidin_init(&h->pads[k]);
    }
    h->ops = ops;
    h->table = table;
    h->src = src;
    h->nlinks_max = MOY_HID_LINKS;
    h->npeers_max = MOY_HID_PEERS;
    h->enabled = true;
    for (int i = 0; i < MOY_HID_LINKS; i++) {
        free_link(&h->links[i]);
    }
    h->pending_scan = -1;
    h->want_player = -1;
    h->reader = -1;
    h->state = MOY_HID_OFF;
}

// -- the paired list and the links ----------------------------------------------------

static int peer_at(const moy_hid_t *h, const moy_hid_addr_t *addr) {
    for (uint8_t i = 0; i < h->npeers; i++) {
        if (addr_eq(&h->peers[i].addr, addr)) {
            return i;
        }
    }
    return -1;
}

static moy_hid_link_t *link_of(moy_hid_t *h, uint16_t conn) {
    for (int i = 0; i < h->nlinks_max; i++) {
        if (h->links[i].conn == (int32_t)conn) {
            return &h->links[i];
        }
    }
    return NULL;
}

static moy_hid_link_t *link_to(moy_hid_t *h, const moy_hid_addr_t *addr) {
    for (int i = 0; i < h->nlinks_max; i++) {
        if (h->links[i].conn >= 0 && addr_eq(&h->links[i].addr, addr)) {
            return &h->links[i];
        }
    }
    return NULL;
}

static int links_up(const moy_hid_t *h) {
    int n = 0;
    for (int i = 0; i < h->nlinks_max; i++) {
        n += h->links[i].conn >= 0;
    }
    return n;
}

static bool any_ready(const moy_hid_t *h) {
    for (int i = 0; i < h->nlinks_max; i++) {
        if (h->links[i].conn >= 0 && h->links[i].state == MOY_HID_READY) {
            return true;
        }
    }
    return false;
}

// A paired peripheral without a link, and a link free for it: what a
// background scan looks for.
static bool want_link(moy_hid_t *h) {
    if (links_up(h) >= h->nlinks_max) {
        return false;
    }
    for (uint8_t i = 0; i < h->npeers; i++) {
        if (link_to(h, &h->peers[i].addr) == NULL) {
            return true;
        }
    }
    return false;
}

// A report stream's tag in `in`: its link and its index, never 0.
static uint16_t tag_of(const moy_hid_t *h, const moy_hid_link_t *l, uint8_t report) {
    return (uint16_t)(1 + (l - h->links) * MOY_HID_INPUTS + report);
}

// The device list: the paired peripherals first, every newly seen peer after.
static int remember(moy_hid_t *h, const moy_hid_addr_t *addr, const char *name, int8_t rssi) {
    for (uint8_t i = 0; i < h->ndev; i++) {
        if (addr_eq(&h->devs[i].addr, addr)) {
            MOY_DRV_LOCK(&h->lock);
            if (name && name[0] && strcmp(name, "?") != 0) {
                copy_name(h->devs[i].name, name);
            }
            h->devs[i].rssi = rssi;
            MOY_DRV_UNLOCK(&h->lock);
            return i;
        }
    }
    if (h->ndev == MOY_HID_DEVICES) {
        return -1;
    }
    MOY_DRV_LOCK(&h->lock);
    int at = h->ndev;
    h->devs[at].addr = *addr;
    copy_name(h->devs[at].name, name);
    h->devs[at].rssi = rssi;
    h->ndev++;
    MOY_DRV_UNLOCK(&h->lock);
    return at;
}

static void unlist(moy_hid_t *h, const moy_hid_addr_t *addr) {
    MOY_DRV_LOCK(&h->lock);
    for (uint8_t i = 0; i < h->ndev; i++) {
        if (addr_eq(&h->devs[i].addr, addr)) {
            memmove(&h->devs[i], &h->devs[i + 1], (h->ndev - i - 1) * sizeof(h->devs[0]));
            h->ndev--;
            break;
        }
    }
    MOY_DRV_UNLOCK(&h->lock);
}

// `addr` added to the paired list (named `name`, renamed if listed); false
// when the list is full.
static bool pair_peer(moy_hid_t *h, const moy_hid_addr_t *addr, const char *name) {
    int at = peer_at(h, addr);
    if (at < 0) {
        if (h->npeers >= h->npeers_max) {
            return false;
        }
        at = h->npeers++;
        h->peers[at].addr = *addr;
        copy_name(h->peers[at].name, name);
        h->dirty = true;
    } else if (name && name[0] && strcmp(h->peers[at].name, name) != 0) {
        copy_name(h->peers[at].name, name);
        h->dirty = true;
    }
    return true;
}

static void pump_reads(moy_hid_t *h);

// The link's reports let go of in `in`, its pad's source let go, and the
// link freed; the last link gone lets go of the source's level with it.
static void reset_link(moy_hid_t *h, moy_hid_link_t *l) {
    MOY_DRV_LOCK(&h->lock);
    uint8_t n = l->nreports;
    bool mouse = l->has_mouse;
    l->nreports = 0;
    l->has_mouse = false;
    MOY_DRV_UNLOCK(&h->lock);
    for (uint8_t i = 0; i < n; i++) {
        moy_hidin_drop(&h->in, tag_of(h, l, i));
    }
    if (mouse) {
        moy_hidin_mouse(&h->in, 0, 0, 0, 0, 0);
    }
    if (l->pad >= 0) {
        moy_hidin_clear(&h->pads[l->pad], h->table, h->pad_src[l->pad]);
    }
    if (h->reader == l - h->links) {
        h->reader = -1;
    }
    free_link(l);
    if (links_up(h) == 0) {
        moy_hidin_clear(&h->in, h->table, h->src);
    }
}

// One link gone: its read out (if any) no longer holds up another link's.
static void drop_link(moy_hid_t *h, moy_hid_link_t *l) {
    reset_link(h, l);
    pump_reads(h);
}

static void reset_links(moy_hid_t *h) {
    for (int i = 0; i < MOY_HID_LINKS; i++) {
        if (h->links[i].conn >= 0) {
            reset_link(h, &h->links[i]);
        }
    }
    moy_hidin_clear(&h->in, h->table, h->src);
}

// The link's disconnect asked for (0 when it went out): it reads nothing
// more while it goes.
static int leave(moy_hid_t *h, moy_hid_link_t *l) {
    l->leaving = true;
    return h->ops->disconnect(h->ops->ctx, (uint16_t)l->conn);
}

static void disconnect_all(moy_hid_t *h) {
    for (int i = 0; i < h->nlinks_max; i++) {
        moy_hid_link_t *l = &h->links[i];
        if (l->conn >= 0 && leave(h, l) != 0) {
            reset_link(h, l);
        }
    }
}

// -- the radio: one scan or one connection attempt ------------------------------------

// A background scan looks only for the paired peripherals without a link:
// with none paired the machine waits for a pick, and with nothing to find it
// rests idle.
static bool start_scan(moy_hid_t *h, bool picker) {
    if (!h->available || !h->enabled) {
        return false;
    }
    h->has_cand = false;
    h->cand_name[0] = 0;
    if (!picker && !want_link(h)) {
        h->scan_picker = false;
        set_state(h, h->npeers == 0 ? MOY_HID_CHOOSE : MOY_HID_IDLE);
        h->retry_at = now(h) + MOY_HID_RETRY_MS;
        return false;
    }
    h->scan_picker = picker;
    if (picker) {
        // Only the paired identities stay while fresh results arrive.
        MOY_DRV_LOCK(&h->lock);
        h->ndev = 0;
        MOY_DRV_UNLOCK(&h->lock);
        for (uint8_t i = 0; i < h->npeers; i++) {
            remember(h, &h->peers[i].addr, h->peers[i].name, -127);
        }
    }
    set_error(h, NULL);
    set_state(h, MOY_HID_SCANNING);
    if (h->ops->scan(h->ops->ctx, picker) != 0) {
        set_error(h, "scan failed");
        idle_retry(h);
        return false;
    }
    return true;
}

static void connect_candidate(moy_hid_t *h) {
    if (!h->has_cand || !h->enabled) {
        idle_retry(h);
        return;
    }
    set_state(h, MOY_HID_CONNECTING);
    if (h->ops->connect(h->ops->ctx, &h->cand) != 0) {
        set_error(h, "connect failed");
        h->has_cand = false;
        idle_retry(h);
    }
}

static bool begin_pending_connect(moy_hid_t *h) {
    if (!h->pending_connect || !h->enabled) {
        h->pending_connect = false;
        return false;
    }
    if (links_up(h) >= h->nlinks_max) {
        return false;                   // a link still going: its end starts it
    }
    h->pending_connect = false;
    h->cand = h->pend_addr;
    h->has_cand = true;
    copy_name(h->cand_name, h->pend_name);
    connect_candidate(h);
    return true;
}

// The radio free (a scan or an attempt ended): a pick waiting, a scan asked
// for, else the next background scan -- now (`soon`) or after the retry gap.
static void radio_next(moy_hid_t *h, bool soon) {
    if (!h->enabled) {
        h->state = MOY_HID_DISABLED;
    } else if (h->pending_connect) {
        if (!begin_pending_connect(h)) {
            idle_retry(h);
        }
    } else if (h->pending_scan >= 0) {
        bool picker = h->pending_scan;
        h->pending_scan = -1;
        start_scan(h, picker);
    } else if (soon) {
        start_scan(h, false);
    } else if (h->npeers == 0) {
        set_state(h, MOY_HID_CHOOSE);
    } else {
        idle_retry(h);
    }
}

static bool radio_busy(const moy_hid_t *h) {
    return h->state == MOY_HID_SCANNING || h->state == MOY_HID_FOUND
           || h->state == MOY_HID_CONNECTING;
}

static void disconnect_link(moy_hid_t *h, moy_hid_link_t *l, const char *why) {
    if (why) {
        set_error(h, why);
    }
    if (l->conn >= 0 && leave(h, l) == 0) {
        return;
    }
    drop_link(h, l);
    if (!radio_busy(h)) {
        radio_next(h, false);
    }
}

static bool request_scan(moy_hid_t *h, bool picker) {
    if (!h->available || !h->enabled) {
        return false;
    }
    h->pending_connect = false;
    if (h->state == MOY_HID_SCANNING || h->state == MOY_HID_FOUND) {
        h->pending_scan = picker;
        if (h->ops->scan_stop(h->ops->ctx) == 0) {
            return true;
        }
        h->pending_scan = -1;
    } else if (h->state == MOY_HID_CONNECTING) {
        h->pending_scan = picker;       // the attempt's end starts it
        return true;
    }
    return start_scan(h, picker);
}

void moy_hid_started(moy_hid_t *h, bool ok, const char *why) {
    moy_input_radio(h->table, MOY_EV_BLE, ok, 0, NULL);
    if (!ok) {
        set_error(h, why);
        h->state = MOY_HID_OFF;
        h->available = false;
        return;
    }
    h->available = true;
    set_error(h, NULL);
    if (h->enabled) {
        start_scan(h, false);
    } else {
        h->state = MOY_HID_DISABLED;
    }
}

void moy_hid_stopped(moy_hid_t *h) {
    moy_input_radio(h->table, MOY_EV_BLE, false, 0, NULL);
    reset_links(h);
    h->has_cand = false;
    h->available = false;
    h->state = MOY_HID_OFF;
}

bool moy_hid_moves(const moy_hid_t *h, bool beside, bool game, bool page) {
    if (!beside || game || page || !h->available || h->has_cand || h->pending_connect
        || h->pending_scan > 0 || h->state == MOY_HID_FOUND || h->state == MOY_HID_CONNECTING
        || (h->state == MOY_HID_SCANNING && h->scan_picker)) {
        return false;
    }
    for (int i = 0; i < h->nlinks_max; i++) {
        if (h->links[i].conn >= 0) {
            return false;
        }
    }
    return true;
}

void moy_hid_tick(moy_hid_t *h) {
    uint32_t t = now(h);
    if (h->dirty) {
        h->dirty = false;
        h->ops->save(h->ops->ctx, h);
    }
    if (h->available && h->enabled && h->state == MOY_HID_IDLE
        && moy_input_ticks_diff(t, h->retry_at) >= 0) {
        start_scan(h, false);
    } else if (h->state == MOY_HID_CONNECTING
               && moy_input_ticks_diff(t, h->state_at) > MOY_HID_CONNECT_MS) {
        h->has_cand = false;
        idle_retry(h);
    }
    for (int i = 0; i < h->nlinks_max; i++) {
        moy_hid_link_t *l = &h->links[i];
        if (l->conn >= 0 && l->state != MOY_HID_READY
            && moy_input_ticks_diff(t, l->state_at) > MOY_HID_DISCOVERY_MS) {
            disconnect_link(h, l, "discovery timeout");
        }
    }
}

void moy_hid_set_enabled(moy_hid_t *h, bool on) {
    if (on == h->enabled) {
        return;
    }
    h->enabled = on;
    h->dirty = true;
    h->pending_scan = -1;
    h->pending_connect = false;
    if (!on) {
        if (h->state == MOY_HID_SCANNING || h->state == MOY_HID_FOUND) {
            h->ops->scan_stop(h->ops->ctx);
        }
        h->has_cand = false;
        disconnect_all(h);
        moy_hidin_clear(&h->in, h->table, h->src);
        for (int k = 0; k < MOY_HID_PADS; k++) {
            if (h->pad_src[k] != 0) {
                moy_hidin_clear(&h->pads[k], h->table, h->pad_src[k]);
            }
        }
        h->state = MOY_HID_DISABLED;
        return;
    }
    if (h->available) {
        h->state = MOY_HID_IDLE;
        h->retry_at = now(h);
        start_scan(h, false);
    }
}

void moy_hid_discover(moy_hid_t *h) {
    if (!h->enabled) {
        return;
    }
    request_scan(h, true);
}

bool moy_hid_pick(moy_hid_t *h, const moy_hid_addr_t *addr) {
    int at = -1;
    for (uint8_t i = 0; i < h->ndev; i++) {
        if (addr_eq(&h->devs[i].addr, addr)) {
            at = i;
        }
    }
    if (at < 0 || !pair_peer(h, addr, h->devs[at].name)) {
        return false;
    }
    if (link_to(h, addr) != NULL || (h->state == MOY_HID_CONNECTING && h->has_cand
                                      && addr_eq(&h->cand, addr))) {
        return true;                    // linked, or on its way
    }
    h->pending_scan = -1;
    h->pending_connect = true;
    h->pend_addr = *addr;
    copy_name(h->pend_name, h->devs[at].name);
    if (links_up(h) >= h->nlinks_max) {
        // Every link taken: the oldest gives way, and its end starts this one.
        moy_hid_link_t *l = &h->links[0];
        for (int i = 1; i < h->nlinks_max; i++) {
            if (moy_input_ticks_diff(h->links[i].state_at, l->state_at) < 0) {
                l = &h->links[i];
            }
        }
        if (leave(h, l) != 0) {
            drop_link(h, l);
        }
    }
    if (h->state == MOY_HID_CONNECTING) {
        return true;                    // the attempt's end starts it
    }
    if ((h->state == MOY_HID_SCANNING || h->state == MOY_HID_FOUND)
        && h->ops->scan_stop(h->ops->ctx) == 0) {
        return true;
    }
    begin_pending_connect(h);
    return true;
}

bool moy_hid_forget_peer(moy_hid_t *h, const moy_hid_addr_t *addr) {
    int at = peer_at(h, addr);
    if (at < 0) {
        return false;
    }
    memmove(&h->peers[at], &h->peers[at + 1], (h->npeers - at - 1) * sizeof(h->peers[0]));
    h->npeers--;
    h->dirty = true;
    h->ops->forget_bond(h->ops->ctx, addr);
    unlist(h, addr);
    if (h->pending_connect && addr_eq(&h->pend_addr, addr)) {
        h->pending_connect = false;
    }
    moy_hid_link_t *l = link_to(h, addr);
    if (l != NULL && leave(h, l) != 0) {
        drop_link(h, l);
    }
    if (h->npeers == 0 && !radio_busy(h) && h->enabled) {
        set_state(h, MOY_HID_CHOOSE);
    }
    return true;
}

void moy_hid_forget(moy_hid_t *h) {
    h->ops->forget_bonds(h->ops->ctx);
    h->npeers = 0;
    MOY_DRV_LOCK(&h->lock);
    h->ndev = 0;
    MOY_DRV_UNLOCK(&h->lock);
    h->dirty = true;
    h->pending_scan = -1;
    h->pending_connect = false;
    if (h->state == MOY_HID_SCANNING || h->state == MOY_HID_FOUND) {
        h->ops->scan_stop(h->ops->ctx);
    }
    h->has_cand = false;
    for (int i = 0; i < h->nlinks_max; i++) {
        if (h->links[i].conn >= 0) {
            h->ops->disconnect(h->ops->ctx, (uint16_t)h->links[i].conn);
        }
    }
    reset_links(h);
    h->state = h->enabled ? MOY_HID_CHOOSE : MOY_HID_DISABLED;
}

bool moy_hid_scan(moy_hid_t *h) {
    if (!h->available || !h->enabled) {
        return false;
    }
    return request_scan(h, false);
}

// -- the stack's events ---------------------------------------------------------

void moy_hid_on_scan_result(moy_hid_t *h, const moy_hid_addr_t *addr, int8_t rssi,
                            const uint8_t *adv, size_t n) {
    if (h->state != MOY_HID_SCANNING) {
        return;
    }
    bool hid = moy_hid_adv_has_hid(adv, n);
    bool known = false;
    for (uint8_t i = 0; i < h->ndev; i++) {
        known = known || addr_eq(&h->devs[i].addr, addr);
    }
    int peer = peer_at(h, addr);
    // A scan response often carries only the name, after the advertisement
    // that established HIDS: remember or update that same peer.
    if (!hid && !known && peer < 0) {
        return;
    }
    char name[MOY_HID_NAME];
    name[0] = 0;
    moy_hid_adv_name(adv, n, name, sizeof(name));
    int at = remember(h, addr, name, rssi);
    if (h->scan_picker || at < 0 || peer < 0 || link_to(h, addr) != NULL
        || links_up(h) >= h->nlinks_max) {
        return;
    }
    h->cand = *addr;
    h->has_cand = true;
    copy_name(h->cand_name, h->devs[at].name);
    set_state(h, MOY_HID_FOUND);
    if (h->ops->scan_stop(h->ops->ctx) != 0) {
        connect_candidate(h);
    }
}

void moy_hid_on_scan_done(moy_hid_t *h) {
    if (!h->enabled) {
        h->state = MOY_HID_DISABLED;
    } else if (h->pending_connect || h->pending_scan >= 0) {
        radio_next(h, false);
    } else if (h->scan_picker) {
        h->scan_picker = false;
        // The list stays for a pick; the paired ones without a link are
        // looked for again after the gap.
        if (want_link(h)) {
            idle_retry(h);
        } else {
            set_state(h, MOY_HID_CHOOSE);
        }
    } else if (h->state == MOY_HID_FOUND) {
        connect_candidate(h);
    } else if (h->state == MOY_HID_SCANNING) {
        idle_retry(h);
    }
}

void moy_hid_on_connect(moy_hid_t *h, uint16_t conn, const moy_hid_addr_t *addr) {
    if (!h->enabled) {
        h->ops->disconnect(h->ops->ctx, conn);
        return;
    }
    if (h->has_cand && !addr_eq(addr, &h->cand)) {
        return;
    }
    moy_hid_link_t *l = NULL;
    for (int i = 0; i < h->nlinks_max && l == NULL; i++) {
        l = h->links[i].conn < 0 ? &h->links[i] : NULL;
    }
    // Only a paired peripheral is linked: one forgotten while it connected
    // is let go.
    if (l == NULL || peer_at(h, addr) < 0) {
        h->has_cand = false;
        h->ops->disconnect(h->ops->ctx, conn);
        radio_next(h, false);
        return;
    }
    pair_peer(h, addr, h->cand_name);
    h->has_cand = false;
    h->cand_name[0] = 0;
    free_link(l);
    l->conn = conn;
    l->addr = *addr;
    remember(h, addr, h->peers[peer_at(h, addr)].name, -127);
    l->state = MOY_HID_DISCOVERING;
    l->state_at = now(h);
    // The radio is free for the next: another paired peripheral, or a pick.
    radio_next(h, true);
    // Pairing and discovery proceed together: a cheap keyboard's Just Works
    // encryption completes the encrypted CCCD writes once SMP has the keys.
    h->ops->pair(h->ops->ctx, conn);
    if (h->ops->disc_svcs(h->ops->ctx, conn) != 0) {
        disconnect_link(h, l, "service discovery failed");
    }
}

void moy_hid_on_connect_failed(moy_hid_t *h) {
    if (h->state == MOY_HID_CONNECTING) {
        h->has_cand = false;
        radio_next(h, false);
    }
}

void moy_hid_on_disconnect(moy_hid_t *h, uint16_t conn) {
    moy_hid_link_t *l = link_of(h, conn);
    if (l == NULL) {
        return;
    }
    drop_link(h, l);
    if (!h->enabled) {
        h->state = MOY_HID_DISABLED;
    } else if (!radio_busy(h)) {
        radio_next(h, false);
    }
}

void moy_hid_on_svc(moy_hid_t *h, uint16_t conn, uint16_t start, uint16_t end, uint16_t uuid) {
    moy_hid_link_t *l = link_of(h, conn);
    if (l != NULL && uuid == MOY_HID_UUID_SERVICE) {
        l->has_hid = true;
        l->hid_start = start;
        l->hid_end = end;
    }
}

void moy_hid_on_svc_done(moy_hid_t *h, uint16_t conn, int status) {
    moy_hid_link_t *l = link_of(h, conn);
    if (l == NULL) {
        return;
    }
    if (status || !l->has_hid) {
        disconnect_link(h, l, "HID service not found");
    } else if (h->ops->disc_chrs(h->ops->ctx, conn, l->hid_start, l->hid_end) != 0) {
        disconnect_link(h, l, "characteristic discovery failed");
    }
}

void moy_hid_on_chr(moy_hid_t *h, uint16_t conn, uint16_t def, uint16_t val, uint8_t props,
                    uint16_t uuid) {
    moy_hid_link_t *l = link_of(h, conn);
    if (l != NULL && l->nchrs < MOY_HID_CHRS) {
        l->chrs[l->nchrs++] = (moy_hid_chr_t){def, val, props, uuid};
    }
}

void moy_hid_on_chr_done(moy_hid_t *h, uint16_t conn, int status) {
    moy_hid_link_t *l = link_of(h, conn);
    if (l == NULL) {
        return;
    }
    if (status) {
        disconnect_link(h, l, "characteristic discovery failed");
    } else if (h->ops->disc_dscs(h->ops->ctx, conn, l->hid_start, l->hid_end) != 0) {
        disconnect_link(h, l, "descriptor discovery failed");
    }
}

void moy_hid_on_dsc(moy_hid_t *h, uint16_t conn, uint16_t handle, uint16_t uuid) {
    moy_hid_link_t *l = link_of(h, conn);
    // Find Information names every attribute in the service, declarations and
    // values too: only the two descriptors the subscriptions read are kept,
    // so a long service's last CCCDs still fit.
    if (l != NULL && l->ndscs < MOY_HID_DSCS
        && (uuid == MOY_HID_UUID_CCCD || uuid == MOY_HID_UUID_REPORT_REF)) {
        l->dscs[l->ndscs][0] = handle;
        l->dscs[l->ndscs][1] = uuid;
        l->ndscs++;
    }
}

static bool set_boot_protocol(moy_hid_t *h, moy_hid_link_t *l) {
    static const uint8_t BOOT = 0;
    // Protocol Mode is Write Without Response in HIDS.
    return l->protocol_handle
           && h->ops->write(h->ops->ctx, (uint16_t)l->conn, l->protocol_handle, &BOOT, 1,
                            false) == 0;
}

static void set_link_state(moy_hid_t *h, moy_hid_link_t *l, uint8_t s) {
    l->state = s;
    l->state_at = now(h);
}

static void start_reads(moy_hid_t *h, moy_hid_link_t *l);

static void write_next(moy_hid_t *h, moy_hid_link_t *l) {
    if (l->sub_next >= l->nsubs) {
        l->write_pending = -1;
        set_link_state(h, l, MOY_HID_READY);
        start_reads(h, l);
        return;
    }
    uint16_t cccd = l->subs[l->sub_next++];
    static const uint8_t NOTIFY[2] = {1, 0};
    l->write_pending = cccd;
    if (h->ops->write(h->ops->ctx, (uint16_t)l->conn, cccd, NOTIFY, 2, true) != 0) {
        disconnect_link(h, l, "subscribe failed");
    }
}

// Characteristic `c`'s CCCD queued for its notifications, its report kept.
static void subscribe(moy_hid_t *h, moy_hid_link_t *l, const moy_hid_chr_t *c, bool mouse,
                      bool media) {
    uint32_t next_def = (uint32_t)l->hid_end + 1;
    for (uint8_t j = 0; j < l->nchrs; j++) {
        if (l->chrs[j].def > c->def && l->chrs[j].def < next_def) {
            next_def = l->chrs[j].def;
        }
    }
    uint16_t ref = 0;
    for (uint8_t d = 0; d < l->ndscs; d++) {
        if (l->dscs[d][0] > c->val && l->dscs[d][0] < next_def
            && l->dscs[d][1] == MOY_HID_UUID_REPORT_REF) {
            ref = l->dscs[d][0];
        }
    }
    for (uint8_t d = 0; d < l->ndscs; d++) {
        if (l->dscs[d][0] > c->val && l->dscs[d][0] < next_def
            && l->dscs[d][1] == MOY_HID_UUID_CCCD) {
            l->subs[l->nsubs++] = l->dscs[d][0];
            MOY_DRV_LOCK(&h->lock);
            moy_hid_report_t *r = &l->reports[l->nreports++];
            memset(r, 0, sizeof(*r));
            r->handle = c->val;
            r->mouse = mouse;
            r->media = media;
            r->ref = c->uuid == MOY_HID_UUID_REPORT ? ref : 0;
            l->has_mouse = l->has_mouse || mouse;
            MOY_DRV_UNLOCK(&h->lock);
            return;
        }
    }
}

// -- THE MAP and A PAD (moy_hid.h) --

const char *const MOY_HID_PAD_NAMES[MOY_HID_PADS] = {"blepad", "blepad2"};

// Pad source `k`, made with its first pad (the table holds MOY_INPUT_SOURCES,
// and a console with no BLE pad spends none on it): false where it is full.
static bool pad_source(moy_hid_t *h, int k) {
    uint32_t src;
    if (h->pad_src[k] == 0
        && moy_input_source(h->table, MOY_HID_PAD_NAMES[k], 0, &src) == MOY_INPUT_OK) {
        moy_input_source_events(h->table, src, MOY_EV_FIFO, MOY_EV_DEPTH);
        h->pad_src[k] = src;
    }
    return h->pad_src[k] != 0;
}

// A mouse alone whose map gives no mouse (unread, or past moy_hidrep) is read
// through its Boot Mouse Input after all: Protocol Mode = 0, its Reports
// dropped as input, its Boot Mouse Input subscribed.
static void boot_mouse_fallback(moy_hid_t *h, moy_hid_link_t *l) {
    l->mouse_map = false;
    l->protocol = 1;
    set_boot_protocol(h, l);
    MOY_DRV_LOCK(&h->lock);
    l->nreports = 0;
    MOY_DRV_UNLOCK(&h->lock);
    l->nsubs = 0;
    for (uint8_t i = 0; i < l->nchrs && l->nsubs == 0; i++) {
        const moy_hid_chr_t *c = &l->chrs[i];
        if (c->uuid == MOY_HID_UUID_BOOT_MOUSE && (c->props & MOY_HID_PROP_NOTIFY)) {
            subscribe(h, l, c, true, false);
        }
    }
    l->nsubs_core = l->nsubs;
    l->sub_next = 0;
    l->sub_retries = 0;
    write_next(h, l);
}

// The link's map is read: the pointer is its mouse too, and a pad takes a
// free pad source.
static void map_read(moy_hid_t *h, moy_hid_link_t *l) {
    l->reading = false;
    l->map_done = true;
    if (l->map.has & MOY_HIDREP_HAS_PAD) {
        uint32_t taken = 0;
        for (int i = 0; i < h->nlinks_max; i++) {
            if (h->links[i].conn >= 0 && h->links[i].pad >= 0) {
                taken |= 1u << h->links[i].pad;
            }
        }
        for (int k = 0; k < MOY_HID_PADS && l->pad < 0; k++) {
            if (!(taken & (1u << k)) && pad_source(h, k)) {
                l->pad = (int8_t)k;
            }
        }
    }
    if (l->map.has & MOY_HIDREP_HAS_MOUSE) {
        MOY_DRV_LOCK(&h->lock);
        l->has_mouse = true;
        MOY_DRV_UNLOCK(&h->lock);
    } else if (l->mouse_map) {
        boot_mouse_fallback(h, l);
    }
}

// The link's next read out: the map, then each report's reference; false
// once none is left, and its map is read.
static bool read_next(moy_hid_t *h, moy_hid_link_t *l) {
    while (l->read_step <= l->nreports) {
        uint8_t step = l->read_step++;
        uint16_t handle = step == 0 ? l->map_handle : l->reports[step - 1].ref;
        if (handle != 0 && (step == 0 || l->map.has != 0)
            && h->ops->read(h->ops->ctx, (uint16_t)l->conn, handle) == 0) {
            l->read_pending = handle;
            return true;
        }
    }
    map_read(h, l);
    return false;
}

// One read out at a time across the links: the next link whose reads are
// due, from the one after the last read's, so two maps read in turns. With
// input off the links are on their way down, and read nothing.
static void pump_reads(moy_hid_t *h) {
    for (int i = 0; i < h->nlinks_max && h->reader < 0 && h->enabled; i++) {
        int at = (h->read_rr + i) % h->nlinks_max;
        moy_hid_link_t *l = &h->links[at];
        if (l->conn >= 0 && l->reading && !l->leaving && l->read_pending < 0
            && read_next(h, l)) {
            h->reader = (int8_t)at;
            h->read_rr = (uint8_t)((at + 1) % h->nlinks_max);
        }
    }
}

// A link's reads are due once its reports are subscribed on an encrypted link.
static void start_reads(moy_hid_t *h, moy_hid_link_t *l) {
    if (l->map_handle == 0 || l->map_done || l->reading || l->leaving || !l->encrypted
        || l->state != MOY_HID_READY || h->ops->read == NULL) {
        return;
    }
    l->read_step = 0;
    l->reading = true;
    pump_reads(h);
}

void moy_hid_on_read(moy_hid_t *h, uint16_t conn, uint16_t handle, const uint8_t *d, size_t n,
                     int status) {
    moy_hid_link_t *l = link_of(h, conn);
    if (l == NULL || (int32_t)handle != l->read_pending) {
        return;
    }
    l->read_pending = -1;
    if (h->reader == l - h->links) {
        h->reader = -1;
    }
    uint8_t step = (uint8_t)(l->read_step - 1);
    if (status != 0) {
        if (step == 0 && ++l->map_tries < 2) {
            l->read_step = 0;           // tried again once the link is encrypted
            l->reading = l->encrypted;
        }
    } else if (step == 0) {
        if (moy_hidrep_parse(d, n, &l->map) < 0) {
            l->map.has = 0;
        }
    } else if (n >= 1) {
        MOY_DRV_LOCK(&h->lock);
        l->reports[step - 1].id = d[0];
        l->reports[step - 1].has_id = true;
        MOY_DRV_UNLOCK(&h->lock);
    }
    pump_reads(h);
}

static bool link_is_pad(const moy_hid_link_t *l) {
    return l->conn >= 0 && !l->leaving && l->state == MOY_HID_READY && l->map_done
           && (l->map.has & MOY_HIDREP_HAS_PAD) != 0;
}

bool moy_hid_is_pad(const moy_hid_t *h) {
    return moy_hid_pads(h) != 0;
}

uint32_t moy_hid_pads(const moy_hid_t *h) {
    uint32_t m = 0;
    for (int i = 0; i < h->nlinks_max; i++) {
        const moy_hid_link_t *l = &h->links[i];
        if (link_is_pad(l)) {
            m |= 1u << (l->pad >= 0 ? l->pad : MOY_HID_PADS);
        }
    }
    return m;
}

void moy_hid_on_dsc_done(moy_hid_t *h, uint16_t conn, int status) {
    moy_hid_link_t *l = link_of(h, conn);
    if (l == NULL) {
        return;
    }
    if (status) {
        disconnect_link(h, l, "descriptor discovery failed");
        return;
    }
    // Prefer Boot Host whenever the keyboard exposes it: Protocol Mode = 0 and
    // its keys from the fixed boot report alone, since a Report's keyboard
    // layout is the report map's. A Boot Mouse Input is subscribed beside it,
    // and its Reports after both, read for consumer reports alone. A mouse
    // alone stays in Report protocol and is read through its map: a mouse may
    // ignore Protocol Mode and notify its Reports alone (the Orochi V2). Its
    // Boot Mouse Input is read where it has no map or no Report to read, and
    // where its map gives no mouse (boot_mouse_fallback).
    bool boot = false;
    bool mouse = false;
    bool reports = false;
    l->protocol_handle = 0;
    l->map_handle = 0;
    for (uint8_t i = 0; i < l->nchrs; i++) {
        moy_hid_chr_t *c = &l->chrs[i];
        if (c->uuid == MOY_HID_UUID_PROTOCOL) {
            l->protocol_handle = c->val;
        } else if (c->uuid == MOY_HID_UUID_REPORT_MAP) {
            l->map_handle = c->val;
        } else if (c->uuid == MOY_HID_UUID_BOOT_KBD && (c->props & MOY_HID_PROP_NOTIFY)) {
            boot = true;
        } else if (c->uuid == MOY_HID_UUID_BOOT_MOUSE && (c->props & MOY_HID_PROP_NOTIFY)) {
            mouse = true;
        } else if (c->uuid == MOY_HID_UUID_REPORT && (c->props & MOY_HID_PROP_NOTIFY)) {
            reports = true;
        }
    }
    l->mouse_map = mouse && !boot && reports && l->map_handle != 0 && h->ops->read != NULL;
    mouse = mouse && !l->mouse_map;
    uint16_t want = boot ? MOY_HID_UUID_BOOT_KBD : MOY_HID_UUID_REPORT;
    l->protocol = boot || mouse ? 1 : 2;
    if (l->protocol == 1) {
        set_boot_protocol(h, l);
        if (!boot) {
            want = 0;                   // a mouse alone: no keyboard report
        }
    }
    l->nsubs = 0;
    MOY_DRV_LOCK(&h->lock);
    l->nreports = 0;
    l->has_mouse = false;
    MOY_DRV_UNLOCK(&h->lock);
    for (uint8_t i = 0; i < l->nchrs && l->nsubs < MOY_HID_INPUTS; i++) {
        moy_hid_chr_t *c = &l->chrs[i];
        bool is_mouse = mouse && c->uuid == MOY_HID_UUID_BOOT_MOUSE;
        if ((c->uuid == want || is_mouse) && (c->props & MOY_HID_PROP_NOTIFY)) {
            subscribe(h, l, c, is_mouse, false);
        }
    }
    l->nsubs_core = l->nsubs;
    // Beside a boot keyboard, its Report characteristics for media keys.
    for (uint8_t i = 0; boot && i < l->nchrs && l->nsubs < MOY_HID_INPUTS; i++) {
        moy_hid_chr_t *c = &l->chrs[i];
        if (c->uuid == MOY_HID_UUID_REPORT && (c->props & MOY_HID_PROP_NOTIFY)) {
            subscribe(h, l, c, false, true);
        }
    }
    l->sub_next = 0;
    l->write_pending = -1;
    l->sub_retries = 0;
    if (l->nsubs_core == 0) {
        disconnect_link(h, l, "no keyboard input report CCCD");
        return;
    }
    write_next(h, l);
}

static void retry_subscriptions(moy_hid_t *h, moy_hid_link_t *l) {
    if (l->nsubs == 0) {
        return;
    }
    if (l->protocol == 1) {
        set_boot_protocol(h, l);        // the first may have preceded encryption
    }
    l->sub_next = 0;
    l->write_pending = -1;
    write_next(h, l);
}

void moy_hid_on_write_done(moy_hid_t *h, uint16_t conn, uint16_t handle, int status) {
    moy_hid_link_t *l = link_of(h, conn);
    if (l == NULL || (int32_t)handle != l->write_pending) {
        return;
    }
    l->write_pending = -1;
    // A media report's subscription refused leaves the keyboard as it was.
    if (status == 0 || l->sub_next > l->nsubs_core) {
        write_next(h, l);
        return;
    }
    // A security-gated CCCD commonly rejects the first write while SMP is still
    // establishing encryption: keep the link and retry the whole set once the
    // link is encrypted. A second failure is a real incompatibility.
    if (l->sub_retries < 1) {
        l->sub_retries++;
        set_link_state(h, l, MOY_HID_SUBSCRIBE_RETRY);
        if (l->encrypted) {
            retry_subscriptions(h, l);
        }
    } else {
        disconnect_link(h, l, "keyboard notification subscribe failed");
    }
}

void moy_hid_on_notify(moy_hid_t *h, uint16_t conn, uint16_t handle, const uint8_t *r, size_t n) {
    // A report is input only on an encrypted link: a device that takes a
    // paired peripheral's address has no bond to encrypt it with. With input
    // off, a link waiting on its disconnect types nothing.
    moy_hid_link_t *l = link_of(h, conn);
    if (l == NULL || !l->encrypted || !h->enabled) {
        return;
    }
    MOY_DRV_LOCK(&h->lock);
    int kind = -1;                      // 0 keys, 1 media, 2 mouse
    int mapped = -1;                    // the report ID a map decode puts first; 256 none
    uint8_t at = 0;
    for (uint8_t i = 0; i < l->nreports; i++) {
        const moy_hid_report_t *rp = &l->reports[i];
        if (rp->handle == handle) {
            kind = rp->mouse ? 2 : rp->media ? 1 : 0;
            at = i;
            bool report = rp->media || (l->protocol == 2 && !rp->mouse);
            if (report && l->map_done && l->map.has != 0 && (rp->has_id || !l->map.ids)) {
                mapped = l->map.ids ? rp->id : 256;
            }
        }
    }
    if (kind >= 0) {
        h->notify_count++;
    }
    bool map_only = l->mouse_map;
    MOY_DRV_UNLOCK(&h->lock);
    uint16_t tag = tag_of(h, l, at);
    if (mapped >= 0) {
        uint8_t buf[1 + MOY_HID_REPORT_MAX];
        size_t k = 0;
        if (mapped < 256) {
            buf[k++] = (uint8_t)mapped;
        }
        n = n < MOY_HID_REPORT_MAX ? n : MOY_HID_REPORT_MAX;
        memcpy(buf + k, r, n);
        moy_hidrep_in_t in;
        if (moy_hidrep_decode(&l->map, buf, k + n, &in)) {
            // a pad's buttons into its own source (A PAD), the rest into "ble"
            if ((in.has & MOY_HIDREP_HAS_PAD) && l->pad >= 0) {
                moy_hidin_pad(&h->pads[l->pad], tag, &in, MOY_HIDPAD_ANDROID);
                in.has &= (uint8_t)~MOY_HIDREP_HAS_PAD;
            }
            moy_hidin_apply(&h->in, tag, &in, MOY_HIDPAD_ANDROID);
        }
        return;
    }
    if (map_only) {
        return;                         // a mouse's report is never a boot keyboard's
    }
    uint8_t mods, keys[6], nkeys;
    uint16_t cu;
    if (kind == 2) {
        if (n >= 3) {
            moy_hidin_mouse(&h->in, r[0], (int8_t)r[1], (int8_t)r[2], n >= 4 ? (int8_t)r[3] : 0, 0);
        }
    } else if (kind == 0 && moy_hid_decode(r, n, &mods, keys, &nkeys)) {
        moy_hidin_keys(&h->in, tag, mods, keys, nkeys);
    } else if (kind >= 0 && moy_hid_consumer(r, n, &cu)) {
        moy_hidin_consumer(&h->in, tag, cu);
    }
}

void moy_hid_on_conn_update(moy_hid_t *h, uint16_t conn, uint16_t interval, int status) {
    moy_hid_link_t *l = link_of(h, conn);
    if (l != NULL && status == 0) {
        l->interval = interval;
    }
}

void moy_hid_on_enc_change(moy_hid_t *h, uint16_t conn, bool encrypted, bool bonded) {
    moy_hid_link_t *l = link_of(h, conn);
    if (l == NULL) {
        return;
    }
    l->encrypted = encrypted;
    if (!encrypted) {
        disconnect_link(h, l, "pairing failed: forget it, pick it again");
        return;
    }
    if (bonded) {
        h->dirty = true;
    }
    if (l->state == MOY_HID_SUBSCRIBE_RETRY) {
        retry_subscriptions(h, l);
    }
    start_reads(h, l);
}

// -- the frame -------------------------------------------------------------------

static void set_slot(moy_hid_t *h, uint32_t src, uint8_t want) {
    uint8_t now_p;
    if (moy_input_source_player(h->table, src, &now_p) == MOY_INPUT_OK && now_p != want) {
        moy_input_set_player(h->table, src, want);
    }
}

// The player slot this source and the pads' drive, each held only while a
// link is ready on it: a cart must not field a character nobody can move.
// Nobody asking leaves the sources' slots alone.
static void sync_player(moy_hid_t *h) {
    if (h->want_player < 0) {
        return;
    }
    set_slot(h, h->src, any_ready(h) ? (uint8_t)h->want_player : 0);
    uint32_t pads = moy_hid_pads(h);
    for (int k = 0; k < MOY_HID_PADS; k++) {
        if (h->pad_src[k] != 0) {
            set_slot(h, h->pad_src[k], pads & (1u << k) ? (uint8_t)h->want_player : 0);
        }
    }
}

bool moy_hid_pointer(moy_hid_t *h, moy_input_ptr_t *p, uint32_t now) {
    bool has = false;
    for (int i = 0; i < h->nlinks_max; i++) {
        const moy_hid_link_t *l = &h->links[i];
        has = has || (l->conn >= 0 && l->state == MOY_HID_READY && l->has_mouse);
    }
    moy_hidin_pointer(&h->in, has, h->table, h->src, p, now);
    return has;
}

void moy_hid_set_player(moy_hid_t *h, int8_t slot) {
    h->want_player = slot;
    sync_player(h);
}

void moy_hid_frame(moy_hid_t *h) {
    sync_player(h);
    moy_hidin_frame(&h->in, h->table, h->src);
    for (int k = 0; k < MOY_HID_PADS; k++) {
        if (h->pad_src[k] != 0) {
            moy_hidin_frame(&h->pads[k], h->table, h->pad_src[k]);
        }
    }
}

// -- the input a HID device holds (moy_hidin_t) ---------------------------------------

void moy_hidin_init(moy_hidin_t *s) {
    memset(s, 0, sizeof(*s));
    MOY_DRV_LOCK_INIT(&s->lock);
}

// `tag`'s slot, taken if it has none (NULL: every slot is taken). Under the lock.
static moy_hidin_slot_t *slot_of(moy_hidin_t *s, uint16_t tag, bool take) {
    moy_hidin_slot_t *free_ = NULL;
    for (int i = 0; i < MOY_HIDIN_SLOTS; i++) {
        if (s->slot[i].tag == tag) {
            return &s->slot[i];
        }
        if (free_ == NULL && s->slot[i].tag == 0) {
            free_ = &s->slot[i];
        }
    }
    if (!take || free_ == NULL || tag == 0) {
        return NULL;
    }
    memset(free_, 0, sizeof(*free_));
    free_->tag = tag;
    return free_;
}

// A consumer usage that went down or up, under the lock, for the next frame
// to post; a change past MOY_HID_MEDIA_Q in one frame is dropped.
static void media_change(moy_hidin_t *s, uint16_t usage, bool down) {
    if (s->npend_media < MOY_HID_MEDIA_Q) {
        s->pend_down = (uint8_t)((s->pend_down & ~(1u << s->npend_media))
                                 | ((down ? 1u : 0u) << s->npend_media));
        s->pend_media[s->npend_media++] = usage;
    }
}

void moy_hidin_keys(moy_hidin_t *s, uint16_t tag, uint8_t mods, const uint8_t *keys, uint8_t n) {
    n = n < MOY_HIDREP_KEYS ? n : MOY_HIDREP_KEYS;
    MOY_DRV_LOCK(&s->lock);
    moy_hidin_slot_t *rep = slot_of(s, tag, true);
    if (rep != NULL) {
        for (uint8_t i = 0; i < n; i++) {
            bool held = false;
            for (uint8_t j = 0; j < rep->nkeys; j++) {
                held = held || rep->keys[j] == keys[i];
            }
            if (!held) {
                // A make that may break before the next frame: kept for one.
                s->pend_usage[keys[i] >> 3] |= (uint8_t)(1u << (keys[i] & 7));
                s->pend_mods |= mods;
                if ((mods | rep->mods) & MOD_GUI) {
                    s->gui_chord = true;        // Super leads a chord
                }
                if (keys[i] == 0x39) {          // Caps Lock's make
                    s->caps = !s->caps;
                }
            }
        }
        if (mods & MOD_GUI) {
            s->gui_seen = true;
        }
        rep->mods = mods;
        memcpy(rep->keys, keys, n);
        rep->nkeys = n;
    }
    MOY_DRV_UNLOCK(&s->lock);
}

void moy_hidin_consumer(moy_hidin_t *s, uint16_t tag, uint16_t usage) {
    MOY_DRV_LOCK(&s->lock);
    moy_hidin_slot_t *rep = slot_of(s, tag, true);
    if (rep != NULL && usage != rep->usage) {
        if (rep->usage != 0) {
            media_change(s, rep->usage, false);
        }
        if (usage != 0) {
            media_change(s, usage, true);
        }
        rep->usage = usage;
    }
    MOY_DRV_UNLOCK(&s->lock);
}

static void (*s_moved)(void);     // moy_input_watch_motion's

void moy_hidin_mouse(moy_hidin_t *s, uint8_t buttons, int32_t dx, int32_t dy, int32_t wheel,
                     int32_t pan) {
    MOY_DRV_LOCK(&s->lock);
    s->mbuttons = buttons;
    s->mdx += dx;
    s->mdy += dy;
    s->mwheel += wheel;
    s->mpan += pan;
    MOY_DRV_UNLOCK(&s->lock);
    void (*moved)(void) = __atomic_load_n(&s_moved, __ATOMIC_ACQUIRE);
    if ((dx || dy) && moved != NULL) {
        moved();
    }
}

void moy_hidin_ahead(moy_hidin_t *const *in, int n, const moy_input_ptr_t *p, int32_t *x,
                     int32_t *y, bool *shown) {
    int32_t dx = 0, dy = 0;
    for (int i = 0; i < n; i++) {
        if (in[i] != NULL) {
            MOY_DRV_LOCK(&in[i]->lock);
            dx += in[i]->mdx;
            dy += in[i]->mdy;
            MOY_DRV_UNLOCK(&in[i]->lock);
        }
    }
    int32_t ax = p->x + dx, ay = p->y + dy;
    *x = ax < 0 ? 0 : (ax > p->w - 1 ? p->w - 1 : ax);
    *y = ay < 0 ? 0 : (ay > p->h - 1 ? p->h - 1 : ay);
    *shown = (p->visible && p->touched) || dx != 0 || dy != 0;
}

void moy_input_watch_motion(void (*moved)(void)) {
    __atomic_store_n(&s_moved, moved, __ATOMIC_RELEASE);
}

// -- THE PAD (moy_hid.h) --

enum { P_A = 1, P_B, P_X, P_Y, P_SEL, P_START, P_HOME, P_L, P_R };
static const uint32_t P_BITS[P_R + 1] = {0, B_A, B_B, B_X, B_Y, B_SELECT, B_START, B_HOME, B_L, B_R};
#define P_BUTTONS 15

// Each layout's HID buttons 1..15, what each is.
static const uint8_t LAYOUT[3][P_BUTTONS] = {
    [MOY_HIDPAD_ANDROID] = {P_A, P_B, 0, P_X, P_Y, 0, P_L, P_R, 0, 0, P_SEL, P_START, P_HOME},
    [MOY_HIDPAD_NINTENDO] = {P_B, P_A, 0, P_Y, P_X, 0, P_L, P_R, 0, 0, P_SEL, P_START, P_HOME},
    [MOY_HIDPAD_SONY] = {P_X, P_A, P_B, P_Y, P_L, P_R, 0, 0, P_SEL, P_START, 0, 0, P_HOME},
};

uint8_t moy_hidpad_layout(uint16_t vid, uint16_t pid) {
    if (vid == 0x054C) {
        return MOY_HIDPAD_SONY;
    }
    if (vid == 0x2DC8 && pid == 0x9020) {
        return MOY_HIDPAD_NINTENDO;
    }
    return MOY_HIDPAD_ANDROID;
}

uint32_t moy_hidpad_held(const moy_hidrep_in_t *in, uint8_t layout) {
    const uint8_t *map = LAYOUT[layout < 3 ? layout : 0];
    uint32_t held = 0;
    for (int i = 0; i < P_BUTTONS; i++) {
        if ((in->pad & (1u << i)) && map[i] != 0) {
            held |= P_BITS[map[i]];
        }
    }
    uint8_t h = in->hat;                // 0 up, clockwise
    if (h < MOY_HIDREP_HAT_NONE) {
        held |= (h == 7 || h <= 1 ? B_UP : 0) | (h >= 1 && h <= 3 ? B_RIGHT : 0)
                | (h >= 3 && h <= 5 ? B_DOWN : 0) | (h >= 5 && h <= 7 ? B_LEFT : 0);
    }
    held |= (in->axis[0] <= -64 ? B_LEFT : 0) | (in->axis[0] >= 64 ? B_RIGHT : 0)
            | (in->axis[1] <= -64 ? B_UP : 0) | (in->axis[1] >= 64 ? B_DOWN : 0);
    return held;
}

void moy_hidin_pad(moy_hidin_t *s, uint16_t tag, const moy_hidrep_in_t *in, uint8_t layout) {
    uint32_t held = moy_hidpad_held(in, layout);
    MOY_DRV_LOCK(&s->lock);
    moy_hidin_slot_t *rep = slot_of(s, tag, true);
    if (rep != NULL) {
        s->pend_pad |= held & ~rep->pad;    // a press that may end before the next frame
        rep->pad = held;
    }
    MOY_DRV_UNLOCK(&s->lock);
}

void moy_hidin_apply(moy_hidin_t *s, uint16_t tag, const moy_hidrep_in_t *in, uint8_t layout) {
    if (in->has & MOY_HIDREP_HAS_PAD) {
        moy_hidin_pad(s, tag, in, layout);
    }
    if (in->has & MOY_HIDREP_HAS_KEYS) {
        moy_hidin_keys(s, tag, in->mods, in->keys, in->nkeys);
    }
    if (in->has & MOY_HIDREP_HAS_CONSUMER) {
        moy_hidin_consumer(s, tag, in->usage);
    }
    if (in->has & MOY_HIDREP_HAS_MOUSE) {
        moy_hidin_mouse(s, in->buttons, in->dx, in->dy, in->wheel, in->pan);
    }
}

void moy_hidin_drop(moy_hidin_t *s, uint16_t tag) {
    MOY_DRV_LOCK(&s->lock);
    moy_hidin_slot_t *rep = slot_of(s, tag, false);
    if (rep != NULL) {
        if (rep->usage != 0) {
            media_change(s, rep->usage, false);
        }
        memset(rep, 0, sizeof(*rep));
        s->mbuttons = 0;                // a pointer's buttons go up with it
    }
    MOY_DRV_UNLOCK(&s->lock);
}

void moy_hidin_clear(moy_hidin_t *s, moy_input_t *table, uint32_t src) {
    MOY_DRV_LOCK(&s->lock);
    memset(s->slot, 0, sizeof(s->slot));
    memset(s->pend_usage, 0, sizeof(s->pend_usage));
    s->pend_mods = 0;
    s->npend_media = 0;
    s->pend_down = 0;
    s->level_idle = false;
    s->mdx = s->mdy = s->mwheel = s->mpan = 0;
    s->mbuttons = 0;
    s->pend_pad = 0;
    MOY_DRV_UNLOCK(&s->lock);
    moy_input_release(table, src);
    moy_input_set_key(table, src, 0);
    moy_input_set_typing(table, src, 0);
}

void moy_hidin_take_mouse(moy_hidin_t *s, int32_t *dx, int32_t *dy, int32_t *wheel,
                          int32_t *pan, uint8_t *buttons) {
    MOY_DRV_LOCK(&s->lock);
    *dx = s->mdx;
    *dy = s->mdy;
    *wheel = s->mwheel;
    *pan = s->mpan;
    *buttons = s->mbuttons;
    s->mdx = s->mdy = s->mwheel = s->mpan = 0;
    MOY_DRV_UNLOCK(&s->lock);
}

void moy_hidin_pointer(moy_hidin_t *s, bool has, moy_input_t *table, uint32_t src,
                       moy_input_ptr_t *p, uint32_t now) {
    int32_t dx, dy, wheel, pan;
    uint8_t b;
    moy_hidin_take_mouse(s, &dx, &dy, &wheel, &pan, &b);
    if (!has) {
        if (s->ptr_held) {
            // the mouse gone with its button down: its press lets go where it
            // stood, or the source's pointer reads down from then on
            if (s->ptr_held & MOY_INPUT_PB_PRIMARY) {
                moy_input_point_up(table, src);
            }
            moy_input_set_pointer_buttons(table, src, 0);
            s->ptr_held = 0;
        }
        return;
    }
    bool left = (b & 1) != 0;
    uint8_t held = (uint8_t)((left ? MOY_INPUT_PB_PRIMARY : 0)
                             | ((b & 2) ? MOY_INPUT_PB_SECONDARY : 0)
                             | ((b & 4) ? MOY_INPUT_PB_MIDDLE : 0));
    if (dx || dy || wheel || pan || held != s->ptr_held) {
        moy_input_ptr_move(p, dx, dy, now);     // a notch or a button wakes it as a move does
    }
    p->hovers = true;
    moy_input_point(table, src, p->x, p->y, left, left && !(s->ptr_held & MOY_INPUT_PB_PRIMARY),
                    true);
    if (held != s->ptr_held) {
        moy_input_set_pointer_buttons(table, src, held);
    }
    s->ptr_held = held;
    if (wheel || pan) {
        moy_input_scroll(table, src, pan, -wheel);
    }
}

static void post_media(moy_input_t *table, uint32_t src, const uint16_t *usage, uint8_t n,
                       uint8_t down) {
    for (uint8_t i = 0; i < n; i++) {
        moy_input_post(table, src, MOY_EV_MEDIA, usage[i], 0, (down >> i) & 1u);
    }
}

void moy_hidin_frame(moy_hidin_t *s, moy_input_t *table, uint32_t src) {
    uint8_t usage[32];
    uint8_t mods = 0;
    bool any = false;
    MOY_DRV_LOCK(&s->lock);
    bool pending = s->pend_mods != 0 || s->gui_seen || s->pend_pad != 0;
    for (int i = 0; i < 32 && !pending; i++) {
        pending = s->pend_usage[i] != 0;
    }
    bool held = false;
    for (int i = 0; i < MOY_HIDIN_SLOTS && !held; i++) {
        held = s->slot[i].nkeys || s->slot[i].mods || s->slot[i].pad;
    }
    uint16_t media[MOY_HID_MEDIA_Q];
    uint8_t nmedia = s->npend_media, mdown = s->pend_down;
    memcpy(media, s->pend_media, nmedia * sizeof(media[0]));
    s->npend_media = 0;
    if (s->level_idle && !pending && !held) {
        MOY_DRV_UNLOCK(&s->lock);
        post_media(table, src, media, nmedia, mdown);
        return;
    }
    memcpy(usage, s->pend_usage, sizeof(usage));
    mods = s->pend_mods;
    uint8_t level = 0;
    for (int i = 0; i < MOY_HIDIN_SLOTS; i++) {
        mods |= s->slot[i].mods;
        level |= s->slot[i].mods;
        for (uint8_t j = 0; j < s->slot[i].nkeys; j++) {
            uint8_t u = s->slot[i].keys[j];
            usage[u >> 3] |= (uint8_t)(1u << (u & 7));
        }
    }
    memset(s->pend_usage, 0, sizeof(s->pend_usage));
    s->pend_mods = 0;
    uint32_t pad = s->pend_pad;
    for (int i = 0; i < MOY_HIDIN_SLOTS; i++) {
        pad |= s->slot[i].pad;
    }
    s->pend_pad = 0;
    bool caps = s->caps;
    // Super's tap: released with no other key gone down while it was held.
    bool tap = false;
    if ((s->gui_seen || (level & MOD_GUI)) && !(level & MOD_GUI)) {
        tap = !s->gui_chord;
        s->gui_chord = false;
    }
    s->gui_seen = (level & MOD_GUI) != 0;
    MOY_DRV_UNLOCK(&s->lock);
    post_media(table, src, media, nmedia, mdown);

    bool text = moy_input_text_mode(table);
    bool cart = moy_input_cart_keys(table);
    uint32_t buttons = pad;
    int32_t key = 0;
    any = pad != 0;
    // A key that typed is no button until it is let go: Esc held as text mode ends
    // would else be a second Esc, to what it uncovered.
    for (int i = 0; i < 32; i++) {
        s->typed[i] = text ? usage[i] : s->typed[i] & usage[i];
    }
    // Ascending usage: the first one that types a byte is the held key, like
    // the T-Deck's raw matrix -- editors edge-detect it, carts read its level.
    for (int u = 0; u < 256; u++) {
        if (!(usage[u >> 3] & (1u << (u & 7)))) {
            continue;
        }
        any = true;
        if (!(u >= 0x4F && u <= 0x52 && (mods & CHORD_BITS))) {
            buttons |= direct_button((uint8_t)u);   // a chord's arrow is its key event alone
        }
        int32_t k = moy_hid_event((uint8_t)u, mods, caps);
        if (!text && !(s->typed[u >> 3] & (1u << (u & 7)))) {
            buttons |= moy_hid_buttons_for_key(moy_input_typed(k), cart);
        }
        if (key == 0) {
            key = k;
        }
    }
    if (tap) {
        buttons |= B_START;             // Super: the system menu, or the pause menu
    }
    moy_input_set_mods(table, src, mods_of(level));
    moy_input_set_mask(table, src, buttons & ((1u << moy_input_nbuttons(table)) - 1u));
    moy_input_set_key(table, src, key);
    moy_input_set_typing(table, src, key);  // the held key repeats as typing
    s->level_idle = !any && !mods && !tap;
}

size_t moy_hid_sizeof(void) {
    return sizeof(moy_hid_t);
}

// -- reads for the bindings --

static const moy_hid_link_t *first_ready(const moy_hid_t *h) {
    for (int i = 0; i < h->nlinks_max; i++) {
        if (h->links[i].conn >= 0 && h->links[i].state == MOY_HID_READY) {
            return &h->links[i];
        }
    }
    return NULL;
}

uint8_t moy_hid_state(const moy_hid_t *h) {
    if (h->state == MOY_HID_OFF || h->state == MOY_HID_DISABLED
        || (h->state == MOY_HID_SCANNING && h->scan_picker)) {
        return h->state;
    }
    for (int i = 0; i < h->nlinks_max; i++) {
        if (h->links[i].conn >= 0 && h->links[i].state != MOY_HID_READY) {
            return h->links[i].state;
        }
    }
    if (h->state == MOY_HID_FOUND || h->state == MOY_HID_CONNECTING) {
        return h->state;
    }
    return first_ready(h) != NULL ? MOY_HID_READY : h->state;
}

const char *moy_hid_text(const moy_hid_t *h, int which) {
    if (which != 0) {
        return h->error;
    }
    const moy_hid_link_t *l = first_ready(h);
    int at = l != NULL ? peer_at(h, &l->addr) : -1;
    return at >= 0 ? h->peers[at].name : h->npeers ? h->peers[0].name : "";
}

int32_t moy_hid_int(const moy_hid_t *h, int which) {
    const moy_hid_link_t *l = first_ready(h);
    for (int i = 0; l == NULL && i < h->nlinks_max; i++) {
        l = h->links[i].conn >= 0 ? &h->links[i] : NULL;
    }
    switch (which) {
        case 0: return h->enabled;
        case 1: return l != NULL ? l->protocol : 0;
        case 2: {
            for (int i = 0; i < h->nlinks_max; i++) {
                if (h->links[i].conn >= 0) {
                    return h->links[i].conn;
                }
            }
            return -1;
        }
        case 3: return (int32_t)h->notify_count;
        case 4: return h->ndev;
        case 5: return h->available;
        case 6: return h->in.caps;
        case 7: return l != NULL ? l->interval : 0;
        case 8: return links_up(h);
        case 9: return h->nlinks_max;
        case 10: return h->npeers;
        case 11: return h->npeers_max;
        default: return -1;
    }
}

bool moy_hid_dev(const moy_hid_t *h, uint8_t i, moy_hid_addr_t *addr, char *name, int8_t *rssi) {
    if (i >= h->ndev) {
        return false;
    }
    *addr = h->devs[i].addr;
    memcpy(name, h->devs[i].name, MOY_HID_NAME);
    *rssi = h->devs[i].rssi;
    return true;
}

bool moy_hid_pref(const moy_hid_t *h, moy_hid_addr_t *addr) {
    if (h->npeers) {
        *addr = h->peers[0].addr;
    }
    return h->npeers > 0;
}

bool moy_hid_peer(const moy_hid_t *h, uint8_t i, moy_hid_addr_t *addr, char *name, uint8_t *link) {
    if (i >= h->npeers) {
        return false;
    }
    *addr = h->peers[i].addr;
    memcpy(name, h->peers[i].name, MOY_HID_NAME);
    *link = MOY_HID_OFF;
    for (int k = 0; k < h->nlinks_max; k++) {
        if (h->links[k].conn >= 0 && addr_eq(&h->links[k].addr, addr)) {
            *link = h->links[k].state;
        }
    }
    if (*link == MOY_HID_OFF && h->state == MOY_HID_CONNECTING && h->has_cand
        && addr_eq(&h->cand, addr)) {
        *link = MOY_HID_CONNECTING;
    }
    return true;
}

void moy_hid_budget(moy_hid_t *h, uint8_t links, uint8_t peers) {
    h->nlinks_max = links < 1 ? 1 : links > MOY_HID_LINKS ? MOY_HID_LINKS : links;
    h->npeers_max = peers < 1 ? 1 : peers > MOY_HID_PEERS ? MOY_HID_PEERS : peers;
}

void moy_hid_load(moy_hid_t *h, bool enabled, const moy_hid_peer_t *peers, uint8_t n) {
    h->enabled = enabled;
    h->npeers = 0;
    h->ndev = 0;
    for (uint8_t i = 0; i < n && h->npeers < h->npeers_max; i++) {
        if (peer_at(h, &peers[i].addr) < 0) {
            h->peers[h->npeers] = peers[i];
            copy_name(h->peers[h->npeers].name, peers[i].name);
            remember(h, &peers[i].addr, h->peers[h->npeers].name, -127);
            h->npeers++;
        }
    }
}
