# #255 — A shared clipboard between the browser console and the boards

- **State:** OPEN
- **Labels:** maturity:idea, area:input, area:webview
- **Author:** nikola-j
- **Created:** 2026-11-10
- **Updated:** 2026-11-10
- **URL:** https://github.com/moybyte-org/moybyte/issues/255

## Description

An idea (owner, 2026-11-10): a shared clipboard between the browser console and the boards, like Apple's Universal Clipboard. Copy on the PC or phone, paste on the console, and the other way round.

## Why
Some text is too long to type on a T-Deck or with on-screen keys: a Meshtastic channel link (`meshtastic.org/e/#…`, ~60 random characters), a WiFi password, a URL. Today the only route onto a board's clipboard from outside is a round trip through a synced note and Notes' Copy (Moy Mesh design, tile 30).

## What exists
- The console clipboard: the `clipboard` permission, 4 KiB of text, `clipboard.text()`/`kind()` (`docs/app_api_v1.md` §5).
- The browser console's sync to a board (the §3.4 sync RPC), which carries `system/settings` and files but not the clipboard.

## How the browser side could work, within what browsers allow
- **Into the console:** the page receives a `paste` event (Ctrl+V / long-press Paste) with `clipboardData`. That needs no permission prompt, since it's a user gesture on the page. `navigator.clipboard.readText()` is the prompt-gated route, Chrome only, and best avoided.
- **Out of the console:** `navigator.clipboard.writeText()` from a user action (a Copy button, or the console's own Copy), on a secure context (https or localhost).
- **Between the page and a board:** the sync channel carries one small clipboard record (text and kind), newest wins, each way.

## Open questions
- Is it opt-in per board, and is it on in kid mode?
- Clipboard text can be secrets (passwords), so: does the record expire, and is it never persisted to the card?
- Should board to board (ESP-NOW/LAN) share it too, like Universal Clipboard across devices?

## Comments (1)

### nikola-j — 2026-11-10

## The page a board serves, and what a clipboard would ride on

**Transport.** A board-served console (`http://<name>.local`) talks to the board through the sign-in's sealed sessions: the browser pairs by the board's QR, every request and answer is AES-GCM sealed, and a paired page refuses an unsealed answer (`docs/os_2026-11/system.md` §3, `native/moy_net/moy_seal.h`). A clipboard record riding the sync would be sealed in transit like everything else, which matters because clipboard text can be a password.

**Browser APIs.** The `paste` and `copy` events (Ctrl+V / Ctrl+C on the page) work on a plain-HTTP page. `navigator.clipboard` needs a secure context (https or localhost), so a board-served page can't use it. The design uses the events.

**Injection.** Pasted text is not an injection risk to the page: the console draws into a canvas, and pasted bytes go into the console's memory, never into the DOM.

**The weak spot: the page's own code arrives over plain HTTP.** The messages are sealed, but the JS and WASM doing the sealing are not integrity-protected, so someone in control of the LAN could serve a modified page at load time. That's low risk on a home network, and real on shared or public WiFi. The GitHub Pages console is https, but it is the browser-only mode with no board behind it.

Ways to close it, not decided:
- At pairing, the browser records a hash of the board's page bundle (the bundle rides the firmware, so it changes only with an update), and a later load checks itself against it. A Service Worker that serves the pinned bundle from cache is the usual vehicle; a firmware update re-pins through the sealed channel.
- HTTPS from the board. There's no trusted certificate for `.local`, so it would need a self-signed certificate pinned at pairing, which browsers make awkward.
