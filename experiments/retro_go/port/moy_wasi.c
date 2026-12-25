// WASI preview1 inside the module, for wasi-libc's calls (stdio, open, the
// clock): moy-spec's profile imports no WASI (SPEC.md 16.2), so each import
// wasi-libc declares (__imported_wasi_snapshot_preview1_<call>) is defined
// here, over the cart's verbs, and the linker takes the definition.
//
// One folder is preopened, ".", the cart's own files: a path in it opens
// read-only through moy_read (Retro-Go's "sd/" taken off, as moy_files.c
// does natively), and nothing is written. stdout and stderr are dropped. The
// clock is the cart's (moy_time).
#include <stdint.h>
#include <string.h>

#include "moybyte/app.h"
#include "moy_rg.h"
#include "moybyte/cart.h"

#define WASI(name) __imported_wasi_snapshot_preview1_##name

enum { E_OK = 0, E_ACCES = 2, E_BADF = 8, E_INVAL = 28, E_MFILE = 33, E_NOENT = 44 };
enum { FT_CHAR = 2, FT_DIR = 3, FT_FILE = 4 };
#define RIGHT_FD_WRITE (1ull << 6)
#define DIR_FD 3
#define FD_BASE 10
#define FILES 8
#define NAME_MAX_ 96

typedef struct {
    uint32_t buf, len;
} iovec_t;

typedef struct {
    int used;
    char name[NAME_MAX_];
    int32_t size, at;
} vfile_t;

static vfile_t g_files[FILES];

static vfile_t *of(int32_t fd) {
    int32_t i = fd - FD_BASE;
    return i >= 0 && i < FILES && g_files[i].used ? &g_files[i] : NULL;
}

// The cart's name for `path` (n bytes), or 0 for none it could hold.
static int cart_name(const char *path, uint32_t n, char *out) {
    if (n >= 2 && path[0] == '.' && path[1] == '/') {
        path += 2, n -= 2;
    }
    if (n >= 3 && memcmp(path, "sd/", 3) == 0) {
        path += 3, n -= 3;
    }
    if (n == 0 || n >= NAME_MAX_ || path[0] == '/') {
        return 0;
    }
    memcpy(out, path, n);
    out[n] = 0;
    return 1;
}

static int32_t size_of(const char *name) {
    return moy_read(name, (int32_t)strlen(name), 0, NULL, 0);
}

int32_t WASI(fd_prestat_get)(int32_t fd, uint8_t *buf) {
    if (fd != DIR_FD) {
        return E_BADF;
    }
    buf[0] = 0;                         // a directory
    *(uint32_t *)(buf + 4) = 1;         // its name's length: "."
    return E_OK;
}

int32_t WASI(fd_prestat_dir_name)(int32_t fd, char *path, int32_t len) {
    if (fd != DIR_FD || len < 1) {
        return E_BADF;
    }
    path[0] = '.';
    return E_OK;
}

int32_t WASI(path_open)(int32_t fd, int32_t dirflags, const char *path, int32_t path_len,
                        int32_t oflags, int64_t rights, int64_t inheriting, int32_t fdflags,
                        int32_t *out) {
    (void)dirflags, (void)inheriting, (void)fdflags;
    char name[NAME_MAX_];
    if (fd != DIR_FD) {
        return E_BADF;
    }
    if (oflags != 0 || ((uint64_t)rights & RIGHT_FD_WRITE)) {
        return E_ACCES;                 // a create, a truncate, a write or a folder
    }
    if (!cart_name(path, (uint32_t)path_len, name) || !moy_rg_readable(name)) {
        return E_NOENT;
    }
    int32_t size = size_of(name);
    if (size <= 0) {
        return E_NOENT;
    }
    for (int i = 0; i < FILES; i++) {
        if (!g_files[i].used) {
            g_files[i] = (vfile_t){1, {0}, size, 0};
            strcpy(g_files[i].name, name);
            *out = FD_BASE + i;
            return E_OK;
        }
    }
    return E_MFILE;
}

int32_t WASI(fd_read)(int32_t fd, const iovec_t *iovs, int32_t n, uint32_t *nread) {
    vfile_t *f = of(fd);
    *nread = 0;
    if (fd == 0) {
        return E_OK;
    }
    if (f == NULL) {
        return E_BADF;
    }
    for (int32_t i = 0; i < n; i++) {
        int32_t got = moy_read(f->name, (int32_t)strlen(f->name), f->at,
                               (void *)(uintptr_t)iovs[i].buf, (int32_t)iovs[i].len);
        f->at += got;
        *nread += (uint32_t)got;
        if ((uint32_t)got < iovs[i].len) {
            break;
        }
    }
    return E_OK;
}

// The last LOG bytes written to stdout and stderr, which the halt screen
// shows (moy_sdl.c's moy_rg_halt); each line goes to the console's log too
// (moybyte.log), its colour codes dropped.
#define LOG 2048
static char g_log[LOG];
static uint32_t g_log_n;
static char g_line[160];
static uint32_t g_line_n, g_esc;

const char *moy_rg_log(uint32_t *n) {
    *n = g_log_n < LOG ? g_log_n : LOG;
    return g_log;
}

static void line_put(char c) {
    if (c == '\n') {
        if (g_line_n) moybyte_log(6, g_line, g_line_n);
        g_line_n = 0;
    } else if (c == 27) {
        g_esc = 1;
    } else if (g_esc) {
        g_esc = c != 'm';
    } else if (g_line_n < sizeof g_line) {
        g_line[g_line_n++] = c;
    }
}

