"""Every service a target attaches to the Workstation, declared per target.

THE BUG THIS EXISTS TO MAKE IMPOSSIBLE (#161 Phase 0b, fixed in 6084b2d).

The web console shipped on the P4 with every SHARED piece already in place --
`moy_webhost.py`, the Settings row, the console's three webhost verbs, all
staged from one source -- and the T-Deck still did not have the feature,
because the single per-board injection line in its `run_desktop` was never
written. Nothing failed. `settings_layer._settings_rows` gates the row on
`getattr(ws, "webhost", None) is not None`, so the board quietly did not offer
it, and no test in the tree could tell "not wired" from "not supported".

That is the shape of the whole class: the shared console defaults every
attachment point to None (or to a neutral stub) in `Workstation.__init__`, and
every consumer is capability-gated -- so a missing injection is a MISSING
FEATURE, never a crash. Nothing goes red, and the only witness is somebody
picking up the other board.

So the claim is moved out of the code and into a TABLE. `WIRING` below states,
for each target and each service, either "this target injects it" or a one-line
reason why it deliberately does not. Adding a service to one target then fails
here until every other target's row says what it does about it -- which is the
conversation that never happened for the web console.

WHAT COUNTS AS AN INJECTION. Two sites, because the wiring lives in two:

  * `ws.<name> = ...` on the BOOT PATH of the target's wiring function.
    Assignments inside a loop are excluded: on the P4 the whole frame loop is
    inside `run_desktop`, and its serial dev commands mutate `ws.perf_capture`,
    `ws.show_fps`, `ws._psave_ms` and `ws.frame_state.dirty` per keystroke. Those are
    per-frame STATE, not services -- a board that offers `diag 0|1` over serial
    is not thereby a board that has an FPS preference the others lack.

  * an argument to `console.build_console`, which is where `make_api`,
    `wifi`, `audio_out`, `runtimes`, `keyboard`, `pointer`, `can_manage`
    and the store actually land on `ws`. That mapping is DERIVED from
    `build_console`'s own body rather than restated here, so a new
    parameter that assigns to `ws` is picked up without editing this file --
    and then fails, correctly, as an undeclared service.

A BOARD IS ITS DELEGATION CHAIN. A board's own `run_desktop` is the
arguments; the boot body is the shared spine's `build_desktop`
(`device/desktop_spine.py`), which the two P4 boards reach through the P4
tier body (`device/p4_desktop.py`) first. Every link is read, and a link's
assignment onto `ws` or argument to `build_console` counts for THIS
target only if the parameters it is built from were supplied down the chain:
`ws.windowed_wm = wm` is the P4's, because only the P4 tier hands the spine a `wm`;
`ws.ble_keyboard = ble_keyboard` is the T-Deck's. A parameter left at its
default, or supplied as a literal None, is the tree's way of saying a tier
lacks the lever, and it is read that way here.

WHAT IT CANNOT SEE, said out loud: this is static analysis, so it asserts the
LINE EXISTS, not that the object it builds is non-None at runtime. Every
device injection here is inside a guarded `try`, and a build without the native
module still ends up with the attribute unset. That is fine and deliberate --
the defect being pinned is a line nobody wrote, and a line nobody wrote is
exactly what a source-level check catches. The runtime half belongs to the
board.

Same house pattern as `tests/test_staging_closure.py`: parse the source, never
import it (these device modules cannot import on CPython), and keep a ratchet so
a declared absence cannot outlive the thing it excuses.
"""

import ast
import collections
import functools
from pathlib import Path

import pytest

from board_source import wiring_chain
from tools.board_config import runtime_file

ROOT = Path(__file__).resolve().parent.parent

# (wiring source, the function that wires it). Each target boots the SAME shared
# console; these are the four places that decide what it can do.
TARGETS = {
    "tdeck": ("firmware/lilygo_t_deck_plus_mainline/modules/moy_runtime.py",
              "run_desktop"),
    "p4": ("firmware/esp32_p4_wifi6_touch_lcd_7b/modules/moy_runtime.py",
           "run_desktop"),
    "guition": ("firmware/guition_jc3248w535/modules/moy_runtime.py",
                "run_desktop"),
    "guition_p4": ("firmware/guition_jc8012p4a1c/modules/moy_runtime.py",
                   "run_desktop"),
    "elecrow_p4": ("firmware/elecrow_crowpanel_p4_10_1/modules/moy_runtime.py",
                   "run_desktop"),
    "host": ("runtime/host/host_app.py", "build_workstation"),
    # The wasm head is the third tier and wires the same console (moycore stage
    # 4), so it belongs in the table: it is the target most likely to be handed
    # a new service last. Only `boot()` is read -- web_boot also carries
    # page-facing entry points (`kiosk`, `reload_cart`) that poke `ws` from
    # JavaScript long after boot, and those are commands, not wiring.
    "web": ("firmware/web_runner/web_boot.py", "boot"),
}

INJECTED = True     # the target wires this service; anything else must be a
                    # non-empty reason string (see test_every_absence_...).

# What each service IS, one line each -- so a row's reason can be judged against
# what is actually being given up.
SERVICES = {
    "make_api": "the cart API factory: what a cart's globals are built from",
    "audio_out": "the per-frame pull of the kernel's audio mix, where no feeder "
                 "task plays it to a speaker",
    "runtimes": "the .moy cart engines by manifest runtime (#67 lua -> moycore, "
                "wasm -> moycore over moy_wasm)",
    "make_game_canvas": "per-run canvas factory for a cart with a small raster",
    "carts_store": "the moy_carts module the shell reads/writes the store with",
    "carts_root": "where that store lives on this target",
    "can_manage": "are writes to the store enabled (the + New card, editors)",
    "wifi": "the #38 WiFi service behind Settings -> WIFI",
    "pointer": "the cursor model, sized to the SYSTEM canvas",
    "touch_panel": "the board's touch driver, whose `max` is how many touches "
                   "at once a cart's `needs` is held to (player_fit.touches)",
    "keyboard": "the physical keyboard, for the code editor's text/raw flip",
    "ble_keyboard": "an OPTIONAL SECOND keyboard over BLE HID (#26), on a board that already has a physical one",
    "with_sd": "the storage gate every store op is wrapped in",
    "updater": "the #53 OTA updater behind Settings -> UPDATE FW",
    "c6_updater": "the C6 radio co-processor's updater behind Settings -> "
                  "UPGRADE C6 RADIO (#7/#58): downloads the shimmed slave "
                  "image and streams it over SDIO",
    "webhost": "the #192 board-served web console (Settings -> WEB CONSOLE)",
    "cart_net": "the #124 network the Get Carts app fetches indexes and carts "
                "through",
    "cart_keep": "the #124 keeper that makes an install durable where the store "
                 "of record is not the files cart_index writes",
    "cart_pick": "the #124 question for the player's own copy of an external "
                 "file this console cannot fetch",
    "cart_home": "where carts are got instead, on a page a console serves",
    "cart_board": "the console with no screen serving this page, asked to install "
                  "and remove its own official carts (carts_link.BoardCarts)",
    "console_offline": "the Works offline row on a page a console with no screen "
                       "serves: whether that console keeps its own copy of the "
                       "browser console (firmware/web_runner/offline_link.py)",
    "cart_own": "the index this console's own release publishes beside its "
                "firmware, the browser console add-on's, which Get Carts reads last",
    "addon": "the browser console add-on an update installs with its image, "
             "and the confirm's tidy (runtime/carts/web_addon.py)",
    "media_net": "the page's bytes Music plays in the browser: a song from the "
                 "page's store or a board's sealed /media, a station through "
                 "the page's fetch (firmware/web_runner/media_link.py)",
    "reboot_hook": "the sysmenu Reboot row's real reset",
    "battery": "the battery's gauge (#130) behind the bar's battery widget, "
               "its popover and About",
    "net": "the #65 multiplayer transport behind net.* in a cart",
    "gpio": "the #9 physical-pin backend behind pin_write/pin_read in a cart",
    "link": "the #7 ESP-NOW radio: discovery, pairing and the two-console lockstep link",
    "windowed_wm": "the windowed tier a board names, which Workstation.place_tier "
                   "installs where the desk fits (else the fullscreen stack)",
    "perf_capture": "per-frame timing measured without drawing the HUD",
}

