# Multi-touch (2026-12): contacts from the panel to the cart

**The design for multi-touch**, signed off by the owner on 2026-12-01 with
the decisions below. It serves three goals: the touch pad
(`runtime/shell/touch_pad.py`) holds the stick with one finger while another
taps A or B; palm rejection, so a passive stylus draws; and the cart verb
reads several contacts, for two players on one screen and touch-only games,
the browser on an iPhone included. A phase that lands moves its rules into
the module headers it touches, `docs/moy_cart_api.md` and moy-spec's
SPEC.md, and cuts them from here.

**Decisions (owner, 2026-12-01):**

1. The verb is CORE in moy-spec: a game input, in SPEC.md and its
   conformance, with Python and Lua agreeing verbatim.
2. ONE verb, `touch(i)`. `touch()` is `touch(0)`, the primary pointer,
   exactly today's answer, so every cart and the PICO-8 importer's shim
   keep working; `touch(1)` to `touch(4)` are the other contacts (§5).
3. `mouse()`, Moybyte's TIC-80 tuple, is REMOVED: no cart calls it. The
   compiled `touch` import changes signature, which is free while no
   compiled cart ships; the ABI version moves with it (§5).
4. A cart declares what it needs: `"needs": {"touch": N}` beside the
   `input` hint (§5). A host with fewer contacts refuses it with a
   notice, but for the author's own playtest, and SPEC.md §7.3's buttons
   rule reads "unless its `needs` says otherwise". No capability query in
   v1 (§5.5).
5. The Guition P4 ships without palm rejection: its GSL3680 reports no
   size (§4). Owner, 2026-12-05: palm rejection only where the panel
   reports a size. A rule from how a palm lands (several contacts at once)
   was built against the owner's timed traces and dropped as too fiddly to
   trust; the Guition S3 has none either. The CoreS3 has none though its
   FT6336U reports a size (owner, 2026-12-05: its screen is tiny).
6. Contacts are numbered from 0; while a stylus is down only a palm-sized
   contact is ignored (§4's rules as written); the cap is 5 contacts; a
   contact's place is clamped to the canvas (§5).

## 1. What the chips report

| chip | boards | most contacts | per-contact id | size | sources |
|---|---|---|---|---|---|
| GT911 | T-Deck, Waveshare P4, Elecrow P4 | 5. The configured number is config byte 0x804C, low nibble ("Fingers supported: 1 to 5") | track id, byte 0 of each 8-byte record from 0x814F | a 16-bit "point size" per contact (record bytes 5–6). Also 0x814E bit 6, "Large detect: there is palm touch on touch screen", whose threshold is the chip's own config 0x8051 ("Number of nodes within one palm touch") | GT911 Programming Guide Rev.10, register table and the 0x814E bit list; Linux `goodix.c` (`MAX_CONTACTS_LOC` 5, size reported as `ABS_MT_TOUCH_MAJOR`) |
| FT6336U | CoreS3 | 2 (the FT6x36 family; our driver treats a count above 2 as noise) | touch id, YH bits 7..4 | TOUCH1_WEIGHT (0x07, a byte) and TOUCH1_MISC (0x08, bits 7..4: area); point 2 is 6 bytes on | FocalTech FT6336U application note (TOUCHn_WEIGHT, TOUCHn_MISC); ESPHome `ft63x6` |
| GSL3680 | Guition P4 | 10 in the Linux driver (`SILEAD_MAX_FINGERS`; older firmware stops at 5, which is why the driver once read a `silead,max-fingers` property). What the Guition's RAM-loaded firmware (`gsl_fw_jc8012.c`) does is unmeasured | id in X-MSB bits 7..4, which `silead.c` says not every firmware fills | none: each record is y, x and the id nibble, 4 bytes after a 4-byte header | Linux `silead.c` (`SILEAD_POINT_*_OFF`, `SILEAD_EXTRA_DATA_MASK`) |
| AXS15231B | Guition S3 | the datasheet's §1.2 Touch says "Support two-point detection", and the answer to the read command (`native/moy_input/moy_touchdev.c`'s `AXS_READ`, 14 bytes) carries a count and 6 bytes a point, the FT6x36's layout: on glass (2026-12-19) a finger lower left and one lower right read as two clean points, though every driver we found reads 8 bytes and parses one | none | none: the last two bytes of each point count up report by report | AXS15231B Datasheet V0.5 (2023-03-06) §1.2; ESPHome `axs15231` |

Two facts the design leans on:

