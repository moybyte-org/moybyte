# The SDK

What a program needs to become a Moybyte app on any tier: `moy app`, the
command line every tier shares (below), and what a C program needs to become
a native module for a console (`native/moy_elf/README.md`; the design is
`docs/os_2026-11/tiers.md` §1).

## `moy app`

**Decision (owner, 2026-11-09, #246): one SDK, one `moy` command.**
moy-spec's `moy` keeps to games and runs `moy-<x>` from PATH for a
subcommand it does not have; Moybyte's is `moy-app`, the package
`sdk/moybyte_sdk/`, which `pip install -e .` (`make setup`) puts on PATH:

```
moy app new <name> [--tier python|lua|wasm|wasi|c] [--service python|lua|wasi|c]
                   [--type app|service|command|game]
moy app check <cart> [--strict]
moy app build <cart> [--chip esp32s3|esp32p4|host ...] [--unsigned]
moy app stubs <cart>
moy app push <cart> [--board ID | --store DIR]
moy app coredump <board> [--gdb] [--port PORT] [--elf ELF] [--symbols DIR]
```

- `new` writes `<name>.moy` from a template per tier (`sdk/moybyte_sdk/templates.py`;
  `wasm` is an app compiled to wasm, and with `--type game` a compiled cart,
  which `build` makes into main.wasm and a native module per chip (below,
  "A compiled cart"); `wasi` a WASI command or service, `c` a native module),
  its manifest carrying Moybyte's fields, and with `--service` the app's own
  service as its `entries`.
- `check` reads the manifest as the console's readers do (a Moybyte field at
  the top level, an unknown permission, a `required` one not asked for, a
  native cart without `full_access`, an `entries` that does not read are
  errors) and infers the permissions the cart's programs use: a wasm module's
  `moybyte.app` and `moybyte.os` imports, a native module's rows (its
  `.moy.rows` section), and, best effort, the names a Python or Lua script
  spells. **Decision (owner, 2026-11-09): a permission used and not declared,
  and one declared and unused, are each a warning.** A row the SDK's C
  library links (`open` under stdio) is only noted: the module links it
  whether its program reaches it or not. `front` counts only for a program
  that runs in the background (`docs/app_api_v1.md` §6). A compiled program
  not built yet is read from its C source.
- `build` compiles the cart's programs from its `src/` into its own folder:
  a wasm main or service by `tools/wasm_cart.py` (the portable `.wasm`, and
  an AOT module per board chip), a native main or service by
  `tools/elf_cart.py` (a module per chip; `host` is the host's, for its tests
  and terminal), and a compiled cart's both (below, "A compiled cart").
  **Decision (owner, 2026-11-24): with no `--chip` it builds for every
  chip**: the AOT chips `tools/wasm_module.py` keys and the native chips
  `tools/elf_cart.py` has a toolchain table for; `--chip` builds just those
  it names. Modules are signed as those tools sign them (the host's never);
  `--unsigned` leaves it off. A chip whose toolchain this machine lacks is
  skipped with a line saying which and how to get it (the ESP-IDF's
  `install.sh <chip>`, `tools/wasm_module.py compilers`), and so, with a
  line, is a board chip's module where there is no signing key (a board
  runs an unsigned module only for a cart granted `full_access`), so an
  author without the key still gets main.wasm and the host's module. The
  build fails only when that leaves no module of the chips `--chip` named,
  or nothing at all. It prints a line per artifact with its size. A Python
  or Lua cart runs from its source and has nothing to build.
- `stubs` copies what the cart's tier compiles or edits against into it:
  `include/moybyte/os.h`, `app.h` and `cart.h` with a `compile_flags.txt` for C (a
  native cart's with `game.h` and libmoy's `moy.h`),
  `moybyte_os.lua` for the Lua language server, `__builtins__.pyi` and
  `moybyte.pyi` for a Python editor.
- `push` copies the cart, less those stubs and only once it checks, onto a
  board's store (`tools/board.py ID push`) or the simulator's
  (`~/.moybyte/projects`).
