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
   keep working; `touch(1)` to `touch(4)` are the other contacts (§5.1).
3. `mouse()`, Moybyte's TIC-80 tuple, is REMOVED: no cart calls it. The
   compiled `touch` import changes signature, which is free while no
   compiled cart ships; the ABI version moves with it (§5.1).
4. A cart declares what it needs: `"needs": {"touch": N}` beside the
   `input` hint (§5.3). A host with fewer contacts refuses it with a
   notice, but for the author's own playtest, and SPEC.md §7.3's buttons
   rule reads "unless its `needs` says otherwise". No capability query in
   v1 (§5.5).
5. The Guition P4 ships without palm rejection: its GSL3680 reports no
   size (§4).
6. Contacts are numbered from 0; while a stylus is down only a palm-sized
   contact is ignored (§4's rules as written); the cap is 5 contacts; a
   contact's place is clamped to the canvas (§5.2).

## 1. What the chips report

| chip | boards | most contacts | per-contact id | size | sources |
|---|---|---|---|---|---|
| GT911 | T-Deck, Waveshare P4, Elecrow P4 | 5. The configured number is config byte 0x804C, low nibble ("Fingers supported: 1 to 5") | track id, byte 0 of each 8-byte record from 0x814F | a 16-bit "point size" per contact (record bytes 5–6). Also 0x814E bit 6, "Large detect: there is palm touch on touch screen", whose threshold is the chip's own config 0x8051 ("Number of nodes within one palm touch") | GT911 Programming Guide Rev.10, register table and the 0x814E bit list; Linux `goodix.c` (`MAX_CONTACTS_LOC` 5, size reported as `ABS_MT_TOUCH_MAJOR`) |
| FT6336U | CoreS3 | 2 (the FT6x36 family; our driver treats a count above 2 as noise) | touch id, YH bits 7..4 | TOUCH1_WEIGHT (0x07, a byte) and TOUCH1_MISC (0x08, bits 7..4: area); point 2 is 6 bytes on | FocalTech FT6336U application note (TOUCHn_WEIGHT, TOUCHn_MISC); ESPHome `ft63x6` |
| GSL3680 | Guition P4 | 10 in the Linux driver (`SILEAD_MAX_FINGERS`; older firmware stops at 5, which is why the driver once read a `silead,max-fingers` property). What the Guition's RAM-loaded firmware (`gsl_fw_jc8012.c`) does is unmeasured | id in X-MSB bits 7..4, which `silead.c` says not every firmware fills | none: each record is y, x and the id nibble, 4 bytes after a 4-byte header | Linux `silead.c` (`SILEAD_POINT_*_OFF`, `SILEAD_EXTRA_DATA_MASK`) |
| AXS15231B | Guition S3 | the datasheet's §1.2 Touch says "Support two-point detection"; the 8-byte answer to the read command (`native/moy_input/moy_touchdev.c`'s `AXS_READ`) carries one point, and every driver we found parses one | none | none: bytes 6–7 of the answer are read and unused by every driver | AXS15231B Datasheet V0.5 (2023-03-06) §1.2; ESPHome `axs15231` |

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
PRIMARY), and nothing in it changes: a second finger is invisible to every
layer, window and app, and the first finger's lift is a lift, never a jump
to the second. This is the browser's own rule (`isPrimary`: the first
pointer down while none is down).

Only two readers see the other contacts:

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
REJECTION is the authority on them; in short, while a stylus draws (or
drew in the last 1.5 s) a palm-sized contact is ignored, a rejected contact
stays rejected to its lift and takes contacts split off it with it, a
GT911's palm flag ignores every contact but the stylus, and a palm that had
the pointer when the stylus came down is cancelled with no tap. With no
stylus in the session nothing fires, so fingers play as they always did.

**The classes, and why there.** A passive stylus nib is a 4–6 mm disc or
dome, an adult's fingertip contact about 8–10 mm and a child's less; a palm
heel or the side of a writing hand is well past 25 mm, above most flat
thumbs. So SMALL sits under a fingertip and LARGE over a thumb, and a
contact is SMALL only once its first three sizes all read small, because a
finger's contact starts small and grows as it flattens. The bounds are in
each chip's own unit, a board's `MOY_INPUT_TOUCH_SMALL`, `_LARGE` and
`_NEAR` (`native/moy_input/moy_input_task.c`); a board that defines none
rejects nothing.

