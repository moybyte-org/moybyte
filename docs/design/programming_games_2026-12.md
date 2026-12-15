# Programming Games and the Learn-to-Make-Games Tree (2026-12)

**Written:** 2026-12-02. Settled by the owner (2026-12-02) across four design pillars:
1. **Standalone games, not editor lessons:** Each lesson is its own `.moy` game cart on every board (T-Deck 320×240, CoreS3 320×240, phones, P4 desk 1024×600, browser), modeled on **well-known existing games** (Lightbot, Kodable, Simon, Loom, Rhythm Heaven, Drawn to Life, ChuChu Rocket!, Mario Maker 2, Cargo-Bot, 7 Billion Humans) — never "Editor Junior in a locked lesson mode."
2. **One shared kit:** All learning games build from **one generated kit** (sprites, Junior tile pictures, sound bank, Moy bubble/stars) derived from Junior's own art (`native/moy_ui/icons/junior/junior_art.py`, `native/moy_ui/icons/blocks/block_picture_art.py`, `runtime/editors/junior_music.py`), never hand-copied into each cart.
3. **Real game depth:** 30–40 levels in worlds for **Moy's Maze** (and 24–32 rounds/levels in worlds for every sibling game), each world introducing one twist and ending in a free/make-your-own level, plus optional 3-star replay challenges.
4. **One wordless story tying the tree together:** **The Great Glitch on Moy Island** — Moy restores five scattered Golden Cartridge Shards across a living world map, culminating in the **Game Castle capstone: Moy's Jump in Editor Junior** (while keeping every node and Junior open anytime per #354).

This document also preserves the **Moy's Jump fixes** (§6), which a separate worker is implementing independently.

---

## 1. Survey of programming and coding games

### 1.1 Comparative survey (25 games and systems)