- `coredump` reads the core dump a panic left in the board's `coredump`
  partition over the cable and decodes it with the IDF's esp-coredump
  against the firmware ELF of the board's build (`tools/coredump.py show`):
  every task's backtrace, with a native module's frames under its own
  symbols, found by the sha256 the dump records from the unstripped twin
  each build keeps under `.build/sdk/symbols/` (`--symbols` adds a folder);
  `--gdb` opens gdb on it (`native/moy_elf/README.md`, "A crash's core
  dump").

What `check` and `stubs` know is generated from `native/os_calls.json` by
`tools/gen_os_table.py` (`sdk/moybyte_sdk/os_table.py`, `sdk/moybyte_sdk/stubs/`,
`include/moybyte/app.h`), so `tests/test_os_table.py` holds them to the
table; `tests/test_moy_app_cli.py` runs each verb, and
`tests/test_moy_app_carts.py` checks every seed and fixture cart, a warning
standing only where it lists the reason.

## The native module

- `include/moybyte/os.h` (generated, `tools/gen_os_table.py`): the table's
  version, its type, the event descriptor (`MOY_EVQ_FD`) and the record a
  read of it takes (`moy_evq_ev_t`, from `native/moy_kernel/moy_evq.h`), and
  the Moybyte rows: the kernel's (`moy_log`, `moy_term_size`, `moy_send`,
  `moy_on`, and a game's screen, `moy_screen` and `moy_present`) and the app calls (`moy_files_*`,
  `moy_prefs_*`, `moy_clipboard_*`, `moy_nav_open_app`, `moy_notify`,
  `moy_open_with`, `moy_share`, `moy_award`, `moy_progress`, and the wakes
  `moy_every`, `moy_after`, `moy_at` and `moy_cancel`, each heard as a
  message from the system, and the app's own service, `moy_service_start`,
  `moy_service_stop` and `moy_service_running`, and `moy_pick`, whose item
  is heard as the message `moy_open` and read and written by its handle with
  `moy_item_read` and `moy_item_write`, the leases and devices by handle,
  the devices by name (`moybyte/devices.h`: `moy_mic_read`,
  `moy_lora_send`) over `moy_dev_open` to `moy_dev_get`, and a status item in the bar,
  `moy_status_show` to `moy_status_remove`; `docs/api_reference.md` has
  each), all from
  `native/os_calls.json`. The POSIX rows are declared by the toolchain's own
  headers (`unistd.h`, `fcntl.h`, `pthread.h`, ...).
- `include/moybyte/atomics.h`: what two threads may share on an ESP32-S3: an
  atomic exchange, add or compare-and-swap is not atomic between its cores in
  external RAM, where a module's data is, and the build refuses one. Use a
  pthread mutex, or a word that one thread alone writes.
- `include/moybyte/app.h` (generated): a C app compiled to wasm's
  `moybyte.app` imports, each under its import name, which a compiled game
  that declares the extension imports too.
- `include/moybyte/cart.h`: a compiled cart's one header (below, "A
  compiled cart").
- `include/moybyte/frame.h`: the frame loop (`native/moy_elf/moy_os.h`, A
  GAME): `moy_game_frame` waits for the console's next frame message and
  reads its buttons and an app's input words.
- `include/moybyte/game.h`: a native game's screen: `moy_game_screen` maps
  a screen-sized buffer and puts a libmoy canvas over it, `moy_present`
  hands the screen over, and `moy_game_cells` reads the pmem the game's last
  run left with `moy_game_pmem`. It includes `frame.h` and libmoy's `moy.h`.
  A game with no wasm module sounds, keeps pmem and reads and writes its files
  by the `moy_game_*` rows (`tests/fixtures/elf/elf_kept.moy`); a frame of
  RGB565 it presents after `moy_present_size`. One that draws into several
  pictures in turn says `moy_present_hold(1)`, and a console can show each
  without copying it.
