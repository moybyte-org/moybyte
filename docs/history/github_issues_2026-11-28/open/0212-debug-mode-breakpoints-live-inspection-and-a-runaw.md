# #212 — Debug mode: breakpoints, live inspection, and a runaway-cart watchdog on one hook

- **State:** OPEN
- **Labels:** maturity:spec, area:carts, area:editor, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-08-28
- **Updated:** 2026-10-10
- **URL:** https://github.com/moybyte-org/moybyte/issues/212

## Description

**Status:** OPEN — spec.
**Relates to:** #93/#48 (the blocks tier, whose live-value readout is the same probe one level up), #89 (code editor), #67 (the Lua runtime this hangs off), #160 (crash-loop guard — the *crashing* half of the same problem), #65 (the match gate below), #66 (the cost of the armed path)

## One line

Arm a debug mode on a running cart — breakpoints, value inspection, and click-a-thing-on-screen-to-find-the-code-that-drew-it — switchable on and off **without restarting the game**; and while the hook plumbing is there, use it to stop a runaway cart wedging the board.

## Why now

Two things the console cannot do today:

1. **See what a running cart thinks.** A kid's only debugging tool is `print` into a corner of the screen. The crash path is well handled (crash-to-code drops into the Code tab on the offending line); the *working-but-wrong* path has nothing.
2. **Survive a cart that never returns.** `while True:` in `_update` wedges the board and the only exit is the reset button. `crash_guard` covers carts that crash; #160 covers a looping wallpaper; nothing covers a cart that simply doesn't come back.

Both want the same mechanism, which is why they are one issue.

## Lua: cheap, and the machinery is already vendored

`lua_sethook()` is a plain C call into the core VM — no compile-time flag, installable and removable while the VM runs, and **the cost is paid only while the hook is armed**. That is exactly the trade we want: full speed normally, slower in debug.

- `LUA_MASKLINE` → breakpoints and stepping.
- `LUA_MASKCOUNT` → the runaway watchdog.
- `native/moycore/libmoy/lua/ldebug.c` and `ldblib.c` are already compiled in; line info is present because moycore compiles cart source at runtime and nothing strips it.

Carts cannot reach any of this themselves, and should not be able to: libmoy opens exactly SPEC.md §4.1's four libraries (`base`/`math`/`string`/`table`) with `luaL_openlibs` deliberately avoided, so `debug` is not in a cart's world. **The hook is installed from C, outside the cart's reach.** That property must survive whatever gets built here.

## Python: the flag is in no build of ours, and turning it on is not free

`MICROPY_PY_SYS_SETTRACE` appears in none of our board builds. It is a **compile-time** flag whose check lives in the VM's dispatch path, so enabling it taxes every bytecode in the image — not just debug sessions. That inverts the whole premise: it would not be "slower while debugging", it would be slower always, on a console where per-cart fps is a hard-won tracked number.

**Do not enable it on a guess.** If we want it, it needs an A/B on the roster first, and it is a separate decision from everything else here. The host simulator is CPython and has full `sys.settrace` for free.

**The consequence is an asymmetry to design around, not gloss over:** Lua carts can have an on-device debugger; Python carts get one on the host. For a project whose pitch is one verb table valid verbatim in both languages, that is the central tension of this feature.

## Snapshot, not stop-the-world

Stopping inside `_update` means stopping inside the frame loop — the loop that paints the editor, drains the panel feeder, services the dev channel and paces the frame. A classic breakpoint needs either a second stack for the cart (a large change against the one-loop design) or a nested UI loop running inside the cart's call stack. The second is exactly the reentrancy class that gives us the documented sdspi-during-a-band-ship panic, and the `poll_webhost`-after-`kick()` near-miss.

So the model is:

- The hook fires on the target line, **captures** locals / args / call stack into a buffer, and the frame **completes normally**.
- The editor shows that capture between frames, and optionally stops ticking the cart — the game is frozen and you are looking at values from the moment the line ran.
- Continue resumes at the next frame boundary, never mid-function.
- **Step means advance one frame.** For a frame-loop game that is a better mental model than stepping bytecode, and it costs nothing structurally.