**Setting a board's bounds.** `tools/board.py BOARD touches` while a person
presses a stylus, a fingertip, a flat thumb and a palm, ten presses each;
each bound goes halfway between its two neighbouring classes. Where a
stylus and a fingertip overlap, SMALL stays off on that board.

| chip | what the rules read |
|---|---|
| GT911 | its point size (undocumented unit; Linux reports it as touch width), and the large flag |
| FT6336U | area << 8 \| weight; a field that reads constant is absent. With 2 contacts on 2" glass a palm takes the second slot |
| GSL3680 | nothing: no size, so no palm rejection (decision 5); a stylus works as a finger |
| AXS15231B | nothing: one contact, no size; a palm, if it lands, IS the contact |
| browser | `pointerType` "pen" is SMALL by type (an Apple Pencil or an active pen, whose palm the OS already rejects); a "touch" pointer's `width`/`height` in CSS px, its bounds measured on a phone and a tablet as a board's are; the default (1 × 1) is no size |

## 5. The cart verb and the declaration

### 5.1 `touch(i)`

| call | returns |
|---|---|
| `touch()`, `touch(0)` | the primary pointer: `x, y, tapped, held`, nil with no pointer. Exactly SPEC.md §7.3's answer today, its linger after release included |
| `touch(1)` .. `touch(4)` | another contact: `x, y, tapped, held`, nil when no contact holds that slot, or past what the host tracks |

`x, y` are in cart canvas coordinates, `tapped` is true on the tick the
contact pressed and `held` while it is down. A contact other than the
primary has no linger: it is nil from the tick after its lift. One that
pressed and lifted between two ticks is there for one tick, `tapped` true
and `held` false, at its lift place, as a press between ticks is held for
`btnp` (§7.3): a quick tap is never lost to a slow tick.

**Slots.** A contact keeps its slot from press to lift, so a cart tracks a
finger by its slot and needs no id. A new contact takes slot 0 when the
pointer is free (§3's binding rule), else the lowest free slot of 1..4; a
contact that finds no free slot is not the cart's until it lifts. Slots
can have holes: `touch(1)` nil while `touch(2)` is down.

```lua
for i = 0, 4 do
  local x, y, tapped, held = touch(i)
  if x and held then paddle_for(x).target = y end
  if tapped then ripple(x, y) end
end
```

```python
for i in range(5):
    t = touch(i)
    if t is not None and t[3]:
        paddle_for(t[0]).target = t[1]
```

On a host with no pointer every slot is nil, and on a one-pointer host
(a mouse, a one-contact panel) slots 1..4 are, so the verb degrades
truthfully and is core.

**The pointer verbs, both directions.** On a touch host the primary
contact IS `touch(0)`: its place, its press edge, and on its lift the
release and the linger a pointer has today; it never jumps to another
contact still down (§3). On a mouse host `touch(0)` is the mouse as it is
today (a held primary button is `held`; hover is a place with `held`
false) and slots 1..4 are nil. A host with both (a touch laptop in the
browser) gives slot 0 to whichever pressed first.

**`mouse()` goes** (decision 3): it was Moybyte's alone
(`docs/moy_cart_api.md`), a second answer to `touch()`'s question, and no
cart calls it. Phase D removes it from `runtime/run/cart_verbs.py`, the
Python and Lua tiers, the compiled `moybyte.mouse` extension and the docs.

**PICO-8 ports need nothing.** `tools/p8_lua_port.py`'s shim answers
`stat(32)`..`stat(34)` from `touch()`, which does not change. A later need
for more mouse buttons there is its own question.

**wasm** (§16): `touch(i, out) -> i32`, 1 with the four results as `i32`
at `out`, 0 for nil (§16.4). Today's import is `touch(out)`; the new
signature breaks every module built against it, which is free while no
compiled cart ships: Phase D bumps the import table's version under
`native/moy_wasm/README.md`'s rules and rebuilds our compiled carts and
fixtures. The kernel's front (`native/moy_play/moy_play.c`) maps each
contact through the same `map` op it maps the pointer with.

### 5.2 Where a contact belongs and how it maps

- A contact is the cart's when it presses inside the game's rect on glass;
  one pressed in the letterbox, the bar, the touch pad's zones or another
  window is not, for its whole life. On the desk, only while the game's
  window has the pointer (`wm.player_has_pointer`).
- Its place maps as the pointer's does (`WM.game_xy`, the front's `map`):
  the game's integer scale, the letterbox offset, the `view()` origin, so it
  is in full canvas space. Slots 1..4 are then CLAMPED to the canvas
  (decision 6), so a contact dragged off the game reads at the edge and a
  cart may index with it; `touch(0)` keeps today's unclamped answer.