| Game / System | Concepts taught | Age | Program building & controls | Wordless goal & failure cues | Level progression |
|---|---|---|---|---|---|
| **Lightbot Jr** | Sequencing, debugging, simple loops, basic procedures (`P1`) | 4–8 | Tap icon tiles (`fwd`, `left`, `right`, `jump`, `bulb`) into a `MAIN` grid; press Play. | Blue tiles must be lit; active tile highlights as bot moves; failed jump bumps in place; program stays intact. | ~42 bite-sized levels; one new icon per chapter, gentle ramp for pre-readers. |
| **Lightbot** (Original / Code Hour) | Procedures (`P1`/`P2`), overloaded procedures, recursion, conditionals | 9+ | Tap/drag icons into fixed-size `MAIN`, `P1`, `P2` slots; Play/Reset. | Same blue-tile lighting and step highlight; slot limits force refactoring when `MAIN` runs out of room. | Steep puzzle ramp across Basics, Procedures, and Loops; tight slot budgets. |
| **Cargo-Bot** | Subroutines (`P1`–`P4`), loops, conditional color registers, state | 6–12+ | Tap crane arrows + color-condition modifiers into `PROG 1–4` rows; Play/Speed slider. | Target crate stack shown beside live stack; crane crashes/drops crate on error; gold stars for shorter programs. | 36 puzzles in 6 packs (Tutorial to Impossible); deceptively deep algorithmic ramp. |
| **Robot Turtles** | Sequencing, debugging ("Bug!"), obstacles, functions ("Frog") | 4–8 | Physical cards (`fwd`, `left`, `right`, `laser`, `frog`) laid in a row; adult executes. | Turtle reaches jewel; bumping a stone wall bounces back; "Bug!" card undoes the mistake immediately. | Rulebook unlocks ice walls, crates, lasers, and function cards incrementally. |
| **Kodable** | Sequencing, conditions (colored tiles), loops, functions, later JS | 4–10 | Drag directional arrows + condition tiles into a horizontal slot tray; Play. | Fuzzy rolls along glowing track collecting 3 stars; wrong direction bonks wall and stops; slot cap teaches loops. | 80+ levels across Smeeborg, Aquatopia, Bug World + Maze Maker. |
| **Box Island** | Sequencing, loops, conditionals, variables, debugging | 6–9 | Tap/drag large visual command tiles on a 3D island grid; Play. | Hiro collects clocks/stars to reach portal; bumps wall or stops short with animated shrug; active block glows. | 100 levels in concept chapters (Sequences → Loops → Conditionals). |
| **Code.org Course A & Pre-reader Express** | Sequencing, debugging, loops, events, basic storytelling | 4–7 | Drag large icon-only compass blocks (`N/S/E/W` + `repeat`) vertically under `when run`. | Angry Bird / Scrat moves to pig/acorn; wrong turn crashes with cartoon animation; hints highlight offending block. | Tightly scaffolded 12-lesson tracks: unplugged → drag → sequencing → loops → events. |
| **Code.org Hour of Code** (Minecraft, Frozen, Star Wars) | Sequencing, loops, conditionals, events, geometry | 6–14 | Blockly vertical snapping (text + icons); Run / Step buttons. | Character mines block, draws snowflake, or collects scrap; step-by-step execution highlights active block. | 10–15 themed puzzles ending in a free-build sandbox level. |
| **ScratchJr** | Events (green flag, tap, bump, message), motion, loops, multi-sprite parallelism | 5–7 | Horizontal left-to-right color-coded picture strips; numeric keypad for counts; zero text. | Open sandbox (no failure state); active block pulses while sprite animates across stage. | Unstructured creative canvas; relies on external activity cards. |
| **Bee-Bot / Blue-Bot** | Relative turtle movement (`fwd`, `back`, `left`, `right`), estimation, debugging | 3–7 | Physical directional buttons on robot's back (Blue-Bot adds Bluetooth tablet strip); press `GO`. | Robot drives across floor mat; wrong turn drives off-target; notorious "forgot Clear" bug on Bee-Bot. | Teacher/parent floor mats (shapes, alphabet, treasure grids). |
| **Cubetto** | Sequencing, relative turns, subroutines (Function block) | 3–6 | Tactile wooden blocks placed into a 12-slot snake track + 4-slot Function tray; big blue Go button. | LED lights under each slot as wooden cube rolls across cloth story map; no screen or text. | Storybooks and themed adventure maps; linear track → Function tile. |
| **Botley** | Sequencing, loops, if/then obstacle detection, black-line following | 5–9 | Handheld remote programmer with arrow/loop/if buttons + Transmit; physical obstacle cards. | Robot beeps and swerves around objects or stops short; hidden-feature codes reward play. | Activity cards from 3-step lines to 80-step obstacle courses. |
| **Osmo Coding** (Awbie, Jam, Duo) | Sequencing, parameters, loops (Awbie); musical loops (Jam); parallelism (Duo) | 5–10 | Magnetic physical blocks with rotating dials + number tiles scanned by tablet camera; Play block. | Awbie walks to strawberries; bumps trees harmlessly; Jam animates characters on beat; Duo syncs two heroes. | Three progressive apps: Awbie → Jam → Duo. |
| **Run Marco!** | Sequencing, loops, `repeat until`, conditionals | 6–12 | Drag-and-drop visual code blocks into a vertical stack; Play. | Marco/Sophia walks jungle tiles to temple goal; falls or bumps cleanly; stars reward shorter loops. | 36 story levels across jungle/ruins; block caps push loops and conditions. |
| **Code Karts** | Pre-reader sequencing, spatial planning, binary switches | 4–7 | Drag directional arrow bricks into a horizontal track tray; press Go. | Race car drives to checkered flag; crashes or misses finish visually; rival car adds optional pacing. | 70+ tracks from 2-brick straightaways to switch-activated gates. |
| **SpriteBox Coding** | Sequencing, parameters, loops, debugging, syntax transition | 5–10 | Hybrid: live platformer d-pad to reach coding spots, then icon strip (later Swift/Java text) to summon platforms. | Character runs/jumps live; code spawns missing stairs/blocks; wrong code leaves gap visible immediately. | World map of platformer stages swapping icon tiles for real syntax later. |
| **Rodocodo** | Sequencing, loops, functions, conditionals, debugging | 4–11 | Tap/drag icon blocks into a tray; Run with live step highlight. | Cat walks maze to goal; stops short or hits wall cleanly; zero reading in 4–7 track. | Two tracks (4–7 and 8–11), 40+ levels per concept with 3-star targets. |
| **Tynker** | Visual blocks → Python/JS, events, physics, game creation | 5–14 | Blockly-style vertical drag-and-drop (icon-only in Tynker Jr); transitions to text IDE. | Character completes quest goals; animated hints and step highlights; sandbox studios. | Gamified multi-world courses into open game-maker studios. |
| **Swift Playgrounds** | Real Swift syntax, functions, `for`/`while` loops, conditionals, variables | 9+ | Tap-to-insert autocomplete bar or type Swift code beside a 3D Byte world; Run / Step Slowly. | Byte collects gems and toggles switches; bumping walls plays clear animations; text hints explain errors. | Structured "Learn to Code 1 & 2" chapters into open Swift templates. |
| **CodeCombat** | Real Python/JS syntax, methods, loops, `if/else`, variables, arrays | 9–16 | Text editor with live autocomplete beside a top-down fantasy RPG; Run. | Hero attacks ogres or grabs gems; red error marker + speech bubble on syntax/logic failure. | RPG campaign map (Kithgard Dungeon → Backwoods Forest → Desert → Mountain). |
| **Baba Is You** | Boolean/rule logic, state transformation, indirection, debugging | 8+ | Direct 4-way movement (d-pad/keys) pushing physical `NOUN IS PROPERTY` word blocks on a 2D grid. | Zero tutorial text; changing `WALL IS STOP` to `WALL IS WIN` immediately changes world physics; instant Undo. | Overworld map with themed rule clusters; each level teaches one systemic insight. |
| **Human Resource Machine** | Low-level assembly (`INBOX`, `OUTBOX`, `COPYTO`, `JUMP`), registers, loops | 10+ | Drag instruction cards into a numbered vertical list with jump-arrow wires; Run / Step / Speed slider. | Office worker carries numbered boxes from INBOX to OUTBOX; boss rejects wrong output with visual mismatch. | 40+ "years" of office tasks; optional size and speed optimization challenges. |
| **7 Billion Humans** | Parallelism, concurrency, swarm coordination, spatial `if` | 10+ | Same drag-and-drop visual assembly, but one script runs simultaneously on every worker. | Workers carry data cubes to target tiles; collisions and deadlocks show immediately in slow-mo. | 60+ puzzles introducing parallel sorting, synchronization, and race avoidance. |
| **SpaceChem** | Dual-thread pipelines, synchronization, state machines, spatial routing | 12+ | Mouse-heavy hex/grid track placement for two colored waldos (red/blue) + instruction symbols. | Target molecule diagram vs. live output; waldo collisions shatter reactor immediately. | Planet campaign from simple bonds to multi-reactor chemical plants. |
| **Opus Magnum** | Mechanical spatial programming, timing cycles, pipelining | 12+ | Place arms, tracks, and glyphs on a hex board + program multi-track horizontal timeline. | Target alchemical product beside live board; arm collisions highlight colliding atoms and pause. | Story chapters + unconstrained board; cost/cycles/area histograms. |
| **TIS-100** | Multi-core assembly, message passing (`MOV LEFT, ACC`), memory constraints | 14+ | Raw keyboard text entry across 12 tiny fixed-line assembly nodes + PDF manual. | Input/output numeric tables turn red on mismatch; step-by-step debugger shows live registers. | ~25 node-corrupted puzzles; pure optimization under hardware constraints. |

