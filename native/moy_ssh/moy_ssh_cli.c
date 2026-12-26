// moy_ssh_cli: the SSH client (#119, moy_ssh.h's THE CLIENT) around Dropbear's
// client half, and the hooks that half calls (port/moy_ssh_cli.h). Shared by
// the board and the host harness; built only where the client is
// (micropython.cmake).
//
// A session runs on the client's own task, Dropbear's blocking loop and all,
// inside THE LOCK (moy_ssh.h): the server is idle in its accept, so the
// session globals are the client's for the session's length. What the
// server keeps across its sessions is put back at the end: its runopts (the
// client has its own), the exit and log functions, the algorithm lists (both
// roles' sessions start from the build's tables, moy_ssh_algos_reset). Every
// Dropbear allocation of the session is in an epoch of its own, freed at
// its end however it ends; an end jumps back here from wherever Dropbear
// was (moy_ssh_cli_exit_jump).

// the libc's resolver before Dropbear's headers: its fake-rfc2553.h renames
// getnameinfo where the port has none, and lwIP's netdb.h declares it
#include <netdb.h>

#include "includes.h"
#include "dbutil.h"
#include "session.h"
#include "runopts.h"
#include "dbrandom.h"
#include "dbmalloc.h"
#include "algo.h"
#include "signkey.h"

#include "moy_fs.h"
#include "moy_ssh.h"
#include "moy_ssh_cli.h"
#include "moy_tty.h"

#define CLI_EPOCH 3u
#define CLI_STACK (16 * 1024)
#define DIAL_MS 10000
#define SYS_PATH 192u
#define HOSTS_MAX (16u * 1024u)

// cli-runopts.c is not vendored: the options' definition is here, a pointer
// (port/moy_ssh_port.h) to the object made at the first start.
cli_runopts cli_opts;

enum { IDLE, STARTING, RUNNING, ENDED };

typedef struct {
    jmp_buf jmp;
    uintptr_t task;
    volatile int state;
    int sock;                   // the connection to the host, -1 before it
    int db_end;                 // Dropbear's end of the console's pipe
    volatile int stopping;
    volatile unsigned cols, rows;
    int asked;                  // the password was given to Dropbear
    int status;
    char why[MOY_SSH_CLI_WHY];
    char user[33], host[65], port[8];
    char password[129], given[129];
    char sys[SYS_PATH];
    runopts own_opts;           // the client's own (the server's stay as they are)
    runopts *server_opts;
    void (*server_exit)(int, const char *, va_list);
    void (*server_log)(int, const char *, va_list);
} cli_t;

static cli_t *c;

static int get(volatile int *p) {
    return __atomic_load_n(p, __ATOMIC_ACQUIRE);
}

static void put(volatile int *p, int v) {
    __atomic_store_n(p, v, __ATOMIC_RELEASE);
}

static void copy(char *to, size_t cap, const char *from) {
    snprintf(to, cap, "%s", from != NULL ? from : "");
}

static void said(const char *why) {
    if (c->why[0] == 0) {
        copy(c->why, sizeof c->why, why);
    }
}

// -- the connection ----------------------------------------------------------------

