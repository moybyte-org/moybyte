# Learning in Editor Junior (2026-12)

**Written:** 2026-12-01, after the owner first tried Junior and agreed this
shape the same day, and revised twice that day with the owner's answers (one
cart and no code in Junior; then Q4 to Q11: solid things, touch controls
beside the game, a first level that only walks). It designs how Junior
teaches: the model a child builds games in (three kinds of tile, things with
rules that can be solid, gravity as a rule), Moy's Jump as the one cart a
child plays first and then finishes (a whole first level that only walks
right, then six levels that each want one idea), Moy's hints when a child is
stuck, what Rules, Map and Paint gain for it, and Grow as the only way to the
code.

It stands on Junior's signed-off design (`docs/media/editor_2026-12/README.md`,
"Editor Junior": the tabs, the make-and-test loop, how Junior is built), on
the first-run design of #28 (its first make and Moy's picture hints), and on
the cart API (`docs/moy_cart_api.md`). §1–§9 are the design, §10 walks it as
four people and lists what that walk changed (folded into §1–§9), and §11 holds
the questions for the owner, each with its decision.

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
  Finishing earns an achievement and a "you made a game" moment. (The
  starter is also the first game a child plays, so a whole Level 1 that only
  walks comes first, and the six ideas are Levels 2 to 7: §3.1, Q10.)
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
- **A thing can be solid** (Q7): "A moving thing cannot be Ground — why not?
  A moving thing can have collision." A solid thing is stood on and blocks
  like Ground, keeps its rules and can move (§2.1).
- **Touch controls beside the game** wherever touch is the input (Q9, §3.13).
- **Level 1 is "just go right"** (Q10): a whole level with no jump, and the
  jump is the first thing a child adds (§3.3, §3.4).
- **The unfinished built-in is on every board** (Q11), and a handheld is
  "supposed to be edited in the browser".
- Q4, Q5, Q6 and Q8 as the design recommended them.

**Inherited:** the first-run design's hint style (a picture bubble with no
scrim, #28); the kids desk's "nothing is locked" (#86);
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

### 2.1 Three kinds of tile, and solid things

| kind | what it is in the game | in the cart | its look in Map |
|---|---|---|---|
| **Ground** | solid: Moy stands on it and walks into it; no rule needed | a map tile whose picture has flag 0 (solid) set | a firm dark edge round the picture |
| **Backdrop** | behind everything; Moy passes through | a map tile whose picture has flag 0 clear | faded (dithered to half), no edge |
| **Things** | Moy passes through one, and BUMPING it sets off its rules; a **solid** thing is stood on and walked into like Ground, and its rules still run | an actor of a scene, its tag the kind of thing; a solid thing's picture has flag 0 set, as Ground's has | a small rule dot in the corner: filled when its kind has rules, hollow when it has none; a solid thing also wears Ground's firm edge |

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
    picture's, `t<tile>`), with an empty page in Rules. The flag stays, so
    Ground becomes solid things and Backdrop things Moy passes through.
  - Things → Ground or Backdrop turns every thing of that kind into a cell
    where it stood, and the drawer sets the flag (Ground sets it, Backdrop
    clears it). Its rules stay on its page, which shows the kind's picture
    with a dashed outline while no thing of the kind is placed; moving it
    back brings them alive again.

  None of these is an error. The game restarts, and the child sees what
  changed.

**Solid things** (owner, 2026-12-01, Q7):
- **Solid is a switch on a thing's page** (§5), and it is the picture's
  flag 0, the bit that makes a tile Ground. So it is one fact about the
  picture wherever the picture is used: a picture that is both a thing and
  map cells is solid in both or in neither. A solid thing is still a thing:
  it keeps its rules and can move, and there is no fourth kind of tile. The
  hero's page has no switch, because the hero is the body (§2.3).
- **The body stops the hero at a solid thing as at Ground:** the hero stands
  on it, walks into its side and bumps its underside.
- **Riding.** A hero standing on a solid thing moves with it. Each frame the
  body first moves the hero by the step the thing took, then applies the
  hero's own walk and pull, so the hero can walk along a moving cloud and
  jump off it. Standing is tested again after that step, so a thing moving
  down takes the hero down with it, and a thing moving out from under the
  hero lets it fall.
