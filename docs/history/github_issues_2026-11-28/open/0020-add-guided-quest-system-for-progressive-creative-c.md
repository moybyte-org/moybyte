# #20 — Add guided quest system for progressive creative-computer learning

- **State:** OPEN
- **Labels:** maturity:idea, status:pending-decision, area:apps, build:host
- **Author:** nikola-j
- **Created:** 2026-06-25
- **Updated:** 2026-07-23
- **URL:** https://github.com/moybyte-org/moybyte/issues/20

## Description

### Summary

Add a lightweight quest system that teaches kids how to use different layers of the KidCode/Spryte creative computer through small, achievable tasks.

Instead of separate tutorials, quests should feel like part of the computer: “make your desktop alive”, “draw your first sprite”, “edit a widget”, “change one line of code”, “make a tiny game”, etc.

### Goal

Help children progressively discover the system:

```text
Use computer → customize computer → edit cartridge → create sprite → write tiny code → build app/game/widget → share/remix
````

### Proposed behavior

Add a quest/mission UI that can show:

* current quest
* short goal
* hint
* completion condition
* reward/unlock/achievement
* optional “show me how” help

Example quests:

```text
Quest: Wake Up the Desktop
Goal: Change the wallpaper color and press Run.
Reward: Desktop Painter badge.

Quest: Make a Pet
Goal: Add a small animated sprite to the desktop.
Reward: Pet Maker badge.

Quest: First Code Spell
Goal: Change one number in main.lua and see what happens.
Reward: Code Tinkerer badge.

Quest: Turn It Into a Game
Goal: Make the pet move with arrow keys.
Reward: Game Starter badge.
```

### Implementation notes

Quests should be data-driven, not hardcoded.

Possible format:

```text
/system/quests/intro_desktop.quest.json
/system/quests/sprite_basics.quest.json
/system/quests/code_basics.quest.json
```

Each quest definition could contain:

```json
{
  "id": "intro.change_wallpaper_color",
  "title": "Change the Sky",
  "description": "Edit the desktop color and press Run.",
  "required_cart": "living_desktop.kcart",
  "completion": {
    "type": "file_changed_and_ran",
    "file": "main.lua"
  },
  "reward": {
    "achievement": "desktop_painter",
    "unlock": "star_wallpaper"
  }
}
```

Quest completion should be handled by KidKernel/system services, not by trusting the cartridge itself.

### Acceptance criteria

* User can open a “Quests” screen from the launcher or desktop.
* System can display at least 3 intro quests.
* Quest progress is saved locally.
* A quest can detect simple completion events such as:

  * cartridge opened
  * file edited
  * project run
  * sprite created
  * setting changed
* Completing a quest unlocks an achievement or cosmetic reward.
* Quests work offline.
* Quest definitions are data-driven enough that new quests can be added without changing core UI code.

## Comments (1)

### nikola-j — 2026-06-26

**Decision needed: scope the quest/tutorial system (and whether now).** It's a big content+UX feature, and quests need *content to teach with*. Options:
- (a) **minimal "next lesson" card flow** now (a handful of guided steps over existing carts),
- (b) **full progressive quest tree** later (achievements, unlocks — overlaps #21 easter eggs),
- (c) **defer** until the editors + more example carts exist.

**My recommendation:** (c) defer — we don't yet have enough teachable content/editors to make quests land; revisit after the editor suite + a few more carts. **To decide:** a/b/c + priority.
