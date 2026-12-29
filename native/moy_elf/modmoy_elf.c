// moy_elf: the native tier's loader and its MicroPython module (README.md).
//
// A module file is read from the store into PSRAM, its signature checked
// (moy_ota_admit_module: a present one must verify, an absent one needs the
// UNSIGNED flag, the cart's consent), its verdict taken
// (moy_elf_check), and Espressif's elf_loader (elf_loader/, vendored)
// relocates it into PSRAM, resolving no name: a module imports nothing. Its
// constructors run once (esp_elf_request), and the process is moy_os's. On a
// P4 the module runs in U-mode (moy_umode.h): the loader's one segment is the
// block, 128-aligned after the gate this file writes, and its constructors run
// on its first thread. A module built to run in place (moy_xip.h: a P4's,
// and an S3's big one) is not relocated: IN PLACE below.
//
//   moy_elf.CHIP, ROWS, VERSION
//   moy_elf.command(path, argv, roots, pid, id, bg_pid, budget_ms[, flags]) -> (status, err)
//   moy_elf.start(path, argv, roots, pid, id, budget_ms[, flags]) -> (0 or -3, err): the
//       same run left going; step(pid, max_ms) -> -100 (running) or its exit
//       status; cancel(pid) -> 130. flags: NET (1), the socket rows; UNSIGNED
//       (2), the cart's consent admits a module with no signature
//   moy_elf.on_net(fn): fn(pid, hold) when a process opens its first socket
//       (1) and at its end (0), on this task; None: nothing holds the network
//   moy_elf.service(path, pid, id[, flags[, run]]) -> None, or the reason it did not
//       start; run the bytes of its app run (moy_app's `run`), its app calls' grant
//   moy_elf.reap() -> [(pid, status)] of the services that ended, by themselves or
//       killed by the watchdog (moy_os_reap); the scheduler's poll calls it, and
//       the loop's job runs the watchdog once a frame while a service lives
//   moy_elf.stop(pid) -> status, or -1 for no such service
//   moy_elf.info(pid) -> (threads, handles, wakes, events, mapped, cpu_us, to_rx, to_rw, cross, cores) or None;
//     cores: each thread slot's core, 0 or 1, -1 for either, None for no thread
//   moy_elf.stats() -> (started, swept, killed, leaked)
//   moy_elf.unsaved() -> whether a game that ended since the last call left a
//                       file its storage refused
//   moy_elf.mem() -> (internal free, internal largest, psram free, psram largest)
//   moy_elf.load() -> (read_us, check_us, reloc_us, internal free before, after,
//       where, held): the last load's cost, which the calling task waits out,
//       where its text runs (0 relocated, 1 in place from its file's copy, 2
//       in place from the code area) and the RAM its run holds
//   moy_elf.area([on]) -> (on, in place, from a file, relocated): whether an
//       in-place module runs from the code area, and each way's loads since
//       the boot
//   moy_elf.faults() -> [(pid, name, cause, pc, addr)], the newest first: the
//       U-mode modules killed where they stood (moy_os_faults); [] on an S3
//   moy_elf.umode() -> (pmpcfg0..3) on this core, or None where modules do not
//       run in U-mode (an S3; a P4 whose bootloader locked its own PMP layout)
//
// `command`, `start`, `step` and `service` run on the MicroPython task: a
// command's whole run holds it (its session's calls are served there), a
// step holds it for its max_ms, a service's start not past the start.

#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "py/obj.h"
#include "py/runtime.h"
#include "py/stream.h"
#include "py/binary.h"
#include "py/builtin.h"
#include "py/objstr.h"

#include "esp_heap_caps.h"
#include "moy_kmem.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"

#include "esp_elf.h"
#include "moy_elf.h"
#include "moy_elf_maps.h"
#include "moy_net.h"
#include "moy_ota.h"
#include "moy_os.h"
#include "moy_screen_slot.h"
#include "moy_log.h"
#include "moy_loop.h"
#include "moy_sh.h"
#include "../moy_store/moy_vol.h"
#if defined(MOY_OS_UMODE) || CONFIG_IDF_TARGET_ESP32S3
#define ELF_XIP 1                           // modules run in place: IN PLACE below
#include "esp_cache.h"
#include "esp_rom_crc.h"
#include "moy_code.h"
#include "moy_xip.h"
#endif
#ifdef MOY_OS_UMODE
#include "riscv/csr.h"
#include "moy_pages.h"
#include "moy_umode.h"
#endif
#if CONFIG_IDF_TARGET_ESP32S3
#include "esp_attr.h"
#include "esp_mmu_map.h"
#include "esp_psram.h"
#include "esp_private/esp_cache_private.h"
#include "hal/cache_hal.h"
#include "hal/mmu_hal.h"
#include "soc/ext_mem_defs.h"
#endif

#define PSRAM_CAPS (MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT)
#define INTERNAL_CAPS MOY_KMEM_SRAM_CAPS
#define FILE_MAX (4u * 1024u * 1024u)
#define ERR_MAX 160

#if CONFIG_IDF_TARGET_ESP32S3
#define CHIP "esp32s3"
#define CHIP_QSTR MP_QSTR_esp32s3
#define MACHINE MOY_ELF_EM_XTENSA
#elif CONFIG_IDF_TARGET_ESP32P4
#define CHIP "esp32p4"
#define CHIP_QSTR MP_QSTR_esp32p4
#define MACHINE MOY_ELF_EM_RISCV
#else
#error "moy_elf: a chip the SDK does not build for (a C3 takes its in-place part, moy_xip.h)"
#endif

// The last load's cost: the file's read, its signature, verdict and sha256
// (moy_elf_maps.h), its relocation (the loader's cache flush included) or
// its start in place, all on the calling task; the internal SRAM free
// before it and once the module is loaded; where its text runs (LOAD_*) and
// the RAM the run holds for it while it runs (the loader's segment and
// gate, or the block and the file's copy).
enum { LOAD_RELOCATED = 0, LOAD_FROM_FILE = 1, LOAD_IN_PLACE = 2 };
static struct {
    int64_t read_us, check_us, reloc_us;
    size_t int_before, int_loaded;
    int where;
    size_t held;
} g_load;

// A module imports nothing, so every name is unknown.
static uintptr_t resolve_none(const char *name) {
    (void)name;
    return 0;
}

#ifdef MOY_OS_UMODE
// The loader's executable allocation (a P4 has one: the segment) is a module's
// block: the gate first, then the segment, 128-aligned and a multiple of 128
// long (-Wl,--wrap=esp_elf_malloc), zeroed, so nothing of the heap's last
// holder shows in it. The free finds the block's start and scrubs it.
#define GATE MOY_U_GATE(MOY_OS_ROWS)
#define BLOCKS MOY_OS_PROCS
static uint8_t *g_block[BLOCKS];
static uint8_t *g_last;

void *__real_esp_elf_malloc(uint32_t n, bool exec);
void __real_esp_elf_free(void *ptr);

void *__wrap_esp_elf_malloc(uint32_t n, bool exec) {
    if (!exec) {
        return __real_esp_elf_malloc(n, exec);
    }
    for (int i = 0; i < BLOCKS; i++) {
        if (g_block[i] == NULL) {
            uint8_t *b = moy_os_u_take(GATE + MOY_U_UP(n));
            if (b == NULL) {
                return NULL;
            }
            memset(b, 0, GATE + MOY_U_UP(n));
            g_block[i] = b;
            g_last = b;
            return b + GATE;
        }
    }
    return NULL;
}

void __wrap_esp_elf_free(void *ptr) {
    for (int i = 0; ptr != NULL && i < BLOCKS; i++) {
        if (g_block[i] != NULL && g_block[i] + GATE == ptr) {
            moy_os_u_scrub_free(g_block[i]);
            g_block[i] = NULL;
            return;
        }
    }
    __real_esp_elf_free(ptr);
}

// Where the module's text ends and its data starts (vaddrs): from its program
// headers, which the loader read the segment by.
static int u_layout(const uint8_t *buf, size_t len, uint32_t *text_end, uint32_t *data_at) {
    const elf32_hdr_t *eh = (const elf32_hdr_t *)buf;
    *text_end = 0;
    *data_at = UINT32_MAX;
    if (len < sizeof *eh || eh->phoff > len
        || eh->phnum > (len - eh->phoff) / sizeof(elf32_phdr_t)) {
        return -1;
    }
    const elf32_phdr_t *ph = (const elf32_phdr_t *)(buf + eh->phoff);
    for (int i = 0; i < eh->phnum; i++) {
        if (ph[i].type != PT_LOAD) {
            continue;
        }
        if (ph[i].flags & 2u) {             // PF_W
            *data_at = ph[i].vaddr < *data_at ? ph[i].vaddr : *data_at;
        } else if (ph[i].vaddr + ph[i].memsz > *text_end) {
            *text_end = ph[i].vaddr + ph[i].memsz;
        }
    }
    return 0;
}

