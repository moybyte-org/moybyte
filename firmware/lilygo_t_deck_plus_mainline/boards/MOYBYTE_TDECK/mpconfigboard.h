// Moybyte T-Deck (mainline MicroPython). Board facts, plus the MicroPython-level
// knobs sdkconfig cannot carry, each with its verdict beside it; everything
// tuned at the IDF level lives in sdkconfig.board beside this file.

#ifndef MICROPY_HW_BOARD_NAME
#define MICROPY_HW_BOARD_NAME               "Moybyte T-Deck (mainline)"
#endif
#define MICROPY_HW_MCU_NAME                 "ESP32S3"

// USB: the S3's USB-Serial/JTAG peripheral, NOT TinyUSB CDC. This is what makes
// serial RX work under the desktop, and it is the whole reason the board has a
// dev channel at all.
//
// The obvious setting is the wrong one. The T-Deck's USB-C is the S3's native
// USB, so CDC looks right, and the port defaults there (MICROPY_HW_ENABLE_USBDEV
// = SOC_USB_OTG_SUPPORTED). But MicroPython only calls tusb_init() when the REPL
// is reached (micropython#18581, a v1.27 regression) and this console never
// returns to the REPL -- so CDC never comes up. Meanwhile
// MICROPY_HW_USB_CDC = MICROPY_HW_ENABLE_USBDEV forces
// MICROPY_HW_ESP_USB_SERIAL_JTAG to 0 on the S3 (SOC_USB_OTG_PERIPH_NUM == 1),
// which drops usb_serial_jtag_init() and its ISR from the build entirely.
//
// The result is a board with NO stdin at all: measured 2026-08-16, the image
// carried tud_cdc_rx_cb but no tusb_init and no usb_serial_jtag_isr_handler,
// stdin came from uart_stdout_init on U0RXD -- the GPS module's TX line
// (GPIO44, the README's GPS) -- and a host write() to the enumerated 303a:1001 interface was
// accepted and then went nowhere (SERIAL rx= never moved off a single stray
// byte). Output worked the whole time, because ESP-IDF's SECONDARY console is
// output-only.
//
// Turning USBDEV off inverts both gates: USB-Serial/JTAG links in, and mp_task
// installs its ISR BEFORE any Python runs, so RX does not depend on reaching a
// REPL. TX is safe -- usb_serial_jtag_tx_strn gives an absent host 200ms once,
// then latches terminal_connected = false and returns immediately.
//
// Do not "restore" this to CDC without checking `nm` for usb_serial_jtag_isr_handler
// and tusb_init: the two mechanisms are mutually exclusive on this chip, and the
// failure mode of picking wrong is silent in one direction only.
#define MICROPY_HW_ENABLE_USBDEV            (0)

// UART REPL OFF. It shares stdin_ringbuf with the USB path, and U0RXD (GPIO44)
// is the GPS module's TX (the README's GPS; the Grove connector's pin, which
// the T-Deck Plus gives to the GPS), and UART0 is where the single stray byte
// behind every `SERIAL rx=1` came from. On, whatever the GPS sends reads as
// typed input: UART0 is the GPS's, not a REPL's.
#define MICROPY_HW_ENABLE_UART_REPL         (0)

// I2C0 is the T-Deck's peripheral bus: the ESP32-C3 keyboard (0x55) and the
// GT911 touch controller (0x5D/0x14) share it, the kernel's bus (MOY_BUS_I2C_*
// below): nothing opens a machine.I2C on port 0.
#define MICROPY_HW_I2C0_SCL                 (8)
#define MICROPY_HW_I2C0_SDA                 (18)

// The SD card shares SPI2 with the panel and is mounted through the native
// moy_sd attach (never machine.SDCard -- see .claude/rules/boards.md), so
// the port's own SD support is deliberately NOT enabled.
#define MICROPY_HW_ENABLE_SDCARD            (0)

// exFAT in FatFS (lib/oofatfs, whose ffconf.h reads this define; ESP32 ports
// leave it off). It is the filesystem's, not the driver's: the card behind
// moy_sd is a block device `vfs.mount` hands to FatFS like any other, and a
// card over 32 GB ships exFAT, which without this define is refused with
// ENODEV and leaves the console on its flash store. FAT12/16/32 cards mount as
// before. LFN is already on, which exFAT needs.
#define MICROPY_FATFS_EXFAT                 (1)
// FatFS takes the store's lock around every call on the card's volume, which
// a program's own task works too (native/moy_store/moy_vol.h, THE STORE'S LOCK);
// its long-name buffer is on the calling task's stack (tools/patch_fatfs_lfn.py).
#define MICROPY_FATFS_REENTRANT             (1)
#define MICROPY_FATFS_ENABLE_LFN            (2)
#define MICROPY_FATFS_SYNC_T                uintptr_t

// Audio is a MAX98357 mono I2S amp (BCK 7 / WS 5 / DOUT 6), fed by the
// kernel's audio task (native/moy_audio/moy_aud_out.c) on core 0, off the
// VM's: a cart's synth rendered on core 1 came out of every frame of the cart
// that made it (A/B'd 2026-12-13 on the p8 bench).
#define MOY_AUDIO_CORE                      (0)
#define MICROPY_PY_MACHINE_I2S              (1)

// The Python heap may grow on demand (split heap), but never into this much
// of PSRAM: it is what the C side grows into past the needs it declares (a Lua
// cart's VM, a service's state, the media's blocks). A compiled or native run
// reserves its need through the ledger, and a cache gives way to the heap and
// to a need, so the figure covers undeclared growth alone, the same 1MB a
// compiled run keeps beside it (native/moy_kernel/memory_budget.md, 4.2). See
// tools/patch_gc_ledger.py.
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

