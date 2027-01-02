// The power gone at the Nth change of a file under a folder: preloaded
// (LD_PRELOAD) into tests/store_cuts/writers.py, where the process exits at
// that change with half of its write made. A file opened to be written, a
// write, a rename, a remove, a folder made or removed is a change each.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static long left = -1, count;
static char root[512];

void cut_arm(long n, const char *under) {
    left = n;
    count = 0;
    strncpy(root, under, sizeof root - 1);
}

long cut_count(void) {
    return count;
}

static int under(const char *p) {
    return left >= 0 && p != NULL && strstr(p, root) != NULL;
}

static int under_fd(int fd) {
    char link[64], p[1024];
    if (left < 0) {
        return 0;
    }
    snprintf(link, sizeof link, "/proc/self/fd/%d", fd);
    ssize_t n = readlink(link, p, sizeof p - 1);
    if (n < 0) {
        return 0;
    }
    p[n] = 0;
    return under(p);
}

static void change(void) {
    count++;
    if (left-- == 0) {
        _exit(99);
    }
}

#define NEXT(name, ...) \
    static __typeof__(&name) next; \
    if (next == NULL) { \
        next = (__typeof__(&name))dlsym(RTLD_NEXT, #name); \
    }

#define OPEN(name) \
    int name(const char *p, int fl, ...) { \
        NEXT(name) \
        mode_t m = 0; \
        if (fl & O_CREAT) { \
            va_list a; \
            va_start(a, fl); \
            m = va_arg(a, mode_t); \
            va_end(a); \
        } \
        if ((fl & (O_CREAT | O_TRUNC)) && under(p)) { \
            change(); \
        } \
        return next(p, fl, m); \
    }
OPEN(open)
OPEN(open64)

#define FOPEN(name) \
    FILE *name(const char *p, const char *m) { \
        NEXT(name) \
        if (*m != 'r' && under(p)) { \
            change(); \
        } \
        return next(p, m); \
    }
FOPEN(fopen)
FOPEN(fopen64)

ssize_t write(int fd, const void *b, size_t n) {
    NEXT(write)
    if (under_fd(fd)) {
        if (left == 0 && n > 1) {
            (void)!next(fd, b, n / 2);
        }
        change();
    }
    return next(fd, b, n);
}

size_t fwrite(const void *b, size_t s, size_t n, FILE *f) {
    NEXT(fwrite)
    if (left >= 0 && f != stdout && f != stderr && under_fd(fileno(f))) {
        if (left == 0) {
            next(b, 1, s * n / 2, f);
            fflush(f);
        }
        change();
    }
    return next(b, s, n, f);
}

int rename(const char *a, const char *b) {
    NEXT(rename)
    if (under(a) || under(b)) {
        change();
    }
    return next(a, b);
}

#define ONE(name) \
    int name(const char *a) { \
        NEXT(name) \
        if (under(a)) { \
            change(); \
        } \
        return next(a); \
    }
ONE(unlink)
ONE(remove)
ONE(rmdir)

int mkdir(const char *a, mode_t m) {
    NEXT(mkdir)
    if (under(a)) {
        change();
    }
    return next(a, m);
}