- **The AXS15231B is a self-capacitance controller** ("Super
  self-capacitance detection technology", the same §1.2). Self-capacitance
  senses a row and a column, so two fingers on a diagonal read as four
  candidate places: its "two-point" is the ghost-prone kind. The other three
  are mutual-capacitance and resolve each contact.
- **A GT911 lists contacts by track id**, so a driver that reads record 1
  alone hands the pointer to a second finger when the first lifts, mid-drag
  and with no release. The drivers read one record until `bc972cb4a`; §3's
  binding rule is why that cannot come back on any chip.

## 2. The data path

**The cap is 5 contacts** (`MOY_TOUCH_CONTACTS`, `MOY_INPUT_CONTACTS`): the
GT911's ceiling and an iPhone's (`navigator.maxTouchPoints`), and room for
two players each holding a stick and a button, with one spare.

- **The drivers** (`native/moy_input/moy_touchdev.c`) read the count first,
  then that many records, so an untouched read costs what it did with one
  contact; a GT911's probe reads 0x804C, so a part set for fewer than 5
  contacts says so (the touch object's `max`).
- **The set** (`native/moy_input/moy_touch.h`, THE CONTACTS and THE
  PRIMARY) follows each report into contacts whose ids last from press to
  lift, holds the set whole under the no-news contract, and runs the
  primary alone through the held point, so a one-finger session produces
  the pointer it always did.
- **The input table** (`native/moy_input/moy_input.h`, CONTACTS) carries a
  contact set per writing source and merges them each frame, earliest press
  first; Python reads the merge in the pointer's surface with
  `table.contacts(pointer, buf)`, into rows it keeps, so a frame allocates
  nothing. The touch driver is one writer; the browser page (Phase E) is
  another.
- **Measuring**: the touch object's `contacts` lists every contact with its
  size, rejected ones too, and `tools/board.py BOARD touches SECONDS`
  samples it while someone presses the glass.

## 3. The console's rule: one pointer, the primary finger

The shell keeps ONE pointer, the primary finger (moy_touch.h's THE
PRIMARY): no layer, window or app reads a second finger as a pointer, and
the first finger's lift is a lift, never a jump to the second. The
browser's page keeps the same primary: its pointers are a set of the same
C (§7), not the browser's `isPrimary`.

Three readers see the other contacts:

- **The shell's gesture** (`runtime/shell/two_fingers.py`, #242): two
  fingers off a game take the first finger's press from the surfaces and
  turn into the wheel (every list, page and text view scrolls by it) and,
  for the views that zoom (Paint, the Sprite tab, the Map, the Scene), a
  pan by their travel and a zoom by their spread (`inp.fingers`). A
  finger's press waits `HOLD_MS` for a second finger before any surface
  sees it, so the gesture leaves no dot, caret or tap behind; a press on a
  game, or beside its touch pad, never waits.

- **The touch pad** (`runtime/shell/touch_pad.py`, TWO FINGERS): the
  router hands it the primary first, as before, and its `others` takes the
  rest by contact id, so the stick holds a direction while another finger
  holds A.
- **The cart**, through `touch(i)` (§5), sees the contacts that pressed
  inside its game's rect on glass and that no pad control holds.

## 4. Palm rejection

A passive stylus presses a small contact, a finger a middling one, a palm
or the side of a hand a large one. The rules run in the driver's set,
before the primary is chosen, so a rejected contact exists nowhere above
it: not in the pointer, not in the pad, not in a cart. moy_touch.h's PALM
REJECTION is the authority on them; in short, a palm-sized contact is
ignored while a stylus draws (or drew in the last 1.5 s), and on a board
with bounds stylus or none (its `always`; owner, 2026-12-05: a flat palm on
the desk never clicks), a rejected contact stays rejected to its lift and takes contacts
split off it with it, while a stylus draws (or drew in the last 1.5 s) a
GT911's palm flag ignores every contact but the stylus, and a contact that
had the pointer when it was rejected is cancelled with no tap: the pointer
lets go with `cancel` set, and the shell's press is never seen or releases
tapping nothing (`runtime/shell/two_fingers.py`, THE CANCEL). A contact
that lands finger-sized and flattens into a palm pressed before it grew,
so a game sees that press and its lift.

**The classes, and why there.** A passive stylus nib is a 4–6 mm disc or
dome, an adult's fingertip contact about 8–10 mm and a child's less; a palm
heel or the side of a writing hand is well past 25 mm, above most flat
thumbs. So SMALL sits under a fingertip and LARGE over a thumb, and a
contact is SMALL only once its first three sizes all read small, because a
finger's contact starts small and grows as it flattens. The bounds are in
each chip's own unit, a board's `palm_small`, `palm_large` and
`palm_near` (board.toml `[profile.touch]`, read by
`native/moy_input/moy_input_task.c`); a board that names none rejects
nothing. The Waveshare P4 sets them from the owner's presses
(its mpconfigboard.h); the T-Deck and the Elecrow P4, whose GT911s report
a size, have none measured yet, and the CoreS3 none by decision 5.

**Setting a board's bounds.** `tools/board.py BOARD touches` while a person
presses a stylus, a fingertip, a flat thumb and a palm, ten presses each;
each bound goes halfway between its two neighbouring classes. Where a
stylus and a fingertip overlap, SMALL stays off on that board.

| chip | what the rules read |
|---|---|
| GT911 | its point size (undocumented unit; Linux reports it as touch width), and the large flag |
| FT6336U | area << 8 \| weight; a field that reads constant is absent. With 2 contacts on 2" glass a palm takes the second slot |
| GSL3680 | nothing: no size, so no palm rejection (decision 5); a stylus works as a finger |
| AXS15231B | nothing: no size, so no palm rejection (decision 5); a palm, if it lands, is a contact |
| browser | `pointerType` "pen" is SMALL by type (an Apple Pencil or an active pen, whose palm the OS already rejects); a "touch" pointer's `width`/`height` in CSS px, the larger, with no SMALL by size; the default (1 × 1) is no size. moy_touch.h's THE PAGE has the bounds |

## 5. The cart verb and the declaration

`touch(i)` and `"needs"` are moy-spec's (SPEC.md §7.3, format level 2), with
its cases in its `conformance/touch.json`; Moybyte's half is in
`docs/moy_cart_api.md` (the verb, the declaration, the compiled import) and
the module headers that carry it: the slots in `native/moy_input/moy_input.h`
(CART SLOTS), fed each frame by `runtime/shell/console_input.py`'s
`_publish_contacts` (a contact pressed off the game's picture, on a pad
control, or while another desk window has the pointer is not the cart's, and
slots 1..4 are clamped to the canvas), read by the Python tier through the
run's slots and by the Lua and compiled tiers through the snapshot
(`native/moycore/moycore_run.h`'s SNAP_SLOT); the kernel front maps each
contact through the same `map` op as the pointer (`native/moy_play/moy_play.c`).
A linked match has no contacts and no pointer, and a cart that declares
`needs` is never offered for nearby play (`runtime/shell/play_sheet.py`).
`mouse()` and the compiled `moybyte.mouse` are gone (decision 3).

### 5.4 What each host has

The console's contact count is what its driver reports (§2's `max`), the
number `needs` is compared with. A board with no pointer has none: `None`,
the absent lever, never 0.

| host | contacts | so `"touch": 2` |
|---|---|---|
| T-Deck | 5, or what 0x804C configures | runs. It has touch, a GT911 on 2.8" glass; the keys and trackball stay its main input, and two players fit badly on this glass, which the manifest cannot say |
| CoreS3 | 2 | runs (FT6336U on 2" glass); `"touch": 3` does not |
| Waveshare P4, Elecrow P4 | 5, or what 0x804C configures | runs (GT911) |
| Guition P4 | 5 (the cap) | runs (GSL3680) |
| Guition S3 | 2 | runs: the AXS15231B read two clean points on glass (a stick and a fire button, 2026-12-19); two fingers on a diagonal, where self-capacitance can ghost, are unmeasured |
| browser on a phone or tablet | `navigator.maxTouchPoints`, capped at 5 | runs: an iPhone reports 5 |
| browser with a mouse; host simulator | 1 | refused, but for the author's playtest |
| a linked match | none (§5) | not offered |

### 5.5 Deferred: asking the host

An adaptive cart (two players where the glass allows, one where it does
not) declares nothing and watches `touch(1)` as it plays; it cannot ask
first. A later `touchmax()` would answer the host's count, 0 with no
pointer: a count, not an absent lever, and nil would make
`touchmax() >= 2` raise in Lua on the very host the cart means to fall back
on. It joins when a cart needs it.

## 6. On Moybyte: the shelf, Get Carts, the Editor

Built: the index, Get Carts, `Player.start`'s refusal, the Editor's
playtest, the nearby rule, the home's card saying why it cannot be played
(`runtime/shell/console_home.py`, `Home.cannot_play`) and the touch pad's
pause alone for a cart whose `input` hint omits `"buttons"`
(`runtime/shell/touch_pad.py`, PAUSE ALONE); `docs/moy_cart_api.md`,
"Declaring what a cart cannot be played without", is the cart author's.

## 7. The browser

Built: every touch or pen pointer on the canvas is a contact of the page's
source, with its size (`firmware/web_runner/page_core.html`, THE CONTACTS,
and `runtime/shell/web_input.py`'s `PageContacts`), run through §4's rules
in moy_touch.c (moy_touch.h, THE PAGE) without `always`: a palm-sized
pointer is ignored only while a pen draws, so with no pen a palm plays as
a finger. Its primary is the page's
pointer in both web modes; the page's `navigator.maxTouchPoints` is its
count (`web_boot.boot`'s `touches`), and the iPhone's page rules are
page_core.html's (no overscroll, a canvas touchmove the console's).
`tests/test_web_touch_e2e.py` drives two fingers, and a pen beside a palm.

## 8. Adversarial review

**Two players on one tablet** (a P4 on the table, one player each side).

- Four contacts at once (a stick and a button each) fit the cap; a fifth,
  a resting hand, takes the last slot; a sixth is not reported by a GT911
  at all. A cart that splits the glass by halves sees each player's
  contacts by place, and a contact's slot never moves under it. A cart
  that needs a stick and a button per player declares `"touch": 4`, and
  the CoreS3 refuses it, truthfully.
- Two fingers closer than the chip resolves (about one sensor pitch) merge
  into one contact. A cart's targets need finger-sized spacing, which is
  `chrome.MIN_TAP_MM`'s argument.
- Slot 0 is whoever pressed first while the pointer was free, and it keeps
  its linger after its lift; a two-player cart reads every slot, not just
  `touch()`.
- On a board with bounds a palm-sized contact is ignored with no stylus
  too, so a flat thumb past its LARGE is no contact: each board's bound sits over its
  measured fingertips, and a board whose flat thumbs overlap its palms
  keeps no LARGE.
- A paced cart at a low tick rate still sees every tap (§5).
- On a desktop browser the cart is refused with the notice instead of
  running with one dead player.
- A `needs` cart is never offered for nearby play, so no match runs a game
  whose contacts cannot cross the radio.
- The declaration cannot say "big enough glass": a two-player cart runs on
  the T-Deck's 2.8". Accepted; the glass is the author's to design for.

**A stylus with a resting palm** (drawing on the 7" Waveshare).

- Palm lands, stylus down or not: it is ignored from its first
  palm-sized report. Palm peels off and reads finger-sized: it stays
  rejected to its lift. GT911 flags a palm it split into contacts while
  the stylus draws: every contact but the stylus is ignored.
- Palm lands finger-sized and flattens: it pressed and bound the pointer,
  and its growth cancels it with no tap; the stylus binds at once. What it
  drew before that stays drawn: the known limit, as on every tablet
  without an active pen.
- A knuckle or little finger (finger-sized) beside the stylus is a
  contact. It never takes the pointer (the stylus holds it), so the shell's
  Paint is safe; a cart sees it in slot 1. On the CoreS3 it takes the
  second contact.
- A light child's fingertip read as SMALL would make the palm flag drop
  someone's finger beside it. The three-sample rule and the per-board measurement
  are the defence; a board whose stylus and fingertip overlap gets no SMALL
  class.
- The GSL3680 and the AXS15231B report no size: no palm rejection there
  (decision 5).
- A flat palm on a GT911 lands as 3 to 5 contacts, and some of them read
  finger-sized (18 to 75 on the Waveshare, 2026-12-05, beside palm-sized
  ones up to 255): those press as fingers. Only its palm-sized contacts,
  and new ones within `near` of them, are ignored.

**A cart written for one finger, on multi-touch.**

- It reads `touch()` and sees the primary alone: a second finger changes
  nothing, and the first finger's lift is a clean lift, never the jump to
  the second finger a GT911 once gave it (§1).
- A held drag plus a second finger tapping elsewhere: no tap reaches slot
  0; with the pad showing, the second finger can be the pad's.
- The linger after lift stays, so cursors and drag handles behave as now.
- It declares no `needs`, so nothing about it changes on any host.

**The declaration itself.**

- An author who forgets `needs` ships a cart that runs with one dead player
  on a one-contact host: the old failure, now the author's choice rather
  than the platform's. Moybyte's Editor can warn when a cart's code reads
  `touch(1)` or above and its manifest declares nothing.
- An author who over-declares (`"touch": 5` for a game that uses two) locks
  out the CoreS3 for nothing. The notice names the number, so a player can
  report it.
- A cart copied to a console that cannot play it is still on the shelf,
  editable and removable: refusal is to run, never to hold.

## 9. Phases

- **B, the kernel**, and **C, the console's touch pad**: §2 to §4, their
  net `tests/test_multitouch.py` and `tests/test_touch_pad.py`.
- **D, the verb and the declaration**: moy-spec first (SPEC.md §3.1's
  `needs`, §7.3's `touch(i)` and its buttons rule, §16's import and its
  version, libmoy's host hooks, conformance traces with scripted contacts,
  its runner), then Moybyte's Python, Lua, wasm and the kernel front,
  `mouse()`'s removal, `Player.start`'s check, the index's `needs`, Get
  Carts and the shelf's notice, `docs/moy_cart_api.md`, and a semantic
  trace that plays the same contacts into the Python and Lua twins.
- **E, the browser**: the page's per-pointer events, `maxTouchPoints`, the
  iPhone's page rules, and a browser e2e that drives two pointers.
