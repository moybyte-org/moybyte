// The S3's elf_loader (native/moy_elf/elf_loader) built for the host, for
// tests/test_elf_loader_place.py: loads the module named, its memory below
// 4 GB so a 32-bit word holds an address, and prints where each section went
// ("sec INDEX VADDR SIZE ADDR") and what each word of `.rela.dyn` holds after
// it ("word VADDR VALUE"), or "failed CODE".
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>

#include "esp_elf.h"
#include "private/elf_platform.h"

#define CODE_BUS 0x40000000u            // what the S3 adds to an address of the code's

static size_t room = SIZE_MAX;          // the largest block the heap gives

void *esp_elf_malloc(uint32_t n, bool exec) {
    (void)exec;
    if (n > room) {
        return NULL;
    }
    size_t *p = mmap(NULL, n + 64, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_32BIT, -1, 0);
    if (p == MAP_FAILED) {
        return NULL;
    }
    memset(p, 0xA5, n + 64);
    *p = n + 64;
    return (char *)p + 32;              // not a page's start, as a heap's block is not
}

void esp_elf_free(void *p) {
    if (p != NULL) {
        munmap((char *)p - 32, *(size_t *)((char *)p - 32));
    }
}

uintptr_t elf_remap_text(esp_elf_t *elf, uintptr_t a) {
    const esp_elf_sec_t *t = &elf->sec[ELF_SEC_TEXT];
    return a >= t->addr && a < t->addr + t->size ? a + CODE_BUS : a;
}

int esp_elf_arch_flush(esp_elf_t *elf) {
    (void)elf;
    return 0;
}

uintptr_t elf_find_sym_default(const char *name) {
    (void)name;
    return 0;
}

int main(int argc, char **argv) {
    FILE *f = fopen(argv[1], "rb");
    static uint8_t file[1 << 20];
    size_t n = f != NULL ? fread(file, 1, sizeof file, f) : 0;
    room = argc > 2 ? strtoul(argv[2], NULL, 0) : room;
    static esp_elf_t elf;
    esp_elf_init(&elf);
    int r = esp_elf_relocate(&elf, file, n);
    if (r != 0) {
        printf("failed %d\n", r);
        return 0;
    }
    for (int i = 0; i < ELF_SECS; i++) {
        if (elf.sec[i].size) {
            printf("sec %d 0x%lx 0x%lx 0x%lx\n", i, (long)elf.sec[i].v_addr, (long)elf.sec[i].size,
                   (long)elf.sec[i].addr);
        }
    }
    const elf32_hdr_t *h = (const elf32_hdr_t *)file;
    const elf32_shdr_t *s = (const elf32_shdr_t *)(file + h->shoff);
    for (int i = 0; i < h->shnum; i++) {
        for (uint32_t k = 0; s[i].type == SHT_RELA && k < s[i].size / sizeof(elf32_rela_t); k++) {
            uint32_t at = ((const elf32_rela_t *)(file + s[i].offset))[k].offset;
            for (int j = 0; j < ELF_SECS; j++) {
                if (elf.sec[j].size && at >= elf.sec[j].v_addr && at - elf.sec[j].v_addr < elf.sec[j].size) {
                    printf("word 0x%x 0x%x\n", at, *(uint32_t *)(elf.sec[j].addr + at - elf.sec[j].v_addr));
                }
            }
        }
    }
    esp_elf_deinit(&elf);
    return 0;
}
