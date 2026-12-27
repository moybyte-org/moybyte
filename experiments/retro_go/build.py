"""Build the Retro-Go cart, retro_go.moy: its library and a module for each
core, native per chip or wasm.

    python3 experiments/retro_go/build.py [library|gbc|nes ...] [--chip host|esp32s3|esp32p4|wasm]

With no name it builds the library and every core for the chip. Retro-Go
(.src/, fetch.sh) compiles unmodified as its SDL2 target, with
port/SDL2/SDL.h in front of SDL and port/moy_sdl.c the cart's hooks; a core's
entry is port/main_core.c. A chip's module is <core>.<chip>.elf, which
tools/elf_cart.py links with the SDK's adapter; the wasm module is
<core>.wasm, built by wasi-sdk's clang as a compiled cart's is
(tools/wasm_cart.py) and then run through Binaryen's Asyncify, which the
port's coroutines are made of (port/step_coro.c). The library, port/library.c,
is main.<chip>.elf the same way, and main.wasm for the browser and a console
whose user keeps native code off (built with the host's).
"""

import argparse
import glob
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
# Where fetch.sh put the sources: beside this file, or in the bench's cache
# (tools/retro_bench.py --fetch), which a board pass builds from.
TREES = os.environ.get("MOYBYTE_RETRO_TREES") or HERE
SRC = os.path.join(TREES, ".src")
RG = os.path.join(SRC, "components", "retro-go")
CORE = os.path.join(SRC, "retro-core")
PORT = os.path.join(HERE, "port")
sys.path.insert(0, ROOT)
# A file a module names (__FILE__) is named from here, so that a build gives
# the same bytes in any folder.
NAMES = ["-fmacro-prefix-map=%s/=" % d for d in (ROOT, HERE, TREES)]

# What each core compiles beside Retro-Go's system: its emulator's C and its
# front end, and its include folders.
CORES = {
    "gbc": (["components/gnuboy/*.c", "main/main_gbc.c"], ["components/gnuboy", "main"]),
    "nes": (["components/nofrendo/*.c", "components/nofrendo/nes/*.c",
             "components/nofrendo/mappers/*.c", "main/main_nes.c"],
            ["components/nofrendo", "main"]),
    # The sound folder's other files are its FM chip's, all of them `#if 0`.
    "sms": (["components/smsplus/*.c", "components/smsplus/sound/sn76489.c",
             "components/smsplus/sound/sound.c", "main/main_sms.c"],
            ["components/smsplus", "components/smsplus/sound", "main"]),
    "pce": (["components/pce-go/*.c", "main/main_pce.c"], ["components/pce-go", "main"]),
}
CART = os.path.join(HERE, "retro_go.moy")

# The Master System module's Z80, MAME's (.mame/, fetch.sh) under
# port/moy_z80.cpp, in the place of the one SMS Plus came with, whose terms
# do not let it be given away with GPL code.
MAME = os.path.join(TREES, ".mame")
PORT_OF = {"sms": (["moy_z80.cpp"], [os.path.join(PORT, "mame"), MAME])}

# The GBA module: midworld/gpsp (.gpsp/, fetch.sh), libretro's gpSP, under
# port/gba.c as its frontend; its RV32 JIT on the P4, its interpreter
# elsewhere. The sources are its Makefile.common's.
GPSP = os.path.join(TREES, ".gpsp")
GPSP_CORE = ["main.c", "gba_memory.c", "gba_rom_scan.c", "savestate.c", "input.c", "sound.c",
             "cheats.c", "memmap.c", "serial.c", "gbp.c", "rfu.c", "serial_proto.c",
             "libretro/libretro.c", "gba_cc_lut.c", "video.cc", "cpu.cc"] + [
    "libretro/libretro-common/" + f for f in (
        "compat/compat_posix_string.c", "compat/compat_strl.c", "compat/fopen_utf8.c",
        "encodings/encoding_utf.c", "file/file_path.c", "file/file_path_io.c",
        "streams/file_stream.c", "string/stdstring.c", "time/rtime.c",
        "vfs/vfs_implementation.c")]
GPSP_JIT = ["cpu_threaded.c"] + ["riscv/" + f for f in (
    "rv32_arm_alu.c", "rv32_arm_branch.c", "rv32_arm_mul.c", "rv32_codegen.c",
    "rv32_fallback.c", "rv32_platform.c", "rv32_thumb_alu.c", "rv32_stub.S",
    "rv32_arm_memory.c", "rv32_arm_system.c", "rv32_block_emit.c", "rv32_block_link.c",
    "rv32_ram_units.c", "rv32_thumb_memory.c", "rv32_flow_timing.c", "rv32_arm_flow_alu.c",
    "rv32_arm_flow_full.c", "rv32_thumb_flow_full.c", "rv32_block_runtime.cc",
    "rv32_arm_io.S", "rv32_arm_palette.S", "rv32_interpreter_stub.S", "rv32_rom_load.S",
    "rv32_thumb_multi_ram.S", "rv32_thumb_ram_helper.S", "rv32_thumb_ram_store.S",
    "rv32_thumb_exit_shared.S")]
