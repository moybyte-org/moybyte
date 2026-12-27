// check_ps1.py's program: the PlayStation module's frontend (ps1.c) and its
// core over stand-ins for the cart's verbs, with no console. It runs UPDATES
// updates of one frame each and prints a hash of the picture each one shows
// and, last, of the sound.
//
//     ps1_check DISC UPDATES [inline|settle|ahead] [lag=US] [batch=N] [wide=1|2] [shot=N]
//         [sound=FILE] [flips=FILE] [FROM-TO:BUTTON ...]
//
// It prints the picture each update shows, by its hash, and a last line: the
// pictures the core handed over, their count and one hash of them all in
// their order, and the sound's.
//
// `inline` refuses the frontend its thread, so the emulator draws, the
// core's own way. `settle` lets the thread draw and waits for it after
// every frame, so an update shows its own frame's picture, as the emulator's
// own drawing does. `ahead` lets the emulator have a thread of its own too
// (ahead.h), refused it else: it runs a frame before the first update asks for
// one, so UPDATES of them are a frame more, and each update's is waited for
// after its draw. `lag=N` holds each of the thread's turns up by 0 to N
// microseconds, so it trails the emulator as a busy core makes it. `batch=N`
// runs N frames an update. `wide=1` is a console that takes a picture of the
// game's own size (moy_cart_blit565_sized), its scaling here the nearest one
// ps1.c does for one that does not; `wide=2` says so and takes none. `shot=N`
// writes what every Nth update shows as shot<update>.ppm, for whoever
// scripts a game's presses. `flips=FILE`, in a build with ps1_script.c, writes
// the run's presses and the pictures it kept as the list a console's check
// build plays (its flips.ref).
//
// Built for RISC-V (check_ps1.py --rec) it is the module as a P4 has it,
// the recompiler and its generated code, run by qemu's user mode: no thread,
// and the code's memory from the machine itself.
#include <dirent.h>
#include <errno.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#include "moybyte/cart.h"
#include "moybyte/os.h"
#include "../frontend/plugin_lib.h"
#include "ps1_vram.h"

#define W 320
#define H 240
#define FNV 1469598103934665603ull
#define FNV_PRIME 1099511628211ull

static const char *g_disc;
static int g_update;
static struct {
    int from, to, btn;
} g_press[64];
static int g_presses;
static uint64_t g_sound = FNV;
static FILE *g_pcm;                     // sound=FILE: every frame of it
static const uint16_t *g_picture;
static int g_inline, g_settle, g_ahead_say, g_wide_say;
static unsigned g_sized;                // the pictures taken at their own size
static unsigned g_lag, g_seed = 12345, g_shot;

void moy_cls(int32_t c) {
    (void)c;
}

void moy_print(const char *s, int32_t len, int32_t x, int32_t y, int32_t c) {
    (void)x, (void)y, (void)c;
    fprintf(stderr, "%.*s\n", (int)len, s);
}

int32_t moy_btn(int32_t b, int32_t player) {
    (void)player;
    for (int i = 0; i < g_presses; i++) {
        if (g_press[i].btn == b && g_update >= g_press[i].from && g_update < g_press[i].to) {
            return 1;
        }
    }
    return 0;
}

int32_t moy_players(void) {
    return 1;
}

// The save and the pause card's row (moy_rg_save.c, moy_rg_match.c): no card
// is there to open, and one written is taken and let go.
int32_t moybyte_menuitem(int32_t index, const char *label, uint32_t label_n) {
    (void)index, (void)label, (void)label_n;
    return 1;
}
int32_t moybyte_match_digest(int32_t ticks, int32_t digest) { (void)ticks; (void)digest; return 0; }

// A P4's own way of a picture, in C.
int moy_rows_convert(int how, void *dst, size_t room, const void *src, size_t n, int pitch, int w) {
    int h = (int)((n - (size_t)w * 2u) / (size_t)pitch) + 1;
    if (how != MOY_ROWS_555_565 || room < (size_t)(w * h * 2)) {
        abort();
    }
    uint16_t *d = dst;
    for (int y = 0; y < h; y++) {
        const uint16_t *s = (const uint16_t *)((const uint8_t *)src + (size_t)y * (size_t)pitch);
        for (int x = 0; x < w; x++) {
            *d++ = (uint16_t)((s[x] & 31u) << 11 | (s[x] & 0x3e0u) << 1 | (s[x] >> 10 & 31u));
        }
    }
    return h;
}

