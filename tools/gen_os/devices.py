"""The device objects' calls (native/os_calls.json's `devices`): Lua's rows
and C's flat names, from one list."""

import re

from . import TableError, header
from .table import upper

# The faces a build compiles, by the header of the driver it needs
# (native/moy_app/moy_app_lua_dev.c); lora's is its stack's own switch, and the
# browser console holds it through its board.
NEEDS = {"lora": "defined(MOY_LORA_STACK) || defined(__EMSCRIPTEN__)",
         "ble": '__has_include("moy_gatt.h")', "usb": '__has_include("moy_usb.h")',
         "midi": '__has_include("moy_midi.h")', "media": '__has_include("moy_media.h")',
         "mic": '__has_include("moy_mic.h")'}
OPS = "SFPWRGQOCN"
# What a device answers when it refuses (native/moy_kernel/moy_dev.h).
REFUSALS = ("DENIED", "BUSY", "BAD", "ABSENT", "FULL", "NOMEM", "IO")
CONV = re.compile(r"%([ibxhuseDTctn])(\d+|\{[^}]*\})?")


def dev_calls(src):
    """[(device, call)] of every object, in the source's order."""
    return [(d, c) for d in src["devices"] for c in d["calls"]]


def holds(c, tier):
    """Whether tier "lua" or "c" has call `c`."""
    return c.get("only", tier) == tier and (tier == "lua" or c["op"] != "own")


def check_devices(src):
    rows = {r["name"] for r in src["rows"]}
    for d, c in dev_calls(src):
        name = "%s.%s" % (d["name"], c["name"])
        if "moybyte." + d["name"] not in rows:
            raise TableError("%s: no row moybyte.%s" % (name, d["name"]))
        if c["op"] == "own":
            if not c.get("fn") or "words" in c:
                raise TableError("%s: an own call names its Lua function, and no words" % name)
            continue
        if c["op"] not in OPS:
            raise TableError("%s: op is one of %s" % (name, OPS))
        if len(CONV.findall(c.get("words", ""))) != len(c.get("in", ())):
            raise TableError("%s: one name of `in` a conversion of `words`" % name)


def _c_text(s):
    return "NULL" if s is None else '"%s"' % s


def constants(d):
    return "|".join("%s=%d" % kv for kv in d.get("constants", {}).items()) or None


def gen_lua_dev_h(src):
    check_devices(src)
    o = [header("native/os_calls.json", "//"), "",
         "// The device objects' calls (moy_app_lua_dev.h), its `devices`: a call's name,",
         "// its op and words (l_call), its answer and its own function or NULL.", "",
         "#ifndef MOY_APP_LUA_DEV_ROWS_H", "#define MOY_APP_LUA_DEV_ROWS_H", ""]
    for d in src["devices"]:
        n = d["name"]
        if n in NEEDS:
            o.append("#if %s" % NEEDS[n])
        o.append("static const call_t %s_CALLS[] = {" % n)
        for c in d["calls"]:
            if not holds(c, "lua"):
                continue
            words = c.get("words", "")
            op = "\\0" if c["op"] == "own" else c["op"]
            o.append('    { "%s", \'%s\', "%s", %s, %s },' % (
                c["name"], op, words, _c_text(c.get("then")), c.get("fn", "NULL")))
        o.append("};")
        o.append('#define %s_FACE(X) X(%s, "%s", %s)' % (upper(n), n, d["open"], _c_text(constants(d))))
        if n in NEEDS:
            o += ["#else", "#define %s_FACE(X)" % upper(n), "#endif"]
        o.append("")
    o += ["// X(the device, what its handle opens with, its constants)",
          "#define MOY_APP_LUA_DEVICES(X) \\",
          " \\\n".join("    %s_FACE(X)" % upper(d["name"]) for d in src["devices"]), "",
          "#endif // MOY_APP_LUA_DEV_ROWS_H", ""]
    return "\n".join(o)


