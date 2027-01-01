// Both of these can be set by mpconfigboard.cmake if a BOARD_VARIANT is
// specified.

#ifndef MICROPY_HW_BOARD_NAME
#define MICROPY_HW_BOARD_NAME "Generic ESP32P4 module"
#endif

#ifndef MICROPY_HW_MCU_NAME
#define MICROPY_HW_MCU_NAME "ESP32P4"
#endif

// The radio link is the kernel's (native/moy_net/moy_link.c, moy_net.Link):
// it holds esp_now's one receive callback, so the port's espnow module is out
// of the image and Python cannot take the callback from it. The esp_now_*
// symbols it calls come from native/p4/moy_c6 -- thin wrappers over
// ESP-Hosted's custom RPC to the C6, where the real radio is. Against a slave
// with no shim, esp_now_init() times out and the link reports it down.
#define MICROPY_PY_ESPNOW                (0)
#define MOY_NET_LINK                     (1)
// The WiFi driver is the kernel's too (native/moy_net/moy_wifi.c): the station
// starts and stops as the radio's lease asks, and Python never constructs the
// port's network.WLAN on this board.
#define MOY_NET_WIFI                     (1)
// The mDNS name (`<name>.local`, Settings' Name) the console answers to while
// its SSH server serves (runtime/system/ssh_service.py).
#define MOY_NET_MDNS                     (1)
// The live socket between the page this console serves and it (native/moy_net/moy_live.h).
#define MOY_NET_LIVE                     (1)
// Its page over https on demand (native/moy_net/moy_net.h, HTTPS ON DEMAND).
#define MOY_NET_HTTPS                    (1)

#define MICROPY_HW_ENABLE_SDCARD            (1)

// The TF card's power is LDO channel 4, which native/p4/moy_dsi acquires at
// boot (MOY_DSI_IO_LDO_MV in mpconfigboard.cmake), so moy_sd pokes no LDO
// register here (native/moy_sd/moy_sd.h). Its SDMMC slot 0 pins are board.toml's
// `sdmmc0` row: CLK, CMD and D0 only, a 1-bit bus.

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

#ifndef USB_SERIAL_JTAG_PACKET_SZ_BYTES
#define USB_SERIAL_JTAG_PACKET_SZ_BYTES (64)
#endif

// Enable UART REPL for modules that have an external USB-UART and don't use native USB.
#define MICROPY_HW_ENABLE_UART_REPL     (1)

// The high-speed OTG port is the `usb` device API's host (native/moy_usb):
// MicroPython's TinyUSB device, which mainline brings up there by default,
// stays out of the image. The REPL is the CH340K's UART either way.
#define MICROPY_HW_ENABLE_USBDEV        (0)

#define MICROPY_PY_MACHINE_I2S          (1)

// Disable Wi-Fi and Bluetooth by default, these are re-enabled in the WIFI variants
#ifndef MICROPY_PY_NETWORK_WLAN
#define MICROPY_PY_NETWORK_WLAN         (0)
#endif
#ifndef MICROPY_PY_BLUETOOTH
#define MICROPY_PY_BLUETOOTH            (0)
#endif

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
// applies. A/B'd on the Waveshare 7B's glass (this board's twin, not re-measured here), 2026-09-21, Brick Siege, diag on,
// three runs a side:
//
//     stock                     fps 55.5   worst 54-56   mp_map_lookup 10-13%
//     re-aimed index, 128       fps 55     worst 49-55                 12.8%
//     re-aimed index, 512       fps 56.5   worst 55-56                 11.7%
//
// The median's step is inside this board's noise: Brick Siege leaves this
// chip 38% idle, so a cheaper lookup mostly buys more idle. What carries it
// is that the sampled share and the on-board lookup probe move exactly as on
// the S3 boards, for 384 bytes on a 32MB board. Tables in #77.
//
// 1024 on a P4: the shell's names outgrew 512 where one game's do not. A page
// scrolled on the Elecrow's glass, 2026-12-31: 16.38 ms a frame at 512, 16.24
// at 1024.
#define MICROPY_OPT_MAP_LOOKUP_CACHE_SIZE   (1024)

// The last names' hashes a map lookup read, three bytes each in internal SRAM
// (tools/patch_qstr_hash_near.py).
#define MOY_QSTR_HASHES                     (1024)

// The WebAssembly engine's run thread (native/moy_wasm): its stack size and
// whether it lives in PSRAM -- the S3 boards' setting, where an internal stack
// costs a run its whole size in internal SRAM for no speed (their
// mpconfigboard.h carries the numbers). This board has the internal SRAM to
// spare; it keeps the same setting so a cart meets one stack on every board.
#define MOY_WASM_STACK_BYTES                (16 * 1024)
#define MOY_WASM_STACK_PSRAM                (1)

// A compiled cart's timed lanes (native/moy_wasm/moy_wasm_session.h): the
// P4-only set of docs/os_2026-11.md section 5.
#define MOY_WASM_TIMED_LANES                (1)

// The engine's runtime pool, its fixed part (moy_wasm_footprint.h). A RISC-V
// load holds more than the S3's for the same cart -- its text relocations --
// and the peak follows the data segments and relocations, not the text:
// Doom's P4 module peaked at 460,392 B at 838 KB and 461,984 B at 790 KB,
// where 256 KB plus a quarter of the module sizes 471 KB and 459 KB (the
// second a load that fails). 320 KB holds it with 63 KB to spare and keeps
// holding it as the text shrinks.
#define MOY_WASM_POOL_BYTES                 (320 * 1024)