// MicroPython's ROM filesystem (extmod/vfs_rom.c), for the code area
// (native/moy_store/moy_code.h): a compiled cart's bytecode, strings and
// names are read in place from the mapped flash, as frozen code's are, when
// its .mpy lies there. It needs no "romfs" partition: each extent is its own.
#define MICROPY_VFS_ROM                     (1)

// The console saves a source cart's compiled code (#320, MOY_CODE_SAVE; on
// every console board, owner 2026-12-09):
// a cart run from its source is compiled by the board, saved as the compiled
// copy beside its main (moy_code.compile, code_area.save_copy) and run from
// the code area from then on. Saving needs the size and children of every
// function the compiler makes (MICROPY_PERSISTENT_CODE_SAVE), kept on code
// compiled in RAM alone (tools/patch_code_save.py), and it makes the native
// emitter's code position-independent: qstrs through the module's table.
#ifndef MOY_CODE_SAVE
#define MOY_CODE_SAVE                       (1)
#endif
#if MOY_CODE_SAVE
#define MICROPY_PERSISTENT_CODE_SAVE        (1)
// The copy's machine code runs where it lies in the code area: the loader
// offers each native function's mapped bytes to moy_code_exec (moy_code.h,
// tools/patch_native_in_place.py), which answers the I-bus alias.
#define MP_PLAT_EXEC_ROM                    moy_code_exec
#endif

// The map-lookup cache, 128 -> 512 slots (384 bytes of .bss). One shared
// uint8_t table hints where a key was last found in ANY map, and this console
// runs a shell, a WM and a cart through it at once. Under REPR_C the stock
// index reaches only 32 of the 128 slots for a qstr key -- the shared build
// half re-aims it (moybyte_patch_map_cache_for_repr_c) -- and the two halves
// were A/B'd apart on this board's glass, 2026-09-21, Brick Siege, diag on,
// three runs a side:
//
//     stock                     fps 51.5   worst 49-52   mp_map_lookup 20.1%
//     re-aimed index, 128       fps 52     worst 47-52                 20.3%
//     re-aimed index, 512       fps 55     worst 52-54                 17.5%
//     re-aimed index, 1024      fps 54.5   worst 48-54                 18.2%
//
// Neither half alone moves the frame; together they do, and 1024 buys
// nothing over 512, so 512 is the knee. The method and the other boards'
// tables are in #77.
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

// The kernel's recovery floor (native/moy_kernel): moy_lcd's entry points, the
// landscape 320x240 framebuffer it already scans in wire order. Its input is the
// keyboard, the trackball and the GT911 touch below (MOY_INPUT_*).
#define MOY_KERNEL_PANEL(fn)                moy_lcd_k##fn
#define MOY_KERNEL_PANEL_W                  (320)
#define MOY_KERNEL_PANEL_H                  (240)
#define MOY_KERNEL_PANEL_ROT                (0)
#define MOY_KERNEL_PANEL_SWAP               (1)
// The boot animation (native/moy_kernel/moy_boot.h): moy_lcd's kblit, klend,
// kback, kband and kland, at up to this many frames a second.
#define MOY_KERNEL_BOOT_PLAY                (1)
#define MOY_BOOT_PLAY_FPS                   (60)

// The VM stop (docs/history/kernel_cartpath_2026-10.md section 5): this board's lever.
// The kernel stops the VM for a VM-free game whose fit check fails with the VM
// up (the `need` policy: a Doom-sized compiled cart), runs it with no VM over
// the panel's own framebuffers (moy_lcd's kernel entry points above), and
// starts the VM again after it (native/moy_play/moy_play_stop.c). A board
// without it keeps the VM for every run.
#define MOY_VM_STOP                         (1)

// Input's BLE HID keyboard (native/moy_input/moy_ble_task.c): the kernel's
// central over NimBLE, its bonds in NVS. There is no `bluetooth` module.
#define MOY_INPUT_BLE                       (1)
#define MICROPY_PY_BLUETOOTH                (0)

// Input's drivers (native/moy_input/moy_input_task.c): the C3 keyboard, the
// trackball's four pulse pins and its click (board.toml's `trackball` row),
// and the GT911 (board.toml's [profile.touch]), all passed on the input task
// (#69).
#define MOY_INPUT_KBD_TDECK                 (1)
#define MOY_INPUT_TASK                      (1)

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
// refills a cache line faster than the quad flash (the A/B is on #77).
#define MOY_HOT_PSRAM                       (1)

// THE SHARES' ROWS (native/moy_play/moy_play.h): this image's line, named by
// its board.toml OTA id (tests/test_board_toml.py holds the two together).
#define MOY_SHARES_BOARD                    "tdeck"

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

// THE REGION (native/moy_kernel/moy_kmem.h), the kernel's blocks that last:
// its high water over a full suite plus a fifth, in
// whole 16 KiB (the readings: #456).
// The high water is taken less the 32 KB stdin ring the first push over the
// cable makes and keeps (moy_kernel.h, THE CABLE'S RING).
#define MOY_KPOOL_REGION                    (480u * 1024u)

// THE NET'S POOL (native/moy_kernel/moy_netpool.h), PSRAM for the blocks the
// radio, lwIP and the connections' tasks keep.
#define MOY_NETPOOL_BYTES                   (48u * 1024u)