# C's side: a conversion's parameter and the helper that writes it.
C_TYPE = {"i": "int32_t %s", "b": "int32_t %s", "x": "uint32_t %s", "s": "const char *%s",
          "e": "const char *%s", "u": "const char *%s"}

C_HEAD = r'''
// A compiled program's devices by name, the calls of Python's and Lua's
// objects (docs/api_reference.md, Device objects) over the handles of
// moy_dev_open, which stays the door to the pins and the buses. Include it
// after your program's own header (moybyte/cart.h, moybyte/app.h or
// moybyte/os.h). It is compiled into the program: only the calls it makes.
//
// An answer below 0 is a refusal, one of MOY_DEV_DENIED and its kin. A device
// is opened by the first call that needs it; moy_<device>_open answers its
// handle, which moy_dev_read takes the events' records of ble and usb from
// (docs/app_api_v1.md section 10): listen with moy_on("ble", 1) and its kin,
// and the message "ble" says when there are any. A call that opens a request or a port (moy_http_get,
// moy_midi_uart) answers a handle of its own, for moy_dev_read, moy_dev_write,
// moy_dev_get and moy_dev_close.

#ifndef MOYBYTE_DEVICES_H
#define MOYBYTE_DEVICES_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define MOYBYTE_WEAK __attribute__((weak))

#if defined(__wasm__) && !defined(MOYBYTE_OS_H)
#define MOYBYTE_DEV_ROW(name) __attribute__((import_module("moybyte.app"), import_name(#name)))
int32_t moybyte_dev_open(const char *name, uint32_t name_n, const char *cfg,
                         uint32_t cfg_n) MOYBYTE_DEV_ROW(moybyte_dev_open);
int32_t moybyte_dev_close(int32_t h) MOYBYTE_DEV_ROW(moybyte_dev_close);
int32_t moybyte_dev_read(int32_t h, void *data, uint32_t data_cap) MOYBYTE_DEV_ROW(moybyte_dev_read);
int32_t moybyte_dev_write(int32_t h, const void *data,
                          uint32_t data_n) MOYBYTE_DEV_ROW(moybyte_dev_write);
int32_t moybyte_dev_set(int32_t h, const char *cfg, uint32_t cfg_n) MOYBYTE_DEV_ROW(moybyte_dev_set);
int32_t moybyte_dev_get(int32_t h, const char *what, uint32_t what_n, void *value,
                        uint32_t value_cap) MOYBYTE_DEV_ROW(moybyte_dev_get);
MOYBYTE_WEAK int32_t moy_dev_open(const char *name, const char *cfg) {
    return moybyte_dev_open(name, (uint32_t)__builtin_strlen(name), cfg,
                            cfg ? (uint32_t)__builtin_strlen(cfg) : 0u);
}
MOYBYTE_WEAK int32_t moy_dev_close(int32_t h) { return moybyte_dev_close(h); }
MOYBYTE_WEAK int32_t moy_dev_read(int32_t h, void *data, uint32_t cap) {
    return moybyte_dev_read(h, data, cap);
}
MOYBYTE_WEAK int32_t moy_dev_write(int32_t h, const void *data, uint32_t n) {
    return moybyte_dev_write(h, data, n);
}
MOYBYTE_WEAK int32_t moy_dev_set(int32_t h, const char *cfg) {
    return moybyte_dev_set(h, cfg, (uint32_t)__builtin_strlen(cfg));
}
MOYBYTE_WEAK int32_t moy_dev_get(int32_t h, const char *what, void *value, uint32_t cap) {
    return moybyte_dev_get(h, what, (uint32_t)__builtin_strlen(what), value, cap);
}
#define MOYBYTE_DEV_RC(r) (r)
#else
#ifndef MOYBYTE_OS_H
int32_t moy_dev_open(const char *name, const char *cfg);
int32_t moy_dev_close(int32_t h);
int32_t moy_dev_read(int32_t h, void *data, __SIZE_TYPE__ data_cap);
int32_t moy_dev_write(int32_t h, const void *data, __SIZE_TYPE__ data_len);
int32_t moy_dev_set(int32_t h, const char *cfg);
int32_t moy_dev_get(int32_t h, const char *what, void *value, __SIZE_TYPE__ value_cap);
#endif
#include <errno.h>
// A native module's or a WASI program's -1 and its errno as the code a wasm
// app reads, so one source tells one refusal from another on every target.
MOYBYTE_WEAK int32_t moybyte_dev_rc(int32_t r) {
    if (r >= 0) {
        return r;
    }
    switch (errno) {
@CODES@
        default: return -@BAD@;
    }
}
#define MOYBYTE_DEV_RC(r) moybyte_dev_rc(r)
#endif

// -- the words of a call ---------------------------------------------------------------

// The refusals, each an answer negated (moybyte.dev_open's row).
enum {
@NAMES@
};


typedef struct {
    char s[600];
    uint32_t n;                 // past the end of s: a word that does not fit or is refused
} moybyte_words_t;

MOYBYTE_WEAK void moybyte_word_c(moybyte_words_t *w, int c) {
    if (w->n < sizeof w->s - 1u) {
        w->s[w->n++] = (char)c;
        w->s[w->n] = 0;
    } else {
        w->n = sizeof w->s;
    }
}
MOYBYTE_WEAK void moybyte_word(moybyte_words_t *w, const char *s) {
    while (*s) {
        moybyte_word_c(w, *s++);
    }
}
MOYBYTE_WEAK void moybyte_word_hex(moybyte_words_t *w, const void *d, uint32_t n) {
    for (uint32_t i = 0; i < 2u * n; i++) {
        uint32_t v = ((const uint8_t *)d)[i / 2u] >> (i % 2u ? 0 : 4) & 15u;
        moybyte_word_c(w, (int)(v < 10u ? '0' + v : 'a' + v - 10u));
    }
}
MOYBYTE_WEAK void moybyte_word_i(moybyte_words_t *w, int32_t v) {
    char t[10];
    int k = 0;
    uint32_t u = v < 0 ? 0u - (uint32_t)v : (uint32_t)v;
    if (v < 0) {
        moybyte_word_c(w, '-');
    }
    do {
        t[k++] = (char)('0' + u % 10u);
    } while (u /= 10u);
    while (k > 0) {
        moybyte_word_c(w, t[--k]);
    }
}
MOYBYTE_WEAK void moybyte_word_x(moybyte_words_t *w, uint32_t rgb) {
    uint8_t b[3] = { (uint8_t)(rgb >> 16), (uint8_t)(rgb >> 8), (uint8_t)rgb };
    moybyte_word_hex(w, b, 3);
}
// A text: one with a space would end the word, so it is refused, or written
// %xx where `esc`.
MOYBYTE_WEAK void moybyte_word_s(moybyte_words_t *w, const char *s, int esc) {
    for (; *s; s++) {
        uint8_t c = (uint8_t)*s;
        if (c > ' ' && c != 127 && !(esc && c == '%')) {
            moybyte_word_c(w, c);
        } else if (esc) {
            moybyte_word_c(w, '%');
            moybyte_word_hex(w, &c, 1);
        } else {
            w->n = sizeof w->s;
        }
    }
}
MOYBYTE_WEAK int moybyte_words_ok(const moybyte_words_t *w) { return w->n < sizeof w->s; }

MOYBYTE_WEAK int32_t moybyte_dev_h[@COUNT@];

// Device `k`'s handle, opened by the first call that needs it.
MOYBYTE_WEAK int32_t moybyte_dev(int k, const char *name, const char *cfg) {
    if (moybyte_dev_h[k] <= 0) {
        moybyte_dev_h[k] = MOYBYTE_DEV_RC(moy_dev_open(name, cfg));
    }
    return moybyte_dev_h[k];
}
MOYBYTE_WEAK int32_t moybyte_dev_words(int k, const char *name, const char *cfg,
                                       const moybyte_words_t *w) {
    int32_t h = moybyte_words_ok(w) ? moybyte_dev(k, name, cfg) : MOY_DEV_BAD;
    return h > 0 && w->n ? MOYBYTE_DEV_RC(moy_dev_set(h, w->s)) : h;
}
MOYBYTE_WEAK int32_t moybyte_dev_let(int k) {
    int32_t h = moybyte_dev_h[k];
    moybyte_dev_h[k] = 0;
    return h > 0 ? MOYBYTE_DEV_RC(moy_dev_close(h)) : 0;
}
// `n` bytes a request sends, written to its new handle `h`: `h`, or the refusal
// with the handle closed.
MOYBYTE_WEAK int32_t moybyte_dev_sent(int32_t h, const void *d, uint32_t n) {
    int32_t r = h > 0 && n > 0u ? MOYBYTE_DEV_RC(moy_dev_write(h, d, n)) : 0;
    if (r < 0) {
        moy_dev_close(h);
        return r;
    }
    return h;
}
// Number `what` of open handle `h`: 0 or more, else the refusal.
MOYBYTE_WEAK int32_t moybyte_dev_number(int32_t h, const char *what) {
    int32_t v = 0, r = MOYBYTE_DEV_RC(moy_dev_get(h, what, &v, 4u));
    return r < 0 ? r : v;
}
'''


