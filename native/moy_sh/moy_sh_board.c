// moy_sh_board: the board's host table and the serial face. moy_sh_board.h
// has the contract.

#include "moy_platform.h"

#include "moy_kmem.h"
#include "moy_tasks.h"

#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef MOY_ON_BOARD
#include "esp_heap_caps.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#else
#include <pthread.h>
#include <time.h>
#endif

#include "moy_sb.h"
#include "moy_devch.h"
#include "moy_lease.h"
#include "moy_log.h"
#include "moy_loop.h"
#include "moy_proc_exit.h"
#include "moy_sh_app.h"
#include "moy_sh_board.h"
#if __has_include("../moy_input/moy_gatt.h")
#include "../moy_input/moy_gatt.h"
#define MOY_SH_BLE 1
#endif

// The Player's run in front (native/moy_play: weak, so an image without it
// links).
#if __has_include("moy_play.h")
#include "moy_play.h"
#else
bool moy_play_front_live(void);
bool moy_play_front_end(int why);
#endif
#pragma weak moy_play_front_live
#pragma weak moy_play_front_end
// The loop's jobs (native/moy_kernel/moy_loop.h): weak, so a harness
// without the loop links, and its faces' runs are then the caller's.
#pragma weak moy_loop_job
#pragma weak moy_loop_job_drop

#define DOOR_ABSENT (-8)
#define DOOR_NEEDS_VM MOY_SH_DOOR_NEEDS_VM
#define DOOR_RUNNING (-100)             // a role command goes on: `step` it again
#define DOOR_FULL (-2)
#define ANSWER_CAP 8192u
#define INT_CROSS_MAX 160u              // door_int's crossing on the stack, at most
#define INT_ANSWER_MAX 15u              // door_int's answer bytes, at most
#define SHELL_PID 1
#define POLL_BYTES 64
#define YIELD_MS 200u
#define ROLE_POLL_MS 10                 // a waiting role command's step, at most this often
#define ABORT_TURNS 256                 // a parked run's turns to end at its session's end
#define MEDIA_SRC_MAX 512               // moy_media.h's MOY_MEDIA_SRC_MAX

// -- memory ---------------------------------------------------------------------

// PSRAM; a board with none takes the default heap down to
// MOY_SH_HEAP_RESERVE, one whose PSRAM is merely full refuses rather than
// spend internal SRAM. A shell session's, a run's (moy_kmem.h, THE MARK).
static void *b_alloc(void *ctx, size_t n) {
    (void)ctx;
#ifdef MOY_SH_HEAP_RESERVE
    if (heap_caps_get_free_size(MOY_KMEM_SRAM_CAPS) < n + MOY_SH_HEAP_RESERVE) {
        return NULL;
    }
#endif
    return moy_kalloc(n ? n : 1u, MOY_LIFE_RUN, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_IF_NONE);
}

static void b_free(void *ctx, void *p) {
    (void)ctx;
    moy_kfree(p);
}

// -- the door ---------------------------------------------------------------------

// One crossing: `verb` and `argv` packed NUL-separated, the answer into a
// buffer from b_alloc (*ans, freed by the caller) of *n bytes. A crossing
// whose answer is its int alone (`ans` NULL: door_int) packs its fields on
// the stack where they fit, with room for an answer of INT_ANSWER_MAX bytes
// (a longer one is DOOR_FULL): a foreground job's `step` crosses every
// ROLE_POLL_MS, and a PSRAM block taken for each would end the job with 1
// whenever PSRAM held no block of ANSWER_CAP. On the console's task: door()
// hops there (the running session's moy_sh_hop).
static int32_t cross(const char *verb, int argc, char *const *argv, char **ans, size_t *n) {
    if (ans != NULL) {
        *ans = NULL;
        *n = 0;
    }
    if (!moy_loop_vm()) {
        return DOOR_NEEDS_VM;
    }
    size_t len = strlen(verb);
    for (int i = 0; i < argc; i++) {
        len += 1 + strlen(argv[i]);
    }
    char here[INT_CROSS_MAX];
    size_t cap = ans != NULL ? ANSWER_CAP : INT_ANSWER_MAX + 1u;
    char *arg = ans == NULL && len + cap <= sizeof here ? here : b_alloc(NULL, len + cap);
    if (arg == NULL) {
        return -ENOMEM;
    }
    size_t k = strlen(verb);
    memcpy(arg, verb, k);
    for (int i = 0; i < argc; i++) {
        arg[k++] = 0;
        size_t m = strlen(argv[i]);
        memcpy(arg + k, argv[i], m);
        k += m;
    }
    char *out = arg + len;
    int32_t r = moy_loop_role(0, MOY_SH_DOOR, (const uint8_t *)arg, len, (uint8_t *)out,
                              cap - 1u);
    if (ans != NULL && r >= 0 && r < (int32_t)ANSWER_CAP) {
        memmove(arg, out, (size_t)r);
        arg[r] = 0;
        *ans = arg;
        *n = (size_t)r;
    } else if (arg != here) {
        b_free(NULL, arg);
    }
    return r;
}

typedef struct {
    const char *verb;
    int argc;
    char *const *argv;
    char **ans;
    size_t *n;
    int32_t r;
} door_t;

static void door_here(void *arg) {
    door_t *d = arg;
    d->r = cross(d->verb, d->argc, d->argv, d->ans, d->n);
}

static int32_t door(const char *verb, int argc, char *const *argv, char **ans, size_t *n) {
    door_t d = { verb, argc, argv, ans, n, 0 };
    moy_sh_hop(moy_sh_running(), door_here, &d);
    return d.r;
}

static int32_t door_int(const char *verb, int argc, char *const *argv) {
    return door(verb, argc, argv, NULL, NULL);
}

int32_t moy_sh_board_door(moy_sh_t *s, const char *verb, int argc, char *const *argv) {
    char *ans = NULL;
    size_t n = 0;
    door_t d = { verb, argc, argv, &ans, &n, 0 };
    moy_sh_hop(s, door_here, &d);
    b_free(NULL, ans);
    return d.r;
}

// -- the run in front ------------------------------------------------------------------

// Its pid: the log's current process while it runs with no VM (the Player
// named it before the VM stopped), else 0.
static int front_pid(void) {
    if (moy_play_front_live == NULL || !moy_play_front_live()) {
        return 0;
    }
    uint32_t pid = moy_log_current();
    return pid > SHELL_PID ? (int)pid : 0;
}

// -- processes -----------------------------------------------------------------------

static int b_procs(void *ctx, moy_sh_ps_fn fn, void *arg) {
    (void)ctx;
    moy_sh_ps_t row = { 0, 0, "kernel", "running", "kernel", 0, -1 };
    int r = fn(arg, &row);
    if (r) {
        return r;
    }
    char *ans;
    size_t n;
    if (door("ps", 0, NULL, &ans, &n) < 0) {
        moy_sh_ps_t console = { SHELL_PID, 0, "shell", "stopped", "console", 0, -1 };
        if ((r = fn(arg, &console)) != 0) {
            return r;
        }
        int pid = front_pid();
        if (pid) {
            moy_sh_ps_t run = { pid, SHELL_PID, "app", "running", moy_log_name((uint32_t)pid), 0,
                                -1 };
            return fn(arg, &run);
        }
        return 0;
    }
    // `pid ppid kind state mem cpu name` a line (cpu `-` unmeasured)
    for (char *line = ans; line != NULL && *line && r == 0;) {
        char *end = strchr(line, '\n');
        if (end != NULL) {
            *end = 0;
        }
        char *f[7];
        int k = 0;
        for (char *p = line; k < 7 && p != NULL; k++) {
            f[k] = p;
            p = k < 6 ? strchr(p, ' ') : NULL;
            if (p != NULL) {
                *p++ = 0;
            }
        }
        if (k == 7) {
            moy_sh_ps_t p = { atoi(f[0]), atoi(f[1]), f[2], f[3], f[6],
                              (uint32_t)strtoul(f[4], NULL, 10),
                              f[5][0] == '-' ? -1 : (int32_t)atoi(f[5]) };
            r = fn(arg, &p);
        }
        line = end != NULL ? end + 1 : NULL;
    }
    b_free(NULL, ans);
    return r;
}

static int b_kill(void *ctx, int pid, int sig) {
    (void)ctx;
    if (pid == 0) {
        return EPERM;
    }
    if (pid == front_pid()) {
        if (sig != 0 && moy_play_front_end != NULL) {
            moy_play_front_end(2);      // MOY_PLAY_END_MENU
        }
        return 0;
    }
    char a[12], b[12];
    snprintf(a, sizeof a, "%d", pid);
    snprintf(b, sizeof b, "%d", sig);
    char *argv[2] = { a, b };
    int32_t r = door_int("kill", 2, argv);
    if (r == DOOR_NEEDS_VM) {
        return pid == SHELL_PID ? EPERM : ESRCH;
    }
    return r < 0 ? ESRCH : (int)r;
}

