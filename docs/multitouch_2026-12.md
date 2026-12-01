# Multi-touch (2026-12): contacts from the panel to the cart

**The DESIGN for multi-touch** (owner's direction, 2026-12-01). It serves
three goals: the touch pad (`runtime/shell/touch_pad.py`) holds the stick
with one finger while another taps A or B; palm rejection, so a passive
stylus draws; and a cart verb that reads several contacts, for two players
on one screen and touch-only games, the browser on an iPhone included. A
phase that lands moves its rules into the module headers it touches,
`docs/moy_cart_api.md` and moy-spec's SPEC.md, and cuts them from here.

The owner's calls of 2026-12-01 that this doc builds on:

1. The verb is moy-spec's: a game input, so SPEC.md and its conformance,
   with Python and Lua agreeing verbatim.
2. `mouse()` stays as it is, and so does SPEC.md's `touch()`. A pointer
   (hover, buttons, wheel, a linger after release) and a set of contacts
   that exist only while down are different models, so the contact verbs
   stand beside the pointer verbs, and §5.3 says exactly how each drives the
   other.
3. A cart DECLARES the contacts it needs in its manifest, and a host that
   has fewer shows it as not playable here, with a notice, the way a
   missing runtime is shown. A cart that declares nothing, or one contact,
   runs anywhere with a pointer. No capability query in v1; a later
   `touchmax()` for adaptive carts is deferred (§5.6).

## 1. What the chips report

| chip | boards | most contacts | per-contact id | size | sources |
|---|---|---|---|---|---|
| GT911 | T-Deck, Waveshare P4, Elecrow P4 | 5. The configured number is config byte 0x804C, low nibble ("Fingers supported: 1 to 5") | track id, byte 0 of each 8-byte record from 0x814F | a 16-bit "point size" per contact (record bytes 5–6). Also 0x814E bit 6, "Large detect: there is palm touch on touch screen", whose threshold is the chip's own config 0x8051 ("Number of nodes within one palm touch") | GT911 Programming Guide Rev.10, register table and the 0x814E bit list; Linux `goodix.c` (`MAX_CONTACTS_LOC` 5, size reported as `ABS_MT_TOUCH_MAJOR`) |
| FT6336U | CoreS3 | 2 (the FT6x36 family; our driver treats a count above 2 as noise) | touch id, YH bits 7..4 | TOUCH1_WEIGHT (0x07, a byte) and TOUCH1_MISC (0x08, bits 7..4: area); point 2 is 6 bytes on | FocalTech FT6336U application note (TOUCHn_WEIGHT, TOUCHn_MISC); ESPHome `ft63x6` |
| GSL3680 | Guition P4 | 10 in the Linux driver (`SILEAD_MAX_FINGERS`; older firmware stops at 5, which is why the driver once read a `silead,max-fingers` property). What the Guition's RAM-loaded firmware (`gsl_fw_jc8012.c`) does is unmeasured | id in X-MSB bits 7..4, which `silead.c` says not every firmware fills | none: each record is y, x and the id nibble, 4 bytes after a 4-byte header | Linux `silead.c` (`SILEAD_POINT_*_OFF`, `SILEAD_EXTRA_DATA_MASK`) |
| AXS15231B | Guition S3 | the datasheet's §1.2 Touch says "Support two-point detection"; the 8-byte answer to the read command (`native/moy_input/moy_touchdev.c`'s `AXS_READ`) carries one point, and every driver we found parses one | none | none: bytes 6–7 of the answer are read and unused by every driver | AXS15231B Datasheet V0.5 (2023-03-06) §1.2; ESPHome `axs15231` |

What the boards read today (`native/moy_input/moy_touchdev.c`): the first
contact's x and y, and the count (`st_fingers`, surfaced as the touch
object's `fingers`) on the GSL3680 and the FT6336U. One contact reaches
everything above the driver.

Two facts the design leans on:

