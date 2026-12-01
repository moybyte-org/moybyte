# Learning in Editor Junior (2026-12)

**Written:** 2026-12-01, after the owner first tried Junior and agreed this
shape the same day, and revised that day with the owner's answers (one cart;
no code in Junior). It designs how Junior teaches: the model a child builds
games in (three kinds of tile, things with rules, gravity as a rule), Moy's
Jump as the one cart a child plays first and then finishes (a whole first
level, then five levels that each want one idea), Moy's hints when a child is
stuck, what Rules, Map and Paint gain for it, and Grow as the only way to the
code.

It stands on Junior's signed-off design (`docs/media/editor_2026-12/README.md`,
"Editor Junior": the tabs, the make-and-test loop, how Junior is built), on
the first-run design of #28 (its first make and Moy's picture hints), and on
the cart API (`docs/moy_cart_api.md`). §1–§9 are the design, §10 walks it as
four people and lists what that walk changed (folded into §1–§9), and §11 holds
the questions only the owner can answer: the answered ones with the owner's
decision, the open ones with the recommendation the design assumes.

---

## 1. What binds it

**The owner's (2026-12-01):**
- **Guidance by challenges, with no teacher.** A child is alone with the
  console. Moy guides with picture hints that are light and skippable, and
  nothing is ever locked or greyed. A fix counts however the child makes it:
  the level becomes beatable, and there is no single right answer.
- **The starter is unfinished.** Each level is impossible until one idea is
  added: an event, a number, an event with an action, a condition, what comes
  next, a repeat. Then a free level. Each level can be skipped from Map.
  Finishing earns an achievement and a "you made a game" moment. (Since the
  starter is also the first game a child plays, this design ships its
  Level 1 whole and makes the event the one idea a child is shown rather
  than adds: §3.1, Q10.)
- **Gravity is a visible rule:** "always → fall (n)", which a child can change.
- **Three kinds of tile:** Ground, Backdrop and Things, each with its own
  drawer and its own look in Map, a "show me" overlay, and a kind that changes
  when a picture moves to another drawer.
- **A backdrop:** a picture in Paint behind the level, Backdrop tiles in Map,
  and a one-tap sky colour.
- **Coding beyond the platformer:** rules on any thing, counters as pictures,
  "wait" and "again", a second starter of another kind, and a bridge to the
  full Editor.

**The owner's answers (2026-12-01, the same day, §11):**
- **One cart.** There is no separate starter beside Moy's Jump: Moy's Jump
  itself is the unfinished starter, the cart a child plays first and
  finishes.
- **No code view in Junior.** "Not sure it's useful to show a kid who can't
  read the code, I would keep it separate." The code is the full Editor's,
  reached by Grow (§7).

**Inherited:** the first-run design's hint style (a picture bubble with no
scrim that takes no input, #28); the kids desk's "nothing is locked" (#86);
"one cart, every tier" (CLAUDE.md); and the rule that a Moybyte-side feature
goes in a Moybyte-side field, not in moy-spec's verb table.

**The rules this design adds:**
- **L1. The game is a plain game.** Hints, stars and progress are Junior's:
  the editor watches the run it hosts. The cart carries the levels, the
  rules and a short description of each challenge, and plays the same in
  Play, on another console, or after Grow.
- **L2. A hint picks; it never grades.** Junior may read the program to choose
  which hint to show, but never to decide whether a level is fixed. A level
  is fixed when Moy gets through it.
- **L3. Every rule belongs to a kind of thing.** All coins obey the coin's
  rules, and a new coin stamped on the Map obeys them too.
- **L4. No new cart verbs.** Everything here compiles to verbs the cart API
  already has (§8).

---

## 2. The model

### 2.1 Three kinds of tile

| kind | what it is in the game | in the cart | its look in Map |
|---|---|---|---|
| **Ground** | solid: Moy stands on it and walks into it; no rule needed | a map tile whose picture has flag 0 (solid) set | a firm dark edge round the picture |
| **Backdrop** | behind everything; Moy passes through | a map tile whose picture has flag 0 clear | faded (dithered to half), no edge |
| **Things** | pass through; Moy BUMPING one sets off its rules | an actor of a scene, its tag the kind of thing | a small rule dot in the corner: filled when its kind has rules, hollow when it has none |

The cart already works this way: Moy's Jump's terrain is flag 0, its clouds
and bushes are flagless map tiles, and its coins, spikes and flag are
actors. The kinds name what is there.

- **A picture's kind is where it is used.** A picture worn by a thing is in
  Things; any other picture is Ground or Backdrop by its flag. A picture
  that is both a thing and map cells shows in Things and in its tile drawer.
