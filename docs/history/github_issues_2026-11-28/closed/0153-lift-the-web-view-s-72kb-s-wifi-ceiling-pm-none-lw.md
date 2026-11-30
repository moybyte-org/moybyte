# #153 — Lift the web view's ~72KB/s WiFi ceiling: PM_NONE + lwIP/WiFi buffer tuning (measure first)

- **State:** CLOSED
- **Labels:** area:multiplayer, maturity:idea, build:device
- **Author:** nikola-j
- **Created:** 2026-07-24
- **Updated:** 2026-08-17
- **Closed:** 2026-08-17
- **URL:** https://github.com/moybyte-org/moybyte/issues/153

## Description

## Claim

The device web view's **~72KB/s WiFi ceiling (#41) is almost certainly not a hardware limit** — the S3's radio does tens of Mbps (ESP-IDF iperf: 2.5+ MB/s TCP), so 72KB/s is ~2% of the radio's capability. It's most likely configuration, with three suspects in order of expected impact:

## 1. WiFi power save is on (likely dominant — one line)

`device_wifi.py` never calls `wlan.config(pm=...)`, so the WLAN runs MicroPython's **default power-save mode** (modem sleep). Its signature is exactly ours: throughput capped ~50–100KB/s + 100–300ms latency spikes, because the radio naps between DTIM beacons.

- Fix: `wlan.config(pm=network.WLAN.PM_NONE)` — typically restores throughput by an order of magnitude+.
- Cost: radio power draw. The web view is an opt-in dev feature, so set **PM_NONE only while the web view is enabled** (Settings → WEB VIEW toggle already rebinds the canvas — same hook), restore power save on exit.

## 2. lwIP / WiFi buffer sizing in the build

MicroPython's defaults for `TCP_SND_BUF`/`TCP_WND` and `CONFIG_ESP_WIFI_*_BUFFER_NUM` are conservative; we build our own firmware, so they're tunable. **Tension: #40** — those buffers live in internal SRAM, which the LCD-DMA bounce also wants. `CONFIG_SPIRAM_TRY_ALLOCATE_WIFI_LWIP` can push lwIP payloads to PSRAM to sidestep the fight (some throughput cost, still far above 72KB/s).

## 3. The serving pattern (mostly fixes itself after 1–2)

`moy_webserver` sends between frames with a blocking budget in the single-threaded loop, so effective throughput is also gated by bytes-drained-per-frame-tick. With a healthy TCP send buffer, `send()` just queues and returns — lwIP's own FreeRTOS task drains off-loop — so the blocking budget stops being the bottleneck. A #69-style sender thread is the fallback if not.

## First step: measure, separating radio from serving pattern

A dumb socket-blast test on the device (no web view, just a socket pushing a buffer in a loop), **PM_NONE on vs off**. If PM_NONE alone jumps it to several-hundred-KB/s+, that's the whole story and item 2 is optional polish. Note the current 72KB/s figure may itself be stale — the module docstring flags live throughput + WiFi↔LCD-DMA coexistence as **unproven on hardware** (#38/#40), so this experiment doubles as that verification.

## Expectations / non-goals

- Even a fully fixed stack does NOT make raw-framebuffer streaming viable (153KB × 30fps = 4.5MB/s sustained on shared 2.4GHz — no). **The draw-command protocol stays the right architecture**; lifting the ceiling buys the heavy screens (launcher ~18fps, multi-KB frames that currently drain over multiple ticks) and lower input latency.
- Whatever lands must respect the #40 internal-SRAM budget (SRAM-bounce flush) — verify no banding/flush regressions with the web view streaming.

## Refs

- #41 — web view tracker (transport + protocol; this is its transport-throughput leg)
- #38 / #40 — WiFi↔LCD-DMA RAM coexistence (the SRAM tension + the unproven-on-hardware flag)
- #69 — input poller thread (the pattern for a sender thread, if needed)
- `modules/device_wifi.py` (no `pm` config today) · `modules/moy_webserver.py` (send budgets: `WEB_SEND_TIMEOUT`, blocking-budget WS sends)

## Comments (2)

### nikola-j — 2026-08-01

**Two things changed the arithmetic here, 2026-08-01.**

**1. The web view is verified working on the T-Deck** (#182). It was dead from 2026-07-21 on a missing re-export, which presented as "WiFi is broken" and made this issue impossible to work on — you cannot tune a ceiling you cannot reach. Association, DHCP, HTTP, the WebSocket channel and sustained streaming all now have on-glass confirmation. Owner's words: it works, and it is slow. Slow is this issue.

**2. #175 cut the desktop tier's per-frame payload ~6×**, which moves the target this issue is aiming at:

| | KB/frame | at ~72 KB/s |
|---|---|---|
| before #175 (desktop tier) | 100.2 | ~0.7 fps |
| after (measured today) | 17.3 | **~4 fps** |
| handheld tier | 16.2 | ~4.4 fps |

So the desktop tier is no longer the outlier — both tiers now sit at roughly 4 fps against the link, and the link is the whole story. That is the honest framing for this issue: it is now the *only* remaining lever for the device web view, where before it was one of two and the smaller one.

Which also sharpens the ordering the body asks for ("measure first"): with the payload side largely harvested, a PM_NONE / lwIP-buffer experiment is now measuring against a floor set by the radio rather than by our own encoder. Worth confirming the ~72 KB/s figure on the current firmware before tuning — it dates from the OTA download measurement, on a build whose WiFi stack has moved since.

### nikola-j — 2026-08-17

Closing as obsolete, twice over. First, the customer died: the streaming web view this ceiling capped was deleted in the 2026-08 sunset (`docs/moycore_plan_2026-08.md` §3.2) — the browser now runs the wasm head locally and streams nothing per frame. Second, the ceiling itself was already superseded before that: the 2026-08-02 T-Deck OTA download measured **~137 KB/s** over the same MicroPython TCP path, so ~72 KB/s was never the platform limit this issue's framing assumed (the diagnosis here — default power-save — remains the likely explanation of the old number).

If a future consumer of the surviving transport (`moy_webhost` bundle serving, the §3.4 sync RPC) measures slow, the PM_NONE + buffer-tuning levers written up here are the right first reach — re-raise them on that track with a fresh measurement.
