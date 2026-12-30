// moy_usb's MicroPython binding: the `usb` device API's driver (moy_usb.h) as
// the module `moy_usb`, the names runtime/host/moy_usb.py gives CPython. A
// refusal is a negative errno, which the face (runtime/system/dev_usb.py)
// raises.
//
//   open(owner) close(owner) sweep(owner) owner() present() source() count()
//   console(on) -> 0 | -errno  console_on() mice()  pads() -> mask  keyboards()
//   dev_port() -> bool  vbus() -> True | False | None (no switch)
//   hid_map(i) -> (addr, iface, bytes) | None  inject(addr, iface, buf, hold_ms)
//   port_yield() -> 0 | -errno  port_resume()  trace(level)  stats() -> (11 counts)
//   stats_clear()  bench(hz, n, dx)
//   device(i) -> (addr, cls, kind, iface_class, vid, pid, name) | None
//   report(owner, addr, buf) -> n  serial(owner, addr, baud)
//   write(owner, addr, buf)  read(owner, addr, buf) -> n
//   sim(on) sim_dev_port(on) sim_attach(addr, cls, kind, vid, pid, name) sim_detach(addr)
//   sim_in(addr, buf) sim_out(addr) -> (bytes, baud) reset()
//   sim_hid(addr, iface, kind, map) -> what the console reads  sim_hid_in(addr, iface, buf)

#include <string.h>

#include "py/runtime.h"

#include "moy_usb.h"

static uint32_t u32(mp_obj_t o) {
    return (uint32_t)mp_obj_get_int(o);
}

static mp_obj_t rc(int r) {
    return MP_OBJ_NEW_SMALL_INT(r);
}

