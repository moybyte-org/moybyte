# Editor Junior for Small Screens (2026-12)

Design specification for running Editor Junior on Moybyte's small handhelds —
**320×240 landscape** (LilyGO T-Deck 2.8″, M5Stack CoreS3 SE 2.0″) and
**320×480 portrait** (Guition S3 3.5″) — with no computer required.

**Decision (owner, 2026-12-25):** Children on the small consoles finish Moy's
Jump and make small games in Junior directly on the handheld, using a gamepad,
touch screen, or the T-Deck's keyboard and trackball. Complex code games stay
in the full Editor; Junior does not open them. (This supersedes the earlier
handheld-edits-in-browser handover in `docs/junior_learning_2026-12.md` §1 Q11
and `docs/design/boot_and_setup_2026-12.md` §3.4.)

**Standing authorities:** `docs/junior_learning_2026-12.md` (the learning
model, Moy's Jump, Moy's hints, Rules, Map, Paint),
`docs/theme_and_shell_2026-11.md` (Moy Day/Night themes, focus marks, minimum
gamepad rule §1.6), and `runtime/editors/junior.py` (today's desk
implementation).

**Mockups** (rendered on the host workstation with real fonts, Moy Night theme
roles, `junior.moyjr` colour pictures, and `system_carts/moybyte.moys_jump.moy`
art): `docs/design/junior_small/320x240_contact_2x.png` and
`docs/design/junior_small/320x480_contact_2x.png`.

![320x240 landscape contact sheet (2x)](junior_small/320x240_contact_2x.png)

![320x480 portrait contact sheet (2x)](junior_small/320x480_contact_2x.png)

---

## 1. Constraints and Prior Art

### 1.1 Hardware and Rules

| Board | Screen | Physical size | Inputs | Minimum comfortable finger target |
|---|---|---|---|---|
| **LilyGO T-Deck** (`tdeck`) | 320×240 landscape | 2.8″ | Touch, QWERTY keyboard, trackball | ~40 px |
| **M5Stack CoreS3 SE** (`cores3`) | 320×240 landscape | 2.0″ | Touch, Faces Gamepad3 (d-pad, A, B, Select, Start) | ~44–48 px (gamepad primary) |
| **Guition S3** (`guition_s3`) | 320×480 portrait | 3.5″ | Touch, optional BLE gamepad | ~40–44 px |

Rules kept across every screen:
- **Three inputs everywhere:** every step works by touch alone, by the minimum
  gamepad (`d-pad`, `A`, `B`, `Start`; `X`/`Y`/`L`/`R`/`Select` are shortcuts
  only, per `docs/theme_and_shell_2026-11.md` §1.6), and by T-Deck keys +
  trackball alone.
- **No reading required:** pictures first; words appear only when **Aa** is on
  (or on long-press), and fit without clipping.
- **One thing on screen at a time:** the live stage does not share the work
  screen. Work → Play → Back returns to the exact tab, page, and focus.
- **Same visual language and cart data:** identical tile tints, `junior.moyjr`
  24×24 colour icons, and cart files (`blocks.json`, `sprites.moyspr`,
  `map.moymap`, `scenes/`, `music.moyaud`, `config.json`, `backdrop.moyimg`).
  A game started on a T-Deck opens unchanged on a P4 and vice versa.
- **Nothing is lost:** Undo is always one tap or press away; leaving saves.

### 1.2 Lessons from Small-Screen Editors

