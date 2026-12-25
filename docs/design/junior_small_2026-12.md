# Editor Junior for Small Screens (2026-12)

Design specification for running Editor Junior on Moybyte's small handhelds —
**320×240 landscape** (LilyGO T-Deck 2.8″, M5Stack CoreS3 SE 2.0″) and
**320×480 portrait** (Guition S3 3.5″) — with no computer required.

**Decision (owner, 2026-12-25):** Children on the small consoles finish Moy's
Jump and make small games in Junior directly on the handheld, using a gamepad,
touch screen, or the T-Deck's keyboard and trackball. Complex code games stay
in the full Editor; Junior does not open them. (This supersedes the earlier
handheld-edits-in-browser handover in `docs/junior_learning_2026-12.md` §1 Q11
and `docs/design/boot_and_setup_2026-12.md` §3.4.) The design below was
approved the same day with the five decisions and icon-size revision recorded
in §8.

**Standing authorities:** `docs/junior_learning_2026-12.md` (the learning
model, Moy's Jump, Moy's hints, Rules, Map, Paint),
`docs/theme_and_shell_2026-11.md` (Moy Day/Night themes, focus marks, minimum
gamepad rule §1.6), and `runtime/editors/junior.py` (today's desk
implementation).

**Mockups** (rendered on the host workstation with real fonts, Moy Day and Moy
Night theme roles, `junior.moyjr` colour pictures, and
`system_carts/moybyte.moys_jump.moy` art):
`docs/design/junior_small/320x240_contact_2x.png` and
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
- **No reading required:** with **Aa** off, every control a child acts on is a
  picture alone — no `"Edit"`, `"Lv"`, `"Gnd"`, `"Ground/Sky/Things"`, or
  sentence hints. Words appear only when **Aa** is on (or on long-press), and
  fit without clipping. Bottom key hints are for keys/pads only and keep one
  short word, as the rest of the console does.
- **One thing on screen at a time:** the live stage does not share the work
  screen. Work → Play → Back returns to the exact tab, page, and focus.
- **Same visual language and cart data:** identical tile tints, `junior.moyjr`
  colour icons, and cart files (`blocks.json`, `sprites.moyspr`, `map.moymap`,
  `scenes/`, `music.moyaud`, `config.json`, `backdrop.moyimg`). A game started
  on a T-Deck opens unchanged on a P4 and vice versa.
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

Junior runs fullscreen (replacing the handheld's 24 px shell bar, as a running
game does; §8 D1) so its tabs and Play button stay finger-sized without losing
62 px to stacked bars.

### 2.1 320×240 Landscape

| Moy Day (Light — default boot theme) | Moy Night (Dark) |
|---|---|
| ![320x240 Rules light](junior_small/320x240_01_rules_light.png) | ![320x240 Rules dark](junior_small/320x240_01_rules.png) |

- **38 px top bar (`y = 0..38`):** `[Rules 40]` `[Paint 40]` `[Map 40]`
  `[Music 40]` `|` `[Undo 36]` `[▶ Play 58]` `[··· 36]`. Every item is
  36–58 px wide × 32 px tall (316 px total).
- **`···` (More / System menu, also opened by `Start`):** a 4-row picture
  sheet holding **Redo**, **Aa** (words on/off), **Grow** (open in full
  Editor), and **Leave** (saves and returns to Home/Make).
- **Bottom hint strip (`y = 220..240`, 20 px):** shown only when keys or a
  gamepad were used last; hidden on touch, giving touch users the full 202 px
  height (`y = 38..240`).
- **Declined alternative (44 px left rail):** A left rail mimicking big Junior
  cuts work width to 268 px — too narrow for Map's 20-column level grid at 2×
  (320 px), Music's 8-beat strip, and multi-tile rules — and runs out of
  vertical space after 5 icons, squeezing Play and leaving no room for
  More/Leave.

### 2.2 320×480 Portrait (Guition S3)

| Moy Day (Light — default boot theme) | Moy Night (Dark) |
|---|---|
| ![320x480 Rules light](junior_small/320x480_01_rules_light.png) | ![320x480 Rules dark](junior_small/320x480_01_rules.png) |

- **Top Action Bar (`y = 0..44`, 44 px):** `[← Leave 40]` `[Undo 40]`
  `[Redo 40]` `[Aa 40]` `[··· Grow 38]` `[▶ Play 84]`.