# THE TABLE. One row per target, one entry per service, no gaps allowed.
#
# A reason is not a comment: it is the argument for the asymmetry, and the
# ratchet below deletes it the day it stops being true. Write what would have
# to change for the row to become INJECTED.
WIRING = {
    "tdeck": {
        "make_api": INJECTED,
        "audio_out": "the kernel's feeder task plays the mix to the speaker "
                     "(native/moy_audio/moy_aud_out.c); nothing pulls it from "
                     "Python",
        "runtimes": INJECTED,
        "make_game_canvas": INJECTED,
        "carts_store": INJECTED,
        "carts_root": INJECTED,
        "can_manage": "derived, not passed -- build_console defaults it "
                      "to `carts_root is not None`, and on this board a store "
                      "root means a mounted SD card, which is exactly the "
                      "condition writes need",
        "wifi": INJECTED,
        "pointer": INJECTED,
        "touch_panel": INJECTED,
        "keyboard": INJECTED,
        "ble_keyboard": INJECTED,
        "with_sd": INJECTED,
        "updater": INJECTED,
        "c6_updater": "its radio is the S3's own silicon -- there is no co-processor to update. The row becomes INJECTED the day a board grows a companion radio chip",
        "webhost": INJECTED,
        "cart_net": INJECTED,
        "cart_keep": "the store a board writes IS its store of record; one rename "
                     "makes an install durable",
        "cart_pick": "a board reads every host over its own TLS client -- no "
                     "CORS between it and an archive -- so it never asks",
        "cart_home": "a board is where carts are got",
        "cart_board": "a board installs its own carts",
        "console_offline": "a console with a screen keeps its own copy of the browser "
                           "console; the choice is a headless board's, made on the page it "
                           "serves (device/zero_offline.py)",
        "cart_own": INJECTED,
        "addon": INJECTED,
        "media_net": "a board's media service reads its own files and dials its own streams (moy_media); media_net is a page's fetch",
        "reboot_hook": INJECTED,
        "battery": INJECTED,
        "net": INJECTED,
        "gpio": "no pins to give. This board's GPIOs are spent -- panel, SD,\n"
                "keyboard, trackball, radio -- and a cart here runs on the board\n"
                "itself, so there is no wire to reach a peripheral over. The\n"
                "verbs stay ABSENT rather than stubbed.",
        "link": INJECTED,
        "windowed_wm": "the fullscreen tier (#73). Workstation.__init__ already installs "
              "FullscreenStackWM, and wm_windowed.py is deliberately NOT staged "
              "into this build -- a 320x240 panel has no desktop to window",
        "perf_capture": INJECTED,
    },
    "p4": {
        "make_api": INJECTED,
        "audio_out": "the kernel's feeder task plays the mix to the speaker "
                     "(native/moy_audio/moy_aud_out.c); nothing pulls it from "
                     "Python",
        "runtimes": INJECTED,
        "make_game_canvas": INJECTED,
        "carts_store": INJECTED,
        "carts_root": INJECTED,
        "can_manage": "derived, not passed -- the store is on internal flash and "
                      "is always writable, so the carts_root default is already "
                      "the right answer",
        "wifi": INJECTED,
        "pointer": INJECTED,
        "touch_panel": INJECTED,
        "keyboard": INJECTED,
        "ble_keyboard": "a paired BLE keyboard IS this board's only keyboard, so it\n                         is attached as `keyboard` above rather than beside it --\n                         one driver, one slot. Settings finds it either way: \n                         the bt role's server (BtServer) checks ble_keyboard first,\n                         then keyboard, and gates on settings_capable.",
        "with_sd": "no SD card on this console -- the store is internal flash "
                    "and races nothing, so the Workstation's own call-through "
                    "default IS the correct gate. A wrapper here would be "
                    "ceremony around `fn()`",
        "updater": INJECTED,
        "c6_updater": INJECTED,
        "webhost": INJECTED,
        "cart_net": INJECTED,
        "cart_keep": "the store a board writes IS its store of record; one rename "
                     "makes an install durable",
        "cart_pick": "a board reads every host over its own TLS client -- no "
                     "CORS between it and an archive -- so it never asks",
        "cart_home": "a board is where carts are got",
        "cart_board": "a board installs its own carts",
        "console_offline": "a console with a screen keeps its own copy of the browser "
                           "console; the choice is a headless board's, made on the page it "
                           "serves (device/zero_offline.py)",
        "cart_own": INJECTED,
        "addon": INJECTED,
        "media_net": "a board's media service reads its own files and dials its own streams (moy_media); media_net is a page's fetch",
        "reboot_hook": INJECTED,
        "battery": "mains-powered: VDD_BAT is the RTC backup cell's, not a "
                   "system battery (the README's power notes)",
        "net": INJECTED,
        "gpio": "same as the T-Deck: this board's pins are the panel, touch and\n"
                "the C6, and a cart runs locally. Nothing to expose.",
        "link": INJECTED,
        "windowed_wm": INJECTED,
        "perf_capture": INJECTED,
    },
    # The Guition P4 is the Waveshare's row: same silicon, same services,
    # the same three absences for the same reasons.
    "guition_p4": {
        "make_api": INJECTED,
        "audio_out": "the kernel's feeder task plays the mix to the speaker "
                     "(native/moy_audio/moy_aud_out.c); nothing pulls it from "
                     "Python",
        "runtimes": INJECTED,
        "make_game_canvas": INJECTED,
        "carts_store": INJECTED,
        "carts_root": INJECTED,
        "can_manage": "derived, not passed -- the store is on internal flash and "
                      "is always writable, so the carts_root default is already "
                      "the right answer",
        "wifi": INJECTED,
        "pointer": INJECTED,
        "touch_panel": INJECTED,
        "keyboard": INJECTED,
        "ble_keyboard": "a paired BLE keyboard IS this board's only keyboard, so it\n                         is attached as `keyboard` above rather than beside it --\n                         one driver, one slot. Settings finds it either way: \n                         the bt role's server (BtServer) checks ble_keyboard first,\n                         then keyboard, and gates on settings_capable.",
        "with_sd": "no SD card on this console -- the store is internal flash "
                    "and races nothing, so the Workstation's own call-through "
                    "default IS the correct gate. A wrapper here would be "
                    "ceremony around `fn()`",
        "updater": INJECTED,
        "c6_updater": INJECTED,
        "webhost": INJECTED,
        "cart_net": INJECTED,
        "cart_keep": "the store a board writes IS its store of record; one rename "
                     "makes an install durable",
        "cart_pick": "a board reads every host over its own TLS client -- no "
                     "CORS between it and an archive -- so it never asks",
        "cart_home": "a board is where carts are got",
        "cart_board": "a board installs its own carts",
        "console_offline": "a console with a screen keeps its own copy of the browser "
                           "console; the choice is a headless board's, made on the page it "
                           "serves (device/zero_offline.py)",
        "cart_own": INJECTED,
        "addon": INJECTED,
        "media_net": "a board's media service reads its own files and dials its own streams (moy_media); media_net is a page's fetch",
        "reboot_hook": INJECTED,
        "battery": "the board's README names no cell and no gauge pin",
        "net": INJECTED,
        "gpio": "same as the T-Deck: this board's pins are the panel, touch and\n"
                "the C6, and a cart runs locally. Nothing to expose.",
        "link": INJECTED,
        "windowed_wm": INJECTED,
        "perf_capture": INJECTED,
    },
    "guition": {
        "make_api": INJECTED,
        "audio_out": "no audio: stage 5 of this board's bring-up is OPEN "
                     "(which amp, which I2S pins), and its board.toml denies "
                     "the moy_audio usermod for the same reason",
        "runtimes": INJECTED,
        "make_game_canvas": INJECTED,
        "carts_store": INJECTED,
        "carts_root": INJECTED,
        "can_manage": "derived, not passed -- the store is on internal flash "
                      "and always writable, so the carts_root default is "
                      "already the right answer (the P4's row, same hardware "
                      "story)",
        "wifi": INJECTED,
        "pointer": INJECTED,
        "touch_panel": INJECTED,
        "keyboard": INJECTED,
        "ble_keyboard": "a paired BLE keyboard IS this board's only keyboard, so it\n                         is attached as `keyboard` above rather than beside it --\n                         one driver, one slot. Settings finds it either way: \n                         the bt role's server (BtServer) checks ble_keyboard first,\n                         then keyboard, and gates on settings_capable.",
        "with_sd": "no SD in play (stage 4 open) -- the store is internal "
                    "flash and races nothing, so the Workstation's own "
                    "call-through default IS the correct gate",
        "updater": INJECTED,
        "c6_updater": "same as the T-Deck: this S3's radio is on-die, there "
                      "is no co-processor to flash",
        "webhost": INJECTED,
        "cart_net": INJECTED,
        "cart_keep": "the store a board writes IS its store of record; one rename "
                     "makes an install durable",
        "cart_pick": "a board reads every host over its own TLS client -- no "
                     "CORS between it and an archive -- so it never asks",
        "cart_home": "a board is where carts are got",
        "cart_board": "a board installs its own carts",
        "console_offline": "a console with a screen keeps its own copy of the browser "
                           "console; the choice is a headless board's, made on the page it "
                           "serves (device/zero_offline.py)",
        "cart_own": INJECTED,
        "addon": INJECTED,
        "media_net": "a board's media service reads its own files and dials its own streams (moy_media); media_net is a page's fetch",
        "reboot_hook": INJECTED,
        "battery": "the README's GPIO5 gauge (a ~1.72x divider) comes from an "
                   "ESPHome example nobody has checked against a fitted cell; "
                   "it is wired once one confirms the ratio",
        "net": INJECTED,
        "gpio": "same as the T-Deck: a smart display spends its pins on the\n"
                "panel and touch.",
        "link": INJECTED,
        "windowed_wm": "the fullscreen tier, same as the T-Deck: Workstation.__init__ "
              "already installs FullscreenStackWM, and wm_windowed.py is "
              "deliberately not staged into this build",
        "perf_capture": INJECTED,
    },
    "host": {
        "make_api": INJECTED,
        "audio_out": INJECTED,
        "runtimes": INJECTED,
        "make_game_canvas": INJECTED,
        "carts_store": INJECTED,
        "carts_root": INJECTED,
        "can_manage": INJECTED,
        "wifi": INJECTED,
        "pointer": INJECTED,
        "touch_panel": "a mouse is the host's pointer: player_fit.touches "
                       "answers 1 for a pointer with no touch driver",
        "keyboard": "the sim reads the host keyboard through ConsoleDriver/"
                    "pygame, not through a device keyboard object -- ws.keyboard "
                    "exists only so the code editor can flip a T-Deck keyboard "
                    "between ASCII and raw-matrix mode, which has no host analogue",
        "ble_keyboard": "the sim has no BLE radio; the host reads a real\n                         keyboard through ConsoleDriver/pygame, and a\n                         pairing UI over nothing would be a dead row.",
        "with_sd": "no shared bus and no card: the Workstation's call-through "
                    "default is already right on a filesystem",
        "updater": "OTA writes an ESP32 app partition (esp32.Partition). There "
                   "is nothing on a host to flash, and Settings hides the row "
                   "when no updater is injected",
        "c6_updater": "the host has no radio hardware at all; the C6 updater "
                      "is SDIO plumbing to a co-processor that only the P4 "
                      "carries, and Settings hides its row the same way",
        "webhost": "the host IS the machine the browser runs on -- serving the "
                   "wasm console to itself has no user. `tools/simulate_desktop"
                   ".py` and firmware/web_runner cover that ground",
        "cart_net": "build_workstation is what tests build, and a test never "
                    "reaches the internet: tools/simulate_desktop.py wires "
                    "host_app.HostCartNet for a live run, tests/test_cart_store.py "
                    "a transport over its own server",
        "cart_keep": "the host's carts folder is its store of record, as a "
                     "board's is",
        "cart_pick": "urllib reads any host, so the simulator never asks",
        "cart_home": "the simulator is a console of its own",
        "cart_board": "the simulator is a console of its own",
        "console_offline": "the simulator serves no page",
        "cart_own": "the simulator has no release of its own to publish an add-on beside",
        "addon": "the simulator serves no browser console",
        "media_net": "the host's media service reads its own files and URLs; media_net exists because a browser's VM cannot reach the network or its store itself",
        "battery": "a laptop's battery is its own OS's to show",
        "reboot_hook": "machine.reset() has no host meaning; the shared console "
                       "falls back to go_home() for the sysmenu Reboot row",
        "net": INJECTED,
        "gpio": "a laptop has no pins. The sim could fake some, and deliberately\n"
                "does not: a pin_write that quietly does nothing is the worst\n"
                "answer a cart author can get, because the code looks right and\n"
                "no light ever moves.",
        "link": "no radio on a laptop. The sim gets its second player from a router\n"
                "slot instead (players.PlayerRouter.add_player), which is the same\n"
                "seam a radio fills -- so a two-player cart is testable here with\n"
                "no hardware at all",
        "windowed_wm": INJECTED,
        "perf_capture": "no serial PERF sampler here. On the host the timing "
                        "meters are driven by the perf HUD and the Settings "
                        "PERF DIAG toggle, which set the flag at runtime",
    },
    "web": {
        "make_api": INJECTED,
        "audio_out": INJECTED,
        "runtimes": INJECTED,
        "make_game_canvas": INJECTED,
        "carts_store": INJECTED,
        "carts_root": INJECTED,
        "can_manage": INJECTED,
        # The serving Zero's own station (wifi_link.BoardWifi over its /wifi),
        # where the worker's probe answered; None on any other page.
        "wifi": INJECTED,
        "pointer": INJECTED,
        "touch_panel": INJECTED,
        "keyboard": "browser key events arrive through web_input as InputState, "
                    "not as a device keyboard object with a mode command",
        "ble_keyboard": "a browser cannot pair HID devices for the page --\n                         keys arrive as DOM events through web_input.",
        "with_sd": "the VFS is in-memory; nothing to gate",
        "updater": "not at BOOT, and not never: web_boot.update_enable binds a\n"
                   "                 RemoteUpdater over the board's /update endpoint AFTER the\n"
                   "                 worker's probe answers (#41), so it is out of this scan's\n"
                   "                 reach by construction -- boot() cannot know yet whether a\n"
                   "                 board is serving this page. In BOARD mode a headless\n"
                   "                 console's whole update flow happens here because this page\n"
                   "                 is that board's only screen; on a STATIC host the probe\n"
                   "                 never answers and a reload IS the update. Driven end to end\n"
                   "                 in tests/test_web_update_e2e.py.",
        "c6_updater": "no radio, no SDIO, no co-processor -- the same absence "
                      "as the updater row, one level down",
        "webhost": "this build is what a webhost SERVES. A page hosting itself "
                   "is the same circle the host row describes",
        "cart_net": INJECTED,
        "cart_keep": INJECTED,
        "cart_pick": INJECTED,
        "cart_home": INJECTED,
        "cart_board": INJECTED,
        "console_offline": INJECTED,
        "media_net": INJECTED,
        "cart_own": INJECTED,
        "addon": "a page is the browser console; it installs no add-on",
        "battery": "a browser's battery is its own OS's to show",
        "reboot_hook": "a reload is the browser's reset, and the page owns it",
        "net": "no #65 transport in the browser yet -- the host's LoopbackNet is "
               "a sim fake for a solo desktop and would mean nothing here",
        "gpio": INJECTED,
        "link": "a wasm sandbox has no radio, and never will. The browser's "
                "route to a second player is a controller over the page, not "
                "ESP-NOW",
        "windowed_wm": INJECTED,
        "perf_capture": "no serial sampler; the page's own harness times whole "
                        "frames from outside (pageshot/browsershot)",
    },
}