- `include/moybyte/uitree.h`: the UI tree for a C app compiled to wasm, over
  app.h's `uitree_*` imports (`native/moy_uitree/moy_uitree_wasm.h`): the
  engine's numbers (held to `native/moy_uitree/moy_uitree.h` by
  `tests/test_uitree_wasm.py`) and a header-only typed layer: states,
  actions with their handlers, pages built in nested blocks
  (`ut_page`, `ut_group`, `ut_rows`, `ut_dialog`, ...) on a page stack
  (`ut_open`, `ut_push`, the bar's Back), canvases the app draws and
  points at and hands the keys (`ut_canvas`, its export `_uitree_draw`;
  `ut_canvas_keys`, its export `_uitree_keys`) and `ut_frame`. It includes
  `include/moybyte/uitree_schema.h` (generated by
  `tools/gen_uitree_schema.py` from the contract): the kinds, a word
  prop's words and a typed `ut_p_<prop>` setter per prop.
- libmoy's raster (**decision, owner, 2026-11-09, #246**: the game verbs
  are a library, not rows): `native/moy_gfx/libmoy`'s `moy_canvas.c`,
  `moy_sprite.c` and `moy_data.c`, the copy the console compiles, built
  into `libmoyos.a` as its index build (one byte a pixel) under the SDK's
  flags, so a game draws with the verbs and pixels the Lua and wasm tiers
  draw with. It holds no writable data, and a module links only the verbs it
  calls (`tests/test_elf_player.py`).
- `src/moyos_crt.c`: the module's entry, `_moy_entry`, and its
  `.moy.table` note.
- `src/moyos_stubs.c` (generated): one stub a row, each compiled on its own
  (`-DMOY_OS_ONLY=<row>`) so the link takes only the rows a program calls.
- `libc/`: the SDK's C library (below), compiled into `libmoyos.a` with the
  stubs.
- `sysroot/include/`: on a board, the POSIX headers the IDF's newlib lacks or
  declares for another layout: `sys/socket.h`, `netinet/in.h`, `netdb.h`,
  `arpa/inet.h`, `poll.h` with lwIP's values (the kernel's sockets are
  lwIP's, `native/moy_elf/moy_os.h`), `sys/mman.h` with Linux's (the
  kernel's), and `stdio.h` adding `getline` and `getdelim`.

`tools/elf_cart.py` is the build: it compiles these into `libmoyos.a` once per
chip and table (cached under `.build/sdk/`), compiles a cart's `src/*.c` with
the chip's ESP-IDF toolchain, links it against that archive, strips it, signs
it, and writes `main.<chip>.elf` into the cart. A program's hooks are plain
function: `main(argc, argv)`, a command's run and a service's loop alike.
A service blocks in `poll` on `MOY_EVQ_FD` with its nearest deadline as the
timeout, reads each message it is woken for, and returns when the
descriptor reads end of file (its stop); `tests/fixtures/elf/elf_svc.moy`
is the example. A WASI program built by wasi-sdk includes the same header:
under `__wasm__` it declares the rows a WASI program imports (`moy_send`,
`moy_on`, `moy_notify`, `moy_log` and its levels, the wakes, `moy_prefs_*`,
`moy_clipboard_*` and `moy_open_with`; `docs/api_reference.md`) as its
`moybyte.os` imports (`tests/fixtures/wasm/wasi_svc.moy`, built by
`tools/wasm_cart.py`, which puts `include/` on its include path).

The chips: `esp32s3` (Xtensa, `-mlongcalls`), `esp32p4` (RISC-V,
`rv32imafc`, `ilp32f`), `esp32c3` (RISC-V, `rv32imc`, `ilp32`), and `host`,
the simulator's, which links the host's C library dynamically behind the
SDK's own. Both RISC-V chips build a module to run in place from flash:
`-ffixed-s11`, its link's relocations kept for `tools/elf_xip.py`, which
rewrites its references to data and adds its `.moy.xip`
(`native/moy_elf/moy_xip.h`); a P4 module the rewrite refuses is left one
the board relocates, a C3 one fails its build.

## A compiled cart

**Decision (owner, 2026-11-18, #261): one source, two targets.** A compiled
cart in C (`"runtime": "wasm"`, a game or a wallpaper) includes one header,
`include/moybyte/cart.h`, and `moy app build` builds it to `main.wasm` and to
`main.<chip>.elf` for each chip, in one `.moy`:

```json
{"format": "moy-1", "runtime": "wasm", "main": "main.wasm", "memory": 2,
 "extensions": ["moybyte.scenes"],
 "moybyte": {"type": "game", "native": ["esp32s3", "esp32p4"], "permissions": []}}
```

`native` is the field a native cart names its chips in; beside a wasm main
(an empty list before the first build) it makes the cart build both, and
`check` reads it as a wasm cart, asking no `full_access`.

- **The verbs are moy-spec's**, by the names libmoy's `moy_cart.h` gives them
  for C (`moy_cls`, `moy_spr`, ...; vendored as `include/moy_cart.h` by
  `make vendor-libmoy`), with Moybyte's extension rows (`scene`, `image`,
  `get`, ...), `moy_menuitem` (a row of the game's own on the pause
  card) and the hooks `init`, `update(dt)`, `draw`, `par_item` and
  `moy_menu(index)`, which hears such a row chosen. The event world
  (`moybyte.world`, `world_*`) is a wasm module's alone.
  Built for wasm they are the `"moy"` imports and the extensions' (SPEC.md
  §16, `native/moycore/moycore_wasm_ext.h`).
