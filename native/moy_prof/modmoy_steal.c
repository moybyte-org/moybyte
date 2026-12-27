// moy_steal: what takes a frame's time on the loop's core besides the frame.
// A bench image's alone (MOYBYTE_STEAL_METER=1 at the build, an ESP32-S3):
// micropython.cmake compiles this file and links its wraps only then, and a
// shipped image has no line of it. tools/frame_steal.py reads it.
//
// The link wraps the kernel's own calls, so FreeRTOS and the loop are built
// as they ship:
//   vTaskSwitchContext  every switch on either core: the time since the last
//                       one is the task's that ran.
//   xTaskIncrementTick  when the 100 Hz tick came.
//   moy_idle_tick,      a frame's top (after its input) and its end, before
//   moy_perf_account    the loop sleeps.
//
// The loop's task is off its core in two ways, told apart by the list it is
// in as it goes. READY: something above it runs, and the frame lost that time
// (`stolen`). BLOCKED: the frame waits for something itself (`waited`): the
// other tasks' time in a wait is counted apart, on both cores, and so is each
// wait by the place it stands at, with those that ended on the tick. A wait
// lasts until the task runs again, so one that ended under a task above it
// holds that task's rest.
// Interrupts stay in the time of whoever they interrupt; the core's two
// performance counters count the cycles above level 0 and above level 2, so
// level 1 and 2 handlers are the difference, and the second holds critical
// sections, level 3 and the register windows' spills.
//
// All that a switch touches is internal: a switch comes with the cache off.

#include <string.h>

#include "py/obj.h"
#include "py/runtime.h"
#include "py/mperrno.h"

#include "sdkconfig.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/list.h"
#include "esp_attr.h"
#include "esp_cpu.h"
#include "esp_cpu_utils.h"
#include "esp_debug_helpers.h"
#include "esp_heap_caps.h"
#include "esp_private/cache_utils.h"
#include "esp_private/freertos_debug.h"
#include "esp_timer.h"
#include "eri.h"
#include "xtensa_context.h"
#include "xtensa-debug-module.h"

#include "moy_idle.h"
#include "moy_loop.h"
#include "moy_perf.h"

#define TASKS 24
#define SITES 24
#define DEPTH 5
#define FRAMES 1024
#define LIVE_MAX 64             // the tasks a board has at most
#define WAIT_MIN_US 100         // a wait under this is not worth its place
#define ON_TICK_US 80           // from the tick's interrupt to the task's first instruction

typedef struct {
    TaskHandle_t h;
    uint32_t stolen, waited, runs, longest;     // us, us, stretches in `stolen`, us
} task_t;

typedef struct {
    uint32_t pc[DEPTH];
    uint32_t n, us, longest, on_tick, on_tick_us;
} site_t;

// One frame, as tools/frame_steal.py unpacks it.
typedef struct {
    uint32_t us, stolen, longest, waited, ints, masked;
    uint16_t switches, waits;
    uint8_t slot, drew, by, on_tick;
} frame_t;

extern void *volatile pxCurrentTCBs[];

static DRAM_ATTR struct {
    volatile bool on, in_frame;
    int core;
    TaskHandle_t game;
    int list_off;                       // the state list item's container in a TCB
    uint32_t ready_lo, ready_hi;        // the ready lists
    // each core: who runs, since when
    void *cur[2];
    uint32_t since[2];
    task_t task[2][TASKS];
    uint32_t dropped;                   // time of a task past the table
    // the loop's task, off its core
    bool away, blocked;
    uint32_t away_at;
    volatile uint32_t wait_at;          // the open wait's start, 0 none (core 0 reads it)
    uint32_t other[TASKS];              // core 0's running task's share at a wait's end
    volatile uint32_t tick_at;
    // the frame
    frame_t f;
    uint32_t top, pm[2], drawn;
    // the meter's own
    uint32_t calls, cycles;
    site_t site[SITES];
    uint32_t site_full;
} S;
static frame_t *s_ring;
static uint32_t s_n;

static inline IRAM_ATTR uint32_t now_us(void) {
    uint32_t t = (uint32_t)esp_timer_get_time();
    return t ? t : 1;
}

static IRAM_ATTR task_t *row_of(int core, void *h) {
    task_t *t = S.task[core];
    for (int i = 0; i < TASKS; i++) {
        if (t[i].h == h) {
            return &t[i];
        }
        if (t[i].h == NULL) {
            t[i].h = h;
            return &t[i];
        }
    }
    return NULL;
}

