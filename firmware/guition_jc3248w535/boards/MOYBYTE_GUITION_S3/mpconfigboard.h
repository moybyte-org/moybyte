// Moybyte Guition JC3248W535 (mainline MicroPython). Board facts only --
// performance levers live in sdkconfig.board beside this file.

#ifndef MICROPY_HW_BOARD_NAME
#define MICROPY_HW_BOARD_NAME               "Moybyte Guition S3 (JC3248W535)"
#endif
#define MICROPY_HW_MCU_NAME                 "ESP32S3"

// USB: the S3's USB-Serial/JTAG peripheral, NOT TinyUSB CDC -- copied from the
// T-Deck's #201 verdict, which is a CHIP fact, not a board fact: with USBDEV
// on, MICROPY_HW_ESP_USB_SERIAL_JTAG is forced to 0 on the S3 and the image
// ships with no stdin path at all (tusb_init is only reached from a REPL this
// console never returns to). USBDEV off + the sdkconfig's primary-console
// promotion is what makes the serial dev channel work under the desktop.
// Do not "restore" CDC without reading the T-Deck's mpconfigboard.h block.
#define MICROPY_HW_ENABLE_USBDEV            (0)

// UART REPL OFF, same reason as the T-Deck: it shares stdin_ringbuf with the
// USB path, and U0RXD is a floating pin whose noise reads as typed input
// exactly while the USB path is being debugged.
#define MICROPY_HW_ENABLE_UART_REPL         (0)

// I2C0 is the AXS15231's touch bus (addr 0x3B), the kernel's bus (MOY_BUS_I2C_*
// below): nothing opens a machine.I2C on port 0. (Pins from the owner's
// working ESPHome definition.)
#define MICROPY_HW_I2C0_SCL                 (8)
#define MICROPY_HW_I2C0_SDA                 (4)

// Stage 4 decided (owner call 2026-08-20): the TF slot is the CART STORE when
// a card is present. It lives on its OWN SPI (SPI3: CS 10 / MOSI 11 / SCK 12 /
// MISO 13 -- community pin map, verified on this glass), sharing NOTHING with
// the QSPI panel on SPI2 -- so the port's plain machine.SDCard is the RIGHT
// driver here. The (0) this shipped with was the T-Deck template's foot-gun
// guard (there SD shares the panel host and machine.SDCard wedges the board);
// that hazard does not exist on this wiring.
#define MICROPY_HW_ENABLE_SDCARD            (1)

// exFAT in FatFS (lib/oofatfs, whose ffconf.h reads this define; ESP32 ports
// leave it off). A card over 32 GB ships exFAT, and without it a read-only
// vfs.mount of one fails with ENODEV: the TF slot is the console's cart store
// when a card is in it (device/card_store.py), and a big card is the common one.
// FAT12/16/32 cards mount as before. LFN is already on, which exFAT needs.
#define MICROPY_FATFS_EXFAT                 (1)
// FatFS takes the store's lock around every call on the card's volume, which
// a program's own task works too (native/moy_store/moy_vol.h, THE STORE'S LOCK);
// its long-name buffer is on the calling task's stack (tools/patch_fatfs_lfn.py).
#define MICROPY_FATFS_REENTRANT             (1)
#define MICROPY_FATFS_ENABLE_LFN            (2)
#define MICROPY_FATFS_SYNC_T                uintptr_t

// The Python heap's PSRAM reserve: the T-Deck's, over the same 8 MB (its
// mpconfigboard.h says what it covers).
#define MOYBYTE_GC_SPLIT_KEEP               (1024 * 1024)
// While a compiled or native cart's run reserves its need, the reserve is
// this plus what the run has still to take: the run takes its share as it
// loads, and the console's own Python (the pause card, a notice) still grows
// beside it. What a run makes after its load (the music's blocks) fits in
// what stays. The PSRAM ledger holds the heap to the one or the other
// (native/moy_kernel/moy_mem.h, THE HEAP and THE RUNS).
#define MOYBYTE_GC_SPLIT_LENT               (1024 * 1024)

// One growth of the Python heap adds at most this much (tools/patch_gc_grow_step.py):
// the stock step is the whole heap, so a 20-32 KB request a collect could not
// place among the desk's holes added a megabyte, and one survivor in it kept
// that megabyte for the session. A request bigger than the cap still gets an
// area of its own size. The step is the headroom a cart's garbage collects
// in: measured on the T-Deck 2026-11-04, Brick Siege collected once in 120 s
// on the stock 1 MB step and on this one, three times on a 256 KB step.
#define MOYBYTE_GC_GROW_MAX                 (512 * 1024)
// A heap that keeps a quarter of the step free, in pieces too small for the
// request, grows by one PSRAM page instead (tools/patch_gc_grow_step.py, #389).
#define MOYBYTE_GC_GROW_GAP                 (64 * 1024)
// A request of a PSRAM page or more that a collect cannot place grows an
// area of its own size, which no smaller request is placed in and the sweep
// frees once the request's object dies (tools/patch_gc_solo.py, #389).
#define MOYBYTE_GC_SOLO_MIN                 (64 * 1024)
// An area grown while a run reserves (a compiled or native cart's) whose free
// tail reaches an eighth of the growth step gives that tail back at a sweep
// (tools/patch_gc_shrink_tail.py, THE LENT AREAS, #386).
#define MOYBYTE_GC_SHRINK_MIN               (MOYBYTE_GC_GROW_MAX / 8)

