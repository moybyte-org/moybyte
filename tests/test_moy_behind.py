"""Services behind a game (native/moy_kernel/moy_behind.c), the real C over
six FreeRTOS calls: below the game while one plays, a slice at the end of a
frame that waits for nothing, and as they were made once it does not."""

import ctypes
import pathlib
import shutil
import subprocess

import pytest

KERNEL = pathlib.Path(__file__).resolve().parents[1] / "native" / "moy_kernel"
ABOVE, BEHIND = 2, 0

STUB = r"""
#pragma once
#include <stdbool.h>
#include <stdint.h>
#define MOY_TASK_SVC_CORE 1
#define tskIDLE_PRIORITY 0
#define ESP_OK 0
typedef struct { int prio, ready; } task_t;
typedef task_t *TaskHandle_t;
typedef unsigned UBaseType_t;
typedef int moy_mutex_t;
#define MOY_MUTEX_INIT 0
enum { eReady = 1, eBlocked = 2 };
extern TaskHandle_t t_now;
extern int t_locked, t_armed;
extern int64_t t_us;
static inline void moy_mutex_lock(moy_mutex_t *m) { (void)m; t_locked++; }
static inline void moy_mutex_unlock(moy_mutex_t *m) { (void)m; t_locked--; }
static inline TaskHandle_t xTaskGetCurrentTaskHandle(void) { return t_now; }
static inline UBaseType_t uxTaskPriorityGet(TaskHandle_t t) { return (UBaseType_t)(t ? t : t_now)->prio; }
static inline void vTaskPrioritySet(TaskHandle_t t, UBaseType_t p) { (t ? t : t_now)->prio = (int)p; }
static inline int eTaskGetState(TaskHandle_t t) { return t->ready ? eReady : eBlocked; }
static inline int64_t moy_now_us(void) { return t_us; }
"""
TIMER = r"""
#pragma once
#include "moy_tasks.h"
typedef struct { void (*callback)(void *); const char *name; } esp_timer_create_args_t;
typedef int *esp_timer_handle_t;
extern void (*t_end)(void *);
static inline int esp_timer_create(const esp_timer_create_args_t *a, esp_timer_handle_t *h) {
    t_end = a->callback; *h = &t_armed; return ESP_OK; }
static inline bool esp_timer_is_active(esp_timer_handle_t h) { return *h != 0; }
static inline int esp_timer_start_once(esp_timer_handle_t h, uint64_t us) { *h = (int)us; return ESP_OK; }
"""
DRIVER = r"""
#include "moy_behind.h"
#include "moy_tasks.h"
#include "esp_timer.h"
static task_t t[10];
TaskHandle_t t_now;
int t_locked, t_armed;
int64_t t_us;
void (*t_end)(void *);
void d_as(int i) { t_now = &t[i]; }
void d_ready(int i, int on) { t[i].ready = on; }
void d_make(int i, int p) { t[i].prio = p; }
int d_prio(int i) { return t[i].prio; }
int d_armed(void) { return t_armed; }
int d_locked(void) { return t_locked; }
void d_pass(int us) { t_us += us; }
int d_clock(void) { return (int)moy_behind_now_us(); }
void d_fire(void) { t_armed = 0; t_end(0); }
"""


@pytest.fixture
def k(tmp_path):
    cc = shutil.which("cc")
    if cc is None:
        pytest.skip("no C compiler")
    (tmp_path / "moy_tasks.h").write_text(STUB)
    (tmp_path / "moy_platform.h").write_text('#include "moy_tasks.h"\n')
    (tmp_path / "esp_timer.h").write_text(TIMER)
    (tmp_path / "driver.c").write_text(DRIVER)
    for name in ("moy_behind.c", "moy_behind.h"):    # its own copy: a quoted include looks beside the file first
        shutil.copy(KERNEL / name, tmp_path / name)
    so = tmp_path / "behind.so"
    subprocess.run([cc, "-shared", "-fPIC", "-std=gnu11", "-Wall", "-Werror", "-DMOY_ON_BOARD=1", "-I", str(tmp_path),
                    "-o", str(so), str(tmp_path / "moy_behind.c"), str(tmp_path / "driver.c")], check=True)
    d = ctypes.CDLL(str(so))
    d.moy_behind_frame.argtypes = [ctypes.c_bool, ctypes.c_bool]
    d.moy_behind_stands.restype = ctypes.c_bool
    for i in range(10):
        d.d_make(i, ABOVE)
    d.moy_behind_ready()
    return d


