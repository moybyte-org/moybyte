"""Every module a target freezes must be able to IMPORT on that target.

This is `docs/history/backend_contract_v1.md` §8's never-built prerequisite, and it
exists because the tree has shipped this bug more than once in the same
quarter:

  * The 2026-08 streaming sunset dropped `web_view_ws.py` from the P4's staging
    list (06506ab). Three days later the web console re-added its DEPENDENT,
    `moy_webserver.py`, without it (a0a9d21). `moy_webserver` imports
    `web_view_ws` through a two-branch ladder whose other branch is
    `from runtime import ...` -- and there is no `runtime` package on device,
    so BOTH branches fail, `import moy_webhost` raises, the caller catches it,
    and the WEB CONSOLE row silently does not exist. Nobody saw it because
    `modules/` is gitignored and never cleaned, so every developer's board kept
    running a pre-sunset copy; a fresh clone would have lost the feature.
    (`web_view_ws.py` is deleted outright now -- the RPC it was kept for speaks
    plain HTTP -- so the incident is history and the lesson is not.)

  * `palette.py` imported CPython's `colorsys` at module scope. The web
    runner hit this and solved it by GENERATING a literal twin. Both boards
    staged the raw file, so `import palette` -- and therefore `import canvas`,
    its only device consumer -- could not succeed there. (Both files are
    deleted outright now.)

The shape of the defect is always the same: an import that fails on device
turns into a MISSING FEATURE rather than a crash, because the callers are
guarded and the UI is capability-gated. Nothing goes red. So the frozen set is
derived from what a FRESH build produces -- every target's `board.toml`
(#161 Phase 3 for the boards, 2026-08-17 for the web runner) -- and never
from `modules/` on disk, which is precisely where the staleness hides.

The rule is deliberately weak enough not to be noisy: for each import site, at
least ONE branch of its try/except-ImportError ladder must resolve, so an
optional module a board lacks may fall back to something it has, while an
import with no branch that can possibly work still fails. A shared module
imports a sibling by its device name alone (`runtime.FlatFinder` makes that
name the runtime module on the host), so a `from runtime import ...` branch
never resolves here and never needs to.

What it CANNOT see is a ladder whose branches all resolve on the tier running
the test and none of them on device, which is how the wallpaper preview stayed
black on both boards (#31): `runtime.host_canvas` then `web_canvas`, host-green
and board-dead, no import site to complain about because the whole ladder was
the bug. That one is gone -- the preview asks `ws.make_game_canvas`, an injected
service, and tests/test_wallpaper_preview.py pins the absence of the ladder --
but the blind spot is the reason this file is not the only net.
"""

import ast
import re
import subprocess
from pathlib import Path

import pytest

from tools import board_config

ROOT = Path(__file__).resolve().parent.parent
TDECK = ROOT / "firmware" / "lilygo_t_deck_plus_mainline"
# One T-Deck target since the fork's deletion (2026-08-17). The alias survives
# because half this file's assertions were written against the mainline port by
# name, and a rename would churn them for nothing.
TDECK_MAINLINE = TDECK
P4 = ROOT / "firmware" / "esp32_p4_wifi6_touch_lcd_7b"
GUITION = ROOT / "firmware" / "guition_jc3248w535"
GUITION_P4 = ROOT / "firmware" / "guition_jc8012p4a1c"
ELECROW_P4 = ROOT / "firmware" / "elecrow_crowpanel_p4_10_1"
ZERO = ROOT / "firmware" / "seeed_xiao_esp32s3_zero"
C3_ZERO = ROOT / "firmware" / "esp32c3_zero"
WEB = ROOT / "firmware" / "web_runner"
BOARD_DIR = {"tdeck-mainline": TDECK_MAINLINE, "p4": P4,
             "guition-s3": GUITION, "zero": ZERO, "guition-p4": GUITION_P4,
             "c3-zero": C3_ZERO, "elecrow-p4": ELECROW_P4}

# What MicroPython itself provides. Explicit and module-level on purpose: adding
# a name here is a visible diff that says "the port supplies this", which is a
# claim someone can check, rather than a silently widening regex.
MICROPYTHON_BUILTINS = {
    "array", "binascii", "builtins", "cmath", "collections", "errno", "gc",
    "hashlib", "heapq", "io", "json", "math", "os", "platform", "random", "re",
    "select", "socket", "ssl", "struct", "sys", "time",
    # NOT `zlib`: MicroPython dropped it in v1.21 for `deflate`, and this table
    # said otherwise until 2026-08-29 -- a false entry in a list whose whole
    # purpose is claims somebody can check. The web target reaches zlib through
    # firmware/web_runner/shims/zlib.py, which it STAGES as a module (below);
    # any other target importing it would now be a finding, which is right.
    # MicroPython-specific
    "machine", "micropython", "network", "esp", "esp32", "bluetooth",
    "framebuf", "neopixel", "uctypes", "_thread", "uasyncio", "asyncio",
    "vfs", "deflate",
}