- **Pushing.** A solid thing that moves into the hero's side pushes it. A
  push that would put the hero into Ground or another solid thing does not
  happen: the thing turns round instead, as it does at Ground (§5's move).
- **In "show me"** (§6.1) a solid thing is ringed with its dot like every
  thing, and hatched inside the ring like Ground.

### 2.2 Things and their rules

- **A thing's page holds the rules of its kind** (L3). The starter moves the
  bump rules onto the thing that is bumped: "Moy bumps me → score +1, goes" is
  on the coin's page, not Moy's. A rule written the other way round, on Moy's
  page, works just as well.
- **A bump fires once, as the touch begins,** as the Junior README's contact
  trigger does. It compiles to the edge of `touching` (§8.1), not to the
  overlap, so "Moy bumps me → score +1" on a thing that stays adds one, not
  one a frame.
- **A bump on a solid thing** is the hero landing on it or walking into it,
  since the hero never overlaps it: the edge of the body's contact with it
  (§8.1). "Moy bumps me → goes" on a solid door opens it as Moy walks into
  it, and "Moy bumps me → level again" on solid spikes restarts the level as
  Moy lands on them.
- **Rules on any thing.** A thing's page offers the solid switch, the keys, a
  bump by each other kind of thing, "always" and "level starts", and the
  actions that make sense for a thing (§5). Walk, jump and fall are the
  hero's (§2.3).

### 2.3 The hero, and gravity as a rule

The hero is the thing the player steers: Moy in the starter, named by the
cart's Junior field (§8.3). The hero has a **body**, the starter's hidden
proc that moves it, stops it at Ground and at solid things, carries it on a
solid thing it stands on (§2.1), takes it to the next level at the open
right edge of a level, and starts the level again when it falls out of the
bottom. The body is the only rule kept out of sight, as the bare `fall()` is
today.

**The hero's moves go their rule's way** (owner, 2026-12-01, #90). Junior
writes the strip's key into the call, so the Code tab reads
`walk(2, "up")` under "↑ held":
- **walk** is a steady move while its key is held: left and right set the
  hero's sideways speed, up and down its vertical one. "← → held" walks
  whichever of the two is held. Junior offers walk under the four arrow keys
  and "← → held".
- **jump** is a push its rule's way for the tile's number of cells (2
  pixels a frame, 4 frames a cell, 1 to 10). While something pulls, a jump
  under A, B or "↑" is the leap the starter always had; at fall 0 one under
  A or B is a dash the way the hero last went. Junior offers jump under the
  arrow keys, A and B.
- **A jump starts** only while the hero stands (on Ground, a solid thing,
  or anywhere at fall 0) and no push runs; a press before that waits in
  the jump's buffer for the landing or the push's end, so there is no
  second jump at the top of a leap.
- **At fall 0** the body stops the hero's vertical speed each frame no
  push runs, as it stops the sideways one: the hero stands still the frame
  its key is let go, a top-down game.

Gravity comes out of the body as a rule on Moy's page:

> always → fall ●●●●● (5)

- `fall(n)` sets this frame's pull and the body applies it. Without a fall
  action there is no pull: deleting the rule is gravity 0.
- **The number is 0 to 10, and 5 is the starter's** (the pull Moy's Jump has
  today). The jump's height scales with it, so "jump 3" clears 3½ tiles at 5,
  two and a half times that at 2 (moon jumps), and less than 2 at 10.
- **The level has a ceiling.** The body stops the hero at the level's top
  edge, so a huge jump, or a walk up, keeps Moy on the screen.
- **A hero buried in Ground or a solid thing is lifted** to the first free
  cell above it when the level starts, and stands on the top row when the
  column is solid to the top.

### 2.4 Counters

A counter is a number the game keeps, shown as a picture: the coins (the
starter's score) and the hearts (lives).
- **On the level's page,** a row of counter tiles above the rules: each its
  picture and the number it starts the game at in dots, beside it how it
  shows in the game (its picture and the number, or the picture once for
  each, ten at most), then a dashed + whose picker offers the pictures a new
  counter can wear (the things' first, then the sheet's other pictures; a
  picture is one counter's). A counter's tile opens its starting number (0
  to 10), whose bin takes the counter away; a tap on its look flips it. Each
  is one undo step.
- **In rules,** "counter + n" and "counter − n" (1 to 10) on every page, and
  the trigger "when the counter reaches n" (0 to 10), the one trigger with a
  number: a tap on it opens its number, as a number tile's does. A fresh
  "reaches" waits for 10 on a counter that starts at 0, else for 0.
- **"Reaches" fires once as the counter becomes n,** and once for the rule
  (2026-12-02, phase 5): on a page of many things the first thing that runs
  it sees it. A counter is the game's, not a thing's, so "score reaches 10 →
  next level" on the star's page moves on one level, not one a star.
- **Only rules change a counter.** It starts the game at its number, and
  neither "the level again" nor the next level resets it (2026-12-02): Moy's
  Jump's score carries across its levels as it always did, and a game with
  lives says "hearts reach 0 → hearts + 3, the level again".
- **In the game,** the counters are drawn in the top-left corner, one a row
  10 pixels apart in the row's order, by the hidden drawing code's counter
  blocks, which Junior writes from the counters' row (§8.1).
- **A counter taken away** leaves its variable and the tiles that change it,
  which keep working and wear the plain score's picture.

Moy's Jump's score is its one counter, drawn as it always was.

---

## 3. Moy's Jump, the unfinished starter

### 3.1 What it is

- **Moy's Jump is the starter** (`system_carts/moybyte.moys_jump.moy`; one
  cart, owner 2026-12-01): the game a child plays first and the game they
  finish. It is seeded where it is today, on every board, because it is
  #28's first play everywhere (owner, 2026-12-01, Q11). Its manifest opens
  it in Junior; Games lists it to play, and Make lists it first among the
  Junior starters. Picking it in Make makes the child's own copy (#28's R6),
  and the built-in stays as it shipped.
- **Its description,** which a grown-up reads on its card in Games and in
  Make: "An unfinished game. Level 1 plays; each level after it is missing
  one rule: help Moy finish it."
- **It is built on the model** (§2): gravity on Moy's page, bumps on the
  things' pages, the doors and the cloud solid things.
- **Level 1 is whole** (owner, 2026-12-01, Q10): "just go right", a short
  walk to the open right edge with no gap and nothing to jump. It is the
  first play, where no hint reaches (rule L1), so it asks for nothing. The
  starter ships with no jump at all: the jump is the first thing a child
  adds, at Level 2. The six levels after Level 1 each lack one idea; those
  six are the challenges and earn the stars.
- **On a board without Junior** (the handhelds, whose first make is the full
  Editor) the cart plays the same. A handheld's copy is "supposed to be
  edited in the browser" (owner, 2026-12-01, Q11): the browser console's
  Junior finishes it, with the hints and stars. The full Editor's Blocks tab
  can fix its levels too, with no hints and no stars.
- The game is 160×120 and its seven levels are one screen each (20×15
  cells), so the camera stands still on them. A child can make a level up
  to three screens wide on the Map (§6.1); there the camera follows Moy,
  keeping Moy in the middle of the screen and never passing the level's
  ends.

### 3.2 One new thing a level

Level 1 lacks nothing. Each level after it brings exactly one new thing, and
the new thing is what is missing. A level is left two ways: through its open
right edge (L1 to L5, and the free level), or by the flag once the flag has a
rule (L6 and L7, whose right edge is a wall).

L4 and L5 are not physically blocked by what they lack: a silent coin or a
harmless spike does not stop Moy. Each ends at a **wall with a door**, a
solid thing whose face shows the missing idea, and the door goes when the
game sees that idea work (owner, 2026-12-01, Q5). The door's rule is the
starter's own, in its hidden code. A child may open it another way (erase it
on the Map, switch its solid off, or give it "Moy bumps me → goes"); that
counts (§1).

Legend for the maps below, the bottom rows of each 20-cell level: `.` air,
`=` grass and `#` earth or brick (Ground), `M` Moy's start, `o` coin, `^`
spikes, `D` door, `F` flag, `c` the cloud (a solid thing, two cells wide so
Moy stands on it whole), `k` the keys and `a` the A button drawn on the
ground and `W` the wrench sign (Backdrop), `>` the open right edge. Each
level is one screen of the cart's map, six to a row of screens (a map is at
most 128 cells wide, SPEC.md 3.3), and the starter's code keeps the screen's
corner in `lx` and `ly`, the level's width in `lw` and the camera's x in
`cx`.

### 3.3 Level 1: just go right

```
11  ....................
12  .Mk.................>
13  ====================
14  ####################
```

- **Whole:** Moy's page has "← → held → walk ●●" and "always → fall
  ●●●●●", and no jump. The keys drawn on the ground (#28's cart work) show
  ← and →. Nothing on the level wants a jump.
- **The idea, shown:** a rule is something that happens and what it does:
  when a key is held, Moy walks. The walk is the first strip on Moy's page
  when Junior opens.
- **No star.** Nothing is missing, so there is nothing to fix.
- **Its hint** is the "can't move" hint (§4.2): a child stalls on this
  level only when the walk was taken out.
- **Its target** is the walk on Moy's page, which every level needs; the
  "can't move" hint covers it on every level (§4.3).

### 3.4 Level 2: an event

```
11  ....................
12  .M..aW..............>
13  ======...===========
14  ######...###########
```

- **Missing:** the jump. Moy's page has none, and the gap is three cells
  wide: Moy walks into it, falls out of the level, and the level starts
  again.
- **The idea:** an event: when a key is pressed, something happens.
- **In the game alone,** the A button drawn on the ground at the gap's edge
  names the button (jump is on A, never on up: owner, 2026-12-01), and the
  wrench sign beside it says the rest is to be made
  (§3.12).
- **Taught fix:** Moy's page, "+ rule", "A pressed", the strip's +, "jump".
  The jump tile comes at 3, which clears the gap.
