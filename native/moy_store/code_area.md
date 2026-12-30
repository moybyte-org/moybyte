# The code area (2026-12, #320)

Installed code runs in place from flash on every board (owner, 2026-11-24 and
2026-12-04): Python's bytecode, Lua's precompiled chunks, C modules and
compiled carts' AOT code. One area and one install-time writer serve all
four; PSRAM loading stays for the dev loop (#267). This document is the design;
issue 81 holds the measurements and what is open. The Python tier on the
consoles is built (`native/moy_store/moy_code.h`, `runtime/carts/code_area.py`),
and so are Lua's extents, the compiled tier's AOT modules and, on the C3, C
modules (section 5).

**Decided 2026-12-08 (owner).**

- The area's cost over frozen code is small enough to move the seven shell
  apps out of the firmware into carts. Shaving its per-function records is
  later work.
- Every board takes an image with an area by cable (section 1).
- Official apps ship their source as the main file (`main.py`) with the
  compiled code beside it (section 3), so they stay editable and an older
  console runs the source.
- Machine code from flash comes after Lua (Python's native code, C modules,
  WAMR's XIP AOT), starting from the spike on native code in an `.mpy`
  (section 5).
- The boundary moves back at the mount (owner, 2026-12-18, #389; it
  replaced 2026-12-08's boundary that moved one way only): a store that grew
  over the area and was emptied gives the area what it no longer needs at
  its next boot (section 1, "Giving the area back"). A card-less console
  that fills its store runs compiled carts from RAM until then.
- The area is as large as the store leaves free (#320, 2026-12-11; it
  replaced 2026-12-08's fixed quarter of the store, `code_kib`): a new
  store's LittleFS takes one step of blocks and the area the rest, so on the
  boards with the one-slot table of #385 the area starts at all of the
  store's 6.375 MiB (the S3s) or 5.875 MiB (the 16 MB P4s) but that step.
  The Waveshare P4's 21.875 MiB store maps whole, past the 16 MB line
  (section 1).

## 1. Where it sits: one partition, LittleFS at the front

The internal store is LittleFS straight on the "vfs" partition, which the
kernel maps whole for its reads (`native/moy_store/moy_kvfs.c`). A LittleFS
file is a chain of blocks and can never run in place, so code lives beside
it, past the blocks LittleFS owns:

- **A new store's LittleFS takes its partition's first step alone**
  (`MOY_CODE_STEP` blocks, `moy_code.h`), or the blocks its files need where
  the website's install image holds more (`tools/store_image.py`), on every
  board whose board.toml declares a floor (`[store] code_floor_kib`, below).
  The blocks past it are the code area. The mount reads LittleFS's block
  count from its superblock.
- **LittleFS grows over the area.** A littlefs
  call that runs out of room (NOSPC) has the area give LittleFS a step (the
  same `MOY_CODE_STEP`) of its free bottom (`lfs2_fs_grow`, a superblock commit) and is made again
  (`moy_code_room`, `MOY_LFS_ROOM`); a write that ran out part-way goes on
  from where it stopped. Data wins over code: an extent on the boundary that
  has not run since the reset is dropped for LittleFS, since its cart's folder
  still holds the code. A held one (below) stops the growth.
- **It grows a step early beside a still glass**, when the saver erases ahead
  for the next save (`moy_kvfs.c`, ERASED AHEAD) and fewer blocks are free
  than were taken and than a step: a boot leaves a store little more than a
  step, and the save would grow it in its midst, every block still to erase.
  An extent in the way stays (`moy_code_room_idle`): only a write drops one.
- **The growth stops at the floor** (owner, 2026-12-09): LittleFS never
  takes the area's last `[store] code_floor_kib` (board.toml; 160 KiB on the
  C3 Zero, 512 KiB on the consoles whose area is their store's tail; an area
  of its own never gives LittleFS a block), so the code a board runs in place keeps
  that room however full its store gets. A store that would need to grow into
  it answers NOSPC, the store-full notice. The store's size is what LittleFS
  has or may still take: up to the floor, or to the lowest extent in use,
  where its growth stops (`moy_code_size_blocks`).
- **The mount gives back what LittleFS no longer needs** (below).
- **Code fills from the back**, in extents of whole 4 KB sectors. The two
  meet in the middle. The store reports as free (`statvfs`, `moy_vol_room`)
  what a write can have: the code of what runs, and of a Python cart that ran
  since the reset, bounds it, and any other extent, a cache the write drops,
  does not. So playing a game takes nothing from the figure an install is
  held to.
  `moy_code.size()` says that size and the one after a restart, which
  Get Carts names where a restart makes the room a cart lacks.
- **The mapping is the store's own.** The partition is already mapped for
  LittleFS's reads, so the area costs no MMU pages and its bytes are
  addressable at once; the SPI flash driver invalidates what a program or an
  erase touches.

**Giving the area back (#389, `moy_code_give`).** At the kernel's mount,
before anything opens a file:

- **The warm check.** The root carries a stamp, a littlefs attribute
  (`MOY_CODE_GIVE_ATTR`): the block count at which the store was last found
  with nothing to give. A store whose count matches it, or that has not
  grown past two steps, or has no area, does nothing more: one attribute
  read, no traversal, no write. The stamp goes when a boot's removals free a
  step (`moy_lfs_remove`, every removal through KVfs and the store's C), and
  a store that grew has a new count, so either measures at its next boot.
- **How far.** The store is measured (a traversal), and the count to reach
  is the blocks it uses, each counted once, plus a step, or plus the blocks of its largest file to
  move where that is more, since a moved file is written whole before its
  old blocks go. Less than a step to gain stamps the store and stops.
- **The moving.** Every file with a block at or past that count is
  rewritten below it: a write of its first byte at offset 0 starts a new
  list of blocks and its close copies the rest and commits the new list in
  one commit, so a file is all old or all new, its attributes untouched.
  Then littlefs's own garbage pass compacts every metadata pair, pass after
  pass while one still moves something (a compaction writes one block of its
  pair, so a pair takes two). Meanwhile the medium refuses
  every erase at or past the count (`moy_kvol_ceiling`), which littlefs
  takes for a bad block and allocates past, so nothing new lands there.
- **The commit.** A traversal checks nothing is left past the count, and
  `lfs2_fs_grow` with the smaller count writes it into the superblock in one
  commit: littlefs takes a smaller count where it is built with
  `LFS2_SHRINKNONRELOCATING` (the store module's build gives it every
  source, `micropython.cmake`; `moy_code.c` refuses to build without it),
  and traverses once more for a block past it. Sectors littlefs gave
  back that read as a live extent are dropped, then the store is stamped.
- **Power and failure.** Each step is a littlefs commit, so a cut anywhere
  leaves the store mounting with every file whole and the next boot goes
  on; a file that does not fit stops the moving, and the count stops above
  what stayed (`tests/test_code_give.py` cuts the power at each of a
  give-back's writes in turn). `moy_code.given()` says what the mount did,
  and the soak fills and empties a board's store and gives back on glass
  (`tests/glass/test_soak.py`).
  It is not a format step: the layout and `store.ver` are unchanged.

**Why not a fixed partition.** A table change moves every offset and needs a
cable flash on every board, and a fixed split is a guess that is wrong both
ways: a T-Deck with no card fills its store with the seed set and the browser
console's add-on, and a board with a card leaves its store nearly empty. The
shared partition needs no table change; the area simply exists on a store the
new kernel formatted.

**What a store from an older image has.** Its LittleFS fills the partition,
so it has no area, and every compiled cart runs from RAM (section 4). The area
appears when the store is made new: a cable flash that erases it, or the
website's install. On a one-slot board (#385) the cable flash makes such a
store new itself: it reads the store's superblock and erases a LittleFS that
spans its partition (`tools/board_flash.py`, `arealess`). So an image with an area is a different LAYOUT for such a
board (`tools/ota_layout.py`): its id hashes, after the partition table, one
record saying the store has an area, which the build adds when the board
declares a floor and the kernel adds when its store has one
(`moy_ota_layout`). A board whose store has none is offered the cable
install (#354 step 6), never an update that leaves it without an area; a board
already on an area updates over the air. The record says only that an area
exists, not its size: a store keeps the boundary it has, so a store made
with 2026-12-08's fixed area keeps that LittleFS until it is made new. The floor keeps the area's last sector
from LittleFS's growth at least, so a store full to the end still has one and
reads as the layout it was made with.

**The 32 MB Waveshare P4: the cache reads the whole chip (#320,
2026-12-12).** A cache reads with 24-bit addresses by default, which reach
the flash's first 16 MB, and that board's store runs to 32 MB. Its
bootloader is built with ESP-IDF's experimental 32-bit cache reads for quad
flash (`CONFIG_BOOTLOADER_CACHE_32BIT_ADDR_QUAD_FLASH`, its
`sdkconfig.board`; its GD25Q256 is on ESP-IDF's list of 32-bit-address
chips), so its store, the tail from `0xA20000`, maps whole and its area is
the store's tail as on every other board. The kernel maps past the line only
when the cache's own register says its reads are 32-bit (`moy_kvfs.c`, THE
WINDOW): an image with the option over the air onto an older bootloader
would read the 16 MB below for every address past it, and maps only the
first 16 MB there, where its store then has no area. A table change goes on
by cable, which writes the bootloader too. It held a cable flash and an
over-the-air install through the installer on glass (2026-12-12).

**One area, the store's tail.** A `code` partition of its own (the
Waveshare P4's from 2026-12-09) was deleted on 2026-12-12, once the P4's
cache read past 16 MB and no board's table had one.

## 2. An extent, and the one writer

`moy_code.h` is the format's one copy. An extent is a 128-byte header at its
first sector (its kind, its length, the payload's size, an install sequence,
a signature, the cart's identity, a CRC over all of it), two words after it
and the payload at 256. NOR flash takes a program from erased (all ones)
without an erase, so the two words are written later, once each: COMMIT when
the payload and header are down, DEAD when it is dropped. There is no index:
the area is its headers, walked from the boundary up.

`moy_code_put` is the one writer, under the store's lock: the highest free run
that fits, erased, the payload, the header, the commit. A put cut short leaves
free space, never an extent. A drop programs DEAD. A pin (a running cart's)
also holds the extent until the next reset: neither a later put nor
LittleFS's growth takes a held extent's sectors, dead or alive. The hold
outlives the run because MicroPython's loader keeps what it read in place for
the whole boot: a name the code interns new is a qstr over the mapped bytes
(`persistentcode.c`'s `load_qstr`) and a long constant a str over them, the
qstr pool is never freed, and a dict the shell keeps may hold either. An
extent rewritten under them would rename them
(`test_names_a_cart_interned_in_place_outlive_its_run`). A dropped extent's
sectors therefore come back at the reset, and an area that fills with held
extents in one boot runs the next cart from RAM. The writes stop the cache on both cores, as every store write to
internal flash does: the writer drains the panel feeder first (`kv_quiet`).

**When it writes.** At install, and at a compiled cart's start when its code
is not there yet (a cart copied in by a path that did not install it, or one
whose extent LittleFS took): the start writes it and runs it. An update writes
a new extent beside the running one, never over it, and drops the old once it
is down; the old one's sectors stay held until the reset. A full area
drops the oldest extents not held until the new one fits; when nothing is left
to drop, the cart runs from RAM. Removing a cart drops its extents
(`code_area.forget`); one a removal path missed is found by nobody and taken
by the next put that needs the room.

**Capacity, with extents held until the reset (decided 2026-12-08).** A
launch writes nothing when the cart's extent is there (the install wrote
it), so holding changes only what the area can give back before the next
boot:

- **Many carts launched in one session.** Each distinct Python or Lua
  extent run is held (a compiled module's or a C module's only while its
  run lasts),
  up to `MOY_CODE_HELD` (64) a boot; the 65th distinct one runs from RAM.
  The area's contents are what installs put there; what holding takes away
  is LittleFS's claim on them. A store that fills grows only up to the
  lowest held extent, so in the worst case (every extent near the boundary
  has run) none of the area goes back to data until the reset: at most the
  whole area past the floor (its board.toml's). A write past that
  answers the store-full notice that a reboot would have room for.
- **An update of a cart launched since the boot.** The new extent is written
  beside the old, and the old, dropped, stays held: each such update costs
  its cart's extent once more until the reset. When no free run fits the new code, the
  install writes no extent and the new version runs from RAM until the next
  boot frees the old.
- **What the user sees when the area is exhausted:** nothing. The cart runs
  the same code from RAM (`code_area.run`, section 4), which costs what
  importing an `.mpy` costs (issue 81 has both against each other), and
  no notice is shown. The
  correct code always runs; only the RAM and the launch time differ. The
  log names the cart and why (`code_area.run`).
- **A run lets go of its hold when it ends or another starts over it**
  (`Player.release_world`, `Player._replace_code`): `MOY_CODE_PINS` runs hold
  their code at once, and a hold a run left would send every later one to
  RAM. Machine code read into RAM goes back with the run too.

**Why the hold is not narrower.** A hold only as long as something points
into the extent would need to know that nothing does, and three kinds of
pointer reach it: names interned in place (every qstr pool would have to be
scanned for one inside the extent), strings over its constants, and
function objects over its bytecode, either of which the shell may keep past
the run (a callback registered with it, a title, a cached dict). The first
is a walk of the pools. The other two are a conservative scan of every live
block of the heap after a collection, at each cart's stop. And the narrowing
would free almost nothing: a cart's own names (its functions, its globals,
its attributes) are new to the image, so nearly every cart interns some, and
its extent would be held anyway. The hold until the reset is kept.

## 3. Python

**An app's source with its compiled copy beside it** is the official apps'
layout (decided 2026-12-08): the manifest's main stays `main.py`, and
`main.mpy` beside it is that source compiled, followed by a 16-byte trailer
naming the source it was compiled from (its length, its crc32, whether it
defines a top-level `_layout`; `native/moy_store/moy_load.h`,
`MOY_MPY_TRAILER`). No manifest field says so: the copy's presence does. The
store's load (`moy_cat.c`) reads the trailer and then main a piece at a
time, never whole; while the two agree, the copy runs in main's place and the
loaded cart's `src` is None (`moy_carts.compiled_copy`). Main's text is read
when something asks for it (`moy_carts.source_text`: the Editor, a crash's
line, a service, a console that runs no `.mpy`, such as the host or a
browser). An Editor write of main removes the copy (`moy_carts.drop_copy`),
and a main changed any other way no longer agrees with the trailer, so stale
code never runs. An older console knows nothing of the copy and runs the
source. The cart's modules (`lib/*.py`) stay source. `tools/mpy_cart.py`
makes this layout by default.

**A compiled Python cart** names `main.mpy` as its main
(`moy_carts.is_compiled`, `moy_cat.c`), as a wasm cart names its module: the
pinned MicroPython's bytecode, the same on every chip. `tools/mpy_cart.py`
makes one from a source cart (`--module`). It carries no source unless asked to (`--src`
keeps it under `src/`, to read), because a compiled cart's `src/` is read
whole into RAM with the cart.

**Who compiles it.** The release compiles the official carts and the store a
published one, as for Lua (owner, 2026-12-07, question 2), with the same pin's
mpy-cross. Python is sealed by nothing (`docs/os_2026-11.md` §4): a crafted
`.mpy` can do no more than a `.py` already can, so the board takes bytecode
from any source its consent covers, and needs no signature of its own for
this tier. A user's own cart in the dev loop is source and runs from source,
compiled in RAM as it always was; publishing it through the store is what
compiles it.

**A console that saves its own compiles** (`MOY_CODE_SAVE`, a board's
`mpconfigboard.h`: on for every console board, owner 2026-12-09; the
headless Zeros carry none; its numbers on issue 81)
compiles a source cart that has run once as it stands (a playtest the Editor
starts never saves, so the dev loop burns no extent: `Player._saves_now`),
the Player's native rewrite as it always does, and saves the result as the
compiled copy beside main (`moy_code.compile`, `code_area.save_copy`), with
the trailer the release writes; that run and every later one run the copy
from the area, and an edit drops it as it drops the release's. Saving needs
each compiled function's size and children (`MICROPY_PERSISTENT_CODE_SAVE`),
which stock MicroPython also writes into every frozen function's record:
215,968 B on the T-Deck, past its slot. `tools/patch_code_save.py` keeps them
on code compiled in RAM alone, and the option costs the image 2,288 B. The
option also makes the native emitter's code position-independent (its qstrs
through the module's table), on every compile. A saved copy's machine code
calls its firmware's `mp_fun_table` by index, which Moybyte's MicroPython
patches extend, so its trailer's flags carry `MOY_MPY_SAVED` and the 4
bytes before the trailer the firmware's 32-bit tag (`moy_code.build`;
MicroPython's loader reads neither). The tag is a crc32 the board's build
takes over the patched MicroPython sources the machine code depends on: the
`py/` headers, the native emitters, assemblers and glue, and the port's and
board's configuration (`tools/code_abi.py`, `MOY_CODE_ABI`). The code reaches
the table, qstrs and constants through data, never an address of the image,
so a build that only moves the image's code keeps the tag and every saved
copy. A copy saved under another tag, after an update that changed those
sources or in a store restored from another board, is dropped at its next
run and saved again (`code_area.current`). A copy the
loader refuses as another VM's ("incompatible .mpy", `py/persistentcode.c`,
before any of it runs) runs main's source in its place
(`code_area.foreign`).

**What is stored.** One extent a cart: a ROMFS image (MicroPython's
`extmod/vfs_rom.c` format, `code_area.romfs`) of its `.mpy` files, filed under
the cart's id and a signature of the files' names and bytes and the cart's
version (one crc32 chained over them, each file's taken in C by
`moy_store.crc_file`: an edit that keeps a file's size and time is a new
signature). Stock ROMFS is one immutable image in a partition named `romfs`, which cannot take a cart's install or removal on its own; each extent
is its own image instead, which `vfs.VfsRom` mounts from any buffer.

**No step holds a cart's code whole in the heap.** The install lays the
image's records between the files' bytes and the one writer reads each file
a piece at a time (`moy_code.put_file`'s pieces), and a console's save
writes the module into its file as the saver makes it (`moy_code.compile`
into a stream). A buffer the size of the code is a block the gc heap must
find whole, and on a fragmented heap one it could not place added an area
that a later long-lived object kept (issue 81).

**How it runs.** The Player hands a compiled cart to `code_area.run`, which
finds its extent (writing it first where it is missing), pins it, opens
`main.mpy` in the extent's image and runs it with the cart's namespace as its
globals (`moy_code.run`). MicroPython's loader reads an `.mpy` whose bytes are
mapped (`MICROPY_VFS_ROM`, a board's `mpconfigboard.h`) in place, as frozen
code is read: the bytecode, its constant strings and the names it interns
stay in flash, and only the function objects and what the code builds take
the heap. The run's end unpins it. A board that declares an area and lacks
`MICROPY_VFS_ROM` would copy every cart in silently;
`tests/test_code_area.py` fails it.

**A cart's own modules** (`lib/*.mpy`; `tools/mpy_cart.py` compiles a
cart's `lib/*.py`) go into the same image under `lib/`. For the run the image
is mounted (`vfs.mount(VfsRom(view), "/.code<offset>")`) and its `lib/` is
first on `sys.path`, so the cart's `import` reads each module in place as it
reads main; the run's end takes the folder off the path, forgets every module
imported from it and unmounts the image (`code_area.Running.release`). Run
from RAM, the cart's own `lib/` is the path, by the same rule.

**Machine code runs where it lies** (owner, 2026-12-09; issue 81 has the
numbers). Bytecode costs a compute-bound game the auto-native speed its
source run has (`@micropython.native`, which the Player applies to a source
cart's top-level functions), so the copy a console saves is native: the
Player's rewrite, compiled by the board. The loader (`py/persistentcode.c`,
patched by `tools/patch_native_in_place.py`) offers each native Python
function whose bytes it reads in place to the board's hook
(`MP_PLAT_EXEC_ROM`, beside `MOY_CODE_SAVE` in `mpconfigboard.h`), which is
`moy_code_exec` (`moy_code.h`, MACHINE CODE IN PLACE). It answers an
execution address only for code 4-byte aligned and whole inside the payload
of a committed Python extent the boot holds, and the loader then takes no
buffer and makes no commit:

- **on an ESP32-S3** the instruction-bus alias of the same flash page. One
  MMU table serves both buses, so the store's own mapping (section 1) is
  executable at a fixed offset and no page is mapped for it. The I-cache
  lines over the function are dropped first: a program or an erase of the
  flash invalidates only the data bus's.
- **on a P4** the address itself: one bus, and the boot's PMP layout makes the
  flash window executable. The loader's assign drops the I-cache lines
  (`tools/patch_native_code_icache.py`).

The function's prelude is read where it lies on a P4; on an S3 it is still
copied to the heap (from the data alias), as the stock loader copies it
because the I-bus faults a byte load: a native call reads it on every call,
and read from flash it cost the T-Deck frames the copy does not (issue 81).
Its children table and its function objects take the heap too. Anything
else is copied as before: a function the hook refuses, viper and inline
assembler (they may take rodata, BSS or a relocation at load), a copy read
into RAM (section 4), a host. Code that needs relocation (a native module
MicroPython's linker builds from C) runs from RAM; the C modules' mechanism
(section 5) is a module built to need none.

**Alignment** is the writer's: the saver gives each native function's
leading number 0x80 bytes until its code starts 4-byte aligned in the `.mpy`
(a padded varuint every loader reads), and `code_area.romfs` starts each
file's bytes 4-byte aligned in the image, whose payload starts aligned
(`MOY_CODE_PAYLOAD`). mpy-cross built from the same tree aligns the same way.
`moy_code.xip()` counts the functions run in place and those copied since the
boot, and `xip(False)` copies every later load (a measurement's other half).

**What may run there.** Python's loader is answered only for what the one
writer committed into a Python extent, held until the reset, so the code cannot be
rewritten under a function that still points at it (section 2). A saved copy
runs only on the firmware whose tag it carries (above). Python is sealed by
nothing (`docs/os_2026-11.md` §4): a program that can call `moy_code.put`
can already run machine code from RAM through any native `.mpy`, so running
it from the area adds no reach. The executable alias is not new: the S3's
I-bus already reaches every page the store maps, and the P4's flash window
was executable. A Lua extent is never answered: its chunks are loaded as Lua,
under the signing rule (section 5).

## 4. When the area cannot hold it

The cart's `main.mpy` is read into RAM and run from there (`moy_code.run`
copies a buffer outside the mapping), which costs what importing an `.mpy`
costs. A host has no area and runs no compiled Python cart.

## 5. The other tiers, on the same area

- **Lua** (the C3's Moy Mesh first, then the consoles; owner, 2026-12-07):
  an extent of kind `MOY_CODE_KIND_LUA` holds one chunk the release dumped
  stripped and aligned (`LUA_DUMP_FIXED`) and its Ed25519 signature after
  it. The one writer commits it only when the signature verifies, read where
  it was written, under the key the image is built with (`MOY_CODE_LUA_PUB`;
  the unix port's test key, `MOY_CODE_LUA_TEST_KEY`); an image without a
  key commits no Lua extent, since a crafted chunk escapes Lua's sandbox
  (lundump verifies nothing). `moy_code_put_file` is that writer fed from a
  file in C, a piece at a time, so a chunk reaches the area without passing
  through a heap (the C3's need); `moy_code_chunk` hands a loader the chunk
  where it lies. Lua's loader, given mode `bf` and the chunk in one block,
  leaves each function's code in it (`native/moy_lua/lua/MODIFICATIONS.md`,
  item 6); constants and nested protos are copied.

  **The image: whole functions in flash** (item 7). The writer also builds
  the chunk's image in the same extent, after the signature (8-byte
  aligned): every function's Proto, constants, nested list, upvalue
  descriptions and string constants as the VM's own objects, their pointers
  absolute for the address the extent lies at. It measures the image from
  the source before it picks the run, and builds it from the chunk where it
  was written, once the signature verified, before the commit. What the
  release signed is the chunk alone: the image is this writer's reading of
  verified bytes, kept by the extent's commit as the chunk is, and its
  header's stamp, address and sum make a loader refuse one another VM
  built or one for another address (`moy_code_image`: STALE, and the next
  put of the chunk makes it again; the header's `pad` marks an extent whose
  image was tried, so one written before images is STALE too). A chunk that
  can have none, or a build that fails, leaves the image's header erased,
  and the chunk loads as item 6 has it; so does an extent written where no
  run held the chunk and its image both (an area LittleFS grew over), which
  the writer then puts alone. A state holds images from its
  making (`lua_newstaterom`), so each door makes its state with the images
  of the chunks it will load: a service's from its scripts, a window's run
  from the scripts `run_begin` resolves in its cart's folder.

  **A service's images share their strings.** A service's scripts load in
  one order (`device/zero_svc.py`'s `chunks`: its shared scripts, then its
  entry), and the writer builds each script's image after the images of the
  scripts before it (`moy_code_put_file`'s `after`): a string an earlier
  one has is referred to where it lies (item 7, "Images that share their
  strings"), so Moy Mesh's `service.lua` and `mesh.lua` are both whole in
  flash. The service's state holds them in that order (`moycore_svc.c`'s
  `images`). `moy_code_image` finds each image one was built after by where
  it lies and answers STALE when one is gone, dead, rewritten or no longer
  the same, and, given the extents it should follow (`after`, which
  `zero_svc` passes), when it followed others; the services host writes
  such an extent again, after the scripts before it, and the state holds
  an image only beside the ones it was built after as they were, whatever
  the area says. A held image also holds those extents.

  **Held while a state lives** (#320, 2026-12-16). A Lua state points into
  its chunks' extents (their functions' code), its images' and the extents
  of the images those were built after until it closes, and Lua copies out
  nothing it keeps past its close: no interned name or string outlives the
  state, as MicroPython's do (section 2). So each is a use the state takes
  (`moy_code_chunk`'s and `moy_code_image`'s record, `moy_code_uses.h`)
  and gives back once it has closed, as a compiled or C module's run gives
  its one back: a cart's run at its close (`moycore_lua_close`), a service
  at its end (`moycore_svc.c`'s `end`). An extent no state uses is the cache
  an install's eviction may take. A record that is full, or the runs' table
  (`MOY_CODE_PINS` extents in use at once), holds the extent until the
  reset instead, and a caller with no record (`moy_code.chunk`, a test's)
  holds it until the reset too.

  **The key and the chunks** (owner, 2026-12-10). The release's Lua signing
  key is Ed25519, made once by `make lua-keygen` (`tools/lua_sign.py`) and
  kept beside the OTA key, never in the repo; its public half is
  `tools/lua_sign.py`'s `PUBLIC_KEY`, which every image is built with
  (`tools/board_config.py`'s `lua_pub_define`; a bench image trusts the
  bench key beside it, `tools/bench_keys.py`). The board signs nothing: the build does.
  Each Lua script `x.lua` of an official cart gets `x.luac` beside it, its
  chunk dumped by this tree's VM (`tools/lua_dump.c`, `LUA_DUMP_FIXED`: the
  chunk format follows the VM, not upstream `luac`) and its signature after
  it, wherever a tool takes a seed cart's files with a key at hand
  (`tools/web_pack.py`'s `seed_files` under `sign_lua`: the release's
  index, a cable install's store) and in an image's packed seed (`tools/gen_device_carts.py`,
  its `chunks`, which `moy_seed.c` writes beside the scripts). A build signs
  with the key `$MOYBYTE_LUA_SIGNING_KEY` names; where it names none,
  nothing is signed, the build says so, and the image's Lua carts run from
  RAM.

  **The door into a run.** `moycore.load` takes, in place of a chunk's text,
  an installed Lua extent's offset (`modmoycore.c`'s `run_chunk`): it is
  resolved by `moy_code_chunk`, which answers only for a live extent of the
  Lua kind and keeps it for the run's state, and loaded with its functions where
  its image lies when the run's state holds that image, else in mode `bf`
  (`moycore_lua_exec_fixed`). The state holds the images of the offsets
  `moycore.run_begin` is handed (its `rom`, the same scripts in the same
  order: `device/moycore_glue.py`), each unless an earlier one has its
  strings or one it was built after is not held before it. That is the one
  binary a run takes; every text
  chunk stays mode `t`. The area's C finds, writes and replaces a script's
  extent (`moy_code_lua`, `moy_code.h`), in the orders a cart's states load
  its scripts (`moy_cat_lua_order`, `moy_cat.h`): the store's load leaves a
  script with its signed chunk beside it unread (main's chunk is the cart's
  `mpy`, a source's text None, `moy_cat.c`), the install writes every chunk
  of the cart into the area in those orders (`moy_code_lua_install`, which
  `lua_code.install`, Get Carts and `pkg install` step), a window's run
  takes its cart's folder and resolves each script in C, writing one that is
  missing first (`native/moy_play/moy_play.h`, THE SCRIPTS), and an app's
  service takes each as its extent's offset through `runtime/carts/lua_code.py`'s
  `script`, the consoles' and the Zeros' one body. A kid's own cart carries
  no chunk and compiles from its text: the launch's lean load leaves it
  unread too, and the window's run reads it out of the cart's folder as it
  parses (`moycore_lua_exec_file`), where a service's takes the text. An Editor write of a script drops the chunk beside it
  (`moy_carts.drop_chunk`).

  **The door into a service** is the same: `moycore.svc_start` takes an
  installed Lua extent's offset in place of a script's text
  (`modmoycore_svc.c`), resolved by `moy_code_chunk`, kept as an address
  rather than copied, with its image where its extent holds one: the
  service's state holds every image of its scripts from its making, the
  largest chunk's first and each unless an earlier one has its strings, and
  loads a held one's functions where they lie, any other chunk in mode `bf`
  (`moycore_svc.c`'s `load_chunks`). A Zero's services take it
  (`device/zero_svc.py`, THE CODE AREA): a script `x.lua` with `x.luac`
  beside it (the chunk and its signature) is written at its service's
  first start with `moy_code.put_file`, filed under `<cart id>/x.lua` and
  the signature's last four bytes, and found there by the starts after; a
  script without one, or one the image's key refuses, is read as its text.
- **C modules** (`moy_elf`; owner, 2026-12-09): an extent of kind
  `MOY_CODE_KIND_ELF` holds one signed module file whole, committed only when
  the native tier's admission passes it where it was written
  (`moy_code_admit_elf`: the signature with no consent, the loader's verdict,
  the module's in-place table). The module is POSITION-INDEPENDENT rather
  than relocated at install: its text and rodata are never rewritten on the
  board, and its data, bss and GOT are RAM taken at its start, so an idle
  module holds no RAM. Its code reaches that RAM through s11 (the SDK's build
  rewrites every reference to data, `tools/elf_xip.py`), and `moy_code_elf`
  answers the extent where it lies, held for the run (a use the run's one
  way out gives back, `moy_code_done`: `moy_xip.stop`, or the U-mode
  module's unload, whether it ran or its start failed), with the address
  it executes at (the I-bus alias on a C3 or S3, as above). `moy_xip.h` is
  the authority. The C3 runs it (riscv32; `native/moy_elf/README.md`, The
  C3), and the P4s in U-mode, a PMP window RX over the extent, written at
  the module's first run and filed under its cart's folder and file name as
  an AOT module is (`moy_code_place`; `native/moy_elf/README.md`, In place
  on the P4s). An S3's big module runs from its extent too (owner,
  2026-12-15; `native/moy_elf/README.md`, In place on the S3s): its Xtensa
  code reaches every address through a literal pool, which no register
  replaces, so its build puts the pool below its text, the writer places the
  extent so the text starts a flash page (`moy_code_place`'s `page_at`), and
  the start maps a page of PSRAM holding the pool below the text's pages.
- **AOT** (WAMR XIP, #158; owner, 2026-12-04 and 2026-12-09): an extent of
  kind `MOY_CODE_KIND_AOT` holds one compiled cart's module file whole, its
  signature trailer included, filed under its folder and file name
  (`doom.moy/main.esp32s3.f2.aot`, which `code_area.forget` drops with the
  cart) and the crc32 of its signature. The modules the tools build are XIP
  (`native/moy_wasm/moy_wasm_key.h`, `xip 1`): every call goes through the
  module's tables and its text carries no relocation, so the runtime runs it
  where it lies and nothing of the relocator is needed.

  **The writer commits one only when the compiled tier's admission passes
  it** (`moy_code_admit_aot`, the module's signature under the image's keys,
  with no consent), read where it was written: a module is native code
  trusted by its signature alone, and an image without the tier commits
  none. An unsigned module (the dev loop's, a cart granted full access)
  never runs from flash; it is read into PSRAM as every module was.

  **The run.** A session (`native/moy_wasm/modmoy_wasm.c`'s `aot_place`)
  finds the module's extent by its key and signature, writes it first where
  it is missing (Get Carts and `pkg install` write it at install,
  `code_area.install_module`; a full area evicts the oldest extent no run
  holds, `moy_code_evict`), and takes it through `moy_code_aot`, which
  answers only for a live AOT extent whose payload the MMU resolves to flash,
  drops the instruction cache's lines over its execution range (on the S3
  through the I-bus alias) and holds it for the session: the module is
  unloaded before the session ends, and nothing points into the extent after,
  so the session's end lets it go (`moy_code_done`) and a later install's
  eviction may take it, as a Lua state's end lets its extents go (the hold
  until the reset is Python's alone, section 2). The session hands
  the runtime the mapped file; the loader reads it through the data bus and
  runs the text through the instruction bus, on the S3 at the alias
  (`os_get_ibus_mirror`), on a P4 at the address. The admission runs again
  over the bytes in place before the load, as for a file. The loader copies
  the data segments into the session's pool, so the extent is the only thing
  the run points into. An XIP module the area does not hold (no area, no
  room, unsigned, `moy_wasm.area(False)`) runs from its file, read into
  PSRAM and kept for the run; a module built `xip 0` is relocated into PSRAM
  as before. The fit checks size each shape (`moy_wasm_footprint.h`,
  `MOY_WASM_SHAPE_*`): in place, the load holds neither the file nor the
  text.
- **The C3 Zero** keeps an area in its 1,856 KiB store, what LittleFS leaves
  free with 160 KiB of it the floor (its board.toml says why), which holds its
  services' Lua chunks and its C modules: it runs no Python cart, so it builds no
  `MICROPY_VFS_ROM`. The floor holds Moy Mesh's two scripts with their
  images and an update of them (`tests/test_code_area.py`). The area took no
  change to its table.