- **The AXS15231B is a self-capacitance controller** ("Super
  self-capacitance detection technology", the same §1.2). Self-capacitance
  senses a row and a column, so two fingers on a diagonal read as four
  candidate places: its "two-point" is the ghost-prone kind. The other three
  are mutual-capacitance and resolve each contact.
- **Today a second finger moves the pointer.** The GT911 lists contacts by
  track id, and our driver reads record 1, whichever contact that is: a
  finger that lifts while a second stays down hands record 1 to the second,
  and the pointer jumps there mid-drag with no release. §3's binding rule
  ends that on every chip.

## 2. The data path

**The cap is 5 contacts** (`MOY_TOUCH_CONTACTS`, configuration): the
GT911's ceiling and an iPhone's (`navigator.maxTouchPoints`), and room for
two players each holding a stick and a button, with one spare.

**The driver** reads the count first, then that many records, so an
untouched read costs what it does now and a one-finger read grows by the
size field alone: a GT911 reads 8 bytes a contact instead of 4, an FT6336U
6 bytes a contact from 0x03, a GSL3680 4 + 4 a contact. On the T-Deck the
GT911's clock stretch (#74) already keeps the read on the input task, off
the loop. A GT911's probe also reads 0x804C, so a part configured for fewer
than 5 contacts says so. The staged sample becomes a set:

```c
#define MOY_TOUCH_CONTACTS 5
#define MOY_TOUCH_SIZE_NONE 0xFFFFu    // the chip reports no size (GSL3680, AXS15231B)

typedef struct {
    int32_t x, y;          // mapped to the glass (moy_touch_map)
    uint16_t size;         // the chip's own unit, or MOY_TOUCH_SIZE_NONE
    uint8_t chip_id;       // the chip's track id, 0xFF where it has none
    uint8_t flags;         // MOY_TC_DOWN, _EDGE, _FRESH, _PRIMARY, _SMALL
    uint32_t id;           // the console's contact id (§5.2), never 0
} moy_touch_contact_t;

typedef struct {
    uint8_t n;             // contacts down, palms already removed (§4)
    uint8_t max;           // what this controller tracks, after the cap
    bool large;            // the chip's own palm flag (GT911 0x814E bit 6)
    moy_touch_contact_t c[MOY_TOUCH_CONTACTS];   // earliest down first
} moy_touch_set_t;
```

**Identity.** A contact keeps its console id from press to release. Where
the chip gives a track id the driver follows it; where it gives none (the
AXS15231B, a GSL3680 firmware that leaves the nibble empty) it pairs each
new point with the nearest point of the last set. A contact the chip drops
in a fresh report is released at once: a fresh report is the authority.

**The no-news contract** (`native/moy_input/moy_touch.h`) covers the set as
a whole: a pass with no news holds every contact (fresh cleared), and the
bound releases them all. Extrapolation, where a board opts in, glides the
primary alone; the others hold still.

**The primary** is the pointer's contact (§3). It runs through today's
`moy_touch_held_t` filter unchanged, so a one-finger session produces the
same `moy_touch_pt_t`, and the same pointer, as it does today.

**The input table** gains a contact set per source beside its pointer
sample: `+moy_input_contacts(t, h, set)` writes it, and
`+moy_input_sample_contacts(t, out)` is the frame's merge, the union of the
sources' sets, earliest down first, capped at `MOY_TOUCH_CONTACTS` (the
earliest kept). The touch driver, the browser page and the dev channel's
scripted gestures are such sources, as they are for the pointer today; a
scripted two-contact gesture gives the on-glass suites a way to drive it.
Python reads the merge as `InputTable.contacts(buf)` into a buffer it keeps,
so a frame allocates nothing.

## 3. The console's rule: one pointer, the primary finger

The shell keeps ONE pointer, and nothing in it changes. The pointer binds
to a contact as it presses while the pointer is free, and stays bound until
that contact lifts. A contact that pressed while the pointer was bound never
drives it, even after the bound one lifts: the pointer is free again only
when a NEW contact presses. So a second finger is invisible to every layer,
window and app, and the first finger's lift is a lift, never a jump to the
second. This is the browser's own rule (`isPrimary`: the first pointer down
while none is down).

Only two readers see the other contacts:

- **The touch pad** takes contacts by id. A contact that presses on the
  stick, A, B or pause is the pad's until it lifts, so the stick holds a
  direction while another finger holds A. Its `take` keys each grab by the
  contact's id instead of reading the one pointer, and the router still
  hands it the primary first (`InputRouter._route_taps`), so a pad press is
  never also a tap on a layer. Its docstring's ONE CONTACT paragraph goes.
- **The cart**, through the verbs of §5, sees the contacts that pressed
  inside its game's rect on glass and that no pad control holds.

## 4. Palm rejection

A passive stylus presses a small contact, a finger a middling one, a palm
or the side of a hand a large one. The rule runs in the driver's set,
before the primary is chosen, so a rejected contact exists nowhere above
it: not in the pointer, not in the pad, not in a cart.

