# Editor mockups (2026-12-01)

Two designs for the Editor, both built: Junior is `runtime/editors/junior.py`
and its pages ("How Junior is built" below), the full Music editor
`runtime/editors/music_view.py` and `runtime/editors/note_grid.py`:
- **The full Music editor**: the Editor's Music tab for authors, with the
  engine's four channels, an effect column and loop editing (#171; tracker
  #92).
- **Editor Junior**: the Editor's mode for young children, on the P4s'
  1024×600 desk and in the browser console. A cart enters it through its
  manifest's `"moybyte": {"editor": "junior"}`. It has picture tabs (Rules,
  Paint, Map and Music), the live game beside them, and Moy.

Both were revised after an adversarial UX review on 2026-12-01; each of its
findings is drawn below or answered here.

**Every file is an engine render.** `experiments/editor_mockups/editor_mockups.py`
opens the real Editor on Star Catcher, rendered the way the Music player's
mockups are (`docs/media/music_2026-11/README.md`: workstation, sizes, themes
and file names). The desk's
Editor is full screen and the handheld's is on its Music tab. The tool then
draws the page under the Editor's head with the toolkit's parts: `ui_draw`'s
buttons, chips, labels and hints, the theme's icon set, its fonts and its
colour roles. The head itself is the shell's own. The `today_*` files are
the Editor as it is, nothing drawn over it, rendered by look_shots'
renderer (`tools/look_shots.py`) from branch `musicgrid` at 6f6227ab0.

To draw them again, run `.venv/bin/python experiments/editor_mockups/editor_mockups.py OUT [FILTER ...]`.
Each 320×240 render has an `@3x` twin.

The Music mockups (`docs/media/music_2026-11/`) drew with the immediate UI
verbs. Those verbs left every tier in 476472989, so this tool draws with the
parts the UI tree's engine draws with, over the glass after the frame settles.

## Owner decisions (2026-12-01)