- **Other fixes that count:** a jump on another key, or "always → jump" (Moy
  hops across); the gap filled with Ground, or bridged with a solid thing, on
  the Map.
- **Hint 1:** Moy, the jump tile ringed with dashes, and a "?".
- **Hint 2:** the hand on the Rules tab (if it is not open), on Moy's page,
  on "+ rule"; once the picker is open, on "A pressed", then on the strip's
  +, then on "jump". The bubble shows the whole strip in small: A pressed →
  jump.
- **Its target** is a jump on Moy's page, which Levels 3 and 4 need (§4.3).

### 3.5 Level 3: a number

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
- **Taught fix:** the jump's number to 5 or more.
- **Other fixes that count:** gravity down to 3 or less, the jump left at 3
  (the moon answer); the wall erased on the Map.
- **Hint 1:** Moy's jump arc stopping against the wall, and a "?".
- **Hint 2:** the hand on the jump tile's number; once the number picker is
  open, the hand on more dots. The bubble shows jump ●●● → jump ●●●●●●.
- **Target missing:** where Moy's page has no jump tile (the jump taken out
  again), the hint is Level 2's (§4.3).

### 3.6 Level 4: an event and an action (sound)

```
 9  ................#...
10  .......o.o.o....#...
11  .....o.......o..#...
12  .M..............D...>
13  ====================
14  ####################
```

The wall at column 16 runs to the top of the level, and the coins hang where
only a jump reaches them, so the level needs Level 2's jump (§4.3).

- **Missing:** the coins are silent. The coin's page has "Moy bumps me →
  score +1, goes".
- **The door's face:** a coin with a music note.
- **The door goes** when a sound starts in a frame in which Moy bumps a
  coin, whichever rule played it.
- **Taught fix:** the coin's page, the bump strip's +, a sound (any of the
  ready sounds, or a recording).
- **Other fixes that count:** "Moy bumps coin → a sound" on Moy's page; the
  door opened another way.
- **Hint 1:** a coin, a speaker with no waves, and a "?".
- **Hint 2:** the hand on the coin's page tab, on the bump strip's +, on the
  sound tile. The bubble shows the strip with the sound added.

### 3.7 Level 5: a condition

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
- **The door goes** when the level starts again, or a counter goes down,
  while Moy is on the spikes, whichever rule did it. It stays open for the
  rest of the run; an edit starts the run again, door and all, so every edit
  is tested afresh.
- **Taught fix:** the spikes' page, "+ rule", "Moy bumps me", "level again".
  Testing it is walking or jumping onto the spikes, which is how a child
  checks it anyway; the level starts again and the door is open.
- **Other fixes that count:** the rule on Moy's page; the door opened another
  way.
- **Hint 1:** Moy standing on the spikes, smiling, and a "?".
- **Hint 2:** the hand on the spikes' page tab, on "+ rule", on "Moy bumps
  me", on the strip's +, on "level again".

### 3.8 Level 6: what comes next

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
  in order, left to right (a cheer, then the next level) (owner, 2026-12-01,
  Q6).
- **Taught fix:** the flag's page, "+ rule", "Moy bumps me", "next level".
- **Other fixes that count:** the wall erased, so the open edge works.
- **Hint 1:** Moy beside the flag, the flag with a "?".
- **Hint 2:** the hand on the flag's page tab, "+ rule", "Moy bumps me", the
  strip's +, "next level".

### 3.9 Level 7: a repeat

```
 8  ################...#
 9  ...................#
10  ...................#
11  ...................#
12  .M................F#
13  =====cc--------->===
14  #####...........####
```

- **Missing:** the cloud stands still at the gap's edge. It is a solid thing
  (§2.1), so Moy can stand on it, and its page has no rule.
- **Only the cloud crosses.** The ceiling runs from the level's left edge
  over the gap, three cells over Moy's head, so a jump of any number the
  picker gives stops under it and the gap is too wide to jump. The ceiling
  once began at column 4, and a jump of 5 from the start went over it and
  along its top to the flag (owner, 2026-12-02); filling the four cells to
  the edge closes that, with less brick than filling the sky above the gap
  (the design proposal of 2026-12-02, MR !51, §10.1).
  `tests/test_moys_jump.py` searches every play of ←, → and A with the
  ladder's walk and fall and finds no way to the flag on the still cloud.
- **The cloud's track** (`-` and `>`, Backdrop) is dashes along the cloud's
  row from the gap's left edge to its right, ending in an arrowhead: the
  cloud reads as something that goes across, not a ledge.
- **The idea:** a repeat: "always" does its actions every moment.
- **Taught fix:** the cloud's page, "+ rule", "always", "move → ●".
- **What move does:** the cloud goes back and forth between the gap's two
  sides, because a moving thing turns round at Ground and at the level's
  edges. Moy, standing on it, rides it across (§2.1) and walks off onto the
  far side, where the flag Level 6 fixed ends the level, so the level needs
  it (§4.3).
- **Other fixes that count:** gravity 0 (Moy walks across the air), a
  faster walk with a bigger jump (walk 6 with jump 10 clears the gap under
  the ceiling), the gap filled with Ground or with solid things.
- **Hint 1:** the cloud with an arrow and a "?", and Moy waiting.
- **Hint 2:** the hand on the cloud's page tab, "+ rule", "always", the
  strip's +, "move". While the cloud's solid switch is off (Moy falls
  through it), the hand points at the switch first.

### 3.10 The free level, and the spare thing

- **The free level** is the Map's dashed new level page: ground, Moy at the
  start and the flag. Once Level 7 is beaten it pulses until it is opened:
  until the cart has a level after the ladder's.
  Its flag works, because the flag's kind has its rule now (L3).
- **A spare thing, the critter,** waits in the Things drawer with two rules
  of its own ("always → move → ●", "Moy bumps me → level again"). It stands
  on no level, so no level's Rules shows its tab (the tabs are the level's
  things'). Stamped on the free level, it brings its rules with it and its
  tab shows there, which is the model in one stamp.

### 3.11 Beaten, skipped and finished