- **Built for a chip they are the SDK's adapter**, `src/moycart.c`, which
  `tools/elf_cart.py` links into a compiled cart's module: a game's `main`
  (`native/moy_elf/moy_os.h`, A GAME) running the hooks once a frame over
  libmoy's raster, the verbs' bodies as `moy_wasm.c`'s, and the sprites,
  flags, map, config, pmem, scenes and paint images the console hands the
  game at its start through the `moy_game_data` row
  (`runtime/run/elf_run.py`'s `game_data`). libmoy's raster holds the
  `moy_` names itself, so the header names a cart's verbs `moy_cart_<name>`
  in a module. What the wasm binding hands its console the module hands
  across the game's channels (`native/moy_elf/moy_os.h`, A GAME'S
  CHANNELS): its audio verbs and stream, its pmem, its files and a
  direct-colour frame; its prefs are the app rows. The header says where
  the two still differ (par's items and the wasm module's traps).
- **Which runs** is the console's (`runtime/shell/app_perms.py`'s
  `tier_of`, the Player's and the wallpaper's routing): the native module
  on a P4, which confines it, unless Settings turned its `full_access` off;
  on an S3 the native one where every native module the cart carries for the
  chip is signed by the key its image holds, or the user turned on the
  cart's "Native code" in Settings (`full_access`, remembered in its consent
  record), and else the wasm one; Settings' switch off wins on both. The
  wasm one runs in the browser, and the other where the wanted one is
  missing. The install prompt asks `full_access` only where the native
  module runs by that consent, and says so of one that runs by its
  signature.
- **The kernel's front draws a game with no Python a frame**: a compiled
  or native game that full screen takes the console loop's foreground
  (`native/moy_play/moy_play.h`, THE NATIVE GAME IN FRONT), where its
  frames, input and sound are C, and every other run plays through the
  console's Python frame, which costs it frame time on a board. The rule is
  `moy_play.h`'s, and what keeps a game out is what it declares: a
  `"type"` other than `"game"`; a permission outside `graphics`, `input`,
  `audio`, `multiplayer`, `full_access` and `"files:<folder>"` (a native
  module's game may ask for any but `launch`, `front`, `appearance`,
  `console` and `autostart`); an extension the Python console serves (`moybyte.scenes`, `moybyte.images`,
  `moybyte.prefs`, `moybyte.world`); or, for a game declaring `moybyte.app`, a row it
  imports that the Python console serves. `check` runs the console's own
  rule over each module the cart runs and warns where one misses the front,
  naming the clause and the permission or import; a console says the same
  in its log as the game starts.