What we give up: step-into and resume-from-here. Worth it.

## Click-to-inspect

The cart API is immediate mode — `spr(4, 120, 88)` writes pixels and retains nothing — so there is no scene graph to hit-test. Two routes:

- **Scene carts already have identity.** #85's `scenes/*.moyscene` are placed actors with positions; clicking one in the running game is meaningful today, and the Scene tab already does the placement half.
- **Everything else: a one-frame draw-call pick.** Arm a pick, record `(verb, args)` for exactly one frame, hit-test the click against the ops in reverse, disarm. Because it is armed and one-shot it never touches the hot path, which is the only reason it is affordable.

**Which-draw-call is cheap and useful on its own** ("this pixel: `spr(4, 120, 88)`, call 31 of 47"). *Which line of code* needs frame introspection — trivial on the host, awkward on device — so ship which-draw-call everywhere and make the line jump a host/P4 bonus. The landing already exists: `_crash_to_code` (`console.py:2090`) knows how to open the Code tab with the caret on a line.

A click on a running game is ambiguous — shoot, or inspect? So inspection is an explicitly armed one-shot mode with a visible cursor change, fired from the editor. The interaction and the implementation want the same shape.

## Rider: the runaway watchdog

Same hook, count mask. When a cart's frame overruns by a wide margin, fire, unwind, and route into the existing crash-to-code path with "your cart got stuck on this line" rather than a dead board.

- **Lua:** `LUA_MASKCOUNT`, straightforward.
- **Python:** a frame-overrun timer calling MicroPython's pending-exception injection (`mp_sched_keyboard_interrupt`), serviced at a bytecode boundary — the path Ctrl-C already takes. **Caveat we have already written down once:** KeyboardInterrupt derives from BaseException and sails past every `except Exception` between the tick and the top (see the note at `dev_channel.py:409`), so the catch must be deliberate and narrow.

## Hard gate

**Debug mode must refuse while an ESP-NOW match is live**, or drop the link first. The lockstep design stalls a peer when an input frame goes missing and never extrapolates, so a paused console silently freezes somebody else's game.

## Adjacent, deliberately not in scope

- **Side-by-side code + game** is already possible on the windowed tier — focus is decoupled from the back-stack, so a playtest keeps ticking while the Editor beside it is typed in (`wm_windowed.py:28`). What is missing is a first-class "open playtest beside this" verb and a remembered layout, not a mechanism.
- **Live reload** (recompile and re-exec into the same namespace — `Player.start` already execs the cart into one flat `ns`, `player.py:939`) is separable and lands better once you can *see* what the cart thinks it is.

## Suggested order

1. Lua hook plumbing (testable on the host ctypes binding before a board is involved) → gets the watchdog immediately.
2. Snapshot capture + the between-frames viewer.
3. The one-frame draw-call pick.
4. Python: host-side `settrace` only; the in-image flag stays a separate measured decision.

## Done when

- A Lua cart can be paused at a line, its values inspected, and resumed, with the hook armed and disarmed mid-run and no restart.
- A runaway cart in either language lands in the Code tab instead of wedging the board.
- Clicking the running game names the draw call responsible.
- Arming debug during a match is refused, with a test.

## Comments (1)

### nikola-j — 2026-10-10

The runaway-watchdog rider landed for the C runs (branch s4end, d5f0f775, not pushed): `native/moy_play/moy_play.h`'s RUNAWAY WATCH. A Lua tick past its budget is ended by a count hook set from C, on the line it is on. A compiled cart is terminated at its next import call. A no-import loop is still ended by the task watchdog, and the crash record names the cart (role game). On-glass figures are on #224. Still open here: the Python cart's scheduled-interrupt half, breakpoints, inspection and the draw-call pick.