def _join(k, *tasks):
    for i in tasks:
        k.d_as(i)
        k.moy_behind_join()


def _prios(k, n=2):
    assert k.d_locked() == 0
    return [k.d_prio(i) for i in range(n)]


def test_services_stand_behind_a_game_and_come_back_with_the_next_frame(k):
    _join(k, 0, 1)
    k.moy_behind_frame(False, False)
    assert _prios(k) == [ABOVE, ABOVE]
    k.moy_behind_frame(True, True)
    assert _prios(k) == [BEHIND, BEHIND]
    k.moy_behind_frame(False, True)
    assert _prios(k) == [ABOVE, ABOVE]


def test_a_frame_that_waits_for_nothing_gives_what_is_due_one_slice(k):
    _join(k, 0, 1)
    k.moy_behind_frame(True, False)
    assert _prios(k) == [BEHIND, BEHIND] and k.d_armed() == 0   # nothing due
    k.d_ready(1, 1)
    k.moy_behind_frame(True, True)
    assert k.d_armed() == 0                                     # the wait is theirs
    k.moy_behind_frame(True, False)
    assert _prios(k) == [ABOVE, ABOVE] and k.d_armed() == 1000
    k.moy_behind_frame(True, False)                             # the slice still runs
    k.d_fire()
    assert _prios(k) == [BEHIND, BEHIND]


def test_a_game_that_ends_inside_a_slice_leaves_them_as_they_were(k):
    _join(k, 0, 1)
    k.d_ready(0, 1)
    k.moy_behind_frame(True, False)
    k.moy_behind_frame(False, False)
    k.d_fire()
    assert _prios(k) == [ABOVE, ABOVE]


def test_one_that_starts_or_ends_under_a_game(k):
    _join(k, 0)
    k.moy_behind_frame(True, True)
    _join(k, 1)
    assert _prios(k) == [BEHIND, BEHIND]
    k.moy_behind_leave(None)                                    # its end is no longer the game's
    assert _prios(k) == [BEHIND, ABOVE]
    k.moy_behind_frame(False, True)
    assert _prios(k) == [ABOVE, ABOVE]


def test_the_services_clock_stands_while_a_games_frame_runs(k):
    _join(k, 0)

    def frame(runs, waits, game=True):
        k.moy_behind_begin()
        k.d_pass(runs)
        inside = k.d_clock()
        k.moy_behind_frame(game, True)
        assert k.d_clock() == inside                            # nor does it jump at the frame's end
        k.d_pass(waits)

    k.d_pass(1)
    frame(10000, 5000, game=False)
    assert k.d_clock() == 15001                                 # no game: the wall's
    frame(10000, 5000)
    was = k.d_clock()
    for _ in range(20):
        frame(15000, 1000)
    assert k.d_clock() - was == 20 * 1000                       # the waits', which are a service's
    frame(15000, 1000, game=False)
    was = k.d_clock()
    frame(10000, 5000, game=False)
    assert k.d_clock() - was == 15000
    k.moy_behind_frame(True, True)
    was = k.d_clock()
    k.moy_behind_begin()                                        # a frame that never came to its end
    k.d_pass(300000)
    frame(15000, 1000)
    assert k.d_clock() - was == 1000
    assert k.d_locked() == 0


def test_only_a_service_behind_a_game_stands_there(k):
    """What the supervisor asks before it calls a long callback an overrun
    (moy_super.c): the console's own task never stands behind."""
    _join(k, 0)
    assert not k.moy_behind_stands()
    k.moy_behind_frame(True, True)
    assert k.moy_behind_stands()
    k.d_as(5)
    assert not k.moy_behind_stands()


def test_a_service_past_the_seats_stays_as_it_was(k):
    _join(k, *range(9))
    k.moy_behind_frame(True, True)
    assert _prios(k, 9) == [BEHIND] * 8 + [ABOVE]