def _c_call(k, d, c):
    dev, name = d["name"], c["name"]
    fn = "moy_%s_%s" % (dev, name)
    args = list(c.get("in", ()))
    params, steps, data, at, sent = [], [], None, 0, []
    words = c.get("words", "")

    def text(s):
        if s:
            steps.append('    moybyte_word(&w, "%s");' % s)
    for m, a in zip(CONV.finditer(words), args):
        text(words[at:m.start()])
        at = m.end()
        t = m.group(1)
        if t == "D":
            data = (a, a + "_n")
            params += ["const void *%s" % a, "uint32_t %s_n" % a]
        elif t == "T":
            data = (a, "(uint32_t)__builtin_strlen(%s)" % a)
            params.append("const char *%s" % a)
        elif t in "tn":                 # its length in the words, itself written after the open
            n = "(uint32_t)__builtin_strlen(%s)" % a if t == "t" else "%s_n" % a
            params += ["const char *%s" % a] if t == "t" else ["const void *%s" % a, "uint32_t %s_n" % a]
            steps.append("    moybyte_word_i(&w, (int32_t)%s);" % n)
            sent.append((a, n))
        elif t == "c":
            data = (a, "cap")
            params += ["void *%s" % a, "uint32_t cap"]
        elif t == "h":
            params += ["const void *%s" % a, "uint32_t %s_n" % a]
            steps.append("    moybyte_word_hex(&w, %s, %s_n);" % (a, a))
        else:
            params.append(C_TYPE[t] % a)
            steps.append({"i": "    moybyte_word_i(&w, %s);", "b": "    moybyte_word_i(&w, %s != 0);",
                          "x": "    moybyte_word_x(&w, %s);", "s": "    moybyte_word_s(&w, %s, 0);",
                          "u": "    moybyte_word_s(&w, %s, 0);",
                          "e": "    moybyte_word_s(&w, %s, 1);"}[t] % a)
    text(words[at:])
    then = [x.partition("/")[::2] for x in (c.get("then") or "").split(",")] if c["op"] in "RQ" and c.get("then") else []
    params += ["%s *%s" % ("float" if q else "int32_t", n) for n, q in then]
    handle = 'moybyte_dev(%d, "%s", "%s")' % (k, dev, d["open"])
    op = c["op"]
    o = ["MOYBYTE_WEAK int32_t %s(%s) {" % (fn, ", ".join(params) or "void")]

    def gets(pad):
        for n, q in then:
            v = 'moybyte_dev_number(h, "%s")' % n
            o.append("%sif (%s) {" % (pad, n))
            o.append("%s    *%s = %s;" % (pad, n, "(float)%s / %s" % (v, q) if q else v))
            o.append("%s}" % pad)
    if op == "O":
        o.append("    return %s;" % handle)
    elif op == "C":
        o.append("    return moybyte_dev_let(%d);" % k)
    elif op == "G":
        o.append("    int32_t h = %s;" % ("moybyte_dev_h[%d]" % k if c["then"][1:2] == "?" else handle))
        o.append('    return h > 0 ? moybyte_dev_number(h, "%s") : h;' % words)
    elif op == "Q":
        o.append("    int32_t h = %s, r;" % ("moybyte_dev_h[%d]" % k if then else handle))
        o.append('    if (h <= 0 || (r = moybyte_dev_number(h, "%s")) <= 0) {' % words)
        o.append("        return h <= 0 ? h : r;")
        o.append("    }")
        gets("    ")
        o.append("    return r;")
    elif op == "R":
        o.append("    int32_t h = %s;" % handle)
        o.append("    int32_t r = h > 0 ? MOYBYTE_DEV_RC(moy_dev_read(h, %s, %s)) : h;" % data)
        if then:
            o.append("    if (r > 0) {")
            gets("        ")
            o.append("    }")
        o.append("    return r;")
    else:
        if steps:
            o += ["    moybyte_words_t w = { .n = 0 };"] + steps
        if op == "N":
            opens = 'moybyte_words_ok(&w) ? MOYBYTE_DEV_RC(moy_dev_open("%s", w.s)) : MOY_DEV_BAD;' % dev
            if not sent:
                o.append("    return " + opens)
            else:
                o.append("    int32_t h = " + opens)
                for a, n in sent:
                    o.append("    h = moybyte_dev_sent(h, %s, %s);" % (a, n))
                o.append("    return h;")
        else:
            r = ('moybyte_dev_words(%d, "%s", "%s", &w)' % (k, dev, d["open"])) if steps else handle
            if op == "W":
                o.append("    int32_t r = %s;" % r)
                o.append("    return r < 0 ? r : MOYBYTE_DEV_RC(moy_dev_write(moybyte_dev_h[%d], %s, %s));" % ((k,) + data))
            elif op in "FP":            # 1, or 0 where there is none
                o.append("    int32_t r = %s;" % r)
                o.append("    return r == MOY_DEV_ABSENT ? 0 : r < 0 ? r : 1;")
            else:
                o.append("    return %s;" % r)
    o += ["}"]
    return o


