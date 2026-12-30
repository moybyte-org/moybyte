// The host harness of the web terminal: the kernel's webhost (native/moy_net)
// on a TCP port with its sign-in, its GET /term handing the upgraded socket to the
// bridge (moy_tty_ws.c), the face and the board's shell (moy_tty_sh.c over
// native/moy_sh's board table) on threads, and the console's task a thread
// whose loop polls the webhost and serves the hops, as a board's frame does.
// The files tree is the folder MOY_SH_ROOT names. The door's crossings are
// the VM's NEEDS_VM but the console's rows. The face's pair is a socketpair.
//
// Standard input takes a line at a time: `ssh` opens a face as SSH does
// (a `sleep 30`), so the page finds the face another's; `nossh` ends it
// with a Ctrl-C, and `hangup` as a client that went away (no signal);
// `skew MS` moves the webhost's clock by MS (negative: back, so a lockout's
// wait already running lasts that much longer); `run CMD` runs CMD to its
// end as an SSH session's command does (`RAN <open's result>`), its writes
// the store's changes no page made. Each answers a line.
// `token` prints `TOKEN <hex>`, a QR's token; `claim` prints `CLAIM <claim>
// <board id>`, what a board with no password puts in its Improv answer
// (moy_webauth.c, THE CLAIM); `drop` forgets every paired
// browser, cutting a terminal one holds; `signout` ends every session as a
// password change does (`SIGNEDOUT N`). They run on the console's thread,
// whose state the sign-in is. SYSTEM_DIR `-` is the open host.
// The main thread prints a STATS line when a figure moves. Built with
// MOY_NET_LIVE and the host's radio (moy_link_host.c), the webhost serves
// GET /live too, and a LIVE line follows the live socket's figures.
// `hold PATH` and `free PATH` are the board's Editor taking and letting go
// of PATH (moy_web_open: `HOLD <1, or 0 when the page holds it> PATH`);
// `opens` prints `OPENS` and the paths the page's POST /open holds.
// MOY_TTY_PAGE="<body hex> <whole hex>" names a browser console's pack, as
// an image does (GET /sync's digests, moy_page.h).
// FILES_DIR, when given, is the webhost's files root (/files.json, /media).
// MOY_TTY_DEFER is the webhost's `defer`, comma-separated: the routes the VM answers, which
// this console answers itself, 200 {"m":..., "t":..., "n":<body length>}.
// MOY_TTY_SVC, in a build with the apps' messages (moy_live_svc.c), runs the
// FIXTURE SERVICE of that app id on a thread, served to the live socket's
// page: it answers each "ping" with a "pong" of the same arguments, and the
// OS message "page" with a "seen" of its arguments; a "big" with a "pong"
// of 8,000 bytes, longer than a frame.
// MOY_TTY_PINS names the board's pins (moy_net_host.c's stand-in, the
// /gpio allowlist), comma-separated; `pin N V` sets pin N's level from
// outside, as a wire would; `level N` prints `LEVEL N <level> <mode>`.
// Usage: tty_main PORT SYSTEM_DIR CARTS_DIR [FILES_DIR]

#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "moy_codec.h"
#include "moy_lease.h"
#include "moy_loop.h"
#include "moy_net.h"
#include "moy_page.h"
#include "moy_tty.h"
#if defined(MOY_NET_LIVE) && MOY_NET_LIVE
#include "moy_live.h"
#endif

#if defined(MOY_TTY_SVC) && MOY_TTY_SVC
#include "moy_evq.h"
#include "moy_log.h"

