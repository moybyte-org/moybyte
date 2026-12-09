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
//   moy_xip.stop(handle): its block freed; the extent stays held until the reset
//   moy_xip.info(handle) -> (exec, data, block, block bytes, GOT bytes, s11,
//       start us, admit us)
//   moy_xip.block(handle) -> bytes: the block as filled (the host's tests)
//
// THE TABLE a module started here is bound to is the rows a driver has
// without the process model (moy_os.c, which a C3's image has no room for):
// `write` to 1 and 2 (the run's output), `moy_log` (the kernel's log, and the
// output), `__errno`; every other row answers -1 with errno ENOSYS, as a
// retired row does. A module runs on the calling task and makes no thread.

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
#include "moy_ota.h"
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

// What the native tier admits into the area: a module whose signature
// verifies, with no consent, that passes the loader's verdict and carries an
// in-place table its segments bound.
static const char *admit(const uint8_t *p, size_t n, moy_xip_t *x, char *err, size_t errlen) {
    size_t len = n;
    const char *bad = moy_ota_admit_module(p, n, MOY_ELF_SIG_SCHEME, CHIP, 0, NULL, 0, &len);
    if (bad != NULL) {
        return bad;
    }
    moy_elf_info_t info;
    if (moy_elf_check(p, len, MACHINE, MOY_OS_ROWS, 0, &info, err, errlen) != 0
        || moy_xip_parse(p, len, x, err, errlen) != 0) {
        return err;
    }
    return NULL;
}

bool moy_code_admit_elf(const uint8_t *p, size_t n) {
    moy_xip_t x;
    char err[ERR_MAX];
    return admit(p, n, &x, err, sizeof err) == NULL;
}

// -- the table ------------------------------------------------------------------------

static struct {
    char buf[OUT_MAX];
    size_t n;
} g_out;
static int g_errno;

static void out(const void *p, size_t n) {
    size_t room = sizeof g_out.buf - g_out.n;
    n = n < room ? n : room;
    memcpy(g_out.buf + g_out.n, p, n);
    g_out.n += n;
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

static struct {
    moy_os_table_t head;
    void *fn[MOY_OS_ROWS];
} g_table;

static void table_make(void) {
    if (g_table.head.rows != 0) {
        return;
    }
    for (uint32_t i = 0; i < MOY_OS_ROWS; i++) {
        g_table.fn[i] = (void *)row_none;
    }
    g_table.fn[MOY_OS_ROW_write] = (void *)row_write;
    g_table.fn[MOY_OS_ROW_moy_log] = (void *)row_log;
    g_table.fn[MOY_OS_ROW___errno] = (void *)row_errno;
    g_table.head.version = MOY_OS_VERSION;
    g_table.head.rows = MOY_OS_ROWS;
}

// -- the handles ----------------------------------------------------------------------

typedef struct {
    bool used;
    moy_xip_t x;
    void *raw;                              // the allocation; block is it aligned
    uint8_t *block;
    size_t bytes, got;
    uintptr_t exec, data, s11;
    uint32_t start_us, admit_us;
} xip_t;

static xip_t g_xip[HANDLES];

static xip_t *handle(mp_obj_t h) {
    mp_int_t i = mp_obj_get_int(h);
    if (i < 0 || i >= HANDLES || !g_xip[i].used) {
        mp_raise_ValueError(MP_ERROR_TEXT("no such module"));
    }
    return &g_xip[i];
}

static mp_obj_t mod_start(mp_obj_t at_in) {
    uint32_t at = (uint32_t)mp_obj_get_int(at_in);
    int slot = -1;
    for (int i = 0; i < HANDLES && slot < 0; i++) {
        slot = g_xip[i].used ? -1 : i;
    }
    if (slot < 0) {
        mp_raise_OSError(MP_EBUSY);
    }
    xip_t *m = &g_xip[slot];
    memset(m, 0, sizeof *m);
    int64_t t0 = moy_now_us();
    const uint8_t *p;
    size_t n;
    if (!moy_code_elf(at, &p, &n, &m->exec)) {
        mp_raise_OSError(MP_ENOENT);
    }
    char err[ERR_MAX];
    if (admit(p, n, &m->x, err, sizeof err) != NULL) {
        mp_raise_OSError(MP_EACCES);
    }
    int64_t t1 = moy_now_us();
    m->data = (uintptr_t)p;
    m->bytes = moy_xip_block(&m->x, &m->got);
    m->raw = moy_kalloc(m->bytes + m->x.align, MOY_KMEM_INTERNAL);
    if (m->raw == NULL) {
        mp_raise_OSError(MP_ENOMEM);
    }
    m->block = (uint8_t *)(((uintptr_t)m->raw + m->x.align - 1) & ~(uintptr_t)(m->x.align - 1));
    // a host executes nothing: its addresses are the bytes' own, for a test
    // to read the table it would run by
    uintptr_t exec = m->exec != 0 ? m->exec : m->data;
    m->s11 = moy_xip_fill(&m->x, m->block, exec, m->data);
    m->used = true;
    table_make();
#if defined(__riscv)
    if (m->exec != 0) {
        uint32_t ni;
        const uint32_t *init = moy_xip_inits(&m->x, m->s11, &ni);
        for (uint32_t i = 0; i < ni; i++) {
            moy_xip_call(m->s11, init[i], 0, 0, 0, 0, 0);
        }
        // the SDK's entry with the table and BIND (sdk/src/moyos_crt.c)
        moy_xip_call(m->s11, m->exec + m->x.entry, (uintptr_t)&g_table, 0, 0, 0, 0);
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
    g_out.n = 0;
    mp_obj_t status = mp_const_none;
#if defined(__riscv)
    if (m->exec != 0) {
        int code = moy_xip_call(m->s11, m->exec + m->x.entry, (uintptr_t)&g_table,
                                1 /* MOY_ELF_OP_MAIN */, argc, (uintptr_t)argv, 0);
        status = mp_obj_new_int(code);
    }
#else
    (void)m, (void)argv;
#endif
    mp_obj_t t[2] = { status, mp_obj_new_bytes((const uint8_t *)g_out.buf, g_out.n) };
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_2(mod_main_obj, mod_main);

static mp_obj_t mod_stop(mp_obj_t h) {
    xip_t *m = handle(h);
    moy_kfree(m->raw);
    memset(m, 0, sizeof *m);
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
