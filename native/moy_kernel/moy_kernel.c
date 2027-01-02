// moy_kernel: the kernel's entry, the VM service and the crash intake
// (moy_crash.h; #224 sprint 2). The recovery floor is moy_recovery_floor.c and
// the task watchdog moy_wd.c, over what moy_kernel_int.h shares.
//
// THE ENTRY. micropython.cmake defines MICROPY_ESP_IDF_ENTRY, which renames the
// port's app_main, so this file's runs instead (the embed decision,
// native/moy_kernel/moy_kernel.h): the port's board startup, the crash
// intake, then the VM service task with mp_task's stack, priority and core.
// app_main returns, so the IDF main task's stack is freed as it always was.
//
// THE VM SERVICE is mp_task (ports/esp32/main.c at the pinned MPY_TAG), copied:
// the same prelude, init, boot scripts, REPL loop and soft-reset list, in the
// same order, with the changes marked MOY below. It decides the boot first
// (moy_boot_decide), it lands on the recovery floor when the first heap area is
// not there, when the console's boot ends before boot_ok() it records the
// failure and restarts into the floor instead of falling to the REPL, and its
// pin sweep removes only the ISRs a Python handler holds, so the kernel's own
// (input's trackball and touch gate) outlive a soft reset, and each VM start
// clears the VM objects the kernel's modules cached in root pointers, which
// the last heap held. After mp_deinit a VM STOP (moy_kernel_vm_down,
// docs/history/kernel_cartpath_2026-10.md section 5) frees the first area and runs the
// kernel's frame on this task with no VM before the next start. The copy's call list is pinned: mp_task_calls.txt is what it was reviewed
// against, and tools/mp_task_calls.py fails the build when the tag's differs.
//
// THE FLOOR always draws on a boot no VM has run in: a failure inside a running
// VM restarts the board with the floor armed in RTC memory, so the panel, its
// feeder and the bus are untouched when the floor brings them up. Every choice
// on it (RETRY, SAFE, REPL) is a restart with that choice armed, for the same
// reason. The board's panel module gives it four entry points
// (MOY_KERNEL_PANEL(init|fb|present|backlight)) -- a board with no panel names
// none and its floor is serial only -- the board names its input in
// mpconfigboard.h, and serial works on every board: `retry`, `safe`, `repl`,
// `state`, with `KERNEL recovery ...` printed every few seconds.
//
// THE CRASH RECORD (moy_crash.h): __wrap_esp_panic_handler fills it in RTC
// memory on a boot's first panic entry (a fault inside the handling leaves
// it as it is) and calls the real handler; the intake copies it to NVS
// (namespace moy_kernel, key crash) before the VM starts and clears the RTC
// copy. A clean boot touches no NVS.
//
// A HANG IS A RECORD TOO (#160): the console's frame loop feeds the task
// watchdog once per frame (moy_kernel_feed), which subscribes the VM task on
// its first feed. CONFIG_ESP_TASK_WDT_PANIC is on and the timeout is the
// board's (its sdkconfig.board), so a frame that never ends panics the board
// through the same wrapper and the record says TWDT, what ran and why. The loop
// leaves it with moy_kernel_rest, so the REPL is never watched. A console's
// start is watched too, from before first light to its first frame
// (moy_kernel_watch_start): one that hangs restarts with a record, and the
// start after it is a plain one (moy_boot_plain).

#include "moy_kernel_int.h"
#include "moy_game_back.h"
#include "moy_l2.h"
#include "moy_conline.h"
#include "moy_behind.h"
#include "moy_board.h"
#include "moy_screen.h"
#include "moy_trial.h"
#include "moy_netpool.h"
#if CONFIG_IDF_TARGET_ESP32P4
#include "esp_cache.h"
#include "esp_cpu.h"
#include "esp_ipc.h"
#include "soc/ext_mem_defs.h"
#endif

RTC_NOINIT_ATTR moy_kstate_t moy_k_kst;
RTC_NOINIT_ATTR moy_crash_rec_t moy_k_krec;
RTC_NOINIT_ATTR static moy_note_t s_note[MOY_CRASH_CORES];

extern bool g_twdt_isr;                     // esp_system's: the abort came from the TWDT

static uint32_t s_build;                    // the build the record names
static int s_mode = MOY_BOOT_START;
static volatile bool s_proven;
char moy_k_fail_what[MOY_CRASH_WHAT_LEN];
static moy_crash_rec_t *s_last;             // PSRAM, read once
static bool s_last_read, s_fresh;

// ---------------------------------------------------------------------------
// The record: the panic wrapper and the intake
// ---------------------------------------------------------------------------

static IRAM_ATTR void moy_kernel_copy_text(char *dst, size_t cap, const char *src) {
    bool readable = src != NULL
        && (esp_ptr_byte_accessible(src)
            || (esp_ptr_in_drom(src) && spi_flash_cache_enabled()));
    moy_crash_strcpy(dst, cap, readable ? src : NULL);
}

void __real_esp_panic_handler(panic_info_t *info);

static const DRAM_ATTR char s_abort_at[] = "abort() was called at ";

// The panic this boot recorded first. A fault inside the panic's own handling
// (its print, its dump, the other core's entry) enters the wrapper again, and
// the record keeps the crash that started it, not a fault on the way down.
static DRAM_ATTR uint32_t s_recorded;

IRAM_ATTR void __wrap_esp_panic_handler(panic_info_t *info) {
    if (__atomic_exchange_n(&s_recorded, 1u, __ATOMIC_ACQ_REL) != 0u) {
        __real_esp_panic_handler(info);
        return;
    }
    moy_crash_rec_t *r = &moy_k_krec;
    bool cache = spi_flash_cache_enabled();
    for (size_t i = 0; i < sizeof(*r); i++) {
        ((volatile uint8_t *)r)[i] = 0;
    }
    if (g_panic_abort) {
        r->kind = g_twdt_isr ? MOY_CRASH_TWDT : MOY_CRASH_ABORT;
    } else {
        switch (info->exception) {
            case PANIC_EXCEPTION_DEBUG: r->kind = MOY_CRASH_DEBUG; break;
            case PANIC_EXCEPTION_IWDT:  r->kind = MOY_CRASH_IWDT; break;
            case PANIC_EXCEPTION_TWDT:  r->kind = MOY_CRASH_TWDT; break;
            case PANIC_EXCEPTION_ABORT: r->kind = MOY_CRASH_ABORT; break;
            default:                    r->kind = MOY_CRASH_FAULT; break;
        }
    }
    r->core = (uint8_t)info->core;
    r->pc = (uint32_t)info->addr;
    #if __XTENSA__
    const XtExcFrame *f = (const XtExcFrame *)info->frame;
    if (f != NULL) {
        r->pc = f->pc;
        r->cause = f->exccause;
        r->addr = f->excvaddr;
        esp_backtrace_frame_t bt = {
            .pc = f->pc, .sp = f->a1, .next_pc = f->a0, .exc_frame = (void *)f,
        };
        for (int i = 0; i < 4 && bt.next_pc != 0 && esp_stack_ptr_is_sane(bt.sp); i++) {
            if (!esp_backtrace_get_next_frame(&bt)) {
                break;
            }
            r->bt[i] = esp_cpu_process_stack_pc(bt.pc);
        }
    }
    #else
    const RvExcFrame *f = (const RvExcFrame *)info->frame;
    if (f != NULL) {
        r->pc = f->mepc;
        r->cause = f->mcause;
        r->addr = f->mtval;
        r->bt[0] = f->ra;
    }
    #endif
    if (moy_k_kst.magic == MOY_KSTATE_MAGIC) {
        const char *id;
        r->boot = moy_k_kst.boot;
        r->role = (uint8_t)moy_kstate_open_id(&moy_k_kst, &id);
        r->pid = moy_kstate_open_pid(&moy_k_kst, r->role);
        moy_crash_strcpy(r->id, MOY_CRASH_ID_LEN, id);
        r->alone = moy_k_kst.opened == 0;
    }
    r->build = s_build;
    if (cache) {
        r->uptime_ms = (uint32_t)(moy_now_us() / 1000);
        TaskHandle_t t = xTaskGetCurrentTaskHandleForCore(info->core);
        moy_kernel_copy_text(r->task, MOY_CRASH_TASK_LEN, t ? pcTaskGetName(t) : NULL);
        bool vm = t != NULL && t == mp_main_task_handle;
        uint32_t pid = vm ? moy_log_current() : moy_evq_pid_of(t);
        moy_crash_name(r, &moy_k_kst, vm, pid > MOY_LOG_SHELL ? pid : 0, moy_log_name(pid));
        const char *what = g_panic_abort ? g_panic_abort_details : info->reason;
        if (r->kind == MOY_CRASH_TWDT) {
            what = moy_k_twdt_what;
        } else if (g_panic_abort && what != NULL && esp_ptr_byte_accessible(what)) {
            // "abort() was called at PC 0x... on core N": the kind says abort,
            // so the record keeps the PC.
            size_t i = 0;
            while (s_abort_at[i] != '\0' && what[i] == s_abort_at[i]) {
                i++;
            }
            if (s_abort_at[i] == '\0') {
                what += i;
            }
        }
        moy_kernel_copy_text(r->what, MOY_CRASH_WHAT_LEN, what);
    }
    moy_crash_seal(r);
    moy_conline_panic();
    __real_esp_panic_handler(info);
}

// A VM that dies with the board up: the record the panic wrapper would have
// made, from the VM service's side, left in RTC memory for the next intake.
void moy_kernel_record_vm(const char *what) {
    moy_crash_rec_t *r = &moy_k_krec;
    const char *id;
    memset(r, 0, sizeof(*r));
    r->kind = MOY_CRASH_VM;
    r->core = (uint8_t)esp_cpu_get_core_id();
    r->boot = moy_k_kst.boot;
    r->uptime_ms = (uint32_t)(moy_now_us() / 1000);
    r->build = s_build;
    r->role = (uint8_t)moy_kstate_open_id(&moy_k_kst, &id);
    r->pid = moy_kstate_open_pid(&moy_k_kst, r->role);
    moy_crash_strcpy(r->id, MOY_CRASH_ID_LEN, id);
    r->alone = moy_k_kst.opened == 0;
    moy_crash_strcpy(r->task, MOY_CRASH_TASK_LEN, pcTaskGetName(NULL));
    moy_crash_strcpy(r->what, MOY_CRASH_WHAT_LEN, what);
    moy_crash_seal(r);
}

const char *moy_kernel_reset_name(int reason) {
    switch (reason) {
        case ESP_RST_POWERON: return "poweron";
        case ESP_RST_EXT: return "ext";
        case ESP_RST_SW: return "sw";
        case ESP_RST_PANIC: return "panic";
        case ESP_RST_INT_WDT: return "int_wdt";
        case ESP_RST_TASK_WDT: return "task_wdt";
        case ESP_RST_WDT: return "wdt";
        case ESP_RST_DEEPSLEEP: return "deepsleep";
        case ESP_RST_BROWNOUT: return "brownout";
        case ESP_RST_SDIO: return "sdio";
        case ESP_RST_USB: return "usb";
        case ESP_RST_JTAG: return "jtag";
        case ESP_RST_EFUSE: return "efuse";
        case ESP_RST_PWR_GLITCH: return "power_glitch";
        case ESP_RST_CPU_LOCKUP: return "cpu_lockup";
        default: return "unknown";
    }
}