# The PlayStation module: midworld/pcsx-esp32 (.pcsx/, fetch.sh), PCSX
# ReARMed with its RV32 recompiler, under port/ps1.c as its frontend; the
# sources are its components/pcsx/CMakeLists.txt's, of the P4's vector (PIE)
# paths those PCSX_PIE names.
PCSX = os.path.join(TREES, ".pcsx", "components", "pcsx")
PCSX_CORE = ["core/libpcsxcore/" + f for f in (
    "cdriso.c", "cdrom.c", "cdrom-async.c", "cheat.c", "database.c", "decode_xa.c", "mdec.c",
    "misc.c", "plugins.c", "ppf.c", "psxbios.c", "psxcommon.c", "psxcounters.c", "psxdma.c",
    "psxhw.c", "psxinterpreter.c", "psxmem.c", "psxevents.c", "r3000a.c", "sio.c", "gpu.c",
    "pad.c", "gte.c", "gte_nf.c", "gte_divider.c")] + [
    "spu/spu_core.c", "core/plugins/dfsound/dma.c", "core/plugins/dfsound/freeze.c",
    "core/plugins/dfsound/registers.c", "core/plugins/dfsound/spu.c",
    "core/plugins/dfsound/out.c", "core/plugins/dfsound/nullsnd.c",
    "core/plugins/gpulib/gpu.c", "core/plugins/gpulib/vout_pl.c", "core/plugins/gpulib/prim.c",
    "core/plugins/gpu_unai/gpulib_if.cpp", "core/frontend/cspace.c", "unai/unai_sprite.c",
    "unai/unai_fill.c", "core/frontend/libretro.c", "core/frontend/main.c",
    "core/frontend/plugin.c", "core/deps/libchdr/deps/miniz-3.1.2/miniz.c"]
# Its polygons by pcsx-esp32's own spans, and on a P4 its rows of them in
# assembly, in place of the core's (PLAIN's "polys").
PCSX_POLYS = ["unai/unai_poly.c", "cspace/cspace_rgb565.c"]
PCSX_ROWS = ["unai/unai_poly_rows.S", "unai/unai_poly_gt.S", "unai/unai_poly_gt_8.S", "unai/unai_poly_gt_b0.S", "unai/unai_poly_rows_il.S",
             "unai/unai_poly_gt_il.S"]
# ... and its vector passes, on a console that keeps the vector unit for a
# module (PLAIN's "pie" leaves them out): the sound's mixing.
PCSX_PIE = ["spu/spu_mix.c", "spu/spu_mix_esp_pie.S"]
# What those take of ESP-IDF, for their first call's check against the C.
PCSX_IDF = {
    "sdkconfig.h": "#define CONFIG_PCSX_RV32REC 1\n",
    "esp_cpu.h": "#define esp_cpu_get_cycle_count() 0u\n",
    "esp_timer.h": "#define esp_timer_get_time() 0\n",
    "esp_log.h": "#ifdef PS1_SCRIPT\n#define ESP_LOGI(tag, ...) fprintf(stderr, __VA_ARGS__), fprintf(stderr, \"\\n\")\n"
                 "#else\n#define ESP_LOGI(tag, ...) ((void)0)\n#endif\n"
                 "#define ESP_LOGE(tag, ...) fprintf(stderr, __VA_ARGS__), fprintf(stderr, \"\\n\")\n",
    "esp_heap_caps.h": "#include <sys/mman.h>\n#define heap_caps_aligned_alloc(to, size, caps) "
                       "mmap(0, size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0)\n"
                       "#define heap_caps_free(p) munmap(p, sizeof *(p))\n",
}
PCSX_INTERP = ["core/libpcsxcore/new_dynarec/emu_if.c"]
# The core's GPU drawn on a thread of its own (port/ps1.c, THE RENDERER),
# where a module has threads.
PCSX_ASYNC = ["core/plugins/gpulib/gpu_async.c"]

# The Mega Drive module: clownmdemu (.clownmdemu/, fetch.sh), every part of
# it one author's, under port/gen.c as its frontend. The sources are its
# CMakeLists.txt's and its two CPUs' (each of those a unity file), without
# the Mega CD's boot ROM, which fetch.sh takes out.
CLOWN = os.path.join(TREES, ".clownmdemu")
CLOWN_CORE = ["source/" + f for f in (
    "bus-common.c", "bus-sub-m68k.c", "cdc.c", "cdda.c",
    "controller.c", "controller-manager.c", "controller-multitap-ea.c",
    "controller-multitap-sega.c", "fm.c", "fm-channel.c", "fm-lfo.c",
    "fm-phase.c", "io-port.c", "log.c", "low-pass-filter.c", "pcm.c", "sync.c")]
CLOWN_Z80 = "libraries/clownz80/unity.c"        # its own, which only `--plain z80` builds
# Its 68000 is Musashi (.musashi/, fetch.sh), MIT, under port/gen_m68k.c, in
# the place of the core's own (clown68000), which needs setjmp: the SDK's C
# library has none, and wasm has it only with exceptions.
MUSASHI = os.path.join(TREES, ".musashi")
# Its Z80 is MAME's, as the Master System module's is, under
# port/gen_z80.cpp: it has the instructions the core's own leaves out, and
# is far quicker.
# Its bus-main-m68k.c, bus-z80.c and clownmdemu.c are compiled in
# port/gen_core.c, their calls to draw a line the frontend's, its vdp.c in
# port/gen_lines.c and its psg.c in port/gen_psg.c.

# What a P4's core runs and its JITs emit, the boards' v1.3 silicon being the
# least: Zcb, and no Zba, Zbb or Zbs, which trap there (they come with v3).
P4_ISA = "-march=rv32imafc_zicsr_zifencei_zcb"
# The assembler alone takes the vector unit, in v1's encodings (which its
# `.option arch` does not give): the compiler makes no use of it.
P4_ASM = "-Wa,-march=rv32imafc_zicsr_zifencei_zcb_xesppie"
# An emulator's module is built for speed: a P4 module's default is size
# (tools/elf_cart.py's chip table, for the modules that run in place), and
# these two are relocated.
P4_OPT = "-O2"
JIT_EXT = {"ZBA": 0, "ZBB": 0, "ZBS": 0, "RVC": 1, "ZCB": 1}