int32_t WASI(fd_write)(int32_t fd, const iovec_t *iovs, int32_t n, uint32_t *nwritten) {
    *nwritten = 0;
    if (fd != 1 && fd != 2) {
        return E_BADF;
    }
    for (int32_t i = 0; i < n; i++) {
        const char *p = (const char *)(uintptr_t)iovs[i].buf;
        for (uint32_t k = 0; k < iovs[i].len; k++) {
            line_put(p[k]);
            if (g_log_n >= LOG) {
                memmove(g_log, g_log + 1, LOG - 1);
                g_log[LOG - 1] = p[k];
                g_log_n++;
            } else {
                g_log[g_log_n++] = p[k];
            }
        }
        *nwritten += iovs[i].len;
    }
    return E_OK;
}

int32_t WASI(fd_seek)(int32_t fd, int64_t offset, int32_t whence, uint64_t *at) {
    vfile_t *f = of(fd);
    if (f == NULL) {
        return E_BADF;
    }
    int64_t base = whence == 0 ? 0 : whence == 1 ? f->at : f->size;
    if (base + offset < 0) {
        return E_INVAL;
    }
    f->at = (int32_t)(base + offset);
    *at = (uint64_t)f->at;
    return E_OK;
}

int32_t WASI(fd_tell)(int32_t fd, uint64_t *at) {
    vfile_t *f = of(fd);
    if (f == NULL) {
        return E_BADF;
    }
    *at = (uint64_t)f->at;
    return E_OK;
}

int32_t WASI(fd_close)(int32_t fd) {
    vfile_t *f = of(fd);
    if (f == NULL) {
        return E_BADF;
    }
    f->used = 0;
    return E_OK;
}

int32_t WASI(fd_fdstat_get)(int32_t fd, uint8_t *buf) {
    memset(buf, 0, 24);
    if (fd <= 2) {
        buf[0] = FT_CHAR;
    } else if (fd == DIR_FD) {
        buf[0] = FT_DIR;
    } else if (of(fd) != NULL) {
        buf[0] = FT_FILE;
    } else {
        return E_BADF;
    }
    memset(buf + 8, 0xFF, 16);          // every right; path_open refuses a write
    return E_OK;
}

int32_t WASI(fd_fdstat_set_flags)(int32_t fd, int32_t flags) {
    (void)fd, (void)flags;
    return E_OK;
}

int32_t WASI(fd_readdir)(int32_t fd, uint8_t *buf, int32_t len, int64_t cookie, uint32_t *used) {
    (void)fd, (void)buf, (void)len, (void)cookie;
    *used = 0;
    return E_BADF;
}

int32_t WASI(path_filestat_get)(int32_t fd, int32_t flags, const char *path, int32_t path_len,
                                uint8_t *buf) {
    (void)flags;
    char name[NAME_MAX_];
    if (fd != DIR_FD) {
        return E_BADF;
    }
    if (!cart_name(path, (uint32_t)path_len, name) || !moy_rg_readable(name)) {
        return E_NOENT;
    }
    int32_t size = size_of(name);
    if (size <= 0) {
        return E_NOENT;
    }
    memset(buf, 0, 64);
    buf[16] = FT_FILE;
    *(uint64_t *)(buf + 24) = 1;        // links
    *(uint64_t *)(buf + 32) = (uint64_t)size;
    return E_OK;
}

int32_t WASI(fd_filestat_get)(int32_t fd, uint8_t *buf) {
    vfile_t *f = of(fd);
    if (f == NULL) {
        return E_BADF;
    }
    memset(buf, 0, 64);
    buf[16] = FT_FILE;
    *(uint64_t *)(buf + 24) = 1;        // links
    *(uint64_t *)(buf + 32) = (uint64_t)f->size;
    return E_OK;
}

int32_t WASI(path_create_directory)(int32_t fd, const char *path, int32_t len) {
    (void)fd, (void)path, (void)len;
    return E_ACCES;
}

int32_t WASI(path_remove_directory)(int32_t fd, const char *path, int32_t len) {
    (void)fd, (void)path, (void)len;
    return E_ACCES;
}

int32_t WASI(path_unlink_file)(int32_t fd, const char *path, int32_t len) {
    (void)fd, (void)path, (void)len;
    return E_ACCES;
}

int32_t WASI(path_rename)(int32_t fd, const char *a, int32_t an, int32_t fd2, const char *b,
                          int32_t bn) {
    (void)fd, (void)a, (void)an, (void)fd2, (void)b, (void)bn;
    return E_ACCES;
}

int32_t WASI(environ_sizes_get)(uint32_t *count, uint32_t *size) {
    *count = *size = 0;
    return E_OK;
}

int32_t WASI(environ_get)(uint8_t **environ, uint8_t *buf) {
    (void)environ, (void)buf;
    return E_OK;
}

// Every clock is the cart's, but a match's wall clock (REALTIME, 0), which
// stands at MOY_RG_MATCH_TIME (moy_rg.h).
int32_t WASI(clock_time_get)(int32_t id, int64_t precision, uint64_t *time) {
    (void)precision;
    *time = id == 0 && moy_rg_match() ? (uint64_t)MOY_RG_MATCH_TIME * 1000000000u
                                      : (uint64_t)moy_time() * 1000000u;
    return E_OK;
}

void moy_rg_halt(int32_t code);         // moy_sdl.c

_Noreturn void WASI(proc_exit)(int32_t code) {
    moy_rg_halt(code);
    __builtin_unreachable();
}

// abort() halts as an exit does, its log on screen, instead of trapping.
_Noreturn void abort(void) { moy_rg_halt(134); }
