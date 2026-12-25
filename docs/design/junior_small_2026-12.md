# Editor Junior for Small Screens (2026-12)

Design specification for running Editor Junior on Moybyte's small handhelds —
**320×240 landscape** (LilyGO T-Deck 2.8″, M5Stack CoreS3 SE 2.0″) and
**320×480 portrait** (Guition S3 3.5″) — with no computer required.

**Decisions (owner, 2026-12-25):** Children on the small consoles finish Moy's
Jump and make small games in Junior directly on the handheld, using a gamepad,
touch screen, or the T-Deck's keyboard and trackball. Complex code games stay
in the full Editor; Junior does not open them. (This supersedes the earlier
handheld-edits-in-browser handover in `docs/junior_learning_2026-12.md` §1 Q11
and `docs/design/boot_and_setup_2026-12.md` §3.4.) The design incorporates the
five approved recommendations, the larger-Moy tile art rule, and the 15
walkthrough decisions (§8).

**Code baseline:** A New game ships with `walk`, `jump`, `fall`, `next level`,
`level again`, a hero, counters, and up to three screens; more than four new
pictures are allowed with a Trash in the picture sheet; the last level can be
deleted; adding a level can be undone; Paint supports pad/key painting (`A`/`↵`
held draws a stroke, `B` toggles canvas and tools), long rule strips slide
under finger and keys, and `Enter` (`run`) picks everywhere.

**Standing authorities:** `docs/junior_learning_2026-12.md`,
`docs/theme_and_shell_2026-11.md` (Moy Day/Night themes, focus marks, minimum
gamepad rule §1.6), and `runtime/editors/junior.py`.

**Mockups** (rendered on the host workstation with real fonts, Moy Day and Moy
Night theme roles, `junior.moyjr` colour pictures, and
`system_carts/moybyte.moys_jump.moy` art):
`docs/design/junior_small/320x240_contact_2x.png` (26 screens) and
`docs/design/junior_small/320x480_contact_2x.png` (23 screens).

![320x240 landscape contact sheet (2x)](junior_small/320x240_contact_2x.png)

![320x480 portrait contact sheet (2x)](junior_small/320x480_contact_2x.png)

---

## 1. Constraints and Prior Art

### 1.1 Hardware and Rules

| Board | Screen | Physical size | Inputs | Minimum comfortable finger target |
|---|---|---|---|---|
| **LilyGO T-Deck** (`tdeck`) | 320×240 landscape | 2.8″ | Touch, QWERTY keyboard (no Esc; **Mic** is the console key; Backspace is game B), trackball | ~40 px |
| **M5Stack CoreS3 SE** (`cores3`) | 320×240 landscape | 2.0″ | Touch, Faces Gamepad3 (d-pad, A, B, Select, Start) | ~44–48 px (gamepad primary) |
| **Guition S3** (`guition_s3`) | 320×480 portrait | 3.5″ | Touch, optional BLE gamepad | ~40–44 px |

Rules kept across every screen:
- **Three inputs everywhere:** every step works by touch alone, by the minimum
  gamepad (`d-pad`, `A`, `B`, `Start`; `X`/`Y`/`L`/`R`/`Select` are shortcuts
  only, per `docs/theme_and_shell_2026-11.md` §1.6), and by T-Deck keys +
  trackball alone.
- **No reading required:** with **Aa** off, every control a child acts on is a
  picture alone. Words appear only when **Aa** is on (or on long-press), and
  fit without clipping. Bottom key hints are for keys/pads only and keep one
  short word.
- **Backspace and B only ever go back:** neither ever deletes a tile or leaves
  Junior from the top bar. Deleting is Trash (or `X` on a pad); leaving is in
  the `···` sheet (or the house icon in portrait).
- **One thing on screen at a time:** Work → Play → Back returns to the exact
  tab, page, and focus.
- **Same visual language and cart data:** identical tile tints, `junior.moyjr`
  colour icons, and cart files. A game made on a handheld opens unchanged on a
  P4 and vice versa.
