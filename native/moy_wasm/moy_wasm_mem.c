// moy_wasm_mem: a cart's linear memory where the heap has no one block for
// it is PSRAM pages (native/moy_pages/moy_pages.h), so a heap cut into
// pieces still gives a big cart its memory while the pieces add up, and a
// memory.grow of a memory in pages maps more pages after it rather than
// copying it into one bigger block.
//
// The heap's own block comes first: a cart's frame measured slower with its
// memory in pages than in one heap block (Doom on the Waveshare P4, #363), so
// pages are what a cart gets when the heap cannot give it the block, never
// instead of it.
//
// The runtime asks its platform for a linear memory through os_mmap with no
// access (MMAP_PROT_NONE, wasm_memory.c's wasm_mremap_linear_memory: the one
// such call this build makes), grows it through os_mremap and frees it
// through os_munmap. The link wraps the three (micropython.cmake), so the
// vendored runtime is not edited: a request with no access that the platform
// cannot serve is pages where it is MOY_PAGES_MIN or more; everything else,
// the loader's text and data included, is the platform's own.
//
// Every block the platform makes for itself -- the loader's text and data,
// a linear memory's mapping, the exec env's guard page, os_malloc's -- comes
// from moy_kalloc through the fork's allocator hook (os_espidf_alloc,
// platform_internal.h), as a run's: the runtime makes them for a module and
// gives them back when it unloads it, so the kernel books them and its check
// that no run's block outlives the run covers them
// (native/moy_kernel/memory_lifetimes_2026-12.md, section 6). Every board that
// takes this module has PSRAM, where text maps from PSRAM too; an internal
// executable block is refused (heap caps no kernel flag names).
//
// A linear memory past what the run reserved -- a memory.grow past its
// declared memory, or the memory of a run that declares none -- is growth
// nobody declared: where neither the heap nor the pages can give it, its
// shortfall is posted to the VM's task (native/moy_kernel/moy_mem.h, THE
// SHORTFALL), which drops caches for it, and it is asked once more.

#include <string.h>

#include "platform_api_vmcore.h"

#include "esp_heap_caps.h"

#include "moy_kmem.h"
#include "moy_mem.h"
#include "moy_pages.h"

static bool platform_flags(uint32_t caps, unsigned *flags)
{
    if (caps & MALLOC_CAP_SPIRAM) {
        *flags = MOY_KMEM_PSRAM;
        return true;
    }
    *flags = MOY_KMEM_LIBC;
    return (caps & MALLOC_CAP_EXEC) == 0u;
}

void *os_espidf_alloc(size_t size, uint32_t caps)
{
    unsigned flags;
    return platform_flags(caps, &flags) ? moy_kalloc(size, MOY_LIFE_RUN, flags) : NULL;
}

void *os_espidf_realloc(void *ptr, size_t size, uint32_t caps)
{
    unsigned flags;
    return platform_flags(caps, &flags) ? moy_krealloc(ptr, size, MOY_LIFE_RUN, flags) : NULL;
}

void os_espidf_free(void *ptr)
{
    moy_kfree(ptr);
}

void *__real_os_mmap(void *hint, size_t size, int prot, int flags, os_file_handle file);
void __real_os_munmap(void *addr, size_t size);

static void *memory_map(void *hint, size_t size, int prot, int flags, os_file_handle file)
{
    void *p = __real_os_mmap(hint, size, prot, flags, file);
    if (p == NULL && prot == MMAP_PROT_NONE) {
        p = moy_pages_alloc(size);
        if (p != NULL) {
            memset(p, 0, size);
        }
    }
    return p;
}

void *__wrap_os_mmap(void *hint, size_t size, int prot, int flags, os_file_handle file)
{
    void *p = memory_map(hint, size, prot, flags, file);
    if (p == NULL && prot == MMAP_PROT_NONE) {
        size_t from = moy_pages_from();
        if (from != 0u && size >= from ? moy_mem_post_pages(size) : moy_mem_post(size, size)) {
            p = memory_map(hint, size, prot, flags, file);
        }
    }
    return p;
}

void __wrap_os_munmap(void *addr, size_t size)
{
    if (!moy_pages_free(addr)) {
        __real_os_munmap(addr, size);
    }
}

// A memory in pages grows where it stands when the window has the pages
// after it; else the memory moves to a new block, the heap's or pages, as
// the platform's own grow moves it. The new bytes read zero.
void *__wrap_os_mremap(void *old_addr, size_t old_size, size_t new_size)
{
    if (moy_pages_grow(old_addr, new_size)) {
        if (new_size > old_size) {
            memset((char *)old_addr + old_size, 0, new_size - old_size);
        }
        return old_addr;
    }
    void *p = __wrap_os_mmap(NULL, new_size, MMAP_PROT_NONE, MMAP_MAP_NONE,
                             os_get_invalid_handle());
    if (p == NULL) {
        return NULL;
    }
    memcpy(p, old_addr, old_size < new_size ? old_size : new_size);
    __wrap_os_munmap(old_addr, old_size);
    return p;
}