// The module's block, gate and constructors into *m: 0, or -1 with the reason.
static int u_module(esp_elf_t *elf, uint32_t text_end, uint32_t data_at, moy_os_module_t *m,
                    char *err, size_t errlen) {
    uint32_t base = (uint32_t)g_last;
    uint32_t vbase = (uint32_t)elf->psegment - elf->svaddr;
    uint32_t hi = (uint32_t)elf->psegment + MOY_U_UP(elf->segment_size);
    uint32_t rx = data_at == UINT32_MAX ? hi : MOY_U_DOWN(vbase + data_at);
    if (g_last == NULL || base + GATE != (uint32_t)elf->psegment || rx < vbase + text_end
        || rx > hi) {
        snprintf(err, errlen, "refused: its text and its data share a 128-byte line");
        return -1;
    }
    m->ulo = base;
    m->urx = rx;
    m->uhi = hi;
    m->uvbase = vbase;
    m->utable = base;
    moy_u_gate(base, MOY_OS_VERSION, MOY_OS_ROWS, &m->uret);
    uint32_t entry = (uint32_t)elf->entry;
    if (entry < base + GATE || entry >= rx) {
        snprintf(err, errlen, "refused: its entry is not in its text");
        return -1;
    }
    void (**lists[2])(void) = { elf->preinit_array, elf->init_array };
    uint32_t counts[2] = { elf->preinit_count, elf->init_count };
    for (int l = 0; l < 2; l++) {
        for (uint32_t i = 0; i < counts[l]; i++) {
            bool rev = l == 1 && elf->init_reverse;
            uint32_t fn = (uint32_t)lists[l][rev ? counts[l] - 1 - i : i];
            if (fn == 0 || fn == UINT32_MAX) {
                continue;
            }
            if (fn < base + GATE || fn >= rx || m->uinits == MOY_OS_INITS) {
                snprintf(err, errlen, "refused: a constructor outside its text, or too many");
                return -1;
            }
            m->uinit[m->uinits++] = fn;
        }
    }
    return 0;
}
#endif

#ifdef ELF_XIP
// IN PLACE (moy_xip.h; README.md, "In place on the P4s" and "In place on the
// S3s"). A module that carries an in-place table runs with its text and
// rodata where they lie, nothing relocated: in its extent of the code area
// when its signature admits it there (moy_code_admit_elf), written at its
// first run and found by the runs after, else in its file's copy in PSRAM
// (no area, no room, no signature, area(False); on an S3 also an extent off
// a page, a module past THE WINDOW, or the window in use). On a P4 its block
// is the gate RX, then [GOT | data | bss] RW, which its code reaches through
// s11 (moy_u_run sets it on every way in). On an S3 its block is
// [data | bss], and its literal pool, which its code reaches by l32r, is a
// page of PSRAM THE WINDOW maps below its text, or the pool's own place in
// the file's copy.
static bool g_area_off;
static uint32_t g_in_place, g_from_file, g_relocated;

typedef struct {
    uint8_t *block;                 // P4: the gate, then the RW part; S3: the RW part
    uint8_t *file;                  // the file's copy the text runs from; NULL in place
    const uint8_t *extent;          // the extent moy_code_elf answered, whose use the run holds
#if CONFIG_IDF_TARGET_ESP32S3
    uint8_t *page;                  // the pool's page in THE WINDOW; NULL from the file
#endif
} xip_run_t;

bool moy_code_admit_elf(const uint8_t *p, size_t n) {
    moy_xip_t x;
    char err[ERR_MAX];
    return moy_xip_admit(p, n, CHIP, MACHINE, &x, err, sizeof err) == NULL;
}

#if CONFIG_IDF_TARGET_ESP32S3
static void scrub_free(void *p) {
    if (p != NULL) {
        memset(p, 0, heap_caps_get_allocated_size(p));
        heap_caps_free(p);
    }
}

// The file's copy is moy_kalloc's on an S3 (load()), heap_caps' on a P4.
#define FILE_FREE moy_kfree
#define PAGE MOY_XIP_LIT_PAGE
#define I2D(a) ((a) - SOC_IRAM0_CACHE_ADDRESS_LOW + SOC_DRAM0_CACHE_ADDRESS_LOW)
#define D2I(a) ((a) - SOC_DRAM0_CACHE_ADDRESS_LOW + SOC_IRAM0_CACHE_ADDRESS_LOW)

// THE WINDOW. An S3 module in place executes at an address of its own: its
// text's flash pages mapped after one page of PSRAM, its pool's, so the pool
// lies below its text at the distance its link put it. One window, made at
// the first such start and kept for the boot (WIN_PAGES pages the MMU's
// allocator books as a PSRAM mapping, which nothing reads; its pages are
// unmapped between runs), serves one module at a time: a second runs from
// its file's copy.
#define WIN_PAGES 16u                       // the pool's page, then 960 KB of code and rodata
static uintptr_t g_win;                     // its instruction-bus address; 0 before it is made
static bool g_win_held;

// The window's pages: the PSRAM page at `pool` and `len` bytes of flash from
// `text` after it, or none (len 0), both buses' lines over it dropped, with
// the caches frozen meanwhile, as ESP-IDF's own mapping (esp_mmu_map) does.
static IRAM_ATTR NOINLINE_ATTR void win_set(uint32_t pool, uint32_t text, uint32_t len) {
    uint32_t size = WIN_PAGES * PAGE, got;
    esp_cache_freeze_caches_disable_interrupts();
    mmu_hal_unmap_region(0, g_win, size);
    if (len != 0) {
        mmu_hal_map_region(0, MMU_TARGET_PSRAM0, g_win, pool, PAGE, &got);
        mmu_hal_map_region(0, MMU_TARGET_FLASH0, g_win + PAGE, text, len, &got);
    }
    esp_cache_sync_ops_enter_critical_section();
    cache_hal_invalidate_addr(g_win, size);
    cache_hal_invalidate_addr(I2D(g_win), size);
    esp_cache_sync_ops_exit_critical_section();
    esp_cache_unfreeze_caches_enable_interrupts();
}

static bool win_make(void) {
    void *p;
    // booked at physical addresses past the PSRAM's end: a range inside a
    // block ESP-IDF's list holds (moy_pages' window registers the PSRAM's
    // first pages) is answered with that block's address, never a new one
    esp_paddr_t past = (esp_psram_get_size() + PAGE - 1) & ~(PAGE - 1);
    if (g_win == 0 && esp_mmu_map(past, WIN_PAGES * PAGE, MMU_TARGET_PSRAM0,
                                  MMU_MEM_CAP_EXEC | MMU_MEM_CAP_32BIT,
                                  ESP_MMU_MMAP_FLAG_PADDR_SHARED, &p) == ESP_OK) {
        g_win = (uintptr_t)p;
        win_set(0, 0, 0);
    }
    return g_win != 0;
}

// The run let go, the one way out of every start that took its run: its
// window's pages unmapped and its pool's page freed, its block scrubbed and
// freed, the file's copy freed, and its use of the extent given back
// (moy_code_done), so an install's eviction may take it.
static void xip_unload(void *loaded) {
    xip_run_t *r = loaded;
    moy_elf_maps_drop(r);
    if (r->page != NULL) {
        win_set(0, 0, 0);
        g_win_held = false;
        scrub_free(r->page);
    }
    scrub_free(r->block);
    FILE_FREE(r->file);
    if (r->extent != NULL) {
        moy_code_done(r->extent);
    }
    moy_kfree(r);
}

// A module's text and pool written into PSRAM by the CPU: written back, and
// the instruction cache's lines over its instruction-bus alias dropped.
static int text_sync(const uint8_t *p, size_t n) {
    const uintptr_t line = CONFIG_ESP32S3_INSTRUCTION_CACHE_LINE_SIZE;
    uintptr_t x = D2I((uintptr_t)p), lo = x & ~(line - 1), hi = (x + n + line - 1) & ~(line - 1);
    if (esp_cache_msync((void *)p, n, ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_UNALIGNED)
        != ESP_OK
        || esp_cache_msync((void *)lo, hi - lo, ESP_CACHE_MSYNC_FLAG_DIR_M2C | ESP_CACHE_MSYNC_FLAG_TYPE_INST)
        != ESP_OK) {
        return -1;
    }
    return 0;
}

