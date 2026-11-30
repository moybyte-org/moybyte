# #211 — Report the internal-SRAM headroom a cart actually ran with

- **State:** CLOSED
- **Labels:** area:perf, maturity:spec, build:device
- **Author:** nikola-j
- **Created:** 2026-08-28
- **Updated:** 2026-09-18
- **Closed:** 2026-09-18
- **URL:** https://github.com/moybyte-org/moybyte/issues/211

## Description

**Status:** OPEN — spec.
**Relates to:** #66 (the ledger this feeds), #67 (the Lua tier, where the regime this detects was measured), #210 (the sibling: both are "report what actually happened" instead of hunting for it afterwards)

## One line

Report the internal-SRAM headroom a cart actually ran with, so the moment a cart tips out of SRAM and into the ~2×-slower PSRAM regime is a number somebody can see, instead of a mystery slowdown.

## The problem

The allocator's headroom is a single global constant with no per-cart visibility:

```c
#define MOYCORE_SRAM_FLOOR (48 * 1024)   // native/moycore/modmoycore.c:92
```

clamped to `[16, 256]`, settable at runtime, and dropped to 24 KB at boot by `run_desktop`. The Lua allocator is internal-SRAM-first with PSRAM fallback, and the all-PSRAM arrangement measured **~2× slower** on the S3's 120MHz-OCT bus (#67).

So a cart that grows past what's free doesn't fail and doesn't warn — it silently starts allocating from PSRAM and gets slower. Nothing anywhere says that happened. It reads as "the cart got slower" with no cause attached, which is the same shape as the three moycore regressions in #66 that took a hunt each.

## Deliberately NOT an admission gate

The obvious version of this is a declared budget in the manifest, checked at launch, refusing carts that don't fit. Rejected on two grounds:

- **Nobody would write it.** A ten-year-old is not going to declare a memory budget, and a wrong number is worse than no number.
- **"Refused to launch" is a terrible outcome on this machine.** The cart should run; we should be able to see what it cost.

So the value is in the *accounting*, not the veto.

## Shape (the simple version, which is the whole issue)

At cart exit — the `release_world` boundary, where pmem already flushes — record and report:

| field | meaning |
|---|---|
| `sram_free_min` | low-water mark of free internal SRAM during the run |
| `psram_fallback` | did the Lua allocator ever fall back to PSRAM at all |
| `floor` | the SRAM floor in effect for the run |

- `psram_fallback` is the field that matters. It is a **boolean about a regime change**, not a gauge — and it is the thing that currently has no observer.
- Route it the way the other meters go (see #210: this should land on the same registry rather than grow its own diag line). A board or runtime with no such allocator reports `None`, never `0`.
- Python carts have no equivalent allocator, so the fields are `None` there and that is correct, not a gap.

## Later, only if it earns it

Once the number exists, the cheap follow-on is a **regression detector**: store the run's low-water mark as a regenerable sidecar (the wallpaper `thumbs/wp*.mct` pattern) and say something when a cart that used to fit stops fitting. That is a different issue and should not be built speculatively — the reporting has to prove useful first.

## Done when

- A cart run reports its SRAM low-water mark and whether PSRAM fallback occurred.
- Reachable on all three boards through the shared meter route, `None` where the concept doesn't apply.
- One existing cart is deliberately grown past the floor and the report says so.

## Comments (1)

### nikola-j — 2026-09-18

Shipped on `dev` (`cdb4c2f` + `6b67525`) and every "Done when" bullet is now met, the last of them on glass today (2026-09-19).

It rides #210's route as the body asked — `state["sram"]`, not its own diag line — as `{sram_free_min, psram_fallback, floor}`: live while a Lua cart is open, the ended run's at the launcher.

**On glass, all three console boards, shipped carts, no synthetic growing needed.** Probe: `py ws.exit()` → `run <title>` → `state`.

| board | floor | Bench Lua | Brick Siege Lua | Star Catcher (Python) |
|---|---|---|---|---|
| T-Deck | 24576 | `sram_free_min` 33035, fallback **false** | 42367, **false** | `null` |
| Guition S3 | 49152 | 37047, fallback **true** | 36903, **true** | `null` |
| Waveshare P4 | 49152 | 243963, **false** | 244955, **false** | `null` |

That third bullet — "one existing cart is deliberately grown past the floor and the report says so" — turned out not to need a deliberately grown cart: **the Guition S3 reports `psram_fallback: true` for both shipped Lua carts at its 49152 floor**, so the regime change the body called "the field that matters" is observable on the shipped roster. The synthetic case (a cart that outgrows the floor does not fail and does not warn) is pinned host-side by `tests/test_moycore_pool.py`. `tests/test_dev_channel.py` pins the field in the `state` shape and `tests/test_player_lifecycle.py` the exit boundary.

`None` where the concept does not apply is real and not a zero: a Python cart reads `null` on all three boards, and so does the launcher before any Lua run.

The 10.1" Guition P4 was not running its desktop when this was swept, so it is unmeasured here — the route is the shared one, so nothing about it is board-specific, but that is a fourth data point nobody has taken.

Not built, per "only if it earns it": the regenerable-sidecar regression detector.