static int b_status(void *ctx, int pid, int *code) {
    (void)ctx;
    if (pid == 0 || pid == front_pid()) {
        return 0;
    }
    char a[12];
    snprintf(a, sizeof a, "%d", pid);
    char *argv[1] = { a };
    char *ans;
    size_t n;
    int32_t r = door("status", 1, argv, &ans, &n);
    int st = -1;
    if (r >= 0) {
        if (strncmp(ans, "running", 7) == 0) {
            st = 0;
        } else if (strncmp(ans, "exited ", 7) == 0) {
            *code = (atoi(ans + 7) & 0xff) << 8;    // the door's exit code, as a wait status
            st = 1;
        }
    } else if (r == DOOR_NEEDS_VM && pid == SHELL_PID) {
        st = 0;
    }
    b_free(NULL, ans);
    return st;
}

// -- commands ---------------------------------------------------------------------------

static int b_lookup(void *ctx, const char *name) {
    (void)ctx;
    char *argv[1] = { (char *)name };
    return door_int("lookup", 1, argv) == 1;
}

static int code_of(int32_t r) {
    if (r == DOOR_NEEDS_VM) {
        return MOY_SH_NEEDS_VM;
    }
    if (r == DOOR_ABSENT) {
        return MOY_SH_NOT_FOUND;
    }
    return r < 0 ? 1 : (int)r;
}

static void b_sleep(void *ctx, int ms);

// A session's job name at the door: its role command's, or its compiled
// command's (b_spawn), one at a time.
static void job_of(const moy_sh_t *s, char *job, size_t n) {
    snprintf(job, n, "%lx", (unsigned long)(uintptr_t)s);
}

// A job the console steps (b_spawn's compiled command, b_role's role
// command) waited for from its first answer `r`: the session waits between
// the steps and the console's frame goes on; its exit code. Ctrl-C `stop`s
// it. A step that fails -- any negative answer but RUNNING: the crossing
// out of memory, no VM, an answer too long, a job the door no longer has --
// never leaves the job running unwaited in the door: it is stopped there,
// what failed said on the session's stderr, and the wait ends with
// MOY_PROC_KILLED, the shell having ended it.
static int job_wait(moy_sh_t *s, const char *name, char *job, int32_t r) {
    char *one[1] = { job };
    bool stepped = false;
    while (r == DOOR_RUNNING) {
        if (moy_sh_interrupted(s)) {
            door_int("stop", 1, one);
            return MOY_PROC_INTERRUPTED;
        }
        b_sleep(NULL, ROLE_POLL_MS);
        r = door_int("step", 1, one);
        stepped = true;
    }
    if (!stepped || r >= 0) {
        return code_of(r);
    }
    door_int("stop", 1, one);
    char line[160];
    int n = snprintf(line, sizeof line, "%s: stopped: %s\n", name,
                     r == -ENOMEM ? "the console had no memory to step it"
                     : r == DOOR_NEEDS_VM ? "the console stopped under it"
                     : r == DOOR_ABSENT ? "the console no longer has it"
                     : r == DOOR_FULL ? "its step answered more than fits"
                     : "its step failed");
    moy_sh_fd_write(s, 2, line, n < (int)sizeof line ? (size_t)n : sizeof line - 1u);
    return MOY_PROC_KILLED;
}

// A command started in the foreground may answer RUNNING (a compiled command,
// runtime/shell/sh_door.py): it is a job the console steps, as a role
// command is (b_role, job_wait).
static int b_spawn(void *ctx, moy_sh_t *s, int argc, char **argv, int bg, int *pid) {
    (void)ctx;
    char job[2 * sizeof(uintptr_t) + 1];
    job_of(s, job, sizeof job);
    char fg[sizeof job + 2];
    snprintf(fg, sizeof fg, "0:%s", job);
    char **all = b_alloc(NULL, ((size_t)argc + 1) * sizeof *all);
    if (all == NULL) {
        return 1;
    }
    all[0] = bg ? "1" : fg;
    memcpy(all + 1, argv, (size_t)argc * sizeof *argv);
    int32_t r = door_int("spawn", argc + 1, all);
    b_free(NULL, all);
    if (bg && r > 0) {
        *pid = (int)r;
        return 0;
    }
    return job_wait(s, argv[0], job, r);
}

// The commands the console serves: runtime/shell/sh_roles.py has an r_<name>
// for each but those C serves here (C_ROLES, each over the driver and its
// lease, moy_lease.h's DEVICES; tests/test_sh_door.py holds the lists equal).
static const char *const ROLES[] = {
    "at", "ble", "cron", "dev", "http", "lease", "lora", "media", "mic", "midi", "notify", "perm",
    "passwd", "pkg", "python", "service", "settings", "snd", "update", "usb", "wifi", NULL,
};
static const char *const C_ROLES[] = { "mic", "lora", "ble", NULL };

// The files tree's root, as moy_sh_board_host gives it.
static const char *files_root(void) {
#ifdef MOY_ON_BOARD
    return "";
#else
    return getenv("MOY_SH_ROOT") != NULL ? getenv("MOY_SH_ROOT") : "";
#endif
}

typedef struct {
    moy_sh_t *s;
    int absent;
    int argc;
    char **argv;
    int r;
} store_role_t;

static void store_role_here(void *arg) {
    store_role_t *c = arg;
    char store[MOY_SH_STORE_PATH];
    snprintf(store, sizeof store, "%s%s", files_root(), moy_sh_board_store(c->s));
    c->r = moy_sh_store_role(c->s, store, c->absent, c->argc, c->argv);
}

// -- the role commands served in C ------------------------------------------------

// The microphone's driver (native/moy_audio/moy_mic.h): weak, so an image
// without it has none.
#if __has_include("moy_mic.h")
#include "moy_mic.h"
#else
int moy_mic_open(uint32_t owner);
int moy_mic_close(uint32_t owner);
int moy_mic_read(uint32_t owner, int16_t *out, uint32_t n);
uint32_t moy_mic_rate(void);
uint32_t moy_mic_owner(void);
uint32_t moy_mic_drops(void);
int moy_mic_present(void);
#endif
#pragma weak moy_mic_open
#pragma weak moy_mic_close
#pragma weak moy_mic_read
#pragma weak moy_mic_rate
#pragma weak moy_mic_owner
#pragma weak moy_mic_drops
#pragma weak moy_mic_present

#define MIC_MS 10000                    // a mic read, at most
#define POLL_MS 10                      // a served command's wait between looks

static void say(moy_sh_t *s, int fd, const char *text) {
    moy_sh_fd_write(s, fd, text, strlen(text));
}

// errno's words, as runtime/shell/sh_roles.py's `_WHY` says them.
static const char *why_of(int e) {
    switch (e) {
    case 16: return "busy";
    case 19: return "this console has none";
    case 12: return "out of memory";
    case 5: return "i/o error";
    default: return "error";
    }
}

// The lease ops run on the console's task, where the table is (hop).
static void mic_open_here(void *arg) {
    *(int *)arg = moy_mic_open(SHELL_PID);
}

static void mic_close_here(void *arg) {
    (void)arg;
    moy_mic_close(SHELL_PID);
}