- **Bottom 4-Tab Bar (`y = 430..480`, 50 px):** `[Rules]` `[Paint]` `[Map]`
  `[Music]`, each 74×40 px — easy thumb targets in portrait grip.
- **Work area (`y = 44..430`, 386 px tall):** docks Moy's 42 px hint/goal
  banner cleanly above the tab bar without hiding rules, and shows an entire
  20×15 level at 2× (320×240) on Map with zero scrolling.

---

## 3. Screens and Flows

### 3.1 Tile Art Scale (Larger Moy)

In `native/moy_ui/icons/junior/junior_art.py`, every picture is authored on a
48×48 canvas and baked to 24×24 (`junior.moyjr`), with `me` at scale 3 (24×24
on 48×48). Drawn at 1× (24 px) inside a 50–66 px picker button, Moy shrank to
8×8 px and looked lost in the button (§8 D6).

- **In pickers:** draw `junior.moyjr` at **2× (48×48 px)** on 320×240 (4 cols
  × 2 rows of `73×62 px` buttons, dots cleanly below at `y+55`) and at
  **3× (72×72 px)** on 320×480 (3 cols × 3 rows of `94×86 px` buttons, dots
  cleanly below at `y+79`). Dots never overlap the art.
- **In rule strips and category tabs** (where 48 px does not fit inside a
  34×34 or 42×42 tile): redraw the **8 single-actor Moy pictures** at 24×24
  with Moy at 2× (16×16 px) filling the tile: `pic_walk`, `pic_jump`,
  `pic_fall`, `pic_gone`, `pic_hide`, `pic_show`, `pic_home`, and `pic_again`.
  (`pic_bump` and `pic_touching` carry two sprites side by side and stay as
  tight 1× pairs.)

### 3.2 Rules

- **Thing row:** horizontal pills for each thing in the level plus the Level
  page (`[Moy] [Coin] [Flag] [Cloud] [Map]`). On non-hero pages, the **Solid
  switch** sits at the right end (`320x240_02_rules_long_scroll.png`). On the
  hero's page, a gold-ringed `[Moy ?]` badge sits at the right end; tapping it
  (or pressing `M` / `Y`) opens Moy's hint banner.
- **Rule strips:** one card per rule (`44 px` tall on 320×240 with `34×34`
  tiles; `54 px` tall on 320×480 with `42×42` tiles), ending in a dashed `+`
  slot. A dashed `+ [when] →` bar sits under the last rule.
- **Long rules (5+ tiles):** single-row **horizontal pan** per strip with a
  right-edge `→` indicator and 2 px scroll thumb
  (`320x240_02_rules_long_scroll.png`). Moving focus left/right keeps the
  focused tile in view; touch swipes horizontally. *(Declined alternative:
  2-line wrapping doubles a strip to 88 px, eating half the 320×240 work area
  and pushing other rules and `+ rule` off screen.)*
- **Aa words mode (`320x240_05_rules_words.png`):** strip height expands to
  `56 px` so short labels (`L/R`, `walk`, `L`, `jump`) sit cleanly under each
  tile with zero overlap.

**Full-sheet Tile Picker (Light & Dark, 2× on 320×240 / 3× on 320×480):**

| 320×240 Picker (Light — 2× art, 4×2) | 320×480 Picker (Light — 3× art, 3×3) |
|---|---|
| ![320x240 Picker light](junior_small/320x240_03_picker_light.png) | ![320x480 Picker light](junior_small/320x480_02_picker_light.png) |

Real counts from `runtime/editors/junior_rules.py` and `junior_kinds.py`
(up to 21 triggers and 11 hero / 16 thing actions) and how each group pages
with **8 tiles/page** on 320×240 and **9 tiles/page** on 320×480:

| Picker | Category tab | Tiles in group | 320×240 (4×2, 8/page) | 320×480 (3×3, 9/page) |
|---|---|---|---|---|
| **Triggers** | **Keys/Pad** | 9 (`held:lr`, 4 dirs held, `press:a/b/up/down`) | 2 pages (`8 + 1`, `◀ 1/2 ▶`) | 1 page (all 9) |
| **Triggers** | **Bumps** | 1 (`ground`) + 1 per other thing (up to ~7) | 1 page (pages if >8) | 1 page (pages if >9) |
| **Triggers** | **World** | 3 (`always`, `start`, `dice`) + 1 per counter | 1 page | 1 page |
| **Actions** | **Move** | 3 on hero (`walk`, `jump`, `fall`); 5 on thing (`move:r/l/u/d`, `home`) | 1 page | 1 page |
| **Actions** | **Sound** | 2 (`sfx`, `music`) | 1 page | 1 page |
| **Actions** | **Look** | 3 (`gone`, `hide`, `show`) | 1 page | 1 page |
| **Actions** | **World** | 2 (`again`, `next`) + 2 per counter (`±`) | 1 page (pages if >8) | 1 page |
| **Actions** | **Time** | 2 (`wait`, `repeat`) | 1 page | 1 page |

- **Deleting a tile or rule:** when editing an existing action tile, the red
  **Trash** button sits at top-right (320×240) or bottom (320×480) of the
  picker; when editing a trigger tile, Trash deletes the whole rule strip. `X`
  or `Backspace`/`Del` also deletes the focused tile directly (Undo restores).

**Full-sheet Number Picker (`320x240_04_rules_number.png`, `320x480_03_rules_number.png`):**
- Shows the tile's 2× (48 px) picture, the giant numeral (`5`), a 2×5 grid of
  dot buttons (`1..10`, or `0..10` for gravity/counters), and the red Trash
  button.

### 3.3 Paint (`320x240_06_paint.png`, `320x480_04_paint.png`)

- **320×240:** 160×160 px 8×8 canvas (`20 px/cell`) on the left with mirror
  guide and focus cursor; on the right, 4 tools (`Pen`, `Fill`, `Erase`,
  `Mirror`), 4×3 grid of 12 `SWATCHES`, picture-only switcher (`[Moy 2× ▾]`,
  no word with `Aa` off) opening the 3-drawer sheet, and dashed `[+]`.
- **320×480:** tools + mirror switch across the top, 208×208 px 8×8 canvas
  (`26 px/cell`), 2×6 colour swatches, and inline 3-drawer picture tray.
- **Backdrop picture (160×120):** selecting the Backdrop drawer's landscape
  stamp opens it at 1× (`160×120`) on 320×240 or 2× (`320×240`) on 320×480
  with 3 pencil sizes, bucket, and eraser (no mirror), matching
  `docs/junior_learning_2026-12.md` §6.2.

### 3.4 Map (`320x240_07_map.png`, `320x480_05_map.png`)

- **Zero words with `Aa` off:** level picker is `[map icon + numeral + ▾]`,
  wide-level control is screen dots + `+`, Show me is the eye icon, zoom is a
  zoom-in icon (`2x` = 16 px cells / `3x` = 24 px cells), and drawer tabs are
  the three drawer pictures alone (brick with firm edge, cloud, coin with rule
  dot).
- **320×240:** 2× (`16 px`) cells show all 20 columns × 7 rows; dragging or
  moving the d-pad cursor pans across rows and across wide screens (1–3
  screens). Holding a stamp (or holding `A` on it) opens the 3-drawer move
  picker.
- **320×480:** **exact 320×240 (2×)** — the entire 20×15 level fits with zero
  scrolling, above the 3-drawer picture tray and `48×48 px` stamps.

### 3.5 Music (`320x240_08_music.png`, `320x480_06_music.png`)

- Every control of big Junior's Music tab fits on one screen with **no reading
  required**: 4 colour-coded chords (`C`, `F`, `G`, `Am`) + green `Hear/Pause`,
  8-beat chord strip + 8 drum dots, 3 picture instruments (piano, gamepad,
  flute), drum picture toggle, and `level starts → music on` toggle (plus a
  picture-only chord→beat Moy banner on 320×480).
- **Sounds picker** (from a sound tile in Rules): full-sheet 4×2 grid of the 8
  ready sounds (`junior_music.READY`) + Record + up to 4 clips where the board
  has a mic.

### 3.6 Play, Back, and Seeing Changes

- **Entering Play:** tap green `▶ Play`, press `Select + Start` (CoreS3), `P`
  (T-Deck), or `Start → Play` (minimum pad).