// The place the loop's task waited at: its saved frame's callers.
static IRAM_ATTR void site(uint32_t us, bool on_tick) {
    if (!spi_flash_cache_enabled()) {
        return;
    }
    // It yielded by a call, or by the interrupt an API's yield asks for: each
    // leaves its own frame, whose first word says which.
    const XtSolFrame *sol = *(XtSolFrame *const *)S.game;
    const XtExcFrame *exc = (const XtExcFrame *)sol;
    esp_backtrace_frame_t bt = {.pc = sol->pc, .sp = sol->a1, .next_pc = sol->a0};
    if (sol->exit != 0) {
        bt.pc = exc->pc;
        bt.sp = exc->a1;
        bt.next_pc = exc->a0;
    }
    uint32_t pc[DEPTH] = {0};
    pc[0] = esp_cpu_process_stack_pc(bt.pc);
    for (int i = 1; i < DEPTH && bt.next_pc != 0; i++) {
        if (!esp_backtrace_get_next_frame(&bt)) {
            break;
        }
        pc[i] = esp_cpu_process_stack_pc(bt.pc);
    }
    for (int i = 0; i < SITES; i++) {
        site_t *s = &S.site[i];
        bool same = true;
        for (int k = 0; k < DEPTH; k++) {
            same &= s->pc[k] == pc[k];
        }
        if (s->n == 0) {
            for (int k = 0; k < DEPTH; k++) {
                s->pc[k] = pc[k];
            }
            same = true;
        }
        if (same) {
            s->n++;
            s->us += us;
            if (us > s->longest) {
                s->longest = us;
            }
            if (on_tick) {
                s->on_tick++;
                s->on_tick_us += us;
            }
            return;
        }
    }
    S.site_full++;
}

static IRAM_ATTR void switched(int core, void *was, void *next, uint32_t t) {
    uint32_t us = t - S.since[core];
    S.since[core] = t;
    S.cur[core] = next;
    if (!S.in_frame) {
        return;
    }
    if (core != S.core) {
        // What ran here while the frame waits.
        uint32_t w = S.wait_at;
        if (w != 0) {
            uint32_t in = t - w;
            task_t *r = row_of(core, was);
            if (r != NULL) {
                r->waited += in < us ? in : us;
            }
        }
        return;
    }
    if (was == S.game) {
        uint32_t list = *(uint32_t *)((uint8_t *)was + S.list_off);
        S.away = true;
        S.blocked = list < S.ready_lo || list >= S.ready_hi;
        S.away_at = t;
        if (S.blocked) {
            S.wait_at = t;
        }
        return;
    }
    if (!S.away) {
        return;                         // the frame began while another ran
    }
    task_t *r = row_of(core, was);
    if (r == NULL) {
        S.dropped += us;
    } else if (S.blocked) {
        r->waited += us;
    } else {
        r->stolen += us;
        r->runs++;
        if (us > r->longest) {
            r->longest = us;
        }
        if (us > S.f.longest) {
            S.f.longest = us;
            S.f.by = (uint8_t)(r - S.task[core]);
        }
    }
    if (next == S.game) {
        uint32_t all = t - S.away_at;
        S.away = false;
        if (!S.blocked) {
            S.f.stolen += all;
            S.f.switches++;
            return;
        }
        S.wait_at = 0;
        S.f.waited += all;
        S.f.waits++;
        // The other core's task still running now: its switch comes later.
        int o = 1 - core;
        uint32_t since = S.since[o];
        uint32_t from = (int32_t)(since - S.away_at) > 0 ? since : S.away_at;
        task_t *m = S.cur[o] != NULL ? row_of(o, S.cur[o]) : NULL;
        if (m != NULL && (int32_t)(t - from) > 0) {
            S.other[m - S.task[o]] += t - from;
        }
        bool on_tick = t - S.tick_at < ON_TICK_US;
        if (on_tick) {
            S.f.on_tick++;
        }
        if (all >= WAIT_MIN_US) {
            site(all, on_tick);
        }
    }
}

void __real_vTaskSwitchContext(void);
IRAM_ATTR void __wrap_vTaskSwitchContext(void) {
    if (!S.on) {
        __real_vTaskSwitchContext();
        return;
    }
    int core = (int)esp_cpu_get_core_id();
    void *was = pxCurrentTCBs[core];
    __real_vTaskSwitchContext();
    void *next = pxCurrentTCBs[core];
    uint32_t c0 = esp_cpu_get_cycle_count();
    if (next != was) {
        switched(core, was, next, now_us());
    }
    if (core == S.core) {
        S.calls++;
        S.cycles += esp_cpu_get_cycle_count() - c0;
    }
}