// mic: its rate, holder and drops. mic read MS: MS of PCM16 mono at its rate
// to stdout, the microphone held as the shell (pid 1) over its lease while
// it reads, so it is refused (busy) while another process holds it, and
// another is refused while the shell does. Ctrl-C gives it back and exits 130.
static int b_mic(moy_sh_t *s, int argc, char **argv) {
    char line[96];
    if (moy_mic_present == NULL || !moy_mic_present()) {
        say(s, 2, "mic: this console has none\n");
        return 1;
    }
    if (argc == 1) {
        snprintf(line, sizeof line, "rate %u holder %u drops %u\n", (unsigned)moy_mic_rate(),
                 (unsigned)moy_mic_owner(), (unsigned)moy_mic_drops());
        say(s, 1, line);
        return 0;
    }
    char *end = NULL;
    long ms = argc == 3 && strcmp(argv[1], "read") == 0 ? strtol(argv[2], &end, 10) : 0;
    if (end == NULL || *end != 0 || ms <= 0 || ms > MIC_MS) {
        snprintf(line, sizeof line, "usage: mic [read MS], MS up to %d\n", MIC_MS);
        say(s, 2, line);
        return 2;
    }
    int rc = 0;
    moy_sh_hop(s, mic_open_here, &rc);
    if (rc < 0) {
        snprintf(line, sizeof line, "mic: %s\n", why_of(-rc));
        say(s, 2, line);
        return 1;
    }
    uint32_t want = (uint32_t)((uint64_t)moy_mic_rate() * (uint64_t)ms / 1000u);
    int16_t buf[256];
    uint32_t t0 = (uint32_t)moy_now_ms();
    int code = 0;
    while (want > 0 && (uint32_t)moy_now_ms() - t0 < (uint32_t)ms + 1000u) {
        if (moy_sh_interrupted(s)) {
            code = MOY_PROC_INTERRUPTED;
            break;
        }
        int n = moy_mic_read(SHELL_PID, buf, want < 256u ? want : 256u);
        if (n > 0) {
            moy_sh_fd_write(s, 1, buf, (size_t)n * sizeof buf[0]);
            want -= (uint32_t)n;
        } else if (n < 0) {
            break;
        } else {
            b_sleep(NULL, POLL_MS);
        }
    }
    moy_sh_hop(s, mic_close_here, NULL);
    return code;
}

// The LoRa radio's driver (native/moy_net/moy_lora.h): weak, as the mic's.
#if __has_include("moy_lora.h")
#include "moy_lora.h"
#else
int moy_lora_open(uint32_t owner);
int moy_lora_close(uint32_t owner);
int moy_lora_listen(uint32_t owner, int on);
int moy_lora_send(uint32_t owner, const uint8_t *data, size_t n);
int moy_lora_recv(uint32_t owner, uint8_t *out, size_t cap, int16_t *rssi, int8_t *snr, uint8_t *port);
int moy_lora_present(void);
#endif
#pragma weak moy_lora_open
#pragma weak moy_lora_close
#pragma weak moy_lora_listen
#pragma weak moy_lora_send
#pragma weak moy_lora_recv
#pragma weak moy_lora_present

#define LORA_MS 5000                    // a recv's wait, by default
#define LORA_PKT 256

static void lora_open_here(void *arg) {
    *(int *)arg = moy_lora_open(SHELL_PID);
}

static void lora_close_here(void *arg) {
    (void)arg;
    moy_lora_close(SHELL_PID);
}

// An SNR in quarter dB as Python prints its float: "8.0", "-2.25".
static void snr_text(int q, char *out, size_t n) {
    static const char *const frac[] = { "0", "25", "5", "75" };
    int a = q < 0 ? -q : q;
    snprintf(out, n, "%s%d.%s", q < 0 ? "-" : "", a / 4, frac[a % 4]);
}

// lora send TEXT...: a raw packet. lora recv [MS]: the next packet within MS
// as "RSSI SNR TEXT". The radio held as the shell (pid 1) over its lease
// while the command runs, refused (busy) while another process holds it.
static int b_lora(moy_sh_t *s, int argc, char **argv) {
    char line[LORA_PKT + 64];
    bool send = argc >= 3 && strcmp(argv[1], "send") == 0;
    bool recv = argc >= 2 && argc <= 3 && strcmp(argv[1], "recv") == 0;
    if (!send && !recv) {
        say(s, 2, "usage: lora send TEXT... | recv [MS]\n");
        return 2;
    }
    if (moy_lora_present == NULL || !moy_lora_present()) {
        say(s, 2, "lora: this console has none\n");
        return 1;
    }
    int rc = 0;
    moy_sh_hop(s, lora_open_here, &rc);
    if (rc < 0) {
        snprintf(line, sizeof line, "lora: %s\n", why_of(-rc));
        say(s, 2, line);
        return 1;
    }
    uint8_t pkt[LORA_PKT];
    int code = 0;
    if (send) {
        size_t n = 0;
        for (int i = 2; i < argc; i++) {
            size_t k = strlen(argv[i]);
            if (n + k + (i > 2) > sizeof pkt) {
                k = sizeof pkt - n - (i > 2);
            }
            if (i > 2 && n < sizeof pkt) {
                pkt[n++] = ' ';
            }
            memcpy(pkt + n, argv[i], k);
            n += k;
        }
        rc = moy_lora_send(SHELL_PID, pkt, n);
        if (rc < 0) {
            snprintf(line, sizeof line, "lora: %s\n", why_of(-rc));
            say(s, 2, line);
            code = 1;
        }
    } else {
        char *end = NULL;
        long ms = argc == 3 ? strtol(argv[2], &end, 10) : LORA_MS;
        if (argc == 3 && (end == NULL || *end != 0)) {
            ms = LORA_MS;
        }
        moy_lora_listen(SHELL_PID, 1);
        uint32_t t0 = (uint32_t)moy_now_ms();
        code = 1;
        while ((uint32_t)moy_now_ms() - t0 < (uint32_t)ms) {
            int16_t rssi = 0;
            int8_t snr = 0;
            uint8_t port = 0;
            int n = moy_lora_recv(SHELL_PID, pkt, sizeof pkt - 1u, &rssi, &snr, &port);
            if (n > 0) {
                char q[16];
                snr_text(snr, q, sizeof q);
                pkt[n] = 0;
                snprintf(line, sizeof line, "%d %s %s\n", rssi, q, (const char *)pkt);
                say(s, 1, line);
                code = 0;
                break;
            }
            if (moy_sh_interrupted(s)) {
                code = MOY_PROC_INTERRUPTED;
                break;
            }
            b_sleep(NULL, POLL_MS);
        }
        if (code == 1) {
            say(s, 2, "lora: nothing heard\n");
        }
    }
    moy_sh_hop(s, lora_close_here, NULL);
    return code;
}

#ifdef MOY_SH_BLE
// The BLE central's driver (native/moy_input/moy_gatt.h): weak, as the mic's.
#pragma weak moy_gatt_present
#pragma weak moy_gatt_open
#pragma weak moy_gatt_close
#pragma weak moy_gatt_scan
#pragma weak moy_gatt_seen

#define SCAN_MS 3000                    // a scan, by default
#define SCAN_MAX_MS 60000

typedef struct {
    uint32_t ms;
    int rc;
} ble_scan_t;

static void ble_scan_here(void *arg) {
    ble_scan_t *c = arg;
    c->rc = moy_gatt_open(SHELL_PID);
    if (c->rc == 0) {
        c->rc = moy_gatt_scan(SHELL_PID, c->ms);
        if (c->rc < 0) {
            moy_gatt_close(SHELL_PID);
        }
    }
}

static void ble_close_here(void *arg) {
    (void)arg;
    moy_gatt_close(SHELL_PID);
}

// ble scan [MS]: the devices heard within MS, "ADDR RSSI NAME" each. The
// radio held as the shell (pid 1) over its lease while it scans, refused
// (busy) while another process holds it. Ctrl-C gives it back and exits 130.
static int b_ble(moy_sh_t *s, int argc, char **argv) {
    char line[64 + MOY_GATT_NAME];
    if (argc < 2 || argc > 3 || strcmp(argv[1], "scan") != 0) {
        say(s, 2, "usage: ble scan [MS]\n");
        return 2;
    }
    if (moy_gatt_present == NULL || !moy_gatt_present()) {
        say(s, 2, "ble: this console has none\n");
        return 1;
    }
    char *end = NULL;
    long ms = argc == 3 ? strtol(argv[2], &end, 10) : SCAN_MS;
    if (argc == 3 && (end == NULL || *end != 0)) {
        ms = SCAN_MS;
    }
    ble_scan_t c = { ms > 0 && ms <= SCAN_MAX_MS ? (uint32_t)ms : 0u, 0 };
    moy_sh_hop(s, ble_scan_here, &c);
    if (c.rc < 0) {
        snprintf(line, sizeof line, "ble: %s\n", why_of(-c.rc));
        say(s, 2, line);
        return 1;
    }
    uint32_t t0 = (uint32_t)moy_now_ms();
    while ((uint32_t)moy_now_ms() - t0 < c.ms) {
        if (moy_sh_interrupted(s)) {
            moy_sh_hop(s, ble_close_here, NULL);
            return MOY_PROC_INTERRUPTED;
        }
        b_sleep(NULL, POLL_MS);
    }
    moy_gatt_seen_t d;
    for (uint32_t i = 0; moy_gatt_seen(i, &d) == 0; i++) {
        snprintf(line, sizeof line, "%02x:%02x:%02x:%02x:%02x:%02x %d %s\n", d.addr[5], d.addr[4],
                 d.addr[3], d.addr[2], d.addr[1], d.addr[0], d.rssi, d.name[0] ? d.name : "-");
        say(s, 1, line);
    }
    moy_sh_hop(s, ble_close_here, NULL);
    return 0;
}
#else
// An image without the input drivers (the Zero) has no BLE central.
static int b_ble(moy_sh_t *s, int argc, char **argv) {
    (void)argc;
    (void)argv;
    say(s, 2, "ble: this console has none\n");
    return 1;
}
#endif