def c_name(d, c):
    return "moy_%s_%s" % (d["name"], c["name"])


def gen_devices_h(src):
    check_devices(src)
    code = {e["code"]: e["n"] for e in src["errors"]}
    os_of = {e["code"]: e.get("os") for e in src["errors"]}
    text = C_HEAD.replace("@NAMES@", "\n".join("    MOY_DEV_%s = -%d," % (n, code[n]) for n in REFUSALS))
    text = text.replace("@CODES@", "\n".join(
        "        case E%s: return -%d;" % (os_of[n], code[n]) for n in REFUSALS if n != "BAD"))
    text = text.replace("@BAD@", str(code["BAD"]))
    o = [header("native/os_calls.json", "//"),
         text.strip("\n").replace("@COUNT@", str(len(src["devices"])))]
    for k, d in enumerate(src["devices"]):
        o += ["", "// -- %s %s" % (d["name"], "-" * (80 - len(d["name"]))), ""]
        if d.get("constants"):
            o += ["enum {"] + ["    MOY_%s_%s = %d," % (upper(d["name"]), n, v)
                               for n, v in d["constants"].items()] + ["};", ""]
        for c in d["calls"]:
            if holds(c, "c"):
                o += _c_call(k, d, c)
    o += ["", "#ifdef __cplusplus", "}", "#endif", "", "#endif // MOYBYTE_DEVICES_H", ""]
    return "\n".join(o)
