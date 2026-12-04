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

// The Python heap may grow on demand (split heap), but never into this much
// of PSRAM: it is the Lua VM's, the panel DMA's and the layer pool's share.
// The biggest corpus cart's VM peaks near 1.8MB live and the pool that serves
// it holds up to half that again at its parse-time peak; a card with two
// dozen carts grows the launcher's heap 1.5MB at boot. 3MB keeps the biggest
// cart loadable behind that. See tools/esp32_build_lib.sh.
#define MOYBYTE_GC_SPLIT_RESERVE            (3072 * 1024)

// One growth of the Python heap adds at most this much (tools/patch_gc_grow_step.py):
// the stock step is the whole heap, so a 20-32 KB request a collect could not
// place among the desk's holes added a megabyte, and one survivor in it kept
// that megabyte for the session. A request bigger than the cap still gets an
// area of its own size. The step is the headroom a cart's garbage collects
// in: measured on the T-Deck 2026-11-04, Brick Siege collected once in 120 s
// on the stock 1 MB step and on this one, three times on a 256 KB step.
#define MOYBYTE_GC_GROW_MAX                 (512 * 1024)

// The gc mark stack's depth (MicroPython's stock is 64 entries; #96). The
// mark pushes every unmarked child of an object at once, so the depth a
// collection needs is the sum of the widths along one path from a root:
// sys.modules, the shell's own state, a module's globals, a folder's rows.
// A push past the stack is dropped and the collection ends in a rescan of
// the whole heap, again for as long as one drops, which was most of every
// collection on the stock depth. Each entry is 8 bytes of internal SRAM (a
// block and its area).
// This depth holds the deepest mark measured on the S3 consoles' (T-Deck,
// CoreS3, Guition S3) desks and grown heaps; Notes on a grown heap goes past
// it and pays one rescan. At 1536 the CoreS3 could not start Bluetooth again
// (its host task found no internal block for its stack), so the three keep
// the depth that left every start working.
#define MICROPY_ALLOC_GC_STACK_SIZE         (1024)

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
// landscape 480x320 framebuffer in wire order (the module turns the bands onto
// the portrait glass). Its input is the AXS15231's touch below (MOY_INPUT_TOUCH_*),
// brought up by the floor on the kernel's bus.
#define MOY_KERNEL_PANEL(fn)                moy_axs_k##fn
#define MOY_KERNEL_PANEL_W                  (480)
#define MOY_KERNEL_PANEL_H                  (320)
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

// The kernel's I2C bus (native/moy_kernel/moy_bus.h): I2C0 (its pins are
// board.toml's `i2c0` row, MOY_HW_I2C0_SDA/_SCL), the AXS15231 touch.
#define MOY_BUS_I2C_PORT                    (0)
#define MOY_BUS_I2C_HZ                      (400000)

// Input's BLE HID keyboard (native/moy_input/moy_ble_task.c): the kernel's
// central over NimBLE, its bonds in NVS. There is no `bluetooth` module.
#define MOY_INPUT_BLE                       (1)
#define MICROPY_PY_BLUETOOTH                (0)

// Input's touch (native/moy_input/moy_input_task.c): the AXS15231B bridge at
// 0x3B, portrait-native, mapped onto the landscape console (moy_axs rot 0:
// swap, then flip x), extrapolated through its lift window with a 90 ms hold.
#define MOY_INPUT_TOUCH_KIND                (3)     // MOY_TOUCH_AXS
#define MOY_INPUT_TOUCH_ADDR                (0x3B)
#define MOY_INPUT_TOUCH_SWAP                (1)
#define MOY_INPUT_TOUCH_FLIP_X              (1)
#define MOY_INPUT_TOUCH_FLIP_Y              (0)
#define MOY_INPUT_TOUCH_EXTRAPOLATE         (1)
#define MOY_INPUT_TOUCH_HOLD_MS             (90)

// The glass's layer pool (native/moy_glass/moy_buf.h): the most bytes of
// released layer buffers it keeps for the next run, inside the kernel's 1 MiB
// PSRAM share (native/moy_play/moy_play.h). One 320x240 layer: a
// scroll cart's 384,000-byte world is freed at exit and allocated again.
#define MOY_GLASS_POOL_BYTES                (160 * 1024)

// The PSRAM page window (native/moy_pages/moy_pages.h): the addresses a big
// block of scattered 64 KB pages is mapped at, as many as the PSRAM has, from
// the one 32 MB table the image's flash mappings and the PSRAM heap share.
#define MOY_PAGES_WINDOW_KIB                (8 * 1024)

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

// The VM abort: the scheduler stops a background Python callback that never
// returns while the shell goes on (native/moy_kernel/modmoy_guard.c).
#define MICROPY_ENABLE_VM_ABORT             (1)
