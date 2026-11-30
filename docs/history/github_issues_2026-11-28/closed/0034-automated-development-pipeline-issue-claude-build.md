# #34 — Automated development pipeline: issue → Claude → build/test loop

- **State:** CLOSED
- **Labels:** maturity:idea, area:tooling
- **Author:** nikola-j
- **Created:** 2026-06-25
- **Updated:** 2026-11-01
- **Closed:** 2026-11-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/34

## Description

## Goal

Stand up an automated development pipeline so that adding a GitHub issue kicks off Claude to work on it end-to-end, with a clean hand-off to the human when physical hardware testing is required.

## Desired flow

1. **I add an issue** to this repo describing a feature/bug/task.
2. **A new issue triggers Claude** to pick it up and start working on it autonomously (branch, implement, run host tests / `make check-portable`, open a PR).
3. **If the change requires hardware** (LilyGO T-Deck Plus), Claude instead prepares a build (`make firmware-build-lilygo-micropython`) and posts **clear flash + test instructions** for me to run on the device, since the device can't be tested in CI (native-takeover loop starves USB, SD/display share the SPI bus, etc.).
4. **I test on hardware**, report results back on the issue/PR.
5. **Repeat** — Claude iterates on feedback until the issue is closed.

## Open design questions

- **Trigger mechanism**: GitHub Actions workflow on `issues.opened` (+ a label like `claude`/`auto`) vs. a scheduled poller vs. Claude Code cloud agents / routines.
- **Where Claude runs**: GitHub-hosted runner vs. self-hosted runner (latter needed if the build toolchain — ESP-IDF 5.5 — must be present).
- **Software vs. hardware classification**: how Claude decides a task needs on-device verification (heuristic: touches `firmware/`, `native/`, or device-only modules → hardware path).
- **Build artifacts**: attach the `dist/` images to the PR/issue, or a release, with checksums + flash command.
- **Human-in-the-loop gates**: require my approval before merge; never auto-merge hardware-affecting changes.
- **Feedback loop**: structured comment format so Claude can parse my hardware test results and continue.

## Acceptance criteria

- [ ] Opening an issue (with the agreed label) launches Claude automatically.
- [ ] Pure-software issues get a PR with passing host tests, no human build step.
- [ ] Hardware issues get a built image + reproducible flash/test instructions posted back.
- [ ] The loop continues from my reported test results without re-explaining context.

_Tracking issue — see also the broader automation direction._

## Comments (2)

### nikola-j — 2026-07-20

CI slice landed (local master, not yet pushed): pip caching, the redraw-flake file isolated to its own standalone step (documented inline), SDL dummy-driver env, and a classify-hardware-impact job — diffs the change, flags firmware//native/ paths in the job summary and posts/updates a PR comment with flash/verify instructions (same-repo PRs only). Left for the issue's open decisions: the Claude-agent trigger + self-hosted ESP-IDF runner. Side finding: Makefile's export-lilygo-example is .PHONY with no rule — the old CI step never exercised anything; worth a small follow-up.

### nikola-j — 2026-11-01

Closed for now (owner, 2026-11-01). The CI part landed (9f83eb356, 0dfbd3438), and the worktree and agent workflow covers the rest in practice. It could come back later.