// Paint SAVES pictures, and since 2026-09-07 a `.moyimg` is a deflate stream --
// ONE format, the compressed one (runtime/carts/moy_image.py). The esp32 port sits at
// MICROPY_CONFIG_ROM_LEVEL_EXTRA_FEATURES, which builds `deflate` READ-ONLY:
// upstream gates the compressor at FULL_FEATURES, so without this line a board
// can open every picture on the card and cannot write one.
// tests/test_moy_image.py pins all five boards, because a board that is missed
// fails at the moment a kid presses save and nowhere earlier.
#define MICROPY_PY_DEFLATE_COMPRESS         (1)

// The map-lookup cache, 128 -> 512 slots (384 bytes of .bss) -- the T-Deck's
// mpconfigboard.h explains the mechanism and the REPR_C half the shared build
// applies. A/B'd on this board's own glass, 2026-09-21, Brick Siege, diag on,
// three runs a side:
//
//     stock                     fps 47     worst 42-47   mp_map_lookup 13-17%
//     re-aimed index, 128       fps 48     worst 46-48                 17.3%
//     re-aimed index, 512       fps 49     worst 46-48                 15.1%
//
// A smaller win than the T-Deck's (this board is 8-10% gc_alloc where the
// T-Deck is 1%, so the lookup is a smaller share of its frame), and the
// median's step is near this board's run-to-run noise; the tail and the
// sampled share move the same way, which is what carries it. Tables in #77.
#define MICROPY_OPT_MAP_LOOKUP_CACHE_SIZE   (512)

// The WebAssembly engine's run thread (native/moy_wasm): its stack size and
// whether it lives in PSRAM. PSRAM, measured 2026-09-25 on the Guition S3 with
// the hello module: an internal stack costs a run its whole size in internal
// SRAM (17 KB with this one) against about 1 KB for a PSRAM one, and the two
// ran step(400000) in 276 vs 277 ms. With WiFi and BLE up this board has no
// 17 KB to give. 16 KB is eight times the hello module's high-water mark
// (2.2 KB); a stack overflow traps cleanly (the AOT stack check), it does not
// corrupt.
#define MOY_WASM_STACK_BYTES                (16 * 1024)
#define MOY_WASM_STACK_PSRAM                (1)

// The console's stdin ring, grown into PSRAM by native/moy_serial on the first
// `recv`: twice the [serial] window, so the window the host sends on an ack
// lands while the store writes the last one instead of stalling the USB
// endpoint at the port's 260 bytes. The module's header says which boards may.
#define MOY_SERIAL_RING_BYTES               (32768)

// The kernel's recovery floor (native/moy_kernel): moy_axs's entry points, its
// portrait 320x480 framebuffer in wire order, the glass's own and the
// console's default (moy_axs ships it straight; turned to 480x320 by
// Settings' Screen, board.toml's [panel] orientations, it is turned in the
// band copy: moy_kernel_screen_w/h). Its input is the AXS15231's touch below (board.toml's [profile.touch]),
// brought up by the floor on the kernel's bus.
#define MOY_KERNEL_PANEL(fn)                moy_axs_k##fn
#define MOY_KERNEL_PANEL_W                  (320)
#define MOY_KERNEL_PANEL_H                  (480)
#define MOY_KERNEL_PANEL_ROT                (0)
#define MOY_KERNEL_PANEL_SWAP               (1)
// The boot animation (native/moy_kernel/moy_boot.h): moy_axs's kblit, klend,
// kback, kband and kland, at up to this many frames a second.
#define MOY_KERNEL_BOOT_PLAY                (1)
#define MOY_BOOT_PLAY_FPS                   (60)

// The VM stop (docs/history/kernel_cartpath_2026-10.md section 5): this board's lever.
// The kernel stops the VM for a VM-free game whose fit check fails with the VM
// up (the `need` policy: a Doom-sized compiled cart), runs it with no VM over
// the panel's own framebuffer (moy_axs's kernel entry points above), and
// starts the VM again after it, mounting the card's open volume with no bus
// traffic (native/moy_play/moy_play_stop.c). A board without it keeps the VM
// for every run.
#define MOY_VM_STOP                         (1)