### 1.2 What fits a 320×240 handheld — and what doesn't

**Fits 320×240 (T-Deck keyboard/trackball & CoreS3 gamepad):**
- **Fixed-slot horizontal strips** (Lightbot, Kodable, Cubetto, Code Karts): `←`/`→` moves focus; `↑`/`↓` quick-cycles tiles in place. Zero drag-and-drop.
- **High-contrast top-down 2D grids** (8×6 to 10×7 cells at 18–23 px/cell): crisp on 320×240 with zero isometric turn confusion.
- **4-way chord/action pads** (Simon-style 4-chord pads mapped to `← ↑ ↓ →`, or a 5-stamp bottom tray): instant muscle memory on a gamepad or WASD.
- **Deterministic step-by-step execution + preserved programs + instant pinpoint error**: never erase the child's strip on a wall bump; highlight the exact offending tile red.

**Does NOT fit 320×240:** Freeform 2D drag-and-drop canvases (Blockly, SpaceChem, Opus Magnum), text-heavy syntax IDEs (Swift Playgrounds, CodeCombat, TIS-100), and invisible program state (original Bee-Bot).

---

## 2. One shared kit for every learning game

All learning games share **one generated visual and audio kit** so every game feels like one world — and like Editor Junior itself — without copying art by hand into each cart.

| Kit part | Single authoritative source | What it provides |
|---|---|---|
| **World & character sprites** | `+tools/moy_kit/world.moygfx` (promoted from `system_carts/moybyte.moys_jump.moy/sprites.moygfx`) | Moy (idle, walk, blink, jump, 4-way facing), star, bonus gem, coins, spikes, flag, cloud, Ground bricks & grass, Backdrop bushes, water puddles, timed gates, switches, plus the 12 story sprites (Glitch Cloud, 5 Golden Shards, awake/asleep bird). |
| **Junior picture tiles** | `native/moy_ui/icons/junior/junior_art.py` + `native/moy_ui/icons/blocks/block_picture_art.py` | Every Junior tile picture (`start`, `walk`, `jump`, `repeat`, `wait`, `again`, `next`, `music`, `sfx`, `paint`, `level`, `rules`, `eye`, `trash`, plus directional arrows) rendered into one colour atlas (`images/kit_tiles.moyimg`) in MOY64 indices. |
| **Sound bank** | `runtime/editors/junior_music.py` (`CHORDS`, `INSTRUMENTS`, drums, ready sounds) + `+tools/moy_kit/sfx.json` | One canonical `sounds.json` holding the 4 chords (`C`, `F`, `G`, `Am`), 3 instruments (`piano`, `game`, `flute`), drums, shared game SFX (`snap`, `step`, `turn`, `jump`, `boink`, `splash`, `coin`, `gate`, `win`), and 3 story jingles. |
| **UI look & helpers** | `+tools/moy_kit/kit_ui.py` | Shared helpers for Moy's speech bubble, MOY64 Night/Day tile frames (`_TINT_NIGHT`/`_TINT_DAY` from `runtime/editors/junior.py`), active green run halo, red bump `×` badge, Junior dot numbers (`•••`), and 3-star pills. |

**How carts stay self-contained with zero manual copies:** A build-time generator (`+tools/make_learning_kit.py`, mirroring `tools/make_icons.py`) supports `build` (syncing derived `sprites.moygfx`, `flags.moyflags`, `images/kit_tiles.moyimg`, `sounds.json`, and `+kit_ui.py` into every learning cart in `+tools/moy_kit/carts.json`) and `check` (wired into `tools/preflight.sh` to fail on any drift). At runtime, every cart uses only standard `docs/moy_cart_api.md` verbs (`spr`, `image("kit_tiles")`, `sfx`, `music`, `mget`/`fget`) — zero new moy-spec verbs, 100% portable across every tier.

---

## 3. Reference-game foundations for every tree game

Every game in the Learn-to-Make-Games tree is built on **proven mechanics from well-known existing games** — never invented from scratch and never modeled on Moybyte's own carts:

### 3.1 Moy's Maze ← **Lightbot Jr** + **Kodable** + **Box Island**
- **References:** [Lightbot](https://lightbot.com/) ([Wikipedia](https://en.wikipedia.org/wiki/Lightbot)), [Kodable](https://www.kodable.com/), [Box Island](https://www.radiantgames.is/boxisland/).
- **What it takes:** Fixed-slot horizontal command strip, live active-block highlight during step execution, and preserved programs on failure (Lightbot Jr); high-contrast 2D maze corridors, visual `Repeat` containers, and optional 3-star efficiency/pickup replayability (Kodable & Box Island).
- **Changes for 4–8 on 320×240:** Flat top-down 8×6 / 9×6 grid (eliminating Lightbot's isometric turn confusion), green forward chevron on Moy, `↑`/`↓` (`W`/`S`) quick-cycle tile swapping for d-pad/keyboard, and zero reading required.

### 3.2 Pixel Lab ← **Drawn to Life** + **Picross (Nonograms)** + **Mario Paint**
- **References:** [Drawn to Life](https://en.wikipedia.org/wiki/Drawn_to_Life), [Nonogram / Picross](https://en.wikipedia.org/wiki/Nonogram).
- **What it takes:** Drawing an object (key, bridge, costume) and immediately watching it digitize into a live playable scene (Drawn to Life); bounded pixel-grid reveal puzzles with crisp cell-by-cell satisfaction (Picross); mirror symmetry and bucket-fill joy (Mario Paint).
- **Changes for 4–8 on 320×240:** Replaces Picross's numeric row/column math with visual ghost-silhouette and mirror-half guides (pre-reader friendly); caps the grid at Junior's 8×8 sprite size (16×16 px cells on 320×240) with D-pad + `A` paint / `B` erase and Junior's 12 MOY64 swatches.

### 3.3 Echo Chords ← **Simon** + **Loom** + **Osmo Coding Jam**
- **References:** [Simon (electronic game)](https://en.wikipedia.org/wiki/Simon_(game)), [Loom](https://en.wikipedia.org/wiki/Loom_(video_game)).
- **What it takes:** Four big colour-coded musical pads that light up and play a sequence you echo back (Simon); 4-note musical phrases that act as world spells opening gates and waking sleeping birds (Loom); looping beat + instrument/drum layering (Osmo Coding Jam).
- **Changes for 4–8 on 320×240:** Maps the 4 pads directly to Junior Music's 4 chord chips (`C` amber `←`, `F` blue `↑`, `G` green `↓`, `Am` pink `→`) for instant gamepad/WASD reflex; replaces Simon's harsh buzzer/reset with a gentle funny *bloop* and immediate replay.

### 3.4 Foley Stage ← **Rhythm Heaven** + **WarioWare D.I.Y.** + **Incredibox**
- **References:** [Rhythm Heaven](https://en.wikipedia.org/wiki/Rhythm_Heaven), [WarioWare D.I.Y.](https://en.wikipedia.org/wiki/WarioWare_D.I.Y.), [Incredibox](https://en.wikipedia.org/wiki/Incredibox).
- **What it takes:** Quirky 4-second cartoon vignettes where you press `A` on the exact audiovisual cue (Rhythm Heaven); ultra-short microgame framing (WarioWare D.I.Y.); snapping sound icons onto animated characters to mix a playful soundtrack (Incredibox).
- **Changes for 4–8 on 320×240:** Adds generous visual timing rings around Moy's coin/jump/bonk beats (so 5-year-olds aren't punished by strict millisecond windows) and celebrates silly mismatched sounds (a coin going *boink!*) with a funny `?` over Moy and instant retry.

### 3.5 Trick Moy! ← **ChuChu Rocket!** + **Lemmings** + **Super Mario Maker 2**
- **References:** [ChuChu Rocket!](https://en.wikipedia.org/wiki/ChuChu_Rocket!), [Lemmings](https://en.wikipedia.org/wiki/Lemmings_(video_game)), [Super Mario Maker 2](https://supermariomaker.nintendo.com/) ([Wikipedia](https://en.wikipedia.org/wiki/Super_Mario_Maker_2)).
- **What it takes:** Autonomous characters running a grid maze while the player edits tiles to steer their route (ChuChu Rocket! & Lemmings); building a course and verifying it is genuinely beatable before clearing (Mario Maker 2's Clear Check).
- **Changes for 4–8 on 320×240:** One AI Moy with a bright green trail and live step counter (`STEPS 14 / 12`) instead of frantic real-time swarms; turn-based build-then-test loop (`Y` = Test AI) so kids build calmly with Ground, Backdrop, and Things on an 8×6 grid.

### 3.6 Capstone: Moy's Jump in Editor Junior ← **Game Builder Garage (Checkpoints)** + **Super Mario Maker 2** + **WarioWare D.I.Y.**
- **References:** [Game Builder Garage](https://en.wikipedia.org/wiki/Game_Builder_Garage), [Super Mario Maker 2](https://en.wikipedia.org/wiki/Super_Mario_Maker_2), [WarioWare D.I.Y.](https://en.wikipedia.org/wiki/WarioWare_D.I.Y.).
- **What it takes:** Fixing broken mechanics inside a real playable game using the real creation tools (GBG Checkpoints); instant edit-to-playtest platformer loop (Mario Maker 2); compact 1-screen game editing (WarioWare D.I.Y.).
- **Changes for 4–8 on Moybyte:** Zero dialogue walls — wordless picture strips, instant `?` bubbles on broken objects, and all five unlocked pieces from the tree ready to combine.

### 3.7 Beyond: Bot Factory & Signal Yard ← **Cargo-Bot** + **Human Resource Machine** + **7 Billion Humans**
- **References:** [Cargo-Bot](https://twolivesleft.com/CargoBot/), [Human Resource Machine](https://en.wikipedia.org/wiki/Human_Resource_Machine), [7 Billion Humans](https://en.wikipedia.org/wiki/7_Billion_Humans).
- **What they take:** `MAIN` + `P1` subroutine trays and colour-conditional modifiers (Cargo-Bot); visible inbox-to-outbox crate sorting (Human Resource Machine); concurrent execution with slow-motion collision replay (7 Billion Humans) + colour-matched message envelopes (ScratchJr).
- **Changes for 7–12 on 320×240:** Picture tiles only (no assembly text), 2 compact trays (`MAIN` 6 slots, `P1` 4 slots) toggled with `X`/`Tab`, and strictly 2 cooperative robots (Moy & Pip) in Signal Yard so both strips fit on one 320×240 screen.

---

## 4. Level depth, worlds, and 3-star replayability

### 4.1 How reference games pace levels and worlds

Classic puzzle games never stop at 10 levels — they group short, joyful levels into **themed worlds** and layer **optional challenge stars** so younger kids clear the main path while quick kids replay for mastery:
- **Cut the Rope:** Themed *Boxes* (~25 levels each), introducing 1 new gadget per box; 3 optional stars placed along side paths drive replayability.
- **Angry Birds:** Themed *Episodes* (15–21 stages each); 3-star score thresholds reward unused birds (efficiency).
- **Lightbot Jr:** ~42 bite-sized stages across concept chapters (Basics → Procedures → Loops).
- **Kodable:** 80+ levels across Smeeborg, Aquatopia, and Bug World, paired with *Maze Maker* free-build sandboxes.
- **Box Island:** 100 levels in progressive chapters with fewest-steps stars.

**Moybyte's pacing standard:** Every tree game ships **24 to 36 levels/rounds organized into 4 to 6 themed worlds** (6–8 levels per world). Every world introduces **one new tile or twist**, ends with a **Free / Make-Your-Own sandbox level**, and supports **optional 3-star replay challenges**:
- ★ **Star 1 (Clear):** Beat the level any way you like (always unlocks the next level!).
- ★ **Star 2 (Tidy / Par):** Beat within the par slot count, brick budget, or first-try accuracy.
- ★ **Star 3 (Bonus Challenge):** Grab an optional side-path **Bonus Gem** (Cut the Rope style!), beat an extra-long AI path (`≥ K+4`), or nail a perfect beat.

### 4.2 Moy's Maze: 36 levels across 6 worlds

**Cart:** `+system_carts/moybyte.moys_maze.moy`.
**Shared Junior tile arrival:** `start` & `fwd` (W1 L1), `right` (W1 L2), `left` (W1 L3), `repeat ×N` (W2 L7), `wait` (W3 L13), `jump` (W4 L19), switches `B`/`D` (W5 L25), mastery mixes (W6 L31).

#### World 1: Meadow Path (Levels 1–6 — Compact ASCII Maps)
Legend: `#` wall, `.` floor, `S` Moy start (facing East `→`), `*` goal star, `g` optional Bonus Gem (Star 3).

**L1 — First Steps** *(Tiles: `Fwd` | Par: 3)*
```
########
########
#S..*###
########
########
########
```
**L2 — Right Turn** *(+ `Right` | Par: 5)*
```
########
#S..####
###.####
###*####
########
########
```
**L3 — Left S-Bend** *(+ `Left` | Par: 8)*
```
########
###..g*#
#S..####
########
########
########
```
**L4 — U-Turn** *(Facing South/West | Par: 10)*
```
########
#S...###
####.###
#*..g###
########
########
```
**L5 — Pillar Courtyard** *(Choice of routes | Par: 12)*
```
########
#S.#.g.#
##...#.#
####.#*#
########
########
```
**L6 — Free Meadow** *(Sandbox)*
```
########
#S.....#
#......#
#.....*#
#......#
########
```
*(Toggle walls/gems freely and test any path!)*

#### Worlds 2–6: Full Level List (Levels 7–36)

| World | Lv | Name | New twist / focus | Par (★2) | Bonus Gem / ★3 |
|---|---|---|---|---|---|
| **W2: Echo Canyon** *(+ `Repeat ×N`)* | 7 | Long Hallway | 6-cell straight corridor (`Repeat ×6 [Fwd]`) | 2 slots | Gem at cell 4 (on path) |
| | 8 | Two Halls | L-bend using two `Repeat` blocks | 5 slots | Gem in corner alcove |
| | 9 | Staircase | 3-step zig-zag (`Repeat ×3 [Fwd, Right, Fwd, Left]`) | 5 slots | Gem on top step |
| | 10 | Square Patrol | 3-sided loop around a central block (`Repeat ×3 [Fwd×3, Right]`) | 5 slots | Gem on 4th corner |
| | 11 | Spiral Garden | Shrinking turns combining `Repeat` + trailing steps | 8 slots | Gem in spiral pocket |
| | 12 | **Free Canyon** | Sandbox courtyard with `Repeat` unlocked | — | Make a loop maze |
| **W3: Clockwork Gate** *(+ `Wait`)* | 13 | First Gate | Single blinking gate `G` opening on beat 3 (`Fwd, Wait, Fwd×3`) | 5 slots | — |
| | 14 | Double Beat | Gate opening every 4th beat (`Wait, Wait` or `Repeat ×2 [Wait]`) | 5 slots | Gem beside gate |
| | 15 | Gate Corner | Turn in place as a natural 1-beat wait before `G` | 6 slots | Solve with 0 `Wait` tiles |
| | 16 | Twin Gates | Two out-of-phase gates (`G1`, `G2`) down one hallway | 6 slots | Gem between gates |
| | 17 | Clockwork Loop | `Repeat ×3 [Wait, Fwd, Fwd]` across 3 synced gates | 4 slots | Gem on side alcove |
| | 18 | **Free Clockwork** | Sandbox with placeable blinking gates | — | Build a timing trap |
| **W4: Puddle Brook** *(+ `Jump`)* | 19 | First Puddle | Single 1-cell puddle `~` (`Fwd, Jump, Fwd`) | 3 slots | — |
| | 20 | Stepping Stones | Three puddles in a row (`Repeat ×3 [Jump]`) | 2 slots | Gem on middle stone |
| | 21 | Puddle Hop | U-shaped brook with puddles on both arms | 9 slots | Gem in upper nook |
| | 22 | Hop & Turn | Alternating `Jump, Right` around a square pond | 4 slots | Gem on island center |
| | 23 | Gate & Puddle | Wait for `G`, then immediately `Jump` over `~` | 7 slots | Gem past the brook |
| | 24 | **Free Brook** | Sandbox with placeable puddles & gates | — | Make a hop course |
| **W5: Switch Tower** *(+ `B` / `D`)* | 25 | First Switch | Detour to floor switch `B` to open locked door `D` | 9 slots | — |
| | 26 | Backtrack Hall | Hit `B`, U-turn (`Right, Right`), return through `D` | 8 slots | Gem behind `B` |
| | 27 | Jump for Switch | Hop a puddle to press `B`, hop back to `D` | 7 slots | Gem on side stone |
| | 28 | Twin Switches | Press two switches (`B1`, `B2`) to open double doors | 11 slots | Gem near `B2` |
| | 29 | Timed Switch | Wait for `G`, hit `B`, race back through `D` | 10 slots | Gem in gate pocket |
| | 30 | **Free Tower** | Sandbox with switches, doors, puddles, and gates | — | Build a key-door maze |
| **W6: Starlight Citadel** *(Mastery)* | 31 | Loop & Leap | Staircase where every step hops a puddle | 5 slots | Gem on step 3 |
| | 32 | Rhythm Bridge | Alternating gates and puddles in a `Repeat ×2` pattern | 6 slots | Gem on bridge end |
| | 33 | Switch Spiral | Inward spiral to `B`, jump shortcut out through `D` | 9 slots | Gem on outer ring |
| | 34 | Twin Courtyards | Two symmetric rooms solved by one `Repeat ×2` block | 7 slots | Gem in room 2 |
| | 35 | Citadel Finale | Full gauntlet combining all 6 tiles, switches, gates, puddles | 11 slots | Hidden corner gem |
| | 36 | **Grand Workshop** | Open Make-Your-Own Maze + trophy celebration | — | Share / hand to Tree |

![Moy's Maze on T-Deck (320x240) mid-run with Repeat x3](moys_maze_tdeck_320x240.png)

![Moy's Maze on CoreS3 (320x240, gamepad only) showing wall-bump debugging](moys_maze_cores3_320x240.png)

![Moy's Maze on P4 Desk (1024x600, touch) showing Puddle Hop with Junior's real tiles](moys_maze_p4_1024x600.png)

**Controls across all four input modes:**
- **Touch (P4 / Phone / Web):** Tap any bottom palette tile to append; tap a strip tile for inline Swap/Delete; tap `Repeat` dots (`2`–`5`); tap green **Play**.
- **Gamepad (CoreS3):** D-pad `←`/`→` moves strip focus; `↑`/`↓` quick-cycles tile in place; `A` picks; `B` deletes; `Y` Plays/Stops; `X` opens World/Level picker.
- **Keyboard (T-Deck / Desktop):** `A`/`D` moves focus; `W`/`S` quick-cycles; `L`/`Enter` picks; `K`/`Backspace` deletes; `Space` Plays/Stops; `Tab` opens World/Level picker.
- **Trackball (T-Deck):** Roll to hover any tile or palette button; click to select/add/toggle dots.
- **Persistence:** `pmem(0)`–`pmem(39)` stores cleared/3-star bitmasks and best slot counts; `prefs.set("strips", ...)` saves the child's strip per level; `moybyte` achievements (`docs/app_api_v1.md` §9) award the **Motion Shard** & **Pathfinder** badge.

### 4.3 Matching world depth for every other tree game

| Game | Worlds & Total Rounds | World progression (each ends in a Free / Creative round) | Optional 3-star challenge (★2 / ★3) | Unlocks in Junior |
|---|---|---|---|---|
| **Pixel Lab** (`+moybyte.pixel_lab.moy`) | **5 Worlds · 30 rounds** (6/world) | W1 Bucket Garden → W2 Mirror Woods → W3 Missing Pieces (Drawn to Life keys/bridges) → W4 Costume Studio → W5 Animation Parade (2-frame sprites). | ★2 Tidy Palette (≤ 3 colours) · ★3 No-Eraser / Extra Detail | **Paint tab** + **Colour Shard** |
| **Echo Chords** (`+moybyte.echo_chords.moy`) | **4 Worlds · 32 rounds** (8/world) | W1 Chord Meadow (`C/F/G/Am`) → W2 Instrument Grove (`piano/game/flute`) → W3 Drum Valley (groove toggle) → W4 Songwriter Stage (finish Moy's 8-beat song). | ★2 First-Try Clear (no replay) · ★3 Fast Tempo (`1.5×`) | **Music tab** + **Melody Shard** |
| **Foley Stage** (`+moybyte.foley_stage.moy`) | **4 Worlds · 24 cartoons** (6/world) | W1 Quiet Park (3-choice match) → W2 Coin Rush (live rhythm tap) → W3 Silly Spikes (multi-cue cartoons) → W4 Grand Theater (custom SFX & mic mix). | ★2 Zero Mismatches · ★3 Perfect Beat Timing | **Sounds (`sfx`) tile** + **Sound Shard** |
| **Trick Moy!** (`+moybyte.trick_moy.moy`) | **5 Worlds · 30 mazes** (6/world) | W1 Brick Yard (Ground walls) → W2 Bush Decoys (Ground vs. Backdrop + Eye) → W3 Puddle Moat (Things) → W4 Switch Trap → W5 Grand Labyrinth. | ★2 Under Brick Budget · ★3 Extra-Long Path (`≥ K+4` steps) | **Map tab + Eye** + **Land Shard** |
| **Bot Factory** (`+moybyte.bot_factory.moy`) | **5 Worlds · 30 levels** (6/world) | W1 Colour Pads (`if`) → W2 `P1` Basics → W3 `P1` Loops → W4 Double-Sort → W5 Master Factory. | ★2 Par Slots · ★3 Bonus Crate | **Blocks (`if`/`def`)** + **Code Architect** |
| **Signal Yard** (`+moybyte.signal_yard.moy`) | **4 Worlds · 24 levels** (6/world) | W1 First Signal (`broadcast`) → W2 Drawbridge Timing → W3 Two-Way Handshake → W4 Sync Yard. | ★2 Fewest Beats · ★3 Zero Idle Waits | **Events / Grow** + **Sync Master** |

![Echo Chords on 320x240 handheld showing Simon-style chord echoing](echo_chords_320x240.png)

![Trick Moy on 320x240 handheld showing AI Moy walking a 14-step maze built by the child](trick_moy_320x240.png)

---

## 5. Overarching story: "The Great Glitch" on Moy Island

### 5.1 Research: how kids' games use story to motivate learning

| System | Story shape | Why it excites 4-to-8-year-olds | What Moybyte adapts |
|---|---|---|---|
| **Khan Academy Kids** (Kodi & friends) | Mascot guide + 4 animal friends each owning a corner of a living world map. | Warm emotional continuity; every skill has a place you visit, not a dry menu item. | Five named regions on **Moy Island** visible on one map. |
| **Kodable** (Fuzzies on Smeeborg) | Crash-landed Fuzzies exploring a maze planet to get home. | Instant, wordless motivation ("help the cute hero get across"). | A 5-second visual inciting incident with zero text. |
| **Box Island** (Hiro) | Mascot quest rescuing friends across an island. | Clear visual goal across every chapter. | Rescuing/restoring five visible **Golden Shards**. |
| **Duolingo** (Characters & Path) | Stepping-stone path flanked by expressive recurring characters. | Progress feels like a journey with celebratory micro-animations. | Moy physically walks to your active region on the map. |
| **Animal Crossing** & **Toca Boca** | Helping tasks that visibly decorate and bring a shared island to life. | Kids *see* their work permanently change the world (grey → colour, silent → singing). | Each finished game permanently restores colour, music, and motion to its region! |
| **Code.org**, **ScratchJr**, **Osmo Awbie**, **Lightbot** | Expressive silent/minimal-word mascots reacting to every action. | Pre-readers read faces, bounces, and sparkles faster than any caption. | 100% wordless storytelling through Moy's eyes, bubbles, and animations. |

### 5.2 Moy's story (told with zero reading)

- **Who Moy is:** Moy is the little purple pocket-console sprite who lives on **Moy Island**, a playful world powered by **five Golden Cartridge Shards** — **Motion** (yellow), **Colour** (lavender), **Melody** (pink), **Sound** (rose), and **Land** (green) — glowing inside the central **Game Castle** (`Moy's Jump`).
- **What went wrong (5-second wordless opening):** A mischievous **Static Cloud (The Glitch)** sneezes across the Game Castle! The five Shards blast out to the five regions of Moy Island:
  1. **Maze Meadow** (*Moy's Maze*): paths scramble and Moy's steps freeze → clearing Moy's Maze wins the **Motion Shard** and makes the meadow paths glow.
  2. **Paint Peak** (*Pixel Lab*): the hills drain to grey → clearing Pixel Lab wins the **Colour Shard** and floods Paint Peak with MOY64 colour.
  3. **Chord Cove** (*Echo Chords*): the songbirds fall asleep → clearing Echo Chords wins the **Melody Shard**, waking the birds with floating notes.
  4. **Foley Theater** (*Foley Stage*): the world goes mute → clearing Foley Stage wins the **Sound Shard**, bringing coins and springs back to life.
  5. **Brick Valley** (*Trick Moy!*): the bridges collapse → clearing Trick Moy! wins the **Land Shard**, rebuilding the brick road to the castle.
- **How Moy's Jump closes the story:** With the five Shards glowing in the **Game Castle** (or whenever the child enters early), Moy steps into **Moy's Jump in Editor Junior**, snaps the 6 final broken rules into place, and triggers a joyful **Island Parade** where Moy runs across the restored world wearing the child's Pixel Lab costume and playing their Echo Chords melody — unlocking **My Game!** and **Sky Lab** (*Bot Factory* / *Signal Yard* → **Grow**).

![Wordless 320x240 story moment: Melody Shard restored after Echo Chords, colour flooding back across Moy Island](story_moment_320x240.png)

### 5.3 Story cost (art, sound, words) and the Moy Island World Map

- **Art cost:** ~12 extra sprites inside `+tools/moy_kit/world.moygfx` (Static Cloud, 5 Shard gems, sleeping/singing bird, grey vs. colour hill/tree stamps) — **< 2 KB** total across all carts.
- **Sound cost:** 3 short jingles already in the shared `sounds.json` (Glitch sneeze, Shard-return fanfare, Castle parade).
- **Word cost:** **Zero required words.** Every story beat plays as a 3-second animation + Moy's picture bubble (`[Pink Shard] → [Game Castle] : [3/5 Lit]`). Optional **Aa** labels remain available for older kids and grown-ups.

![Moy Island World Map (1024x600) showing restored vs. glitched regions, 5 Golden Shards, Trick Moy selected, and Game Castle Capstone](learn_tree_1024x600.png)

### 5.4 Reconciling Shard unlocks with "nothing locked" (#354)

- **Soft unlocks, zero hard padlocks:** Every region on Moy Island and the **Game Castle (Moy's Jump in Junior)** are playable from minute one (`ENTER GAME CASTLE — OPEN ANYTIME`).
- **What a child who skips the tree sees:** Opening Moy's Jump directly from Games/Make (or skipping on the map) opens Editor Junior immediately with **all four tabs (Rules, Paint, Map, Music) active and usable**. Any tab whose Shard has not been restored yet wears a tiny corner `?` spark; if the child stalls there, Moy's bubble offers a one-tap *"Play Echo Chords →"* / *"Play Trick Moy! →"* shortcut. A child who *does* restore Shards first sees each restored region light up on Moy Island and receives a celebratory **"Shard Unlocked!"** shimmer in Junior.
- **Handheld 320×240 map:** On T-Deck and CoreS3, `+system_carts/moybyte.learn_tree.moy` shows the same Moy Island progress as a crisp scrollable region strip (`Maze Meadow` → `Paint Peak` → `Chord Cove` → `Foley Theater` → `Brick Valley` → `Game Castle` → `Sky Lab`) with the 5 Shard icons pinned in the top bar.

### 5.5 Build order after Moy's Maze

1. **Shared Kit (`+tools/make_learning_kit.py`) + Moy's Maze** (Worlds 1–6, 36 levels) — establishes the single-source kit pipeline and ships the first full game.
2. **Echo Chords** (4 Worlds, 32 rounds) — fast to build on Junior Music's chord synth, immediate Simon-says joy.
3. **Trick Moy!** (5 Worlds, 30 mazes) — compact BFS AI pathfinder teaching Ground vs. Backdrop vs. Things.
4. **Pixel Lab** (5 Worlds, 30 rounds) & **Foley Stage** (4 Worlds, 24 cartoons) — complete the 5 Shard games.
5. **Moy Island World Map** (`+system_carts/moybyte.learn_tree.moy`) — ties the 5 Shards, 3-second wordless cutscenes, and Game Castle Capstone together.
6. **Bot Factory** & **Signal Yard** — extend Sky Lab into `if`, `P1`, events, parallelism, and **Grow**.

---

## 6. Concrete fixes for Moy's Jump

> **Note:** A separate worker is implementing these Moy's Jump fixes independently. They are preserved here as the specification for that work.

The owner's review (2026-12-02) identified two concrete problems with Moy's Jump (`system_carts/moybyte.moys_jump.moy`):
1. **You don't really know how to pass each level** without waiting for stall hints or reading text.
2. **Level 7 can be beaten without riding the moving cloud** by jumping on top of the red ceiling bricks.

### 6.1 Fixing the Level 7 brick bypass

![Moy's Jump Level 7 fixed with solid brick roof to top edge, cloud track, and immediate goal bubble](moys_jump_level7_fix_1024x600.png)

**Root cause:** In `system_carts/moybyte.moys_jump.moy/map.moymap`, Level 7 places a single horizontal row of brick tiles (`0x13`) on **row 8** (columns 4–15), with empty air on **rows 0–7** above it. Because Level 3 already required the child to raise Moy's jump to 5+, Moy easily jumps 5 cells up from row 12 onto the top of row 8's bricks, walks across the roof, and drops onto the flag — completely ignoring the cloud.

**Concrete fix:**
- **Fill rows 0–8 (columns 4–15) solid with bricks (`0x13`)** all the way to the top edge of the screen. Because Moy's body enforces a ceiling at row 0 (`docs/junior_learning_2026-12.md` §2.3), there is no air space above the bricks to land on. Moy must travel *under* the brick overhang across the 10-cell chasm via the cloud.
- **Add a subtle dotted track backdrop tile** spanning row 12 from the cloud's right edge to the far ledge (with a small white arrowhead pointing right). This visually anchors the cloud as a horizontal shuttle rather than decorative background scenery.

### 6.2 Making every level's goal clear without reading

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
