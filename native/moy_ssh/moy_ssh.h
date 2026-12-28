// moy_ssh: the console's SSH server (docs/os_2026-11/system.md section 3),
// Dropbear inside the kernel's process (README.md).
//
// THE SERVER is one task: it listens, serves one session at a time and runs
// Dropbear's session for it to the end; one that has not signed in ends at
// AUTH_TIMEOUT (port/localoptions.h). Dropbear ends a session by exiting
// its process; here that exit is a jump back to the accept loop
// (moy_ssh_exit_jump), and every allocation the session made goes with it
// (Dropbear's tracking allocator, the epoch the session ran in). A new
// connection that signs in while a session is served ends that session,
// whose client reads why on its terminal (moy_ssh.c, THE TAKEOVER); one that
// does not sign in ends nothing.
//
// THE SHELL is moy_sh's: a session's `shell` or `exec` request opens the
// stream face (native/moy_tty, the one the web terminal opens too), a pair of
// connected sockets with Dropbear's channel on one end, the face on the
// other, which runs on the face task. Its `sftp` subsystem opens that face
// as the SFTP server (native/moy_tty/moy_tty_sftp.c).
//
// SIGN-IN (docs/os_2026-11/system.md section 3): a password against the
// stored record (moy_seal_pw_check; native/moy_net/moy_seal.h's THE PASSWORD)
// or a key in authorized_keys, any user name the console's one account. The
// store's system folder holds what the server reads at every connection's
// start, so a change is in force at the next:
//   password          the record, one line; none, an empty file or a record
//                     of another form: no SSH
//   ssh               `key = value` lines, sshd_config-like: `password_auth =
//                     no` turns passwords off (keys still sign in),
//                     `from_outside = yes` serves a public address too
//   authorized_keys   OpenSSH's format, a key a line (ssh-copy-id writes it)
//   ssh_host_key      the host key, made at the first setup
//
// FROM WHERE. A connection from an address no private network holds
// (moy_ssh_near: 10/8, 172.16/12, 192.168/16, 100.64/10, 169.254/16, the
// loopback) is closed before the key exchange. A network a router or a VPN joins to the
// console's is private too, so it signs in as before; what stays out is the
// internet through a port forward, which keeps the caller's public address.
//
// TASKS. The server's task and the face's (native/moy_tty) never touch the
// store or Python: what must runs on the console's task, HOPPED there
// (moy_tty_hop) and served at the frame's tail (moy_tty_tail).
//
// THE RUN (moy_ssh_run.c): the console starts and stops the server's task
// and the server's hold on the face task (moy_tty_hold). The server's task
// is made at the first start and parks between a stop and the next start,
// never deleted (README.md, What runs where). A stop ends the session it
// serves within a second or so (moy_ssh_drop), whose client reads that the
// console closed it: the console waits meanwhile and draws no frame. Asked from a session's own command (`passwd -d` over
// SSH, inside a hop) a stop cannot wait for that session, so it stands until
// the session ends; a start asked in the same session (`passwd x` next)
// withdraws it, and the server serves on. What the session needs to finish
// (the radio, the mDNS name) stays up until the run reports the server
// parked and its face ended.

#ifndef MOY_SSH_H
#define MOY_SSH_H

#include <stddef.h>
#include <stdint.h>

#define MOY_SSH_HASH_MAX 256          // moy_seal.h's MOY_SEAL_PW_RECORD

typedef struct {
    uint32_t sessions;          // connections served
    uint32_t ended;             // connections ended, signed in or not
    uint32_t signed_in;         // commands run after a sign-in
    uint32_t refused;           // password attempts refused
    size_t heap_now;            // Dropbear's allocations now, bytes
    size_t heap_peak;           // their high-water since start
    size_t session_peak;        // the high-water of the last session alone
    uint32_t handshake_ms;      // accept to the shell's start, last session
    size_t arena_peak;          // the most of a shell's arena a session used
    int pair;                   // which kept pair the served globals are (0, 1; -1: neither)
    int listening;
} moy_ssh_stats_t;