- **A drawer move changes the kind, everywhere the picture is used,** as one
  undo step:
  - Ground ↔ Backdrop flips the picture's flag 0, so every cell drawn with it
    turns solid or passable.
  - Ground or Backdrop → Things turns every cell of that picture, on every
    level, into a thing at that cell, of a new kind (its tag is the
    picture's, `t<tile>`), with an empty page in Rules.
  - Things → Ground or Backdrop turns every thing of that kind into a cell
    where it stood. Its rules stay on its page, which shows the kind's
    picture with a dashed outline while no thing of the kind is placed; moving
    it back brings them alive again.

  None of these is an error. The game restarts, and the child sees what
  changed.

### 2.2 Things and their rules

- **A thing's page holds the rules of its kind** (L3). The starter moves the
  bump rules onto the thing that is bumped: "Moy bumps me → score +1, goes" is
  on the coin's page, not Moy's. A rule written the other way round, on Moy's
  page, works just as well.
- **A bump fires once, as the touch begins,** as the Junior README's contact
  trigger does. It compiles to the edge of `touching` (§8.1), not to the
  overlap, so "Moy bumps me → score +1" on a thing that stays adds one, not
  one a frame.
- **Rules on any thing.** A thing's page offers the keys, a bump by each other
  kind of thing, "always" and "level starts", and the actions that make sense
  for a thing (§5). Walk, jump and fall are the hero's (§2.3).

### 2.3 The hero, and gravity as a rule

The hero is the thing the player steers: Moy in the starter, named by the
cart's Junior field (§8.3). The hero has a **body**, the starter's hidden
proc that moves it, stops it at Ground, takes it to the next level at the
open right edge of a level, and starts the level again when it falls out
of the bottom. The body is the only rule kept out of sight, as the bare
`fall()` is today.

Gravity comes out of the body as a rule on Moy's page:

> always → fall ●●●●● (5)

- `fall(n)` sets this frame's pull and the body applies it. Without a fall
  action there is no pull: deleting the rule is gravity 0.
- **The number is 0 to 10, and 5 is the starter's** (the pull Moy's Jump has
  today). The jump's height scales with it, so "jump 3" clears 3½ tiles at 5,
  two and a half times that at 2 (moon jumps), and less than 2 at 10.
- **The level has a ceiling.** The body stops the hero at the level's top
  edge, so gravity 0 or a huge jump floats Moy along the top rather than off
  the screen for good.
- **A hero buried in Ground is lifted** to the first free cell above it when
  the level starts, and stands on the top row when the column is solid to the
  top.

### 2.4 Counters (later, phase 5)

A counter is a number the game keeps, shown as a picture: the coins (the
starter's score) and the hearts (lives).
- **On the level's page,** a row of counter tiles: each its picture, its
  starting number in dots, and how it shows in the game: its picture and a
  number, or the picture once for each (hearts, up to ten).
- **In rules,** "counter +n" and "counter −n" actions, and a trigger "when the
  counter reaches n" (the condition tile of §5).
- **In the game,** the counters are drawn in the top corner by a part of the
  hidden drawing code that Junior writes from the counters' row.

Moy's Jump needs only the score it has today, drawn as it is.

---

## 3. Moy's Jump, the unfinished starter

### 3.1 What it is

- **Moy's Jump is the starter** (`system_carts/moybyte.moys_jump.moy`; one
  cart, owner 2026-12-01): the game a child plays first and the game they
  finish. It is seeded where it is today, on every board, because it is
  #28's first play everywhere. Its manifest opens it in Junior; Games lists
  it to play, and Make lists it first among the Junior starters. Picking it
  in Make makes the child's own copy (#28's R6), and the built-in stays as
  it shipped.
- **Its description,** which a grown-up reads on its card in Games and in
  Make: "An unfinished game. Level 1 plays; each level after it is missing
  one rule: help Moy finish it."
- **It is built on the model** (§2): gravity on Moy's page, bumps on the
  things' pages.
- **Level 1 is whole** (Q10). It is the first play, where no hint reaches
  (rule L1), so it is a complete level: walk, jump, two gaps. The five levels after
  it each lack one idea; those five are the challenges and earn the stars.
- **On a board without Junior** (the handhelds, whose first make is the full
  Editor) the cart plays the same. Its levels are fixed in the full Editor's
  Blocks tab, with no hints and no stars, or in the browser console's Junior
  (Q11).
- The game is 160×120, each level one screen (20×15 cells), so the camera
  steps a screen per level and no level scrolls.

### 3.2 One new thing a level

Level 1 brings the jump and lacks nothing. Each level after it brings exactly
one new thing, and the new thing is what is missing. A level is left two
ways: through its open right edge (L1 to L4, and the free level), or by the
flag once the flag has a rule (L5 and L6, whose right edge is a wall).