// The run's module `x` started, executing at `exec` and reading at `data`:
// its block taken and filled, its pool written at `pool` and made what the
// instruction bus reads (the window mapped over its page, the pool's PSRAM
// page at `pool_pa` and `len` bytes of text from `text_pa`; or the file's
// copy synced), its constructors run on this task as the loader runs a
// relocated module's, and its place recorded for a core dump. 0, or -1
// with the reason (the run then let go).
static int s3_start(xip_run_t *r, const moy_xip_t *x, uintptr_t exec, uintptr_t data,
                    uint8_t *pool, uint32_t pool_pa, uint32_t text_pa, uint32_t len, uint32_t pid,
                    const uint8_t sha[32], moy_os_module_t *m, char *err, size_t errlen) {
    size_t got;
    size_t rw = moy_xip_block(x, &got);
    uint8_t *b = heap_caps_aligned_alloc(x->align, rw > 0 ? rw : x->align, PSRAM_CAPS);
    if (b == NULL) {
        xip_unload(r);
        snprintf(err, errlen, "out of memory: no PSRAM for the module's data");
        return -1;
    }
    r->block = b;
    uintptr_t base = moy_xip_fill(x, b, exec, data);
    moy_xip_pool(x, pool, exec, data, base);
    if (r->page != NULL) {
        if (esp_cache_msync(r->page, PAGE, ESP_CACHE_MSYNC_FLAG_DIR_C2M) != ESP_OK) {
            xip_unload(r);
            snprintf(err, errlen, "load: its literal pool would not write back");
            return -1;
        }
        win_set(pool_pa, text_pa, len);
    } else if (text_sync(r->file, x->rx_size) != 0) {
        xip_unload(r);
        snprintf(err, errlen, "load: its copy would not write back");
        return -1;
    }
    uint32_t ni;
    const uint32_t *init = moy_xip_inits(x, base, &ni);
    for (uint32_t i = 0; i < ni; i++) {
        if (init[i] != 0 && init[i] != UINT32_MAX) {
            ((void (*)(void))(uintptr_t)init[i])();
        }
    }
    m->entry = (moy_elf_entry_fn)(exec + x->entry);
    m->loaded = r;
    m->unload = xip_unload;
    moy_elf_maps_add(r, pid, 0, (uint32_t)exec, x->rx_size, sha);
    return 0;
}

// The module `x`, read where it lies in its extent at `q`, started in THE
// WINDOW: 0, or -1 with the reason (the run let go); 1 where it cannot be
// (the window in use or not made, its text off a flash page or past the
// window, no PSRAM page), and the caller runs it from its file.
static int xip_place(xip_run_t *r, const moy_xip_t *x, const uint8_t *q, uintptr_t exec,
                     uint32_t pid, const uint8_t sha[32], moy_os_module_t *m, char *err,
                     size_t errlen) {
    (void)exec;
    esp_paddr_t pa, ppa;
    mmu_target_t t, pt;
    uint32_t len = (x->rx_size - x->text_lo + PAGE - 1) & ~(PAGE - 1);
    if (x->lit_n == 0 || g_win_held || len > (WIN_PAGES - 1) * PAGE || !win_make()
        || esp_mmu_vaddr_to_paddr((void *)(q + x->text_lo), &pa, &t) != ESP_OK
        || t != MMU_TARGET_FLASH0 || pa % PAGE != 0) {
        return 1;
    }
    uint8_t *page = heap_caps_aligned_alloc(PAGE, PAGE, PSRAM_CAPS);
    if (page == NULL || esp_mmu_vaddr_to_paddr(page, &ppa, &pt) != ESP_OK
        || pt != MMU_TARGET_PSRAM0) {
        heap_caps_free(page);
        return 1;
    }
    memset(page, 0, PAGE);
    r->page = page;
    g_win_held = true;
    uintptr_t at = g_win + PAGE - x->text_lo;
    return s3_start(r, x, at, I2D(at), page + PAGE - (x->text_lo - x->lit_lo), (uint32_t)ppa,
                    (uint32_t)pa, len, pid, sha, m, err, errlen);
}

// The module `x` started from its file's copy `buf` (PSRAM, which the run
// keeps), its pool written over its own place there.
static int xip_copy(xip_run_t *r, const moy_xip_t *x, uint8_t *buf, uint32_t pid,
                    const uint8_t sha[32], moy_os_module_t *m, char *err, size_t errlen) {
    r->file = buf;
    if (x->lit_n == 0) {
        xip_unload(r);
        snprintf(err, errlen, "refused: an in-place table of another chip's");
        return -1;
    }
    uintptr_t at = D2I((uintptr_t)buf);
    return s3_start(r, x, at, (uintptr_t)buf, buf + x->lit_lo, 0, 0, 0, pid, sha, m, err, errlen);
}

// An S3 module's text starts a flash page in its extent.
#define PAGE_AT(x) ((x)->lit_n != 0 ? (x)->text_lo : MOY_CODE_NO_PAGE)
#else
#define FILE_FREE heap_caps_free
#define PAGE_AT(x) MOY_CODE_NO_PAGE

// The run let go, the one way out of every start that took its run: its
// block scrubbed and freed, the file's copy freed, and its use of the extent
// given back (moy_code_done), so an install's eviction may take it.
static void xip_unload(void *loaded) {
    xip_run_t *r = loaded;
    moy_elf_maps_drop(r);
    moy_os_u_scrub_free(r->block);
    FILE_FREE(r->file);
    if (r->extent != NULL) {
        moy_code_done(r->extent);
    }
    moy_kfree(r);
}

// A module's text written into PSRAM by the CPU: written back, the
// instruction caches' lines over it dropped, and this core's fetches fenced.
static int text_sync(const uint8_t *p, size_t n) {
    if (esp_cache_msync((void *)p, n, ESP_CACHE_MSYNC_FLAG_DIR_C2M | ESP_CACHE_MSYNC_FLAG_UNALIGNED)
        != ESP_OK
        || esp_cache_msync((void *)p, n, ESP_CACHE_MSYNC_FLAG_DIR_M2C | ESP_CACHE_MSYNC_FLAG_TYPE_INST)
        != ESP_OK) {
        return -1;
    }
    __asm__ volatile ("fence.i" ::: "memory");
    return 0;
}

// The module whose bytes (read through `x`) execute at `exec` started into
// *m: its block taken and filled, its gate written, its entry and
// constructors checked inside its text. 0, or -1 with the reason.
static int xip_module(const moy_xip_t *x, uintptr_t exec, xip_run_t *r, moy_os_module_t *m,
                      char *err, size_t errlen) {
    size_t got;
    size_t rw = MOY_U_UP(moy_xip_block(x, &got));
    uint8_t *b = moy_os_u_take(GATE + rw);
    if (b == NULL) {
        snprintf(err, errlen, "out of memory: no PSRAM for the module's data");
        return -1;
    }
    memset(b, 0, GATE + rw);
    r->block = b;
    // a P4 reads its flash and PSRAM at the address it executes them
    uint32_t s11 = (uint32_t)moy_xip_fill(x, b + GATE, exec, exec);
    moy_u_gate((uint32_t)b, MOY_OS_VERSION, MOY_OS_ROWS, &m->uret);
    m->ulo = (uint32_t)b;
    m->urx = (uint32_t)b + GATE;
    m->uhi = (uint32_t)b + GATE + rw;
    m->utlo = MOY_U_DOWN(exec);
    m->uthi = MOY_U_UP(exec + x->rx_size);
    m->us11 = s11;
    m->uvbase = (uint32_t)exec;
    m->utable = (uint32_t)b;
    uint32_t lo = (uint32_t)exec + x->text_lo, hi = (uint32_t)exec + x->text_hi;
    uint32_t entry = (uint32_t)exec + x->entry;
    if (entry < lo || entry >= hi) {
        snprintf(err, errlen, "refused: its entry is not in its text");
        return -1;
    }
    uint32_t ni;
    const uint32_t *init = moy_xip_inits(x, s11, &ni);
    for (uint32_t i = 0; i < ni; i++) {
        if (init[i] == 0 || init[i] == UINT32_MAX) {
            continue;
        }
        if (init[i] < lo || init[i] >= hi || m->uinits == MOY_OS_INITS) {
            snprintf(err, errlen, "refused: a constructor outside its text, or too many");
            return -1;
        }
        m->uinit[m->uinits++] = init[i];
    }
    m->entry = (moy_elf_entry_fn)(uintptr_t)entry;
    m->loaded = r;
    m->unload = xip_unload;
    return 0;
}

// The run's module started from the bytes `x` was read from, executing at
// `exec`, and its place recorded for a core dump: 0, or -1 with the reason
// (the run then let go).
static int xip_start(xip_run_t *r, const moy_xip_t *x, uintptr_t exec, uint32_t pid,
                     const uint8_t sha[32], moy_os_module_t *m, char *err, size_t errlen) {
    if (xip_module(x, exec, r, m, err, errlen) != 0) {
        xip_unload(r);
        return -1;
    }
    moy_elf_maps_add(r, pid, 0, (uint32_t)exec, x->rx_size, sha);
    return 0;
}

// The run's module started into *m from the place `x` was read from,
// executing at `exec`: P4's xip_start, which never answers 1.
static int xip_place(xip_run_t *r, const moy_xip_t *x, const uint8_t *q, uintptr_t exec,
                     uint32_t pid, const uint8_t sha[32], moy_os_module_t *m, char *err,
                     size_t errlen) {
    (void)q;
    return xip_start(r, x, exec, pid, sha, m, err, errlen);
}

