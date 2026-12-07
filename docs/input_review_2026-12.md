# Input review (2026-12): every way a person acts on the console

A proposal, written for the owner's question of 2026-12-06 ("so many menus,
options, shortcuts — check them all and see if we can have a more coherent
experience across input methods and across what people expect"). It builds
on #60 (input conventions, whose settled rows it does not repeat) and the
input decisions in `docs/theme_and_shell_2026-11.md` §1.6. The source is
`gitlab/next` at 7c06a80a, and at 1ec44eda3 for P2 (Calc took Backspace in
between, bfa34eb0f). Code is the evidence; where a row says *probed*,
the host harness (`ConsoleDriver`, `tests/ws_helpers.py`) drove it. The
owner answered two outside reviews of it on 2026-12-07; §5 carries the
answers, §6 what is still open, §7 what waits for later.

**Who holds which input** (owner, 2026-12-07). Kids and parents use the
touch tablets, the CoreS3 with its gamepad, and the browser. The T-Deck is
an enthusiast's device, not one for normal users, and its rows are judged
by an enthusiast's standards: a chord there is fine where it is listed.

The scheme has two layers (owner, 2026-12-06: "shortcuts aren't for kids,
they are for enthusiasts"):

- **The visible layer**, for everyone. Everything can be done with what the
  screen shows (a tap, the bar, the foot's verbs, the row menu, the hint
  strip's keys), plus three buttons every input has: **back**, **the console
  key** and **confirm**. Here coherence and discoverability come first: on
  the kids' devices a chord always has a twin drawn on screen (§5.1).
- **The shortcut layer**, for enthusiasts. Chords and accelerators (Ctrl+…,
  Super+…, Select+…, the console key with L or R, F-keys). They follow what
  enthusiasts already know: desktop conventions on a keyboard, console
  conventions on a pad. Each means the same thing in every app, is listed
  where people can find it, and never collides with the visible layer or
  with typing. There may be many of them.

## 1. The inputs

| input | what it has | where |
|---|---|---|
| touch | a finger (several contacts, `runtime/shell/two_fingers.py`), long press, the bar, the touch pad beside a game (`runtime/shell/touch_pad.py`) | the P4s, the Guitions, the CoreS3, the T-Deck's glass, phones on the browser page |
| mouse | left, right and middle buttons, wheel, hover | USB and BLE, the simulator, the browser |
| desk keyboard | letters, Esc, Backspace, Del, Tab, arrows, Home/End/PgUp/PgDn, F1–F12, Ctrl, Shift, Alt, Super | USB and BLE, the simulator, the browser (whose console key is a lone Alt tap, since the OS keeps Super) |
| T-Deck keyboard | letters, Enter, Backspace, Space, Sym and Shift, Alt, **Mic** (the console key), the trackball and its press; no Esc, Ctrl, Del, Tab or arrows. Outside text W A S D are the directions, L and Space are A, K is B (`native/moy_input/moy_kbd.c:50`) | the T-Deck |
| full gamepad | d-pad, A, B, X, Y, L, R, Start, Select, Home | USB and BLE pads, the simulator and the page |
| Gamepad3 | d-pad, A, B, **Start and Select**; no X, Y, L or R. Select is a shift: Select+A is X, Select+B is Y, Select+Left/Right are the tab keys (`native/moy_input/moy_pad3.c:42`, `firmware/m5stack_cores3_se/README.md` § Input) | the CoreS3 |
| on-screen keyboard | a grid of keys under touch or a pad: A types, B deletes, X turns the page, Y is Space, Start is Enter, Select hides (`runtime/shell/console_osk.py:534`) | wherever a field types and touch or a pad is the input in use |

The brief this review answered said the Gamepad3 has no Start: it has Start
and Select, and lacks X, Y and the shoulders.

## 2. The inventory

What each input does today, intent by intent. "Menu" means the row menu
(the card's or row's verbs), "system menu" the console key's. A dash: no way
on that input.

| intent | touch | mouse | desk keyboard | T-Deck | full pad | Gamepad3 | on-screen keyboard |
|---|---|---|---|---|---|---|---|
| confirm, open | tap (released inside) | click; in a pick list (`ui.rows(pick=True)`) a click selects and a double click opens | Enter | Enter, trackball press, L, Space | A | A | A on a key; Start is Enter |
| back | the bar's chevron (handheld); a desk window closes by its X | the same | Esc; Backspace outside text, where the page does not claim it (Calc does) | Backspace outside text; K; Mic+Backspace inside text | B | B | B deletes; Select hides, then B |
| cancel a field's edit | tap outside it | the same | Esc | Mic tap; Mic+Backspace | B | B | Select, then B |
| system menu | the Moy button | the Moy button | Super tap (browser: lone Alt, Meta, ☰) | Mic tap (outside a field) | Start tap | Start tap | Start types Enter |
| pause a game | the touch pad's pause | — | Super; Esc where the game plays fullscreen (`InputPolicy.takes_stop`), else the game's own key | Mic | Start | Start | — |
| task manager | system menu → Tasks | the same | Super held 500 ms | Mic held | Start held | Start held | — |
| row or card menu | long press | right click | none in general: My Art's M; Files' F2 and Del; the music editor's M and Shift+F10 | My Art's M; elsewhere none (Mic → system menu's Menu row) | X | Select+A | — |
| the page's More | its button | the same | M (Paint, the sprite tab, Lua and wasm apps) | M | Y | Select+B | — |
| switch screen | swipe along the top bar; tap the indicator | click the indicator | Super+Left/Right | Mic+Q/E | Start+L/R | Start, Select+Left/Right | — |
| switch window (desk) | taskbar chip | the same | Alt+Tab | (no desk) | the taskbar (up onto the bar) | (no desk) | — |
| go home | system menu → Home (handheld) | the same | system menu → Home | system menu → Home | Home button; system menu → Home | system menu → Home | — |
| switch tab | tap the tab | click | Q/E, Ctrl+Tab, Ctrl+PgUp/PgDn; the desk Editor's Ctrl+1–5 and the browser's Ctrl+[ ] | Q/E | L/R (they type Q/E; in a field Ctrl+PgUp/PgDn) | Select+Left/Right | L/R |
| undo, redo | the Editor bar's ↶ ↷; a toast's Undo | the same | Ctrl+Z, Ctrl+Y, Ctrl+Shift+Z; Ctrl+Z after Del restores the file | the bar, by touch or up onto it | the bar, up onto it | the bar | — |
| delete, trash | the foot's Delete; the menu | the same | Del (Files, Notes, My Art); X (home); T (Notes, besides Del); Del clears (sprite tab) | the menu or foot; X (home) | X → Delete | Select+A → Delete | — |
| rename | the menu | the same | F2 (Files); M (Notes); the menu elsewhere | the menu | X → Rename | Select+A → Rename | — |
| duplicate | the menu | the same | Ctrl+D (Files, Notes, Paint; a line in Code); Y (home) | Y (home); the menu | X → Duplicate | Select+A | — |
| new | the New card or row; the foot | the same | N (home, Notes, My Art, Paint, the music editor) | N | the New card or row | the same | — |
| find | the home's search; system menu → Search | the same | / (home), Ctrl+F (Code) | Sym+G (home) | system menu → Search | the same | — |
| play a game | tap the card | click | Enter; P plays in a window (desk home); the Editor's Ctrl+Enter, Ctrl+. stops | Enter, L | A; the Editor's Select+Start | A | — |
| help | the desk Editor's "?"; system menu → Handbook (Editor) | the same | F1 (Editor) | system menu → Handbook | the same | the same | — |
| scroll | one-finger drag; two-finger drag | wheel; middle drag | arrows, PgUp/PgDn, Home/End | trackball, W/S | d-pad | d-pad | — |
| zoom | pinch (Paint, sprite, map, scene) | wheel, Ctrl+wheel | Z (Paint) | Z (Paint); trackball press (map, scene) | the view's zoom control | the same | — |
| type | the on-screen keyboard | — | type | type | the on-screen keyboard | the same | itself |
| hide the keyboard | its Hide key | — | a physical key used hides it | (none shown) | Select | Select alone | Select |
| select text | long press takes the word | drag, Shift+click, double and triple click | Shift+arrows, Ctrl+A | trackball moves the caret; the select tool | — | — | — |
| copy, paste | long press → Cut, Copy, Paste | right click → the same | Ctrl+C/X/V (Code, Notes, the sprite tab; a field takes Ctrl+V only) | — | — | — | — |
| full screen a window | the strip's button; double tap the strip | double click the strip | F11; Super+Up/Down | (no desk) | — | (no desk) | — |
| close a window | the strip's X | the same | Super+W | (no desk) | — | (no desk) | — |

## 3. What already holds

Most of the console is coherent, and the problems below sit on top of these:

- **The minimum controller** (d-pad, A, B, Start) reaches every surface
  (`tests/test_pad_minimum.py`), and the system menu offers as rows what only
  X, Y or the shoulders reach (`Layer.pad_roles`).
- **A right click, a long press and a pad's X open the same menu**
  (`InputPolicy.context`), on every surface that has one.
- **Every hidden chord has a visible twin**: the held console key and the
  system menu's Tasks; the console key with L or R and the bar's indicator;
  Super+Up/Down/W and the strip's buttons; Select and the d-pad, Select+A and
  Select+Start in the desk Editor and its pane taps, grow button and Play;
  Ctrl+Alt+arrows and a divider's drag.
- **The console key is one button per input** (Super, Mic, Start, the Moy
  button, the touch pad's pause) and no cart reads it.
- **Ctrl+Z, Ctrl+Y, Ctrl+C/X/V, Ctrl+A, F2, F11, Del, Alt+Tab, Enter and
  double click** mean what a desktop means, where they are bound. Ctrl+D
  (duplicate) is Moybyte's own: no desktop shares it (it is a shell's EOF
  and VS Code's next match).

## 4. Problems

Each problem names the layer it hurts and its kind: **(a)** one intent done
differently on surfaces of one input, **(b)** one key meaning different
things, **(c)** an intent with no way on some input, **(d)** a hidden chord,
**(e)** a menu where a key would do or the reverse, **(f)** a mismatch with
what people expect. The ten that remove the most confusion come first.

### P1. B and Esc do nothing on an app cart's first page (visible; a, b)

On Notes' list and My Art's grid, which run in the Player, B and Esc do
nothing, while Backspace and the bar's chevron leave the app (*probed*:
Notes and My Art stay on B and on Esc, and go home on Backspace; Files,
Calc, Music and Paint leave on all three). The Player's layer inherits
`B_BACK = False` and sets `ESC_LEAVES = False` (`runtime/shell/layers.py:95`,
`runtime/shell/layers.py:292`), and `InputPolicy.takes_b` and `takes_stop`
(`runtime/shell/input_policy.py:301`) take B and Esc as back only where a
page is open. The rule is right for a game, whose B is its own and whose Esc
pauses it only where it plays fullscreen, and wrong for an app. `docs/shell_ux_v1.md` §9 says the chevron, Esc and B
do the same thing and leave an app's first page; for app carts that is
false today.

### P2. Backspace is back on desk keyboards, which have Esc (visible; b, f)

`InputRouter._backspace` takes Backspace as back wherever no text is typed,
on every keyboard (`runtime/shell/console_input.py:883`; owner, 2026-12-06),
unless the page claims it with an action's `chars="\b"` (`Layer.takes_char`).
Calc claims it, so its Backspace deletes a digit (bfa34eb0f,
`runtime/apps/calc_app.py:131`); every other page that edits without a
field has to know to claim it too, and one that does not (the sprite tab's
clear, whose hint says it has no key on the T-Deck:
`native/moy_ui/moy_ui_parts.c:3154`) sends a person home on the key they
press to correct something. That is the failure that made browsers drop
Backspace-as-back in 2016, and a desk keyboard does not need the risk: it
has Esc.

### P3. M means five things, and no keyboard key opens a row's menu (visible on the T-Deck, shortcut on a desk; b, c)

| where | M |
|---|---|
| Notes | Rename (`system_carts/moybyte.notes.moy/main.py:306`) |
| My Art | the card's menu (`runtime/apps/myart_app.py:190`) |
| Paint, the sprite tab | More (`runtime/apps/paint_app.py:361`, `runtime/editors/paint_layer.py:83`) |
| Music | List or Player (`runtime/apps/music_app.py:1131`) |
| the music editor | its menu, as Shift+F10 is (`runtime/editors/music_editor_ui.py:1791`) |
| a Lua or wasm app | its More role (`native/moy_uitree/moy_uitree_walk.c:420`) |
| Files, the home | nothing |

The engine maps a row's menu to a pad's X alone
(`native/moy_uitree/moy_uitree_walk.c:417`), so on a keyboard the menu of a
row needs a mouse. On the T-Deck, which has no Del or F2, Files' and Notes'
Rename, Duplicate and Trash are reachable only by touch, the foot, or Mic →
the system menu's Menu row. `docs/shell_ux_v1.md` §9 says the T-Deck trashes
"by the row menu (M)": true in My Art only.

### P4. The home's keys contradict the rest of the console (visible; a, b)

On a keyboard the home deletes with X and duplicates with Y
(`runtime/home/home_hints.py:33`, `runtime/home/home_grid.py:1357`); Del
does nothing there (*probed*), against the owner's "Del trashes", and
Files, Notes, Paint and Code duplicate with Ctrl+D. On a pad, on the same
cards, X is the card's menu (`runtime/home/launcher_layer.py:1121`) and Y
names nothing. A child who learned "X is Delete" on the keyboard and then
picks up a pad gets a menu; one who learned Del in Files finds it dead on
the home. (The letters were chosen to stay off the T-Deck's buttons, W A S D,
L and K: `runtime/home/home_grid.py:1353`.)

### P5. A pad's shoulders are letters, and apps catch them as letters (shortcut; b)

L and R type Q and E (`native/moy_input/moy_hid.c:1783`,
`native/moy_input/moy_pad3.c:63`), and the tab step reads the letters
(`runtime/shell/console_input.py:935`). Where an app binds those letters the
shoulders do the app's thing: on Paint's canvas R picks the Eraser (E,
`runtime/apps/paint_app.py:64`, read at `runtime/apps/paint_app.py:1174`
with no look at the input); in Music L and R are Previous and Next
(`runtime/apps/music_app.py:1133`); the sprite tab keeps Q and E for the
sprite on a keyboard (`OWN_QE`, `runtime/editors/paint_layer.py:216`) and
has to special-case the pad in `InputPolicy.tab_step`
(`runtime/shell/input_policy.py:423`). The fix for text fields already exists:
there the shoulders press Ctrl+PgUp and Ctrl+PgDn, which type nothing.

### P6. Mic means two things on the T-Deck (visible; b)

A Mic tap is the system menu, but inside a field's edit it is the field's
Cancel (`runtime/shell/console_input.py:139`, `InputPolicy.cancel`). Since
the owner made Mic+Backspace back inside text (2026-12-06), both end a
one-line field's edit and put its old text back
(`tests/test_backspace_back.py`'s
`test_the_tdecks_mic_and_backspace_is_back_inside_text`, a name field); the
tap's meaning
is now redundant and only makes Mic unpredictable: the same tap opens the
system menu in the Code tab and cancels in a field.

### P7. Rename, duplicate, new, find and delete differ per app on a keyboard (shortcut; a, f)

| verb | today | a desktop's |
|---|---|---|
| rename | F2 in Files (`runtime/apps/files_app.py:292`), M in Notes, the menu in My Art and the home | F2 |
| duplicate | Ctrl+D (Files, Notes, Paint `runtime/apps/paint_app.py:69`, Code), Y (home) | none shared (Ctrl+D is a shell's EOF, VS Code's next match) |
| new | N (home, Notes, My Art, Paint, the music editor); Ctrl+N nowhere | Ctrl+N |
| find | / (home), Ctrl+F (Code, `runtime/editors/code_ui.py:369`); none in Notes, Files, Settings | Ctrl+F, and / on the web |
| delete | Del (Files, Notes, My Art), X (home), T (Notes too: `system_carts/moybyte.notes.moy/main.py:309`) | Del |

Each app declares its own letters (`ui.action(keys=)`), and nothing makes two
apps agree.

### P8. The console key is gone while the on-screen keyboard shows (visible; b, c)

Under a pad, the keyboard takes Start as Enter (`runtime/shell/console_osk.py:560`)
before the router looks at Start (`runtime/shell/console_input.py:112` runs
ahead of `:114`), so neither the system menu nor a held Start's task
manager can be reached while a field types; B deletes, so B is not back
either. The way out is Select (hide), then B. Start as Enter is the Switch's
convention; losing the held Start is not.

### P9. Shortcuts are not listed anywhere (shortcut; d)

No Handbook page or Settings page lists the keys: the Handbook is built from
the cart API, the first game and the tricks (`runtime/host/handbook_source.py`).
The chords are spread over `runtime/shell/console_input.py` (the console
key, Alt+Tab, Super+arrows, Backspace), `runtime/editors/editor_desk.py:2272`
(Ctrl+1–5, F1, F6, Ctrl+Enter, Ctrl+., Ctrl+0, Ctrl+Alt+arrows) and each
app's actions. An enthusiast finds them by reading the code.

### P10. One app's keys can collide with another's or with the console's (shortcut; b)

The engine refuses two actions on one key inside an app (K02,
`docs/app_api_v1.md` §4), but nothing checks an app's letters against the
console's own (Q and E are the tab keys, and Paint's E and Music's Q/E sit on
them, P5) or keeps a letter meaning one verb across apps (M, P3; T, which is
Trash in Notes, Story in Paint and tempo in the music editor,
`runtime/apps/paint_app.py:69`, `runtime/editors/music_editor_ui.py:1797`).

### Further problems

- **P11. Select means different things on the two pads (shortcut; b).** On a
  full pad Select with the d-pad moves the desk Editor's pane focus and
  Select+A grows a pane (`runtime/editors/editor_desk.py:2314`); on the
  Gamepad3 Select+A is X and Select+Left/Right the tabs
  (`firmware/m5stack_cores3_se/boards/MOYBYTE_CORES3/mpconfigboard.h:108`).
  The two pads share one Select chord: Select alone, which hides the
  on-screen keyboard; in a game both pass Select to the cart
  (`native/moy_input/moy_pad3.c:60`). Select+Start is the desk Editor's
  Play (`runtime/shell/console_input.py:120`), which only a full pad reaches.
  Every other Select chord is one pad's, and they never meet (the CoreS3 has
  no desk), but a full pad's Select+A and a Gamepad3's Select+A differ.
- **P12. The T-Deck has no key for undo, redo, copy or paste (visible; c).**
  It has no Ctrl; undo and redo are the Editor bar's buttons, copy and paste
  are a long press on the glass. The visible layer covers it (the bar, the
  long press); an enthusiast who never touches the glass has no key for
  them, and the system menu is not where they go (no menu is added: §5.1).
- **P13. Two back keys on the T-Deck outside text (visible; b).** K is B and
  Backspace is back; the hints name Backspace only
  (`native/moy_ui/moy_ui_parts.c:3201`). Harmless, but K's back is invisible.
- **P14. The toolkit's hint vocabulary misleads its authors (internal).** The
  hint action `menu` draws the console key (Super, Mic, Start), while the
  row menu's is `options` (X) (`native/moy_ui/moy_ui_parts.c:3199`), and an
  app's `role:menu` is the row menu. One word, two menus.
- **P15. Super+Left/Right differs from desktops (shortcut; f).** Windows and
  GNOME snap a window to a half with it; switching desktops is
  Ctrl+Super+Left/Right on Windows, Ctrl+Left/Right on a Mac. The owner chose
  Super+Left/Right for the screens (2026-12-06), and the desk has no keyboard
  snapping (`docs/theme_and_shell_2026-11.md` §1.6, decision 6), so nothing
  collides; it is listed so the shortcuts page says it.
- **P16. #60's last comment contradicts the code.** It records the owner's
  "Sym tapped alone is back" (2026-12-06); the code and today's decision are
  Mic+Backspace (`runtime/shell/console_input.py:863`). The issue should say
  which one stands.

## 5. The proposal

### 5.1 The visible layer: three buttons and the menu

| | touch | mouse | desk keyboard | T-Deck | pad |
|---|---|---|---|---|---|
| **Back**: one step, never a destroy | the bar's chevron | the chevron | Esc | Backspace outside text, Mic+Backspace inside; K | B (on the on-screen keyboard: Select, then B) |
| **The console key**: the system menu, a game's pause; held, the task manager | the Moy button; the touch pad's pause | the Moy button; a fullscreen game's pause button | Super (browser: Alt); Esc held pauses a game | Mic, always | Start, always (held, also over the on-screen keyboard) |
| **Confirm** | tap | click (a pick list: double click) | Enter | Enter, the trackball's press | A |
| **The menu of a thing**: every verb the thing has | long press | right click | M | M | X (Gamepad3: Select+A) |

**A chord's twin.** On the kids' devices (the touch tablets, the CoreS3, the
browser) every chord has a twin drawn on screen at all times. The one chord
this table puts there is the Gamepad3's Select+A, whose twin is a menu button
on the focused row or card (change 9). The T-Deck's chords (Mic+Backspace
here, the Mic chords of §5.2) need none: it is an enthusiast's device.