# Native usermods compiled into a given target (USER_C_MODULES / ext_mod).
NATIVE = {
    # moy_index, the store's native index, and moy_spine, the kernel's spine
    # (the handle table moy_index shares), stage on every target but the
    # Zero, which denies the index (its board.toml says why): the index
    # compiles unless MOY_INDEX_IMPL=py (tools/native_check.py), the spine
    # everywhere. moy_kernel, the
    # kernel's entry, crash record and recovery floor, is TAKEN by every
    # board, the Zero's floor serial only (each board.toml says why). moy_glass,
    # moy_input and moy_net, sprint 3's kernel modules, stage on every console
    # (moy_input compiles to nothing until its pass fills it); the Zero takes
    # moy_net alone. moy_ui, the toolkit, stages on every console and in the
    # browser. moy_sh, the terminal's C shell, moy_tty, its face over a stream,
    # and moy_ssh, the SSH server (native/moy_ssh/README.md), are taken by
    # every board, the Zero's too (its board.toml says why). moy_elf, the
    # native tier, stages on every console and not on the Zero. moy_usbdisk,
    # USB mass storage, is the T-Deck's and the Waveshare P4's alone (each
    # other board.toml says why it denies it); moy_usb, the USB host and the
    # OTG PHY's owner the drive stands on, is the P4s' and the T-Deck's. moy_leds, the `leds` device API, stages on every
    # board, the Zero's too; a board with no bar reports none (its hooks are weak).
    # moy_pages, big PSRAM blocks of scattered pages, stages on every board
    # with PSRAM; one that names no MOY_PAGES_WINDOW_KIB reports None.
    #
    # The same shared usermods, plus this board's own panel backend -- and
    # NONE of the fork's lvgl/lcd_bus family, which is the point of the port.
    # moy_flush is the odd member: it registers no MicroPython module at all
    # (it is the banded-flush engine moy_lcd and moy_axs link), but it is
    # STAGED like one, so it is declared like one.
    "tdeck-mainline": {"moy_gfx", "moy_alloc", "moy_sd", "moy_audio", "moy_lua",
                       "moycore", "moy_web", "moy_flush", "moy_lcd", "moy_prof",
                       "moy_wasm", "moy_elf", "moy_serial", "moy_png", "moy_index", "moy_store",
                       "moy_spine", "moy_kernel", "moy_play", "moy_glass", "moy_input",
                       "moy_net", "moy_app", "moy_ui", "moy_uitree", "moy_world", "moy_media", "moy_sh", "moy_ssh", "moy_tty", "moy_leds",
                       "moy_usbdisk", "moy_usb", "moy_pages", "moy_exec"},
    # The P4 has no banded flush to feed -- DPI scans PSRAM continuously -- so
    # it denies moy_flush; moy_audio drives its ES8311 (#82). moy_sd brings its TF card up on
    # SDMMC slot 0 under the store's card volume.
    # moy_c6 is the ESP-NOW-over-hosted shim + C6 plumbing (#7, the espnow
    # track -- docs/history/espnow_p4_2026-08.md); moy_usb the `usb` device
    # API's host on the OTG port. moy_media, the media service, rides every
    # board with a speaker.
    "p4": {"moy_gfx", "moy_alloc", "moy_audio", "moy_lua", "moycore", "moy_web", "moy_dsi",
           "moy_ppa", "moy_c6", "moy_usb", "moy_prof", "moy_wasm", "moy_elf",
           "moy_serial", "moy_png", "moy_index", "moy_store", "moy_spine", "moy_kernel", "moy_play",
           "moy_sd", "moy_glass", "moy_input", "moy_net", "moy_app", "moy_ui", "moy_uitree", "moy_world", "moy_media",
           "moy_sh", "moy_ssh", "moy_tty", "moy_leds", "moy_usbdisk", "moy_pages",
           "moy_exec"},
    # The Guition P4 (2026-09-06): the Waveshare's set less moy_usbdisk, because the
    # P4 modules are the SILICON tier (native/p4, a second board.toml
    # source) since the day this board became their second consumer -- it
    # authors no native module of its own, and moy_dsi drives its JD9365
    # through a board define rather than a second panel module.
    "guition-p4": {"moy_gfx", "moy_alloc", "moy_audio", "moy_lua", "moycore", "moy_web",
                   "moy_dsi", "moy_ppa", "moy_c6", "moy_usb", "moy_prof",
                   "moy_wasm", "moy_elf", "moy_serial", "moy_png", "moy_index", "moy_store",
                   "moy_spine", "moy_kernel", "moy_play", "moy_sd", "moy_glass", "moy_input",
                   "moy_net", "moy_app", "moy_ui", "moy_uitree", "moy_world", "moy_media", "moy_sh", "moy_ssh", "moy_tty", "moy_leds",
                   "moy_pages", "moy_exec"},
    # The Guition denies moy_audio for now (stage 5 of its bring-up, see its
    # board.toml), and with it moy_media; moy_sd opens its TF card on SPI3; moy_axs is its board-authored QSPI panel backend,
    # and moy_flush is the engine under it.
    "guition-s3": {"moy_gfx", "moy_alloc", "moy_lua", "moycore", "moy_web",
                   "moy_flush", "moy_axs", "moy_prof", "moy_wasm", "moy_elf", "moy_serial",
                   "moy_png", "moy_index", "moy_store", "moy_spine", "moy_kernel", "moy_play",
                   "moy_sd", "moy_glass", "moy_input", "moy_net", "moy_app", "moy_ui", "moy_uitree", "moy_world",
                   "moy_sh", "moy_ssh", "moy_tty", "moy_leds", "moy_pages", "moy_exec"},
    # The Zero is HEADLESS (#41): no panel, no touch, no frame loop, no carts
    # running on it. Besides the store, the kernel's entry (a serial-only
    # floor), moy_net, the links its webhost serves, and the terminal over SSH
    # (moy_sh, moy_tty, moy_ssh), `moy_web` is the shared C module it compiles
    # in, and it is the module that justifies the board having an image at all -- the
    # browser console rides the firmware so the page a board serves cannot
    # drift behind the board serving it. Every other one is denied in its
    # board.toml, each with the hardware or the workload that is missing.
    "zero": {"moy_web", "moy_store", "moy_spine", "moy_net", "moy_kernel",
             "moy_sh", "moy_tty", "moy_ssh", "moy_leds", "moy_pages"},
    "web": {"moy_gfx", "moy_lua", "moy_audio", "moycore", "moy_png", "js",
            "jsffi", "moy_index", "moy_store", "moy_spine", "moy_glass",
            "moy_input", "moy_net", "moy_kernel", "moy_play", "moy_app", "moy_ui",
            "moy_uitree", "moy_world"},
}

# A usermod that registers more than its own name: moy_kernel is the kernel's
# entry, its frame loop (the module `moy_loop`), the lease table (the module
# `moy_lease`), the service model's queues (the module `moy_evq`) and the PSRAM
# ledger (the module `moy_mem`); moy_app builds the
# user-files layer it serves the files role over, the module `moy_ufiles`; the
# device APIs' drivers register beside the module of the directory they live
# in (`moy_http` and `moy_lora` in moy_net, `moy_mic` in moy_audio, `moy_gatt`
# and `moy_midi` in moy_input).
USERMOD_MODULES = {"moy_kernel": {"moy_kernel", "moy_loop", "moy_lease", "moy_evq", "moy_mem"},
                   "moy_app": {"moy_app", "moy_ufiles"},
                   "moy_net": {"moy_net", "moy_http", "moy_lora"},
                   "moy_audio": {"moy_audio", "moy_mic"},
                   "moy_input": {"moy_input", "moy_gatt", "moy_midi"}}


def _native_modules(target):
    out = set()
    for usermod in NATIVE[target]:
        out |= USERMOD_MODULES.get(usermod, {usermod})
    return out


# Host-only modules that must NEVER reach a given target: staging one is the
# mirror-image bug, a module that imports fine and then cannot work. Per target
# and not global, because `host_api` is genuinely the WEB head's cart API
# (web_boot.py imports it by name) while being meaningless on a board.