static void *fixture_service(void *arg) {
    const char *app = arg;
    uint32_t pid = moy_log_spawn(app);
    moy_evq_open(pid, app, NULL, 0);
    moy_evq_listen(pid, "ping", true);
    moy_evq_listen(pid, "page", true);
    moy_evq_listen(pid, "big", true);
    moy_live_svc_serve(app, 1);
    for (;;) {
        moy_evq_wait(pid, 200);
        moy_evq_step(pid);
        moy_evq_ev_t ev;
        char args[512];
        while (moy_evq_take(pid, &ev, args, sizeof args) == MOY_EVQ_OK) {
            if (strcmp(ev.name, "big") == 0) {
                static char all[8000 + 12];
                size_t n = (size_t)sprintf(all, "[\"\\udc00");
                for (int i = 0; i < 8000; i++) {
                    all[n++] = (char)(0x80 + i % 128);
                }
                n += (size_t)sprintf(all + n, "\"]");
                moy_evq_send(pid, app, "pong", all, n, NULL, NULL);
                continue;
            }
            const char *say = strcmp(ev.name, "ping") == 0 ? "pong" : "seen";
            moy_evq_send_text(pid, app, strlen(app), say, strlen(say), args, ev.n, NULL);
        }
    }
    return NULL;
}
#endif

extern const moy_tty_shell_t moy_tty_moy_sh;
extern uint64_t moy_net_ms_skew;
extern uint8_t moy_net_host_pins[16];
extern int moy_net_host_npins;
extern int moy_net_host_level[64];
extern int moy_net_host_mode[64];

static pthread_t console_tid;
static volatile int console_up;

bool moy_loop_vm(void) {
    if (console_up && !pthread_equal(pthread_self(), console_tid)) {
        fprintf(stderr, "tty_main: the door reached off the console's task\n");
        abort();
    }
    return true;
}

void moy_loop_say_line(const char *line) {
    printf("%s\n", line);
    fflush(stdout);
}

void moy_loop_say(const char *fmt, ...) {
    char buf[384];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf, sizeof buf, fmt, ap);
    va_end(ap);
    moy_loop_say_line(buf);
}

const moy_loop_ops_t *moy_loop_ops(void) {
    return NULL;
}

void moy_devch_unread(const uint8_t *bytes, size_t n) {
    (void)bytes;
    (void)n;
}

// The lease table's rows the shell lists, empty: a twin built with the
// kernel's table (MOY_TTY_LEASES, tests/test_live_dev.py's) has its own.
#if !defined(MOY_TTY_LEASES) || !MOY_TTY_LEASES
int moy_lease_offer_at(uint32_t i, moy_lease_offer_t *out) {
    (void)i;
    (void)out;
    return MOY_LEASE_STALE;
}

uint32_t moy_lease_slots(void) {
    return 0;
}

uint32_t moy_lease_at(uint32_t slot) {
    (void)slot;
    return 0;
}

int moy_lease_get(uint32_t h, moy_lease_row_t *out) {
    (void)h;
    memset(out, 0, sizeof *out);
    return MOY_LEASE_STALE;
}
#endif

bool moy_play_front_live(void) {
    return false;
}

bool moy_play_front_end(int why) {
    (void)why;
    return false;
}

int32_t moy_loop_role(uint32_t grant, uint32_t row, const uint8_t *arg, size_t n,
                      uint8_t *ans, size_t cap) {
    (void)grant;
    (void)row;
    static const char console_text[] =
        "name: moy\nboard: host harness\nfirmware: 0.0.0\ndisplay: 800x480\n"
        "theme: moy\nwifi: lab (192.168.1.2)\n";
    static const char console_read[] = "read\0/proc/console";
    if (n == sizeof console_read - 1 && memcmp(arg, console_read, n) == 0
            && cap >= sizeof console_text) {
        memcpy(ans, console_text, sizeof console_text - 1);
        return (int32_t)(sizeof console_text - 1);
    }
    if ((n == 3 && memcmp(arg, "mem", 3) == 0) || (n > 3 && memcmp(arg, "df\0", 3) == 0)) {
        return (int32_t)snprintf((char *)ans, cap, "%u %u", 8000000u, 6000000u);
    }
    return MOY_LOOP_ROLE_NEEDS_VM;
}

static const char *s_system, *s_carts, *s_files;
static int s_port;
static int s_cmd;                       // 1 token, 2 drop, 3 signout, 4 claim, 5 a fresh claim: the console's to run