// A connected socket to c->host:c->port within DIAL_MS, or -1 with why.
static int dial(void) {
    struct addrinfo hints, *res = NULL;
    memset(&hints, 0, sizeof hints);
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    if (getaddrinfo(c->host, c->port, &hints, &res) != 0 || res == NULL) {
        said("the host's name does not resolve");
        return -1;
    }
    int fd = socket(res->ai_family, res->ai_socktype, res->ai_protocol);
    if (fd < 0) {
        freeaddrinfo(res);
        said("no socket");
        return -1;
    }
    fcntl(fd, F_SETFL, fcntl(fd, F_GETFL, 0) | O_NONBLOCK);
    int r = connect(fd, res->ai_addr, res->ai_addrlen);
    freeaddrinfo(res);
    if (r != 0 && errno != EINPROGRESS) {
        close(fd);
        said("the host refused the connection");
        return -1;
    }
    uint32_t t0 = moy_tty_ms();
    while (r != 0) {
        if (get(&c->stopping) || moy_tty_ms() - t0 >= DIAL_MS) {
            close(fd);
            said(get(&c->stopping) ? "stopped" : "the host did not answer");
            return -1;
        }
        fd_set w;
        FD_ZERO(&w);
        FD_SET(fd, &w);
        struct timeval tv = {0, 200000};
        if (select(fd + 1, NULL, &w, NULL, &tv) > 0) {
            int err = 0;
            socklen_t n = sizeof err;
            getsockopt(fd, SOL_SOCKET, SO_ERROR, &err, &n);
            if (err != 0) {
                close(fd);
                said("the host refused the connection");
                return -1;
            }
            r = 0;
        }
    }
    fcntl(fd, F_SETFL, fcntl(fd, F_GETFL, 0) & ~O_NONBLOCK);
    return fd;
}

// -- a session ---------------------------------------------------------------------

static void options(void) {
    memset(&c->own_opts, 0, sizeof c->own_opts);
    c->own_opts.recv_window = DEFAULT_RECV_WINDOW;
    c->own_opts.keepalive_secs = DEFAULT_KEEPALIVE;
    c->own_opts.idle_timeout_secs = DEFAULT_IDLE_TIMEOUT;
    c->own_opts.max_duration_secs = DEFAULT_MAX_DURATION;
    c->server_opts = moy_ssh_g_opts;
    moy_ssh_g_opts = &c->own_opts;

    memset(moy_ssh_g_cli_opts, 0, sizeof *moy_ssh_g_cli_opts);
    cli_opts.progname = "ssh";
    cli_opts.remotehost = c->host;
    cli_opts.remoteport = c->port;
    cli_opts.username = c->user;
    cli_opts.wantpty = 1;
    cli_opts.password_authentication = 1;
    memset(moy_ssh_g_cli_ses, 0, sizeof *moy_ssh_g_cli_ses);
}

// The server's own back, whatever the session did.
static void restore(void) {
    moy_ssh_g_opts = c->server_opts;
    _dropbear_exit = c->server_exit;
    _dropbear_log = c->server_log;
    moy_ssh_algos_reset();
    m_malloc_set_epoch(0);
}

static void run_one(void) {
    c->why[0] = 0;
    c->status = 0;
    c->asked = 0;
    c->sock = dial();
    if (c->sock >= 0) {
        c->server_exit = _dropbear_exit;
        c->server_log = _dropbear_log;
        options();
        memset(&ses, 0, sizeof ses);
        moy_ssh_algos_reset();
        m_malloc_set_epoch(CLI_EPOCH);
        _dropbear_exit = cli_dropbear_exit;
        _dropbear_log = cli_dropbear_log;
        if (setjmp(c->jmp) == 0) {
            seedrandom();
            cli_session(c->sock, c->sock, NULL, 0);
        }
        m_malloc_free_epoch(CLI_EPOCH, 1);
        restore();
        close(c->sock);
        c->sock = -1;
    }
    m_burn(c->password, sizeof c->password);
    m_burn(c->given, sizeof c->given);
    close(c->db_end);
    c->db_end = -1;
    moy_ssh_let_go(MOY_SSH_CLIENT);
}

static void cli_task(void *arg) {
    (void)arg;
    moy_tty_socks();
    for (;;) {
        while (get(&c->state) != STARTING) {
            moy_tty_nap(MOY_TTY_FOREVER);
        }
        put(&c->state, RUNNING);
        run_one();
        put(&c->state, ENDED);
    }
}

// -- the console's side (moy_ssh.h) ------------------------------------------------

