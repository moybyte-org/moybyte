# #128 — On-device Help app: the cart API manual as a system app

- **State:** OPEN
- **Labels:** maturity:idea, area:apps, area:docs, build:host
- **Author:** nikola-j
- **Created:** 2026-07-23
- **Updated:** 2026-08-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/128

## Description

# On-device Help app: the cart API manual as a system app

**Status:** OPEN — idea.
**Relates to:** #102/#8 (AI hints — blocked on connectivity/cost; static docs are the unblocked rung of the same need), #89 (code editor — the "what does this verb do?" jump), #96 (apps tracker), #20 (quests — a Help app is the reference a quest points into)

## One line

`docs/moy_cart_api.md` is excellent and lives on a PC. The console should be self-contained: a read-only, browsable **Help app** with every cart verb, tiny runnable examples, and the "Make it fast" idioms — so a kid with no PC can learn the whole API on the machine.

## Shape

- **Content pipeline, not hand-copies:** generate the app's pages **from `docs/moy_cart_api.md` at build** (staged/frozen like the runtime modules) so the doc stays the single source and the device copy can't drift. A tiny section→page compiler; petme128-wrapped text + `spr`-rendered inline examples.
- **App shell:** the ListShellApp pattern (like Writer/Sheets): a topic list (verbs by group — draw/input/sound/data/scene/net), each page = signature, one-paragraph explanation, a 3–6 line example. Responsive layouts per #39; a window on the desk tier.
- **Editor integration (the payoff rung):** in the Code tab, a "?" action on the word under the caret deep-links to that verb's page — docs at the moment of confusion, which is most of what #102's hint system wants, with zero AI.
- **Pre-literate**: pages lead with the example and its output picture; prose second.

## Non-goals (v1)

- No search (topic list is small), no Lua-vs-Python forked pages (one page per verb, language note where they differ), no editing.

## Comments (1)

### nikola-j — 2026-08-27

A cheaper **v0 rung** worth taking before the app exists, because it gets the content onto the device without any new surface.

The body already has the important half right — generate from `docs/moy_cart_api.md` at build so the doc stays the single source and the device copy can't drift. What it assumes is that the *destination* is a new app (ListShellApp + `spr`-rendered examples + the Code-tab `?` deep-link). That's the right v1, and it's also why this has sat at idea: it's a whole app.

But we already ship a document format and a reader for it. #108's `docs/*.moytext` are read by Writer and Storybook, they live in the shared file layer, and carts can pull them back with the `text()` verb.

**v0:** the same section→page compiler emits `.moytext` instead of app pages, seeded into `files/docs/` like any other built-in content, versioned the way seed carts are (#47) so a re-seed replaces a stale copy and never clobbers a kid's own documents. Zero new modules, zero new formats, no registration, no reflash path of its own — and a kid on a T-Deck with no PC stops being someone with no manual.

**What v0 does not get you**, and why v1 is still the target: no per-verb topic list, no rendered example output, and — the one that matters most — no `?` jump from the word under the caret in the Code tab. Docs at the moment of confusion is the actual payoff here; v0 is only "the manual is on the machine".

Suggested sequencing: build the compiler once against `.moytext`, prove the pipeline and the anti-drift property, then re-target its output at the app when #128 proper gets built. The generator is the reusable half either way.
