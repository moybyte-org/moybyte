# Editor mockups (2026-12-01)

Two designs for the Editor, neither of them built yet:
- **The full Music editor**: the Editor's Music tab for authors, with the
  engine's four channels, an effect column and loop editing (#47; tracker
  #13).
- **Editor Junior**: the Editor's mode for young children on the P4s'
  1024×600 desk. A cart enters it through its manifest's
  `"moybyte": {"editor": "junior"}`. It has picture tabs (Rules, Paint, Map
  and Music), the live game beside them, and Moy.

**Every file is an engine render.** `experiments/editor_mockups/editor_mockups.py`
opens the real Editor on Star Catcher on the shell-goldens workstation
(`tests/test_shell_goldens.py`), at the board's real size, in Moy Night
(`moy-dark_*`) and, for some scenes, Moy Day (`moy-light_*`). The desk's
Editor is full screen and the handheld's is on its Music tab. The tool then
draws the page under the Editor's head with the toolkit's parts: `ui_draw`'s
buttons, chips, labels and hints, the theme's icon set, its fonts and its
colour roles. The head itself is the shell's own. The `today_*` files are
the Editor as it is, nothing drawn over it, rendered by look_shots'
renderer (`tools/look_shots.py`) from branch `musicgrid` at 6f6227ab0.

To draw them again, run `.venv/bin/python experiments/editor_mockups/editor_mockups.py OUT [FILTER ...]`.
A 320×240 file also has an `@3x` copy, scaled nearest.