| System | Resolution & input | What we take | What we avoid | Source |
|---|---|---|---|---|
| **MicroCode** (Microsoft Research, MakeCode Arcade) | 160×120, gamepad only | Horizontal `WHEN → DO` icon rows; full-screen icon picker grids instead of floating popovers; zero-text d-pad navigation. | Fixed 160×120 icon-only chrome with no touch targets. | [Microsoft Research MicroCode](https://microsoft.github.io/microcode/) |
| **WarioWare D.I.Y.** (Nintendo DS) | 256×192 × 2, stylus | Per-object rule pages with object tabs on top; `Trigger → Action` sentences; full-screen parameter pickers. On 320×480 Play mode we get the same top-game / bottom-controls split. | Assuming a permanent second preview screen on 320×240. | Nintendo DS *WarioWare D.I.Y.* manual / Assembly UI |
| **Super Mario Maker for 3DS** | 320×240 bottom screen, stylus | Exact 320×240 pixel budget: slim top palette strip, main tile grid, compact bottom utility bar (Eraser, Undo, Play), drawers for secondary tools. | Small stylus-only targets (<30 px) that fail bare fingers. | [Nintendo 3DS Super Mario Maker](https://www.nintendo.com/us/store/products/super-mario-maker-for-nintendo-3ds-3ds/) |
| **Kodu Game Lab** (Microsoft) | TV, Xbox 360 gamepad | Focus cursor moving slot-by-slot across `WHEN → DO` tiles; pressing `A` on any slot edits or inserts right there. | Radial pie menus (slower and harder to scan on d-pads and touch than a grid). | [Kodu Game Lab](https://www.kodugamelab.com/) |
| **ScratchJr** (Tufts / MIT) | Tablet (adapted to phones) | Colour-coded horizontal scripts, tap-to-edit numbers, zero reading. | Shrinking a tablet layout verbatim onto a phone (tiny stage + drag-and-drop failures). We replace drag-and-drop with tap/A-to-pick. | [ScratchJr](https://www.scratchjr.org/) |
| **PICO-8 on handhelds** | 128×128, gamepad/keys | Always-visible top tab icons, 1-press tab switching, strict integer pixel scaling (2×/3×) on sprite and map grids. | Dense multi-mode sub-panels and keyboard-only shortcuts. | [Lexaloffle PICO-8](https://www.lexaloffle.com/pico-8.php) |

---

## 2. The Frame

Junior runs fullscreen (taking over the handheld's 24 px shell bar, as a
running game does) so its tabs and Play button can stay finger-sized without
losing 64 px to stacked bars.

### 2.1 320×240 Landscape: Top Bar vs Left Rail

| Choice A — 38 px Top Bar **(Recommended)** | Choice B — 44 px Left Rail (Alternative) |
|---|---|
| ![Top bar](junior_small/320x240_01_rules.png) | ![Left rail](junior_small/320x240_01b_frame_rail.png) |

**Recommendation: Choice A (38 px top bar).**
- **Layout (`y = 0..38`):** `[Rules 40]` `[Paint 40]` `[Map 40]` `[Music 40]` `|`
  `[Undo 36]` `[▶ Play 58]` `[··· 36]`. Every item is 36–58 px wide × 32 px
  tall (4 px spacing, 316 px total).
- **`···` (More / System menu, also opened by `Start`):** a 4-row picture
  sheet holding **Redo**, **Aa** (words on/off), **Grow** (open in full
  Editor), and **Leave** (saves and returns to Home/Make).
- **Bottom hint strip (`y = 220..240`, 20 px):** shown only when keys or a
  gamepad were used last; hidden on touch, giving touch users the full 202 px
  height (`y = 38..240`).
- **Why Choice A beats Choice B:** A 44 px left rail leaves only 268 px of work
  width — too narrow for Map's 20-column level grid at 2× (320 px), Music's
  8-beat strip, and multi-tile rules — and runs out of vertical room after 5
  icons, shrinking Play to 31 px and leaving no room for More/Leave.

### 2.2 320×480 Portrait (Guition S3)

- **Top Action Bar (`y = 0..44`, 44 px):** `[← Leave 40]` `[Undo 40]`
  `[Redo 40]` `[Aa 40]` `[··· Grow 38]` `[▶ Play 84]`.
- **Bottom 4-Tab Bar (`y = 430..480`, 50 px):** `[Rules]` `[Paint]` `[Map]`
  `[Music]`, each 74×40 px — easy thumb targets in portrait grip.
- **Work area (`y = 44..430`, 386 px tall):** enough vertical room to dock
  Moy's 42 px hint/goal banner cleanly above the tab bar without hiding rules,
  and to show an entire 20×15 level at 2× (320×240) on Map with zero scrolling.

---

## 3. Screens and Flows

### 3.1 Rules

**320×240 (`320x240_01_rules.png`) and 320×480 (`320x480_01_rules.png`):**
- **Thing row:** horizontal pills for each thing in the level plus the Level
  page (`[Moy] [Coin] [Flag] [Cloud] [Map]`). On non-hero pages, the **Solid
  switch** sits at the right end of this row (`320x240_02_rules_long_scroll.png`).
  On the hero's page, when Moy has a hint, a gold-ringed `[Moy ?]` badge sits
  at the right end; tapping it (or pressing `M` / `Y`) opens Moy's hint banner.
- **Rule strips:** one card per rule (`44 px` tall on 320×240 with `34×34`
  tiles; `54 px` tall on 320×480 with `42×42` tiles), ending in a dashed `+`
  slot. A dashed `+ [when] →` bar sits under the last rule.
- **Aa words mode (`320x240_05_rules_words.png`):** strip height expands to
  `56 px` so short labels (`L/R`, `walk`, `L`, `jump`) sit cleanly under each
  tile with zero overlap.

**Long rules (5+ tiles): Horizontal Pan vs Wrapping**

| Choice 1 — Horizontal Pan **(Recommended)** | Choice 2 — 2-Line Wrap (Alternative) |
|---|---|
| ![Pan](junior_small/320x240_02_rules_long_scroll.png) | ![Wrap](junior_small/320x240_02b_rules_long_wrap.png) |

**Recommendation: Choice 1 (horizontal pan per strip).**
- A single 320 px strip holds `when →` plus 5 tiles (`~288 px`) before panning.
- Longer rules (such as `wait`/`again` timelines) pan smoothly inside the strip
  with a right-edge `→` indicator and a 2 px scroll thumb underneath. Moving
  focus left/right keeps the focused tile in view; touch swipes horizontally.
- **Why Choice 1 beats Choice 2:** Wrapping doubles a strip's height to 88 px,
  consuming half the 320×240 work area and pushing other rules and `+ rule`
  off screen. Panning keeps 2–3 rules plus `+ rule` visible together and
  preserves the left-to-right sentence flow.

**Full-sheet Tile Picker (`320x240_03_rules_picker.png`, `320x480_02_rules_picker.png`):**
- Replaces big Junior's floating popover with a full-work-area sheet.
- **Triggers** group into 3 picture tabs: **Keys/Pad**, **Bumps**, **World**
  (`always`, `start`, `dice`, `reaches`).
- **Actions** group into 5 colour-coded picture tabs matching big Junior's
  tints: **Move**, **Sound**, **Look**, **World**, **Time**. `Q`/`E` (T-Deck)
  or `L`/`R` (pad) switch groups; d-pad `Up` also reaches the group tabs on a
  minimum pad.
- Each group fits in 1–2 rows of **50×50 px** (320×240) or **66×66 px**
  (320×480) tiles — zero scrolling, touch-safe even on CoreS3's 2.0″ glass.
- **Deleting a tile or rule:** when editing an existing action tile, the red
  **Trash** button sits at top-right (320×240) or bottom (320×480) of the
  picker; when editing a trigger tile, Trash deletes the whole rule strip. `X`
  or `Backspace`/`Del` also deletes the focused tile directly (Undo restores).

**Full-sheet Number Picker (`320x240_04_rules_number.png`, `320x480_03_rules_number.png`):**
- Shows the tile's picture, the giant numeral (`5`), a 2×5 grid of dot buttons
  (`1..10`, or `0..10` with `0` beside `1` for gravity/counters), and the red
  Trash button. Every dot cell is `42×70 px` on 320×240 and `55×68 px` on
  320×480.

### 3.2 Paint

- **320×240 (`320x240_06_paint.png`):**
  - Left: **160×160 px** 8×8 sprite canvas (`20 px/cell`) with crisp grid,
    dashed vertical mirror guide, and gold focus cell cursor.
  - Right (`138 px` wide): 4 tools (`Pen`, `Fill`, `Erase`, `Mirror`), 4×3 grid
    of the 12 `SWATCHES`, and a bottom row with the live picture switcher
    (`[Moy ▾]`, opens the full-sheet 3-drawer picker) plus dashed `[+]` for a
    new picture.
- **320×480 (`320x480_04_paint.png`):**
  - Top row: `Pen`, `Fill`, `Erase` (`50×40 px`) and `Mirror` switch.
  - Center: **208×208 px** 8×8 canvas (`26 px/cell`).
  - Below: 2×6 colour swatches (`46×24 px`) and the inline 3-drawer picture
    tray (`[Drawer ▾]` + stamps + `[+]`).
- **Backdrop picture (160×120):** selecting the Backdrop drawer's landscape
  stamp opens it at 1× (`160×120`) on 320×240 or 2× (`320×240`) on 320×480
  with the 3 pencil sizes, bucket, and eraser (no mirror), matching
  `docs/junior_learning_2026-12.md` §6.2.

### 3.3 Map

- **320×240 (`320x240_07_map.png`):**
  - Top sub-bar (`26 px`): `[Lv 2 ▾]` (opens the full-sheet Level Picker with
    thumbnails, stars, and `+ new level`), wide-level control (`[■ □ +]`,
    1–3 screens), `[👁]` Show me toggle, and `[2x]` zoom toggle (`2x` = 16 px
    cells showing all 20 columns × 7 rows; `3x` = 24 px cells for CoreS3
    fingers, panning both axes).
  - Grid (`y = 68..180`): integer-scaled 2× cells (`16 px`) show the full width
    of a 1-screen level immediately; dragging with a finger or moving the d-pad
    cursor past an edge pans smoothly across rows and across wide screens.
  - Bottom tray (`36 px`): `[Drawer ▾]` (Ground / Backdrop / Things), stamps,
    `[+]` new stamp, and `[Eraser]`. Holding a stamp (or holding `A` on it)
    opens the 3-drawer move picker, matching big Junior.
- **320×480 (`320x480_05_map.png`):**
  - Top sub-bar (`34 px`): `[Level 2 ▾]`, wide control, and `[👁]` Show me.
  - Grid (`y = 88..328`): **exact 320×240 (2×)** — the entire 20×15 level fits
    with zero scrolling! Wide levels (2–3 screens) pan horizontally.
  - Bottom tray (`96 px`): all 3 drawer tabs (`Ground`, `Sky`, `Things`),
    `Eraser`, and a row of `48×48 px` stamps + `[+]`.

### 3.4 Music

- **320×240 (`320x240_08_music.png`) and 320×480 (`320x480_06_music.png`):**
  - Every control of big Junior's Music tab fits on one screen with **no
    reading required**:
    1. 4 colour-coded chord buttons (`C`, `F`, `G`, `Am`) + green `Hear/Pause`.
    2. 8-beat chord strip with live playhead triangle + 8 drum dots below.
    3. 3 picture instrument buttons (piano keys, gamepad, flute) + drum picture
       toggle + `level starts → music on` toggle (shown as a full rule strip on
       320×480).
- **Sounds picker** (from a sound tile in Rules): full-sheet 4×2 grid of the 8
  ready sounds (`junior_music.READY`) + Record button + up to 4 clips (where
  the board has a mic, e.g. CoreS3 and T-Deck; hidden on boards without one).

### 3.5 Play, Back, and Seeing Changes

- **Entering Play:** tap green `▶ Play`, press `Select + Start` (CoreS3), `P`
  (T-Deck), or `Start → Play` (minimum pad). Junior commits pending edits and
  starts the game on the open level.
- **During Play:**
  - **320×240 with gamepad or T-Deck keys (`320x240_09_play_pad.png`):** full
    320×240 (2×) game. A brief top-right pill (`Start: Edit` or `Esc: Edit`)
    fades after 3 seconds.
  - **320×240 touch-only (`320x240_10_play_touch.png`):** 160×120 (1×) game
    centered at top, `← Edit` top-left, `[Moy ?]` top-right, and the touch pad
    (stick left, B/A right) in the lower half. Pressing any physical key or pad
    button hides the touch pad and expands the game to 2× fullscreen.
  - **320×480 portrait (`320x480_07_play.png`):** full 320×240 (2×) game in the
    top half; `← Back to Edit` and a **live Moy `?` bubble** in the middle
    band; touch pad in the bottom half. Tapping Moy's bubble jumps straight to
    the hinted thing's Rules page.
- **Returning to the same place:** `Esc` (T-Deck), `Start → Back to Edit` /
  `Select + Start` (pad), or `← Edit` (touch) restores the exact tab, thing
  page, scroll position, and focus.
- **How the child sees a change did something without a live side-by-side stage:**
  1. After any edit, the green `▶ Play` button pulses with a gold ring until
     tested (and on H4, Moy's hand points directly at `▶ Play`).
  2. Immediate local feedback: picking a sound plays it; Music's `Hear` plays
     live; Paint updates the live thumbnail; Map updates the level canvas.
  3. Returning after a stall or after touching an unfixed thing (silent coin,
     closed door, still cloud) opens Moy's 42 px hint banner at the bottom
     (`320x240_11_new_steps.png`, `320x480_01_rules.png`), with a pointing hand
     on the next step.

---

## 4. The First Ten Minutes on a Handheld

### 4.1 Setup's Last Step → Finished Level 2 of Moy's Jump

1. **Setup Step 7** (`docs/design/boot_and_setup_2026-12.md` §3.4): button
   reads **Play Moy's Jump** (with no browser-only caveat). Child taps/presses
   `A`.
2. **First Play (Level 1):** full-screen game. Ground shows `← →` (or `A D` on
   T-Deck). Child walks right across Level 1 into Level 2.
3. **Level 2's gap:** ground shows the `A` button beside the wrench sign. Child
   presses `A` — nothing happens — and falls into the gap.
4. **Pause / Make:** child presses `Start` (pad), `Esc` (T-Deck), or `← Edit`
   (touch) and picks **Fix it in Junior** (copies Moy's Jump to Mine and opens
   Junior on Level 2, Moy's Rules page, with H3 active).
5. **Adding the jump (H3, 3 picks):**
   - Hand points at `+ [when] →` (`320x240_01_rules.png`). Child taps/presses `A`.
   - Trigger picker opens on **Keys/Pad** with hand on `A pressed` (`L` on
     T-Deck). Child picks it.
   - Strip opens with hand on `+`; Action picker opens on **Move** with hand on
     `jump` (`320x240_03_rules_picker.png`). Child picks it.
6. **Testing (H4):** hand moves to green `▶ Play` in the top bar. Child presses
   Play, presses `A` at the gap, jumps across, and reaches the open right edge.
   **Level 2 is beaten**, its star is earned, and Level 3 begins.

### 4.2 New Game from `+ New` → A Hero That Moves

1. **Home → Make → `+ New`:** Junior opens on **Paint** with a blank 8×8
   thing and Moy's Step 1 banner: **"Draw someone to play"**
   (`320x240_11_new_steps.png`).
2. **Draw:** child paints 10+ pixels (touch strokes or d-pad + `A`). Step 1
   clears; Step 2 banner (**"Put them on the level"**) points at the **Map**
   tab.
3. **Place:** child switches to **Map** (tap Map or `R`/`E`), where the new
   hero stamp is already selected, and taps/presses `A` on the ground to place
   it. Step 2 clears; Step 3 banner (**"Make them move"**) points at **Rules**.
4. **Rule:** child switches to **Rules** (hero's page open), picks `+ rule` →
   `← → held` → `+` → `walk`. Step 3 clears; `▶ Play` pulses.
5. **Play:** child taps `▶ Play` and walks their own character across the
   level.

---

## 5. Button and Key Map

Every action is reachable with the **minimum gamepad** (`d-pad`, `A`, `B`,
`Start`), **touch alone**, and **T-Deck keys + trackball**.

| Screen | Touch | Minimum Gamepad (`d-pad / A / B / Start`) | Extra Pad (`X / Y / L / R / Select`) | T-Deck (Keys + Trackball) |
|---|---|---|---|---|
| **Top / Bottom Frame** | Tap tab, Undo, Play, `···` | `Up` enters bar; `←/→` moves; `A` activates; `Start` opens `···` menu (Redo, Aa, Grow, Play, Leave) | `L/R` (or `Sel+←/→`) switch tabs; `Sel+Start` = Play; `Sel+B` (`Y`) = Moy hint | `Q/E` switch tabs; `Ctrl+Z` Undo; `P` Play; `Esc` / Trackball click on `···` |
| **Rules (list)** | Tap thing, solid switch, tile, `+`, `+ rule`; swipe long strip | `d-pad` moves across thing row, strips, tiles, `+ rule`; `A` opens picker/toggles; `B` lifts to thing row / bar | `X` (`Sel+A`) deletes focused tile; `Y` (`Sel+B`) follows Moy's hint | `W/A/S/D` or Trackball moves focus; `↵` / ball click picks; `Backspace` back/delete; `M` Moy's hint |
| **Tile / Number Picker** | Tap category tab, tile/dots, Trash; tap outside closes | `d-pad` moves across grid & category tabs; `A` picks; `B` closes without change | `L/R` switches category group | Trackball / `W/A/S/D` moves; `↵` picks; `Q/E` category; `Esc`/`Backspace` closes |
| **Paint** | Drag on 8×8 grid; tap tool, mirror, swatch, `[Pic ▾]`, `+` | `d-pad` moves cell cursor; `A` paints/toggles pixel; `B` toggles focus between canvas and tools/swatches | `Y` opens picture drawer; `X` cycles tool | Trackball / `W/A/S/D` moves cursor; `↵` paints; `Backspace` toggles tools; `M` picture drawer |
| **Map** | Tap/drag to stamp; 2-finger or edge drag pans; tap `Lv`, `👁`, `2x`, tray; hold stamp to move drawer | `d-pad` moves cell cursor (auto-pans); `A` stamps (hold `A` on tray stamp to move drawer); `B` toggles focus between grid and sub-bar/tray | `Y` opens Level Picker; `X` toggles Eraser | Trackball / `W/A/S/D` moves cursor; `↵` stamps; `Backspace` toggles tray; `M` Level Picker |
| **Music** | Tap chord, beat, drum dot, instrument, toggles, Hear | `d-pad` moves across chords, beats, drums, instruments; `A` places/toggles; `B` lifts to bar | `Y` toggles Hear/Pause | Trackball / `W/A/S/D` moves; `↵` places/toggles; `M` Hear/Pause |
| **Play** | Touch pad (`stick`, `A`, `B`), `← Edit`, `[Moy ?]` | Game controls (`d-pad`, `A`, `B`); `Start` opens Pause card with **Back to Edit** as first row | `Sel+Start` returns directly to Edit | Game keys (`W/A/S/D`, `L`/`K`); `Esc` returns directly to Edit |

---

## 6. What Differs from Big Junior and Why

| Area | Big Junior (1024×600+) | Small Junior (320×240 & 320×480) | Why |
|---|---|---|---|
| **Live stage** | Always docked beside work (`320×240` column) | Full-screen Play mode, one press away (`▶ Play` ↔ `Edit`) | One screen at a time; a shrunk stage beside work leaves neither playable nor editable. |
| **Frame chrome** | Left 88 px rail + window title bar (`Aa`, `Grow`) | 38 px top bar (320×240) or 44 px top + 50 px bottom bars (320×480); `Redo`/`Aa`/`Grow`/`Leave` in `···` on 320×240 | Preserves full 320 px width for Rules, Map, and Music while keeping targets ≥36 px. |
| **Pickers** | Floating popover anchored to tile | Full-work-area sheet with colour category tabs | Floating popovers clip at 320 px; full sheets give 50–66 px touch targets with zero scrolling. |
| **Long rules** | Wide 528+ px strip fits ~7 tiles | Single-row horizontal pan with `→` indicator & scroll thumb | Keeps 2–3 rules + `+ rule` visible on 320×240 instead of losing half the screen to wrapping. |
| **Map grid** | 24 px cells + thumbnail row at top | Integer 2× (`16 px`) grid (+ `3x` zoom toggle on 320×240); Level Picker opens as a sheet from `[Lv 2 ▾]` | 20×16 = 320 px fits a full screen's width cleanly; thumbnails move to a sheet to save vertical space. |
| **Moy & hints** | Permanent corner mascot + bubble | Compact `[Moy ?]` badge (320×240) or 42 px bottom banner (both sizes, and live in 320×480 Play) | Zero permanent clutter on 320×240 while keeping Moy one tap/press away. |

---

## 7. Code Reuse vs New Small-Screen Work

**Serves as-is (zero or minimal change):**
- `runtime/editors/junior_rules.py` — pure program model (`pages`, `strips`,
  `triggers`, `actions`, `add_rule`, `set_number`, counters).
- `runtime/editors/junior_kinds.py` — tile kinds, drawers, `move`, `sky`,
  `overlay` (only its tray draw needs a compact/sheet variant).
- `runtime/editors/junior_hints.py` — stuck detection, stars, goal-level logic,
  first-3-steps state, `path()` targets (works identically while Play runs
  full screen, per §4.1).
- `runtime/editors/junior_pics.py` and `junior.moyjr` — already stores crisp
  24×24 colour icons (drawn at 1× = 24 px on small screens instead of 2× =
  48 px on P4!) with automatic per-input button faces (`tdeck`, `pad`, `touch`).
- `runtime/editors/junior_music.py` — `read_song`, `write_song`, `READY`
  sounds, `chord_steps`, clip recording.

**Needs small-screen layout and plumbing:**
- **Board staging (`board.toml`):** handheld boards (`tdeck`, `cores3`,
  `guition_s3`) currently deny `junior*.py` and omit `junior.moyjr` (~46 KB
  RAM when inflated). Enabling them requires checking flash/RAM headroom on
  each S3 board.
- **Layout branch in `runtime/editors/junior.py`, `junior_paint.py`,
  `junior_map.py`, `junior_music.py`:** add a compact layout mode (triggered
  when `w < minimum()[0]`, split into landscape `320×240` and portrait
  `320×480`), full-sheet pickers, horizontal strip panning, and fullscreen
  `Play ↔ Edit` handoff in `runtime/editors/editor_app.py`.
- **Touch-only Play on 320×240:** `runtime/shell/touch_pad.py` currently hides
  itself when a 320×240 game fills the glass; Junior's touch-only Play needs
  the 1× centered viewport (`160×120`) + bottom touch pad mode.

---

## 8. Questions for the Owner

1. **Fullscreen chrome on 320×240:** May Junior replace the 24 px handheld shell
   bar with its own 38 px picture top bar (still reaching the system menu and
   control center via `Start` / `···`), or must the 24 px shell bar stay
   visible above Junior?
   *Recommendation:* Replace the shell bar while inside Junior. Keeping both
   eats 62 px (26% of 240 px) and forces either tiny sub-30 px tabs or losing a
   visible rule row.
2. **Entry from Play on Moy's Jump Level 2:** When a child quits Moy's Jump
   from the Pause card on a handheld, should the Pause card offer a direct
   **Fix in Junior** button (copying the built-in if needed) in addition to the
   Home → Make path?
   *Recommendation:* Yes — one step from hitting the gap to fixing it, with no
   detour through the Home carousel.
3. **Touch-only Play on 320×240 (CoreS3 without gamepad, or T-Deck touch):**
   When touch is the active input on 320×240, should Play shrink the 160×120
   game to 1× at top so touch controls and `← Edit` fit below it
   (`320x240_10_play_touch.png`), expanding to 2× fullscreen on any key/pad
   press?
   *Recommendation:* Yes — it satisfies the "every step works by touch alone"
   rule without drawing controls over the game (`docs/junior_learning_2026-12.md`
   §3.13).
4. **S3 image budget for `junior.moyjr` and `junior*.py`:** Staging Junior onto
   `tdeck`, `cores3`, and `guition_s3` adds the Junior Python modules and the
   `junior.moyjr` asset (46 KB inflated in RAM when Junior is open). Should all
   three S3 boards stage Junior in the same milestone, or start with `tdeck` +
   `cores3` first and add `guition_s3` portrait second?
   *Recommendation:* Stage all three together, since `junior_rules.py`,
   `junior_kinds.py`, `junior_hints.py`, and `junior_pics.py` are shared and
   only the frame/layout geometry differs between 320×240 and 320×480.
5. **Grow on handhelds:** Should `Grow` (in the `···` menu) remain available on
   handhelds to switch a Junior cart into the handheld full Editor's Blocks/Code
   tabs, with **Back to Junior** returning?
   *Recommendation:* Yes — it preserves the exact same learning ladder and
   round-trip contract as big Junior (`docs/junior_learning_2026-12.md` §7).