- **A level is beaten** when the game moves on from it while Moy is in its
  right quarter; the last level moves on into the game's YOU WIN (its
  `won`). Junior reads this in its frame and in its Play full screen alike
  (§4.1). A rule that skips a level from its start ("always → next
  level") moves the game on, but beats nothing.
- **A beaten level** of the six gets a star on its Map thumbnail; Level 1's
  thumbnail has no star. Each thumbnail also wears its level's new thing
  (the keys, the gap, the wall, the coin, the spikes, the flag, the cloud),
  so a grown-up can see what each level is about.
- **Skipping** is tapping a later level on the Map, which plays it; nothing
  else is needed and nothing is lost.
- **Finished** is all six stars (Levels 2 to 7), in any order and by any
  fix. Then comes "you made a game" (§4.5).

### 3.12 The first play, and a child who only plays

- **The first play** (#28's H1) is the built-in Moy's Jump, from Games, in
  Play. Junior is not there, so there are no hints and no stars (rule L1):
  the game alone carries it. Level 1 is whole, so the first play works: the
  keys on the ground, a walk, and the open edge to Level 2. On a touch
  screen the touch controls play it (§3.13).
- **Level 2 is where the built-in stops.** It has no jump, and its gap wants
  one. At the gap's edge the A button is drawn on the ground beside the
  **wrench sign**, Moy with a wrench on a signpost: the cart's own art, the
  picture of the first open's card (§4.5). It says "to be made" without a
  word, and stays as a picture once the jump is made. The child presses A
  and nothing happens; Moy walks into the gap and the level starts again.
  The game ends when the child quits from the pause card, whose key the key
  chip names (#28) or the touch controls' back control opens (§3.13), and
  that first end is H2's moment: the hand on Make.
- **The first make** copies Moy's Jump and opens the copy in Junior on
  Level 2, the gap in the frame and H3 on the missing jump (§4.6). H3's rule
  is Level 2's fix, so H4's Play takes Moy over the gap the first play
  stopped at, and the ladder goes on from Level 3 with Junior's hints.
- **A child who only plays** meets Level 1 and the gap each time they open
  the built-in. The console's other games are beside it in Games, and once
  the child has a copy, it is in Mine and plays as far as they have made it,
  to YOU WIN when it is finished. The built-in never changes, so a younger
  brother or sister meets the same first play (Q11).

### 3.13 Touch controls beside the game

(owner, 2026-12-01, Q9)
- **Wherever touch is the input** (Play, Junior's frame, the browser
  console on a touch screen), the game has touch controls at its sides: a
  d-pad's arrows on one side, the action on the other, and a small back
  control among them that opens the pause card.
- **Beside the game, never over it.** They stand in the margins the game
  leaves; where a screen leaves none, the game is drawn smaller between
  them. In Junior's frame Moy's hint bubble keeps its corner (§4.4).
- **Touch is the input** on a host with a touch screen until a key or pad
  press is seen; that press hides the controls, and a touch on the screen
  brings them back.
- **They press the cart's buttons,** as the keys do, so the cart sees no
  difference (rule L1). On touch, a hint's key pictures are the controls'
  own: the controls' A rather than a key cap. Wherever a hint or a tile's
  word names a button, it names it as the input in use draws it (the
  keyboard's key, the T-Deck's, the pad's, the touch controls' letter),
  through the shell's hint path (`MOY_UI_ACT_GAME_A` in
  `native/moy_ui/moy_ui.h`), never a written "A" or "up".
- **The back control is #28's way out on touch.** It answers #28's Q1 (a
  way out of a game on a touch screen) for every game, in Play and in
  Junior.

---

### 3.14 Catch the Stars, the second starter

The second starter (§9's phase 5): Moy on the ground catching what falls,
with the counters (§2.4) whole from its first level. Its look calls are this
section's (2026-12-02, phase 5), each waiting on the owner's eye.

- **The hero is Moy,** with Moy's Jump's body and "always → fall 0": a game
  seen from the side with no pull, Moy walking the ground under "← → held →
  walk 2" and no jump. Each level is one closed screen: ground across, a
  brick at each side, clouds behind.
- **What falls is a thing of its own kind,** each a picture of the sheet's
  free tiles: the star (yellow), the moon (a white crescent), the comet
  (blue, with a tail). Each page holds "Moy bumps me → score + 1, goes",
  "bumps the ground → hearts − 1, back to start" and "always → move down"
  (the comet at 2, twice the star's speed).
- **The counters:** the score (the star's picture and the number) and the
  hearts (a heart once for each, from 3). The level's page holds "hearts
  reach 0 → hearts + 3, the level again".
- **A level ends when nothing is left to catch:** the starter's hidden doors
  move to the next level once no star, moon or comet is on it, and past the
  last level the game's YOU WIN.
- **The ladder,** three levels:
  - Level 1 is whole (three stars), and earns no star.
  - Level 2: the moon hangs where it is: its page lacks "always → move down".
  - Level 3: the comet is caught for a point again and again and never goes:
    its "Moy bumps me" lacks "goes".
- **It is an official cart no store is seeded with** (`"seed": false`): the
  release lists it and a console gets it from there, so no shelf or image
  changes with it. Seeding it is the owner's call.
- **Its Junior field names a goal,** the score (§8.3): Moy's hints read its
  rise as progress, and the game moving on beats a level wherever Moy
  stands.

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
- **Stalled:** 10 seconds of play without a new furthest point, or three
  restarts of the level or touches of a thing that does not work yet
  (§4.4) without one. Hint 1 shows.
- **Still stalled:** another 10 seconds of play, or two more restarts or
  touches, or the hint followed (§4.4). Hint 2 shows.
- **The timing (owner, 2026-12-02: "very hard since you don't really know
  how to pass each level").** It was 15 seconds and restarts alone, and a
  child saw nothing of what was wrong before it. The goal card (§4.4) now
  says what from the level's start, so hint 1 is the next step (which tile)
  and comes sooner, and pushing against the closed door counts as trying.

Watching progress rather than a fixed spot keeps it true when the child has
moved the gap or the wall: wherever Moy stops making progress is where the
child is stuck.

**The hints that are not a level's:**
- **Idle:** 30 seconds on the starter with no play and no edit. The bubble
  shows a hand tapping the game, then ← →.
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
- **A target** is a tile on a page that a hint points at (Level 2's is a
  jump on Moy's page, Level 3's the number of that jump): the action the
  level's challenge names, anywhere on its page. A level also names
  the earlier levels whose fixes it needs to be played at all: Levels 3 and
  4 need Level 2's jump, and Level 7 needs Level 6's flag. The walk, which
  every level needs, is the "can't move" hint's (§4.2) on every level.
- **A missing target:** when a needed level's target is not there, that
  level's hint shows first: Level 2's, for a child at Level 3 or 4 who has
  taken the jump out; Level 6's, for one who skipped to Level 7 and whose
  flag does nothing. A fix made another way (the gap filled, the wall
  erased) can leave a target missing and send an earlier hint; the hint is a
  suggestion, and the level still counts however it is beaten.
- This reads the program only to pick a hint (L2).

### 4.4 How a hint looks and goes

- **The goal card is Moy's resting bubble** from a level's start, while
  the level earns a star and has none (or a level it needs lost its fix,
  §4.3: that level's card), with no wait: what does not work and what
  winning looks like, in pictures. Whose page (the coin, Moy, the cloud),
  the trigger its fix wants (Moy bumps me, A pressed, always) or, for a
  number, the tile whose number it wants, and a "?"; an arrow; then Moy by
  the flag where a flag stands on the level, by the goal counter's picture
  in a cart with one (Catch the Stars), else Moy and an arrow out of the
  open edge. It never shows the missing action: that is hint 1's. A tap on
  it opens whose page on Rules. With **Aa** on: "The coin's page needs a
  rule for the end".
- **The ring:** while the goal card's level is unfixed, its page's tab on
  Rules wears a ring in the hint ink, so the card's first picture and the
  tab to tap match.
- **Moy asks on a touch.** When Moy touches (or stands against, within a
  pixel) a thing of the goal card's page, or a solid thing (a closed door
  or gate), while that level's fix is missing, Moy's bubble shows the
  thing's picture and a big "?" for a second: the silent coin, the closed
  door, the flag that does nothing, the still cloud. The touch counts
  toward the stall (§4.2). The "?" is Moy's, beside the game, not drawn
  over the thing: the playtest is a window docked over the Run slot, and
  Junior never writes into the run (L1).
- **Moy is in Junior's corner,** the bubble beside the game, never over it.
  The bubble holds pictures only: the same tile pictures the Rules page shows
  and a miniature of the game where it helps. With **Aa** on, a short line of
  words goes under them, for the grown-up.
- **Hint 1 starts with the problem:** a miniature of the level the frame
  plays where the hero stopped getting further, six cells square at one
  pixel a pixel, the hero standing at its furthest point; then whose page,
  the missing action dashed, and a "?".
- **The bubble names whose page** the hint's step is on: the thing
  (Moy, the coin, the cloud), or the level's mark.
- **Hint 2's hand follows the child.** It points at the next target on the
  path (a tab, a page, a +, a tile in the open picker). A step on a page is
  pointed at only while that page is open; on another page the hand points
  at the right page's tab, never at the open page's own +. In the picker,
  the tile it points at wears a ring; every other tile stays as it is and
  can be picked. A tap somewhere else is fine: the hand points back at the
  next step. Where the hint's page is open, hint 1 has the hand too.
- **A hint is followed** by a tap on its bubble or on Moy, or under keys
  by the more key (M, a pad's Y), which the hint strip names: hint 2
  shows, and the page its step is on opens on the Rules tab, its strip in
  view and the hand (under keys the focus ring) on the step. A child who
  cannot read is taken to the right thing's page, not told about it.
- **A hint goes when** its level is beaten, or when the child edits the page
  it points at. Moy then shows a small "?" and the hint comes back only if the
  child stalls again.
- **The bubble's ×** hides that level's hints for the session. A tap on Moy
  brings them back.
- **The hand never takes input,** as in #28: a press on it passes through to
  what is under it.

### 4.5 The first open, and the end

- **The first open of a copy:** the frame's game starts on the first
  level that has no star, Level 2 for a fresh copy, so the gap the first
  play stopped at is in the frame. The bubble shows the wrench sign (§3.12),
  the picture the Junior field names as its `card` (§8.3), and an empty
  star for each challenge, until the first tap anywhere (that tap also
  does what it was for) or a hint takes the bubble. A copy opens with the card each time while it has no
  star, so a child who left at the gap meets it again. When the copy is
  #28's first make, H3 takes the bubble instead (§4.6).
- **"You made a game":** when the sixth star lands,
  - the game shows its YOU WIN where the last level was left (the game's
    own, so a sixth star earned on an earlier level, the ladder skipped
    through, meets it when the last level is next played: Junior never
    writes into the run);
  - Moy jumps in the corner for four seconds of Junior's frames, beside the
    card with every star lit;
  - the cart's cover becomes a snapshot of the child's Level 1: its
    bottom-left 64-pixel square, where the hero starts on the ground, at
    twice its size, as the shipped cover frames it;
  - the console's badge **Game Maker** unlocks (a shell badge, §8.4).

  The bubble then shows Play and the pulsing free level; a tap on Play
  plays, and a tap on the free level opens the Map.

### 4.6 The first-run hints

#28's first play and first make are this cart's first two steps (§3.12):
- **H1 and the first play** are the built-in's Level 1 and the gap at
  Level 2. Junior is not in them.
- **H2** points at Make the first time a game ends, which for most children
  is quitting at the gap.
- **H3** is Level 2's hint 2 in #28's form: the hand on "+ rule" on Moy's
  page, then on "A pressed", the strip's + and "jump", with Moy's arc over
  the gap beside the strip. It is a rule added in three picks, not #28's one
  number ("jump 3 → 6"), because the built-in has no jump to change (Q10);
  the hand follows each pick (§4.4). H3 completes when Moy's page has a jump
  on a pressed key, not at the first saved change as #28's one-number H3
  does, so a picked trigger alone does not end it. While H3 is up, Level
  2's own hints wait, so one hand points, not two; the star still needs Moy
  over the gap. This H3 replaces #28's.
- **H4** (Play) takes Moy over the gap. Then the first-run record is done,
  and Junior's level hints carry the ladder from Level 3.
- **On a handheld** #28's first make is the full Editor, where H3 adds the
  jump's block (`if btnp("a"): jump(3, "a")`) in the Blocks tab, and the browser
  console's Junior carries the rest of the ladder (Q11, Q12).

---

## 5. What the Rules tab gains

The tile kinds and tints are the Junior README's; a new kind, **time**, is
orange. Pictures are 8×8 pixel art grown to the tile, as the README draws
them.

| tile | kind | picture | where | phase |
|---|---|---|---|---|
| **always** (trigger) | when | a circular arrow round a dot | every page, as many rows as the child makes | 1 |
| **bumps** (trigger) | when | the other thing's picture with a yellow star burst at its corner ("Moy bumps me" is Moy's picture) | things' pages; the hero's | 1 |
| **fall n** | move | the hero with a down arrow, and the number's dots; 0 is an empty ring | the hero's page | 1 |
| **move direction n** | move | a thick arrow pointing its way, and the dots | things' pages | 3 |
| **counter ± n** | world | the counter's picture with a + or − badge, and the dots | every page | 5 |
| **counter reaches n** (trigger) | when | the counter's picture, an equals sign and the dots | every page | 5 |
| **bumps the ground** (trigger) | when | a Ground block with the star burst | things' pages | 5 |
| **back to start** | move | the thing's dashed outline and a curved arrow into it | things' pages | 5 |
| **dice** (trigger, "sometimes") | when | a die's five face | every page | 5 |
| **wait n** | time | an hourglass, and the dots (half-seconds) | in any strip | 5 |
| **again** | time | an arrow curling back to the strip's first tile | a strip's last tile | 5 |

- **The solid switch** (phase 3) stands at the top of every thing's page but
  the hero's: the thing's picture with Moy standing on it and a firm edge
  under him, lit when on. A tap flips it as one undo step, and the game
  restarts. It is the picture's flag 0 (§2.1), so the same picture's switch
  is the same on every page that shows it.
- **always** is a strip with no condition. A page has as many always rows
  as the child makes, and as many "level starts" rows, each with as many
  actions as it lays out (owner, 2026-12-01: "why can't i have multiple
  stuff on always?"), like two forever scripts in Scratch; every trigger is
  offered in the picker whatever rows the page already has. The always rows'
  actions run every frame after the page's other rules, in the page's order.
- **move** steps the thing along its direction each frame and turns it
  round at Ground, at a solid thing and at the level's edges. Its picker is
  the four arrows and then the number. A thing's direction is kept per
  thing, so each cloud turns on its own. A moving solid thing carries a hero
  standing on it and pushes one it walks into (§2.1): that is what makes the
  cloud a platform, and a child can make anything one ("I can stand on
  coins").
- **bumps the ground** fires once as a thing starts touching Ground at any
  side of it, on every thing's page, the hero's too ("Moy bumps the ground"
  is a landing). **back to start** puts a thing where its level's scene
  placed it, and its move goes its rule's way afresh; the hero's start is
  its body's, so the tile is not on the hero's page.
- **The dice** is the random tile: "sometimes", a trigger that fires on a
  frame by chance, about once in 90 (once a second and a half in a 60 fps
  game), so "sometimes → move up" makes a thing hop now and then. It has
  no number, as no trigger has. It is the block `dice`, `rnd(90) < 1`.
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
  - every thing ringed, with its dot, and a solid thing hatched inside its
    ring, as Ground is.

  It stays on until switched off. Off, the page shows the pictures as the
  game does, Backdrop faded.
- **Wider and narrower** stand in a column beside the open level's page, at
  its top: wider is a dashed key with a + over an arrow pointing out, the
  dashed look of the new level's page; narrower a plain key with a − over
  an arrow pointing back. Under them the level's screens are a row of
  little pages, as many lit as it is wide, of three. Each tap is a screen
  more or less, and one undo step. A key with no further to go is dim and
  takes no tap. With keys, → past the page's last column reaches wider.
  - The page shows a screen of the level at a time, and a drag pans it.
  - A screen added comes with the ground across its foot, as a new level
    does.
  - Narrower hides the last screen. What is on it stays, and wider brings
    it back.
- **Where a wide level lives.** The first time a level is made wider its
  cells and things move from its screen to its **home**, a row of three
  screens below the one-screen levels (two homes to a row of the map, from
  the third row of screens: level n's at column (n mod 2) × 60, row (2 +
  n div 2) × 15). The screen it left is empty. It stays home: Undo and
  narrower make it one screen wide there, where it plays as it did. The
  move drops the map's undo steps, as a new level does, and the level's
  things' steps.
- **A level's width is the cart's setting** `screens<n>` (the cart's
  `config.json`, beside the Make it mine values), which the starter's code
  reads with the `setting` block when the level starts. A level without
  the setting is one screen in its place among the one-screen levels. Only
  a cart whose Junior field names `screens` (§8.3) has the keys, since its
  code is what reads the width.
- **The sky** is the first stamp of the Backdrop drawer, a tile of the sky's
  colour. A tap on it changes the sky to the next of six: day blue, dusk
  orange, night navy, pink, green and grey. The game restarts in it, and Undo
  takes it back. The sky is the game's, one for every level. In the cart it
  is the colour of the drawing code's `cls`.

### 6.2 Paint

- **The things' tray becomes the same three drawers,** plus the **backdrop
  picture**, a tile of its own in the Backdrop drawer, a little landscape.
- **The backdrop picture is game-sized** (160×120 for the starter) and drawn
  at the biggest whole scale the work area holds, 3× (480×360) at most
  (2× on a 1024×600 desk), with the tools in a row above it:
  - the pencil in three sizes;
  - the bucket;
  - the eraser, which clears to show the sky;
  - no mirror.
- **It paints through Paint's document model** (`PaintDocument` in
  `runtime/toolkit/paint_doc.py`) over the cart's image `backdrop.moyimg`.
  A stroke is one undo step of Junior's.
- **In the game** it is drawn after the sky and before the map, at half
  the camera's x (`(lx - cx) / 2`), so on a wide level it scrolls at half
  the level's speed and on a one-screen level it stands still. On a wide
  level it is drawn twice, side by side, so it never runs out before the
  level's end.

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
  (`jump(3, "a")` inside `if btnp("a"):`). A rule is found by what was picked,
  not by reading.
- **What a child added is real code.** "always → fall 5" is a block and the
  line `fall(5)` in Moy's loop, and a bump is one `if`: the Code tab shows
  them among the starter's own procs.
- **Back to Junior** stays open while Junior can read every block (§8.1).
  Grow writes the manifest's `"editor": "grown"` in place of `"junior"`, so
  a grown cart opens in the full Editor with its band after a reboot too;
  Back to Junior writes `"junior"` again.

---

## 8. How the cart and the full Editor carry it

### 8.1 Rules are blocks

The rules are the Blocks tab's program (`blocks.json`), as today. The new
tiles are new Moybyte-side blocks in the catalog (`runtime/editors/blocks_catalog.py`),
each compiled by `runtime/editors/blocks.py` to verbs the cart API has, through
helpers emitted only where used:
- **bump:** the edge of the overlap, the last frame's answer kept on the
  thing; with a solid thing it counts edge contact, the body's stand on it
  or stop against it;
- **solid at / top of solid:** a point is solid where its map cell's
  picture has flag 0 or a thing whose picture has it covers it (`fget`,
  `mget` and the scene's rows): what the body's walls, floor and ceiling
  read;
- **ride step and stand:** the hero moved by the step of the solid thing it
  stands on, and pushed out of one that moved into it, then the thing it
  stands on noted for the next frame;
- **move direction n:** n half-pixels a frame along the thing's way, kept
  on the thing; it turns round at Ground, at a solid thing of another kind
  and at the edges of the screen it is on (on a wide level, of that one
  screen), and a solid mover pushes the hero (§2.1);
- **bumps the ground:** the block `ground_bumps`, the edge of a Ground cell
  at a side of the thing's 8-pixel box (`_gbump`), kept on the thing;
- **back to start:** the block `actor_home` (`_home`): the scene's place of
  each live thing of a kind, noted the first time one of them goes back
  (the nth of a kind the scene's nth), then the thing put there;
- **counters:** the block `counter` (`_counter`) in the drawing code, one a
  counter: its variable, its picture, how it shows, where it is drawn and
  the number the variable starts the game at; "counter ± n" is the
  variable changed by ±n; "reaches" is the block `counter_reaches`
  (`_reach`), the counter's last value kept under a key of the rule's own in
  the program (`_RCH`);
- **wait and again:** the blocks `tl_wait` (n half-seconds, 1 to 10) and
  `tl_again`. A strip (an `if`, or `always`) that holds one compiles to a
  timeline: its body cut at each wait into parts, the part due this frame
  run (`_tl`), a wait the next part after its time (`_tl_next`, read from
  `time()`), the last part the end, or with again the start (`_tl_end`).
  Its place is kept on the thing's flags, or for the level's page in the
  cart's `_TLS`, under a key of its own in the program. Outside a strip the
  two blocks do nothing. Junior adds a tile before a strip's again, so
  again stays its last.

**Junior's wait is not the Blocks tab's.** The Blocks tab's "wait" makes its
whole script a thread that waits while the frames pass, and its "forever"
runs its body once a frame (`runtime/editors/blocks.py`'s `_TIMED`). A
child's "wait" pauses one strip of a thing's page and "again" starts the
strip over, each thing in its own place, so Junior's is its own block.

The starter's procs are what its action tiles call, as walk and jump are
today (`_PROC_ACTIONS`):
- `walk(speed, way)` and `jump(height, way)` move the hero the way their
  strip's key names (§2.3);
- `fall(n)` sets the frame's pull;
- `sound(n)` plays a sound and tells the doors one played;
- the body proc, a bare call, stays hidden. It stops the hero at Ground and
  at the solid things (the actors whose picture has flag 0, read with
  `fget`), and moves a hero standing on one by that thing's step (§2.1).

The solid switch is no block: it is the picture's flag in the flags file
(§8.2).

The Blocks tab shows every one of these blocks, so Back to Junior stays open
after a visit to the full Editor.

### 8.2 The rest of the cart

| what | where it lives |
|---|---|
| the kinds | the flags file's bit 0 (Ground, and a solid thing's picture) and the scenes' actors (Things), as today |
| the backdrop picture | the image `backdrop.moyimg`, a paint image, drawn with `image("backdrop")` |
| the sky | the colour of the drawing code's `cls` |
| a level's width | the cart's setting `screens<n>` (§6.1), read with `setting` |
| the doors | the starter's hidden code |
| the challenges | the manifest's Junior field (§8.3) |
| stars | the console's settings (`junior_stars`), keyed by the cart's path, never the cart |
| dismissed hints | Junior's session, never kept |

### 8.3 The manifest's Junior field

A Moybyte-side field beside `"editor": "junior"` (`junior` in
`docs/app_api_v1.md`'s table), in Moy's Jump's manifest and so in every copy
of it. It names the hero (the thing Junior's pages, Map and Paint treat as
the body), the sheet tile of the first open's card (`card`, §4.5; without
it the card shows the hero), the most screens a level can be (`screens`,
§6.1; without it every level is one screen) and, for each level, its hint: the page, then the rule it
suggests (`rule`: a trigger and an action, the Rules tab's own keys), an
action to add to a strip of that trigger (`add`), or the action whose
number to raise (`number`); `solid` when the page's solid switch must be
on; the earlier levels it needs (§4.3); and `"star": false` for a level that
ships whole (Level 1), whose hint is the "can't move" hint and which earns
no star. The action is the target.

```json
"moybyte": {
  "editor": "junior",
  "junior": {
    "hero": "moy",
    "card": 15,
    "screens": 3,
    "challenges": [
      {"page": "moy", "rule": ["held:lr", "walk"], "star": false},
      {"page": "moy", "rule": ["press:a", "jump"]},
      {"page": "moy", "number": "jump", "needs": [1]},
      {"page": "coin", "add": ["bump:moy", "sfx"], "needs": [1]},
      {"page": "spikes", "rule": ["bump:moy", "again"], "needs": [1]},
      {"page": "flag", "rule": ["bump:moy", "next"]},
      {"page": "cloud", "rule": ["always", "move:right"], "solid": true, "needs": [5]}
    ]
  }
}
```

The hint's first picture (the problem) is drawn from the same keys.
- A cart without the field is a Junior cart with no challenges: Junior shows
  no level hints, only the general hints (§4.2).
- `goal` names a counter whose rise is progress (Catch the Stars' score,
  §3.14): without it the hero's furthest point to the right is, and a level
  is beaten only with the hero in its right quarter as the game moves on;
  with it the game moving on beats the level wherever the hero stands.
- A child's own game has none unless it was copied from a starter (Moy's
  Jump, and Catch the Stars).

### 8.4 The badge

**Game Maker** is a console badge (`SHELL` in `runtime/system/achievements.py`).
Junior sends it when any copy of a starter has a star on every challenge
that earns one. The cart
sends nothing, so the kid's copy needs no achievements of its own.

### 8.5 No new verbs, no moy-spec change

Everything above compiles to `fget`, `mget`, `sfx`, `image`, `spr`, `cls`,
`map` and the scene verbs. The blocks, the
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
   - its levels laid out as §3: Level 1 whole and without a jump, the six
     challenges, the wrench sign, the doors, the critter, the free level;
   - solid things: the switch, the body's stop, riding and pushing (§2.1),
     and their mark in "show me";
   - move;
   - the Junior field;
   - stuck detection and the two hint tiers, the general hints;
   - stars, skip, the badge and the end;
   - the touch controls beside the game, with their back control (§3.13),
     and the first open's card.

   The built-in loses its jump in the same change that brings its hints, its
   stars and #28's hand-over with the new H3 (§4.6), so no build carries an
   unfinished Moy's Jump that Junior cannot guide. Its goldens and the
   first-run journey test move with it.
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

The draft was walked as each of the four, and walked again after each round
of the owner's answers (one cart and no code in Junior; then Q4 to Q11).
Every failure is listed with its answer; *revised* marks an answer that
changed the draft, and the change is folded into §1–§9.

### 10.1 A 6-year-old alone, who cannot read

| failure | answer |
|---|---|
| She sees a broken game and thinks the console is broken. | *Revised:* her first play's Level 1 is whole, a walk to the right (§3.3). The first thing that does not work is Level 2's gap, beside the wrench sign, the picture of the first open's card (Moy, a wrench, six empty stars, §4.5); each level's new thing is the only new picture in it; the doors wear the missing idea. |
| She plays Moy's Jump from Games, presses A at the gap and nothing happens, and nothing in Play says why. | *Revised:* the A drawn at the gap's edge and the wrench sign say a jump is to be made; quitting brings #28's H2 to Make, where her copy opens on that gap with H3's hand on adding the jump (§3.12, §4.6). Junior's hints do not reach Play (rule L1). |
| She never plays in the frame: "tap the game to play it" is words. | *Revised:* the idle hint (§4.2), a hand tapping the game, then the arrows. |
| On a P4 used by touch alone there are no keys: she cannot play, get stuck, or get out of the game. | *Revised:* touch controls beside the game wherever touch is the input: the arrows on one side, the action on the other, and a back control (§3.13, owner Q9). The back control answers #28's Q1. |
| H3 asks for a whole rule, three picks, and the picker shows nine key tiles and the bumps; she cannot pick one by a word. | Hint 2's bubble shows the strip in pictures, the hand goes pick by pick, and the tile it points at wears a ring in the picker (*revised*: the ring). Nothing else changes, and any tile works. |
| She does not know which + to tap. | Hint 2's hand points at the + itself. |
| A hint or the touch controls cover the game while she plays. | The bubble and the controls stand beside the frame, never over it (§3.13, §4.4). |
| She bins the walk rule and Moy freezes. | *Revised:* the "can't move" hint (§4.2); Undo too. |
| An edit restarts the level and she loses her place. | A shipped level is one screen, so the place is a few steps away. |

### 10.2 An 8-year-old who skips everything

| failure | answer |
|---|---|
| He closes the first hint with × and later stalls with no help. | *Revised:* × hides that level's hints for the session, not every hint for good as #28's × does; a tap on Moy brings them back. |
| He skips to Level 7 from the Map, and the flag does nothing. | *Revised:* a level names the earlier fixes it needs (§4.3), so Level 7's stall shows Level 6's flag first while the flag has no rule, then the cloud's. |
| He skips to Level 3, which has no jump to make bigger. | Level 3 needs Level 2's jump, so Level 2's hint shows first (§4.3). |
| He only wants to play. | Level 1 plays whole and the built-in stops at Level 2's gap; Games holds the console's other games, and a copy he makes is in Mine and plays as far as he has made it (§3.12, Q11). |
| He gets past every level with the Map (Ground over the gaps, the wall erased, the doors erased or switched off solid). | Accepted (§1): the stars count. The thumbnails' pictures say what each level was about, and the ideas wait in the free level and the second starter. |
| He writes "always → next level" and expects every star. | *Revised:* a level is beaten only when the game moves on with Moy in its right quarter (§3.11). |
| He wants the badge after skipping. | The Map shows the empty stars; the badge needs all six (§3.11). |
| He is bored of platformers. | Paint and Music are always open; Catch the Stars is the second starter (phase 5). |

### 10.3 A parent glancing over

| failure | answer |
|---|---|
| The game looks buggy. | Its card in Games and in Make says it is unfinished on purpose (§3.1), and the gap wears the wrench sign; with **Aa** on, each hint has a line of words ("Moy's page: A pressed, jump", the A drawn as the input in use names it). |
| They cannot see how far the child got. | The Map's stars and each level's picture (§3.11). |
| They worry the child broke the console's game. | It is the child's copy; the built-in in Games stays as it shipped, and Make offers a fresh copy. |
| On a handheld, the console's first game stops at Level 2 and there is no Junior. | A handheld is made in the browser (owner, Q11): the browser console's Junior finishes the copy, with its hints. #28's first make there adds the jump in the full Editor's Blocks tab (§4.6, Q12). |
| "always → a sound" makes a constant buzz. | *Revised:* a strip's sound does not start again while it plays (§5). |
| They see the child "cheat" by erasing a wall. | By design that is a fix (§1); the level's picture says what it was for. |
| They want to see the real code. | Junior shows none. Grow opens the full Editor on its Blocks tab with the child's last rule selected, and its Code tab holds the same program (§7). |

### 10.4 A child who breaks it on purpose

| failure | answer |
|---|---|
| Gravity 0, then a jump: Moy flies off the top for good. | *Revised:* at fall 0 nothing pulls and A is a dash the way Moy faces; the level's ceiling stops a walk up (§2.3). |
| Gravity 10: the jump barely lifts. | It is an experiment; stall sends Level 3's hint, whose bubble shows the gravity's number beside the jump's. |
| The walk binned on Level 1: Moy stands still. | The "can't move" hint (§4.2); Undo too. |
| The jump binned after Level 2: Moy cannot reach Level 4's coins. | Level 2's hint shows first (§4.3); Undo too. |
| Ground stamped everywhere, Moy's start included. | *Revised:* the buried hero is lifted (§2.3); the stall hint shows the eraser. |
| The ground picture moved to Backdrop: Moy falls through every level. | *Revised:* the "falling through" hint shows "show me" and the Ground drawer (§4.2); Undo, or drag it back. |
| Moy moved to the Ground drawer: there is no hero. | *Revised:* the "no hero" hint (§4.2); Moy's rules wait on the dashed page (§2.1). |
| "always → level again": the level restarts every frame. | *Revised:* the runaway hint lights the strip and points at Undo (§4.2). |
| "Moy bumps me → score +1" on a thing that stays: 60 points a second. | *Revised:* a bump fires once per touch (§2.2). |
| Jump 10 and walk 10. | The ceiling holds it; it is a fun game, and the stars still need Moy through each level. |
| Every thing switched solid, coins and spikes included. | Moy stands on coins and spikes. A bump on a solid thing is the landing or the walk into it (§2.2), so the coins still score and the spikes still start the level again: the switch is the lesson. |
| The cloud switched off solid on Level 7: it moves, and Moy falls through. | *Revised:* Level 7's hint 2 points at the switch first (§3.9). |
| A moving solid thing walks into Moy, who stands against a wall. | *Revised:* a push that would put Moy into Ground does not happen; the thing turns round (§2.1). |

---

## 11. Questions for the owner

The answered questions keep their question and record the decision. An open
question has a recommendation, and the design above assumes it.

- **Q1. Which cart the first make opens.** *Decided (owner, 2026-12-01):*
  one cart. Moy's Jump is the unfinished starter, so #28's first make copies
  Moy's Jump, and its H3 is Level 2's fix (§4.6).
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
- **Q4. Two levels named spikes.** The owner's first ladder had spikes at
  its number level and at its condition level; things pass through, so the
  first spikes would not stop Moy before the later level taught them to
  hurt. *Decided (owner, 2026-12-01), as recommended:* the number level
  (Level 3) is a tall wall of Ground, and the spikes first appear at the
  condition level (Level 5).
- **Q5. Levels not blocked by what they lack** (the coins, Level 4; the
  spikes, Level 5). *Decided (owner, 2026-12-01), as recommended:* the wall
  with a door whose face shows the missing idea and which goes when the game
  sees it work (§3.2), rather than leaving those levels beatable unfixed.
  With solid things (Q7), the door is a solid thing.
- **Q6. What "order" means.** *Decided (owner, 2026-12-01), as
  recommended:* what comes next: the flag gets "next level" (Level 6), and
  the hint's strip shows a cheer, then the next level, so order is seen.
- **Q7. The cloud as a platform.** The draft said a moving thing cannot be
  Ground and proposed a "carry" action. *Decided (owner, 2026-12-01),
  reversed:* "A moving thing cannot be Ground — why not? A moving thing can
  have collision." A thing has a solid switch on its page; a solid thing is
  stood on and blocks like Ground, keeps its rules and can move, and a hero
  standing on it rides it. The cloud is a moving solid thing, and "carry" is
  gone (§2.1, §5).
- **Q8. The sky's one tap.** *Decided (owner, 2026-12-01), as recommended:*
  a tap steps through six skies, rather than opening a palette (§6.1).
- **Q9. Touch controls.** *Decided (owner, 2026-12-01):* yes, on the SIDES
  of the game, the arrows on one side and the action on the other, beside
  the game and not over it, wherever touch is the input. A small back
  control in the set is the way out on touch, which answers #28's Q1
  (§3.13).
- **Q10. Level 1.** The owner's ladder makes every level impossible until
  one idea is added, the first an event (the jump), but with one cart
  Level 1 is also the first play, where Junior's hints do not reach.
  *Decided (owner, 2026-12-01), the owner's variant of the
  recommendation:* Level 1 is "just go right", a short, whole, playable walk
  with no gap and no jump needed, and the six ideas return as Levels 2 to 7:
  the jump at a gap (an event), a tall wall (a number), silent coins (an
  event and an action), harmless spikes (a condition), a flag that does
  nothing (what comes next), a still cloud (a repeat). Six stars; the
  built-in stops at Level 2's gap with the wrench sign, and #28's H3 adds
  the jump rule rather than changing a number (§3, §4.6).
- **Q11. An unfinished game on every board.** *Decided (owner, 2026-12-01),
  as recommended:* the unfinished built-in is on every board, and the
  handheld is "supposed to be edited in the browser" (§3.1, §3.12).
- **Q12. #28's H3 on a handheld.** The handheld's first make is the full
  Editor (#28), which no longer has a jump's number to change.
  *Decided (the coordinator, 2026-12-01), as recommended:* "a handheld's
  first make adds the jump block in Blocks; kids on handhelds play and make
  in the browser". H3 there adds the jump's block in the Blocks tab, guided
  by #28's hand as on the other boards, and the browser console's Junior
  carries the rest of the ladder (§4.6). The other way sends the first make
  on a handheld to the browser, which a child alone with a handheld cannot
  reach.
