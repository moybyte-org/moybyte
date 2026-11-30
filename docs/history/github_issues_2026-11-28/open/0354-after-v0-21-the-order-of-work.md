# #354 — After v0.21: the order of work

- **State:** OPEN
- **Labels:** tracker, maturity:spec, area:tooling
- **Author:** nikola-j
- **Created:** 2026-11-27
- **Updated:** 2026-11-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/354

## Description

The order of work after v0.21 (owner, 2026-11-27), aligned with the direction in biz's `strategy/direction_2026-11.md` (2026-11-11).
- **The line:** *"Just turn it on and make something."*
- **The next step is the trial:** a P4 board in a stand with a keyboard and mouse, for a few households of kids and parents, with no manual. A stranger's first ten minutes is the product.

**The rules:**
- Prioritise by what a user runs into and expects first.
- Fewer features that work well, rather than more spread thin.
- Every board gets every feature its hardware allows (`docs/os_2026-11.md` §1).
- Hide unfinished things a user can see.
- Delete what parity makes redundant.
- Release weekly, when the batch is green.

## Order
- [ ] **0. Straight after the release:** the screen wake lock (branch `wakelock`), and #352's two contract bugs.
- [ ] **1. Fast tests (#351, P0–P3):** one full, fast board suite (the Zero part was started 2026-11-27). Every later step pays for board passes, so this goes first.
- [ ] **2. The P4 desk for the trial, then every board:**
  - **USB keyboard and mouse on the P4s (#83):** route them into the console's input, and check on glass which connector reaches the HS OTG, with a real device. It gates handing out units with a mouse.
  - **A BLE mouse with its right and middle buttons and wheel, and several devices at once (#26).**
  - **Input conventions in full (#242):** every row, on every surface and every device: Esc, right-click and the context menu, the mouse's right and middle buttons and wheel, Home/End/PgUp/PgDn, Ctrl+Shift+Z as redo, two-finger pan and pinch, and gamepad navigation with L and R.
  - **The on-screen keyboard (#239),** so every text field works by touch alone.
  - **Then every board:** a gamepad on both transports (one HID report-map parser), a known-working device list; with #239 in place, the CoreS3 sets up on glass, so Improv on the consoles is likely unnecessary.
- [ ] **3. The first 10 minutes on the P4 (#129):** turn on → name, Wi-Fi, password → desk → a first thing made. As one journey test in the pass, then the same journey on every board.
- [ ] **4. Tutorials and Help:** guided quests (#20), the Help app (#128), and friendly failure on every dead end (#143).
- [ ] **5. Making a game: the Editor.** A polish pass with a journey test, no new features (the Editor trackers #88, #91–#94, the restyle #241).
- [ ] **6. Updates that just work:** OTA without surprises, and a clear message when a board needs a cable install. The XIAO and C3 tables changed in v0.21.
- [ ] **7. The phone path, one way (#256):** P4 flash headroom first (#352); then the live socket on every board, https on demand everywhere, the console online with Works offline. Delete the consoles' HTTP sealed routes and the per-board add-on variants.
- [ ] **8. Playing with a friend (#350):** the radio service on its own task with the real-time lane, and lobby phase A (the Players menu replaces automatic pairing).
- [ ] **9. API review and freeze:**
  - Mark every entry of the four tables (`os_calls`, `manifest`, `format`, `uitree`) stable or preview.
  - Every stable entry must be the same in Python, Lua and compiled apps (#352's front gaps, for stable entries only).
  - Write `docs/app_api_v1.md` §3 as the one reference.
  - Set `API_FROZEN = True` (level 1 unless the review says otherwise).
  - It comes after multiplayer, so the lobby's manifest field is frozen with the rest.
- [ ] **10. Performance as pass/fail tests (#351 P4–P5):** the drift test, then the memory drift it shows (#248, internal RAM fragmentation).

## Later
- **P4 v3.x silicon:** port the P4X camera dev kit when it arrives. It's a board of its own: v1.x and v3.x share no image. The trial doesn't need it; it runs on the v1.x P4s already here.
- **Power and battery (#130),** once a unit has cells.

## Not now
These stay in their issues, untouched or closed as not planned with the `deferred` label:
- UI tree front parity beyond the stable API;
- the window manager in C;
- rollback, Download Play, invitations;
- the store and online sharing (biz's cart catalog idea);
- the device web browser;
- the charm ideas but friendly failure and celebrations;
- the big subsystems listed in the deferred issues.
