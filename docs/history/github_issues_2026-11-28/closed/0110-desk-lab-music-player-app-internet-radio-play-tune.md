# #110 — Desk Lab: Music Player app + internet radio (play tunes, recordings, streams)

- **State:** CLOSED
- **Labels:** maturity:idea, area:apps, area:audio, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-07-20
- **Updated:** 2026-11-11
- **Closed:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/110

## Description

# Desk Lab: Music Player app + internet radio (play your tunes, your recordings, and streams)

**Status:** OPEN — idea, scoped into two independent rungs (the player is buildable now; radio has real engine + codec prerequisites)
**Parent:** #97 (audio engine tracker); an app in the #96 Desk Lab family
**Relates to:** #50/#92 (music editor — the tunes to play), #70 (sound packs / PCM voice — the recordings to play AND the engine seam radio needs), #108 (user files / File Manager — where a kid's music collection would live), #38 (wifi service), #82/#58 (P4 audio is silent until ES8311 lands), #96 (apps tracker)

## One line

A **Music Player** system app — browse and play every tune on the machine (seed-cart songs, the kid's own Music-tab compositions, later #70 recordings), with **internet radio** as its second rung — so the desk machine can just *play music* while you make things.

## Why

- Kids compose tunes in the Music tab (#50) but the only way to HEAR one is to open that cart's editor or play its game. A composition is a creation like a drawing — it deserves to be browsable and playable as a *thing* (the exact #108 argument, for sounds).
- The windowed tier (#73/#58) made the console a desk machine: Writer + Paint + Sheets + a game side by side. Ambient music/radio is the most desk-machine feature there is — and it dogfoods background-process audio, which no app exercises yet.

## Rung 1 — the Music Player app (buildable now, host + T-Deck)

The Writer/Sheets app pattern (`app_shell.ListShellApp`, cart identity `music_player.moy`, responsive layout, docs/app_api_v1.md):

- **Library list:** every SONG across the cart store (scan `sounds.json` banks — title from the cart + track index; the #50 tracker model), plus `files/sounds/*` once #108 lands. Tap to play through the existing shared `AudioEngine` — the playback path already exists on host AND T-Deck (device-native mixer), zero new engine work.
- **Transport row:** play/pause, next/prev, loop — the existing `music()`/`music_stop()` verbs drive it.
- **Background play — the one real design question.** On the windowed tier a non-focused window keeps ticking, so "music keeps playing while I paint" falls out of the WM for free. On the fullscreen-stack tier only the top layer draws/ticks — background play needs the engine tick to move OUT of the app's own frame (e.g. the Workstation ticking `ws.audio` for a registered background voice). Decide: v1 = windowed-tier-only background play (zero engine change), or the engine-owned tick (works everywhere, small Workstation change).
- Pre-literate: big cover-tile list (cart icons), transport is icons-only.

## Rung 2 — internet radio (gated on two prerequisites, both already tracked)

1. **The engine PCM voice (#70).** The synth engine has no streamed-sample voice yet; radio is just a PCM voice fed from a socket instead of a file. Build it once under #70 and both features (sound packs AND radio) ride it.
2. **A codec.** Raw-PCM/low-rate streams need nothing; real stations need MP3/AAC — on device that means a native decoder module (helix-mp3 is the classic ESP32 fit; CI-built like moy_gfx/moy_audio, per the no-local-builds rule). Host rung can ship first with a pure-Python/ffmpeg-backed decode to prove the UX.
- **Streaming:** the injected `ws.wifi` service + a ring buffer serviced between frames (the moy_webserver pattern); WiFi↔I2S-DMA RAM coexistence on the T-Deck is the same #38/#40 open risk the webserver carries.
- **Stations:** a kid-safe, parent-editable `stations.json` (curated list, no open URL entry in kid mode) — same spirit as the OTA manifest. Network use sits behind the manifest permission model (#38's permission-gated pattern).
- **P4:** blocked on #82 (ES8311 bring-up) — the desktop board is exactly where radio wants to live, one more reason #82 matters.

## Non-goals (v1)

- No podcast/seek/local-MP3-library management (that's a #108 File Manager consumer later).
- No on-device station search/browse — curated list only.
- No lyrics/visualizer (a cart can do that later via `table()`-style interop if we ever want it).

## Suggested build order

1. Player app over cart SONGs (host + T-Deck, windowed-tier background play) — small, all seams exist.
2. The background-play engine tick decision (with #70's PCM voice if it lands first).
3. Radio: host-first behind the wifi service, then device once #70's PCM voice + a codec module exist.

## Comments (13)

### nikola-j — 2026-11-04

The OS's media service is on dev (84c171082, P2.4). `moybyte.media` plays one background stream for one process: ICY internet radio with now-playing text, files, and M3U/PLS playlists (MP3), ducked under the focused app. The system menu has a "Stop music" row. It is available on the T-Deck and both P4s; the Guition S3 has no media share. The Music Player app itself is still to build on top of it.

### nikola-j — 2026-11-04

**Owner decisions (2026-11-04) on the Music app mockups:**
1. The curated station list is OK for a start: 14 stations, SomaFM at the core. The darker and scanner channels are left out.
2. When a compiled game needs the VM stop while radio plays, the shell asks "Stop the music to play <game>?" (Cancel / Stop & play), in the existing does-not-fit dialog, instead of a plain "too big" notice.
3. On the Guition S3 (no audio), Music shows a "this board has no audio" screen; it is not hidden.
4. **"Stop music" in the Moy system menu goes.** Make it as close to a real OS as possible: apps may add their own status menu to the bar's top right. On the desk, Music gets an app status item with a dropdown (the menu-extra model). On the T-Deck, one status button opens a scrollable control center with volume, backlight, WiFi and the apps' sections, Music's now-playing first. Both are shell features any app can use.

Mockups for both are in progress. The Music app builds on top of them.

### nikola-j — 2026-11-04

**Owner decisions on the design-pass-3 mockups (2026-11-05):**
- The T-Deck bar shows a ♫ note icon while a stream exists: accent while playing, dim while paused.
- No "Controls" row in the game pause menu. Instead the **bar shows while a game is paused**, so the control center opens over the paused game.
- The shell-wide restyle (the home tab and desk taskbar pills becoming accent text over a rule, the 70 % modal wash, 8 px hint margins) waits for the owner's look.
- The build waits for the owner's go.

### nikola-j — 2026-11-04

**Owner sign-off on the design (2026-11-05):** the focus grammar is *selected = fill* (today's pills stay), *focused row = 4 px left bar with no fill*, *focused button or cell = outline ring*, and touch shows neither. The mockup set (squashed as 0f91c08e3 on branch `music`, landing with build step 1) is approved. Build step 1, the shell's status items, control center, focus grammar, Stop & play, and the removal of the system-menu Stop music row, has started. The Music app is step 2.

### nikola-j — 2026-11-05

**Owner, 2026-11-05:** the control center scrolls with the engine's row glide, like every other scroll region, and does not page card by card as the mockup drew. Its first view ending just under the first app card is the cue that there's more below.

### nikola-j — 2026-11-05

**Owner, 2026-11-05:** the Music app's error copy doesn't say "Ask a grown-up". The bad-address error reads "This address won't play. Use one that starts with http://". The mockup is corrected on the build-step-1 branch, and step 2 takes its strings from there.

### nikola-j — 2026-11-05

**Build step 1 landed (320a5b60e):** status items (`moybyte.status`), the desk status cells and their menus, the handheld control center, the focus grammar, Stop & play, the bar over a paused game, the low and charging battery glyph, ten new icon slots, and the paused ink. The system menu's Stop music row is gone. Differs from the mockups: control-center rows are 20 px, not 18; scrolling is the engine's row glide (owner, 2026-11-05); fades stay at 10 rows; the desk menu hangs from its own cell. The T-Deck idle internal heap costs 228 B more, because the bar now reads the battery ADC at boot (IDF's calibration and locks); the wasm guard's module-free baseline is re-measured. Next: step 2, the Music app.

### nikola-j — 2026-11-05

**Owner, 2026-11-05: focus and selection marks are theme data, not a fixed grammar.** The engine supports any mark for focus and for selection per item kind (row, cell, card): fill, tint, left bar, ring, outline, underline, with the theme's colours and weights. A theme may make both fills of different strength. Selected = fill, row focus = left bar, cell focus = ring is the default the Moy themes ship. The engine and loader enforce only legibility: focus and selected must be distinguishable, focused + selected shows both, and focus has enough contrast. The design pass (`docs/media/focus_2026-11/`, branch `focusdesign`) is in review with this framing.

### nikola-j — 2026-11-05

**Build step 2 landed (7e2c200fa): the Music app.** It has radio and files, now playing, add-station, and the no-audio and no-Wi-Fi pages. Its controls are in its status item (the desk menu and the T-Deck control center). `now()` gives a local file's position and length. A game frame allocates nothing while a station plays. Stop & play is verified on the T-Deck; the check found and fixed a bug where a declined launch left its process current, so Stop & play couldn't stop the shell's stream. On glass at volume 0: the T-Deck played Groove Salad at 22.05 kHz output and the P4 at 44.1 kHz, with 0 starved. Pass: tdeck 97/1/0, guition_s3 90/1/0, p4 108/1/0, guition_p4 98/1/0. Open: whether Music gets a desk-column tile (it is off for now: a ninth tile wraps the 1024×600 column, and the placement fix is in the terminal branch); a `paused` ink in the themes; L/R tabs on a gamepad; the T-Deck `tap` verb only moves focus on a dialog button.

### nikola-j — 2026-11-05

**Owner, 2026-11-05, on the focus design (branch `focusdesign`, `docs/media/focus_2026-11/`):** it is accepted as rendered. Contrast's selected mark is the 3 px inset frame, not the solid plate. Moy cards ring, without the lift. L3's selected-tint floor is 1.3:1. The marks stay at the rendered strength: "I don't want them that jarring, they seem visible enough", so no theme's mark grows heavier than shown. To fix in the build: Contrast's frame crowds the row's text, and the control-center card shows small marks at its bottom corners in Moy Day and Blocks.

### nikola-j — 2026-11-05

**Owner, 2026-11-05:** Music and Terminal both get desk-column tiles. On a device the shipped set fits in two columns; only the test carts the on-glass suites push wrap into a third.

### nikola-j — 2026-11-05

**Focus and selection marks landed (9c9037a77).** Each theme declares a mark per item kind (row, cell, card) × state (focus, selected, both) in its `look.marks`. The loader enforces L1–L9, and `tests/test_focus_marks.py` checks the rendered sheets (a 20-test default set; `MOYBYTE_MARKS_FULL=1` runs the full sweep). Engine defects fixed: a selected value row draws; rules stay beside focus; the control center is inset and its corner notch is gone (rows take their group's ground); danger ink survives focus; pressed is the part's own `sunk`. Per theme: Moy's cards ring without the lift, and Moy Day's tint is 0.18 (1.33:1). Blocks: an ink bar on a purple fill. Contrast: a yellow row fill (keylined in Day), a 3 px selected frame, a cell ring, a Primary border and a Toggle ✓. Theme keys are found by a binary search; a custom-theme derivation took 815→407 µs on the host, and the T-Deck derivation test 26.7→23.7 s. Pass: tdeck 98/0, guition_s3 91/0, p4 109/0, guition_p4 99/0. **To check:** the desk's Contrast selected frame leaves only 1–2 px around the 11 px cap; the brightness meter read empty on the T-Deck screenshots (host renders 4/7).

### nikola-j — 2026-11-11

Landed: the Music app (7e2c200fa) plays radio and the music folder over the media service (84c171082), in the background, controlled from its status item, and in the browser (fab856e3e). The original rung-1 idea of listing carts' Music-tab songs is not in the shipped design; a small issue can carry it if it's still wanted.
