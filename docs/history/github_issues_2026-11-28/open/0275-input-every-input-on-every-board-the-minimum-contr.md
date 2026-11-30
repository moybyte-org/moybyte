# #275 — Input: every input on every board, the minimum controller, and keyboard/controller decisions

- **State:** OPEN
- **Labels:** maturity:spec, area:input
- **Author:** nikola-j
- **Created:** 2026-11-24
- **Updated:** 2026-11-24
- **URL:** https://github.com/moybyte-org/moybyte/issues/275

## Description

**Sub-issue of the input tracker (#98).** This issue collects the keyboard and controller work decided on 2026-11-24, which is being done after the online console. It relates to #239 (the on-screen keyboard).

## Decided (owner, 2026-11-24)

- **A field is edited only after Enter.** On the T-Deck, WASD move focus, so a field that grabs typing as soon as it is focused traps the focus. A focused field is a plain stop with a "↵ Edit" hint, and editing starts on Enter, a tap, a click or a pad's A. Enter commits and Esc reverts. A field whose page exists for typing declares `edit="open"`. **This part is being built with the UI API freeze (branch `apifreeze2`), not here.**
- **While editing, the trackball (and the arrows and d-pad) moves the caret.** Left and right move one character; up and down move a line, or go to the start or end in a one-line field. A trackball press acts like Enter. **This is also in the freeze branch.**
- **Every input works across the whole board.** A board with touch types through its keyboard if it has one, and through the on-screen keyboard (#239) if not. A board without touch is driven by its keyboard, trackball or controller. Starting an edit is the moment that decides where the letters come from.
- **L and R are shortcuts, never required.** On the T-Deck and other keyboards they are **Q and E**. Every Bluetooth controller has shoulder buttons, so they stay as shortcuts (for example, switching the Editor's workspaces or the home's tabs). Everything they do must also be reachable by going up to the menu or tab row and choosing there, because a custom-built board may have no shoulders.
- **The desk's window geometry is pointer and touch.** Moving, resizing and snapping windows by keyboard or controller is not built. A P4 with a controller is for playing, and playing is fully controller-driven.
- **A P4 without a touch screen is unsupported until someone asks for one.** Every P4 product we support has touch. The non-touch cases are DIY: a bare dev board with your own panel, or a display bridged to HDMI.
- **Editing with a controller is the Editor's existing pad row** (`docs/media/look_2026-10/EDITOR_LAYOUT.md`, its Input table): Sprite, Map, Scene, Music and Blocks work with a pad, and Code falls back to the on-screen keyboard (#239). Nothing controller-first is built for the Editor.

## To do

1. **The minimum controller is the d-pad, A, B and Start.** Audit every surface (home, pause card, every app, the Editor, the desk's bar) by driving it with only those four through the input matrix. Fix anything that needs a fifth button, and add a test that fails the first time something does.
2. **Trace what "L, R" and "the tabs' shoulders" map to.** The console's pad vocabulary (`runtime/host/moy_input.py` `NAMES`) has no L or R; the docs' claims (`EDITOR_LAYOUT.md`'s Input table, `docs/theme_and_shell_2026-11.md`'s home hints) are to be checked against the T-Deck's Q/E and a Bluetooth controller's shoulders, and corrected in place.
3. **The on-screen keyboard (#239) switches layouts with a key on the keyboard itself**, not with a shoulder button.
4. **Put the decisions above into `docs/theme_and_shell_2026-11.md`**, dated 2026-11-24.

## Board checks

Results from the board runs land as comments here.

## Comments (1)

### nikola-j — 2026-11-24

## Board checks, 2026-11-24: pad only

Both boards ran a recent dev image. I sent only the four minimum buttons (the d-pad, A, B and Start) as the input table's own names, one `py` line each over the dev channel (`ws.input[.source(S)].set_held(name, True)`, held across two loop passes, then released). After each step I read `state` plus the WM mode, the bar's focus, the open Editor tab and any modal. I touched nothing on glass. The driver script and every screenshot are in `~/.cache/moybyte/board_checks_2026-11-24/` on the bench machine, named below.

**Which source I injected into, and why it matters:**
- On the Waveshare P4 I used `ble`, the only non-touch source it declares (`wire_input.TOUCH_BLE_INPUTS`: touch, plus ble as `keys`). Through the table's default source the presses act but the focus never shows (row 1).
- On the T-Deck I used the table's default source. Through `kbd`, presses were dropped intermittently, presumably because the keyboard driver's pass rewrites that source's held mask.

### 1. Waveshare P4: boot to a game and back

| # | buttons | state after | worked? | note |
|---|---|---|---|---|
| 1 | reboot, then Down (default source) | `['launcher','desk']`, desktop mode, input kind `touch` | no visible change | no focus ring on the desk (`p4_01_desk.png`, `p4_02_desk_down.png`) |
| 2 | A | `['launcher']`, **console mode**, Games tab, Bench selected | yes | the desk's focus was on Play without showing it, so A opened the console-mode home (`p4_03_local_a.png`). No hint strip: the default source has no input kind |
| 3 | Down (`ble` source) | unchanged; input kind `keys` | yes | the hint strip appears, naming keyboard keys: ↵ Play, C Change, Y Duplicate, / Search, F, Q E Tabs (`p4_04_ble_down.png`) |
| 4 | Right ×4, then Left ×2 | selection: Bench Lua, Brick Siege, Brick Siege Lua, Bullet Storm, then back to Brick Siege | yes | `p4_05_home_pick.png` |
| 5 | A | `['launcher','desktop']`, cart Brick Siege, no error | yes | the game runs fullscreen (`p4_06_brick_siege.png`) |
| 6 | Start | pause card open (`ws.pause.open`); `state`'s stack does not show it | yes | items: Resume, Play in a window, Restart, Options, Quit. Its hints are ↵ Choose and Esc Resume (`p4_07_pause.png`) |
| 7 | A on Resume, hold Right 1.5 s, hold Up 1 s | game running | yes | the player's tank moved (`p4_08_resumed.png`, `p4_09_moved.png`) |
| 8 | Start, Down ×4 to Quit, A | `['launcher']`, console mode, Brick Siege card selected | yes | the card has no item named Home: Quit is the way home (`p4_10_pause_quit.png`, `p4_11_after_quit.png`) |
| 9 | Up, Up | bar focus on the Games tab | yes, but it took two Ups | the first Up changed nothing visible (`p4_12_bar.png`) |
| 10 | Left, A | the back chevron, then `['launcher','desk']`, desktop mode | yes | the pad path back to the desk is the bar's ‹ (`p4_13_bar_back.png`, `p4_14_back_to_desk.png`) |
| 11 | Down (`ble`) | desk | yes | the focus ring now shows, on Projects, so the desk's focus had started on Play (`p4_15_desk_ble_down.png`) |

No step needed a fifth button or a touch. Every step had a path with the four buttons, once button presses reach the table.

### 2. T-Deck: the Editor's pad row (handheld Editor, one tab under one bar)

| # | buttons | state after | worked? | note |
|---|---|---|---|---|
| 1 | Up, Right, A from the Apps tab (first attempt) | the Up did not reach the bar, so A **ran Moy Mesh**, which stopped at once: `RuntimeError: cart:1259: attempt to index a nil value (global 'ui')` | n/a | a separate finding (`td_04_make_card.png`). Down ×2 and A on the stop card's Home brought the home back (`td_06_stop_home2.png`) |
| 2 | Up, Right, A | bar Apps (3), then Make (4), then the Make tab, card New | yes | `td_07_home_bar.png`, `td_08_make.png`. Make's hints are N New, C Change, X Delete: none names A |
| 3 | A on New | `['launcher','menu']`, Editor open on Settings (`cards`), cart "New Cart" | yes | **open a project**: A on New creates one and opens it (`td_10_editor_open.png`) |
| 4 | Up, Right ×3, A | bar focus 1, 2, 3, 4, then the tab is `paint` (Sprites) | yes | **switch tab** through the bar works (`td_12_editor_bar2.png`, `td_13_sprites.png`) |
| 5 | A on the sprite canvas | pixel (0,0) painted; Undo lights up | yes | **paint a pixel** (`td_14_sprite_painted.png`) |
| 6 | Right ×8, then ×9 | the cursor reaches the canvas's edge, then the palette takes the focus; moving in the palette changes the colour | yes | **move between panes** crosses at the edge (`td_16_sprite_r8.png`, `td_17_sprite_r9.png`) |
| 7 | Up ×4 from the palette; Left, then Up ×3 from the canvas | the focus reaches the header's "‹ 0 ›" stepper, **never the bar** (bar focus None) | **no** | **no pad path from Sprites to another tab**. `PaintLayer.at_top` sends Up to the bar only from the focus keys `pickers`, `prev`, `next` and `{n}`, but the header's focus key is `stepper#1`. Also, Right on the stepper changes the sprite (to 1); it is not a move to "Size" (`td_21_sprite_up3.png`, `td_23_sprite_b.png`) |
| 8 | B (twice: once on the stepper, once on the tools row) | still in Sprites | **no** | B does not step back on this tab. Its hint is "K Back", a keyboard key (`td_24_sprite_b2.png`) |
| 9 | Start, then A on Home | system menu (New Cart: Delete cart; System: Home, Tasks, …), then the home on Make | yes | the only way out of Sprites with the four buttons (`td_25_sprite_start.png`) |
| 10 | A on the New Cart card | Editor reopens on Settings | yes | `td_27_reopen.png` |
| 11 | Up, Right ×4, A | the bar was entered at item 4 (the item focused last time, not the open tab), so the Rights landed on **Undo** (8) and A pressed it | partly | an accidental Undo (`td_28_map.png`) |
| 12 | Left ×3, A | tab `map` | yes | `td_29_map.png` |
| 13 | A, Left, A in Map | **A steps the zoom** (1× to 2×); the arrows pan the view and step the brushes | **no** | **no pad path to place a tile**: painting is a tap in the view (`td_30_map_a.png`, `td_31_map_left_a.png`). The `editor_map.py` header describes these keys as written |
| 14 | Up | bar on Map (5) | yes | Up from the Map view reaches the bar (`td_32_map_up.png`) |
| 15 | Right ×2, A | tab `music` | yes | `td_33_music.png` |
| 16 | Right on the first step | E5 becomes G5 | yes | **edit a step** (`td_34_music_right.png`). A on the step changed nothing visible (volume 0) |
| 17 | Up, then Left ×5 | bar 7, but the Lefts ended on the Moy tile (0), not Blocks (2); A there opened the system menu | partly | unexplained; walking one press at a time from there was exact (Right, Right gave 1, then 2) (`td_36_blocks.png`, `td_37_bar_blocks.png`) |
| 18 | B, Right ×2, A | tab `blocks` | yes | `td_38_blocks.png` |
| 19 | Down, A ("+ add block"), Down ×4 (Draw), A, A (first block) | "line 0,0 to 0,0 in white" placed under "when program starts" | yes | **place a block** (`td_40_blocks_down.png` to `td_43_blocks_placed.png`). A on the event row itself does nothing |
| 20 | Up ×3, Right to 10, A | `['launcher','menu','desktop']`, `plays_fullscreen()` True, no error | yes | **play** from the bar's Play. Right once more lands on the battery (11). Neither shot source shows the cart's frame (the S3 fold): `td_45_play.png`, `td_46_play_game.png` |
| 21 | Start, Down ×3 (Quit), A | back in the Editor on Blocks | yes | `td_47_pause.png`, `td_48_after_quit.png` |
| 22 | B | `['launcher']`, Make, New Cart selected | yes | **back out**: B leaves the Editor from Blocks, but not from Sprites (`td_49_after_b.png`) |
| 23 | Start, Down ×4 (Delete), A, then A on Cancel | confirm opened, then cancelled | yes | the pad can reach Delete (`td_52_delete_confirm.png`). The throwaway **"New Cart" project is still on the T-Deck** (one sprite pixel, one block, one music step) |

### What `EDITOR_LAYOUT.md`'s pad row claims that does not hold on the T-Deck

- **"switch workspace: L, R"**: the input table's sixteen names (`runtime/host/moy_input.py` `NAMES`) have no L or R. The handheld names Q and E (typed keys) for its tabs. With the four buttons, a tab is switched through the bar (Up, then Left/Right, then A). That works from Settings, Map, Music and Blocks, but not from Sprites (row 7).
- **"move focus: Select and the d-pad, by direction"**: the handheld shows one tab and no panes. The d-pad alone moves across a tab's parts by crossing their edges. I did not try Select, which is outside the four.
- **"grow a pane: Select+A"**: there is no pane to grow on the handheld.
- **"Select+Start plays; Start is the console key"**: Start is the console key on glass (the system menu in the Editor, the pause card over a playtest). In code, Select+Start is the desk Editor's alone (`console_input.py` asks `ws.built_editor_desk.select_start()`). On the handheld, Play is the bar's Play and A.
- **Not stated by the row, but met on glass**: B is no back on Sprites; Map cannot paint without touch; every hint strip in the Editor names T-Deck keys (A D ball, K Back, F V Flip, ↵), never pad buttons.

### Gaps

1. **The P4 has no pad.** It declares only touch and `ble` (a HOGP keyboard, kind `keys`), and its README says gamepads are not supported (the USB gamepad is #83). The four-button path exists in the shell, but a user can reach it only through a BLE keyboard's keys, and every hint names keyboard keys. `ui_draw.INPUTS` has a `pad` kind that no board declares.
2. **A press into an undeclared source drives the shell but shows no focus or hints** (P4 rows 1 to 2): the desk's focus is real but invisible until a declared source is used.
3. **Sprites (T-Deck) is a pad dead end:** Up never reaches the bar (`PaintLayer.at_top`'s focus-key list does not include `stepper#1`), and B does not back out. Start, then Home in the system menu, is the only exit.
4. **Map (T-Deck) cannot place a tile with the pad:** A steps the zoom, the arrows pan and pick brushes, and painting is touch only.
5. **The bar's keyboard focus starts at the item focused last time, not at the open tab.** Walking blind therefore lands on Undo (row 11) or overshoots (row 17).
6. **No pause-card item is named Home.** Quit is what returns to the home, on both boards.
7. **Make's hints never name A** (N, C and X only), though A on a card opens it in the Editor and A on New creates a project.
8. **Side finding:** Moy Mesh stops at start on the T-Deck: `cart:1259: attempt to index a nil value (global 'ui')`.
9. **Harness note:** on the T-Deck, presses set through the `kbd` source were dropped intermittently. The table's default source was reliable.

Both boards were left at their boot screens (P4: `['launcher','desk']`; T-Deck: `['launcher']`), with the T-Deck at volume 0.