// The module `x` started from its file's copy `buf` (aligned, PSRAM, which
// the run keeps).
static int xip_copy(xip_run_t *r, const moy_xip_t *x, uint8_t *buf, uint32_t pid,
                    const uint8_t sha[32], moy_os_module_t *m, char *err, size_t errlen) {
    r->file = buf;
    if (text_sync(buf, MOY_U_UP(x->rx_size)) != 0) {
        xip_unload(r);
        snprintf(err, errlen, "refused: its in-place table");
        return -1;
    }
    return xip_start(r, x, (uintptr_t)buf, pid, sha, m, err, errlen);
}
#endif

// The area's identity for the module file at `path` (`buf`, `size` bytes):
// its folder and name, and the crc32 of its bytes. False where no module runs
// from the area (area(False), a path with no folder).
static bool xip_key(mp_obj_t path, const uint8_t *buf, size_t size, char *key, size_t *key_n,
                    uint32_t *sig) {
    if (g_area_off || !moy_code_key_of(mp_obj_str_get_str(path), key, key_n)) {
        return false;
    }
    *sig = esp_rom_crc32_le(0, buf, size);
    return true;
}

// THE WARM WAY: the module file at `path` (`buf`, `size` bytes) found in the
// area, admitted where it lies (the image's keys may have changed since it
// was written) and started there, buf freed: 0, or -1 with the reason. 1
// when the area holds no such extent, none that admits, or (an S3) one it
// cannot start in place: the cold way (xip_load) then takes the file.
static int xip_found(mp_obj_t path, uint8_t *buf, size_t size, uint32_t pid, moy_os_module_t *m,
                     char *err, size_t errlen) {
    char key[MOY_CODE_KEY_MAX];
    size_t key_n;
    uint32_t sig;
    const uint8_t *q;
    size_t qn;
    uintptr_t exec;
    moy_xip_t x;
    char why[ERR_MAX];
    if (moy_xip_parse(buf, size, &x, why, sizeof why) == MOY_XIP_NONE
        || !xip_key(path, buf, size, key, &key_n, &sig)) {
        return 1;
    }
    int32_t at = moy_code_place(MOY_CODE_KIND_ELF, key, key_n, sig, (uint32_t)size, NULL,
                                MOY_CODE_NO_PAGE);
    xip_run_t *r = moy_kalloc(sizeof *r, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
    if (r == NULL) {
        FILE_FREE(buf);
        snprintf(err, errlen, "out of memory");
        return -1;
    }
    int64_t t0 = moy_now_us();
    if (at > 0 && moy_code_elf((uint32_t)at, &q, &qn, &exec)) {
        r->extent = q;
    }
    if (r->extent == NULL || moy_xip_admit(q, qn, CHIP, MACHINE, &x, err, errlen) != NULL) {
        xip_unload(r);
        return 1;
    }
    int64_t t1 = moy_now_us();
    uint8_t sha[32];
    moy_net_sha256(q, x.n, sha);
    int started = xip_place(r, &x, q, exec, pid, sha, m, err, errlen);
    if (started == 1) {
        xip_unload(r);
        return 1;
    }
    FILE_FREE(buf);
    if (started == 0) {
        g_in_place++;
        g_load.where = LOAD_IN_PLACE;
        g_load.check_us = t1 - t0;
    }
    return started;
}

// THE COLD WAY: the module file at `path` (`buf`: its `size` bytes in PSRAM,
// `len` of them without its signature's trailer), admitted and checked, with
// its in-place table `x`, started in place into *m: from its extent of the
// area, written there now (the writer admits it where it lands), where its
// signature admits it there (buf then freed), else from buf, which the run
// keeps. 0, or -1 with the reason; buf is the run's or freed either way.
static int xip_load(mp_obj_t path, uint8_t *buf, size_t size, size_t len, moy_xip_t *x,
                    uint32_t pid, const uint8_t sha[32], moy_os_module_t *m, char *err,
                    size_t errlen) {
    xip_run_t *r = moy_kalloc(sizeof *r, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
    if (r == NULL) {
        FILE_FREE(buf);
        snprintf(err, errlen, "out of memory");
        return -1;
    }
    uintptr_t exec = 0;
    const uint8_t *q = NULL;
    char key[MOY_CODE_KEY_MAX], why[ERR_MAX];
    size_t key_n;
    uint32_t sig;
    if (len < size && xip_key(path, buf, size, key, &key_n, &sig)) {
        moy_code_part_t part = { buf, size, NULL };
        int32_t at = moy_code_place(MOY_CODE_KIND_ELF, key, key_n, sig, (uint32_t)size, &part,
                                    PAGE_AT(x));
        size_t qn;
        if (at > 0 && moy_code_elf((uint32_t)at, &q, &qn, &exec)) {
            r->extent = q;              // held while the run lasts, run from or not
        }
        if (r->extent == NULL || moy_xip_parse(q, len, x, why, sizeof why) != 0) {
            q = NULL;
        }
    }
    if (q != NULL) {
        int started = xip_place(r, x, q, exec, pid, sha, m, err, errlen);
        if (started != 1) {
            FILE_FREE(buf);
            if (started == 0) {
                g_in_place++;
                g_load.where = LOAD_IN_PLACE;
            }
            return started;
        }
    }
    // from the file's copy: its table read where the copy lies
    if (moy_xip_parse(buf, len, x, why, sizeof why) != 0) {
        FILE_FREE(buf);
        xip_unload(r);
        snprintf(err, errlen, "refused: its in-place table");
        return -1;
    }
    g_from_file++;
    g_load.where = LOAD_FROM_FILE;
    return xip_copy(r, x, buf, pid, sha, m, err, errlen);
}
#endif

_Static_assert(MOY_ELF_MAPS_SLOTS >= MOY_OS_PROCS, "a slot for every process's module");

// The module's code where moy_elf_maps.h says: the segment on a P4, every
// section at one offset; on an S3 its text, at the instruction bus's alias.
static void map_module(esp_elf_t *elf, uint32_t pid, const uint8_t sha[32]) {
#if CONFIG_ELF_LOADER_BUS_ADDRESS_MIRROR
    const esp_elf_sec_t *t = &elf->sec[ELF_SEC_TEXT];
    moy_elf_maps_add(elf, pid, t->v_addr, (uint32_t)esp_elf_runtime_base(elf), t->size, sha);
#else
    moy_elf_maps_add(elf, pid, elf->svaddr, (uint32_t)elf->psegment, elf->segment_size, sha);
#endif
    const moy_elf_map_t *m = NULL;
    const moy_elf_maps_t *all = moy_elf_maps();
    for (unsigned i = 0; i < MOY_ELF_MAPS_SLOTS; i++) {
        if (all->map[i].seq == all->seq) {
            m = &all->map[i];
        }
    }
    if (m != NULL) {
        moy_log_say(MOY_LOG_INFO, pid, "module %02x%02x%02x%02x%02x%02x%02x%02x: %08lx+%lx at %08lx",
                    sha[0], sha[1], sha[2], sha[3], sha[4], sha[5], sha[6], sha[7],
                    (unsigned long)m->vaddr, (unsigned long)m->size, (unsigned long)m->addr);
    }
}

static void unload(void *loaded) {
    esp_elf_t *elf = loaded;
    moy_elf_maps_drop(elf);
    esp_elf_deinit(elf);
    moy_kfree(elf);
}

// The block a module's file of `size` bytes is read into, moy_kfree's to take.
static uint8_t *file_block(size_t size) {
#ifdef MOY_OS_UMODE
    // aligned for an in-place text's window (moy_umode.h), its tail zeroed
    uint8_t *buf = heap_caps_aligned_alloc(MOY_U_ALIGN, MOY_U_UP(size), PSRAM_CAPS);
    if (buf != NULL) {
        memset(buf + size, 0, MOY_U_UP(size) - size);
    }
    return buf;
#else
    return moy_kalloc(size, MOY_LIFE_RUN, MOY_KMEM_PSRAM);
#endif
}

// The file at `path` read, admitted (`flags`' MOY_OS_UNSIGNED: the cart's
// consent), checked and relocated into *m for process `pid`, and its place
// recorded for a core dump (moy_elf_maps.h): 0, or -1 with the reason in err.
// Raises only when the file cannot be read. The file's copy and the loader
// go back through moy_kfree, which takes them off the PSRAM ledger where
// moy_kalloc booked them.
static int load_buf(mp_obj_t path, uint8_t *buf, size_t size, uint32_t flags, uint32_t pid,
                    moy_os_module_t *m, size_t free_before, int64_t t0, char *err, size_t errlen);

static int load(mp_obj_t path, uint32_t flags, uint32_t pid, moy_os_module_t *m, char *err,
                size_t errlen) {
    memset(m, 0, sizeof *m);
#ifdef MOY_OS_UMODE
    if (moy_u_ready() != 0) {
        snprintf(err, errlen, "refused: this console cannot isolate a module (an interrupt "
                 "table its isolation was not built for, or a bootloader that locked the PMP)");
        return -1;
    }
#endif
    g_load.int_before = heap_caps_get_free_size(INTERNAL_CAPS);
    size_t free_before = heap_caps_get_free_size(MALLOC_CAP_8BIT);
    int64_t t0 = moy_now_us();
    mp_obj_t args[2] = { path, MP_OBJ_NEW_QSTR(MP_QSTR_rb) };
    mp_obj_t f = mp_call_function_n_kw(MP_OBJ_FROM_PTR(&mp_builtin_open_obj), 2, 0, args);
    int e = 0;
    mp_off_t size = mp_stream_seek(f, 0, MP_SEEK_END, &e);
    if (e == 0) {
        mp_stream_seek(f, 0, MP_SEEK_SET, &e);
    }
    if (e != 0 || size <= 0 || size > FILE_MAX) {
        mp_stream_close(f);
        snprintf(err, errlen, "the module is empty, unreadable or too big");
        return -1;
    }
    uint8_t *buf = file_block((size_t)size);
    if (buf == NULL) {
        mp_stream_close(f);
        snprintf(err, errlen, "out of memory: no PSRAM for the module file");
        return -1;
    }
    mp_uint_t got = mp_stream_rw(f, buf, (mp_uint_t)size, &e, MP_STREAM_RW_READ);
    mp_stream_close(f);
    if (e != 0 || got != (mp_uint_t)size) {
        moy_kfree(buf);
        snprintf(err, errlen, "the module would not read");
        return -1;
    }
    return load_buf(path, buf, (size_t)size, flags, pid, m, free_before, t0, err, errlen);
}

// The module's file `buf` (its own block, let go or the run's either way),
// read from `path` since t0, admitted, checked and started into *m.
static int load_buf(mp_obj_t path, uint8_t *buf, size_t size, uint32_t flags, uint32_t pid,
                    moy_os_module_t *m, size_t free_before, int64_t t0, char *err,
                    size_t errlen) {
    size_t len = size;
    int64_t t1 = moy_now_us();
#ifdef ELF_XIP
    int warm = xip_found(path, buf, (size_t)size, pid, m, err, errlen);
    if (warm <= 0) {
        if (warm == 0) {
            g_load.read_us = t1 - t0;
            g_load.reloc_us = moy_now_us() - t1 - g_load.check_us;
            g_load.int_loaded = heap_caps_get_free_size(INTERNAL_CAPS);
            g_load.held = free_before - heap_caps_get_free_size(MALLOC_CAP_8BIT);
        }
        return warm;
    }
#endif
    const char *bad = moy_ota_admit_module(buf, len, MOY_ELF_SIG_SCHEME, CHIP,
                                           (flags & MOY_OS_UNSIGNED) != 0, NULL, 0, &len);
    if (bad != NULL) {
        moy_kfree(buf);
        snprintf(err, errlen, "refused: %s", bad);
        return -1;
    }
    moy_elf_info_t info;
    char why[ERR_MAX - sizeof "refused: "];
    if (moy_elf_check(buf, len, MACHINE, MOY_OS_ROWS, 0, &info, why, sizeof why) != 0) {
        moy_kfree(buf);
        snprintf(err, errlen, "refused: %s", why);
        return -1;
    }
    uint8_t sha[32];
    moy_net_sha256(buf, len, sha);
    int64_t t2 = moy_now_us();
#ifdef ELF_XIP
    moy_xip_t x;
    int xr = moy_xip_parse(buf, len, &x, why, sizeof why);
    if (xr == 0) {
        if (xip_load(path, buf, (size_t)size, len, &x, pid, sha, m, err, errlen) != 0) {
            return -1;
        }
        g_load.read_us = t1 - t0;
        g_load.check_us = t2 - t1;
        g_load.reloc_us = moy_now_us() - t2;
        g_load.int_loaded = heap_caps_get_free_size(INTERNAL_CAPS);
        g_load.held = free_before - heap_caps_get_free_size(MALLOC_CAP_8BIT);
        return 0;
    }
    if (xr != MOY_XIP_NONE) {
        moy_kfree(buf);
        snprintf(err, errlen, "refused: %s", why);
        return -1;
    }
#endif
    esp_elf_t *elf = moy_kalloc(sizeof *elf, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_ZERO);
    if (elf == NULL) {
        moy_kfree(buf);
        snprintf(err, errlen, "out of memory");
        return -1;
    }
    esp_elf_init(elf);
    elf_set_symbol_resolver(resolve_none);
#ifdef MOY_OS_UMODE
    uint32_t text_end, data_at;
    if (u_layout(buf, len, &text_end, &data_at) != 0) {
        moy_kfree(buf);
        moy_kfree(elf);
        snprintf(err, errlen, "refused: its program headers");
        return -1;
    }
    g_last = NULL;
#endif
    int r = esp_elf_relocate(elf, buf, len);
    moy_kfree(buf);
    if (r != 0) {
        esp_elf_deinit(elf);
        moy_kfree(elf);
        snprintf(err, errlen, "load: the module would not relocate (%d)", r);
        return -1;
    }
#ifdef MOY_OS_UMODE
    if (u_module(elf, text_end, data_at, m, err, errlen) != 0) {
        esp_elf_deinit(elf);
        moy_kfree(elf);
        return -1;
    }
#else
    esp_elf_request(elf, 0, 0, NULL);
#endif
    map_module(elf, pid, sha);
    g_load.read_us = t1 - t0;
    g_load.check_us = t2 - t1;
    g_load.reloc_us = moy_now_us() - t2;
    g_load.int_loaded = heap_caps_get_free_size(INTERNAL_CAPS);
    g_load.where = LOAD_RELOCATED;
    g_load.held = free_before - heap_caps_get_free_size(MALLOC_CAP_8BIT);
#ifdef ELF_XIP
    g_relocated++;
#endif
    m->entry = (moy_elf_entry_fn)(uintptr_t)elf->entry;
    m->loaded = elf;
    m->unload = unload;
    return 0;
}

static mp_obj_t result(int status, const char *err) {
    mp_obj_t out[2] = {
        mp_obj_new_int(status),
        status < 0 ? mp_obj_new_str(err, strlen(err)) : mp_const_none,
    };
    return mp_obj_new_tuple(2, out);
}

// A run's bytes (moy_app.run's answer) copied into `out`: `out`, or NULL for
// None, which serves the process no app calls.
static const moy_app_run_t *run_of(mp_obj_t o, moy_app_run_t *out) {
    if (o == mp_const_none) {
        return NULL;
    }
    mp_buffer_info_t b;
    mp_get_buffer_raise(o, &b, MP_BUFFER_READ);
    if (b.len != sizeof *out) {
        mp_raise_ValueError(MP_ERROR_TEXT("not a run"));
    }
    memcpy(out, b.buf, sizeof *out);
    return out;
}

static mp_obj_t mod_command(size_t n_args, const mp_obj_t *args) {
    (void)n_args;
    size_t argc;
    mp_obj_t *items;
    mp_obj_get_array(args[1], &argc, &items);
    size_t roots_n = 0;
    const char *roots = args[2] == mp_const_none ? NULL : mp_obj_str_get_data(args[2], &roots_n);
    uint32_t pid = (uint32_t)mp_obj_get_int(args[3]);
    const char *id = mp_obj_str_get_str(args[4]);
    uint32_t bg_pid = (uint32_t)mp_obj_get_int(args[5]);
    uint32_t budget = (uint32_t)mp_obj_get_int(args[6]);
    char err[ERR_MAX];
    err[0] = 0;
    moy_sh_t *s = moy_sh_running();
    if (s == NULL) {
        return result(MOY_OS_REFUSED, "needs a shell session");
    }
    uint32_t flags = n_args > 7 ? (uint32_t)mp_obj_get_int(args[7]) : 0u;
    moy_os_module_t m;
    if (load(args[0], flags, pid, &m, err, sizeof err) != 0) {
        return result(MOY_OS_REFUSED, err);
    }
    const char **argv = m_new(const char *, argc ? argc : 1);
    for (size_t i = 0; i < argc; i++) {
        argv[i] = mp_obj_str_get_str(items[i]);
    }
    moy_app_run_t run;
    const moy_app_run_t *rp = run_of(n_args > 8 ? args[8] : mp_const_none, &run);
    int status = moy_os_command(s, &m, NULL, (int)argc, argv, roots, pid, id, bg_pid, budget,
                                flags, rp, err, sizeof err);
    m_del(const char *, argv, argc ? argc : 1);
    return result(status, err);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_command_obj, 7, 9, mod_command);

static mp_obj_t mod_start(size_t n_args, const mp_obj_t *args) {
    (void)n_args;
    size_t argc;
    mp_obj_t *items;
    mp_obj_get_array(args[1], &argc, &items);
    size_t roots_n = 0;
    const char *roots = args[2] == mp_const_none ? NULL : mp_obj_str_get_data(args[2], &roots_n);
    uint32_t pid = (uint32_t)mp_obj_get_int(args[3]);
    const char *id = mp_obj_str_get_str(args[4]);
    uint32_t budget = (uint32_t)mp_obj_get_int(args[5]);
    char err[ERR_MAX];
    err[0] = 0;
    moy_sh_t *s = moy_sh_running();
    if (s == NULL) {
        return result(MOY_OS_REFUSED, "needs a shell session");
    }
    uint32_t flags = n_args > 6 ? (uint32_t)mp_obj_get_int(args[6]) : 0u;
    moy_os_module_t m;
    if (load(args[0], flags, pid, &m, err, sizeof err) != 0) {
        return result(MOY_OS_REFUSED, err);
    }
    const char **argv = m_new(const char *, argc ? argc : 1);
    for (size_t i = 0; i < argc; i++) {
        argv[i] = mp_obj_str_get_str(items[i]);
    }
    moy_app_run_t run;
    const moy_app_run_t *rp = run_of(n_args > 7 ? args[7] : mp_const_none, &run);
    int status = moy_os_command_start(s, &m, NULL, (int)argc, argv, roots, pid, id, 0, budget,
                                      flags, rp, err, sizeof err);
    m_del(const char *, argv, argc ? argc : 1);
    return result(status, err);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_start_obj, 6, 8, mod_start);

// The network's holder (moy_os_set_net): fn(pid, hold) on the VM's task, the
// one that serves a command's session.
MP_REGISTER_ROOT_POINTER(mp_obj_t moy_elf_net);

static void net_hook(void *ctx, uint32_t pid, int hold) {
    (void)ctx;
    mp_obj_t fn = MP_STATE_VM(moy_elf_net);
    if (fn == MP_OBJ_NULL || fn == mp_const_none) {
        return;
    }
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_call_function_2(fn, mp_obj_new_int(pid), mp_obj_new_int(hold));
        nlr_pop();
    }
}

static mp_obj_t mod_on_net(mp_obj_t fn) {
    MP_STATE_VM(moy_elf_net) = fn;
    moy_os_set_net(fn == mp_const_none ? NULL : net_hook, NULL);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_on_net_obj, mod_on_net);

static mp_obj_t mod_step(mp_obj_t pid, mp_obj_t max_ms) {
    return mp_obj_new_int(moy_os_command_step((uint32_t)mp_obj_get_int(pid),
                                              (uint32_t)mp_obj_get_int(max_ms) * 1000u));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_step_obj, mod_step);

// The loop's job (moy_loop.h) while a process left running at its end still
// runs (moy_os_late).
#pragma weak moy_loop_job
static bool late_job(void *arg) {
    (void)arg;
    return moy_os_late() > 0;
}

static void late_look(void) {
    if (moy_loop_job != NULL && moy_os_late() > 0) {
        (void)moy_loop_job(late_job, NULL);
    }
}

static mp_obj_t mod_cancel(mp_obj_t pid) {
    int code = moy_os_command_stop((uint32_t)mp_obj_get_int(pid));
    late_look();
    return mp_obj_new_int(code);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_cancel_obj, mod_cancel);

// The loop's job (moy_loop.h) while a service lives: the watchdog once a
// frame on the console's task (moy_os_watch), where no VM wake is due.
static bool watch_job(void *arg) {
    (void)arg;
    return moy_os_watch();
}

static mp_obj_t mod_service(size_t n_args, const mp_obj_t *args) {
    if (moy_loop_job != NULL && !moy_loop_job(watch_job, NULL)) {
        return mp_obj_new_str("no room for its watchdog", 24);
    }
    char err[ERR_MAX];
    uint32_t flags = n_args > 3 ? (uint32_t)mp_obj_get_int(args[3]) : 0u;
    moy_app_run_t run;
    const moy_app_run_t *rp = run_of(n_args > 4 ? args[4] : mp_const_none, &run);
    uint32_t pid = (uint32_t)mp_obj_get_int(args[1]);
    moy_os_module_t m;
    if (load(args[0], flags, pid, &m, err, sizeof err) != 0) {
        return mp_obj_new_str(err, strlen(err));
    }
    if (moy_os_service(&m, NULL, pid, mp_obj_str_get_str(args[2]),
                       rp, err, sizeof err) == NULL) {
        return mp_obj_new_str(err, strlen(err));
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_service_obj, 3, 5, mod_service);

// The speaker's render-ahead streams, where the image has them (moy_audio_snd.h).
uint32_t moy_audio_snd(int s, const uint8_t *pcm, uint32_t n);
#pragma weak moy_audio_snd

// game(path, pid, id, flags, w, h, run=None, depth=1, data=None, dir=None,
// writable=None, snd=0) -> None, or why it did not start: its screen w x h pixels
// of `depth` bytes, `data` the bytes its moy_game_data reads, `dir` its
// cart's folder and `writable` its "writable" entries NUL-joined, its files,
// `snd` the speaker's stream its snd writes (moy_audio.snd_open's id, 0 none)
// (moy_os_game).
static mp_obj_t mod_game(size_t n_args, const mp_obj_t *args) {
    char err[ERR_MAX];
    moy_app_run_t run;
    const moy_app_run_t *rp = run_of(n_args > 6 ? args[6] : mp_const_none, &run);
    moy_os_module_t m;
    if (load(args[0], (uint32_t)mp_obj_get_int(args[3]), (uint32_t)mp_obj_get_int(args[1]), &m, err, sizeof err) != 0) {
        return mp_obj_new_str(err, strlen(err));
    }
    int depth = n_args > 7 ? mp_obj_get_int(args[7]) : 1;
    mp_buffer_info_t data = { 0 };
    if (n_args > 8 && args[8] != mp_const_none) {
        mp_get_buffer_raise(args[8], &data, MP_BUFFER_READ);
    }
    const char *dir = n_args > 9 && args[9] != mp_const_none ? mp_obj_str_get_str(args[9]) : NULL;
    mp_buffer_info_t wr = { 0 };
    if (n_args > 10 && args[10] != mp_const_none) {
        mp_get_buffer_raise(args[10], &wr, MP_BUFFER_READ);
    }
    int sid = n_args > 11 && moy_audio_snd != NULL ? (int)mp_obj_get_int(args[11]) : 0;
    if (moy_os_game(&m, NULL, (uint32_t)mp_obj_get_int(args[1]), mp_obj_str_get_str(args[2]),
                    mp_obj_get_int(args[4]), mp_obj_get_int(args[5]), depth, rp, data.buf,
                    data.len, dir, wr.buf, wr.len, sid > 0 ? moy_audio_snd : NULL, sid, err, sizeof err)
            == NULL) {
        return mp_obj_new_str(err, strlen(err));
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_game_obj, 6, 12, mod_game);

// A game started with no VM (native/moy_kernel/moy_game_boot.c): the file at
// `path` read through the kernel's volumes, then admitted and started as
// game() does. 0, or -1 with the reason.
int moy_elf_game_k(const char *path, uint32_t flags, uint32_t pid, const char *id, int w, int h,
                   const void *data, size_t n, const char *dir, const char *writable, size_t wn,
                   int snd, char *err, size_t errlen) {
#ifdef MOY_OS_UMODE
    if (moy_u_ready() != 0) {
        snprintf(err, errlen, "refused: this console cannot isolate a module");
        return -1;
    }
#endif
    size_t free_before = heap_caps_get_free_size(MALLOC_CAP_8BIT);
    int64_t t0 = moy_now_us();
    moy_vol_t v;
    const char *rest;
    moy_vol_file_t *f = NULL;
    uint32_t size = 0;
    size_t got = 0;
    if (moy_vol_table_at(path, &v, &rest) != 0
        || moy_vol_open(&v, rest, MOY_VOL_READ, &f) != 0) {
        snprintf(err, errlen, "its module is not there");
        return -1;
    }
    uint8_t *buf = NULL;
    if (moy_vol_size(f, &size) == 0 && size > 0 && size <= FILE_MAX) {
        buf = file_block(size);
    }
    bool read = buf != NULL && moy_vol_read(f, buf, size, &got) == 0 && got == size;
    moy_vol_close(f);
    if (!read) {
        moy_kfree(buf);
        snprintf(err, errlen, buf == NULL ? "no room for its module" : "its module would not read");
        return -1;
    }
    // The path as the loader names it: a str that no heap holds.
    mp_obj_str_t name = { { &mp_type_str }, 0, strlen(path), (const byte *)path };
    moy_os_module_t m;
    memset(&m, 0, sizeof m);
    if (load_buf(MP_OBJ_FROM_PTR(&name), buf, size, flags, pid, &m, free_before, t0, err,
                 errlen) != 0) {
        return -1;
    }
    return moy_os_game(&m, NULL, pid, id, w, h, MOY_SCREEN_SLOT_MIXED, NULL, data, n, dir,
                       writable, wn, snd > 0 && moy_audio_snd != NULL ? moy_audio_snd : NULL,
                       snd, err, errlen) != NULL ? 0 : -1;
}

// game_sound(pid, out) -> the audio verbs game `pid` queued since the last
// ask, MOY_OS_SOUND_ROW int32 each into the array('i') `out` (moy_os_game_sound).
static mp_obj_t mod_game_sound(mp_obj_t pid, mp_obj_t out) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(out, &b, MP_BUFFER_WRITE);
    return MP_OBJ_NEW_SMALL_INT(moy_os_game_sound((uint32_t)mp_obj_get_int(pid),
                                                  (int32_t *)b.buf,
                                                  (int)(b.len / (MOY_OS_SOUND_ROW * sizeof(int32_t)))));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_game_sound_obj, mod_game_sound);

// game_snd(pid, s) -> 0, or -1: game `pid`'s snd into the speaker's stream `s`
// (moy_audio.snd_open's id, which the caller opened), or with `s` 0 nowhere
// (moy_os_game_snd).
static mp_obj_t mod_game_snd(mp_obj_t pid, mp_obj_t s) {
    int sid = (int)mp_obj_get_int(s);
    moy_os_snd_fn sink = sid > 0 && moy_audio_snd != NULL ? moy_audio_snd : NULL;
    return MP_OBJ_NEW_SMALL_INT(moy_os_game_snd((uint32_t)mp_obj_get_int(pid), sink,
                                                sink != NULL ? sid : 0));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_game_snd_obj, mod_game_snd);

// game_pmem(pid, out) -> 1 where game `pid`'s pmem moved since the last ask,
// its 256 cells into the array('i') `out`; 0 where not, -1 for no such game.
static mp_obj_t mod_game_pmem(mp_obj_t pid, mp_obj_t out) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(out, &b, MP_BUFFER_WRITE);
    if (b.len < 256 * sizeof(int32_t)) {
        mp_raise_ValueError(MP_ERROR_TEXT("pmem holds 256 cells"));
    }
    return MP_OBJ_NEW_SMALL_INT(moy_os_game_pmem((uint32_t)mp_obj_get_int(pid),
                                                 (int32_t *)b.buf));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_game_pmem_obj, mod_game_pmem);

// frame(pid, held, pressed, ms, max_us, words=None) -> moy_os_game_frame's
// answer; `words` an array('i') of the frame's input words.
static mp_obj_t mod_frame(size_t n_args, const mp_obj_t *args) {
    const int32_t *in = NULL;
    int n_in = 0;
    if (n_args > 5 && args[5] != mp_const_none) {
        mp_buffer_info_t b;
        mp_get_buffer_raise(args[5], &b, MP_BUFFER_READ);
        in = (const int32_t *)b.buf;
        n_in = (int)(b.len / sizeof(int32_t));
    }
    return MP_OBJ_NEW_SMALL_INT(moy_os_game_frame(
        (uint32_t)mp_obj_get_int(args[0]), (uint32_t)mp_obj_get_int(args[1]),
        (uint32_t)mp_obj_get_int(args[2]), (uint32_t)mp_obj_get_int(args[3]),
        (uint32_t)mp_obj_get_int(args[4]), in, n_in));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_frame_obj, 5, 6, mod_frame);

// serve(pid, max_us) -> moy_os_game_serve's answer.
static mp_obj_t mod_serve(mp_obj_t pid, mp_obj_t max_us) {
    return MP_OBJ_NEW_SMALL_INT(moy_os_game_serve((uint32_t)mp_obj_get_int(pid),
                                                  (uint32_t)mp_obj_get_int(max_us)));
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_serve_obj, mod_serve);

// screen(pid) -> a view of the game's frame for its life, or None.
static mp_obj_t mod_screen(mp_obj_t pid) {
    int w = 0, h = 0, depth = 1;
    const uint8_t *fb = moy_os_game_screen((uint32_t)mp_obj_get_int(pid), &w, &h, &depth);
    if (fb == NULL) {
        return mp_const_none;
    }
    return mp_obj_new_memoryview(BYTEARRAY_TYPECODE, (size_t)w * (size_t)h * (size_t)depth,
                                 (void *)fb);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_screen_obj, mod_screen);

// wire(pid, canvas, stride, wire64, swapped) -- the frame the game's screen
// holds written into `canvas` (RGB565 words, `stride` a row) in the wire
// order, indices through the console's 64 colours `wire64`
// (moy_screen_slot_wire): False with none.
static mp_obj_t mod_wire(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    mp_buffer_info_t d, p;
    mp_get_buffer_raise(a[1], &d, MP_BUFFER_WRITE);
    mp_get_buffer_raise(a[3], &p, MP_BUFFER_READ);
    uint32_t pid = (uint32_t)mp_obj_get_int(a[0]);
    int stride = mp_obj_get_int(a[2]);
    int w = 0, h = 0, depth = 0;
    if (moy_screen_slot_size(pid, &w, &h, &depth) != 0 || stride < w
            || d.len < 2u * ((size_t)stride * (size_t)(h - 1) + (size_t)w) || p.len < 128u) {
        return mp_const_false;
    }
    return mp_obj_new_bool(moy_screen_slot_wire(pid, (uint16_t *)d.buf, stride,
                                                (const uint16_t *)p.buf,
                                                mp_obj_is_true(a[4])) == 0);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_wire_obj, 5, 5, mod_wire);

// lut(pid, out, wire64, swapped) -> the kind of the frame the game's screen
// holds, its 256 wire colours in `out` (moy_screen_slot_lut); -1 for none.
static mp_obj_t mod_lut(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    mp_buffer_info_t o, p;
    mp_get_buffer_raise(a[1], &o, MP_BUFFER_WRITE);
    mp_get_buffer_raise(a[2], &p, MP_BUFFER_READ);
    if (o.len < 512u || p.len < 128u) {
        mp_raise_ValueError(MP_ERROR_TEXT("lut: 256 colours from 64"));
    }
    int k = moy_screen_slot_lut((uint32_t)mp_obj_get_int(a[0]), (uint16_t *)o.buf,
                                (const uint16_t *)p.buf, mp_obj_is_true(a[3]));
    return MP_OBJ_NEW_SMALL_INT(k < 0 ? -1 : k);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_lut_obj, 4, 4, mod_lut);

static mp_obj_t mod_game_stop(mp_obj_t pid) {
    int code = moy_os_game_stop((uint32_t)mp_obj_get_int(pid));
    late_look();
    return mp_obj_new_int(code);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_game_stop_obj, mod_game_stop);

static mp_obj_t mod_unsaved(void) {
    return mp_obj_new_bool(moy_os_unsaved());
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_unsaved_obj, mod_unsaved);

static mp_obj_t mod_reap(void) {
    uint32_t pids[MOY_OS_PROCS];
    int32_t codes[MOY_OS_PROCS];
    uint32_t n = moy_os_reap(pids, codes, MOY_OS_PROCS);
    late_look();
    mp_obj_t out = mp_obj_new_list(0, NULL);
    for (uint32_t i = 0; i < n; i++) {
        mp_obj_t t[2] = { mp_obj_new_int_from_uint(pids[i]), mp_obj_new_int(codes[i]) };
        mp_obj_list_append(out, mp_obj_new_tuple(2, t));
    }
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_reap_obj, mod_reap);

static mp_obj_t mod_stop(mp_obj_t pid) {
    int code = moy_os_stop((uint32_t)mp_obj_get_int(pid));
    late_look();
    return mp_obj_new_int(code);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_stop_obj, mod_stop);

static mp_obj_t mod_info(mp_obj_t pid) {
    moy_os_info_t i;
    if (moy_os_info((uint32_t)mp_obj_get_int(pid), &i) != 0) {
        return mp_const_none;
    }
    mp_obj_t c[MOY_OS_THREADS];
    for (uint32_t k = 0; k < MOY_OS_THREADS; k++) {
        uint32_t at = i.cores >> (2u * k) & 3u;
        c[k] = at == MOY_OS_CORE_NONE ? mp_const_none
               : MP_OBJ_NEW_SMALL_INT(at == MOY_OS_CORE_ANY ? -1 : (int)(at - MOY_OS_CORE_0));
    }
    mp_obj_t t[10] = {
        mp_obj_new_int_from_uint(i.threads), mp_obj_new_int_from_uint(i.handles),
        mp_obj_new_int_from_uint(i.wakes), mp_obj_new_int_from_uint(i.events),
        mp_obj_new_int_from_uint(i.mapped), mp_obj_new_int_from_uint(i.cpu_us),
        mp_obj_new_int_from_uint(i.to_rx), mp_obj_new_int_from_uint(i.to_rw),
        mp_obj_new_int_from_uint(i.cross), mp_obj_new_tuple(MOY_OS_THREADS, c),
    };
    return mp_obj_new_tuple(10, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_info_obj, mod_info);

static mp_obj_t mod_stats(void) {
    moy_os_stats_t s;
    moy_os_stats(&s);
    mp_obj_t t[4] = {
        mp_obj_new_int_from_uint(s.started), mp_obj_new_int_from_uint(s.swept),
        mp_obj_new_int_from_uint(s.killed), mp_obj_new_int_from_uint(s.leaked),
    };
    return mp_obj_new_tuple(4, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_stats_obj, mod_stats);

// mem() -> (internal free, largest, PSRAM free, largest, pages): `pages` the
// size from which a module's data and mappings are PSRAM's pages where no one
// block holds them (moy_os_u_take), 0 where each takes one block.
static mp_obj_t mod_mem(void) {
    mp_obj_t t[5] = {
        mp_obj_new_int_from_uint(heap_caps_get_free_size(INTERNAL_CAPS)),
        mp_obj_new_int_from_uint(heap_caps_get_largest_free_block(INTERNAL_CAPS)),
        mp_obj_new_int_from_uint(heap_caps_get_free_size(PSRAM_CAPS)),
        mp_obj_new_int_from_uint(heap_caps_get_largest_free_block(PSRAM_CAPS)),
#ifdef MOY_OS_UMODE
        mp_obj_new_int_from_uint((mp_uint_t)moy_pages_from()),
#else
        MP_OBJ_NEW_SMALL_INT(0),
#endif
    };
    return mp_obj_new_tuple(5, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_mem_obj, mod_mem);

// check() -> (heap intact, the least free stack in bytes of this task and of
// any native thread's kernel stack): what a test asks after each attack.
static mp_obj_t mod_check(void) {
    uint32_t low = moy_os_stack_low();
    mp_obj_t t[3] = {
        mp_obj_new_bool(heap_caps_check_integrity_all(true)),
        mp_obj_new_int_from_uint((uint32_t)uxTaskGetStackHighWaterMark(NULL)),
        low == UINT32_MAX ? mp_const_none : mp_obj_new_int_from_uint(low),
    };
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_check_obj, mod_check);

// load() -> (read_us, check_us, reloc_us, internal free before, internal
// free loaded, where, held): the last load's.
static mp_obj_t mod_load(void) {
    mp_obj_t t[7] = {
        mp_obj_new_int_from_ll(g_load.read_us), mp_obj_new_int_from_ll(g_load.check_us),
        mp_obj_new_int_from_ll(g_load.reloc_us), mp_obj_new_int_from_uint(g_load.int_before),
        mp_obj_new_int_from_uint(g_load.int_loaded), MP_OBJ_NEW_SMALL_INT(g_load.where),
        mp_obj_new_int_from_uint(g_load.held),
    };
    return mp_obj_new_tuple(7, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_load_obj, mod_load);

// area([on]) -> (on, in place, from a file, relocated): whether a module
// that runs in place runs from the code area (False: from its file's copy,
// a measurement's other half), and how many loads took each way since the
// boot; None where no module runs in place (an S3).
static mp_obj_t mod_area(size_t n_args, const mp_obj_t *args) {
#ifdef ELF_XIP
    if (n_args > 0) {
        g_area_off = !mp_obj_is_true(args[0]);
    }
    mp_obj_t t[4] = {
        mp_obj_new_bool(!g_area_off), mp_obj_new_int_from_uint(g_in_place),
        mp_obj_new_int_from_uint(g_from_file), mp_obj_new_int_from_uint(g_relocated),
    };
    return mp_obj_new_tuple(4, t);
#else
    (void)n_args, (void)args;
    return mp_const_none;
#endif
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(mod_area_obj, 0, 1, mod_area);

static mp_obj_t mod_faults(void) {
    moy_os_fault_t f[MOY_OS_FAULTS];
    uint32_t n = moy_os_faults(f, MOY_OS_FAULTS);
    mp_obj_t list = mp_obj_new_list(0, NULL);
    for (uint32_t i = 0; i < n; i++) {
        mp_obj_t t[5] = {
            mp_obj_new_int_from_uint(f[i].pid), mp_obj_new_str(f[i].name, strlen(f[i].name)),
            mp_obj_new_int_from_uint(f[i].cause), mp_obj_new_int_from_uint(f[i].pc),
            mp_obj_new_int_from_uint(f[i].addr),
        };
        mp_obj_list_append(list, mp_obj_new_tuple(5, t));
    }
    return list;
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_faults_obj, mod_faults);

static mp_obj_t mod_umode(void) {
#ifdef MOY_OS_UMODE
    if (moy_u_ready() != 0) {
        return mp_const_none;
    }
    mp_obj_t t[4] = {
        mp_obj_new_int_from_uint(RV_READ_CSR(pmpcfg0)), mp_obj_new_int_from_uint(RV_READ_CSR(pmpcfg1)),
        mp_obj_new_int_from_uint(RV_READ_CSR(pmpcfg2)), mp_obj_new_int_from_uint(RV_READ_CSR(pmpcfg3)),
    };
    return mp_obj_new_tuple(4, t);
#else
    return mp_const_none;
#endif
}
static MP_DEFINE_CONST_FUN_OBJ_0(mod_umode_obj, mod_umode);

// Whether a module's threads have the vector unit, its instructions those of
// a P4 before v3 (moy_umode.h, THE VECTOR UNIT).
#if defined(MOY_OS_UMODE) && MOY_U_VECTORS
#define MOD_VECTORS 1
#else
#define MOD_VECTORS 0
#endif

static const mp_rom_map_elem_t moy_elf_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_faults), MP_ROM_PTR(&mod_faults_obj) },
    { MP_ROM_QSTR(MP_QSTR_umode), MP_ROM_PTR(&mod_umode_obj) },
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_elf) },
    { MP_ROM_QSTR(MP_QSTR_CHIP), MP_ROM_QSTR(CHIP_QSTR) },
    { MP_ROM_QSTR(MP_QSTR_ROWS), MP_ROM_INT(MOY_OS_ROWS) },
    { MP_ROM_QSTR(MP_QSTR_VERSION), MP_ROM_INT(MOY_OS_VERSION) },
    { MP_ROM_QSTR(MP_QSTR_VECTORS), MP_ROM_INT(MOD_VECTORS) },
    { MP_ROM_QSTR(MP_QSTR_command), MP_ROM_PTR(&mod_command_obj) },
    { MP_ROM_QSTR(MP_QSTR_load), MP_ROM_PTR(&mod_load_obj) },
    { MP_ROM_QSTR(MP_QSTR_area), MP_ROM_PTR(&mod_area_obj) },
    { MP_ROM_QSTR(MP_QSTR_start), MP_ROM_PTR(&mod_start_obj) },
    { MP_ROM_QSTR(MP_QSTR_on_net), MP_ROM_PTR(&mod_on_net_obj) },
    { MP_ROM_QSTR(MP_QSTR_NET), MP_ROM_INT(MOY_OS_NET) },
    { MP_ROM_QSTR(MP_QSTR_UNSIGNED), MP_ROM_INT(MOY_OS_UNSIGNED) },
    { MP_ROM_QSTR(MP_QSTR_step), MP_ROM_PTR(&mod_step_obj) },
    { MP_ROM_QSTR(MP_QSTR_cancel), MP_ROM_PTR(&mod_cancel_obj) },
    { MP_ROM_QSTR(MP_QSTR_service), MP_ROM_PTR(&mod_service_obj) },
    { MP_ROM_QSTR(MP_QSTR_reap), MP_ROM_PTR(&mod_reap_obj) },
    { MP_ROM_QSTR(MP_QSTR_game), MP_ROM_PTR(&mod_game_obj) },
    { MP_ROM_QSTR(MP_QSTR_frame), MP_ROM_PTR(&mod_frame_obj) },
    { MP_ROM_QSTR(MP_QSTR_serve), MP_ROM_PTR(&mod_serve_obj) },
    { MP_ROM_QSTR(MP_QSTR_screen), MP_ROM_PTR(&mod_screen_obj) },
    { MP_ROM_QSTR(MP_QSTR_wire), MP_ROM_PTR(&mod_wire_obj) },
    { MP_ROM_QSTR(MP_QSTR_lut), MP_ROM_PTR(&mod_lut_obj) },
    { MP_ROM_QSTR(MP_QSTR_unsaved), MP_ROM_PTR(&mod_unsaved_obj) },
    { MP_ROM_QSTR(MP_QSTR_game_stop), MP_ROM_PTR(&mod_game_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_game_sound), MP_ROM_PTR(&mod_game_sound_obj) },
    { MP_ROM_QSTR(MP_QSTR_game_snd), MP_ROM_PTR(&mod_game_snd_obj) },
    { MP_ROM_QSTR(MP_QSTR_game_pmem), MP_ROM_PTR(&mod_game_pmem_obj) },
    { MP_ROM_QSTR(MP_QSTR_ENDED), MP_ROM_INT(MOY_OS_ENDED) },
    { MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_PTR(&mod_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_info), MP_ROM_PTR(&mod_info_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&mod_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_mem), MP_ROM_PTR(&mod_mem_obj) },
    { MP_ROM_QSTR(MP_QSTR_check), MP_ROM_PTR(&mod_check_obj) },
};
static MP_DEFINE_CONST_DICT(moy_elf_globals, moy_elf_globals_table);

const mp_obj_module_t moy_elf_user_cmodule = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&moy_elf_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_elf, moy_elf_user_cmodule);
