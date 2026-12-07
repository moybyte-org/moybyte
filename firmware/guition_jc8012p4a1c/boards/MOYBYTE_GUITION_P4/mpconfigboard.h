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

#define MICROPY_HW_ENABLE_SDCARD            (1)

// The TF card's power (native/moy_sd/moy_sd.h; its SDMMC slot 0 pins are
// board.toml's `sdmmc0` row): LDO channel 4, which PMU_EXT_LDO_P1_0P2A owns.
#define MOY_SD_MMC_LDO_REG                  (0x501151D8u)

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
#define MICROPY_OPT_MAP_LOOKUP_CACHE_SIZE   (512)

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
// guition_p4_display.ROTATION (270, counter-clockwise). Its input is the GSL3680
// touch below, its firmware uploaded by the floor's bring-up; where it does not
// come up, serial drives the floor and with no input for 30 s it starts SAFE.
#define MOY_KERNEL_PANEL(fn)                moy_dsi_k##fn
#define MOY_KERNEL_PANEL_W                  (1280)
#define MOY_KERNEL_PANEL_H                  (800)
#define MOY_KERNEL_PANEL_ROT                (270)
#define MOY_KERNEL_PANEL_SWAP               (0)
// The boot animation (native/moy_kernel/moy_boot.h): moy_dsi's kblit, klend,
// kback, kfbn and kshow, played in the DSI's own scan buffers, each landscape
// band turned into them by the PPA, a frame a refresh it draws inside one;
// its dropped frames counted against this many a second.
#define MOY_KERNEL_BOOT_PLAY                (1)
#define MOY_BOOT_PLAY_SCAN                  (1)
#define MOY_BOOT_PLAY_FPS                   (30)
#define MOY_KERNEL_IDLE_SAFE_MS             (30000)

// The kernel's I2C bus (native/moy_kernel/moy_bus.h): I2C0 (its pins are
// board.toml's `i2c0` row, MOY_HW_I2C0_SDA/_SCL), the GSL3680 touch
// and the ES8311/ES7210 codecs.
#define MOY_BUS_I2C_PORT                    (0)
#define MOY_BUS_I2C_HZ                      (400000)

// The speaker (native/moy_audio/moy_aud_out.c, #82): the ES8311 codec on the
// bus above, clocked from MCLK, and its power amplifier's enable, on the pins
// of board.toml's `speaker` row (MOY_HW_SPEAKER_*).
#define MOY_AUDIO_CODEC_ES8311              (1)
// 44.1 kHz stereo out (docs/os_2026-11/hardware.md section 3): the mix,
// 22,050 Hz mono as on every board, upsampled 2x by the feeder, the streams
// added after it. The ES8311 is a mono DAC that reads one slot, so the two
// channels reach it as their mean.
#define MOY_AUDIO_RATE                      (44100)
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

// Input's touch (native/moy_input/moy_input_task.c): the GSL3680 at 0x40, RST
// and INT on board.toml's `i2c0` row (INT held low across a reset to pick the
// address), RAM-loaded with
// this glass's firmware (gsl_fw_jc8012.c, deflated pages). It reports
// LANDSCAPE, aligned with the desk at ROTATION 270 (no swap, no flips), in
// its sensor's space: 26 x 14 electrodes of 64 counts, 1664 x 896 (the
// panel configuration's, gsl_config_data_id in Guition's demo), whose edge
// bands (moy_touch.h's THE EDGES) are stretched back out first; then the
// space the owner's held targets measured (2026-12-05, eighteen of them)
// maps onto the 1280x800 glass. At ROTATION 90 both flips go true.
#define MOY_INPUT_TOUCH_KIND                (2)     // MOY_TOUCH_GSL3680
#define MOY_INPUT_TOUCH_ADDR                (0x40)
#define MOY_INPUT_TOUCH_FW                  moy_gsl_fw
#define MOY_INPUT_TOUCH_FW_LEN              moy_gsl_fw_LEN
#define MOY_INPUT_TOUCH_FW_PAGES            moy_gsl_fw_PAGES
#define MOY_INPUT_TOUCH_SWAP                (0)
#define MOY_INPUT_TOUCH_FLIP_X              (0)
#define MOY_INPUT_TOUCH_FLIP_Y              (0)
#define MOY_INPUT_TOUCH_RAW_X0              (3)
#define MOY_INPUT_TOUCH_RAW_Y0              (-12)
#define MOY_INPUT_TOUCH_RAW_W               (1651)
#define MOY_INPUT_TOUCH_RAW_H               (933)
#define MOY_INPUT_TOUCH_EDGE_W              (1664)
#define MOY_INPUT_TOUCH_EDGE_H              (896)
// Each edge's bands, x's low and high end then y's: {bounds}, {gains in
// 1/128}, unused bands 0. Two measurements anchor each edge (2026-12-05): a
// finger slid along the bezel lands on the glass's last pixel (raw top ~17,
// right ~1642, bottom ~883, left ~20), and a press 40 px in lands where it was
// aimed. The bottom is the sensor's weak edge: its last 40 px are ~8 counts.
#define MOY_INPUT_TOUCH_EDGES               {{{45}, {218}}, \
                                             {{45}, {191}}, \
                                             {{36, 45}, {320, 142}}, \
                                             {{20, 45}, {735, 150}}}

// The glass's layer pool (native/moy_glass/moy_buf.h): the most bytes of
// released layer buffers it keeps for the next run. A window's buffer is
// never pooled (the desk re-mints at every size); a cart's worlds are.
#define MOY_GLASS_POOL_BYTES                (2 * 1024 * 1024)

// One growth of the Python heap adds at most this much
// (tools/patch_gc_grow_step.py); a bigger request still gets its own size.
// The stock step is the whole heap, bounded only by PSRAM's largest block, so
// a request of a few KB added an area of up to 2 MB, and a desk of maximised
// 1280x800 windows fills this board's PSRAM. On its soak (#96) this cap left
// the heap holding the least of the caps that cost no area and no pause over
// stock; 512 KB held little less for more areas.
#define MOYBYTE_GC_GROW_MAX                 (1024 * 1024)

// The PSRAM page window (native/moy_pages/moy_pages.h): the addresses a big
// block of scattered 64 KB pages is mapped at, all 32 MB the PSRAM MMU has
// left beside the heap's (MOY_PAGES_MAX). Half of it was filled by eight
// maximised windows of this panel, and every block it refused came out of the
// contiguous heap instead (#96).
#define MOY_PAGES_WINDOW_KIB                (32 * 1024)

// THE SHARES' ROWS (native/moy_play/moy_play.h): this image's line, named by
// its board.toml OTA id (tests/test_board_toml.py holds the two together).
#define MOY_SHARES_BOARD                    "guition_p4"

// The VM abort: the scheduler stops a background Python callback that never
// returns while the shell goes on (native/moy_kernel/modmoy_guard.c).
#define MICROPY_ENABLE_VM_ABORT             (1)

// The VM's task stack, made at boot and kept: 20 KB where the port's is 16, as
// on the S3 consoles. The control center's popover over the bar's battery
// glyph left 3,452 bytes of 16 KB free on the Waveshare P4 and 2,576 on the
// Guition P4 (2026-12-06), under tests/glass/test_memory.py's 4 KB margin; the
// UI tree's walk stops 2 KB over MicroPython's stack limit
// (native/moy_uitree/modmoy_uitree.c, UIT_STACK_RESERVE).
#define MICROPY_TASK_STACK_SIZE             (20 * 1024)
