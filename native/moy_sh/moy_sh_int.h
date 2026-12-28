// moy_sh_int.h: what the session (moy_sh.c), the OS layer (moy_sh_sys.c) and
// the built-ins (moy_sh_cmds.c) share. Not a public interface.

#ifndef MOY_SH_INT_H
#define MOY_SH_INT_H

#include <setjmp.h>
#include <stddef.h>

#include "moy_sh.h"
#include "moy_sh_arena.h"
#include "moy_sh_g.h"

#define MOY_SH_KIDS_MAX 48              // children not yet waited for
#define MOY_SH_PATH_MAX 512
#define MOY_SH_FIRST_CHILD 100000       // a child's pid: never a real process's

// A child the session is running: its frame sits on the C stack in
// moy_sh_fork while the child runs below it.
struct moy_sh_fork_frame {
    struct moy_sh_fork_frame *up;
    jmp_buf done;
    void *snap;
    size_t snap_n;
    int pid;
    int wstatus;                        // its wait status, set at its exit
    int bound;                          // a background program it spawned
    int bg;
};

struct moy_sh {
    moy_sh_host_t host;
    void *mem;                          // the arena's bytes, from host.alloc
    size_t mem_n;                       // and their count
    moy_sh_arena_t *arena;
    int oom;                            // the arena refused a block during this run
    struct moy_sh_globals *g;

    char *pending;                      // what MOY_SH_MORE holds
    size_t pending_n, pending_cap;
    size_t cmd_start;                   // where in it the running line began

    // a question asked (moy_sh_ask): the line that asked, run again with the
    // lines typed to its questions so far as their answers, in order
    char *ask_line;
    char ask_prompt[MOY_SH_ASK_MAX];
    int ask_flags;                      // the question's MOY_SH_ASK_* flags
    char *ask_about;                    // which question it is
    char *answers[MOY_SH_ANSWERS];      // zeroed when the line asks no more
    char *abouts[MOY_SH_ANSWERS];       // the question each was typed to
    int nanswers;
    int next_answer;                    // the one moy_sh_answer gives next this run
    int asked;                          // asked during this run
    int no_questions;                   // moy_sh_set_questions(s, 0)

    jmp_buf run_jb;                     // the session's own exit
    int status;
    int exited;
    int interrupt;                      // an interrupt not yet delivered

    struct moy_sh_fork_frame *forks;
    union moy_sh_pblk *pblocks;         // the process blocks held (moy_sh_palloc)
    int next_pid;
    // children not yet waited for, each its parent's (a subshell's own are
    // dropped when it exits): `host` marks a background program the host
    // runs, whose status is asked for; the others have run to their end
    struct moy_sh_kid { int pid, ppid, wstatus, host; } kids[MOY_SH_KIDS_MAX];
    int nkids;
    struct job *fg;                     // the job a blocking wait is for

    struct builtincmd *roles;           // the host's service commands
    int nroles;

    char home[MOY_SH_HOME_MAX];         // the session's home, whose .ssh is /etc's

    void *app_arg;                      // what a command hands the app it opens, for
                                        // the length of host.app (moy_sh_ssh_req_t)
};

// The ssh command's request to the ssh app (moy_sh_ssh.c), on the command's
// stack while the app opens. The app takes the radio's hold (`held`: the
// command has one) only when it opens (`took`); else it stays the command's,
// let go at its end.
typedef struct {
    const char *user, *host, *port, *password;
    int held, took;
} moy_sh_ssh_req_t;

// Nonzero where the board links the SSH client (moy_sh_ssh.c); weak in its
// callers, which an image without moy_sh_ssh.c leaves NULL.
int moy_sh_ssh_here(void);

// The session running now (set for the length of a call into the shell).
#define moy_sh_cur (moy_sh_g->sess)

int moy_sh_shcmd(int argc, char **argv);
int moy_sh_rolecmd(int argc, char **argv);

// The index in kids of the running process's child `pid`, or -1.
int moy_sh_kid(int pid);

// A block of the host's heap (moy_sh_halloc) outlives the process that took
// it: descriptors, pipes and their spills, the session's own buffers. A
// built-in's working memory is a process block (moy_sh_palloc, moy_sh.c),
// freed with its process if the built-in does not get to free it.
void *moy_sh_halloc(size_t n);
void moy_sh_hfree(void *p);
void *moy_sh_palloc(size_t n);
void moy_sh_pfree(void *p);
// A process block's END: called with it as it goes, by moy_sh_pfree or by its
// process's end, so what it holds outside the session goes on every way out.
void moy_sh_pend(void *p, void (*end)(void *p));
// The kernel's clock off a board, microseconds since boot: a harness's
// stand-in (host/net_fake.c), weak, so a build that links none reads the
// machine's monotonic clock (moy_sh_cmds.c's uptime and ping).
long long moy_sh_now_us(void);

// The OS layer: the terminal descriptors a session starts with, a fork's
// references and a process's exit.
void moy_sh_sys_start(moy_sh_t *s);
void moy_sh_sys_fork(moy_sh_t *s);
void moy_sh_sys_exit(moy_sh_t *s);
void moy_sh_sys_end(moy_sh_t *s);
// An absolute, normalised shell path for `path` against the working folder.
int moy_sh_path(const char *path, char *out, size_t cap);
// The store path a shell path names, or NULL for a virtual one.
const char *moy_sh_store_path(const char *abs, char *out, size_t cap);

// The store's change `op` on shell path `path` (and `to`), where the store
// may be touched: 0 or an errno (moy_sh_cmds.c).
enum { MOY_SH_V_MKDIR, MOY_SH_V_RMDIR, MOY_SH_V_REMOVE, MOY_SH_V_RENAME };
int moy_sh_vol_op(int op, const char *path, const char *to);

// The C core built-ins (moy_sh_cmds.c) and their lookup.
const struct builtincmd *moy_sh_core_builtin(const char *name);
int moy_sh_core_names(moy_sh_ent_fn fn, void *arg, const char *prefix);

// Fail the running built-in: what it printed so far flushed, then its message
// (naming the command) and a newline on stderr; answers 1.
int moy_sh_fail(const char *fmt, ...);

#endif // MOY_SH_INT_H
