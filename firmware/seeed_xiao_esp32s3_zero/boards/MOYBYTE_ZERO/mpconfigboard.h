// Moybyte Zero (Seeed XIAO ESP32-S3, mainline MicroPython). Board facts only --
// everything tunable lives in sdkconfig.board beside this file.

#ifndef MICROPY_HW_BOARD_NAME
#define MICROPY_HW_BOARD_NAME               "Moybyte Zero (XIAO ESP32-S3)"
#endif
#define MICROPY_HW_MCU_NAME                 "ESP32S3"

// USB: the S3's USB-Serial/JTAG peripheral, the same arrangement the three
// console boards use. This board ran TinyUSB CDC from 2026-08-25 and the A/B
// its old note asked for was settled on 2026-08-30, by the board.
//
// WHAT THE OLD REASONING GOT RIGHT AND WHAT IT MISSED. It argued the #201
// promotion was not NECESSARY here -- true: that fix is for a board whose
// desktop frame loop owns the CPU forever and never returns to a REPL, and
// this board's `serve()` loop is interruptible. But "not necessary" is not
// "free", and the price of staying on CDC was never measured. It is:
//
//   THERE IS NO SOFTWARE PATH INTO THE ROM LOADER. Every flash needs a human
//   holding BOOT while the board is power-cycled, on the one board in the
//   roster with no screen. Three things were tried on the hardware:
//     * `machine.bootloader()` -- upstream MicroPython implements it fully only
//       for ARDUINO_NANO_ESP32; elsewhere it enters an endless loop, which is
//       exactly what was observed (unresponsive, never re-enumerates, three
//       times in one session).
//     * `esptool --before default_reset` against a HEALTHY board -- a pySerial
//       write timeout. Espressif's own troubleshooting says the reset
//       activation works over UART, not over the OTG/USB interface.
//     * the 1200-baud touch (the Arduino/TinyUSB convention) -- not implemented
//       by MicroPython's CDC; the board ignored it.
//   And an esptool DTR dance against a running CDC WEDGES the USB device, so
//   the failed attempt costs the power cycle it was trying to avoid.
//
// The promotion buys the thing the other three S3 boards already have: esptool
// resets them into the loader and back out with nothing to hold. Two facts move
// with it and are recorded in board.toml's [serial] -- the USB id becomes
// 303a:1001 (USB-Serial/JTAG) rather than 303a:4001 ("Espressif Device",
// TinyUSB), and opening with DTR/RTS LOW is a CHIP RESET on this peripheral, so
// a raw client opens HIGH instead of asserting DTR to wake a silent REPL.
//
// The REPL still works, which is the half the old note was protecting:
// `serve()` is interruptible either way, and mpremote reaches it over
// USB-Serial/JTAG exactly as it does over CDC. The recovery if any of this is
// wrong is unchanged -- hold BOOT while powering on -- so the downside is the
// status quo.
#define MICROPY_HW_ENABLE_USBDEV            (0)

// UART REPL OFF, same reason as the console boards: it shares stdin_ringbuf
// with the USB path, and U0RXD is a floating pin whose noise reads as typed
// input exactly while the USB path is being debugged.
#define MICROPY_HW_ENABLE_UART_REPL         (0)

// NO BLUETOOTH IN THIS IMAGE, and this line is REQUIRED rather than tidy.
// mpconfigport.h defaults MICROPY_PY_BLUETOOTH to 1 on every esp32 target, and
// esp32_common.cmake then compiles mpnimbleport.c + extmod/nimble against
// headers that only exist when the IDF `bt` component is in the build. Leaving
// `boards/sdkconfig.ble` out of mpconfigboard.cmake (see the reasoning there)
// removes the component but not the sources, so the build fails at
// `nimble/nimble_port.h: No such file or directory` -- measured here on this
// board's first build, 2026-08-29. Dropping the fragment and clearing this flag
// are two halves of one decision.
#define MICROPY_PY_BLUETOOTH                (0)

// NO port `espnow` module and NO I2S: the radio is the kernel's link
// (MOY_NET_LINK below), which no Python on this board drives, and there is
// no codec or microphone on this board, and the audio module is denied in
// board.toml. Both default to 1 on every esp32 target; the kernel's own
// calls into the port's module (native/moy_kernel) are already behind
// MICROPY_PY_ESPNOW.
#define MICROPY_PY_ESPNOW                   (0)
#define MICROPY_PY_MACHINE_I2S              (0)

// NO framebuf: nothing on this board draws (no panel, and the console it
// serves rasterizes in the browser).
#define MICROPY_PY_FRAMEBUF                 (0)

// UART0 REPL stays ON (the generic S3 board's default): D6/D7 are GPIO43/44,
// they are broken out on this board's header, and the GPIO allowlist leaves
// them out precisely BECAUSE they are the recovery console
// for an image whose USB has wedged. Turning it off would delete that path.
#define MICROPY_HW_ENABLE_UART_REPL         (1)

// I2C0's default pads: D4/D5 = GPIO5/GPIO6, which is where the XIAO's silk
// prints SDA/SCL. Nothing on this board is on I2C -- there is no panel, no
// touch controller and no keyboard -- so this only decides where a bare
// `machine.I2C(0)` lands if a kid wires a sensor to the labelled pads. (Both
// pins are also in the digital allowlist; defining a default bus
// claims nothing until something constructs one.)
#define MICROPY_HW_I2C0_SDA                 (5)
#define MICROPY_HW_I2C0_SCL                 (6)