# The port's own files beside moy_sdl.c and the core's entry, per target
# (README.md).
NATIVE = ["step_pthread.c", "moy_task.c", "moy_files.c", "moy_time.c", "moy_rg_room.c"]
WASM = ["step_coro.c", "sp.s", "moy_wasi.c"]

# Binaryen's wasm-opt: WASM_OPT, else the browser build's emsdk.
WASM_OPT = os.environ.get("WASM_OPT") or os.path.join(
    ROOT, "firmware", "web_runner", ".build", "emsdk", "upstream", "bin", "wasm-opt")


def port_files(stem, chip):
    """The port's own files `stem`'s module for `chip` compiles."""
    if stem == "gba":
        own = ["gba.c", "moy_rg_match.c", "moy_rg_save.c"] + ([] if chip == "esp32p4" else ["gba_cpu.cc"])
    elif stem == "ps1":
        own = ["ps1.c", "moy_rg_match.c", "moy_rg_save.c"] + (["ps1_regs.S"] if chip == "esp32p4" else []) + (
            ["ps1_script.c"] if "-DPS1_SCRIPT" in FLIPS else [])
    elif stem == "snes":
        own = ["faust/snes.c", "faust/rt.c", "faust/pages.cpp", "moy_rg_match.c", "moy_rg_save.c"]
    elif stem == "gen":
        own = ["gen.c", "gen_beside.c", "gen_core.c", "gen_fm.c", "gen_lines.c", "gen_m68k.c", "gen_pages.c",
               "gen_psg.c", "moy_rg_match.c", "moy_rg_save.c"] + ([] if "z80" in PLAIN else ["gen_z80.cpp"])
        return own + (["moy_wasi.c"] if chip == "wasm" else ["moy_rg_room.c"])
    else:
        return ["moy_sdl.c", "moy_rg_display.c", "moy_rg_input.c", "moy_rg_system.c",
                "moy_rg_utils.c", "moy_rg_state.c", "moy_rg_match.c", "moy_rg_save.c", "save_core.c",
                "console_font.c", "main_core.c"] + (WASM if chip == "wasm" else NATIVE) + PORT_OF.get(stem, ([], []))[0]
    return own + (["moy_wasi.c"] if chip == "wasm" else ["moy_files.c", "moy_time.c", "moy_rg_room.c"])


def sources(core, chip):
    files = []
    for pat in ("*.c", "drivers/audio/*.c", "libs/cJSON/*.c",
                "libs/lodepng/*.c", "libs/miniz/*.c"):
        files += sorted(glob.glob(os.path.join(RG, pat)))
    # The port is the SDL2 sink (moy_sdl.c): Retro-Go's paces by the wall clock.
    # rg_display.c, rg_input.c, rg_system.c and rg_utils.c come in through
    # the port's moy_rg_display.c, moy_rg_input.c, moy_rg_system.c and
    # moy_rg_utils.c.
    out = {os.path.join(RG, f) for f in ("drivers/audio/sdl2.c", "rg_display.c", "rg_input.c",
                                         "rg_system.c", "rg_utils.c")}
    files = [f for f in files if f not in out]
    for pat in CORES[core][0]:
        files += sorted(glob.glob(os.path.join(CORE, pat)))
    return files + [os.path.join(PORT, f) for f in port_files(core, chip)]


STATE = []     # --state: ["-DMOY_RG_STATE"], each update's state in pmem (moy_rg_state.c), and --room's and
               # --stats' own
PROF = []      # --prof: ["-DGEN_PROF"], the Mega Drive module's parts timed (port/gen.c)
GEN_PARTS = ["rest", "68k", "z80", "vdp", "fm", "psg", "mix", "wait"]        # port/gen.c's P_
# What the Mega Drive module does in place of its core, each by its own switch
# (--plain NAME takes it out, which is the reference check_gen.py plays):
# the 68000's direct way to memory (port/gen_bus.h), MAME's Z80
# (port/gen_z80.cpp, the one part that is not to the core's own result, but to
# the chip's: gen_z80_check.py), the turns of its loops that only wait gone
# over at once, a line
# drawn a tile row at a time (port/gen_lines.c), the FM chip's sound from a
# chip of its own, a run of samples at a time (port/gen_fm.c), the PSG's a
# level at a time (port/gen_psg.c), and the thread that makes the FM's and
# draws the lines (port/gen_beside.c).
GEN_FAST = {"68k": ([], ["-DGEN_PLAIN_68K"]),
            "z80": ([], ["-DGEN_PLAIN_Z80"]),
            "waits": ([], ["-DGEN_PLAIN_WAITS"]),
            "vdp": (["-DCLOWNMDEMU_VRAM_HOOK"], ["-DGEN_PLAIN_VDP"]),
            "fm": ([], ["-DGEN_PLAIN_FM"]),
            "psg": ([], ["-DGEN_PLAIN_PSG"]),
            "beside": ([], ["-DGEN_PLAIN_BESIDE"])}
# What a build leaves out: names of GEN_FAST's, and "polys", the PlayStation
# module with the core's own polygons (check_ps1.py's reference).
PLAIN = []
AHEAD = []     # --ahead: ["-DGEN_AHEAD"], the emulator on a thread of its own (port/gen.c)
# The PlayStation module's check and measuring builds (port/ps1_script.c): --script,
# ["-DPS1_SCRIPT"], plays the cart's flips.ref and logs its frames' time; --budget, that and
# ["-DPS1_BUDGET"], where in the core the time went; --flips, --script and ["-DPS1_FLIPS"], a
# frame an update and each picture held to the list's; --inline, ["-DPS1_INLINE"], the GPU
# drawn by the emulator.
FLIPS = []


