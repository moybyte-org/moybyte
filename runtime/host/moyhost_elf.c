// The host's native-module loader (native/moy_elf/README.md): a module the
// SDK built for the host (tools/elf_cart.py --chip host) is a shared object
// the dynamic loader maps, its entry found by the ELF header, and everything
// above the load -- the verdict, the process, the rows, the session's calls --
// is the boards' C (native/moy_elf/moy_os.c, moy_elf_check.c).
//
// A module is admitted as on a board (moy_ota_admit_module): a signature that
// is present must verify, and an unsigned module runs on `flags`'
// MOY_OS_UNSIGNED, the cart's consent.
//
// A host module links its C library dynamically (memcpy and the like come from
// the host's), so its verdict lets it import symbols; the table's rows it calls
// are its own hidden stubs, bound inside it at its link. Each load maps its
// own copy (a memfd), so two processes of one module do not share its data:
// the memfd stays open while the module is loaded, because the dynamic
// loader takes a path it has loaded before (/proc/self/fd/N, N reused once
// closed) for the object already mapped there.

#define _GNU_SOURCE
#include <dlfcn.h>
#include <link.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#include "moy_elf.h"
#include "moy_ota.h"
#include "moy_os.h"
#include "moy_sh.h"

#if defined(__x86_64__)
#define HOST_EM MOY_ELF_EM_X86_64
#elif defined(__aarch64__)
#define HOST_EM MOY_ELF_EM_AARCH64
#else
#define HOST_EM 0
#endif

static void put(char *err, int errlen, const char *a, const char *b) {
    snprintf(err, (size_t)errlen, "%s%s%s", a, b != NULL && *b ? ": " : "", b != NULL ? b : "");
}

typedef struct {
    void *h;
    int fd;
} loaded_t;

static void unload(void *p) {
    loaded_t *l = p;
    dlclose(l->h);
    close(l->fd);
    free(l);
}

// The module at `path` admitted, checked and mapped into *m: 0, or -3 with
// the reason.
static int load(const char *path, uint32_t flags, moy_os_module_t *m, char *err, int errlen) {
    FILE *f = fopen(path, "rb");
    if (f == NULL) {
        put(err, errlen, "no module", path);
        return -3;
    }
    uint8_t *b = NULL;
    long n = 0;
    if (fseek(f, 0, SEEK_END) == 0 && (n = ftell(f)) > 0 && fseek(f, 0, SEEK_SET) == 0
            && (b = malloc((size_t)n)) != NULL && fread(b, 1, (size_t)n, f) != (size_t)n) {
        free(b);
        b = NULL;
    }
    fclose(f);
    if (b == NULL) {
        put(err, errlen, "the module would not read", path);
        return -3;
    }
    size_t len = (size_t)n;
    const char *bad = moy_ota_admit_module(b, (size_t)n, MOY_ELF_SIG_SCHEME, "host",
                                           (flags & MOY_OS_UNSIGNED) != 0, NULL, 0, &len);
    if (bad != NULL) {
        free(b);
        put(err, errlen, "refused", bad);
        return -3;
    }
    moy_elf_info_t info;
    char why[160];
    if (moy_elf_check(b, len, HOST_EM, MOY_OS_ROWS, 1, &info, why, sizeof why) != 0) {
        free(b);
        put(err, errlen, "refused", why);
        return -3;
    }
    uint64_t entry = 0;
    memcpy(&entry, b + 24, 8);
    int fd = memfd_create("moy_elf", 0);
    char where[64];
    if (fd < 0 || write(fd, b, len) != (ssize_t)len) {
        free(b);
        if (fd >= 0) {
            close(fd);
        }
        put(err, errlen, "the module would not map", NULL);
        return -3;
    }
    free(b);
    snprintf(where, sizeof where, "/proc/self/fd/%d", fd);
    void *h = dlopen(where, RTLD_NOW | RTLD_LOCAL);
    loaded_t *l = h != NULL ? malloc(sizeof *l) : NULL;
    if (l == NULL) {
        if (h != NULL) {
            dlclose(h);
        }
        close(fd);
        put(err, errlen, "load", h == NULL ? dlerror() : "out of memory");
        return -3;
    }
    struct link_map *lm = NULL;
    if (dlinfo(h, RTLD_DI_LINKMAP, &lm) != 0 || lm == NULL) {
        dlclose(h);
        close(fd);
        free(l);
        put(err, errlen, "load", "no base");
        return -3;
    }
    l->h = h;
    l->fd = fd;
    m->entry = (moy_elf_entry_fn)(uintptr_t)(lm->l_addr + entry);
    m->loaded = l;
    m->unload = unload;
    return 0;
}

int hl_elf_command(const char *path, int argc, const char **argv, const char *roots,
                   uint32_t pid, const char *id, uint32_t bg_pid, uint32_t budget_ms,
                   uint32_t flags, const void *run, char *err, int errlen) {
    moy_sh_t *s = moy_sh_running();
    if (s == NULL) {
        put(err, errlen, "needs a shell session", NULL);
        return -3;
    }
    moy_os_module_t m;
    if (load(path, flags, &m, err, errlen) != 0) {
        return -3;
    }
    return moy_os_command(s, &m, NULL, argc, argv, roots, pid, id, bg_pid, budget_ms, flags,
                          (const moy_app_run_t *)run, err, (size_t)errlen);
}

int hl_elf_start(const char *path, int argc, const char **argv, const char *roots,
                 uint32_t pid, const char *id, uint32_t budget_ms, uint32_t flags,
                 const void *run, char *err, int errlen) {
    moy_sh_t *s = moy_sh_running();
    if (s == NULL) {
        put(err, errlen, "needs a shell session", NULL);
        return -3;
    }
    moy_os_module_t m;
    if (load(path, flags, &m, err, errlen) != 0) {
        return -3;
    }
    return moy_os_command_start(s, &m, NULL, argc, argv, roots, pid, id, 0, budget_ms, flags,
                                (const moy_app_run_t *)run, err, (size_t)errlen);
}

int hl_elf_service(const char *path, uint32_t pid, const char *id, uint32_t flags,
                   const void *run, char *err, int errlen) {
    moy_os_module_t m;
    if (load(path, flags, &m, err, errlen) != 0) {
        return -3;
    }
    return moy_os_service(&m, NULL, pid, id, (const moy_app_run_t *)run, err, (size_t)errlen)
               != NULL ? 0 : -3;
}

int hl_elf_check(const char *path, uint32_t flags, char *err, int errlen) {
    moy_os_module_t m;
    if (load(path, flags, &m, err, errlen) != 0) {
        return -3;
    }
    unload(m.loaded);
    return 0;
}

int hl_elf_game(const char *path, uint32_t pid, const char *id, uint32_t flags, int w, int h,
                int depth, const void *run, const void *data, size_t n, const char *dir,
                const char *writable, size_t wn, moy_os_snd_fn snd, int s, char *err, int errlen) {
    moy_os_module_t m;
    if (load(path, flags, &m, err, errlen) != 0) {
        return -3;
    }
    return moy_os_game(&m, NULL, pid, id, w, h, depth, (const moy_app_run_t *)run, data, n,
                       dir, writable, wn, snd, s, err, (size_t)errlen)
               != NULL ? 0 : -3;
}
