// moy_xip: a C module run in place from the code area (moy_xip.h), and the
// native tier's admission of one into it (moy_code_admit_elf).
//
//   moy_code.put_file(moy_code.ELF, key, sig, path) -> offset: the install,
//       committed only when moy_code_admit_elf passes the module where the
//       writer put it (moy_code.h)
//   moy_xip.start(at) -> handle: the extent's module admitted again where it
//       lies, its block taken and filled, its constructors run and its entry
//       bound (BIND) on a board; OSError ENOENT for no such ELF extent, EACCES
//       for one the admission refuses, ENOMEM for no RAM
//   moy_xip.main(handle, argv) -> (status, output): its main run on this task,
//       what it wrote to fd 1 and 2 and logged; a host runs nothing (status None)
//   moy_xip.stop(handle): its block freed and its use of the extent given back
//       (moy_code_done): an extent no run uses is the cache an install's
//       eviction may take
//   moy_xip.info(handle) -> (exec, data, block, block bytes, GOT bytes, s11,
//       start us, admit us)
//   moy_xip.block(handle) -> bytes: the block as filled (the host's tests)
//
// THE TABLE a module started here is bound to is the rows a driver has
// without the process model (moy_os.c, which a C3's image has no room for):
// `write` to 1 and 2 (the run's output), `moy_log` (the kernel's log, and the
// output), `__errno`; every other row answers -1 with errno ENOSYS, as a
// retired row does. A module runs on the calling task and makes no thread.
//
// THE STATE (the handles, the table and the run's output) is one internal
// block made at the first start and freed with the last stop: on a C3 it
// would be 1.5 KB of .bss, internal RAM an idle board keeps for no module
// (its services' start charges that RAM, device/zero_svc.py's `room`).

#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "py/obj.h"
#include "py/runtime.h"
#include "py/mperrno.h"

#include "moy_code.h"
#include "moy_elf.h"
#include "moy_kmem.h"
#include "moy_log.h"
#include "moy_os_table.h"
#include "moy_platform.h"
#include "moy_xip.h"

#if defined(CONFIG_IDF_TARGET_ESP32S3)
#define CHIP "esp32s3"
#define MACHINE MOY_ELF_EM_XTENSA
#elif defined(CONFIG_IDF_TARGET_ESP32P4)
#define CHIP "esp32p4"
#define MACHINE MOY_ELF_EM_RISCV
#else
// The C3, and a host, which reads a C3's modules and runs none.
#define CHIP "esp32c3"
#define MACHINE MOY_ELF_EM_RISCV
#endif

#define HANDLES 4
#define OUT_MAX 512
#define ERR_MAX 120

static const char *admit(const uint8_t *p, size_t n, moy_xip_t *x, char *err, size_t errlen) {
    return moy_xip_admit(p, n, CHIP, MACHINE, x, err, errlen);
}

bool moy_code_admit_elf(const uint8_t *p, size_t n) {
    moy_xip_t x;
    char err[ERR_MAX];
    return admit(p, n, &x, err, sizeof err) == NULL;
}

// -- the table ------------------------------------------------------------------------

typedef struct {
    char buf[OUT_MAX];
    size_t n;
} out_t;

typedef struct {
    moy_os_table_t head;
    void *fn[MOY_OS_ROWS];
} table_t;

typedef struct {
    bool used;
    moy_xip_t x;
    void *raw;                              // the allocation; block is it aligned
    uint8_t *block;
    size_t bytes, got;
    uintptr_t exec, data, s11;
    uint32_t start_us, admit_us;
} xip_t;

static struct state {
    xip_t h[HANDLES];
    table_t table;
    out_t out;
} *S;
static int g_errno;

static void out(const void *p, size_t n) {
    out_t *o = &S->out;
    size_t room = sizeof o->buf - o->n;
    n = n < room ? n : room;
    memcpy(o->buf + o->n, p, n);
    o->n += n;
}