// A reset that means something went wrong even when no record survived it.
static bool moy_kernel_unclean(esp_reset_reason_t rr) {
    switch (rr) {
        case ESP_RST_PANIC: case ESP_RST_INT_WDT: case ESP_RST_TASK_WDT:
        case ESP_RST_WDT: case ESP_RST_BROWNOUT: case ESP_RST_PWR_GLITCH:
        case ESP_RST_CPU_LOCKUP:
            return true;
        default:
            return false;
    }
}

static moy_crash_rec_t *moy_kernel_rec_buf(void) {
    if (s_last == NULL) {
        s_last = moy_kalloc(sizeof(moy_crash_rec_t), MOY_LIFE_KEPT, MOY_KMEM_PSRAM);
    }
    return s_last;
}

static void moy_kernel_print_rec(const char *tag, const moy_crash_rec_t *r) {
    printf("KERNEL %s kind=%s task=%s %s=%s pc=%08x cause=%u addr=%08x bt=%08x,%08x"
           " reset=%s boot=%u up_ms=%u what=%s\n",
           tag, moy_crash_kind_name(r->kind), r->task, moy_crash_role_name(r->role),
           r->id[0] ? r->id : "-", (unsigned)r->pc, (unsigned)r->cause, (unsigned)r->addr,
           (unsigned)r->bt[0], (unsigned)r->bt[1], moy_kernel_reset_name(r->reset),
           (unsigned)r->boot, (unsigned)r->uptime_ms, r->what);
    fflush(stdout);
    moy_log_say(MOY_LOG_CRIT, MOY_LOG_KERNEL, "%s kind=%s task=%s %s=%s pc=%08x reset=%s what=%s",
                tag, moy_crash_kind_name(r->kind), r->task, moy_crash_role_name(r->role),
                r->id[0] ? r->id : "-", (unsigned)r->pc, moy_kernel_reset_name(r->reset),
                r->what);
}

// THE TICK'S NOTE (moy_crash.h, A RESET WITH NO RECORD). The tick runs with the
// flash cache off too, and the tasks' own functions are in flash
// (CONFIG_FREERTOS_PLACE_FUNCTIONS_INTO_FLASH): so the task block is read in
// place, its name at the offset the start found and its interrupted frame at
// its stack's top, which the port saves there before any tick handler runs.
extern void *volatile pxCurrentTCBs[];
static DRAM_ATTR uint32_t s_name_off, s_note_boot;

static IRAM_ATTR void moy_kernel_note(void) {
    int core = esp_cpu_get_core_id();
    const uint8_t *tcb = pxCurrentTCBs[core];
    moy_note_t *n = &s_note[core];
    #if __XTENSA__
    n->pc = (uint32_t)(*(const XtExcFrame *const *)tcb)->pc;
    #else
    n->pc = (uint32_t)(*(const RvExcFrame *const *)tcb)->mepc;
    #endif
    n->at = (uint32_t)(moy_now_us() >> 10);
    // Whole words: a write to RTC memory is the note's cost, whatever its width.
    uint32_t name[MOY_CRASH_TASK_LEN / 4];
    memcpy(name, tcb + s_name_off, sizeof(name));
    memcpy(n->task, name, sizeof(name));
    n->boot = s_note_boot;
}

static void moy_kernel_notes_start(void) {
    TaskHandle_t t = xTaskGetCurrentTaskHandle();
    s_name_off = (uint32_t)((const uint8_t *)pcTaskGetName(t) - (const uint8_t *)t);
    s_note_boot = moy_k_kst.boot ^ MOY_NOTE_MAGIC;
    for (int c = 0; c < portNUM_PROCESSORS; c++) {
        esp_register_freertos_tick_hook_for_cpu(moy_kernel_note, (UBaseType_t)c);
    }
}

// Every core with all its interrupts off, for good: what the watchdog's
// interrupt cannot reach (`moy_kernel.test('lock')`). It runs over a tick
// first, whose note is then of the task that locks up.
static IRAM_ATTR void moy_kernel_lock_core(void *arg) {
    (void)arg;
    esp_rom_delay_us(3000 * portTICK_PERIOD_MS);
    #if __XTENSA__
    XTOS_SET_INTLEVEL(XCHAL_NMILEVEL);
    #else
    RV_CLEAR_CSR(mstatus, MSTATUS_MIE);
    #endif
    for (;;) {
    }
}

void moy_kernel_lock(void) {
    printf("KERNEL test lock\n");
    fflush(stdout);
    vTaskDelay(pdMS_TO_TICKS(50));              // the line out before nothing sends it
    #if portNUM_PROCESSORS > 1
    esp_ipc_call(esp_cpu_get_core_id() ^ 1, moy_kernel_lock_core, NULL);
    #endif
    moy_kernel_lock_core(NULL);
}

static void moy_kernel_intake(void) {
    const esp_app_desc_t *app = esp_app_get_description();
    s_build = (uint32_t)app->app_elf_sha256[0] << 24 | (uint32_t)app->app_elf_sha256[1] << 16
              | (uint32_t)app->app_elf_sha256[2] << 8 | app->app_elf_sha256[3];
    const moy_kstate_t was = moy_k_kst;         // what was OPEN, which the open clears
    uint32_t prev_boot = was.magic == MOY_KSTATE_MAGIC ? was.boot : 0;
    moy_kstate_open(&moy_k_kst);
    moy_kstate_build(&moy_k_kst, s_build);
    esp_reset_reason_t rr = esp_reset_reason();
    bool have = moy_crash_valid(&moy_k_krec);
    if (!have && !moy_kernel_unclean(rr)) {
        moy_kstate_intake(&moy_k_kst, NULL, s_build);
        memset(&moy_k_krec, 0, sizeof(moy_k_krec));
        return;
    }
    if (have) {
        moy_kstate_intake(&moy_k_kst, &moy_k_krec, s_build);
    }
    moy_crash_rec_t *r = moy_kernel_rec_buf();
    if (r == NULL) {
        return;
    }
    if (have) {
        memcpy(r, &moy_k_krec, sizeof(*r));
    } else {
        memset(r, 0, sizeof(*r));
        r->kind = MOY_CRASH_RESET;
        r->boot = prev_boot;
        r->build = s_build;
        moy_crash_strcpy(r->what, MOY_CRASH_WHAT_LEN, moy_kernel_reset_name(rr));
        if (moy_crash_noted(r, s_note, prev_boot)) {
            const char *id;
            r->role = (uint8_t)moy_kstate_open_id(&was, &id);
            r->pid = moy_kstate_open_pid(&was, r->role);
            moy_crash_strcpy(r->id, MOY_CRASH_ID_LEN, id);
        }
    }
    memset(&moy_k_krec, 0, sizeof(moy_k_krec));
    r->reset = (uint8_t)rr;
    moy_crash_seal(r);
    s_last_read = true;
    s_fresh = true;
    nvs_handle_t h;
    if (moy_nvs_open(MOY_KERNEL_NVS, NVS_READWRITE, &h) == ESP_OK) {
        if (nvs_set_blob(h, "crash", r, sizeof(*r)) == ESP_OK) {
            nvs_commit(h);
        }
        nvs_close(h);
    }
    moy_kernel_print_rec("crash", r);
}

const moy_crash_rec_t *moy_kernel_last_crash(void) {
    if (!s_last_read) {
        s_last_read = true;
        moy_crash_rec_t *r = moy_kernel_rec_buf();
        nvs_handle_t h;
        size_t n = sizeof(*r);
        bool ok = false;
        if (r != NULL && moy_nvs_open(MOY_KERNEL_NVS, NVS_READONLY, &h) == ESP_OK) {
            ok = nvs_get_blob(h, "crash", r, &n) == ESP_OK && n == sizeof(*r)
                 && moy_crash_valid(r);
            nvs_close(h);
        }
        if (!ok && r != NULL) {
            r->magic = 0;
        }
    }
    return (s_last != NULL && moy_crash_valid(s_last)) ? s_last : NULL;
}

const moy_crash_rec_t *moy_kernel_take_crash(void) {
    if (!s_fresh) {
        return NULL;
    }
    s_fresh = false;
    return moy_kernel_last_crash();
}

const moy_crash_rec_t *moy_kernel_fresh_crash(void) {
    return s_fresh ? moy_kernel_last_crash() : NULL;
}

void moy_kernel_opened(void) {
    moy_k_kst.opened = 1;
}

void moy_kernel_service(uint32_t pid) {
    moy_kstate_service(&moy_k_kst, pid, (uint32_t)(moy_now_us() / 1000));
}

void moy_kernel_backdrop(const char *id) {
    moy_crash_strcpy(moy_k_kst.backdrop, MOY_CRASH_ID_LEN, id);
}

uint32_t moy_kernel_build(void) {
    return s_build;
}

// The core dump a panic wrote to the coredump partition (sdkconfig.board's
// CONFIG_ESP_COREDUMP_ENABLE_TO_FLASH; tools/coredump.py reads it): its size
// once its checksum holds, else 0. A board on a table without the partition,
// or an image built without the dump, reads 0. It is read once, at the start
// before first light (moy_kernel_dump_read): the IDF's check reads the whole dump 32
// bytes at a time, each read a flash operation that halts the other core
// through its IPC task, so the check costs a boot with a dump ~25 ms of both
// cores, and the boot animation plays on core 0 from first light while the
// console, on core 1, asks for the size (the dev channel's `state`).
static uint32_t s_dump;

static void moy_kernel_dump_read(void) {
#if CONFIG_ESP_COREDUMP_ENABLE_TO_FLASH
    size_t addr = 0, size = 0;
    if (esp_core_dump_image_check() == ESP_OK && esp_core_dump_image_get(&addr, &size) == ESP_OK) {
        s_dump = (uint32_t)size;
    }
#endif
}

uint32_t moy_kernel_dump(void) {
    return s_dump;
}

bool moy_kernel_dump_clear(void) {
#if CONFIG_ESP_COREDUMP_ENABLE_TO_FLASH
    if (esp_core_dump_image_erase() != ESP_OK) {
        return false;
    }
    s_dump = 0;
    return true;
#else
    return false;
#endif
}

// ---------------------------------------------------------------------------
// What the binding reaches
// ---------------------------------------------------------------------------

int moy_kernel_mode(void) {
    return s_mode;
}

#ifdef MOY_HAS_PSRAM
void moy_save_ready(void);
#pragma weak moy_save_ready

// What internal SRAM holds for good from its first use, made at the boot, on
// the VM's task: the saver's task, and the blocks newlib keeps for a task that
// has printed a float (_Balloc's, one of each size it has needed). Made in a
// running console, four of them, 540 bytes in all, stood in the middle of the
// largest free block and halved it.
static void lasting(void) {
    static const double at[] = { 0.1, 1234.5678, 1e22, 1.0 / 3.0 };
    char b[48];
    for (uint32_t i = 0; i < sizeof(at) / sizeof(at[0]); i++) {
        (void)snprintf(b, sizeof(b), "%.17g %.3f", at[i], at[i]);
    }
    if (moy_save_ready != NULL) {
        moy_save_ready();
    }
}
#endif

void moy_kernel_boot_ok(void) {
    #ifdef MOY_HAS_PSRAM
    lasting();
    #endif
    moy_kmem_mark();
    moy_kernel_stamp(MOY_STAMP_FRAME);
    s_proven = true;
    moy_kernel_watch_started();
    moy_boot_proven(&moy_k_kst);
}