# The only .py files in firmware/web_runner/ that must NOT be frozen: host dev
# tools with no place in the image. Everything else there is an authored module
# and ships -- see the derivation below, and why it is a derivation.
WEB_HOST_ONLY = frozenset({"serve", "moy"})
#
# The boards' rows used to be four names shorter than the web's -- no
# `gfx_binding`, `native_build`, `host_canvas` or `input` -- which is to say the
# tripwire was WEAKER on the two targets that actually ship in a kid's hands, for
# no recorded reason. Found 2026-08-15 by cross-checking this table against the
# boards' new `board.toml` denials (#161 Phase 3), which is what that check is
# for: two statements of one truth are only worth having if something compares
# them.
HOST_ONLY = {
    "tdeck-mainline": {"host_app", "host_api", "host_canvas", "moycore",
                       "input", "audio_binding", "lua_binding", "gfx_binding", "glass_binding", "net_binding", "moy_input", "moy_loop", "moy_lease", "moy_evq", "lease_sim", "moy_http", "moy_mic", "moy_lora", "moy_gatt", "mic_sim", "lora_sim", "gatt_sim", "moy_play",
                       "native_build", "host_native", "simulate_desktop", "moy_wasm",
                       "wasm_binding"},
    "p4": {"host_app", "host_api", "host_canvas", "moycore", "input",
           "audio_binding", "lua_binding", "gfx_binding", "glass_binding", "net_binding", "moy_input", "moy_loop", "moy_lease", "moy_evq", "lease_sim", "moy_http", "moy_mic", "moy_lora", "moy_gatt", "mic_sim", "lora_sim", "gatt_sim", "moy_play", "native_build", "host_native",
           "simulate_desktop", "moy_wasm", "wasm_binding"},
    "guition-s3": {"host_app", "host_api", "host_canvas", "moycore", "input",
                   "audio_binding", "lua_binding", "gfx_binding", "glass_binding", "net_binding", "moy_input", "moy_loop", "moy_lease", "moy_evq", "lease_sim", "moy_http", "moy_mic", "moy_lora", "moy_gatt", "mic_sim", "lora_sim", "gatt_sim", "moy_play",
                   "native_build", "host_native", "simulate_desktop", "moy_wasm",
                   "wasm_binding"},
    "guition-p4": {"host_app", "host_api", "host_canvas", "moycore", "input",
                   "audio_binding", "lua_binding", "gfx_binding", "glass_binding", "net_binding", "moy_input", "moy_loop", "moy_lease", "moy_evq", "lease_sim", "moy_http", "moy_mic", "moy_lora", "moy_gatt", "mic_sim", "lora_sim", "gatt_sim", "moy_play",
                   "native_build", "host_native", "simulate_desktop", "moy_wasm",
                   "wasm_binding"},
    # Same list as the console boards, and it is worth having even though the
    # Zero ALLOWLISTS `runtime/` and could not stage one of these by omission:
    # the failure this catches is somebody adding a name to a group, and a
    # tripwire that only works on boards with denylists is a tripwire that
    # stops working the moment a second allowlist board appears.
    "zero": {"host_app", "host_api", "host_canvas", "moycore", "input",
             "audio_binding", "lua_binding", "gfx_binding", "glass_binding", "net_binding", "moy_input", "moy_loop", "moy_lease", "moy_evq", "lease_sim", "moy_http", "moy_mic", "moy_lora", "moy_gatt", "mic_sim", "lora_sim", "gatt_sim", "moy_play",
             "native_build", "host_native", "simulate_desktop", "moy_wasm", "wasm_binding"},
    # The browser reaches libmoy through its compiled-in usermods, so every
    # ctypes/subprocess host binding is dead weight there -- and gfx_binding is
    # the one that would look most plausible to stage, because it is the host's
    # half of the very module device_canvas imports.
    "web": {"host_app", "moycore", "simulate_desktop",
            "audio_binding", "lua_binding",
            "gfx_binding", "glass_binding", "net_binding", "moy_input", "moy_loop", "moy_lease", "moy_evq", "lease_sim", "moy_http", "moy_mic", "moy_lora", "moy_gatt", "mic_sim", "lora_sim", "gatt_sim", "moy_play", "native_build", "host_native", "host_canvas", "moy_wasm",
            "wasm_binding"},
}

# Modules a build GENERATES into the frozen tree. They are not in git and not
# staged by a `cp`, so the extraction cannot see them -- but they are real, and
# leaving them out would report every importer of them as broken.
GENERATED = {
    "tdeck-mainline": {"carts_data", "_ota_build", "fonts_data", "uitree_pages", "uitree_lua"},
    "p4": {"carts_data", "_ota_build", "fonts_data", "uitree_pages", "uitree_lua"},
    "guition-s3": {"carts_data", "_ota_build", "fonts_data", "uitree_pages", "uitree_lua"},
    "guition-p4": {"carts_data", "_ota_build", "fonts_data", "uitree_pages", "uitree_lua"},
    # `carts_data` too since 2026-08-30, and it is a DIFFERENT file here: the
    # console boards freeze the plain `CARTS = [...]` (732 KB of source, the
    # fallback for a missing card), and this board freezes the PACKED form
    # (`CARTS_Z`, raw-deflate blobs of the carts its `[roster] image` names)
    # that `zero_host.seed_carts` inflates into its store. It did not carry one at all
    # until that day -- the plain roster left 51 KB of a 2.8 MB slot, under the
    # board's headroom floor -- so a flashed Zero came up an empty console and its
    # carts arrived over a USB cable, or never.
    "zero": {"carts_data", "_ota_build"},
    # The font set, the console's compiled pages and the UI tree's Lua layer,
    # the modules every console board generates too (tools/make_font.py
    # module, the board's `font_tier`; tools/uitree_compile.py --staged;
    # tools/uitree_lua_freeze.py), and the release's public keys the site's
    # player checks its release index with (tools/ota_sign.py keys-module).
    "web": {"fonts_data", "uitree_pages", "uitree_lua", "release_keys"},
}

# ...and on every target the board's board.toml constants, which the staging
# itself writes (tools/board_config.py, BOARD_VALUES).
for _set in GENERATED.values():
    _set.add("board_values")

# Directory-shaped modules: a package staged wholesale rather than file by file.
# The Zero's is EMPTY and is the only board's that is: `moybyte/` is the boards'
# real InputState (plus the T-Deck keyboard matrix and the #69 poller), and the
# other three freeze it whole because they all construct one. This board never
# does -- its inputs arrive as HTTP requests.
PACKAGES = {"tdeck-mainline": {"moybyte"}, "p4": {"moybyte"},
            "guition-s3": {"moybyte"}, "zero": set(), "web": set(),
            "guition-p4": {"moybyte"}}

# The C3 Zero is the Zero on another chip (firmware/esp32c3_zero/board.toml):
# its declared sets are the Zero's, so its rows ARE the Zero's rows, and a
# declaration that drifts from them fails here as the Zero's own would.
for _table in (NATIVE, HOST_ONLY, GENERATED, PACKAGES):
    _table["c3-zero"] = _table["zero"]
# The XIAO adds the Lua tier its apps' services run on (device/zero_svc.py,
# #256), over moycore's services part, which needs neither the raster nor the
# glass; the C3 the same.
NATIVE["zero"] = NATIVE["zero"] | {"moycore", "moy_lua", "moy_app"}
NATIVE["c3-zero"] = NATIVE["c3-zero"] | {"moycore", "moy_lua", "moy_app"}
# ...and moy_elf's in-place part: a C module run from the code area, without
# the relocating loader or the process model (owner, 2026-12-09, #320).
NATIVE["c3-zero"] = NATIVE["c3-zero"] | {"moy_elf"}
# ...and has no PSRAM for a page window.
NATIVE["c3-zero"] = NATIVE["c3-zero"] - {"moy_pages"}

# The Elecrow P4 is the Waveshare's console on a 16 MB flash
# (firmware/elecrow_crowpanel_p4_10_1/board.toml): the same native modules and
# the same runtime denials, so its rows ARE the Waveshare's.
for _table in (NATIVE, HOST_ONLY, GENERATED, PACKAGES):
    _table["elecrow-p4"] = _table["p4"]

# Real, reproduced defects that are not fixed here because the FIX is a decision
# someone has to make, not a line someone forgot. An entry is a tracked gap, not
# a pass -- and `test_no_known_gap_has_quietly_been_fixed` deletes the excuse the
# moment it stops being true, so this cannot rot into a dumping ground.
#
# It is empty, and the first entry it ever held is the reason the table exists:
# `palette -> colorsys` on both boards, which turned out not to be a staging slip
# but a feature that had never worked, and whose fix was a product call rather
# than a missing line. Resolved 2026-08-15 by removing canvas.py + palette.py
# from both boards (see NEVER_ON_A_BOARD below).
KNOWN_GAPS = {}