# `ws.<name> = ...` on a boot path that is NOT a service. Explicit and with a
# reason each, the same way test_staging_closure spells out MICROPYTHON_BUILTINS
# -- a name here is a claim someone can check, where a widening regex would be a
# hole. Nothing may be added without saying why it is not an attachment point.
NOT_A_SERVICE = {
    "show_fps": "a user PREFERENCE with a default in Workstation.__init__, a "
                "Settings toggle and a persisted system/settings key. web_boot sets "
                "it from its `hud` argument so a conformance capture has no FPS "
                "chip in the golden frame; the P4 flips it from `diag 0|1`. "
                "Neither is a capability the other target lacks",
    "perf_hud": "the same knob's other half -- whether the chip DRAWS. Turned "
                "off with show_fps for the same clean-frame reason",
    "achievement_unlocked": "a de-branding stub: the web build silences the "
                             "console's achievement toasts (gamification for "
                             "the kid console, not for a cart player). An "
                             "override of shared behaviour, not a backend",
    "_psave_ms": "per-board state, not a capability: the idle-blank timeout "
                 "mirrored onto ws so the dev channel's `state` reports the "
                 "LIVE value (dev_channel._remote_state's psave field). Both "
                 "boards set it beside their IdleBlank; the host and web have "
                 "no panel to blank",
    "soft_keyboard": "a fact about the page, not a backend: its ⌨ summons the "
                     "browser's own keyboard, so a text field can be typed "
                     "under touch there (Text.can_type). The boards "
                     "have no such keyboard and keep the class default",
    "page": "the page around the browser console (page_link.PageLink): its asks "
            "(full screen, a file chooser, a download) and its word. Only a page "
            "has one; a board has no page, and its `ws.page` is None",
    "panel_light": "a fact about the page, not a backend: a browser has no "
                   "panel light for Brightness to set, so it offers no "
                   "Brightness row (Settings, the control center, the "
                   "desk's power rows). The boards keep the class default",
    "pad_watch": "per-frame state over services already attached: the board's "
                 "handle_input reads, through it, which pads its USB host and "
                 "BLE central (ws.usb_input, the keyboard) hold "
                 "(device/wire_input.PadWatch). The host and the browser keep "
                 "the class default None: their pads join through the page's "
                 "events",
}


