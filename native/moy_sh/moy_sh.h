// moy_sh: the terminal's shell, C at kernel level (docs/os_2026-11/system.md
// section 1), derived from dash (dash/, UPSTREAM.md).
//
// A SESSION is one shell: its state in one arena (moy_sh_arena.h), its
// terminal the host's `out`, its files the store's (moy_vol, under the host's
// `root`), its processes the host's. A face (the screen's renderer, the serial
// face) owns a session and feeds it text: moy_sh_run takes what was typed,
// runs every complete command in it and answers MOY_SH_MORE while a command
// goes on past it (an open `if`, a quote, a here-document), so the face shows
// the continuation prompt and sends the next line. Commands run to completion
// inside the call; the host's `poll` is how a run is interrupted (Ctrl-C).
//
// THE FORK. There is no fork, exec or signal in the kernel. Where dash forks,
// the shell asks the OS for a process: moy_sh_fork saves the arena, runs the
// child on the same stack and, when it exits, puts the arena back, so the
// child's variables, folder and descriptors are gone exactly as a real fork's
// would be, and answers its pid. A pipeline's stages therefore run one after
// another, each writing a pipe the next reads: 1 MB of memory
// (MOY_SH_PIPE_MEM), 4 KB on a board without PSRAM, past which the stream
// goes on in a file of the store (moy_sh_sys.c, PIPE_R); a command
// substitution is a child whose output the parent reads.
// Where dash execs, the shell asks the host to spawn the program (`spawn`):
// an installed command (`type: "command"`) by its name on the PATH (/bin) or
// as `<id>/<name>`. In the background (`&`) a spawned program is a process of
// its own: its pid is the job's, `jobs`, `fg`, `wait` and `kill` reach it
// through the host. Shell code in the background runs before the prompt
// returns.
//
// BUILT-INS are dash's own (cd, echo, test, printf, read, set, export, jobs,
// kill, ...), the C core over the kernel's tables and the store
// (moy_sh_cmds.c: the file commands, ps, free, df, log, date, sleep, ...;
// ifconfig, nslookup, ping and ssh over the kernel's station and lwIP,
// moy_net.h)
// and the commands of the console's services (`roles`), which the host serves
// (`role`) and refuses with "needs the console" while the VM is stopped.
//
// TASKS. A session runs on one task at a time; the running session is that
// task's (`moy_sh_g` is thread-local), so the screen's and the serial face's
// sessions on the console's task and an SSH session on its own run side by
// side. What touches the files tree or crosses the door goes through the
// host's `hop` (moy_sh_hop). A board's faces run a line on a stack of the
// session's own (the host's `runner`, moy_sh_board.h), so a command that
// waits on the console parks its run and the console's frame goes on.
//
// MEMORY. The session's record and its arena come from the host's `alloc`
// (PSRAM on a board) at moy_sh_new; a pipe's buffer, a file's chunk and a
// fork's snapshot come from it while a run needs them and go back after.
// Nothing here is .bss but the running (or parked) session's pointer.

#ifndef MOY_SH_H
#define MOY_SH_H

#include <stddef.h>
#include <stdint.h>

#define MOY_SH_DONE 0                   // every command ran; show the prompt
#define MOY_SH_MORE 1                   // a command goes on: show PS2, send more
#define MOY_SH_EXIT 2                   // the shell exited (moy_sh_status)
#define MOY_SH_BUSY 3                   // a face's run parked: it ends later (moy_sh_board.h)

#define MOY_SH_NOT_FOUND (-1)           // spawn/role: no such command
#define MOY_SH_NEEDS_VM (-2)            // role: the VM is stopped

#define MOY_SH_PIPE_MAX (1024u * 1024u)  // a pipe's memory, with PSRAM
#define MOY_SH_SPILL_MAX (4u * 1024u * 1024u)  // a pipe's file past its memory
#define MOY_SH_FILE_MAX (4u * 1024u * 1024u)  // a file read or written whole
#define MOY_SH_CHUNK 1024u              // a file's read or write to the store

typedef struct moy_sh moy_sh_t;