- **During Play (zero words with `Aa` off):**
  - **320×240 gamepad / T-Deck (`320x240_09_play_pad.png`):** full 320×240 (2×)
    game with a brief top-right picture chip (`←` + active tab icon) that fades
    after 3 s.
  - **320×240 touch-only (`320x240_10_play_touch.png`):** 160×120 (1×) game
    centered at top, picture-only `[← tab]` top-left, `[Moy ?]` top-right, and
    touch pad below (§8 D3). Any key/pad press hides the pad and expands to 2×
    fullscreen.
  - **320×480 portrait (`320x480_07_play.png`):** full 320×240 (2×) game on
    top; picture-only `[← tab]` and live Moy `?` bubble in the middle; touch
    pad below. Tapping Moy's bubble jumps straight to the hinted Rules page.
- **Returning:** `Esc` (T-Deck), `Start → Back` / `Select + Start` (pad), or
  `[← tab]` (touch) restores the exact tab, thing page, scroll offset, and
  focus.
- **Seeing that a change did something:** any edit pulses `▶ Play` with a gold
  ring; sounds, Music's `Hear`, Paint's thumbnail, and Map update immediately;
  returning after a stall or unfixed touch opens Moy's 42 px hint banner.

### 3.7 The Three First Steps (`+ New`), `Aa` Off vs `Aa` On