def flags(core):
    inc = [PORT, RG] + [os.path.join(RG, "libs", lib) for lib in ("cJSON", "lodepng", "miniz")] + [
        os.path.join(CORE, d) for d in CORES[core][1]] + PORT_OF.get(core, ([], []))[1]
    return ["-DRG_TARGET_SDL2", "-DRETRO_GO", "-DCJSON_HIDE_SYMBOLS",
            '-DRG_BUILD_INFO="moybyte"', "-Dfreopen=moy_rg_freopen", "-DMINIZ_NO_TIME",
            '-DMOY_RG_CORE="%s"' % core, "-DMOY_RG_CORE_%s" % core.upper(),
            "-DMOY_RG_ENTRY=%s_main" % core] + STATE + [
            "-include", "stdlib.h", "-Wno-error", "-w"] + ["-I" + d for d in inc]


def bios_c():
    """gpSP's open BIOS as C, the 16 KB of a console's: port/gba_bios/bios.bin,
    which gba_bios.py builds from its source."""
    with open(os.path.join(PORT, "gba_bios", "bios.bin"), "rb") as f:
        data = f.read().ljust(16384, b"\0")
    out = os.path.join(HERE, "build", "gba_bios.c")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        f.write("unsigned char open_gba_bios_rom[%d] = {\n" % len(data))
        for i in range(0, len(data), 16):
            f.write(",".join(str(b) for b in data[i:i + 16]) + ",\n")
        f.write("};\n")
    return out


def gba_sources(chip):
    jit = chip == "esp32p4"
    files = [os.path.join(GPSP, f) for f in GPSP_CORE + (GPSP_JIT if jit else [])] + [bios_c()]
    if chip != "wasm":
        # The renderer a second time, for the two that draw at once (port/gba.c, THE LINES).
        files.append(os.path.join(GPSP, "video_second.cc"))
    return files + [os.path.join(PORT, f) for f in port_files("gba", chip)]


def s3s_way(chip):
    """Whether it is a host's --room build, which plays an ESP32-S3's way."""
    return chip == "host" and "-DMOY_RG_ROOM" in STATE


# An ESP32-S3's: an l32r reaches 256 KB back, and the code is more. Of a
# cartridge 1 MB is held, by pages of 4 KB (gpsp.patch), in blocks of 64 KB that
# a heap in pieces has too, and the emulator has a
# thread of its own (port/ahead.h).
GBA_S3 = ["-mtext-section-literals", "-DROM_BUFFER_SIZE=1", "-DGAMEPAK_BLOCK_SIZE=0x10000u",
          "-DGPSP_VIDEO_OWN", "-DGBA_AHEAD"]


def gba_flags(chip):
    inc = [GPSP, os.path.join(GPSP, "include"), os.path.join(GPSP, "libretro"),
           os.path.join(GPSP, "libretro", "libretro-common", "include")]
    out = ["-D__LIBRETRO__", "-DHAVE_STRINGS_H", "-DHAVE_STDINT_H", "-DHAVE_INTTYPES_H",
           "-DINLINE=inline", "-DFRONTEND_SUPPORTS_RGB565", "-fno-exceptions", "-fno-rtti",
           "-w"] + STATE + ["-I" + d for d in inc]
    if chip == "wasm":
        # The ROM's first 4 MB held, the rest paged in from the file: the
        # module's memory is the manifest's, which a phone can give.
        out += ["-DROM_BUFFER_SIZE=4"]
    if chip == "esp32s3":
        out += GBA_S3
    if chip == "esp32p4":
        out += [P4_ISA, P4_OPT, "-DGPSP_RV32_JIT=1"] + ["-DGPSP_RV32_USE_%s=%d" % e for e in JIT_EXT.items()]
    else:
        out += ["-DGPSP_PORT_CPU"]      # port/gba_cpu.cc
    return out + (GBA_S3[1:] if s3s_way(chip) else [])


def runs_on_p4(out):
    """0 when the console loads the P4 module at `out` and it reads no
    counter, else 1: the loader takes code in .text alone, and U-mode has no
    counter, so a read ends the process on a path a short run may not take."""
    from tools import elf_cart
    strip = elf_cart.toolchain("esp32p4")[2]
    text = subprocess.run([strip[:-len("strip")] + "objdump", "-d", out],
                          capture_output=True, text=True, check=True).stdout
    code = re.findall(r"^Disassembly of section (\S+):", text, re.M)
    if code != [".text"]:
        print("%s has code outside .text: %s" % (out, " ".join(code)), file=sys.stderr)
        return 1
    bad = [x for x in text.splitlines() if re.search(r"\brd(cycle|time|instret)h?\b", x)]
    if bad:
        print("%s reads a counter U-mode does not have:\n%s" % (out, "\n".join(bad[:8])),
              file=sys.stderr)
    return 1 if bad else 0


def build_gba(chip, out):
    """The GBA module. A P4's runs relocated, never in place: the JIT's code
    keeps the guest's SP in s11, which an in-place module's C reaches its
    data through (native/moy_elf/README.md, In place on the P4s)."""
    if os.path.exists(out):
        os.remove(out)          # a build that fails leaves no older module
    cmd = [sys.executable, os.path.join(ROOT, "tools", "elf_cart.py"), "module",
           *gba_sources(chip), "--chip", chip, "--cart", "--unsigned", "-o", out,
           *("--cflag=" + f for f in NAMES)]
    cmd += ["--cflag=" + f for f in gba_flags(chip)]
    cmd += ["--cflag=-Wl,--wrap=open,--wrap=read,--wrap=lseek,--wrap=close,--wrap=time,--wrap=malloc,--wrap=calloc"]
    if chip == "esp32p4":
        # The JIT's assembly calls its own global helpers with compressed
        # jumps, which a shared object takes only bound to itself.
        cmd += ["--relocated", "--cflag=-Wl,-Bsymbolic"]
    return subprocess.call(cmd, cwd=ROOT) or (chip == "esp32p4" and runs_on_p4(out))


