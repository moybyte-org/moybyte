// The SSH client's side of the port (#119): what Dropbear's client half calls
// back into instead of a terminal, a process's exit, getpass() and
// ~/.ssh/known_hosts (patches/moybyte.patch's cli-*.c hunks). Only a board
// that builds the client compiles the cli-*.c files (micropython.cmake); a
// session runs stepped (cli_session_begin, then cli_session_step after each
// select over session_loop_fds), never in Dropbear's own blocking loop.
//
// THE HOST KEY. moy_ssh_cli_hostkey sees the key a host shows at its key
// exchange: the first one seen for that host and port is kept, and one that
// differs from it ends the session (dropbear_exit) before any password is
// sent.

#ifndef MOY_SSH_CLI_H
#define MOY_SSH_CLI_H

#include <stdio.h>
#include <sys/select.h>
#include <sys/types.h>

struct dropbear_progress_connection;

// The session's channel's two ends on the console's side.
#define MOY_SSH_CLI_IN 0                // what the console types, to the remote
#define MOY_SSH_CLI_OUT 1               // what the remote prints, to the console

// The terminal the session asks the remote for: the console's grid
// (native/moy_sh/moy_term.h) reads what xterm-256color's terminfo writes but
// its queries (u7) and the mouse.
#define MOY_SSH_CLI_TERM "xterm-256color"

void cli_session_begin(int sock_in, int sock_out, struct dropbear_progress_connection *progress,
                       pid_t proxy_cmd_pid);
void cli_session_step(fd_set *readfd, fd_set *writefd);

void moy_ssh_cli_exit_jump(int exitcode, const char *msg);
void moy_ssh_cli_log(int priority, const char *msg);
char *moy_ssh_cli_password(const char *prompt);
void moy_ssh_cli_hostkey(const char *host, const char *port, const char *algo,
                         const unsigned char *blob, unsigned int len);
int moy_ssh_cli_fd(int which);
void moy_ssh_cli_winsize(unsigned int *cols, unsigned int *rows);

#endif // MOY_SSH_CLI_H