// The server's state (PSRAM), its algorithm lists, and the host key read
// from `system_dir`/ssh_host_key or made and written there, on the calling
// task, which must be the console's: 0, or -1 with the reason logged. Again
// later: nothing more.
int moy_ssh_setup(const char *system_dir);
// A listening socket on `port`, or -1.
int moy_ssh_listen(int port);
// Serve one connection from `lfd` to its end; 0 when one was served, 1 when
// none came within `wait_ms`, -1 on an error of the listening socket.
int moy_ssh_serve_one(int lfd, int wait_ms);

void moy_ssh_stats(moy_ssh_stats_t *out);
// 1 while a connection is served, from its accept to its end (a takeover's
// sign-in beside it included): the console's question, read from any task.
int moy_ssh_in_session(void);
// 1 while the session served has signed in, the fingerprint (`SHA256:...`) of
// the key it signed in with in `fp`, "" for the password. Any task's.
#define MOY_SSH_WHO 56
int moy_ssh_who(char *fp, size_t cap);
int moy_ssh_signed(void);
int moy_ssh_near(uint32_t ip);
// The store's system folder setup was given.
const char *moy_ssh_system(void);

// Whether the session served is ended, and each after it, until it is off
// again (any task).
void moy_ssh_drop(int on);

// The run, on the console's task: serving on `port` (the face's shell set
// first, moy_tty_set_shell), 0, MOY_SSH_EADDRINUSE or MOY_SSH_ENOMEM;
// serving already, 0. The stop, whether it serves, and whether the server
// has parked with no face of its own running (true before the first start).
// The server's task's id and the face task's, 0 before they were made.
#define MOY_SSH_EADDRINUSE (-1)
#define MOY_SSH_ENOMEM (-2)
int moy_ssh_run_start(int port);
void moy_ssh_run_stop(void);
int moy_ssh_run_listening(void);
int moy_ssh_run_parked(void);
void moy_ssh_run_tasks(uintptr_t *server, uintptr_t *face);

// THE LOCK. Dropbear's allocator and globals are one set, so one role at a
// time is inside it: the server from a connection's accept to its end, the
// client from its start to its end. A connection accepted while the client
// runs is closed unanswered; a client asked to start while a session is
// served refuses (MOY_SSH_EBUSY). moy_ssh_hold is a try, never a wait.
#define MOY_SSH_SERVER 1
#define MOY_SSH_CLIENT 2
int moy_ssh_hold(int who);
void moy_ssh_let_go(int who);

// THE CLIENT (#119, moy_ssh_cli.c), where a board builds one
// (MOY_SSH_HAS_CLIENT): one outgoing session at a time on a task of its own,
// made at the first start and parked between sessions. A start connects to
// `host`:`port` as `user` (the password asked before, given here: Dropbear
// asks nothing mid-session), checks the host's key against `system_dir`'s
// known_hosts (moy_ssh_cli.h, THE HOST KEY) and opens a shell on a terminal
// of `cols` x `rows`. It answers the console's end of the session's pipe (the
// remote's output to read, the keys to write; closing it ends the session),
// or MOY_SSH_EBUSY (a session runs, out or in) or MOY_SSH_ENOMEM. The session
// runs until the remote ends it, its connection fails or moy_ssh_cli_stop;
// moy_ssh_cli_ended is then 1, with the session's last word in `why` and the
// remote's exit status in *status, until the next start. MOY_SSH_CLI_WHY
// holds the longest last word, Dropbear's "Connection to user@host:port
// exited: " ahead of the reason included.
#define MOY_SSH_EBUSY (-3)
#define MOY_SSH_CLI_WHY 256
typedef struct {
    const char *user, *host, *port, *password, *system_dir;
    unsigned cols, rows;
} moy_ssh_cli_req_t;
int moy_ssh_cli_start(const moy_ssh_cli_req_t *req);
int moy_ssh_cli_ended(char *why, size_t n, int *status);
void moy_ssh_cli_resize(unsigned cols, unsigned rows);
void moy_ssh_cli_stop(void);

void *moy_ssh_calloc(size_t n, size_t size);
void moy_ssh_free(void *p);
// A zeroed block kept until reboot (a role's state, made once): the server's
// own, not a session's (native/moy_kernel/moy_kmem.h, THE MARK).
void *moy_ssh_keep(size_t n);

#endif // MOY_SSH_H