# The recompiler's code cache, and the size it has where the console is short of
# memory (port/ps1.c). A cache that fills drops its oldest region, and a 3D
# game's code that does not fit is translated again in every frame. Upstream's
# 8 MB is a firmware's with nothing beside it: here the core's own memory (about
# 9 MB) and the console share the PSRAM.
PCSX_CODE_KB, PCSX_CODE_LEAST_KB = 4096, 2048
# The core's blocks of 16 KB or more, whole: one window on a P4 (moy_rg.h).
PCSX_WINDOW_KB = 7736

# The RV32 recompiler in the interpreter's interface's place, on the P4; its
# platform half (rv32rec_esp.c) is port/ps1.c's, over the console's code
# mappings.
PCSX_REC = ["rv32rec/" + f for f in (
    "rv32rec.c", "rv32rec_gen.c", "rv32rec_decode.c", "rv32rec_rvc.c", "rv32rec_gte.c")]


def ps1_sources(chip):
    files = [os.path.join(PCSX, f) for f in PCSX_CORE + (
        PCSX_REC if chip == "esp32p4" else PCSX_INTERP) + (
        [] if chip == "wasm" else PCSX_ASYNC) + (
        [] if "polys" in PLAIN else PCSX_POLYS + (PCSX_ROWS if chip == "esp32p4" else [])) + (
        PCSX_PIE if chip == "esp32p4" and "pie" not in PLAIN else [])]
    return files + [os.path.join(PORT, f) for f in port_files("ps1", chip)]


def revision_h():
    """The core's revision.h, which its CMakeLists makes from UPSTREAM."""
    rev = "unknown"
    with open(os.path.join(PCSX, "UPSTREAM")) as f:
        for line in f:
            if line.startswith("Revision: "):
                rev = line.split()[1][:10]
    out = os.path.join(HERE, "build", "pcsx")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "revision.h"), "w") as f:
        f.write('#define REV "%s"\n' % rev)
    for name, text in PCSX_IDF.items():
        with open(os.path.join(out, name), "w") as f:
            f.write("#pragma once\n" + text)
    # What the C files take from their firmware's build, and an .S does not;
    # and what an .S takes for the chip (port/ps1_zb.inc).
    # A budget build's drawing goes through ps1_script.c's meter: the core's
    # callers, in C, name it, and its definition, in C++, keeps its name.
    with open(os.path.join(out, "pcsx_prefix.h"), "w") as f:
        f.write('#ifndef __ASSEMBLER__\n#include <stdio.h>\n'
                '#if defined(PS1_BUDGET) && !defined(__cplusplus)\n'
                '#define renderer_do_cmd_list ps1_timed_draw\n#endif\n'
                '#else\n#include "%s"\n#endif\n' % os.path.join(PORT, "ps1_zb.inc"))
    return out


def ps1_defs(chip):
    return ["-DHAVE_LIBRETRO", "-DHAVE_NO_LANGEXTRA", "-DNO_FRONTEND", "-DNO_DYLIB",
            "-DGPU_UNAI", "-DGPU_UNAI_NO_OLD", "-DUSE_GPULIB=1", "-DGPULIB_USE_MMAP=1",
            "-DREARMED", "-DBUILTIN_GPU=unai", "-DUSE_MINIZ", "-DVOUT_RGB565", "-DP_HAVE_MMAP=0",
            "-DP_HAVE_POSIX_MEMALIGN=0", "-DDISABLE_MEM_LUTS=0",
            "-DMINIZ_NO_STDIO", "-DMINIZ_NO_DEFLATE_APIS", "-DMINIZ_NO_ARCHIVE_APIS",
            "-DPCSX_UNAI_FAST_SPRITES", "-DPCSX_UNAI_FAST_FILL", "-D_GNU_SOURCE",
            "-fno-exceptions", "-fno-rtti", "-include", "pcsx_prefix.h", "-w"] + (
        ["-DPS1_PLAIN"] if "polys" in PLAIN else
        ["-DPCSX_UNAI_FAST_POLYS", "-DPCSX_VRAM_STRIDE=1056", "-DHAVE_bgr555_to_rgb565"] + (
            ["-DPCSX_UNAI_ROWS_ASM"] if chip == "esp32p4" else [])) + (
        ([] if "pie" in PLAIN else ["-DPCSX_SPU_MIX"]) + [P4_ISA, P4_ASM, P4_OPT, "-DRV32REC", "-DRV32REC_NO_ZB", "-DRV32REC_PIE_V1", "-DPCSX_CPU0_STACK_REGS", "-DRV32REC_CODE_KB=%d" % PCSX_CODE_KB,
         "-DRV32REC_CODE_LEAST_KB=%d" % PCSX_CODE_LEAST_KB, "-DMOY_RG_WINDOW", "-DPS1_WINDOW_KB=%d" % PCSX_WINDOW_KB, "-DRV32REC_INSN_ROOM=512", "-DGTE_CTC2_HOOK=rv32rec_gte_ctc2",
         "-Dstrcasestr=ps1_strcasestr"]
        if chip == "esp32p4" else ["-DDRC_DISABLE"]) + (
        ["-D_WASI_EMULATED_SIGNAL", "-D_WASI_EMULATED_MMAN"] if chip == "wasm" else ["-DUSE_ASYNC_GPU", "-DUSE_ASYNC_SPU"])


def ps1_flags(chip):
    inc = [revision_h()] + [os.path.join(PCSX, d) for d in (
        "core/deps/libretro-common/include", "core/include", "core/libpcsxcore",
        "core/deps/libchdr/deps/miniz-3.1.2", "unai", "pie", "spu")] + [PORT]        # port/semaphore.h
    return ps1_defs(chip) + STATE + FLIPS + ["-I" + d for d in inc]