int32_t moy_cfg(const char *key, int32_t key_len, char *dst, int32_t n) {
    static const char *const SAYS[][2] = {{"wide_frames", "1"}, {"room_kib", "65536"}};
    for (int i = 0; g_wide_say != 0 && i < 2; i++) {
        int32_t len = (int32_t)strlen(SAYS[i][1]);
        if (key_len == (int32_t)strlen(SAYS[i][0]) && memcmp(key, SAYS[i][0], (size_t)key_len) == 0 && n >= len) {
            memcpy(dst, SAYS[i][1], (size_t)len);
            return len;
        }
    }
    return 0;
}

int moy_cart_blit565_sized(const uint16_t *frame, int w, int h, int x, int y, int rw, int rh) {
    static uint16_t screen[W * H];
    if (g_wide_say != 1 || x != 0 || y != 0 || rw != W || rh != H) {
        return 0;
    }
    for (int i = 0; i < W * H; i++) {
        screen[i] = frame[(i / W * h / H) * w + i % W * w / W];
    }
    g_picture = screen;
    g_sized++;
    return 1;
}

int32_t moy_erase(const char *path, int32_t path_len) {
    (void)path, (void)path_len;
    return 0;
}

int32_t moy_write(const char *name, int32_t name_len, const void *data, int32_t n) {
    (void)name, (void)name_len, (void)data;
    return n;
}

void moy_rect(int32_t x, int32_t y, int32_t w, int32_t h, int32_t c) {
    (void)x, (void)y, (void)w, (void)h, (void)c;
}

void moy_quit(void) {
    exit(0);
}

void moy_blit565(const uint16_t *frame) {
    g_picture = frame;
}

// A file of the cart: one of that name beside the program.
int32_t moy_read(const char *name, int32_t name_len, int32_t offset, void *dst, int32_t n) {
    char path[64];
    snprintf(path, sizeof path, "%.*s", (int)name_len, name);
    FILE *f = fopen(path, "rb");
    if (f == NULL) {
        return -1;
    }
    fseek(f, 0, SEEK_END);
    int32_t got = (int32_t)ftell(f);
    if (dst != NULL) {
        fseek(f, offset, SEEK_SET);
        got = (int32_t)fread(dst, 1, (size_t)n, f);
    }
    fclose(f);
    return got;
}

int32_t moy_snd(const int16_t *pcm, int32_t n) {
    if (g_pcm != NULL) {
        fwrite(pcm, 2, (size_t)n, g_pcm);
    }
    for (int32_t i = 0; i < n; i++) {
        g_sound = (g_sound ^ (uint16_t)pcm[i]) * FNV_PRIME;
    }
    return n;
}

// The opened file's name: the disc's path, which the core then opens.
int32_t moy_list(const char *prefix, int32_t prefix_len, int32_t index, char *dst, int32_t n) {
    int32_t len = (int32_t)strlen(g_disc);
    if (index != 0 || len > n || strncmp(prefix, "open.", (size_t)prefix_len) != 0) {
        return -1;
    }
    memcpy(dst, g_disc, (size_t)len);
    return len;
}

#ifdef __riscv
// -- the machine under the module: qemu's user mode ----------------------------
//
// newlib has no threads and no mappings: the frontend is refused its
// thread, and the recompiler's code is the machine's own mmap, executable
// as it is written.
static long sys6(long n, long a, long b, long c, long d, long e, long f) {
    register long a7 __asm__("a7") = n;
    register long a0 __asm__("a0") = a;
    register long a1 __asm__("a1") = b;
    register long a2 __asm__("a2") = c;
    register long a3 __asm__("a3") = d;
    register long a4 __asm__("a4") = e;
    register long a5 __asm__("a5") = f;
    __asm__ volatile("ecall" : "+r"(a0) : "r"(a7), "r"(a1), "r"(a2), "r"(a3), "r"(a4), "r"(a5) : "memory");
    return a0;
}