// The kernel's recovery floor (native/moy_kernel): moy_dsi's entry points, the
// 1024x600 DPI framebuffer. Its input is the GT911 touch below (board.toml's [profile.touch]).
#define MOY_KERNEL_PANEL(fn)                moy_dsi_k##fn
#define MOY_KERNEL_PANEL_W                  (1024)
#define MOY_KERNEL_PANEL_H                  (600)
#define MOY_KERNEL_PANEL_ROT                (0)
// Upright (moy_kernel_screen_rot) the 600x1024 screen is turned onto it.
#define MOY_KERNEL_PANEL_ROT_TURNED         (90)
#define MOY_KERNEL_PANEL_SWAP               (0)
// The boot animation (native/moy_kernel/moy_boot.h): moy_dsi's kblit, klend,
// kback, kfbn and kshow, played in the DSI's own scan buffers a frame a
// refresh, its dropped frames counted against this many a second.
#define MOY_KERNEL_BOOT_PLAY                (1)
#define MOY_BOOT_PLAY_SCAN                  (1)
#define MOY_BOOT_PLAY_FPS                   (60)

// Stereo out at the profile's 44.1 kHz as on the other P4s (board.toml
// [profile.speaker], its I2S1 and its active-low enable;
// docs/os_2026-11/hardware.md section 3): the mix, 22,050 Hz mono, upsampled
// 2x by the feeder, the streams added after it. Two speakers (the J4 and J6 connectors), one amplifier each, so no
// MOY_AUDIO_DAC_MONO: a codec reading one slot is what that is for.
#define MOY_AUDIO_STEREO                    (1)
// The microphone (native/moy_audio/moy_mic.c): a PDM part on GPIO24 (clock) and
// GPIO26 (data), the vendor firmware's wiring (the schematic's ES7210 and its
// I2C bus never answered on this unit), read as 16-bit mono PCM at the vendor's
// 16 kHz by I2S0's PDM receiver with its high-pass filter.
#define MOY_MIC_PDM                         (1)
#define MOY_MIC_RATE                        (16000)
// The feeder on core 0, off the VM's (the P4 boards' setting).
#define MOY_AUDIO_CORE                      (0)

// Input's BLE HID keyboard (native/moy_input/moy_ble_task.c): the kernel's
// central over NimBLE, its bonds in NVS. There is no `bluetooth` module.
#define MOY_INPUT_BLE                       (1)
#define MOY_INPUT_BLE_HOSTED                (1)     // the C6 over ESP-Hosted
#define MOY_INPUT_BLE_LINKS                 (3)     // the C6 controller's links: IDF's default CONFIG_BT_LE_MAX_CONNECTIONS, kept by c6_slave/

// The glass's layer pool (native/moy_glass/moy_buf.h): the most bytes of
// released layer buffers it keeps for the next run. A window's buffer is
// never pooled (the desk re-mints at every size); a cart's worlds are.
#define MOY_GLASS_POOL_BYTES                (2 * 1024 * 1024)

// One growth of the Python heap adds at most this much
// (tools/patch_gc_grow_step.py); a bigger request still gets its own size.
// The stock step is the whole heap, bounded only by PSRAM's largest block, so
// at a 4 MB heap a small request added a 3 MB area. Each area lengthens every
// collection (a candidate pointer is checked against the areas in turn): on
// the soak of the Waveshare, whose desk is this one's 1024x600 (#363), a 1 MB
// or 512 KB cap ended at more areas and longer pauses for no fewer refusals,
// where this one grows the heap in the stock areas up to 4 MB and caps only
// the doubling past it.
#define MOYBYTE_GC_GROW_MAX                 (2048 * 1024)
// A request of a PSRAM page or more that a collect cannot place grows an
// area of its own size, which no smaller request is placed in and the sweep
// frees once the request's object dies (tools/patch_gc_solo.py, #389).
#define MOYBYTE_GC_SOLO_MIN                 (64 * 1024)

// The PSRAM page window (native/moy_pages/moy_pages.h): the addresses a big
// block of scattered 64 KB pages is mapped at, half of the 32 MB the PSRAM
// MMU has left beside the heap's.
#define MOY_PAGES_WINDOW_KIB                (16 * 1024)

// THE SHARES' ROWS (native/moy_play/moy_play.h): this image's line, named by
// its board.toml OTA id (tests/test_board_toml.py holds the two together).
#define MOY_SHARES_BOARD                    "elecrow_p4"

// The VM abort: the scheduler stops a background Python callback that never
// returns while the shell goes on (native/moy_kernel/modmoy_guard.c).
#define MICROPY_ENABLE_VM_ABORT             (1)

// The VM's task stack, made at boot and kept: 24 KB where the port's is 16, as
// on the S3 consoles. Scrolling a page of an app that carries its rows, Python,
// Lua and the page's walk one over another, left 3,940 bytes of 20 KB free on
// the Guition P4 (2026-12-30), under tests/glass/test_memory.py's 4 KB margin;
// the UI tree's walk stops 2 KB over MicroPython's stack limit
// (native/moy_uitree/modmoy_uitree.c, UIT_STACK_RESERVE).
#define MICROPY_TASK_STACK_SIZE             (24 * 1024)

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
#define MOY_KPOOL_REGION                    (560u * 1024u)
