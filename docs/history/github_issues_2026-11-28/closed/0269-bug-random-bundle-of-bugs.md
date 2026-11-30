# #269 — [Bug] Random bundle of bugs

- **State:** CLOSED
- **Labels:** bug
- **Author:** jovan-vuceljic
- **Created:** 2026-11-20
- **Updated:** 2026-11-27
- **Closed:** 2026-11-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/269

## Description

### Where did it happen?

In the browser, a console page served by a board (you typed the board's address)

### What happened?

- Changing custom theme settings crashes the device and clears all customizations
- Can't save custom theme on big theme, says "Can't save here"
- Big theme, Appearance, when Tint is pressed the first time, window changes position
- Appearance: Window style options are bugged
- Show fps doesn't work on small screen
- Selection color in code is the same as the code, which makes it invisible (small)
- Editing icons for custom theme, many bugs:
    - once the user adds an edit, the whole icon changes
    - buttons don't respond: get carts, undo, pixel art

### Which board?

ESP32-C3 Zero (c3_zero)

### Theme and screen size

Big theme and small theme, custom theme

---

## Status (checked 2026-11-26 against dev at 656f37fd5)

"Big" and "small" are the browser console's two layouts: the desk (big screen, with windows) and the handheld (320x240, one screen at a time), which the desk's "small screen?" link switches to. Every item was reproduced on the host, which runs the same Python the browser console runs. No board was used.

| | Item | Status |
|---|---|---|
| 1a | Customizations cleared | ✅ fixed on dev, a4c3c585c |
| 1b | The device crashes | ❓ needs a board: probably a memory refusal that looks like a crash; what to check is below |
| 2 | "Can't save here" | ✅ fixed in #339 (488928c27) |
| 3 | Tint moves the window | ✅ fixed on dev, 64828d445 |
| 4 | Window style | ✅ fixed in #339 (80d61ff7b, 5c7abfdc4) |
| 5 | Show FPS on the small screen | ✅ the setting was lost on a page load, fixed on dev by a4c3c585c; the counter shows only during a game, by design |
| 6 | Selected code invisible | ✅ fixed on dev, cb03fc099 |
| 7a | The first edit changes the whole icon | ✅ fixed on dev, 82ed48127 |
| 7b | Icon editor buttons don't respond | ❓ doesn't reproduce on today's page, which was rewritten after this report; three related gaps found (below) |

### 1a. Customizations cleared: fixed on dev (a4c3c585c)
- **Cause:** a Zero kept no Settings for the page it served, so the page kept them in the browser tab. That includes the `theme` setting, which chooses the custom theme. A reload, or a reconnect after the board dropped the link, came back on the default theme. The custom theme was still on the shelf, but the setting that chooses it was gone.
- **Fix:** the Zero now answers `/console.json` and merges the page's Settings into its own `system/settings` (`moy_webhost.StoreSystem`).
- **Test:** `test_system_sync.py::test_a_zero_keeps_the_pages_settings_in_its_store`.

### 1b. The device crashes: needs a board
**What a change sends.** Each Appearance change writes the `custom.moy` theme cart (at most every 2.5 s), and the page sends the changed files to the board as `/sync` batches. Measured on the host:

| Change | Batch sent to the board |
|---|---|
| First Tint (a new custom made from Moy) | 16,002 B: theme.json, the JetBrains Mono font, manifest |
| Window style, or Font PetMe128 | about 6 KB |
| Font Tiny5 | 11,547 B |
| An edited icons sheet | 32,893 B, then 8,627 B |

The board reads a batch whole (up to 64 KB, `moy_webhost.c`) and decodes each binary file into two more buffers (up to about 28.7 KB, `moy_sync_apply.c`). So a sheet batch needs about 70 KB of the C3's single internal heap at once.

A reboot is unlikely, because every allocation on that path is checked. But when the board runs short, four things can go wrong, and from the page each looks like a crash:
1. **A batch the board has no room for is answered 503.** The page reads a 503 on `/sync` as "the console took its screen back" (`worker.js`). On a Zero, which has no screen, that looks like the board dying.
2. **A file the board cannot decode is refused, but the batch is still acknowledged.** The page doesn't send the file again until it changes, so a sheet sent in two parts can land torn.
3. **The serve loop can end.** A MemoryError while answering one request can escape `WebHost.poll`, and the Zero's serve loop (`zero_host.serve`) has no guard. The board then sits at the MicroPython prompt, neither serving nor rebooting.
4. **A rename crosses as a delete first and the new folder's manifest last.** A board that fails between those batches keeps no `custom.moy`, only a half folder under the new name. That looks like "all customizations cleared", and it leads to item 2.

**What to check on a C3 Zero serving the page:**
- **Serial log:** run `tools/board.py c3_zero tail 600 --grep "SYNC\|ERR\|ZERO\|Guru\|stack\|abort\|alloc"` and note every `SYNC n applied, m refused` line.
- **Steps:** Tint (a new custom), Window style, Font Tiny5, then Edit theme…, paint an icon and save (the 33 KB batch).
- **Heap:** read the internal heap's free total and largest block at idle and right after each batch (`esp32.idf_heap_info(0x800)`). Compare the largest block with the batch size plus 28.7 KB.
- **After a reboot:** `moy_crash.last()` tells a real panic from point 3's fall to the prompt.
- **On the page:** check whether it says "the console took its screen back" while the board still answers `GET /sync`.

### 2. "Can't save here": fixed in #339 (488928c27)
- **Cause:** "Can't save here" is what Keep as a theme says when the store refuses the folder move. The name check looked only at the list of carts, while the move looks at the disk. So a folder of that name with no manifest passed the check, then failed the move, and every try of that name said "Can't save here".
- **How such a folder appears:** a rename that broke partway (1b, point 4) leaves exactly that, and nothing in the name check depends on the layout.
- **Fix:** the name check also asks the store whether a folder of that name exists, and says "A folder has that name". It leaves the folder alone, since it could be a cart with a broken manifest.
- **Test:** `test_appearance_app.py::test_name_refuses_a_folder_the_roster_lists_no_cart_in`.

### 3. Tint moves the window: fixed on dev (64828d445)
- **Cause:** the first change creates `custom` and switches to it, fonts and all. That relayout rebuilt every window at its default place.
- **Fix:** a relayout keeps each window's position.
- **Test:** `test_appearance_app.py::test_the_first_change_moves_no_window`.

### 4. Window style: fixed in #339 (80d61ff7b)
**Cause.** The seed themes (Moy, Blocks, Contrast) name no window style, so their windows draw the theme's own frame: rounded corners, Moy Day's accent edge, Blocks' purple title bar. Appearance treated "none named" as "Classic". So:
- the row read "Classic" while the windows drew something else;
- picking Classic drew a square frame with a pink stripe that the theme never had;
- after any pick, "Default" left the list, and choosing Default did nothing, so the theme's own frame came back only by choosing the theme's card again.

**Fix.** The row reads "Default" for such a theme, keeps Default in the list, and Default brings the theme's own frame back.

**Tests:**
- `test_window_style_names_the_themes_own_frame_and_comes_back_to_it`, which also checks pixel for pixel that the frame comes back;
- `test_window_style_offers_no_default_where_the_theme_names_a_style`.

**Notes:**
- The row shows only on the desk, by design: the handheld has no windows.
- 17 golden images changed because the row's word moved from "Classic" to "Default".
- The Font and Code font rows have the same "Default leaves the list" behaviour. They are not changed here (follow-up below).

### 5. Show FPS on the small screen: the setting didn't survive the switch (fixed on dev by a4c3c585c)
- **The counter is game-only:** SHOW FPS is the counter drawn on a game's canvas while a game is on top. It never shows on the home screen or in apps, in either layout. On the host's 320x240 it draws on every frame of a game (Bench, Sakura Lua, Star Catcher and Brick Siege Lua each drew it 30 times in 30 frames).
- **Likely cause:** the desk's "small screen?" link loads the page again, and before a4c3c585c a Zero kept no Settings. So SHOW FPS turned on in the big layout came back off in the small one. `show_fps` is one of the settings a4c3c585c now keeps, and its test checks it.

### 6. Selected code invisible: fixed on dev (cb03fc099)
- **Cause:** selected text kept its own ink over the highlight, so wherever the two were equally light the text vanished: Moy Night's light inks on its light accent, Moy Day's and Blocks' dark inks on theirs, Contrast Night's on its yellow.
- **Fix:** the selection is now a light wash under the text.
- **Test:** `test_code_editor_gaps.py::test_selected_code_reads_in_every_seed_theme` holds selected code at 3:1 contrast or better in every seed theme and mode.

### 7a. The first edit changes the whole icon: fixed on dev (82ed48127)
- **Cause:** painting a smooth icon swapped its slot for the pixel set's own tile, which is a different drawing of the same icon.
- **Fix:** the slot now becomes the picture shown at that zoom, so the first dot changes only that dot.
- **Test:** `test_theme_sprites.py::test_the_first_dot_on_a_smooth_icon_changes_that_dot_alone`.

### 7b. Icon editor buttons don't respond: doesn't reproduce on today's page
- **Which controls these are:** "Get Carts" and "Undo" are two tiles on the theme editor's Sprites sheet: the icons of the Get Carts app and of the Undo button. "pixel art" is the sheet's legend, explaining the dot that marks a slot drawn in pixels. It is a label, not a button, though it reads as if it could be tapped.
- **Today:** the Sprites page was rewritten on 2026-11-23 (3512817a5), after this report. On it, a tap on any tile shown opens that slot, in both layouts, and the arrow keys reach Get Carts and Undo in both.

**Found while checking, not fixed.** Each of these can make a button seem not to respond:
1. **An edited icon shows on some buttons and not others.** The buttons the shell draws in Python use the theme's edited tiles. The ones the C toolkit draws (`icon_d` in `native/moy_ui/moy_ui_parts.c`) use only the icon set. So after painting Undo, the Editor's bar shows the edit, but the desk Paint toolbar's Undo still shows the stock icon. `runtime/toolkit/iconsets.py` promises the theme's tiles replace the set's, so this breaks its own contract. Fixing it means a table of the theme's tiles in `native/moy_ui` on every tier, and where those bytes live on a board with no PSRAM is an owner decision.
2. **The desk's Sprites sheet has no pager.** The handheld's sheet has page arrows. On the desk, with a mouse or finger alone, the slots below the rows shown can't be reached.
3. **The first tap on the desk sheet's last row is lost.** Before the first input the sheet is six rows tall. The first input brings in the hint band and the sheet shrinks to five rows, so a first tap on the sixth row lands on a row that no longer exists.

## Comments (3)

### nikola-j — 2026-11-26

**Landed on dev, 97759a7e6 (2026-11-26):** #339's items 2 ("Can't save here") and 4 (Window style), plus a review fix on top: Font and Code font had the same "can't get back to the theme's own" bug as Window style (d3584cde2).

Still open here:
- **1b, the device crash:** the C3's memory was reworked on 2026-11-26 (PR #337: a fixed 64 KB heap, lasting allocations made at start, a full store refused whole). The C3 board pass is green on it and its soak holds steady. Please retry what crashed it, on a C3 flashed from today's dev.
- **7b's three gaps:** the desk Sprites sheet's missing pager (2) and the lost first tap on its last row (3) are being fixed now with the #270 work. Gap 1 (an edited icon showing only on Python-drawn buttons) needs an owner decision on where a theme's tiles live on a board with no PSRAM.

### nikola-j — 2026-11-26

**7b, owner decision 2026-11-26:** the in-console icon editing (the theme editor's Sprites sheet) is being removed rather than fixed. The newer icon sets are smooth, not palette pixel art, so editing one is lossy, and edits only showed on Python-drawn buttons. A theme that wants its own icons ships them as an icon set in its package, drawn everywhere. So 7b's three gaps go with the sheet. The Editor's sprite painting for carts stays.

### nikola-j — 2026-11-27

Every item is fixed on dev except 1b, the C3 device crash, which hasn't been retried since the memory rework. 1b and the unguarded zero_host.pump are in #353, the one checklist of small fixes (owner, 2026-11-27).