static void *console(void *arg) {
    (void)arg;
    console_tid = pthread_self();
    console_up = 1;
    moy_web_cfg_t cfg = {0};
    cfg.port = (uint16_t)s_port;
    cfg.carts = s_carts;
    cfg.files = s_files;
    cfg.system = s_system;
    static char defer[128];             // the list's names NUL-separated, an empty one last
    snprintf(defer, sizeof defer - 1, "%s", getenv("MOY_TTY_DEFER") ? getenv("MOY_TTY_DEFER") : "");
    for (char *c = defer; *c; c++) {
        *c = *c == ',' ? '\0' : *c;
    }
    cfg.defer = defer;
    if (moy_web_start(&cfg) != 0) {
        perror("listen");
        exit(1);
    }
    moy_tty_set_shell(&moy_tty_moy_sh);
    printf("listening on %d\n", s_port);
    fflush(stdout);
    for (;;) {
        moy_web_poll();
        const char *m, *t, *b;
        size_t mn, tn, bn;
        if (moy_web_take(&m, &mn, &t, &tn, &b, &bn)) {
            const char *q = memchr(t, '?', tn);
            char resp[512];
            int n = snprintf(resp, sizeof resp,
                             "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n"
                             "{\"m\":\"%.*s\",\"t\":\"%.*s\",\"n\":%u}", (int)mn, m,
                             (int)(q ? (size_t)(q - t) : tn), t, (unsigned)bn);
            moy_web_answer(resp, (size_t)n);
        }
        moy_tty_tail();
        int cmd = __atomic_exchange_n(&s_cmd, 0, __ATOMIC_ACQ_REL);
        if (cmd == 1) {
            char t[33];
            moy_web_token(t);
            printf("TOKEN %s\n", t);
            fflush(stdout);
        } else if (cmd == 2) {
            printf("DROPPED %d\n", moy_web_key_drop("all"));
            fflush(stdout);
        } else if (cmd == 3) {
            printf("SIGNEDOUT %d\n", moy_web_signout());
            fflush(stdout);
        } else if (cmd == 4 || cmd == 5) {
            char c[33], id[33];
            if (cmd == 5) {
                moy_web_claim_new(c);
            } else {
                moy_web_claim(c);
            }
            moy_web_board_id(id);
            printf("CLAIM %s %s\n", c[0] ? c : "-", id);
            fflush(stdout);
        }
        usleep(16000);
    }
    return NULL;
}

// The secure door's heap check (moy_tls_srv.c), as `low N` sets it: the twin
// has no door and its heap is the host's.
static int s_low;
int moy_tls_low(void) {
    return __atomic_load_n(&s_low, __ATOMIC_ACQUIRE);
}

