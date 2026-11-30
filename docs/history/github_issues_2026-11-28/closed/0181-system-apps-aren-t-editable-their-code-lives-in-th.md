# #181 — System apps aren't editable: their code lives in the shell, the launcher cart is a placeholder

- **State:** CLOSED
- **Labels:** maturity:idea, area:apps, area:editor
- **Author:** nikola-j
- **Created:** 2026-07-31
- **Updated:** 2026-08-20
- **Closed:** 2026-08-20
- **URL:** https://github.com/moybyte-org/moybyte/issues/181

## Description

**The gap.** "Everything is a cartridge" holds for games, wallpapers and anything a kid writes — open it in the editor, change it, run it. It does **not** hold for the system apps (Paint, Files, Writer, Sheets, Storybook, Calc, Appearance, WiFi). They appear on the launcher as carts, but that cart is a stub: the behaviour lives in the shell (`runtime/*_app.py`, the editors' cores), so opening one in the project picker gets you a placeholder rather than its source.

Owner, 2026-07-31: *"currently only cartridges are editable, the system apps aren't"* — and the follow-up that this is support we intend to add, not a boundary we're defending.

**Today's stopgap.** `Workstation._picker_items` filters out carts claimed by a registered app, so the picker no longer offers a project that opens a stub. That is a temporary hide, marked as such in three places — `runtime/console.py`, `tests/test_editor_picker.py`, `tests/test_surface_model.py` — all of which currently point at #55 and should point here.

**Why #55 doesn't cover it.** #55 ("Make the system itself a cart(s)") was the umbrella for everything-is-a-process and was **closed** once the v0.5 shell shipped that: launcher, Editor, Player, tools and Settings are all processes over the kernel. Its closing note deferred the per-surface `make_system_api` capability BOUNDARY and said to re-file it if pursued. Nobody did — this issue is that re-file, scoped to the user-visible half.

**What it needs** (from #55's own analysis, still accurate):

- **A privilege boundary.** System apps need powers the cart sandbox forbids: switch screens, open editors, manage carts, read wifi/battery. Today they get that by reaching `ws` directly. An editable app cart needs a declared capability surface instead.
- **Crash isolation.** A kid editing Files must not be able to take the console down with it — including the app that browses the files needed to recover.
- **A migration path per app.** These are not small carts (Paint and Sheets are substantial), and a half-ported app that silently loses a feature is worse than a stub.

**Reasonable middle steps**, if the whole thing is too big to land at once:

1. Ship the apps' source as **read-only** in the editor — you can see how Paint works, not break it. Removes the placeholder without needing the boundary.
2. Make the *small* ones real carts first (Calc, Storybook) and keep the rest in the shell.
3. Fork-to-edit: opening a system app in the picker copies it to a user cart, so the original stays intact.

Until one of those lands, the README says so plainly rather than claiming everything is editable.

## Comments (2)

### nikola-j — 2026-08-01

**A decision this needs, surfaced 2026-08-01.**

The public site ships the console in a browser on two tabs — a windowed desktop and the handheld tier — and the handheld tab shows Paint, Files, Writer, Sheets, Storybook and Calc on the launcher shelf. Owner reaction on seeing it: they should not be there.

The filter that would do it already exists and is one condition wide (`console._launcher_items`):

```python
if desk and self.is_system_app(c):
    continue
```

`desk` is `wm.has_desk` — true only on the windowed tier. That is the #105 two-worlds rule ("apps are windows, games are fullscreen") and it is why the desktop tab has a clean shelf.

**The fork, and why it was not just done:** on the fullscreen tier the launcher is the *only* way to reach those apps — there is no desk icon column. Dropping the `desk` gate would make the rule uniform and clean the browser demo, and would also make Paint, Files, Writer, Sheets, Storybook and Calc **unreachable on a real T-Deck**. So it is a product call between:

1. a web-player-only filter (the two tiers genuinely differ, and the T-Deck keeps its apps), or
2. apps become desktop-only everywhere, and the T-Deck loses them until this issue lands or a desk-less app menu exists.

Recording it here rather than filing separately because option 2 is really "the handheld tier has no home for a system app", which is the same gap this issue closes: once each app is a genuine cart running under `make_system_api`, it is on the shelf because it *is* a cart, and the special case disappears with the filter. Until then the answer is whichever of the two above the owner prefers.

### nikola-j — 2026-08-20

**The user-visible half of this landed 2026-08-19 (`3b22d5a`, Phases 7–8 of the
UI refactor). An app can now BE a cartridge — no shell module, no registration,
no reflash — which is the thing this issue asked for.**

The authority is `docs/app_api_v1.md` §"USER APPS: an app that is nothing but a
cart" (and `runtime/system_api.py`'s docstring, which carries the policy argument
for each entry). What it answers, against this issue's three requirements:

- **A privilege boundary, declared.** `"type": "app"` plus
  `"permissions": [...]` in the cart's own manifest.
  `make_system_api(ctx_factory, cart, canvas, bar_h)` is a **filter over the
  `AppContext`** the shipped apps already take — the same `ws.app_context`
  factory, not a second interface. `files` / `files:<kind>` → the user-files
  store scoped to ONE kind, `prefs` → `system.json` namespaced under the cart's
  title slug, `appearance` → `set_theme`/`themes`, `launch` → `open_app`.
  **An ungranted capability has NO NAME** — not a stub, absent, so touching it is
  a `NameError`; `tests/test_user_apps.py` proves it with one cart source opened
  twice, one manifest line apart. Never grantable whatever a manifest says:
  `shell`, `carts`, `wallpaper`, `artwork`, `damage`, `surface`, `clipboard`,
  `notify`. The table is an ALLOWLIST, so a role nobody mapped is ungrantable by
  construction, and a ratchet forces every new role to be classified.
- **Crash isolation.** `runtime/crash_guard.py` (#160's Phase 8): three unhealed
  opens and the console stops running the cart, landing on the error panel whose
  bar carries EDIT/CODE. The cart stays in the picker, because editing it is how
  it gets fixed. (Forgiveness — strikes clearing on a fixed commit — is landing
  in the same push.)
- **A migration path per app, and the honest verdict on which apps.** `Calc` is
  portable today with zero new grants (211 lines). `Writer` after two known
  moves. **`Sheets` and `Storybook` must STAY shell code** — their `NEEDS`
  include `carts` because they AUTHOR carts, and granting cart-authoring to a
  cart is self-escalation; that is exactly why `ctx.files` and `ctx.carts` were
  split. `Files` stays because it is the recovery path, `Paint` because it holds
  an off-heap document on PSRAM-sensitive blit paths. That corrects the refactor
  plan, which had listed Storybook as a candidate.

**The proof is shipped, not asserted:** `system_carts/notes.moy` — a notepad that
types, saves into the kid's `docs` (the same store Writer and Files browse — open
one there and it is really the same file), lists what it saved and remembers
which note was open. Three files: `manifest.json`, `main.py` (~200 lines),
`sprites.moygfx` (one 8×8 launcher tile). No `runtime/` module, no C, no build,
no reflash — it edits and re-runs on the device.

Two things this does NOT close, both recorded rather than hidden:

- **The shipped system apps are still shell code.** This issue's title case —
  opening Paint in the picker and reading its source — is unchanged; what changed
  is that the boundary an editable app needs now exists, and the small ones are
  now migrations rather than research. `Workstation._picker_items`' filter is
  still the stopgap it always was.
- **The 2026-08-01 fork in the comment above** (should the handheld shelf show
  system apps at all) is still an open product call.

**Likely closes when the owner agrees** that "the cart IS the app" is the answer
this issue was asking for, with the remaining per-app migrations tracked
separately — leaving it open until then.