A new game with no challenges guides the child through three steps (Paint →
Map → Rules). With **Aa off**, Moy's banner uses pictures only; with **Aa on**,
it shows the three short lines ("Draw someone to play", "Put them on the
level", "Make them move").

| Step | 320×240 (`Aa` OFF — pictures) | 320×240 (`Aa` ON — words) |
|---|---|---|
| **1. Paint** | ![Step 1 off](junior_small/320x240_11_step1_off.png) | ![Step 1 aa](junior_small/320x240_14_step1_aa.png) |
| **2. Map** | ![Step 2 off](junior_small/320x240_12_step2_off.png) | ![Step 2 aa](junior_small/320x240_15_step2_aa.png) |
| **3. Rules** | ![Step 3 off](junior_small/320x240_13_step3_off.png) | ![Step 3 aa](junior_small/320x240_16_step3_aa.png) |

The same three steps on **320×480 portrait** (both `Aa` off and `Aa` on) are in
`docs/design/junior_small/320x480_08_step1_off.png` through
`320x480_13_step3_aa.png` (and on `320x480_contact_2x.png`).

---

## 4. The First Ten Minutes on a Handheld

### 4.1 Setup's Last Step → Finished Level 2 of Moy's Jump

1. **Setup Step 7:** primary button launches **Moy's Jump**.
2. **Level 1:** full-screen walk right into Level 2.
3. **Level 2's gap:** ground shows the `A` button beside the wrench sign;
   pressing `A` does nothing and Moy falls.
4. **Pause → Fix in Junior (§8 D2):** child opens Pause (`Start` / `Esc` /
   `[← tab]`) and picks **Fix in Junior** (copies Moy's Jump to Mine and opens
   Junior on Level 2, Moy's Rules page, with H3 active).
5. **Adding the jump (H3, 3 picks):** hand on `+ [when] →` → pick `A pressed`
   (`L` on T-Deck) → hand on `+` → pick `jump` in the 2×/3× Move picker.
6. **Testing (H4):** hand points at green `▶ Play`. Child plays, jumps the gap,
   beats Level 2, earns the star, and enters Level 3.

### 4.2 New Game from `+ New` → A Hero That Moves

1. **Home → Make → `+ New`:** opens **Paint** with Step 1 banner (picture-only
   with `Aa` off; `"Draw someone to play"` with `Aa` on).
2. **Draw 10+ pixels:** Step 1 clears; Step 2 banner points at **Map**.
3. **Place on ground:** Step 2 clears; Step 3 banner points at **Rules**.
4. **Add rule:** `+ rule` → `← → held` → `+` → `walk`. Step 3 clears; `▶ Play`
   pulses.
5. **Play:** child walks their own character across the level.

---

## 5. Button and Key Map

Every action is reachable with the **minimum gamepad** (`d-pad`, `A`, `B`,
`Start`), **touch alone**, and **T-Deck keys + trackball**.

| Screen | Touch | Minimum Gamepad (`d-pad / A / B / Start`) | Extra Pad (`X / Y / L / R / Select`) | T-Deck (Keys + Trackball) |
|---|---|---|---|---|
| **Top / Bottom Frame** | Tap tab, Undo, Play, `···` | `Up` enters bar; `←/→` moves; `A` activates; `Start` opens `···` menu (Redo, Aa, Grow, Play, Leave) | `L/R` (or `Sel+←/→`) switch tabs; `Sel+Start` = Play; `Sel+B` (`Y`) = Moy hint | `Q/E` switch tabs; `Ctrl+Z` Undo; `P` Play; `Esc` / Trackball click on `···` |
| **Rules (list)** | Tap thing, solid switch, tile, `+`, `+ rule`; swipe long strip | `d-pad` moves across thing row, strips, tiles, `+ rule`; `A` opens picker/toggles; `B` lifts to thing row / bar | `X` (`Sel+A`) deletes focused tile; `Y` (`Sel+B`) follows Moy's hint | `W/A/S/D` or Trackball moves focus; `↵` / ball click picks; `Backspace` back/delete; `M` Moy's hint |
| **Tile / Number Picker** | Tap category tab, page `◀/▶`, tile/dots, Trash; tap outside closes | `d-pad` moves across grid, page arrows & category tabs; `A` picks; `B` closes | `L/R` switches category group | Trackball / `W/A/S/D` moves; `↵` picks; `Q/E` category; `Esc`/`Backspace` closes |
| **Paint** | Drag on 8×8 grid; tap tool, mirror, swatch, `[Pic ▾]`, `+` | `d-pad` moves cell cursor; `A` paints/toggles pixel; `B` toggles focus between canvas and tools/swatches | `Y` opens picture drawer; `X` cycles tool | Trackball / `W/A/S/D` moves cursor; `↵` paints; `Backspace` toggles tools; `M` picture drawer |
| **Map** | Tap/drag to stamp; 2-finger or edge drag pans; tap `[map 2 ▾]`, `👁`, zoom, tray; hold stamp to move drawer | `d-pad` moves cell cursor (auto-pans); `A` stamps (hold `A` on tray stamp to move drawer); `B` toggles focus between grid and sub-bar/tray | `Y` opens Level Picker; `X` toggles Eraser | Trackball / `W/A/S/D` moves cursor; `↵` stamps; `Backspace` toggles tray; `M` Level Picker |
| **Music** | Tap chord, beat, drum dot, instrument, toggles, Hear | `d-pad` moves across chords, beats, drums, instruments; `A` places/toggles; `B` lifts to bar | `Y` toggles Hear/Pause | Trackball / `W/A/S/D` moves; `↵` places/toggles; `M` Hear/Pause |
| **Play** | Touch pad (`stick`, `A`, `B`), `[← tab]`, `[Moy ?]` | Game controls (`d-pad`, `A`, `B`); `Start` opens Pause card with **Back** / **Fix in Junior** | `Sel+Start` returns directly to Edit | Game keys (`W/A/S/D`, `L`/`K`); `Esc` returns directly to Edit |

---

## 6. What Differs from Big Junior and Why

| Area | Big Junior (1024×600+) | Small Junior (320×240 & 320×480) | Why |
|---|---|---|---|
| **Live stage** | Always docked beside work (`320×240` column) | Full-screen Play mode, one press away (`▶ Play` ↔ `[← tab]`) | One screen at a time; a shrunk stage beside work leaves neither playable nor editable. |
| **Frame chrome** | Left 88 px rail + window title bar (`Aa`, `Grow`) | 38 px top bar (320×240) or 44 px top + 50 px bottom bars (320×480); `Redo`/`Aa`/`Grow`/`Leave` in `···` on 320×240 | Preserves full 320 px width for Rules, Map, and Music while keeping targets ≥36 px. |
| **Pickers** | Floating popover anchored to tile | Full-work-area sheet with colour category tabs, 2× (48 px) / 3× (72 px) art, paged when >8 or >9 | Floating popovers clip at 320 px; full sheets let Moy fill the tile at 2×/3× with dots cleanly underneath. |
| **Strip Moy art** | 48×48 (`junior.moyjr` at 2×) | 8 single-actor Moy pictures redrawn tighter at 24×24 with Moy at 2× (16×16) | Prevents Moy shrinking to 8×8 inside 34–42 px strip tiles and category tabs. |
| **Long rules** | Wide 528+ px strip fits ~7 tiles | Single-row horizontal pan with `→` indicator & scroll thumb | Keeps 2–3 rules + `+ rule` visible on 320×240 instead of losing half the screen to wrapping. |
| **Map grid** | 24 px cells + thumbnail row at top | Integer 2× (`16 px`) grid (+ `3x` zoom toggle on 320×240); Level Picker opens as a sheet from `[map 2 ▾]` | 20×16 = 320 px fits a full screen's width cleanly; thumbnails move to a sheet to save vertical space. |
| **Moy & hints** | Permanent corner mascot + bubble | Compact `[Moy ?]` badge (320×240) or 42 px bottom banner (picture-only with `Aa` off; live in 320×480 Play) | Zero permanent clutter on 320×240 while keeping Moy one tap/press away. |

---

## 7. Code Reuse vs New Small-Screen Work

**Serves as-is (zero or minimal change):**
- `runtime/editors/junior_rules.py` — pure program model (`pages`, `strips`,
  `triggers`, `actions`, `add_rule`, `set_number`, counters).
- `runtime/editors/junior_kinds.py` — tile kinds, drawers, `move`, `sky`,
  `overlay` (only its tray draw needs a compact/sheet variant).
- `runtime/editors/junior_hints.py` — stuck detection, stars, goal-level logic,
  first-3-steps state, `path()` targets (works identically while Play runs
  full screen).
- `runtime/editors/junior_pics.py` and `junior.moyjr` — already draws at
  integer multiples of 24 px (`24`, `48`, `72`) with automatic per-input button
  faces (`tdeck`, `pad`, `touch`). Add the 8 tighter 24×24 larger-Moy variants
  in `native/moy_ui/icons/junior/junior_art.py` for 1× strip/tab draws.
- `runtime/editors/junior_music.py` — `read_song`, `write_song`, `READY`
  sounds, `chord_steps`, clip recording.

**Needs small-screen layout and plumbing:**
- **Board staging (`board.toml`):** stage `junior*.py` and `junior.moyjr`
  (~46 KB RAM when inflated) on `tdeck`, `cores3`, and `guition_s3` (§8 D4).
- **Layout branch in `runtime/editors/junior.py`, `junior_paint.py`,
  `junior_map.py`, `junior_music.py`:** compact layout mode (`w < minimum()[0]`,
  landscape `320×240` and portrait `320×480`), full-sheet 2×/3× pickers with
  paging, horizontal strip panning, picture-only `Aa`-off controls, and
  fullscreen `Play ↔ Edit` handoff in `runtime/editors/editor_app.py`.
- **Touch-only Play on 320×240:** add the 1× centered (`160×120`) + bottom
  touch pad viewport mode in `runtime/shell/touch_pad.py` (§8 D3).

---

## 8. Decided (owner, 2026-12-25)

All five recommendations and the tile-icon scale remark are settled:

| # | Decision |
|---|---|
| **D1** | **Fullscreen 38 px top bar on 320×240:** Junior replaces the 24 px handheld shell bar while open (still reaching the system menu and control center via `Start` / `···`), keeping tabs and Play finger-sized without losing 62 px to stacked bars. |
| **D2** | **Direct entry from Play on Moy's Jump Level 2:** The Pause card offers **Fix in Junior** directly (copying the built-in to Mine if needed), beside the Home → Make path. |
| **D3** | **Touch-only Play on 320×240:** When touch is the active input on 320×240, Play runs the 160×120 game at 1× centered at top with touch controls and `[← tab]` below (`320x240_10_play_touch.png`), expanding to 2× fullscreen on any physical key or gamepad press. |
| **D4** | **Stage all three S3 boards together:** `tdeck`, `cores3`, and `guition_s3` all stage `junior*.py` and `junior.moyjr` in the same milestone. |
| **D5** | **Grow stays available on handhelds:** `Grow` (in `···`) opens a Junior cart in the handheld full Editor's Blocks/Code tabs, with **Back to Junior** returning while Junior can still read every block. |
| **D6** | **Larger Moy on action tiles** (owner remark: *"the icons depicting actions with Moy look a bit small in relation to the button"*): Pickers draw `junior.moyjr` at **2× (48 px)** on 320×240 (`73×62 px` buttons, 4×2, paged if >8) and **3× (72 px)** on 320×480 (`94×86 px` buttons, 3×3, paged if >9) with dots cleanly below the art; the 8 single-actor Moy pictures (`pic_walk`, `pic_jump`, `pic_fall`, `pic_gone`, `pic_hide`, `pic_show`, `pic_home`, `pic_again`) get tighter 24×24 redraws with Moy at 2× (16×16) for rule strips and category tabs. |