The Music mockups (`docs/media/music_2026-11/`) drew with the immediate UI
verbs. Those verbs left every tier in 476472989, so this tool draws with the
parts the UI tree's engine draws with, over the glass after the frame settles.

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
  wiki pages, and the forum thread
  [using the music editor](https://itch.io/t/1018867/using-the-music-editor).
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
- **The arrangement, at the top.** It has four lanes, one a channel, each
  numbered in its channel's ink. A slot a row of the song, and a slot's
  picture is its sound's notes in that ink. The ruler numbers the rows. The
  song's loop is a line under the ruler, and the rows the grid below shows
  are on the value plate.
- **Sounds, on the left.** Each row shows the sound's number, its name, its
  notes' picture in its wave's ink, and how many slots play it ("7×"). A
  sound only the game plays says "game".
- **The grid, at the bottom.** It is one note grid across the rows the
  ruler marks, a column a step, each row's span ruled and named.
  - The selected slot's channel is solid and the other channels are ghosts
    at a quarter of their ink. A note out of view is a bar at the edge it
    passed.
  - The selected slot's span is on the plate. Every slot of the same sound
    is drawn solid, since editing one edits them all.
  - The grid is `note_grid.NoteGrid` (branch `musicgrid`), drawn here as it
    draws. It is placed over the song's rows instead of a sound's page.
- **The step's row, over the grid.** It holds the wave brush, the volume,
  and the effects as chips with their marks. The Vol and FX lanes under the
  grid show every step's volume and effect, as a piano roll's velocity lane
  does.
- **A shared sound says so.** The pane's head names the sound and how many
  slots play it, and offers **Make a copy**, which gives this slot a sound
  of its own.
- **A sound alone.** Picking a sound that no slot plays (the game's Jump,
  Coin or Wind) dims the lanes and puts that sound's steps in the grid, in
  its wave's ink. This is what remains of today's separate Sound view. Its
  head has the sound's speed, Hear, and **Into a slot**.
- **Loops.** A looping sound carries its loop over its steps: an accent
  bar from the loop's start to its end, and a handle at the start that is
  a focus stop of its own (← → move it, Enter turns the loop off). After
  the end, the grid shows the looped steps again as ghosts ("then again").
- **The T-Deck (320×240).**
  - The arrangement is one lane of slot chips beside its channel's number.
  - The grid is one page: the slot's 8 steps over an octave.
  - The step's row is its note, its wave, its volume and its effect.
  - A sound alone puts the sounds in a row of chips in place of the lane.
  - On a loop, the step's row becomes the loop's row ("Loops from step 5",
    with the value row's chevron). Its strip reads "← → Start, ↵ Loop off,
    K Back".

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
  ("N slots play it", the linked slots' edges) and offers a copy, instead
  of silently changing other slots.
- PICO-8's loop start and end are numbers in a header. Here the loop is a
  bar over the steps it repeats, and what repeats is drawn.
- Colour means channel in the song (a lane, its slots, its notes). A wave
  keeps its colour on its swatch, in the sounds list and on a sound drawn
  alone.

**Where the model decides** (`runtime/run/audio.py`, `docs/moy_cart_api.md`):
- A row lasts one tick of the song's clock (`speed` rows a second, or its
  `row_secs`), and a slot's sound plays at its own speed within that. The
  mock's sounds hold exactly the 8 steps a row hears. The build veils the
  steps a row cuts off, as `NoteGrid` veils the steps past a sound's end.
- A song loops whole (`loop`). PICO-8's loop-start flag would need a track
  `loop_start`, which is a SPEC change in moy-spec, so the mock draws only
  the loop the model has.
- Music claims channels from the top, and `sfx()` gets the channels it
  leaves free. A song that fills all four lanes leaves the game none. The
  build can say so on the fourth lane.

## Editor Junior

The approved layout (2026-11-30) is drawn in the theme:
- The full-screen Editor's strip keeps the cart's title and the window's
  buttons, without the workspace row.
- A 112 px rail holds four 88 px picture tabs (the open one on the
  selection plate) and Undo at its foot.
- The 548 px work area is between the rail and the game.
- The live game is at 320×240 in a frame on the right, with Play under it
  as the primary button.
- Moy is in the corner, with a bubble whose hint is pictures only.

Junior is touch-first, so it wears no focus rings and no hint strip (the
grammar's "under touch").

- **Rules.** A strip a rule, read left to right: a "when" tile, an arrow,
  the action tiles, and a dashed + slot. The tiles are 72 px, each in its
  kind's tint:
  - when: yellow;
  - move: blue;
  - sound: pink;
  - look: purple;
  - world: green.

  A number tile shows its count as dots. The fourth rule is "touch the goal
  → next level". A tray of six tiles sits under the strips.
  `junior_rules-number` shows the 1–10 dot picker open from the 3.
- **Paint.** Pencil, bucket, eraser and mirror at 80 px. The sprite is
  8×8 at 36 px a pixel, with 12 MOY64 swatches beside it and the cart's six
  things in a tray.
- **Map.** Three level pages as thumbnails (each marked with its dots) and
  a dashed fourth. The page is a 32 px grid, and the stamp tray holds
  ground, grass, coin, spikes, goal, start flag and eraser.
- **Music, as chords** (owner, 2026-11-30: "they should use chords for
  music, that should be simpler and sounds better").
  - Four chord tiles in one key, each in its own hue wherever it shows:
    C, F, G and Am (I, IV, V, vi), with Am picked.
  - An 8-beat strip, a chord a beat; the beat under the finger is
    underlined.
  - A drum row under it: none, boom (big dot) or tap (small dot).
  - Three instruments (piano, game, flute) and the drums' on tile.
- **Sounds.** A rule's sound tile opens the picker (`junior_sounds`). It
  holds eight ready sounds as picture tiles that play when touched (jump,
  coin, star, hit, door, drum, love, flag), and the microphone's tile. The
  recordings sit in a row under them.
  - `junior_sounds-nomic` shows the microphone's tile veiled and struck
    through.
  - `junior_record` shows recording: the record button turned stop, the
    level as the voice comes in, the 2-second bar running out, and "REC".
    Hear, Keep and Again stay dim until the recording stops.

### How Junior's music maps onto the engine

- A beat is 4 steps, so the 8-beat strip is one 32-step sound a voice
  (`_ME_STEPS_MAX`).
- **The chord is one channel.** It plays the chord's notes as a group of
  four steps (root, third, fifth, octave) with effect 6, the fast
  arpeggio, which "cycles the step's group of four" (libmoy). That is the
  chiptune chord: a whole triad on one voice.
- **The bass is a second channel**: triangle, the chord's root an octave
  down, one note a beat.
- **The drums are a third channel**: noise. A boom is a low pitch at
  volume 7 with the drop effect; a tap is a high, short note.
- **The song** is one track of one row, `[chord, bass, drums, -1]`,
  looping. Music claims channels 3 to 1, which leaves channel 0 to the
  game's `sfx()`. Block triads on three channels plus drums would leave the
  game no channel for its coin and jump sounds.
- **An instrument tile** sets the chord voice's wave: piano is organ (5),
  game is square (0), flute is triangle (1).
- These are ordinary sounds and an ordinary track in the cart's bank, so
  the full Music editor opens them as they are.

### Ready sounds and recording

- **A ready sound** is a seed SFX that the picker copies into the cart's
  bank when picked: an ordinary sound that the full editor can change.
- **Recording.** `moybyte.mic` (`runtime/system/dev_mic.py`) answers PCM16
  mono at `rate()` from its first `read`. It needs the `mic` permission,
  allows one holder at a time (`EBUSY` otherwise), and the shell shows the
  recording indicator while it is held.
  - Each P4 has a `mic` resource in its board.toml, as do the T-Deck and the
    CoreS3. The Guition S3 and the two Zero boards have none.
  - Junior runs on the P4s only, so its tile goes grey there when another
    process holds the microphone or the image has no audio.
- **Playing a clip.** The audio engine already has a sample voice
  (`native/moy_audio/moy_aud.h`: `moy_aud_sample_load`, `_play` and
  `_free`; 32 clips, four sample channels a session beside the synth's
  four). No cart verb reaches it, and a cart has no place for a clip. That
  is #8: clips in numbered slots and a verb to play one. It is a cart API
  change, so it goes to moy-spec. Until #8 lands, a recorded tile has
  nothing to play from.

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
- **Big pictures.** The icon set's masks stop at 24 px, so the rail's and
  tools' icons are those masks grown 2× (Play's 3×), nearest. The tiles'
  pictures (blob, coin, brick, goal, spikes, flag, drum, mic) are 8×8 pixel
  art the tool draws, the same pictures the live game shows. The build
  needs picture art at tile size; the toolkit has no picture-tile part.
- **Play.** The primary button's fill is the same lavender as the selected
  tab, so the open tab and Play read alike. A kid's Play may want the play
  ink (`play`, MOY64 green) instead.
- **The game** is the spec's 320×240, not the concepts' 400×300.
- **Undo** has no Redo beside it.
- **Music** is chords, not the note grid (the owner's change).

## Toolkit and shell changes the build must make

- **A picture tile part:** a tile in a kind's tint with a picture at 48 to
  64 px, and the icon set or a sprite sheet at that size.
- **A full-screen window that keeps the shell bar**, if Junior is to have
  it.
- **The note grid placed over a song's rows**, with ghost notes and the
  rows' spans. `NoteGrid` today takes a sound's page.
- **The slot picture** (a sound's notes in a lane's ink) and the loop's bar
  and handle, both drawn by the tool.
- **A cart verb for a recorded clip, and storage for clips** (#8).

## The files

| file | what it shows |
|---|---|
| `today_*.png` | today's Music tab: the handheld Sound view (the note grid) and Song view, the desk's Sound workspace and its Song pane grown |
| `*_music_desk-song` | the song: four lanes of slots over the song-wide grid, slot 5's Lead selected, its six other slots linked, "Shared: 7 slots play it", Make a copy |
| `moy-dark_music_desk-song-bass` | the same rows with the Bass lane's slot selected: the bass solid, the lead and the arpeggio ghosts |
| `moy-dark_music_desk-sound` | Jump, a sound only the game plays, alone: the lanes dimmed, its steps in its wave's ink, Into a slot |
| `*_music_desk-loop` | Wind, a looping sound: the loop's bar from step 5 with its handle focused, then the looped steps again |
| `*_music_handheld-song` | the T-Deck: one lane's slot chips, the step's row, one page of the grid with the other lanes' ghosts |
| `moy-dark_music_handheld-sound`, `moy-dark_music_handheld-loop` | a sound alone on the T-Deck, and its loop's row focused |
| `*_junior_rules`, `moy-dark_junior_rules-number` | Junior's Rules, and the 1–10 picker |
| `moy-dark_junior_paint`, `moy-dark_junior_map` | Paint and Map |
| `*_junior_music` | Music as chords: four chords, eight beats, the drum row, three instruments |
| `moy-dark_junior_sounds`, `moy-dark_junior_sounds-nomic`, `moy-dark_junior_record` | the sound picker with the microphone, without one, and recording |
