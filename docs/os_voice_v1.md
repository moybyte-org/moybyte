# Moybyte OS voice v1 — how the machine talks

**Status:** CHOSEN VOICE DIRECTION: the voice of the 2026-10 look
(`docs/theme_and_shell_2026-11.md` §1.3, `docs/media/look_2026-10/DESIGN.md`).
It grew from the draft identity's "Voice and naming"
(`docs/history/visual_identity_v1.md` §9) into a working contract.

**Scope:** every string the OS shows a kid — labels, toasts, errors, empty states,
update screens, celebrations — plus the naming system and where personality is
allowed to live. Kid cartridges keep their own voices. The developer docs
(`docs/moy_cart_api.md`) already have a good voice; this document does not restyle
them.

---

## 1. The pool — where the beloved platforms put their personality

Every loved consumer machine solves the same problem — *a computer that feels good
to be near* — but each hides the personality in a different place:

| Platform | Where the voice lives | The machine itself sounds like |
|---|---|---|
| **PICO-8 / Picotron** | The *fiction* ("fantasy workstation", "cosy filesystem") and the warm second-person manual | Terse, factual, all-caps terminal. `SAVED FOO.P8`. `SYNTAX ERROR LINE 9 (TAB 0)` — and it drops you at the fix |
| **Playdate** | *Moments* and animation-as-copy: the eye that wakes, "Crank to buy", confetti | Full friendly sentences, sparingly. `Sorry, Your Playdate has crashed. Press A to restart` — detail hidden behind B |
| **Nintendo (Wii/Switch)** | *Characters* (Miis, Resetti) and politeness-as-brand | An agentless polite appliance. `The software was closed because an error occurred.` `Why not take a break?` |
| **Apple (modern)** | Nowhere — restraint *is* the voice | A discreet concierge: name the problem in two words, make the fix the primary button, no "oops", no "sorry" |
| **Apple (classic Mac)** | The *face*: happy Mac, sad Mac, handwritten "hello" | Emotion via icon, one-line apology, zero detail |
| **Scratch** | In the *absence of errors*: failsoft runtime, no error dialogs exist at all | — |
| **Toca Boca / LEGO** | In the absence of *text*: everything discoverable by poking; wordless sequenced instructions | — |

The crash strings, side by side, are the clearest fingerprint of each voice:

```text
PICO-8      SYNTAX ERROR LINE 9 (TAB 0)            fact + location, repair site
Playdate    Sorry, Your Playdate has crashed.       warmth + one action, geek
            Press A to restart                      detail behind B
Switch      The software was closed because         agentless, blame-free,
            an error occurred.                      nothing to fix
Classic Mac Sorry, a system error occurred. + bomb  emotion, no information
Modern Mac  Billing Problem → [Add Payment Method]  no emotion, all fix
Scratch     (no message exists)                     failure designed away
```

Rules that hold across *every* loved example:

1. **Never blame the user.** Errors happen *to* the code, not because of the kid.
2. **One primary recovery action**, named as a verb.
3. **"Sorry" only when the *system* failed** — Playdate and classic Mac apologize
   for their own crashes; PICO-8 never apologizes for *your* syntax error, it just
   tells you where it is.
4. **Exclamation points are budgeted.** Earned by milestones, never spent on errors.
5. Platforms that reach the youngest kids either speak in full gentle sentences
   (Nintendo) or in no words at all (Toca, LEGO). Snark appears nowhere.

## 2. Our position — the vibe

Moybyte's product thesis is *See it. Play it. Open it. Change it.* The unique fact
about our machine — the thing none of the comparators can say — is that **the crash
screen is a door, not a wall**. On a Playdate a crash ends play; on Moybyte
crash-to-code drops the kid *inside* the game with the caret on the line that broke.
Our voice has to make that feel like the machine opening up, not like punishment.

So the vibe, in one line:

> **A real workshop that likes having you in it.** Short words engraved on the
> tools, a friendly face at the bench, and nothing in your project is ever
> "failed" — only *not yet*.

Mapped onto the pool: the **machine** talks like PICO-8 (terse, factual, locates
the fix), the **moments** are Playdate's (personality spent on wake, celebration,
and small animations, not sprinkled on every string), the **character** budget is
Nintendo's but carried by **Moy, wordlessly** (classic-Mac face doctrine: Moy
*expresses*, the text stays plain), and the **errors** follow modern Apple's
mechanics (say the fix, not the fault) with a kid-shaped warmth Apple deliberately
strips out. Like Scratch, the best error copy is the error we design away.