# The mirror of GENERATED: modules that must NOT reach a board, by name, with
# the reason. A denylist entry in a build script is easy to undo by accident --
# somebody adds a module to a staging list and nothing objects -- so the claim
# lives here too, where undoing it is a failing test rather than a silent
# re-import of a file that cannot load.
NEVER_ON_A_BOARD = {
    "canvas": (
        "the pure-Python indexed raster, DELETED 2026-08-15 -- the host draws "
        "on device_canvas.DeviceCanvas like everything else, so the file this "
        "names does not exist to stage. Its only device consumer had been "
        "wallpaper._ensure_preview, which could never import it there anyway "
        "(see `palette`). Kept as a tripwire: the preview it was wanted for "
        "renders on the boards' OWN raster now (#31), so a second one in "
        "frozen flash would buy nothing and should not come back."),
    "palette": (
        "built MOY64 with CPython's `colorsys` at IMPORT time, and MicroPython "
        "has none: on P4 glass 2026-08-15 `import palette` raised ImportError "
        "and the Appearance screen's cart-wallpaper panel drew nothing, a "
        "missing FEATURE rather than a crash because every caller is guarded. "
        "DELETED 2026-11-01: libmoy's moy_data.c is the table the kernel "
        "resolves through, device_canvas.PAL565/MOY64_RGB its baked twins and "
        "gfx_binding.moy64() the host's reading of it. Kept as a tripwire."),
}


# -- deriving each target's frozen set ---------------------------------------


def _tracked(modules_dir):
    """Board-authored modules: tracked in git, directly under the board's
    modules/.

    Package members (`modules/moybyte/input.py`) are skipped: their importable
    name is `moybyte.input`, so keying them by basename would invent top-level
    `input` and `__init__` modules and then report them as strays. PACKAGES
    carries the package itself.
    """
    rel = modules_dir.relative_to(ROOT)
    out = subprocess.run(["git", "ls-files", str(rel)],
                         cwd=ROOT, capture_output=True, text=True).stdout
    found = {}
    for line in out.split():
        if not line.endswith(".py"):
            continue
        tail = Path(line).relative_to(rel)
        if len(tail.parts) > 1:            # inside a package
            continue
        found[tail.stem] = ROOT / line
    return found


def frozen_set(target):
    """The modules a FRESH build of `target` freezes, and where each comes from.

    Deliberately NOT `os.listdir(modules/)`: that directory is gitignored and
    never cleaned, so it still holds files that no build produces any more --
    which is the precise blind spot that let the P4 web console break with
    every developer's board still working.
    """
    if target == "web":
        # The web runner DECLARES its staging too now (board.toml -- the last
        # hand-rolled DENY list to convert, 2026-08-17; the boards went in
        # #161 Phase 3). The shell extractors that used to parse its build.sh
        # died with the inline list.
        mods = {Path(name).stem: path for name, path
                in board_config.staged_modules(WEB, ROOT).items()}
        # The runner's AUTHORED modules, DERIVED from the directory rather
        # than listed. A hand-written copy of this list lived here and another
        # in build.sh, and they were wrong in the SAME WAY: `update_link.py`
        # was in neither, so it was never staged, never frozen, and
        # web_boot.update_enable raised ImportError on every build for as long
        # as the feature existed -- a headless Zero with no update row, behind
        # two green lists. Anything ending .py that is not a host-only dev tool
        # ships, so a new module cannot be forgotten in one place or both.
        for p in sorted(WEB.glob("*.py")):
            if p.stem in WEB_HOST_ONLY:
                continue
            mods[p.stem] = p
        # The p8 importer (#194) is the one thing this build stages out of
        # `tools/`: moy-spec's two vendored files -- the asset converter and the
        # Lua porter that makes a dropped cart RUN -- and the guards/report file
        # the CLI shares with them, carried in UNCHANGED (editing a vendored
        # file is a red test). Plus the `zlib.decompress` shim over
        # MicroPython's `deflate`, which is what lets the `.p8.png` inflate
        # happen in the SAME converter the desktop runs instead of a second
        # reader in JS.
        for name, src in (("p8_import", ROOT / "tools" / "p8_import.py"),
                          ("p8_lua_port", ROOT / "tools" / "p8_lua_port.py"),
                          ("p8_writer", ROOT / "tools" / "p8_writer.py"),
                          ("zlib", WEB / "shims" / "zlib.py")):
            if src.exists():
                mods[name] = src
    else:
        # The boards DECLARE their staging (#161 Phase 3): board.toml holds
        # the denylist over runtime/ and the allowlist over the shared device
        # tree, and build.sh does nothing but call the stager. This reads the
        # declaration rather than re-deriving it from shell syntax -- one
        # source for what a build produces, on every target now.
        board = BOARD_DIR[target]
        mods = dict(_tracked(board / "modules"))
        mods.update({Path(name).stem: path for name, path
                     in board_config.staged_modules(board, ROOT).items()})
    for name in GENERATED[target] | PACKAGES[target]:
        mods.setdefault(name, None)        # real, but with no single source file
    return mods


# -- import extraction --------------------------------------------------------


def _base(name):
    return (name or "").split(".")[0]


def _imports_of(node):
    """Every module a single statement could pull in, as base names."""
    out = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Import):
            out |= {_base(a.name) for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            if n.level:                    # `from . import x` -- package lane
                out.add("__relative__")
            elif n.module:
                out.add(_base(n.module))
    return out


def _swallows(handler):
    """True when this handler treats the import's ABSENCE as a supported state.

    This is the distinction the whole test turns on. Two shapes look identical
    to a grep and could not be more different:

        try: import moy_gfx                 # a PROBE. The board may not have
        except ImportError: moy_gfx = None  # it; the caller checks. Fine.

        try: from moy_fs import _write_atomic   # a LADDER. Two ways to reach
        except ImportError:                     # ONE module, and if neither
            from runtime.moy_fs import _write_atomic   # works the importer is
                                                       # simply broken.

    A handler that imports is offering another route; a handler that assigns a
    fallback, passes, or returns is accepting the loss. Only the former makes
    its module mandatory.
    """
    if any(isinstance(n, (ast.Import, ast.ImportFrom))
           for n in ast.walk(handler)):
        return False
    return not any(isinstance(n, ast.Raise) for n in ast.walk(handler))


def import_groups(src, path):
    """Alternative-groups: each group is satisfied if ANY member resolves.

    A try/except-ImportError forms ONE group across its body and ALL of its
    handlers, however deeply the ladder nests -- `canvas.py` is three levels
    deep, and treating each level as its own group reports the inner rungs as
    unreachable when the outer one already resolved. A group whose chain
    swallows anywhere is dropped: absence is supported there.
    """
    tree = ast.parse(src, filename=str(path))
    groups, covered = [], set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try) or id(node) in covered:
            continue
        if not any(h.type is None or "ImportError" in ast.dump(h.type)
                   or "Exception" in ast.dump(h.type) for h in node.handlers):
            continue
        # Claim the whole nested chain so inner rungs never form their own group.
        handlers, alts = [], set()
        for n in ast.walk(node):
            if isinstance(n, ast.Try):
                covered.add(id(n))
                handlers.extend(n.handlers)
            elif isinstance(n, (ast.Import, ast.ImportFrom)):
                covered.add(id(n))
        alts |= _imports_of(node)
        if not alts or any(_swallows(h) for h in handlers):
            continue
        groups.append(alts)
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)) and id(n) not in covered:
            got = _imports_of(n)
            if got:
                groups.append(got)
    return groups


TARGETS = ("tdeck-mainline", "p4", "guition-s3", "zero", "web", "guition-p4", "c3-zero",
           "elecrow-p4")

# The floor each target's extraction must clear -- a smoke test on the
# EXTRACTION, not on the board: a parser that silently found nothing would
# otherwise pass every check below by having nothing to check. One number for
# the consoles (they freeze the whole shared tree) and a much smaller one for
# the Zero, whose thirteen-module allowlist is the point of it. A specific
# number rather than `> 0`, so the Zero losing half its set still fails here.
MIN_MODULES = {"zero": 12, "c3-zero": 12}
DEFAULT_MIN_MODULES = 40


