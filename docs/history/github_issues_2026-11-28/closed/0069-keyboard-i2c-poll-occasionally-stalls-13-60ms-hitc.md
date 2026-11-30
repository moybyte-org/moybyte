# #69 — Keyboard I2C poll occasionally stalls 13–60ms (HITCH kbd= spikes, raw game mode)

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-07-04
- **Updated:** 2026-09-24
- **Closed:** 2026-07-05
- **URL:** https://github.com/moybyte-org/moybyte/issues/69

## Description

The #66 HITCH logger's `kbd=` column (times `TDeckKeyboard.poll()`) shows occasional spikes on hardware: usually `kbd=1-3ms`, but during Battle City play (raw-matrix game mode) repeatedly `kbd=13`, sometimes `kbd=23/25/43/48/60/62` — a real 13–60ms I2C stall inside the input poll, often coinciding with `inp=` (touch, same bus?) spikes.

Observed 2026-07-03/04 across multiple sessions; frequency roughly a few per minute during button-mashing play; not tied to the perf levers (present before and after). Suspects, unverified:

- the keyboard C3's own firmware busy-scanning and clock-stretching/NAKing while our raw-matrix read (`0x03` mode) is in flight
- I2C timeout/retry behaviour in `machine.I2C` when the peripheral stretches
- bus contention with the GT911 touch reads (same I2C bus)

Diagnosis path: HITCH already names it (`kbd=`); add a max-latency counter per session to size it, then scope the I2C transactions. A 60ms input poll is a felt hiccup at 30fps even with everything else smooth.

Related: #66 (ledger — "remaining known frame spikes"); keyboard raw-mode background in CLAUDE.md and #31.

## Comments (10)

### nikola-j — 2026-07-04

## Scoped code-side (no T-Deck today) — instrumentation + a prime suspect landed

**Bus-level analysis:**
- The GT911 touch and the keyboard C3 share **I2C(0) scl=8/sda=18 @400kHz** — `run_desktop` even hands the keyboard's I2C object to `Touch`. That alone explains the coinciding `inp=` spikes: a kbd clock-stretch stalls the touch read behind it on the same bus.
- **Prime suspect for the 13–60ms ceiling**: MicroPython's esp32 `machine.I2C` default clock-stretch `timeout` is **50000µs**. A 5-byte raw-matrix read at 400kHz is ~135µs nominal, so ms-scale reads mean the C3 is stretching SCL (its firmware busy-scanning the matrix while our read is in flight) and the master politely waits up to 50ms — the observed 43/48/60ms maxima sit right at that ceiling + retry overhead.

**Landed (working tree):**
- `TDeckKeyboard._timed_read` + per-session counters (n / max µs + mode / >5ms / >20ms) — every transaction, not just the ones inside >80ms HITCH frames. Same counters on `Touch.read_raw` (whole 1–3-transaction span).
- New ~3s diag line: `I2CSTAT kbd(n= max= raw >5= >20=) touch(n= max= >5= >20=)` behind perf_capture.
- `TDeckKeyboard.I2C_TIMEOUT_US` knob (default None = driver 50ms): setting e.g. 5000 caps a stretch at 5ms — the read fails cleanly (caught → empty buttons for one frame) instead of a felt 60ms input freeze. Governs the shared bus (touch reuses the object).