static long row_write(int fd, const void *buf, size_t n) {
    if (fd != 1 && fd != 2) {
        g_errno = EBADF;
        return -1;
    }
    out(buf, n);
    return (long)n;
}

static int row_log(int level, const char *text) {
    moy_log_say(level, 0, "%s", text);
    out("<", 1);
    out(text, strlen(text));
    out(">", 1);
    return 0;
}

static int *row_errno(void) {
    return &g_errno;
}

static long row_none(void) {
    g_errno = ENOSYS;
    return -1;
}

// THE STATE made, its table filled; false where there is no RAM for it.
static bool state_make(void) {
    if (S != NULL) {
        return true;
    }
    S = moy_kalloc(sizeof *S, MOY_LIFE_KEPT, MOY_KMEM_INTERNAL | MOY_KMEM_ZERO);
    if (S == NULL) {
        return false;
    }
    table_t *t = &S->table;
    for (uint32_t i = 0; i < MOY_OS_ROWS; i++) {
        t->fn[i] = (void *)row_none;
    }
    t->fn[MOY_OS_ROW_write] = (void *)row_write;
    t->fn[MOY_OS_ROW_moy_log] = (void *)row_log;
    t->fn[MOY_OS_ROW___errno] = (void *)row_errno;
    t->head.version = MOY_OS_VERSION;
    t->head.rows = MOY_OS_ROWS;
    return true;
}

// -- the handles ----------------------------------------------------------------------

static xip_t *handle(mp_obj_t h) {
    mp_int_t i = mp_obj_get_int(h);
    if (S == NULL || i < 0 || i >= HANDLES || !S->h[i].used) {
        mp_raise_ValueError(MP_ERROR_TEXT("no such module"));
    }
    return &S->h[i];
}

// The handle let go: its block freed and its use of the extent given back
// (moy_code_done), whether its start failed or its module stops; THE STATE
// freed with the last.
static void drop(xip_t *m) {
    if (m->data != 0) {
        moy_code_done((const uint8_t *)m->data);
    }
    moy_kfree(m->raw);
    memset(m, 0, sizeof *m);
    for (int i = 0; i < HANDLES; i++) {
        if (S->h[i].used) {
            return;
        }
    }
    moy_kfree(S);
    S = NULL;
}

static mp_obj_t mod_start(mp_obj_t at_in) {
    uint32_t at = (uint32_t)mp_obj_get_int(at_in);
    if (!state_make()) {
        mp_raise_OSError(MP_ENOMEM);
    }
    int slot = -1;
    for (int i = 0; i < HANDLES && slot < 0; i++) {
        slot = S->h[i].used ? -1 : i;
    }
    if (slot < 0) {
        mp_raise_OSError(MP_EBUSY);
    }
    xip_t *m = &S->h[slot];
    memset(m, 0, sizeof *m);
    int64_t t0 = moy_now_us();
    const uint8_t *p;
    size_t n;
    if (!moy_code_elf(at, &p, &n, &m->exec)) {
        drop(m);
        mp_raise_OSError(MP_ENOENT);
    }
    m->data = (uintptr_t)p;             // the run's use of the extent, which drop() gives back
    char err[ERR_MAX];
    int refused = admit(p, n, &m->x, err, sizeof err) != NULL ? MP_EACCES : 0;
    int64_t t1 = moy_now_us();
    if (refused == 0) {
        m->bytes = moy_xip_block(&m->x, &m->got);
        m->raw = moy_kalloc(m->bytes + m->x.align, MOY_LIFE_KEPT, MOY_KMEM_INTERNAL);
        refused = m->raw == NULL ? MP_ENOMEM : 0;
    }
    if (refused != 0) {
        drop(m);
        mp_raise_OSError(refused);
    }
    m->block = (uint8_t *)(((uintptr_t)m->raw + m->x.align - 1) & ~(uintptr_t)(m->x.align - 1));
    // a host executes nothing: its addresses are the bytes' own, for a test
    // to read the table it would run by
    uintptr_t exec = m->exec != 0 ? m->exec : m->data;
    m->s11 = moy_xip_fill(&m->x, m->block, exec, m->data);
    m->used = true;
#if defined(__riscv)
    if (m->exec != 0) {
        uint32_t ni;
        const uint32_t *init = moy_xip_inits(&m->x, m->s11, &ni);
        for (uint32_t i = 0; i < ni; i++) {
            moy_xip_call(m->s11, init[i], 0, 0, 0, 0, 0);
        }
        // the SDK's entry with the table and BIND (sdk/src/moyos_crt.c)
        moy_xip_call(m->s11, m->exec + m->x.entry, (uintptr_t)&S->table, 0, 0, 0, 0);
    }
#endif
    m->start_us = (uint32_t)(moy_now_us() - t0);
    m->admit_us = (uint32_t)(t1 - t0);
    return MP_OBJ_NEW_SMALL_INT(slot);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_start_obj, mod_start);