// Which service commands this board serves (`help`): those C serves where
// their driver is (C_ROLES), and of the others those the door lists in
// answer to `serves`, a name a line (the Zero's, device/zero_shell.py); a
// door that does not know the verb (the console's) serves every one.
static void b_serves(void *ctx, int n, const char *const *names, unsigned char *out) {
    (void)ctx;
    char *ans = NULL;
    size_t an = 0;
    int32_t r = door("serves", 0, NULL, &ans, &an);
    for (int i = 0; i < n; i++) {
        const char *name = names[i];
        if (strcmp(name, "mic") == 0) {
            out[i] = moy_mic_present != NULL && moy_mic_present();
        } else if (strcmp(name, "lora") == 0) {
            out[i] = moy_lora_present != NULL && moy_lora_present();
        } else if (strcmp(name, "ble") == 0) {
#ifdef MOY_SH_BLE
            out[i] = moy_gatt_present != NULL && moy_gatt_present();
#else
            out[i] = 0;
#endif
        } else if (r >= 0 && ans != NULL) {
            size_t k = strlen(name);
            int got = 0;
            for (const char *p = ans; p < ans + an && !got;) {
                const char *e = memchr(p, '\n', (size_t)(ans + an - p));
                size_t m = e != NULL ? (size_t)(e - p) : (size_t)(ans + an - p);
                got = m == k && memcmp(p, name, k) == 0;
                p += m + 1;
            }
            out[i] = (unsigned char)got;
        }
    }
    b_free(NULL, ans);
}

// A role command that names a file names it by the session's path, which
// crosses as the store's (moy_sh_resolve): the console's VM has no session
// folder. 0, or the errno that refused the path, said.
static int store_src(moy_sh_t *s, const char *cmd, const char *path, char *out, size_t cap) {
    int r = moy_sh_resolve(s, path, out, cap);
    if (r != 0) {
        char line[160];
        snprintf(line, sizeof line, "%s: %s: %s\n", cmd, path,
                 r == ENOENT ? "not a file in the store" : why_of(r));
        say(s, 2, line);
    }
    return r;
}

// `media play SRC`: a file crosses as the store's path, a URL as it is.
static int media_src(moy_sh_t *s, int argc, char **argv, char *out, size_t cap) {
    if (argc != 3 || strcmp(argv[0], "media") != 0 || strcmp(argv[1], "play") != 0
        || strstr(argv[2], "://") != NULL) {
        return 0;
    }
    return store_src(s, "media", argv[2], out, cap);
}

// `python FILE [ARG...]` crosses as `python --file STORE FILE ARG...`: the
// program read from the store's path, its argv[0] the name as typed.
static bool python_file(int argc, char **argv) {
    return argc >= 2 && strcmp(argv[0], "python") == 0 && argv[1][0] != '-';
}

// A role command is a job the console steps: `role JOB ARGV...` starts it
// and runs its first step, `step JOB` each one after, while it answers
// RUNNING; between them the session waits (b_sleep: a runner's run parks,
// so the console's frame goes on). Ctrl-C `stop`s it. JOB names the session.
static int b_role(void *ctx, moy_sh_t *s, int argc, char **argv) {
    (void)ctx;
    static int (*const served[])(moy_sh_t *, int, char **) = { b_mic, b_lora, b_ble };
    for (size_t i = 0; argc > 0 && C_ROLES[i] != NULL; i++) {
        if (strcmp(argv[0], C_ROLES[i]) == 0) {
            return served[i](s, argc, argv);
        }
    }
    char src[MEDIA_SRC_MAX] = "";
    if (media_src(s, argc, argv, src, sizeof src) != 0) {
        return 1;
    }
    bool py = python_file(argc, argv);
    if (py && store_src(s, "python", argv[1], src, sizeof src) != 0) {
        return 2;
    }
    char job[2 * sizeof(uintptr_t) + 1];
    job_of(s, job, sizeof job);
    int n = argc + 1 + (py ? 2 : 0);
    char **all = b_alloc(NULL, (size_t)n * sizeof *all);
    if (all == NULL) {
        return 1;
    }
    all[0] = job;
    if (py) {
        all[1] = argv[0];
        all[2] = "--file";
        all[3] = src;
        memcpy(all + 4, argv + 1, (size_t)(argc - 1) * sizeof *argv);
    } else {
        memcpy(all + 1, argv, (size_t)argc * sizeof *argv);
        if (src[0]) {
            all[3] = src;
        }
    }
    int32_t r = door_int("role", n, all);
    b_free(NULL, all);
    if (r == DOOR_NEEDS_VM || r == DOOR_ABSENT) {
        // the store's commands in C (moy_sh_board.h, WITH NO VM): with the
        // VM stopped, or where the door does not serve the command (ABSENT:
        // on the Zero every one but passwd, device/zero_shell.py)
        store_role_t c = { s, r == DOOR_ABSENT, argc, argv, MOY_SH_NOT_FOUND };
        moy_sh_hop(s, store_role_here, &c);
        return c.r != MOY_SH_NOT_FOUND ? c.r : code_of(r);
    }
    return job_wait(s, argv[0], job, r);
}

// A session's question is over: the door's `unask JOB` lets go of what its
// role commands kept for the line's runs (runtime/shell/pkg.py's checked
// download).
static void b_unask(void *ctx, moy_sh_t *s) {
    (void)ctx;
    char job[2 * sizeof(uintptr_t) + 1];
    job_of(s, job, sizeof job);
    char *one[1] = { job };
    moy_sh_board_door(s, "unask", 1, one);
}

// -- the virtual files ---------------------------------------------------------------------

static void *text_alloc(size_t n) {
    return b_alloc(NULL, n);
}

static void text_release(void *p, size_t n) {
    (void)n;
    b_free(NULL, p);
}

// What a virtual file's text grows in: the caller frees it with b_free.
static const moy_htab_mem_t TEXT_MEM = { text_alloc, text_release };

// The log's lines of process `name` (NULL: every one) from the cursor on,
// written to `fd` a line at a time, so the log takes no more than a line of
// memory to show.
static void log_write(moy_sh_t *s, int fd, const char *name, moy_log_cursor_t *c) {
    moy_log_rec_t r;
    char text[512], line[640];
    while (moy_log_read(c, &r, text, sizeof text)) {
        const char *who = moy_log_name(r.pid);
        if (name != NULL && strstr(who, name) == NULL) {
            continue;
        }
        size_t len = r.len < sizeof text ? r.len : sizeof text;
        for (size_t i = 0; i < len;) {
            size_t j = i;
            while (j < len && text[j] != '\n') {
                j++;
            }
            int k = snprintf(line, sizeof line, "%lu.%03lu %s %s/%lu %.*s\n",
                             (unsigned long)(r.t_us / 1000000u),
                             (unsigned long)(r.t_us / 1000u % 1000u), moy_log_level_name(r.level),
                             who, (unsigned long)r.pid, (int)(j - i), text + i);
            moy_sh_fd_write(s, fd, line, k < (int)sizeof line ? (size_t)k : sizeof line - 1u);
            i = j + 1;
        }
    }
}

// devfs.py's /proc/<pid>/log: the text of the process's last LOG_LINES lines.
#define LOG_LINES 64

static void log_lines(moy_sb_t *t, uint32_t pid) {
    moy_log_cursor_t c = { 0, 0 };
    moy_log_rec_t r;
    char text[512];
    uint32_t total = 0, at = 0;
    for (int pass = 0; pass < 2; pass++) {
        memset(&c, 0, sizeof c);
        while (moy_log_read(&c, &r, text, sizeof text)) {
            if (r.pid != pid) {
                continue;
            }
            size_t len = r.len < sizeof text ? r.len : sizeof text;
            for (size_t i = 0; i < len;) {
                size_t j = i;
                while (j < len && text[j] != '\n') {
                    j++;
                }
                if (pass == 0) {
                    total++;
                } else if (at++ + LOG_LINES >= total) {
                    moy_sb_put(t, text + i, j - i);
                    moy_sb_put(t, "\n", 1);
                }
                i = j + 1;
            }
        }
    }
}