It assumes the child is capable — the §9 seed. Concretely: the console never
performs enthusiasm at the kid ("Great job!!!", streaks, daily rewards), never
baby-talks, and never scolds. It treats an eight-year-old like a maker who owns
real tools, because on this machine they do.

### 2.1 Kid-first, enthusiast-proof

Moybyte is a kid-first product that also needs the fantasy-console/handheld
enthusiast crowd to love it — the people who buy PICO-8, Playdate, and Analogue
hardware, review it, stream it, and give it to their kids. The pool shows this is
not a tension to balance but one property to protect: **PICO-8's community is
mostly adults, Playdate is an adult product wearing a toy's face, and Nintendo
spans ages 4 to 60 — all with a single voice.** What enthusiasts love about a
friendly machine ("terse honest machine-talk", "real tool, no hand-holding",
"the fiction is committed") is the *same* property that respects a kid. What
repels enthusiasts (baby-talk, performed enthusiasm, a mascot that narrates) is
exactly what this document already bans for the kid's sake.

The voice therefore never forks by audience. It holds because each register
serves both readers at once:

- **ENGRAVED** reads to a kid as "big clear buttons" and to an enthusiast as
  "disciplined terminal minimalism" — the same pixels.
- **Spoken** is plain enough that an adult parses it as clean design, not as a
  children's menu. `Stopped on line 3.` embarrasses nobody; `Oopsie! Your game
  went sleepy-bye` would lose both audiences (the kid within a year, the adult
  instantly).
- **Moy is wordless**, so the mascot can never talk down to anyone — the exact
  reason the Playdate eye and the classic Mac face age well while chatty
  assistants (Clippy) became the canonical cautionary tale.
- **The honest-tool tier** — raw tracebacks inside the code editor, real line
  numbers, the "small print" lowercase metadata — is the enthusiast's proof that
  the machine is real, and the ceiling a curious kid grows into. Never simplify
  it away; it costs the kid nothing (the shell's framing sits above it) and buys
  the enthusiast everything.
- **The fiction** (cartridges, the Library, the construction field, MOY64) is
  the shared layer: kids inhabit it, enthusiasts collect it. Whimsy-in-names is
  enthusiast catnip *and* kid-readable.

The working test — **the stream test** (law 11): every string must survive being
read aloud twice — by an eight-year-old alone (comprehension), and by a
thirty-five-year-old streaming the console to their audience (dignity). A string
that fails the first is jargon; a string that fails the second is baby-talk;
the voice is whatever passes both.

## 3. The four registers

The audit of the shipped shell found the voice is *accidental*: ALL-CAPS dominates
because of the bitmap font, warmth appears in three lucky pockets (`OOPS`, the
achievement names, `YOU LEVELED UP TO CODE!`), and the same concept flips casing
between files. The fix is not "one tone everywhere" — it is four deliberate
registers, each with a job:

### 3.1 ENGRAVED — the machine's controls

Sentence case, as the 2026-10 look sets it (`docs/media/look_2026-10/DESIGN.md`), **three
words or fewer**, no terminal punctuation. This is text stamped on the machine:
verbs, labels, settings rows, tab names, status pills.

```text
Play   Change   Make   Saved   Delete   Wi-Fi
```

ENGRAVED text never forms a sentence. The moment a string needs a verb *and* an
object *and* a reason, it has outgrown this register — move it to Spoken.

### 3.2 Spoken — the machine explains

Sentence case, real punctuation, one short sentence (two at most: the fact, then
the next move). Used for anything that explains: errors, empty-state hints,
captions, confirmations that carry a consequence.

```text
That didn't run yet.
Start a fresh project.
Save drawings here and they show up in your games.
```

Spoken text says **you/your** for the kid's things and never says "I" or "we" —
the machine is a place, not a person. **A failure blames nobody (owner,
2026-12-05: "not all are games and i dont want to put blame").** It states
neutrally what stopped: no "you"/"your" on the thing that failed, no "I", and
no "game" for the cart (an app is a cart too): `Stopped on line 3.`,
`Got stuck.`, `This cart needs the console.`, the error exact under it.
Contractions are normal ("didn't", "can't"). "Please" is not used (the two-tap
confirm asks by requiring a second tap, not by pleading); "sorry" is reserved —
see §5.

### 3.3 Named — titles of things

Title Case for every named thing: cartridges (`Brick Siege`), achievements
(`Lift Off!`, `Secret Coder`), files, themes. The achievement names are already
the best copy in the OS — whimsical, concrete, two words. That is the model for
all naming: **whimsy goes in names, not in system prose.** (Exception: the
wordmark is lowercase `moybyte`, everywhere, including the About panel.)

### 3.4 Moy — the wordless register

Moy never has a speech bubble. Like the classic Mac's face and Playdate's waking
eye, Moy communicates by *expression and animation*: present and calm at boot,
delighted at a graduation, puzzled (not sad, never crying) beside a stopped cart,
asleep on an idle charge screen. Everything emotional the OS wants to say goes
through Moy's face, which keeps the text plain, the personality unmistakable, and
the whole register translation-free. If a string is doing emotional work
("OOPS!"), that work moves to Moy and the string returns to stating the fact.

## 4. The laws

Mechanical rules any string can be checked against:

1. **Register check first.** Is it a control (ENGRAVED), an explanation (Spoken),
   a name (Named), or a feeling (Moy)? Mixed-register strings
   (`CODE LOCKED -- can't blockify`) get split or rewritten, not joined with `--`.