void moy_kernel_boot_failed(const char *what) {
    moy_crash_strcpy(moy_k_fail_what, sizeof(moy_k_fail_what), what);
}

void moy_kernel_arm(int role, const char *id) {
    moy_kstate_arm(&moy_k_kst, role, id);
}

void moy_kernel_arm_pid(uint32_t pid) {
    moy_kstate_arm_pid(&moy_k_kst, pid);
}

int moy_kernel_armed(const char **id, uint32_t *pid) {
    int role = moy_kstate_open_id(&moy_k_kst, id);
    *pid = moy_kstate_open_pid(&moy_k_kst, role);
    return role;
}

int moy_kernel_crash_limit(int n, int *count) {
    if (n >= 0 && n <= 32) {
        moy_k_kst.crash_limit = (uint8_t)n;
    }
    if (count != NULL) {
        *count = moy_k_kst.crashes;
    }
    return moy_k_kst.crash_limit;
}

void moy_kernel_test_restart(int test) {
    moy_k_kst.test = (uint8_t)test;
    printf("KERNEL test %d armed, restarting\n", test);
    fflush(stdout);
    esp_restart();
}

#if CONFIG_IDF_TARGET_ESP32P4
// The other core writes PSRAM back without a pause, which is what a restart
// meets when it cuts a drawing worker short
// (patches/p4_restart_after_the_cache_sync.patch).
static void test_sync_run(void *arg) {
    (void)arg;
    for (;;) {
        esp_cache_msync((void *)SOC_EXTRAM_LOW, 512 * 1024, ESP_CACHE_MSYNC_FLAG_DIR_C2M);
    }
}

void moy_kernel_test_sync(void) {
    printf("KERNEL test sync, restarting\n");
    fflush(stdout);
    esp_ipc_call(!xPortGetCoreID(), test_sync_run, NULL);
    vTaskDelay(pdMS_TO_TICKS(20));
    esp_rom_delay_us(esp_cpu_get_cycle_count() % 1000u);  // any moment of a sync
    esp_restart();
}
#endif

static void test_crash_now(bool abort_not_fault) {
    if (abort_not_fault) {
        abort();
    }
    *(volatile uint32_t *)0 = 0xDEADu;
}

static bool s_test_abort;

static void test_crash_timer(void *arg) {
    (void)arg;
    test_crash_now(s_test_abort);
}

void moy_kernel_test_crash(bool abort_not_fault, uint32_t after_us) {
    printf("KERNEL test crash (%s) in %u us\n", abort_not_fault ? "abort" : "fault",
        (unsigned)after_us);
    fflush(stdout);
    if (after_us == 0) {
        vTaskDelay(pdMS_TO_TICKS(50));
        test_crash_now(abort_not_fault);
        return;
    }
    // On the esp_timer task, which preempts whatever the caller goes on to
    // do: a crash in the middle of it (a card transfer, a flush).
    static esp_timer_handle_t timer;
    if (timer == NULL) {
        esp_timer_create_args_t args = {
            .callback = test_crash_timer,
            .name = "test_crash",
        };
        if (esp_timer_create(&args, &timer) != ESP_OK) {
            return;
        }
    }
    s_test_abort = abort_not_fault;
    esp_timer_stop(timer);
    esp_timer_start_once(timer, after_us);
}

// The port's weak one prints and restarts; this one records first.
void nlr_jump_fail(void *val) {
    printf("NLR jump failed, val=%p\n", val);
    moy_kernel_record_vm("nlr_jump_fail");
    esp_restart();
}

// ---------------------------------------------------------------------------
// The kernel's serial and its screens' scratch (moy_kernel_int.h)
// ---------------------------------------------------------------------------

size_t moy_k_wire(const char *s, size_t n) {
    #if MICROPY_HW_ESP_USB_SERIAL_JTAG
    usb_serial_jtag_tx_strn(s, n);
    #endif
    #if MICROPY_HW_ENABLE_UART_REPL
    uart_stdout_tx_strn(s, n);
    #endif
    return n;
}

void moy_k_out(const char *s) {
    moy_conline_console(s, strlen(s), moy_k_wire);
}

void moy_k_printf(const char *fmt, ...) {
    char b[200];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(b, sizeof(b), fmt, ap);
    va_end(ap);
    moy_k_out(b);
}

#ifdef MOY_KERNEL_PANEL
// What the kernel's screens draw with (moy_recovery.h): the outline faces'
// scratch, lent for the draw, and on a turned panel the band each pass
// draws into. One PSRAM block, made once before the VM's first area
// (moy_kernel_reserve) or by the floor, which runs before it: no draw
// allocates, and internal SRAM holds none of it. The screens never draw at
// once (first light before the VM, the floor in place of one, the plain web
// screen while none runs).
// 12 KB holds every printable byte at each screen's sizes on the widest
// panel (tests/test_moy_kernel.py draws them through it).
#define K_SCRATCH 12288
#if MOY_KERNEL_PANEL_ROT != 0 || MOY_KERNEL_PANEL_ROT_TURNED != 0
#define K_BAND_ROWS 8
#define K_BAND_W (MOY_KERNEL_PANEL_W > MOY_KERNEL_PANEL_H ? MOY_KERNEL_PANEL_W : MOY_KERNEL_PANEL_H)
#define K_BAND (K_BAND_W * K_BAND_ROWS * 2)
#else
#define K_BAND 0
#endif
static uint8_t *s_scr_mem;

void moy_k_scr_reserve(void) {
    if (s_scr_mem == NULL) {
        s_scr_mem = moy_kalloc(K_SCRATCH + K_BAND, MOY_LIFE_KEPT, MOY_KMEM_PSRAM);
    }
}

void moy_k_geom(moy_rgeom_t *g) {
    moy_rgeom_init(g, moy_kernel_screen_w(), moy_kernel_screen_h(),
                   moy_kernel_screen_rot(), MOY_KERNEL_PANEL_SWAP);
    #if !defined(MOY_INPUT_KBD_TDECK)
    if (moy_board()->touch.kind != MOY_BOARD_NONE) {
        g->touch = 1;                   // touch only: the web screen's handheld sizes
    }
    #endif
    moy_k_scr_reserve();
    if (s_scr_mem == NULL) {
        return;
    }
    g->scratch = s_scr_mem;
    g->scratch_n = K_SCRATCH;
    #if K_BAND
    if (g->rot != 0) {
        g->band = (uint16_t *)(s_scr_mem + K_SCRATCH);
        g->band_rows = K_BAND_ROWS;
    }
    #endif
}

// The ground the boot splash and the plain web screen draw on: the palette
// the console keeps for the stored theme (moy_kernel.splash), read once
// from NVS; Moy Day's while none is kept.
static uint16_t s_splash_pal[MOY_SPLASH_PAL];
static bool s_splash_read, s_splash_kept;

const uint16_t *moy_k_splash_pal(void) {
    if (!s_splash_read) {
        s_splash_read = true;
        nvs_handle_t h;
        size_t n = sizeof(s_splash_pal);
        if (moy_nvs_open(MOY_KERNEL_NVS, NVS_READONLY, &h) == ESP_OK) {
            s_splash_kept = nvs_get_blob(h, "splash", s_splash_pal, &n) == ESP_OK
                            && n == sizeof(s_splash_pal);
            nvs_close(h);
        }
    }
    return s_splash_kept ? s_splash_pal : NULL;
}
#endif

int moy_kernel_splash_pal(uint16_t *out) {
    #ifdef MOY_KERNEL_PANEL
    const uint16_t *p = moy_k_splash_pal();
    memcpy(out, p != NULL ? p : moy_splash_day, sizeof(s_splash_pal));
    return p != NULL;
    #else
    (void)out;
    return -1;
    #endif
}

bool moy_kernel_splash_keep(const uint16_t *pal) {
    #ifdef MOY_KERNEL_PANEL
    const uint16_t *p = moy_k_splash_pal();
    if (p != NULL && memcmp(p, pal, sizeof(s_splash_pal)) == 0) {
        return false;
    }
    nvs_handle_t h;
    bool ok = false;
    if (moy_nvs_open(MOY_KERNEL_NVS, NVS_READWRITE, &h) == ESP_OK) {
        ok = nvs_set_blob(h, "splash", pal, sizeof(s_splash_pal)) == ESP_OK
             && nvs_commit(h) == ESP_OK;
        nvs_close(h);
    }
    if (ok) {
        memcpy(s_splash_pal, pal, sizeof(s_splash_pal));
        s_splash_kept = true;
    }
    return ok;
    #else
    (void)pal;
    return false;
    #endif
}

// The console's settings the next boot reads before any VM (moy_boot.h),
// kept beside the splash, a byte each: read once, written only when they
// change. -2: not read yet; -1: none kept.
static int16_t s_vol = -2;          // the chime's level
static int16_t s_anim = -2;         // the boot animation, 0 off
static int16_t s_card = -2;         // the card slot, 0 turned off
static int16_t s_light = -2;        // the panel's light

static int kept_u8(const char *key, int16_t *v, int most) {
    if (*v == -2) {
        *v = -1;
        nvs_handle_t h;
        uint8_t b;
        if (moy_nvs_open(MOY_KERNEL_NVS, NVS_READONLY, &h) == ESP_OK) {
            if (nvs_get_u8(h, key, &b) == ESP_OK && b <= most) {
                *v = (int16_t)b;
            }
            nvs_close(h);
        }
    }
    return *v;
}

static bool keep_u8(const char *key, int16_t *v, int most, int b) {
    b = b < 0 ? 0 : (b > most ? most : b);
    if (kept_u8(key, v, most) == b) {
        return false;
    }
    nvs_handle_t h;
    bool ok = false;
    if (moy_nvs_open(MOY_KERNEL_NVS, NVS_READWRITE, &h) == ESP_OK) {
        ok = nvs_set_u8(h, key, (uint8_t)b) == ESP_OK && nvs_commit(h) == ESP_OK;
        nvs_close(h);
    }
    if (ok) {
        *v = (int16_t)b;
    }
    return ok;
}

int moy_kernel_volume_kept(void) {
    return kept_u8("vol", &s_vol, 7);
}

bool moy_kernel_volume_keep(int level) {
    return keep_u8("vol", &s_vol, 7, level);
}

int moy_kernel_light(void) {
    return moy_boot_light(kept_u8("light", &s_light, 255));
}

bool moy_kernel_light_keep(int level) {
    return keep_u8("light", &s_light, 255, level < MOY_LIGHT_LEAST ? MOY_LIGHT_LEAST : level);
}

bool moy_kernel_boot_anim_kept(void) {
    return kept_u8("anim", &s_anim, 1) != 0;
}

bool moy_kernel_boot_anim_keep(bool on) {
    return keep_u8("anim", &s_anim, 1, on ? 1 : 0);
}

bool moy_kernel_card_kept(void) {
    return kept_u8(MOY_KERNEL_NVS_CARD, &s_card, 1) != 0;
}

bool moy_kernel_card_keep(bool on) {
    return keep_u8(MOY_KERNEL_NVS_CARD, &s_card, 1, on ? 1 : 0);
}

static int16_t s_turn = -2;         // the kept turn, 1 turned
static int8_t s_turned = -1;        // this start's, -1 not asked yet

int moy_kernel_turn_kept(void) {
    if (!moy_board()->turns) {
        return -1;
    }
    return kept_u8("turn", &s_turn, 1) == 1;
}

