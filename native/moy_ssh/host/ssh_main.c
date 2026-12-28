// The host harness: the server over a TCP port with the board's shell
// (native/moy_tty's face and moy_tty_sh.c over native/moy_sh's board table),
// the server's task the run's (moy_ssh_run.c) and the face task on threads, and the console's task a thread that starts
// the run and whose loop serves the hops, as a board's frame tail does. The
// files tree is the folder MOY_SH_ROOT names. Behind the door the VM answers
// one role, `passwd`, as runtime/system/ssh_service.py does: the hash
// written or removed, the run started or stopped; `pkg ask`, a secret
// question whose answer it prints as an ANSWER line; and `rescan`, printed
// as a RESCAN line with the cart folders it names. Every other crossing is the
// VM's NEEDS_VM. The main thread prints the server's STATS line when
// a connection ends, the server starts or stops listening, or its tasks
// park. The face's socket pair is a board's: a byte one end sends crosses
// another task before the other end can read it, as lwIP's loopback hands it
// to its own, and an end closed with bytes it never read is a reset, as
// lwIP's close is. Standard input takes a line at a time: `web` opens a face
// as the web terminal does (a `sleep 30`), so an SSH session finds the face
// another transport's, and `noweb` ends it with a Ctrl-C; each answers a
// line. `webshell` opens it with the interactive shell at 80x24 instead (a
// WEBSHELL line), what it sends printed as `WEB out <hex>` lines, `webtype
// TEXT` typing TEXT and Enter into it and `webkey HEX` those bytes: the
// shell's `ssh` command and its app (native/moy_sh/moy_sh_ssh.c) driven as a
// terminal does. `cli PORT
// PW [USER@HOST]` starts the client's session to moy@127.0.0.1, or to USER
// at HOST (moy_ssh.h, THE CLIENT),
// `clisend`, `cliclose` and `clistop` drive it, its output `CLI out <hex>`.
// `stop` and `start` are the console's own (its Settings' switch), a RUN line
// once each has returned.
// Usage: ssh_main PORT SYSTEM_DIR

#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

#include "moy_lease.h"
#include "moy_loop.h"
#include "moy_seal.h"
#include "moy_sh.h"
#include "moy_ssh.h"
#include "moy_tty.h"

extern const moy_tty_shell_t moy_tty_moy_sh;

// -- the stand-in kernel: nothing in front, the VM's one role ---------------------

// The door is the console task's alone (moy_ssh.h, TASKS): reached from any
// other thread it ends the harness, which a test reads as a dead server.
static pthread_t console_tid;
static volatile int console_up;

