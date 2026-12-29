// moycore_svc: the Lua tier's services. moycore_svc.h has the contract.

#include "moy_platform.h"

#include "moy_kmem.h"

#include "moycore_svc.h"
#include "moycore_moybyte.h"
#include "moy_behind.h"
#include "moycore_sandbox.h"      // the tier's one sandbox, without the cart runtime

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "lauxlib.h"
#include "lua.h"
#include "lualib.h"
#include "lrom.h"                 // a chunk's functions whole (MODIFICATIONS.md, item 7)
#include "moy_evq.h"
#include "moy_json.h"
#include "moy_proc_exit.h"
#include "moy_super.h"
#include "moy_vmq.h"
#include "moy_code_uses.h"
#pragma weak moy_code_uses_end

// The console calls a service's `moybyte` table holds, generated from
// native/os_calls.json (none in an image without the app ABI).
#if defined(__has_include) && __has_include("moy_app_lua_rows.h")
#include "moy_app_lua_rows.h"
#else
#define MOY_APP_LUA_CALLS(X)
#endif


#ifdef MOY_ON_BOARD
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/idf_additions.h"
#include "sdkconfig.h"
#define SVC_TASKS 1
#include "moy_tasks.h"              // the task's core and stack (MOY_TASK_SVC)
#endif

// The notifications' queue (native/moy_kernel/moy_notes.h), where the image
// has it.
#include "moy_notes.h"
#pragma weak moy_notes_post_more

// The OS log (native/moy_kernel/moy_log.h), where the image has it.
#include "moy_log.h"
#pragma weak moy_log_write
enum { LOG_ERR = 3, LOG_WARNING = 4, LOG_INFO = 6 };

// The prefs names' JSON (native/moy_app/moy_app_lua.h), where the image has
// the app ABI: a message's arguments, the console's names and its answers.
#if __has_include("moy_app_lua.h")
#include "moy_app_lua.h"
#else
int moy_app_lua_json_push(lua_State *L, const char *text, size_t n);
const char *moy_app_lua_json_dump(lua_State *L, int idx, size_t *n);
int moy_app_lua_call_here(lua_State *L, const char *verb);
#endif
#pragma weak moy_app_lua_call_here
#pragma weak moy_app_lua_json_push
#pragma weak moy_app_lua_json_dump
// The crypto rows (moy_app_lua.h), which need no grant.
#if __has_include("moy_app_lua.h")
#include "moy_app_lua.h"
#else
int moy_app_lua_open_crypto(lua_State *L);
#endif
#pragma weak moy_app_lua_open_crypto

// The role names of its app's run (moy_app_lua.h), where the image has the
// app ABI.
#if defined(__has_include)
#if __has_include("moy_app_run.h")
#include "moy_app_run.h"
#define SVC_APP 1
#if __has_include("moy_app_lua.h")
#include "moy_app_lua.h"
#else
int moy_app_lua_open_hop(lua_State *L, const struct moy_app_run *run, moy_app_lua_hop_fn hop);
#endif
#pragma weak moy_app_lua_open_hop
#endif
#endif

#define HOOK_COUNT 1000         // instructions between the hook's looks at the clock

// The clock a call's time is read by: the services' own (moy_behind.h). On a
// computer, where the calls are stepped on the caller's thread, it is that
// thread's processor time: another program that takes the processor away in a
// call of a millisecond is no overrun of the service's, and the supervisor
// paused one for it, its messages unserved.
static inline int64_t svc_now_us(void) {
    #if !defined(MOY_ON_BOARD) && !defined(__EMSCRIPTEN__) && defined(CLOCK_THREAD_CPUTIME_ID)
    struct timespec ts;
    if (clock_gettime(CLOCK_THREAD_CPUTIME_ID, &ts) == 0) {
        return (int64_t)ts.tv_sec * 1000000 + ts.tv_nsec / 1000;
    }
    #endif
    return moy_behind_now_us();
}

enum { CALL_OK, CALL_ERR, CALL_ABORT, CALL_EXIT, CALL_WAIT };
// What follows a call's end.
enum { THEN_CHUNK, THEN_START, THEN_STOP, THEN_CB };
// A console call's passage: posted on the VM's queue, answered by the console.
enum { REQ_NONE, REQ_POSTED, REQ_ANSWERED };

typedef struct {
    lua_State *L;
    char *src;                  // its scripts, until its start loads them (pack_chunks)
    size_t n;
    char *env;                  // what the console hands it, until its start reads it
    size_t envn;
    uint32_t pid;
    uint32_t start_ms;          // its start's limit: the chunk's and moy_start's
    uint16_t gen;
    volatile uint8_t state;
    volatile uint8_t stop_req;
    volatile uint8_t done;      // its task is gone (or it never had one)
    volatile int32_t exit;
    volatile uint32_t heap;
    volatile uint32_t cpu_us;
    moycore_mb_t mb;            // its `moybyte` table's wakes (moycore_moybyte.h)
    uint8_t mb_open;
    uint8_t own_q;              // its event queue is its own, opened at its start
    uint8_t orphan;             // its VM stopped before its task was done
    // the call under way: its coroutine (anchored at co_ref), NULL for none
    lua_State *co;
    int co_ref;
    uint8_t then;
    int64_t seg;                // when its current run began
    int64_t t0;                 // when it began, less its waits
    int64_t spent;              // what it has run, its waits apart
    uint32_t budget;
    uint8_t aborted;
    uint8_t exiting;
    uint8_t nomem;              // it ended for memory (LUA_ERRMEM)
    uint32_t asked;             // the most its state asked to hold and was refused
    int32_t exit_req;
    // the message it delivers: taken from its event queue, handed to each of
    // its handlers in turn (msg_next the next to look at, moycore_mb_next)
    char *msg;                  // its arguments, a JSON array; NULL: none
    size_t msg_n;
    uint32_t msg_next;
    moy_evq_ev_t ev;            // its sender and its name
    // its console call, on the VM's queue (moy_vmq.h)
    uint8_t req;                // REQ_*
    uint32_t ticket;
    char req_name[MOY_VMQ_NAME];
    char *ans;                  // the answer, NULL: refused
    size_t ans_n;
    char id[32];
    char why[MOYCORE_SVC_WHY];
    moy_code_uses_t code;       // the code area's extents its state points into
#ifdef SVC_APP
    moy_app_run_t run;          // its app's run, g 0 for none
#endif
#ifdef SVC_TASKS
    TaskHandle_t task;
#endif
} svc_t;