// Input's BLE HID keyboard (native/moy_input/moy_ble_task.c): the kernel's
// central over NimBLE, its bonds in NVS. There is no `bluetooth` module.
#define MOY_INPUT_BLE                       (1)
#define MICROPY_PY_BLUETOOTH                (0)

// The glass's layer pool (native/moy_glass/moy_buf.h): the most bytes of
// released layer buffers it keeps for the next run, inside the kernel's 1 MiB
// PSRAM share (native/moy_play/moy_play.h). One 320x240 layer: a
// scroll cart's 384,000-byte world is freed at exit and allocated again.
#define MOY_GLASS_POOL_BYTES                (160 * 1024)

// The PSRAM page window (native/moy_pages/moy_pages.h): the addresses a big
// block of scattered 64 KB pages is mapped at, as many as the PSRAM has, from
// the one 32 MB table the image's flash mappings and the PSRAM heap share.
#define MOY_PAGES_WINDOW_KIB                (8 * 1024)

// The frame's hot code and data, packed at the head of flash text and
// rodata, served from PSRAM (native/moy_kernel/moy_hot.c): the octal PSRAM
// refills a cache line faster than the quad flash.
#define MOY_HOT_PSRAM                       (1)

// THE SHARES' ROWS (native/moy_play/moy_play.h): this image's line, named by
// its board.toml OTA id (tests/test_board_toml.py holds the two together).
#define MOY_SHARES_BOARD                    "guition_s3"

// The banded present (native/moy_glass/moy_present.h): this panel module's
// kernel transport (kwait/kkick/kship) under the kernel's frame state machine.
#define MOY_GLASS_BANDED                    (1)

// The radio link is the kernel's (native/moy_net/moy_link.c, moy_net.Link): it
// holds esp_now's one receive callback, so the port's espnow module is out of
// the image and Python cannot take the callback from it, and a soft reset
// (which would deinit the port's) leaves the link and its ring up.
#define MICROPY_PY_ESPNOW                   (0)
#define MOY_NET_LINK                        (1)
// The WiFi driver is the kernel's too (native/moy_net/moy_wifi.c): the station
// starts and stops as the radio's lease asks, and Python never constructs the
// port's network.WLAN on this board.
#define MOY_NET_WIFI                        (1)
// The mDNS name (`<name>.local`, Settings' Name) the console answers to while
// its SSH server serves (runtime/system/ssh_service.py).
#define MOY_NET_MDNS                        (1)
// The live socket between the page this console serves and it (native/moy_net/moy_live.h).
#define MOY_NET_LIVE                        (1)
// Its page over https on demand (native/moy_net/moy_net.h, HTTPS ON DEMAND).
#define MOY_NET_HTTPS                       (1)

// The VM abort: the scheduler stops a background Python callback that never
// returns while the shell goes on (native/moy_kernel/modmoy_guard.c).
#define MICROPY_ENABLE_VM_ABORT             (1)

// The VM's task stack, made at boot and kept: 20 KB where the port's is 16. A
// handheld's shell draws deepest here: the bar's battery glyph, a canvas its
// page calls back into Python for, under the control center. 16 KB ran out on
// a CoreS3 (2026-12-05), and the UI tree's walk stops 2 KB over MicroPython's
// stack limit (native/moy_uitree/modmoy_uitree.c, UIT_STACK_RESERVE).
#define MICROPY_TASK_STACK_SIZE             (20 * 1024)

// MicroPython's ROM filesystem, for the code area's in-place reads
// (native/moy_store/code_area.md; the T-Deck's mpconfigboard.h says why).
#define MICROPY_VFS_ROM                     (1)

// The console saves a source cart's compiled code (#320, MOY_CODE_SAVE; the
// T-Deck's mpconfigboard.h says what it takes).
#ifndef MOY_CODE_SAVE
#define MOY_CODE_SAVE                       (1)
#endif
#if MOY_CODE_SAVE
#define MICROPY_PERSISTENT_CODE_SAVE        (1)
// The copy's machine code runs where it lies in the code area (moy_code_exec;
// the T-Deck's mpconfigboard.h).
#define MP_PLAT_EXEC_ROM                    moy_code_exec
#endif

// THE REGION (native/moy_kernel/moy_kmem.h), the kernel's blocks that last:
// its high water over a full suite plus a fifth, in
// whole 16 KiB (the readings: #456).
// The high water is taken less the 32 KB stdin ring the first push over the
// cable makes and keeps (moy_kernel.h, THE CABLE'S RING).
#define MOY_KPOOL_REGION                    (464u * 1024u)

// THE NET'S POOL (native/moy_kernel/moy_netpool.h), PSRAM for the blocks the
// radio, lwIP and the connections' tasks keep.
#define MOY_NETPOOL_BYTES                   (48u * 1024u)