// The names of the leases `pid` holds, as devfs.py's status names them, or "-".
static void leases_text(moy_sb_t *t, uint32_t pid) {
    int any = 0;
    moy_lease_row_t row;
    moy_lease_offer_t o;
    for (uint32_t slot = 0; slot < moy_lease_slots(); slot++) {
        uint32_t h = moy_lease_at(slot);
        if (h == 0 || moy_lease_get(h, &row) != MOY_LEASE_OK || row.owner != pid) {
            continue;
        }
        for (uint32_t i = 0; moy_lease_offer_at(i, &o) == MOY_LEASE_OK; i++) {
            if (o.cls == row.cls && o.unit == row.unit) {
                moy_sb_put(t, any ? " " : "", any ? 1 : 0);
                moy_sb_put(t, o.name, strlen(o.name));
                any = 1;
                break;
            }
        }
    }
    if (!any) {
        moy_sb_put(t, "-", 1);
    }
}

// /proc with no VM: the kernel, the console stopped and the run in front.
static int proc_row(int pid, const char **name, const char **kind, const char **state) {
    if (pid == 0) {
        *name = *kind = "kernel";
        *state = "running";
    } else if (pid == SHELL_PID) {
        *name = "console";
        *kind = "shell";
        *state = "stopped";
    } else if (pid == front_pid()) {
        *name = moy_log_name((uint32_t)pid);
        *kind = "app";
        *state = "running";
    } else {
        return 0;
    }
    return 1;
}

static int b_vread(void *ctx, const char *path, char **p, size_t *n) {
    (void)ctx;
    char *argv[1] = { (char *)path };
    int32_t r = door("read", 1, argv, p, n);
    if (r >= 0) {
        return 0;
    }
    if (r == DOOR_ABSENT) {
        return ENOENT;
    }
    if (r != DOOR_NEEDS_VM) {
        return r == DOOR_FULL ? EFBIG : EIO;
    }
    if (strncmp(path, "/dev/", 5) == 0) {
        return EAGAIN;                  // a device is the console's lease
    }
    int pid;
    char leaf[8];
    if (sscanf(path, "/proc/%d/%7s", &pid, leaf) != 2) {
        return ENOENT;
    }
    const char *name, *kind, *state;
    if (!proc_row(pid, &name, &kind, &state)) {
        return ENOENT;
    }
    moy_sb_t t = moy_sb_grown(&TEXT_MEM);
    if (strcmp(leaf, "status") == 0) {
        char buf[160];
        int k = snprintf(buf, sizeof buf, "Name:\t%s\nPid:\t%d\nKind:\t%s\nState:\t%s\nLeases:\t",
                         name, pid, kind, state);
        moy_sb_put(&t, buf, (size_t)k);
        leases_text(&t, (uint32_t)pid);
        moy_sb_put(&t, "\n", 1);
    } else if (strcmp(leaf, "log") == 0) {
        log_lines(&t, (uint32_t)pid);
    } else {
        return ENOENT;
    }
    if (t.p == NULL) {
        moy_sb_put(&t, "", 0);
    }
    *p = t.p;
    *n = t.n;
    return t.p != NULL ? 0 : ENOMEM;
}

static int b_vwrite(void *ctx, const char *path, const char *p, size_t n) {
    (void)ctx;
    char *bytes = b_alloc(NULL, n + 1);
    if (bytes == NULL) {
        return ENOMEM;
    }
    memcpy(bytes, p, n);
    bytes[n] = 0;
    char *argv[2] = { (char *)path, bytes };
    int32_t r = door_int("write", 2, argv);
    b_free(NULL, bytes);
    if (r == DOOR_NEEDS_VM) {
        return strncmp(path, "/dev/", 5) == 0 ? EAGAIN : EROFS;
    }
    return r == DOOR_ABSENT ? ENOENT : r < 0 ? EIO : (int)r;
}

static int b_vlist(void *ctx, const char *dir, moy_sh_ent_fn fn, void *arg) {
    (void)ctx;
    char *argv[1] = { (char *)dir };
    char *ans;
    size_t n;
    int32_t r = door("list", 1, argv, &ans, &n);
    if (r >= 0) {
        int stop = 0;
        for (char *name = ans; *name && !stop;) {
            char *end = strchr(name, '\n');
            if (end != NULL) {
                *end = 0;
            }
            size_t len = strlen(name);
            int is_dir = len > 0 && name[len - 1] == '/';
            if (is_dir) {
                name[len - 1] = 0;
            }
            if (*name) {
                stop = fn(arg, name, is_dir, 0);
            }
            if (end == NULL) {
                break;
            }
            name = end + 1;
        }
        b_free(NULL, ans);
        return stop;
    }
    if (r == DOOR_ABSENT) {
        return ENOENT;
    }
    if (strcmp(dir, "/bin") == 0) {
        return 0;                       // the installed commands are the console's
    }
    if (strcmp(dir, "/dev") == 0) {
        moy_lease_offer_t o;
        for (uint32_t i = 0; moy_lease_offer_at(i, &o) == MOY_LEASE_OK; i++) {
            int stop = strncmp(o.name, "spi", 3) != 0 ? fn(arg, o.name, 0, 0) : 0;
            if (stop) {
                return stop;
            }
        }
        return 0;
    }
    if (strcmp(dir, "/proc") == 0) {
        int pids[3] = { 0, SHELL_PID, front_pid() };
        char num[12];
        for (int i = 0; i < 3; i++) {
            if (i == 2 && pids[i] == 0) {
                break;
            }
            snprintf(num, sizeof num, "%d", pids[i]);
            int stop = fn(arg, num, 1, 0);
            if (stop) {
                return stop;
            }
        }
        return 0;
    }
    int pid;
    char rest;
    const char *name, *kind, *state;
    if (sscanf(dir, "/proc/%d%c", &pid, &rest) == 1 && proc_row(pid, &name, &kind, &state)) {
        int stop = fn(arg, "log", 0, 0);
        return stop ? stop : fn(arg, "status", 0, 0);
    }
    return ENOENT;
}

// -- figures, the log, the clock ----------------------------------------------------------------

static int two_figures(const char *verb, const char *path, uint64_t *a, uint64_t *b) {
    char *argv[1] = { (char *)path };
    char *ans;
    size_t n;
    int32_t r = door(verb, path != NULL ? 1 : 0, argv, &ans, &n);
    // strtoull, not sscanf: a board's nano scanf has no 64-bit conversion
    char *end = ans;
    if (r >= 0) {
        *a = strtoull(ans, &end, 10);
        *b = strtoull(end, &end, 10);
    }
    int ok = r >= 0 && end != ans && *end == 0;
    b_free(NULL, ans);
    return ok ? 0 : -1;
}

static int b_mem(void *ctx, uint32_t out[6]) {
    (void)ctx;
    memset(out, 0, 6 * sizeof out[0]);
#ifdef MOY_ON_BOARD
    out[0] = (uint32_t)heap_caps_get_total_size(MALLOC_CAP_INTERNAL);
    out[1] = (uint32_t)heap_caps_get_free_size(MALLOC_CAP_INTERNAL);
    out[2] = (uint32_t)heap_caps_get_total_size(MALLOC_CAP_SPIRAM);
    out[3] = (uint32_t)heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
#endif
    uint64_t total, free;
    if (two_figures("mem", NULL, &total, &free) == 0) {
        out[4] = (uint32_t)total;
        out[5] = (uint32_t)free;
    }
    return out[0] || out[4] ? 0 : -1;
}

static int b_df(void *ctx, const char *path, uint64_t *total, uint64_t *free) {
    (void)ctx;
    return two_figures("df", path, total, free);
}

// The console saves what is open first (the door's `leaving`: what it could
// not, by name). With the VM stopped (`Pace.stop_for` saved it all), or a
// console that does not know the verb (a Zero's, which has no editor), it
// restarts.
static void b_reboot(void *ctx, int force, char *left, size_t cap) {
    (void)ctx;
    char *ans = NULL;
    size_t an = 0;
    int32_t r = door("leaving", 0, NULL, &ans, &an);
    bool stay = r > 0 && ans != NULL && !force;
    if (stay) {
        snprintf(left, cap, "%s", ans);
    }
    b_free(NULL, ans);
    if (stay) {
        return;
    }
#ifdef MOY_ON_BOARD
    esp_restart();
#endif
}

static void nap(int ms) {
#ifdef MOY_ON_BOARD
    vTaskDelay(moy_ticks(ms > 0 ? (uint32_t)ms : 0));
#else
    struct timespec ts = { ms / 1000, (ms % 1000) * 1000000L };
    nanosleep(&ts, NULL);
#endif
}

static moy_sh_runner_t *runner_here(void);
static void park(moy_sh_runner_t *r, int ms);