- **Nothing is lost:** Undo is always one tap or press away; leaving saves.

### 1.2 Lessons from Small-Screen Editors

| System | Resolution & input | What we take | What we avoid | Source |
|---|---|---|---|---|
| **MicroCode** (Microsoft Research, MakeCode Arcade) | 160×120, gamepad only | Horizontal `WHEN → DO` icon rows; full-screen icon picker grids instead of floating popovers; zero-text d-pad navigation. | Fixed 160×120 icon-only chrome with no touch targets. | [Microsoft Research MicroCode](https://microsoft.github.io/microcode/) |
| **WarioWare D.I.Y.** (Nintendo DS) | 256×192 × 2, stylus | Per-object rule pages with object tabs on top; `Trigger → Action` sentences; full-screen parameter pickers; top-game / bottom-controls split on 320×480 Play. | Assuming a permanent second preview screen on 320×240. | Nintendo DS *WarioWare D.I.Y.* manual / Assembly UI |
| **Super Mario Maker for 3DS** | 320×240 bottom screen, stylus | Exact 320×240 pixel budget: slim top palette strip, main tile grid, compact bottom utility bar, modal drawers for secondary tools. | Small stylus-only targets (<30 px) that fail bare fingers. | [Nintendo 3DS Super Mario Maker](https://www.nintendo.com/us/store/products/super-mario-maker-for-nintendo-3ds-3ds/) |
| **Kodu Game Lab** (Microsoft) | TV, Xbox 360 gamepad | Focus cursor moving slot-by-slot across `WHEN → DO` tiles; pressing `A` edits or inserts right there. | Radial pie menus (slower on d-pads and touch than a grid). | [Kodu Game Lab](https://www.kodugamelab.com/) |
| **ScratchJr** (Tufts / MIT) | Tablet (adapted to phones) | Colour-coded horizontal scripts, tap-to-edit numbers, zero reading. | Shrinking a tablet layout verbatim onto a phone; we replace drag-and-drop with tap/A-to-pick. | [ScratchJr](https://www.scratchjr.org/) |
| **PICO-8 on handhelds** | 128×128, gamepad/keys | Always-visible top tab icons, 1-press tab switching, strict integer pixel scaling (2×/3×). | Dense multi-mode sub-panels and keyboard-only shortcuts. | [Lexaloffle PICO-8](https://www.lexaloffle.com/pico-8.php) |

---

## 2. The Frame and the `···` Sheet

Junior runs fullscreen (replacing the handheld's 24 px shell bar, §8 D1).

### 2.1 320×240 Landscape

| Moy Day (Light — default boot theme) | Moy Night (Dark) |
|---|---|
| ![320x240 Rules light](junior_small/320x240_01_rules_light.png) | ![320x240 Rules dark](junior_small/320x240_01_rules.png) |

- **38 px top bar (`y = 0..38`):** `[Rules 40]` `[Paint 40]` `[Map 40]`
  `[Music 40]` `|` `[Undo 36]` `[▶ Play 58]` `[··· 36]`.
- **Moy's `[Moy ?]` badge** sits on every page of all four tabs at 320×240
  (Rules, Paint, Map, Music), and `M` (T-Deck) / `Y` (pad) is **always Moy**.
- **Bottom hint strip (`y = 220..240`, 20 px):** shown only under keys/pad;
  hidden on touch.
- **Declined alternative (44 px left rail):** Cuts work width to 268 px
  (squeezing Map, Music, and rule strips) and runs out of vertical room after
  5 icons.

### 2.2 320×480 Portrait (Guition S3)

- **Top Action Bar (`y = 0..44`, 44 px):** `[House Leave 40]` (house/door icon,
  never a left arrow beside Undo) `[Undo 40]` `[Redo 40]` `[Aa 40]`
  `[··· 38]` `[▶ Play 84]`.
- **Bottom 4-Tab Bar (`y = 430..480`, 50 px):** `[Rules]` `[Paint]` `[Map]`
  `[Music]` (`74×40 px` each).
- **Work area (`y = 44..430`, 386 px tall):** docks Moy's 42 px hint/goal
  banner above the tab bar and shows an entire 20×15 level at 2× on Map.

### 2.3 One `···` / `Start` Sheet (Both Sizes)

| 320×240 `···` Sheet | 320×480 `···` Sheet |
|---|---|
| ![320x240 More sheet](junior_small/320x240_17_more_sheet.png) | ![320x480 More sheet](junior_small/320x480_14_more_sheet.png) |

`···` and `Start` open the **same 6-tile sheet** on both sizes: **Play**,
**Redo**, **Aa** (toggle), **System** (control center / settings), **Grow**,
and **Leave** (house icon; saves and exits). Portrait keeps Redo, Aa, and the
house icon in its top bar as well. **Grow** opens a one-step picture
confirmation (`[Junior sprout] → [Code blocks]` with `✓` / `×`) before leaving
Junior for the full Editor.

---

## 3. Screens and Flows

### 3.1 Tile Art, Contrast, and Small Glyphs

- **Pickers:** draw `junior.moyjr` at **2× (48×48 px)** on 320×240 (`73×62 px`
  buttons, 4×2, dots cleanly below) and **3× (72×72 px)** on 320×480
  (`94×86 px` buttons, 3×3, dots cleanly below).
- **Rule strips and category tabs:** redraw the **8 single-actor Moy pictures**
  in `native/moy_ui/icons/junior/junior_art.py` (`pic_walk`, `pic_jump`,
  `pic_fall`, `pic_gone`, `pic_hide`, `pic_show`, `pic_home`, `pic_again`)
  tighter at 24×24 with Moy at 2× (16×16 px).
- **Small glyphs & contrast:** "opens a list" is a small filled down triangle
  (`▾`), never a move-down arrow; "Show me" is a plain eye that lights when on;
  Leave is a house/door icon; focus rings stand 3 px clear of selected fills so
  they never merge; white pictures (such as the cloud on Moy Day) sit on a soft
  tinted backing so they stay legible on light surfaces.

### 3.2 Rules, Pickers, and Counters

- **Thing row:** horizontal pills for each thing plus the Level page. On
  non-hero pages, the **Solid switch** sits beside the `[Moy ?]` badge.
- **Level page counters row:** above the Level page's rules sits the counters
  row (matching `docs/junior_learning_2026-12.md` §2.4): each counter's picture
  and starting dots, its display-mode toggle (number vs repeated icons), and a
  dashed `+` opening the counter picture picker; tapping a counter opens its
  `0..10` number picker with Trash.
- **Rule strips & long rules:** one row per rule (`44 px` on 320×240, `54 px`
  on 320×480); rules longer than 5 tiles **slide horizontally** with a `→`
  indicator and 2 px scroll thumb (`320x240_02_rules_long_scroll.png`).
  *(Declined alternative: 2-line wrapping doubles a strip to 88 px, eating half
  the 320×240 work area.)*
- **Hint banner never covers the target:** when Moy's 42 px hint banner is up,
  the rules list scrolls above it so the tile or `+ rule` bar Moy points at is
  always in view.

**Action & Trigger Pickers (true to `runtime/editors/junior_rules.py`):**

| 320×240 Hero `+` Picker (Light) | 320×240 Thing Edit Picker (Dark) | 320×240 Trigger Picker |
|---|---|---|
| ![Hero + picker](junior_small/320x240_03_picker_light.png) | ![Thing edit picker](junior_small/320x240_03_rules_picker.png) | ![Trigger picker](junior_small/320x240_20_trigger_picker.png) |

- **Groups match `junior_rules.py`:**
  - On the **hero's page** under `press:a` (e.g. adding `jump` in H3), only
    **Move** (`jump`, `fall`), **Sound** (`sfx`, `music`), **World** (`again`,
    `next`, `counter ±`), and **Time** (`wait`, `repeat`) exist — no **Look**
    tab (`hide`/`show`/`gone` are non-hero only) and no `walk` (needs a
    direction trigger).
  - On a **non-hero thing's page** (e.g. Cloud), all 5 tabs exist: **Move**
    (`move:r/l/u/d`, `home`), **Sound**, **Look** (`gone`, `hide`, `show`),
    **World**, and **Time**.
  - **Triggers** group into **Keys/Pad** (9 tiles: fits whole on 320×480;
    scrolls down on 320×240 with the next row peeking at the bottom edge),
    **Bumps** (`ground` + other things), and **World** (`always`, `start`,
    `dice`, `reaches`).
  - **Scrolling, not paging:** a picker with more tiles than fit scrolls
    vertically inside the shared scrolling card element (with a 2 px scroll
    thumb and the next row partly visible at the bottom edge so a child sees
    there is more); both focus (`d-pad`/`W`/`S`/trackball) and a finger swipe
    scroll it. Most groups still fit whole with no scrolling.
- **Trash rules:** a picker opened from **`+`** has **no Trash**. Editing an
  existing action shows Trash; editing an existing **trigger** shows the **whole
  rule preview beside Trash** (`320x240_20_trigger_picker.png`,
  `320x480_17_trigger_picker.png`) so the child sees that deleting the trigger
  removes the whole rule.
- **Moy's hand inside pickers and sheets:** following a hint opens the picker
  directly on the hinted tile's **group**, scrolled so the hinted tile is in
  view, with the hand on that tile.
- **Number Picker (`320x240_04_rules_number.png`, `320x480_03_rules_number.png`):**
  where `0` is legal (`fall`, counters), the grid gives **`0` its own cell**
  (empty ring) beside `1..10`, plus the giant numeral and Trash.
- **Sounds Picker (`320x240_21_sounds_picker.png`, `320x480_18_sounds_picker.png`):**
  4×2 grid of the 8 ready sounds (`junior_music.READY`), red Record button,
  recorded clip waveforms, and Trash.

### 3.3 Paint, Picture Sheet, and Backdrop

- **8×8 Sprite (`320x240_06_paint.png`, `320x480_04_paint.png`):** 160×160
  (`20 px/cell`) on 320×240 with tools, mirror, 12 swatches, picture-only
  switcher (`[Moy 2× ▾]`), `+`, and `[Moy ?]`; 208×208 (`26 px/cell`) on
  320×480 with inline 3-drawer tray. Under keys/pad, `A`/`↵` held draws a
  continuous stroke across cells and `B`/`Backspace` toggles between canvas and
  tools.
- **Picture Sheet (`320x240_19_picture_sheet.png`, `320x480_16_picture_sheet.png`):**
  opened by tapping/selecting `[Moy 2× ▾]` (not `M`/`Y`, which is reserved for
  Moy). Holds the 3 picture-only drawer tabs, more than four pictures, `+`, and
  Trash for unused custom pictures.
- **Backdrop (`320x240_06b_paint_backdrop.png`, `320x480_04b_paint_backdrop.png`):**
  game-sized `160×120` at 1× on 320×240 and 2× (`320×240`) on 320×480, with 3
  pencil sizes, bucket, eraser, and no mirror.

### 3.4 Map, Level Sheet, and Move-to-Drawer

- **Map (`320x240_07_map.png`, `320x480_05_map.png`):**
  - Top sub-bar: `[map 2 ▾]` (opens Level Sheet), width control with **minus
    and plus** (`[- ■ ■ □ +]`, 1–3 screens), plain **Show me** eye (lights when
    on), zoom icon (`2x`/`3x` on 320×240), and `[Moy ?]`.
  - **Touch interaction:** a **drag pans** and a **tap stamps**, with the cell
    under the finger ringed on press and stamped on lift.
  - **320×480** fits the entire 20×15 level at exact 2× (`320×240`) with zero
    scrolling.
- **Level Sheet (`320x240_18_level_sheet.png`, `320x480_15_level_sheet.png`):**
  opened by tapping/selecting `[map 2 ▾]`. Shows level thumbnails with stars,
  dashed `+ new level` (undoable), and Trash to delete the last level.
- **Move-to-Drawer Sheet (`320x240_22_move_drawer.png`, `320x480_19_move_drawer.png`):**
  opened by holding a stamp (or holding `A`/`↵` on it): `[stamp] → [Ground]
  [Backdrop] [Things]`.

### 3.5 Music (`320x240_08_music.png`, `320x480_06_music.png`)

- All 4 chords (`C`, `F`, `G`, `Am`), green `Hear/Pause`, 8-beat chord + drum
  strip, 3 picture instruments, drum toggle, `level starts → music on` toggle,
  and `[Moy ?]` fit on one screen with zero reading. `Hear/Pause` is reached by
  focus + `A`/`↵` (or `H` on T-Deck / `X` on pad), leaving `M`/`Y` for Moy.

### 3.6 Play, Pause Card, and Back

| 320×240 Play (T-Deck `Mic` + `L`) | 320×240 Pause Card (Wrench Focus) |
|---|---|
| ![Play T-Deck](junior_small/320x240_09_play_pad.png) | ![Pause card](junior_small/320x240_23_pause_card.png) |

- **Way back from Play:**
  - **T-Deck:** **Mic** (the T-Deck has no Esc, and Backspace is the game's B
    button). The top-right chip draws `[Mic] [Rules]` and fades after 3 s; when
    Moy has a hint due, it **comes back with `[Moy ?]` and stays**.
  - **Gamepad:** **Start** (chip draws `[Start] [Rules]`; `Select + Start`
    returns straight to Edit).
  - **Touch-only 320×240 (`320x240_10_play_touch.png`):** 1× `160×120` game
    centered at top with `[← tab]`, `[Moy ?]`, and touch pad below.
  - **320×480 portrait (`320x480_07_play.png`):** 2× `320×240` game on top,
    `[← tab]` + live Moy `?` bubble in the middle, touch pad below.
- **In-level button sign:** draws the active input's button — **`L`** on
  T-Deck (`320x240_09_play_pad.png`), **`A`** on gamepad and touch
  (`320x480_07_play.png`).
- **Pause Card (`320x240_23_pause_card.png`, `320x480_20_pause_card.png`):**
  carries the **wrench picture** (`Fix in Junior`) as the **first focus** after
  a fall at Level 2's gap, and the **first key press after it acts** (no
  focus-reveal dead press).

### 3.7 The Three First Steps (`+ New`), `Aa` Off vs `Aa` On

All three steps are mocked on both sizes with `Aa` off (picture-only banner)
and `Aa` on ("Draw someone to play", "Put them on the level", "Make them
move"): `320x240_11_step1_off.png`..`320x240_16_step3_aa.png` and
`320x480_08_step1_off.png`..`320x480_13_step3_aa.png` (shown in full on both
contact sheets).

---

## 4. The First Ten Minutes on a Handheld

### 4.1 Setup's Last Step → Finished Level 2 of Moy's Jump

1. **Setup Step 7:** primary button launches **Moy's Jump**.
2. **Level 1:** walk right into Level 2.
3. **Level 2's gap:** ground sign shows the input's own button (`L` on T-Deck,
   `A` on pad/touch) beside the wrench sign; pressing it does nothing and Moy
   falls.
4. **Pause → Fix in Junior:** child presses **Mic** (T-Deck), **Start** (pad),
   or `[← tab]` (touch). Pause card opens with wrench **Fix in Junior** focused
   first; the first press of `A`/`↵` (or tap) immediately copies Moy's Jump and
   opens Junior on Level 2, Moy's Rules page, with H3 active.
5. **Adding the jump (H3, 3 picks):** hand on `+ [when] →` → Trigger picker
   opens on Keys/Pad with hand on `L pressed` / `A pressed` → hand on `+` →
   Action picker opens on Move (no Trash) with hand on `jump`.
6. **Testing (H4):** hand points at green `▶ Play`. Child plays, jumps the gap,
   beats Level 2, earns the star, and enters Level 3.

### 4.2 New Game from `+ New` → A Hero That Moves

1. **Home → Make → `+ New`:** opens **Paint** with Step 1 banner (picture-only
   with `Aa` off; `"Draw someone to play"` with `Aa` on).
2. **Draw 10+ pixels** (touch or held `A`/`↵` + arrows): Step 1 clears; Step 2
   banner points at **Map**.
3. **Place on ground** (tap or `A`/`↵`): Step 2 clears; Step 3 banner points at
   **Rules**.
4. **Add rule:** `+ rule` → `← → held` → `+` → `walk`. Step 3 clears; `▶ Play`
   pulses.
5. **Play:** child walks their own character across the level.

---

## 5. Button and Key Map

Every action works with the **minimum gamepad** (`d-pad`, `A`, `B`, `Start`),
**touch alone**, and **T-Deck keys + trackball**. `B` and `Backspace` **only
ever go back** — never delete, never leave Junior from the top bar. `M`
(T-Deck) / `Y` (pad) is **always Moy**.

| Screen | Touch | Minimum Gamepad (`d-pad / A / B / Start`) | Extra Pad (`X / Y / L / R / Select`) | T-Deck (Keys + Trackball) |
|---|---|---|---|---|
| **Frame & `···` Sheet** | Tap tab, Undo, Play, `···` (or House in portrait) | `Up` enters bar; `←/→` moves; `A` activates; `B` stays in Junior (never leaves); `Start` opens `···` sheet | `L/R` (`Sel+←/→`) switch tabs; `Sel+Start` = Play; `Y` (`Sel+B`) = Moy | `Q/E` switch tabs; `Ctrl+Z` Undo; `P` Play; `Mic` opens `···` sheet; `M` = Moy |
| **Rules (list)** | Tap thing, solid switch, counter, tile, `+`, `+ rule`; swipe long strip | `d-pad` moves across thing row, counters, strips, tiles; `A` opens picker/toggles; `B` lifts to thing row / bar | `X` (`Sel+A`) deletes focused tile; `Y` (`Sel+B`) = Moy | `W/A/S/D` or Trackball moves; `↵` / ball click picks; `Backspace` goes back (never deletes); `M` = Moy |
| **Pickers & Sheets** | Tap group tab, tile/dots, Trash; swipe vertically to scroll when next row peeks; tap outside closes | `d-pad` moves across grid & group tabs (scrolls automatically when more rows sit below); `A` picks; `B` closes | `L/R` switches group; `Y` = Moy | Trackball / `W/A/S/D` moves & scrolls; `↵` picks; `Q/E` group; `Backspace` closes; `M` = Moy |
| **Paint (8×8 & Backdrop)** | Drag paints; tap tool, mirror, swatch, `[Pic ▾]`, `+`, `[Moy ?]` | `d-pad` moves cursor; `A` (held) draws stroke; `B` toggles canvas ↔ tools/swatches; focus `[Pic ▾]` + `A` opens Picture Sheet | `X` cycles tool; `Y` = Moy | Trackball / `W/A/S/D` moves; `↵` (held) paints; `Backspace` toggles canvas ↔ tools; focus `[Pic ▾]` + `↵` opens Picture Sheet; `M` = Moy |
| **Map** | Drag pans; tap rings cell & stamps on lift; tap `[map 2 ▾]`, `[-/+]`, eye, zoom, tray; hold stamp to move drawer | `d-pad` moves cursor (auto-pans); `A` stamps (hold `A` on tray stamp to move drawer); `B` toggles grid ↔ sub-bar/tray; focus `[map 2 ▾]` + `A` opens Level Sheet | `X` toggles Eraser; `Y` = Moy | Trackball / `W/A/S/D` moves; `↵` stamps; `Backspace` toggles grid ↔ tray; focus `[map 2 ▾]` + `↵` opens Level Sheet; `M` = Moy |
| **Music** | Tap chord, beat, drum dot, instrument, toggles, Hear, `[Moy ?]` | `d-pad` moves; `A` places/toggles (focus Hear + `A` plays); `B` lifts to bar | `X` toggles Hear/Pause; `Y` = Moy | Trackball / `W/A/S/D` moves; `↵` places/toggles; `H` toggles Hear/Pause; `Backspace` lifts; `M` = Moy |
| **Play** | Touch pad (`stick`, `A`, `B`), `[← tab]`, `[Moy ?]` | Game (`d-pad`, `A`, `B`); `Start` opens Pause card (wrench **Fix in Junior** first focus; first press acts) | `Sel+Start` returns directly to Edit | Game (`W/A/S/D`, `L`/`K`, `Backspace`=B); **Mic** opens Pause card / returns to Edit |

---

## 6. What Differs from Big Junior and Why

| Area | Big Junior (1024×600+) | Small Junior (320×240 & 320×480) | Why |
|---|---|---|---|
| **Live stage** | Always docked beside work (`320×240`) | Full-screen Play mode (`▶ Play` ↔ `Mic`/`Start`/`[← tab]`) | One screen at a time; a shrunk stage beside work leaves neither playable nor editable. |
| **Frame chrome** | Left 88 px rail + window title bar | 38 px top bar (320×240) or 44 px top + 50 px bottom bars (320×480); unified `···`/`Start` sheet | Preserves full 320 px width for Rules, Map, and Music while keeping targets ≥36 px. |
| **Pickers** | Floating popover anchored to tile | Full-work-area sheets with 2× (48 px) / 3× (72 px) art, real `junior_rules.py` groups, no Trash from `+`, whole-rule Trash on triggers | Floating popovers clip at 320 px; full sheets let Moy fill the tile cleanly. |
| **Strip Moy art** | 48×48 (`junior.moyjr` at 2×) | 8 single-actor Moy pictures redrawn tighter at 24×24 with Moy at 2× (16×16) | Prevents Moy shrinking to 8×8 inside 34–42 px strip tiles and category tabs. |
| **Map grid** | 24 px cells + thumbnail row | Integer 2× (`16 px`) grid (+ `3x` zoom on 320×240), `[-/+]` width, Level Sheet from `[map 2 ▾]` | 20×16 = 320 px fits a full screen's width cleanly. |
| **Moy & hints** | Permanent corner mascot + bubble | `[Moy ?]` badge on every tab at 320×240, `M`/`Y` always Moy, 42 px banner above scrolling rules, persistent `[Mic/Start + Moy ?]` chip in Play when hint due | Zero permanent clutter while keeping Moy one press away everywhere. |

---

## 7. Code Reuse vs New Small-Screen Work

**Serves as-is (zero or minimal change):**
- `runtime/editors/junior_rules.py` — pure program model (`pages`, `strips`,
  `triggers`, `actions`, `add_rule`, `set_number`, counters).
- `runtime/editors/junior_kinds.py` — tile kinds, drawers, `move`, `sky`,
  `overlay` (only its tray draw needs a compact/sheet variant).
- `runtime/editors/junior_pics.py` and `junior.moyjr` — already draws at
  `24`, `48`, `72` px with per-input button faces (`tdeck`, `pad`, `touch`).
  Add the 8 tighter 24×24 larger-Moy variants in
  `native/moy_ui/icons/junior/junior_art.py`.
- `runtime/editors/junior_music.py` — `read_song`, `write_song`, `READY`
  sounds, `chord_steps`, clip recording.

**Shared UI elements vs Junior's own drawing:**
- The shared interface elements (`ui_draw`, `uitree`, shared scrolling cards
  and sheets) serve for **tabs, buttons, switches, sheets, cards, swatches, and
  hints**.
- Only **the rule tiles and strips, the paint picture, the map grid, the beat
  strip, and Moy's hand** are Junior's own drawing.

**Needs small-screen work:**
- **`runtime/editors/junior_hints.py`:** must target tiles inside full-screen
  pickers and sheets — opening a picker directly on the hinted tile's **group**
  and scrolling it into view, keeping the hint banner clear of the pointed
  target (scrolling rules above it), and bringing back the Play exit chip with
  Moy's `?` when a hint becomes due during Play.
- **Board staging (`board.toml`):** stage `junior*.py` and `junior.moyjr`
  (~46 KB RAM when inflated) on `tdeck`, `cores3`, and `guition_s3` (§8 D4).
- **Layout and input branch in `runtime/editors/junior.py`, `junior_paint.py`,
  `junior_map.py`, `junior_music.py`:** compact landscape (`320×240`) and
  portrait (`320×480`) layouts, unified `···`/`Start` sheet + Grow picture
  confirm, full-sheet 2×/3× pickers and Level/Picture/Sounds/Move sheets,
  `Mic`/`Start` Play handoff, wrench **Fix in Junior** Pause card with
  first-press activation, and dedicated `0` cell in the number grid.
- **Touch-only Play on 320×240:** add the 1× centered (`160×120`) + bottom
  touch pad viewport mode in `runtime/shell/touch_pad.py` (§8 D3).

---

## 8. Decided (owner, 2026-12-25)

| # | Decision |
|---|---|
| **D1** | **Fullscreen 38 px top bar on 320×240:** Junior replaces the 24 px handheld shell bar while open, keeping tabs and Play finger-sized. |
| **D2** | **Direct entry from Play on Moy's Jump Level 2:** The Pause card puts wrench **Fix in Junior** as its first focus after a fall at the gap, and the first key press acts immediately. |
| **D3** | **Touch-only Play on 320×240:** Runs the 160×120 game at 1× centered at top with touch controls and `[← tab]` below, expanding to 2× fullscreen on any physical key or gamepad press. |
| **D4** | **Stage all three S3 boards together:** `tdeck`, `cores3`, and `guition_s3` stage `junior*.py` and `junior.moyjr` in the same milestone. |
| **D5** | **Grow stays available on handhelds:** `Grow` (in `···`/`Start`) asks once with pictures before opening the handheld full Editor, with **Back to Junior** returning. |
| **D6** | **Larger Moy on action tiles & scrolling pickers:** Pickers draw `junior.moyjr` at **2× (48 px)** on 320×240 (`73×62 px`, 4 cols) and **3× (72 px)** on 320×480 (`94×86 px`, 3 cols) with dots below; groups with more tiles than fit scroll vertically inside the shared card element with the next row peeking at the bottom edge (no `1/2` paging); the 8 single-actor Moy pictures get tighter 24×24 redraws with Moy at 2× (16×16) for strips and category tabs. |
| **D7** | **Walkthrough rulings (points 1–15):** `Mic` (T-Deck) and `Start` (pad) leave Play (chip returns with Moy `?` when a hint is due); `M`/`Y` is always Moy with `[Moy ?]` on all four tabs at 320×240; `B`/`Backspace` only ever go back; one `···`/`Start` sheet holds Play/Redo/Aa/System/Grow/Leave; pickers match `junior_rules.py` groups with no Trash from `+` and whole-rule Trash on triggers; dedicated `0` cell where allowed; Level page keeps its counters row; Map drags to pan, taps to stamp on lift, and has `[-/+]` width; plain eye for Show me, `▾` for dropdowns, house for Leave, 3 px focus-ring gap, and tinted backing for white pictures on Moy Day. |