int moy_ssh_cli_start(const moy_ssh_cli_req_t *req) {
    if (moy_ssh_globals() != 0) {
        return MOY_SSH_ENOMEM;
    }
    if (c == NULL) {
        c = moy_ssh_keep(sizeof *c);
        moy_ssh_g_cli_opts = moy_ssh_keep(sizeof *moy_ssh_g_cli_opts);
        moy_ssh_g_cli_ses = moy_ssh_keep(sizeof *moy_ssh_g_cli_ses);
        if (c == NULL || moy_ssh_g_cli_opts == NULL || moy_ssh_g_cli_ses == NULL) {
            return MOY_SSH_ENOMEM;
        }
        c->sock = c->db_end = -1;
    }
    int s = get(&c->state);
    if (s == STARTING || s == RUNNING || !moy_ssh_hold(MOY_SSH_CLIENT)) {
        return MOY_SSH_EBUSY;
    }
    int fds[2];
    if (moy_tty_pair(fds) != 0) {
        moy_ssh_let_go(MOY_SSH_CLIENT);
        return MOY_SSH_ENOMEM;
    }
    c->db_end = fds[0];
    copy(c->user, sizeof c->user, req->user);
    copy(c->host, sizeof c->host, req->host);
    copy(c->port, sizeof c->port, req->port != NULL ? req->port : "22");
    copy(c->password, sizeof c->password, req->password);
    copy(c->sys, sizeof c->sys, req->system_dir);
    c->cols = req->cols != 0 ? req->cols : 80;
    c->rows = req->rows != 0 ? req->rows : 24;
    put(&c->stopping, 0);
    put(&c->state, STARTING);
    if (c->task == 0) {
        c->task = moy_tty_spawn(cli_task, "moy_sshc", CLI_STACK, NULL);
        if (c->task == 0) {
            put(&c->state, IDLE);
            close(fds[0]);
            close(fds[1]);
            c->db_end = -1;
            m_burn(c->password, sizeof c->password);
            moy_ssh_let_go(MOY_SSH_CLIENT);
            return MOY_SSH_ENOMEM;
        }
    } else {
        moy_tty_poke(c->task);
    }
    return fds[1];
}

int moy_ssh_cli_ended(char *why, size_t n, int *status) {
    int s = c != NULL ? get(&c->state) : IDLE;
    if (s == STARTING || s == RUNNING) {
        return 0;
    }
    if (why != NULL && n > 0) {
        copy(why, n, c != NULL ? c->why : "");
    }
    if (status != NULL) {
        *status = c != NULL ? c->status : 0;
    }
    return 1;
}

void moy_ssh_cli_resize(unsigned cols, unsigned rows) {
    if (c == NULL || cols == 0 || rows == 0) {
        return;
    }
    c->cols = cols;
    c->rows = rows;
    if (get(&c->state) == RUNNING) {
        // the session's loop sends it at its next turn (cli_sessionloop)
        moy_ssh_g_cli_ses->winchange = 1;
    }
}

void moy_ssh_cli_stop(void) {
    if (c == NULL) {
        return;
    }
    put(&c->stopping, 1);
    int fd = c->sock;
    if (fd >= 0 && get(&c->state) == RUNNING) {
        // the session's read fails, and its exit jumps back to run_one
        shutdown(fd, SHUT_RDWR);
    }
}

// -- the hooks Dropbear calls (port/moy_ssh_cli.h) ---------------------------------

void moy_ssh_cli_exit_jump(int exitcode, const char *msg) {
    said(msg);
    c->status = exitcode != 0 ? exitcode : moy_ssh_g_cli_ses->retval;
    longjmp(c->jmp, 1);
}

void moy_ssh_cli_log(int priority, const char *msg) {
    (void)priority;
    printf("SSH-CLI %s\n", msg);
}

// The password asked before the session, once: asked again, the host refused
// it, and the session ends saying so rather than sending it twice.
char *moy_ssh_cli_password(const char *prompt) {
    (void)prompt;
    if (c->asked || c->password[0] == 0) {
        said(c->asked ? "Permission denied: the host refused the password"
                      : "Permission denied: no password given");
        return NULL;
    }
    c->asked = 1;
    memcpy(c->given, c->password, sizeof c->given);
    return c->given;
}

int moy_ssh_cli_fd(int which) {
    (void)which;
    return c->db_end;
}