def _unresolved(target):
    """[(module, path, missing-alternatives)] for `target`, gaps included."""
    mods = frozen_set(target)
    available = set(mods) | MICROPYTHON_BUILTINS | _native_modules(target)
    # Imports the board has DECLARED unreachable (board.toml's
    # [[modules.shared.lazy]]), all of them the Zero's: `moy_carts.save_blocks`
    # reaches the block compiler, and `moy_carts.decode_cover`/`encode_cover`
    # the cover reader, through real try/except ladders, so this suite calls
    # them mandatory and is right to on any board that can reach those
    # functions -- and their only callers are the block editor and Paint,
    # neither of which the Zero freezes. Read from the board file rather than
    # listed here, so the reason lives beside the declaration and adding one
    # is a visible diff in a board's own file (#161).
    if target in BOARD_DIR:
        available |= set(board_config.lazy_imports(BOARD_DIR[target]))
    out = []
    for name, path in sorted(mods.items()):
        if path is None:                   # generated / package: no one source
            continue
        try:
            src = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        for group in import_groups(src, path):
            # A relative import is the host PACKAGE lane. It never resolves on a
            # flat device tree, but it is a legitimate rung of a ladder.
            if group & available or group == {"__relative__"}:
                continue
            out.append((name, path, group))
    return out


@pytest.mark.parametrize("target", TARGETS)
def test_every_frozen_module_can_import_on_its_target(target):
    mods = frozen_set(target)
    floor = MIN_MODULES.get(target, DEFAULT_MIN_MODULES)
    assert len(mods) >= floor, (
        "%s: staging extraction found only %d modules (floor %d)"
        % (target, len(mods), floor))
    failures = ["%s (%s) -> %s" % (name, path.relative_to(ROOT),
                                   ", ".join(sorted(group)))
                for name, path, group in _unresolved(target)
                if (target, name) not in KNOWN_GAPS]
    assert not failures, (
        "%s: frozen modules whose imports cannot resolve on that target:\n  %s"
        % (target, "\n  ".join(failures)))


@pytest.mark.parametrize("target", TARGETS)
def test_every_frozen_string_is_utf_8(target):
    """The freezer reads each string of a module as UTF-8, so a literal with
    half of a surrogate pair stops the whole image."""
    bad = ["%s:%d" % (path.relative_to(ROOT), n.lineno)
           for path in frozen_set(target).values() if path is not None
           for n in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
           if isinstance(n, ast.Constant) and isinstance(n.value, str)
           and any(0xD800 <= ord(c) < 0xE000 for c in n.value)]
    assert not bad, bad


def test_no_known_gap_has_quietly_been_fixed():
    """The ratchet that stops KNOWN_GAPS becoming a place to hide things.

    Every entry must still reproduce. When one stops failing, this test says so
    and the entry -- with its paragraph of reasoning -- gets deleted rather than
    quietly outliving the defect it described.
    """
    live = {(t, name) for t in TARGETS for name, _, _ in _unresolved(t)}
    stale = sorted(set(KNOWN_GAPS) - live)
    assert not stale, (
        "KNOWN_GAPS entries that no longer reproduce -- delete them: %s" % stale)


BOARDS = ("tdeck-mainline", "p4", "guition-s3", "zero", "guition-p4", "c3-zero",
          "elecrow-p4")
# The boards whose `[modules.shared]` is a DENYLIST. The Zero's is an
# allowlist, on the argument its board.toml makes in full: a denylist is right
# when the source tree's default answer is YES, and `runtime/` IS the console,
# which that board is not. The two checks below read denials and would pass
# vacuously there, so they name this tuple instead of BOARDS and the Zero gets
# its own pair further down -- an allowlist's failure mode is the opposite one
# and needs the opposite test.
DENYLIST_BOARDS = ("tdeck-mainline", "p4", "guition-s3", "guition-p4", "elecrow-p4")


@pytest.mark.parametrize("target", BOARDS)
def test_modules_that_cannot_load_on_a_board_are_not_frozen_onto_one(target):
    """A module that RAISES on import is worse than one that is missing.

    Every caller in this tree is guarded, so the failure surfaces as a feature
    that quietly does not exist -- which is how the wallpaper preview stayed
    black on both boards for as long as it has. Keeping the claim in a test as
    well as in the build script means re-adding one of these is a red run and
    not a silent re-import.
    """
    frozen = set(frozen_set(target))
    for name, why in sorted(NEVER_ON_A_BOARD.items()):
        assert name not in frozen, "%s freezes %s -- %s" % (target, name, why)


@pytest.mark.parametrize("target", TARGETS)
def test_no_host_only_module_is_frozen_onto_a_target(target):
    """The mirror-image bug: a module that imports cleanly and then cannot
    work, because it needs a compiler, ctypes, or a subprocess."""
    leaked = sorted(set(frozen_set(target)) & HOST_ONLY[target])
    assert not leaked, "%s freezes host-only modules: %s" % (target, leaked)


# -- the tables above vs. the board files ------------------------------------
#
# `board.toml` and the two tables above describe the same truth twice, and the
# obvious move -- derive the tables from the board files -- is WRONG, so the
# reason is recorded rather than rediscovered.
#
# `HOST_ONLY` and `NEVER_ON_A_BOARD` are tripwires: they exist to go red when
# somebody REMOVES a denial. Derive them from the denials and removing a denial
# removes its own assertion, and the tripwire fires never. So the names stay
# stated independently here, the PROSE lives once (in the board file, beside
# the line that encodes it, per #161), and the two are checked against each
# other in both directions below. Disagreement is the finding either way: a
# board that stopped denying something the policy forbids, or a board denying
# something for a reason nobody wrote down here.


def _kinds(target):
    """{filename: kind} from a board's declared denials."""
    out = {}
    for name, entry in board_config.denials(BOARD_DIR[target]).items():
        out[name] = entry.get("kind", "")
    return out


@pytest.mark.parametrize("target", DENYLIST_BOARDS)
def test_board_toml_denies_everything_the_policy_tables_forbid(target):
    declared = _kinds(target)
    # HOST_ONLY carries names that are not runtime modules at all
    # (`simulate_desktop` is a tool); only the ones a denylist could stage are
    # the board file's business.
    # A module under runtime/host/ is denied by WHERE it lives (no board
    # stages that folder); one anywhere else needs its own host-only denial,
    # so moving it out of host/ without one goes red here.
    src = ROOT / "runtime"
    sources = board_config.shared_sources(src)
    for name in sorted(HOST_ONLY[target] & {Path(n).stem for n in sources}):
        if board_config.host_only(src, sources[name + ".py"]):
            continue
        assert declared.get(name + ".py") == "host-only", (
            "%s/board.toml does not deny %s.py as host-only, and it does not "
            "live in runtime/host/ -- the policy table in this file says it "
            "must never be frozen there" % (target, name))
    for name in sorted(NEVER_ON_A_BOARD):
        assert name + ".py" in declared, (
            "%s/board.toml does not name %s.py at all. NEVER_ON_A_BOARD wants "
            "it denied WITH its reason, and a denylist may name a file that no "
            "longer exists -- that is what makes it a tripwire" % (target, name))


