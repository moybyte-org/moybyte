# #8 — AI helper: non-conversational hints — tips &amp; snippets on the kid's own code, never a chatbot

- **State:** CLOSED
- **Labels:** status:blocked, area:ai, maturity:spec, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-06-24
- **Updated:** 2026-11-01
- **Closed:** 2026-11-01
- **URL:** https://github.com/moybyte-org/moybyte/issues/8

## Description

# AI helper: non-conversational hints — tips & snippets, never a chatbot

**Status:** OPEN — design settled; phase 0 unblocked (host-side), phases 1+ need the hosted endpoint
**Relates to:** #38 (WiFi service — SHIPPED, the connectivity prerequisite), #22 / #41 (web view), #85 (the kid-floor ladder), #24 (inline errors), Plan v0.4 §11 milestone 6 (this issue's origin)

---

## 0. One line

An LLM-backed helper that offers **tips and snippets about the kid's own cart** —
no conversation, no text input from the kid, always optional. The kid stays the
author; the AI is training wheels, not a chauffeur.

---

## 1. The design contract (load-bearing)

- **Non-conversational.** The helper has **no free-text input from the kid at all.**
  It reads context the console already has (the cart's code/blocks, the crash, the
  last journal commit) and offers a tip or a snippet. Structurally it *cannot* be a
  chat companion, hold a conversation, or be led off-topic — that's a capability that
  doesn't exist, not a filter that might fail.
- **Never writes the game.** Output is bounded: an explanation + at most a small
  snippet anchored to the kid's code. "Generate my game" is out of scope by design —
  the "I made this" ownership feeling is the product's emotional core.
- **Always optional.** Every surface is an affordance the kid can ignore; the
  learning ladder (#85, seed carts, docs, templates) must never *require* a hint.
- **Parent-gated.** The feature ships behind a Settings toggle (default OFF) that a
  parent enables — consistent with the no-account, parent-in-control posture.

## 2. Why this shape (pedagogy, safety, market)

Three arguments, one design:

- **Pedagogy.** A hint next to the kid's own broken line keeps the kid the author and
  builds the mental model; a chatbot that writes the fix builds dependence. The durable
  skill in an AI-coding world is *directing and judging* AI output — which requires
  exactly the mental model (loop, state, entities) the #85 ladder teaches. The helper
  models good AI use: consult, understand, decide — never delegate blind.
- **Parent safety.** What parents fear about AI on a kid's device is the open-ended
  chatbot (companionship, unsupervised conversations, homework-cheating). Parents
  broadly accept that coding's future involves AI; their anxiety is *which kind*.
  "It can't talk to your kid — it only looks at their program and offers a hint, and
  it never writes the game for them" is a marketable sentence no competitor has.
- **The PC-less household (the primary market).** A kid with no computer at home has
  no second screen to google "NameError" on and no YouTube tutorial beside the editor.
  The hint fires exactly where that kid would otherwise hit a wall. This is the
  intelligent half of "the device is self-sufficient as a learning environment"
  (the static half being seed carts / on-device docs / templates).

Privacy falls out of the contract: no free-text from a child means **no chat
transcripts of a minor exist anywhere** — the processed data is the kid's program
code plus a crash message, which collapses most of the COPPA/GDPR-K surface.

## 3. The three surfaces (build order)

1. **The error panel** (highest value, smallest scope). `Player` already turns every
   cart crash into an error panel — that panel gains a hint slot: kid-readable
   explanation + a fix snippet ("you used `scor` here but named it `score` up top").
   Fires at exactly the moment the kid is most stuck.
2. **Editor hints.** A "stuck?" affordance in the Code/Blocks tabs: sends the current
   cart, returns one contextual next-step tip or snippet. The per-project journal
   knows the kid's *last edit*, so the tip can be about what just changed.
3. **The graduation explainer.** When a blocks kid peeks at the generated Python
   (or graduates, #85), the helper explains the generated code — the loop the
   compiler wrote becomes a guided reveal instead of a wall of text.

Same surfaces on host sim and web view; the console owns the pixels (shared
`runtime/` code), only the transport differs.

## 4. Architecture: hosted endpoint, not keys on the device

The device talks to a **moybyte-hosted hint endpoint**, never a raw model API:

- No API keys on devices. The server owns the prompt, the safety filter, the output
  bounds, cost control, and the model choice — models swap server-side with **no OTA**.
- Payloads are tiny (a crash + a cart's `main.py` is a few KB; hints are a paragraph)
  — trivially within the device WiFi budget, request/response over the shipped `ws.wifi`
  service (#38), called between frames like every other network user.
- This supersedes the old blocker framing (see comments): provider choice + API key
  are now **server-side decisions behind the endpoint**, not device decisions. The
  device-side blocker list is empty except "the endpoint exists."
- Honest business note: this is the product's first **recurring per-device cost**.
  Decide the model consciously (included quota vs. subscription) before shipping,
  not after; hint payloads are cheap but not free.

## 5. Offline degrade: one surface, two providers

"Works with no wifi, no account" is the marketing spine and this is the one feature
that needs cloud. Resolution: the hint **surface** ships with a **static rule-table
backend** for the dozen most common beginner errors (name typos, indentation, missing
colon, unbalanced parens — extremely enumerable) that works fully offline; the LLM
**enriches** the same slot when the house wifi is there. The device is honestly
complete offline; online it gets smarter. The rule-table alone is worth shipping —
it's #24's inline-errors idea grown into the error panel.

## 6. Build order

0. **Prompt/UX proof on host** (unblocked now, no endpoint): prototype the error-panel
   hint end-to-end in `simulate_desktop.py` against a model API from the host env —
   validates hint quality, prompt shape, and the panel UX before any infra.
1. **Static rule-table hints** in the error panel (offline value, ships independently).
2. **The hosted endpoint + device wiring** for surface 1 (error panel), parent toggle
   in Settings.
3. Surfaces 2 and 3 (editor hints, graduation explainer).

## 7. Out of scope (recorded so it stays out)

- Any free-text chat input from the kid, on any surface.
- "Generate a game/sprite/level from a description" — a different product with a
  different safety story; revisit only as its own issue if ever.
- On-device models: nothing in this hardware class runs a useful LLM; the ESP32 tier
  is a client. (A future companion-app-local model could slot behind the same
  endpoint contract.)

## Comments (3)

### nikola-j — 2026-06-26

**Blocked — why:** prototyping the AI helper needs three things from you: (1) **which model/provider** (Anthropic / OpenAI / on-device small model), (2) an **API key**, and (3) the **connectivity path** — the device has no direct internet in v1, so the helper likely runs via the web/companion (#22) or a proxy, not on-device. **Unblocks when:** you pick a provider + supply a key + decide the connectivity path. I can scaffold the prompt/UX design now if you want a head start.

### nikola-j — 2026-06-26

The connectivity path is now its own issue: #38 (WiFi manager). That's the prerequisite for the device reaching a model API (the other blockers remain: provider choice + API key).

### nikola-j — 2026-11-01

Closed as not planned (owner, 2026-11-01): an AI helper is bad for learning to program, so it won't be part of the OS.
