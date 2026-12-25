// The cart's own files as POSIX files, read-only, for Retro-Go's fopen.
//
// A compiled game reaches its files through moy_read alone (cart.h); its
// process has no file root, so the SDK's stdio over the open row answers
// EACCES for every path. build.py links with --wrap for open, read, lseek
// and close: a relative path the cart holds (its "./" and Retro-Go's "./sd/"
// taken off) opens here as a descriptor of this file's own, read through
// moy_read, and every other descriptor goes on to the row.
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <string.h>
#include <sys/types.h>
#include <unistd.h>

#include "moybyte/cart.h"
#include "moy_rg.h"

#define FD_BASE 0x4000
#define FILES 8
#define NAME_MAX_ 96

int __real_open(const char *path, int flags, ...);
ssize_t __real_read(int fd, void *buf, size_t n);
off_t __real_lseek(int fd, off_t at, int whence);
int __real_close(int fd);

typedef struct {
    int used;
    char name[NAME_MAX_];
    int32_t size, at;
} vfile_t;

static vfile_t g_files[FILES];

static const char *cart_name(const char *path) {
    if (strncmp(path, "./", 2) == 0) {
        path += 2;
    }
    if (strncmp(path, "sd/", 3) == 0) {
        path += 3;
    }
    return path[0] == '/' ? NULL : path;
}

static vfile_t *of(int fd) {
    int i = fd - FD_BASE;
    return i >= 0 && i < FILES && g_files[i].used ? &g_files[i] : NULL;
}

int __wrap_open(const char *path, int flags, ...) {
    va_list ap;
    va_start(ap, flags);
    int mode = (flags & O_CREAT) ? va_arg(ap, int) : 0;
    va_end(ap);
    const char *name = cart_name(path);
    if (name != NULL && !moy_rg_readable(name)) {
        errno = ENOENT;
        return -1;
    }
    if (name != NULL && (flags & O_ACCMODE) == O_RDONLY && strlen(name) < NAME_MAX_) {
        int32_t size = moy_read(name, (int32_t)strlen(name), 0, NULL, 0);
        if (size > 0) {
            for (int i = 0; i < FILES; i++) {
                if (!g_files[i].used) {
                    g_files[i] = (vfile_t){1, {0}, size, 0};
                    strcpy(g_files[i].name, name);
                    return FD_BASE + i;
                }
            }
            errno = EMFILE;
            return -1;
        }
    }
    return __real_open(path, flags, mode);
}

ssize_t __wrap_read(int fd, void *buf, size_t n) {
    vfile_t *f = of(fd);
    if (f == NULL) {
        return __real_read(fd, buf, n);
    }
    int32_t got = moy_read(f->name, (int32_t)strlen(f->name), f->at, buf, (int32_t)n);
    f->at += got > 0 ? got : 0;
    return got;
}

off_t __wrap_lseek(int fd, off_t at, int whence) {
    vfile_t *f = of(fd);
    if (f == NULL) {
        return __real_lseek(fd, at, whence);
    }
    off_t base = whence == SEEK_SET ? 0 : whence == SEEK_CUR ? f->at : f->size;
    if (base + at < 0) {
        errno = EINVAL;
        return -1;
    }
    f->at = (int32_t)(base + at);
    return f->at;
}

int __wrap_close(int fd) {
    vfile_t *f = of(fd);
    if (f == NULL) {
        return __real_close(fd);
    }
    f->used = 0;
    return 0;
}