@pytest.mark.parametrize("target", DENYLIST_BOARDS)
def test_every_board_toml_denial_is_explained_and_classified(target):
    """#161: the prose rationale moves WITH the data. An unexplained denial is
    the state this phase existed to leave behind -- a staging list whose
    exclusions were invisible because they were silence."""
    kinds = {"host-only", "never-on-a-board", "tier", "no-consumer"}
    for name, entry in sorted(board_config.denials(BOARD_DIR[target]).items()):
        assert entry.get("kind") in kinds, (
            "%s/board.toml denies %s with kind=%r; expected one of %s"
            % (target, name, entry.get("kind"), sorted(kinds)))
        assert len(entry.get("why", "").split()) >= 8, (
            "%s/board.toml denies %s without saying why" % (target, name))
        if entry["kind"] == "host-only":
            assert Path(name).stem in HOST_ONLY[target], (
                "%s/board.toml calls %s host-only but HOST_ONLY in this file "
                "does not -- one of the two is wrong" % (target, name))
        if entry["kind"] == "never-on-a-board":
            assert Path(name).stem in NEVER_ON_A_BOARD, (
                "%s/board.toml classes %s never-on-a-board but this file's "
                "table does not carry it" % (target, name))
        if entry["kind"] != "never-on-a-board":
            assert name in board_config.shared_sources(ROOT / "runtime"), (
                "%s/board.toml denies %s, which is not a runtime module. Only "
                "a never-on-a-board TRIPWIRE may name a file that is not there"
                % (target, name))


# -- the allowlist half (the Zero, 2026-08-29) --------------------------------
#
# The two checks above are a denylist's contract: every EXCLUSION is explained.
# An allowlist's contract is the mirror image -- every INCLUSION is explained,
# because there the silent failure is a module that quietly stopped being
# staged, not one that quietly started. Both are the same #161 rule ("the
# rationale moves with the data") applied to the shape the board actually has.


def test_the_zero_declares_its_staging_shape_and_the_others_keep_theirs():
    """Which shape a board uses is a CLAIM ABOUT THE BOARD, and it is declared.

    `runtime/` is the console. A console board denies by exception because the
    default answer there is yes; the Zero has no console, so its default answer
    is no and forty denials saying "there is no console" would be noise with a
    hole in it (the forty-first module nobody adds). Pinned in both directions
    so a board silently changing shape -- which would silently change what it
    freezes -- is a failing test rather than a diff nobody reads.
    """
    for target in DENYLIST_BOARDS:
        assert board_config.shared_strategy(BOARD_DIR[target]) == "denylist", (
            "%s stopped denying by exception -- read its board.toml diff"
            % target)
    assert board_config.shared_strategy(ZERO) == "allowlist"


def test_every_zero_staging_group_says_what_the_board_does_with_it():
    """An allowlist entry with no reason is a list somebody will prune wrongly.

    Same eight-word floor the denials get, applied to the groups -- and applied
    to the DEVICE allowlist too, which is the shape every board already uses
    and which nothing checked before this board arrived with only four device
    modules to its name.
    """
    cfg = board_config.load(ZERO)
    shared = cfg["modules"]["shared"]
    groups = shared.get("group", [])
    assert groups, "the Zero's [modules.shared] allowlist has no groups"
    for section, entries in (("shared", groups),
                             ("device", cfg["modules"]["device"]["group"])):
        for entry in entries:
            assert entry.get("files"), "an empty %s group" % section
            assert len(entry.get("why", "").split()) >= 8, (
                "the Zero stages %s with no reason recorded"
                % ", ".join(entry["files"]))
    for entry in shared.get("lazy", []):
        assert len(entry.get("why", "").split()) >= 8, (
            "the Zero declares %s lazy with no reason" % entry.get("module"))


# The apps' services' modules (device/zero_svc.py, #256), on a Zero whose
# image runs them (it takes moycore) and on no other.
SERVICES_ONLY = ("zero_svc", "app_keys", "app_secrets")
# Works offline (device/zero_offline.py), on a Zero whose image has an
# updater to fetch the add-on by: its partition table has a second app slot.
UPDATER_ONLY = ("zero_offline",)


def _updater(board):
    import glob
    return any("ota_1" in open(f).read()
               for f in glob.glob(str(board / "boards" / "*" / "partitions*.csv")))


@pytest.mark.parametrize("board", [ZERO, C3_ZERO], ids=["xiao_zero", "c3_zero"])
def test_every_module_the_zero_makes_first_is_on_its_image(board):
    """zero_host.serve imports LASTING before anything else allocates, so a
    page session's heap keeps one free run; a name the image does not carry
    is skipped without a word, and its namespace lands among the boot's
    garbage again."""
    tree = ast.parse((ROOT / "device" / "zero_host.py").read_text())
    lasting = [ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
               and [t.id for t in n.targets if isinstance(t, ast.Name)] == ["LASTING"]]
    assert lasting and lasting[0], "zero_host names no LASTING modules"
    staged = set(board_config.staged_modules(board, ROOT))
    services = "moycore" in board_config.native_modules(board, ROOT)
    updater = _updater(board)
    missing = [n for n in lasting[0] if n + ".py" not in staged
               and (services or n not in SERVICES_ONLY)
               and (updater or n not in UPDATER_ONLY)]
    assert not missing, "%s does not stage %s" % (board.name, missing)


def _console_only(module):
    """The names `module`'s table has only on a console: the rows between
    `#ifdef MOY_CONSOLE` (native/moy_kernel/moy_console.h) and its `#endif`."""
    text = (ROOT / "native" / module / ("mod%s.c" % module)).read_text()
    rows = "".join(re.findall(r"^    #ifdef MOY_CONSOLE\n(.*?)^    #endif", text, re.M | re.S))
    return set(re.findall(r"MP_ROM_QSTR\(MP_QSTR_(\w+)\), MP_ROM_PTR", rows))


@pytest.mark.parametrize("board", [ZERO, C3_ZERO], ids=["xiao_zero", "c3_zero"])
def test_no_module_of_a_zero_asks_for_what_only_a_console_has(board):
    """A name left out of a Zero's image fails where a request first asks for
    it, on the board alone: the host's build has every name. (An import of
    `moy_ufiles`, left out whole, is the closure test's.)"""
    only = {m: _console_only(m) for m in ("moy_spine", "moy_store")}
    assert "BackStack" in only["moy_spine"] and "journal_base" in only["moy_store"]
    looked, asked = set(), []
    for name in sorted(board_config.staged_modules(board, ROOT)):
        for path in [p for d in ("runtime", "device") for p in (ROOT / d).rglob(name)]:
            tree = ast.parse(path.read_text())
            native = {a.asname or a.name: a.name for n in ast.walk(tree)
                      if isinstance(n, ast.Import) for a in n.names if a.name in only}
            looked |= set(native.values())
            asked += ["%s: %s.%s" % (name, native[n.value.id], n.attr) for n in ast.walk(tree)
                      if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                      and n.attr in only.get(native.get(n.value.id), ())]
    assert looked == set(only), "the Zero's modules import neither: the check looks past them"
    assert not asked, "%s asks for what its image leaves out: %s" % (board.name, asked)


def _fat_off(board):
    """Whether the board's MicroPython config takes MICROPY_VFS_FAT back from
    the port's compile line."""
    heads = sorted(board.glob("boards/*/mpconfigboard.h"))
    assert heads, "%s has no mpconfigboard.h" % board.name
    lines = [ln.split("//")[0].split() for h in heads for ln in h.read_text().splitlines()]
    return (["#undef", "MICROPY_VFS_FAT"] in lines
            and ["#define", "MICROPY_VFS_FAT", "(0)"] in lines)