- **A linked match has no contacts and no pointer** (`pointer_state`'s
  netplay rule): every slot is nil on both consoles, because only buttons
  cross the radio (`docs/netplay_v1.md`). A cart that declares contacts
  (§5.3) is therefore never offered for nearby play.

### 5.3 The declaration

SPEC.md §3.1's `input` is a HINT, a list of the groups a cart reads
(`"buttons"`, `"touch"`, `"keyboard"`), which "is never a requirement". A
requirement is a new field beside it, so every cart that lists `"touch"`
today for an optional use keeps running everywhere:

```json
{
  "input": ["touch"],
  "needs": {"touch": 2}
}
```

| field | required | meaning |
|---|---|---|
| `needs` | no | the least of an input group the cart cannot play without: `"touch": N`, N contacts at once (1: a pointer at all, 2: `touch(0)` and `touch(1)`, up to 5). A host with less refuses the cart cleanly (§3.1's rule for `runtime`) |

- A map, so other groups can join later (`"keyboard": true` for a text
  adventure) without a new field.
- Not an extension: §10 names features, not amounts, and a host with one
  contact has the feature.
- §7.3's rule reads: a cart MUST be playable with buttons alone unless its
  `needs` says otherwise. Such a cart is non-portable by declaration.
- A cart with no `needs`, or `"touch": 1`, runs on every host with a
  pointer, which is every Moybyte host that plays carts (§5.4).
- `input` must list `"touch"` where `needs` names it; a manifest where it
  does not is refused at load, the author's error named.

**A host that lacks it does not run it.** A two-player touch game on a
one-contact host is not a degraded game but a broken-looking one: one
player's finger works and the other's does nothing, which a child reads as
"Player 2 is broken". The notice says the truth before a frame runs, as the
host already does for a runtime it lacks or a cart too big for it
(`runtime/run/player_fit.py`'s notices). The author's own playtest runs it
anyway (§6).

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
| Guition S3 | 1 | refused: the AXS15231B's second point is ghost-prone self-capacitance and its read carries one; it becomes 2 only if glass shows two clean points |
| browser on a phone or tablet | `navigator.maxTouchPoints`, capped at 5 | runs: an iPhone reports 5 |
| browser with a mouse; host simulator | 1 | refused, but for the author's playtest |
| a linked match | none (§5.2) | not offered |

### 5.5 Deferred: asking the host

An adaptive cart (two players where the glass allows, one where it does
not) declares nothing and watches `touch(1)` as it plays; it cannot ask
first. A later `touchmax()` would answer the host's count, 0 with no
pointer: a count, not an absent lever, and nil would make
`touchmax() >= 2` raise in Lua on the very host the cart means to fall back
on. It joins when a cart needs it.

## 6. On Moybyte: the shelf, Get Carts, the Editor

- **The index carries `needs`.** The release's carts index
  (`tools/web_pack.py`) and moybyte-org/carts' copy each entry's `needs`
  beside its `runtime`, so Get Carts decides without fetching the cart.
- **Get Carts** treats a cart this console cannot play as it treats one
  that needs a newer firmware (`cart_index.newer_why`): listed, with the
  reason as its line ("Needs a multi-touch screen"; "Needs a touch screen"
  for `"touch": 1`), and no Get. A `needs_why(entry, contacts)` beside
  `newer_why` is the one place the wording lives.
- **The shelf** still shows such a cart (a card moved between consoles, a
  browser store synced from a phone), marked as not playable here; a tap
  opens the notice, the runtime-missing panel's NOTICE form (a
  `needs_notice` beside `runtime/run/player_fit.py`'s `newer_notice` and
  `fit_notice`), naming what is needed and what this console has, with
  Home. `Player.start` checks before anything loads, beside its runtime and
  fit checks, so every route that runs a cart gets the same answer.
- **The Editor's Play** runs it anyway, with the notice as a strip over the
  first frames: an author on the host simulator or a desktop browser must
  be able to run what they are writing, and knows why the second finger is
  missing.
- **The lobby** (`docs/netplay_lobby_2026-12.md`) offers a cart with
  `needs` no nearby play (§5.2), and counts a second contact as the second
  input its same-screen choice asks for.
- **The touch pad** shows only its pause control for a cart whose `input`
  hint omits `"buttons"`: a touch-only cart gets the room back, and the
  console key stays reachable.

## 7. The browser

`firmware/web_runner/page_core.html` ignores every touch pointer but the
primary on the canvas (its `pointerdown`, `pointermove` and `up` handlers
return on `!e.isPrimary`). Under this design:

- The primary keeps sending `down`/`move`/`up` as now, so the shell's path
  through `runtime/shell/web_input.py` does not change.
- Every "touch" or "pen" pointer on the canvas, the primary included, also
  sends `tdown`/`tmove`/`tup` with its `pointerId`, its place and its size
  (`width`, `height`, `pointerType`), captured (`setPointerCapture`) so a
  finger that slides off the canvas is still reported. `pointercancel`
  sends `tup`: the OS taking a gesture (an iPad's four-finger swipe, an
  iPhone's home swipe) ends the contact, never leaves it down.
  `web_input.py` writes them to the page's contact source.
- At boot the page sends `navigator.maxTouchPoints` once: the page's
  contact count, which `needs` is compared with. A phone reports its real
  multi-touch, so a two-player touch cart plays on an iPhone and is refused
  on the same page opened on a desktop with a mouse.
- The on-screen pad (`#ctl`) keeps its own pointers, as it does now: its
  joystick already follows its own `pointerId`.

**The iPhone.** The canvas and `#ctl` are `touch-action: none` already, the
pinch is refused page-wide (`gesturestart`) and a second tap within 350 ms
on a play surface is the console's. Multi-touch adds: `overscroll-behavior:
none` on the page while a game plays (no rubber band or pull-to-refresh from
a finger that started on the canvas), `-webkit-touch-callout: none` on the
canvas, and a non-passive `touchmove` on the canvas that prevents the
default, for the Safari versions where `touch-action` does not stop a
multi-finger pan. Safari's system gestures (the home indicator, the edges)
cannot be refused by a page; a home-screen web app has fewer of them, and
the cancel rule above covers the rest.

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
- Palm rules never fire without a stylus, so a flat thumb is a contact. In
  a stylus game for two, rule 1 would ignore the other player's palm-sized
  contact: accepted.
- A paced cart at a low tick rate still sees every tap (§5.1).
- On the Guition S3 the cart is refused with the notice instead of running
  with one dead player. On a desktop browser, the same.
- A `needs` cart is never offered for nearby play, so no match runs a game
  whose contacts cannot cross the radio.
- The declaration cannot say "big enough glass": a two-player cart runs on
  the T-Deck's 2.8". Accepted; the glass is the author's to design for.

**A stylus with a resting palm** (drawing on the 7" Waveshare).

- Stylus down, palm lands: rule 1. Palm lands between strokes: rule 2.
  Palm peels off and reads finger-sized: rule 3. GT911 flags a palm it
  split into contacts: rule 4.
- Palm lands first, before any stroke: it is a contact and binds the
  pointer; when the stylus lands, rule 5 cancels the palm with no tap and
  binds the stylus. What the palm drew before that stays drawn: the known
  limit, as on every tablet without an active pen.
- A knuckle or little finger (finger-sized) beside the stylus is a
  contact. It never takes the pointer (the stylus holds it), so the shell's
  Paint is safe; a cart sees it in slot 1. On the CoreS3 it takes the
  second contact.
- A light child's fingertip read as SMALL would make rule 1 drop someone's
  palm-sized contact. The three-sample rule and the per-board measurement
  are the defence; a board whose stylus and fingertip overlap gets no SMALL
  class.
- The GSL3680 and the AXS15231B report no size: no palm rejection there
  (decision 5).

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
