// moy_sh_ssh: the `ssh` app (moy_sh_app.h), the SSH client's session
// (native/moy_ssh/moy_ssh.h, THE CLIENT) in front of the face, #119.
//
// The `ssh` command (moy_sh_cmds.c) asks the password, holds the radio and
// resolves the host as ping does, then opens the app with its request in the
// session (moy_sh_ssh_req_t, s->app_arg), and the app starts the session:
// what the remote prints goes to the app's screen each frame, the keys typed
// go to the remote, a resize to its terminal. The radio's hold is the app's
// once it opens and let go at its close. When the session ends its last
// word stays on the screen until a key closes the app.
//
// The client is moy_ssh's, where a board builds it (a board with PSRAM): on
// any other the app table leaves this app out (moy_sh_app.c), so the image
// takes none of it, the client's calls here are weak and absent, and the
// command says so before asking anything.

#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#include "moy_sh.h"
#include "moy_sh_app.h"
#include "moy_sh_int.h"

#if defined(__has_include)
#if __has_include("moy_ssh.h")
#include "moy_ssh.h"
#define SSH_CLIENT 1
#pragma weak moy_ssh_cli_start
#pragma weak moy_ssh_cli_ended
#pragma weak moy_ssh_cli_resize
#pragma weak moy_ssh_cli_stop
#endif
#endif
#ifndef SSH_CLIENT
#define SSH_CLIENT 0
#endif
#ifndef MOY_SSH_CLI_WHY
#define MOY_SSH_CLI_WHY 1           // no client: no last word to hold
#endif

int moy_wifi_shell_hold(int on);
#pragma weak moy_wifi_shell_hold

#define READ_MAX 2048                   // a frame's reading of the remote's output

int moy_sh_ssh_here(void) {
#if SSH_CLIENT
    return moy_ssh_cli_start != NULL;
#else
    return 0;
#endif
}

typedef struct {
    int fd;                             // the console's end of the session, -1 once closed
    int ended;                          // the session's end is on the screen
    int held;                           // the radio's hold, the command's until the open
    int cols, rows;
} ssh_t;

static void hold_here(void *arg) {
    int *on = arg;
    if (moy_wifi_shell_hold != NULL) {
        moy_wifi_shell_hold(*on);
    }
}

static void let_go(moy_sh_app_t *a) {
    int off = 0;
    moy_sh_hop(moy_sh_app_session(a), hold_here, &off);
}

static void say(moy_sh_app_t *a, const char *why) {
    moy_sh_fd_write(moy_sh_app_session(a), 2, why, strlen(why));
}

static int ssh_open(moy_sh_app_t *a, void *v, int argc, char **argv) {
    (void)argc;
    (void)argv;
    ssh_t *st = v;
    st->fd = -1;
    moy_sh_t *s = moy_sh_app_session(a);
    moy_sh_ssh_req_t *want = s->app_arg;
    s->app_arg = NULL;                  // the command's stack: read once
    if (want == NULL) {                 // opened by name, not by the command
        say(a, "usage: ssh [-p PORT] USER@HOST[:PORT]\n");
        return 2;
    }
    moy_sh_app_size(a, &st->cols, &st->rows);
    int fd = -1;
#if SSH_CLIENT
    // the store's system folder, where known_hosts is kept (the shell's /etc)
    char etc[192];
    snprintf(etc, sizeof etc, "%s%s", s->host.root != NULL ? s->host.root : "",
             s->host.etc != NULL ? s->host.etc : "");
    moy_ssh_cli_req_t req = {want->user, want->host, want->port, want->password, etc,
                             (unsigned)st->cols, (unsigned)st->rows};
    fd = moy_ssh_cli_start(&req);
#endif
    if (fd < 0) {
#if SSH_CLIENT
        // EBUSY: a session served, or the last one out still ending
        say(a, fd == MOY_SSH_EBUSY ? "ssh: another SSH session runs on this console\n"
                                   : "ssh: out of memory\n");
#endif
        return 1;
    }
    fcntl(fd, F_SETFL, fcntl(fd, F_GETFL, 0) | O_NONBLOCK);
    // the remote's pty made each new line already: a bare line feed is a
    // full-screen program's move down, its column kept (LNM off)
    static const char raw_lf[] = "\x1b[20l";
    moy_sh_app_writen(a, raw_lf, sizeof raw_lf - 1);
    st->fd = fd;
    st->held = want->held;
    want->took = 1;
    return 0;
}

static int ssh_keys(moy_sh_app_t *a, void *v, const char *p, size_t n) {
    (void)a;
    ssh_t *st = v;
    if (st->ended) {
        return MOY_SH_APP_END;
    }
    while (n > 0) {
        ssize_t k = write(st->fd, p, n);
        if (k <= 0) {
            break;                      // the session is going: its end shows next frame
        }
        p += k;
        n -= (size_t)k;
    }
    return MOY_SH_APP_GO;
}

// A resize: the new size goes to the remote's terminal, which draws again.
static void ssh_draw(moy_sh_app_t *a, void *v) {
    ssh_t *st = v;
    int cols, rows;
    moy_sh_app_size(a, &cols, &rows);
    if (cols != st->cols || rows != st->rows) {
        st->cols = cols;
        st->rows = rows;
#if SSH_CLIENT
        moy_ssh_cli_resize((unsigned)cols, (unsigned)rows);
#endif
    }
}

static int ssh_tick(moy_sh_app_t *a, void *v, uint32_t ms) {
    (void)ms;
    ssh_t *st = v;
    if (st->ended) {
        return 0;
    }
    char b[READ_MAX];
    ssize_t k = read(st->fd, b, sizeof b);
    if (k > 0) {
        moy_sh_app_writen(a, b, (size_t)k);
        return 1;
    }
    char why[MOY_SSH_CLI_WHY] = "";
    int status = 0;
#if SSH_CLIENT
    if (!moy_ssh_cli_ended(why, sizeof why, &status)) {
        return 0;
    }
#endif
    char line[MOY_SSH_CLI_WHY + 64];    // the last word whole, in its brackets
    int n = status != 0
        ? snprintf(line, sizeof line, "\r\n[ssh: %s, status %d; a key closes this]\r\n",
                   why[0] ? why : "the session ended", status)
        : snprintf(line, sizeof line, "\r\n[ssh: %s; a key closes this]\r\n",
                   why[0] ? why : "the session ended");
    moy_sh_app_writen(a, line, n > 0 && (size_t)n < sizeof line ? (size_t)n : 0);
    st->ended = 1;
    return 1;
}

static void ssh_close(moy_sh_app_t *a, void *v) {
    ssh_t *st = v;
#if SSH_CLIENT
    if (!st->ended) {
        moy_ssh_cli_stop();
    }
#endif
    if (st->fd >= 0) {
        close(st->fd);
        st->fd = -1;
    }
    if (st->held) {
        let_go(a);
    }
}

static const char *const SSH_KEYS[] = {"Ctrl-C", "\x03", "Tab", "\t", "Esc", "\x1b", NULL};

const moy_sh_app_ops_t moy_sh_ssh_app = {
    .name = "ssh",
    .state = sizeof(ssh_t),
    .full = 1,
    .text = 1,
    .keys = SSH_KEYS,
    .open = ssh_open,
    .keys_in = ssh_keys,
    .draw = ssh_draw,
    .tick = ssh_tick,
    .close = ssh_close,
};
