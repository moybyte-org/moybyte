# Music and Sound UX for the Smallest Tier (320×240, 2026-12)

Design proposal for authoring sounds and music on Moybyte's 320×240 handheld tier: the T-Deck (QWERTY keyboard, trackball, touch), the CoreS3 (Faces Gamepad3, no keyboard), and phones (touch only).

**Chosen and built (owner, 2026-12-23: "Let's build it, it looks really
good").** §3's proposal is the T-Deck's Music tab (`runtime/editors/editor_music.py`,
hosted by `runtime/editors/music_editor_ui.py`). Where the build differs, and why:
- **B steps out, as everywhere** (`docs/history/input_review_2026-12.md`): a slot's
  notes to the lanes, the grid or the lanes to the buttons, the buttons out
  of the Editor. An up past the grid's top does not lift (the grid's top is
  the highest pitch, dozens of presses away); an up from lane 1 does. The
  T-Deck's back is Backspace (moy_ui's hint table), not K.
- **Song (→ Song)** drops the sound into a new row, never over the slot
  last picked.
- The Song toggle in a slot's notes is its way back to the lanes, so there
  is no `< Song` button; **Copy** takes **Swap**'s place where the sound
  is shared.
- The step row's cells the keys reach are wave, volume and effect; the
  chord, the rate and the loop stay in More and the step menu. The Sounds
  strip has no dashed `+` chip (the head's New), and the hint strip names
  no Hear key (moy_ui's hint vocabulary has none): Hear is the head's
  button.
- §1's screenshots and §4's mockups are the 2026-12-02 drawings.

References: `runtime/editors/editor_music.py`, `runtime/editors/editor_sound.py`, `runtime/editors/music_editor_ui.py`, `runtime/editors/music_view.py`, `tests/test_editor_hh_tabs.py`, `docs/media/editor_2026-12/README.md`, `docs/theme_and_shell_2026-11.md`, and `firmware/m5stack_cores3_se/README.md`.

---

## 1. Today on the T-Deck (320×240)

The handheld Editor has seven top-bar tabs: Settings, Blocks, Code, Sprite, Map, Scene, and Music (`runtime/editors/editor_app.py`). The Music tab renders `runtime/editors/editor_music.py` over `MusicEditorUI` (`runtime/editors/music_editor_ui.py`).

`MusicEditor` already has two internal modes (`SONG_VIEW` and `SFX_VIEW` in `runtime/editors/editors_music.py`), chosen once when the tab opens (`MusicEditorUI.build`):
- If the cart has a song with at least one assigned slot (such as `Star Catcher`), the tab opens in `SONG_VIEW`.
- If no slot plays a sound and the bank has sounds, it opens in `SFX_VIEW` (sound-alone mode).

The screenshots below were captured from the live 320×240 host workstation in the Moy Dark theme with the T-Deck input profile.

### 1.1 Opening the Music tab (cart with a song)

![Today: Music tab open on Star Catcher](today_01_song_open.png)

Top to bottom:
- Shell bar (`y = 0..24`): `[Moy]` + 7 editor tabs + Undo/Redo/Play + Battery + Clock (~8 px of horizontal slack remain).
- Chip row (`y = 24..60`): Channel badge (`1`), one lane of slot chips, `row 1/4`, and `Hear`.
- Step row (`y = 60..84`): Shared pill (`Sound 1 ×2`), pitch (`E5`), wave (`SQR`), `Vol 6`, effect dot (`·`).
- Note grid (`y = 84..212`): One 8-step page over one octave.
- Hint strip (`y = 212..240`): `↵ Note`, `A D Slot`, `W S Lane`, `Q E Tab`.

### 1.2 Editing a sound

Moving on the grid uses arrows (or trackball rolls); `↵` toggles a note. On the first edit of a shared sound, the once-only ask popover appears:

| First edit of a shared sound | After confirming "All 2" |
|---|---|
| ![Today: shared sound ask](today_02_edit_ask.png) | ![Today: note edited](today_03_edit_note.png) |

**Gaps in today's edit flow:**
- **Step controls are unreachable by keys or pad.** `_draw_music` sets `elsewhere=not self.popped()`, so focus never leaves the grid for `SQR`, `Vol`, `FX`, or `Hear`.
- **Changing an effect, chord, or whole-sound wave by keys** requires opening the hidden slot menu (hold `↵` for `HOLD_MS`, or `Y`), navigating down 7 rows to `Steps`, then into `Effect` / `Chord` / `Sound's wave` — **13+ presses** with zero on-screen cue that the menu exists.

### 1.3 Making a new sound

| Slot menu in Song view (no "New sound") | Sound-alone view (unreachable from Song view) | Sound-alone menu (Y only; hold-Enter ignored) |
|---|---|---|
| ![Today: slot menu](today_04_slot_menu.png) | ![Today: sound alone](today_08_sound_alone.png) | ![Today: sound-alone menu](today_09_sound_alone_menu.png) |

**Gaps in today's new-sound flow:**
- **Dead end on any cart with a song.** `_MENU_SONG` (`music_editor_ui.py`) contains `Copy`, `Paste`, `Make a copy`, `Add a row`, `Tempo`, `Rate`, `Rename`, `Steps`, and `Delete`. It has **no `New sound` entry** and **no control to switch to `SFX_VIEW`**. Game-only SFX that are not placed in the song cannot be viewed or edited at all, and the only way to create an extra sound is the workaround of duplicating an existing slot with `Make a copy`.
- **Broken on T-Deck keys even in sound-alone mode.** `_confirm` (`music_editor_ui.py`) checks `if self.musicedit.in_song(): self.open_menu()`, so holding `↵` does nothing in `SFX_VIEW`. Opening the menu to reach `New sound` or `Into a slot` requires gamepad `Y` (`Select + B`).
- **Truncated sound chips.** In `SFX_VIEW`, unnamed sounds draw as `1 Soun...`, `2 Soun...`, `3 Soun...`, making them indistinguishable.

### 1.4 Making a song from sounds and hearing it

| After Add a row: silent slot | Pressing Enter opens the sound picker | Hearing the song (Hear → Pause) |
|---|---|---|
| ![Today: silent slot](today_05_silent_slot.png) | ![Today: assign sound menu](today_06_assign_sound.png) | ![Today: playing](today_07_hear_playing.png) |

**Gaps in today's song & hear flow:**
- **Single-lane tunnel vision.** Only one channel's chips show at a time; switching lanes with `W`/`S` hides the other three channels, so you cannot see how melody, bass, and drums align across rows.
- **Hidden `Add a row` and `Tempo`.** Both live inside the unhinted hold-`↵` / `Y` slot menu.
- **Broken on CoreS3 (gamepad only).** `music_keys` binds slot stepping to letter keys `A`/`D` and lane stepping to `W`/`S`. CoreS3 has no letter keys, so a gamepad user cannot switch slots, sounds, or lanes at all.
- **`Hear` is unhinted and unfocusable.** The `Hear` button sits on screen for taps, and `H` (T-Deck) / `Select + A` (CoreS3) trigger it, but neither key appears in the hint strip and D-pad focus cannot reach the button.

### 1.5 Today's press counts

| Task | Today (T-Deck keys) | Today (CoreS3 pad) |
|---|---|---|
| Make a new blank sound (cart has a song) | **Impossible** (workaround: `Make a copy` = hold `↵` + `↓`×2 + `↵` = 4, creates a duplicate) | **Impossible** |
| Make a new blank sound (cart has no song) | **Blocked on T-Deck keys** (hold `↵` ignored in `SFX_VIEW`) | **6** (`Sel+B` + `↓`×4 + `A`) |
| Edit a note on the grid | **2–4** (arrows + `↵`; +1 if shared ask) | **2–4** (D-pad + `A`; +1 if shared ask) |
| Change wave / volume by keys | **Unreachable** (touch/pointer only) | **Unreachable** |
| Change step effect by keys | **13+** (hold `↵` + `↓`×7 `Steps` + `↵` + `↓`×2 `Effect` + `↵` + `↓`×k + `↵`) | **13+** (same via `Sel+B`) |
| Add a row and assign a sound | **7+** (hold `↵` + `↓`×3 `Add a row` + `↵` + `↵` + `↓`×k + `↵`) | **7+** (same via `Sel+B`) |
| Switch lane and layer a second sound | **3+** (`S` + `↵` + `↓`×k + `↵`; lane 1 vanishes) | **Impossible** (no `W`/`S` keys) |
| Hear / Pause | **1** (`H`, unhinted) or tap `Hear` | **1 chord** (`Sel+A`, unhinted) |

---

## 2. Lessons from PICO-8 and TIC-80 at Small Resolutions

Both PICO-8 (128×128) and TIC-80 (240×136) author complete game audio on smaller screens than Moybyte's 320×240.

| Aspect | PICO-8 (128×128) | TIC-80 (240×136) | Takeaway for Moybyte 320×240 |
|---|---|---|---|
| **Top-level tabs** | 5 tabs total (Code, Sprite, Map, **SFX**, **Music**) | 5 tabs total (Code, Sprite, Map, **SFX**, **Music**) | Both afford two audio tabs because they have only 3 other tabs. Moybyte already has 7 tabs filling 320 px. |
| **Sound bank & creation** | Visible `◀ 00 ▶` SFX ID stepper in header; stepping to any empty slot 0–63 creates a sound immediately | Visible 0–63 SFX slot selector + envelope bars always on screen | Always expose sound selection and **1-press `+ New`** directly on screen — never bury sound creation in a context menu. |
| **Song arrangement** | Dedicated 4-channel pattern view: all 4 channels visible side by side with SFX IDs and loop/stop flags | Left frame list + 4-channel tracker columns visible together with Track, Frame, Tempo, and Play buttons | Show **all 4 channels simultaneously** when arranging a song so the author sees melody, bass, drums, and SFX channel headroom at a glance. |
| **Note editing vs. effects** | Splits SFX into Pitch mode (draw notes) and Tracker mode (only place to set effects) | Piano view and Tracker view are functionally equal, but new users struggle to place a first note before creating a pattern | **Keep Moybyte's advantages:** one unified `NoteGrid` (no mode split for effects), immediate first-note placement on an open sound, and shared-sound warnings (`×N` + once-only ask). |

---

## 3. UX Proposal

### 3.1 One tab or two on the smallest tier?

**Recommendation: ONE top-level Editor tab (`Music`), with an always-visible `Sounds | Song` segmented toggle inside it.**

Reasons:
1. **Top bar pixel budget is saturated.** At 320 px wide, the 7 existing tabs plus Moy, Undo, Redo, Play, Battery, and Clock leave ~8 px of margin (`today_01_song_open.png`). An 8th top-level tab would overflow or shrink icons below touch-safe size.
2. **Faster switching without leaving audio.** Cycling top-level tabs (`Q`/`E` or `Select + ◀/▶`) traverses all 7 editors. An inside-tab `Sounds | Song` toggle switches between sound design and song arrangement in a single tap or press while keeping the shared `Hear` and `⋯` controls anchored in place.
3. **One mental model across tiers.** Moybyte stores sounds and tracks in one `AudioBank`, and the desk Editor (1024×600) already presents Sounds, Song, and Note Grid inside one `Sound` workspace (`runtime/editors/editor_panes.py`). Keeping one `Music` tab on 320×240 preserves cross-tier consistency while fixing today's unreachable `SFX_VIEW`.

### 3.2 Information architecture (UX first, then UI)

The Music tab owns two peers (`Sounds` and `Song`) plus one drill-down (`Song → Slot Notes`), all sharing a fixed **Top Mode & Action Strip (`y = 26..48`, 22 px)** directly under the shell bar:

- **Left:** `[Sounds | Song]` segmented toggle (always visible).
- **Middle:** Context primary controls (always visible, never menu-only):
  - In **Sounds**: `[+ New]` (primary button, creates a blank sound immediately) and `[Mic]` (icon button when the board has a microphone, opens Record).
  - In **Song (Arranger)**: `[+ Row]` (appends a song row immediately) and `[4/s]` (Tempo button, opens the Tempo stepper).
  - In **Song → Slot Notes**: `[< Song]` (returns to the 4-lane arranger) and `[Swap]` (opens the sound picker for this slot).
- **Right:** `[Hear]` / `[Pause]` (fixed 66 px width so `Pause` never truncates or shifts neighbors) and `[⋯]` (explicit More button opening the contextual menu for Rename, Copy/Paste, Steps, Loop, Delete).

### 3.3 Core flows and on-screen controls

#### Flow 1: Make a new sound
- **On-screen controls:** `Sounds` toggle → **`+ New`** (or the dashed **`+`** chip at the end of the sound strip; or **`New sound`** at the top of the Song slot picker).
- **Behaviour:** Appends a blank sound to `bank.sfx`, selects it, scrolls the sound strip to it, and places the cursor at step 1 `C5` on the blank `NoteGrid` — ready to drop notes immediately. Unnamed sounds show concise labels (`6 #6` instead of `6 Soun...`).
- **On a cart with no song yet:** Opening the Music tab lands directly in `Sounds` on Sound 1, so `+ New` is 1 tap away.

#### Flow 2: Edit a sound
- **On-screen controls:** Sound strip chips (`1 Lead`, `2 Lead 2`, `3 Bass`, …), Step control row (`E5`, `[SQR]`, `[Vol 6]`, `[FX ·]`, `[Chd]`, `[16/s]`, `[Loop]`), and `NoteGrid`.
- **Behaviour:**
  - Arrows / D-pad / tap move and toggle notes on `NoteGrid` (each note sounds as it lands).
  - Pressing `B` / `K` (or navigating up past the grid) lifts focus to the Step control row and Top strip, making Wave, Volume, Effect, Chord, Rate, and Loop directly reachable by D-pad/keys as well as 1-tap touch.
  - `[-> Song]` at the right of the sound strip drops the current sound into the song and switches to `Song` in one action.

#### Flow 3: Make a new song from sounds
- **On-screen controls:** `Song` toggle → **`+ Pick sound`** (or `↵` / `A` on any empty cell in the 4-lane arranger) → Sound Picker menu (with **`New sound`** at the top, followed by `1 Lead`, `2 Lead 2`, …).
- **Behaviour:** If the song has no rows yet, switching to `Song` opens with Row 1 ready and slot `L1 R1` selected. Pressing `↵` / `A` / `+ Pick sound` opens the sound picker; picking a sound fills the slot and shows its number and pitch contour immediately.

#### Flow 4: Arrange across 4 lanes and edit in context
- **On-screen controls:**
  - **4-Lane Arranger grid:** Shows **all 4 channels** (colour-coded in Moybyte's channel inks: blue, green, orange, pink) across 6 visible rows, plus a dashed `+` column on the right and a loop icon (`1`) on the ruler. Linked slots sharing the same sound wear a matching channel-ink border.
  - **Slot Action Bar (bottom):** Names the selected slot (`L1 R2 · 1 Lead ×4`) and exposes three always-visible buttons: **`Pick`** (swap sound), **`Edit`** (primary — opens Slot Notes), and **`Clear`** (silence slot). On an empty slot, it shows **`+ Pick sound`**.
  - **Slot Notes drill-down (`Edit` or `↵`/`A` on a filled slot):** Gives `NoteGrid` 142 px of height with the other three lanes drawn as ghost outlines. The compact header row holds the channel pill (`L1 R2 Lead ×4`), **`Copy`** (visible when shared `×2+` so decoupling is 1 press), and step controls (`SQR`, `Vol`, `FX`). Pressing `B` / `K` or tapping `< Song` returns to the exact slot in the 4-lane arranger.

#### Flow 5: Hear the sound or song
- **On-screen control:** **`Hear`** / **`Pause`** button in the top-right strip — always visible in every view, focusable by D-pad/keys, and 1-tap under touch.
- **Behaviour:** Plays the current sound in `Sounds`, or plays the song from the selected row in `Song` and `Slot Notes`. `H` (T-Deck) and `Select + A` (CoreS3) remain 1-press accelerators and are named in the hint strip.

### 3.4 Press-count comparison (Today vs. Proposed)

| Task | Today (T-Deck) | Proposed (T-Deck) | Today (CoreS3 pad) | Proposed (CoreS3 pad) | Proposed (Touch) |
|---|---|---|---|---|---|
| **Make a new blank sound** (cart has a song) | Impossible | **3** (`K` → `Sounds` `↵` → `+ New` `↵`) | Impossible | **4** (`B` → `Sounds` `A` → `+ New` `A`) | **2 taps** (`Sounds` → `+ New`) |
| **Make a new blank sound** (cart has no song) | Blocked (hold `↵` ignored) | **2** (`K` → `+ New` `↵`) | 6 (`Sel+B` + `↓`×4 + `A`) | **3** (`B` → `+ New` `A`) | **1 tap** (`+ New`) |
| **Edit note on grid** | 2–4 | **2–4** | 2–4 | **2–4** | **1 tap** |
| **Change wave / vol / FX by keys** | Unreachable (wave/vol); **13+** (FX) | **3–4** (`K` → step control → `↵`) | Unreachable (wave/vol); **13+** (FX) | **3–4** (`B` → step control → `A`) | **1 tap** |
| **Add a row + assign a sound** | 7+ (1 lane visible) | **4** (`→` to `+` col `↵` → `↵` picker → `↵`; 4 lanes visible) | 7+ (1 lane visible) | **4** (D-pad to `+` `A` → `A` → `A`; 4 lanes visible) | **2 taps** (`+ Row` → tap sound) |
| **Layer a 2nd channel (arrange)** | 3+ (hides lane 1) | **3** (`↓` lane 2 + `↵` + `↵`; all 4 lanes visible) | Impossible (no `W`/`S`) | **3** (`↓` lane 2 + `A` + `A`; all 4 lanes visible) | **2 taps** (tap cell → tap sound) |
| **Hear / Pause** | 1 (`H`, unhinted) | **1** (`H`, hinted) or **2–3** via `Hear` button | 1 chord (`Sel+A`, unhinted) | **1 chord** (`Sel+A`) or **2–3** via `Hear` button | **1 tap** (`Hear`) |

### 3.5 Carrying across CoreS3 (gamepad only) and Touch

- **CoreS3 (D-pad + A/B + Select/Start, no keyboard):**
  - Uses the same **two-zone focus model** already proven on the handheld Map and Scene tabs (`tests/test_editor_hh_tabs.py`):
    - **Work zone** (Note Grid or 4-Lane Arranger): D-pad moves step/pitch or row/lane; `A` toggles a note or opens Edit/Pick.
    - **Controls zone** (Top strip, Sound strip, Step row, Slot Action Bar): Pressing **`B`** lifts focus from the work zone into the controls; D-pad moves the focus ring across every on-screen button (`Sounds`, `Song`, `+ New`, `+ Row`, `4/s`, `Hear`, `⋯`, `Pick`, `Edit`, `Clear`, wave/vol/fx/rate/loop); `A` activates; `B` drops focus back to the work zone (`B` again leaves the Editor).
  - **Zero letter keys required.** Every task works with D-pad + `A` + `B` alone, while `Select + A` (Hear), `Select + B` (`⋯` More), and `Select + ◀/▶` (Editor tabs) remain optional shortcuts.
- **Touch (phones, T-Deck GT911, CoreS3 FT6336U):**
  - Every action button is 22–24 px tall at 320×240 (scaling proportionally on phone screens) and requires a single tap — no long-press is required for any core task.
  - Under touch (`input_kind() == "touch"`), the bottom hint strip hides, giving its 20 px back to the work area: the 4-lane arranger grows from 29 px to **34 px per lane**, and `NoteGrid` rows grow taller for finger accuracy.
  - Tapping a filled slot selects it; tapping a selected slot (or `Edit`) opens Slot Notes; tapping an empty slot opens the Sound Picker.

---

## 4. Proposed 320×240 Mockups (Moy Dark Theme)

Every mockup below is rendered on the live 320×240 workstation using the real shell bar, Moy Dark theme tokens (`runtime/shell/appearance.py`), `ui_draw` widgets, icon set, `music_view` glyphs/contours, and `note_grid` channel inks.

### 4.1 Sounds view & creating a new sound

| `Sounds` view: bank strip, step controls, `-> Song`, `+ New`, `Mic`, `Hear`, `⋯` | After pressing `+ New`: blank Sound 6 ready for first note |
|---|---|
| ![Proposed: Sounds view](proposed_01_sounds.png) | ![Proposed: New sound](proposed_02_new_sound.png) |

### 4.2 Song 4-lane Arranger & picking/creating a sound into a slot

| `Song` view: all 4 channels visible, `+ Row`, `4/s` Tempo, `Pick / Edit / Clear` | Pressing `↵` / `A` / `+ Pick sound` on empty `L2 R5`: `New sound` at top |
|---|---|
| ![Proposed: Song 4-lane arranger](proposed_03_song_arranger.png) | ![Proposed: Song sound picker](proposed_04_song_pick.png) |

### 4.3 Editing slot notes in context, CoreS3 focus, and Touch layout

| `Song → Slot Notes`: 142 px grid with ghost channels, `< Song`, `Swap`, `Copy`, `Pause` | CoreS3 gamepad focus lifted to `+ Row` (`B` toggles Grid ↔ Controls) | Touch layout: hint strip hidden, 34 px finger-friendly lanes |
|---|---|---|
| ![Proposed: Slot notes in context](proposed_05_song_slot_edit.png) | ![Proposed: CoreS3 focus](proposed_06_cores3_focus.png) | ![Proposed: Touch arranger](proposed_07_touch_arranger.png) |