bool moy_kernel_turn_keep(bool on) {
    return moy_board()->turns && keep_u8("turn", &s_turn, 1, on ? 1 : 0);
}

bool moy_kernel_turned(void) {
    if (s_turned < 0) {
        s_turned = moy_kernel_turn_kept() == 1;
    }
    return s_turned != 0;
}

static int16_t s_flip = -2;         // the kept way up, 1 the other
static int8_t s_flipped = -1;       // this start's, -1 not asked yet

int moy_kernel_flip_kept(void) {
    if (!moy_board()->flips) {
        return -1;
    }
    return kept_u8(MOY_KERNEL_NVS_FLIP, &s_flip, 1) == 1;
}

bool moy_kernel_flip_keep(bool on) {
    return moy_board()->flips && keep_u8(MOY_KERNEL_NVS_FLIP, &s_flip, 1, on ? 1 : 0);
}

bool moy_kernel_flipped(void) {
    if (s_flipped < 0) {
        s_flipped = moy_kernel_flip_kept() == 1;
    }
    return s_flipped != 0;
}

#ifdef MOY_KERNEL_PANEL
int moy_kernel_screen_w(void) {
    return moy_kernel_turned() ? MOY_KERNEL_PANEL_H : MOY_KERNEL_PANEL_W;
}

int moy_kernel_screen_h(void) {
    return moy_kernel_turned() ? MOY_KERNEL_PANEL_W : MOY_KERNEL_PANEL_H;
}

int moy_kernel_screen_rot(void) {
    return moy_kernel_turned() ? MOY_KERNEL_PANEL_ROT_TURNED : MOY_KERNEL_PANEL_ROT;
}
#endif

// ---------------------------------------------------------------------------
// The entry and the VM service: mp_task, copied (see the header)
// ---------------------------------------------------------------------------

bool moy_kernel_unconfirmed(void) {
    esp_ota_img_states_t st;
    return esp_ota_get_state_partition(esp_ota_get_running_partition(), &st) == ESP_OK
           && st == ESP_OTA_IMG_PENDING_VERIFY;
}

// This boot's decision. RECOVERY never returns: the floor runs here, on the VM
// task's stack.
static moy_boot_decision_t moy_kernel_decide(void) {
    moy_boot_decision_t d = moy_boot_decide(&moy_k_kst);
    if (d.action == MOY_BOOT_RECOVERY) {
        moy_kernel_recovery(d.reason);
    }
    s_mode = d.action;
    if (s_mode != MOY_BOOT_START) {
        printf("KERNEL start mode=%s\n", s_mode == MOY_BOOT_SAFE ? "safe" : "repl");
    }
    return d;
}

#if MICROPY_SSL_MBEDTLS
static time_t platform_mbedtls_time(time_t *timer) {
    struct timeval tv;
    gettimeofday(&tv, NULL);
    return tv.tv_sec + TIMEUTILS_SECONDS_1970_TO_2000;
}
#endif

// The glass's teardown (native/moy_glass, native/moy_kernel/moy_kernel.h's
// glass rows): before the sweep, nothing the kernel's present started still
// reads a buffer the VM is about to free; after it, the lifetimes the VM held
// are ended. Weak, so an image without the glass links.
__attribute__((weak)) void moy_glass_vm_stop(void) {
}

__attribute__((weak)) void moy_glass_vm_swept(void) {
}

// The theme fonts' teardown (native/moy_gfx/moy_text.h): the rows a theme
// switch loaded are heap_caps memory the next VM would load again. Weak, so
// an image without the text path links.
__attribute__((weak)) void moy_text_vm_stop(void) {
}

// The cart path's teardown (native/moy_play, native/moycore): a run the
// console never closed -- a Ctrl-C that reached the REPL mid-run, a
// SystemExit -- ends with the VM, or the next VM's first run is refused as
// already open. Weak, so an image without the Player links.
__attribute__((weak)) void moy_play_vm_stop(void) {
}

// The Player's own row (native/moy_play), made before the VM's first area:
// `alloc` is the kernel's PSRAM allocator. Weak, so an image without the
// Player links.
__attribute__((weak)) void moy_play_reserve(void *(*alloc)(size_t n)) {
    (void)alloc;
}

// The compiled cart's audio stream ring (native/moy_audio). Weak, so an image
// without the audio module links.
__attribute__((weak)) void moy_aud_reserve(void) {
}

// The runs' render-ahead streams at a soft reset, there too.
__attribute__((weak)) void moy_audio_snd_close_all(void) {
}

// The links' teardown (native/moy_net/moy_ota.h): the client's connections and
// an update still streaming are closed with the VM that opened them. Weak, so
// an image without moy_net links.
__attribute__((weak)) void moy_net_vm_stop(void) {
}

void moy_net_clock_load(void);
#pragma weak moy_net_clock_load

// The kernel's internal volume, where the image has it (native/moy_store).
// The kernel's PLAIN web-console screen (docs/history/kernel_survival_2026-10.md §13
// answer 8): while no VM runs and the web console serves, the address to open,
// drawn through the floor's raster into the panel's framebuffer 0. The themed
// screen is the console's while its VM runs. Answers whether it drew.
bool moy_kernel_plain_web(void) {
    #if defined(MOY_KERNEL_PANEL) && defined(MOY_NET_WIFI) && MOY_NET_WIFI
    moy_wc_state_t wc;
    moy_wc_state(&wc);
    if (wc.state != MOY_WC_SERVING) {
        return false;
    }
    uint16_t *fb = MOY_KERNEL_PANEL(fb)();
    if (fb == NULL) {
        return false;
    }
    moy_rgeom_t g;              // on the loop task's stack
    moy_rview_t v;
    char url[96];
    size_t n = moy_wc_url(url, sizeof(url), 0);
    url[n < sizeof(url) ? n : sizeof(url) - 1] = 0;
    moy_k_geom(&g);
    moy_web_screen_view(&v, url);
    moy_web_screen_render(fb, &g, &v, moy_k_splash_pal());
    return MOY_KERNEL_PANEL(present)() == 0;
    #else
    return false;
    #endif
}

// First light (moy_boot.h): before the first VM, the panel up, the logo in
// framebuffer 0 and the glass lit. A board with no panel has none.
static bool s_lit;
static uint32_t s_lit_ms;

bool moy_boot_lit(void) {
    return s_lit;
}

uint32_t moy_kernel_lit_ms(void) {
    return s_lit ? s_lit_ms : 0;
}

// When app_main began (moy_kernel.h), on the RTC's clock, which only a
// power-on (or the RTC's own watchdog) restarts: the ROM's, the bootloader's
// and the IDF's start before it; 0 after any other reset, whose RTC clock
// runs on from the power-on. The stamps' clock (esp_timer) starts inside the
// IDF's start, a few ms before app_main.
static uint32_t s_app_ms;

uint32_t moy_kernel_app_ms(void) {
    return s_app_ms;
}

// What the panel's light read as first light left it: the module's own unit
// (its driver's step or duty), as moy_kernel_light_now reads it.
static int s_lit_at = -1;

int moy_kernel_lit_at(void) {
    return s_lit_at;
}

int moy_kernel_light_now(void) {
    #ifdef MOY_KERNEL_PANEL
    return MOY_KERNEL_PANEL(light)();
    #else
    return -1;
    #endif
}

#ifdef MOY_KERNEL_PANEL
static void moy_k_lit_read(void) {
    esp_rom_delay_us(100);              // a PWM's duty is its next period's, 40 us
    s_lit_at = moy_kernel_light_now();
}
#endif

static void moy_kernel_first_light(void) {
    #ifdef MOY_KERNEL_PANEL
    int e = MOY_KERNEL_PANEL(init)();
    uint16_t *fb = e == 0 ? MOY_KERNEL_PANEL(fb)() : NULL;
    if (fb == NULL) {
        moy_k_printf("KERNEL first light: panel err=0x%x\r\n", e);
        return;
    }
    moy_rgeom_t g;
    moy_k_geom(&g);
    bool plain = moy_boot_plain(&moy_k_kst, s_mode);
    int light = plain ? MOY_LIGHT_DEFAULT : moy_kernel_light();
    #if MOY_KERNEL_BOOT_PLAY
    // A START boot plays the boot animation, which lights the glass itself.
    if (s_mode == MOY_BOOT_START && !plain && g.scratch != NULL && moy_kernel_boot_anim_kept()
        && !moy_game_returning()
        && moy_boot_play_begin(&g, moy_k_splash_pal(), moy_kernel_volume_kept(), light)) {
        s_lit = true;
        moy_k_lit_read();
        s_lit_ms = (uint32_t)(moy_now_us() / 1000);
        moy_k_printf("KERNEL first light at %u ms (boot play)\r\n", (unsigned)s_lit_ms);
        return;
    }
    #endif
    // A game's start, and the console's from one: the game's name and cover,
    // no animation, at the light the console had (moy_game_back.h).
    bool quiet = (moy_l2_is_game() || moy_game_returning()) && moy_game_screen(fb);
    int fails = quiet ? 0 : moy_boot_logo_render(fb, &g, moy_k_splash_pal());
    if (fails != 0) {
        moy_k_printf("KERNEL first light: draw fails=%d\r\n", fails);
    }
    e = MOY_KERNEL_PANEL(present)();
    if (e != 0) {
        moy_k_printf("KERNEL first light: present err=0x%x\r\n", e);
        return;
    }
    MOY_KERNEL_PANEL(backlight)(quiet && moy_game_back()->light ? moy_game_back()->light : light);
    s_lit = true;
    moy_k_lit_read();
    s_lit_ms = (uint32_t)(moy_now_us() / 1000);
    moy_k_printf("KERNEL first light at %u ms%s\r\n", (unsigned)s_lit_ms, quiet ? " (quiet)" : "");
    #endif
}

// The speaker's memory (native/moy_audio/moy_aud_out.c, MADE AT THE BOOT) on a
// boot whose animation does not make it (moy_boot_play.c, chime_ready).
void moy_aud_out_reserve(void);
#pragma weak moy_aud_out_reserve

static void moy_kernel_speaker(void) {
    #if MOY_KERNEL_BOOT_PLAY
    if (moy_boot_play_started()) {
        return;
    }
    #endif
    if (moy_aud_out_reserve != NULL) {
        moy_aud_out_reserve();
    }
}

// The compiled tier's small blocks for good, made before the VM's heap
// (native/moy_wasm/moy_wasm_thread.h, MADE AT THE BOOT).
void moy_wasm_ready(void);
#pragma weak moy_wasm_ready

#pragma weak moy_kvol_vm_mount
#pragma weak moy_lcd_card_gate
// moy_alloc's registry: the buffers the swept VM's views named.
#if __has_include("moy_alloc.h")
#include "moy_alloc.h"
#else
void moy_alloc_vm_swept(void);
#endif
#pragma weak moy_alloc_vm_swept

// kstop N (native/moy_kernel/moy_kernel.h): the VM service's soft reset,
// N times with the kernel's drivers alive, each one's heaps printed before the
// teardown and after it. Test-only: the dev channel's word, never a kid's.
static int s_kstop_n;
static int s_kstop_left;
static bool s_kstop_stop;           // `kstop N stop`: each cycle a real stop and start