// On a runner's stack the run parks for `ms` (the frame goes on), else the
// task sleeps.
static void b_sleep(void *ctx, int ms) {
    (void)ctx;
    moy_sh_runner_t *r = runner_here();
    if (r != NULL) {
        park(r, ms);
    } else {
        nap(ms);
    }
}

#define FOLLOW_MS 200           // `log -f`: its looks for what is new

static int b_log(void *ctx, moy_sh_t *s, int fd, const char *name, int follow) {
    (void)ctx;
    moy_log_cursor_t c = { 0, 0 };
    log_write(s, fd, name, &c);
    while (follow) {
        if (moy_sh_interrupted(s)) {
            return MOY_PROC_INTERRUPTED;
        }
        b_sleep(NULL, FOLLOW_MS);
        log_write(s, fd, name, &c);
    }
    return 0;
}

void moy_sh_board_yield(void) {
    nap(1);
}

// -- the runner ----------------------------------------------------------------------------
//
// A task of the runner's own runs the session's line, strictly in turn with
// the caller: the caller's task waits while the run's goes, so the session
// and the face's grid have one writer at a time. The run hands the turn back
// to hop (runner_hop: the caller's task runs it and hands the turn back) and
// to park (b_sleep: the caller's task returns MOY_SH_BUSY, and the loop's
// job, `resume`, hands the run its turn again a frame later, once the park's
// time is up).

enum { R_RUN, R_PARKED, R_HOP, R_DONE };

struct moy_sh_runner {
    moy_sh_t *s;
    const char *text;
    size_t n;
    int state;
    int result;
    int abort;                          // the session goes: every park ends at once
    int quit;                           // the task ends
    uint32_t until;                     // ms, a park's end
    void (*fn)(void *arg);              // a hop
    void *arg;
    void (*done)(void *ctx, int r);     // a parked run ended (the face's)
    void *ctx;
    int (*poll)(void *ctx);             // the face's poll
    int live;                           // the task runs
    int inline_runs;                    // every run the caller's
#ifdef MOY_ON_BOARD
    TaskHandle_t task;
    SemaphoreHandle_t go, back;
#else
    pthread_t task;
    pthread_mutex_t m;
    pthread_cond_t c;
    int turn;                           // 1: the run's, 0: the caller's
#endif
};

#ifdef MOY_ON_BOARD
static int on_run_task(const moy_sh_runner_t *r) {
    return r->live && xTaskGetCurrentTaskHandle() == r->task;
}

static void to_run(moy_sh_runner_t *r) {
    xSemaphoreGive(r->go);
    xSemaphoreTake(r->back, portMAX_DELAY);
}

static void to_caller(moy_sh_runner_t *r) {
    xSemaphoreGive(r->back);
    xSemaphoreTake(r->go, portMAX_DELAY);
}
#else
static int on_run_task(const moy_sh_runner_t *r) {
    return r->live && pthread_equal(pthread_self(), r->task);
}

static void pass(moy_sh_runner_t *r, int turn) {
    pthread_mutex_lock(&r->m);
    r->turn = turn;
    pthread_cond_broadcast(&r->c);
    while (r->turn == turn) {
        pthread_cond_wait(&r->c, &r->m);
    }
    pthread_mutex_unlock(&r->m);
}

static void to_run(moy_sh_runner_t *r) {
    pass(r, 1);
}

static void to_caller(moy_sh_runner_t *r) {
    pass(r, 0);
}
#endif

static void run_main(moy_sh_runner_t *r) {
    while (!r->quit) {
        r->result = moy_sh_run(r->s, r->text, r->n);
        r->state = R_DONE;
        to_caller(r);
    }
}

#ifdef MOY_ON_BOARD
static void run_task(void *arg) {
    moy_sh_runner_t *r = arg;
    xSemaphoreTake(r->go, portMAX_DELAY);
    run_main(r);
    xSemaphoreGive(r->back);
    for (;;) {
        vTaskDelay(portMAX_DELAY);      // the caller deletes it
    }
}
#else
static void *run_task(void *arg) {
    moy_sh_runner_t *r = arg;
    pthread_mutex_lock(&r->m);
    while (!r->turn) {
        pthread_cond_wait(&r->c, &r->m);
    }
    pthread_mutex_unlock(&r->m);
    run_main(r);
    pthread_mutex_lock(&r->m);
    r->turn = 0;
    pthread_cond_broadcast(&r->c);
    pthread_mutex_unlock(&r->m);
    return NULL;
}
#endif

// The run's task made: 0, or -1 where none can be made (the run is then the
// caller's).
static int run_start(moy_sh_runner_t *r) {
    if (r->live) {
        return 0;
    }
#ifdef MOY_ON_BOARD
    r->go = xSemaphoreCreateBinary();
    r->back = xSemaphoreCreateBinary();
    if (r->go == NULL || r->back == NULL
            || !moy_task_spawn(MOY_TASK_SH, run_task, r, &r->task)) {
        if (r->go != NULL) {
            vSemaphoreDelete(r->go);
        }
        if (r->back != NULL) {
            vSemaphoreDelete(r->back);
        }
        r->go = r->back = NULL;
        return -1;
    }
#else
    pthread_mutex_init(&r->m, NULL);
    pthread_cond_init(&r->c, NULL);
    r->turn = 0;
    if (pthread_create(&r->task, NULL, run_task, r) != 0) {
        pthread_cond_destroy(&r->c);
        pthread_mutex_destroy(&r->m);
        return -1;
    }
#endif
    r->live = 1;
    return 0;
}

// The task ended with its run, which is done: a shell between two commands
// holds no control block and no semaphore, which are internal SRAM on a board.
static void run_over(moy_sh_runner_t *r) {
    if (!r->live) {
        return;
    }
    r->quit = 1;
#ifdef MOY_ON_BOARD
    to_run(r);
    moy_task_delete(MOY_TASK_SH, r->task);
    vSemaphoreDelete(r->go);
    vSemaphoreDelete(r->back);
    r->go = r->back = NULL;
#else
    pthread_mutex_lock(&r->m);
    r->turn = 1;
    pthread_cond_broadcast(&r->c);
    pthread_mutex_unlock(&r->m);
    pthread_join(r->task, NULL);
    pthread_cond_destroy(&r->c);
    pthread_mutex_destroy(&r->m);
#endif
    r->live = r->quit = 0;
}

// The runner whose task this is, while its session runs.
static moy_sh_runner_t *runner_here(void) {
    moy_sh_t *s = moy_sh_running();
    moy_sh_runner_t *r = s != NULL ? moy_sh_host(s)->runner : NULL;
    return r != NULL && on_run_task(r) ? r : NULL;
}

static void park(moy_sh_runner_t *r, int ms) {
    if (r->abort) {
        return;
    }
    r->until = (uint32_t)moy_now_ms() + (uint32_t)(ms > 0 ? ms : 0);
    r->state = R_PARKED;
    to_caller(r);
}

static void runner_hop(void *ctx, void (*fn)(void *arg), void *arg) {
    (void)ctx;
    moy_sh_runner_t *r = runner_here();
    if (r == NULL) {
        fn(arg);
        return;
    }
    r->fn = fn;
    r->arg = arg;
    r->state = R_HOP;
    to_caller(r);
}

static int runner_poll(void *ctx) {
    moy_sh_t *s = moy_sh_running();
    moy_sh_runner_t *r = s != NULL ? moy_sh_host(s)->runner : NULL;
    if (r != NULL && r->abort) {
        return 1;
    }
    return r != NULL && r->poll != NULL ? r->poll(ctx) : 0;
}

// The run's turns until it parks or ends, the hops it asks run here.
static int turn(moy_sh_runner_t *r) {
    for (;;) {
        r->state = R_RUN;
        to_run(r);
        if (r->state == R_HOP) {
            r->fn(r->arg);
            continue;
        }
        if (r->state == R_PARKED) {
            return MOY_SH_BUSY;
        }
        run_over(r);
        return r->result;
    }
}

// The loop's job while a run is parked: its turn once the park is up.
static bool resume(void *arg) {
    moy_sh_runner_t *r = arg;
    if (r->state != R_PARKED) {
        return false;
    }
    if (!r->abort && (int32_t)((uint32_t)moy_now_ms() - r->until) < 0) {
        return true;
    }
    int k = turn(r);
    if (k == MOY_SH_BUSY) {
        return true;
    }
    if (r->done != NULL) {
        r->done(r->ctx, k);
    }
    return false;
}