- An official compiled cart carries its source alone: the release builds it
  (`tools/web_pack.py`'s `built_seed`, the same source and pinned toolchains
  building the same bytes). `system_carts/moybyte.sakura_c.moy` is one.
  **Decision (owner, 2026-11-19): each board's firmware build, which has its
  chip's toolchain, builds the native modules for its chip**
  (`web_pack.py modules`, `board_modules`), unsigned; the publish
  (`tools/publish_firmware_release.py`) builds main.wasm, collects the
  modules from the boards' artifacts, signs them and puts them in the one
  published cart, so no build needs two chips' toolchains. A chip whose boards built no module this run has none in the
  cart, and its consoles run the wasm one.

## The C library

**Decision (2026-11-08): the SDK carries its own small C library, written
against the headers the program compiles with** (the IDF's newlib on a
board, glibc on the host), and takes from the toolchain only what holds no
state. Rebuilding picolibc or newlib position-independent per chip was the
alternative, and lost on three counts: the program's macros (`getc`,
`stdin`, `isdigit`) expand into the header's own layout (newlib's reentrancy
record, `_ctype_`, glibc's `__uflow`), so a library under other headers
would not meet them; a second libc build per chip is a toolchain to fetch,
pin and maintain; and the same sources compile into the host's modules,
so the host suite tests the library a board runs (`tests/test_sdk_libc.py`).

- `libc/` is stdio (buffered `FILE` over the file rows, the getc and putc
  slow paths each header names), the printf family (exact decimal
  conversion, bit for bit glibc's), scanf, `strtol` and its kin, `strtod`,
  a heap over `mmap` arenas, `getopt`/`getopt_long`, `atexit` (run before
  the `exit` row and after `main` returns), and on newlib ctype,
  `strerror`, `strtok` and the `inet_*` address calls. Every symbol is
  hidden, so a module exports none of it.
- `elf_cart.py`'s `PURE` list names the toolchain libc members a module
  takes as they are (string and memory calls, `qsort`, `bsearch`): each
  touches no reentrancy record, locale, errno or heap. `pure_libc()` copies
  only those and refuses one that needs more.
- libgcc comes from the toolchain, except on RISC-V, where its count-zeros,
  64-bit division, double division and float/64-bit conversion helpers are
  not position-independent; `libc/lc_rv32.c` carries those
  (`elf_loader` relocates only absolute and PLT words on RISC-V), and a
  module links a copy of libgcc without them, whose other members would take
  its own. On the S3
  a module links a copy without its `.eh_frame`: the S3's ld aborts a link
  that removes a function whose FDE it has counted (`elf_cart.py`'s
  `CHIPS`), and a module unwinds nothing.
- libm is the toolchain's on the S3. On the P4 the toolchain's libm
  addresses its constants absolutely, as its libgcc's helpers do, so
  `libc/m/` carries one: MicroPython's copies of fdlibm's float functions and
  musl's double ones (`libc/m/README.md`), compiled into the P4's libmoyos
  without FP contraction. It sets no errno and keeps no state.
  `tests/test_sdk_libm.py` holds a module that calls it to the loader's
  relocations and runs the same objects under qemu's RISC-V user mode.
  A libm function it lacks (`hypot`, `cbrt`, `exp2`, `log2`) links from the
  toolchain only where that member is position-independent, and otherwise
  fails the module's link.

## Building outside a cart

`tools/elf_cart.py module SRC.c... --chip CHIP -o OUT` builds a module from
loose C files. For another build system, `elf_cart.py sdk --chip CHIP`
prints the compiler, flags and libraries, and `elf_cart.py finish` strips and
signs a linked module. `cmake/` wraps those as toolchain files, one a chip:

```cmake
# cmake -DCMAKE_TOOLCHAIN_FILE=<repo>/sdk/cmake/esp32s3.cmake [-DMOY_UNSIGNED=ON]
add_executable(nc nc.c)
moy_module(nc)            # writes main.esp32s3.elf beside the build
```
