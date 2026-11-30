# #254 — The browser console's hardware: the person's from the browser, the world's from the board

- **State:** OPEN
- **Labels:** maturity:idea, area:hardware, area:audio, area:webview
- **Author:** nikola-j
- **Created:** 2026-11-07
- **Updated:** 2026-11-24
- **URL:** https://github.com/moybyte-org/moybyte/issues/254

## Description

**Logged 2026-11-07 (owner); reshaped 2026-11-24 (owner).** This issue tracks which hardware a browser console uses: the browser's, or its board's.

## The rule (owner, 2026-11-24)

The browser console is the console's screen, keys and speaker. So a device comes from where its user is:

- **What faces the person comes from the browser:** the display; touch, keyboard and mouse; a gamepad held at the browser; the sound of what the person is using in the page; the clipboard; and picking or saving a file.
- **What faces the world comes from the board,** over the page's live socket (#256): pins, I2C, SPI, UART (GPS, a MIDI wire), ESP-NOW, LoRa, BLE devices near the board, Wi-Fi, the board's mic, camera and sensors, its battery and brightness, and its storage. An app asks for the same lease or `class` row it asks a console for, and the board serves it. A board without the device answers `None` (`docs/os_2026-11/hardware.md`, "Absence"). The browser never stands in for missing world hardware.
- **A service's output stays with the service.** When a window is a remote for a service on the board, the board's hardware does the work and the page shows controls. Music is the example (#256, "Music").

This keeps the browser and the boards from diverging (owner, 2026-10-20): one app runs on both, with the same leases.

## A secure context settles most browser devices

A page a board serves is plain HTTP (2026-11-07: no HTTPS), and the browser's mic, camera, Web Serial, WebUSB, Web Bluetooth and Web MIDI all need a secure context. So they do not exist in the board console, and they are not rows here. Only the project site's player (site mode, HTTPS) could reach them, and they stay out until someone asks. The Gamepad API needs one too in Firefox, whose `getGamepads()` answers none over plain HTTP, so a pad held at a board-served page may not appear there; the site (HTTPS) and localhost see it.

## The browser's rows

| what | browser | state |
|---|---|---|
| display, touch, keys, mouse | the page | done |
| sound of the page's carts and apps | one AudioWorklet ring | done for carts; Music's own in #251 |
| clipboard, pick a file, save a file | page controls (a grant needs a real click, `.claude/rules/web.md`) | done |
| clock | the machine's clock | done |
| HTTP | the page's `fetch`, CORS-bound | done |
| gamepad | the Gamepad API, polled each frame into the boards' button table from its own `gamepad` source, declared as the `pad` input while one is connected (`.claude/rules/web.md`) | done (2026-11-24) |

The world-facing rows, each served by the board over the live socket, are in #256.

## Comments (1)

### nikola-j — 2026-11-18

**Added 2026-11-18 (owner):** two rows join this issue's scope.
- **Gamepads and local multiplayer in the browser console.** Two players on one keyboard (WASD and arrows), and gamepads through the Gamepad API, which works over plain HTTP too. Today `players()` stays 1 in the browser.
- **ESP-NOW relayed through a Zero**, so a browser console served by a Zero can join a board's radio match. This goes with the Zero hardware work. The same bridge pattern as the Zero's pins carries LoRa (the XIAO's Wio-SX1262), which a cart such as moymesh needs from a Zero's page.

Cross-tier cart work is #261.