moy_sh_runner_t *moy_sh_board_runner(moy_sh_host_t *h, void (*done)(void *ctx, int r)) {
    if (moy_loop_job == NULL) {
        return NULL;
    }
    moy_sh_runner_t *r = b_alloc(NULL, sizeof *r);
    if (r == NULL) {
        return NULL;
    }
    memset(r, 0, sizeof *r);
    r->state = R_DONE;
    r->done = done;
    r->ctx = h->ctx;
    r->poll = h->poll;
    h->poll = runner_poll;
    h->hop = runner_hop;
    h->runner = r;
    return r;
}

int moy_sh_board_run(moy_sh_t *s, const char *text, size_t n) {
    moy_sh_runner_t *r = moy_sh_host(s)->runner;
    if (r == NULL || r->inline_runs || !moy_loop_vm() || r->abort || run_start(r) != 0) {
        return moy_sh_run(s, text, n);
    }
    if (r->state != R_DONE) {
        return MOY_SH_BUSY;
    }
    r->s = s;
    r->text = text;
    r->n = n;
    int k = turn(r);
    if (k == MOY_SH_BUSY && !moy_loop_job(resume, r)) {
        while ((k = turn(r)) == MOY_SH_BUSY) {
            int32_t left = (int32_t)(r->until - (uint32_t)moy_now_ms());
            nap(left > 0 ? (int)left : 0);
        }
    }
    return k;
}

void moy_sh_board_runner_inline(moy_sh_runner_t *r) {
    if (r != NULL) {
        r->inline_runs = 1;
    }
}

int moy_sh_board_busy(const moy_sh_t *s) {
    const moy_sh_runner_t *r = moy_sh_host(s)->runner;
    return r != NULL && r->state == R_PARKED;
}

void moy_sh_board_runner_stop(moy_sh_runner_t *r) {
    if (r != NULL && r->state == R_PARKED) {
        r->abort = 1;
        for (int i = 0; i < ABORT_TURNS && r->state == R_PARKED; i++) {
            turn(r);
        }
    }
}

void moy_sh_board_runner_end(moy_sh_runner_t *r) {
    if (r == NULL) {
        return;
    }
    moy_sh_board_runner_stop(r);
    if (moy_loop_job_drop != NULL) {
        moy_loop_job_drop(resume, r);
    }
    // a run that would not end keeps its task and its record
    if (r->state != R_PARKED) {
        run_over(r);
        b_free(NULL, r);
    }
}

// The stores a console boots on, in the order the console's boot tries them
// (device/card_store.py's carts_loader: the card, else the internal flash).
#define STORES(X) X("/sd/moybyte") X("/moy") X("")

static const char *const STORE_CARTS[] = {
#define CARTS(p) p "/carts",
    STORES(CARTS)
#undef CARTS
};

static int store_at(moy_sh_t *s) {
    for (int i = 0; i < (int)(sizeof STORE_CARTS / sizeof STORE_CARTS[0]); i++) {
        if (moy_sh_is_dir(s, STORE_CARTS[i])) {
            return i;
        }
    }
    return 0;
}

static const char *const STORE_SYSTEMS[] = {
#define SYSTEM(p) p "/system",
    STORES(SYSTEM)
#undef SYSTEM
};

static const char *const STORE_HOMES[] = {
#define HOME(p) p "/files",
    STORES(HOME)
#undef HOME
};

const char *moy_sh_board_store(moy_sh_t *s) {
    const char *const stores[] = {
#define STORE(p) p,
        STORES(STORE)
#undef STORE
    };
    return stores[store_at(s)];
}

// The session's home made store `i`'s files folder, /etc its system folder
// (unless `keep_etc`); `go` takes the working folder there too: i, or -1
// when the files folder is not there. A store that nothing was saved in yet
// has its carts and no files folder: it is made here, or the session would
// stand in `/`, where a compiled command may open no file.
static int home_in(moy_sh_t *s, int i, int keep_etc, int go) {
    if (moy_sh_is_dir(s, STORE_CARTS[i]) && !moy_sh_is_dir(s, STORE_HOMES[i])) {
        moy_sh_mkdir_at(s, STORE_HOMES[i]);
    }
    if (!keep_etc) {
        moy_sh_set_etc(s, STORE_SYSTEMS[i]);
    }
    if (!go) {
        return moy_sh_set_home(s, STORE_HOMES[i]) == 0 ? i : -1;
    }
    const char *dirs[] = { STORE_HOMES[i], NULL };
    return moy_sh_go_home(s, dirs) >= 0 ? i : -1;
}

int moy_sh_board_go_home(moy_sh_t *s, int keep_etc) {
    return home_in(s, store_at(s), keep_etc, 1);
}

void moy_sh_board_home_late(moy_sh_t *s, int *homed) {
    // the card's store comes first: a session homed there has nothing to wait for
    if (*homed == 0 || moy_sh_board_busy(s)) {
        return;
    }
    int i = store_at(s);
    if (*homed >= 0 && i >= *homed) {
        return;
    }
    // the working folder follows from `/` and from the home it had
    const char *cwd = moy_sh_cwd(s);
    int go = strcmp(cwd, "/") == 0 || (*homed > 0 && strcmp(cwd, STORE_HOMES[*homed]) == 0);
    int at = home_in(s, i, 0, go);
    if (at >= 0) {
        *homed = at;
    }
}

void moy_sh_board_host(moy_sh_host_t *h, void *ctx,
                       void (*out)(void *ctx, int stream, const char *p, size_t n),
                       int (*poll)(void *ctx)) {
    memset(h, 0, sizeof *h);
    h->ctx = ctx;
    h->alloc = b_alloc;
    h->free = b_free;
    h->out = out;
    h->poll = poll;
    // off a board (the suite's harness) the files tree is a folder it names
    h->root = files_root();
    h->etc = "/sd/moybyte/system";      // until the session settles (moy_sh_board_go_home)
    h->vread = b_vread;
    h->vwrite = b_vwrite;
    h->vlist = b_vlist;
    h->lookup = b_lookup;
    h->spawn = b_spawn;
    h->status = b_status;
    h->kill = b_kill;
    h->procs = b_procs;
    h->roles = ROLES;
    h->role = b_role;
    h->serves = b_serves;
    h->unask = b_unask;
    h->mem = b_mem;
    h->df = b_df;
    h->reboot = b_reboot;
    h->sleep_ms = b_sleep;
    h->log = b_log;
}

// -- the serial face ------------------------------------------------------------------------------

typedef struct {
    char line[MOY_SH_SERIAL_LINE + 4];  // "SH " and the output's line
    size_t n;
    uint32_t yielded;                   // ms, the last time the poll yielded
    int stop;                           // a Ctrl-C byte the dev channel read
    moy_sh_t *s;
    moy_sh_app_t *app;                  // the text app in front (moy_sh_app.h)
    moy_sh_runner_t *runner;
    int homed;                          // the store its home is in (moy_sh_board_home_late)
} serial_t;

static void serial_flush(serial_t *f) {
    f->line[3 + f->n] = 0;
    moy_loop_say_line(f->line);
    f->n = 0;
}

static void serial_out(void *ctx, int stream, const char *p, size_t n) {
    (void)stream;
    serial_t *f = ctx;
    for (size_t i = 0; i < n; i++) {
        if (p[i] == '\n') {
            serial_flush(f);
        } else if (p[i] != '\r') {
            f->line[3 + f->n++] = p[i];
            if (f->n == MOY_SH_SERIAL_LINE) {
                serial_flush(f);
            }
        }
    }
}

// Ctrl-C (0x03) on the channel interrupts; every other byte goes back to the
// reader for the lines after this one. The loop's task yields now and then, so
// a long command starves nothing below it.
static int serial_poll(void *ctx) {
    serial_t *f = ctx;
    const moy_loop_ops_t *ops = moy_loop_ops();
    int stop = f->stop;
    f->stop = 0;
    if (ops != NULL && ops->getc != NULL) {
        for (int i = 0; i < POLL_BYTES; i++) {
            int c = ops->getc();
            if (c < 0) {
                break;
            }
            if (c == 3) {
                stop = 1;
                break;
            }
            uint8_t b = (uint8_t)c;
            moy_devch_unread(&b, 1);
        }
        if (ops->ticks_ms != NULL) {
            uint32_t now = ops->ticks_ms();
            if (now - f->yielded >= YIELD_MS) {
                f->yielded = now;
                b_sleep(NULL, 1);
            }
        }
    }
    return stop;
}

static int serial_run(void *ctx, const char *text, size_t n) {
    serial_t *f = ctx;
    return moy_sh_run(f->s, text, n);
}