BaseType_t __real_xTaskIncrementTick(void);
IRAM_ATTR BaseType_t __wrap_xTaskIncrementTick(void) {
    if (S.on) {
        S.tick_at = now_us();
    }
    return __real_xTaskIncrementTick();
}

// -- the frame ---------------------------------------------------------------------

static void counters(void) {
    for (int i = 0; i < 2; i++) {
        uint32_t level = i ? 2 : 0;
        eri_write(ERI_PERFMON_PMCTRL0 + i * 4,
                  PMCTRL_KRNLCNT | (level << PMCTRL_TRACELEVEL_SHIFT) | (0xffffu << PMCTRL_MASK_SHIFT));
    }
    eri_write(ERI_PERFMON_PGM, 1);
}

void __real_moy_idle_tick(moy_idle_t *d, uint32_t now, bool active, moy_idle_out_t *out);
void __wrap_moy_idle_tick(moy_idle_t *d, uint32_t now, bool active, moy_idle_out_t *out) {
    if (S.on) {
        TaskHandle_t me = xTaskGetCurrentTaskHandle();
        if (me != S.game) {
            S.in_frame = false;
            S.game = me;
            S.core = (int)esp_cpu_get_core_id();
            counters();
        }
        // Its ready list, its own priority's place in the array of them.
        uint32_t list = *(uint32_t *)((uint8_t *)me + S.list_off);
        S.ready_lo = list - (uint32_t)uxTaskPriorityGet(NULL) * sizeof(List_t);
        S.ready_hi = S.ready_lo + configMAX_PRIORITIES * sizeof(List_t);
        portDISABLE_INTERRUPTS();
        memset(&S.f, 0, sizeof S.f);
        S.away = false;
        S.wait_at = 0;
        S.top = now_us();
        S.pm[0] = (uint32_t)eri_read(ERI_PERFMON_PM0);
        S.pm[1] = (uint32_t)eri_read(ERI_PERFMON_PM0 + 4);
        S.in_frame = true;
        portENABLE_INTERRUPTS();
    }
    __real_moy_idle_tick(d, now, active, out);
}

bool __real_moy_perf_account(moy_perf_t *p, uint32_t now, uint32_t elapsed);
bool __wrap_moy_perf_account(moy_perf_t *p, uint32_t now, uint32_t elapsed) {
    if (S.on && S.in_frame && xTaskGetCurrentTaskHandle() == S.game) {
        portDISABLE_INTERRUPTS();
        S.in_frame = false;
        S.f.us = now_us() - S.top;
        uint32_t a = (uint32_t)eri_read(ERI_PERFMON_PM0) - S.pm[0];
        uint32_t b = (uint32_t)eri_read(ERI_PERFMON_PM0 + 4) - S.pm[1];
        portENABLE_INTERRUPTS();
        S.f.ints = (a > b ? a - b : 0) / CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ;
        S.f.masked = b / CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ;
        uint32_t drawn = moy_loop_drawn();
        S.f.drew = drawn != S.drawn;
        S.drawn = drawn;
        S.f.slot = (uint8_t)moy_loop_slot();
        if (s_n < FRAMES) {
            s_ring[s_n++] = S.f;
        }
    }
    return __real_moy_perf_account(p, now, elapsed);
}

// -- moy_steal ------------------------------------------------------------------------

// start(): from the next frame on, to FRAMES of them. A second one starts over.
static mp_obj_t steal_start(void) {
    S.on = false;
    vTaskDelay(2);
    if (s_ring == NULL) {
        s_ring = heap_caps_malloc(FRAMES * sizeof(frame_t), MALLOC_CAP_SPIRAM);
        if (s_ring == NULL) {
            mp_raise_OSError(MP_ENOMEM);
        }
    }
    memset(&S, 0, sizeof S);
    s_n = 0;
    // A TCB's state list item: the first word that names the task itself is
    // its pvOwner, and the container is the next.
    TaskHandle_t me = xTaskGetCurrentTaskHandle();
    for (int i = 1; i < 16; i++) {
        if (((uint32_t *)me)[i] == (uint32_t)me) {
            S.list_off = (i + 1) * 4;
            break;
        }
    }
    if (S.list_off == 0) {
        mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("a TCB this does not know"));
    }
    S.since[0] = S.since[1] = now_us();
    S.drawn = moy_loop_drawn();
    S.on = true;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(steal_start_obj, steal_start);