void *mmap(void *addr, size_t len, int prot, int flags, int fd, long off) {
    (void)prot, (void)flags, (void)fd, (void)off;
    long r = sys6(222, (long)addr, (long)len, 7, 0x22, -1, 0);   // RWX, private and anonymous
    return r < 0 && r > -4096 ? (void *)-1 : (void *)r;
}

int munmap(void *addr, size_t len) {
    return (int)sys6(215, (long)addr, (long)len, 0, 0, 0, 0);
}

// The save's waits (moy_rg_save.c), whose thread is refused with the others.
int nanosleep(const struct timespec *req, struct timespec *rem) {
    (void)req, (void)rem;
    return 0;
}

// newlib's simulator target opens, seeks and stats by calls the machine
// does not have: the machine's own.
int _open(const char *path, int flags, int mode) {
    int f = (flags & 3) | (flags & 0x200 ? 0x40 : 0) | (flags & 0x400 ? 0x200 : 0) | (flags & 8 ? 0x400 : 0);
    long r = sys6(56, -100, (long)path, f, mode, 0, 0);
    if (r < 0) {
        errno = (int)-r;
        return -1;
    }
    return (int)r;
}

off_t _lseek(int fd, off_t off, int whence) {
    long long at = 0;
    long r = sys6(62, fd, off < 0 ? -1 : 0, (long)off, (long)&at, whence, 0);
    if (r < 0) {
        errno = (int)-r;
        return -1;
    }
    return (off_t)at;
}

int _stat(const char *path, struct stat *st) {
    int fd = _open(path, 0, 0);
    if (fd < 0) {
        return -1;
    }
    int r = fstat(fd, st);
    close(fd);
    return r;
}

// newlib's heap, which its simulator target takes for there already: one
// mapping, handed out from its start.
#define HEAP (96u << 20)
void *_sbrk(ptrdiff_t incr) {
    static char *base, *top;
    if (base == NULL) {
        base = top = mmap(NULL, HEAP, 0, 0, -1, 0);
    }
    if (base == (char *)-1 || top + incr > base + HEAP || top + incr < base) {
        errno = ENOMEM;
        return (void *)-1;
    }
    top += incr;
    return top - incr;
}

int moy_code_publish(void *code, size_t n) {
    (void)code, (void)n;
    return 0;
}

int pthread_create(pthread_t *t, const pthread_attr_t *a, void *(*f)(void *), void *arg) {
    (void)t, (void)a, (void)f, (void)arg;
    return EAGAIN;
}

int pthread_join(pthread_t t, void **r) {
    (void)t, (void)r;
    return 0;
}

int pthread_mutex_init(pthread_mutex_t *m, const pthread_mutexattr_t *a) {
    (void)m, (void)a;
    return 0;
}

int pthread_mutex_destroy(pthread_mutex_t *m) {
    (void)m;
    return 0;
}

int pthread_mutex_lock(pthread_mutex_t *m) {
    (void)m;
    return 0;
}

int pthread_mutex_unlock(pthread_mutex_t *m) {
    (void)m;
    return 0;
}

// The recompiler's clock, for its own counters: one that only moves on.
int clock_gettime(clockid_t id, struct timespec *ts) {
    static long us;
    (void)id;
    us++;
    ts->tv_sec = us / 1000000;
    ts->tv_nsec = us % 1000000 * 1000;
    return 0;
}

// The core looks for a BIOS file beside the disc: there is no folder to list.
DIR *opendir(const char *name) {
    (void)name;
    return NULL;
}

struct dirent *readdir(DIR *d) {
    (void)d;
    return NULL;
}

int closedir(DIR *d) {
    (void)d;
    return 0;
}

static void settle(void) {
}
#else
struct psx_gpu;
extern struct psx_gpu gpu;
void gpu_async_sync(struct psx_gpu *gpu);
static pthread_t g_emulator;