# -- extraction ---------------------------------------------------------------


def _wire_param_map():
    """{ws attribute: build_console parameter} -- read from the function.

    Derived rather than restated so that adding a parameter that lands on `ws`
    is seen here immediately. `ws.can_manage` mentions two parameters (it
    defaults from carts_root), so a same-name match wins over a sole mention.
    A service the Workstation takes through its setter (`ws.set_pointer(p)`)
    lands on `ws.pointer` the same way.
    """
    fn = _func(runtime_file("console.py"), "build_console")
    params = {a.arg for a in fn.args.args}
    out = {}
    for n in ast.walk(fn):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and _is_ws_attr(n.func) and n.func.attr.startswith("set_")
                and len(n.args) == 1 and isinstance(n.args[0], ast.Name)
                and n.args[0].id in params):
            out[n.func.attr[4:]] = n.args[0].id
        if not isinstance(n, ast.Assign):
            continue
        for t in n.targets:
            if not _is_ws_attr(t):
                continue
            used = {x.id for x in ast.walk(n.value)
                    if isinstance(x, ast.Name)} & params
            if t.attr in used:
                out[t.attr] = t.attr
            elif len(used) == 1:
                out[t.attr] = used.pop()
    return out


def _find(tree, name):
    for n in ast.walk(tree):
        if isinstance(n, ast.FunctionDef) and n.name == name:
            return n
    return None


def _func(path, name):
    fn = _find(ast.parse(path.read_text(encoding="utf-8"), filename=str(path)),
               name)
    if fn is None:
        raise AssertionError("%s has no %s()" % (path, name))
    return fn


def _called(node):
    f = node.func
    return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)


def _params(fn):
    return [a.arg for a in fn.args.args]


def _call_args(call, params):
    """{callee parameter: value node} for one call, positional arguments
    mapped by the callee's own order."""
    out = {}
    for i, a in enumerate(call.args):
        if i < len(params):
            out[params[i]] = a
    for k in call.keywords:
        if k.arg:
            out[k.arg] = k.value
    return out


# The workstation reaches a closure under whatever name that closure's
# parameter has. The T-Deck's `_before_slim` calls it `_ws`, so matching only
# "ws" read its `_with_sd`/`updater` injections as MISSING -- a service the
# board demonstrably attaches, reported as absent.
_WS_NAMES = ("ws", "_ws")


def _is_ws_attr(node):
    return (isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id in _WS_NAMES)


def _links(target):
    """[(path, function)] -- the target's own wiring function and every spine
    it delegates to, in delegation order."""
    rel, fname = TARGETS[target]
    if target in ("host", "web"):
        return [(ROOT / rel, fname)]
    chain = wiring_chain(rel)
    assert chain[0][1] == fname, chain
    return chain