bool moy_loop_vm(void) {
    if (console_up && !pthread_equal(pthread_self(), console_tid)) {
        fprintf(stderr, "ssh_main: the door reached off the console's task\n");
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

bool moy_play_front_live(void) {
    return false;
}

bool moy_play_front_end(int why) {
    (void)why;
    return false;
}

static int s_port;
static const char *s_system;

// `passwd PASSWORD` and `passwd -d` (runtime/shell/sh_roles.py r_passwd).
static int32_t passwd(const char *arg, size_t n) {
    char path[512];
    snprintf(path, sizeof path, "%s/password", s_system);
    if (n == 2 && memcmp(arg, "-d", 2) == 0) {
        unlink(path);
        moy_ssh_run_stop();
        return 0;
    }
    char pw[128], out[MOY_SSH_HASH_MAX];
    if (n == 0 || n >= sizeof pw || memchr(arg, 0, n) != NULL) {
        return 2;
    }
    if (n < 8) {
        return 1;                       // ssh_service.MIN_PASSWORD
    }
    memcpy(pw, arg, n);
    pw[n] = 0;
    FILE *f;
    if (moy_seal_pw_record(pw, n, "00112233445566778899aabbccddeeff", 32, MOY_SEAL_PW_ITER, out,
                           sizeof out) < 0
            || (f = fopen(path, "w")) == NULL) {
        return 1;
    }
    fprintf(f, "%s\n", out);
    fclose(f);
    return moy_ssh_run_start(s_port) == 0 ? 0 : 1;
}

// `pkg ask`: the stand-in for pkg's password question (runtime/shell/
// sh_roles.py `_typed`), a secret question of the session's; asked again
// with its answer, it says the answer on the harness's stdout.
static int32_t pkg_ask(void) {
    moy_sh_t *s = moy_sh_running();
    const char *a = s != NULL ? moy_sh_answer(s, "Password: ") : NULL;
    if (a == NULL) {
        return s != NULL && moy_sh_ask(s, "Password: ", MOY_SH_ASK_SECRET, NULL) == 0 ? 0 : 1;
    }
    printf("ANSWER %s\n", a);
    fflush(stdout);
    return 0;
}

int32_t moy_loop_role(uint32_t grant, uint32_t row, const uint8_t *arg, size_t n,
                      uint8_t *ans, size_t cap) {
    (void)grant;
    (void)row;
    // the door's own words the console answers: its rows, its heap, a volume
    const char *p0 = (const char *)arg;
    static const char console_text[] =
        "name: moy\nboard: host harness\nfirmware: 0.0.0\ndisplay: 800x480\n"
        "theme: moy\nwifi: lab (192.168.1.2)\n";
    static const char console_read[] = "read\0/proc/console";
    if (n == sizeof console_read - 1 && memcmp(p0, console_read, n) == 0
            && cap >= sizeof console_text) {
        memcpy(ans, console_text, sizeof console_text - 1);
        return (int32_t)(sizeof console_text - 1);
    }
    if ((n == 3 && memcmp(p0, "mem", 3) == 0) || (n > 3 && memcmp(p0, "df\0", 3) == 0)) {
        return (int32_t)snprintf((char *)ans, cap, "%u %u", 8000000u, 6000000u);
    }
    // `rescan NAME...`: the shelf told of the cart folders SFTP changed
    if (n >= 6 && memcmp(p0, "rescan", 6) == 0 && (n == 6 || p0[6] == 0)) {
        char line[512];
        size_t k = 0;
        for (size_t i = 0; i < n && k + 1 < sizeof line; i++) {
            line[k++] = p0[i] ? p0[i] : ' ';
        }
        line[k] = 0;
        printf("RESCAN %s\n", line + 6 + (n > 6));
        fflush(stdout);
        return 0;
    }
    // `role JOB passwd ARGS...`, `role JOB pkg ask`
    static const char verb[] = "role";
    static const char pkg[] = "pkg\0ask";
    static const char name[] = "passwd";
    const char *p = (const char *)arg, *end = p + n;
    if (n < sizeof verb || memcmp(p, verb, sizeof verb) != 0) {
        return MOY_LOOP_ROLE_NEEDS_VM;
    }
    p += sizeof verb;
    p += strnlen(p, (size_t)(end - p)) + 1;     // the job
    if ((size_t)(end - p) == sizeof pkg - 1 && memcmp(p, pkg, sizeof pkg - 1) == 0) {
        return pkg_ask();
    }
    if (p > end || (size_t)(end - p) < sizeof name - 1 || memcmp(p, name, sizeof name - 1) != 0
            || (p + sizeof name - 1 < end && p[sizeof name - 1] != 0)) {
        return MOY_LOOP_ROLE_NEEDS_VM;
    }
    p += sizeof name - 1;
    if (p < end) {
        p++;
    }
    return passwd(p, (size_t)(end - p));
}

// -- the pair: a board's loopback --------------------------------------------------

// Linked with --wrap=moy_tty_pair: the face's end and Dropbear's are each a
// socketpair's, and a thread per direction carries the bytes between them,
// a chunk at a time and a little late, then the end of the stream. An end
// closed with bytes in it unread is lwIP's reset: tcp_close answers it with
// a RST and drops what that end had not yet sent, so the leg carrying them
// drops what it holds and ends the stream. Dropbear's end is numbered above
// every socket made after it, as lwIP numbers one it freed before: a select
// that stops at the connection's number misses it.
#define LEG_CHUNK 4096
#define LEG_LAG_US 1000
#define DB_END_FLOOR 512

int __real_moy_tty_pair(int fds[2]);

// Linked with --wrap=send too: the sends on a face's end are the segments a
// board's loopback carries (TCP_NODELAY, at most LWIP_LOOPBACK_MAX_PBUFS of
// them queued), counted for STATS.
ssize_t __real_send(int fd, const void *p, size_t n, int flags);
static volatile int s_face_end = -1;
static volatile unsigned s_face_sends;

ssize_t __wrap_send(int fd, const void *p, size_t n, int flags) {
    if (fd == s_face_end) {
        __atomic_add_fetch(&s_face_sends, 1, __ATOMIC_RELAXED);
    }
    return __real_send(fd, p, n, flags);
}

typedef struct {
    int from, to;
    int *legs;                  // the legs still running; the last closes both ends
    int ends[2];
} leg_t;

// AF_UNIX marks a socket ECONNRESET when its peer closes with bytes unread.
static int reset(int fd) {
    int err = 0;
    socklen_t n = sizeof err;
    return getsockopt(fd, SOL_SOCKET, SO_ERROR, &err, &n) == 0 && err == ECONNRESET;
}

static void *leg(void *arg) {
    leg_t *l = arg;
    char buf[LEG_CHUNK];
    for (;;) {
        ssize_t n = read(l->from, buf, sizeof buf);
        if (n <= 0) {
            break;
        }
        usleep(LEG_LAG_US);
        if (reset(l->from)) {
            break;
        }
        const char *p = buf;
        while (n > 0) {
            ssize_t w = write(l->to, p, (size_t)n);
            if (w <= 0) {
                break;
            }
            p += w;
            n -= w;
        }
        if (n > 0) {
            break;
        }
    }
    shutdown(l->to, SHUT_WR);
    shutdown(l->from, SHUT_RD);
    if (__atomic_sub_fetch(l->legs, 1, __ATOMIC_ACQ_REL) == 0) {
        close(l->ends[0]);
        close(l->ends[1]);
        free(l->legs);
    }
    free(l);
    return NULL;
}

int __wrap_moy_tty_pair(int fds[2]) {
    int db[2], face[2];
    if (__real_moy_tty_pair(db) != 0) {
        return -1;
    }
    if (__real_moy_tty_pair(face) != 0) {
        close(db[0]);
        close(db[1]);
        return -1;
    }
    int *legs = malloc(sizeof *legs);
    leg_t *up = calloc(1, sizeof *up), *down = calloc(1, sizeof *down);
    *legs = 2;
    *up = (leg_t){ face[1], db[1], legs, { db[1], face[1] } };
    *down = (leg_t){ db[1], face[1], legs, { db[1], face[1] } };
    pthread_t t;
    pthread_create(&t, NULL, leg, up);
    pthread_detach(t);
    pthread_create(&t, NULL, leg, down);
    pthread_detach(t);
    int high = fcntl(db[0], F_DUPFD, DB_END_FLOOR);
    if (high >= 0) {
        close(db[0]);
        db[0] = high;
    }
    fds[0] = db[0];
    fds[1] = face[0];
    s_face_end = face[0];
    return 0;
}

// -- the tasks ----------------------------------------------------------------------

// The console's task serves a face's hop (a send on the session's socket)
// once a tick: a board's frame loop does at its frame rate, and the host's
// ticks faster so the suite's megabyte transfers take a second, not fifteen.
// A hop still waits for the next tick, so the face's sends cross tasks as on
// a board.
#define CONSOLE_TICK_US 2000

static int s_run_ask;                   // `start` 1 or `stop` 2, asked on standard input

static void *console(void *arg) {
    (void)arg;
    console_tid = pthread_self();
    console_up = 1;
    if (moy_ssh_run_start(s_port) != 0) {
        perror("listen");
        exit(1);
    }
    printf("listening on %d\n", s_port);
    fflush(stdout);
    for (;;) {
        moy_tty_tail();
        int ask = __atomic_exchange_n(&s_run_ask, 0, __ATOMIC_ACQ_REL);
        if (ask != 0) {
            ask == 2 ? moy_ssh_run_stop() : (void)moy_ssh_run_start(s_port);
            printf("RUN %s\n", ask == 2 ? "stop" : "start");
            fflush(stdout);
        }
        usleep(CONSOLE_TICK_US);
    }
    return NULL;
}

int main(int argc, char **argv) {
    if (argc != 3) {
        fprintf(stderr, "usage: %s PORT SYSTEM_DIR\n", argv[0]);
        return 2;
    }
    // a client gone mid-write is the session's end, as on a board's lwIP
    signal(SIGPIPE, SIG_IGN);
    s_port = atoi(argv[1]);
    s_system = argv[2];
    if (moy_ssh_setup(s_system) != 0) {
        return 1;
    }
    moy_tty_set_shell(&moy_tty_moy_sh);
    pthread_t t;
    pthread_create(&t, NULL, console, NULL);
    fcntl(0, F_SETFL, fcntl(0, F_GETFL, 0) | O_NONBLOCK);
    char line[256];
    size_t ln = 0;
    int web_fd = -1, web_read = 0;      // web_read: a `webshell`'s, whose output is printed
    pid_t web_pid = 0;
    uint32_t ended = UINT32_MAX;
    int listening = -1, parked = -1;
    // the client (moy_ssh.h, THE CLIENT): the console's end, and whether its
    // session's end was said
    int cli_fd = -1, cli_said = 1;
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
            if (strncmp(line, "near ", 5) == 0) {
                printf("NEAR %d\n", moy_ssh_near(ntohl(inet_addr(line + 5))));
                fflush(stdout);
            } else if (strcmp(line, "who") == 0) {
                char fp[MOY_SSH_WHO];
                int in = moy_ssh_who(fp, sizeof fp);
                printf("WHO %d %s\n", in, fp);
                fflush(stdout);
            } else if (strcmp(line, "web") == 0 && web_fd < 0) {
                moy_tty_hold(MOY_TTY_WEB, 1);
                int r = moy_tty_open(MOY_TTY_WEB, "sleep 30", 0, 80, 24, NULL, &web_fd, &web_pid);
                printf("WEB %d\n", r);
                fflush(stdout);
            } else if (strcmp(line, "webshell") == 0 && web_fd < 0) {
                moy_tty_hold(MOY_TTY_WEB, 1);
                int r = moy_tty_open(MOY_TTY_WEB, NULL, 1, 80, 24, NULL, &web_fd, &web_pid);
                if (r == 0) {
                    fcntl(web_fd, F_SETFL, fcntl(web_fd, F_GETFL, 0) | O_NONBLOCK);
                    web_read = 1;
                }
                printf("WEBSHELL %d\n", r);
                fflush(stdout);
            } else if (strncmp(line, "webtype ", 8) == 0 && web_read) {
                char out[260];
                int k = snprintf(out, sizeof out, "%s\r", line + 8);
                (void)!write(web_fd, out, k);
            } else if (strncmp(line, "webkey ", 7) == 0 && web_read) {
                unsigned char out[64];
                size_t k = 0;
                unsigned byte;
                for (const char *p = line + 7; k < sizeof out && sscanf(p, "%2x", &byte) == 1; p += 2) {
                    out[k++] = (unsigned char)byte;
                }
                (void)!write(web_fd, out, k);
            } else if (strncmp(line, "cli ", 4) == 0) {
                char port[8] = {0}, pw[128] = {0}, at[100] = "moy@127.0.0.1";
                sscanf(line + 4, "%7s %127s %99s", port, pw, at);
                char *host = strchr(at, '@');
                if (host != NULL) {
                    *host++ = 0;
                }
                moy_ssh_cli_req_t req = {host != NULL ? at : "moy", host != NULL ? host : at,
                                         port, pw, s_system, 80, 24};
                int r = moy_ssh_cli_start(&req);
                if (r >= 0) {
                    cli_fd = r;
                    fcntl(cli_fd, F_SETFL, fcntl(cli_fd, F_GETFL, 0) | O_NONBLOCK);
                    cli_said = 0;
                }
                printf("CLI start %d\n", r < 0 ? r : 0);
                fflush(stdout);
            } else if (strncmp(line, "clisend ", 8) == 0 && cli_fd >= 0) {
                char out[260];
                int k = snprintf(out, sizeof out, "%s\n", line + 8);
                (void)!write(cli_fd, out, k);
            } else if (strcmp(line, "cliclose") == 0 && cli_fd >= 0) {
                close(cli_fd);
                cli_fd = -1;
            } else if (strcmp(line, "stop") == 0 || strcmp(line, "start") == 0) {
                __atomic_store_n(&s_run_ask, line[2] == 'o' ? 2 : 1, __ATOMIC_RELEASE);
            } else if (strcmp(line, "clistop") == 0) {
                moy_ssh_cli_stop();
            } else if (strcmp(line, "noweb") == 0 && web_fd >= 0) {
                moy_tty_signal(web_pid, SIGINT);
                close(web_fd);
                web_fd = -1;
                web_read = 0;
                moy_tty_reap_all(MOY_TTY_WEB, 5000);
                moy_tty_hold(MOY_TTY_WEB, 0);
                printf("NOWEB\n");
                fflush(stdout);
            }
        }
        if (web_read) {
            unsigned char b[512];
            ssize_t k;
            while ((k = read(web_fd, b, sizeof b)) > 0) {
                printf("WEB out ");
                for (ssize_t i = 0; i < k; i++) {
                    printf("%02x", b[i]);
                }
                printf("\n");
            }
            fflush(stdout);
        }
        if (cli_fd >= 0) {
            unsigned char b[512];
            ssize_t k;
            while ((k = read(cli_fd, b, sizeof b)) > 0) {
                printf("CLI out ");
                for (ssize_t i = 0; i < k; i++) {
                    printf("%02x", b[i]);
                }
                printf("\n");
            }
            fflush(stdout);
        }
        if (!cli_said) {
            char why[MOY_SSH_CLI_WHY];
            int status;
            if (moy_ssh_cli_ended(why, sizeof why, &status)) {
                cli_said = 1;
                if (cli_fd >= 0) {
                    close(cli_fd);
                    cli_fd = -1;
                }
                printf("CLI end status=%d why=%s\n", status, why);
                fflush(stdout);
            }
        }
        moy_ssh_stats_t s;
        moy_ssh_stats(&s);
        s.listening = moy_ssh_run_listening();
        int now_parked = moy_ssh_run_parked();
        if (s.ended != ended || s.listening != listening || now_parked != parked) {
            ended = s.ended;
            listening = s.listening;
            parked = now_parked;
            printf("STATS ended=%u sessions=%u signed_in=%u refused=%u heap_now=%zu heap_peak=%zu "
                   "session_peak=%zu to_shell_ms=%u arena_peak=%zu pair=%d listening=%d parked=%d "
                   "face_sends=%u\n",
                   s.ended, s.sessions, s.signed_in, s.refused, s.heap_now, s.heap_peak,
                   s.session_peak, s.handshake_ms, s.arena_peak, s.pair, s.listening, parked,
                   s_face_sends);
            fflush(stdout);
        }
        usleep(20000);
    }
}
