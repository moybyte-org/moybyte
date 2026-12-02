# Moy's Maze: Sequencing First in Editor Junior (2026-12)

**Written:** 2026-12-02, after the owner's review of Moy's Jump (2026-12-02): before a child meets event-driven rules, the first lesson in Editor Junior should be a simple maze where the child stacks step blocks (`forward`, `turn left`, `turn right`, later `repeat` and `jump`), presses Play, and watches Moy walk the program step by step. This document also specifies concrete fixes for Moy's Jump's unclear level goals and its Level 7 brick-ceiling bypass.

This design builds on `docs/junior_learning_2026-12.md` (which remains the authority for rule-based Junior, tile kinds, Map, Paint, and Grow) and extends Junior with a **Step mode** for sequential carts. Where this document updates Moy's Jump's level layout or hint timing, the newer date wins per `.claude/rules/docs.md`.

---

## 1. Why sequencing comes before rules

Moy's Jump asks a 4-to-8-year-old who cannot read to grasp three abstractions at once on their very first screen:
1. **Event-driven programming** ("when X happens, do Y" rather than "do A, then B, then C").
2. **Actor-scoped pages** (rules live on Moy's page, the coin's page, the spikes' page, the flag's page, or the cloud's page).
3. **Debugging by omission** (guessing which rule is missing from a live platformer).

A maze starter (`+system_carts/moybyte.moys_maze.moy`, title **Moy's Maze**) separates those leaps. In Moy's Maze, there is one hero (Moy), one strip of steps, and one clear destination (the golden star). The child learns cause, order, and debugging first; Moy's Jump then introduces events, numbers, conditions, and multi-actor rules.

---

## 2. Prior art: what to take (and what to avoid)

| Tool | Core model | What Moy's Maze takes | What Moy's Maze avoids |
|---|---|---|---|
| **Bee-Bot** | Physical floor robot with relative commands (`forward`, `turn left`, `turn right`) and a Go button. | Concrete, embodied 90-degree turns and a single tactile Go/Play loop. | Invisible program state and the infamous "forgot to press Clear" bug; on Moybyte the entire step strip stays visible and editable. |
| **Lightbot** | Top-down/isometric puzzle grid with relative movement, explicit `jump` over obstacles, and step-by-step execution highlighting. | Highlighting the exact active block while the character animates, keeping turns as distinct visible animations, and introducing a `jump` tile late in the ladder. | Early abstraction jumps into procedures (`P1`/`P2`) and isometric perspective ambiguity for 4-to-5-year-olds. |
| **ScratchJr** | Horizontal left-to-right picture-block strip starting with a green flag, orange `repeat` wrapper with a number parameter, and zero text. | Horizontal strip reading left-to-right from a yellow/green Start flag, dot-based repeat counts, and color-coded block families matching Junior's existing palette. | Open-ended blank canvas with no first puzzle; Moy's Maze gives immediate visual targets before opening Map/Paint. |
| **Code.org Course A** | Scaffolded pre-reader puzzles with one new idea per stage, visual hints, and gentle error feedback. | Tight one-concept-per-level pacing and keeping the child's program intact on failure so debugging is one tap instead of rebuilding from scratch. | Screen-absolute compass arrows (`N`/`S`/`E`/`W`) where the owner specifically wants relative turtle steps (`forward`, `turn left`, `turn right`). |
| **Kodable** | Maze navigation with fuzzy characters, glowing paths, and visual loop containers. | High-contrast floor paths, clear star goals, and wrapping a `repeat` container visually around its inner step(s). | Lock-step gating that refuses to let a child skip ahead or experiment; Moybyte's "nothing is locked" rule stays intact. |

### Solving the 4-to-6-year-old relative-turn hurdle

Research on Bee-Bot and Lightbot shows that ages 4–6 struggle with mental rotation when a character faces down or left ("whose right is it?"). Moy's Maze mitigates this in three ways:
- **Unmistakable facing cue:** Moy has distinct 4-way sprites (eyes and visor facing forward) plus a bright green **forward chevron** protruding into the next cell whenever Moy is idle or turning.
- **Separate turn animation:** `turn left` and `turn right` rotate Moy 90 degrees in place (240 ms with a crisp wooden tick sound) without moving a cell, so the child sees the green chevron swing before the next `forward` fires.
- **Breadcrumb trail:** Every visited floor cell leaves a small green dot behind Moy, making the path history legible at a glance.

---

## 3. Building the step strip

![Moy's Maze on P4 Desk (1024x600) mid-run with Repeat container and active block highlighted](junior_maze_p4_1024x600.png)

### 3.1 Strip anatomy and tile vocabulary

The work area replaces multi-page rule strips with a single **Step Strip** (`MOY'S STEPS`) anchored by a yellow **Start flag** tile on the left and a dashed `+` slot at the end. Tiles wrap cleanly across rows (up to 6 tiles per row on the 1024×600 desk).

| Tile | Tint | Picture | Behaviour | Arrives at |
|---|---|---|---|---|
| **Start** | Yellow (`when`) | Green flag on a pole | Fixed anchor at index 0; marks where Play begins. | Level 1 |
| **Forward** | Blue (`move`) | Thick upward arrow with footstep dot | Moves Moy 1 grid cell in Moy's current facing direction. | Level 1 |
| **Turn Right** | Blue (`move`) | 90° right-elbow arrow | Rotates Moy 90° clockwise in place. | Level 2 |
| **Turn Left** | Blue (`move`) | 90° left-elbow arrow | Rotates Moy 90° counter-clockwise in place. | Level 3 |
| **Repeat ×N** | Orange (`time`) | Circular loop arrow with 2–5 dots | Container wrapping 1–3 inner step tiles; runs them `N` times. | Level 5 |
| **Jump** | Blue (`move`) | Arcing hop arrow over a blue puddle | Hops Moy 2 cells forward, clearing a 1-cell water puddle (cannot jump walls). | Level 7 |

### 3.2 Tap-to-add palette (zero nested pickers)

Unlike rule mode (which uses a modal picker because triggers and actions vary per actor), Step mode keeps a **persistent tap-to-add palette** pinned at the bottom of the work area:
- **Append:** Tapping any tile in the bottom palette appends it directly to the end of the strip (replacing the dashed `+` and sliding `+` one slot right) with a soft snap sound.
- **Insert:** Tapping an existing tile in the strip opens a compact inline popover right below that tile with: **Swap** (the other legal steps), **Insert before (`+`)**, and **Delete (bin)**.
- **Repeat container:** Tapping `Repeat` in the palette appends an orange container pre-loaded with count `3` (shown as Junior's dot row `•••`) and an inner dashed `+` slot already focused; the next palette tap lands inside the container. Tapping the repeat's dots cycles `2 → 3 → 4 → 5` (or opens Junior's dot picker). Tapping outside the container (or the outer `+`) resumes appending after the loop.
- **Progressive palette:** Only tiles introduced up to the current level appear in the palette on that level (Level 1 shows only `Forward`; Level 2 adds `Turn Right`; Level 3 adds `Turn Left`; Level 5 adds `Repeat`; Level 7 adds `Jump`). On Level 8 (Free Maze) all five appear.
- **Clear & Undo:** A trash icon at the right end of the palette clears the strip as a single Undo step, so accidental clears are always one tap from Junior's left-rail Undo button.

---

## 4. Play: step-by-step execution and wall bumps

### 4.1 Running the strip

Pressing the big green **Play** button switches it to an amber **Stop** button and runs the strip deterministically from Moy's start cell:
1. **Cadence:** Each step runs for **420 ms** (180 ms slide/turn/hop animation + 240 ms readable pause so a 5-year-old's eyes can track both the strip and the maze).
2. **Active highlight:** The currently executing tile wears a bright green halo and fill (`#00e436`). When executing inside a `Repeat` container, the inner tile lights up and a compact badge on the container's corner counts iterations (`1/3`, `2/3`, `3/3`).
3. **Stop / Edit resets cleanly:** Pressing **Stop** (or tapping any tile to edit) immediately stops the run and returns Moy to the start cell, clearing breadcrumbs.
4. **Reaching the star:** Landing on the star cell (even mid-program) plays a short celebration chime, lights up the level's star pill, shows a pulsing "Next level →" button beside Play, and records the star in `junior_stars`.

### 4.2 Wall bumps and puddle falls

![Moy's Maze on P4 Desk (1024x600) showing wall-bump debugging state](junior_maze_p4_bump_1024x600.png)

When a `Forward` step hits a wall (or lands in a water puddle without `Jump`):
1. **Playful bonk, never a reset:** Moy lunges 4 pixels toward the wall, bounces back into the current cell with a cartoon yellow/red impact spark and a soft rubber *boink* sound (for a puddle, a gentle splash and hop back). Execution halts right there.
2. **Pinpoint the bug:** The exact offending tile in the strip turns **red with a corner `×` badge**, and the status pill reads `Bonk! Wall at step N` (visible when **Aa** is on or as a red dot + step icon).
3. **Preserve the program:** The child's strip is **never erased**. Because Moy stays at the bump cell with breadcrumbs showing how Moy got there, the child can compare the maze against the red tile.
4. **One-tap fix:** Tapping the red tile opens the inline popover directly underneath it (swap to a turn, or delete). As soon as the child makes an edit — or presses Play again — Moy snaps back to the start cell and is ready to test the fix.
5. **Running out of steps early:** If the program ends before Moy reaches the star without bumping a wall, the last tile pulses gently in lavender, Moy looks toward the star, and the dashed `+` slot pulses to invite adding more steps.

---

## 5. The level ladder (8 levels)

Every level is an 8×6 cell grid inside the standard 160×120 game canvas (each cell 16×16 logical pixels, drawn 32×32 in Junior's 320×240 desk frame), leaving a crisp border and a level-star badge in the top-right corner.

| Level | Concept taught | Palette available | Maze shape & shortest solution |
|---|---|---|---|
| **1** | Stacking steps & pressing Play | `Forward` | Straight 3-cell hallway east (`Fwd, Fwd, Fwd`). |
| **2** | Turning right | `Forward`, `Right` | L-shaped corridor: 2 east, turn right, 2 south (`Fwd, Fwd, Right, Fwd, Fwd`). |
| **3** | Turning left & choosing turns | `Forward`, `Left`, `Right` | S-bend: 2 east, turn left, 1 north, turn right, 2 east. |
| **4** | Multi-turn planning & facing south/west | `Forward`, `Left`, `Right` | U-turn around a central wall pillar (forces turning while facing down/left, testing perspective-taking with the green chevron). |
| **5** | **Repeat** (one repeated straight) | + `Repeat ×N` | Long L-path: 4 east, turn right, 3 south. Solvable without `Repeat`, but Moy's bubble shows `Repeat ×4` and the level gives a bonus sparkle when solved in ≤4 strip slots. |
| **6** | **Repeat** (repeating a pattern) | `Forward`, `Left`, `Right`, `Repeat` | Staircase: 3 identical zig-zags (`Repeat ×3 [Fwd, Right, Fwd, Left]`). Teaches putting multiple steps inside one loop. |
| **7** | **Jump** over hazards | + `Jump` | Straight corridor with two 1-cell water puddles (`Fwd, Jump, Fwd, Jump`, or `Repeat ×2 [Fwd, Jump]`). |
| **8** | **Free Maze** (sandbox & bridge) | All 5 + Map/Paint | Open courtyard with Moy and a star; the Map tab pulses so the child can draw their own walls, puddles, and mazes for a friend to solve. |

Nothing is locked: the level pills `1`–`8` at the top of the work area let a child jump to any level at any time.

---

## 6. Telling a pre-reader what the goal is

A 4-year-old cannot read "Guide Moy to the star using Repeat." Every level communicates its goal through four wordless channels:
1. **Animated goal star:** The star pulses and sparkles on the maze floor from frame 0, while a faint animated dotted line briefly traces the corridor for 1.5 seconds when a fresh level opens (never giving away the blocks, only showing *where* Moy wants to go).
2. **Immediate picture card in Moy's bubble:** Unlike Moy's Jump today (which waits 15 seconds for a stall), Moy's bubble on Level 1 immediately shows `[Forward] → [Play]` with a gentle pointing hand on `Forward` in the palette until the first block is added, then on Play. On Level 5 (`Repeat`), Moy's bubble shows `[Repeat ×N] → [Moy] → [Star]`. On Level 7 (`Jump`), it shows `[Jump over puddle]`.
3. **Stall hints (2 tiers):**
   - After 2 wall bumps or 15 seconds without reaching the star, Moy's bubble shows the offending tile with an arrow to a suggested replacement (e.g., red `Forward` → blue `Turn Right` + `?`, as shown in the bump mockup above).
   - Tapping Moy or the bubble highlights the target palette button or offending tile with Junior's pointing hand.
4. **Audio cues:** Distinct, gentle pitched tones for snapping a block, stepping forward, turning, hopping, bonking a wall, and collecting the star make cause and effect audible without speech synthesis.

---

## 7. Handing over to Moy's Jump's rules

When the child earns the 7th star (completing Levels 1–7 of Moy's Maze):
1. **Celebration card:** Moy jumps beside the 7 lit stars and awards the **Pathfinder** console badge (a companion to Moy's Jump's **Game Maker** badge).
2. **Two-door choice in Moy's bubble:**
   - **Make your own maze** (opens Level 8 on the Map tab to draw custom mazes).
   - **Next adventure: Moy's Jump** (shows Moy's Jump's cover picture with an arrow — tapping it creates/opens the child's copy of Moy's Jump in Junior).
3. **Conceptual bridge:** On Moy's Jump's first open after Moy's Maze, the child already knows the left rail (Map, Paint, Music, Undo), the big green Play button, the dot numbers (`•••`), and Moy's hint bubble. What is new is simply that instead of stacking steps *before* Play, Moy's Jump puts a yellow **trigger** (`←→`, `A`, `always`) in front of each action strip so the game responds *while* you play.
4. **Grow to full Editor:** Tapping **Grow** on a Moy's Maze copy opens the full Editor's Blocks tab with the child's sequential step strip already compiled as real sequential blocks inside `on_start` (`maze_forward()`, `maze_turn("right")`, `repeat 3: ...`), so the transition from Step mode to Blocks/Python is lossless.

---

## 8. Input across touch, gamepad (CoreS3), and keys (T-Deck)

### 8.1 Touch (P4 desk and browser touch)

- **One-tap building:** Every palette tile and strip tile is 56–60 px square (matching Junior's finger-sized `TILE = 60` constant in `runtime/editors/junior.py`), with zero drag-and-drop required.
- **Drag-to-reorder (optional enhancement):** Holding and dragging a strip tile horizontally slides it to a new slot; a tap alone still opens the inline swap/delete popover so motor-impaired or very young children never need drag precision.
- **Touch controls hidden during Step mode:** Because Moy's Maze is programmed via the strip rather than steered live with a d-pad, the side touch d-pad (`touch_pad.py`) does not appear in Step mode — giving the maze viewport and Play button maximum room.

### 8.2 Handheld 320×240 (CoreS3 gamepad and T-Deck keys)

![Moy's Maze on 320x240 handheld showing compact maze, step strip, and gamepad hints](junior_maze_handheld_320x240.png)

On 320×240 hardware, Junior's full 1024×600 desk chrome does not fit. Step mode uses a dedicated **320×240 compact layout** (`+runtime/editors/junior_steps_compact.py` or a responsive branch of `+runtime/editors/junior_steps.py`) so kids on CoreS3 and T-Deck can play and edit Moy's Maze directly on-device without needing a browser:
- **Top bar (18 px):** Title (`Moy's Maze`), current level (`Lv 4`), and star icons.
- **Upper band (132 px):** Maze viewport (`208×128`) on the left, paired with a `90×128` side card holding the step counter (`STEP 2/5`), mini goal picture, and the green Play button.
- **Lower strip band (60 px):** Horizontally scrolling row of `36×36` step tiles with a bright lavender focus ring on the selected slot and green execution halo on the active step.
- **Bottom hint bar (18 px):** Input-aware controls drawn through `MOY_UI_ACT_*` hints.

| Action | CoreS3 (Gamepad) | T-Deck (Keyboard) |
|---|---|---|
| Move focus along strip / into repeat | D-pad `←` / `→` | `A` / `D` (or trackball) |
| Cycle tile type on focused slot (or add at `+`) | `A` (opens quick inline strip of legal tiles; `←`/`→` + `A` picks) | `Enter` or `L` (opens inline strip; `A`/`D` + `Enter` picks) |
| Quick-cycle focused tile without opening picker | D-pad `↑` / `↓` (cycles `Fwd → Right → Left → Repeat → Jump`) | `W` / `S` |
| Delete focused tile | `B` | `Backspace` or `K` |
| Run / Stop program | `Y` (or focus Play + `A`) | `Space` |
| Switch level | `X` (cycles level pills) or `Start` menu | `Tab` or `Esc` menu |

Notice the `↑`/`↓` (or `W`/`S`) quick-cycle shortcut: on a gamepad or keyboard, a child can build `Fwd, Fwd, Right, Fwd` in four seconds just by pressing `→`, `A`, `→`, `A`, `→`, `↓`, `A`, without ever navigating a nested menu!

---

## 9. What Junior's engine needs that it lacks today

Today's Editor Junior (`runtime/editors/junior.py`, `runtime/editors/junior_rules.py`, `runtime/editors/junior_hints.py`) assumes every cart is **event-driven rule strips** (`if <trigger>: <actions>` inside `on_update`). Supporting Moy's Maze cleanly without breaking rule mode requires six focused additions:

1. **Sequential mode flag in the manifest (`"mode": "steps"`):**
   In `manifest.json` under `"moybyte": {"junior": { ... }}`, add `"mode": "steps"` (defaulting to `"rules"` when omitted). When `"mode": "steps"`, `Junior` mounts the Step Strip view (`+runtime/editors/junior_steps.py`) instead of `junior_rules.py`'s multi-page rule editor, hides actor page tabs, and shows level pills + the bottom tap-to-add palette.
2. **Sequential block representation & container support in `blocks.json`:**
   `junior_rules.py` currently only parses flat top-level `if` / `always` / `on_start` strips (`Strip`) and rejects nested loops as `GREY` unreadable blocks. Step mode needs a small reader/writer over a single `on_start` script supporting:
   - sequential action blocks (`maze_fwd`, `maze_left`, `maze_right`, `maze_jump`), and
   - one level of `repeat N` container block (`repeat_n` in `runtime/editors/blocks_catalog.py`), compiling cleanly to a stepped coroutine or tick-indexed queue in `main.py` using existing cart verbs (`spr`, `mget`, `sfx`, `cls`, `rect` — preserving rule L4: no new moy-spec verbs).
3. **Live execution telemetry from the running cart (`_step_id`, `_step_iter`, `_bump_id`):**
   Today `Junior._follow()` only reads `level`, `won`, and the hero's `(x, y)` from the cart's namespace (`ws.ns`). To highlight the active block in sync with Moy's animation — and turn the exact offending tile red on a wall bump — the cart's hidden runner exposes three integer globals in `ws.ns`:
   - `step_id`: index (or `(outer, inner)` pair) of the currently executing block (`-1` when idle),
   - `step_iter`: current 1-based iteration inside a `repeat` container,
   - `bump_id`: index of the block that hit a wall/puddle (`-1` when none).
   Junior reads these each frame in `draw()`, keeping rule L1 intact (the cart remains a plain standalone game that plays identically outside Junior).
4. **Explicit Play-to-run lifecycle (no auto-run on edit):**
   In rule mode (`junior.py`), every edit calls `EditorApp.reload()` and immediately runs the live game loop. In Step mode, an edit reloads the level to its **ready/idle state** (Moy standing at the start cell with the green chevron pulsing) and waits for the child to press **Play** (which sets a run trigger or starts the cart with `cfg("go", 1)`).
5. **Compact 320×240 Junior entry for Step mode:**
   Currently `Junior.minimum()` (`runtime/editors/junior.py`) requires a desk-sized viewport and handhelds deny Junior modules (`runtime/editors/junior_pics.py`). Allowing Step mode's compact 320×240 screen on CoreS3 and T-Deck (using the existing `ui_draw` primitives and cart sprite sheet rather than the 46 KB desk `junior.moyjr` pack) lets every Moybyte board run the first lesson natively.
6. **Immediate goal-card hints in `junior_hints.py`:**
   Today `Hints` only shows a level's hint after `STALL_S = 15.0` seconds or `3` restarts, and on first open shows only the wrench card (`Hints.card`). Adding an optional `"goal_card"` entry per challenge in the manifest lets Moy's bubble show the level's wordless goal picture immediately upon entering a level (shared by both Moy's Maze and the improved Moy's Jump below).

---

## 10. Concrete fixes for Moy's Jump

The owner's review (2026-12-02) identified two concrete problems with Moy's Jump (`system_carts/moybyte.moys_jump.moy`):
1. **You don't really know how to pass each level** without waiting for stall hints or reading text.
2. **Level 7 can be beaten without riding the moving cloud** by jumping on top of the red ceiling bricks.

### 10.1 Fixing the Level 7 brick bypass

![Moy's Jump Level 7 fixed with solid brick roof to top edge, cloud track, and immediate goal bubble](moys_jump_level7_fix_1024x600.png)

**Root cause:** In `system_carts/moybyte.moys_jump.moy/map.moymap`, Level 7 places a single horizontal row of brick tiles (`0x13`) on **row 8** (columns 4–15), with empty air on **rows 0–7** above it. Because Level 3 already required the child to raise Moy's jump to 5+, Moy easily jumps 5 cells up from row 12 onto the top of row 8's bricks, walks across the roof, and drops onto the flag — completely ignoring the cloud.

**Concrete fix:**
- **Fill rows 0–8 (columns 4–15) solid with bricks (`0x13`)** all the way to the top edge of the screen. Because Moy's body enforces a ceiling at row 0 (`docs/junior_learning_2026-12.md` §2.3), there is no air space above the bricks to land on. Moy must travel *under* the brick overhang across the 10-cell chasm via the cloud.
- **Add a subtle dotted track backdrop tile** spanning row 12 from the cloud's right edge to the far ledge (with a small white arrowhead pointing right). This visually anchors the cloud as a horizontal shuttle rather than decorative background scenery.

### 10.2 Making every level's goal clear without reading

Today, a child entering a new level of Moy's Jump sees Moy's bubble empty (or showing only the wrench + 6 stars) and must stall for **15 seconds or 3 deaths** before Hint 1 even explains what is broken. Worse, on Levels 4, 5, and 6, touching the broken object (silent coins, harmless spikes, dead flag) gives zero immediate feedback.

**Two systemic fixes across all of Moy's Jump:**
1. **Show the level's goal card immediately in Moy's bubble on level entry** (no 15-second wait). The bubble displays a 3-picture comic strip of *what should happen* (never the exact button clicks — those stay in Hint 2 when the child taps Moy or stalls). Also ring the relevant actor's page tab with a subtle gold glow when the child stalls once.
2. **Instant "broken feedback" on contact:** When Moy bumps a broken door, silent coin, harmless spike, or dead flag, pop a 1-second miniature `?` speech bubble *directly above that object in the game world* and pulse Moy's corner bubble — cutting the "what do I do?" wait from 15 seconds to 0 seconds.

**Per-level concrete fixes (Levels 2–7):**

| Level | Current pain point | Concrete fix |
|---|---|---|
| **2 (Jump)** | The 8×8 wrench sign beside `A` is hard to read as "fix me"; child doesn't know why pressing `A` does nothing. | Immediate bubble shows `[Moy] + [A] → [Moy arcing over gap]`. Replace the tiny 1-tile wrench with a clearer 2-tile dashed jump-arc backdrop drawn right over the gap (like a dotted ghost trajectory). |
| **3 (Number)** | Child sees a 5-tile wall, tries jumping, hits the wall, and thinks the wall is unjumpable. | Immediate bubble shows `[Moy jumping low ✕]` → `[jump •••••• ✓]`. Draw a subtle vertical height-mark ruler (dots on the brick wall) showing the wall is 5 tall, matching Junior's dot numbers. |
| **4 (Sound)** | Child collects all the silent coins, hits the closed door, and has no idea *why* the door won't open — the 8×8 coin+note door face is too tiny to parse. | Make the door a **2-tile tall musical gate** with a large bright music note (`♪`) that pulses and shakes with a muted-speaker icon whenever Moy touches it. Immediate bubble shows `[Moy + Coin] → [Speaker ♪] → [Door opens]`. Also lower stall trigger to **1 touch of the closed door** instead of 15 seconds. |
| **5 (Spikes)** | Pedagogical mismatch: a 5-year-old who walks safely over harmless spikes thinks "awesome!" and has no intuition for *why* they should make spikes hurt Moy to open a door. | **Reframe the visual story:** Draw a bright red "hazard test" gate with a clear `[Moy on spike → ↻ restart]` icon, and animate a little red light on the gate blinking when Moy walks over the spikes unharmed. Immediate bubble shows `[Moy + Spike] → [↻] → [Gate opens]`. Trigger Hint 1 immediately the first time Moy touches the closed gate after walking over the spikes. |
| **6 (Flag)** | Child touches the flag, nothing happens, and they stand there confused for 15 seconds. | The moment Moy touches the flag and the level does *not* advance, pop a `?` over the flag and immediately show Moy's bubble: `[Moy + Flag] → [Next level →]`, with the flag's page tab glowing gold. |
| **7 (Cloud)** | Bricks on row 8 can be jumped over; the cloud looks like a static ledge. | Fill bricks solid from **rows 0–8** (eliminating the bypass), add the dotted horizontal track across the gap, and show `[Cloud] → [Move →] → [Flag]` immediately in Moy's bubble with the cloud tab ringed in gold. |

---

## 11. Build order (proposed)

1. **Moy's Jump quick wins first:** Apply Level 7's solid brick roof (`map.moymap`), immediate goal-card bubbles in `runtime/editors/junior_hints.py`, and instant contact-stall triggers on Levels 4–6.
2. **Junior Step mode engine:** Add `"mode": "steps"` to the manifest reader, `repeat_n` block support in `runtime/editors/blocks_catalog.py` / `runtime/editors/blocks.py`, live telemetry (`step_id`, `step_iter`, `bump_id`), and `+runtime/editors/junior_steps.py` for the 1024×600 desk.
3. **Moy's Maze cart:** Author `+system_carts/moybyte.moys_maze.moy` with Levels 1–8, 4-way Moy sprites with green facing chevron, star goal, puddles, and audio cues; wire the Level 7 completion handover to Moy's Jump.
4. **Handheld 320×240 compact Step mode:** Add the split-screen 320×240 view and D-pad / WASD quick-cycle controls so CoreS3 and T-Deck run Moy's Maze natively.