def _real(node, dead):
    """A SUPPLIED value: not a literal None, and not a Name for a parameter
    the supplying link itself never received. A target that hands a link an
    explicit `None` is DECLARING the absence -- the tree's own way of saying a
    tier lacks a lever ("a board that lacks a lever reports None, never 0") --
    and reading that as a wired service is how the web console's row went on
    claiming a WiFi backend after the fake behind it was removed."""
    if isinstance(node, ast.Constant) and node.value is None:
        return False
    return not (isinstance(node, ast.Name) and node.id in dead)


@functools.lru_cache(maxsize=None)
def _resolved(target):
    """[(path, FunctionDef, dead)] per link of the target's chain, where
    `dead` is the set of that link's own parameters this target left
    unsupplied (or supplied as None), carried down from the link before."""
    out = []
    for i, (path, fname) in enumerate(_links(target)):
        fn = _func(path, fname)
        if not out:
            out.append((path, fn, frozenset()))
            continue
        # The link that CALLS this one (the latest before it that does): a
        # spine calls its providers, each in turn, not one another.
        params = _params(fn)
        dead = frozenset()
        for _p, caller, cdead in reversed(out):
            calls = [n for n in ast.walk(caller)
                     if isinstance(n, ast.Call) and _called(n) == fn.name]
            if not calls:
                continue
            given = set()
            for n in calls:
                for prm, val in _call_args(n, params).items():
                    if _real(val, cdead):
                        given.add(prm)
            dead = frozenset(set(params) - given)
            break
        out.append((path, fn, dead))
    return out


def _from_dead(value, dead):
    """Is this value BUILT FROM a parameter the target never supplied -- the
    parameter itself (`ws.ble_keyboard = ble_keyboard`) or a call on it
    (`ws.svc = make(ws)`)? An unsupplied parameter passed as one optional
    argument among others (`make_webhost(..., with_sd=with_sd)`) is a lever
    the service lacks, not a service the target lacks."""
    if isinstance(value, ast.Name):
        return value.id in dead
    if isinstance(value, ast.Call):
        f = value.func
        return isinstance(f, ast.Name) and f.id in dead
    return False


def _boot_assignments(fn, dead=frozenset()):
    """{attr: lineno} for `ws.<attr> = ...` reachable on the boot path.

    Loop bodies are skipped. On the P4 the entire frame loop lives inside
    run_desktop, and its serial dev commands assign to `ws` on every keystroke;
    counting those would make "this board has a `power` command" read as "this
    board injects a service the others do not".

    Nested functions are NOT skipped: the T-Deck's `_with_sd` injection lives in
    `_before_slim`, a closure handed to build_console precisely because
    it must run between the store hookup and the cart diet. That is boot wiring in
    every sense that matters.

    An assignment built from a parameter this target left unsupplied
    (`ws.windowed_wm = wm` on a board that handed the spine no `wm`) is not this
    target's -- see _from_dead for exactly what "built from" means.
    """
    out = {}

    def walk(node, in_loop):
        for child in ast.iter_child_nodes(node):
            loop = in_loop or isinstance(node, (ast.While, ast.For,
                                                ast.AsyncFor))
            if (isinstance(child, ast.Assign) and not loop
                    and not _from_dead(child.value, dead)):
                for t in child.targets:
                    if _is_ws_attr(t):
                        out.setdefault(t.attr, child.lineno)
            walk(child, loop)

    walk(fn, False)
    return out


def _wire_supplied(fn, param_map, dead=frozenset()):
    """{attr: lineno} for services this link hands to build_console.
    SUPPLIED IS NOT INJECTED: only a value `_real` counts."""
    fname = "build_console"
    order = _params(_func(runtime_file("console.py"), fname))
    out = {}
    for n in ast.walk(fn):
        if not isinstance(n, ast.Call) or _called(n) != fname:
            continue
        supplied = {prm for prm, val in _call_args(n, order).items()
                    if _real(val, dead)}
        for attr, param in param_map.items():
            if param in supplied:
                out.setdefault(attr, n.lineno)
    return out


def injections(target):
    """{service: lineno} -- everything `target` attaches to the Workstation,
    across its whole delegation chain."""
    got = {}
    pmap = _wire_param_map()
    for _path, fn, dead in _resolved(target):
        for k, v in _boot_assignments(fn, dead).items():
            got.setdefault(k, v)
        for k, v in _wire_supplied(fn, pmap, dead).items():
            got.setdefault(k, v)
    for name in NOT_A_SERVICE:
        got.pop(name, None)
    return got


# -- the tests ----------------------------------------------------------------


def test_the_extractor_still_sees_the_wiring():
    """A parse that finds nothing would make every assertion below vacuous --
    and this file reads four sources by path, any of which can be moved."""
    pmap = _wire_param_map()
    for expect in ("make_api", "wifi", "audio_out", "runtimes", "keyboard"):
        assert expect in pmap, "build_console no longer wires %s" % expect
    for target in TARGETS:
        found = injections(target)
        assert len(found) >= 8, "%s: extraction found only %s" % (
            target, sorted(found))


@pytest.mark.parametrize("target", sorted(TARGETS))
def test_the_table_covers_every_service_for_every_target(target):
    """No blanks. A service with no row on some target is precisely the state
    the web console shipped in: undecided, and therefore absent."""
    missing = sorted(set(SERVICES) - set(WIRING[target]))
    extra = sorted(set(WIRING[target]) - set(SERVICES))
    assert not missing, "%s has no row for: %s" % (target, missing)
    assert not extra, "%s declares unknown services (add to SERVICES): %s" % (
        target, extra)


@pytest.mark.parametrize("target", sorted(TARGETS))
def test_every_absence_carries_a_reason(target):
    """A row is either INJECTED or an ARGUMENT. `None`/`False`/`""` would let a
    row be silenced without saying anything, which is the same silence the
    missing injection had."""
    for service, value in sorted(WIRING[target].items()):
        if value is INJECTED:
            continue
        assert isinstance(value, str) and value.strip(), (
            "%s/%s: an absence must carry a reason, got %r"
            % (target, service, value))


@pytest.mark.parametrize("target", sorted(TARGETS))
def test_the_target_injects_exactly_what_the_table_says(target):
    """THE PIN. Declared-present must be wired, and wired must be declared.

    A service added to one target and forgotten on another fails here, on the
    forgotten one, naming it -- instead of shipping a console that quietly
    cannot do the thing.
    """
    found = injections(target)
    declared = {s for s, v in WIRING[target].items() if v is INJECTED}
    missing = sorted(declared - set(found))
    assert not missing, (
        "%s declares these services but its wiring never attaches them: %s\n"
        "  (wired in %s -> %s)"
        % (target, missing, TARGETS[target][0], TARGETS[target][1]))
    undeclared = sorted(set(found) - set(SERVICES))
    assert not undeclared, (
        "%s attaches services the table does not know: %s\n"
        "  Add each to SERVICES and give EVERY target a row -- either INJECTED "
        "or the reason it does not have it. If it is not a service (a "
        "preference, per-frame state), say so in NOT_A_SERVICE." % (
            target, undeclared))


