// moy_sh_screen: the shell's screen face. moy_sh_screen.h has the contract.

#include "moy_platform.h"

#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "moy_sh_app.h"
#include "moy_sh_board.h"
#include "moy_sh_screen.h"

// The kernel's input table (native/moy_input/moy_input.h): weak, so an image
// or a harness without it links, and its poll then reads no keys.
typedef struct moy_input moy_input_t;
#if __has_include("moy_input.h")
#include "moy_input.h"
#else
moy_input_t *moy_input_kernel(void);
bool moy_input_holds(const moy_input_t *t, int32_t byte, uint32_t buttons);
#endif
#pragma weak moy_input_kernel
#pragma weak moy_input_holds
#if __has_include("moy_drivers.h")
#include "moy_drivers.h"
#else
void moy_input_board_kick(void);
#endif
#pragma weak moy_input_board_kick

#define CTRL_C 3
#define CANCEL_BUTTONS ((1u << 5) | (1u << 14))   // `b` and `start` (MOY_INPUT_NAMES)
#define POLL_MS 20u
#define YIELD_MS 200u
#define RELEASE_MS 1500u                // the wait for an interrupting key's release
// A run's budget where nothing can park it: the browser's console runs the
// session on the page's worker, which delivers no key and draws no frame
// until the run returns (no SharedArrayBuffer on a static host), so a run
// past its budget is stopped as Ctrl-C stops it, in seconds. 0: none (a
// board's runs park on its runner and the frames go on).
#ifndef MOY_SH_RUN_BUDGET_S
#define MOY_SH_RUN_BUDGET_S 0
#endif
#define BUDGET_MS ((uint32_t)MOY_SH_RUN_BUDGET_S * 1000u)
#define TEXT_OF(x) #x
#define TEXT(x) TEXT_OF(x)

struct moy_sh_screen {
    moy_sh_t *s;
    moy_term_t *t;
    void *(*alloc)(void *ctx, size_t n);
    void (*free)(void *ctx, void *p);
    uint32_t polled, yielded;
    int held;                           // the cancel keys held at the last read
    int by_keys;                        // the run's interrupt was a key press
    int stop;                           // the face's own Ctrl-C
    moy_sh_app_t *app;                  // the text app in front (moy_sh_app.h)
    int ctrl;                           // the input types control keys
    moy_sh_runner_t *runner;
    int homed;                          // the store its home is in (moy_sh_board_home_late)
    int ended, result;                  // a parked run's end, not yet taken
    uint32_t started;                   // the run's start, for its budget
    int over;                           // the run outlived its budget
    char root[MOY_SH_SCREEN_ROOT];
};

static void screen_out(void *ctx, int stream, const char *p, size_t n) {
    (void)stream;
    moy_sh_screen_t *f = ctx;
    moy_term_write(f->t, p, n);
}

static int keys_held(void) {
    if (moy_input_kernel == NULL || moy_input_holds == NULL) {
        return 0;
    }
    moy_input_t *k = moy_input_kernel();
    if (k == NULL) {
        return 0;
    }
    if (moy_input_board_kick != NULL) {
        moy_input_board_kick();
    }
    return moy_input_holds(k, CTRL_C, CANCEL_BUTTONS) ? 1 : 0;
}

static int screen_poll(void *ctx) {
    moy_sh_screen_t *f = ctx;
    if (f->stop) {
        f->stop = 0;
        return 1;
    }
    uint32_t now = (uint32_t)moy_now_ms();
    if (BUDGET_MS && (f->over || now - f->started >= BUDGET_MS)) {
        f->over = 1;
        return 1;
    }
    if (now - f->polled < POLL_MS) {
        return 0;
    }
    f->polled = now;
    int held = keys_held();
    int hit = held && !f->held;
    f->held = held;
    f->by_keys |= hit;
    if (now - f->yielded >= YIELD_MS) {
        f->yielded = now;
        moy_sh_board_yield();
    }
    return hit;
}

static void *t_alloc(void *ctx, size_t n) {
    moy_sh_screen_t *f = ctx;
    return f->alloc(NULL, n);
}

static void t_free(void *ctx, void *p) {
    moy_sh_screen_t *f = ctx;
    f->free(NULL, p);
}

static int run_here(moy_sh_screen_t *f, const char *text, size_t n, int parks);

static int run_line(void *ctx, const char *text, size_t n) {
    return run_here(ctx, text, n, 0);
}

static void screen_done(void *ctx, int r) {
    moy_sh_screen_t *f = ctx;
    f->ended = 1;
    f->result = r;
}

static int screen_app(void *ctx, moy_sh_t *s, int argc, char **argv) {
    moy_sh_screen_t *f = ctx;
    if (f->app != NULL) {
        static const char busy[] = ": an app is open\n";
        moy_sh_fd_write(s, 2, argv[0], strlen(argv[0]));
        moy_sh_fd_write(s, 2, busy, sizeof busy - 1);
        return 1;
    }
    if (moy_sh_app_find(argv[0]) == NULL) {
        return MOY_SH_NOT_FOUND;
    }
    int cols, rows, status;
    moy_term_size(f->t, &cols, &rows);
    f->app = moy_sh_app_open(s, cols, rows, f->ctrl, run_line, NULL, f, argc, argv, &status);
    return status;
}

static void screen_size(void *ctx, int *cols, int *rows) {
    moy_sh_screen_t *f = ctx;
    moy_term_size(f->t, cols, rows);
}

