# #264 — Crash report as a QR code on the stop card

- **State:** CLOSED
- **Labels:** maturity:idea, area:tooling, area:player
- **Author:** nikola-j
- **Created:** 2026-11-18
- **Updated:** 2026-11-27
- **Closed:** 2026-11-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/264

## Description

A console with no network can still get a crash to its cart's maker: the stop card draws the crash as a QR code, and a phone carries it off. Nothing leaves the console unless someone scans it.

## What

- **The stop card** gains a "Tell its maker" row (next to Details). It draws a QR code of a URL on the project site, `…/crash#<payload>`. The payload holds:
  - board, firmware version, cart id and cart version;
  - error kind and message (truncated);
  - the top few `file:line` frames.
- **The site's crash page** decodes the fragment client-side, shows it readably, and offers a pre-filled issue on the cart's repo (moybyte-org/carts, or the maker's own repo from the manifest).
- **The encoder:** `runtime/system/moy_qr.py` stops at version 4 (78 bytes at L). The payload needs about version 10 (271 bytes at L), which means adding the multi-block interleave the module deliberately leaves out today. Guard it with a test against a reference decoder.
  - Size: version 10 is 57 modules plus the quiet zone, about 65 modules. At 3 px per module that is about 195 px, which fits the T-Deck's 240 px height.

## Later, same mechanism

- **A reset after a C panic or watchdog:** the next boot offers the reset reason and the last frames from the core dump summary as a QR code.
- **Sharing a store cart:** a QR code for the cart's page or link.

## Not for

Saves and carts themselves (kilobytes to megabytes): those stay with sync, backup and the store.

Prior art: Tactility shows a crash QR code.

## Comments (1)

### nikola-j — 2026-11-27

Folded into #353, the one checklist of small fixes (owner, 2026-11-27). What's left of this issue is its item there.
