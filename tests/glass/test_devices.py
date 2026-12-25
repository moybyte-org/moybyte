"""The device objects on real hardware, in every language: one small program,
written in Python, Lua and C, does the same with each device the board has
(native/os_calls.json's `devices`; tests/test_device_objects.py runs the
whole list on the host's stand-ins) and says the same."""

import json
import os
import shutil

import pytest

import glass
from glass import needs
from on_glass import RESCAN, _push_folder, _wasm_chip, cart_up, services_aside, wasm_signing_key

TONE = glass.ROOT / "tests" / "fixtures" / "media" / "tone_1k.mp3"

# A device's calls in each language, at the program's fifth frame and forty
# frames on: `say(name, number)` writes a line of the log. No packet is sent
# and no volume is set.
DEVICES = {
    "mic": {
        "py": ("say('mic open', D.mic.open() > 0)",
               "say('mic heard', D.mic.read(bytearray(1024)) == 1024); D.mic.close(); "
               "say('mic closed', D.mic.rate() is None)"),
        "lua": ("say('mic open', D.mic.open() > 0)",
                "say('mic heard', #D.mic.read(1024) == 1024) D.mic.close() "
                "say('mic closed', D.mic.rate() == nil)"),
        "c": ('say("mic open", moy_mic_open() > 0 && moy_mic_rate() > 0);',
              'say("mic heard", moy_mic_read(buf, 1024) == 1024); moy_mic_close(); '
              'say("mic closed", moy_mic_rate() <= 0);'),
        "want": {"mic open": 1, "mic heard": 1, "mic closed": 1}},
    "lora": {
        "py": ("D.lora.config(868300000, 7); D.lora.listen(True); say('lora busy', D.lora.busy())",
               "say('lora joined', D.lora.joined() is not None); D.lora.close()"),
        "lua": ("D.lora.config(868300000, 7) D.lora.listen(true) say('lora busy', D.lora.busy())",
                "say('lora joined', D.lora.joined() ~= nil) D.lora.close()"),
        "c": ('moy_lora_config(868300000, 7, 125000, 5, 14, 18, 8); moy_lora_listen(1); '
              'say("lora busy", moy_lora_busy());',
              'int32_t a, n; say("lora joined", moy_lora_joined(&a, &n) > 0); moy_lora_close();'),
        "want": {"lora busy": 0, "lora joined": 0}},
    "usb": {
        "py": ("D.usb.open(); say('usb open', 1)",
               "D.usb.devices(); D.usb.close(); say('usb closed', 1)"),
        "lua": ("say('usb open', D.usb.open() ~= nil)",
                "say('usb closed', D.usb.devices() ~= nil and D.usb.close() ~= nil)"),
        "c": ('say("usb open", moy_usb_open() >= 0);', 'say("usb closed", moy_usb_close() >= 0);'),
        "want": {"usb open": 1, "usb closed": 1}},
    "media": {
        "py": ("D.media.play('tone.mp3')",
               "say('media plays', (D.media.now() or D.media.last())['state'] in ('playing', 'ended')); "
               "D.media.stop()"),
        "lua": ("D.media.play('tone.mp3')",
                "local m = D.media.now() or D.media.last() "
                "say('media plays', m.state == 'playing' or m.state == 'ended') D.media.stop()"),
        "c": ('moy_media_play("tone.mp3");',
              'int32_t s = 0; moy_dev_get(moy_media_open(), "state", &s, sizeof s); '
              'if (s == 0) moy_dev_get(moy_media_open(), "last", &s, sizeof s); '
              'say("media plays", s == 2 || s == 3); moy_media_stop();'),
        "want": {"media plays": 1}},
}