// One process for `ps`: pid, its parent's (0 none), its kind and state
// ("app", "service", "command", ...; "running", "exited", ...), its name,
// and what the task manager measures of it.
typedef struct {
    int pid, ppid;
    const char *kind, *state, *name;
    uint32_t mem;                       // bytes, 0 unknown
    int32_t cpu;                        // per mille of a core over the last second, -1 unknown
} moy_sh_ps_t;

typedef int (*moy_sh_ps_fn)(void *arg, const moy_sh_ps_t *p);
typedef int (*moy_sh_ent_fn)(void *arg, const char *name, int is_dir, uint32_t size);

typedef struct {
    void *ctx;
    // memory for the session and its run (PSRAM on a board)
    void *(*alloc)(void *ctx, size_t n);
    void (*free)(void *ctx, void *p);
    // the terminal: stream 1 is stdout, 2 stderr
    void (*out)(void *ctx, int stream, const char *p, size_t n);
    // nonzero stops the running command, as Ctrl-C (may be NULL)
    int (*poll)(void *ctx);
    // the files tree: absolute shell paths resolve under `root` ("" on a board)
    const char *root;
    // the folder (a path of the tree) /etc names: the console's system/, its
    // documents as /etc holds a Unix system's; /etc/dropbear, /.ssh and the
    // session's home's .ssh (moy_sh_go_home) name it too, where ssh-copy-id
    // puts a key (an older one for a Dropbear server, a current one for any)
    // (may be NULL: none)
    const char *etc;
    // virtual files: /dev/<name>, /proc/... and the root's own names. read
    // answers 0 with the bytes (from `alloc`), an errno otherwise (ENOENT: not
    // virtual); list answers ENOENT for a folder it does not serve.
    int (*vread)(void *ctx, const char *path, char **p, size_t *n);
    int (*vwrite)(void *ctx, const char *path, const char *p, size_t n);
    int (*vlist)(void *ctx, const char *dir, moy_sh_ent_fn fn, void *arg);
    // installed commands: 1 when one is named `name` (the PATH's /bin)
    int (*lookup)(void *ctx, const char *name);
    // run one; foreground answers its exit status, MOY_SH_NOT_FOUND or
    // MOY_SH_NEEDS_VM; background (`bg`) answers 0 and its pid
    int (*spawn)(void *ctx, moy_sh_t *s, int argc, char **argv, int bg, int *pid);
    // a process's state: 0 running, 1 exited (*code its wait status), -1 none
    int (*status)(void *ctx, int pid, int *code);
    int (*kill)(void *ctx, int pid, int sig);
    int (*procs)(void *ctx, moy_sh_ps_fn fn, void *arg);
    // the console's service commands, NULL-terminated, and their server
    const char *const *roles;
    int (*role)(void *ctx, moy_sh_t *s, int argc, char **argv);
    // which of the `n` service commands `names` this host serves: out[i]
    // set to 0 for each it does not (`help` lists the rest); NULL, every one
    void (*serves)(void *ctx, int n, const char *const *names, unsigned char *out);
    // memory and storage figures for free and df; reboot, which returns only
    // where `force` is 0 and the console could not save what is open: its
    // names in `left`
    int (*mem)(void *ctx, uint32_t out[6]);  // internal total/free, PSRAM total/free, heap total/free
    int (*df)(void *ctx, const char *path, uint64_t *total, uint64_t *free);
    void (*reboot)(void *ctx, int force, char *left, size_t cap);
    // block for `ms` milliseconds (sleep); the poll is called between
    void (*sleep_ms)(void *ctx, int ms);
    // the log, for `log`/`dmesg`: write its lines (or one process's) to `fd`
    int (*log)(void *ctx, moy_sh_t *s, int fd, const char *name, int follow);
    // a text app put in front of the face (moy_sh_app.h; argv[0] names it),
    // from inside the run of its command: 0 it opened and shows when the
    // line's run ends, an exit status where it would not, MOY_SH_NOT_FOUND
    // where the face has no screen (may be NULL: none)
    int (*app)(void *ctx, moy_sh_t *s, int argc, char **argv);
    // the terminal's input for a command reading it: up to n bytes, 0 at its
    // end (may be NULL: a terminal reads end of file)
    long (*in)(void *ctx, void *buf, size_t n);
    // run fn(arg) where the files tree and the door may be touched, and wait
    // for it (may be NULL: on the calling task). A face whose session runs on
    // a task of its own hops to the console's (the stream face, native/moy_tty);
    // a hop from that task runs in place.
    void (*hop)(void *ctx, void (*fn)(void *arg), void *arg);
    // the terminal's size, for a command that lays out a screenful
    // (neofetch): its columns and rows, 0 rows where it has no height (may
    // be NULL: 80 columns, no height)
    void (*size)(void *ctx, int *cols, int *rows);
    // the board's runner (moy_sh_board.h): the record of the session's own
    // stack, its runs' (may be NULL: a run is the calling task's)
    struct moy_sh_runner *runner;
    // the question a line asked is over (moy_sh_ask): its last run asked
    // nothing, Ctrl-C dropped it, or the session ends; what the asker kept
    // for the line's runs goes (may be NULL)
    void (*unask)(void *ctx, moy_sh_t *s);
} moy_sh_host_t;