#define ONE(name, expr) \
    static mp_obj_t usb_##name(mp_obj_t a) { return expr; } \
    static MP_DEFINE_CONST_FUN_OBJ_1(usb_##name##_obj, usb_##name);
#define NONE(name, expr) \
    static mp_obj_t usb_##name(void) { return expr; } \
    static MP_DEFINE_CONST_FUN_OBJ_0(usb_##name##_obj, usb_##name);

ONE(open, rc(moy_usb_open(u32(a))))
ONE(close, rc(moy_usb_close(u32(a))))
ONE(sweep, rc((int)moy_usb_sweep(u32(a))))
NONE(owner, mp_obj_new_int_from_uint(moy_usb_owner()))
NONE(present, mp_obj_new_bool(moy_usb_present()))
NONE(source, mp_obj_new_int_from_uint(moy_usb_source()))
NONE(count, mp_obj_new_int_from_uint(moy_usb_count()))
NONE(bus, mp_obj_new_int_from_uint(moy_usb_bus()))
// Off waits, on an S3, for the host's tasks to uninstall the library, which
// take no lock of the VM's.
static mp_obj_t usb_console(mp_obj_t a) {
    if (mp_obj_is_true(a)) {
        return rc(moy_usb_console(1));
    }
    MP_THREAD_GIL_EXIT();
    int r = moy_usb_console(0);
    MP_THREAD_GIL_ENTER();
    return rc(r);
}
static MP_DEFINE_CONST_FUN_OBJ_1(usb_console_obj, usb_console);
NONE(dev_port, mp_obj_new_bool(moy_usb_dev_port()))

static mp_obj_t usb_vbus(void) {
    int v = moy_usb_vbus();
    return v < 0 ? mp_const_none : mp_obj_new_bool(v);
}
static MP_DEFINE_CONST_FUN_OBJ_0(usb_vbus_obj, usb_vbus);
NONE(console_on, mp_obj_new_bool(moy_usb_console_on()))
NONE(mice, mp_obj_new_int_from_uint(moy_usb_hidin_mice()))
NONE(pads, MP_OBJ_NEW_SMALL_INT(moy_usb_pads()))
NONE(keyboards, MP_OBJ_NEW_SMALL_INT(moy_usb_keyboards()))

static mp_obj_t usb_hid_map(mp_obj_t i) {
    uint8_t addr, iface, d[MOY_USB_MAP_KEEP];
    int n = moy_usb_hid_map((int)mp_obj_get_int(i), &addr, &iface, d, sizeof(d));
    if (n < 0) {
        return mp_const_none;
    }
    mp_obj_t t[3] = { MP_OBJ_NEW_SMALL_INT(addr), MP_OBJ_NEW_SMALL_INT(iface),
                      mp_obj_new_bytes(d, (size_t)n < sizeof(d) ? (size_t)n : sizeof(d)) };
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(usb_hid_map_obj, usb_hid_map);

static mp_obj_t usb_inject(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    mp_buffer_info_t b;
    mp_get_buffer_raise(a[2], &b, MP_BUFFER_READ);
    return rc(moy_usb_inject((uint8_t)u32(a[0]), (uint8_t)u32(a[1]), b.buf, b.len, u32(a[3])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(usb_inject_obj, 4, 4, usb_inject);
NONE(port_yield, rc(moy_usb_yield()))

static mp_obj_t usb_stats(void) {
    mp_obj_t t[MOY_USB_STATS];
    for (int i = 0; i < MOY_USB_STATS; i++) {
        t[i] = mp_obj_new_int_from_uint(moy_usb_hidin_stat(i));
    }
    return mp_obj_new_tuple(MOY_USB_STATS, t);
}
static MP_DEFINE_CONST_FUN_OBJ_0(usb_stats_obj, usb_stats);

static mp_obj_t usb_stats_clear(void) {
    moy_usb_hidin_stats_clear();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(usb_stats_clear_obj, usb_stats_clear);

// bench(hz, n, dx, buttons=0, wheel=0): moy_usb_bench's mouse.
static mp_obj_t usb_bench(size_t n_args, const mp_obj_t *a) {
    return rc(moy_usb_bench(u32(a[0]), u32(a[1]), (int32_t)mp_obj_get_int(a[2]),
                            (uint8_t)(n_args > 3 ? mp_obj_get_int(a[3]) : 0),
                            (int32_t)(n_args > 4 ? mp_obj_get_int(a[4]) : 0)));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(usb_bench_obj, 3, 5, usb_bench);

static mp_obj_t usb_port_resume(void) {
    moy_usb_resume();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(usb_port_resume_obj, usb_port_resume);

static mp_obj_t usb_trace(mp_obj_t level) {
    moy_usb_trace((int)mp_obj_get_int(level));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(usb_trace_obj, usb_trace);

static mp_obj_t usb_device(mp_obj_t i) {
    moy_usb_dev_t d;
    if (moy_usb_device(u32(i), &d) != 0) {
        return mp_const_none;
    }
    mp_obj_t t[7] = { MP_OBJ_NEW_SMALL_INT(d.addr), MP_OBJ_NEW_SMALL_INT(d.cls),
                      MP_OBJ_NEW_SMALL_INT(d.kind), MP_OBJ_NEW_SMALL_INT(d.iface_class),
                      MP_OBJ_NEW_SMALL_INT(d.vid), MP_OBJ_NEW_SMALL_INT(d.pid),
                      mp_obj_new_str(d.name, strlen(d.name)) };
    return mp_obj_new_tuple(7, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(usb_device_obj, usb_device);

static mp_obj_t usb_report(mp_obj_t owner, mp_obj_t addr, mp_obj_t buf) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(buf, &b, MP_BUFFER_WRITE);
    return rc(moy_usb_report(u32(owner), (uint8_t)u32(addr), b.buf, b.len));
}
static MP_DEFINE_CONST_FUN_OBJ_3(usb_report_obj, usb_report);

static mp_obj_t usb_serial(mp_obj_t owner, mp_obj_t addr, mp_obj_t baud) {
    return rc(moy_usb_serial(u32(owner), (uint8_t)u32(addr), u32(baud)));
}
static MP_DEFINE_CONST_FUN_OBJ_3(usb_serial_obj, usb_serial);

static mp_obj_t usb_write(mp_obj_t owner, mp_obj_t addr, mp_obj_t buf) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(buf, &b, MP_BUFFER_READ);
    return rc(moy_usb_write(u32(owner), (uint8_t)u32(addr), b.buf, b.len));
}
static MP_DEFINE_CONST_FUN_OBJ_3(usb_write_obj, usb_write);

static mp_obj_t usb_read(mp_obj_t owner, mp_obj_t addr, mp_obj_t buf) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(buf, &b, MP_BUFFER_WRITE);
    return rc(moy_usb_read(u32(owner), (uint8_t)u32(addr), b.buf, b.len));
}
static MP_DEFINE_CONST_FUN_OBJ_3(usb_read_obj, usb_read);

static mp_obj_t usb_sim(mp_obj_t on) {
    moy_usb_sim(mp_obj_is_true(on));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(usb_sim_obj, usb_sim);

static mp_obj_t usb_sim_dev_port(mp_obj_t on) {
    moy_usb_sim_dev_port(mp_obj_is_true(on));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(usb_sim_dev_port_obj, usb_sim_dev_port);

static mp_obj_t usb_sim_attach(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    return rc(moy_usb_sim_attach((uint8_t)u32(a[0]), (uint8_t)u32(a[1]), (uint8_t)u32(a[2]),
                                 (uint16_t)u32(a[3]), (uint16_t)u32(a[4]),
                                 mp_obj_str_get_str(a[5])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(usb_sim_attach_obj, 6, 6, usb_sim_attach);

static mp_obj_t usb_sim_detach(mp_obj_t addr) {
    moy_usb_sim_detach((uint8_t)u32(addr));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(usb_sim_detach_obj, usb_sim_detach);

static mp_obj_t usb_sim_in(mp_obj_t addr, mp_obj_t buf) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(buf, &b, MP_BUFFER_READ);
    moy_usb_sim_in((uint8_t)u32(addr), b.buf, b.len);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(usb_sim_in_obj, usb_sim_in);

static mp_obj_t usb_sim_hid(size_t n_args, const mp_obj_t *a) {
    (void)n_args;
    mp_buffer_info_t b;
    mp_get_buffer_raise(a[3], &b, MP_BUFFER_READ);
    return MP_OBJ_NEW_SMALL_INT(moy_usb_sim_hid((uint8_t)u32(a[0]), (uint8_t)u32(a[1]),
                                                (uint8_t)u32(a[2]), b.buf, b.len));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(usb_sim_hid_obj, 4, 4, usb_sim_hid);

static mp_obj_t usb_sim_hid_in(mp_obj_t addr, mp_obj_t iface, mp_obj_t buf) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(buf, &b, MP_BUFFER_READ);
    moy_usb_sim_hid_in((uint8_t)u32(addr), (uint8_t)u32(iface), b.buf, b.len);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(usb_sim_hid_in_obj, usb_sim_hid_in);

static mp_obj_t usb_sim_out(mp_obj_t addr) {
    uint8_t buf[512];
    uint32_t baud = 0;
    int n = moy_usb_sim_out((uint8_t)u32(addr), buf, sizeof(buf), &baud);
    if (n < 0) {
        return mp_const_none;
    }
    mp_obj_t t[2] = { mp_obj_new_bytes(buf, (size_t)n), mp_obj_new_int_from_uint(baud) };
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(usb_sim_out_obj, usb_sim_out);

static mp_obj_t usb_reset(void) {
    moy_usb_reset();
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(usb_reset_obj, usb_reset);

static const mp_rom_map_elem_t usb_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_usb) },
    { MP_ROM_QSTR(MP_QSTR_open), MP_ROM_PTR(&usb_open_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&usb_close_obj) },
    { MP_ROM_QSTR(MP_QSTR_sweep), MP_ROM_PTR(&usb_sweep_obj) },
    { MP_ROM_QSTR(MP_QSTR_owner), MP_ROM_PTR(&usb_owner_obj) },
    { MP_ROM_QSTR(MP_QSTR_present), MP_ROM_PTR(&usb_present_obj) },
    { MP_ROM_QSTR(MP_QSTR_source), MP_ROM_PTR(&usb_source_obj) },
    { MP_ROM_QSTR(MP_QSTR_count), MP_ROM_PTR(&usb_count_obj) },
    { MP_ROM_QSTR(MP_QSTR_bus), MP_ROM_PTR(&usb_bus_obj) },
    { MP_ROM_QSTR(MP_QSTR_console), MP_ROM_PTR(&usb_console_obj) },
    { MP_ROM_QSTR(MP_QSTR_console_on), MP_ROM_PTR(&usb_console_on_obj) },
    { MP_ROM_QSTR(MP_QSTR_dev_port), MP_ROM_PTR(&usb_dev_port_obj) },
    { MP_ROM_QSTR(MP_QSTR_vbus), MP_ROM_PTR(&usb_vbus_obj) },
    { MP_ROM_QSTR(MP_QSTR_mice), MP_ROM_PTR(&usb_mice_obj) },
    { MP_ROM_QSTR(MP_QSTR_pads), MP_ROM_PTR(&usb_pads_obj) },
    { MP_ROM_QSTR(MP_QSTR_keyboards), MP_ROM_PTR(&usb_keyboards_obj) },
    { MP_ROM_QSTR(MP_QSTR_hid_map), MP_ROM_PTR(&usb_hid_map_obj) },
    { MP_ROM_QSTR(MP_QSTR_inject), MP_ROM_PTR(&usb_inject_obj) },
    { MP_ROM_QSTR(MP_QSTR_port_yield), MP_ROM_PTR(&usb_port_yield_obj) },
    { MP_ROM_QSTR(MP_QSTR_port_resume), MP_ROM_PTR(&usb_port_resume_obj) },
    { MP_ROM_QSTR(MP_QSTR_trace), MP_ROM_PTR(&usb_trace_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&usb_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats_clear), MP_ROM_PTR(&usb_stats_clear_obj) },
    { MP_ROM_QSTR(MP_QSTR_bench), MP_ROM_PTR(&usb_bench_obj) },
    { MP_ROM_QSTR(MP_QSTR_device), MP_ROM_PTR(&usb_device_obj) },
    { MP_ROM_QSTR(MP_QSTR_report), MP_ROM_PTR(&usb_report_obj) },
    { MP_ROM_QSTR(MP_QSTR_serial), MP_ROM_PTR(&usb_serial_obj) },
    { MP_ROM_QSTR(MP_QSTR_write), MP_ROM_PTR(&usb_write_obj) },
    { MP_ROM_QSTR(MP_QSTR_read), MP_ROM_PTR(&usb_read_obj) },
    { MP_ROM_QSTR(MP_QSTR_sim), MP_ROM_PTR(&usb_sim_obj) },
    { MP_ROM_QSTR(MP_QSTR_sim_dev_port), MP_ROM_PTR(&usb_sim_dev_port_obj) },
    { MP_ROM_QSTR(MP_QSTR_sim_attach), MP_ROM_PTR(&usb_sim_attach_obj) },
    { MP_ROM_QSTR(MP_QSTR_sim_detach), MP_ROM_PTR(&usb_sim_detach_obj) },
    { MP_ROM_QSTR(MP_QSTR_sim_in), MP_ROM_PTR(&usb_sim_in_obj) },
    { MP_ROM_QSTR(MP_QSTR_sim_out), MP_ROM_PTR(&usb_sim_out_obj) },
    { MP_ROM_QSTR(MP_QSTR_sim_hid), MP_ROM_PTR(&usb_sim_hid_obj) },
    { MP_ROM_QSTR(MP_QSTR_sim_hid_in), MP_ROM_PTR(&usb_sim_hid_in_obj) },
    { MP_ROM_QSTR(MP_QSTR_reset), MP_ROM_PTR(&usb_reset_obj) },
    { MP_ROM_QSTR(MP_QSTR_HID), MP_ROM_INT(MOY_USB_HID) },
    { MP_ROM_QSTR(MP_QSTR_CDC), MP_ROM_INT(MOY_USB_CDC) },
    { MP_ROM_QSTR(MP_QSTR_MIDI), MP_ROM_INT(MOY_USB_MIDI) },
    { MP_ROM_QSTR(MP_QSTR_OTHER), MP_ROM_INT(MOY_USB_OTHER) },
    { MP_ROM_QSTR(MP_QSTR_KEYBOARD), MP_ROM_INT(MOY_USB_KIND_KEYBOARD) },
    { MP_ROM_QSTR(MP_QSTR_MOUSE), MP_ROM_INT(MOY_USB_KIND_MOUSE) },
    { MP_ROM_QSTR(MP_QSTR_EV_ATTACH), MP_ROM_INT(MOY_USB_EV_ATTACH) },
    { MP_ROM_QSTR(MP_QSTR_EV_DETACH), MP_ROM_INT(MOY_USB_EV_DETACH) },
    { MP_ROM_QSTR(MP_QSTR_EV_REPORT), MP_ROM_INT(MOY_USB_EV_REPORT) },
    { MP_ROM_QSTR(MP_QSTR_EV_DATA), MP_ROM_INT(MOY_USB_EV_DATA) },
    { MP_ROM_QSTR(MP_QSTR_EV_SENT), MP_ROM_INT(MOY_USB_EV_SENT) },
};
static MP_DEFINE_CONST_DICT(usb_globals, usb_globals_table);

const mp_obj_module_t moy_usb_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&usb_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_usb, moy_usb_module);
