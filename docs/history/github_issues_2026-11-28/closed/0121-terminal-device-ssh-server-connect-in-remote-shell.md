# #121 — Terminal: device SSH *server* (connect-in) — remote shell INTO the console (R&D)

- **State:** CLOSED
- **Labels:** build:device
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-11-11
- **Closed:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/121

## Description

Sub-issue of #114. The **inverse of #119**: that issue is the device as an SSH *client* (connect **out** to your real boxes); this one is the device as an SSH *server* — you **ssh in** to the Moybyte console from a laptop/phone and get its shell (the #115 dispatcher), a Python REPL, and file access over WiFi. A new **remote-access** method, alongside the existing web view (#41/#100).

## "Is it even possible?" — honest assessment

Possible, but genuine R&D — same bucket as the #119 client:

- **No mature MicroPython SSH *server*.** SSH needs a full crypto handshake (kex, ciphers, MAC, host-key auth) plus a channel that behaves like a pty.
- **The primitives already exist on the device.** ESP-IDF ships **mbedTLS** (the same stack TLS/HTTPS use) and the ESP32 has hardware AES/SHA — so the crypto isn't the blocker; a server *implementation* is.
- **Realistic implementation paths** (mirrors #119's analysis):
  1. **Native module over a C SSH lib** (wolfSSH, or libssh trimmed) on top of mbedTLS — vendored like `moy_lua`/`moy_dsi`, with Python driving the session channel into the dispatcher (#115). Most robust; most work.
  2. **Pure-Python SSH server** — likely too RAM/CPU-heavy on the S3; plausibly OK on the **P4** (32 MB PSRAM), which is #114's go-forward target anyway.

## Cheaper alternatives that deliver most of the value

If the goal is "remote shell into the device," these are far more tractable and mostly reuse what's built:

- **WebREPL** — MicroPython's built-in WebSocket REPL + file transfer. Works today; password-gated but no transport crypto.
- **Telnet server** — trivial, unencrypted; LAN-only.
- **Web-terminal** — expose the terminal app's cell-grid over the **existing web transport** (`moy_webserver.py` #41, and #116's "web-view browser terminal" stretch): a browser terminal into the device with zero new networking. **Likely the best value** — it rides the draw-command WebSocket we already ship.

## Recommendation
Ship the **web-terminal** first (tractable, reuses #41/#116). Treat a real **SSH server** as the aspirational *secure* path — P4-tier, native-module R&D. SSH's real advantage over WebREPL/telnet is **encryption + key auth on untrusted networks**, so if secure remote access is the actual requirement, that's the argument for real SSH (or at least WSS/TLS in front of the web-terminal).

## Dependencies / relations
- Depends on the terminal foundation **#115** (the shell it exposes).
- Pairs with **#119** (client / connect-out) and **#116** (host pty).
- **#120 (capability gate) is a hard prerequisite for shipping** — a remote-reachable shell must be sandboxed and auth-gated before it's exposed.

## Done when
- A transport decision is recorded (SSH server vs WebREPL vs web-terminal), and
- a spike proves a remote client can reach the dispatcher and run an `os` builtin + the `python` REPL, auth-gated.

## Comments (1)

### nikola-j — 2026-11-11

Landed: SSH serves the console's shell with password or key sign-in, mDNS, and SFTP/scp (dc45bf165, d4a49cc69, c95525b4e, 36708fbae). The web terminal is the browser's path to the same shell.
