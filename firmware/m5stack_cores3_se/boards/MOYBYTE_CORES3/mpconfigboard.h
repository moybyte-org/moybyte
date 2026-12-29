// Moybyte M5Stack CoreS3 SE (mainline MicroPython). Board facts, plus the
// MicroPython-level knobs sdkconfig cannot carry. The pins and the values a
// driver reads beside them are board.toml's [hardware] rows and [profile]
// tables, the board profile read at boot (native/moy_kernel/moy_board.h);
// everything tuned at the IDF level lives in sdkconfig.board beside this file. Where a knob is the T-Deck's for the T-Deck's
// reason (the other 320x240 S3 handheld), its verdict is in that board's
// mpconfigboard.h and is not repeated here.

#ifndef MICROPY_HW_BOARD_NAME
#define MICROPY_HW_BOARD_NAME               "Moybyte CoreS3 SE"
#endif
#define MICROPY_HW_MCU_NAME                 "ESP32S3"

// USB: the S3's USB-Serial/JTAG, not TinyUSB CDC, for the T-Deck's reason --
// with USBDEV on, the port drops the USB-Serial/JTAG ISR and the dev channel
// has no stdin.
#define MICROPY_HW_ENABLE_USBDEV            (0)
// UART0 (G43/G44) is the M-Bus's and the Grove port C's, not a REPL's.
#define MICROPY_HW_ENABLE_UART_REPL         (0)

// The card shares SPI2 with the panel and mounts through moy_sd's attach, never
// machine.SDCard (.claude/rules/boards.md).
#define MICROPY_HW_ENABLE_SDCARD            (0)
#define MICROPY_FATFS_EXFAT                 (1)
#define MICROPY_FATFS_REENTRANT             (1)
#define MICROPY_FATFS_ENABLE_LFN            (2)
#define MICROPY_FATFS_SYNC_T                uintptr_t

#define MICROPY_PY_MACHINE_I2S              (1)
// The Python heap's PSRAM reserve and growth step: the T-Deck's, over the same
// 8 MB (quad here, octal there).
#define MOYBYTE_GC_SPLIT_KEEP               (1024 * 1024)
// While a compiled or native cart's run reserves its need, the reserve is
// this plus what the run has still to take: the run takes its share as it
// loads, and the console's own Python (the pause card, a notice) still grows
// beside it. What a run makes after its load (the music's blocks) fits in
// what stays. The PSRAM ledger holds the heap to the one or the other
// (native/moy_kernel/moy_mem.h, THE HEAP and THE RUNS).
#define MOYBYTE_GC_SPLIT_LENT               (1024 * 1024)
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

#define MICROPY_PY_DEFLATE_COMPRESS         (1)
#define MICROPY_OPT_MAP_LOOKUP_CACHE_SIZE   (512)
#define MOY_WASM_STACK_BYTES                (16 * 1024)
#define MOY_WASM_STACK_PSRAM                (1)
#define MOY_SERIAL_RING_BYTES               (32768)
// The audio feeder (native/moy_audio/moy_aud_out.c) on core 0, off the VM's:
// a cart's synth rendered on core 1 came out of every frame of the cart that
// made it (A/B'd 2026-12-13 on the p8 bench).
#define MOY_AUDIO_CORE                      (0)

// The panel (native/moy_lcd): an ILI9342C on SPI2, landscape-native, its D/C
// on the bus's MISO pad (the spi2 row names no tft_dc), its write clock the
// profile's (board.toml [profile.panel]); the rails, its reset and its light
// are this board's own C (native/moy_cores3: the AXP2101 and the AW9523).
#define MOY_LCD_PANEL_ILI9342               (1)
#define MOY_LCD_BOARD_HOOKS                 (1)

// The kernel's recovery floor (native/moy_kernel): moy_lcd's entry points over
// the landscape 320x240 framebuffer in wire order.
#define MOY_KERNEL_PANEL(fn)                moy_lcd_k##fn
#define MOY_KERNEL_PANEL_W                  (320)
#define MOY_KERNEL_PANEL_H                  (240)
#define MOY_KERNEL_PANEL_ROT                (0)
#define MOY_KERNEL_PANEL_SWAP               (1)
// The boot animation (native/moy_kernel/moy_boot.h): moy_lcd's kblit, klend,
// kback and kband, at up to this many frames a second. The card shares the
// panel's bus and D/C pad: its transfers and the bands take turns on the bus
// (modmoy_lcd.c, THE BUS'S TURN), not the store's lock, which the VM's
// catalogue scan holds across the whole scan.
#define MOY_KERNEL_BOOT_PLAY                (1)
#define MOY_BOOT_PLAY_FPS                   (60)
#define MOY_VM_STOP                         (1)

#define MOY_INPUT_BLE                       (1)
#define MICROPY_PY_BLUETOOTH                (0)
// Input's drivers (native/moy_input/moy_input_task.c), passed on the input
// task once a frame: the Faces Gamepad3 or Keyboard3, gated by its IRQ (the
// i2c0 row's pad_int), and the FT6336U (board.toml's [profile.touch]).
#define MOY_INPUT_TASK                      (1)
#define MOY_INPUT_PAD3                      (1)

#define MOY_GLASS_POOL_BYTES                (160 * 1024)

// The PSRAM page window (native/moy_pages/moy_pages.h): the addresses a big
// block of scattered 64 KB pages is mapped at, as many as the PSRAM has, from
// the one 32 MB table the image's flash mappings and the PSRAM heap share.
#define MOY_PAGES_WINDOW_KIB                (8 * 1024)
#define MOY_SHARES_BOARD                    "cores3"

// The Gamepad3 has A, B, a d-pad, Select and Start: Select is the shift for
// the tabs, a card's verbs and the more menu (native/moy_input/moy_pad3.c),
// and the hints say so.
#define MOY_UI_PAD_TABS                     "Select dpad_lr"
#define MOY_UI_PAD_MORE                     "Select B"
#define MOY_UI_PAD_OPTIONS                  "Select A"
// The Faces Keyboard3 has the T-Deck's keys, but ALT is its console key, and
// its arrows are FN's.
#define MOY_UI_KBD_START                    "Alt"
#define MOY_UI_KBD_LR                       ""
#define MOY_UI_KBD_TEXT_LR                  "FN left right"
#define MOY_UI_KBD_TEXT_MOVE                "FN up down"
// ...and a kids' device draws that chord's twin: the menu button on the
// focused row or card (moy_ui_twin).
#define MOY_UI_MENU_TWIN                    (1)
#define MOY_GLASS_BANDED                    (1)
#define MICROPY_PY_ESPNOW                   (0)
#define MOY_NET_LINK                        (1)
#define MOY_NET_WIFI                        (1)
#define MOY_NET_MDNS                        (1)
// The live socket between the page this console serves and it (native/moy_net/moy_live.h).
#define MOY_NET_LIVE                        (1)
// Its page over https on demand (native/moy_net/moy_net.h, HTTPS ON DEMAND).
#define MOY_NET_HTTPS                       (1)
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
#define MOY_KPOOL_REGION                    (368u * 1024u)

// THE NET'S POOL (native/moy_kernel/moy_netpool.h), PSRAM for the blocks the
// radio, lwIP and the connections' tasks keep.
#define MOY_NETPOOL_BYTES                   (48u * 1024u)
