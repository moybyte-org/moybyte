// moy_fetch's MicroPython binding: the `http` device API's driver (moy_fetch.h)
// as the module `moy_http`, its names those face.json lists, every row
// generated into modmoy_http_face.h. A refusal is
// a negative errno (Linux's numbers), which the Python face
// (runtime/system/devices.py) raises.
//
//   open(owner, url, cap) -> h | -errno   tls() -> 1 where https verifies, else 0
//   stream(owner, url, window) -> h | -errno   take(h, buf) -> n | -errno
//   stream_from(owner, url, window, start, secret) -> h | -errno
//   request(owner, url, method, head_n, body_n, cap, secret) -> h | -errno
//   put(h, data) -> 0 | -errno
//   state(h) -> (state, status, n, err) | -errno
//   read(h, off, buf) -> n | -errno     close(h)   sweep(owner) -> n
//   count(owner) -> n   source() -> src   run()   present()   reset()
//   vault_set(app, name, address, line) -> 0 | -errno   vault_has(app, name)
//   vault_forget(app) -> n   vault_reset()   (moy_vault.h: none reads a line)
//   signin_look(typed) ... signin_reset()   (a person's sign-in to their Home
//   Assistant, absent where the image leaves it out: moy_signin.h, moy_token.h)
//   sock_open(owner, url, first_n, cap, secret, login) -> h | -errno   sock_send(h, data)
//   sock_state(h) -> (state, why, number) | -errno   sock_next(h) -> (kind, n) | -errno
//   sock_read(h, buf) -> n | -errno   sock_close(h)   sock_sweep(owner)
//   sock_count(owner)   sock_source()   sock_present()
//   sock_run()   sock_reset()   (a WebSocket held open: moy_sock.h)
//   QUEUED RUNNING DONE FAILED STREAM FILLING, CAP_MAX, ETLS, ECERT

#include "moy_cold.h"
#include "py/runtime.h"

#include "moy_fetch.h"
#include "moy_ota.h"
#include "moy_proof.h"
#include "moy_signin.h"
#include "moy_house.h"
#include "moy_sock.h"
#include "moy_token.h"
#include "moy_vault.h"

#include "modmoy_http_face.h"

static const mp_rom_map_elem_t http_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_moy_http) },
    MOY_FACE_MOY_HTTP_ROWS
};
static MP_DEFINE_CONST_DICT(http_globals, http_globals_table);

const mp_obj_module_t moy_http_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&http_globals,
};

MP_REGISTER_MODULE(MP_QSTR_moy_http, moy_http_module);