def test_no_absence_reason_has_quietly_gone_stale():
    """The ratchet, mirroring test_staging_closure's.

    An entry is a live asymmetry, not a pass. The moment a target starts
    injecting something its row excuses, the excuse -- and its paragraph of
    reasoning -- must be deleted rather than outliving the gap it described.
    """
    stale = []
    for target in sorted(TARGETS):
        found = injections(target)
        for service, value in sorted(WIRING[target].items()):
            if value is not INJECTED and service in found:
                stale.append("%s/%s (now wired at %s:%d)" % (
                    target, service, TARGETS[target][0], found[service]))
    assert not stale, (
        "these targets now inject a service their row excuses -- delete the "
        "excuse and set it to INJECTED:\n  %s" % "\n  ".join(stale))


def test_nothing_is_excused_as_not_a_service_without_a_reason():
    """NOT_A_SERVICE removes a name from the whole comparison, so it is the one
    place a real service could be hidden. Every entry states why it is state or
    preference rather than a backend."""
    for name, why in sorted(NOT_A_SERVICE.items()):
        assert isinstance(why, str) and why.strip(), name
        assert name not in SERVICES, (
            "%s is declared both a service and not one" % name)


def test_every_service_says_what_it_is():
    for service, what in sorted(SERVICES.items()):
        assert isinstance(what, str) and what.strip(), service


def test_the_four_boards_wire_one_service_set():
    """Since the spine, the service set is written ONCE: a board lacks a
    service only by handing the spine nothing for it, and the table's reason
    on that board names the lever it lacks. So the four boards' injected sets
    agree on everything the spine wires unconditionally, and disagree only
    where a row above says why."""
    boards = ("tdeck", "p4", "guition", "guition_p4", "elecrow_p4")
    sets = {b: set(injections(b)) for b in boards}
    common = set.intersection(*sets.values())
    for svc in sorted(set.union(*sets.values()) - common):
        for b in boards:
            if svc not in sets[b]:
                assert WIRING[b][svc] is not INJECTED, (
                    "%s lacks %s and its row does not say why" % (b, svc))
    assert {"make_api", "runtimes", "make_game_canvas", "carts_store",
            "carts_root", "wifi", "pointer", "keyboard", "updater",
            "webhost", "reboot_hook", "net", "link", "perf_capture"} <= common, (
        sorted(common))


def test_the_webhost_row_is_the_one_this_file_was_written_for():
    """The concrete regression, kept as its own assertion so a refactor of the
    machinery above cannot lose it: BOTH boards serve the web console (6084b2d),
    and neither non-board target claims to."""
    for board in ("tdeck", "p4"):
        assert WIRING[board]["webhost"] is INJECTED
        assert "webhost" in injections(board), (
            "%s stopped injecting the web console -- the Settings row is gated "
            "on `getattr(ws, 'webhost', None) is not None`, so this board now "
            "silently does not offer it" % board)


# -- the DRIVEN axis: attached is not the same as running ---------------------
#
# THE BUGS THIS HALF EXISTS TO MAKE IMPOSSIBLE (#26, fixed in ef7c915).
#
# The T-Deck's `ble_keyboard` row above read INJECTED and was true: the board
# built the driver and hung it on `ws`. Two of the three faults behind "the BLE
# keyboard does nothing on the T-Deck" were downstream of that line. Nothing
# ever called `start()`, so the Settings panel opened onto a radio that had
# never scanned; and `_poll_inputs` never called `poll()`, so even a paired
# keyboard could not have produced a keypress. Both shipped. The table said
# INJECTED and the table was right, which is exactly why it caught neither.
#
# So a service whose object has a LIFECYCLE declares it, per target, in the same
# shape: either the wiring makes the call, or it says who does, or it says why
# nobody does. An object nobody drives is a feature that is present and inert.

DRIVEN = {
    "keyboard": ("start", "poll"),
    "ble_keyboard": ("start", "poll"),
    # start() belongs to the Settings row -- injecting the webhost only makes
    # the row appear, and the row is what brings the radio up. The poll is
    # wiring: a bound socket nobody accepts on is a network fault.
    "webhost": ("poll",),
    # The radio is armed by the RUN of a multiplayer cart, not by the boot: a
    # link nobody polls hears no beacons and pairs with nobody, and a link
    # nobody starts is exactly the "present and inert" shape this table exists
    # to catch. The poll is wiring; the start is the Player's, per cart.
    "link": ("start", "poll"),
}

_VERBS = {v for verbs in DRIVEN.values() for v in verbs}

HERE = True     # the target's own wiring function makes the call

# The call is made by a function the wiring CALLS. Both halves are checked, so
# neither "the board stopped calling the helper" nor "the helper stopped making
# the call" can pass. `by` is the function of that module the wiring calls,
# where that one calls `func` (the Player's start, its run's body).
Via = collections.namedtuple("Via", "path func by", defaults=(None,))

# The call is made on DEMAND by a user action the wiring never reaches. Only
# the delegate half can be checked from here, so the reason is required and the
# ratchet below deletes it the day the target starts making the call itself.
Lazy = collections.namedtuple("Lazy", "path func why")

# The call is the KERNEL's: the wiring binds the service's object into the
# kernel loop's input stage (moy_input.loop_bind), whose C polls it every
# frame (native/moy_input/modmoy_input.c, moy_input_loop_inputs). Checked on
# both halves: the spine binds it, and the stage makes the call.
Kernel = collections.namedtuple("Kernel", "kw c_call")

_KBD = Kernel("ble", "moy_hid_frame(")

# The call is the kernel loop's TAIL (native/moy_kernel/moy_loop_board.c's
# b_tail), with no binding at all: the radio link's protocol is C
# (native/moy_play/moy_match.c), polled every frame with no crossing.
Tail = collections.namedtuple("Tail", "path func c_call")

_LINK_POLL = Tail("native/moy_kernel/moy_loop_board.c", "static void b_tail(",
                  "moy_match_kernel_poll(now);")
_SERVICE = "device/desktop_spine.py"

LIFECYCLE = {
    "tdeck": {
        # The spine's guarded start() -- TDeckKeyboard has none (the C3 is on
        # I2C0 and answers from __init__), so on this board the call is the
        # getattr saying no.
        ("keyboard", "start"): HERE,
        ("keyboard", "poll"): Kernel(None, "moy_input_board_kick();"),
        # At boot only for a keyboard picked in Settings (this board's own
        # keyboard already works); otherwise when a kid opens the picker,
        # which test_the_ble_keyboard_rows_are_the_ones_this_half_was_written_for
        # pins.
        ("ble_keyboard", "start"): HERE,
        ("ble_keyboard", "poll"): _KBD,
        ("webhost", "poll"): Via(_SERVICE, "make_service"),
        ("link", "start"): Via("runtime/run/player.py", "_make_run", "start"),
        ("link", "poll"): _LINK_POLL,
    },
    "p4": {
        ("keyboard", "start"): HERE,
        ("keyboard", "poll"): _KBD,
        ("webhost", "poll"): Via(_SERVICE, "make_service"),
        ("link", "start"): Via("runtime/run/player.py", "_make_run", "start"),
        ("link", "poll"): _LINK_POLL,
    },
    "guition": {
        ("keyboard", "start"): HERE,
        ("keyboard", "poll"): _KBD,
        ("webhost", "poll"): Via(_SERVICE, "make_service"),
        ("link", "start"): Via("runtime/run/player.py", "_make_run", "start"),
        ("link", "poll"): _LINK_POLL,
    },
    "guition_p4": {
        ("keyboard", "start"): HERE,
        ("keyboard", "poll"): _KBD,
        ("webhost", "poll"): Via(_SERVICE, "make_service"),
        ("link", "start"): Via("runtime/run/player.py", "_make_run", "start"),
        ("link", "poll"): _LINK_POLL,
    },
}


