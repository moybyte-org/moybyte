# #119 — Terminal: device SSH client (connect-out) — R&D

- **State:** OPEN
- **Labels:** build:device
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-07-23
- **URL:** https://github.com/moybyte-org/moybyte/issues/119

## Description

Sub-issue of #114. **Depends on the terminal app foundation #115** (and pairs with the device shell / #118).

## Scope (the hard one — genuine R&D)

The device can't run the real `ssh` binary (MicroPython/ESP32: no pty, no subprocess). But over the P4's WiFi it can be an **ssh *client*** — connect *out* to a real box where bash/vim/tmux/top live. This is arguably the "pocket workstation" killer feature: a 7″ SSH terminal into your real machines. **On the host, real `ssh` comes free via tier-2 #116** — this issue is purely the on-device path.

## Why it's R&D, not a free ride
No mature MicroPython SSH client exists. Realistic options to evaluate (see the epic #114 research comment):
- A pure-Python SSH2 implementation ported/trimmed to MicroPython (memory + crypto perf are the risks).
- A **native module over mbedTLS** (already in ESP-IDF) doing the transport/crypto, Python driving the channel — mirrors how `moy_lua`/`moy_dsi` vendor native code.
- Leaning on the WiFi C6 / any ESP-IDF component that provides SSH.

Once a byte-stream channel exists, it plugs into the terminal like any other command (`ssh user@host`) — the remote's VT output renders on our cell grid (the device side needs a **small VT parser**, since unlike the host tier-2 there's no `pyte`; scope it to what an interactive remote shell emits).

## Open dependency
Needs a device-side VT/ANSI renderer (lightweight) — coordinate with #118's cell-grid work.

## Done when
- The P4 opens an interactive SSH session to a real server and you can run remote commands / an editor over it.
