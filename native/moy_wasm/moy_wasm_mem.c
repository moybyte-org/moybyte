// moy_wasm_mem: a cart's linear memory made of PSRAM pages
// (native/moy_pages/moy_pages.h), so a heap cut into pieces still gives a
// big cart its memory while the pieces add up, and a memory.grow maps more
// pages after it rather than copying it into one bigger block.
//
// The runtime asks its platform for a linear memory through os_mmap with no
// access (MMAP_PROT_NONE, wasm_memory.c's wasm_mremap_linear_memory: the one
// such call this build makes), grows it through os_mremap and frees it
// through os_munmap. The link wraps the three (micropython.cmake), so the
// vendored runtime is not edited: a request of MOY_PAGES_MIN or more with no
// access is pages, everything else, the loader's text and data included, is
// the platform's own. A board with no window, or a window with no room,
// gets the platform's block, as before.

#include <string.h>

#include "platform_api_vmcore.h"

#include "moy_pages.h"

void *__real_os_mmap(void *hint, size_t size, int prot, int flags, os_file_handle file);
void *__real_os_mremap(void *old_addr, size_t old_size, size_t new_size);
void __real_os_munmap(void *addr, size_t size);

void *__wrap_os_mmap(void *hint, size_t size, int prot, int flags, os_file_handle file)
{
    if (prot == MMAP_PROT_NONE) {
        void *p = moy_pages_alloc(size);
        if (p != NULL) {
            memset(p, 0, size);
            return p;
        }
    }
    return __real_os_mmap(hint, size, prot, flags, file);
}

void __wrap_os_munmap(void *addr, size_t size)
{
    if (!moy_pages_free(addr)) {
        __real_os_munmap(addr, size);
    }
}

// The new bytes read zero, as the platform's copy into a fresh mapping
// leaves them.
void *__wrap_os_mremap(void *old_addr, size_t old_size, size_t new_size)
{
    if (moy_pages_grow(old_addr, new_size)) {
        if (new_size > old_size) {
            memset((char *)old_addr + old_size, 0, new_size - old_size);
        }
        return old_addr;
    }
    if (!moy_pages_owns(old_addr) && !moy_pages_wants(new_size)) {
        return __real_os_mremap(old_addr, old_size, new_size);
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