// -- the VM stop (docs/history/kernel_cartpath_2026-10.md section 5) --------------------
//
// A stop is the soft reset's teardown and then more: after mp_deinit the root
// section is zeroed (no stale root marks the reused first area), the first
// heap area is freed, the stdin ring and the interrupt character are the
// kernel's, and this task -- not deleted, its watchdog subscription as it was
// -- drives the kernel's frame until the stop's run ends (moy_play_stopped_run).
// Then the first area is allocated again and the next VM starts where the
// soft reset's does, as a RETURN start: the console's tables the kernel holds
// (the back-stack, the return records, the radio's lease row) and the resume record are
// as the stopped VM left them.
static volatile int s_stop;
static int s_start = MOY_START_BOOT;

// The resume record (section 5.4): a fixed-size kernel struct in PSRAM, kept
// until the next reboot and never written to flash.
typedef struct {
    uint16_t n;
    char text[MOY_KERNEL_RESUME_MAX];
} resume_t;
static resume_t *s_resume;

void moy_kernel_stop(int why) {
    s_stop = why;
    moy_loop_end(MOY_LOOP_STOP);
}

int moy_kernel_stop_pending(void) {
    return s_stop;
}

int moy_kernel_start(void) {
    return s_start;
}

// The start's stamps (moy_kernel.h): internal RAM, a reboot's to clear.
static uint32_t s_stamps[MOY_STAMPS];

void moy_kernel_stamp(int part) {
    if (part < 0 || part >= MOY_STAMPS) {
        return;
    }
    uint32_t now = (uint32_t)(moy_now_us() / 1000);
    if (part == MOY_STAMP_EXIT) {
        memset(s_stamps, 0, sizeof(s_stamps));
    } else if (part == MOY_STAMP_FRAME && s_stamps[MOY_STAMP_FRAME] != 0u) {
        return;
    }
    s_stamps[part] = now ? now : 1u;
}

const uint32_t *moy_kernel_stamps(void) {
    return s_stamps;
}

// The console's start from a game's is a RETURN start: its launcher lands
// where the launch file's resume record names (moy_game_back.h).
static void moy_k_game_return(void) {
    if (moy_game_returning()) {
        const char *text = moy_game_resume();
        moy_kernel_resume_set(text, strlen(text));
        s_start = MOY_START_RETURN;
    }
}