def build_ps1(chip, out):
    """The PlayStation module: the RV32 recompiler on a P4, relocated as
    GBA's is, the interpreter elsewhere."""
    if os.path.exists(out):
        os.remove(out)          # a build that fails leaves no older module
    cmd = [sys.executable, os.path.join(ROOT, "tools", "elf_cart.py"), "module",
           *ps1_sources(chip), "--chip", chip, "--cart", "--unsigned", "-o", out,
           *("--cflag=" + f for f in NAMES)]
    cmd += ["--cflag=" + f for f in ps1_flags(chip)]
    cmd += ["--cflag=-Wl,--wrap=open,--wrap=read,--wrap=lseek,--wrap=close,--wrap=time,--wrap=malloc,--wrap=calloc"]
    if chip == "esp32p4":
        cmd += ["--relocated", "--cflag=-Wl,-Bsymbolic,--wrap=free"]
    return subprocess.call(cmd, cwd=ROOT) or (chip == "esp32p4" and runs_on_p4(out))


def musashi_ops():
    """Musashi's instructions as C, which its own m68kmake writes from
    m68k_in.c: build/musashi/m68kops.c and m68kops.h."""
    out = os.path.join(HERE, "build", "musashi")
    os.makedirs(out, exist_ok=True)
    make = os.path.join(out, "m68kmake")
    src = os.path.join(MUSASHI, "m68k_in.c")
    done = os.path.join(out, "m68kops.c")
    if not os.path.exists(done) or os.path.getmtime(done) < os.path.getmtime(src):
        subprocess.check_call([os.environ.get("CC", "cc"), "-w", "-o", make,
                               os.path.join(MUSASHI, "m68kmake.c")])
        subprocess.check_call([make, out, src], stdout=subprocess.DEVNULL)
    return out


def gen_sources(chip):
    return [os.path.join(CLOWN, f) for f in CLOWN_CORE + ([CLOWN_Z80] if "z80" in PLAIN else [])] + [
        os.path.join(MUSASHI, "m68kcpu.c"), os.path.join(musashi_ops(), "m68kops.c")] + [
        os.path.join(PORT, f) for f in port_files("gen", chip)]


# An S3's code loads its constants from at most 256 KB below it, which is less
# than this module's: they lie among its functions.
S3_LITERALS = ["-mtext-section-literals"]
GEN_S3 = ["-DGEN_AHEAD"]        # the emulator's own thread draws every second frame (port/ahead.h)


def gen_defs(chip):
    fast = [f for name, (on, off) in GEN_FAST.items() for f in (off if name in PLAIN else on)]
    return ["-DNDEBUG", "-w", '-DMUSASHI_CNF="gen_m68kconf.h"', "-DCLOWNMDEMU_NO_MEGA_CD"] + fast + (
        [P4_ISA, P4_OPT] if chip == "esp32p4" else S3_LITERALS if chip == "esp32s3" else [])


def gen_flags(chip):
    ahead = GEN_S3 if chip == "esp32s3" and not AHEAD else AHEAD
    return gen_defs(chip) + ahead + STATE + PROF + [
        "-I" + d for d in (PORT, CLOWN, os.path.join(CLOWN, "source"), MUSASHI, musashi_ops(),
                           os.path.join(PORT, "mame"), MAME)]


def build_gen(chip, out):
    """The Mega Drive module."""
    if os.path.exists(out):
        os.remove(out)          # a build that fails leaves no older module
    cmd = [sys.executable, os.path.join(ROOT, "tools", "elf_cart.py"), "module",
           *gen_sources(chip), "--chip", chip, "--cart", "--unsigned", "-o", out,
           *("--cflag=" + f for f in NAMES)]
    cmd += ["--cflag=" + f for f in gen_flags(chip)]
    cmd += ["--cflag=-Wl,--wrap=malloc,--wrap=calloc"]
    return subprocess.call(cmd, cwd=ROOT) or (chip == "esp32p4" and runs_on_p4(out))


BENCH = []     # --bench: a Super Nintendo module plays a script and logs a frame's time

# The Super Nintendo module: Supafaust (.faust/, fetch.sh), Mednafen's SNES
# core, under port/faust/snes.c as its frontend, with no Retro-Go code in it.
FAUST = os.path.join(TREES, ".faust", "mednafen")
FAUST_CORE = ["apu.cpp", "cart.cpp", "cpu.cpp", "input.cpp", "ppu.cpp", "ppu_mt.cpp", "ppu_mtrender.cpp", "snes.cpp"] + [
    "cart/" + f for f in ("cx4.cpp", "dsp1.cpp", "dsp2.cpp", "sdd1.cpp")]


def snes_sources(chip):
    return [os.path.join(FAUST, "snes_faust", f) for f in FAUST_CORE] + [
        os.path.join(PORT, f) for f in port_files("snes", chip)]


# An ESP32-S3's: an l32r reaches 256 KB back and the code is more; the game on
# a thread of its own, its pictures the console's whole frames, a log of half
# the room, and the cartridge in pages (port/faust/).
SNES_S3 = ["-mtext-section-literals", "-DFAUST_AHEAD", "-DFAUST_WIDE=320", "-DFAUST_LOG=32768",
           "-DFAUST_PAGED"]