// A session over `arena` bytes; NULL when the host's alloc refuses. `host` is
// copied. The shell starts in `cwd` with $HOME `home`, interactive.
moy_sh_t *moy_sh_new(const moy_sh_host_t *host, size_t arena, const char *home,
                     const char *cwd);

// The first of `dirs` (NULL-terminated) that is a folder becomes the
// session's home and its working folder: its index, or -1 when none is (the
// session stays where it was). A home's `.ssh` is the host's `etc`, as `/.ssh` is.
#define MOY_SH_HOME_MAX 96
int moy_sh_go_home(moy_sh_t *s, const char *const *dirs);

// `dir` (a folder) made the session's home, its working folder untouched: 0,
// or -1 when it is not one (the home stays as it was).
int moy_sh_set_home(moy_sh_t *s, const char *dir);

// The session's working folder made `dir` (a folder of its tree, its home
// untouched): 0, or -1 when it is not one (the session stays where it was).
int moy_sh_cd(moy_sh_t *s, const char *dir);

// Whether `path` (a shell path) is a folder of the session's tree.
int moy_sh_is_dir(moy_sh_t *s, const char *path);

// The bytes the session took from its host's `alloc` (its record, its arena,
// its service commands, a held line): what moy_sh_free gives back.
size_t moy_sh_held(const moy_sh_t *s);

// The folder /etc names from now on (`etc` outlives the session).
void moy_sh_set_etc(moy_sh_t *s, const char *etc);
void moy_sh_free(moy_sh_t *s);

// Feed `n` bytes the face read (a line, its newline included). Answers
// MOY_SH_DONE, MOY_SH_MORE or MOY_SH_EXIT.
int moy_sh_run(moy_sh_t *s, const char *text, size_t n);
// Ctrl-C at the prompt: drop what MOY_SH_MORE was holding.
void moy_sh_cancel(moy_sh_t *s);
// $? after the last command, or the exit status after MOY_SH_EXIT.
int moy_sh_status(const moy_sh_t *s);