PY = """import moybyte as D
N = 0


def say(k, v):
    D.log(D.INFO, "@dev %%s=%%d" %% (k, v))


def _update(dt):
    global N
    N += 1
    if N == 5:
        %s
    if N == 45:
        %s


def _draw():
    cls(0)
"""
LUA = """local D, n = moybyte, 0
local function say(k, v)
  if type(v) == "boolean" then v = v and 1 or 0 end
  D.log(D.INFO, "@dev " .. k .. "=" .. v)
end
function _update(dt)
  n = n + 1
  if n == 5 then
    %s
  end
  if n == 45 then
    %s
  end
end
function _draw() cls(0) end
"""
C = """#include "moybyte/cart.h"
#include "moybyte/app.h"
#include "moybyte/devices.h"

static int32_t n;
static char buf[1024];

static void say(const char *k, int32_t v) {
    char t[48] = "@dev ";
    uint32_t i = 5;
    while (*k) t[i++] = *k++;
    t[i++] = '=';
    t[i++] = v ? '1' : '0';
    moybyte_log(6, t, i);
}

MOY_EXPORT("_init") void init(void) {}
MOY_EXPORT("_draw") void draw(void) { moy_cls(0); }
MOY_EXPORT("_update") void update(float dt) {
    (void)dt;
    n++;
    if (n == 5) {
        %s
    }
    if (n == 45) {
        %s
    }
}
"""


def program(lang, devices, out):
    """The cart folder of the program in `lang` over `devices`, its source."""
    os.makedirs(os.path.join(out, "src"), exist_ok=True)
    sep = {"py": "\n        ", "lua": "\n    ", "c": "\n        "}[lang]
    text = {"py": PY, "lua": LUA, "c": C}[lang] % tuple(
        sep.join(("{ %s }" if lang == "c" else "%s") % DEVICES[d][lang][i] for d in devices)
        for i in (0, 1))
    man = {"format": "moy-6", "title": "Devices " + lang, "id": "local.devices_" + lang,
           "runtime": {"py": "python", "lua": "lua", "c": "wasm"}[lang],
           "main": {"py": "main.py", "lua": "main.lua", "c": "main.wasm"}[lang],
           "input": ["buttons"],
           "moybyte": {"type": "game", "permissions": sorted(devices)}}
    if lang == "c":
        man.update(memory=4, extensions=["moybyte.app"])
    with open(os.path.join(out, "manifest.json"), "w") as f:
        json.dump(man, f)
    with open(os.path.join(out, "src/main.c" if lang == "c" else man["main"]), "w") as f:
        f.write(text)
    if "media" in devices:
        shutil.copy(str(TONE), os.path.join(out, "tone.mp3"))
    return out


def wanted(devices):
    return {k: v for d in devices for k, v in DEVICES[d]["want"].items()}


def said(lines):
    return {k: int(v) for k, _, v in (t[5:].partition("=") for t in lines if t[:5] == "@dev ")}


@needs("console", "wasm", "lua")
def test_one_program_reads_its_devices_alike_in_python_lua_and_c(board, tmp_path):
    from tools import wasm_cart
    devices = [d for d in DEVICES if glass.has(d) and (d != "usb" or glass.has("esp32p4"))]
    if not devices:
        pytest.skip("no microphone, LoRa radio, USB host or music player")
    wasm_signing_key()
    root = str(board.pyval("str(ws.carts_root)", timeout=20, strict=True)).rstrip("/")
    for lang in ("py", "lua", "c"):
        src = program(lang, devices, str(tmp_path / (lang + "_src.moy")))
        if lang == "c":
            out = str(tmp_path / "c.moy")
            wasm_cart.build(src, out, chips=(_wasm_chip(glass.BOARD_DIR),))
            src = out
        _push_folder(board, glass.BOARD_DIR, src, "%s/devices_%s.moy" % (root, lang))
    board.pyval(RESCAN, timeout=60)
    back = services_aside(board, *["moy_" + d for d in devices if d != "media"])
    try:
        got = {lang: run_program(board, lang) for lang in ("py", "lua", "c")}
    finally:
        if back is not None:
            back()
    assert got == dict.fromkeys(got, wanted(devices)), got


def run_program(board, lang):
    """The devices' program of `lang` run and left: what it said."""
    since = board.pyval("__import__('moy_log').next()", strict=True)
    line = board.cmd("run devices %s" % lang, wait_for="REMOTE run")
    assert line is not None and "no cart match" not in line, line
    try:
        st = cart_up(board, frames=60, most=20)
        assert not st.get("cart_error") and not st.get("notice"), st
    finally:
        board.leave_cart()
    got = said(board.pyval("[r[4] for r in __import__('os_log').records(%d, 128) "
                           "if r[4][:4] == '@dev']" % since, timeout=20, strict=True))
    print("DEVICES %s %r" % (lang, got))
    return got