2. **Say the fix, not the fault.** `Could not connect` → `That password didn't
   work.` + `Try again`. Every failure surface has exactly one primary next
   action, and it's a verb.
3. **The banned words** in kid-project contexts: *error, failed, invalid, wrong,
   illegal, fatal, warning*. A kid's code is never "failed"; it *stopped*, or it
   *didn't run yet*. (Raw compiler/tracebacks may still appear *inside the code
   editor* and as the stop card's error exact (§5), where they are honest tool
   output — PICO-8 doctrine — but the shell's own framing never uses these
   words.)
4. **The "yet" doctrine.** Empty states and first failures point forward:
   `Nothing here yet`, `No games yet`, `That didn't run yet.` The word "yet" is our house style for potential.
5. **Exclamation budget: milestones only.** `Updated!`, `You leveled up to
   code!`, achievement banners. Never on errors (the old `OOPS! IT CRASHED`
   spent excitement on a bad moment), never on ordinary confirmations
   (`Saved`, calm).
6. **`...` means in progress** (`Scanning...`, `Flashing...`) and nothing else.
7. **The refusal idiom is `Can't <verb> <here/that>`** — the `Can't save here`
   family is honest, short, and kid-readable; it is the standard ENGRAVED
   refusal. If the reason matters, a Spoken line explains beneath it.
8. **No engagement language, ever**: streaks, daily rewards, trending, likes,
   "come back tomorrow". (Already law in visual_identity §9; restated because
   voice is where it would leak in.)
9. **Two-tier screens are fine**: short ENGRAVED headers over quiet lowercase
   metadata (`channel: stable`, `rebooting...`), as the OTA screen draws it;
   the lowercase tier reads as the machine's small print and is the *only*
   text that starts in lower case.
10. **Read it in a kid's voice out loud.** If it sounds like a school report
    ("assessment", "incorrect"), a casino ("reward unlocked"), or a lawyer
    ("are you sure you want to permanently"), rewrite it.
11. **The stream test** (§2.1): every string must survive being read aloud by an
    eight-year-old alone (comprehension) *and* by a thirty-five-year-old
    streaming the console (dignity). Fails the first → jargon. Fails the
    second → baby-talk. The voice is what passes both.

## 5. Failure doctrine — the crash is a door

Three kinds of failure, three treatments:

**The kid's cart stops (crash-to-code).** No apology — it isn't ours to make —
and no alarm. The panel states the fact in Spoken register, Moy looks puzzled,
and the one action is the door:

```text
was:  OOPS! THIS CART CRASHED          is:  Stopped on line 3.
      TAP CODE TO FIX IT                    TypeError: unsupported operand ...
                                            See why
```

