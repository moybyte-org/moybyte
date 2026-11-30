# #242 — Input conventions

- **State:** OPEN
- **Labels:** maturity:idea, area:input, area:editor, area:wm, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-10-22
- **Updated:** 2026-11-15
- **URL:** https://github.com/moybyte-org/moybyte/issues/242

## Description

Every shell surface checked against every input device (touch, mouse, keyboard, the T-Deck's keys and trackball, a gamepad), and judged against common desktop, phone and console conventions. Only gaps and inconsistencies are listed here. The source is dev at 76e5dda8: the code, the host harness (`ConsoleDriver` probes through `tests/ws_helpers.py`) and Chrome against the web build (`browsershot.mjs`). Rows marked **in progress (keys-modifiers)** are being done in that worktree (commit 84bdaae7, not on dev yet). They are listed so nobody does them twice. `file:line` is dev's unless it says otherwise.

The Editor's own input table (`docs/media/look_2026-10/EDITOR_LAYOUT.md` § Input: Ctrl+1…5, F6 pane focus, wheel zoom on the map and scene, the sheet's hold-and-slide, the trackball's pan and zoom) is the Editor build's spec. It is not repeated here unless today's tabs contradict it.

Cost: S is about a day or less, M is a few days or spans several hosts, L needs a new driver or a new model.

### Every surface: the input paths

- [ ] All (simulator and browser) · Esc: expected to close the topmost transient (a popover, the home's search, a field, a dialog), else step back, and in play to pause / today Esc never reaches a surface as the key 27 from the simulator or the page. `ConsoleDriver.takes_escape`/`escape` is a hand list: the pause menu, the delete confirm, the system menu, Settings, a fullscreen registered app, a desk window's back chevron, the Editor. Anything else falls through (the next four rows). Only a BLE keyboard types 27 to the surface / where runtime/host_api.py:316, runtime/host_api.py:325 / cost M
- [ ] Simulator · Esc where `takes_escape` is false: expected the surface's own Esc / today the simulator **quits**. Probed on: the home and the home's open search, the bare desk, a desk window with no page open, the Editor's sprite tab with its More popover open (and the map, scene and sound tabs), and a game without `textmode` (where the browser would pause) / where tools/simulate_desktop.py:279 / cost S
- [ ] Browser · Esc in play: expected the pause menu, as `docs/look_2026-10.md` step 25a and `docs/shell_ux_v1.md` §9a say / today it pauses only when the cart's manifest declares an `input` hint. The page reads "in play" from `INPUT`, which is that hint. Checked in Chrome: Brick Siege (hint `buttons`) pauses, Star Catcher (no hint) ignores Esc. Most seed games have no hint / where firmware/web_runner/page_core.html:415, runtime/web_input.py `effective_input_kinds` / cost S
- [ ] Browser · Esc in a text-mode cart (Notes: close a note, cancel the New-note dialog, close the row menu; any `textmode(True)` cart): expected the cart's `keyp()` to read 0x1B, as it does in the simulator / today the page sends `esc`, `escape()` has no branch for a running cart, and nothing happens (probed) / where page_core.html:415, runtime/host_api.py:325 / cost S
- [ ] Browser · Esc with a popover open in the Editor (the sprite tab's More or Sprites): expected to close the popover / today it leaves the Editor (`escape()` → `_leave_menu`) and the popover stays set (probed) / where runtime/host_api.py:346 / cost S
- [ ] All · right-click: expected the context menu of whatever is under the pointer (a card, a row, a file, a title strip, a taskbar chip, the desk), the same menu that a long press, M or a pad's X opens / today no surface reads a secondary button. The pointer is `(x, y, click, down)`, and keys-modifiers names `PB_SECONDARY` but nothing sets or reads it / where runtime/console.py:3645 / cost M
- [ ] Browser · right mouse button: expected not to be a primary press / today the page sends a right-click as a left `down`: every button except the middle one is the finger. So a right-click launches a card, paints a pixel or presses a button. The simulator drops it, and a BLE mouse never reports it / where firmware/web_runner/page_core.html:345 / cost S
- [ ] BLE mouse · wheel, middle and right buttons: expected the same as the simulator's and the page's mouse (keys-modifiers gives those the wheel and middle button) / today `ble_apply_mouse` reads only the motion and the left button. The report's wheel byte and its other buttons are dropped / where native/moy_input/modmoy_input.c:1283, native/moy_input/moy_hid.c:837 / cost S
- [ ] All keyboards · Home, End, Page Up, Page Down: expected caret and line jumps in the Code tab, a note and a field; first, last and page steps in a list; slides in Storybook's show (a presenter's clicker sends PgUp/PgDn) / today no path delivers them. `moy_input.h` has no codes for them, and neither do the page's key table, the simulator's `named` table or `moy_hid.c`'s `plain_of`/`direct_button` (HID 0x4A/0x4B/0x4D/0x4E) / where native/moy_input/moy_hid.c:98, native/moy_input/moy_hid.c:188 / cost M
- [ ] Every editor and app · Ctrl+Shift+Z: expected redo, beside Ctrl+Y / today it **undoes**. `moy_input_typed` turns Ctrl+Shift+Z into 0x1A, the same byte as Ctrl+Z, and every `undo_redo` reads only the byte / where runtime/editors_base.py:56 / cost S
- [ ] Touch (boards and browser) · two fingers: expected two-finger pan and scroll, and pinch zoom on Paint, the sprite tab, the map, the scene, the sheet and the text views / today the pointer is one point. The touch drivers read only the first contact (the GT911's status has the count) / where native/moy_input/moy_touchdev.c:239 / cost L
- [ ] Browser touch · a second finger: expected to be ignored until there is a gesture for it / today the second finger is a second `down` at its own place, and both fingers' moves interleave into one zig-zag drag. The page checks neither `isPrimary` nor the pointer id / where firmware/web_runner/page_core.html:345 / cost S
- [ ] Gamepad (boards, simulator, browser) · a physical pad: expected d-pad navigation, A and B, Start as the console key, X and Y for the card and more menus, L and R for tabs, as the hints draw them / today no driver reads a pad. `moy_hid.c` takes keyboard and boot-mouse reports only, the simulator opens no joystick, and the page never polls `navigator.getGamepads()`. Only the page's on-screen d-pad, A and B reach the console / where native/moy_input/moy_hid.c:722 / cost L
- [ ] Gamepad · L and R shoulders: expected to step the home's tabs (and the Editor's), as the pad's hints say ("L R") / today the button table has no shoulders, so nothing can press them. The home steps tabs on Q/E and the arrows only / where runtime/moy_input.py:56, native/moy_ui/moy_ui_parts.c:1734 / cost S

### In progress (keys-modifiers)

- [x] All keyboards · Ctrl, Shift, Alt and Super with a key: expected chords on every path / today landed in 84bdaae7: key events carry modifiers on the simulator, the page and BLE / where native/moy_input/moy_input.h / cost M
- [x] All · Super: expected a tap to open the system menu while Super leads chords / today landed in 84bdaae7: it acts on release when no other key was pressed / where native/moy_input/moy_hid.c / cost S
- [x] UI engine pages · Shift+Tab: expected focus to step back / today landed in 84bdaae7. `docs/ui_api_2026-10.md` §2 still says "there is no Shift-Tab" / where native/moy_ui/moy_ui_api.c:520 / cost S
- [x] UI engine pages, the home's carousel and grid · wheel: expected to scroll the region under the pointer / today landed in 84bdaae7 / where native/moy_ui/moy_ui_api.c / cost S
- [x] UI engine pages · middle-button drag; Code tab and editor handles · middle-button autoscroll: today landed in 84bdaae7 / where runtime/editors_code.py / cost S
- [x] Code tab, editor handles · mouse selection (press, drag, Shift+click, double-click for a word, triple-click for a line): today landed in 84bdaae7 / where runtime/editors_code.py / cost S
- [x] Simulator and browser · letters outside the Code tab, Tab, Delete, F1–F12, Ctrl+letter: expected to reach the surface / today landed in 84bdaae7. On dev the simulator types no letter outside Code and the page sends no Tab, Delete or F-key / where tools/simulate_desktop.py:277 / cost S
- [x] Sprite tab · Ctrl+Z/Y/C/V, Del, the letters on every path; F11 full screen from every path: today landed in 84bdaae7 / where runtime/paint_layer.py:521 / cost S

### Home

- [ ] Home · Tab: expected focus to move between the tabs, the shelf and the details buttons / today Tab does nothing, and only the arrows move between them / where runtime/launcher_layer.py:3567 / cost S
- [ ] Home · right-click a card: expected the card's list, which a long press and a pad's X already open / today nothing, because `_long_press` reads only a held press / where runtime/launcher_layer.py:3763 / cost S

### Desk (windows, taskbar, full screen)

- [ ] Desk · keys with no window focused: expected arrows or Tab to move over the desk icons and Enter to open one / today `_BackdropLayer.handle_input` swallows every key (probed: right, down, Enter, A and Tab change nothing) / where runtime/wm_desk.py:420 / cost S
- [ ] Desk · press on a desk icon: expected it to open on release, like the home's cards (`DragTap`), or to select on click and open on double-click or Enter / today it opens on the press edge, so a drag that starts on an icon opens it / where runtime/wm_desk.py:423 / cost S
- [ ] Desk · keys between windows: expected keys to cycle windows (Super+Tab or Alt+\`; the browser keeps Alt+Tab), close the focused window, and full-screen, restore or minimise it (Super+arrows) / today focus moves only by a click or a taskbar chip, and F11 is the only window key / where runtime/wm_windowed.py:2753 / cost M
- [ ] Desk · double-click a title strip: expected full screen and back (EDITOR_LAYOUT.md grows a pane with a double click too) / today nothing happens; only the strip's button and F11 do it / where runtime/wm_windowed.py:2932 / cost S
- [ ] Desk · resize: expected from any edge or corner / today only from the bottom-right grip (a 48 px hit square) / where runtime/wm_chrome.py:535, runtime/wm_windowed.py:2928 / cost M
- [ ] Desk · hover and the wheel over an unfocused window: expected hover feedback, and the wheel to scroll the window under the pointer (Windows 10+, macOS, GNOME) / today only a click reaches it. Hovers and drags stop at the focused window, and so will keys-modifiers' wheel, which rides the pointer frame / where runtime/wm_windowed.py:2936 / cost S
- [ ] Desk · right-click or long-press on the desk, a title strip or a taskbar chip: expected their menus (the desk's Appearance; a window's minimise, full screen and close; a chip's close) / today there are none, and by design nothing closes from the taskbar / where runtime/wm_chrome.py:730 / cost M

### Files, Notes, My Art

- [ ] Files · right-click or long-press a row: expected the row's verbs as a menu (Open, Rename, Duplicate, Delete) / today the verbs are only the foot's buttons, and no row menu exists / where runtime/files_app.py:393 / cost M
- [ ] Files · F2 and Ctrl+D: expected rename and duplicate by key, as My Art does (R, Ctrl+D) and Notes does (Ctrl+D) / today only Del (and Backspace) has a key / where runtime/files_app.py:643 / cost S
- [ ] Notes · right-click or long-press a row, and the pad's X: expected the row menu (Rename, Duplicate, Move to Trash) / today only M opens it. Notes also has no rename key, while My Art's is R / where system_carts/moybyte.notes.moy/main.py:201 / cost S
- [ ] My Art · right-click or long-press a card, and the pad's X: expected the card menu / today only M opens it. On a handheld under touch or a pad, Rename and Duplicate cannot be reached; the desk's foot carries Trash, wallpaper, game and Open only / where runtime/myart_app.py:47, runtime/myart_app.py:485 / cost S
- [ ] Files, Notes, My Art · Ctrl+Z after Del: expected the file to come back. Del moves it to the Trash without asking, and Finder and Explorer undo that / today there is no undo key; restoring is the Trash's verb, by pointer / where runtime/files_app.py:643, runtime/myart_app.py:47, system_carts/moybyte.notes.moy/main.py:176 / cost S
- [ ] Files vs Notes vs My Art · one click on an item: expected one rule (on a desk, click selects and double-click or Enter opens; under touch, a tap opens) / today the apps differ. Files' table opens on a second click on the current row, while My Art's grid and Notes' desk column open on the first click / where runtime/myart_app.py:427, system_carts/moybyte.notes.moy/main.py:293 / cost S

### Text: fields, the Code tab, notes

- [ ] `ui.field` (Files' Rename, Notes' New note, Settings' Wi-Fi password, the theme's name) · arrows, Home/End, Delete, Ctrl+V, a click in the text: expected a caret that moves, Delete that deletes forward, paste and selection / today the field is append-only. Typed bytes go on the end, and Backspace and Delete both take the last character / where native/moy_ui/moy_ui_api.c:1944 / cost M
- [ ] Code tab and a note (editor handle) · Delete: expected to delete the character after the caret / today it acts as Backspace (0x7F is treated as 0x08) / where runtime/editors_code.py:224 / cost S
- [ ] Code tab and a note · Ctrl+Left/Right, Ctrl+Backspace: expected word moves and word delete / today none; keys-modifiers adds Shift+arrow selection, not word moves / where runtime/editors_code.py:224 / cost S
- [ ] Code tab and a note · long-press under touch: expected to select the word and offer Cut, Copy and Paste, as on a phone / today a held finger only pans, and selecting needs the toolbar's select tool / where runtime/code_layer.py:470 / cost M

### Editor tabs (sprite, map, scene, code, sound)

- [ ] Editor tab ladder (handheld) · keys and pad: expected to step tabs the way the home does (Q/E, pad L/R; EDITOR_LAYOUT.md gives the desk Ctrl+1…5 and Ctrl+Tab) / today only a tap on the ladder switches tabs, so the T-Deck's keys cannot / where runtime/editor_app.py:936 / cost S
- [ ] Sprite tab, map, scene, Paint · right button: expected the pixel editors' secondary action, which picks the colour under the pointer in PICO-8's sprite editor and Aseprite (or erases) / today none (it depends on the right-click row above) / where runtime/paint_layer.py:547, runtime/paint_app.py:919 / cost S

### Paint, Get Carts

- [ ] Paint · wheel, and Ctrl+wheel: expected zoom about the pointer, with Shift+wheel to pan, as EDITOR_LAYOUT.md gives the map / today the wheel does nothing on the canvas. Z steps the zoom, and Space+drag or the Move tool pans / where runtime/paint_app.py:86 / cost S
- [ ] Get Carts · wheel over the licence: expected to scroll the licence text / today the licence well is its own scroll (arrows and drag), outside the engine that keys-modifiers gives the wheel / where runtime/getcarts_app.py:1110 / cost S

### Player

- [ ] Player · a cart's `mouse()`: expected TIC-80's tuple, with left, middle and right **held** and the wheel's x and y / today left is the press edge, and middle, right and scroll are always 0, even though the input table carries them after keys-modifiers. This is a public verb, so the change goes through moy-spec / where runtime/cart_api.py:383 / cost M

### T-Deck

- [ ] T-Deck · back inside a text surface (a note, the Code tab, a `textmode` cart): expected a key that steps back / today there is none. K types, Mic opens the system menu (it cancels only a shell field) and there is no Esc key, so the only way back is the bar's chevron by touch. This needs an owner call / where runtime/console.py:3592 / cost M

### Consistent today

These hold across the surfaces and need no row. The UI engine's pages (Settings, Files, Get Carts, Notes, My Art, Paint's popovers, the system and pause menus) move focus with the arrows and Tab, activate with Enter, A or a tap released inside the stop, decide a drag's direction once, and close a popover on a press outside it (and on Esc, from a BLE keyboard). B and Esc are the back key on registered apps and on desk windows that show a page, and the pause menu's Esc resumes. A long press and the pad's X open the home's card list. The Code tab has Ctrl+Z/Y/C/X/V/A/F/G. Every editor tab and Paint undo with Ctrl+Z and redo with Ctrl+Y. Del moves to the Trash in Files, Notes and My Art. N makes a new item in Notes, My Art and Paint. A desk window moves by its title strip and focuses on click, and its taskbar chip restores, focuses or minimises it. Super, F11 and the T-Deck's Mic are the console's keys on every surface. The engine's hover and tooltips work for a mouse, and a toast's Undo answers a tap and Ctrl+Z.

## Comments (6)

### nikola-j — 2026-10-23

## Owner decisions, 2026-10-23

1. **The OS works with one input alone.** Every shell surface can be fully used with only a keyboard, with only a gamepad, and, on the touch boards, with only the touchscreen. "Fully" means every action, navigation step and way out, plus text entry. For gamepad-only and touch-only, text entry is #239's on-screen keyboard. This widens the earlier rule that every board has a keyboard: a keyboard stays the primary input on every board, but no surface may depend on it.
2. **T-Deck: W A S D move in menus and lists**, beside the trackball, wherever letters do not type. Lists, grids, menus, the home, popovers and dialog rows all qualify; a text field or the Code tab does not. The trackball is imprecise for stepping rows. The T-Deck hint strips name both.

The audit above is the gap list for (1). The work runs as an executable net first: a host test that drives each surface with one input profile only and fails an action it cannot reach. Fixes follow, worst surface first.

### nikola-j — 2026-10-23

## Owner, 2026-10-23 (later)

**Timing:** the one-input-alone work in decision 1 waits until every input we want exists: a gamepad driver, the BLE mouse's other buttons and #239's on-screen keyboard. Until then this list stays the gap list, and only decision 2 (T-Deck W A S D in menus and lists) is built now.

### nikola-j — 2026-10-26

## T-Deck: W A S D move (decision 2), landed on a branch

Branch `input1` at 7bb5f79f (on dev 81fa8417), not pushed yet.

- **The rule is in one place**, the keyboard driver (`native/moy_input/moy_kbd.c`, THE MOVE KEYS). On any surface that is not a text surface and not a game, W A S D press their directions and type no letter, so no surface can give them a verb. A text surface types them. A game (`cart_keys`) gets both its buttons and its `key()`.
- **Surfaces now say truthfully where letters type.** A pause menu, delete confirm or system menu over a text surface takes the keyboard out of text mode while it is open. It gives it back on close, unless a row set its own mode (`Workstation._menu_keys`). Files is no longer a typing app: only its Rename field takes text mode.
- **Conflicts, resolved.**
  - Sprite tab W (next sprite): on the T-Deck W moves the cursor up. E is now the next sprite on every keyboard, and a desk keeps Q and W.
  - My Art and Paint W (Use as wallpaper): reached from the M menu row, which shows no key on the T-Deck.
  - Paint S (Shape) and A (Spray): from the toolbar on the T-Deck.
  - Storybook's slide editor S (add a shape): its Shape button.
  - No conflict: the home's C N Y X F, Q E and Sym G; K and L; My Art's N M R; the sprite tab's F V R M; Files' Del; Notes' N M. Sym+W/A/S/D still type 1 * 4 5.
- **Hints.** On the T-Deck `change` shows [A][D] and the trackball sign. Two new actions are added: `move` shows WASD and `scroll` shows W S. Other inputs draw exactly what they drew before. A hint or menu key spelled W, A, S or D shows nothing on the T-Deck.
- **Checked.**
  - Host tests in `tests/test_tdeck_move_keys.py` send matrix bytes through the real driver into the console.
  - On the T-Deck (board pass 88/0): the home, the system menu, Settings and the delete confirm all stepped. The Settings hint reads "[A][D][ball] Change". Text mode switched correctly for Files' rows and Rename, and for the system menu over the Code tab.
  - Pressing the physical W A S D keys was not tested, because the dev channel cannot press keys. The driver half was tested on the host through the same C.
- **Still open.** Notes runs `textmode(True)` for its whole run, so on the T-Deck its list steps with the trackball only. Switching it off in the list would make the simulator's Esc quit there, which is the open row above.

### nikola-j — 2026-11-01

Takes over #177 (hover feedback across the desktop tier). The hover state exists (runtime/ui.py); this issue tracks rolling it out across the surfaces.

### nikola-j — 2026-11-11

**Making the input rules hold everywhere (owner, 2026-11-11).** On 2026-11-11 the T-Deck typing bug (fixed on dev for v0.18.1) showed why rows here fail one at a time.
- Text mode was set by hand in Settings and Files, but never for apps run as carts.
- The trackball was a pointer in apps.
- The host tests fed keys straight into the toolkit, bypassing the T-Deck keyboard driver's text and move modes.

Four items, so a row of this issue holds on every tier and board:

- [ ] **An input conformance matrix test.**
  - Every widget kind: field, list, button, popover, dialog, text view.
  - Against every input as the board's driver delivers it: the T-Deck keyboard matrix in text and move modes, the trackball, touch, a gamepad, USB and BLE HID keyboards, Esc and Mic.
  - On every tier: Python shell page, Python cart app, Lua, WASM, ELF.
  - On the host, through the drivers' real entry points, not the toolkit's.
- [ ] **One owner per input policy:** text mode, Back, Cancel, what the trackball does. The toolkit decides from what is focused, and the shell and carts follow. Text mode moved there in the fix; Back/Cancel and the trackball follow, so no shell page sets any of them by hand.
- [ ] **Explicit widget state:** a small per-widget store keyed by id, with a lifetime (it lives while drawn, and is freed when not), for focus, a field's edit start and the caret, instead of fields scattered across the context. The stacked-field cancel bug found on 2026-11-11 is this class.
- [ ] **Measure first, then draw** for the widgets that need their size before drawing (popovers, anchored menus), so none draws a frame at a guessed size. The popover row's oscillation (batch 14) is this class.

### nikola-j — 2026-11-15

The four input-reliability items of the 2026-11-11 comment landed in the refactor sprint (#258):
- **the conformance matrix**: phase 4, `tests/test_input_matrix.py`. Its USB-keyboard column is not built: no USB HID route reaches the input table yet (#83, after the sprint);
- **one owner per input policy**: phase 5, guarded by `tests/test_input_policy.py`, which since 15329f203 also runs every pending edit through four exits;
- **explicit widget state** and **no frame at a guessed size**: phase 9.
The convention rows in the body are features and stay open here, checked against the matrix.