int main(int argc, char **argv) {
    if (argc != 4 && argc != 5) {
        fprintf(stderr, "usage: %s PORT SYSTEM_DIR CARTS_DIR [FILES_DIR]\n", argv[0]);
        return 2;
    }
    signal(SIGPIPE, SIG_IGN);
    s_port = atoi(argv[1]);
    s_system = strcmp(argv[2], "-") ? argv[2] : NULL;
    s_carts = argv[3];
    s_files = argc == 5 ? argv[4] : NULL;
    for (const char *p = getenv("MOY_TTY_PINS"); p != NULL && *p && moy_net_host_npins < 16;) {
        moy_net_host_pins[moy_net_host_npins++] = (uint8_t)strtol(p, (char **)&p, 10);
        p += *p == ',';
    }
    const char *named = getenv("MOY_TTY_PAGE");
    uint8_t digest[2][32];
    if (named != NULL && strlen(named) == 129 && moy_hex_decode(named, 64, digest[0], 32)
        && moy_hex_decode(named + 65, 64, digest[1], 32)) {
        moy_page_name(digest[0], digest[1]);
    }
    pthread_t t;
    pthread_create(&t, NULL, console, NULL);
#if defined(MOY_TTY_SVC) && MOY_TTY_SVC
    if (getenv("MOY_TTY_SVC") != NULL) {
        pthread_t st;
        pthread_create(&st, NULL, fixture_service, (void *)getenv("MOY_TTY_SVC"));
    }
#endif
    fcntl(0, F_SETFL, fcntl(0, F_GETFL, 0) | O_NONBLOCK);
    char line[256];
    size_t ln = 0;
    int ssh_fd = -1;
    moy_tty_ws_stats_t last = {0};
    int first = 1;
    for (;;) {
        char c;
        while (read(0, &c, 1) == 1) {
            if (c != '\n') {
                if (ln < sizeof line - 1) {
                    line[ln++] = c;
                }
                continue;
            }
            line[ln] = 0;
            ln = 0;
            static pid_t pid;
            if (strcmp(line, "token") == 0) {
                __atomic_store_n(&s_cmd, 1, __ATOMIC_RELEASE);
            } else if (strcmp(line, "drop") == 0) {
                __atomic_store_n(&s_cmd, 2, __ATOMIC_RELEASE);
            } else if (strcmp(line, "signout") == 0) {
                __atomic_store_n(&s_cmd, 3, __ATOMIC_RELEASE);
            } else if (strcmp(line, "claim") == 0) {
                __atomic_store_n(&s_cmd, 4, __ATOMIC_RELEASE);
            } else if (strcmp(line, "claim new") == 0) {
                __atomic_store_n(&s_cmd, 5, __ATOMIC_RELEASE);
            } else if (strcmp(line, "cable") == 0) {
                moy_web_cable(1);
            } else if (strcmp(line, "ssh") == 0 && ssh_fd < 0) {
                moy_tty_hold(MOY_TTY_SSH, 1);
                int r = moy_tty_open(MOY_TTY_SSH, "sleep 30", 0, 80, 24, NULL, &ssh_fd, &pid);
                printf("SSH %d\n", r);
                fflush(stdout);
            } else if (strcmp(line, "nossh") == 0 && ssh_fd >= 0) {
                moy_tty_signal(pid, SIGINT);
                close(ssh_fd);
                ssh_fd = -1;
                moy_tty_reap_all(MOY_TTY_SSH, 5000);
                moy_tty_hold(MOY_TTY_SSH, 0);
                printf("NOSSH\n");
                fflush(stdout);
            } else if (strcmp(line, "hangup") == 0 && ssh_fd >= 0) {
                // the client gone as SSH sees it: no signal, its end closed
                close(ssh_fd);
                ssh_fd = -1;
                moy_tty_reap_all(MOY_TTY_SSH, 5000);
                moy_tty_hold(MOY_TTY_SSH, 0);
                printf("HANGUP\n");
                fflush(stdout);
            } else if (strncmp(line, "run ", 4) == 0 && ssh_fd < 0) {
                int fd = -1;
                moy_tty_hold(MOY_TTY_SSH, 1);
                int r = moy_tty_open(MOY_TTY_SSH, line + 4, 0, 80, 24, NULL, &fd, &pid);
                char out[256];
                struct pollfd pf = {.fd = fd, .events = POLLIN};
                for (int waited = 0; r == 0 && waited < 10000; waited += 50) {
                    if (poll(&pf, 1, 50) > 0 && read(fd, out, sizeof out) <= 0) {
                        break;          // its end: the command is done
                    }
                }
                if (fd >= 0) {
                    close(fd);
                }
                moy_tty_reap_all(MOY_TTY_SSH, 5000);
                moy_tty_hold(MOY_TTY_SSH, 0);
                printf("RAN %d\n", r);
                fflush(stdout);
            } else if (strncmp(line, "low ", 4) == 0) {
                __atomic_store_n(&s_low, atoi(line + 4), __ATOMIC_RELEASE);
                printf("LOW %d\n", atoi(line + 4));
                fflush(stdout);
            } else if (strncmp(line, "via ", 4) == 0) {
                // the secure door's naming of its loopback connection (moy_tls_srv.c)
                unsigned port = 0, a = 0, b = 0, c = 0, d = 0;
                if (sscanf(line + 4, "%u %u.%u.%u.%u", &port, &a, &b, &c, &d) == 5) {
                    moy_web_via((uint16_t)port, a | b << 8 | c << 16 | (uint32_t)d << 24);
                    printf("VIA %u\n", port);
                    fflush(stdout);
                }
            } else if (strncmp(line, "pin ", 4) == 0) {
                char *e;
                long n = strtol(line + 4, &e, 10);
                if (n >= 0 && n < 64) {
                    moy_net_host_level[n] = (int)strtol(e, NULL, 10);
                }
            } else if (strncmp(line, "level ", 6) == 0) {
                long n = strtol(line + 6, NULL, 10);
                if (n >= 0 && n < 64) {
                    printf("LEVEL %ld %d %d\n", n, moy_net_host_level[n], moy_net_host_mode[n]);
                    fflush(stdout);
                }
            } else if (strncmp(line, "hold ", 5) == 0) {
                // the board's Editor taking (or, `free`, letting go of) a path
                printf("HOLD %d %s\n", moy_web_open(line + 5, 1), line + 5);
                fflush(stdout);
            } else if (strncmp(line, "free ", 5) == 0) {
                moy_web_open(line + 5, 0);
                printf("FREE %s\n", line + 5);
                fflush(stdout);
            } else if (strcmp(line, "opens") == 0) {
                // what the page holds, as its last POST /open said
                char names[MOY_WEB_OPENS * MOY_WEB_OPEN_MAX + 1];
                size_t n = moy_web_opens(names, sizeof names);
                printf("OPENS");
                for (size_t i = 0; i < n; i += strlen(names + i) + 1u) {
                    printf(" %s", names + i);
                }
                printf("\n");
                fflush(stdout);
            } else if (strncmp(line, "skew ", 5) == 0) {
                moy_net_ms_skew += (uint64_t)strtoll(line + 5, NULL, 10);
                printf("SKEW %s\n", line + 5);
                fflush(stdout);
            }
        }
        moy_tty_ws_stats_t w;
#if defined(MOY_NET_LIVE) && MOY_NET_LIVE
        moy_tty_live_stats(&w);         // the page's terminal is the live socket's, as a Zero's
#else
        moy_tty_ws_stats(&w);
#endif
        if (first || memcmp(&w, &last, sizeof w) != 0) {
            first = 0;
            last = w;
            moy_tty_stats_t s;
            moy_tty_stats(&s);
            printf("STATS sessions=%u refused=%u in=%u out=%u frames=%u live=%d faces=%u "
                   "busy=%u arena_peak=%zu\n", w.sessions, w.refused, w.in_bytes, w.out_bytes,
                   w.frames_out, w.live, s.faces, s.busy, s.arena_peak);
            fflush(stdout);
        }
#if defined(MOY_NET_LIVE) && MOY_NET_LIVE
        static moy_live_stats_t lv_last;
        moy_live_stats_t lv;
        moy_live_stats(&lv);
        if (memcmp(&lv, &lv_last, sizeof lv) != 0) {
            lv_last = lv;
            printf("LIVE sessions=%u busy=%u up=%u down=%u air_out=%u air_in=%u refused=%u "
                   "echoes=%u live=%u radio=%u devs=%u dev_calls=%u dev_writes=%u "
                   "dev_pushes=%u hints=%u reqs=%u msgs_up=%u msgs_down=%u "
                   "ends=%u,%u,%u,%u,%u wills=%u\n", lv.sessions,
                   lv.busy, lv.up, lv.down, lv.air_out, lv.air_in, lv.refused, lv.echoes,
                   lv.live, lv.radio, lv.devs, lv.dev_calls, lv.dev_writes, lv.dev_pushes,
                   lv.hints, lv.reqs, lv.msgs_up, lv.msgs_down, lv.ends[MOY_LIVE_END_PAGE],
                   lv.ends[MOY_LIVE_END_IDLE], lv.ends[MOY_LIVE_END_SEND],
                   lv.ends[MOY_LIVE_END_CUT], lv.ends[MOY_LIVE_END_ERR], lv.wills);
            fflush(stdout);
        }
#endif
        usleep(10000);
    }
}