- **Junior's hosts are the P4s and the browser console**, at its full
  1024×600 size. (A handheld's kids desk makes and changes games too, and
  Junior is to come to it: owner, 2026-12-25,
  `docs/junior_learning_2026-12.md` Q11, in place of this day's "kids play on
  a console and make in the browser".)
- **A child's recorded voice may travel inside a cart.** "Local share is in
  person", so sharing a cart with a recording in it needs no consent step.
- **Recording is in now** ("Id still like recording added now"). Junior's
  Sounds keep their Record tile, and the full editor's Sounds list offers
  Record too.

## The full Music editor

### What other editors do

- **PICO-8.** Each cart has 64 SFX of 32 notes. A note has a pitch, an
  instrument, a volume and an effect (0 to 7: slide, vibrato, drop, fade
  in, fade out, fast and slow arpeggio). The SFX editor has two views:
  - pitch mode, where you draw notes with the mouse, suited to sound
    effects;
  - tracker mode, typed from the keyboard, suited to music. Effects can only
    be set there.

  A music pattern holds four SFX numbers, one a channel, with loop-start,
  loop-back and stop flags. A pattern ends when its leftmost non-looping
  channel does. Source: the
  [PICO-8 manual](https://www.lexaloffle.com/dl/docs/pico-8_manual.html);
  see also the [MagPi guide](https://magpi.raspberrypi.com/articles/add-game-music-and-sfx-in-pico-8).
- **TIC-80.** Its SFX editor edits envelopes over time: volume, wave,
  arpeggio and pitch, each with its own loop. Its music editor holds tracks
  of up to 16 frames, and each frame holds up to four patterns, one a
  channel. The piano view and the tracker view of a pattern "have no
  functional differences". Its own forum shows authors struggling to place
  their first note. Sources: the
  [Music Editor](https://github.com/nesbox/TIC-80/wiki/Music-Editor) and
  [SFX Editor](https://github-wiki-see.page/m/nesbox/TIC-80/wiki/SFX-Editor)
  wiki pages, the forum thread
  [music editor documentation seems incomplete](https://itch.io/t/165428/music-editor-documentation-seems-incomplete-or-innacurate)
  and [issue #1767](https://github.com/nesbox/TIC-80/issues/1767).
- **LSDJ.** A song screen strings chains; a chain lists phrases, each with
  a transpose; a phrase holds the notes; instruments and tables shape the
  sound. A phrase is reused wherever a chain names it, and screens are
  switched with Select and the d-pad. Sources:
  [learnlsdj](https://learnlsdj.github.io/page2.html) and the
  [beginners' tutorial](https://www.github.com/Ezwen/lsdj-begginers-tutorial/blob/master/lsdj-tutorial.tex).
- **A piano roll.** Time runs across, and pitch runs up beside a keyboard on
  its side. A note is a bar on a snap grid, and a velocity lane under the
  notes sets how hard each note plays. Sources:
  [Logic Pro's Piano Roll](https://support.apple.com/guide/logicpro/piano-roll-editor-lgcped471027/10.5/mac)
  and [Magda's piano roll](https://conceptual-machines.github.io/magda-core/panels/piano-roll/).

### The design: one screen, the song over its notes

The owner's layout (2026-11-30): the sounds are picked at the top, all the
notes are below, and every note is edited where it plays.
- **Colour means channel, and nothing else.** A lane, its slots, its notes
  and a shared sound's chip wear the channel's ink. A wave is told apart by
  its glyph (on its swatch and in the sounds list), and a sound drawn alone
  is in neutral ink.
- **The arrangement, at the top.** It has four lanes, one a channel, each
  numbered in its channel's ink. A slot is a row of the song, and its
  picture is its sound's notes in that ink. The ruler numbers the rows from
  1. A bracket under the ruler marks the rows the grid below shows. The
  song's loop is written where the ruler ends, "back to 1" by the loop
  mark, in the accent, so it no longer reads like the bracket.
  - **Lane 4 carries the game's mark.** Music claims channels from the top
    and `sfx()` gets the ones it leaves, so lane 4 is the one the game's
    sounds share.
  - **"+ row"** is a dashed column after the last row.
  - **A song longer than the pane** goes on in pages of lanes under the
    first. The pane shows the page that holds the slot, and the grid shows
    that slot. The wheel, a vertical swipe and the slot keys all move the
    slot, and the page follows it.
  - **Assigning a sound to a slot**: drag it from Sounds onto the slot, or
    click the slot and then the sound (`music_desk-empty`).
  - **The slot menu** (right-click, long-press, a second tap on the slot,
    or holding ↵ on a T-Deck): Copy, Paste, Make a copy, Add a row, Tempo,
    Rate, Rename, Steps (the step menu), and Delete last under a rule. Shift-click or a drag
    selects several slots of a lane, and the menu acts on all of them
    (`music_desk-menu`). It is the shell's menu card (`menu_ui.open_at`,
    as a desk tile's and a window strip's are): it hangs at the pointer,
    or under the slot when keys open it, and stays whole on the glass. A
    tap off it closes it and acts on nothing under it. The Tempo's
    stepper (its slower and faster, as the Song head's), the Rate's slider,
    the name's field, a chord's sliders and the recorder hang where
    the menu or the control that opened them did.
- **Sounds, on the left.** Each row shows the sound's number from 1, its
  name, its wave's glyph, its notes' picture, and how many slots play it
  ("7×"). A sound only the game plays carries the game's mark. A recorded
  clip shows its waveform. **New sound** and **Record** sit at the foot.
- **The grid, at the bottom.** It is one note grid across the rows the
  ruler marks, a column a step, each row's span ruled and named.
  - The selected slot's channel is solid and the other channels are ghosts
    at a quarter of their ink. A note out of view is a bar at the edge it
    passed.
  - The selected slot's span is on the plate. Every slot of the same sound
    is drawn solid, since editing one edits them all.
  - The grid is `note_grid.NoteGrid` (branch `musicgrid`), drawn here as it
    draws. It is placed over the song's rows instead of a sound's page.
  - **A tap on an empty cell** puts a note there, and a drag on from it is
    a pencil: each step it crosses in that row's span gets the note under
    the pointer, the stroke one undo step. **A tap on a note picks it**,
    heard and ringed, so the step's row sets its wave, volume, effect and
    chord. A tap on the picked note takes it off, and so do Backspace and
    the step menu's **Delete note**. A drag from a press on a note moves
    it along its step. A tap on a silent slot's span offers the sounds it
    can play, at the pointer.
  - **A beat is ruled** every four steps from each row's start, every
    three where a row's steps (the sound's Rate over the Tempo) split in
    threes and not in fours, so 3/4 reads as three beats.
  - **A chord step** (SPEC.md 8.1) shows its two voices as fainter marks
    over its note.
  - **The step menu** (a right-click or long press on a step, the slot
    menu's Steps): Insert a step, Copy and Paste a run of steps, the
    step's Effect and Chord, the Sound's wave for every step, and Delete step and
    Delete note under a rule. Shift with ← → or a Shift-click marks a run
    of steps. On the desk Shift+↵ inserts a rest and Shift+Delete takes
    the run out, the steps after it moving up; Ctrl+C and Ctrl+V copy and
    paste the run, over the steps from the cursor on.
  - **On the desk the keyboard's piano rows type notes**, tracker style,
    while the Music pane holds the keys: Z to M the octave of the cursor's
    note, Q to U the one over it, at the cursor's step, which moves on.
    Space is Hear (below). The Song pane keeps its
    letters (A D slot, W S lane, M menu, N row, T Tempo); in the Music pane
    PgUp and PgDn step the slot and Ctrl+↑ ↓ the lane.
- **The step's row, over the grid.** It starts with the slot's sound and how
  many slots play it ("Lead ×7", in the channel's ink), then the wave brush,
  the volume, the effect (its mark and its name) and the chord (None,
  Major, Minor, Sus or 7th, else its intervals). The effect offers the
  eight effects by name at the pointer; the chord offers its presets and
  **Fine**, two sliders for the voices' intervals. The pane's head has the
  whole sound's wave ("All SQR"), which offers the eight waves for every
  step. The Vol and FX lanes under the grid show every step's volume and
  effect, as a piano roll's velocity lane does. A press on the Vol lane
  sets the step's volume to the bar's height under the pointer, and a drag
  carries it across the steps; a press on the FX lane offers the eight
  effects at the pointer, and the lane names the effect where the pointer
  rests on it, or the cursor's step's.
- **Hear, on every board and input**, is the editor's own play, as Space
  is PICO-8's and TIC-80's: the song from the slot's row, a sound alone
  the sound, and again it stops (Pause while it plays). It is a button at
  the end of the Music editor's head row: the pane's head on the desk, the
  Music tab's head before More on a handheld, as wide reading Pause as
  Hear. Space is its key on the desk, H on a handheld's keyboard and X on
  a pad. A clip's tools hold its own Hear, so the head shows none over a
  clip. The bar's Play stays the game. An edit, an undo or a redo while it
  plays is heard in place, here and on Junior's Music page alike (owner,
  2026-12-03): the song plays on from where it is, a changed step heard
  when the song reaches it and a tempo change keeping its place in the
  beat (`moy_aud_bank` carries the play onto the edited bank).
- **A shared sound, on every board.**
  - The pane's head names the sound and how many slots play it, and offers
    **Make a copy**, which gives this slot a sound of its own.
  - The first edit of a shared sound asks once: "Lead plays in 7 slots",
    **All 7** or **Just this one** (`music_desk-ask`,
    `music_handheld-ask`). The answer stands for that sound; Make a copy
    stays in the head and the slot menu.
  - A copy is named after its source ("Lead 2"). It is selected, scrolled
    into view in Sounds, and flashed there and on its slot
    (`music_desk-copied`).
- **A sound alone.** Picking a sound that no slot plays (the game's Jump,
  Coin or Wind) dims the lanes and puts that sound's steps in the grid. Its
  head has the sound's **Rate** (a sound's steps a second; the song's pace is
  its **Tempo**, rows a second) and **Into a slot**. A game sound the
  song leaves no channel says where: "No channel at rows 4–7"
  (`music_desk-sound`). Its menu ends with **Delete sound** under a rule:
  the sound is emptied where it stands and every slot that plays it goes
  silent, while every other sound keeps its number (a cart's code and its
  songs name sounds by number); the bank's last sound goes instead, with
  the empty sounds before it that no slot plays. Where a song plays it,
  it asks first: "Delete Lead?", "Used in 7 places", **Cancel** or
  **Delete**. One undo brings the sound and its slots back.
- **Loops.** A looping sound carries its loop over its steps: an accent
  bar from the loop's start to its end, and a handle at the start that is
  a focus stop of its own (← → move it, Enter turns the loop off). After
  the end, the grid shows the looped steps again as ghosts ("then again").
- **Under touch** (`music_desk-touch`), the grid zooms to the selected
  slot's row, with cells a finger can hit, and the volume and effect of the
  touched step are set from the step's row alone. The Vol and FX lanes,
  the focus rings and the hints are not drawn.
- **The T-Deck (320×240)** is `docs/design/tdeck_music_ux_2026-12.md`
  (owner, 2026-12-23), which replaced the one lane of slot chips drawn
  here (`music_handheld-*`). It keeps this design's step row, one page of
  the grid over an octave, a note sounding as it lands (↵, a pad's A), the
  loop's row ("Loops from step 5": ← → Start, ↵ Loop off, Back), and
  nothing heard from the game behind the Editor until Play or Hear
  (`InputPolicy.heard`).

**Why this design, from the research:**
- PICO-8, TIC-80 and LSDJ each split a song into screens: SFX or phrase,
  pattern or chain, and song. Each sound is written apart from what plays
  beside it, and TIC-80's forum shows how hard that is to start with. A
  DAW's arranger over its piano roll shows the notes where they sound, and
  so does this layout.
- PICO-8 can set an effect only in tracker mode, and TIC-80 calls its two
  views functionally equal. So this design has one view: the grid places
  notes, and lanes under it carry volume and effect, the piano roll's
  velocity lane. No mode switch is needed to set an effect.
- Reuse is the trackers' strength (LSDJ's phrases, PICO-8's SFX numbers in
  a pattern), so a slot shares its sound by default. The design says so
  ("Lead ×7", the linked slots' edges), asks once on the first edit, and
  offers a copy, instead of silently changing other slots.
- PICO-8's loop start and end are numbers in a header. Here the loop is a
  bar over the steps it repeats, and what repeats is drawn.

**Where the model decides** (`runtime/run/audio.py`, `docs/moy_cart_api.md`):
- A row lasts one tick of the song's clock (`speed` rows a second, or its
  `row_secs`), and a slot's sound plays at its own speed within that. The
  editor's words for the two are Tempo and Rate. The mock's sounds hold
  exactly the 8 steps a row hears. The build veils the steps a row cuts
  off, as `NoteGrid` veils the steps past a sound's end.
- A song loops whole (`loop`). PICO-8's loop-start flag would need a track
  `loop_start`, which is a SPEC change in moy-spec, so the mock draws only
  the loop the model has.
- Music claims channels from the top, and `sfx()` gets the channels it
  leaves free. A song that fills all four lanes leaves the game none, which
  is what lane 4's mark and the game sound's warning say.
- A recorded clip is a sound of the cart's bank like the others: `sfx(n)`
  plays it (#70).

### What PICO-8's and TIC-80's authors complain about, graded (2026-12-01)

The owner asked whether this design fixes the grievances it was written
against. These are the complaints that recur in the consoles' own forums
and trackers (r/pico8 and r/tic80 did not answer a search), graded again
after the seven improvements the owner approved on 2026-12-01 and chord
authoring were built, by driving the editor through the pointer and the
keys in a desk window, full screen and on the T-Deck
(`tests/test_music_editor_ui.py`, `tests/test_editor_hh_tabs.py`).

| Grievance | Source | Graded | What falls short |
|---|---|---|---|
| PICO-8: an effect (and a note's instrument and volume by click) can be set only in tracker mode; pitch mode wants them | [Some Layout Bugs (and Suggestions)](https://www.lexaloffle.com/bbs/?pid=22625) | fixed | nothing: one view, a tap picks a note and the step's row sets its wave, volume, effect and chord; the Vol lane sets the height under the pointer, and the FX lane offers the eight effects by name at the pointer |
| PICO-8: the tracker is hard to work with; authors want to draw notes with the mouse | [PICO DAW](https://www.lexaloffle.com/bbs/?pid=166358) ("frustrated by the piano style keyboard layout"), [PICO Composer](https://www.lexaloffle.com/bbs/?tid=47819) | partly | a piano roll: a tap puts or picks, a drag from a put note draws a note in each step it crosses, a drag from a picked one moves its pitch. A held note is still repeated steps, not a bar with a length |
| PICO-8: no select, copy, paste or duplicate of patterns; no insert mode | [select/copy/paste, insert mode](https://lexaloffle.com/bbs/?pid=15785) | fixed | nothing: slots select, copy, paste and make copies; a run of steps is marked by Shift with ← → or a Shift-click, copied and pasted (Ctrl+C, V, the step menu), and a step inserts or deletes with the rest shifting (Shift+↵, Shift+Delete, the step menu) |
| PICO-8: the wheel does not scroll patterns; Backspace and Delete are slow | [select/copy/paste, insert mode](https://lexaloffle.com/bbs/?pid=15785) | fixed | nothing: the wheel pages the lanes with the slot; Backspace takes the step's note off, the step menu offers Delete note |
| PICO-8: a pattern is 32 notes, so 3/4 needs a hack | [3/4 Music Hack](https://lexaloffle.com/bbs/?pid=78664) | fixed | three steps a row is a Rate, and the beat is ruled from each row's start, every three steps where its steps split in threes; a sound still holds at most 32 steps (SPEC.md) |
| TIC-80: a first note cannot be placed until a pattern exists; authors struggle to "register a note" | [issue #1767](https://github.com/nesbox/TIC-80/issues/1767), [forum](https://itch.io/t/165428/music-editor-documentation-seems-incomplete-or-innacurate) | fixed | nothing: an empty bank opens on a sound alone whose grid takes a tap; a tap on a silent slot's span offers the sounds at the pointer |
| TIC-80: so many cells, no hints | [issue #411](https://github.com/nesbox/TIC-80/issues/411) | partly | every control carries its word, an effect its name (the step's row, the FX lane where the pointer rests, every menu) and a chord its preset's; touch still draws no hints |
| TIC-80: a reused pattern is edited by mistake; "something should remind me that it is being used elsewhere" | [tracker improvements, #1404](https://github.com/nesbox/TIC-80/issues/1404) | fixed | nothing: "Lead ×7", every slot of the sound drawn solid, the once-only ask, Make a copy |
| TIC-80: the SFX editor hides what is edited; a click on a waveform rewrites the sound | [#1404](https://github.com/nesbox/TIC-80/issues/1404), [tutorial for sfx editor](https://itch.io/t/121342/tutorial-for-sfx-editor) | fixed | nothing: a wave chip sets the picked step's wave alone, and the head's "All SQR" offers the eight waves for the whole sound, saying which it is or "Mixed waves" |
| TIC-80: tempo, rows and speed are tedious to change; numbers should drag | [#323](https://github.com/nesbox/TIC-80/issues/323), [#1768](https://github.com/nesbox/TIC-80/issues/1768) | fixed | nothing: the Rate is a slider hung where it was asked for; the Tempo steps there (a Tempo Editor Junior made is not a whole number, which a slider's whole positions would rewrite), with T and Shift+T and the Song head's faster and slower; a step's volume drags |
| TIC-80: the keys are not a tracker's (OpenMPT, Famitracker, Impulse Tracker) | [#791](https://github.com/nesbox/TIC-80/issues/791), [#1404](https://github.com/nesbox/TIC-80/issues/1404) | fixed on the desk | the Music pane types notes from the piano rows (Z to M, Q to U) at the cursor's step and octave, and Space plays the song from the slot's row; the T-Deck's letters stay its slot and lane keys |
| TIC-80: the music editor wants a joypad, LSDJ style | [#1546](https://github.com/nesbox/TIC-80/issues/1546) | fixed | nothing: the T-Deck page runs on its keys alone: A D slot, W S lane, ↵ note, ↵ held the menu, whose Steps reaches the step menu |

What is left, in the order it costs authors time: a held note as a bar
with a length (a sound's steps, not a note's duration, are the model's),
and hints under touch.

## Editor Junior

The approved layout (2026-11-30) is drawn in the theme:
- The full-screen Editor's strip keeps the cart's title and the window's
  buttons, without the workspace row. Between them sit the grown-ups' two
  controls: **Aa** (words) and **Grow** (the full Editor).
- A 112 px rail holds four 88 px picture tabs (the open one on the
  selection plate), then Undo and Redo at its foot.
- The 548 px work area is between the rail and the game.
- The live game is at 320×240 in a frame on the right. Under it are the
  keys' state and **Play**, in the theme's green `play` ink.
- Moy is in the corner, with a bubble whose hint is pictures only and whose
  finger is a hand, not a mouse cursor. It is the system menu's Moy, the
  one the bar's system button draws, in the theme's icon set
  (`iconsets.moy`, one body for both), at 4 px a pixel.
- **In a window** Junior lays out in its content rect at any size down to
  the window's least (`junior.minimum`): the rail's tabs are as big as the
  height holds (52 to 88 px), and where the width holds the narrowest work
  area (528 px, Music's four chords and Hear) but not the game beside it,
  a Play tile stands in the game's column and Moy under it, without the
  bubble; Moy's hand points on the page all the same. Each page fits the work area's height: Paint's pixel shrinks to
  what it holds, and Music closes its gaps, then shortens its chords, beats
  and instruments together (`junior_music.fit`).

### The make-and-test loop

- **The frame runs the cart as edited**, on the level the Map has open.
  Tapping a level's thumbnail makes the frame play that level
  (`junior_map` plays level 2).
- **An edit restarts the current level from its start.** The frame shows
  the restart mark with the level's dots for a moment (`junior_map-undo`).
- **Keys go to the game once it is tapped or clicked.** The frame and the
  pill under it turn the play ink and say "game has the keys"
  (`junior_rules`). Until then the pill says "tap the game to play it",
  and under keys "↵ the game to play it", the key on the input in use. A
  tap anywhere in the editor, or Esc, gives the keys back.
- **The game is heard only while it has the keys** (owner, 2026-12-01).
  While the child works in Rules, Paint, Map or Music it plays on muted,
  restarts included; a tap on it brings its sound back. It is the shell's
  rule (`InputPolicy.sound`), for Junior's docked game alone: a game in a
  window of its own is heard whatever holds the keys. What the Music page
  plays (a touched chord, Hear, a ready sound) plays alone on its own
  session.
- **Play** is the game full screen from this level: its face is one
  picture, the play sign in the full-screen corners. Esc goes straight back
  to Junior, with no pause card, and Play says "Esc to go back" for a few
  seconds as it opens (a pad's says Start opens the menu; touch alone has
  no way out of a full-screen game, `docs/shell_ux_v1.md` §9).

### Keys and the pad

Junior is touch-first, but it honours a keyboard and a gamepad. Focus rings
and a hint strip appear after a key or pad press and go at the next touch
(`junior_rules-keys`). The strip stands along Junior's foot, under the work
area and the game's column, which give it their room. The focus moves as
Junior is drawn (`Junior._step`):
- the rail (the tabs, Undo, Redo) is a column: ↑ ↓ in it, → out of it onto
  the page beside it;
- the page is rows: Rules' whose rules, each strip tile by tile with its +
  last, then "+ rule"; Paint's tools and mirror, the sprite, the swatches;
  Map's level pages, the page; Music's chords and Hear, beats, drums and
  instruments; then the tray. ← → move within a row and ↑ ↓ between rows, to
  the stop nearest across;
- past a row's end, ← is the rail and → the game's column, the game over
  its Play, ↑ ↓ in it.

↵ (the pad's A) picks and Esc (B) goes back. A picker opens with the focus on
what is there now, keeps it, and gives it back to its tile, or to the strip's
+ after a new action, so ↵ again adds the next.

**Paint by keys.** On the picture the arrows move a
ringed pixel (the backdrop's is the pencil's width, and an arrow held goes
faster), ↵ uses the tool there and held draws along, one step of Undo, and
Esc (B) goes to the tool in use and back. M (Y) goes to the painted
picture's stamp, and a pad's X takes the next tool. A held arrow stops at
the picture's edge and a fresh press leaves it: up to the tools, right to the
colours, down to the drawers. Moy's hint is Y on the rail there, and a row
of the system menu. Where Moy has a hint to give, the strip names it on the more
key (M, the pad's Y), which follows it as a tap on Moy does and puts the
ring on the step.

### The tabs

- **Rules.** The page says whose rules these are: a tab a thing of the
  cart (the blob, the coin, the level itself), the open one wide with its
  rules' mark (with words on, "Blob's rules"). A thing's tab shows on the
  levels it stands on (its things there, or its picture's cells once its
  things were made cells), never on a level without it: a kind waiting in
  the Things drawer gets its tab where it is stamped (owner, 2026-12-02:
  the critter showed on every level). A strip a rule, read left to right:
  a "when" tile, an arrow, the action tiles, and a dashed +. A "+ rule"
  strip sits under the last rule. The tiles are 60 px, each in its kind's
  tint:
  - when: yellow;
  - move: blue;
  - sound: pink;
  - look: purple;
  - world: green (the level, and the score);
  - time: orange (wait and again, docs/junior_learning_2026-12.md §5).

  The blob is never an action tile: a rule on the blob's page acts on the
  blob. A rule belongs to a kind of thing, and a bump rule is on the page
  of the thing bumped (docs/junior_learning_2026-12.md §2.2). The starter's
  rules (the mockups predate the bump rules' move and gravity's strip):
  - on Moy's page: ← → held → walk that way (one rule for both directions,
    speed 2); A pressed → jump 3; always → fall 5 (gravity, 0 to 10);
  - on the coin's: Moy bumps me → score +1, the coin sound, the coin goes;
  - on the flag's: Moy bumps me → next level;
  - on the spikes': Moy bumps me → the sound, the level again.

  A bump trigger is the other thing's picture with a star at its corner.
  The always trigger is a round arrow; a page has as many always rows and
  "level starts" rows as the child makes (owner, 2026-12-01), each with as
  many actions as it lays out, and the always rows' actions run every frame
  after the page's other rules. The score is "+1" on
  the game's coin counter. The level's page holds "level starts → music
  on" (`junior_rules-words`). A number tile shows its count as dots, 0 as
  an empty ring.
- **When a rule fires.** A held-key trigger fires every frame the key is
  held, so walking is continuous. A pressed-key trigger fires once a press.
  A bump fires once as the touch begins. Always fires every frame.
  "Level starts" fires
  each time the level starts or restarts. A strip's actions run left to
  right in the same frame.
- **The picker** (`junior_rules-picker`). Tapping a + opens a panel under
  that strip, its notch at the +. It offers only the tiles legal there: a
  strip's + offers actions, and a trigger's slot or "+ rule" offers
  triggers. Its bin removes the tile it was opened from. A trigger's removes
  the rule, and is two cells with a little rule beside the bin; from a +
  there is nothing to remove and no bin (Undo brings either back). The picker is where tiles come from, so Rules
  has no tray.
- **More than fits slides** (`Junior._slide`). A rule longer than its strip
  slides past its trigger, between ‹ and › (a tap moves two tiles), with a
  thin mark under it of how much shows; so do the level's counters and a
  long row of whose rules. More rules than fit scroll up and down, by
  pixels, with the toolkit's bar beside them. A finger moves either and a
  flick coasts (`ui_scroll.ScrollRegion`); the keys bring the stop they are
  on into view, and an open picker its strip.
- **The number picker** (`junior_rules-number`) hangs under the edited
  strip, so the strip and its trigger stay in view. It shows the number big
  and ten cells of dots in two rows of five, each 64 px.
- **Paint.** Pencil, bucket and eraser at 80 px, the eraser last as on Map,
  and the mirror apart as a switch that shows on or off; on, its line runs
  down the sprite. The sprite is 8×8 at up to 36 px a pixel (as the
  height holds), a clear pixel the grey checker the Sprite tab shows
  (`view_host.sprite_cells`, one body for both), with 12 MOY64 swatches
  beside it and the Map's three drawers at the foot, whose stamps pick the
  picture painted (docs/junior_learning_2026-12.md §6.2). A drawer's dashed
  **+ new** makes an empty picture of its kind and opens it, one left empty
  before a new one, in the sheet's tiles from 32 to the map's last, 254; with
  every one taken it is dim. The **bin** at the row's end deletes the open
  picture: one that cells, things, rules or a counter use asks first, showing
  how many stand on the levels, with the keys on keep. It takes them all with
  it, in one undo step; the hero's leaves its stamp empty, with its rules. On
  Paint the Backdrop drawer's second stamp,
  after the sky, is **the backdrop picture**, a little landscape in a frame
  until something is painted, then the painting. Open, the page is the
  pencil in three sizes (a dot beside each shows its width), the bucket
  and the eraser, no mirror, and the game-sized picture over the sky at the
  biggest whole scale the page holds, 3× at most (2× on a 1024×600 desk),
  the swatches beside it.
- **Map.** Three level pages as thumbnails (each marked with its dots) and
  a dashed fourth whose picture is what a new level comes with: ground, the
  blob at its start and the flag; **show me**, an eye over its switch, at
  their end. The flag is the level's goal; the start is where the blob is
  placed. The page is a 24 px grid, its Backdrop faded, and at its foot
  are the three drawers (docs/junior_learning_2026-12.md §6.1): Ground
  (the brick with its firm edge), Backdrop (a faded cloud) and Things (a
  coin with its rule dot) as tabs over the open drawer's stamps, each in
  its kind's look, its dashed + new, and the eraser.
- **Music, as chords** (owner, 2026-11-30: "they should use chords for
  music, that should be simpler and sounds better").
  - Four chord tiles in one key, each in its own hue wherever it shows:
    C, F, G and Am (I, IV, V, vi), with Am picked. A touched chord
    sounds as the song plays it, two beats held.
  - **Hear** beside them plays the song; while it plays, the playhead's
    mark and ring move along the beats, an edit is heard when the song
    reaches its beat, and a touched chord is only picked.
  - An 8-beat strip, a chord a beat, and a drum row under it: none, boom
    (big dot) or tap (small dot).
  - Three instruments (piano, game, flute) and the drums' switch.
  - The song starts through the level's "level starts → music on" rule.
- **Sounds.** A rule's sound tile opens the picker (`junior_sounds`). It
  holds eight ready sounds as picture tiles that play when touched, the
  microphone's Record tile, and the cart's recordings in a row under them.
  - Record is greyed only on a host without a microphone
    (`junior_sounds-nomic`).
  - `junior_record` shows recording: the record button turned stop, the
    level as the voice comes in, the 2-second bar running out, and "REC".
    Hear, Keep and Again stay dim until the recording stops.
- **Undo and Redo.** Undo jumps to the tab its change was on and flashes
  what came back (`junior_map-undo`: a coin, after Undo from the Music
  tab). Redo sits under it, dim when there is nothing to redo.
- **Words.** With **Aa** on, every tile has its word under it
  (`junior_rules-words`). With it off, tapping and holding a tile shows its
  word (`junior_paint`: "mirror: on").
- **A grown-up's way to the code.** Junior shows no code (owner,
  2026-12-01; docs/junior_learning_2026-12.md §7).
  - **Grow** on the bar opens the cart in the full Editor, on Blocks with
    the rule last touched selected (the block of its tile last picked, as
    `jump(3, "a")` inside `if btnp("a"):`), or from Music on the Music tab with
    the song selected. (`junior_peek`, drawn before, shows the Peek code
    view Grow replaced.)
  - In the full Editor, a band offers **Back to Junior** while Junior can
    still read every line. Once it cannot, the band says why and offers the
    line (`junior_grown`). A grown cart keeps the band after a reboot: Grow
    marks its manifest `"editor": "grown"`.

### How Junior's music maps onto the engine

A chord sounds as one soft chord, as a pocket chord synth plays it (owner,
2026-12-01: the arpeggio was "too strong", and the sounds "too jarring").
- A beat is 4 steps at 6 steps a second (90 beats a minute), so the 8-beat
  strip is one 32-step sound (`_ME_STEPS_MAX`).
- **A chord is one chord step a step** (moy-spec SPEC.md 8.1, owner
  2026-12-01): its root an octave up, with its third and its fifth as the
  step's two intervals, between the F below middle C and the G above it,
  all three on one channel at the loudness of one note. A beat is shaped
  by the instrument (`junior_music.VOICE`): piano a soft organ pluck
  (volumes 3 3 2 2), game a square under dampen 2 (the same), flute a
  triangle swelling in (volume 2, effect 4). The last step fades out
  (effect 5) unless the next beat is the same chord, which it holds on
  into. The chords carry dampen (the sound's `filters`).
- **The drums are a second channel**: noise, a boom a low pitch at volume
  2 with the drop effect, a tap a high note at volume 1 fading.
- **The song** is one track of one row, `[chords, drums]`, looping, at
  the Tempo of a 32-step row (0.1875 rows a second, which the full Music
  editor words as 0.19, its faster and slower stepping to a whole number
  past it). It takes two of the four channels, so a game's `sfx()` round-robins the
  other two: a game sound never cuts the drums, and two game sounds at once
  both play.
- **An instrument tile** sets the chords' wave: piano is organ (5), game is
  square (0), flute is triangle (1). A new song is piano.
- A song Junior wrote before chord steps (2026-12-01) reads as its chords
  and drums: the one-voice arpeggio form, and the voiced form of three
  sounds a voice, `[low, mid, top, drums]`. Its next edit writes it as
  chord steps on its first sound, and the voices' other two sounds stay in
  the bank, unplayed.
- These are ordinary sounds and an ordinary track in the cart's bank, so
  the full Music editor opens them as they are.

### Ready sounds and recording

- **A ready sound** is a seed SFX that the picker copies into the cart's
  bank when picked: an ordinary sound that the full editor can change.
  They are soft by design: triangle and organ (noise for a hit and a
  boom), volume 3 at most, the last step fading out. Moy's Jump's coin,
  jump, hit and goal are the ready sounds, step for step.
- **A recording** is a sound of the cart's bank like the rest: `sfx(n)`
  plays it, and the full editor's Sounds list shows it as its waveform
  (#70).
- **The microphone.** `moybyte.mic` (`runtime/system/dev_mic.py`) answers
  PCM16 mono at `rate()` from its first `read`. It needs the `mic`
  permission, allows one holder at a time (`EBUSY` otherwise), and the shell
  shows the recording indicator while it is held. Each P4 has a `mic`
  resource in its board.toml, as do the T-Deck and the CoreS3; the Guition
  S3 and the two Zero boards have none.
- **Playing a clip.** The audio engine has a sample voice
  (`native/moy_audio/moy_aud.h`: `moy_aud_sample_load`, `_play` and
  `_free`; 32 clips, four sample channels a session beside the synth's
  four), which is what a recorded sound plays on.

### How Junior is built

- **A mode of the one Editor.** Junior is the desk Editor's workspace
  `junior` (`runtime/editors/editor_panes.py`), as the theme mode is one;
  its head lends the bar Words and Grow (`runtime/editors/editor_ui.py`),
  and `runtime/editors/junior.py` draws and drives the rest. A 320×240
  board opens a Junior cart in the full Editor.
- **Rules is the Blocks tab's program seen as strips**
  (`runtime/editors/junior_rules.py`): an edit is a Blocks undo step, saved
  at once, and the frame's playtest starts again. A thing's page is its
  `on_update` (and its `on_start` scripts, each a "level starts" row); the
  level's page is the program's own scripts. A bump trigger is the
  `actor_bumps` block ("bumps TAG?"), true on the frame a touch begins; an
  always row is an `always` block, whose body runs where it stands, and a
  new one goes in after the page's other always rows. A pressed or held
  button's word is the input in use's own keycap (`Junior.keys_word`, over
  the shell's hint actions), never a written letter.
- **The hero is the Junior field's** (`"junior": {"hero": ...}` in the
  manifest, `Junior.hero`): the thing the Map's start, a new level and
  Paint's first picture are, and the one page with no solid switch.
- **A solid switch** stands at the top of every other thing's page: the
  picture's flag 0, one of Junior's undo steps (`JuniorKinds.set_solid`).
  The starter's body reads it through the Blocks tab's `solid at` and `top
  of solid` blocks (a map cell or a thing whose picture has the flag), and
  its `ride step` and `stand` blocks carry and push the hero (blocks.py's
  solid helpers). **move** is the `actor_move` block: a way and a speed,
  turning at Ground, a solid thing of another kind and the level's screen.
- **A sound tile on the starter** calls its `sound(n)` proc, which plays
  the sound and tells the coin door one played; on a cart without that
  proc it is the plain `sfx` block.
- **The starter's bare `body()` is hidden.** A bare call with no arguments
  at the top of an `on_update` is the thing's body (the ground, the walls,
  the level's ceiling): kept in its place, never a strip, and no bar to
  Back to Junior. A new rule goes in before the always strip and the body.
- **Gravity is a rule.** Moy's "always → fall 5" calls the starter's
  `fall(n)`, which sets the frame's pull; the body applies it and clears
  it, so with no fall action there is no pull. The jump's speed is fixed,
  so its height scales with the pull. A hero buried in Ground as the level
  starts is lifted to the first free cell above it.
- **A level is a scene and a screen of the one map**
  (`runtime/editors/junior_map.py`). Level n is the scene `level<n+1>`,
  whose actors (its Moy, the start; its flag, the goal; its coins and
  spikes) stand in the map's nth canvas-sized screen, as many to a row of
  screens as the 128-cell map holds (`JuniorMap.origin`). The starter restarts a
  level by going to its scene again (`load_scene` starts the world
  afresh, so the coins come back) and goes on while the next level's scene
  has actors, so a level added on the Map is reachable.
- **The level the frame plays** is Junior's: the run starts on it through
  the cart's `cfg("level")` for that run only (`Player.config_over`), which
  the starter reads as `setting "level"`; the game's own `level` moving on
  moves Junior's. A thumbnail's tap sets it and restarts the run; every
  edit restarts it. The engine has no notion of a level.
- **The kinds** (`runtime/editors/junior_kinds.py`) name what the cart
  already is: a map tile's picture with flag 0 is Ground, without it
  Backdrop, and a scene's actors are Things, a kind a tag. A stamp dragged
  onto another drawer's tab (or, with keys, A held on it) moves its
  picture there everywhere it is used, as one step of Junior's Undo: the
  flag flips, or every cell of it becomes a thing of a new kind `t<tile>`,
  or every thing of a kind becomes a cell, its object keeping the picture
  (`"tile"`) for its rules' page, which shows it dashed while no thing of
  the kind is placed. The move snapshots the flags, the map's cells and the
  scenes, and Undo puts them back in place, so the cores' own steps before
  it stay true. The hero is never moved out of Things. The Backdrop
  drawer's first stamp is the sky, the colour of the level's `cls`, which
  a tap steps through six. **Show me** lays the kinds over the page:
  Ground hatched inside its firm edges, Backdrop's dotted outline, and
  every thing ringed with its rule dot, a solid one hatched inside its
  ring; a solid thing's stamp wears Ground's firm edge.
- **Moy's hints and the stars** (`runtime/editors/junior_hints.py`) read
  the run Junior hosts, never the cart: the program's `level`, the hero's
  actor in the run's world (`WorldRun.each`) and the game's held keys.
  The challenges are the Junior field's; the bubble beside the corner Moy
  draws a hint's pictures, whose page first, and the hand points at the
  next of Junior's own targets on its path, a step on a page only while
  that page is open. A tap on the bubble or on Moy follows the hint
  (`Junior.follow_hint`): it opens the page the hint's step is on. A level's star is kept in the
  console's settings (`junior_stars`), and the last one sends the Game
  Maker badge.
- **Map** edits through the full Editor's cores: a tile stamp or the
  eraser on a tile is a `MapEditor` stroke, a thing's stamp a `SceneEditor`
  placement on the level's scene (Moy's stamp moves the level's one start).
  The page is a 24 px grid a drag pans; under the keys a ring is the cell
  ↵ stamps on, which the arrows move, held ones running to the level's edge
  (a fresh press there moves the focus on). Wider and narrower beside the
  page set the level's width, the cart's setting `screens<n>`; the first
  width moves the level to its home under the one-screen levels
  (`JuniorMap.home`, docs/junior_learning_2026-12.md §6.1). A new level, a
  level taken away and a width are undo steps of Junior's, each the level
  before and after (`JuniorMap.add_level`, `drop_level`, `widen`). The map
  grown for one keeps its own steps, each cell they name where it stands
  in the wider map (`MapEditor.grow`).
- **Paint** (`runtime/editors/junior_paint.py`) paints through a
  `PaintEditor` of its own over the cart's sheet: a stroke or a fill is
  one of its steps. Its drawers are the Map's: a stamp picks the picture
  (a kind's is the one its things wear), and a move or the sky there is
  the same step. The backdrop picture is the cart's paint image
  `images/backdrop.moyimg`, painted through a `paint_doc.PaintDocument`
  (a stroke or a fill one of its undo steps, and one of Junior's); colour
  0 is its clear, as a sprite's is, so the eraser paints 0 and the game's
  see-through black shows the sky there. Each stroke hands the picture to
  the run's images and restarts the level; the image is written at the
  page's commit. The starter's drawing code draws it after the sky and
  before the camera and the map (the block `draw_image`, at half the
  camera's x, which draws nothing where the cart has no such image), so it
  stands still on a one-screen level and scrolls at half speed on a wide
  one; the starter ships none.
- **Music** (`runtime/editors/junior_music.py`) reads and writes the song
  of "How Junior's music maps onto the engine" through a `MusicEditor` of
  its own over the live bank, each change one of its steps (`change`). The
  track is the one the level's "level starts → music on" rule plays; where
  that rule is gone, the page's rule strip offers it back. A track of
  another form is the full editor's: the page says so and leads there.
- **Sounds.** A sound tile opens the Sounds picker. A ready sound already
  in the bank step for step is taken as it is, else appended (a Music
  step); a kept recording is `MusicEditor.add_clip`'s clip.
- **Undo** walks the Rules', the Map's, the Paint's and the Music's steps
  in the order they were made and lands on the tab (and the level, the
  thing) of each. Each page keeps its own editor core, so the full
  Editor's commits, which clear their tab's history, never cut Junior's.
- **A number tile** opens the number picker, whose bin removes the tile
  ("reaches n", a trigger's, the rule); any other tile opens the picker of
  what may replace it, with the bin. A
  speed or a jump picks from 1 to 10: the starter's procs name the range
  (`"picks"` on a `proc_def`), which the Blocks tab's picker takes too.
- **Play** moves the frame's game into a window of its own, full screen,
  as the pause card's Play in a window does.
- **Grow** writes the manifest's field `"grown"` and lands where Junior
  was (`Junior.grown_at`). The full Editor's band offers Back to Junior for
  a grown cart in any session, and for a cart left this session by a grey
  tile's way out (or the Music page's, for a song of another form), which
  leaves the field `"junior"`.

### What did not survive contact with the theme

- **"A maximised window with the shell bar".** A maximised Editor on the
  desk is the WM's full screen, and its strip stands where the bar was. So
  Junior has the strip (title and window buttons), with no clock and no
  status items.
- **The concepts' cream ground and cartoon chrome.** The ground, rail,
  panes and trays are Moy Night's (or Moy Day's) surfaces, edges and
  selection plate. The colour lives in the tiles:
  - on Moy Night, a dark tint of the kind's hue with the hue as its edge;
  - on Moy Day, a pastel with a deep edge.
- **Big pictures.** The triggers' and actions' tiles, the rail's tabs,
  the pickers' bin, "show me", the add slot's plus, the "then" arrow and
  the level's page tab are Junior's pictures in colour, the chunky family
  (owner's pick, 2026-12-01): pixel art on a 24-cell grid drawn 2 px a
  cell, its 24 px marks 1 px a cell (`native/moy_ui/icons/junior/junior_art.py`,
  baked into `junior.moyjr` by `tools/make_icons.py`, drawn by
  `runtime/editors/junior_pics.py`). Their theme cells (the tile's edge,
  the ink, the touch pad's roles) resolve as they draw. An action's figure
  is the page's own thing, the cart's sprite. A button trigger wears the
  control of the input in use (`ui_draw.input_kind`): the touch pad's
  flat button, pressed, and its stick; a gamepad's button and d-pad; a key
  cap with the key the hints name for it (`ui_draw.game_key`). A press is a
  finger from below on the control; a hold is the control pushed, two
  chevrons the way it goes, on the side it points. The drawer tabs are the
  cart's own tiles: the hero on a slab of Ground, a framed Backdrop, three
  Things. The tools, Play, the recorder's marks and Moy's hand are the
  default icon set's line art drawn at 48 px in one ink
  (`tools/make_icons.py`'s JUNIOR, `junior-48.fnt`, with the full-screen
  play and a hand drawn for it in `native/moy_ui/icons/junior/`). Junior
  draws at one unit, so those sizes are every size it draws; its small
  marks are the theme's icons at their own sizes. The number picker's numeral is the font grown
  5×. The things' pictures (blob, coin, brick, flag, spikes) are the cart's
  sprites, the same pictures the live game shows; the drum and the sprout
  are 8×8 pixel art the tool draws.
- **The game** is the spec's 320×240, not the concepts' 400×300.
- **Music** is chords, not the note grid (the owner's change).

## Toolkit and shell changes the build must make

- **A picture tile part:** a tile in a kind's tint with a picture at 48 to
  64 px, and the icon set or a sprite sheet at that size, with a hand.
- **A full-screen window that keeps the shell bar**, if Junior is to have
  it.
- **The note grid placed over a song's rows**, with ghost notes and the
  rows' spans, and zoomed to one row under touch. `NoteGrid` today takes a
  sound's page.
- **The slot picture** (a sound's notes in a lane's ink), the loop's bar
  and handle, and a clip's waveform, all drawn by the tool.

## The files

| file | what it shows |
|---|---|
| `today_*.png` | today's Music tab: the handheld Sound view (the note grid) and Song view, the desk's Sound workspace and its Song pane grown |
| `*_music_desk-song` | the song: four lanes over the song-wide grid, row 5's Lead selected and its six other slots linked, "Lead ×7", Make a copy, "back to 1" and "+ row" |
| `moy-dark_music_desk-song-bass` | the same rows with the Bass lane's slot selected: the bass solid, the lead and the arpeggio ghosts |
| `moy-dark_music_desk-ask` | the once-only ask on the first edit of a shared sound: All 7 or Just this one |
| `moy-dark_music_desk-copied` | after Make a copy: "Lead 2" selected and flashed in Sounds and on its slot, its own sound |
| `moy-dark_music_desk-menu` | three slots of lane 1 selected and the slot menu open |
| `moy-dark_music_desk-empty` | an empty song: one row, a sound dragged from Sounds onto lane 1's slot |
| `moy-dark_music_desk-touch` | under touch: the grid zoomed to the slot's row, no Vol and FX lanes |
| `moy-dark_music_desk-sound` | Jump, a sound only the game plays, alone in neutral ink, warning that the song leaves it no channel at rows 4–7 |
| `*_music_desk-loop` | Wind, a looping sound: the loop's bar from step 5 with its handle focused, then the looped steps again |
| `*_music_handheld-song` | the T-Deck's 2026-12-01 layout, which `docs/design/tdeck_music_ux_2026-12.md` replaced on 2026-12-23: lane 2's slot chips and "row 5/12", the step's row, one page of the grid, the lane's keys in the hints |
| `moy-dark_music_handheld-ask` | the once-only ask on the T-Deck |
| `moy-dark_music_handheld-sound`, `moy-dark_music_handheld-loop` | a sound alone on the T-Deck, and its loop's row focused |
| `*_junior_rules` | the blob's rules, the game with the keys, Play from level 1 |
| `moy-dark_junior_rules-picker` | a strip's + open: the legal actions |
| `moy-dark_junior_rules-number` | the number picker under the jump strip |
| `moy-dark_junior_rules-keys` | after a key press: the focus ring on the jump tile and the hint strip |
| `moy-dark_junior_rules-words` | Aa on: the level's rules page with "level starts → music on" |
| `moy-dark_junior_peek`, `moy-dark_junior_grown` | Peek code as it was before Grow replaced it (the coin rule's `if` lit, the grow tile); the full Editor saying why Back to Junior is off |
| `moy-dark_junior_paint` | Paint with the mirror on, held to show its word |
| `moy-dark_junior_map`, `moy-dark_junior_map-undo` | Map on level 2, the frame playing it; Undo landing on Map, the coin flashed and the level restarted |
| `*_junior_music` | Music as chords: Am sounding, Hear on with its playhead, the drum row, three instruments |
| `moy-dark_junior_sounds`, `moy-dark_junior_sounds-nomic`, `moy-dark_junior_record` | the sound picker with Record, on a host without a microphone, and recording |