# The Elecrow P4 wires the Guition P4's services, over the same shared spine.
WIRING["elecrow_p4"] = WIRING["guition_p4"]
LIFECYCLE["elecrow_p4"] = LIFECYCLE["guition_p4"]


# -- extraction ---------------------------------------------------------------


class _Handles:
    """Which names in a module hold which Workstation service.

    Follows the shapes the wiring actually uses -- `x = ws.svc`,
    `getattr(ws, "svc", None)`, `for x in (<handles>)` and `x = helper()` where
    helper returns one -- to a fixed point, so a service reached through a
    helper (`self._bt_service()`) resolves like a direct attribute.
    Scopes are deliberately ignored: a name is a name, which can only ever make
    this MORE willing to find a call, and a found call is the thing being
    demanded.
    """

    def __init__(self, path, seed=None):
        self.tree = ast.parse(path.read_text(encoding="utf-8"),
                              filename=str(path))
        self.names = {k: set(v) for k, v in (seed or {}).items()}
        self.rets = {}
        for _ in range(5):
            if not self._pass():
                break

    def _pass(self):
        grew = False
        for n in ast.walk(self.tree):
            if (isinstance(n, ast.Assign) and len(n.targets) == 1
                    and isinstance(n.targets[0], ast.Name)):
                grew |= self._add(self.names, n.targets[0].id, self.of(n.value))
            elif (isinstance(n, (ast.For, ast.AsyncFor))
                  and isinstance(n.target, ast.Name)):
                it = n.iter
                elts = (it.elts if isinstance(it, (ast.Tuple, ast.List))
                        else [it])
                got = set()
                for e in elts:
                    got |= self.of(e)
                grew |= self._add(self.names, n.target.id, got)
            elif isinstance(n, ast.FunctionDef):
                got = set()
                for r in ast.walk(n):
                    if isinstance(r, ast.Return) and r.value is not None:
                        got |= self.of(r.value)
                grew |= self._add(self.rets, n.name, got)
        return grew

    @staticmethod
    def _add(table, key, vals):
        cur = table.setdefault(key, set())
        if not vals - cur:
            return False
        cur |= vals
        return True

    def of(self, node):
        """The services `node` can evaluate to."""
        if isinstance(node, ast.Attribute) and node.attr in SERVICES:
            return {node.attr}
        if isinstance(node, ast.Name):
            return set(self.names.get(node.id, ()))
        if isinstance(node, ast.Call):
            f = node.func
            if getattr(f, "id", None) == "getattr" and len(node.args) >= 2:
                a = node.args[1]
                if isinstance(a, ast.Constant) and a.value in SERVICES:
                    return {a.value}
            return set(self.rets.get(_called(node), ()))
        return set()

    def _roots(self, funcname, whole_module):
        """(node, per_frame) to walk: the wiring function, per_frame=False;
        for a SPINE, every other function and method in the module too, all
        per_frame -- the boot function runs once and everything else in a
        spine is a hook the loop calls."""
        root = _find(self.tree, funcname)
        assert root is not None, "no %s() to read" % funcname
        out = [(root, False)]
        if whole_module:
            for node in self.tree.body:
                if isinstance(node, ast.ClassDef):
                    out += [(m, True) for m in node.body
                            if isinstance(m, ast.FunctionDef)]
                elif isinstance(node, ast.FunctionDef) and node is not root:
                    out.append((node, True))
        return out

    def verbs(self, funcname, whole_module=False):
        """{(service, verb): per_frame} for `<handle>.<verb>()` under funcname.

        per_frame is True when the call sits in a loop or inside a nested def
        -- a frame hook, which is what `poll_inputs`/`tail` are handed to
        frame_loop.FrameLoop as. That distinction is the point: a poll() on a
        board's boot path runs once and reads, in every static sense, exactly
        like one that runs every frame.
        """
        out = {}

        def walk(node, per_frame, root):
            sub = per_frame or isinstance(node, (ast.While, ast.For,
                                                 ast.AsyncFor)) or (
                node is not root and isinstance(node, (ast.FunctionDef,
                                                       ast.Lambda)))
            for c in ast.iter_child_nodes(node):
                if (isinstance(c, ast.Call)
                        and isinstance(c.func, ast.Attribute)
                        and c.func.attr in _VERBS):
                    for svc in self.of(c.func.value):
                        key = (svc, c.func.attr)
                        out[key] = out.get(key, False) or sub
                walk(c, sub, root)

        for root, per_frame in self._roots(funcname, whole_module):
            walk(root, per_frame, root)
        return out

    def calls(self, funcname, whole_module=False):
        """Every function name called under funcname (and, for a spine, under
        its hooks)."""
        return {_called(n) for root, _pf in self._roots(funcname, whole_module)
                for n in ast.walk(root) if isinstance(n, ast.Call)}


def _chain_maps(links):
    """Per link: ({parameter: service}, {local name: {service}}).

    A link may call any link after it -- the spine calls each provider in turn
    -- so every later link is a callee, and what a caller knows is carried
    forward into the parameters it hands on.

    The first says which of a link's OWN parameters land on the Workstation as
    a service -- directly (`ws.svc = <param>`) or by being handed on, to the
    next link or to build_console, under a parameter that does. The
    second seeds that link's handles: `keyboard=keyboard` into the spine is
    the only thing that says a board's BleHidKeyboard local IS ws.keyboard,
    and without it every lifecycle call on that object reads as a call on an
    unrelated one. Resolved from the LAST link backwards.
    """
    inv = {}
    for attr, param in _wire_param_map().items():
        inv.setdefault(param, attr)
    wire = _func(runtime_file("console.py"), "build_console")
    maps = [None] * len(links)
    seeds = [None] * len(links)
    for i in range(len(links) - 1, -1, -1):
        fn = _func(*links[i])
        params = set(_params(fn))
        m, seed = {}, {}
        for n in ast.walk(fn):
            if (isinstance(n, ast.Assign) and isinstance(n.value, ast.Name)
                    and n.value.id in params):
                for t in n.targets:
                    if _is_ws_attr(t) and t.attr in SERVICES:
                        m[n.value.id] = t.attr
        callees = [(wire.name, _params(wire), inv)]
        for j in range(i + 1, len(links)):     # every later link it may call
            nfn = _func(*links[j])
            callees.append((nfn.name, _params(nfn), maps[j]))
        for n in ast.walk(fn):
            if not isinstance(n, ast.Call):
                continue
            for cname, order, cmap in callees:
                if _called(n) != cname:
                    continue
                for prm, val in _call_args(n, order).items():
                    if isinstance(val, ast.Name) and prm in cmap:
                        seed.setdefault(val.id, set()).add(cmap[prm])
                        if val.id in params:
                            m[val.id] = cmap[prm]
        maps[i], seeds[i] = m, seed
    # And forward: a name a link knows as a service is that service in the
    # parameter it is handed under (the spine's `keyboard` into a provider).
    for i in range(len(links)):
        fn = _func(*links[i])
        for j in range(i + 1, len(links)):
            nfn = _func(*links[j])
            order = _params(nfn)
            for n in ast.walk(fn):
                if not (isinstance(n, ast.Call) and _called(n) == nfn.name):
                    continue
                for prm, val in _call_args(n, order).items():
                    if isinstance(val, ast.Name) and val.id in seeds[i]:
                        seeds[j].setdefault(prm, set()).update(
                            seeds[i][val.id])
    return maps, seeds