void moy_ssh_cli_winsize(unsigned int *cols, unsigned int *rows) {
    *cols = c->cols;
    *rows = c->rows;
}

// -- THE HOST KEY (port/moy_ssh_cli.h): known_hosts in the system folder ------------
//
// One line a host: `host port fingerprint`, the fingerprint OpenSSH's
// SHA256 form. Read and written on the console's task, as the server's own
// files are.

typedef struct {
    const char *host, *port, *fp;
    int found;                  // 1 the same key, -1 another one, 0 none
    int line;                   // the host's line in the file, from 1
    char other[80];
    int wrote;
} hosts_t;

static void hosts_here(void *arg) {
    hosts_t *h = arg;
    char path[SYS_PATH + 16];
    snprintf(path, sizeof path, "%s/known_hosts", c->sys);
    moy_buf_t b = {0};
    int entered = moy_vol_gate_enter(path);
    int r = moy_fs_read_file(path, HOSTS_MAX, &b);
    const char *t = r == 0 ? (const char *)b.p : "";
    size_t n = r == 0 ? b.n : 0;
    size_t hn = strlen(h->host), pn = strlen(h->port);
    const char *end = t + n;
    while (t < end && h->found == 0) {
        const char *nl = memchr(t, '\n', end - t);
        const char *e = nl != NULL ? nl : end;
        h->line++;
        if ((size_t)(e - t) > hn + pn + 2 && memcmp(t, h->host, hn) == 0 && t[hn] == ' '
                && memcmp(t + hn + 1, h->port, pn) == 0 && t[hn + 1 + pn] == ' ') {
            const char *f = t + hn + pn + 2;
            size_t fn = e - f;
            h->found = fn == strlen(h->fp) && memcmp(f, h->fp, fn) == 0 ? 1 : -1;
            snprintf(h->other, sizeof h->other, "%.*s", (int)(fn < 79 ? fn : 79), f);
        }
        t = nl != NULL ? nl + 1 : end;
    }
    if (h->found == 0 && (r == 0 || r == ENOENT)) {     // else hosts nobody could read
        size_t add = hn + pn + strlen(h->fp) + 3;
        size_t have = r == 0 ? b.n : 0;
        char *all = moy_ssh_calloc(1, have + add + 1);
        if (all == NULL) {
            moy_vol_gate_leave(entered);
            moy_buf_free(&b);
            return;
        }
        if (have != 0) {
            memcpy(all, b.p, have);
        }
        snprintf(all + have, add + 1, "%s %s %s\n", h->host, h->port, h->fp);
        h->wrote = all != NULL && moy_fs_publish(path, all, have + add) == 0;
        moy_ssh_free(all);
    }
    moy_vol_gate_leave(entered);
    if (r == 0) {
        moy_buf_free(&b);
    }
}

void moy_ssh_cli_hostkey(const char *host, const char *port, const char *algo,
                         const unsigned char *blob, unsigned int len) {
    (void)algo;
    char *fp = sign_key_fingerprint(blob, len);
    hosts_t h = {host, port, fp, 0, 0, {0}, 0};
    moy_tty_hop(hosts_here, &h);
    if (h.found < 0) {
        // Named as the shell sees the system folder (/etc), so the line to
        // delete is the one the message names.
        char why[MOY_SSH_CLI_WHY];
        snprintf(why, sizeof why, "the host key of %s changed (%s): delete line %d of "
                 "/etc/known_hosts to trust the new one", host, fp, h.line);
        m_free(fp);
        dropbear_exit("%s", why);
    }
    if (h.found == 0) {
        char note[160];
        int k = snprintf(note, sizeof note, "\r\nssh: %s's host key %s %s\r\n", host, fp,
                         h.wrote ? "kept in known_hosts" : "(not kept: the store refused it)");
        if (k > 0) {
            // to the console's screen, ahead of the session's own output
            (void)!write(c->db_end, note, (size_t)k < sizeof note ? (size_t)k : sizeof note - 1);
        }
    }
    m_free(fp);
}
