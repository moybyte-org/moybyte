# Archived docs (history)

Superseded design docs and completed-work dev notes, kept for reference only.
The current direction is `docs/os_2026-11.md` (and `CLAUDE.md` for working
orientation); `moybyte_console_plan_2026-07.md` here is the plan it replaced.

## Product / design history

| doc | status |
|---|---|
| `moybyte_Console_Plan_v0_4.md` | superseded by v0.5 — the v0.4 "fantasy workstation / everything is a cartridge" direction |
| `moybyte_Console_Design_Doc_v0_3.md` | superseded by v0.4 |
| `moybyte_Console_MicroPython_First_Design_Doc_v0_1.md` | early MicroPython-first exploration |
| `moybyte_Software_Architecture_Codex_Handoff_v0_1.md` | v0.1 implementation handoff (done) |
| `moybyte_Codex_First_Sprint_Prompt_v0_1.md` | v0.1 first-sprint prompt (done) |

## Archived 2026-12

| doc | what it is |
|---|---|
| `github_issues_2026-11-28.md` | every GitHub issue, one `## GitHub issue N` section each, and the table of the ones that moved to GitLab; its top says which issue a bare `#N` means |
| `moybyte_console_plan_2026-07.md` | the 2026-07 plan; `docs/os_2026-11.md` §2, §4 and §13 carry what stands |
| `refactor_2026-11.md`, `refactor_2026-11/` | the refactor sprint's plan and the audits behind it, run to `fbc81427d`; `docs/os_2026-11.md` §10 carries what it decided |
| `moy_island_cold_open_2026-12-03/` | the first cold-open storyboard (10 panels) and 40-second animatic, replaced by `docs/design/moy_island_coldopen_animatic/`, which is built from the script |
| `moy_island_reviews_2026-12/` | the art and animatic reviews of the Moy Island cold open, each acted on in the script and READMEs it names |
| `input_review_2026-12.md` | the input review: every way a person acts on the console, the owner's answers and decisions of 2026-12-06/07, and its sixteen changes, landed with the `inputbuild` merge; its §5 rules are what code comments cite, its §7 the follow-ups |
| `lilygo_t_deck_plus_profile.md` | the T-Deck Plus's first board profile, a transcription of LilyGO's pins; `firmware/lilygo_t_deck_plus_mainline/board.toml`'s `[hardware]` rows hold them now, with their source |

## Cut out of live documents (2026-12)

Sections that were a record, not a description; the live document keeps a
one-line pointer in the place of each.

| doc | cut from |
|---|---|
| `testing_2026-12_measurements.md` | `docs/testing_2026-12.md` Appendix A, the 2026-11-27 measurements |
| `junior_learning_2026-12_walkthrough.md` | `docs/junior_learning_2026-12.md` §10, the draft walked as four people |
| `theme_research_2026-09-27.md` | `docs/theme_and_shell_2026-11.md` §11, what other systems taught |
| `surface_model_v1_review_ledger.md` | `docs/surface_model_v1.md` §12, the review ledger |

## Native-core (compositor) dev history — done, shipped in the firmware

The MicroPython spike + native `moy_gfx`/`moy_compositor` work (Stages 1–3), which is
**built and in use**. Live firmware build/flash docs stay in
`firmware/lilygo_t_deck_plus_micropython/README.md`.

| doc | what it is |
|---|---|
| `SPIKE_RESULTS.md` / `SPIKE_FINAL.md` | MicroPython-on-T-Deck spike notes + Stage-2 gate result |
| `NATIVE_CORE_PLAN.md` | the native-core plan (Stages 1–3, native takeover) |
| `STAGE3_PLAN.md` | the production dirty-rect compositor plan |

## Performance research history — superseded by the #66 ledger

Current device performance (per-cart fps, levers, how to measure) is the living
**GitHub issue #66** ("performance ledger", mirrored locally by `make sync-issues`).
These stay as the research grounding; their "current state" claims are dated.

| doc | what it is |
|---|---|
| `perf_60fps_architecture.md` | 2026-06-27 research: how fantasy consoles / ESP32 engines hit 60fps; recommendations since executed or overtaken by #63 (frame-spill, spr_gate, cache geometry) |
| `spi_flush_80mhz.md` | SPI-clock wiring deep-dive (GPIO-matrix pins); its "40 MHz floor" verdict was later disproven on hardware — read with #66/#43 context |

## `.moyproj` SDK reference (legacy format + API)

The original `.moyproj` SDK docs, superseded by the v0.4 `.moy` console — the current
cart API is [`../moy_cart_api.md`](../moy_cart_api.md). The SDK itself is still
maintained (it seeds the icons→blocks→code ladder), so these are reference, not dead.

| doc | what it is |
|---|---|
| `moybyte_api.md` | the `.moyproj` `from moybyte import *` API (`run`/`sprite`/`text`/`button`/…) |
| `project_format.md` | the `.moyproj` project folder format |
| `firmware_runtime_contract.md` | the `.moyproj` device runtime contract (128×128 canvas) |