moy_sh_screen_t *moy_sh_screen_new(int cols, int rows, const char *root) {
    moy_sh_host_t h;
    moy_sh_board_host(&h, NULL, screen_out, screen_poll);
    h.app = screen_app;
    h.size = screen_size;
    moy_sh_screen_t *f = h.alloc(NULL, sizeof *f);
    if (f == NULL) {
        return NULL;
    }
    memset(f, 0, sizeof *f);
    f->alloc = h.alloc;
    f->free = h.free;
    h.ctx = f;
    f->runner = moy_sh_board_runner(&h, screen_done);
    if (root != NULL) {
        size_t n = strlen(root);
        if (n >= sizeof f->root) {
            h.free(NULL, f);
            return NULL;
        }
        memcpy(f->root, root, n + 1);
        h.root = f->root;
    }
    f->t = moy_term_new(cols, rows, rows + MOY_SH_SCREEN_LINES, t_alloc, t_free, f);
    if (f->t == NULL) {
        moy_sh_board_runner_end(f->runner);
        h.free(NULL, f);
        return NULL;
    }
    f->s = moy_sh_new(&h, MOY_SH_ARENA, "/", "/");
    if (f->s == NULL) {
        moy_sh_board_runner_end(f->runner);
        moy_term_free(f->t);
        h.free(NULL, f);
        return NULL;
    }
    f->homed = moy_sh_board_go_home(f->s, 0);
    return f;
}

void moy_sh_screen_free(moy_sh_screen_t *f) {
    if (f == NULL) {
        return;
    }
    moy_sh_screen_end_app(f);
    moy_sh_board_runner_stop(f->runner);
    moy_sh_free(f->s);
    moy_sh_board_runner_end(f->runner);
    moy_term_free(f->t);
    f->free(NULL, f);
}

int moy_sh_screen_run(moy_sh_screen_t *f, const char *text, size_t n) {
    return run_here(f, text, n, 1);
}

void moy_sh_screen_inline(moy_sh_screen_t *f) {
    moy_sh_board_runner_inline(f->runner);
}

int moy_sh_screen_busy(const moy_sh_screen_t *f) {
    return moy_sh_board_busy(f->s);
}

int moy_sh_screen_ended(moy_sh_screen_t *f, int *r) {
    if (!f->ended) {
        return 0;
    }
    f->ended = 0;
    *r = f->result;
    return 1;
}

static int run_here(moy_sh_screen_t *f, const char *text, size_t n, int parks) {
    if (moy_sh_board_busy(f->s)) {
        return MOY_SH_BUSY;
    }
    moy_sh_board_home_late(f->s, &f->homed);
    f->held = keys_held();
    f->by_keys = 0;
    f->polled = (uint32_t)moy_now_ms();
    f->yielded = f->polled;
    f->started = f->polled;
    f->over = 0;
    int r = parks ? moy_sh_board_run(f->s, text, n) : moy_sh_run(f->s, text, n);
    if (r == MOY_SH_BUSY) {
        return r;
    }
    if (f->over) {
        static const char said[] = "\x1b[2m[stopped: a command in the browser runs "
                                   "for " TEXT(MOY_SH_RUN_BUDGET_S) " s at most]\x1b[0m\n";
        moy_term_write(f->t, said, sizeof said - 1);
    }
    // a key that interrupted is let go before the frame merges again, so its
    // press is no edge there (Mic is the console's key, B its back)
    uint32_t t0 = (uint32_t)moy_now_ms();
    while (f->by_keys && keys_held() && (uint32_t)moy_now_ms() - t0 < RELEASE_MS) {
        moy_sh_board_yield();
    }
    return r;
}

void moy_sh_screen_interrupt(moy_sh_screen_t *f) {
    f->stop = 1;
}

moy_sh_t *moy_sh_screen_session(moy_sh_screen_t *f) {
    return f->s;
}

moy_term_t *moy_sh_screen_term(moy_sh_screen_t *f) {
    return f->t;
}

moy_sh_app_t *moy_sh_screen_app(const moy_sh_screen_t *f) {
    return f->app;
}

void moy_sh_screen_end_app(moy_sh_screen_t *f) {
    moy_sh_app_t *a = f->app;
    f->app = NULL;
    moy_sh_app_close(a);
}

void moy_sh_screen_set_ctrl(moy_sh_screen_t *f, int ctrl) {
    f->ctrl = ctrl != 0;
    if (f->app != NULL) {
        moy_sh_app_set_ctrl(f->app, f->ctrl);
    }
}

size_t moy_sh_screen_prompt(moy_sh_screen_t *f, int more, char *out, size_t cap) {
    return moy_sh_prompt(f->s, more, out, cap);
}

int moy_sh_screen_status(moy_sh_screen_t *f) {
    return moy_sh_status(f->s);
}

int moy_sh_screen_secret(moy_sh_screen_t *f) {
    return moy_sh_asking_secret(f->s);
}

void moy_sh_screen_cancel(moy_sh_screen_t *f) {
    moy_sh_cancel(f->s);
}

int moy_sh_screen_cands(moy_sh_screen_t *f, const char *line, size_t col, moy_sh_cands_t *a) {
    return moy_sh_cands(f->s, line, col, a);
}

void moy_sh_screen_heap(void *(**alloc)(void *ctx, size_t n), void (**free_)(void *ctx, void *p)) {
    moy_sh_host_t h;
    moy_sh_board_host(&h, NULL, NULL, NULL);
    *alloc = h.alloc;
    *free_ = h.free;
}