@pytest.mark.parametrize("board", sorted(
    p.parent for p in (ROOT / "firmware").glob("*/board.toml")
    if list(p.parent.glob("boards/*/mpconfigboard.h"))), ids=lambda b: b.name)
def test_an_image_carries_fat_only_where_a_card_or_a_drive_mounts(board):
    """FAT is the card's and the USB drive's filesystem (native/moy_sd,
    native/moy_usbdisk); a board that stages neither keeps its store on the
    internal flash's LittleFS and compiles the port's FAT, VfsFat and the
    store's FAT volumes out (moy_vol.h's MOY_VOL_FAT follows the switch). A
    board with a card that lost FAT would mount nothing."""
    native = set(board_config.native_modules(board, ROOT))
    mounts = bool(native & {"moy_sd", "moy_usbdisk"})
    assert _fat_off(board) == (not mounts), (
        "%s %s a card or a drive and builds %s FAT"
        % (board.name, "stages" if mounts else "stages neither",
           "without" if mounts else "with"))


def test_the_zero_stages_the_sync_stack_and_nothing_that_draws():
    """The board's whole identity, as an invariant.

    The positive half is the owner call of 2026-08-25 ("the Zero supports all
    features"): before it, the board carried the minimum that BOOTS, which meant
    `moy_sync.file_folders()` found no store module and answered None -- read as
    "refuse" everywhere, so the board 404'd /files.json and the kid's drawings
    could not travel. Every name below is a feature, not a dependency detail.

    The negative half is what makes two OTA slots fit in 8MB: a module that
    draws is a module this board pays for twice and never calls. The store's
    umbrella (`moy_carts`) and the leaves only it imports are a console's
    editor, shelf and on-glass undo: a Zero imports each name from its leaf,
    and every module it stages is made at its start in a C3's 64 KB heap
    (tests/test_zero_heap.py).
    """
    staged = set(board_config.staged_modules(ZERO, ROOT))
    for name in ("moy_sync.py", "moy_fs.py",          # the 3.4 RPC
                 "moy_store_base.py",                 # #108 files sync: the layout
                 "moy_seed.py", "moy_docs.py",        # ...the store's seed and documents
                 "ticks.py",                          # the transport's clock leaf
                 "moy_webhost.py",
                 "moy_ota.py"):                       # #53, wired 2026-08-29
        assert name in staged, "the Zero no longer stages %s" % name
    for name in ("moy_carts.py", "moy_pack.py", "moyimg.py", "moy_journal.py"):
        assert name not in staged, (
            "the Zero stages %s, the console's store umbrella or a leaf only it "
            "imports: import the name from its leaf" % name)
    # The transport is the kernel's (native/moy_net): the setup form, the
    # store host and /gpio over its webhost.
    assert "moy_webserver.py" not in staged
    for name in ("console.py", "wm.py", "wm_windowed.py", "device_canvas.py",
                 "launcher_layer.py", "editors_code.py",
                 "cart_api.py", "device_boot.py", "blocks.py"):
        assert name not in staged, (
            "the Zero stages %s -- it has no glass and runs no carts; if that "
            "changed, the partition table's slot arithmetic changed with it"
            % name)


def test_the_two_boards_differ_by_exactly_the_presentation_tier():
    """The whole point of the flip, stated as an invariant.

    Two boards, one shared tree: the difference between their frozen consoles
    should be a TIER (a 320x240 fullscreen stack vs a 1024x600 windowed desk),
    not an accident of who remembered to edit which shell script. When this
    fails, read the diff before changing the test -- either a real tier
    difference just appeared, or a module went missing from one board.
    """
    tdeck = set(board_config.denials(TDECK))
    p4 = set(board_config.denials(P4))
    assert tdeck - p4 == {"wm_windowed.py", "wm_desk.py", "wm_chrome.py", "wm_parts.py", "wm_route.py", "wm_paint.py", "wm_overlays.py",
                         "wm_strip.py", "wm_strip_ui.py", "desk_ui.py", "desk_surface.py", "editor_desk.py"}, (
        "the S3 denies these and the P4 does not: %s" % sorted(tdeck - p4))
    assert p4 - tdeck == set(), (
        "the P4 denies modules the S3 stages: %s" % sorted(p4 - tdeck))
    # The Guition is the SAME fullscreen tier as the T-Deck, so its shared
    # denials must agree with the T-Deck's exactly -- a third statement of the
    # same tier claim, compared instead of copied.
    guition = set(board_config.denials(GUITION))
    assert guition == tdeck, (
        "the Guition's shared denials differ from the T-Deck's -- guition only:"
        " %s; tdeck only: %s"
        % (sorted(guition - tdeck), sorted(tdeck - guition)))


def test_the_two_tdeck_builds_stage_the_same_shared_console():
    """One board, two build systems, and they must not become two consoles.

    `firmware/lilygo_t_deck_plus_mainline` is the SAME physical T-Deck as
    `firmware/lilygo_t_deck_plus_mainline`, rebuilt on mainline MicroPython.
    Same glass, same 320x240 tier, same `wm.FullscreenStackWM` -- so their
    shared-module DENIALS must agree exactly. A difference here is either a
    module one build forgot or a tier claim nobody wrote down, and both are
    worth failing over while the two targets coexist.

    Their DEVICE staging is deliberately not compared: the two boards' device
    allowlists differ on purpose (the T-Deck drives SD/I2S/diag pieces the P4
    does not), and that difference is each board.toml's to declare.
    """
    fork = board_config.denials(TDECK)
    mainline = board_config.denials(TDECK_MAINLINE)
    assert set(fork) == set(mainline), (
        "the two T-Deck builds deny different shared modules -- fork only: %s; "
        "mainline only: %s"
        % (sorted(set(fork) - set(mainline)), sorted(set(mainline) - set(fork))))
    kinds_differ = sorted(n for n in fork
                          if fork[n].get("kind") != mainline[n].get("kind"))
    assert not kinds_differ, (
        "the two T-Deck builds classify the same denial differently: %s"
        % kinds_differ)


def test_the_mainline_tdeck_stages_no_module_that_needs_the_fork():
    """Tripwire: names the staged trees must never grow.

    `tdeck_display.py`, `moy_compositor.py` and `moy_canvas.py` drove
    `lcd_bus`/`lvgl` and died with the fork (2026-08-17) -- if one of those
    names reappears in a shared tree it should be by decision, not by drift.
    `moy_runtime.py` and `moybyte_shell.py` are BOARD-AUTHORED boot-spine files
    (tracked in each board's `modules/`), and a shared module of the same name
    would SHADOW them, since staging and authorship freeze into one flat
    namespace. That is why `[modules.device]` in the board file is an ALLOWLIST
    and has to stay one.
    """
    staged = set(board_config.staged_modules(TDECK_MAINLINE, ROOT))
    forbidden = {"tdeck_display.py", "moy_compositor.py", "moy_canvas.py",
                 "moy_runtime.py", "moybyte_shell.py"}
    leaked = sorted(staged & forbidden)
    assert not leaked, (
        "the T-Deck stages modules that would shadow board-authored files "
        "or revive fork-only drivers: %s" % leaked)