static void *kernel_psram(size_t n) {
    return moy_kalloc(n, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
}

// The small-block pool (moy_kernel.h).
static uint8_t *s_kpool;
static size_t s_kpool_bytes;
static multi_heap_handle_t s_kpool_heap;
#ifdef MOY_HAS_PSRAM
static portMUX_TYPE s_kpool_mux = portMUX_INITIALIZER_UNLOCKED;
#endif
static uint32_t s_kpool_misses;

void *moy_kpool_alloc(size_t n) {
    if (s_kpool_heap == NULL) {
        return NULL;
    }
    void *p = multi_heap_malloc(s_kpool_heap, n ? n : 1u);
    if (p == NULL) {
        s_kpool_misses++;
        return NULL;
    }
    memset(p, 0, n);
    return p;
}

bool moy_kpool_free(void *p) {
    if (s_kpool == NULL || (uint8_t *)p < s_kpool || (uint8_t *)p >= s_kpool + s_kpool_bytes) {
        return false;
    }
    multi_heap_free(s_kpool_heap, p);
    return true;
}

size_t moy_kpool_size(const void *p) {
    if (s_kpool == NULL || (const uint8_t *)p < s_kpool
        || (const uint8_t *)p >= s_kpool + s_kpool_bytes) {
        return 0u;
    }
    return multi_heap_get_allocated_size(s_kpool_heap, (void *)p);
}

bool moy_kpool_stats(size_t *size, size_t *high, uint32_t *misses) {
    *size = s_kpool_bytes;
    *high = 0;
    *misses = s_kpool_misses;
    if (s_kpool_heap == NULL) {
        return false;
    }
    multi_heap_info_t i;
    multi_heap_get_info(s_kpool_heap, &i);
    *high = s_kpool_bytes - i.minimum_free_bytes;
    return true;
}

size_t moy_kpool_used(void) {
    return s_kpool_heap == NULL ? 0 : s_kpool_bytes - multi_heap_free_size(s_kpool_heap);
}

static size_t s_kpool_ring, s_kpool_before;

void moy_kpool_ring(size_t before, size_t n) {
    s_kpool_before = before;
    s_kpool_ring = n;
}

size_t moy_kpool_high_less_ring(size_t high) {
    size_t less = high - s_kpool_ring;
    return less > s_kpool_before ? less : s_kpool_before;
}

#include <time.h>

// The services' pool (native/moycore/moycore_svc.h, THE POOL); an image
// without the Lua tier's services has none.
void moycore_svc_reserve(void);
#pragma weak moycore_svc_reserve

// The station's lasting blocks (native/moy_net/moy_net.h), the radio off.
int moy_wifi_reserve(void);
#pragma weak moy_wifi_reserve

// The Bluetooth host's task, parked (native/moy_input/moy_ble.h).
void moy_ble_reserve(void);
#pragma weak moy_ble_reserve

// The S3s' DMA pair for fills and copies of a canvas (native/moy_gfx/moy_gfx_dma.h).
void moy_gfx_dma_reserve(size_t npix);
#pragma weak moy_gfx_dma_reserve

#pragma weak moy_guard_ready

static void moy_kernel_reserve(void) {
    // newlib's struct tm for this task, which its gmtime makes at the first
    // call and keeps while the task lives: Lua's os.date calls it on this
    // task mid-session, in the middle of the free run a session's work left.
    time_t epoch = 0;
    (void)gmtime(&epoch);
    if (s_resume == NULL) {
        s_resume = kernel_psram(sizeof(resume_t));
    }
    #ifdef MOY_HAS_PSRAM
    if (s_kpool == NULL) {
        #ifdef MOY_KPOOL_REGION
        s_kpool_bytes = MOY_KPOOL_REGION;
        #else
        size_t share = heap_caps_get_total_size(MALLOC_CAP_SPIRAM) / MOY_KPOOL_SHARE;
        s_kpool_bytes = share > MOY_KPOOL_BYTES ? share & ~(size_t)4095u : MOY_KPOOL_BYTES;
        #endif
        #ifdef MOY_NETPOOL
        moy_netpool_reserve();
        #endif
        s_kpool = moy_kalloc(s_kpool_bytes, MOY_LIFE_BOARD, MOY_KMEM_PSRAM);
        s_kpool_heap = s_kpool != NULL ? multi_heap_register(s_kpool, s_kpool_bytes) : NULL;
        if (s_kpool_heap != NULL) {
            multi_heap_set_lock(s_kpool_heap, &s_kpool_mux);
        }
    }
    moy_kmem_reserve();
    #endif
    moy_play_reserve(kernel_psram);
    if (moycore_svc_reserve != NULL) {
        moycore_svc_reserve();
    }
    moy_aud_reserve();
    if (moy_guard_ready != NULL) {
        (void)moy_guard_ready();
    }
    (void)moy_behind_ready();
    if (moy_wifi_reserve != NULL) {
        (void)moy_wifi_reserve();
    }
    if (moy_ble_reserve != NULL) {
        moy_ble_reserve();
    }
    #ifdef MOY_KERNEL_PANEL
    if (moy_gfx_dma_reserve != NULL) {
        moy_gfx_dma_reserve((size_t)MOY_KERNEL_PANEL_W * MOY_KERNEL_PANEL_H);
    }
    moy_k_scr_reserve();
    #endif
}

void moy_kernel_resume_set(const char *text, size_t n) {
    if (s_resume == NULL) {
        return;
    }
    if (n > MOY_KERNEL_RESUME_MAX) {
        n = MOY_KERNEL_RESUME_MAX;
    }
    memcpy(s_resume->text, text, n);
    s_resume->n = (uint16_t)n;
}

size_t moy_kernel_resume(const char **text) {
    if (s_resume == NULL || s_resume->n == 0) {
        *text = NULL;
        return 0;
    }
    *text = s_resume->text;
    return s_resume->n;
}

// A line out through the kernel's serial path, with no VM's stream.
void moy_kernel_say(const char *line) {
    moy_k_out(line);
    moy_k_out("\r\n");
}

// kstop's mark: a route and a lease on the kernel's tables before the stop,
// read back after it (section 5.6's row).
static void moy_kernel_kstop_mark(void) {
    const moy_spine_kernel_t *k = moy_spine_kernel != NULL ? moy_spine_kernel(NULL) : NULL;
    if (k == NULL) {
        return;
    }
    uint32_t mask;
    moy_returns_run(k->returns, "kstop", 5);
    moy_lease_wifi_hold(MOY_LEASE_SHELL, "kstop", 5, &mask);
}

// What the mark reads after the stop, cleared: "route=kstop lease=kstop" when
// both survived it, then the app ABI's live grants ("grants=N", "-" where the
// image has none), which a return start's re-registration keeps flat.
static void moy_kernel_kstop_readback(char *out, size_t n) {
    const moy_spine_kernel_t *k = moy_spine_kernel != NULL ? moy_spine_kernel(NULL) : NULL;
    if (k == NULL) {
        snprintf(out, n, "route=- lease=-");
        return;
    }
    const moy_kind_t *c = moy_returns_caller(k->returns);
    bool route = c != NULL && moy_kind_is(c, "kstop", 5);
    bool lease = (moy_lease_wifi_mask() & moy_lease_wifi_bit("kstop", 5)) != 0;
    if (moy_app_kernel_grants != NULL) {
        snprintf(out, n, "route=%s lease=%s grants=%u", route ? "kstop" : "lost",
                 lease ? "kstop" : "lost", (unsigned)moy_app_kernel_grants());
    } else {
        snprintf(out, n, "route=%s lease=%s grants=-", route ? "kstop" : "lost",
                 lease ? "kstop" : "lost");
    }
    uint32_t mask;
    moy_returns_run(k->returns, NULL, 0);
    moy_lease_wifi_release(MOY_LEASE_SHELL, "kstop", 5, &mask);
}

void moy_kernel_kstop(int n) {
    s_kstop_n = n > 0 ? n : 0;
    s_kstop_left = s_kstop_n > 0 ? s_kstop_n - 1 : 0;
    s_kstop_stop = false;
}

void moy_kernel_kstop_stop(int n) {
    moy_kernel_kstop(n);
    if (s_kstop_n > 0) {
        s_kstop_stop = true;
        moy_kernel_kstop_mark();
        s_stop = MOY_STOP_KSTOP;
    }
}

bool moy_kernel_kstop_next(void) {
    if (s_kstop_left <= 0) {
        return false;
    }
    s_kstop_left--;
    if (s_kstop_stop) {
        moy_kernel_kstop_mark();
        s_stop = MOY_STOP_KSTOP;
    }
    return true;
}

static void moy_kernel_heaps_line(const char *tag, int i, int n, const char *when,
                                  const char *extra);

void moy_kernel_heaps(const char *tag, const char *when, const char *extra) {
    moy_kernel_heaps_line(tag, 1, 1, when, extra);
}

static void moy_kernel_kstop_line(const char *when) {
    if (s_kstop_n <= 0) {
        return;
    }
    moy_kernel_heaps_line("KSTOP", s_kstop_n - s_kstop_left, s_kstop_n, when, "");
}

// The heaps, one line: `tag i/n when psram=FREE/LARGEST int=... dma=...` and
// `extra` after them.
#include "moy_kmem.h"
#include "moy_mem.h"

// THE HEAP WALK (`heapwalk`, a dev word): PSRAM's every used block of at
// least WALK_USED bytes (every used block at all, `all`) and every free one of
// at least WALK_FREE, by address, so what splits the free run is named by
// where it sits; `heapwalk int` walks internal SRAM instead, every used block
// of at least WALK_INT_USED bytes with its first word (what a block holds is
// often told by it) and every free one of at least WALK_INT_FREE. A used
// block moy_kalloc made names the code that asked (moy_kmem_site_of; 0 for
// one it did not make or does not keep). Gathered
// under the heap's lock into a table in PSRAM, printed after it; past
// WALK_MAX rows the rest are counted as small. `heapwalk all` lists every
// block, used and free, up to WALK_ALL_MAX, in a table made for it alone.
//
// THE TRACE, in a debug image only (native/moy_kernel/sdkconfig.heaptrace,
// built with MOYBYTE_SDKCONFIG_EXTRA naming it): `heapwalk trace` records
// every block made from then on while it is held (ESP-IDF's heap tracing,
// HEAP_TRACE_LEAKS), and a walk prints each used block's record after it,
// `HEAPWALK tag by ADDR CALLER...`, the return addresses of the calls that
// made it (xtensa-esp32s3-elf-addr2line -pfiaC -e micropython.elf); `heapwalk
// made` prints every record held, a small block's too, which no walk lists.
#define WALK_MAX 192
#define WALK_ALL_MAX 1536
#define WALK_USED 2048u
#define WALK_FREE (128u * 1024u)
#define WALK_INT_USED 512u
#define WALK_INT_FREE 4096u
typedef struct {
    uint32_t n, max, skipped_used, skipped_bytes, used_min, free_min;
    struct { uintptr_t at; uint32_t size, w0; bool used; } b[];
} walk_t;
#define WALK_BYTES(rows) (sizeof(walk_t) + (rows) * sizeof(((walk_t *)0)->b[0]))
static walk_t *s_walk;
static bool s_walk_on;
static uint32_t s_walk_used = WALK_USED;

static bool walk_block(walker_heap_into_t heap, walker_block_info_t blk, void *user) {
    (void)heap;
    walk_t *w = user;
    if ((blk.used && blk.size < w->used_min) || (!blk.used && blk.size < w->free_min)
        || w->n >= w->max) {
        if (blk.used) {
            w->skipped_used++;
            w->skipped_bytes += (uint32_t)blk.size;
        }
        return true;
    }
    w->b[w->n].at = (uintptr_t)blk.ptr;
    w->b[w->n].size = (uint32_t)blk.size;
    w->b[w->n].used = blk.used;
    w->b[w->n].w0 = (blk.used && blk.size >= 4u) ? *(const uint32_t *)blk.ptr : 0u;
    w->n++;
    return true;
}

#if CONFIG_HEAP_TRACING_STANDALONE
#include "esp_heap_trace.h"
#define TRACE_MAX 2048
static heap_trace_record_t *s_trace;

static bool trace_start(void) {
    if (s_trace == NULL) {
        s_trace = moy_kalloc(TRACE_MAX * sizeof(heap_trace_record_t), MOY_LIFE_KEPT,
                             MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
        if (s_trace == NULL || heap_trace_init_standalone(s_trace, TRACE_MAX) != ESP_OK) {
            return false;
        }
    }
    return heap_trace_start(HEAP_TRACE_LEAKS) == ESP_OK;
}

static void trace_line(const char *tag, const heap_trace_record_t *r) {
    printf("HEAPWALK %s by 0x%08x %u", tag, (unsigned)(uintptr_t)r->address, (unsigned)r->size);
    for (int d = 0; d < CONFIG_HEAP_TRACING_STACK_DEPTH; d++) {
        printf(" 0x%08x", (unsigned)(uintptr_t)r->alloced_by[d]);
    }
    printf("\n");
}

// The record of the block at [at, at + size), as trace_print's lines.
static void trace_one(const char *tag, uintptr_t at, uint32_t size) {
    heap_trace_record_t r;
    size_t n = heap_trace_get_count();
    for (size_t i = 0; i < n; i++) {
        if (heap_trace_get(i, &r) != ESP_OK || r.address == NULL
            || (uintptr_t)r.address < at || (uintptr_t)r.address >= at + size) {
            continue;
        }
        trace_line(tag, &r);
        return;
    }
}

// Each record of a block the walk holds, after the walk's lines.
static void trace_print(const char *tag, const walk_t *w) {
    heap_trace_record_t r;
    size_t n = heap_trace_get_count();
    for (size_t i = 0; i < n; i++) {
        if (heap_trace_get(i, &r) != ESP_OK || r.address == NULL) {
            continue;
        }
        uintptr_t at = (uintptr_t)r.address;
        for (uint32_t k = 0; k < w->n; k++) {
            if (w->b[k].used && at >= w->b[k].at && at < w->b[k].at + w->b[k].size) {
                trace_line(tag, &r);
                break;
            }
        }
    }
}
#endif

static void walk_print(const char *tag, walk_t *w, bool internal) {
    heap_caps_walk(internal ? MALLOC_CAP_INTERNAL : MALLOC_CAP_SPIRAM, walk_block, w);
    for (uint32_t k = 0; k < w->n; k++) {
        printf("HEAPWALK %s %s 0x%08x %u 0x%08x 0x%08x\n", tag, w->b[k].used ? "used" : "free",
               (unsigned)w->b[k].at, (unsigned)w->b[k].size, (unsigned)w->b[k].w0,
               (unsigned)(w->b[k].used ? moy_kmem_site_of((const void *)w->b[k].at) : 0u));
    }
    #if CONFIG_HEAP_TRACING_STANDALONE
    trace_print(tag, w);
    #endif
    printf("HEAPWALK %s small used=%u bytes=%u\n", tag, (unsigned)w->skipped_used,
           (unsigned)w->skipped_bytes);
    fflush(stdout);
}

static void heapwalk(const char *tag, bool internal) {
    if (s_walk == NULL) {
        s_walk = moy_kalloc(WALK_BYTES(WALK_MAX), MOY_LIFE_KEPT, MOY_KMEM_PSRAM);
        if (s_walk == NULL) {
            printf("HEAPWALK %s: no memory\n", tag);
            return;
        }
    }
    memset(s_walk, 0, sizeof(walk_t));
    s_walk->max = WALK_MAX;
    s_walk->used_min = internal ? WALK_INT_USED : s_walk_used;
    s_walk->free_min = internal ? WALK_INT_FREE : WALK_FREE;
    walk_print(tag, s_walk, internal);
}

void moy_kernel_heapwalk_all(const char *tag) {
    uint32_t rows = WALK_ALL_MAX;
    walk_t *w = NULL;
    for (; rows >= WALK_MAX && w == NULL; rows /= 2u) {
        w = moy_kalloc(WALK_BYTES(rows), MOY_LIFE_BRIEF, MOY_KMEM_PSRAM);
        if (w != NULL) {
            memset(w, 0, sizeof(walk_t));
            w->max = rows;
        }
    }
    if (w == NULL) {
        printf("HEAPWALK %s: no memory\n", tag);
        return;
    }
    walk_print(tag, w, false);
    moy_kfree(w);
}

void moy_kernel_heapwalk(const char *tag) {
    heapwalk(tag, false);
}

void moy_kernel_heapwalk_int(const char *tag) {
    heapwalk(tag, true);
}

// THE GAPS (#389): what parts PSRAM's free space. Each free block of
// GAPS_FREE or more (one that can hold a page), and between two of them the
// used blocks that part them: their count, their bytes and the GAPS_TOP
// largest, each with its first word, the site that booked it (0: a block
// the ledger did not book) and its owner: `cache`, the kind of the ledger's
// row that holds it, `row` (a run's or a service's own) or `-` (none).
// `HEAPWALK tag gap free ADDR SIZE`, then `HEAPWALK tag gap used N BYTES` and
// `HEAPWALK tag gap by ADDR SIZE W0 SITE OWNER` lines.
#define GAPS_MAX 96
#define GAPS_TOP 6
#define GAPS_FREE (64u * 1024u)
typedef struct {
    uintptr_t at;
    uint32_t size, n, bytes;
    struct { uintptr_t at; uint32_t size, w0; } top[GAPS_TOP];
} gap_t;
typedef struct {
    uint32_t n;
    gap_t g[GAPS_MAX];          // even: a run of used blocks; odd: a free block
} gaps_t;

static bool gap_block(walker_heap_into_t heap, walker_block_info_t blk, void *user) {
    (void)heap;
    gaps_t *w = user;
    if (w->n >= GAPS_MAX - 1u) {
        return true;
    }
    if (!blk.used && blk.size >= GAPS_FREE) {
        w->n++;                                 // the used run before it ends
        w->g[w->n].at = (uintptr_t)blk.ptr;
        w->g[w->n].size = (uint32_t)blk.size;
        w->n++;                                 // a new used run after it
        memset(&w->g[w->n], 0, sizeof(gap_t));
        return true;
    }
    if (!blk.used) {
        return true;
    }
    gap_t *r = &w->g[w->n];
    r->n++;
    r->bytes += (uint32_t)blk.size;
    int k = GAPS_TOP - 1;
    if (blk.size <= r->top[k].size) {
        return true;
    }
    while (k > 0 && blk.size > r->top[k - 1].size) {
        r->top[k] = r->top[k - 1];
        k--;
    }
    r->top[k].at = (uintptr_t)blk.ptr;
    r->top[k].size = (uint32_t)blk.size;
    r->top[k].w0 = blk.size >= 4u ? *(const uint32_t *)blk.ptr : 0u;
    return true;
}

static const char *gap_owner(const void *p) {
    if (moy_mem_cached(p)) {
        return "cache";
    }
    uint32_t row = moy_mem_row_of(p);
    if (row == 0u) {
        return "-";
    }
    for (uint8_t k = 0; k < MOY_MEM_KINDS; k++) {
        if (moy_mem_kind_row(k) == row) {
            return moy_mem_kind_name(k);
        }
    }
    return "row";
}

void moy_kernel_heapwalk_gaps(const char *tag) {
    gaps_t *w = moy_kalloc(sizeof(gaps_t), MOY_LIFE_BRIEF, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
    if (w == NULL) {
        printf("HEAPWALK %s: no memory\n", tag);
        return;
    }
    heap_caps_walk(MALLOC_CAP_SPIRAM, gap_block, w);
    for (uint32_t i = 0; i <= w->n && i < GAPS_MAX; i++) {
        const gap_t *g = &w->g[i];
        if (i & 1u) {
            printf("HEAPWALK %s gap free 0x%08x %u\n", tag, (unsigned)g->at, (unsigned)g->size);
            continue;
        }
        printf("HEAPWALK %s gap used %u %u\n", tag, (unsigned)g->n, (unsigned)g->bytes);
        for (int k = 0; k < GAPS_TOP && g->top[k].size != 0u; k++) {
            const void *at = (const void *)g->top[k].at;
            printf("HEAPWALK %s gap by 0x%08x %u 0x%08x 0x%08x %s\n", tag,
                   (unsigned)g->top[k].at, (unsigned)g->top[k].size, (unsigned)g->top[k].w0,
                   (unsigned)moy_kmem_site_of(at), gap_owner(at));
            #if CONFIG_HEAP_TRACING_STANDALONE
            trace_one(tag, g->top[k].at, g->top[k].size);
            #endif
        }
    }
    fflush(stdout);
    moy_kfree(w);
}

int moy_kernel_heapwalk_made(const char *tag) {
    #if CONFIG_HEAP_TRACING_STANDALONE
    int n = (int)heap_trace_get_count();
    for (int i = 0; i < n; i++) {
        heap_trace_record_t r;
        if (heap_trace_get((size_t)i, &r) == ESP_OK && r.address != NULL) {
            trace_line(tag, &r);
        }
    }
    fflush(stdout);
    return n;
    #else
    (void)tag;
    return -1;
    #endif
}

int moy_kernel_heapwalk_trace(void) {
    #if CONFIG_HEAP_TRACING_STANDALONE
    return trace_start() ? 1 : 0;
    #else
    return -1;
    #endif
}

void moy_kernel_heapwalk_at_stop(bool on, bool all) {
    s_walk_on = on;
    s_walk_used = all ? 1u : WALK_USED;
}

static void moy_kernel_heaps_line(const char *tag, int i, int n, const char *when,
                                  const char *extra) {
    if (s_walk_on && (strcmp(when, "down") == 0 || strcmp(when, "ended") == 0)) {
        moy_kernel_heapwalk(tag);
    }
    // The kernel's own serial path, as `say`'s: a printf straight after the
    // VM's teardown was lost on the Guition S3's USB serial now and then,
    // and this line is the stop's reading.
    moy_k_printf("%s %d/%d %s psram=%u/%u int=%u/%u/%u dma=%u/%u/%u%s%s\r\n",
           tag, i, n, when,
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
           (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM),
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
           (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL),
           (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL),
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL),
           (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL),
           (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL),
           *extra ? " " : "", extra);
    fflush(stdout);
}

// A kernel module that caches a VM object in a root pointer forgets it at
// every VM start; one an image does not take resolves to no call.
#if __has_include("moy_input.h")
#include "moy_input.h"
#else
void moy_input_vm_fresh(void);
#endif
#pragma weak moy_input_vm_fresh

static void moy_kernel_vm_fresh(void) {
    if (moy_input_vm_fresh != NULL) {
        moy_input_vm_fresh();
    }
}

// The soft reset's pin sweep: the ISR of every pin a Python handler holds, and
// no other. The port's machine_pins_deinit removes every pin's, the kernel's
// included.
static void moy_kernel_pins_deinit(void) {
    for (int i = 0; i < GPIO_PIN_COUNT; i++) {
        if (MP_STATE_PORT(machine_pin_irq_handler)[i] != MP_OBJ_NULL && GPIO_IS_VALID_GPIO(i)) {
            gpio_isr_handler_remove(i);
        }
    }
}

// The VM is gone (after mp_deinit). A soft reset starts the next one as a
// BOOT start. A stop (s_stop) is the rest of section 5.2's step 4 and the
// window: the root section zeroed, the first area freed, the kernel's frame
// with no VM for the stop's run, then the first area again and a RETURN
// start. Never returns without a first area: one that will not come back is
// the recovery floor's, as at power-on.
// The audio sessions the VM opened (moy_aud.h's moy_aud_close_vm): weak, for
// an image without moy_audio. The media service is the system's and plays on
// (moy_media.h, A RUN, ON DEMAND). The VM's
// leases (moy_lease.h's THE VM'S END) are the kernel's own table.
#if __has_include("moy_aud.h")
#include "moy_aud.h"
#else
int moy_aud_close_vm(void);
#endif
#pragma weak moy_aud_close_vm

static void moy_kernel_vm_down(void **heap) {
    // Whatever the VM opened in the mixer ends with it, before any walk of
    // what the stop gives back.
    if (moy_aud_close_vm != NULL) {
        moy_aud_close_vm();
    }
    // The drivers its processes held (the microphone, the LoRa radio, the BLE
    // central) closed and their leases gone, so the next VM can take them.
    moy_lease_vm_stop();
    int why = s_stop;
    if (why == MOY_STOP_NONE) {
        s_start = MOY_START_BOOT;
        return;
    }
    // The services on tasks of their own run on through the stop: the
    // kernel's frame serves their hops, and what needs Python waits for the
    // next VM (moy_vmq.h, WITH NO VM).
    moy_vmq_vm(false);
    size_t lo = offsetof(mp_state_ctx_t, thread.dict_locals);
    size_t hi = offsetof(mp_state_ctx_t, vm.qstr_last_chunk);
    memset((uint8_t *)&mp_state_ctx + lo, 0, hi - lo);
    MP_PLAT_FREE_HEAP(*heap);
    *heap = NULL;
    #if MICROPY_KBD_EXCEPTION
    mp_hal_set_interrupt_char(-1);
    #endif
    moy_loop_board_down();
    // The GIL as a VM's task holds it: what the kernel's frame calls releases
    // and retakes it around its waits (the flush's drain, a cart session's
    // calls) as it does with a VM.
    MP_THREAD_GIL_ENTER();
    if (why == MOY_STOP_KSTOP) {
        char rb[48];
        moy_kernel_kstop_readback(rb, sizeof(rb));
        // A few of the kernel's frames with no VM: the input stage, the dev
        // channel and the tail run; the console's upcalls are refused.
        for (int i = 0; i < 8; i++) {
            moy_loop_step();
        }
        moy_kernel_heaps_line("KSTOP", s_kstop_n - s_kstop_left, s_kstop_n, "down", rb);
    } else if (moy_play_stopped_run != NULL) {
        moy_play_stopped_run();
    }
    MP_THREAD_GIL_EXIT();
    s_stop = MOY_STOP_NONE;
    moy_vmq_vm(true);
    *heap = MP_PLAT_ALLOC_HEAP(MICROPY_GC_INITIAL_HEAP_SIZE);
    if (*heap == NULL) {
        printf("mp_task_heap allocation failed!\n");
        moy_kernel_recovery(MOY_WHY_HEAP);
    }
    s_start = MOY_START_RETURN;
}

// THE SHORTFALL's way to the VM's task (moy_mem.h): a compiled run's thread
// through its session's own handshake (the VM's task is blocked in that
// session's call and serves it there); while the VM's task is blocked in
// another session's call, once that call returns (moy_wasm_vm_wait, bounded
// by the runaway watch: a game's frame delays a service's memory, never
// refuses it); and from there, as from any other task, through moy_vmq's
// hop, which the VM's task serves at the scheduler's poll, before its next
// frame, and the kernel's frame while no VM runs.
int moy_wasm_on_vm(void (*fn)(void *arg), void *arg);
bool moy_wasm_vm_wait(void);
#pragma weak moy_wasm_on_vm
#pragma weak moy_wasm_vm_wait

static bool mem_post(void (*fn)(void *arg), void *arg) {
    int r = moy_wasm_on_vm != NULL ? moy_wasm_on_vm(fn, arg) : -1;
    if (r == -2 && moy_wasm_vm_wait != NULL && moy_wasm_vm_wait()) {
        r = -1;
    }
    if (r != -1) {
        return r == 0;
    }
    return moy_vmq_hop(0u, fn, arg, NULL) == MOY_VMQ_OK;
}

// What stands around first light, out of the task copied from mp_task: a
// console's start watched to its first frame, and an armed `moy_kernel.test`.
static void moy_start_watched(int test) {
    #ifdef MOY_KERNEL_PANEL
    if (s_mode != MOY_BOOT_REPL) {
        moy_kernel_watch_start();
    }
    #endif
    if (test == MOY_TEST_WAKE) {
        xTaskNotifyGive(xTaskGetCurrentTaskHandle());   // as a host's byte on the console does
    }
}

static void moy_start_provoked(int test) {
    if (test == MOY_TEST_TURN && moy_lcd_card_gate != NULL) {
        moy_lcd_card_gate(1);                           // as a card that takes its time does
        vTaskDelay(pdMS_TO_TICKS(3000));
        moy_lcd_card_gate(0);
    }
    while (test == MOY_TEST_HANG) {
        vTaskDelay(1000);                               // to the start's watchdog
    }
}

static void moy_vm_task(void *pvParameter) {
    volatile uint32_t sp = (uint32_t)esp_cpu_get_sp();
    // MOY: this task is the one that drops the ledger's caches (moy_mem.h),
    // and the one a shortfall on another task is posted to.
    moy_mem_vm();
    moy_mem_poster(mem_post);
    #if MICROPY_PY_THREAD
    mp_thread_init(pxTaskGetStackStart(NULL), MICROPY_TASK_STACK_SIZE / sizeof(uintptr_t));
    #endif
    #if MICROPY_HW_ESP_USB_SERIAL_JTAG
    usb_serial_jtag_init();
    #endif
    #if MICROPY_HW_ENABLE_USBDEV
    usb_phy_init();
    #endif
    #if MICROPY_HW_ENABLE_UART_REPL
    uart_stdout_init();
    #endif
    machine_init();

    #if MICROPY_SSL_MBEDTLS
    mbedtls_platform_set_time(platform_mbedtls_time);
    #endif

    esp_err_t err = esp_event_loop_create_default();
    if (err != ESP_OK) {
        ESP_LOGE("esp_init", "can't create event loop: 0x%x\n", err);
    }

    // MOY: the core dump's size, before the boot animation takes core 0.
    moy_kernel_dump_read();
    // MOY: and the certificates' floor (moy_net.h), which a handshake on a
    // task that may not read it asks for later.
    if (moy_net_clock_load != NULL) {
        moy_net_clock_load();
    }

    // MOY: the boot decision; the floor in place of a start.
    moy_boot_decision_t d = moy_kernel_decide();

    // MOY: what the kernel keeps for a run is made before the VM's first area,
    // below every area a VM will hold: a table made at a launch, with the VM's
    // areas in place, would sit inside the free run the VM's stop leaves and
    // split it (docs/history/kernel_cartpath_2026-10.md section 5.2).
    moy_kernel_reserve();
    moy_k_game_return();

    // MOY: a missing first area lands on the floor instead of restarting.
    void *mp_task_heap = d.test == MOY_TEST_HEAP ? NULL
                         : MP_PLAT_ALLOC_HEAP(MICROPY_GC_INITIAL_HEAP_SIZE);
    if (mp_task_heap == NULL) {
        printf("mp_task_heap allocation failed!\n");
        moy_kernel_recovery(MOY_WHY_HEAP);
    }
    moy_start_watched(d.test);
    // MOY: the glass lit with the logo before any VM.
    moy_kernel_first_light();
    moy_start_provoked(d.test);
    // MOY: the speaker's memory, before the first VM's.
    moy_kernel_speaker();
    // MOY: and the compiled tier's.
    if (moy_wasm_ready != NULL) {
        moy_wasm_ready();
    }

soft_reset:
    // MOY: the stack check counts this task's own stack under `sp`, what the
    // frames above it took left out, so a recursion at its limit leaves the
    // whole reserve (MICROPY_STACK_CHECK_MARGIN, tools/patch_stack_margin.py).
    mp_cstack_init_with_top((void *)sp, (size_t)((uintptr_t)sp - (uintptr_t)pxTaskGetStackStart(NULL)));
    gc_init(mp_task_heap, mp_task_heap + MICROPY_GC_INITIAL_HEAP_SIZE);
    mp_init();
    moy_kernel_stamp(MOY_STAMP_VM);
    // MOY: the kernel modules' cached VM objects were the last heap's.
    moy_kernel_vm_fresh();
    // MOY: the frame's stages are the board's, and upcalls may register.
    moy_loop_board_vm_start();
    mp_obj_list_append(mp_sys_path, MP_OBJ_NEW_QSTR(MP_QSTR__slash_lib));
    readline_init0();

    // initialise peripherals
    machine_pins_init();
    #if MICROPY_PY_MACHINE_I2S
    machine_i2s_init0();
    #endif

    // run boot-up scripts. MOY: the internal flash volume is the kernel's
    // (native/moy_store/moy_kvfs.c), mounted at "/" here; the port's _boot.py,
    // which would mount a VfsLfs2 of its own over it, runs only where it is not.
    if (moy_kvol_vm_mount == NULL || !moy_kvol_vm_mount()) {
        pyexec_frozen_module("_boot.py", false);
    }
    int ret = pyexec_file_if_exists("boot.py");

    #if MICROPY_HW_ENABLE_USBDEV
    mp_usbd_init();
    #endif

    if (ret & PYEXEC_FORCED_EXIT) {
        goto soft_reset_exit;
    }
    // MOY: main.py is the console, which proves itself with boot_ok(); a
    // console boot that ends without it restarts into the floor. A REPL start
    // skips it.
    if (pyexec_mode_kind == PYEXEC_MODE_FRIENDLY_REPL && s_mode != MOY_BOOT_REPL) {
        s_proven = false;
        if (ret != 0 && d.test != MOY_TEST_VM_START) {
            int ret = pyexec_file_if_exists("main.py");
            // MOY: the console's boot registered its upcalls and returned;
            // the kernel's loop is this task's outermost frame from here, and
            // a SystemExit reaching an upcall is the soft reset main.py's own
            // would have been.
            if (!(ret & PYEXEC_FORCED_EXIT) && (moy_loop_registered() & 7u) == 7u
                && moy_loop_board_ended(moy_loop_board_run())) {
                ret |= PYEXEC_FORCED_EXIT;
            }
            if (ret & PYEXEC_FORCED_EXIT) {
                goto soft_reset_exit;
            }
        }
        d.test = MOY_TEST_NONE;
        if (!s_proven) {
            moy_kernel_vm_failed();
        }
    }
    moy_kernel_watch_started();         // no console: the REPL has no turn to feed

    for (;;) {
        if (pyexec_mode_kind == PYEXEC_MODE_RAW_REPL) {
            vprintf_like_t vprintf_log = esp_log_set_vprintf(vprintf_null);
            if (pyexec_raw_repl() != 0) {
                break;
            }
            esp_log_set_vprintf(vprintf_log);
        } else {
            if (pyexec_friendly_repl() != 0) {
                break;
            }
        }
    }

soft_reset_exit:

    // MOY: the last VM's end (a stop's run stamps its own end again).
    moy_kernel_stamp(MOY_STAMP_EXIT);
    // MOY: no upcall from here on; the loop holds none of this VM's objects.
    moy_loop_board_vm_stop();
    moy_kernel_rest();
    moy_kernel_kstop_line("before");
    // MOY: a run's stop keeps the services on tasks of their own, which the
    // console after it takes back from the resume record the stopped console
    // wrote (processes.md §5). A soft reset ends them, and so does a kstop
    // stop: no console wrote a record of them, so none would take them back.
    bool keep = s_stop == MOY_STOP_RUN;
    if (!keep) {
        if (moy_wasm_services_end != NULL) {
            moy_wasm_services_end();
        }
        if (moy_os_services_end != NULL) {
            moy_os_services_end();
        }
        moy_audio_snd_close_all();
    }
    moy_play_vm_stop();
    if (moycore_svc_vm_stop != NULL) {
        moycore_svc_vm_stop(keep);
    }
    moy_glass_vm_stop();
    moy_text_vm_stop();
    moy_net_vm_stop();
    moy_evq_vm_stop();      // the VM's processes' event queues end with it
    if (moy_input_vm_stop != NULL) {
        moy_input_vm_stop();    // and the input table's readers
    }
    if (moy_app_vm_stop != NULL) {
        moy_app_vm_stop();
    }
    // MOY: the glass is fenced; the kernel's loop task drives the frames
    // until the next VM is up.
    moy_loop_board_window();

    #if MICROPY_BLUETOOTH_NIMBLE
    mp_bluetooth_deinit();
    #endif

    #if MICROPY_PY_ESPNOW
    espnow_deinit(mp_const_none);
    MP_STATE_PORT(espnow_singleton) = NULL;
    #endif

    // Deinit uart before timers, as esp32 uart
    // depends on a timer instance
    #if MICROPY_PY_MACHINE_UART
    machine_uart_deinit_all();
    #endif
    machine_timer_deinit_all();

    #if MICROPY_PY_ESP32_PCNT
    esp32_pcnt_deinit_all();
    #endif

    #if MICROPY_PY_THREAD
    mp_thread_deinit();
    #endif

    #if MICROPY_HW_ENABLE_USBDEV
    mp_usbd_deinit();
    #endif

    gc_sweep_all();
    moy_glass_vm_swept();
    if (moy_alloc_vm_swept != NULL) {
        moy_alloc_vm_swept();
    }
    // MOY: every moy_mem.buf the VM left died with its heap, and the
    // reservation its Player's run made with its Player (moy_mem.h, THE RUNS):
    // a game the stop keeps in front took its load's need already.
    (void)moy_mem_give_row(moy_mem_kind_row(MOY_MEM_BUFS));
    moy_mem_need_end(moy_mem_kind_row(MOY_MEM_PROCS));

    // Free any native code pointers that point to iRAM.
    esp_native_code_free_all();

    mp_hal_stdout_tx_str("MPY: soft reboot\r\n");

    // deinitialise peripherals
    #if MICROPY_PY_MACHINE_PWM
    machine_pwm_deinit_all();
    #endif
    // TODO: machine_rmt_deinit_all();
    // MOY: the sweep spares the kernel's ISRs.
    moy_kernel_pins_deinit();
    #if MICROPY_PY_MACHINE_I2C_TARGET
    mp_machine_i2c_target_deinit_all();
    #endif
    machine_deinit();

    #if MICROPY_PY_SOCKET_EVENTS
    socket_events_deinit();
    #endif

    mp_deinit();
    moy_kernel_kstop_line("after");
    // MOY: a stop runs the kernel with no VM before the next start.
    moy_kernel_vm_down(&mp_task_heap);
    if (s_kstop_left <= 0) {
        s_kstop_n = 0;
    }
    fflush(stdout);

    goto soft_reset;
}

#if CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG || CONFIG_ESP_CONSOLE_SECONDARY_USB_SERIAL_JTAG
#include "driver/usb_serial_jtag_vfs.h"
#endif
#include "esp_private/esp_clk.h"
#include "soc/rtc.h"

// The C side's console locks, made with the boot's own blocks. ESP-IDF makes
// each at its first use and keeps it, which was the first printf of whichever
// task wrote first (the SSH server's, mid-session on the C3, in the middle of
// the free run a session's work had left). The call sets the functions the
// console already has.
static void moy_kernel_console_locks(void) {
    #if CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG || CONFIG_ESP_CONSOLE_SECONDARY_USB_SERIAL_JTAG
    usb_serial_jtag_vfs_use_nonblocking();
    #endif
}

// The gc heap's reserve, the board's two figures, and its growth step, which
// a cache leaves above the reserve (moy_mem.h, THE HEAP); a board that
// defines no reserve keeps none. A call of the kernel's own, so the mp_task
// copy stays the record's.
#ifndef MOYBYTE_GC_SPLIT_KEEP
#define MOYBYTE_GC_SPLIT_KEEP 0u
#define MOYBYTE_GC_SPLIT_LENT 0u
#endif
#ifndef MOYBYTE_GC_GROW_MAX
#define MOYBYTE_GC_GROW_MAX 0u
#endif
static void moy_kernel_heap_reserve(void) {
    moy_mem_heap_reserve(MOYBYTE_GC_SPLIT_KEEP, MOYBYTE_GC_SPLIT_LENT, MOYBYTE_GC_GROW_MAX);
}

// MOY: when app_main began, on the RTC's clock (s_app_ms), after a power-on
// only; a call of the kernel's own, so the mp_task copy stays the record's.
static void moy_k_app_began(void) {
    if (esp_reset_reason() == ESP_RST_POWERON) {
        s_app_ms = (uint32_t)(rtc_time_slowclk_to_us(rtc_time_get(), esp_clk_slowclk_cal_get()) / 1000);
    }
}

#ifdef MOY_GAME_STARTS
// What moy_vm_task brings up before its VM, for a game's start: no boot
// decision (it proves no console) and no animation.
void moy_kernel_game_up(void) {
    #if MICROPY_HW_ESP_USB_SERIAL_JTAG
    usb_serial_jtag_init();
    #endif
    #if MICROPY_HW_ENABLE_UART_REPL
    uart_stdout_init();
    #endif
    esp_event_loop_create_default();
    s_mode = MOY_BOOT_REPL;
    moy_kernel_reserve();
}

void moy_kernel_game_light(void) {
    moy_kernel_first_light();
}
#endif

void moy_pages_boot(void);
#pragma weak moy_pages_boot
void moy_vault_load(void);
#pragma weak moy_vault_load
#include "moy_hot.h"
#pragma weak moy_hot_boot

void app_main(void) {
    moy_k_app_began();
    // Hook for a board to run code at start up.
    // This defaults to initialising NVS and detecting the flash size.
    MICROPY_BOARD_STARTUP();

    // MOY: the C side's console locks, made with the boot's own blocks.
    moy_kernel_console_locks();

    // MOY: ESP-IDF's lines held off the console's open line (moy_conline.h).
    moy_conline_init();

    // MOY: the PSRAM page window, from this internal stack (moy_pages.h); an
    // image without the module resolves to no call.
    if (moy_pages_boot != NULL) {
        moy_pages_boot();
    }

    // MOY: the frame's hot code served from PSRAM, its block taken before
    // the heap is cut (moy_hot.c); a board without MOY_HOT_PSRAM has none.
    if (moy_hot_boot != NULL) {
        moy_hot_boot();
    }

    // MOY: the gc heap's reserve (moy_kernel_heap_reserve).
    moy_kernel_heap_reserve();

    // MOY: the OS log's ring, before the intake writes the crash into it and
    // before the VM's first heap area (moy_log.h).
    moy_log_reserve();

    // MOY: the crash intake, before anything can overwrite the evidence.
    moy_kernel_intake();
    moy_kernel_notes_start();
    if (moy_vault_load != NULL) {
        moy_vault_load();           // moy_net's, read here, on an internal stack
    }

    // MOY: a game's start (moy_game_boot.c) makes no VM and no VM task. One with no room for
    // its own starts again, into the console.
    if (moy_l2_is_game()) {
        if (!moy_game_boot()) {
            esp_restart();
        }
        return;
    }

    // MOY: an image on trial knows it, and its clock runs, before the VM does.
    moy_trial_begin();

    // Create and transfer control to the MicroPython task.
    xTaskCreatePinnedToCore(moy_vm_task, "mp_task", MICROPY_TASK_STACK_SIZE / sizeof(StackType_t), NULL, MP_TASK_PRIORITY, &mp_main_task_handle, MP_TASK_COREID);
}