def snes_flags(chip):
    inc = [os.path.join(PORT, "faust"), os.path.join(PORT, "faust", "mednafen"), PORT, os.path.dirname(FAUST), FAUST]
    return ["-I" + d for d in inc] + [
        "-DLSB_FIRST", "-DNDEBUG", "-DMDFN_DISABLE_PICPIE_ERRWARN", "-DFAUST_SMALL", "-fsigned-char", "-fwrapv",
        "-ffp-contract=off", "-fno-exceptions", "-fno-rtti", "-fno-threadsafe-statics", "-w"] + BENCH + STATE + (
        [P4_ISA, P4_OPT] if chip == "esp32p4" else SNES_S3 if chip == "esp32s3" else
        SNES_S3[1:] if s3s_way(chip) else [])


def build_snes(chip, out):
    if os.path.exists(out):
        os.remove(out)          # a build that fails leaves no older module
    cmd = [sys.executable, os.path.join(ROOT, "tools", "elf_cart.py"), "module",
           *snes_sources(chip), "--chip", chip, "--cart", "--unsigned", "-o", out,
           *("--cflag=" + f for f in NAMES)]
    cmd += ["--cflag=" + f for f in snes_flags(chip)]
    cmd += ["--cflag=-Wl,--wrap=open,--wrap=read,--wrap=lseek,--wrap=close,--wrap=time,--wrap=malloc,--wrap=calloc"]
    return subprocess.call(cmd, cwd=ROOT) or (chip == "esp32p4" and runs_on_p4(out))


def build_native(core, chip, out):
    cmd = [sys.executable, os.path.join(ROOT, "tools", "elf_cart.py"), "module",
           *sources(core, chip), "--chip", chip, "--cart", "--unsigned", "-o", out,
           *("--cflag=" + f for f in NAMES)]
    cmd += ["--cflag=" + f for f in flags(core)]
    cmd += ["--cflag=-Wl,--wrap=open,--wrap=read,--wrap=lseek,--wrap=close,--wrap=time,--wrap=malloc,--wrap=calloc"]
    return subprocess.call(cmd, cwd=ROOT)


def clang(out, more, module=None):
    """wasi-sdk's clang into `out`, the memory the manifest gives `module`
    (its `modules` entry's, else the cart's)."""
    from tools import jet_cart
    sdk = jet_cart.wasi_sdk()
    with open(os.path.join(CART, "manifest.json")) as f:
        man = json.load(f)
    pages = (man["moybyte"]["modules"].get(module) or {}).get("memory") or man["memory"]
    mem = "%d" % (int(pages) * 65536)
    cmd = [os.path.join(sdk, "bin", "clang"), "--target=wasm32-wasip1",
           "--sysroot=" + os.path.join(sdk, "share", "wasi-sysroot"), "-O2",
           "-mexec-model=reactor", "-Wl,--initial-memory=" + mem, "-Wl,--max-memory=" + mem,
           "-I", os.path.join(ROOT, "sdk", "include"), "-o", out, *NAMES, *more]
    return subprocess.call(cmd)


def strip(out):
    from tools import wasm_cart
    with open(out, "rb") as f:
        blob = wasm_cart.strip_debug(f.read())
    with open(out, "wb") as f:
        f.write(blob)


def build_library_native(chip, out):
    cmd = [sys.executable, os.path.join(ROOT, "tools", "elf_cart.py"), "module",
           os.path.join(PORT, "library.c"), "--chip", chip, "--cart", "--unsigned", "-o", out,
           *("--cflag=" + f for f in NAMES)]
    return subprocess.call(cmd, cwd=ROOT)


def build_library(out):
    if clang(out, ["-Wl,--allow-undefined", os.path.join(PORT, "library.c")]) != 0:
        return 1
    strip(out)
    import licences
    licences.write_texts()              # what a copy of the cart carries (SOURCE.txt)
    return 0


def build_gba_wasm(out):
    """The GBA module in wasm: the core's interpreter, which needs no
    coroutines (port/gba.c runs on the cart's own thread)."""
    if clang(out, gba_flags("wasm") + gba_sources("wasm"), "gba") != 0:
        return 1
    strip(out)
    return 0


def build_ps1_wasm(out):
    """The PlayStation module in wasm: the core's interpreter."""
    if clang(out, ps1_flags("wasm") + ps1_sources("wasm"), "ps1") != 0:
        return 1
    strip(out)
    return 0


def build_gen_wasm(out):
    """The Mega Drive module in wasm, on the cart's own thread."""
    if clang(out, gen_flags("wasm") + gen_sources("wasm"), "gen") != 0:
        return 1
    strip(out)
    return 0


def build_snes_wasm(out):
    """The Super Nintendo module in wasm, on the cart's own thread: each frame
    draws its own picture (port/faust/drawer.h)."""
    if clang(out, [*snes_flags("wasm"), *snes_sources("wasm")], "snes") != 0:
        return 1
    strip(out)
    return 0