**No Back row in the system menu** (owner, 2026-12-06: "i dislike having
more menus"). Back is each input's own key and the bar's chevron, and
nothing here adds a menu.

Eight rules hold the layer together:

1. **Back is back on every surface that is not a game**, apps run as carts
   included (P1).
2. **Backspace is back on the T-Deck only** (owner, 2026-12-07): it is the
   one keyboard without Esc. On a desk keyboard Esc is back and Backspace
   only edits. This replaces the owner's 2026-12-06 "Backspace is back
   wherever no text is typed, on every keyboard" (P2). On the T-Deck a page
   that edits without a field claims Backspace on an action, as Calc does;
   Calc's Backspace deletes a digit on every keyboard.
3. **Leaving text never throws away what was typed** (owner, 2026-12-07),
   because back never destroys. Leaving a multi-line text (a Notes body, the
   Code buffer), by any key, keeps the text. Only a one-line field may put
   its old text back, and undo brings the typing back (P6).
4. **In text, Esc dismisses and never navigates** (owner, 2026-12-07): it
   closes a popup, then drops the selection, then the focus. Only with
   nothing focused is Esc back.
5. **The console key never changes meaning.** No tap of it cancels a field
   (P6), its hold reaches the task manager from every surface (P8), and the
   hold fires only if no other key came during it (owner, 2026-12-07), so
   Super+Left, Mic+Q and Start+L never end in the task manager.
6. **A game can always be left** (owner, 2026-12-07). Esc held as long as
   the console key's hold (`START_HOLD_MS`) pauses every game, one that
   reads Esc included; a tap of Esc pauses only a fullscreen game, as
   today. With a mouse in a fullscreen game a pause button stays drawn, as
   the touch pad's does.
7. **Every verb a row or card has is in its menu**, and the menu opens the
   same way everywhere: long press, right click, M, X (P3). The foot and the
   hint strip show the common verbs; the menu holds them all. A keyboard
   letter on the hint strip is a shortcut to a menu row, never the only way.
8. **A key on the hint strip means one verb on every surface** (P4, P10):
   Del deletes, M opens the menu, N makes a new one, Enter opens.

### 5.2 The shortcut layer: what enthusiasts already know

**Desk keyboard: the desktop's keys.**

| verb | keys |
|---|---|
| undo, redo | Ctrl+Z; Ctrl+Y, Ctrl+Shift+Z |
| cut, copy, paste, select all | Ctrl+X, Ctrl+C, Ctrl+V, Ctrl+A |
| rename | F2 |
| duplicate | Ctrl+D (Moybyte's own; no desktop shares a key for it) |
| new | Ctrl+N (N where the hint strip shows it) |
| find | Ctrl+F (/ too) |
| delete to the Trash, and back | Del; Ctrl+Z |
| the menu of a thing | Shift+F10, the Menu key (M too) |
| help | F1, on every surface: the Handbook at the page for what is in front |
| tabs | Ctrl+Tab, Ctrl+Shift+Tab, Ctrl+PgUp/PgDn (Q/E too) |
| windows | Alt+Tab; F11; Super+Up/Down; Super+W |
| screens | Super+Left/Right; in a browser, Super+Left/Right once the console is full screen (Keyboard Lock), else the screens indicator by click or a swipe on the top bar |
| the task manager | Ctrl+Shift+Esc, beside the held console key |
| the Editor | Ctrl+1–5, F6, Ctrl+Enter, Ctrl+., Ctrl+0, Ctrl+Alt+arrows (the panes) |

**Each host keeps some keys** (owner, 2026-12-07). A key the host takes
never reaches the console, so the key table is per host:

| host | keeps from the page | instead |
|---|---|---|
| any browser | Alt+Tab and every Super chord (the OS's); F1, F6 and F11 (the browser's) | windows by the taskbar; screens by the indicator (click, or a swipe on the top bar) and, full screen, Super+Left/Right; help, the Editor's pane step and full screen by an alias the table names |
| Chrome | Ctrl+N, Ctrl+W, Ctrl+T, Ctrl+Tab, Ctrl+PgUp/PgDn | new by N; tabs by Q/E and Ctrl+[ ]; a window closes by its X |
| Firefox | a lone Alt, which opens its menu bar | the system menu by ☰ |
| Windows | Ctrl+Shift+Esc (its Task Manager) | the held console key |
| a Mac's browser | Cmd is the Mac's Ctrl | the page reads Cmd as Ctrl |
| a Mac keyboard on a P4 | it sends Cmd as Super | Super+C/V/X/Z/A/F alias the Ctrl chords |

In the browser the page asks before it closes while there is unsaved work,
and while it is fullscreen it takes the Keyboard Lock API, so the chords
Chrome keeps reach it there. Under the lock Chrome leaves fullscreen on a
long-held Esc; the pause's shorter hold (§5.1 rule 6) fires first.

**Raw keys: the Terminal always, the Code tab while it edits** (owner,
2026-12-07). Every Ctrl chord and Esc go to them, because a shell needs
Ctrl+C, Ctrl+D and Ctrl+Z and an editor its own chords; only the console key
and Super chords pass. The Terminal copies and pastes with Ctrl+Shift+C/V,
as desktop terminals do. Code's Esc follows §5.1 rule 4, so one Esc ends its
editing and the next is back; the Terminal is left by the console key or the
chevron.

**Pad: a console's buttons.** L and R are the tab keys, made so in the
router, not in each producer (owner, 2026-12-07): the producers send L and R
as buttons (the Gamepad3 makes them of Select+Left/Right), the router steps
tabs with them, and a game reads them raw, never as tabs (P5). Start+L/R
steps screens; Home goes home. Over the on-screen keyboard Start types Enter
on its release, so its hold stays the task manager's (P8). The two pads
share one Select chord, Select alone, which hides the on-screen keyboard (a
game reads Select raw on both). Every other Select chord is one pad's (P11):
the Gamepad3's Select+A, Select+B and Select+Left/Right are its X, Y and tab
keys; the full pad's Select with the d-pad, Select+A and Select+Start are the
desk Editor's pane focus, grow and Play, and the CoreS3, with no desk, never
meets them.

**T-Deck: letters, and Mic as its Ctrl.** An enthusiast's device, so its
shortcuts may be chords. Outside text the hint strip's letters are its
shortcuts (N, M, F, C, Z), W A S D move, Q/E step tabs, Mic+Q/E step
screens. Inside text Mic+Z, Y, X, C, V and A act as the Ctrl chords (undo,
redo, cut, copy, paste, select all), and Shift with the trackball selects
(owner, 2026-12-07; P12). A Mic tap keeps its meaning.

Three rules keep the layer honest:

1. **Shortcuts are verbs, not letters.** An app declares the verb (a role:
   `rename`, `new`, `duplicate`, `delete`, `search` beside today's `undo`,
   `redo`, `menu`, `more`), and the engine binds each input's keys for it,
   so every app's F2 is Rename and no app can make M mean Rename. A bare
   letter stays allowed for an app's own verbs that the console has no role
   for (Paint's tools), and is refused where the console keeps it (Q, E, M,
   N, the T-Deck's W A S D, L, K): Paint's E and Music's Q/E move off them
   (change 8).
2. **One list, generated.** A Shortcuts page in the Handbook is built from
   the roles' key table, the router's chords, the host table and each app's
   declared keys, per input and per host, so it cannot drift. Its test fails
   a chord the router reads that the page does not list, and a verb with no
   reachable key on a host.
3. **A shortcut never shadows typing or the visible layer**: letters only
   outside text (as today), the console key and back never taken. The raw
   surfaces are the one exception, for Ctrl chords and Esc only.

### 5.3 The changes, ranked

Ranked by the confusion each removes against its cost (S: a day or less;
M: a few days or several hosts).

| # | change | removes | cost |
|---|---|---|---|
| 1 | An app run as a cart takes B and Esc as back on its first page, as a registered app does; a game keeps its B, and its Esc as today (P1) | the one place where the three back keys disagree | S |
| 2 | Backspace is back on the T-Deck only: on a desk keyboard the router leaves it to the page; on the T-Deck a page that edits without a field claims it with `chars="\b"` (Calc does; the sprite tab's clear can) (P2) | a correcting key that leaves the page | S |
| 3 | Leaving text never throws away typing: a multi-line text keeps its text however it is left, only a one-line field reverts and undo brings the typing back; in text Esc dismisses (a popup, the selection, the focus) and never navigates (P6) | back destroying what was typed; Esc throwing a person out of their text | S |
| 4 | Mic is always the console key; a field's cancel on the T-Deck is Mic+Backspace (P6) | Mic's second meaning | S |
| 5 | A console-key hold (Super, Mic, Start) fires only if no other key came during it; Start over the on-screen keyboard types Enter on release and its hold opens the task manager; Ctrl+Shift+Esc opens it from a desk keyboard (P8) | a chord ending in the task manager; a pad user stuck in a field | S |
| 6 | A held Esc pauses every game, one that reads Esc included; a mouse in a fullscreen game keeps a drawn pause button (§5.1 rule 6) | a desk user with no sure way out of a game, a mouse user with none | S |
| 7 | The pad's shoulders are tab keys in the router: the producers (`native/moy_input/moy_hid.c`, `native/moy_input/moy_pad3.c`, the page, the simulator) send L and R as buttons, the router steps tabs with them outside a game, a game reads them raw; the in-field Ctrl+PgUp/PgDn and the sprite tab's pad case go (P5) | Paint's Eraser on R; the sprite tab's special case; one mapping kept in four places | M |
| 8 | Paint's Eraser moves from E to X (`runtime/apps/paint_app.py:57`), and Music's Previous and Next from Q and E to , and . (`runtime/apps/music_app.py:1133`), still on the Now view's foot (P10) | an app's letters on the console's tab keys | S |
| 9 | M opens the menu of what has focus on every keyboard (the row's, else the page's More), with Shift+F10 and the Menu key on desk keyboards; Notes' Rename moves to F2 and the menu, Music's List/Player off M; on the CoreS3 the focused row or card draws a menu button, Select+A's twin (P3, §5.1) | five meanings of M; the T-Deck's unreachable row verbs; an undrawn chord on a kids' device | M |
| 10 | The home takes Del for Delete and Ctrl+D for Duplicate, the T-Deck M for the card menu; X and Y leave the keyboard hints (P4) | the home against the rest | S |
| 11 | Raw keys: the Terminal always and the Code tab while it edits take every Ctrl chord and Esc, the console key and Super chords pass, and the Terminal copies and pastes with Ctrl+Shift+C/V (§5.2) | the console taking a shell's Ctrl+C or an editor's chords | M |
| 12 | The T-Deck's text keys: Mic+Z/Y/X/C/V/A inside text, Shift with the trackball selects (P12) | no undo, copy or paste key on the T-Deck | S |
| 13 | Roles for rename, new, duplicate, delete and search, bound per input by the engine; the apps declare roles instead of letters (P7, P10) | per-app shortcut drift | M |
| 14 | The per-host key table: the screens by the indicator in a browser and Super+Left/Right under Keyboard Lock, an alias for each key a browser keeps, the unsaved-work guard, the Keyboard Lock API in fullscreen, Cmd as Ctrl in a Mac's browser and Super+C/V/X/Z/A/F on a P4 (§5.2) | chords a host eats; work lost to a closed tab; a Mac keyboard's copy and paste | M |
| 15 | A generated Shortcuts page in the Handbook, per input and per host, whose test fails a verb with no reachable key on a host; F1 (or its host alias) opens the Handbook from every surface (P9) | shortcuts nobody can find; a verb a host leaves keyless | M |
| 16 | A console-wide key check beside K02: an app's letter on a console-kept key is refused (P10) | future collisions | S |

When a change lands, its commit corrects in place `docs/shell_ux_v1.md` §9
(the claims at P1 and P3, and its Backspace paragraph, which records the
2026-12-06 decision), `docs/app_api_v1.md` §4's key list and back keys, and
`docs/moy_cart_api.md`'s Backspace sentence.

## 6. Owner decisions still open

1. **Mic's field Cancel.** Retire it, so a Mic tap is always the console key
   and Mic+Backspace is the T-Deck's back inside text and a one-line field's
   cancel (it reverses the 2026-10-18 call)? *Recommend yes: undo brings back
   what a cancel drops (§5.1 rule 3).*
2. **M is "the menu of this" on every keyboard**, the T-Deck's included,
   with Notes' Rename on F2 and the menu, and Music's List/Player on its own
   button? *Recommend yes.*
3. **The home's X and Y.** Replace them with Del and Ctrl+D on a desk
   keyboard (the home's Ctrl+D stands: owner, 2026-12-07) and M (the card's
   menu) on the T-Deck? *Recommend yes.*
4. **Which T-Deck pages claim Backspace.** Only a page that edits without a
   field (Calc, the sprite tab's clear), declared on an action, and never a
   held key's repeat taken as back? *Recommend yes; the repeat rule wants a
   test.*
5. **Desktop aliases in the shortcut layer** (Ctrl+N, Ctrl+F, Shift+F10,
   the Menu key, F1 everywhere), with the host table naming a stand-in where
   a browser keeps the key? *Recommend yes.*
6. **Which T-Deck back stands inside text**: Mic+Backspace (the 2026-12-06
   decision and the code) or the Sym tap #60 records? *Recommend
   Mic+Backspace, and a comment on #60 saying so.*
7. **The screens' keys (owner, 2026-12-07).** Super+Left/Right, start+L/R
   and the swipe, as decided. A browser has no free key for them (the OS keeps
   Super, the browser Ctrl+Tab and Ctrl+PgUp/PgDn, Alt+Left/Right is its Back,
   Ctrl+Alt+arrows is GNOME's workspaces and the Editor's panes, and PgUp/PgDn
   sits under Fn or a layer on many keyboards), so there it is the screens
   indicator by click or a swipe on the top bar, and Super+Left/Right once the
   console is full screen under Keyboard Lock. No alias key.
8. **The Code tab's raw keys and the Editor's chords (owner, 2026-12-07).**
   While Code edits, a Ctrl chord Code does not bind (Ctrl+Enter, Ctrl+.,
   Ctrl+1–5) falls through to the Editor, so Run stays one chord away while
   typing, as in VS Code and PICO-8; the Terminal passes none.

## 7. Later

Follow-ups from the two reviews, outside this proposal:

- an A/B confirm-swap setting;
- Select+Start as Play collides with RetroArch's quit;
- Ctrl+S answered with "saved";
- Ctrl+R or F5 as Run;
- a Ctrl+Shift+P command palette built from the role table;
- keys for a screenshot and a GIF;
- type-ahead in lists;
- key remapping;
- an Undo toast on every delete, with the Trash reachable from the menu;
- the Shift+Del decision;
- More reachable from a row's M menu (a "Page…" row, or Shift+M);
- a mouse's double click against a single tap;
- Ctrl+/, Ctrl+G and the font size in Code and the Terminal.
