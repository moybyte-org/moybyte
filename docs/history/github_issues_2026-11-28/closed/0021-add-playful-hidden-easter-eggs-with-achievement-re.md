# #21 — Add playful hidden Easter eggs with achievement rewards

- **State:** CLOSED
- **Labels:** —
- **Author:** nikola-j
- **Created:** 2026-06-25
- **Updated:** 2026-06-26
- **Closed:** 2026-06-26
- **URL:** https://github.com/moybyte-org/moybyte/issues/21

## Description

Labels: `feature`, `ux`, `achievements`, `delight`

### Summary

Add small hidden Easter eggs throughout the UI to make the creative computer feel alive and magical.

Example: the child clicks through a silly chain of menus, hidden buttons, or odd UI states, eventually triggering a character/message like:

```text
“Oh! You found me!”
````

Then the system awards a hidden achievement.

### Goal

Make exploration rewarding without interfering with the main learning flow.

This should create the feeling that the computer has secrets, personality, and little surprises hidden inside it.

### Proposed behavior

Support hidden interactions such as:

* nested menu chain
* clicking/tapping a harmless object several times
* opening a hidden “about” screen
* pressing a funny key combo
* visiting a rarely used menu path
* finding a hidden sprite/pet/character

Example Easter egg:

```text
Settings
  → About
    → Tiny Credits
      → Secret Door
        → Knock Knock
          → “Oh! You found me!”

Reward:
  Achievement unlocked: Secret Finder
```

### Implementation notes

Easter eggs should be small, safe, and optional.

They should not:

* block normal workflows
* require internet
* expose parent/system settings
* teach unsafe behavior
* make the UI confusing for younger kids

Possible data structure:

```json
{
  "id": "secret.about_menu_found_me",
  "title": "You Found Me!",
  "trigger": {
    "type": "menu_path",
    "path": ["settings", "about", "tiny_credits", "secret_door", "knock"]
  },
  "message": "Oh! You found me!",
  "reward": {
    "achievement": "secret_finder",
    "cosmetic": "tiny_secret_sticker"
  },
  "repeatable": false
}
```

This can share infrastructure with the quest/achievement system.

### Acceptance criteria

* System supports hidden achievements.
* At least one Easter egg exists in the UI.
* Easter egg progress/completion is stored locally.
* Completing an Easter egg shows a fun message and unlocks an achievement.
* Hidden achievements are not required for normal progression.
* Easter eggs are safe in child mode and cannot access parent-only settings.

## Comments (3)

### nikola-j — 2026-06-26

**Implemented + on master.** Achievements engine (11 achievements: First Steps/Lift Off/Little Artist/Map Maker/Code Wizard/Cart Explorer/Toolbox Master/Home Decorator + 3 hidden) hooked at existing flow points (open/run/save-sprite/save-map/save-code/editor-visits/wallpaper), persisted to `achievements.json` (award-once, survives reboot); a non-blocking celebratory toast (banner + trophy + beep) + an achievements view in Settings (locked = "???"). **3 easter eggs:** Konami code on the desktop (confetti), tap the clock ×7, tap the SETTINGS title ×5 — all safe/reversible, never swallow input. 311 tests. **One taste note:** the Konami final `a` also opens the selected cart (so the confetti lands over the opened cart, not home) — trivially gateable if you'd prefer it on home. Left OPEN for your device test.

### nikola-j — 2026-06-26

🧪 **Achievements verified working.** The Konami egg "didn't fire" because my test instructions had the **wrong keys** — not a bug. On the host sim, **arrows move the cursor (trackball)**; the **d-pad is WASD** and **A/B are Z/X**. So the real sequence on the home screen is:

**`W  W  S  S  A  D  A  D  X  Z`**  (up up down down left right left right · b · a)

There's **no timing window** in the code (it's press-count based), so speed isn't a factor — just the right keys, all while on the launcher/home screen. Could you re-try with that and confirm the confetti fires? If it does, this closes. (On device the same maps to the keyboard's WASD + Z/X.) Leaving OPEN pending your re-test.

### nikola-j — 2026-06-26

✅ Confirmed working on device — Konami code fires the confetti (owner: "konami code works"). Achievements were already verified. Closing.