@functools.lru_cache(maxsize=None)
def _target_handles(target):
    """[(handles, wiring function, is-a-spine)] per link of the chain."""
    links = _links(target)
    _maps, seeds = _chain_maps(links)
    return [(_Handles(path, seeds[i]), fname, i > 0)
            for i, (path, fname) in enumerate(links)]


@functools.lru_cache(maxsize=None)
def _module_handles(rel):
    return _Handles(ROOT / rel)


def _required_cells(target):
    """(service, verb) pairs this target owes a declaration for: every verb of
    every DRIVEN service its row above says it injects."""
    return {(s, v) for s in DRIVEN if WIRING[target].get(s) is INJECTED
            for v in DRIVEN[s]}


def _driven_here(target, service, verb):
    """(found, per_frame) across the target's own wiring and its spines."""
    found = per_frame = False
    for handles, fname, spine in _target_handles(target):
        got = handles.verbs(fname, whole_module=spine)
        if (service, verb) in got:
            found = True
            per_frame = per_frame or got[(service, verb)]
    return found, per_frame


def _target_calls(target):
    out = set()
    for handles, fname, spine in _target_handles(target):
        out |= handles.calls(fname, whole_module=spine)
    return out


# -- the tests ----------------------------------------------------------------


@pytest.mark.parametrize("target", sorted(TARGETS))
def test_every_driven_service_declares_its_lifecycle(target):
    """No blanks on this axis either. A board that starts injecting a keyboard
    fails here until it has said where start() and poll() happen."""
    have = set(LIFECYCLE.get(target, {}))
    need = _required_cells(target)
    assert not need - have, "%s injects but does not declare: %s" % (
        target, sorted(need - have))
    assert not have - need, (
        "%s declares a lifecycle for something it does not inject (or for a "
        "verb DRIVEN does not list): %s" % (target, sorted(have - need)))


@pytest.mark.parametrize("target", sorted(TARGETS))
def test_every_lifecycle_absence_carries_a_reason(target):
    for (service, verb), value in sorted(LIFECYCLE.get(target, {}).items()):
        if value is HERE or isinstance(value, (Via, Kernel, Tail)):
            continue
        why = value.why if isinstance(value, Lazy) else value
        assert isinstance(why, str) and why.strip(), (
            "%s/%s/%s: an absence must carry a reason, got %r"
            % (target, service, verb, value))


@pytest.mark.parametrize("target", sorted(TARGETS))
def test_the_target_drives_exactly_what_the_lifecycle_says(target):
    """THE PIN. An injected service with a lifecycle is inert until something
    calls it, and both of ef7c915's silent bugs were exactly that line missing.
    """
    for (service, verb), value in sorted(LIFECYCLE.get(target, {}).items()):
        found, per_frame = _driven_here(target, service, verb)
        if value is HERE:
            assert found, (
                "%s declares it calls %s.%s() itself and does not -- the "
                "service is attached and inert (wiring: %s -> %s)"
                % (target, service, verb, TARGETS[target][0],
                   TARGETS[target][1]))
            assert verb != "poll" or per_frame, (
                "%s calls %s.poll() on its BOOT PATH, not from a frame hook -- "
                "it runs once and then never again" % (target, service))
            continue
        if isinstance(value, Tail):
            body = (ROOT / value.path).read_text(encoding="utf-8")
            body = body[body.index(value.func):]
            assert value.c_call in body[:body.index("\n}\n")], (target, value)
            continue
        if isinstance(value, Kernel):
            spine = (ROOT / _SERVICE).read_text(encoding="utf-8")
            run = spine[spine.index("    def run(self"):spine.index("def make_service(")]
            assert "moy_input.loop_bind(" in run, target
            if value.kw is not None:
                assert "%s=%s" % (value.kw, value.kw) in run, (target, value)
            stage = (ROOT / "native" / "moy_input" / "modmoy_input.c").read_text(
                encoding="utf-8")
            stage = stage[stage.index("void moy_input_loop_inputs("):]
            assert value.c_call in stage[:stage.index("\n}\n")], (target, value)
            continue
        if isinstance(value, (Via, Lazy)):
            assert (service, verb) in _module_handles(value.path).verbs(
                value.func), (
                "%s says %s.%s() happens in %s::%s, and that function does not "
                "make the call" % (target, service, verb, value.path,
                                   value.func))
        if isinstance(value, Via):
            by = value.by or value.func
            assert by in _target_calls(target), (
                "%s delegates %s.%s() to %s and never calls it"
                % (target, service, verb, by))
            assert value.by is None or value.func in _module_handles(
                value.path).calls(value.by), "%s never calls %s" % (value.by, value.func)


def test_no_lifecycle_excuse_has_gone_stale():
    """The ratchet. A delegated or excused call that the target now makes
    itself must be re-declared HERE, not left wearing an argument that has
    stopped being true."""
    stale = []
    for target in sorted(TARGETS):
        for (service, verb), value in sorted(LIFECYCLE.get(target, {}).items()):
            if value is HERE or isinstance(value, (Via, Kernel)):
                continue
            if _driven_here(target, service, verb)[0]:
                stale.append("%s/%s/%s" % (target, service, verb))
    assert not stale, (
        "these targets now make a call their row delegates or excuses -- set "
        "the cell to HERE and delete the excuse:\n  %s" % "\n  ".join(stale))


def test_the_ble_keyboard_rows_are_the_ones_this_half_was_written_for():
    """The concrete regressions, kept as their own assertion so a refactor of
    the machinery cannot lose them: the T-Deck polls its BLE keyboard EVERY
    FRAME, and something really does start it."""
    assert LIFECYCLE["tdeck"][("ble_keyboard", "poll")] == _KBD
    spine = (ROOT / _SERVICE).read_text(encoding="utf-8")
    assert 'getattr(ws, "ble_keyboard", None)' in spine, (
        "the T-Deck stopped binding ws.ble_keyboard into the kernel's input "
        "stage -- a paired keyboard cannot produce a keypress (#26)")
    # Settings reaches the service through its bt role, whose server
    # (runtime/shell/shell_servers.py's BtServer) hands out the keyboard.
    served = _module_handles("runtime/shell/shell_servers.py").rets.get("keyboard", set())
    assert "ble_keyboard" in served, "the bt role no longer hands out ws.ble_keyboard"
    settings = _module_handles("runtime/system/settings_layer.py")
    settings.rets["keyboard"] = set(served)
    while settings._pass():
        pass
    assert ("ble_keyboard", "start") in settings.verbs("_bt_open"), (
        "nothing calls ble_keyboard.start() on the T-Deck -- the Bluetooth "
        "panel opens onto a radio that has never scanned (#26)")