// A QUESTION, asked from inside a host callback (the door's first run of a
// command nobody consented to, runtime/shell/sh_door.py; pkg's licence,
// password and install questions, runtime/shell/sh_roles.py): the rest of
// the line is dropped, the prompt shows `prompt` in place of PS1, and the
// next text moy_sh_run takes is its answer, with which the line that asked
// runs again (the whole line: dash parses a line as one command, so what ran
// on it before the question runs again too). A line that asks again keeps
// every answer typed to it, and in each run moy_sh_answer gives them back
// one a call, each only to the question it was typed to, `about` naming it
// (NULL: its prompt): two asked alike are told apart by it, and a question
// an earlier run settled leaves its answer to nobody. So the line's run reaches its
// next question with its earlier ones answered. What such a run writes to
// the terminal before it takes its last answer was shown by the run before
// it and is not shown again; what it writes to a file it writes. Once a run
// of the line asks nothing, its answers are zeroed and freed and the host's
// `unask` hears it, so an asker may keep its work (pkg's checked download)
// from run to run of one line and no longer. A face asks nothing of its
// own, and needs no keys while a run goes on. moy_sh_cancel drops the
// question and the answers. 0, or -1 with no run, MOY_SH_ANSWERS answers
// held, or questions off (moy_sh_set_questions).
//
// A SECRET question (MOY_SH_ASK_SECRET, the console's password): while it
// waits, a face shows its answer as it is typed by none of its characters
// (the screen face a `*` each, the stream face nothing), keeps it from its
// history and offers no completion; Enter echoes the prompt alone.
#define MOY_SH_ASK_MAX 64
#define MOY_SH_ANSWERS 8
#define MOY_SH_ASK_SECRET 1
int moy_sh_ask(moy_sh_t *s, const char *prompt, int flags, const char *about);
// The next answer this run's line holds that was typed to the question
// `about`, without its newline (NULL: none, and the run's writes show again).
const char *moy_sh_answer(moy_sh_t *s, const char *about);
// Whether a question waits for its answer, and whether one that is secret
// (MOY_SH_ASK_SECRET).
int moy_sh_asking(const moy_sh_t *s);
int moy_sh_asking_secret(const moy_sh_t *s);
// Whether this run is replaying its line's answers (moy_sh_answer has more
// to give): its writes to the terminal are dropped.
int moy_sh_replaying(const moy_sh_t *s);
// Whether the session asks questions: on for a new session; a face whose
// commands read their answers from their stdin (a stream with no terminal:
// `ssh host pkg ...`) turns them off, and moy_sh_ask refuses.
void moy_sh_set_questions(moy_sh_t *s, int on);

// Ctrl-C while a host callback runs (a role command waiting): the host's
// poll asked, and an interrupt it answers kept, so the rest of the line is
// dropped when the callback returns, as after a built-in's.
int moy_sh_interrupted(moy_sh_t *s);

// The prompt to show now (PS1, or PS2 after MOY_SH_MORE), expanded, into out.
size_t moy_sh_prompt(moy_sh_t *s, int more, char *out, size_t cap);
// What a face writes before the prompt (or the line it echoes) where the
// output's last line has no newline: a reversed `%` and the newline, as
// zsh's mark, so the prompt starts its own line (moy_sh_face.c, moy_tty.c).
#define MOY_SH_NO_NEWLINE "\x1b[0;7m%\x1b[0m\n"

// A spawned program's or a role command's standard streams, while `spawn` or
// `role` runs: fd 0 reads, 1 and 2 write, through the session's descriptors.
long moy_sh_fd_read(moy_sh_t *s, int fd, void *buf, size_t n);
long moy_sh_fd_write(moy_sh_t *s, int fd, const void *buf, size_t n);

// A spawned program's files (a WASI command's, native/moy_wasm/moy_wasi.h),
// while `spawn` runs: the session's descriptors and its files tree as a C
// built-in reaches them, each call entering the session. A path is a shell
// path, absolute or against the session's folder. An answer below 0 is minus
// an errno value; a descriptor the program opens is its until it closes it.
#define MOY_SH_O_READ 1
#define MOY_SH_O_WRITE 2
#define MOY_SH_O_CREAT 4
#define MOY_SH_O_TRUNC 8
#define MOY_SH_O_EXCL 16
#define MOY_SH_O_APPEND 32
int moy_sh_fd_open(moy_sh_t *s, const char *path, int flags);
int moy_sh_fd_close(moy_sh_t *s, int fd);
// The new offset; `whence` 0 from the start, 1 from here, 2 from the end.
int64_t moy_sh_fd_seek(moy_sh_t *s, int fd, int64_t at, int whence);
// What `fd` is (*size a file's bytes): a terminal or /dev/null, a pipe's end,
// a file.
#define MOY_SH_FD_TERM 1
#define MOY_SH_FD_PIPE 2
#define MOY_SH_FD_FILE 3
int moy_sh_fd_what(moy_sh_t *s, int fd, uint32_t *size);
// A folder made, a file or an empty folder removed, a name moved: 0 or an errno.
int moy_sh_mkdir_at(moy_sh_t *s, const char *path);
int moy_sh_remove_at(moy_sh_t *s, const char *path);
int moy_sh_rename_at(moy_sh_t *s, const char *from, const char *to);
// The exported variables, `NAME=value` each, until fn answers nonzero: 0 or fn's answer.
int moy_sh_environ(moy_sh_t *s, int (*fn)(void *arg, const char *kv), void *arg);

