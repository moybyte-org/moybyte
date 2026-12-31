// Moybyte Guition P4 (Guition JC8012P4A1C, mainline MicroPython). The
// Waveshare 7B's board header with this board's facts; performance levers
// live in sdkconfig.board beside this file.

#ifndef MICROPY_HW_BOARD_NAME
#define MICROPY_HW_BOARD_NAME "Moybyte Guition P4"
#endif

#ifndef MICROPY_HW_MCU_NAME
#define MICROPY_HW_MCU_NAME "ESP32P4"
#endif

// The radio link is the kernel's (native/moy_net/moy_link.c, moy_net.Link):
// it holds esp_now's one receive callback, so the port's espnow module is out
// of the image and Python cannot take the callback from it. The esp_now_*
// symbols it calls come from native/p4/moy_c6 -- thin wrappers over
// ESP-Hosted's custom RPC to the C6, where the real radio is. Against a slave
// with no shim (this board's factory C6 today), esp_now_init() times out and
// the link reports it down.
#define MICROPY_PY_ESPNOW                (0)
#define MOY_NET_LINK                     (1)
// The WiFi driver is the kernel's too (native/moy_net/moy_wifi.c): the station
// starts and stops as the radio's lease asks, and Python never constructs the
// port's network.WLAN on this board.
#define MOY_NET_WIFI                     (1)
// The mDNS responder (native/moy_net/moy_wifi.c): `<name>.local` while the
// SSH server serves.
#define MOY_NET_MDNS                     (1)
// The live socket between the page this console serves and it (native/moy_net/moy_live.h).
#define MOY_NET_LIVE                     (1)
// Its page over https on demand (native/moy_net/moy_net.h, HTTPS ON DEMAND).
#define MOY_NET_HTTPS                    (1)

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

#ifndef USB_SERIAL_JTAG_PACKET_SZ_BYTES
#define USB_SERIAL_JTAG_PACKET_SZ_BYTES (64)
#endif

// The REPL is the P4's OWN USB-Serial/JTAG on this board (no CH343 -- the
// USB-C goes straight to the SoC, enumerating 303a:1001). USBDEV is off: the
// high-speed OTG port is the `usb` device API's host (native/moy_usb), not
// MicroPython's TinyUSB device. The UART REPL is off: with it on, the port
// writes every console byte to UART0 as well, at 115200 and blocking until the
// FIFO takes it, so the whole console ran at the UART's 11 KB/s where the
// USB-Serial/JTAG alone carries over ten times that. UART0 goes only to the
// USB-TTL connector's CH340C, which no tool here uses.
#define MICROPY_HW_ENABLE_USBDEV        (0)
#define MICROPY_HW_ENABLE_UART_REPL     (0)

#define MICROPY_PY_MACHINE_I2S          (1)

// I2C0 is the touch bus (GSL3680 @ 0x40, shared with the ES8311/ES7210 codecs),
// the kernel's bus (MOY_BUS_I2C_* below): nothing opens a machine.I2C on port 0.
#define MICROPY_HW_I2C0_SCL                 (8)
#define MICROPY_HW_I2C0_SDA                 (7)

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
// applies. A/B'd on this board's own glass, 2026-09-21, Brick Siege, diag on,
// three runs a side, stock against both halves together:
//
//     stock                     fps 56     worst 48-55   probe: 100 names 0.73 us
//     re-aimed index, 512       fps 56.5   worst 53-56          100 names 0.34 us
//
// The median is inside this board's noise, as on the Waveshare; the tail and
// tools/map_cache_probe.py move -- the stock image overflows the reachable
// slots at 100 distinct names already, which is the 32-slot REPR_C arithmetic
// showing on glass. Tables in #77.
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

// The console's stdin ring, grown into PSRAM by native/moy_serial on the first
// `recv`: twice the [serial] window, so the window the host sends on an ack
// lands while the store writes the last one instead of stalling the USB
// endpoint at the port's 260 bytes. The module's header says which boards may.
#define MOY_SERIAL_RING_BYTES               (32768)