def build_wasm(core, out):
    raw = out + ".raw"
    if clang(raw, ["-Wl,--export=__stack_pointer", *flags(core), *sources(core, "wasm")],
             core) != 0:
        return 1
    # The scheduler stays as it is (port/step_coro.c): an unwind stops at it.
    keep = "asyncify-removelist@moy_rg_resume,step_frame,step_frames,update,step_start,init,draw"
    if subprocess.call([WASM_OPT, raw, "--asyncify", "--pass-arg=" + keep, "-O2",
                        "-o", out]) != 0:
        return 1
    os.remove(raw)
    strip(out)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="*", metavar="library|gba|gen|ps1|snes|" + "|".join(sorted(CORES)))
    ap.add_argument("--chip", default="host")
    ap.add_argument("--state", action="store_true",
                    help="each update's emulator state into pmem (match_check.py)")
    ap.add_argument("--prof", nargs="?", const=",".join(GEN_PARTS[1:]), metavar="PART,...",
                    help="the Mega Drive module's log says where a frame's time goes: in these of "
                    + ", ".join(GEN_PARTS[1:]))
    ap.add_argument("--proof", action="store_true",
                    help="the Mega Drive module's log says what it played (port/gen.c, GEN_PROOF)")
    ap.add_argument("--plain", action="append", default=[], choices=sorted(GEN_FAST),
                    help="the Mega Drive module with its core's own way for this part")
    ap.add_argument("--ahead", action="store_true",
                    help="the Mega Drive module's emulator on a thread of its own, every second frame drawn (port/ahead.h)")
    ap.add_argument("--script", action="store_true",
                    help="ps1: a build that plays the cart's flips.ref and logs its frames' time")
    ap.add_argument("--budget", action="store_true", help="ps1: --script, and where in the core the time went")
    ap.add_argument("--flips", action="store_true",
                    help="ps1: that, a frame an update, each picture held to the list's (check_ps1.py --flips)")
    ap.add_argument("--stats", type=int, metavar="FRAMES",
                    help="the log's line of frames run and drawn comes every so many frames, not every "
                    "3600 (tools/retro_speed.py)")
    ap.add_argument("--room", action="store_true",
                    help="a chip's module that logs the blocks its start takes (port/moy_rg_room.c); a host's plays "
                         "the Super Nintendo and the GBA an ESP32-S3's way")
    ap.add_argument("--inline", action="store_true", help="ps1: the GPU drawn by the emulator, no thread")
    ap.add_argument("--bench", action="store_true",
                    help="the Super Nintendo module plays a script of buttons (port/faust/snes.c), then logs what "
                    "a frame takes")
    ap.add_argument("--play", action="store_true",
                    help="the Super Nintendo module as it plays, by that script, its log line with its parts' time")
    args = ap.parse_args()
    # Retro-Go and PCSX name the day they were compiled on (__DATE__): this
    # one, so that a build gives the same bytes on any.
    os.environ["SOURCE_DATE_EPOCH"] = "315532800"
    PLAIN.extend(args.plain)
    if args.ahead:
        AHEAD.append("-DGEN_AHEAD")
    for name in args.names:
        if name not in ("library", "gba", "gen", "ps1", "snes") and name not in CORES:
            ap.error("no module %r" % name)
    if args.state:
        STATE.append("-DMOY_RG_STATE")
    if args.bench:
        BENCH.extend(["-DSNES_BENCH", "-DSNES_PROF"])
    if args.play:
        BENCH.append("-DSNES_SCRIPT")
    if args.room:
        STATE.append("-DMOY_RG_ROOM")
    if args.stats:
        STATE.append("-DSTATS_FRAMES=%d" % args.stats)
    if args.proof:
        PROF.append("-DGEN_PROOF")
    if args.prof:
        PROF.extend(["-DGEN_PROF", "-DGEN_PROF_ONLY=%d" % (
            1 | sum(1 << GEN_PARTS.index(p) for p in args.prof.split(",")))])
    FLIPS.extend((["-DPS1_SCRIPT"] if args.script or args.budget or args.flips else [])
                 + (["-DPS1_BUDGET"] if args.budget else []) + (["-DPS1_FLIPS"] if args.flips else [])
                 + (["-DPS1_INLINE"] if args.inline else []))
    if not os.path.isdir(SRC) and args.names != ["snes"]:
        sys.exit("no Retro-Go: run fetch.sh first")
    names = args.names or ["library"] + sorted(CORES) + ["gba", "gen"]
    for name in names:
        if name == "library":
            r = 0
            if args.chip in ("host", "wasm"):
                r = build_library(os.path.join(CART, "main.wasm"))
            if args.chip != "wasm":
                r = r or build_library_native(args.chip, os.path.join(CART, "main.%s.elf" % args.chip))
        elif name == "ps1":
            if not os.path.isdir(PCSX):
                sys.exit("no pcsx-esp32: run fetch.sh first")
            if args.chip == "wasm":
                r = build_ps1_wasm(os.path.join(CART, "ps1.wasm"))
            elif args.chip == "esp32s3":
                continue                # no PlayStation on an S3 (README.md)
            else:
                r = build_ps1(args.chip, os.path.join(CART, "ps1.%s.elf" % args.chip))
        elif name == "gen":
            if not os.path.isdir(CLOWN) or not os.path.isdir(MUSASHI):
                sys.exit("no clownmdemu or Musashi: run fetch.sh first")
            if args.chip == "wasm":
                r = build_gen_wasm(os.path.join(CART, "gen.wasm"))
            else:
                r = build_gen(args.chip, os.path.join(CART, "gen.%s.elf" % args.chip))
        elif name == "snes":
            if not os.path.isdir(FAUST):
                sys.exit("no Supafaust: run fetch.sh first")
            if args.chip == "wasm":
                r = build_snes_wasm(os.path.join(CART, "snes.wasm"))
            else:
                r = build_snes(args.chip, os.path.join(CART, "snes.%s.elf" % args.chip))
        elif name == "gba":
            if not os.path.isdir(GPSP):
                sys.exit("no gpSP: run fetch.sh first")
            if args.chip == "wasm":
                r = build_gba_wasm(os.path.join(CART, "gba.wasm"))
            else:
                r = build_gba(args.chip, os.path.join(CART, "gba.%s.elf" % args.chip))
        elif args.chip == "wasm":
            r = build_wasm(name, os.path.join(CART, "%s.wasm" % name))
        else:
            r = build_native(name, args.chip, os.path.join(CART, "%s.%s.elf" % (name, args.chip)))
        if r != 0:
            sys.exit("%s: failed" % name)
        if name != "library" and not BENCH:
            sys.modules["build"] = sys.modules[__name__]        # this one, with its switches
            import match_number
            match_number.write([name])


if __name__ == "__main__":
    main()