static mp_obj_t mod_main(mp_obj_t h, mp_obj_t args) {
    xip_t *m = handle(h);
    size_t argc;
    mp_obj_t *items;
    mp_obj_get_array(args, &argc, &items);
    if (argc > 8) {
        mp_raise_ValueError(MP_ERROR_TEXT("too many arguments"));
    }
    char *argv[9];
    for (size_t i = 0; i < argc; i++) {
        argv[i] = (char *)mp_obj_str_get_str(items[i]);
    }
    argv[argc] = NULL;
    S->out.n = 0;
    mp_obj_t status = mp_const_none;
#if defined(__riscv)
    if (m->exec != 0) {
        int code = moy_xip_call(m->s11, m->exec + m->x.entry, (uintptr_t)&S->table,
                                1 /* MOY_ELF_OP_MAIN */, argc, (uintptr_t)argv, 0);
        status = mp_obj_new_int(code);
    }
#else
    (void)m, (void)argv;
#endif
    mp_obj_t t[2] = { status, mp_obj_new_bytes((const uint8_t *)S->out.buf, S->out.n) };
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_main_obj, mod_main);

static mp_obj_t mod_stop(mp_obj_t h) {
    drop(handle(h));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_stop_obj, mod_stop);

static mp_obj_t mod_info(mp_obj_t h) {
    xip_t *m = handle(h);
    mp_obj_t t[8] = {
        mp_obj_new_int_from_uint((mp_uint_t)m->exec), mp_obj_new_int_from_uint((mp_uint_t)m->data),
        mp_obj_new_int_from_uint((mp_uint_t)(uintptr_t)m->block),
        mp_obj_new_int_from_uint(m->bytes), mp_obj_new_int_from_uint(m->got),
        mp_obj_new_int_from_uint((mp_uint_t)m->s11),
        mp_obj_new_int_from_uint(m->start_us), mp_obj_new_int_from_uint(m->admit_us),
    };
    return mp_obj_new_tuple(8, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_info_obj, mod_info);

static mp_obj_t mod_block(mp_obj_t h) {
    xip_t *m = handle(h);
    return mp_obj_new_bytes(m->block, m->bytes);
}
static MP_DEFINE_CONST_FUN_OBJ_1(mod_block_obj, mod_block);

static const mp_rom_map_elem_t moy_xip_globals_table[] = {
    {MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_xip)},
    {MP_ROM_QSTR(MP_QSTR_start), MP_ROM_PTR(&mod_start_obj)},
    {MP_ROM_QSTR(MP_QSTR_main), MP_ROM_PTR(&mod_main_obj)},
    {MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_PTR(&mod_stop_obj)},
    {MP_ROM_QSTR(MP_QSTR_info), MP_ROM_PTR(&mod_info_obj)},
    {MP_ROM_QSTR(MP_QSTR_block), MP_ROM_PTR(&mod_block_obj)},
};
static MP_DEFINE_CONST_DICT(moy_xip_globals, moy_xip_globals_table);

const mp_obj_module_t moy_xip_module = {
    .base = {&mp_type_module},
    .globals = (mp_obj_dict_t *)&moy_xip_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_xip, moy_xip_module);
