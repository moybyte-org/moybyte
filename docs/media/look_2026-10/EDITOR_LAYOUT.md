# The Editor's layout on the desk (2026-10-21)

The owner's brief (2026-10-21): on the desk the Editor shows several of
its parts at once, like a game-making IDE, instead of one tab at a time;
the handheld keeps its tab ladder, every tab in the look. Three concepts
were drawn and reviewed the same day by a visual designer and a game
maker; both chose **B, Workspaces**, and this file is B's design: the
pane and tool sizes at 1024 × 600 and 800 × 480, the input model, the
handheld, the new parts, and the owner's decisions of the same day.
`rounds/round12.py` draws every picture named here (`draw.py`), with Sky
Run's code, sheet, map and scene and Coin Quest's blocks; the sound bank
past Sky Run's two effects is illustrative. It is the target of step 30
of `docs/history/look_2026-10.md`; `docs/history/studio_2026-09.md` is the earlier design
it builds on.

## The owner's decisions (2026-10-21)

The pictures were drawn before these; where one differs, the decision
holds and the picture shows the parts.

- **E-01, workspaces.** The workspaces are the starting layouts, and
  their dividers move (R-01, `MAXIMISE_VARIANTS.md`'s Resize): panels do
  not move between panes and panes do not split.
- **E-02, live edits.** A sprite, sound or flag edit reaches a running
  game at once; a map, scene or code edit waits for the next Play, and
  Restart wears a dot while one waits (`moy-*_desktop_editor-b-code`).
  This revises `docs/history/studio_2026-09.md` S13, and needs the playtest to
  read the editor's sheet and bank in RAM.
- **E-03, sound names.** An optional `name` per sound in moy-spec's
  `sounds.json`; without it the list shows numbers and sketches. The
  moy-spec change is made at the start of the Editor's build.
- **E-04, opening.** The Editor opens maximised on the desk (1024 × 600,
  800 × 480 and 1280 × 800) and then remembers its last state per board.
- **E-05, maximise is full screen** for every app (`MAXIMISE_VARIANTS.md`'s
  V2 as the owner amended it): no shell bar and no title strip; the app's
  row at the top edge; minimise, restore and close in its top-right
  corner, as on every desk window. The title-strip reading these pictures
  are drawn on, and V1, are not chosen.
- **E-06, Settings.** The first workspace and the handheld tab are called
  Settings everywhere (the pictures say Make it mine and Config).
- **Q-03, flags.** A sprite's eight flags are toggles: a row in the desk's
  Sprite pane, with (on a tall pane) a line under it saying what they are for (`fget` reads
  one, `fset` sets it), and on a handheld the same row of discs in the sprite tab's head, between
  "Sprite N" and its steps (2026-12-16, #378: the more menu's Flags row was never built, and a
  Build a room chapter that turns flag 0 on needs it in reach).
- **Q-04, keys first.** The build starts with the keyboard it needs: a key
  event carries its key and its modifiers on the host, the web build and
  BLE keyboards, and Super acts on its release, so it can lead chords.

## Not chosen

- **A, Project** (a file tree, one document, a dock): still one
  document at a time, and the 176 px tree does what the strip does
  (designer); a 484 px document is about 60 columns, and sprites never
  sit beside the map (game maker). Its context-follows-the-document pane
  lives on as B's Reference. Pictures, as drawn: `moy-light_desktop_editor-a-{code,art,world,sound}.png`.
- **C, Splits** (any panel in any pane, `docs/history/studio_2026-09.md`): no
  visible task switch, and dragging tabs and gutters is pointer work
  (both); a later opt-in layout at most. Pictures, as drawn:
  `moy-light_desktop_editor-c-{code,art,world,sound}.png`.

## The frame (both desk sizes)

- **The app's row** is the top 40 px of the glass when the Editor is
  maximised, which is full screen (E-05), and the row under the title
  strip of a restored window. Left to right: the icon and the cart's name
  alone ("Sky Run") in a fixed title slot (144 px at 1024, 112 at 800, an
  ellipsis past it); the workspaces the cart has, labelled, or icons with the
  current one labelled where the row is short (800); Help (the Handbook,
  `EditorDesk.open_book`), undo and redo at a fixed place; a hairline; the 170 px Play slot (Play, or Restart and
  Stop); then minimise, restore and close, which the WM draws and answers
  as on every window. The slot never changes width, so undo and redo
  never move. No top accent on a maximised window: the focused pane wears
  it. The pictures draw this row as a 44 px strip under the shell bar
  (y 40–84, panes from y 90); full screen starts the panes at y 46 and
  spends the 44 px as `MAXIMISE_VARIANTS.md`'s "Where the 44 px go" says.
- **Undo and redo** act on the focused pane's file.
- **A pane** is a `surface` card (radius 8; Night adds its 1 px `line`) on
  the Editor's `bg` ground, 6 px gutters, flat. Its 32 px header (taller
  at Large text, as tall as its words) holds an icon and a name (with a
  dim status after it), or its tabs, then its tools in 32 × 32 cells
  (18 px glyphs), then grow. Tools that do not fit fold into a More menu.
  A short pane's tabs show the current one labelled and the others as
  icons. Nothing in a header is cut: where a name and its tools do not
  fit, the status gives way, then the icon, then the words, the pane's
  icon naming it as a short pane's tabs are their icons.
