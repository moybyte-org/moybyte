# #120 — Terminal: capability gate / sandboxing for the shell + REPL

- **State:** CLOSED
- **Labels:** build:host
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-11-11
- **Closed:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/120

## Description

Sub-issue of #114. **Depends on the terminal app foundation #115.**

## Scope

Today `exec` + the filesystem are fully open (that's why the terminal is easy to build now). A kid-facing shell with `exec` + fs + `ssh` is a lot of power, so this will **probably need gating**. This issue makes the gate real, slotting into the seams #115 builds:

- **Curated command registry** — the gate decides which commands are exposed (and to whom / in what mode), rather than an all-or-nothing shell.
- **Curated REPL globals/builtins** — the `python` command runs against an explicit, bounded namespace, not wide-open CPython/MicroPython.
- **Capability model** — align with `docs/shell_architecture_v1.md` (privileged system carts / capability track). Decide the policy: always-on for a "dev/advanced" mode, hidden/locked by default, per-permission, etc.

## Notes
- The dispatcher + curated-globals design in #115 is intentionally the seam this hangs off — this issue is the *policy*, not a rearchitecture.
- Destructive-command guardrails (`rm -rf` on the cart store) belong here too.

## Done when
- There's a defined, testable policy for what the terminal/REPL can touch, enforced at the registry + REPL-globals boundary.

## Comments (1)

### nikola-j — 2026-11-11

Superseded: the shell is the owner's root shell, installed commands run under their own app's consent, and remote access is gated by password or key (`docs/os_2026-11/system.md` §1, `threat_model.md`).
