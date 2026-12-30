// moy_live_svc: the live socket's apps' messages, the board's half
// (moy_live.h; moy_live.c's header is the wire, its channel 'm').
//
// An app's window runs in the page and its service on the board (#256): the
// two exchange the `send`/`on` messages they exchange on one device. Each
// end keeps a STAND-IN for the other end's processes of each app the board
// serves: a process of that app whose queue is opened MOY_EVQ_ANY
// (native/moy_kernel/moy_evq.h), so every message sent to the app on its
// end reaches it whatever the name, and what it takes crosses the socket,
// where the other end's stand-in sends it again to the app's processes
// there. The rule is each end's, as on one device: the stand-in runs the
// app, so its own processes are its senders, and a process of another app
// reaches it only by the app's `receives`. The page's half is
// moy_svc_web.c.
//
// Which apps the board serves is its service host's word
// (moy_live_svc_serve): the page is told at the socket's start and at each
// change ('H', which also says the RAM the board gives its services:
// moycore_svc.h's THE BUDGET, and the board's report of its RAM,
// moy_live_svc_report), the board's stand-ins are made then, and its
// services are told the page came and went (the OS message "page", [up]). A
// message no frame holds (past OUT_CAP) is dropped and counted. The served
// apps' prefs rows cross too ('P', moy_svc_prefs.c), each pass ahead of the
// messages, where the image runs the services.

#include "moy_cold.h"
#include "moy_link.h"            // the board's MOY_NET_LIVE and MOY_NET_LINK
#include "moy_live.h"

#if defined(MOY_NET_LIVE) && MOY_NET_LIVE && defined(MOY_NET_LINK) && MOY_NET_LINK

#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "moy_evq.h"
#include "moy_kmem.h"
#include "moy_log.h"
#include "moy_net.h"

#define APPS 4                  // apps whose services this board serves to a page

typedef struct {
    char app[APPS][MOY_EVQ_APP];        // the apps served, "" a free row
    uint32_t gen;                       // counts their changes (moy_live_svc_serve)
    uint32_t said;                      // ...the generation the page was told
    uint32_t pid[APPS];                 // each served app's stand-in this session, 0 none
    char has[APPS][MOY_EVQ_APP];        // ...the app it stands in for
    int live;                           // a session is served
    int told;                           // ...and its services told "page" [1]
    uint32_t up, down, dropped;         // every session's
    char report[MOY_LIVE_REPORT + 1];   // the board's word on its RAM, "" none
} svc_t;