int __real_pthread_create(pthread_t *t, const pthread_attr_t *a, void *(*f)(void *), void *arg);
int __wrap_pthread_create(pthread_t *t, const pthread_attr_t *a, void *(*f)(void *), void *arg) {
    int ahead = arg == NULL;            // ahead_start's; the core's threads have one
    return g_inline || (ahead && !g_ahead_say) ? EAGAIN : __real_pthread_create(t, a, f, arg);
}

int __real_renderer_do_cmd_list(uint32_t *list, int count, uint32_t *ex_regs, int *cycles_sum, int *cycles_last,
                                int *last_cmd);
int __wrap_renderer_do_cmd_list(uint32_t *list, int count, uint32_t *ex_regs, int *cycles_sum, int *cycles_last,
                                int *last_cmd) {
    if (g_lag != 0 && !pthread_equal(pthread_self(), g_emulator)) {
        g_seed = g_seed * 1103515245u + 12345u;
        usleep((g_seed >> 8) % g_lag);
    }
    return __real_renderer_do_cmd_list(list, count, ex_regs, cycles_sum, cycles_last, last_cmd);
}

static void settle(void) {
    if (g_settle) {
        gpu_async_sync(&gpu);
    }
}
#endif

// Every picture the core hands over, hashed as it leaves video memory on
// whichever thread hands it over: the pictures a thread behind converts are the emulator's own, each
// and in order, also the ones no update shows.
static uint64_t g_handed = FNV;
static unsigned g_handed_n;
static void (*g_flip)(const void *vram, int vram_offset, int bgr24, int x, int y, int w, int h, int dims_changed);

static void flip(const void *vram, int vram_offset, int bgr24, int x, int y, int w, int h, int dims_changed) {
    uint64_t hash = (g_handed ^ (uint64_t)(w << 16 | h)) * FNV_PRIME;
    if (vram != NULL) {
        int halves = (bgr24 ? w * 3 + 1 : w * 2) / 2;
        for (int row = 0; row < h; row++) {
            for (int i = 0; i < halves; i++) {
                hash = (hash ^ ps1_vram_at(vram, vram_offset, row, i)) * FNV_PRIME;
            }
        }
    }
    g_handed = hash;
    g_handed_n++;
    g_flip(vram, vram_offset, bgr24, x, y, w, h, dims_changed);
}

static void shot(void) {
    char name[32];
    snprintf(name, sizeof name, "shot%d.ppm", g_update);
    FILE *f = fopen(name, "wb");
    if (f == NULL) {
        return;
    }
    fprintf(f, "P6 %d %d 255\n", W, H);
    for (int i = 0; i < W * H; i++) {
        unsigned p = g_picture[i];
        fputc((int)((p >> 11) * 255 / 31), f);
        fputc((int)((p >> 5 & 63) * 255 / 63), f);
        fputc((int)((p & 31) * 255 / 31), f);
    }
    fclose(f);
}

#ifdef PS1_FLIPS
extern uint32_t ps1_flips_hash[], ps1_flips_n;

static void flips_write(const char *path, uint32_t frames) {
    FILE *f = fopen(path, "wb");
    uint32_t head[2] = {0x46315350u, (uint32_t)g_presses}, tail[2] = {frames, ps1_flips_n};
    if (f == NULL) {
        exit(2);
    }
    fwrite(head, 4, 2, f);
    for (int i = 0; i < g_presses; i++) {
        uint32_t press[3] = {(uint32_t)g_press[i].from, (uint32_t)g_press[i].to, (uint32_t)g_press[i].btn};
        fwrite(press, 4, 3, f);
    }
    fwrite(tail, 4, 2, f);
    fwrite(ps1_flips_hash, 4, ps1_flips_n, f);
    fclose(f);
}
#endif

#ifndef PS1_SCRIPT                      // whose own this is (ps1_script.c)
void __real_retro_run(void);
static int g_frames;                    // run
void __wrap_retro_run(void) {
    __real_retro_run();
    settle();
    __atomic_fetch_add(&g_frames, 1, __ATOMIC_RELEASE);
}
#endif

static int g_updates;
static unsigned g_batch_n;