L3 and L4 are not physically blocked by what they lack: a silent coin or a
harmless spike does not stop Moy. Each ends at a **wall with a door**, a
thing whose face shows the missing idea, and the door opens when the game
sees that idea work. The door is the starter's own, in its hidden code. A
child may open it another way (erase it on the Map, or give it "Moy bumps me
→ goes"); that counts (§1).

Legend for the maps below, the bottom rows of each 20-cell level: `.` air,
`=` grass and `#` earth or brick (Ground), `M` Moy's start, `o` coin, `^`
spikes, `D` door, `F` flag, `c` the cloud, `k` the keys drawn on the
ground (Backdrop), `>` the open right edge.

### 3.3 Level 1: an event, shown

```
11  ....................
12  .Mk.................>
13  ======..=====..=====
14  ######..#####..#####
```

- **Whole:** Moy's page has "← → held → walk ●●", "↑ pressed → jump ●●●"
  and "always → fall ●●●●●". The keys drawn on the ground (#28's cart work)
  say which keys walk and jump, and two gaps want a jump.
- **The idea:** an event: when a key is pressed, something happens. Here a
  child sees it work before changing anything, and the rule is the first
  strip on Moy's page when Junior opens.
- **No star.** Nothing is missing, so there is nothing to fix.
- **Its hints** show only when a child stalls here, which means the jump
  was taken out (binned, or its key changed to one the child does not
  press). Hint 1: Moy at the gap's edge, the ↑ key, and a "?". Hint 2: the
  hand on the Rules tab (if it is not open), on Moy's page, on "+ rule";
  once the picker is open, on "↑ pressed", then on the strip's +, then on
  "jump". The bubble shows the whole strip in small: ↑ pressed → jump.
- **Its target** is the jump on Moy's page, which later levels need (§4.3).

### 3.4 Level 2: a number

```
 8  ...........##.......
 9  ...........##.......
10  ...........##.......
11  ...........##.......
12  .M.........##.......>
13  ====================
14  ####################
```

- **Missing:** height. The wall is five cells high; "jump 3" clears three
  and a half.
- **The idea:** a number changes how much.
- **Taught fix:** the jump's number to 5 or more. It is the change #28's
  first make suggests (H3), so the first change and the first star are one
  edit (§4.6).
- **Other fixes that count:** gravity down to 3 or less, the jump left at 3
  (the moon answer); the wall erased on the Map.
- **Hint 1:** Moy's jump arc stopping against the wall, and a "?".
- **Hint 2:** the hand on the jump tile's number; once the number picker is
  open, the hand on more dots. The bubble shows jump ●●● → jump ●●●●●●.
- **Target missing:** where Moy's page has no jump tile (the jump taken
  out), hint 2 is Level 1's (§4.3).

### 3.5 Level 3: an event and an action (sound)

```
 9  ................#...
10  .......o.o.o....#...
11  .....o.......o..#...
12  .M..............D...>
13  ====================
14  ####################
```

The wall at column 16 runs to the top of the level.

- **Missing:** the coins are silent. The coin's page has "Moy bumps me →
  score +1, goes".
- **The door's face:** a coin with a music note.
- **The door opens** when a sound starts in a frame in which Moy bumps a
  coin, whichever rule played it.
- **Taught fix:** the coin's page, the bump strip's +, a sound (any of the
  ready sounds, or a recording).
- **Other fixes that count:** "Moy bumps coin → a sound" on Moy's page; the
  door opened another way.
- **Hint 1:** a coin, a speaker with no waves, and a "?".
- **Hint 2:** the hand on the coin's page tab, on the bump strip's +, on the
  sound tile. The bubble shows the strip with the sound added.

### 3.6 Level 4: a condition

```
 9  ................#...
10  ................#...
11  ................#...
12  .M.......^^.....D...>
13  ====================
14  ####################
```

- **Missing:** the spikes don't hurt. The spikes' page is empty.
- **The idea:** a condition: a rule that waits for something in the game to
  be true (Moy on the spikes), not for a key.
- **The door's face:** Moy on a spike with a star burst.
- **The door opens** when the level starts again, or a counter goes down,
  while Moy is on the spikes, whichever rule did it. It stays open for the
  rest of the run; an edit starts the run again, door and all, so every edit
  is tested afresh.
- **Taught fix:** the spikes' page, "+ rule", "Moy bumps me", "level again".
  Testing it is jumping onto the spikes, which is how a child checks it
  anyway; the level starts again and the door is open.
- **Other fixes that count:** the rule on Moy's page; the door opened another
  way.
- **Hint 1:** Moy standing on the spikes, smiling, and a "?".
- **Hint 2:** the hand on the spikes' page tab, on "+ rule", on "Moy bumps
  me", on the strip's +, on "level again".

### 3.7 Level 5: what comes next

```
 9  ...................#
10  ...................#
11  ...................#
12  .M..o.o.o.......F..#
13  ====================
14  ####################
```

- **Missing:** the flag does nothing. It appears here for the first time,
  its page empty, and the right edge is a wall.
- **The idea:** a rule can move the whole game on, and a strip's actions run
  in order, left to right (a cheer, then the next level).
- **Taught fix:** the flag's page, "+ rule", "Moy bumps me", "next level".
- **Other fixes that count:** the wall erased, so the open edge works.
- **Hint 1:** Moy beside the flag, the flag with a "?".
- **Hint 2:** the hand on the flag's page tab, "+ rule", "Moy bumps me", the
  strip's +, "next level".

### 3.8 Level 6: a repeat

```
 9  ....############....
10  ....................
11  ....................
12  .M................F#
13  =====c..........====
14  #####...........####
```

- **Missing:** the cloud stands still at the gap's edge. Its page has "Moy
  bumps me → carry Moy" (§5), so Moy can ride it. The ceiling over the gap
  keeps jumps low.
- **The idea:** a repeat: "always" does its actions every moment.
- **Taught fix:** the cloud's page, "+ rule", "always", "move → ●".
- **What move does:** the cloud goes back and forth between the gap's two
  sides, because a moving thing turns round at Ground and at the level's
  edges.
- **Other fixes that count:** gravity 0 (Moy floats across), a faster walk
  with a bigger jump, the gap filled with Ground.
- **Hint 1:** the cloud with an arrow and a "?", and Moy waiting.
- **Hint 2:** the hand on the cloud's page tab, "+ rule", "always", the
  strip's +, "move".

### 3.9 The free level, and the spare thing

- **The free level** is the Map's dashed new level page: ground, Moy at the
  start and the flag. Once Level 6 is beaten it pulses until it is opened.
  Its flag works, because the flag's kind has its rule now (L3).
- **A spare thing, the critter,** waits in the Things drawer with two rules
  of its own ("always → move → ●", "Moy bumps me → level again"). Stamped on
  the free level, it brings its rules with it, which is the model in one
  stamp.

### 3.10 Beaten, skipped and finished

- **A level is beaten** when the game moves on from it while Moy is in its
  right quarter. A rule that skips a level from its start ("always → next
  level") moves the game on, but beats nothing.
- **A beaten level** of the five gets a star on its Map thumbnail; Level 1's
  thumbnail has no star. Each thumbnail also wears its level's new thing (the
  gaps, the wall, the coin, the spikes, the flag, the cloud), so a grown-up
  can see what each level is about.
- **Skipping** is tapping a later level on the Map, which plays it; nothing
  else is needed and nothing is lost.
- **Finished** is all five stars (Levels 2 to 6), in any order and by any
  fix. Then comes "you made a game" (§4.5).

### 3.11 The first play, and a child who only plays

- **The first play** (#28's H1) is the built-in Moy's Jump, from Games, in
  Play. Junior is not there, so there are no hints and no stars (rule L1):
  the game alone carries it. Level 1 is whole, so the first play works: the
  keys on the ground, a walk, two jumps, and the open edge to Level 2.
- **Level 2 is where the built-in stops.** Its wall is too tall for jump 3,
  and it wears the **wrench sign**, Moy with a wrench, painted on the wall's
  face: the cart's own art, the picture of the first open's card (§4.5). It
  says "to be made" without a word, and stays as a picture once the wall is
  cleared. The child jumps at it and cannot pass. The game ends when the
  child quits from the pause card, whose key the key chip names (#28), and
  that first end is H2's moment: the hand on Make.
- **The first make** copies Moy's Jump and opens the copy in Junior on
  Level 2, the wall in the frame and H3 on the jump's number (§4.6). H3's
  change is Level 2's fix, so H4's Play takes Moy over the wall the first
  play stopped at, and the ladder goes on from Level 3 with Junior's hints.
- **A child who only plays** meets Level 1 and the wall each time they open
  the built-in. The console's other games are beside it in Games, and once
  the child has a copy, it is in Mine and plays as far as they have made it,
  to YOU WIN when it is finished. The built-in never changes, so a younger
  brother or sister meets the same first play (Q11).

---

## 4. Moy's hints

### 4.1 Why Junior watches, not the game

A hint is editor guidance, so Junior decides it (L1). Junior already reads
the run it hosts (the program's `level`, `_follow`), and it reads the same
way the hero's position, the level's restarts and a sound starting. That keeps
the cart a plain game, lets a hint point at Junior's own tabs and tiles, and
keeps counting while the frame's game is in Play full screen; a hint due then
shows when the child comes back.

### 4.2 Stuck

Junior keeps, per level, the hero's furthest point to the right and the time
played since it last grew. Play time is time in which the game has the keys
and is not paused.
- **Stalled:** 15 seconds of play without a new furthest point, or three
  restarts of the level without one. Hint 1 shows.
- **Still stalled:** another 15 seconds of play, or two more restarts, or a
  tap on Moy. Hint 2 shows.

Watching progress rather than a fixed spot keeps it true when the child has
moved the gap or the wall: wherever Moy stops making progress is where the
child is stuck.

**The hints that are not a level's:**
- **Idle:** 30 seconds on the starter with no play and no edit. The bubble
  shows a hand tapping the game, then ← → ↑.
- **Can't move:** ← or → held for 3 seconds of play without the hero moving.
  The bubble shows the walk strip, and hint 2 points at its place on Moy's
  page.
- **Runaway:** the level starting again three times in two seconds. The
  bubble shows Undo, the hand on it, and the strip the last edit changed,
  lit.
- **No hero:** the level has no hero. The hand points at Moy in the Things
  drawer.
- **Falling through:** three restarts with the hero never having stood on
  anything. The bubble shows the "show me" overlay's picture and the Ground
  drawer.

### 4.3 Which hint

- **The current level's,** unless a target it rests on is missing.
- **A target** is a tile on a page that a hint points at (Level 2's is the
  number of a jump on Moy's page). A level also names the earlier levels
  whose fixes it needs to be played at all: Level 2 needs Level 1's jump,
  and Level 6 needs Level 1's jump and Level 5's flag.
- **A missing target:** when a needed level's target is not there, that
  level's hint shows first: Level 1's, for a child at Level 6 who has taken
  the jump out; Level 5's, for one who skipped to Level 6 and whose flag does
  nothing. A fix made another way (the gap filled, the wall erased) can
  leave a target missing and send an earlier hint; the hint is a suggestion,
  and the level still counts however it is beaten.
- This reads the program only to pick a hint (L2).

### 4.4 How a hint looks and goes

- **Moy is in Junior's corner,** the bubble beside the game, never over it.
  The bubble holds pictures only: the same tile pictures the Rules page shows
  and a miniature of the game where it helps. With **Aa** on, a short line of
  words goes under them, for the grown-up.
- **Hint 2's hand follows the child.** It points at the next target on the
  path (a tab, a page, a +, a tile in the open picker). In the picker, the
  tile it points at wears a ring; every other tile stays as it is and can be
  picked. A tap somewhere else is fine: the hand points back at the next step.
- **A hint goes when** its level is beaten, or when the child edits the page
  it points at. Moy then shows a small "?" and the hint comes back only if the
  child stalls again.
- **The bubble's ×** hides that level's hints for the session. A tap on Moy
  brings them back.
- **A hint never takes input,** as in #28: a press on it passes through to
  what is under it.

### 4.5 The first open, and the end

- **The first open of a copy:** the frame's game starts on the first
  level that has no star, Level 2 for a fresh copy, so the wall the first
  play stopped at is in the frame. The bubble shows the game with the wrench
  sign (§3.11) and five empty stars, until the first tap anywhere. When the
  copy is #28's first make, H3 takes the bubble instead (§4.6).
- **"You made a game":** when the fifth star lands,
  - the game shows its YOU WIN;
  - Moy jumps in the corner with the five stars;
  - the cart's cover becomes a snapshot of the child's Level 1;
  - the console's badge **Game Maker** unlocks (a shell badge, §8.4).

  The bubble then shows Play and the pulsing free level.

### 4.6 The first-run hints

#28's first play and first make are this cart's first two steps (§3.11):
- **H1 and the first play** are the built-in's Level 1 and the wall at
  Level 2. Junior is not in them.
- **H2** points at Make the first time a game ends, which for most children
  is quitting at the wall.
- **H3** is Level 2's hint 2 in #28's form: the hand on the jump's number
  and a bigger jump arc beside it. While H3 is up, Level 2's own hints wait,
  so one hand points, not two. Any saved change completes H3 as #28 has it;
  the star still needs Moy over the wall.
- **H4** (Play) takes Moy over the wall. Then the first-run record is done,
  and Junior's level hints carry the ladder from Level 3.

---

## 5. What the Rules tab gains

The tile kinds and tints are the Junior README's; a new kind, **time**, is
orange. Pictures are 8×8 pixel art grown to the tile, as the README draws
them.

| tile | kind | picture | where | phase |
|---|---|---|---|---|
| **always** (trigger) | when | a circular arrow round a dot | every page, once a page | 1 |
| **bumps** (trigger) | when | the other thing's picture with a yellow star burst at its corner ("Moy bumps me" is Moy's picture) | things' pages; the hero's | 1 |
| **fall n** | move | the hero with a down arrow, and the number's dots; 0 is an empty ring | the hero's page | 1 |
| **move direction n** | move | a thick arrow pointing its way, and the dots | things' pages | 3 |
| **carry** | move | Moy standing on a bar with a firm top edge | things' pages | 3 |
| **counter ± n** | world | the counter's picture with a + or − badge, and the dots | every page | 5 |
| **counter reaches n** (trigger) | when | the counter's picture, an equals sign and the dots | every page | 5 |
| **bumps the ground** (trigger) | when | a Ground block with the star burst | things' pages | 5 |
| **back to start** | move | the thing's dashed outline and a curved arrow into it | things' pages | 5 |
| **wait n** | time | an hourglass, and the dots (half-seconds) | in any strip | 5 |
| **again** | time | an arrow curling back to the strip's first tile | a strip's last tile | 5 |

- **always** is a strip with no condition, and a page has at most one, the
  way it has one "level starts". The picker offers it while the page has
  none. Its actions run every frame after the page's other rules.
- **move** steps the thing along its direction each frame and turns it
  round at Ground and at the level's edges. Its picker is the four arrows
  and then the number. A thing's direction is kept per thing, so each cloud
  turns on its own.
- **carry** joins the bumping hero to the thing, as on a lift, until the hero
  jumps or walks off. The body keeps the hero on top and moves it with the
  thing. It is what makes the cloud a platform without a fourth kind of tile.
  A child can put it on anything ("I can stand on coins").
- **A sound** never starts again while the same strip's sound still plays, so
  "always → a sound" is a loop, not a buzz.
- **wait and again** make a strip a little timeline. The actions before the
  first wait run when the trigger fires; each wait pauses that strip alone;
  "again" at the end starts it over. A strip that is still waiting ignores its
  trigger until it ends. Each thing keeps its own place in the timeline, so
  two coins wait apart.
- **The picker grows** to two rows on the hero's page (walk, jump, fall,
  sounds, music, looks, score, next level, level again). Its order puts the
  tiles the starter's levels need first.
- **A tile is its picture,** and its word with **Aa** on or under a held
  finger. Junior shows no tile's code: a tile's call is seen in the full
  Editor (§7).

---

## 6. Map and Paint

### 6.1 Map

- **The tray becomes three drawers and the eraser.** A drawer tab is a
  picture of its kind:
  - Ground: a brick with the firm edge;
  - Backdrop: a faded cloud;
  - Things: a coin with the rule dot.

  The open drawer's stamps follow it, scrolled when there are more than fit.
  Each drawer ends in a dashed "+ new", which makes an empty picture of that
  kind and opens it in Paint.
- **Every stamp wears its kind's look** (§2.1), in the drawers and on the
  page.
- **Moving a picture to another drawer:** hold its stamp and drag it onto
  another drawer's tab. With keys, the stamp's ↵ held offers the three tabs.
  It is one undo step (§2.1).
- **"Show me"** is a switch at the page's top right, an eye. On, it lays the
  kinds over the page:
  - Ground cells hatched, with their firm edges;
  - Backdrop cells faded behind a dotted outline;
  - every thing ringed, with its dot.

  It stays on until switched off. Off, the page shows the pictures as the
  game does, Backdrop faded.
- **The sky** is the first stamp of the Backdrop drawer, a tile of the sky's
  colour. A tap on it changes the sky to the next of six: day blue, dusk
  orange, night navy, pink, green and grey. The game restarts in it, and Undo
  takes it back. The sky is the game's, one for every level. In the cart it
  is the colour of the drawing code's `cls`.

### 6.2 Paint

- **The things' tray becomes the same three drawers,** plus the **backdrop
  picture**, a tile of its own in the Backdrop drawer, a little landscape.
- **The backdrop picture is game-sized** (160×120 for the starter) and drawn
  at 3× (480×360) in the work area, with the tools in a row above it:
  - the pencil in three sizes;
  - the bucket;
  - the eraser, which clears to show the sky;
  - no mirror.
- **It paints through Paint's document model** (`PaintDocument` in
  `runtime/apps/artwork.py`) over the cart's image `backdrop.moyimg`.
  A stroke is one undo step of Junior's.
- **In the game** it is drawn after the sky and before the map. A starter
  level is one screen, so it stands still. A level wider than the screen
  (later) draws it at half the camera's speed, so it scrolls slower than the
  level.

---

## 7. Grow, the way to the code

Junior shows no code (owner, 2026-12-01: a child who cannot read gets
nothing from it). The code is seen only in the full Editor, where the same
rules are the cart's blocks (the Blocks tab) and its Python (the Code tab).
- **Peek code goes.** The bar's **Peek code** (the Junior README's
  `junior_peek`: the cart's code read only, the picked strip's `if` lit) is
  removed. **Grow** takes its place in the strip beside **Aa**: the grow
  tile's picture, which opens the cart in the full Editor. It is a grown-up's
  control like **Aa**; a child who taps it lands in the full Editor, whose
  band offers Back to Junior (the README's `junior_grown`).
- **The arrival is legible.** The full Editor opens on its Blocks tab with
  the rule the child last touched selected and scrolled into view: the
  strip's `if` block, and within it the block of the tile last picked
  (`jump(3)` inside `if btnp("up"):`). A rule is found by what was picked,
  not by reading.
- **What a child added is real code.** "always → fall 5" is a block and the
  line `fall(5)` in Moy's loop, and a bump is one `if`: the Code tab shows
  them among the starter's own procs.
- **Back to Junior** stays open while Junior can read every block (§8.1).

---

## 8. How the cart and the full Editor carry it

### 8.1 Rules are blocks

The rules are the Blocks tab's program (`blocks.json`), as today. The new
tiles are new Moybyte-side blocks in the catalog (`runtime/editors/blocks_catalog.py`),
each compiled by `runtime/editors/blocks.py` to verbs the cart API has, through
helpers emitted only where used:
- **bump:** the edge of `touching`, the last frame's answer kept on the thing;
- **move:** `move_actor`, with `fget` and `mget` for Ground and the
  thing's direction kept on the thing;
- **wait and again:** a timeline whose place is kept on the thing (or in a
  variable on the level's page).

**Junior's wait is not the Blocks tab's.** Its "wait" emits a helper that does
nothing, because a frame cannot block, and its "forever" runs its body many
times inside one frame. A child's "wait" has to mean time passing, so Junior's
is its own block.

The starter's procs are what its action tiles call, as walk and jump are
today (`_PROC_ACTIONS`):
- `fall(n)` sets the frame's pull;
- `sound(n)` plays a sound and tells the doors one played;
- `carry` joins the hero to the thing;
- the body proc, a bare call, stays hidden.

The Blocks tab shows every one of these blocks, so Back to Junior stays open
after a visit to the full Editor.

### 8.2 The rest of the cart

| what | where it lives |
|---|---|
| the kinds | the flags file's bit 0 (Ground) and the scenes' actors (Things), as today |
| the backdrop picture | the image `backdrop.moyimg`, a paint image, drawn with `image("backdrop")` |
| the sky | the colour of the drawing code's `cls` |
| the doors | the starter's hidden code |
| the challenges | the manifest's Junior field (§8.3) |
| stars, dismissed hints | Junior's own prefs, keyed by the cart, never the cart |

### 8.3 The manifest's Junior field

A Moybyte-side field beside `"editor": "junior"`, in Moy's Jump's manifest
and so in every copy of it. It names the hero and, for each level, its hint
(the page, the strip or the number it suggests), its target, the earlier
levels it needs (§4.3), and `"star": false` for a level that ships whole
(Level 1), whose hint shows only on a stall and which earns no star.

```json
"moybyte": {
  "editor": "junior",
  "junior": {
    "hero": "moy",
    "challenges": [
      {"page": "moy", "rule": ["press:up", "jump"], "target": "act:jump", "star": false},
      {"page": "moy", "number": "jump", "target": "number:jump", "needs": [0]},
      {"page": "coin", "add": "sfx", "target": "strip:touch:moy"}
    ]
  }
}
```

The hint's first picture (the problem) is drawn from the same keys.
- A cart without the field is a Junior cart with no challenges: Junior shows
  no level hints, only the general hints (§4.2).
- A child's own game has none unless it was copied from a starter (Moy's
  Jump, and later Catch the Stars).

### 8.4 The badge

**Game Maker** is a console badge (`SHELL` in `runtime/system/achievements.py`).
Junior sends it when any copy of a starter has a star on every challenge
that earns one. The cart
sends nothing, so the kid's copy needs no achievements of its own.

### 8.5 No new verbs, no moy-spec change

Everything above compiles to `touching`, `move_actor`, `fget`, `mget`,
`sfx`, `image`, `spr`, `cls`, `map` and the scene verbs. The blocks, the
manifest field and the editor's prefs are Moybyte's. moy-spec is untouched.

---

## 9. Build order

Each phase lands on its own and leaves Junior whole.

1. **The model under Moy's Jump.**
   - Gravity as "always → fall 5": the body split from the pull, the ceiling
     and the buried-hero lift.
   - The "always" strip in the reader and the picker.
   - Bump rules on the things' pages, compiled to the touch's edge.
   - The `sound` proc and its no-buzz rule.

   - Peek code goes from the bar and Grow takes its place; the full Editor
     opens on the rule last touched (§7).

   Moy's Jump is remade on it and stays whole: every level plays as before,
   and its goldens and Junior's tests move with it. The Junior README's "The
   tabs", "A grown-up's way to the code" and "How Junior is built" are
   corrected in the same change.
2. **The kinds in Map and Paint:** the three drawers, the looks, "show me",
   drawer moves as one undo step, the sky stamp.
3. **Moy's Jump becomes the starter:**
   - its levels laid out as §3: Level 1 whole, the five challenges, the
     wrench sign, the doors, the critter, the free level;
   - move and carry;
   - the Junior field;
   - stuck detection and the two hint tiers, the general hints;
   - stars, skip, the badge and the end;
   - the touch pad (§10.1) and the first open's card.

   The built-in goes unfinished in the same change that brings its hints,
   its stars and #28's hand-over (§4.6), so no build carries an unfinished
   Moy's Jump that Junior cannot guide. Its goldens and the first-run
   journey test move with it.
4. **The backdrop picture:** Paint's backdrop, and its draw in the starter.
5. **Later:**
   - counters as pictures;
   - "bumps the ground", "back to start", wait and again;
   - the second starter, Catch the Stars: a catcher with "always → fall 0"
     and stars that fall, give a point when caught and cost a heart when
     missed, an unfinished ladder of its own;
   - then a dice tile (random), and levels wider than the screen, where the
     backdrop's slow scroll shows.

Each phase gets its engine mockups (`experiments/editor_mockups/editor_mockups.py`)
before it is built, as Junior's did.

---

## 10. The design walked as four people

The draft was walked as each of the four, and walked again after the
owner's answers (one cart, no code in Junior). Every failure is listed with
its answer; *revised* marks an answer that changed the draft, and the change
is folded into §1–§9.

### 10.1 A 6-year-old alone, who cannot read

| failure | answer |
|---|---|
| She sees a broken game and thinks the console is broken. | *Revised:* her first play's Level 1 is whole (§3.11). The first thing that does not work is Level 2's wall, which wears the wrench sign, the picture of the first open's card (Moy, a wrench, five empty stars, §4.5); each level's new thing is the only new picture in it; the doors wear the missing idea. |
| She plays Moy's Jump from Games, cannot get over the wall, and nothing in Play says why. | *Revised:* the wrench sign says it is to be made, and quitting brings #28's H2 to Make, where her copy opens on that wall with H3 on the jump's number (§3.11, §4.6). Junior's hints do not reach Play (rule L1). |
| She never plays in the frame: "tap the game to play it" is words. | *Revised:* the idle hint (§4.2), a hand tapping the game, then the arrows. |
| On a P4 used by touch alone there is no ↑ to press, so she cannot even get stuck. | *Revised:* on a host that has seen no key or pad press, a touch pad (← → ↑) stands under the frame in the keys' pill's place. It is the same need as #28's Q1. |
| The picker shows nine key tiles and the bumps; she cannot pick one by a word. | Hint 2's bubble shows the strip in pictures, and the tile it points at wears a ring in the picker (*revised*: the ring). Nothing else changes, and any tile works. |
| She does not know which + to tap. | Hint 2's hand points at the + itself. |
| A hint covers the game while she plays. | The bubble stands beside the frame, never over it (§4.4). |
| She bins the walk rule and Moy freezes. | *Revised:* the "can't move" hint (§4.2); Undo too. |
| An edit restarts the level and she loses her place. | A level is one screen, so the place is a few steps away. |

### 10.2 An 8-year-old who skips everything

| failure | answer |
|---|---|
| He closes the first hint with × and later stalls with no help. | *Revised:* × hides that level's hints for the session, not every hint for good as #28's × does; a tap on Moy brings them back. |
| He skips to Level 6 from the Map, and the flag does nothing. | *Revised:* a level names the earlier fixes it needs (§4.3), so Level 6's stall shows Level 5's flag first while the flag has no rule, then the cloud's. |
| He only wants to play. | Level 1 plays whole and the built-in stops at Level 2's wall; Games holds the console's other games, and a copy he makes is in Mine and plays as far as he has made it (§3.11, Q11). |
| He gets past every level with the Map (Ground over the gap, the wall erased, the doors erased). | Accepted (§1): the stars count. The thumbnails' pictures say what each level was about, and the ideas wait in the free level and the second starter. |
| He writes "always → next level" and expects every star. | *Revised:* a level is beaten only when the game moves on with Moy in its right quarter (§3.10). |
| He wants the badge after skipping. | The Map shows the empty stars; the badge needs all five (§3.10). |
| He is bored of platformers. | Paint and Music are always open; Catch the Stars is the second starter (phase 5). |

### 10.3 A parent glancing over

| failure | answer |
|---|---|
| The game looks buggy. | Its card in Games and in Make says it is unfinished on purpose (§3.1), and the wall wears the wrench sign; with **Aa** on, each hint has a line of words ("The wall is too tall. On Moy's page: a bigger jump."). |
| They cannot see how far the child got. | The Map's stars and each level's picture (§3.10). |
| They worry the child broke the console's game. | It is the child's copy; the built-in in Games stays as it shipped, and Make offers a fresh copy. |
| On a handheld, the console's first game stops at Level 2 and there is no Junior. | The full Editor fixes it, as #28's first make there changes the jump's number; on the kids desk the browser console's Junior does, with its hints (§3.1, Q11). |
| "always → a sound" makes a constant buzz. | *Revised:* a strip's sound does not start again while it plays (§5). |
| They see the child "cheat" by erasing a wall. | By design that is a fix (§1); the level's picture says what it was for. |
| They want to see the real code. | Junior shows none. Grow opens the full Editor on its Blocks tab with the child's last rule selected, and its Code tab holds the same program (§7). |

### 10.4 A child who breaks it on purpose

| failure | answer |
|---|---|
| Gravity 0, then a jump: Moy flies off the top for good. | *Revised:* the level's ceiling (§2.3). Moy floats along the top and can walk on. |
| Gravity 10: the jump barely lifts. | It is an experiment; stall sends Level 2's hint, whose bubble shows the gravity's number beside the jump's. |
| The jump binned on Level 1: Moy falls in the first gap. | Level 1's hints show on the stall (§3.3); Undo too. |
| Ground stamped everywhere, Moy's start included. | *Revised:* the buried hero is lifted (§2.3); the stall hint shows the eraser. |
| The ground picture moved to Backdrop: Moy falls through every level. | *Revised:* the "falling through" hint shows "show me" and the Ground drawer (§4.2); Undo, or drag it back. |
| Moy moved to the Ground drawer: there is no hero. | *Revised:* the "no hero" hint (§4.2); Moy's rules wait on the dashed page (§2.1). |
| "always → level again": the level restarts every frame. | *Revised:* the runaway hint lights the strip and points at Undo (§4.2). |
| "Moy bumps me → score +1" on a thing that stays: 60 points a second. | *Revised:* a bump fires once per touch (§2.2). |
| Jump 10 and walk 10. | The ceiling holds it; it is a fun game, and the stars still need Moy through each level. |
| "Moy bumps me → carry" on the spikes. | Moy rides the spikes and starts again: both rules run, which is the lesson. |

---

## 11. Questions for the owner

Each open question has a recommendation, and the design above assumes it.
The answered ones keep their question and record the decision.

- **Q1. Which cart the first make opens.** *Decided (owner, 2026-12-01):*
  one cart. Moy's Jump is the unfinished starter, so #28's first make copies
  Moy's Jump as #28 has it, and its H3 on "jump 3" is Level 2's fix (§4.6).
- **Q2. The starter's name.** *Decided (owner, 2026-12-01):* there is no
  second cart to name. The starter is Moy's Jump, and its description says
  it is unfinished (§3.1).
- **Q3. Moy's Jump on the new model.** *Decided (owner, 2026-12-01):* yes,
  as the starter itself: remade on the model and kept whole in phase 1,
  unfinished with its hints in phase 3 (§9).
- **Peek code.** *Decided (owner, 2026-12-01):* no code view in Junior
  ("not sure it's useful to show a kid who can't read the code, I would keep
  it separate"). Peek code goes, Grow takes its place, and the code is the
  full Editor's (§7).
- **Q4. Levels 2 and 4 both named spikes.** Things pass through, so Level 2's
  spikes would not stop Moy before Level 4 teaches them to hurt.
  *Recommendation:* Level 2 is a tall wall of Ground, and the spikes first
  appear in Level 4.
- **Q5. Levels 3 and 4 are not blocked by what they lack.**
  *Recommendation:* the wall with a door whose face shows the missing idea
  and which opens when the game sees it work (§3.2), rather than leaving those
  levels beatable unfixed.
- **Q6. What "order" means at Level 5.** *Recommendation:* what comes next:
  the flag gets "next level", and the hint's strip shows a cheer, then the
  next level, so order is seen.
- **Q7. The cloud as a platform.** A moving thing cannot be Ground.
  *Recommendation:* the "carry" action, a bump rule on the thing, rather
  than a fourth kind of tile.
- **Q8. The sky's one tap.** *Recommendation:* a tap steps through six skies,
  rather than opening a palette.
- **Q9. The touch pad under the frame.** *Recommendation:* yes, on a host
  that has seen no key or pad, the same answer as #28's Q1 at Junior's size.
- **Q10. Level 1 whole.** The owner's ladder (§1) makes every level
  impossible until one idea is added, the first an event (the jump). With
  one cart, Level 1 is also the first play: in Play, where Junior's hints do
  not reach (rule L1), and on the handhelds, whose first make is the full
  Editor. A Level 1 without a jump is a game named for jumping whose first
  screen cannot be crossed, on every board, with nothing to say why; and
  #28's H3 (one number) becomes adding a rule (three picks), unguided on a
  handheld. *Recommendation:* Level 1 ships whole and the challenges are
  Levels 2 to 6, five stars. The first play succeeds, "↑ pressed → jump" is
  the first rule a child sees, H3's number is Level 2's fix, and the child
  still makes events at Levels 3 to 5 (a bump that plays a sound, the
  spikes, the flag). The other way keeps the event as a fix, at the cost of
  a first play that cannot be crossed.
- **Q11. An unfinished game on every board.** Moy's Jump is seeded
  everywhere, so a child who only plays, or plays on a handheld, meets
  Level 2's wall in the built-in for good; a copy is finished in Junior (the
  P4s, the browser console) or in the full Editor. *Recommendation:* accept
  it. The wrench sign and the card's description say it is unfinished on
  purpose, Games holds the console's other games, and the child's own copy
  plays to YOU WIN in Mine. A whole Moy's Jump in Games beside the starter in
  Make would be the two carts the owner's answer removed.
