# Internal memory (2026-12)

Internal SRAM is the memory in the chip itself. The radios, the screen's and
the speaker's DMA and every task the flash cache must not stop need it, it is
faster than PSRAM, and an S3 has a few hundred KB of it for everything. PSRAM
has one owner and its own page (`native/moy_kernel/memory_budget.md`); this
one is who may have internal memory, and what happens when it runs short.

## Decided

1. **No fixed split between the console and games.** A part set aside for
   games is lost to the desk and to every game that needs none of it, and a
   part set aside for the console is lost to a game that uses no radio. The
   console keeps a floor instead, and each start is asked against it.
2. **A start is asked before it takes anything.** The floor and what each
   owner's start takes are one table, THE SRAM BUDGET
   (`native/moy_play/moy_play.h`, a line a board). A start that would leave
   less than the floor makes nothing, and the person is told what did not start
   and which game has the memory.
3. **Nothing is taken from a running game.** A start that finds no room waits
   or fails; the game keeps what it has until it ends.
4. **Speed comes second to starting.** A Lua game's heap takes internal memory
   only to be faster: it stays above a floor of its own and falls back to
   PSRAM, so it is never refused, only slower.

## What takes it

| owner | when | asked | given back |
|---|---|---|---|
| the panel's slots, the kernel's tasks | the boot | no | never |
| Wi-Fi | when something holds the radio | yes, on an S3 | when the last holder lets go |
| Bluetooth | the boot, for a paired peripheral or on a board with no keyboard; else when Settings opens its page or turns it on | yes, on an S3 | at the restart: Settings' switch leaves the host up. One that came up beside a game starts again once the game is gone (`moy_hid_moves`) |
| the speaker | the boot on an S3, sound or none; the first sound on a P4 | yes, for music | never |
| an app's service | its start | yes | its stop |
| a Lua game's heap | as it grows | above the Lua floor, to `MOYCORE_SRAM_CAP` | its end |

An S3 makes the speaker's 7 KB at the boot because it stays once made: made at
the first sound it took its place under whatever ran then, and halved the
largest free block until the restart (`moy_aud_out_reserve`). A microphone on
the speaker's clocks has its receive half set up with it; its ring is held only
while it records. Only a console that never sounds, its boot chime off, holds
memory it does not use.

On a P4 both radios are the C6's, and what they take of the P4's own memory is
made at the boot, so neither start is refused there.

Bluetooth's start is one function, `moy_ble_start`
(`native/moy_input/moy_ble.h`), so its check covers every way in. A cart's
`ble` device never starts the radio: with Bluetooth down it is absent.
A refused Bluetooth waits and starts by itself once there is room, so a paired
pad comes back when the game that was in the way ends. So does a refused Wi-Fi
while something holds the radio (`moy_wifi_frame`), and it then joins the
network it knows.

A Lua game that begins while Bluetooth waits leaves its start's room
(`device/moycore_glue.py`, `_ble_room`), as one that may start Wi-Fi leaves
Wi-Fi's (`RADIO_FLOOR_KB`). The game is slower for it. A game already running
gives nothing back: a pad paired for the first time in the middle of one can be
refused, and is told which game to quit.

## What a shortage looks like

A free total says little: a start needs its blocks whole, and DMA memory apart
from the rest. `moy_kernel.sram_dip` reads the least DMA-capable memory free at
one moment, `sram_watch` the heap's own low, and the on-glass suite
(`tests/glass/test_sram.py`) holds both while each owner starts beside a grown
Lua heap. The readings are in each pass's record and on #386.
