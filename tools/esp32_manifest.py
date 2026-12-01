# What a console board freezes from MicroPython's own tree, in place of the
# port's boards/manifest.py: tools/esp32_build_lib.sh's moybyte_frozen_manifest
# includes it where a board names no manifest of its own (the headless boards
# name theirs, boards/<BOARD>/manifest.py), and the board's modules/ are
# frozen beside it.
#
# Kept: the port's modules -- the filesystem's first mount (_boot, flashbdev,
# inisetup), `machine`'s Python half and the LED-strip helpers -- asyncio,
# requests and ssl (an app's standard imports, runtime/carts/app_imports.py),
# and the sensor drivers, for a sensor wired at the REPL.
#
# Left out, because nothing on a board imports them and an app may not
# (app_imports.py): mip, ntptime (the clock is native/moy_net's), webrepl,
# urequests, umqtt and upysh (the shell is moy_sh), and espnow and aioespnow,
# whose `_espnow` no image builds (MICROPY_PY_ESPNOW).
freeze("$(PORT_DIR)/modules", ("_boot.py", "flashbdev.py", "inisetup.py", "machine.py",
                               "apa106.py"))
include("$(MPY_DIR)/extmod/asyncio")
require("ssl")
require("requests")
require("neopixel")
require("onewire")
require("ds18x20")
require("dht")