// The kernel's recovery floor (native/moy_kernel): moy_dsi's entry points, and
// the landscape 1280x800 floor turned onto the 800x1280 portrait framebuffer by
// MOY_KERNEL_PANEL_ROT (counter-clockwise). Its input is the GSL3680
// touch below, its firmware uploaded by the floor's bring-up; where it does not
// come up, serial drives the floor and with no input for 30 s it starts SAFE.
#define MOY_KERNEL_PANEL(fn)                moy_dsi_k##fn
#define MOY_KERNEL_PANEL_W                  (1280)
#define MOY_KERNEL_PANEL_H                  (800)
#define MOY_KERNEL_PANEL_ROT                (270)
// Upright (moy_kernel_screen_rot) it is the glass's own scan.
#define MOY_KERNEL_PANEL_ROT_TURNED         (0)
#define MOY_KERNEL_PANEL_SWAP               (0)
// The boot animation (native/moy_kernel/moy_boot.h): moy_dsi's kblit, klend,
// kback, kfbn and kshow, played in the DSI's own scan buffers, each landscape
// band turned into them by the PPA, a frame a refresh it draws inside one;
// its dropped frames counted against this many a second.
#define MOY_KERNEL_BOOT_PLAY                (1)
#define MOY_BOOT_PLAY_SCAN                  (1)
#define MOY_BOOT_PLAY_FPS                   (30)
#define MOY_KERNEL_IDLE_SAFE_MS             (30000)

// Stereo out at the profile's 44.1 kHz (board.toml [profile.speaker], the
// codec and the rate; docs/os_2026-11/hardware.md section 3): the mix,
// 22,050 Hz mono as on every board, upsampled 2x by the feeder, the streams
// added after it. The ES8311 is a mono DAC that reads one slot, so the two
// channels reach it as their mean.
#define MOY_AUDIO_STEREO                    (1)
#define MOY_AUDIO_DAC_MONO                  (1)
// The feeder on core 0, off the VM's: its stereo stage on core 1 cost a heavy
// cart frames whether anything sounded or not (A/B'd 2026-11-05).
#define MOY_AUDIO_CORE                      (0)

// Input's BLE HID keyboard (native/moy_input/moy_ble_task.c): the kernel's
// central over NimBLE, its bonds in NVS. There is no `bluetooth` module.
#define MOY_INPUT_BLE                       (1)
#define MOY_INPUT_BLE_HOSTED                (1)     // the C6 over ESP-Hosted
#define MOY_INPUT_BLE_LINKS                 (3)     // the C6 controller's links: IDF's default CONFIG_BT_LE_MAX_CONNECTIONS, kept by c6_slave/

// Input's touch (native/moy_input/moy_input_task.c): the GSL3680, RAM-loaded
// with this glass's firmware (gsl_fw_jc8012.c, deflated pages); its address,
// pins and mapping are board.toml's [profile.touch].
#define MOY_INPUT_TOUCH_FW                  moy_gsl_fw
#define MOY_INPUT_TOUCH_FW_LEN              moy_gsl_fw_LEN
#define MOY_INPUT_TOUCH_FW_PAGES            moy_gsl_fw_PAGES

// The glass's layer pool (native/moy_glass/moy_buf.h): the most bytes of
// released layer buffers it keeps for the next run. A window's buffer is
// never pooled (the desk re-mints at every size); a cart's worlds are.
#define MOY_GLASS_POOL_BYTES                (2 * 1024 * 1024)

// One growth of the Python heap adds at most this much
// (tools/patch_gc_grow_step.py); a bigger request still gets its own size.
// The stock step is the whole heap, bounded only by PSRAM's largest block, so
// a request of a few KB added an area of up to 2 MB, and a desk of maximised
// 1280x800 windows fills this board's PSRAM. On its soak (#363) this cap left
// the heap holding the least of the caps that cost no area and no pause over
// stock; 512 KB held little less for more areas.
#define MOYBYTE_GC_GROW_MAX                 (1024 * 1024)
// A request of a PSRAM page or more that a collect cannot place grows an
// area of its own size, which no smaller request is placed in and the sweep
// frees once the request's object dies (tools/patch_gc_solo.py, #389).
#define MOYBYTE_GC_SOLO_MIN                 (64 * 1024)

// The PSRAM page window (native/moy_pages/moy_pages.h): the addresses a big
// block of scattered 64 KB pages is mapped at, all 32 MB the PSRAM MMU has
// left beside the heap's (MOY_PAGES_MAX). Half of it was filled by eight
// maximised windows of this panel, and every block it refused came out of the
// contiguous heap instead (#363).
#define MOY_PAGES_WINDOW_KIB                (32 * 1024)

// THE SHARES' ROWS (native/moy_play/moy_play.h): this image's line, named by
// its board.toml OTA id (tests/test_board_toml.py holds the two together).
#define MOY_SHARES_BOARD                    "guition_p4"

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
// above the 512 KiB a full suite filled on the Waveshare P4, where the share
// formula's size refused blocks (#456). A high water is read less the 32 KB
// stdin ring the first push over the cable makes and keeps (moy_kernel.h, THE
// CABLE'S RING).
#define MOY_KPOOL_REGION                    (1024u * 1024u)