// Where the board has PSRAM the state is a block of it, made at the first app
// served, report or session, on the VM's task or the bridge's; until then
// nothing is served. A board without keeps it static, clear of its heap.
#ifdef MOY_HAS_PSRAM
static svc_t *s_svc;
#define S (*s_svc)
#define HERE() (__atomic_load_n(&s_svc, __ATOMIC_ACQUIRE) != NULL)
static bool made(void) {
    if (HERE()) {
        return true;
    }
    svc_t *p = moy_kalloc(sizeof *p, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK | MOY_KMEM_ZERO);
    svc_t *was = NULL;
    if (p != NULL && !__atomic_compare_exchange_n(&s_svc, &was, p, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
        moy_kfree(p);                   // the other task made it
    }
    return HERE();
}
#else
static svc_t S;
#define HERE() true
#define made() true
#endif

void moy_live_svc_report(const char *text, size_t n) {
    if (!made() || n > MOY_LIVE_REPORT || memchr(text, ';', n) != NULL
        || (strlen(S.report) == n && memcmp(S.report, text, n) == 0)) {
        return;
    }
    memcpy(S.report, text, n);
    S.report[n] = 0;
    __atomic_add_fetch(&S.gen, 1, __ATOMIC_RELEASE);
}

const char *moy_live_svc_said(void) {
    return HERE() ? S.report : "";
}

void moy_live_svc_serve(const char *app, int on) {
    if (!(on ? made() : HERE())) {
        return;
    }
    int free_at = -1;
    for (int i = 0; i < APPS; i++) {
        if (strcmp(S.app[i], app) == 0) {
            if (!on) {
                S.app[i][0] = 0;
                __atomic_add_fetch(&S.gen, 1, __ATOMIC_RELEASE);
            }
            return;
        }
        free_at = free_at < 0 && !S.app[i][0] ? i : free_at;
    }
    if (on && free_at >= 0 && strlen(app) < MOY_EVQ_APP) {
        strcpy(S.app[free_at], app);
        __atomic_add_fetch(&S.gen, 1, __ATOMIC_RELEASE);
    }
}

int moy_live_svc_serves(const char *app, size_t n) {
    for (int i = 0; HERE() && i < APPS; i++) {
        if (strlen(S.app[i]) == n && n > 0 && memcmp(S.app[i], app, n) == 0) {
            return 1;
        }
    }
    return 0;
}

// Where the image runs the apps' services (it takes moycore: both Zeros its
// services part), 'H' names their budget and the served apps' prefs rows
// cross; a board that runs none carries none of it.
// The budget is moycore_svc.h's THE BUDGET.
#if defined(__has_include) && __has_include("moycore_svc.h")
#define SERVICES 1
uint32_t moycore_svc_budget(uint32_t *held);

// The apps the page's stand-ins stand for this session, for the prefs rows.
static int served_now(const char *apps[APPS]) {
    int n = 0;
    for (int i = 0; i < APPS; i++) {
        if (S.pid[i] != 0) {
            apps[n++] = S.has[i];
        }
    }
    return n;
}

static int say_prefs(void *ctx, uint8_t *p, size_t n) {
    (void)ctx;
    (void)p;                            // written in place: moy_live_out's buffer
    return moy_live_say(n);
}
#else
#define SERVICES 0
#endif

static void say_page(int up) {
    moy_evq_route("page", up ? "[1]" : "[0]", 3);
}

static void drop_standin(int i) {
    if (S.pid[i] != 0) {
        moy_evq_close(S.pid[i]);
        S.pid[i] = 0;
        S.has[i][0] = 0;
    }
}

// The stand-ins made and ended to match the apps served, and the page told
// them ('H': the budget's head, the report and ';', and each app's name, ','
// between): 0, -1 when the socket failed.
static int reconcile(void) {
    uint32_t g = __atomic_load_n(&S.gen, __ATOMIC_ACQUIRE);
    if (g == S.said) {
        return 0;
    }
    S.said = g;
    size_t cap;
    uint8_t *o = moy_live_out(&cap);
    o[0] = 'm';
    o[1] = 'H';
#if SERVICES
    uint32_t held = 0, budget = moycore_svc_budget(&held);
    size_t n = 2 + (size_t)(budget ? snprintf((char *)o + 2, 24, "%u,%u;", (unsigned)(budget >> 10),
                                              (unsigned)((budget - held) >> 10))
                                   : snprintf((char *)o + 2, 24, "-;"));
#else
    size_t n = 4;
    o[2] = '-';
    o[3] = ';';
#endif
    char report[MOY_LIVE_REPORT + 1];
    memcpy(report, S.report, sizeof report);
    report[MOY_LIVE_REPORT] = 0;
    n += (size_t)snprintf((char *)o + n, cap - n, "%s;", report);
    size_t head = n;
    for (int i = 0; i < APPS; i++) {
        char app[MOY_EVQ_APP];
        memcpy(app, S.app[i], sizeof app);
        app[MOY_EVQ_APP - 1] = 0;
        if (S.pid[i] != 0 && strcmp(S.has[i], app) != 0) {
            drop_standin(i);
        }
        if (!app[0]) {
            continue;
        }
        if (S.pid[i] == 0) {
            uint32_t pid = moy_log_spawn("page");
            if (moy_evq_open(pid, app, NULL, MOY_EVQ_ANY) == MOY_EVQ_OK) {
                S.pid[i] = pid;
                strcpy(S.has[i], app);
            }
        }
        size_t an = strlen(app);
        if (n + an + 1 < cap) {
            if (n > head) {
                o[n++] = ',';
            }
            memcpy(o + n, app, an);
            n += an;
        }
    }
    return moy_live_say(n);
}

void moy_live_svc_start(void) {
    if (!made()) {
        return;
    }
    S.said = __atomic_load_n(&S.gen, __ATOMIC_ACQUIRE) - 1;    // tell the page
    S.live = 1;
    S.told = 0;
#if SERVICES
    moy_svc_prefs_start(1);
#endif
}

void moy_live_svc_end(void) {
    if (!HERE() || !S.live) {
        return;
    }
    S.live = 0;
    for (int i = 0; i < APPS; i++) {
        drop_standin(i);
    }
    if (S.told) {
        say_page(0);
    }
}

// An 'M' from the page: its app's stand-in here sends it to the app. A 'P':
// a row of a served app's prefs (moy_svc_prefs.c).
int moy_live_svc_message(const uint8_t *p, size_t n) {
#if SERVICES
    if (HERE() && n >= 2 && p[1] == 'P') {
        const char *apps[APPS];
        moy_svc_prefs_give(p, n, apps, served_now(apps));
        return 0;
    }
#endif
    if (!HERE() || n < 4 || p[1] != 'M') {
        return 0;
    }
    size_t an = p[2];
    if (3 + an + 1 > n) {
        return 0;
    }
    const char *app = (const char *)p + 3;
    size_t nn = p[3 + an];
    if (4 + an + nn > n) {
        return 0;
    }
    for (int i = 0; i < APPS; i++) {
        if (S.pid[i] != 0 && strlen(S.has[i]) == an && memcmp(S.has[i], app, an) == 0) {
            uint32_t took = 0;
            S.up++;
            moy_evq_send_text(S.pid[i], app, an, (const char *)p + 4 + an, nn,
                              (const char *)p + 4 + an + nn, n - 4 - an - nn, &took);
            return 0;
        }
    }
    return 0;
}

// What the app's processes here sent the page's: an 'M' each, its app, its
// name and its arguments. 0, -1 when the socket failed.
static int relay(int i) {
    size_t cap;
    uint8_t *o = moy_live_out(&cap);
    const char *app = S.has[i];
    size_t an = strlen(app);
    moy_evq_step(S.pid[i]);
    for (;;) {
        moy_evq_ev_t ev;
        size_t at = 4 + an + MOY_EVQ_NAME;
        int rc = moy_evq_take(S.pid[i], &ev, (char *)o + at, cap - at);
        char *big = NULL;
        if (rc == MOY_EVQ_RANGE) {      // longer than a frame: in parts
            big = moy_kalloc(ev.n + 1, MOY_LIFE_BRIEF, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK);
            if (big == NULL) {
                return 0;               // it waits in the queue
            }
            rc = moy_evq_take(S.pid[i], &ev, big, ev.n + 1);
        }
        if (rc != MOY_EVQ_OK) {
            moy_kfree(big);
            return 0;
        }
        size_t nn = strlen(ev.name), head = 4 + an + nn;
        if (big == NULL) {
            memmove(o + head, o + at, ev.n);
        }
        S.down++;
        size_t sent = 0;
        int ok;
        do {
            size_t k = ev.n - sent < cap - head ? ev.n - sent : cap - head;
            if (big != NULL) {
                memcpy(o + head, big + sent, k);
            }
            sent += k;
            o[0] = 'm';                 // each time: a frame is sealed where it stands
            o[1] = sent < ev.n ? 'N' : 'M';
            o[2] = (uint8_t)an;
            memcpy(o + 3, app, an);
            o[3 + an] = (uint8_t)nn;
            memcpy(o + 4 + an, ev.name, nn);
            ok = moy_live_say(head + k);
        } while (ok >= 0 && sent < ev.n);
        moy_kfree(big);
        if (ok < 0) {
            return -1;
        }
    }
}

int moy_live_svc_pump(void) {
    if (!HERE()) {
        return 0;
    }
    if (reconcile() < 0) {
        return -1;
    }
    if (!S.told) {                      // after the stand-ins, which hear the answers
        S.told = 1;
        say_page(1);
    }
#if SERVICES
    // the prefs rows the services wrote, ahead of the messages they sent after
    const char *apps[APPS];
    size_t cap;
    uint8_t *o = moy_live_out(&cap);
    if (moy_svc_prefs_scan(apps, served_now(apps), o, cap, say_prefs, NULL) < 0) {
        return -1;
    }
#endif
    int open = 0;
    for (int i = 0; i < APPS; i++) {
        if (S.pid[i] != 0) {
            open++;
            if (relay(i) < 0) {
                return -1;
            }
        }
    }
    return open;
}

void moy_live_svc_stats(uint32_t *up, uint32_t *down, uint32_t *dropped) {
    *up = HERE() ? S.up : 0;
    *down = HERE() ? S.down : 0;
    *dropped = HERE() ? S.dropped : 0;
}

#endif