// The console's frames, as sdk/src/moycart.c has them.
void moy_cart_frames_(void) {
    static int framed;
    if (__atomic_exchange_n(&framed, 1, __ATOMIC_ACQ_REL)) {
        return;
    }
    g_flip = pl_rearmed_cbs.pl_vout_flip;
    pl_rearmed_cbs.pl_vout_flip = flip;
    int given = 0;                      // an update that gives no picture shows the last one
    uint64_t hash = FNV;
    for (g_update = 0; g_update < g_updates; g_update++) {
        g_picture = NULL;
        update((float)g_batch_n / 60.0f);
        draw();
#if !defined __riscv && !defined PS1_SCRIPT
        while (g_ahead_say && __atomic_load_n(&g_frames, __ATOMIC_ACQUIRE) < g_update + 2) {
            usleep(20);
        }
#endif
        if (g_picture != NULL) {
            given = 1;
            hash = FNV;
            for (int i = 0; i < W * H; i++) {
                hash = (hash ^ g_picture[i]) * FNV_PRIME;
            }
            if (g_shot != 0 && g_update % (int)g_shot == 0) {
                shot();
            }
        }
        if (given) {
            printf("%d %016llx\n", g_update, (unsigned long long)hash);
        }
    }
}

int main(int argc, char **argv) {
    static const char *const NAMES[] = {"left", "right", "up", "down", "a", "b", "run",
                                        "x",    "y",     "l",  "r",    "select", "start"};
    if (argc < 3) {
        return 2;
    }
    g_disc = argv[1];
    int updates = atoi(argv[2]);
    const char *flips = NULL;
    unsigned batch = 1;
    for (int i = 3; i < argc; i++) {
        int from, to;
        char name[16];
        if (strncmp(argv[i], "sound=", 6) == 0) {
            g_pcm = fopen(argv[i] + 6, "wb");
        } else if (strncmp(argv[i], "flips=", 6) == 0) {
            flips = argv[i] + 6;
        } else if (strcmp(argv[i], "inline") == 0) {
            g_inline = 1;
        } else if (strcmp(argv[i], "settle") == 0) {
            g_settle = 1;
        } else if (strcmp(argv[i], "ahead") == 0) {
            g_ahead_say = 1;
        } else if (sscanf(argv[i], "lag=%u", &g_lag) == 1 || sscanf(argv[i], "wide=%d", &g_wide_say) == 1 ||
                   sscanf(argv[i], "shot=%u", &g_shot) == 1 ||
                   sscanf(argv[i], "batch=%u", &batch) == 1) {
        } else if (sscanf(argv[i], "%d-%d:%15s", &from, &to, name) == 3 && g_presses < 64) {
            for (int b = 0; b < 13; b++) {
                if (strcmp(name, NAMES[b]) == 0) {
                    g_press[g_presses].from = from;
                    g_press[g_presses].to = to;
                    g_press[g_presses++].btn = b;
                }
            }
        } else {
            return 2;
        }
    }
#ifndef __riscv
    g_emulator = pthread_self();
#endif
    g_updates = updates, g_batch_n = batch;
    init();
    moy_cart_frames_();                 // unless the frontend had them on a thread
#ifndef __riscv
    gpu_async_sync(&gpu);               // the pictures a thread behind still owes
#endif
#if !defined PS1_SCRIPT
    // Each run plays the same frames: an update its own, ahead.h's lead one more.
    if (g_frames != updates * (int)batch + g_ahead_say) {
        fprintf(stderr, "ps1_check: %d frames in %d updates of %u\n", g_frames, updates, batch);
        return 3;
    }
#endif
    fprintf(stderr, "\nsized %u\n", g_sized);
    printf("handed %u %016llx sound %016llx\n", g_handed_n, (unsigned long long)g_handed,
           (unsigned long long)g_sound);
    fflush(stdout);
    if (g_pcm != NULL) {
        fclose(g_pcm);
    }
#ifdef PS1_FLIPS
    if (flips != NULL) {
        flips_write(flips, (uint32_t)updates);
    }
#endif
    (void)flips;
    return 0;
}