static int serial_app(void *ctx, moy_sh_t *s, int argc, char **argv) {
    serial_t *f = ctx;
    if (f->app != NULL || moy_sh_app_find(argv[0]) == NULL) {
        return f->app != NULL ? 1 : MOY_SH_NOT_FOUND;
    }
    int status;
    f->app = moy_sh_app_open(s, MOY_SH_SERIAL_COLS, MOY_SH_SERIAL_ROWS, 1, serial_run, NULL,
                             f, argc, argv, &status);
    return status;
}

static uint32_t serial_ms(void) {
    const moy_loop_ops_t *ops = moy_loop_ops();
    return ops != NULL && ops->ticks_ms != NULL ? ops->ticks_ms() : 0;
}

// What the app shows: a full-screen one's screen a row a line, its inks
// dropped, then `SH app NAME`.
static void serial_show(serial_t *f) {
    moy_sh_app_t *a = f->app;
    moy_sh_app_tick(a, serial_ms());
    moy_term_t *t = moy_sh_app_term(a);
    if (t != NULL) {
        uint32_t v[3];
        moy_term_take(t, v);
        char row[MOY_SH_SERIAL_LINE * 2];
        for (int i = 0; i < (int)v[1]; i++) {
            size_t n = moy_term_line(t, i, row, sizeof row), k = 0;
            for (size_t j = 0; j < n; j++) {
                if (row[j] == 0x1b) {
                    while (j < n && row[j] != 'm') {
                        j++;
                    }
                } else if (k < MOY_SH_SERIAL_LINE) {
                    f->line[3 + k++] = row[j];
                }
            }
            f->n = k;
            serial_flush(f);
        }
    }
    moy_loop_say("SH app %s", moy_sh_app_ops(a)->name);
}

// A serial line to the app in front: a full-screen app's keys in caret
// notation (^X a control key, ^[ Esc, so ^[[A is up; ^? Delete; ^^ a caret),
// a line app's line (^D ends it).
static void serial_to_app(serial_t *f, const char *text) {
    moy_sh_app_t *a = f->app;
    char keys[MOY_SH_SERIAL_LINE];
    size_t k = 0;
    for (const char *p = text; *p && k < sizeof keys; p++) {
        if (p[0] == '^' && p[1]) {
            p++;
            keys[k++] = *p == '?' ? 0x7F : *p == '^' ? '^' : (char)(*p & 0x1F);
        } else {
            keys[k++] = *p;
        }
    }
    int r;
    if (moy_sh_app_ops(a)->full || (k == 1 && keys[0] < 0x20)) {
        r = moy_sh_app_keys(a, keys, k);
    } else {
        r = moy_sh_app_line(a, text);
    }
    if (f->n) {
        serial_flush(f);
    }
    if (r == MOY_SH_APP_END) {
        f->app = NULL;
        moy_sh_app_close(a);
        moy_loop_say("SH end %d", 0);
    } else {
        serial_show(f);
    }
}

// A run's end, said: at once, or a parked one's when it ends.
static void serial_end(void *ctx, int r) {
    serial_t *f = ctx;
    moy_sh_t *s = f->s;
    if (f->n) {
        serial_flush(f);
    }
    if (r == MOY_SH_MORE) {
        moy_loop_say_line("SH more");
    } else if (r == MOY_SH_EXIT) {
        moy_loop_say("SH exit %d", moy_sh_status(s));
        moy_sh_app_close(f->app);
        moy_sh_board_runner_stop(f->runner);
        moy_sh_free(s);
        moy_sh_board_runner_end(f->runner);
        b_free(NULL, f);
    } else if (f->app != NULL) {
        serial_show(f);
    } else {
        moy_loop_say("SH end %d", moy_sh_status(s));
    }
}

bool moy_sh_board_break(void) {
    moy_sh_t *s = moy_sh_running();
    if (s == NULL || !moy_sh_board_busy(s)) {
        return false;
    }
    ((serial_t *)moy_sh_ctx(s))->stop = 1;
    return true;
}

// The serial session, made and parked: NULL with the `SH error` line that
// says why in *err.
static serial_t *serial_new(const char **err) {
    serial_t *f = b_alloc(NULL, sizeof *f);
    if (f == NULL) {
        *err = "SH error no memory";
        return NULL;
    }
    memset(f, 0, sizeof *f);
    memcpy(f->line, "SH ", 3);
    moy_sh_host_t h;
    moy_sh_board_host(&h, f, serial_out, serial_poll);
    h.app = serial_app;
    f->runner = moy_sh_board_runner(&h, serial_end);
    moy_sh_t *s = moy_sh_new(&h, MOY_SH_ARENA, "/", "/");
    if (s == NULL) {
        moy_sh_board_runner_end(f->runner);
        b_free(NULL, f);
        *err = "SH error no session";
        return NULL;
    }
    f->homed = moy_sh_board_go_home(s, 0);
    moy_sh_setvar(s, "TERM", "dumb");  // the channel carries lines, not a screen
    f->s = s;
    moy_sh_park(s);
    return f;
}

// A parked run nothing resumes (no VM: the loop runs no jobs) ended by its
// Ctrl-C here, its end said as a resumed one's would be.
static void serial_settle(serial_t *f) {
    moy_sh_runner_t *r = f->runner;
    if (moy_loop_vm() || r == NULL || r->state != R_PARKED) {
        return;
    }
    r->abort = 1;
    int k = MOY_SH_BUSY;
    for (int i = 0; i < ABORT_TURNS && r->state == R_PARKED; i++) {
        k = turn(r);
    }
    r->abort = 0;
    f->stop = 0;                        // taken: the next run is not broken by it
    if (moy_loop_job_drop != NULL) {
        moy_loop_job_drop(resume, r);
    }
    if (k != MOY_SH_BUSY) {
        serial_end(f, k);
    }
}

bool moy_sh_board_line(const char *text) {
    moy_sh_t *s = moy_sh_running();
    if (s == NULL) {
        const char *err;
        serial_t *made = serial_new(&err);
        if (made == NULL) {
            moy_loop_say_line(err);
            return false;
        }
        s = made->s;
    }
    serial_t *f = moy_sh_ctx(s);
    moy_sh_board_home_late(s, &f->homed);
    if (moy_sh_board_busy(s)) {
        if (strcmp(text, "^C") == 0) {
            f->stop = 1;
            serial_settle(f);
        } else {
            moy_loop_say_line("SH busy");
        }
        return true;
    }
    if (f->app != NULL) {
        serial_to_app(f, text);
        return true;
    }
    size_t n = strlen(text);
    char *buf = b_alloc(NULL, n + 1);
    if (buf == NULL) {
        moy_loop_say_line("SH error no memory");
        return false;
    }
    memcpy(buf, text, n);
    buf[n] = '\n';
    int r = moy_sh_board_run(s, buf, n + 1);
    b_free(NULL, buf);
    if (r != MOY_SH_BUSY) {
        serial_end(f, r);
    }
    return true;
}

void moy_sh_board_end(void) {
    moy_sh_t *s = moy_sh_running();
    if (s != NULL) {
        serial_t *f = moy_sh_ctx(s);
        moy_sh_app_close(f->app);
        moy_sh_board_runner_stop(f->runner);
        moy_sh_free(s);
        moy_sh_board_runner_end(f->runner);
        b_free(NULL, f);
    }
}

// The parked serial session while it waits on nothing: no run parked, no
// text app in front.
static serial_t *serial_idle(void) {
    moy_sh_t *s = moy_sh_running();
    if (s == NULL || moy_sh_host(s)->app != serial_app) {
        return NULL;
    }
    serial_t *f = moy_sh_ctx(s);
    return f->app == NULL && !moy_sh_board_busy(s) ? f : NULL;
}

size_t moy_sh_board_idle_bytes(void) {
    serial_t *f = serial_idle();
    if (f == NULL) {
        return 0;
    }
    const moy_sh_runner_t *r = f->runner;
    return sizeof *f + moy_sh_held(f->s)
           + (r != NULL ? sizeof *r + (r->live ? MOY_SH_RUN_STACK : 0u) : 0u);
}

bool moy_sh_board_release(char *cwd, size_t cap) {
    serial_t *f = serial_idle();
    if (f == NULL) {
        return false;
    }
    snprintf(cwd, cap, "%s", moy_sh_cwd(f->s));
    moy_sh_board_end();
    return true;
}

bool moy_sh_board_restore(const char *cwd) {
    if (moy_sh_running() != NULL) {
        return false;
    }
    const char *err;
    serial_t *f = serial_new(&err);
    if (f == NULL) {
        return false;
    }
    if (cwd != NULL && cwd[0] != 0) {
        moy_sh_cd(f->s, cwd);
    }
    return true;
}