// stop() -> (frames held, the meter's calls and cycles, us past the table,
// places past theirs). Everything stands until the next start.
static mp_obj_t steal_stop(void) {
    S.on = false;
    mp_obj_t t[] = {
        mp_obj_new_int_from_uint(s_n), mp_obj_new_int_from_uint(S.calls),
        mp_obj_new_int_from_uint(S.cycles), mp_obj_new_int_from_uint(S.dropped),
        mp_obj_new_int_from_uint(S.site_full),
    };
    return mp_obj_new_tuple(MP_ARRAY_SIZE(t), t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(steal_stop_obj, steal_stop);

// frames(i, n): that many frame records from i, as bytes.
static mp_obj_t steal_frames(mp_obj_t i_in, mp_obj_t n_in) {
    uint32_t i = (uint32_t)mp_obj_get_int(i_in), n = (uint32_t)mp_obj_get_int(n_in);
    if (i > s_n) {
        i = s_n;
    }
    if (n > s_n - i) {
        n = s_n - i;
    }
    return mp_obj_new_bytes((const byte *)(s_ring + i), n * sizeof(frame_t));
}
static MP_DEFINE_CONST_FUN_OBJ_2(steal_frames_obj, steal_frames);

// tasks() -> [(core, row, name, priority, stolen us, waited us, stretches, longest us)].
// A task that ended since reads as "?".
static mp_obj_t steal_tasks(void) {
    mp_obj_t l = mp_obj_new_list(0, NULL);
    TaskSnapshot_t *snap = m_new(TaskSnapshot_t, LIVE_MAX);
    UBaseType_t tcb = 0;
    UBaseType_t n = uxTaskGetSnapshotAll(snap, LIVE_MAX, &tcb);
    for (int c = 0; c < 2; c++) {
        for (int i = 0; i < TASKS && S.task[c][i].h != NULL; i++) {
            const task_t *r = &S.task[c][i];
            const char *name = "?";
            int prio = -1;
            for (UBaseType_t k = 0; k < n; k++) {
                if (snap[k].pxTCB == (void *)r->h) {
                    name = pcTaskGetName(r->h);
                    prio = (int)uxTaskPriorityGet(r->h);
                }
            }
            mp_obj_t t[] = {
                MP_OBJ_NEW_SMALL_INT(c), MP_OBJ_NEW_SMALL_INT(i), mp_obj_new_str(name, strlen(name)),
                MP_OBJ_NEW_SMALL_INT(prio), mp_obj_new_int_from_uint(r->stolen),
                mp_obj_new_int_from_uint(r->waited + (c != S.core ? S.other[i] : 0)),
                mp_obj_new_int_from_uint(r->runs), mp_obj_new_int_from_uint(r->longest),
            };
            mp_obj_list_append(l, mp_obj_new_tuple(MP_ARRAY_SIZE(t), t));
        }
    }
    m_del(TaskSnapshot_t, snap, LIVE_MAX);
    return l;
}
static MP_DEFINE_CONST_FUN_OBJ_0(steal_tasks_obj, steal_tasks);

// sites() -> [(pcs, waits, us, longest us, ended on the tick, their us)].
static mp_obj_t steal_sites(void) {
    mp_obj_t l = mp_obj_new_list(0, NULL);
    for (int i = 0; i < SITES && S.site[i].n; i++) {
        const site_t *s = &S.site[i];
        mp_obj_t pc[DEPTH];
        for (int k = 0; k < DEPTH; k++) {
            pc[k] = mp_obj_new_int_from_uint(s->pc[k]);
        }
        mp_obj_t t[] = {
            mp_obj_new_tuple(DEPTH, pc), mp_obj_new_int_from_uint(s->n),
            mp_obj_new_int_from_uint(s->us), mp_obj_new_int_from_uint(s->longest),
            mp_obj_new_int_from_uint(s->on_tick), mp_obj_new_int_from_uint(s->on_tick_us),
        };
        mp_obj_list_append(l, mp_obj_new_tuple(MP_ARRAY_SIZE(t), t));
    }
    return l;
}
static MP_DEFINE_CONST_FUN_OBJ_0(steal_sites_obj, steal_sites);

static const mp_rom_map_elem_t steal_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_steal) },
    { MP_ROM_QSTR(MP_QSTR_start), MP_ROM_PTR(&steal_start_obj) },
    { MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_PTR(&steal_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_frames), MP_ROM_PTR(&steal_frames_obj) },
    { MP_ROM_QSTR(MP_QSTR_tasks), MP_ROM_PTR(&steal_tasks_obj) },
    { MP_ROM_QSTR(MP_QSTR_sites), MP_ROM_PTR(&steal_sites_obj) },
};
static MP_DEFINE_CONST_DICT(steal_globals, steal_globals_table);

const mp_obj_module_t mp_module_moy_steal = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&steal_globals,
};
MP_REGISTER_MODULE(MP_QSTR_moy_steal, mp_module_moy_steal);