The sentence names what stopped and where, never whose fault it is or what
kind of cart it was (§3.2, owner, 2026-12-05); the error exact stands under
it in the code face where the card has room (the desk), and under Details
where it has not (the handheld's 320×240 card, whose rows fill it).

"See why" beats "fix it": it frames the code tab as the place where the answer
lives (intrigue-first, per shell_ux) rather than presuming the kid broke
something. Inside the editor, the error popup shows the honest one-line reason
and the caret is already on the line — the machinery is shipped; the voice just
stops shouting over it.

**The machine fails (SD, WiFi, OTA, save).** This is where "sorry"-adjacent
warmth belongs — Playdate doctrine — but our machine keeps it short and states
the retry:

```text
SAVE FAILED            →  Can't save
COULD NOT CONNECT      →  That password didn't work.  Try again
UPDATE FAILED          →  Update didn't finish. Nothing changed.
```

(`Nothing changed.` is load-bearing: the rollback design means a failed update
truly is harmless, and saying so is the machine being trustworthy.)

**Every dead end says the same three things (#143, 2026-12-05).** A screen
that ends a kid's way forward answers, in this order: what happened, what
they can do, and the cause exact. It is built from the toolkit's existing
kinds, never a new widget:

- **A page** (`ui.empty`: Get Carts' shelf away, an update that did not take,
  a search that matched nothing) puts its picture first. Something that went
  wrong shows **Moy** (`icon="moy"`, the bar's own Moy, wordless per §3.4);
  something that is only missing shows the thing that is missing, which is
  also the fix (`wifi_off`, `search`, `folder`). The title is what happened,
  a short Spoken sentence or a `Can't <verb>` refusal; the first line is what
  to do, naming the button or key that does it; the last line is the cause
  as the machine gave it, in the small-print register, never cut short.
- **A card** (the stop card, `runtime/shell/pause_ui.py`) is the same three
  under the cart's title and Moy: the sentence, what to do, and the error
  exact, under the sentence on the desk and under Details on the handheld.
- **A dialog** (`confirm.tell`, the store's trouble at boot:
  `Notices.card_trouble`) carries the title and the lines, the cause exact
  last and dim; it has no picture.
- **A notice** (the banner) is a title and one line that fits the T-Deck's
  banner whole: a notice cannot scroll, so a line that would be cut is
  rewritten shorter, never truncated.
- **A line** on a page that stays (Settings' Wi-Fi and Bluetooth lines,
  Files' status, a cart's state on Get Carts' page) is the refusal and its
  cause in one Spoken line, wrapped where it runs long, never cut.

None of them is drawn in the danger tone: danger marks a button that loses
something (Delete), not news. A failure the kid caused nothing of says so by
saying what happened to the *thing* ("The cart shelf didn't answer."), and a
failure the system recovered from says that it did ("Nothing lost.",
"Nothing changed.").

**Failure we design away (Scratch doctrine).** Before wordsmithing any frequent
error, ask whether the interaction should exist: the console already prefers
failsoft (degrade to the internal store, or to the built-in carts, on SD
failure, and say so once; two-tap instead of confirm dialogs; no save button
at all). A recurring error message is a design bug filed against the surface,
not a copywriting task.

## 6. Celebration doctrine

Celebration is real but scarce, and it marks *capability*, not compliance:

- **Graduation** (`You leveled up to code!`) is the ceiling — full banner, Moy
  delighted, exclamation point. It celebrates becoming *more* of a maker.
- **Achievements** keep their Title-Case whimsy (`Lift Off!`) under the one-line
  `You found a badge!` banner (a secret's `You found a secret!`). Never for
  showing up — only for doing, and once: a badge found again says nothing.
- Ordinary success is calm: `Saved`, not `Saved!` — a workshop where every glue
  joint gets applause is exhausting. Confetti-tier moments per Playdate: rare,
  physical, earned.

## 7. Naming — one object, four contexts, on purpose

The audit found cart/project/game/app used interchangeably. The fix is not one
word — it's a deliberate mapping that mirrors the product journey:

| Word | When | Example surfaces |
|---|---|---|
| **cartridge / cart** | The object on the shelf — the thing you play and own. The universal noun; "everything is a cartridge" is the product | Library, Cart info, the system menu's Delete cart, the stop card |
| **project** | The *same* cartridge while open in the Studio — yours, in progress | the home's Make tab (`N projects`), `Your projects`, Make captions |
| **game** | Only cartridges that are actually games (attach-to-game flows, `No games yet`); never a cart that stopped or was refused, which may be an app (owner, 2026-12-05) | Files app verbs |
| **app** | System tools (Files, Paint, Settings) | Docs, taskbar |

A cartridge *becomes* a project when you open it and goes back to being a
cartridge on the shelf — that's the See→Play→Open→Change story told through
nouns. What's forbidden is crossing the map (a Make tab that says "Delete cart"
next to "N projects").

Auto-names stay boring on purpose (`New Cart`, `drawings_2`) — boring defaults
invite renaming; a cute auto-name colonizes the kid's naming moment.

## 8. First boot — the hello

The comparator pool all have a first-boot moment (Mac's handwritten "hello",
Playdate's waking eye, Wii's channel bloom). Ours is **text-light and
Moy-led**: a new console opens on Set up (`runtime/system/setup_ui.py`, #129;
the owner chose the sequence on 2026-12-02): Moy and "Hello!", a look, Wi-Fi,
the console's name, a password, the kids desk, then Moy's Jump to change. Each step is one line of why
and one button, Skip until it holds something new, and Skip setup ends it on
the first; the browser has none, its setup done beforehand or from the
internet.

## 9. Rewrite table — the audit's strings under the laws

The audit's strings (2026-07-23) and what each is under the laws, in the
2026-10 look's sentence case (§3.1):

| Where | Was | Voiced |
|---|---|---|
| Crash panel | `OOPS! THIS CART CRASHED` / `TAP CODE TO FIX IT` | `Stopped on line 3.` + the error exact + `See why` (Moy's puzzled art is §11.2's question) |
| Code-editor crash popup | `OOPS! IT CRASHED` / `TAP TO CLOSE` | `Stopped on this line.` |
| Calc ÷0 | `OOPS` | kept — this one is perfect |
| Save failure | `SAVE FAILED` (+ variants) | `Can't save` (retry is automatic — the debounce autosave fires again, so no false `Try again` promise) |
| Sprite share / send | `GET FAILED` / `PUT FAILED` / `FILE FAILED` | `Can't get` / `Can't put` / `Can't send` |
| WiFi bad password | `COULD NOT CONNECT` | `That password didn't work.` when a password was typed (the page asks for it again); `Couldn't connect. Pick it to try again.` for open/saved networks (an open network's failure isn't a password's fault) |
| OTA failure | `UPDATE FAILED` | `Update didn't finish` / `Nothing changed: your console is just as it was.` + the buttons `Try again` (checks once more) and `Back`; an image that went back says `The new update didn't start`, that the old one is back, and the same two buttons |
| Block editor mixed casing | `MOVED` vs `can't move there` | one register: the whole status set ENGRAVED (`Can't move there`, `Copy a block first`, `Tap a + spot`, `Block deleted`, …); `CODE LOCKED -- can't blockify` → `Code locked` |
| Undo split | `NOTHING TO UNDO` vs `nothing to undo` | `Nothing to undo` everywhere |
| Delete confirm | `DELETE? TAP AGAIN` | kept where a button arms (Storybook's Tear out, Paint's New, Get Carts' Remove) — the two-tap *is* our "are you sure"; deleting a cart, from every route, asks in a dialog instead: "Delete <title>?", "This can't be undone.", Cancel and Delete (owner, 2026-10-20) |
| Empty grid | `NOTHING HERE YET` | `Nothing here yet` — the "yet" doctrine's model string (block menus' `(nothing here)` joined it) |
| About panel | `MOYBYTE CONSOLE` | `moybyte` (lowercase wordmark law) |
| Launcher captions | `Open or create a project` | kept — already correct Spoken register |

The block editor's status set, the update screen and the graduation banner
draw their strings in capitals in code (`CAN'T MOVE THERE`, `B = BACK`,
`LEVELED UP TO CODE`); the sentence-case forms above are the voice.

## 10. Non-goals

- A chatty OS narrator or an assistant persona. The machine is a place.
- Moy dialogue, speech bubbles, or a tutorial character double-act (Mario Maker's
  Yamamura/Nina is great and is not us — our teaching surface is the carts and
  the docs).
- Humor that requires reading fast or getting a reference; irony of any kind.
- Localization-hostile wordplay in system strings (names may be playful;
  plumbing must translate).
- Rewriting `docs/moy_cart_api.md` — the manual's warm second-person maker voice
  (PICO-8-manual register) is already right and is the voice this document wants
  the OS to grow toward.

## 11. Open questions

1. Does `Stopped on line 3.` beat `That didn't run yet.` for the mid-play crash?
   ("Not yet" is strongest on the *first* run; a game that ran for two minutes
   did run.) Test both with kids alongside the visual-identity comprehension tasks.
2. Moy's puzzled expression on the crash panel needs art and a restraint check on
   the 320×240 tier — does the face fit without stealing the line number?
3. Settled by the 2026-10 look (2026-10-15): sentence case draws in the
   look's anti-aliased UI fonts on every tier, the T-Deck's 320×240 included.
4. Settled: `See why` (intrigue) over `Fix it` (agency) on the crash panel.
