# #68 — Kid mode: gate the diagnostics that cost frames (30s forced GC sample, 20s diag→SD write)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-07-04
- **Updated:** 2026-07-04
- **Closed:** 2026-07-04
- **URL:** https://github.com/moybyte-org/moybyte/issues/68

## Description

With the #66 levers landed, the ONLY remaining scheduled frame spikes during play are our own diagnostics (both named by the HITCH logger, hardware-measured 2026-07-04):

- the **30s forced GC diag sample** (`_diag_gc`, 1-in-10 samples): ~130–230ms including the collect + serial prints — `HITCH ... diag=163-259`
- the **20s in-cart diag→SD flush** (`_diag_flush`): ~115–145ms — `HITCH ... sdflush=114-145`

Both exist so "play → reboot → read diag.log" yields offline timings; a kid playing doesn't need them. Proposal:

- [ ] A single `diag_live` gate (Settings toggle or auto: ON when USB/serial was active at boot, OFF otherwise) — kid-mode default OFF
- [ ] With it OFF: no forced GC samples, diag ring still collected in RAM but SD-flushed only on cart exit / crash / shutdown (crash paths already flush immediately — keep that)
- [ ] PERF/DRAWBRK/HITCH lines still computed cheaply (they're µs) but not printed
- [ ] Verify: a full play session with kid-mode ON shows zero HITCH-worthy frames on Sakura/Sky Run

Post-REPR_C the implicit-GC hitch is gone (#66), so after this issue the device's frame pacing during play should be entirely cart-determined.

Related: #66 (ledger — "remaining known frame spikes"), #63 (closed tracking issue).

## Comments (2)

### nikola-j — 2026-07-04

## Built (f25a103) — Settings → PERF DIAG, awaiting flash

Implemented as a persisted Settings toggle (the issue's `diag_live` gate; USB-at-boot auto-detect had no reliable MicroPython signal, and a toggle beats magic):

- **Settings → PERF DIAG** row (ON/OFF; tap or A flips it), persisted in system.json, applied live (`ws.diag_live`, read by run_desktop each cycle — no reboot). **Default OFF = kid mode.**
- OFF: no 30s forced GC sample, no periodic diag→SD write, live serial echo hushed (`diag.ECHO_LIVE` follows the toggle; boot lines still echo). The RAM ring keeps collecting every line (µs-cheap).
- The ring reaches SD anyway on **crash (unchanged, immediate)** and now on **cart exit** (one write, off the play path) — so "play → crash/exit → read diag.log" works in kid mode.
- ON: exactly today's behaviour (3s samples echoed, 20s/5s SD cadence, forced GC sample).

Checklist status: gate ✅ (Settings toggle), SD-flush-on-exit/crash ✅, lines-computed-not-printed ✅ (ring yes / echo no), zero-HITCH play session ⏳ **needs the flash** — with PERF DIAG off there should be no engine-caused HITCH-worthy frames at all; note HITCH lines land in the ring silently, so check diag.log after, not live serial.

One coupling to know: **measurement sessions now need PERF DIAG = ON first** (noted in #66's how-to-measure).

### nikola-j — 2026-07-04

Hardware-verified (2026-07-04/05 owner session) and closing: with PERF DIAG off, the two targets of this issue are structurally gone during play — no 30s forced GC sample, no periodic diag→SD write — and the serial echo is hushed (Phase B showed only plain print lines, as designed). The ring still persisted on cart exit + crash paths, so diag.log survives kid mode. Settings → PERF DIAG ON restores full measurement behaviour (noted in #66 how-to-measure).

The remaining hitches a player can feel are NOT this issue's scope: the #69 kbd/touch I2C stalls (13–60ms, still live — see the re-scope there) and cart-level render spikes (a game's own heavy frames). Frame pacing during play is otherwise cart-determined, which is what this issue asked for.