**Classes**, in millimetres of contact width (configuration, converted to
each chip's unit by a per-board factor in board.toml):

- **SMALL** under 5 mm: passive stylus nibs are 4–6 mm discs or domes, and
  a fingertip's contact is about 8–10 mm on an adult, less on a child. A
  contact is SMALL only once its first three samples (or 50 ms) all read
  small, because a finger's contact starts small and grows as it flattens.
- **LARGE** from 25 mm: a palm heel or the side of a writing hand, well
  above a fingertip and above most flat thumbs. One sample over it makes a
  contact LARGE, for good.
- every other contact is a finger.

**Rules**, each from the owner's direction:

1. While a SMALL contact is down, a LARGE contact is ignored.
2. A LARGE contact that arrives alone while drawing is ignored. Drawing is
   a SMALL contact down, or one lifted within the last 1500 ms (the gap
   between strokes, where the hand stays on the glass).
3. An ignored contact stays ignored to its lift, though its size falls as
   the palm peels away, and a new contact that appears within 20 mm of it
   inherits that (a chip that splits a palm into two ids).
4. On a GT911, the chip's large flag counts as a LARGE contact for rules 1
   and 2: while it is set, every contact but the SMALL ones is ignored.
5. When a contact is rejected after it was accepted (the palm landed first,
   then the stylus), it is cancelled: it leaves the set as if lifted, a
   pointer bound to it lets go with no tap, and the stylus, already down,
   binds the pointer at once.

With no stylus in the session, rules 1 and 2 never fire, so fingers play as
they do today and no setting is needed.

**Per chip:**

| chip | what the rule reads | thresholds |
|---|---|---|
| GT911 | the point size, and the large flag | size units are undocumented (Linux reports them as touch width): the board's factor is measured on glass, a stylus, a fingertip, a flat thumb and a palm, ten presses each, each class bound set halfway between neighbours. Where a stylus and a fingertip overlap, SMALL is off on that board |
| FT6336U | area (TOUCH_MISC bits 7..4), else weight | the same measurement; a field that reads constant is absent. On 2" glass with 2 contacts a palm takes the second slot, so rule 1 matters more here than anywhere |
| GSL3680 | nothing | no size: no palm rejection; a stylus works as a finger. The 10.1" Guition is the likeliest drawing surface, which is §8's first question |
| AXS15231B | nothing | one contact, no size: the palm, if it lands, IS the contact |
| browser | `pointerType` "pen" is SMALL by type (an Apple Pencil or an active pen, whose palm the OS already rejects); a "touch" pointer's `width`/`height` in CSS px, its bounds measured on a phone and a tablet as a board's are | where the browser reports the default (1 × 1), the size is absent |


## 5. The cart verbs and the declaration

### 5.1 Shape

Two verbs join SPEC.md §7.3's optional input, beside `touch()`:

| verb | returns |
|---|---|
| `touchn()` | how many contacts are down this tick |
| `touchpt(i)` | contact `i` (0 .. `touchn() - 1`, earliest down first): `x, y, id, new`, or nil past the last |

`x, y` are in cart canvas coordinates; `id` a positive integer the contact
keeps from press to lift and no other contact of the run is ever given;
`new` is true on the tick it pressed. Indices count from 0, as players and
sprites do. A contact exists only while down: a cart sees a lift as its id
missing from the next tick's set.

```lua
for i = 0, touchn() - 1 do
  local x, y, id, new = touchpt(i)
  if new then spawn_ripple(x, y) end
  paddle_for(x).target = y
end
```

```python
for i in range(touchn()):
    x, y, cid, new = touchpt(i)
```

On a host with no pointer `touchn()` is 0 and `touchpt(i)` nil, the
truthful degrade §7.3's `touch()` already has, so the verbs are core, not
an extension: any cart may call them.

The name `touch(i)` was considered and declined: SPEC.md's `touch()` is
the pointer verb, and §16.4 makes an overload one import at the widest
arity, so `touch(i)` would change `touch`'s wasm signature under every
compiled cart, and give one name two models. A single table per tick was
declined too: it allocates every frame on Python and Lua, and wasm
marshals scalars.

**Ticks.** The set is sampled once a tick and stands through that tick's
`_draw()`, as `btn` does. A contact that pressed and lifted between two
ticks is in the next tick's set once, with `new` true, at its lift place,
as a press between ticks is held for `btnp` (§7.3): a quick tap is never
lost to a slow tick.

**wasm** (§16): two imports in module `"moy"`: `touchn() -> i32` and
`touchpt(i, out) -> i32`, 1 with the four results as `i32` at `out` (`new`
0 or 1), 0 past the last (§16.4's nil). The kernel's front
(`native/moy_play/moy_play.c`) maps each contact through the same `map` op
it maps the pointer with.

### 5.2 Where a contact belongs and how it maps

- A contact is the cart's when it presses inside the game's rect on glass;
  one pressed in the letterbox, the bar, the touch pad's zones or another
  window is not, for its whole life. On the desk, only while the game's
  window has the pointer (`wm.player_has_pointer`).
- Its place maps as the pointer's does (`WM.game_xy`, the front's `map`):
  the game's integer scale, the letterbox offset, the `view()` origin, so it
  is in full canvas space; then it is CLAMPED to the canvas, so a contact
  dragged off the game reads at the edge and a cart may index with it.
- The console's id is unique in the run, starting at 1, so a cart can keep
  per-contact state in a table keyed by id with no stale reuse.
- **A linked match has no contacts and no pointer** (`pointer_state`'s
  netplay rule): `touchn()` reads 0 on both consoles, because only buttons
  cross the radio (`docs/netplay_v1.md`). A cart that declares contacts
  (§5.4) is therefore never offered for nearby play.

### 5.3 The contact verbs and the pointer verbs, both directions

**On a touch host, contacts drive the pointer.** `touch()` and `mouse()`
read the primary of §3, the first contact to press while no contact held
the pointer, restricted to the cart's contacts (a pad press is not the
cart's pointer). When it lifts they release (held false) and keep its place
for the linger they have today; they never jump to another contact still
down. Their answers on a one-finger session are what they are today.

**On a mouse host, the pointer drives one contact.** While the primary
button is held, the set is that one contact, at the pointer, with a new id
each press and `new` on the press tick. Hover is no contact; middle, right
and the wheel are none. A host with both (a touch laptop in the browser)
reports the touch contacts and the held mouse as one set.

### 5.4 The declaration

SPEC.md §3.1's `input` is a HINT, a list of the groups a cart reads
(`"buttons"`, `"touch"`, `"keyboard"`), which "is never a requirement", and
§7.3 rules that a cart MUST be playable with buttons alone. A requirement
is a new field beside it, not a change to it, so every cart that lists
`"touch"` today for an optional use keeps running everywhere:

```json
{
  "input": ["touch"],
  "needs": {"touch": 2}
}
```

| field | required | meaning |
|---|---|---|
| `needs` | no | the least of an input group the cart cannot play without: `"touch": N`, N contacts at once (1: a pointer at all). A host with less refuses the cart cleanly (§3.1's rule for `runtime`) |

- **Why a map, and why `needs`.** It reads as one line of what the cart
  requires, as `extensions` does (§10), and other groups can join it later
  (`"keyboard": true` for a text adventure) without a new field. The owner's
  sketch called it `"inputs"`; one letter from `input` with the opposite
  meaning (requirement beside hint) is a trap for authors and readers, so
  this doc recommends `needs` (§9, question 1).
- **Why not an extension.** §10 would fit a pointer ("hardware a host may
  genuinely lack"), but it names features, not amounts: the cart needs 2
  contacts, and a host with 1 has the feature. A count belongs in the
  manifest's own field.
- **§7.3's buttons rule** becomes: a cart MUST be playable with buttons
  alone unless its `needs` says what else it requires; such a cart is
  non-portable by construction, the trade a vendor extension makes.
- A cart with no `needs`, or `"touch": 1`, runs on every host with a
  pointer, which is every Moybyte host (§5.5). `"touch": 1` on a host with
  no pointer is refused.
- `input` must list `"touch"` where `needs` names it; a manifest where it
  does not is refused at load (the author's error, named), so the soft
  controls' hint and the requirement never disagree.

**A host that lacks it does not run it** (rather than warning and running).
A two-player touch game on a one-contact host is not a degraded game but a
broken-looking one: one player's finger works and the other's does nothing,
which a child reads as "Player 2 is broken", not "this screen tracks one
finger". The notice says the truth before a frame runs, as the host already
does for a runtime it lacks or a cart too big for it
(`runtime/run/player_fit.py`'s notices; §3.1's `runtime` rule). The one place it runs anyway is the author's own
playtest (§6): an author on the host simulator or a desktop browser must be
able to run what they are writing, and they know why the second finger is
missing.

### 5.5 What each host has

The console's contact count is what the driver reports (§2's `max`), and
what `needs` is compared with. A board with no pointer has none: `None`,
the absent lever, never 0, and a `"touch": 1` cart is refused there.

| host | contacts | so `"touch": 2` |
|---|---|---|
| T-Deck | 5, or what 0x804C configures | runs. It HAS touch: a GT911 on 2.8" glass; the keys and trackball stay its main input, and two players fit badly on this glass, which the manifest cannot say |
| CoreS3 | 2 | runs (FT6336U on 2" glass); `"touch": 3` does not |
| Waveshare P4, Elecrow P4 | 5, or what 0x804C configures | runs (GT911) |
| Guition P4 | 5 (the cap) | runs (GSL3680); how many its firmware tracks is measured in Phase B |
| Guition S3 | 1 | refused: the AXS15231B's second point is ghost-prone self-capacitance and its read carries one; it becomes 2 only if glass shows two clean points |
| browser on a phone or tablet | `navigator.maxTouchPoints`, capped at 5 | runs: an iPhone reports 5, Android phones commonly 5 or 10 |
| browser with a mouse; host simulator | 1 (the held button) | refused, but for the author's playtest |
| a linked match | none (§5.2) | not offered |

### 5.6 Deferred: asking the host

An adaptive cart (two players where the glass allows, one where it does
not) needs to ask, which v1 does not offer: such a cart declares nothing
and reads `touchn()` as it plays. A later `touchmax()` would answer the
host's count, 0 with no pointer. Zero there is a count, not an absent
lever, and nil would make `touchmax() >= 2` raise in Lua on the very host
the cart means to fall back on. It joins when a cart needs it.

## 6. On Moybyte: the shelf, Get Carts, the Editor

- **The index carries `needs`.** The release's carts index (`tools/web_pack.py`)
  and moybyte-org/carts' copy each entry's `needs` beside its `runtime`, so
  Get Carts decides without fetching the cart.
- **Get Carts** treats a cart this console cannot play as it treats one
  that needs a newer firmware (`cart_index.newer_why`): listed, with the
  reason as its line ("Needs a multi-touch screen"; "Needs a touch screen"
  for `"touch": 1`), and no Get. A `needs_why(entry, contacts)` beside
  `newer_why` is the one place the wording lives.
- **The shelf** (the home's Games and Mine tabs, and the desk's) still shows
  such a cart, from a card moved between consoles or a browser store synced
  from a phone, marked as not playable here; a tap opens the notice, the
  runtime-missing panel's NOTICE form (a `needs_notice` beside
  `runtime/run/player_fit.py`'s `newer_notice` and `fit_notice`), naming
  what is needed and what this console has, with Home. `Player.start`
  checks before anything loads, beside its runtime and fit checks, so every route that runs a cart (the shelf, a
  link, the shell's `run`) gets the same answer.
- **The Editor's Play** runs it anyway, with the notice as a strip over the
  first frames: the author's own playtest (§5.4).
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
  contacts by place; one player's contacts never steal the other's ids.
  A cart that needs a stick and a button per player declares
  `"touch": 4`, and the CoreS3 refuses it, truthfully.
- Two fingers closer than the chip resolves (about one sensor pitch) merge
  into one contact. A cart's targets need finger-sized spacing, which is
  `chrome.MIN_TAP_MM`'s argument.
- The pointer follows whoever pressed first. A two-player cart reads
  contacts, not `mouse()`.
- Palm rules never fire without a stylus, so a flat thumb is a contact. In
  a stylus game for two, rule 1 would ignore the other player's palm-sized
  contact: accepted.
- A paced cart at a low tick rate still sees every tap (§5.1's tick rule).
- On the Guition S3 the cart is refused with the notice instead of running
  with one dead player. On a desktop browser, the same.
- A `needs` cart is never offered for nearby play, so no match runs a game
  whose contacts cannot cross the radio.
- The declaration cannot say "big enough glass": a two-player cart runs on
  the T-Deck's 2.8". Accepted; the glass size is the author's to design
  for, as it is for any touch target.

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
  Paint is safe; a cart sees it. On the CoreS3 it takes the second slot.
- A light child's fingertip read as SMALL would make rule 1 drop someone's
  palm-sized contact. The three-sample rule and the per-board measurement
  are the defence; a board whose stylus and fingertip overlap gets no SMALL
  class.
- The GSL3680 and the AXS15231B report no size: no palm rejection there.

**A cart written for one finger, on multi-touch.**

- It reads `touch()` or `mouse()` and sees the primary alone: a second
  finger changes nothing, and the first finger's lift is a clean lift. That
  is better than today, where a GT911 hands the pointer to the second finger
  mid-drag (§1).
- A held drag plus a second finger tapping elsewhere: no tap reaches the
  cart's pointer; with the pad showing, the second finger can be the pad's.
- The linger after lift stays, so cursors and drag handles behave as now.
- It declares no `needs`, so nothing about it changes on any host.

**The declaration itself.**

- An author who forgets `needs` ships a cart that runs with one dead player
  on a one-contact host: the old failure, now the author's choice rather
  than the platform's. Moybyte's Editor can warn when a cart's code calls
  `touchpt` with an index above 0 and its manifest declares nothing.
- An author who over-declares (`"touch": 5` for a game that uses two) locks
  out the CoreS3 for nothing. The notice names the number, so a player can
  report it.
- A cart copied to a console that cannot play it is still on the shelf,
  editable and removable: refusal is to run, never to hold.

## 9. For the owner

Each with the recommendation.

1. **The field's name.** Recommend `"needs": {"touch": 2}` beside the
   `input` hint (§5.4), over the sketch's `"inputs"`, which one letter
   parts from `input` and its opposite meaning.
2. **Refuse or warn.** Recommend refuse, with the notice, everywhere but
   the author's Editor playtest (§5.4, §6).
3. **The buttons rule.** SPEC.md §7.3 says a cart MUST be playable with
   buttons alone; a touch-only cart breaks it. Recommend amending it to
   "unless its `needs` says otherwise", which makes such a cart
   non-portable by declaration.
4. **The Guition P4 has no palm rejection** (the GSL3680 reports no size),
   and it is the 10.1" drawing slate. Recommend: ship without it there, and
   try a cluster rule in Phase B (three or more contacts pressing within
   30 ms inside 40 mm are a palm) only if the owner wants a stylus on that
   board; it is a guess the chip's own firmware may already make.
5. **Verb names.** Recommend `touchn()` and `touchpt(i)`. The alternatives:
   `touches()` for the count, `contact(i)` for a point. `touch(i)` is
   declined (§5.1).
6. **Index base.** Recommend 0-based, as SPEC.md's players and sprites are,
   with the Lua loop `for i = 0, touchn() - 1`. The cost is that Lua
   idiom is 1-based.
7. **A stylus and the other contacts.** Recommend the owner's rules as
   written: while a stylus is down, only a palm-sized contact is ignored,
   and a finger beside it stays the cart's. The stricter rule (ignore every
   other new contact while a stylus is down) protects drawing carts but
   breaks a pen-and-finger cart.
8. **The cap.** Recommend 5 everywhere (a GT911's and an iPhone's), even
   where a chip or an Android phone tracks 10.
9. **Clamping.** Recommend contacts clamp to the canvas (§5.2) while
   `touch()` keeps its unclamped answer: a cart indexes with a contact's
   place, and the pointer verb stays as it is.

## 10. Phases after this one

- **B, the kernel**: the contact set, ids, the no-news contract over a
  set, the binding rule, palm rejection, the GT911's 0x804C, the drivers'
  wider reads, the dev channel's two-contact gesture; on glass, the size
  measurement per board. A host harness plays the set over recorded
  reports, as `tests/moy_flush_harness/` does for the flush.
- **C, the console**: the input table's per-source sets and merge, the
  touch pad by contact id (stick and A at once), and the pad's ONE CONTACT
  paragraph rewritten.
- **D, the verb and the declaration**: moy-spec first (SPEC.md §3.1's
  `needs`, §7.3's verbs and its buttons rule, §16's imports, libmoy's host
  hooks, conformance traces with scripted contacts, its runner), then
  Moybyte's Python, Lua, wasm and the kernel front, `Player.start`'s check,
  the index's `needs`, Get Carts and the shelf's notice,
  `docs/moy_cart_api.md`, and a semantic trace that plays the same contacts
  into the Python and Lua twins.
- **E, the browser**: the page's per-pointer events, `maxTouchPoints`, the
  iPhone's page rules, and a browser e2e that drives two pointers.