def test_the_frozen_set_is_derived_from_the_declaration():
    """The staleness this whole file exists to defeat.

    `modules/` is gitignored on both boards and never cleaned, so a module
    dropped from a staging list keeps working on every machine that has built
    before. Deriving the frozen set from that directory would inherit exactly
    the blind spot that let the P4 web console break unnoticed. (The stager
    PRUNES that directory now -- `board.toml`'s `prune` -- but a build that has
    not run yet cannot have pruned anything, so the derivation still has to
    come from the declaration.)

    Board-AUTHORED modules do legitimately live in `modules/` (they are tracked,
    and the P4 whitelists seven of them in .gitignore). What must never happen is
    reading a STAGED copy -- an untracked file some previous build left behind.
    """
    for target in TARGETS:
        untracked = []
        for name, path in frozen_set(target).items():
            if path is None or "/modules/" not in str(path):
                continue
            rel = str(path.relative_to(ROOT))
            r = subprocess.run(["git", "ls-files", "--error-unmatch", rel],
                               cwd=ROOT, capture_output=True)
            if r.returncode != 0:
                untracked.append(rel)
        assert not untracked, (
            "%s: frozen set includes untracked staged copies (stale-build risk):"
            "\n  %s" % (target, "\n  ".join(untracked)))


def test_the_native_tripwire_agrees_with_the_native_declaration():
    """Two statements of one truth, compared -- the same discipline the shared
    Python denials get, applied to the C modules (#161).

    NATIVE above is a hand-written tripwire: the modules each image's imports
    may resolve against. board.toml [native.shared] is the declaration a build
    actually stages. Each board's row must equal its declared shared modules
    plus the board-AUTHORED ones in its own native/ tree -- derived from the
    tree, not restated, so a new board module joins the comparison by
    existing. The web target has no [native] section (its emscripten staging
    is structurally different) and stays hand-listed."""
    for target, board_dir in (("tdeck-mainline", TDECK_MAINLINE), ("p4", P4),
                              ("guition-s3", GUITION),
                              ("guition-p4", GUITION_P4), ("zero", ZERO),
                              ("c3-zero", C3_ZERO),
                              ("elecrow-p4", ELECROW_P4)):
        shared = set(board_config.native_modules(board_dir, ROOT))
        authored = {p.name for p in (board_dir / "native").iterdir()
                    if p.is_dir() and not p.name.startswith(".")
                    and (p / "micropython.cmake").exists()}
        assert shared | authored == NATIVE[target], (
            "%s: NATIVE tripwire %s != declaration %s + board-authored %s"
            % (target, sorted(NATIVE[target]), sorted(shared),
               sorted(authored)))


def test_every_authored_web_module_reaches_the_bundle():
    """build.sh copies the runner's own modules BY NAME, and a name left out of
    that list fails in the quietest way this tree has.

    `update_link.py` was missing from it for the whole life of the feature. The
    import that needs it sits inside a try/except that prints to a WORKER
    console, the page went on reporting an updater because that message is sent
    when the board's PROBE answers rather than when the console binds one, and
    the browser suite asserted on the message. Green everywhere; no update row
    on the one board whose only screen is that page.

    So: every module in the directory is in the copy loop, and the two lists
    that disagreed are one derivation now.
    """
    # COMMENTS STRIPPED. A first version of this grepped the whole file and
    # passed its own mutation test, because the comment above the copy loop
    # names `update_link.py` -- the check has to read what the script DOES.
    sh = "\n".join(line.split("#", 1)[0]
                   for line in (WEB / "build.sh").read_text(encoding="utf-8")
                                                 .splitlines())
    authored = sorted(p.stem for p in WEB.glob("*.py")
                      if p.stem not in WEB_HOST_ONLY)
    assert len(authored) >= 4, authored
    for name in authored:
        assert name in sh, (
            "%s.py is an authored web module and build.sh never copies it into "
            "the stage -- it will ImportError at runtime" % name)
    for name in sorted(WEB_HOST_ONLY):
        if (WEB / (name + ".py")).exists():
            assert name not in sh, (
                "%s.py is a host dev tool and must not enter the image" % name)


# The C the browser's build leaves out (variant/mpconfigvariant.mk), by the
# flag that gates it in each module's C: the names those `#if` blocks hold in
# the module table are ABSENT from the wasm's module.
WEB_ABSENT_FLAGS = {
    "moy_glass": ("MOY_GLASS_PRESENT", ROOT / "native" / "moy_glass" / "modmoy_glass.c"),
    "moy_net": ("MOY_NET_SERVE", ROOT / "native" / "moy_net" / "modmoy_net.c"),
    "moy_input": ("MOY_INPUT_DRIVERS", ROOT / "native" / "moy_input" / "modmoy_input.c"),
}


def _gated_table_names(src, flag):
    """The module-table names between `#if FLAG` and its `#endif`."""
    names, depth = set(), 0
    for line in src.splitlines():
        s = line.strip()
        if depth:
            if s.startswith("#if"):
                depth += 1
            elif s.startswith("#endif"):
                depth -= 1
            else:
                names.update(re.findall(r"MP_ROM_QSTR\(MP_QSTR_(\w+)\)", s))
        elif s == "#if " + flag:
            depth = 1
    return names


def test_the_web_build_reaches_no_board_only_name_unprobed():
    """The browser's build leaves `moy_glass`'s compositors, `moy_net`'s
    serving half and `moy_input`'s drivers out, and their names are ABSENT
    from its modules, never stubs; `moy_input`'s event rings stay. A web module that names one outright (`moy_net.web_start`, `from
    moy_net import ota_verify`) raises where every board passes; it asks with
    getattr/hasattr instead, which this does not see as a use."""
    mk = (WEB / "variant" / "mpconfigvariant.mk").read_text(encoding="utf-8")
    absent = {}
    for mod, (flag, path) in WEB_ABSENT_FLAGS.items():
        assert re.search(r"^%s\s*:?=\s*0\s*$" % flag, mk, re.M), (
            "the web variant no longer sets %s=0" % flag)
        assert flag in (path.parent / "micropython.mk").read_text(encoding="utf-8")
        absent[mod] = _gated_table_names(path.read_text(encoding="utf-8"), flag)
        face = path.with_name(path.stem + "_face.h")       # its generated rows
        if face.exists():
            absent[mod] |= _gated_table_names(face.read_text(encoding="utf-8"), flag)
    assert {"DsiCompositor", "RotatedCompositor", "front"} <= absent["moy_glass"]
    assert {"web_start", "wc_on", "web_open", "ota_verify", "dns_start"} <= absent["moy_net"]
    assert not absent["moy_net"] & {"encode_batch", "sync_batch", "sync_apply"}
    assert {"keyboard", "touch", "trackball", "ble"} <= absent["moy_input"]
    assert not absent["moy_input"] & {
        "InputTable", "HostInputTable", "InputSource", "Pointer", "pointer_state",
        "ball_coast", "kick", "reader", "events", "pending", "post", "hid_usage"}

    bad = []
    for name, path in sorted(frozen_set("web").items()):
        if path is None or path.suffix != ".py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        alias = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.name in absent:
                        alias[a.asname or a.name] = a.name
            elif isinstance(node, ast.ImportFrom) and node.module in absent:
                bad += ["%s: from %s import %s" % (name, node.module, a.name)
                        for a in node.names if a.name in absent[node.module]]
        for node in ast.walk(tree):
            if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                    and node.value.id in alias
                    and node.attr in absent[alias[node.value.id]]):
                bad.append("%s:%d: %s.%s" % (name, node.lineno, alias[node.value.id],
                                             node.attr))
    assert not bad, bad