static svc_t *s_row[MOYCORE_SVCS];
static uint16_t s_gen;

// A row is put in or taken out of the table under the kernel's lock
// (native/moy_kernel/moy_lock.h; weak, for a build without it, whose one task
// needs none), so moycore_svc_of may walk it from any task; every other walk
// is the VM's task's, which alone writes it.
#include "moy_lock.h"
#pragma weak moy_lock_take
#pragma weak moy_lock_give

static void row_put(uint32_t slot, svc_t *s) {
    if (moy_lock_take != NULL) {
        moy_lock_take();
    }
    s_row[slot] = s;
    if (moy_lock_give != NULL) {
        moy_lock_give();
    }
}

// -- the clock, the memory -------------------------------------------------------

static void *mem_realloc(void *p, size_t n) {
    return moy_krealloc(p, n, MOY_LIFE_KEPT, MOY_KMEM_PSRAM);
}

static void *mem_calloc(size_t n) {
    return moy_kalloc(n, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
}

static char *mem_copy(const char *p, size_t n) {
    char *c = mem_realloc(NULL, n + 1u);
    if (c != NULL) {
        if (n) {
            memcpy(c, p, n);
        }
        c[n] = 0;
    }
    return c;
}

static uint32_t s_held;         // every state's bytes, summed (THE BUDGET)

// THE POOL (moycore_svc.h): a state's small blocks, out of PSRAM's one heap.
#if defined(MOY_ON_BOARD) && defined(MOY_HAS_PSRAM)
#include "multi_heap.h"
static uint8_t *s_pool;
static multi_heap_handle_t s_pool_heap;
static portMUX_TYPE s_pool_mux = portMUX_INITIALIZER_UNLOCKED;
static uint32_t s_pool_misses;

void moycore_svc_reserve(void) {
    if (s_pool == NULL) {
        s_pool = moy_kalloc(MOYCORE_SVC_POOL_BYTES, MOY_LIFE_KEPT, MOY_KMEM_PSRAM);
        s_pool_heap = s_pool != NULL ? multi_heap_register(s_pool, MOYCORE_SVC_POOL_BYTES)
                                     : NULL;
        if (s_pool_heap != NULL) {
            multi_heap_set_lock(s_pool_heap, &s_pool_mux);
        }
    }
}

static bool pooled(const void *p) {
    return s_pool != NULL && (const uint8_t *)p >= s_pool
           && (const uint8_t *)p < s_pool + MOYCORE_SVC_POOL_BYTES;
}

// A state's block of `n` bytes in place of `p` (Lua's realloc, n > 0): the
// pool's while it fits there, PSRAM's past MOYCORE_SVC_POOL_MAX or a full pool.
static void *state_realloc(void *p, size_t osize, size_t n) {
    if (s_pool_heap != NULL && n <= MOYCORE_SVC_POOL_MAX && (p == NULL || pooled(p))) {
        void *q = p == NULL ? multi_heap_malloc(s_pool_heap, n)
                            : multi_heap_realloc(s_pool_heap, p, n);
        if (q != NULL) {
            return q;
        }
        s_pool_misses++;
    }
    if (p == NULL || !pooled(p)) {
        return mem_realloc(p, n);
    }
    void *q = mem_realloc(NULL, n);         // out of the pool: past its max, or it is full
    if (q != NULL) {
        memcpy(q, p, osize < n ? osize : n);
        multi_heap_free(s_pool_heap, p);
    }
    return q;
}

static void state_free(void *p) {
    if (pooled(p)) {
        multi_heap_free(s_pool_heap, p);
    } else {
        moy_kfree(p);
    }
}

bool moycore_svc_pool_stats(size_t *high, uint32_t *misses) {
    *high = 0u;
    *misses = s_pool_misses;
    if (s_pool_heap == NULL) {
        return false;
    }
    multi_heap_info_t i;
    multi_heap_get_info(s_pool_heap, &i);
    *high = MOYCORE_SVC_POOL_BYTES - i.minimum_free_bytes;
    return true;
}
#else
void moycore_svc_reserve(void) {
}

static void *state_realloc(void *p, size_t osize, size_t n) {
    (void)osize;
    return mem_realloc(p, n);
}

static void state_free(void *p) {
    moy_kfree(p);
}

bool moycore_svc_pool_stats(size_t *high, uint32_t *misses) {
    *high = 0u;
    *misses = 0u;
    return false;
}
#endif

// The state's allocator: every byte it holds counted, HEAP_MAX the cap and
// the board's budget the services' sum's.
static void *svc_alloc(void *ud, void *ptr, size_t osize, size_t nsize) {
    svc_t *s = ud;
    if (ptr == NULL) {
        osize = 0;
    }
    if (nsize == 0) {
        state_free(ptr);
        s->heap -= (uint32_t)osize;
        __atomic_sub_fetch(&s_held, (uint32_t)osize, __ATOMIC_RELAXED);
        return NULL;
    }
    if (nsize > osize) {
        uint32_t more = (uint32_t)(nsize - osize);
        bool refused = s->heap + more > MOYCORE_SVC_HEAP_MAX;
        #ifdef MOYCORE_SVC_BUDGET
        refused = refused
                  || __atomic_load_n(&s_held, __ATOMIC_RELAXED) + more > MOYCORE_SVC_BUDGET;
        #endif
        if (refused) {
            if (s->heap + more > s->asked) {
                s->asked = s->heap + more;
            }
            return NULL;
        }
    }
    void *p = state_realloc(ptr, osize, nsize);
    if (p != NULL) {
        s->heap += (uint32_t)nsize - (uint32_t)osize;
        __atomic_add_fetch(&s_held, (uint32_t)nsize - (uint32_t)osize, __ATOMIC_RELAXED);
    }
    return p;
}

int moycore_svc_room(uint32_t *free, uint32_t *floor, uint32_t *cost, uint32_t *first) {
    #if defined(MOYCORE_SVC_FLOOR) && defined(MOY_ON_BOARD)
    *free = (uint32_t)heap_caps_get_free_size(MOY_KMEM_SRAM_CAPS);
    *floor = MOYCORE_SVC_FLOOR;
    *cost = MOYCORE_SVC_COST;
    *first = MOYCORE_SVC_FIRST;
    return 1;
    #else
    *free = *floor = *cost = *first = 0u;
    return 0;
    #endif
}

uint32_t moycore_svc_budget(uint32_t *held) {
    *held = __atomic_load_n(&s_held, __ATOMIC_RELAXED);
    #ifdef MOYCORE_SVC_BUDGET
    return MOYCORE_SVC_BUDGET;
    #else
    return 0;
    #endif
}

static svc_t *of_state(lua_State *L) {
    return *(svc_t **)lua_getextraspace(L);
}

// -- a call ------------------------------------------------------------------------

static void hook(lua_State *L, lua_Debug *ar) {
    (void)ar;
    svc_t *s = of_state(L);
    if (!s->aborted && !s->exiting && (uint32_t)(svc_now_us() - s->t0) <= s->budget) {
        return;
    }
    s->aborted = s->aborted || !s->exiting;
    if (lua_isyieldable(L)) {
        lua_yield(L, 0);
        return;
    }
    luaL_error(L, "aborted: past its time");
}

// Run the call's coroutine on, `nargs` values on its stack's top: how it
// stopped. A call that waits on a console call keeps its coroutine.
static int resume(svc_t *s, int nargs) {
    lua_State *co = s->co;
    s->seg = svc_now_us();
    s->t0 = s->seg - s->spent;
    int nres = 0;
    int rc = lua_resume(co, s->L, nargs, &nres);
    int64_t t = svc_now_us();
    s->cpu_us += (uint32_t)(t - s->seg);
    s->spent = t - s->t0;
    int out;
    if (s->exiting) {
        out = CALL_EXIT;
    } else if (s->aborted) {
        out = CALL_ABORT;
    } else if (rc == LUA_YIELD && s->req == REQ_POSTED) {
        return CALL_WAIT;
    } else if (rc == LUA_OK) {
        out = CALL_OK;
    } else if (rc == LUA_YIELD) {
        snprintf(s->why, sizeof s->why, "a callback yielded outside a coroutine");
        out = CALL_ERR;
    } else {
        const char *m = lua_tostring(co, -1);
        snprintf(s->why, sizeof s->why, "%s", m != NULL ? m : "an error object");
        s->nomem = s->nomem || rc == LUA_ERRMEM;
        out = CALL_ERR;
    }
    luaL_unref(s->L, LUA_REGISTRYINDEX, s->co_ref);
    s->co = NULL;
    lua_settop(s->L, 0);
    return out;
}

// The function on top of the main state's stack and its `nargs` arguments,
// called on a fresh coroutine within `budget` microseconds; `then` is what
// follows its end.
static int call(svc_t *s, uint32_t budget, int nargs, uint8_t then) {
    lua_State *L = s->L;
    lua_State *co = lua_newthread(L);
    s->co_ref = luaL_ref(L, LUA_REGISTRYINDEX);
    lua_xmove(L, co, nargs + 1);
    lua_sethook(co, hook, LUA_MASKCOUNT, HOOK_COUNT);
    s->co = co;
    s->aborted = 0;
    s->budget = budget;
    s->spent = 0;
    s->then = then;
    return resume(s, nargs);
}

// -- the names -----------------------------------------------------------------------

static int l_print(lua_State *L) {
    int n = lua_gettop(L);
    luaL_Buffer b;
    luaL_buffinit(L, &b);
    for (int i = 1; i <= n; i++) {
        if (i > 1) {
            luaL_addchar(&b, '\t');
        }
        luaL_tolstring(L, i, NULL);
        luaL_addvalue(&b);
    }
    luaL_pushresult(&b);
    size_t len;
    const char *text = lua_tolstring(L, -1, &len);
    if (moy_log_write != NULL) {
        moy_log_write(LOG_INFO, of_state(L)->pid, text, len);
    }
    return 0;
}

static int l_exit(lua_State *L) {
    svc_t *s = of_state(L);
    s->exit_req = (int32_t)luaL_optinteger(L, 1, 0);
    s->exiting = 1;
    if (lua_isyieldable(L)) {
        return lua_yield(L, 0);
    }
    return luaL_error(L, "exit");
}

static int l_time(lua_State *L) {
    lua_pushinteger(L, (lua_Integer)time(NULL));
    return 1;
}

static int l_clock(lua_State *L) {
    svc_t *s = of_state(L);
    lua_pushnumber(L, (lua_Number)(s->cpu_us + (uint32_t)(svc_now_us() - s->seg)) / 1e6f);
    return 1;
}

// A console call answered: its answer's value, or nil and why.
static int console_k(lua_State *L, int status, lua_KContext ctx) {
    (void)status;
    (void)ctx;
    svc_t *s = of_state(L);
    lua_settop(L, 0);
    luaL_checkstack(L, 2, NULL);
    if (s->ans != NULL && moy_app_lua_json_push(L, s->ans, s->ans_n)) {
        moy_kfree(s->ans);
        s->ans = NULL;
        return 1;
    }
    lua_pushnil(L);
    if (s->ans != NULL && s->ans_n > 1u && s->ans[0] == '!') {     // a refusal's code
        lua_pushlstring(L, s->ans + 1, s->ans_n - 1u);
    } else {
        lua_pushfstring(L, "the console refused %s", s->req_name);
    }
    moy_kfree(s->ans);
    s->ans = NULL;
    return 2;
}

// The arguments from `first` on as a JSON array, pushed.
static const char *args_json(lua_State *L, int first, size_t *len) {
    int last = lua_gettop(L), n = last >= first ? last - first + 1 : 0;
    luaL_checkstack(L, 2 * n + 4, NULL);
    lua_pushliteral(L, "[");
    for (int i = first; i <= last; i++) {
        if (i > first) {
            lua_pushliteral(L, ", ");
        }
        moy_app_lua_json_dump(L, i, NULL);
    }
    lua_pushliteral(L, "]");
    lua_concat(L, n > 0 ? 2 * n + 1 : 2);
    return lua_tolstring(L, -1, len);
}

// Console call `name` answered by C, as no VM runs: 1 with its answer pushed,
// 0 for one the console answers once it is back.
static int answered(lua_State *L, svc_t *s, const char *name) {
    if (moy_app_lua_call_here != NULL && moy_app_lua_call_here(L, name)) {
        return 1;
    }
    // A notification with more than its two texts: the rest goes with it.
    int top = lua_gettop(L);
    if (moy_notes_post_more == NULL || strcmp(name, "moybyte.notify") != 0 || top < 3
        || lua_type(L, 1) != LUA_TSTRING || lua_type(L, 2) != LUA_TSTRING) {
        return 0;
    }
    size_t sn, bn, mn;
    const char *more = args_json(L, 3, &mn);
    const char *summary = lua_tolstring(L, 1, &sn), *body = lua_tolstring(L, 2, &bn);
    int32_t id = moy_notes_post_more(s->pid, summary, sn, body, bn, more, mn);
    lua_settop(L, top);
    if (id <= 0) {
        return 0;
    }
    lua_pushinteger(L, id);
    return 1;
}

// A console call (its name the upvalue): its arguments posted as a JSON array
// and the call's coroutine yielded until the VM's task answers. Where no VM
// runs C answers those it can, so a service goes on under a game.
static int l_console(lua_State *L) {
    svc_t *s = of_state(L);
    if (L != s->co || !lua_isyieldable(L)) {
        return luaL_error(L, "a console call outside the service's own call");
    }
    if (moy_app_lua_json_dump == NULL || moy_app_lua_json_push == NULL) {
        return luaL_error(L, "no console calls in this build");
    }
    if (!moy_vmq_vm_up() && answered(L, s, lua_tostring(L, lua_upvalueindex(1)))) {
        return 1;
    }
    size_t len;
    const char *text = args_json(L, 1, &len);
    snprintf(s->req_name, sizeof s->req_name, "%s", lua_tostring(L, lua_upvalueindex(1)));
    int rc = moy_vmq_post(s->pid, s->req_name, text, len, &s->ticket);
    if (rc != MOY_VMQ_OK) {
        return luaL_error(L, rc == MOY_VMQ_FULL ? "the console's queue is full"
                                                : "no memory for a console call");
    }
    lua_settop(L, 0);
    s->req = REQ_POSTED;
    return lua_yieldk(L, 0, 0, console_k);
}

static const luaL_Reg OS[] = { { "time", l_time }, { "clock", l_clock }, { NULL, NULL } };


// The tier's one sandbox (moycore_lua_sandbox), `print` and `os` the
// service's own, and its process's `moybyte` table with `exit`.
static void open_names(lua_State *L) {
    svc_t *s = of_state(L);
    moycore_lua_sandbox(L);
    lua_pushcfunction(L, l_print);
    lua_setglobal(L, "print");
    luaL_newlib(L, OS);
    lua_setglobal(L, "os");
    moycore_mb_open(L, &s->mb, s->pid, l_console);
    s->mb_open = 1;
    lua_getglobal(L, "moybyte");
    lua_pushcfunction(L, l_exit);
    lua_setfield(L, -2, "exit");
    lua_pop(L, 1);
    if (moy_app_lua_open_crypto != NULL) {
        moy_app_lua_open_crypto(L);     // its run's role binding's, held with no grant
    }
}

#ifdef SVC_APP
// fn(arg) on the VM's task, for a row of the app's run (moy_app_lua.h's hop).
// From the service's own task it is a hop on the VM's queue (moy_vmq.h), the
// task waiting until the VM's task has run it, the wait not counted against
// the call's budget nor its time; anywhere else (a stepped tier, the VM's
// task) fn runs in place. A row answered `here` runs in place, its time
// (the store's) not counted either.
static int vm_hop(lua_State *L, void (*fn)(void *), void *arg, int here) {
    #ifdef SVC_TASKS
    svc_t *s = of_state(L);
    if (here && xTaskGetCurrentTaskHandle() == s->task) {
        int64_t t0 = svc_now_us();
        fn(arg);
        uint32_t took = (uint32_t)(svc_now_us() - t0);
        s->t0 += took;
        s->seg += took;
        return 0;
    }
    if (!here && xTaskGetCurrentTaskHandle() == s->task) {
        int64_t t0 = svc_now_us();
        if (moy_vmq_hop(s->pid, fn, arg, NULL) != MOY_VMQ_OK) {
            return luaL_error(L, "the console's queue is full");
        }
        uint32_t waited = (uint32_t)(svc_now_us() - t0);
        s->t0 += waited;
        s->seg += waited;
        return 0;
    }
    #else
    (void)L;
    #endif
    (void)here;
    fn(arg);
    return 0;
}
#endif

// The role names its app's run grants (moy_app_lua.h), each row hopping to
// the VM's task, with os.clock kept the service's own. Run protected.
static int l_open_run(lua_State *L) {
    #ifdef SVC_APP
    svc_t *s = of_state(L);
    if (s->run.g != 0u && moy_app_lua_open_hop != NULL
        && moy_app_lua_open_hop(L, &s->run, vm_hop)) {
        lua_getglobal(L, "os");
        lua_pushcfunction(L, l_clock);
        lua_setfield(L, -2, "clock");
        lua_pop(L, 1);
    }
    #else
    (void)L;
    #endif
    return 0;
}

// What the console hands the service, [values, calls]: each value a global,
// each call a global console call. Run protected.
static int l_open_env(lua_State *L) {
    svc_t *s = of_state(L);
    if (s->env == NULL || moy_app_lua_json_push == NULL
        || !moy_app_lua_json_push(L, s->env, s->envn) || !lua_istable(L, -1)) {
        return 0;
    }
    int env = lua_gettop(L);
    if (lua_rawgeti(L, env, 1) == LUA_TTABLE) {
        lua_pushnil(L);
        while (lua_next(L, -2) != 0) {
            if (lua_type(L, -2) == LUA_TSTRING) {
                lua_setglobal(L, lua_tostring(L, -2));
            } else {
                lua_pop(L, 1);
            }
        }
    }
    lua_settop(L, env);
    if (lua_rawgeti(L, env, 2) == LUA_TTABLE) {
        lua_Integer n = (lua_Integer)lua_rawlen(L, -1);
        for (lua_Integer i = 1; i <= n; i++) {
            if (lua_rawgeti(L, env + 1, i) == LUA_TSTRING) {
                const char *name = lua_tostring(L, -1);
                lua_pushvalue(L, -1);
                lua_pushcclosure(L, l_console, 1);
                lua_setglobal(L, name);
            }
            lua_pop(L, 1);
        }
    }
    lua_settop(L, 0);
    return 0;
}

// -- the life ------------------------------------------------------------------------

// The extents its scripts lie in given back (moy_code_uses.h): its state,
// which pointed into them, is closed or was never made.
static void code_end(svc_t *s) {
    if (s->code.n != 0u && moy_code_uses_end != NULL) {
        moy_code_uses_end(&s->code);
    }
    s->code.n = 0;
}

static void end(svc_t *s, int32_t code) {
    if (s->L != NULL && s->mb_open) {
        lua_settop(s->L, 0);
        moycore_mb_end(s->L, &s->mb);
    }
    s->mb_open = 0;
    moy_vmq_drop(s->pid);
    if (s->own_q) {
        moy_evq_close(s->pid);
        s->own_q = 0;
    }
    if (s->L != NULL) {
        lua_close(s->L);
        s->L = NULL;
    }
    code_end(s);
    s->co = NULL;
    moy_kfree(s->src);
    s->src = NULL;
    moy_kfree(s->env);
    s->env = NULL;
    moy_kfree(s->msg);
    s->msg = NULL;
    moy_kfree(s->ans);
    s->ans = NULL;
    s->req = REQ_NONE;
    s->exit = code;
    uint32_t pid = s->pid;              // read before the end: the row may be reaped from there
    s->state = MOYCORE_SVC_EXITED;
    moy_evq_want(pid, MOY_EVQ_WANT_POLL);    // its reap is the VM's
}

static bool has_wakes(const svc_t *s) {
    return s->mb_open && moycore_mb_wakes(&s->mb);
}

// The answer of a start's or a stop's call: true when the service ended.
static bool ended_by(svc_t *s, int rc, const char *past) {
    if (rc == CALL_OK) {
        return false;
    }
    if (rc == CALL_EXIT) {
        end(s, s->exit_req);
    } else if (rc == CALL_ABORT) {
        snprintf(s->why, sizeof s->why, "%s ran past %u ms", past,
                 (unsigned)(s->then == THEN_STOP ? MOYCORE_SVC_STOP_MS : s->start_ms));
        end(s, MOY_PROC_KILLED);
    } else {
        end(s, MOYCORE_SVC_EXIT_CRASHED);
    }
    return true;
}

static void started(svc_t *s) {
    if (!has_wakes(s)) {
        end(s, 0);
        return;
    }
    s->state = MOYCORE_SVC_RUNNING;
}

static void after(svc_t *s, int rc);

// A call begun; what follows it once it ends, now or after its waits.
static void begin(svc_t *s, uint32_t budget, int nargs, uint8_t then) {
    int rc = call(s, budget, nargs, then);
    if (rc != CALL_WAIT) {
        after(s, rc);
    }
}

static void after(svc_t *s, int rc) {
    switch (s->then) {
        case THEN_CHUNK:
            if (ended_by(s, rc, "its start")) {
                return;
            }
            if (lua_getglobal(s->L, "moy_start") == LUA_TFUNCTION) {
                begin(s, s->start_ms * 1000u, 0, THEN_START);
            } else {
                lua_settop(s->L, 0);
                started(s);
            }
            return;
        case THEN_START:
            if (!ended_by(s, rc, "its start")) {
                started(s);
            }
            return;
        case THEN_STOP:
            if (!ended_by(s, rc, "its stop")) {
                end(s, 0);
            }
            return;
        default:
            break;
    }
    if (rc == CALL_EXIT) {
        end(s, s->exit_req);
    } else if (rc == CALL_ERR) {
        end(s, MOYCORE_SVC_EXIT_CRASHED);
    } else if (rc == CALL_ABORT || s->spent > (int64_t)MOY_SUPER_SLICE_US) {
        // the one supervisor's rungs (moy_super.h): a suspension holds its
        // wakes unserved until it is resumed
        moy_super_charge(s->pid, (uint32_t)s->spent, rc == CALL_ABORT);
    }
}

// A service's scripts as its start keeps them, one block: per script its
// chunk's name (NUL-ended, empty for the service's own `=id`), its length
// (4 bytes) and its text. An installed chunk (`fixed`) keeps its address and
// its image's (NULL for none) instead of its bytes, its length's top bit
// (FIXED) set: both lie in the code area for the boot (moycore_svc.h).
#define FIXED 0x80000000u

static char *pack_chunks(const moycore_svc_chunk_t *chunks, size_t count, size_t *out) {
    size_t n = 0;
    for (size_t i = 0; i < count; i++) {
        n += (chunks[i].name != NULL ? strlen(chunks[i].name) : 0u) + 1u + 4u
             + (chunks[i].fixed ? 2u * sizeof(const char *) : chunks[i].n);
    }
    char *p = mem_realloc(NULL, n + 1u);
    if (p == NULL) {
        return NULL;
    }
    char *at = p;
    for (size_t i = 0; i < count; i++) {
        size_t k = chunks[i].name != NULL ? strlen(chunks[i].name) : 0u;
        memcpy(at, chunks[i].name != NULL ? chunks[i].name : "", k + 1u);
        at += k + 1u;
        uint32_t len = (uint32_t)chunks[i].n | (chunks[i].fixed ? FIXED : 0u);
        memcpy(at, &len, 4u);
        at += 4u;
        if (chunks[i].fixed) {
            memcpy(at, &chunks[i].src, sizeof(const char *));
            memcpy(at + sizeof(const char *), &chunks[i].rom, sizeof(const void *));
            at += 2u * sizeof(const char *);
        } else {
            if (chunks[i].n) {
                memcpy(at, chunks[i].src, chunks[i].n);
            }
            at += chunks[i].n;
        }
    }
    *out = n;
    return p;
}

// Runs the scripts it is handed, in order: every chunk's own locals stay its
// own, and they share through globals, as a window's scripts do.
static const char CHUNKS[] =
    "local f = {...}\n"
    "return function() for i = 1, #f do f[i]() end end\n";

// Its scripts loaded: LUA_OK with the one function its start runs pushed,
// else the error pushed.
static int load_chunks(svc_t *s) {
    int count = 0;
    for (size_t at = 0; at < s->n; count++) {
        const char *name = s->src + at;
        at += strlen(name) + 1u;
        uint32_t len;
        memcpy(&len, s->src + at, 4u);
        at += 4u;
        if (!lua_checkstack(s->L, 2)) {
            return LUA_ERRMEM;          // no error pushed: "it does not load"
        }
        size_t step = (len & FIXED) ? 2u * sizeof(const char *) : len;
        if (count == 0 && at + step < s->n) {
            int rc = luaL_loadbufferx(s->L, CHUNKS, sizeof CHUNKS - 1u, "=chunks", "t");
            if (rc != LUA_OK) {
                return rc;
            }
        }
        int rc;
        const void *rom = NULL;
        if (len & FIXED) {
            memcpy(&rom, s->src + at + sizeof(const char *), sizeof rom);
        }
        if (rom != NULL && lua_romheld(s->L, rom)) {
            // its functions whole where its image lies (MODIFICATIONS.md, item 7)
            rc = lua_loadrom(s->L, rom);
        } else if (len & FIXED) {
            // the release's signed chunk, its code read where it lies (mode
            // "bf": native/moy_lua/lua/MODIFICATIONS.md, item 6)
            const char *p;
            memcpy(&p, s->src + at, sizeof p);
            rc = luaL_loadbufferx(s->L, p, len & ~FIXED, *name ? name : s->id, "bf");
        } else {
            rc = luaL_loadbufferx(s->L, s->src + at, len, *name ? name : s->id, "t");
        }
        if (rc != LUA_OK) {
            return rc;
        }
        at += step;
    }
    return count > 1 ? lua_pcall(s->L, count, 1, 0) : LUA_OK;
}

// A step of its start that did not return LUA_OK ends it with its error.
static bool failed(svc_t *s, int rc, const char *what) {
    if (rc == LUA_OK) {
        return false;
    }
    const char *m = lua_tostring(s->L, -1);
    snprintf(s->why, sizeof s->why, "%s", m != NULL ? m : what);
    s->nomem = rc == LUA_ERRMEM;
    end(s, MOYCORE_SVC_EXIT_CRASHED);
    return true;
}

// The images its installed chunks have, in the order its scripts load: the
// order their writer built each after the ones before it (device/zero_svc.py),
// so a state holds each after the images whose strings it shares (lrom.h).
static int images(const svc_t *s, const void **rom) {
    int k = 0;
    for (size_t at = 0; at < s->n;) {
        at += strlen(s->src + at) + 1u;
        uint32_t len;
        memcpy(&len, s->src + at, 4u);
        at += 4u;
        if (!(len & FIXED)) {
            at += len;
            continue;
        }
        const void *img;
        memcpy(&img, s->src + at + sizeof(const char *), sizeof img);
        at += 2u * sizeof(const char *);
        if (img != NULL && k < LUAI_MAXROM) {
            rom[k++] = img;
        }
    }
    return k;
}

static void start(svc_t *s) {
    const void *rom[LUAI_MAXROM];
    s->L = lua_newstaterom(svc_alloc, s, rom, images(s, rom));
    if (s->L == NULL) {
        snprintf(s->why, sizeof s->why, "no memory for its state");
        s->nomem = 1;
        end(s, MOYCORE_SVC_EXIT_CRASHED);
        return;
    }
    *(svc_t **)lua_getextraspace(s->L) = s;
    #ifdef MOYCORE_SVC_GC_PAUSE
    lua_gc(s->L, LUA_GCINC, MOYCORE_SVC_GC_PAUSE, 0, 0);
    #endif
    open_names(s->L);
    lua_pushcfunction(s->L, l_open_run);
    if (failed(s, lua_pcall(s->L, 0, 0, 0), "its roles do not open")) {
        return;
    }
    lua_pushcfunction(s->L, l_open_env);
    if (failed(s, lua_pcall(s->L, 0, 0, 0), "its names do not open")) {
        return;
    }
    moy_kfree(s->env);
    s->env = NULL;
    if (failed(s, load_chunks(s), "it does not load")) {
        return;
    }
    moy_kfree(s->src);
    s->src = NULL;
    begin(s, s->start_ms * 1000u, 0, THEN_CHUNK);
}

static void stop(svc_t *s) {
    s->state = MOYCORE_SVC_STOPPING;
    if (lua_getglobal(s->L, "moy_stop") == LUA_TFUNCTION) {
        begin(s, MOYCORE_SVC_STOP_MS * 1000u, 0, THEN_STOP);
        return;
    }
    end(s, 0);
}

// The next handler of the message under way, or of the oldest one on its
// event queue (moycore_mb_next): pushed on the main state with its
// arguments, the message held for it: how many arguments, -1 for none.
static int take_mail(svc_t *s) {
    for (;;) {
        if (s->msg != NULL) {
            int nargs = moycore_mb_next(s->L, &s->mb, &s->ev, s->msg, s->msg_n, &s->msg_next);
            if (nargs >= 0) {
                return nargs;
            }
        }
        moy_kfree(s->msg);
        s->msg = NULL;
        char small[256];
        int rc = moy_evq_take(s->pid, &s->ev, small, sizeof small);
        if (rc == MOY_EVQ_RANGE) {
            char *big = mem_realloc(NULL, s->ev.n + 1u);
            if (big == NULL) {
                return -1;
            }
            if (moy_evq_take(s->pid, &s->ev, big, s->ev.n + 1u) != MOY_EVQ_OK) {
                moy_kfree(big);
                return -1;
            }
            s->msg = big;
        } else if (rc == MOY_EVQ_OK) {
            s->msg = mem_copy(small, s->ev.n);
            if (s->msg == NULL) {
                return -1;
            }
        } else {
            return -1;
        }
        s->msg_n = s->ev.n;
        s->msg_next = 0;
    }
}

// What is due on `s`: its messages (its timers' among them, which the
// kernel's run posts it), each handler a call; 0 where it has more to hand
// at once, else UINT32_MAX (its wait is the timers' deadline, its task's).
static uint32_t run(svc_t *s) {
    if (s->co != NULL) {
        if (s->req == REQ_POSTED) {
            char *ans = NULL;
            size_t n = 0;
            int got = moy_vmq_result(s->ticket, &ans, &n);
            if (got == MOY_VMQ_WAITING) {
                return UINT32_MAX;
            }
            s->ans = got == MOY_VMQ_OK ? ans : NULL;
            s->ans_n = n;
        }
        s->req = REQ_NONE;
        int rc = resume(s, 0);
        if (rc != CALL_WAIT) {
            after(s, rc);
        }
        if (s->co != NULL) {
            return UINT32_MAX;
        }
    }
    if (s->state == MOYCORE_SVC_STARTING && s->L == NULL) {
        start(s);
        if (s->co != NULL) {
            return UINT32_MAX;
        }
    }
    if (s->state == MOYCORE_SVC_RUNNING && s->stop_req) {
        stop(s);
        if (s->co != NULL) {
            return UINT32_MAX;
        }
    }
    if (s->state != MOYCORE_SVC_RUNNING || moy_super_held(s->pid)) {
        return UINT32_MAX;
    }
    if (s->msg == NULL) {
        moy_evq_step(s->pid);           // a run hands MOY_EVQ_BATCH messages at most
    }
    int nargs;
    while (s->state == MOYCORE_SVC_RUNNING && !s->stop_req && !moy_super_held(s->pid)
           && (nargs = take_mail(s)) >= 0) {
        begin(s, MOY_SUPER_ABORT_US, nargs, THEN_CB);
        if (s->co != NULL) {
            return UINT32_MAX;
        }
    }
    if (s->state != MOYCORE_SVC_RUNNING) {
        return UINT32_MAX;
    }
    if (s->stop_req
        || (s->msg == NULL && moy_evq_queued(s->pid) != 0u && !moy_super_held(s->pid))) {
        return 0;                       // the next run hands the rest
    }
    if (!has_wakes(s)) {
        end(s, 0);
    }
    return UINT32_MAX;
}

#ifdef SVC_TASKS
static void svc_task(void *arg) {
    svc_t *s = arg;
    moy_evq_mine(s->pid);
    moy_behind_join();
    for (;;) {
        uint32_t next = moy_evq_timers_run();   // the kernel's timers, its own among them
        uint32_t wait = run(s);
        if (s->state == MOYCORE_SVC_EXITED) {
            break;
        }
        wait = next < wait ? next : wait;
        if (wait > 1000u) {
            wait = 1000u;
        }
        moy_evq_wait(s->pid, wait > 0 ? wait : 1u);     // the one kernel wait
    }
    moy_evq_unwait(s->pid);             // the queue may outlive this task
    #if MOY_TASK_SVC_PSRAM
    // A task made with its caps is deleted by another (row_free): its own
    // delete would make a helper task, in internal SRAM, to free its stack.
    s->done = 1;
    for (;;) {
        vTaskSuspend(NULL);
    }
    #else
    s->done = 1;
    moy_task_delete(MOY_TASK_SVC, NULL);
    #endif
}
#endif

static void wake(svc_t *s) {
    moy_evq_kick(s->pid);
}

// -- the table -----------------------------------------------------------------------

static svc_t *row_of(uint32_t h) {
    uint32_t slot = (h & 0xFFu) - 1u;
    if (h == 0 || slot >= MOYCORE_SVCS || s_row[slot] == NULL
        || s_row[slot]->gen != (uint16_t)(h >> 8)) {
        return NULL;
    }
    return s_row[slot];
}

// A row whose service has exited and whose task is done, freed with its
// task where a reaper deletes it.
static void row_free(uint32_t slot) {
    svc_t *s = s_row[slot];
    row_put(slot, NULL);
    code_end(s);
    #if MOY_TASK_SVC_PSRAM
    if (s->task != NULL) {
        moy_task_delete(MOY_TASK_SVC, s->task);
    }
    #endif
    moy_kfree(s);
}

// A done row no scheduler will reap (its VM stopped), freed with the event
// queue that scheduler opened for it.
static void orphan_free(uint32_t slot) {
    uint32_t pid = s_row[slot]->pid;
    row_free(slot);
    if (moy_evq_has(pid)) {
        moy_evq_close(pid);
    }
}

static uint32_t handle_of(uint32_t slot) {
    return s_row[slot] != NULL ? ((uint32_t)s_row[slot]->gen << 8) | (slot + 1u) : 0u;
}

int moycore_svc_start(uint32_t pid, const char *id, const moycore_svc_chunk_t *chunks,
                      size_t count, const char *env, size_t envn,
                      const struct moy_app_run *app, uint32_t start_ms,
                      struct moy_code_uses *code, uint32_t *h) {
    if (count == 0) {
        return MOYCORE_SVC_BAD;
    }
    uint32_t slot = 0;
    while (slot < MOYCORE_SVCS && s_row[slot] != NULL
           && !(s_row[slot]->orphan && s_row[slot]->done)) {
        slot++;
    }
    if (slot == MOYCORE_SVCS) {
        return MOYCORE_SVC_FULL;
    }
    if (s_row[slot] != NULL) {
        orphan_free(slot);
    }
    svc_t *s = mem_calloc(sizeof(svc_t));
    size_t n = 0;
    char *copy = pack_chunks(chunks, count, &n);
    char *envc = env != NULL ? mem_copy(env, envn) : NULL;
    if (s == NULL || copy == NULL || (env != NULL && envc == NULL)) {
        moy_kfree(s);
        moy_kfree(copy);
        moy_kfree(envc);
        return MOYCORE_SVC_NOMEM;
    }
    for (size_t i = 0; i < count && moy_proof_open != NULL; i++) {
        struct moy_proof_read *r = moy_proof_open(pid);      // the bytes it runs (moy_proof.h)
        moy_proof_add(r, chunks[i].src, chunks[i].n + (chunks[i].fixed ? MOYCORE_CHUNK_SIG : 0));
        moy_proof_close(r);
    }
    s->src = copy;
    s->n = n;
    s->env = envc;
    s->envn = envn;
    s->pid = pid;
    s->start_ms = start_ms != 0u ? start_ms : MOYCORE_SVC_STOP_MS;
    #ifdef SVC_APP
    if (app != NULL) {
        s->run = *app;
    }
    #else
    (void)app;
    #endif
    snprintf(s->id, sizeof s->id, "=%s", id != NULL ? id : "service");
    if (++s_gen == 0) {
        s_gen = 1;
    }
    s->gen = s_gen;
    s->state = MOYCORE_SVC_STARTING;
    if (!moy_evq_has(pid)) {
        if (moy_evq_open(pid, id != NULL ? id : "service", NULL, 0u) != MOY_EVQ_OK) {
            moy_kfree(copy);
            moy_kfree(envc);
            moy_kfree(s);
            return MOYCORE_SVC_NOMEM;
        }
        s->own_q = 1;
    }
    if (code != NULL) {
        s->code = *code;                    // the service's from here: its end gives them back
        code->n = 0;
    }
    row_put(slot, s);
    #ifdef SVC_TASKS
    if (!moy_task_spawn(MOY_TASK_SVC, svc_task, s, &s->task)) {
        row_put(slot, NULL);
        if (s->own_q) {
            moy_evq_close(pid);
        }
        if (code != NULL) {
            *code = s->code;                // the caller's, as if never handed
        }
        moy_kfree(copy);
        moy_kfree(envc);
        moy_kfree(s);
        return MOYCORE_SVC_NOMEM;
    }
    #else
    s->done = 1;
    #endif
    *h = handle_of(slot);
    return MOYCORE_SVC_OK;
}

int moycore_svc_stop(uint32_t h) {
    svc_t *s = row_of(h);
    if (s == NULL) {
        return MOYCORE_SVC_STALE;
    }
    s->stop_req = 1;
    wake(s);
    return MOYCORE_SVC_OK;
}

int moycore_svc_info(uint32_t h, moycore_svc_info_t *out) {
    svc_t *s = row_of(h);
    if (s == NULL) {
        return MOYCORE_SVC_STALE;
    }
    uint32_t overruns, strikes;
    moy_super_info(s->pid, &overruns, &strikes);
    out->state = s->state;
    out->strikes = (uint8_t)strikes;
    out->exit = s->state == MOYCORE_SVC_EXITED ? s->exit : 0;
    out->heap = s->heap;
    out->cpu_us = s->cpu_us;
    out->pid = s->pid;
    if (s->state == MOYCORE_SVC_EXITED) {
        memcpy(out->why, s->why, sizeof out->why);
    } else {
        out->why[0] = 0;
    }
    out->wakes = (uint8_t)(s->mb_open ? moycore_mb_count(&s->mb) : 0u);
    out->mail = (uint8_t)moy_evq_queued(s->pid);
    out->need = s->state == MOYCORE_SVC_EXITED && s->nomem ? s->asked : 0u;
    return MOYCORE_SVC_OK;
}

int moycore_svc_reap(uint32_t h) {
    svc_t *s = row_of(h);
    if (s == NULL) {
        return MOYCORE_SVC_STALE;
    }
    if (s->state != MOYCORE_SVC_EXITED || !s->done) {
        return MOYCORE_SVC_BAD;
    }
    row_free((h & 0xFFu) - 1u);
    return MOYCORE_SVC_OK;
}

uint32_t moycore_svc_at(uint32_t slot) {
    return slot < MOYCORE_SVCS ? handle_of(slot) : 0u;
}

bool moycore_svc_tasks(void) {
    #ifdef SVC_TASKS
    return true;
    #else
    return false;
    #endif
}

static uint32_t svc_find(const char *id, size_t n, bool term) {
    uint32_t pid = 0u;
    if (n + 1u >= sizeof ((svc_t *)0)->id) {
        return 0u;
    }
    if (moy_lock_take != NULL) {
        moy_lock_take();
    }
    for (uint32_t i = 0; i < MOYCORE_SVCS && pid == 0u; i++) {
        svc_t *s = s_row[i];
        if (s != NULL && !s->stop_req && !s->orphan && !s->exiting
            && (s->state == MOYCORE_SVC_STARTING || s->state == MOYCORE_SVC_RUNNING)
            && strncmp(s->id + 1, id, n) == 0 && s->id[n + 1u] == 0) {
            pid = s->pid;
            if (term) {
                s->stop_req = 1;
            }
        }
    }
    if (moy_lock_give != NULL) {
        moy_lock_give();
    }
    if (term && pid != 0u) {
        moy_evq_kick(pid);
    }
    return pid;
}

uint32_t moycore_svc_of(const char *id, size_t n) {
    return svc_find(id, n, false);
}

uint32_t moycore_svc_term(const char *id, size_t n) {
    return svc_find(id, n, true);
}

uint32_t moycore_svc_step(void) {
    uint32_t wait = UINT32_MAX;
    #ifndef SVC_TASKS
    wait = moy_evq_timers_run();
    for (uint32_t i = 0; i < MOYCORE_SVCS; i++) {
        svc_t *s = s_row[i];
        if (s != NULL && s->state != MOYCORE_SVC_EXITED) {
            uint32_t w = run(s);
            wait = w < wait ? w : wait;
        }
    }
    #endif
    return wait;
}

void moycore_svc_reset(void) {
    #ifndef SVC_TASKS
    for (uint32_t i = 0; i < MOYCORE_SVCS; i++) {
        svc_t *s = s_row[i];
        if (s != NULL) {
            if (s->state != MOYCORE_SVC_EXITED) {
                end(s, MOY_PROC_KILLED);
            }
            row_put(i, NULL);
            code_end(s);
            moy_kfree(s);
        }
    }
    #endif
}

void moycore_svc_vm_stop(bool keep) {
    #ifdef SVC_TASKS
    if (keep) {
        return;
    }
    // A fresh start follows: each service ends now. No console answers a
    // call any more, so each is refused, and the hops its role rows wait on
    // are served here, on the VM's task while the VM still stands.
    int64_t until = moy_now_us() + (int64_t)(MOYCORE_SVC_STOP_MS + 500u) * 1000;
    for (;;) {
        bool live = false;
        for (uint32_t i = 0; i < MOYCORE_SVCS; i++) {
            svc_t *s = s_row[i];
            if (s != NULL && !s->done) {
                s->stop_req = 1;
                moy_vmq_drop(s->pid);
                wake(s);
                live = true;
            }
        }
        if (!live || moy_now_us() >= until) {
            break;
        }
        moy_vmq_serve();
        vTaskDelay(1);
    }
    // No reaper outlives the VM: each row and the queue its scheduler opened
    // go now, and one still running goes at the next start once it is done.
    for (uint32_t i = 0; i < MOYCORE_SVCS; i++) {
        svc_t *s = s_row[i];
        if (s == NULL) {
            continue;
        }
        if (s->done) {
            orphan_free(i);
        } else {
            s->orphan = 1;
        }
    }
    #else
    (void)keep;
    moycore_svc_reset();
    #endif
}