// No SD slot on this board at all: the cart store is the internal VFS
// (/moy/carts), which is also where OTA payloads are staged.
#define MICROPY_HW_ENABLE_SDCARD            (0)

// Paint SAVES pictures, and since 2026-09-07 a `.moyimg` is a deflate stream --
// ONE format, the compressed one (runtime/carts/moy_image.py). The esp32 port sits at
// MICROPY_CONFIG_ROM_LEVEL_EXTRA_FEATURES, which builds `deflate` READ-ONLY:
// upstream gates the compressor at FULL_FEATURES, so without this line a board
// can open every picture on the card and cannot write one.
// tests/test_moy_image.py pins all five boards, because a board that is missed
// fails at the moment a kid presses save and nowhere earlier.
#define MICROPY_PY_DEFLATE_COMPRESS         (1)

// MICROPY_OPT_MAP_LOOKUP_CACHE_SIZE stays at MicroPython's 128 here, and the
// REPR_C index re-aim the console boards take (tools/esp32_build_lib.sh) is
// declined in build.sh beside REPR_C: this board is REPR_A, where the stock
// index already reaches every slot, and it runs no cart -- the lever was
// measured on the console boards' cart frame (#77), which this board has not
// got.

// The kernel's recovery floor (native/moy_kernel): no panel, so it is serial
// only, and a floor nobody answers takes SAFE after this long -- the board's
// only interface is its USB port, and it must never wait there forever.
#define MOY_KERNEL_IDLE_SAFE_MS             (30000)

// The WiFi driver is the kernel's (native/moy_net/moy_wifi.c): the station
// that serves, the first-run setup access point beside it, and the mDNS name
// (`<name>.local`) a headless board is found by. Python never constructs the
// port's network.WLAN on this board. The station is the board's own
// (MOY_NET_WIFI_OWN): the lease table's book (moy_net.h) starts it for a
// holder and never puts it down.
#define MOY_NET_WIFI                        (1)
#define MOY_NET_WIFI_OWN                    (1)
#define MOY_NET_MDNS                        (1)

// The radio link (native/moy_net/moy_link.c) and the live socket that relays
// it to the browser console this board serves (native/moy_net/moy_live.h):
// the page plays a console's match on this board's ESP-NOW, and the board
// runs no game of its own.
#define MOY_NET_LINK                        (1)
#define MOY_NET_LIVE                        (1)

// THE /gpio ALLOWLIST (native/moy_net/moy_gpio.c): the pins a browser's cart may
// drive or read, by GPIO number: board.toml's `gpio` lease row, which the
// build emits as MOY_LEASE_GPIO_PINS; this board serves the route over it. It
// is the security model -- a pin outside it is refused and never touched --
// because the failure modes are not survivable the way a 400 is.
//     D0=1   D1=2   D2=3*  D3=4   D4=5(SDA)  D5=6(SCL)
//     D6=43* D7=44* D8=7*  D9=8*  D10=9*                  * excluded, below
// 21 is not on a pad: it is the board's user LED (active LOW), the one
// hello-world that needs no wiring. EXCLUDED, each a pin some other list would
// hand out:
//   3 (D2)         strapping (the JTAG source at reset): the strict call, the
//                  one exposed pad held back;
//   7, 8, 9        (D8-D10) the SPI bus of the Wio-SX1262 on the board-to-board
//                  connector, the `lora` row of board.toml, with 38-42;
//   43, 44 (D6/D7) UART0 TX/RX, the REPL that recovers a wedged USB image;
//   19, 20         the native USB pair this board is reached through;
//   0, 45, 46      boot-mode and VDD_SPI strapping (0 low at reset is the ROM
//                  loader);
//   26..37         SPI flash and the octal PSRAM: driving one stops the machine.
#define MOY_NET_GPIO_ROUTE                  (1)

// IMPROV WI-FI over the USB-Serial/JTAG console (native/moy_kernel/
// moy_improv.h, the module `moy_improv`): first setup over the cable that
// flashed the board (docs/web_console_online_2026-11.md §7), answered by the
// store host (device/zero_improv.py). tools/patch_usj_improv.py routes the
// console's bytes through it.
#define MOY_IMPROV                          (1)

// The PSRAM page window (native/moy_pages/moy_pages.h): the addresses a big
// block of scattered 64 KB pages is mapped at, as many as the PSRAM has, from
// the one 32 MB table the image's flash mappings and the PSRAM heap share.
#define MOY_PAGES_WINDOW_KIB                (8 * 1024)

// The gc mark stack's depth (MicroPython's stock is 64 entries; #96). The
// mark pushes every unmarked child of an object at once, so the depth a
// collection needs is the sum of the widths along one path from a root:
// sys.modules, the shell's own state, a module's globals, a folder's rows.
// A push past the stack is dropped and the collection ends in a rescan of
// the whole heap, again for as long as one drops, which was most of every
// collection on the stock depth. Each entry is 8 bytes of internal SRAM (a
// block and its area).
// The C3 Zero's depth, for the same store host: unmeasured on this board's
// own glass.
#define MICROPY_ALLOC_GC_STACK_SIZE         (256)