// A variable's value (NULL unset) and setting one.
const char *moy_sh_getvar(moy_sh_t *s, const char *name);
void moy_sh_setvar(moy_sh_t *s, const char *name, const char *value);
const char *moy_sh_cwd(moy_sh_t *s);

// Names for completion: the built-ins (dash's, the C core's, the roles')
// starting with `prefix`, until fn answers nonzero; the face completes paths.
int moy_sh_complete(moy_sh_t *s, const char *prefix, moy_sh_ent_fn fn, void *arg);
// TAB (moy_sh_cands.c, every face's): the word left of the caret at `col` of
// `line`, and the names it completes to, sorted and each once: a command's
// name (moy_sh_complete) where the word is one, else a path's from its folder
// (the working folder for a bare word), each carrying the folder as typed, a
// folder's with its slash. `buf`/`cap` are the caller's, for the names'
// bytes; answers how many.
#define MOY_SH_CANDS_MAX 512
typedef struct {
    char *buf;
    size_t cap, used;
    const char *names[MOY_SH_CANDS_MAX];
    int n;
    size_t start;               // where the word begins in the line
    size_t word_n;              // its bytes
    size_t stem_n;              // its folder's bytes, which every name carries
    char word[256];
    char stem[256];
    const char *prefix;
    int listing;
} moy_sh_cands_t;
int moy_sh_cands(moy_sh_t *s, const char *line, size_t col, moy_sh_cands_t *a);
// The bytes every name shares from its start.
static inline size_t moy_sh_cands_common(const moy_sh_cands_t *a) {
    size_t common = 0;
    while (a->n > 0 && a->names[0][common] != '\0') {
        common++;
    }
    for (int i = 1; i < a->n; i++) {
        size_t k = 0;
        while (k < common && a->names[i][k] == a->names[0][k]) {
            k++;
        }
        common = k;
    }
    return common;
}
// The names in folder `path` of the session's files tree (its folder when
// relative), a folder's with is_dir set, until fn answers nonzero: 0, fn's
// answer, or an errno value.
int moy_sh_list(moy_sh_t *s, const char *path, moy_sh_ent_fn fn, void *arg);

// The arena's bytes below its top, for a face's diagnostics.
size_t moy_sh_arena_in_use(const moy_sh_t *s);

// The session a host callback was called from (spawn, role: a program's
// streams are its), or between runs the parked one, or NULL.
moy_sh_t *moy_sh_running(void);
// The host table's ctx the session was made with, and the table.
void *moy_sh_ctx(const moy_sh_t *s);
const moy_sh_host_t *moy_sh_host(const moy_sh_t *s);
// The store path of shell path `path` (against the session's folder) into
// `out`, from inside a run: 0, or an errno value (ENOENT for a virtual file).
int moy_sh_resolve(moy_sh_t *s, const char *path, char *out, size_t cap);
// Shell path `path` made absolute against the session's folder and folded
// (`.`, `..`, repeated slashes) into `out`: 0, or ENAMETOOLONG.
int moy_sh_abs(moy_sh_t *s, const char *path, char *out, size_t cap);
// What `path` of the session's tree is, as `stat` finds it (the root, the
// virtual folders, the mount points, the store): 0, or an errno value.
typedef struct {
    int is_dir;
    uint32_t size;
    int64_t mtime;              // seconds since 1970, 0 where none is kept
} moy_sh_stat_t;
int moy_sh_stat_at(moy_sh_t *s, const char *path, moy_sh_stat_t *out);
// Run fn(arg) through the host's hop (moy_sh_host_t's), the session `s`
// current for its length on whichever task runs it; in place without one.
void moy_sh_hop(moy_sh_t *s, void (*fn)(void *arg), void *arg);
// Park `s` (NULL: none): the session a face keeps between its runs, held in
// the one writable word, so a face on a board keeps no root of its own. A
// session's own runs leave the parked one parked; freeing it unparks it.
void moy_sh_park(moy_sh_t *s);

#endif // MOY_SH_H
