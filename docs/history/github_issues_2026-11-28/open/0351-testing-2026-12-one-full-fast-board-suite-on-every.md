# #351 — Testing 2026-12: one full, fast board suite on every board, logic on the host, perf as tests

- **State:** OPEN
- **Labels:** maturity:spec, area:tooling
- **Author:** nikola-j
- **Created:** 2026-11-27
- **Updated:** 2026-11-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/351

## Description

The plan and the owner's decisions (2026-11-27) are `docs/testing_2026-12.md`. This issue tracks its phases. Each phase lands on its own, guarded by the old→new test map (`tests/glass_map.json`, `tests/test_glass_map.py`).

## Targets
- **Per board**, each suite with its perf and drift tests:
  - T-Deck and Guition S3: 9 min
  - CoreS3: 8 min
  - Guition and Waveshare P4: 10–11 min
  - Elecrow P4: 12 min
  - XIAO Zero: 8 min
  - C3 Zero: 15 min
- **A pass of every board at once:** about 25 min wall. On 2026-11-27 it took 48–96 min, bounded by the C3's suite of about an hour.

## Phases
- [ ] **P0:** instrument (keep junit per pass, time the Zero page scenarios and a hard reset) and freeze the test-name map.
- [ ] **P1:** move logic checks to the host, writing the six missing host tests first.
- [ ] **P2:** capabilities from board.toml and the one `tests/glass/` suite on every board, with hardware rows pointing at their checks.
- [ ] **P3:** speed: shared boots, fewer resets, event waits, one compiled-fixture push, no repeated Jet runs, every board in parallel plus a pair stage.
- [ ] **P4:** perf inside the suite under one protocol (the ledger records `pass` only), plus the start-against-end drift test. Memory metrics land as strict xfails naming #248 and a fragmentation issue.
- [ ] **P5:** perf gates: a history band per board, a second reading before failing, an accept record.
- [ ] **P6:** a match between two consoles in the pair stage (ticks/s, stall %).

## Decisions (owner, 2026-11-27)
- Perf is a gate.
- The drift test lands before the drift is fixed.
- The soaks leave the pass. A long soak is a hand-run tool.