**Next hardware session protocol:** play Battle City ~5min, read I2CSTAT (sizes frequency + worst case, and whether touch stalls independently of kbd). If maxima hug ~50ms → set `I2C_TIMEOUT_US=5000` and re-play: hitches should turn into rare single-frame input drops. If touch also stalls alone → bus-level (pull-ups/contention), different fix. Keyboard-C3-firmware-side fix (don't stretch in raw mode) is the deep option — we build that firmware (`firmware/lilygo_t_deck_plus_reference/examples/Keyboard_ESP32C3`).

### nikola-j — 2026-07-04

## Sized on hardware (2026-07-04 late log, first I2CSTAT session)

- **Launcher idle: clean** — kbd/touch max ~0.3–1.3ms over thousands of reads. The stalls are play-correlated (raw mode + audio + SD flushes active).
- **During Battle City play, BOTH peripherals stall:** kbd max **59.8ms** (session 1) / 21.6ms (session 2), >5ms ≈ 19 per ~1900 reads, >20ms 3–5 per session; GT911 touch max **41ms**, >20ms up to 5. Sometimes back-to-back in one frame (HITCH `kbd=63 inp=62`) — shared-bus coupling is real.
- Maxima hugging ~50–60ms fit the machine.I2C 50ms clock-stretch default; the touch stalling independently says the C3 isn't the only actor (or it wedges the bus for the following GT911 transaction).

**Next hardware session:** set `TDeckKeyboard.I2C_TIMEOUT_US = 5000`, play 5min Battle City, compare I2CSTAT (expect max ≈5ms, stalls → single-frame input drops) and feel. If touch >20ms stalls persist with the cap, the problem is bus-level, not timeout policy.

### nikola-j — 2026-07-04

## A/B armed in the current build (f25a103): I2C_TIMEOUT_US = 5000

The clock-stretch cap is ON: a kbd/touch stall now surfaces as a ≤5ms failed read — caught, one frame of empty buttons — instead of a felt 13–60ms input freeze. `TDeckKeyboard.I2C_TIMEOUT_US = None` reverts to the driver's 50ms default.

**Flash-session checks:** (1) I2CSTAT max should pin at ≈5ms for both peripherals; (2) count >5ms events — if frequency is unchanged (just capped), the C3 stretch story holds; (3) input FEEL during Battle City button-mashing — the occasional dropped frame should be imperceptible vs the old freezes; (4) if touch still logs >20ms with the cap, the stall is bus-level (SDA/SCL held), not timeout policy — next stop is scoping the bus or the C3 keyboard firmware (it's ours: firmware/lilygo_t_deck_plus_reference/examples/Keyboard_ESP32C3).

### nikola-j — 2026-07-04

## Semantics hardening before the A/B (a6f0b3c): a capped stall = one STALE frame, nothing dropped, keyboard never dies

Owner asked the right question ("can the keyboard now drop commands?") and the audit found two real problems with the naive cap:

1. **The old error path would have KILLED the keyboard**: any read exception set `available=False` for the session, and with the 5ms cap a stall *raises* — at the measured rate (~19/1900 reads) the keyboard would go dead within a minute of play. Now only **10 consecutive** failures (a genuinely absent/wedged keyboard) disable it; any success resets the run.
2. **Returning empty buttons on a failed read would fake input**: held → (stall reads as released) → held again = a phantom `btnp()` press edge — double-jump/double-shot. Now a failed raw read **holds the last good matrix state** for that frame.

Net semantics with the cap ON: raw/game mode never drops a command — worst case the input state is one frame (~33ms) stale, which is ordinary input latency, vs the old behaviour where the whole console froze 13–60ms. ASCII/editor typing: a capped stall delays (almost certainly doesn't lose — the byte stays queued on the C3) a keystroke by one poll; note all observed stalls were raw-mode during play anyway. `stat_timeouts` counts every capped stall so I2CSTAT will show exactly how often the cap fires. Spike test drives the flaky-bus scenario end to end.

### nikola-j — 2026-07-04

## A/B result (2026-07-04 night flash): the timeout cap DID NOT ENGAGE — re-scoping

With `I2C_TIMEOUT_US = 5000` live: **to=0 for the whole session** while the stalls continued — kbd max 39–41ms (raw, >20ms ×10), touch max **61.5ms** (>20ms ×5), plus HITCH kbd=58/63 frames. Every stalled read COMPLETED (they're in n=/max=, not to=), so the 40–60ms is spent inside a transaction the driver considers successful.

Conclusion: this is **not master-honored clock stretching capped by machine.I2C's `timeout`**. Either the lvgl_micropython/esp32 port doesn't plumb the kwarg to the S3's hardware stretch limit (which is itself clamped low — worth reading `machine_i2c.c`), or the time is spent elsewhere in the IDF driver (bus held by the C3 between bytes / driver-level waits that the stretch timeout doesn't cover).

Next steps, in order:
1. **Read the port's `machine_i2c.c`** — what does `timeout=` actually program on esp32-s3, and what's the hw cap? (Host-side task, no device needed.)
2. If the kwarg is a no-op for this stall class: instrument inside the read (esp_timer around `i2c_master_cmd_begin` vs the Python span) or scope SDA/SCL to see who holds the bus for 40ms.
3. The C3 keyboard firmware is ours (`firmware/lilygo_t_deck_plus_reference/examples/Keyboard_ESP32C3`) — if its main loop disables interrupts / busy-scans while our read is in flight, fixing the SLAVE is the real cure.

Keeping the knob + the stall-resilience hardening (hold-last-state + consecutive-failure disable + `to=` counter) — they're correct regardless of mechanism. These stalls are now the last FELT defect during play (#66 queue #1).

### nikola-j — 2026-07-04

## ROOT CAUSE NAILED (source + XIAO register probe, e58b49b) — and a testable fix knob

**Why the 5ms cap did nothing:** our build uses the LEGACY esp32 i2c driver (`MICROPY_HW_ESP_NEW_I2C_DRIVER=0`), where `machine.I2C(timeout=)` programs only the S3's **per-clock-stretch-EVENT** hardware register — an exponential (`reg = ceil(log2(us × 40MHz))`): 5000µs → 2¹⁸/40MHz = **6.55ms per event**; the default 50000µs → **52.4ms** (the exact ceiling the first I2CSTAT session showed!). The transaction itself waits a hardcoded `100ms × (1+len)` — `// TODO proper timeout` in machine_i2c.c. So a slave that stretches MANY times below the per-event cap stalls a read arbitrarily long and it completes "successfully": the C3's keyboard firmware (bit-banged slave) can stretch after every bit — 45+ opportunities in a 5-byte read, 39ms/45 ≈ 0.9ms per event. That is byte-for-byte the observed signature: **to=0, max 39–61ms**.

**XIAO confirmation** (same firmware family, `ESP32_GENERIC_S3-SPIRAM_OCT`): TO_REG reads `0x35`/`0x32`/`0x2c` (exp 21/18/12) for timeout=50000/5000/100µs — the kwarg IS plumbed, exactly as computed. Per-event capping structurally cannot bound the total.

**Fix candidate shipped (default OFF):** `MOYBYTE_I2C_NEW_DRIVER=1 make firmware-build-…` patches the port onto esp-idf's NEW `i2c_master` driver, where `timeout` is the **per-transaction** cap (`i2c_master_receive(dev, buf, len, timeout_ms)`) — a stall becomes a ≤5ms ETIMEDOUT that the input layer already absorbs as one held-state frame. Marker-guarded apply/revert toggle; **both flavors compile clean** back-to-back. UNVERIFIED on T-Deck.

**Next hardware session:** flash the `MOYBYTE_I2C_NEW_DRIVER=1` build, play 5min Battle City: expect I2CSTAT `to=` to start counting (capped stalls), max ≈ 5ms, kbd= HITCH columns gone, input feel unchanged-or-better. If the new driver misbehaves anywhere (touch init, probe semantics), default build reverts cleanly.

**Fallback ladder if the knob disappoints:** (a) core-1 input-poller task (the #49 audio pattern — any stall becomes invisible to frame pacing regardless of driver), (b) fix the SLAVE: the C3 keyboard firmware is ours; serving reads from a prepared ISR buffer would stop the stretching at the source.

### nikola-j — 2026-07-05

## A/B RESULT: the new i2c_master driver BREAKS the T-Deck bus at boot — knob parked, plan revised

Owner flash (2026-07-05): `keyboard unavailable: ENODEV`, `GT911 not found on I2C0`, zero input — both peripherals NACK under the new driver while the identical bus works on the legacy one. The port's new-driver init already sets `flags.enable_internal_pullup`, so it's not the classic pullup gap. Notable difference in the port's code: the new path calls `i2c_master_probe()` before EVERY transfer (fixed 100kHz probe), and the image may mix legacy-driver users elsewhere (lvgl_micropython components) with the new bus — either could kill enumeration. Not root-caused tonight; the build knob stays (default OFF) with a DO-NOT-USE warning until someone scopes it.

**Revised plan, in order:**
1. **Core-1 input poller task** (the #49 audio-task pattern): poll kbd+touch from a FreeRTOS task on core 1, main loop reads shared state — a 40ms stall becomes invisible to frame pacing *regardless of driver mechanics*. This is now the primary fix: it also covers the GT911's independent stalls, needs no esp-idf surgery, and the core-1 task infrastructure already exists (moy_audio).
2. **C3 keyboard firmware fix** (root cause, our firmware): serve I2C reads from a prepared ISR buffer so the slave never stretches mid-read.
3. (parked) root-cause the new-driver bus death — only worth it if 1+2 disappoint.

Interim state on the reverted image: stalls remain but cost one held-input frame (the resilience layer) — felt as occasional 20–60ms of frozen input during heavy mashing, no freezes, no dead keyboard.

### nikola-j — 2026-07-05

## Fixed and confirmed on hardware (2026-07-05 flash): input-poller thread + I2C GIL-release patch

Flashed the core-1 input-poller build (`moybyte.input.InputPoller`, #69 revised plan: poll kbd+touch off the render loop on a dedicated thread, unblocked by a new `esp32_i2c_gil_release.patch` that frees the GIL across the legacy driver's blocking `i2c_master_cmd_begin`) and played Letter Blitz for several minutes with `perf_capture` on.

**Result — kbd is isolated from the frame loop:**
- `I2CSTAT kbd(n=8631 max=167.7ms ... to=0)` — the underlying C3 clock-stretch stalls are still happening (max climbed 22ms→167ms over the session, matching the earlier ceiling story), and **still complete without hitting the `I2C_TIMEOUT_US` cap** (`to=0` the whole session, same "the timeout kwarg doesn't engage" finding as the last comment).
- But every `HITCH` line's `kbd=` column stays **0-1ms** for the entire session, including in the same windows I2CSTAT shows a fresh max. The 40-170ms stall is real and happening on the poller thread — it just never touches the render thread anymore.

This closes the loop on the keyboard side: the root cause (legacy `machine.I2C` `timeout=` only caps a single stretch *event*, not the transaction, so it never engaged) doesn't need fixing anymore — it's moot once the stall is off the hot path. `HITCH kbd=` staying pinned at 0 with I2CSTAT maxima climbing into the hundreds of ms is exactly the isolation signature.

**Not fixed by this**, and now clearly its own problem, not a shared-bus side effect of the keyboard: GT911 touch stalls up to **1.35 seconds**, present from the very first sample and never bounded the way kbd's now is. Spinning that out into a new issue rather than scope-creeping this one, since the keyboard-specific goal here is done. Closing.

### nikola-j — 2026-07-05

Keyboard side confirmed fixed on hardware (see comment above) -- input-poller thread + I2C GIL-release patch isolate the stall from the render loop. Touch (GT911) is not fixed by this and is a distinct problem; continuing there in a new issue.

### nikola-j — 2026-09-24

## The poller thread was being STARVED by the frame loop, not stalled by the bus (dev `f375f2e`)

Three T-Deck symptoms after a week away from glass — keys that registered late and then read as held for seconds, Settings that would not step, and a Brick Siege match in which the T-Deck's tank never moved and its hold-to-exit never landed until the P4 left — were one fault in this thread's pacing.

The thread runs only while the frame loop has let go of the GIL. It slept 12 ms between passes, and on this port a `sleep_ms` re-takes the GIL every FreeRTOS tick to service pending callbacks: a dozen handoffs per pass, each granted only when the frame loop blocked. With the keyboard read wrapped in a counter on glass (2026-09-23):

| state | passes/s before | after |
|---|---|---|
| desk | 59 | 61 |
| Sakura (paced 30) | 30 | 70 |
| Star Catcher (free) | 61 | 61 |
| Brick Siege (free, 55 fps) | 2–39 | 54–58 |
| Brick Siege lockstep match with the P4 | — | 42–44 |

Zero I2C timeouts throughout: starved, not stalled. A key read twice a second is a key HELD for the seconds between, and lockstep ships that stale mask every tick — which is also why the 700 ms hold-to-exit never accumulated.

**Fix:** the thread blocks on a lock the frame loop releases once a frame (`InputPoller.kick()`) and then yields to (`sleep_ms(0)`, the port's GIL release + `taskYIELD`), with one more yield after present so the pass finishes inside its own frame — two explicit handoffs instead of twelve implicit ones. Verified on glass: T-Deck suite 15/15; a match with the P4 in which a 2.5 s synthetic home hold took the T-Deck out while the P4 played on and dropped its session four seconds later (T_BYE is still receive-only, as netplay_v1 §3 says); Settings stepping one row per synthetic press with the scroll following, so #113's fling is not involved.

The starvation predates this week's tree; this week's faster frame (flush ISR in IRAM, the map cache, the allocator hints) is what made a free-running frame stop blocking at all. `.claude/rules/boards.md` carries the constraint beside the poller: both halves of the per-frame handoff are load-bearing, and a faster frame makes them more necessary, not less.

---
_Generated by [Claude Code](https://claude.ai/code)_
