# Moybyte shell UX v1 — what the user experiences

**What this is:** the shipped 2026-07 shell's UX reference: what the user
experiences. It contains no module design, migration phases or code; a mechanism
is named only where the UX guarantee is meaningless without one. The module map
is `runtime/README.md` and `.claude/rules/shell.md`; the theme format, the bars
and modes, the home, scrolling and the text files are
`docs/theme_and_shell_2026-11.md`; `runtime/shell/system_api.py` is the authority
on the cart API's trust level, and the cart contract is `docs/moy_cart_api.md`
(this shell's one addition is the `quit()` verb, §9). Autosave is the only save
model (§7), the Editor is an app and a tap on a played tab plays (§4), and
tools and apps run with a minimal bar (§9). The staged plans that built it are
under `docs/history/` (`shell_ux_technical_plan_v1.md`,
`shell_layers_refactor_v1.md`, `shell_os_architecture_v1.md`,
`shell_architecture_v1.md`).
**One-line thesis:** there are exactly two concerns — *authoring* a cart and *playing*
a cart — joined by exactly one primitive: `run(cart)` plays until exit and returns
control to whoever called it. Everything else in the shell is an app the OS runs, and
the only thing that differs between a T-Deck, a browser tab, and the P4 is the window
manager.

---

## 1. One console, several presentations

Each board.toml names its tier (`[board] tier`), and the tier decides the
presentation; CLAUDE.md lists the boards:

| Tier | Boards | Presentation |
|---|---|---|
| handheld | `tdeck`, `guition_s3` | one app fullscreen at a time |
| desktop | `p4`, `guition_p4` | windows, several apps at once |
| browser | `firmware/web_runner/` | the handheld's or the desk's arrangement, whichever fits the viewport |
| headless | `xiao_zero` | no screen (#41) |

The screen settles what a desktop board shows (`runtime/toolkit/layout_base.py`):
its room is its glass pixels over the font scale. A room of at least 1024×600, the smallest glass the desk is designed for (the 2026-10 look's
DESIGN.md, "The sizes"), or the same held upright (`desk_room`), gets windows; a smaller one gets the handheld's
presentation, full-screen pages at that scale, as a 1024×600 glass does at
font scale 2 (owner, 2026-11-24). Settings' Text size offers a scale only where
the glass over the render scale and that font scale still holds the handheld's
320×240: the T-Deck and the Guition S3's 320×480 glass
offer one size and hide the row, a 1024×600 offers Normal and Large, and a
1280×800 Larger too. The tier follows the scale live: the frame after a
change of text size that crosses the line is drawn on the other tier, Settings
open on its Text size row (`Workstation.place_tier`), as a boot at that scale
draws it.

No tier has its own shell logic. This is the existing host == device discipline
plus the #39 responsive-layout discipline, extended one level up: not just "the
same pixels reflow," but "the same *apps* present differently." A kid who learns
the console on the T-Deck already knows the P4. Tiers may differ in features
where the hardware does (owner, 2026-11-01): capture is the P4's, through its
H.264 encoder (#126).

---

## 2. The core model — everything is a process, joined by launch-and-return

This is the Picotron model (`shell_os_architecture_v1.md` §3), stated as UX:

- **Everything the user sees is an app/process the OS runs.** The launcher is an app.
  The Editor is an app. Settings is an app. A running kid cart is an app. There is no
  privileged "the shell UI" that lives outside the process model — the desktop is just
  the set of processes currently running.
- **Two concerns, one primitive.** Authoring (edit) and playing (run) are joined by
  `run(cart) → plays until exit → returns control to the caller`. That launch-and-
  return primitive is the entire relationship between the two halves of the console.
- **The Player is a black box.** It knows nothing about launchers, editors, pause
  menus, or toolbars. It runs a cart under the frozen kid API and guarantees exactly
  one thing: the cart will eventually exit and control will come back. It has no
  opinion about what happens next.
- **The caller decides what's next.** Everything that plays a cart — the launcher, the
  Editor's PLAY button — is just a *caller* of `run`. Launcher → play → exit returns
  to the **launcher**. Editor → play → exit returns to the **Editor**, on the tab you
  left. Same primitive, different caller, and that is the whole difference between
  "playing a game" and "testing my game."

The payoff of this shape is that nothing needs to know about anything else: the Player
never special-cases "was I launched from the editor?", the Editor never special-cases
"how do I get back after a test run?", and adding a new caller (a debugger, a
slideshow, the web view) costs nothing.

*(2026-07-23: a CRASH is an exit too — the **crash-to-code throw**, a row of
the stop card since docs/history/look_2026-10.md step 33. A cart that fails to start
or raises mid-frame stops under the stop card, whose See why exits into the
Editor's Code tab with the caret on the crashing line, the inline marker set,
and a tap/type-dismissible popover hung under it (`ws.crash_to_code`). On a cart of several scripts
(SPEC.md 4) it opens the FILE that raised, not whichever the tab was left on --
on a PICO-8 port that is as often the generated half as the game, and a marker
on somebody else's line N is worse than none (#89). The marker then RE-CHECKS on every
edit/undo — it retires only when the source actually parses again, and follows
the live syntax error while it doesn't. With no open cart, and for a
compiled (wasm or native) cart, whose trap has no source line behind
it, the card offers no See why: Restart and Home, and a compiled cart that
ships `src/` has See the code, its `src/` in the Code tab to read (it is
rebuilt on a computer, so the tab takes no edit). Every stop card says a
neutral sentence first (what stopped, never whose fault: docs/os_voice_v1.md
§3.2) and the error exact under it on the desk, under Details on the
handheld (`runtime/shell/shell_cards.py`). This is still the caller model: the crash path is just one more
pop, into the one place the fix can happen.)*

---

## 3. The kernel, and the window manager as the only tier-specific layer

The OS kernel is small and identical everywhere:

- the **compositor** (puts app pixels on the screen),
- **spawn/kill** for processes,
- the **filesystem / project store** (carts + their save data + the undo journal, §7),
- **input routing** (which app gets this key/tap),
- the **run/exit contract** of §2 (the Player invocation and its return guarantee).

The **window manager is the only layer that differs by tier**:

| Tier | Window model |
|---|---|
| T-Deck (small screen) | **One app fullscreen at a time + a back-stack.** Launching pushes; exiting pops. There is deliberately NO app-switcher — the stack is the navigation model, and it is always shallow (launcher → editor → playtest is the deep end). |
| ONE / P4 (big screen) | **Windows.** Several apps visible at once — editor beside a running playtest is the canonical picture. |
| WebView | Whichever of the two fits the viewport; a phone gets the stack, a laptop can get windows. |

The small-screen WM is also the **perf gate**: the T-Deck never composites multiple
apps, so a playing cart owns the entire frame budget — full 320×240, no chrome, no
sibling app stealing milliseconds. "One fullscreen app + a back-stack" is not a
compromise UI; it is the mechanism by which games hit their #66 numbers.

*(Status 2026-07-08: the windowed tier is IMPLEMENTED host-side —
`runtime/wm/wm_windowed.py`, also served over the web transport — with two
owner-directed refinements to this section's sketch: INPUT FOCUS is decoupled
from the back-stack (clicking a
window never pops anything — a playtest keeps running beside a focused editor,
and only an explicit exit ends a run); and closes are surgical (closing one
window never closes another, but for the Editor's own playtest, which ends
with it: the 2026-10-31 paragraph below). The P4 device port of this tier rides #58.)*

*(Status 2026-07-20 — TWO WORLDS, #105; two MODES since 2026-10-13,
`docs/theme_and_shell_2026-11.md` §8.1: the windowed tier BOOTS onto the
**desktop** — wallpaper + a static icon column (PLAY, MAKE — the home in
a window, on Make — then every app on the home's Apps tab, Notes and any
installed app cart among them) + the one OS bar with taskbar chips — desktop mode's floor:
everything opened there is a window, and the desk bar draws no X (nothing is
beneath it). The **PLAY icon** enters console mode: the desk's windows wait
parked, off the back-stack, and the fullscreen **home** shows — the same
home every board has (`docs/theme_and_shell_2026-11.md` §8.10: its Games / Mine /
Apps / Make tabs, the Games tab holding no app): a tap runs a game
FULLSCREEN exactly like the small tiers (the pause menu's Quit exits back to the
home), and the Editor, from Make or CHANGE, is a desk window
(`docs/theme_and_shell_2026-11.md` L18). The bar's back — B or Esc from a
keyboard — is the way back to the desk, its windows where they were. The Player tier only ever gets the
home; its desktop story is the web view.)*

*(Status 2026-11-25 — ALT+TAB: on the desk, Alt+Tab brings the window behind
the focused one forward and Alt+Shift+Tab walks back; while Alt stays down
each Tab walks on through the order the walk began with, a minimised window
shown on its way, and Alt's release ends the walk
(`ConsoleInput._alt_tab`, `WindowedWM.cycle`). Any keyboard with an Alt has
it; a browser page has it only in its own fullscreen, whose keyboard lock
takes the chord from the OS (§9a).)*

*(Status 2026-12-04 — THE WINDOW KEYS: Super+Up puts the focused window full
screen, Super+Down brings it back from full screen and else minimises it, and
Super+W closes it, each doing what the button its strip carries does, so a
full-screen game, which carries none, only comes back from full screen
(`ConsoleInput._window_key`, `WindowedWM.window_key`); F11 still toggles full
screen. A keyboard with a Super has them: a board's USB or BLE one (a Mac
keyboard's Cmd is its Super), the host's where its own desktop leaves the
chord, and a browser page only in its own fullscreen, whose keyboard lock
takes Super from the OS but on a Mac. The T-Deck has no desk.)*

*(Status 2026-12-06 — THE SCREENS (owner, 2026-12-06): each full-screen app
is a screen of its own. The desk is screen one, then each full-screen window
in the order it became one; on a handheld, where every app runs full screen,
the home and then each running game and app cart (the task manager's runs).
Super+Left and Super+Right go to the screen before or after, the console's
key held with a pad's L or R does too (each L or R while it stays held steps
again, and the key then opens neither the task manager nor the system menu),
a sideways swipe along the top bar does (never on a game playing full
screen, nor under a hidden bar, which shows none), and so does a tap on the bar's indicator, an
icon a screen with the one that shows marked, which the bar shows with two
screens or more ahead of its status cluster (a full-screen window's row
before its buttons) and which is the first to give its room to a zone that
needs it. The ends do not wrap. On a desk a screen shows by hiding every
other full-screen window to its chip, the Editor's docked playtest held with
its Editor; on a handheld by switching the running set, which a run the
Editor's PLAY started never joins. A P4 slides the two screens across; a handheld, with no room for the
slide's two frames, cuts. A P4 in console mode has no screens
(`runtime/shell/screens.py`). The row of a full-screen window stands where
the bar does: as tall, its icons the bar's (`wm_strip` draws its page as a
bar there), so the indicator is one size on the desk and in an app. An app
that opens another from full screen can hand it its screen
(`WindowedWM.hand_screen`): Projects does so to the Editor it opens, which
takes Projects' place among the screens, and the Editor's back on its first
page and its X give the screen back to Projects, on the card it opened
(owner, 2026-12-06).)*

*(Status 2026-07-31 — PLAY INTENT, #178: `run(cart)` stays one verb, but the
windowed tier reads WHY it was called to pick the playtest window's default
size. A **PLAY from the Editor is a dev action** — the window opens at **2× of
the cart canvas, centred over the Editor**, where the desk holds it, else at
1× at the Editor's top right, clear of its symbol keys (owner, 2026-10-19:
the game is the point of the window); a **run from the desk is a play
action** and opens full screen (the paragraph below). The size is read ONCE, at window creation, so a window the kid
resizes is never re-sized under them. No new UI and no setting — the two entry
points already carry the meaning. An explicit scale chooser and per-project
memory remain open on #178.)*

*(Owner, 2026-10-31 — PLAY IS FULL SCREEN ON THE DESK, as in Steam's Big
Picture: no window buttons during play, and the pause menu's **Play in a
window** (§9a) is the one way into a window. **Closing the Editor closes its
playtest**; a game the kid moved out with Play in a window is its own window
and stays open. `docs/theme_and_shell_2026-11.md` §8.1, "Games on the desk",
holds the rule.)*

---

## 4. Two personas — making is an app, a tap on a played tab plays

*(As originally locked, this section was a per-device "tap-mode" setting — maker vs
player. That was built, then RETIRED during implementation: a modal tap is invisible
state, and dispatching on cart type made a tap unpredictable. What shipped is
simpler and mode-free.)*

The console serves two kids (often the same kid at different hours): the one who wants
to **play** and the one who wants to **make**. Both get a first-class, always-visible
door — no setting, no mode:

- **A tap on the home's Games, Mine and Apps tabs RUNS the cart** (an app's
  cart opens the app). Every cart type, no per-device default, no type
  dispatch. The fourth tab, **Make**, is the one list of projects (owner,
  2026-10-14) and a tap there EDITS (owner, 2026-10-13) — the one tab whose
  tap makes rather than plays (`docs/theme_and_shell_2026-11.md` §8.10).
- **The home is a carousel** (2026-10, `docs/theme_and_shell_2026-11.md` §8.10):
  one row of cover cards slides sideways under the tab row, the centre card
  larger; a card tap activates on RELEASE (tap-vs-drag slop, the shared
  `ui.DragTap` machine the Settings rows ride too), so a scroll can never
  launch a cart. The SAME home renders on every tier, the 320×240 T-Deck
  included. A layout may pick another arrangement (`home`): the **grid**, a
  shelf of cards in the rows the glass holds that scrolls LEFT-RIGHT, or the
  **icons**, tiles that scroll down (`docs/history/look_2026-10.md` step 33).
- **Scrolling is KINETIC** (#113, 2026-07-22): a fast release FLINGS the row,
  which coasts with friction and hard-stops at the ends; a slow or held release
  is a plain stop, and a touch mid-coast CATCHES it (that catching tap never
  activates a card). The physics lives in the engine's scroll
  (`moy_ui_scroll_t`), so the carousel, the grid and the icons fling
  identically; a scroll, fling or step frame is the
  band's alone (`home_band._band_frame`): the backdrop goes back under
  the band and the band draws as the engine's table of parts
  (`Launcher.band_pass`), with the hint strip where a step moved focus.
- **The selected card also exposes the two verbs PLAY / CHANGE** (visual identity
  v1 §1.2): PLAY runs it (same as the tap), CHANGE opens the SAME project in the
  Editor landing on Config — the bridge from playing to making, in place, never a
  surprise duplicate. A shipped cart its manifest flags `read_only` (the
  shell's apps) shows LOOK INSIDE instead and opens read-only
  (`docs/theme_and_shell_2026-11.md` §8.10). The verbs ride the home's hint strip on every tier (on
  the desk also the details pane's buttons), the active tab's set. The `C`
  (code) key is the keyboard route.
- **Making is an app you launch:** the home's **Make** tab — fullscreen, or on
  the desk in the PROJECTS window — lists EVERY editable cart (wallpapers and
  built-ins included) after a **＋New** card. Picking a project opens it in the
  Editor, **landing on Config first** — the
  "Make it mine" cards, intrigue-first: a kid customizes a game before ever seeing a
  line of code, and the path from "I changed the color" to "what else can I change?"
  runs straight through the Editor's tab ladder (§6). A cart with no cards lands
  on the next rung it has: Blocks for a program made of blocks that has not
  graduated, else Code (`EditorApp.open`).
- **Make manages projects:** ＋New (create a game and open it), COPY, and DEL
  (which asks first: a deleted cart is gone for good) are Make's verbs; the tabs
  that play carry none of them but an empty Mine's ＋New.
- **Wallpapers are backdrop-only:** they are on none of the tabs that run. The backdrop
  (and the panel theme) is chosen on Settings' **Theme and wallpaper** page,
  the ONE appearance surface; wallpaper carts stay editable
  on Make.
- **The PROJECTS window sits on a static backdrop** (the panel field): the
  desk is the kid's decorated wallpaper, a window is software. With no
  animated backdrop forcing repaints, an idle window costs zero under the
  redraw-on-change gate.

Nothing is ever locked away: Play is a tap, Make is a tab, and both are visible from
every screen a kid starts on.

---

## 5. The zoned top bar — the macOS menu-bar model

The default layout is a single OS-owned 18px top bar with two zones; a theme's
layout places the same widgets in bars on any edge (`docs/theme_and_shell_2026-11.md`
§8.2). It is the #46 bar as an OS shell with an app-populated region, not a
hardcoded strip of mode buttons.

- **LEFT zone = the active app's toolbar.** The OS *lends* the app this region. The
  Editor loads its tab ladder + PLAY here (§6, no SAVE -- #111); the home puts
  the active tab's chips there for its selected card (§4); Settings
  fills it with its sections. The app owns the pixels and the taps inside the zone;
  the OS owns the zone's existence and bounds.
- **RIGHT zone = OS-owned system status**: wifi / battery / clock — each tappable:
  the clock opens the calendar, Wi-Fi and the battery the control center (or,
  where neither draws a glyph, the control center's own icon), as a popover
  hung from it, in both modes (`docs/theme_and_shell_2026-11.md` §8.6). Apps cannot draw here; the right zone is how the OS stays present
  and trustworthy no matter which app is active.
- **The bar HIDES entirely while a fullscreen game plays.** The game owns all of
  320×240 and every input but Super, which pauses it (§9). The bar is authoring/system chrome; play is sacred.
  (A running *tool/app* cart is the exception: it keeps a minimal bar — the
  back chevron, its title and the status — so it is always exitable by tap, §9.)
- **Over a front page the bar is out of sight, and one swipe away.** An app whose
  manifest says `"start_page": true` (a home panel, a clock: what a console can stand
  showing) has the whole glass at full screen, in each of its
  places (`ui.go`). An app it opened on a desk (Paint from Moy Home) has the glass the
  same way, and a back button at its top left that leads to the page it was
  opened from: in the app's own top row where the app leaves room (`App.WAY`:
  Paint), else in a row over its page. The window manager draws it for every app;
  a game has its pause menu. A swipe down from the top edge, or a mouse at it,
  lays the bar over the page, which stays as it is; the bar goes after five
  seconds or with a press on the page. A press that begins on that edge is no
  page's and scrolls no list. A page opened over the first has the bar, for its
  title and its way back. The shell does this, not the app, so the bar is back
  when the app closes, fails or leaves full screen, and Settings turns it off
  (Hide the top bar). Questions, the system menu, notices and the recording mark
  stand over the page as over any other, and Esc, Start and Super do what they do
  under a bar (`runtime/shell/hidden_bar.py`).

This is exactly the macOS menu-bar deal: one bar, always in the same place, whose left
half belongs to whoever is frontmost and whose right half is the system's — except
that on a games console the "frontmost app" state includes *no bar at all*.

---

## 6. The Editor — one app, a view ladder ordered gentlest-first

The Editor is ONE app, launched on a project. Its left-zone toolbar is a **tab
ladder**, ordered easy → deep, so the leftmost thing a kid sees is always the
gentlest:

```
Config → Blocks → Code → Sprites → Map → Scene → Music   [ PLAY ]
```

- **Config** — the default landing tab (§4) and the intrigue rung: the "Make it mine"
  cards. Zero code, zero blocks; sliders, pickers, and choices the cart's
  `config.json` exposes. A kid's first edit is a success in under ten seconds.
- **Blocks** — the beginner's programming view (§8). Snap-together logic that
  *generates* the code.
- **Code** — the real Python source. The Blocks tab's output, and eventually the kid's
  own hands. Carries a full small-editor toolset behind an on-screen tool palette
  (#89): text selection with copy/cut/paste (an internal clipboard, identical on
  device), incremental find, a line-number gutter (on by default), and block
  indent/outdent — every verb touch-reachable (a tool row and its More menu) and,
  with no touch, in the tools menu a key opens (the T-Deck's trackball pressed),
  with host Ctrl+C/X/V/F/Z/Y as conveniences on top.
- **Sprites / Map / Scene / Music** — the asset editors, each with an icon-buttoned
  tool row (#90/#91/#92): the sprite painter has PICO-8's row (pen, fill, shape,
  select, stamp) with stroke-level undo/redo, and its operations
  (copy/flip/rotate/shift/mirror/clear, on the selection or the whole sprite)
  under a more menu and PICO-8's keys (`docs/history/look_2026-10.md` step 24); the map editor has
  per-gesture undo/redo, rectangle + flood fills, map resize, and a zoom ladder
  whose last rung is an OVERVIEW -- each cell a solid block of its tile's dominant
  colour, because no tile can be drawn below 8px, at 4-7px per cell: the whole map
  where it fits, panning where it does not (#215);
  the scene placement editor (#85 Stage 2) places tagged actors WYSIWYG on the world (tap =
  place/select, drag = move or pan, snap toggle, tag/flip props, front/back
  z-order, per-gesture undo/redo — every committed gesture live-syncs so PLAY
  runs the freshest placement); the music editor has copy/paste/duplicate,
  step/slot reorder, and undo/redo. They are tabs of the one Editor rather than
  global console modes. (In the codebase these are the extracted layer modules —
  `code_layer` / `paint_layer` / `map_editor_ui` / `scene_editor_ui` /
  `music_editor_ui` — owned as tabs by `runtime/editors/editor_app.py`; see §13.) The Blocks tab likewise carries subtree copy/paste/duplicate, an
  explicit cross-parent MOVE flow, and outline undo/redo (#93). Tool buttons
  draw from the shared 12×12 glyph vocabulary (`native/moy_ui/style.json`, drawn by `ui.glyph`), so every tool
  reads pre-literate.
- **PLAY** — literally `commit(); run(current)` (§2). The cart plays fullscreen (on a
  desk, in the workspace's Run slot or Game tab, and closing the Editor ends it;
  moved out with the pause menu's Play in a window it is a window of its own,
  and the workspaces drop their Game tab until it closes, §3's 2026-10-31
  paragraph); exit returns to the Editor **on
  the tab you were on**. Test-play is a round trip, not a
  context switch.
- **B and Esc** back out one level: to wherever the Editor was opened
  from, the home's tab and card included. The Editor's one bar draws no
  chevron and no Wi-Fi, so the open tab is named
  (`docs/media/look_2026-10/EDITOR_LAYOUT.md`'s handheld); Enter plays.
  Another project is the home's Make tab (§4); the bar has no way there of
  its own.
- **On a desk** the Editor shows several of these at once, as five
  workspaces (Settings, Code, Art, World, Sound) whose dividers move, one
  pane at a time where the glass holds none of them
  (`runtime/editors/editor_desk.py`, `docs/history/look_2026-10.md` step 30).

There is no SAVE (#111): the bar used to carry one compact persist-now icon, but
autosave (§7) is the only model now, so it was removed along with the concept it
stood for. Every hard exit (PLAY, a window close or the bar's back, a workspace
swap, going home) hard-commits whichever tab was showing, on top of the idle
debounce -- exactly what SAVE used to do, just automatic. Switching tabs OWES the
commit rather than taking it inside the tap (#154): the frame that paints the
destination pays it, and the next hard exit pays anything still owed. The debounce
runs on EVERY tab (#154), so by the time one of those events fires it usually finds
nothing left to write.

The ladder is the icons → blocks → code progression (#29) made spatial: growth is
"one tab to the right," and every rung is visible from every other rung.

---

## 7. Save is invisible; Undo is durable

Two guarantees, stated as UX law:

- **Save is never required — there is no SAVE.** No "unsaved changes" state, no save
  prompt on exit, no SAVE button anywhere (#111): edits persist continuously — a
  an idle autosave debounce on every tab -- armed by typing on the code tab and by
  touch on the drawn ones, and landing while the Editor holds the keys, a
  playtest running beside it or not -- plus hard commits on every hard exit (PLAY,
  a window/context-X close, a workspace swap, going home, and the reboot into a new
  firmware image), and a tab switch's commit paid by the frame that paints the
  destination. A
  kid can pull the battery mid-edit and lose (at most) the last idle-debounce window.
  (`commit` in the §10 contract is the app telling the OS "persist this" — the exit
  paths above are simply every place that telling now happens automatically.)
- **Undo is real, step-by-step, and survives reboots.** Every project carries an
  undo/redo journal persisted on SD **per project**: step-by-step undo AND redo, so a
  kid walks back a mistake one change at a time — including after power-off, including
  days later. "I broke my game yesterday" is recoverable by a nine-year-old, alone.

As shipped: an **append-only edit journal beside the project** — the Google-Docs
model, where the document is always saved *and* always steppable
(`<cart>.moy/journal/`: an append-only `journal.jsonl` + full-file snapshots + an
atomic cursor, torn-snapshot-safe; Ctrl+Z / Ctrl+Y walk it in the code editor).
Durable steps are commit-granular — one journal entry per idle-debounce/tab-leave/
PLAY commit, not per keystroke; finer undo stays in-RAM per editor. The format,
cadence, and compaction details live in the archived technical plan
(`docs/history/shell_ux_technical_plan_v1.md`, Stage 7).

---

## 8. Blocks ↔ Code — the MakeCode model, with an honest graduation door

Blocks and Code are **two views of ONE program** — the MakeCode model, deliberately
NOT the Scratch model. Scratch is blocks-only; it cannot even ask the question "can
you still edit the code?" because there is no code to edit. Moybyte's whole point is
the ladder, so the two views must coexist — and coexisting honestly means admitting
when they can't:

- **Blocks are the beginner's source of truth and GENERATE the code.** (The compiler
  exists: `runtime/editors/blocks.py` does blocks → Python.) Edit blocks, flip to the
  Code tab, and see what your program *is* — that flip is the single most valuable
  teaching gesture in the console.
- **Blocks → code is always smooth.** Regenerate any time; the code view is never
  stale. An edit saves `blocks.json`, marked `"owed"`, and the code follows once
  the kid rests, a few statements a frame, or whole before a run, the Code tab or
  leaving (`ProjectStore.make_code`); a project whose power went between the two
  has its code made as it is loaded. Opening a project otherwise never writes its
  code (`ProjectStore.open_made_code`). Code an older compiler made (blocks.json's
  `"made"` digest still matches it) is the baseline a code edit is measured
  against, so restyling it graduates nothing, and the next blocks edit makes the
  code again. Code changed outside the Editor (an SSH edit, a sync, a push)
  does not match the digest and graduates as the Editor opens it: the same
  journaled step a diverging code commit is, so Undo past it gives the blocks back.
  Where nothing says who made the code, it stays until a blocks edit, and Undo
  past that gives it back.
- **Code → blocks only holds while hand-edits stay within the block vocabulary.** Edit
  the code in ways blocks can still express, and the round trip survives.
- **The moment you write code beyond the vocabulary, you've GRADUATED.** The Blocks
  tab goes **read-only** — regenerating from blocks would discard your code, so the
  Editor refuses to, and says so plainly: *"you've leveled up to code."* No silent
  loss, no lying "sync" that mangles one side. Graduation is one-way by design and the
  Editor celebrates it rather than apologizing for it.

This is the icons → blocks → code ladder with a **celebrated one-way graduation
door**. The blunt tradeoff, accepted: a graduated project cannot go back to blocks
(short of undoing past the graduating edit, §7). Any design that pretends otherwise
either restricts the code editor or corrupts kid code — both worse.

---

## 9. The exit model — taskbar-context-dependent

The rule in one line: **back goes one level, a window's X closes it
(owner, 2026-10-18); taskbar shown → the back on its bar exits (a tap);
fullscreen game → the console's key opens the pause menu, whose Quit exits.** On a console
bar (one screen stack, no windows) the way back is the **back chevron** at
the head of the bar's zone, after the Moy button: the bar draws it wherever
there is somewhere to go back to and its layout places no `close` widget
(`BarLayer.draws_back`; the shipped themes place none, a theme without a
look keeps the X, `docs/theme_and_shell_2026-11.md` §8.7). The chevron, Esc and B
do the same thing, and on an app's first page they leave it
(`InputPolicy.back`, one cascade; docs/history/look_2026-10.md step 27a). On the desk the X
lives only in a window's title strip and closes the window.

| App | Presentation | Exit affordance | the T-Deck's BACKSPACE (outside text) is… |
|---|---|---|---|
| Launcher (back-stack root) | taskbar | **no back** where it is its mode's floor (nothing beneath it); on the windowed tier's console mode, back → the desk beneath | back |
| Desk (the windowed tier's desktop-mode floor) | taskbar + windows | **none** — the PLAY icon enters console mode; a window's X closes it | — (no desk on the T-Deck; a desk keyboard's Esc is the focused window's back, which never closes it but where the window was handed a screen: the Editor a full-screen Projects opened, back to Projects) |
| Editor | taskbar | back → pop back, to where it was opened from | back; the Code tab types |
| Settings (incl. wifi setup) | taskbar | back, Esc or B → a page of it, else out of it | back — **delete in the password field just works** |
| Running game | fullscreen, on the desk too (§3's 2026-10-31 paragraph) | the console's key (§9a) → the pause menu's Quit → return to caller (§2); a game moved to a desk window also closes by its X | a plain key the game reads |
| Registered app (Files, Handbook, …) | the bar: Moy, back, title, status | back, Esc or B → a page of it, else return to caller | back — delete in text fields |
| Running tool/app cart | minimal bar (back + title + status) | back, Esc or B → a page of it, else return to caller | back — delete in text fields |

**The T-Deck's Backspace is back wherever no text is typed** (owner,
2026-12-07, replacing 2026-12-06's "on every keyboard"): it is the one
keyboard without Esc. It is the chevron's, Esc's and B's step
(`InputPolicy.back`, reached from `InputRouter._backspace`), on a press: a
held key's repeat is never back. A desk keyboard's USB or BLE Backspace is
the page's, and its back is Esc. Where text is typed (the console's text
mode: a field's edit, the Code tab, a `textmode(True)` run) Backspace
deletes, so the wifi password field gets BACKSPACE=delete with no carve-out,
and the T-Deck goes back there by Mic+Backspace (`InputRouter._start_step`).
A page that edits without a field takes Backspace itself, by an action's
`chars="\b"` (`Layer.takes_char`): Calc's drops a digit on every keyboard,
the sprite tab's clears, and back there stays Esc, the chevron, B and the
T-Deck's Mic+Backspace. Files, Notes and My Art move to the Trash
by Del, and on the T-Deck, which has no Del, by the row menu (M)
and the foot. Its key hints draw the back key as it is there: ⌫ outside text,
Mic ⌫ inside (`moy_ui_hint_text`), and the directions as what moves there:
W A S D outside text, the trackball's sign where the letters type
(`moy_ui_hint_typing`: a completion's Pick in the Code tab and the Terminal).

**Leaving text never throws typing away, and in text Esc dismisses** (owner,
2026-12-07). A multi-line text (a Notes body, the Code buffer) keeps its
text however it is left. A one-line field's cancel puts back the text its
edit began from, and Ctrl+Z on the field then brings the dropped typing
back (`moy_ui_api_field`) until Enter confirms. Esc typed in a text editor
of an app's page drops its selection, then its focus (`Layer.dismiss`,
`PlayerTree.dismiss`): the page's keys are then the page's, and a tap in
the text, Enter or a typed character gives it the keys again. Only with
nothing focused is Esc back.

**The text chords of a keyboard without Ctrl.** Inside text the T-Deck's
Mic held with Z, Y, X, C, V or A is that letter's Ctrl chord (undo, redo,
cut, copy, paste, select all), and its Shift held with the trackball
extends the selection (`InputRouter._mic_ctrl`, `moy_kbd.c`'s raw pass).
A board's Super with C, V, X, Z, A or F is the Ctrl chord on every surface
but a game, as a Mac's Cmd is in the browser page (`_super_ctrl`).

**Every key is listed.** The Handbook's Shortcuts page names each verb's
keys per input and per host, generated from one table
(`runtime/host/shortcuts.py`, whose test fails a verb with no key on a
host). F1 opens the Handbook from every surface but a game: on the page
for the Editor's tab in front, else on Shortcuts (`InputRouter._help_key`).

**Raw keys.** Every Ctrl chord and Esc reach the Terminal (a shell's
interrupt, vi's INSERT); Ctrl+Shift+C and Ctrl+Shift+V are its copy and
paste, and the console's key and the Super chords are never its
(`runtime/apps/terminal_app.py`). A Ctrl chord the Code tab leaves unbound
is the Editor's (its Run chord among them, owner 2026-12-07), and Esc
there closes an overlay, then drops the selection (`CodeLayer.dismiss`),
and only then leaves the tab.

For a game holding the keys BACKSPACE reaches the game like any other key, in every input
mode (a text game's delete included, autorepeat or none). The way out is the
console's key (§9a): its pause menu's Quit returns control to whoever called `run` —
launcher or Editor, the app whose file the run opened (Files), or, for a cart's
module that its own main opened, that main, run again (`Spine.end_run`,
`runtime/system/cart_modules.py`).

One game leaves by Esc alone: the one Editor Junior's Play put full screen
(owner, 2026-12-01: "Esc should quit immediately"). Esc there docks it back
in Junior's frame with no pause card (`EditorApp.junior_full_back`), and Play
says "Esc to go back" as it opens (`JUNIOR_BACK_HINT`, by the input in use).
On a handheld that Play is the glass and Junior its caller
(`docs/media/junior_small_2026-12.md` §3.6): Esc, Select with Start and the
touch pad's button beside the game go back, and a notice names the console's
key, which opens the pause card there.
Every other game keeps the console's key and its pause menu.

A game is heard whatever holds the keys, but for Editor Junior's live game:
docked in Junior's frame, it plays on muted while the editor beside it holds
them, and is heard again once a tap gives them to it (owner, 2026-12-01). A
game in a desk window of its own, and the full Editor's playtest, are heard
beside any focused window (`InputPolicy.sound`, runtime/shell/input_policy.py).
A game that has ended is out of the mix, its session kept for the Music
editor's bank: a board's speaker feeder renders the focused session on the
VM's core whether it sounds or not.

### 9a. The console key (owner call, 2026-10-18)

Every device has one key the console keeps for itself, in every input mode, and no
cart ever reads it. It is the `start` button (`Workstation.system_key`,
`docs/history/look_2026-10.md` step 25a), and each input spells it once:

| input | the console key |
|---|---|
| a BLE or USB keyboard | its GUI key tapped (the simulator's Super, Cmd or Meta): it acts on its release, and only when no other key went down while it was held, so Super leads chords (`native/moy_input/moy_input.h`'s key events, 2026-10-21) |
| the T-Deck's keyboard | **Mic**: d0 bit 6 of the raw matrix, and in the C3's ASCII mode (which sends no byte for a bare Mic) Shift+Mic (`firmware/lilygo_t_deck_plus_mainline/README.md`); inside a text field being typed into too: a field's cancel there is Mic+Backspace, the T-Deck's back inside text (owner call 2026-12-07, reversing 2026-10-18's Mic cancel) |
| a gamepad | Start |
| the browser page | a lone Alt tap, which its hints name (2026-11-25: the OS takes Super before a page sees it, and no OS or cart takes a bare Alt; `firmware/web_runner/page_core.html`), a Meta tap where the page sees one (on a Mac Cmd is Ctrl), the page's ☰, and Esc during play. In a fullscreen the page asked for (the system menu's Full screen; F11 is the console's full key), it locks Super, Esc, Alt and Tab with the Keyboard Lock API where the browser has it (Chromium), so Super reaches the console, Esc the Terminal and Alt+Tab the desk's windows; a Mac's OS keeps Cmd+Tab and its Cmd is Ctrl here. While an Editor edit waits for its autosave the page asks before its tab closes (`web_boot._step`'s `unsaved`, page_tail.js's THE UNSAVED GUARD) |
| touch | the bar's Moy button, where a bar shows |

A tap over a fullscreen game opens the **pause menu**; anywhere else it opens the
**system menu** (the Moy button's, which takes no focus). Pressed again it closes
the one it opened, and **Esc** closes either and steps back (Options to the pause
menu, the pause menu to the game). The pause menu holds the run — no tick, no draw,
its `time()` and its music stopped where they are — and offers Resume, Restart (the
same cart from the top, the same caller) and Quit (return to caller; a library's
game to its library, as above); Resume gives
the cart its next frame as if no time passed. The console's settings are the bar's,
which shows over the paused game: its system menu's Settings and the control
center's Volume (owner, 2026-11-30). The desk shows no bar over a paused game, so
there the menu keeps Options, the console's Volume.
Over a game Editor Junior opens (its manifest's `editor`), the menu's first row
is **Fix in Junior**: the run ends and its game opens in Junior on the level it
was at, Moy's hint on what that level lacks (Moy's Jump as the user's own copy,
`Home.fix_in_junior`). A handheld draws that menu as four pictures, Fix, Resume,
Restart and Home; a desk has the row with the others, but over the game in
Junior's own frame.
Over a game that types and takes touch, whose picture the on-screen keyboard
would cover, **Keyboard** follows Resume and raises it
(`runtime/shell/console_osk.py`, OVER A GAME A FINGER PLAYS).
A game's own rows follow Resume (`menuitem`, `docs/moy_cart_api.md`);
those the card would not hold whole on its glass stand behind **Game menu**,
the card's second page, which B leaves for the first.
On a board with a desk, in console mode and on the desk alike, the menu over a
game full screen, or docked in the Editor's Run slot, has **Play in a window**
after Resume (owner, 2026-10-31): the run goes on where it stood in a desk
window of its own (`WindowedWM.play_in_window`; console mode gives the desk
back first), whose maximise is the way back to full screen. Over a game
already in a window the menu has no such row, and a handheld never offers it;
a handheld's menu has **Minimise** there instead (owner, 2026-11-03): the
game is held where it is in the running set and the console goes home.
Over an app cart on a handheld the system menu has **Minimise** after Home:
the app runs on in the running set and the console goes home, where Home
ends its run (owner, 2026-12-09; `docs/app_api_v1.md` §11).
On the desk the card is its game window's: a press off that window (the
Editor beside a docked or windowed game, the desk) resumes a paused game,
ends a stopped one as its Home does, and reaches the window under it, which
takes the keys (`PauseMenu.step_aside`).

The key acts when it comes up. **Held** for half a second (`START_HOLD_MS`) on
any board it opens the **task manager** instead (owner, 2026-11-03;
`docs/os_2026-11/processes.md` §6), from every surface, a text field
included, whose text it leaves as it was, and the on-screen keyboard under a
pad, whose Enter is Start's tap, typed on its release; the system menu's
Tasks and a desk keyboard's Ctrl+Shift+Esc open it too. A key pressed while
the console key is down makes a chord of it (owner, 2026-12-07): its hold
then opens nothing, whatever the chord did. From it the running games and apps are switched to or closed, and on a
handheld Home goes home with the game that played kept minimised. Held with a
pad's L or R it steps the screens instead (THE SCREENS, above).

Nothing reads a hold of BACKSPACE. A **`textmode(True)` game** reaches its pause menu through the console key
like any other, so it builds no way out for itself; `quit()` stays a cart verb
(`docs/moy_cart_api.md`), for a cart that ends itself.

A fullscreen game hides the bar and with it the Moy button, so a board whose only
input is touch has no console key during play. A touch-only exit gesture was
DECLINED by the owner (`firmware/guition_jc3248w535/README.md`); a visible button
is the way out instead (owner, 2026-12-01): on a console played by touch the
touch pad stands beside the game, a stick, A, B and a pause button that opens
the pause card the console key opens (`runtime/shell/touch_pad.py`). Over
a game that takes touch and fills the glass that button lies on the picture
(owner, 2026-12-28), in the corner the game's manifest names
(`docs/moy_cart_api.md`). A paired
keyboard's GUI key still works; tools and apps keep the bar's back. A mouse
moved keeps that pause drawn alone beside the game, whatever keys come, and
Esc held for `START_HOLD_MS` pauses every game, one that reads Esc as a key
included (a text game, a windowed one; `InputRouter._esc_hold`), while a
tap of Esc stays the game's but where it plays fullscreen (owner,
2026-12-07: a game can always be left).

The first full-screen game a new console plays by keys or a gamepad, with no
pause button on the glass, says which key that is, once after its setup: "Esc
pauses the game", Mic on the T-Deck, Start on a gamepad (`Notices.tell_pause`,
the row `pause_hint`).

---

## 10. Settings — a privileged system cart

Settings is an app like the Editor — a process the OS runs — but a *privileged* one
(`shell_architecture_v1.md` §2, issue #55). It is launched from the OS right zone (the
gear, or any tappable status icon deep-linking to its page), and it holds the
privileged verbs: wifi, brightness, time, OTA — the `make_system_api` surface of
`shell_architecture_v1.md` §2.2.

Wifi setup lives inside it, and here the exit model (§9) pays off directly: Settings
is a taskbar app, so it exits via the bar's back, so its password field's BACKSPACE=delete
works with no carve-out. The wifi keyboard problem is not solved by Settings — it is
*dissolved* by Settings being an ordinary taskbar app under §9's rule.

Settings carries the WIFI row and panel (scan/pick/password/connect/forget over
the injected wifi service), and because Settings is an app, wifi setup works
while a game keeps running. The panel is the one wifi implementation: the bar's
wifi widget opens it as a popover in both modes, and an app that asks for the
Wi-Fi page gets Settings' page in console mode (`docs/theme_and_shell_2026-11.md`
§8.6). The look — themes, their Day and Night modes, the semantic colour roles —
is `docs/theme_and_shell_2026-11.md` §2-§6's.

Two owner-facing diagnostics rows live here too (#68, both persisted, both default
OFF — together they are "kid mode"): **PERF DIAG** turns on the measurement
machinery (the capture meters and every periodic serial line — PERF, the diag
tick, the audio rate — each of which costs felt hitches, so it is never on for
play), and **DIAG SD LOG** separately gates the periodic
diag→SD write (~115ms every 20s) so a serial-attached measurement session runs
stutter-free; crash/cart-exit diag flushes happen regardless.

There is no Unknown sources switch in Settings: a compiled cart whose module
carries no signature (a cart somebody rebuilt from its source) runs at full
native speed when its consent grants `full_access`, the install prompt's "Full
access to the console" (`docs/os_2026-11.md` §1); without it the module is
ignored and the cart plays on the interpreter instead, with a short system
notice ("its fast copy isn't signed", `slow.unsigned`) saying so (2026-09-30, "A cart survives its
firmware") — never the blocking crash panel, either way. A module whose
signature is present and fails is refused either way
(`native/moy_wasm/README.md`, "An unsigned module").

---

## 11. The OS ↔ app contract — ~5 verbs each way

The whole conversation between the OS and an app is about ten verbs — versus the
93-distinct-member implicit `ws.*` surface it replaces (measured in
`docs/history/shell_os_architecture_v1.md` §1):

| Direction | Verb | Meaning |
|---|---|---|
| OS → app | `open(project)` | here is your project; you are now the active app |
| OS → app | `present(left_zone, canvas)` | here is your drawing surface + the lent bar region (§5) |
| OS → app | `route(input)` | this key/tap is yours |
| OS → app | `teardown()` | you are exiting; release everything |
| app → OS | `run(project)` | invoke the Player; I get control back on exit (§2) |
| app → OS | `commit(project)` | persist this state (the invisible auto-save, §7) |
| app → OS | `exit` | pop me off the stack / close my window |

**The OS owns:** the bar shell + right-zone status (§5), the back-stack / window
manager (§3), the Player invocation and its exit guarantee (§2), and the project
store + per-project undo journal on SD (§7).

**Privilege tiers stay as designed** (`docs/history/shell_os_architecture_v1.md`
§5.3): kid game carts talk only to the Player through the frozen `make_api` — the one
addition is `quit()` (§9). System carts (the Editor, Settings) additionally receive
`make_system_api` — the per-surface capability track is the part of the OS-arch doc
that remains open (the shipped shell moved the tabs' *data* access onto `Project`;
the draw toolkit still rides the `ws` seam). The contract above is the *shape* of the
boundary; the per-surface grant lists and their evidence live in the archived "how"
docs.

---

## 12. Perf guardrails baked into the UX

These are stated here — as UX-level invariants — precisely so the technical plan
cannot trade them away for architectural tidiness. All three come from the plan
reviews and the #66 ledger's central lesson (dispatch/call count beats pixel fill on
this hardware):

1. **The hot per-frame draw path is NOT routed through an indirection object.** A
   playing cart draws through the same direct path it does today; wrapping the canvas
   in a per-call boundary object would re-add the #43/#63 dispatch tax the native
   batching work spent months removing.
2. **The bar hides during play (§5), so the game owns the frame budget.** No chrome
   compositing, no bar redraw, no status polling on the game's clock.
3. **No per-frame events.** Whatever eventing the OS grows (see
   `shell_os_architecture_v1.md` §5.2's own caveats), its vocabulary is coarse —
   lifecycle, theme, navigation — never a per-frame or per-draw firehose.

A shell redesign that regresses #66's numbers has failed this spec regardless of how
clean its boundaries are.

---

## 13. The shipped modules

The extracted layer modules (`runtime/editors/code_layer.py`,
`runtime/editors/paint_layer.py`, `runtime/editors/map_editor_ui.py`, `runtime/editors/music_editor_ui.py`,
`runtime/editors/cards_layer.py`, `runtime/editors/block_editor_ui.py`) ARE the Editor's tabs, owned
by `runtime/editors/editor_app.py` (§6); `runtime/run/player.py` is the Player (§2);
`runtime/editors/project.py` is the project workspace + commit verbs (§7, §11);
`runtime/wm/wm.py` (`FullscreenStackWM`) is the small-screen window manager (§3); the
launcher/settings/bar layers are the launcher app, the Settings app, and the zoned OS
bar. `Workstation` (`runtime/shell/console.py`) is the kernel — see `runtime/README.md` for the
module map.