- **The focused pane** takes the keys and wears the 3 px `value` edge
  along its top. Moving focus between panes never commits; commits ride
  the idle debounce, Play and exit, and a workspace switch commits only
  dirty panes.
- **One cursor at full strength:** the focused pane's (the ring round a
  black keyline); a pane without the keys draws its cursor as a 1 px dim
  keyline.
- **Focus on a row or card** is Moy's: the 4 px `accent` edge over a
  0.12 (Day) or 0.14 (Night) `accent` plate.
- **The Run slot** shows the game at a whole scale under a "Game" header
  reading the scale, with auto-reload, pause and grow (grow takes it to
  2× over the workspace). Auto-reload, kept on the board for every
  project, runs the playtest again from its start on each code commit
  that passes the compile check, the keys staying in the Editor. No game
  ticks while none runs: the slot holds a still frame, dimmed under a
  Play glyph. Its keys reach the game while it is
  focused; the console key there opens the pause menu in the slot.
- **Every touch target is 32 px or more on the desk, and its hit area is
  the control as drawn** (a field, a chip, a button, the add-block pill),
  never a larger invisible box. Every zoom is a whole number.
- **The Handbook docks as a companion pane** (`docs/history/handbook_concepts_2026-12/`,
  concept 01, the owner's pick 2026-12-06): Help or F1 puts it, 344 px
  wide, at the right of the panes, which give it its room and keep the
  keys; in the Code pane it follows the verb under the caret, and Help on
  the page it shows takes it away (`EditorDesk.open_book`).
- **The game wears a screen glyph** wherever it is a pane or a tab, and
  its tab is always named "Game", never a bare ▷.

## B at 1024 × 600

Panes from x 6–1018, y 90–594 (1012 × 504). Each workspace's picture is
`moy-{light,dark}_desktop_editor-b-<name>.png`.

| workspace | pane | x, y, w, h | holds |
|---|---|---|---|
| **Settings** (`config`) | Settings | 6, 90, 360, 504 | rows ≥ 36: Run at (one slider, the value at its right), Hero (sprite tiles), Autorun (a toggle); This project: Cart info, Files |
| | Game | 372, 90, 646, 504 | no header; 2× (640 × 480) while running, else the still frame |
| **Blocks** (`blocks`) | Block palette | 6, 90, 200, 504 | Blocks or Values; where a block added goes; the filter; the categories that hold them as a 2-column grid of 32 px chips, then the current one's statements (Blocks) or reporters (Values) as 32 px rows |
| | Blocks | 212, 90, 460, 504 | header: add, up, down, duplicate, delete, more; object tabs (the actor kind, Stage, the others); the outline with "+ add block" under each script's last block |
| | Scene · Game | 678, 90, 340, 282 | the scene at 1×; picking an actor opens its script; Play switches to Game |
| | Code | 678, 378, 340, 216 | the code the blocks make, read only |
| **Code** (`code`) | Code | 6, 90, 666, 504 | file tabs; find, go to definition, more; ~79 columns × 32 rows at 11 px; a 26 px status line (Ln, Col, lines, issues, language; F6) |
| | Run slot | 678, 90, 340, 282 | the game at 1× from (688, 127) |
| | Reference | 678, 378, 340, 216 | Sprites (one page at 2×, 256 × 128, page chips), Sounds (named rows with ▶), Map, Log (print and errors, linking to their line); a pick inserts at the caret |
| **Art** (`art`) | Sprite | 6, 90, 400, 504 | flip, rotate; a 44 px tool row of 36 px cells: pen, fill, shape, select, stamp, picker, more; the canvas box 288 × 288 (8 × 8 at 36, 16 × 16 at 18, 24 × 24 at 12); the palette 2 × 8 at 36 at its right; ‹ n ›, the size, "64" for MOY64; the 8 flags at 36; hints |
| | Map · Game | 412, 90, 606, 336 | pen, box, fill, select, erase, rotate, flip (the last two the selection's, folded first into the header's more menu); brush 1×1; zoom ‹ 2× ›; the view 592 × 288 at 2× (37 × 18 tiles) with the one-screen frame; a status line; holding a cell picks its tile |
| | Sheet | 412, 432, 606, 162 | its pages as a grid, as many across as the pane takes and wrapping into the rows its height takes, each captioned with its number, at the zoom its stepper under them sets (1× to 4×, 2× at first: both pages side by side here); one pick sets the sprite and the map's brush; a press on a tile shows a 3× loupe |
| **World** (`world`, `world-stamp`) | Scene | 6, 90, 666, 504 | pick, stamp, flip, front, back, delete, snap, zoom; the selection's status; the view 640 × 464 at 2× (40 × 29 tiles), the actors over the real map; holding an actor, or a right click on it, takes its sprite and tag as the stamp |
| | Run slot | 678, 90, 340, 282 | |
| | Actor · Stamps | 678, 378, 340, 216 | two tabs in that order; the tool selects one and never moves them. Actor: Tag (a 32 px field, and 32 px chips of the tags the scene and the code use), Flip, Front and Back, the tile and place, Remove (32 px each), and Edit map (Art, on this place). Stamps: a sheet page at 2× and the tag the stamp gives its actors |
| **Sound** (`sound`) | Sounds | 6, 90, 200, 504 | Song, then a 40 px row a sound: number, name, sketch, ▶; ＋ |
| | Sound | 212, 90, 460, 504 | loop, speed ‹ n ›, ▶; the wave brush (32); the pitch graph, 288 tall: two octaves at 12 px a semitone, the selected step's note named; 16 steps at 26 px, a second page past 16; each step's wave (16); the volume ladder, 8 levels at 8 px; the ops at 36: add, delete, copy, paste, duplicate, up, down, rest; Oct ‹ 5 › and the page |
| | Run slot | 678, 90, 340, 282 | |
| | Song | 678, 378, 340, 216 | 8 slots, 4 × 2 at 72 × 56; the playing one on the current plate with a ▶ |

The Run slot is in the same place in Code, World and Sound; Art's and
Blocks' game is a Game tab beside the Map and the Scene, which Play
selects and Stop leaves.

Blocks is on the row of every Python cart, before Code, as the handheld's
ladder offers its Blocks tab (`EditorApp._offers`, 2026-12-19): a cart with
no blocks yet starts them there, and one whose code is hand-written opens
them locked. A blocks cart opens on it; its See code, and the Code
workspace, are the code to edit, which graduates the cart.

## B at 800 × 480

Panes from x 6–794, y 90–474 (788 × 384); one tabbed pane at the right
(340 × 384) instead of the Run slot over a context pane, its first tab
always Game (the game at 1× at its top). Pictures: `moy-light_desktop_editor-b-<name>-800x480.png`.

| workspace | left | right |
|---|---|---|
| Settings | Settings, 300 wide | the game at 1×, centred |
| Code | Code 442 × 384 (~51 columns; grow gives 788, ~100) | Game, Sprites, Sounds, Map, Log |
| Art | Sprite 306 × 384: the canvas box 192 (8 × 8 at 24), the palette 2 × 8 at 24, flags at 24 | Map · Game 476 × 384: the view 464 × 204 at 2× (29 × 12¾), then one sheet page at 2× with its page chips and 8 px under it, the brush and the zoom beside it. No 1× sheet |
| World | Scene 442 × 384 at 2× (pick, stamp, snap, zoom) | Actor (or Stamps), Game |
| Sound | Sound 442 × 384, the sounds as a menu from its title; the graph at 8 px a semitone (192), 22 px steps, the ops at 36, Oct ‹ 5 › | Game, Song |

Art starts at Sprite 320, its T-Deck minimum, and Map · Game 462
(`docs/history/studio_2026-09.md` S5; the pictures draw 306 and 476). A restored
window stops shrinking at its workspace's combined minimum; on glass
smaller than any workspace's minimum the Editor shows one panel at a
time, the focused pane over the panes area (2026-10-22, when the desk's
tab ladder was removed).
At 1280 × 800 the Run slot is 2× (660 × 512).

## Input

| | switch workspace | move focus | grow a pane | Play / Restart / Stop |
|---|---|---|---|---|
| touch | tap it | tap the pane | the grow button or a double tap on its header | the app's row |
| keys | Ctrl+1 … 6 (the workspaces the cart has, in order), Ctrl+Tab | F6, Shift+F6, in reading order | Ctrl+Shift+Enter; Esc restores | Ctrl+Enter plays and restarts, Ctrl+. stops |
| pad | L, R (they type Q and E); with no shoulders, the system menu's workspace rows | Select and the d-pad, by direction | Select+A | Select+Start plays; Start is the console key |
| pointer | click | click | grow, or a double click | click |

A pane keeps its own keys while focused (the sprite tab's F, V, R, M, Q
and W; the map's and scene's arrows; Code's text). The focused pane's foot
shows its hints and F6 where it has room.

Pointing, panning and previewing (owner, 2026-10-21):

| | the sheet | the map and the scene | lists and code |
|---|---|---|---|
| touch | press and hold, then slide across the sheet: each sprite under the finger shows in the Sprite pane as it passes, so sliding across a row plays it like an animation; lifting picks the last one | drag pans | drag scrolls |
| wheel | scrolls the sheet's pages a row of the grid at a time | zooms in whole steps about the pointer; Shift+wheel pans across | scrolls |
| middle button | drag pans the sheet | drag pans | lists: drag scrolls; Code: autoscroll, its speed set by how far the pointer moves above or below where it was pressed (a click latches it until the next click or key) |
| T-Deck trackball | rolls across the sheet (the cursor, with the same live preview) | rolls pan the view | moves the cursor |
| trackball press | | steps the zoom (1×, 2×, Fit) | |

The live preview never commits and never records an undo step; picking does
what a tap does today.

## The handheld

One tab at a time under one bar for all seven: the Moy tile, the seven
tabs in 18 px cells with the open one on the current plate and named
(11 px); then a hairline, undo, redo and Play anchored to the battery
and the clock, so the open tab's name never moves them. No ‹
(Esc and B step back) and no Wi-Fi in the Editor, and no Help: the
system menu's HANDBOOK row is the Editor's Help on a handheld. Settings' glyph is
`sliders` on both sizes (E-06). Pictures, Day and Night at 1× and 3×:
`moy-{light,dark}_handheld_<tab>-editor.png`, and:

- **Settings** (`config`): the cards as one group, Run at focused; This project.
- **Blocks:** the object picker, the outline, "+ add block", the tools, the
  palette and the block menu's See code, the door to the Code tab.
- **Code:** step 23's tab under the one bar.
- **Sprites:** step 24's arrangement under the one bar, the sprite's 8 flags in its head
  row (Q-03); `_more` opens the more menu.
- **Map:** the map, the brush palette (‹ 1 / 4 ›), the tile and cell, hold
  to pick, or while Select is the tool Copy, Cut, Paste, Flip, Flip over
  and Rotate; pen, box, fill, select, erase, the brush (a square glyph) and
  the zoom (a magnifier), resize.
- **Scene:** a coin selected, its name, its place on a second line, its
  props (Tag, Flip, Front, Back, Remove); `_stamp` shows the stamp tool's
  palette and the stamp's tag.
- **Music:** Sound and Song, ‹ 2 tune ›, a sound's steps as a piano roll
  (a song's slots as a table), the pad; the foot's Hear (a `normal`
  button, so the bar's Play stays the one Play; Pause while it sounds) and
  Loop.

## New parts and glyphs

`GAPS.md` 31 lists every part and glyph slot these pictures need that the
toolkit lacks, with its cost; the glyphs are drawn in
`rounds/round12.py`'s `NEW_GLYPHS`.

## Open questions

1. Actors draw as their one tile, as the scene editor does today. The
   game maker's proposal: a stamp carries its sprite's size (1 × 1, 2 × 2,
   3 × 3) in the actor (w, h) and draws at that size, with no scale field.
2. The 2× game outside Settings: the Run slot's grow (drawn), and
   2× by default at 1280 × 800; neither ticks idle. Measure the 2× pane
   on the P4 before building on it (GAPS 31).
