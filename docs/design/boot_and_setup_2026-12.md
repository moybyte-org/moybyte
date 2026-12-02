# Boot animation, chime and first-time setup (2026-12)

**Design proposal (2026-12-02)** for the owner of Moybyte. It covers three
connected moments that define the first impression of the OS:

1. **The 3D boot animation** — real-time 3D rendered on Core 0 while the OS
   loads on Core 1, adding zero seconds to boot time.
2. **The boot chime** — a two-chord ("do-du") sonic signature tuned for small
   board speakers and headphones alike, with three synthesized WAV candidates.
3. **Fullscreen first-time setup** — an iPad-like, skippable, one-thing-per-page
   onboarding flow that guides USB/Bluetooth peripheral setup and hands over to
   Editor Junior (`Moy's Jump`).

Interactive browser prototype (three.js 3D boot + WebAudio chimes + clickable
1024×600 and 320×240 setup): `docs/design/boot_and_setup/prototype.html`.

---

## 1. The 3D boot animation

### 1.1 Concepts considered

| Concept | Visual hook | Strengths | Risks |
|---|---|---|---|
| **A. Voxel Moy Assembly** *(recommended)* | 3D extruded voxels of the 16×16 Moy mark (`MOY_ART` in `native/moy_gfx/moy_scr.c`) swirl in from a luminous constellation, assemble into a lit rotating 3D Moy over a soft planar floor reflection, land with a squash-bounce ripple on the chime beat, and settle cleanly into the flat `moybyte` splash mark. | Immediately legible as Moybyte; scales gracefully from 480 triangles on P4 to 140 triangles on S3; zero texture RAM needed (pure flat/Gouraud-shaded faces in Moy's 5-colour palette). | Requires crisp ease-out timing so the 3D-to-flat handover feels intentional, not abrupt. |
| **B. Orbiting Cartridge Monolith** | A glossy 3D cartridge shell spins in from dark space, opens a glowing slot, and projects the `moybyte` wordmark upward. | Strong gaming-console nostalgia (GameCube / PS2 energy). | Less personal than Moy; reads more like a game console than a real OS (`docs/theme_and_shell_2026-11.md` §1.2 L0). |
| **C. Floating Island Diorama** | A low-poly rotating island with Moy standing on a hill under orbiting stars (echoing the classic night wallpaper). | Charming storybook feel. | Too busy at 320×240 and harder to hold at 60 fps on P4 without a Z-buffer. |

**Recommendation: Concept A — Voxel Moy Assembly.** It turns the existing
iconography (`MOY_ART`) into a showcase of real-time 3D math, lighting,
particles and reflection, and dissolves seamlessly into the exact flat mark
already drawn by `moy_boot_logo_render` (`native/moy_kernel/moy_boot.h`).

![3D boot animation 4-panel storyboard](boot_and_setup/boot_storyboard.jpg)

### 1.2 Second-by-second storyboard (4.0 s total)

The animation plays on the stored theme's ground colour (`moy_kernel_splash_pal`,
defaulting to Moy Day `#eceef3` or Moy Night `#0f1127`), so there is never a
black flash between first light, boot, and the shell.

| Window | Beat | Camera & 3D action | Audio & OS background work |
|---|---|---|---|
| **0.0 s – 1.0 s** | **Awake** | Panel lights immediately (`moy_boot_lit()`). ~60 bevelled indigo/violet voxel cubes and 48 orbital sparkle particles drift inward from a wide ring. Camera starts low at a dramatic 3/4 angle (`+2.6, +1.1, +6.4`). | Core 1 starts MicroPython (`mp_task`) and mounts LittleFS / SD. Thin progress pill fades in at bottom (`0% → 25%`). |
| **1.0 s – 2.2 s** | **Assemble** | Voxels snap into the 3D Moy sculpture bottom-to-top with staggered cubic ease-out while the sculpture rotates `−240° → 0°` around Y. Directional key light + indigo rim light shade every face; an inverted planar reflection mirrors Moy on the glossy ground plane. | Core 1 runs `DeviceBoot` (`runtime/boot/device_boot.py`), cart scan/seed (`runtime/boot/boot_carts.py`), and Lua/theme init (`25% → 65%`). |
| **2.2 s – 3.2 s** | **Chime & Reveal** | At `t = 2.15 s` ("do") Moy touches down with a damped squash-and-bounce (`+10% / −5%` scale); at `t = 2.51 s` ("du") an accent ripple ring expands across the reflective floor, sparkles dissolve outward, and the bold lowercase `moybyte` wordmark rises beneath. | Core 0 triggers the two-chord chime over I2S DMA (`native/moy_audio/moy_aud_out.c`). Core 1 builds the shell / Setup UI (`65% → 95%`). |
| **3.2 s – 4.0 s** | **Handover** | Camera eases front-on (`0, +1.95, +7.6`). Directional shading softens into the exact flat Moy silhouette above `moybyte`. Progress pill hits `100%` and fades. | Core 1 signals `ready`. If Core 1 finishes early (e.g. fast warm boot on P4), the animation gently accelerates its ease-out to land by ~3.0 s; if a slow SD scan takes longer, Moy idles with a subtle 3° breathing float until Core 1 is ready. |

### 1.3 Zero-latency boot architecture

Today `moy_kernel.c` draws one static logo before `mp_task` starts on Core 1,
and `DeviceBoot` repaints the static splash between load milestones. Under this
design:

- **Core 0 owns the boot animation task** (`+native/moy_kernel/moy_boot_anim.c`),
  started right after `moy_boot_lit()` brings up the panel. Because `mp_task` is
  pinned to Core 1 on both ESP32-P4 and ESP32-S3 (`native/moy_kernel/README.md`),
  Core 0 renders 3D frames concurrently while Core 1 boots Python and scans
  carts.
- **No Python, no allocations, no Z-buffer.** The 3D Moy mesh is a static const
  table in flash (~4 KB). Painter's algorithm (back-to-front radix/insertion sort
  on face centroid Z) plus backface culling eliminates a full-screen depth buffer
  (saving 1.2 MB on 1024×600).
- **Progress updates are lock-free.** `DeviceBoot` writes a single atomic
  `(permille, stage_id)` pair; Core 0 reads it each frame to advance the thin
  progress pill and status line without ever stalling Core 1.
- **Audio starts directly in C.** `moy_aud_out` plays a compact ADPCM or
  table-synthesized chime buffer from Core 0 before Python opens an audio
  session, then hands the I2S feeder cleanly to `moy_aud`.

### 1.4 Per-tier rendering, performance budget & hardware reality

Demoscene and open-source ESP32 software rasterizers (e.g. `Jet`, `a3d`,
`esp32_3d_engine`) demonstrate that dual-core Xtensa ESP32-S3 (240 MHz) reliably
pushes 650–1,300 flat/Gouraud triangles at 30–60 fps at 320×240, while dual-core
RISC-V ESP32-P4 (400 MHz with 128-bit PIE vector extensions and MIPI-DSI) pushes
4,500+ triangles at 30–55 fps. Our Moy voxel sculpture needs far fewer polygons
than those ceilings, leaving generous headroom for full-panel fill and clean
60 fps motion.

| Hardware tier | Panel & bus | Rendering pipeline | Target FPS | Triangle budget | RAM budget (SRAM / PSRAM) | Existing native pieces reused |
|---|---|---|---|---|---|---|
| **ESP32-P4 Desk** (`p4` 1024×600, `guition_p4` / `elecrow_p4` 1280×800) | MIPI-DSI, triple-buffered (`device/p4_canvas.py`) | **P4 PPA** (`moy_ppa`) clears the full framebuffer and composites the translucent reflection floor in DMA hardware; Core 0 software-rasterizes flat-lit + rim-lit triangles directly into a centred 512×384 viewport (or 2× PPA-scaled to full glass) using integer span loops (aligned with `docs/engine3d_2026-10.md` §3.1). 48 sparkle sprites + anti-aliased `moybyte` wordmark (`moy_path_text`). | **60 fps** (16.6 ms budget; ~6–8 ms estimated render) | **~480 visible tris** (merged greedy-meshed voxel quads + reflection pass) | **< 24 KB** internal SRAM (vertex/face scratch); **0 B** extra PSRAM (uses existing DSI back buffer) | `moy_ppa`, `moy_scr.c`, `moy_path.c`, `moy_gfx_kernels.c`, `moy_aud_out.c` |
| **ESP32-S3 Handhelds** (`tdeck` 320×240, `cores3` 320×240, `guition_s3` 480×320) | SPI / QSPI panel (`native/moy_flush`) | Scanline-banded software triangle rasterizer on Core 0 writing into the existing flush band buffer; greedy-meshed 3D Moy (outer shell only) + simplified 24-particle ring + dithered floor shadow/reflection strip. Shares SPI bus cleanly with SD via existing bus gate (`native/moy_sd/moy_sd.c`): animation pauses frame-flush only during active SD read bursts. | **30–40 fps** (25–33 ms budget; SPI flush-bound) | **~220 visible tris** | **< 12 KB** internal SRAM; **0 B** extra PSRAM | `moy_scr.c` banded draw (`moy_scr_draw`), `moy_gfx_kernels.c` (`tri`), `moy_flush.c` |
| **Weakest / Headless boards** (`xiao_zero`, `c3_zero`, or low-PSRAM fallback) | Headless or small SPI | Headless boards skip graphics and play only the chime (if speaker attached) or serial banner. Low-memory panel fallback renders the 2D scaling Moy + smooth expanding ring from `moy_scr.c` (no 3D transform). | **20–30 fps** (2D fallback) | **0 tris** (2D vector/rect) | **< 4 KB** SRAM | `moy_boot_logo_render`, `moy_scr.c` |

*Note: Measured per-board frame rates belong in `docs/perf/ledger.md` once
implemented; the figures above are design budgets.*

---

## 2. The boot chime ("do-du")

### 2.1 Reference landscape

Iconic startup sounds succeed by compressing emotional tone and hardware
capability into 1–5 seconds:

- **Apple Macintosh** (C major classic / F# major modern): wide, open major
  voicing that signals warmth, clarity and "hardware healthy".
- **Sony PlayStation (PS1)**: dramatic sweeping tension resolving into cavernous
  crystalline bells — awe and immersion.
- **Nintendo GameCube**: bouncy pentatonic marimba — immediate playfulness and
  physical joy.
- **Nintendo Switch**: two pitched percussive clicks (descending 4th/5th) —
  tactile snap, zero fluff.
- **Windows 95** (Brian Eno): suspended add9 upward lift — optimistic horizon
  without a heavy corporate cadence.
- **Xbox (original / One)**: low mechanical power-up into a bright three-note
  open interval.

### 2.2 Hardware acoustic constraints

Moybyte boards use small 1W–2W speakers driven via I2S (`native/moy_audio/moy_aud_out.c`,
22,050 Hz mono on S3 handhelds, 44,100 Hz stereo on P4 desks with ES8311). Tiny
enclosures roll off steeply below ~200 Hz. Therefore, every candidate places its
core harmonic identity between **260 Hz and 2.2 kHz**, uses gentle FM/harmonic
partials so the fundamental is psychoacoustically reinforced on small speakers,
and avoids sub-bass mud.

### 2.3 Three candidate two-chord ("do-du") chimes

All three WAVs are rendered at 44.1 kHz 16-bit stereo under
`docs/design/boot_and_setup/` and are playable live in `prototype.html`:

| Candidate | Progression ("do" → "du") | Voicing (notes) | Instrument & envelope | Duration | WAV file |
|---|---|---|---|---|---|
| **A. Moy Wake** *(recommended)* | **Fmaj9 → Cmaj9** (plagal upward lift) | **do:** F3–C4–G4–A4–E5<br>**du:** C4–G4–D5–E5–G5–C6 | Warm electric piano (sine+FM bell transient, 8 ms attack) with ±3 cent stereo chorus and 1.4 s room tail. | 2.3 s | `docs/design/boot_and_setup/chime_a_moy_wake.wav` |
| **B. Voxel Pluck** | **A9sus4 → Dmaj9** (crisp tactile snap) | **do:** A3–E4–G4–B4–D5<br>**du:** D4–A4–E5–F#5–A5 | Rosewood marimba strike (3 ms attack, 3.98× bar partial) on "do" blooming into singing glass bells on "du". | 2.0 s | `docs/design/boot_and_setup/chime_b_voxel_pluck.wav` |
| **C. Silicon Dawn** | **Ebmaj7(#11) → Bbmaj9** (cinematic desktop) | **do:** Eb3–Bb3–D4–G4–A4<br>**du:** Bb3–F4–C5–D5–F5–Bb5 | Detuned filtered polysynth pad (45 ms swell, low-pass closing tail) layered with pure crystalline chime partials. | 2.5 s | `docs/design/boot_and_setup/chime_c_silicon_dawn.wav` |

**Why Candidate A ("Moy Wake") fits Moy best:**
It threads the exact needle of `docs/os_voice_v1.md` §2.1 (*kid-first,
enthusiast-proof*): warmer and more refined than a toy jingle, brighter and more
welcoming than a dark sci-fi drone. The Fmaj9 → Cmaj9 plagal lift ("do" =
curious anticipation, "du" = home) pairs naturally with Moy's bounce landing,
and its C4–G5 voicing cuts cleanly through a T-Deck speaker while sounding rich
on a P4 desk.

**Device playback footprint:** A single 22.05 kHz IMA-ADPCM mono asset for
Candidate A is **~25 KB** in flash (or ~1.2 KB of C synth code using a 6-voice
fixed-point sine+FM generator on Core 0).

---

## 3. Fullscreen first-time setup

### 3.1 What changes from today

Today `runtime/system/setup_ui.py` runs inside `SettingsLayer` as a windowed
sub-page on the P4 desk. The redesign elevates it to a **dedicated fullscreen
first-run layer** (`+runtime/system/setup_layer.py` over the existing `uitree`
engine):

- **Fullscreen, zero chrome:** No top bar, no window frame, no desktop icons
  behind it — the entire glass is one calm, themed stage (using the active
  theme's ground + soft decorative orbs on P4).
- **One thing per page, smooth horizontal transitions:** Advancing slides the
  current card out left and the next card in from the right (280 ms cubic
  ease-out; instant swap on low-FPS fallback).
- **Every step is skippable:** A quiet `Skip setup` action sits in the top-right
  corner on every step; each step's primary footer button reads **Skip** while
  unfilled and switches to **Next** as soon as the user picks or types
  something. `Back` (or `Esc` / `B` / handheld `HOME`) steps backward without
  losing entered values.
- **Ask once, reopen anytime:** Keeps the existing `moy_docs.mark_setup` rule —
  cleared when setup opens so a power cut never traps the console, and
  re-runnable anytime from Settings → *Set up again*.

![Fullscreen setup screens on P4 1024x600 and T-Deck 320x240](boot_and_setup/setup_screens.jpg)

### 3.2 Step-by-step flow

| # | Step | Goal | Primary control & live behaviour | Skip / Escape |
|---|---|---|---|---|
| **1** | **Hello & Language** | Warm iPad-like welcome; pick UI language. | Animated multilingual greeting cycling smoothly (*hello · hola · bonjour · hallo · ciao · こんにちは · zdravo*) under a crisp Moy mark, with language selector pills beneath. | `Skip setup` (top right) ends setup immediately; `Start` advances. |
| **2** | **Pick a Look** | Make the console feel yours immediately. | Interactive theme cards (**Moy**, **Blocks**, **Contrast**) plus a **Day / Night** segmented toggle where supported. Selecting any card or mode **restyles the entire fullscreen setup live** (`ws.look.set_theme`). | `Next` keeps default (Moy Day). |
| **3** | **Peripherals** *(new)* | Ensure the user can type and point comfortably before Wi-Fi / Name / Password. | **Auto-detects USB HID** (`moy_usb_hidin_source()`, `moy_usb_hidin_mice()` in `native/moy_input/modmoy_input.c`) and shows live status badges (`Keyboard: USB`, `Mouse: USB`).<br>• **If both USB keyboard & mouse are present** (or on a T-Deck with built-in keyboard + trackball), shows green confirmation badges and advances with one tap/Enter.<br>• **If either is missing**, automatically starts BLE HID scanning (`SettingsLayer._bt_service()`) and lists nearby keyboards, mice and gamepads inline for one-tap **Pair** (no jumping into Settings).<br>• **Touch-only path:** A clear **"Continue with touch only"** button advances without requiring a keyboard; subsequent text steps (Name, Password) automatically show the on-screen touch keyboard or offer one-tap Skip. | `Skip` or `Continue with touch only`. |
| **4** | **Wi-Fi** *(where radio exists)* | Enable clock sync, OTA updates and browser editing. | Inline nearby network list (SSID + signal strength + lock icon). Tapping a secured network opens an inline password sheet (with on-screen keyboard if touch-only); joining turns the footer button to `Next`. | `Skip` (console works fully offline). |
| **5** | **Name this console** | Friendly mDNS hostname (`<name>.local`). | Single centred text field pre-hinted with `_ssh.default_name()` (e.g. `moybyte-desk`). Pressing `Enter` keeps it and advances. Skipped automatically only if the board has neither keyboard nor touch. | `Skip` keeps default name. |
| **6** | **Console password** | Protect SSH and browser-editor access over Wi-Fi. | Plain-language explanation (`password_ui.SAYS`) + single password field. No complex rules beyond a sensible minimum; clearly marked optional. | `Skip` leaves remote login unconfigured until set in Settings. |
| **7** | **Make a game** | Signature Moybyte handover (*See it. Play it. Open it. Change it.*). | Introduces **Moy's Jump** (`system_carts/moybyte.moys_jump.moy`) as an unfinished first game ("Moy's Jump is almost finished — it just needs a jump rule."). | `Not now` goes straight to the Desktop (P4) or Home (handheld). |

### 3.3 Responsive layout & input across hardware tiers

| Hardware tier | Layout geometry | Input & navigation |
|---|---|---|
| **P4 Desk (1024×600 & 1280×800)** | Centred elevated card (`max-width: 680 px`, 16 px radius, soft shadow) floating over the theme ground with subtle backdrop orbs. Top progress pill dots + `Skip setup`; clean bottom bar with `Back` (left) and `Next` / `Skip` (right). | **Mouse:** hover + click.<br>**Touch:** large 44 px+ tap targets, horizontal swipe optional.<br>**Keyboard:** `Tab` / `Arrow` moves focus, `Enter` activates, `Esc` goes back. |
| **T-Deck (320×240, keyboard + trackball)** | Full-bleed compact card (10 px inset, no decorative orbs, 1-line subtitles, 3-column compact theme cards). Peripherals step detects built-in keyboard + trackball and shows them ready (still offering BLE mouse/gamepad pairing if desired, or auto-passing cleanly). | **Trackball:** moves focus ring; click activates.<br>**Keyboard:** direct typing on Name/Password, `Enter` = Next, `Esc` = Back. |
| **CoreS3 (320×240, gamepad + touch) & Guition S3 (480×320, touch)** | Compact fullscreen card; 480×320 uses slightly wider cards and larger type. On CoreS3, Peripherals acknowledges the built-in gamepad and offers BLE keyboard pairing or touch-only. | **Gamepad:** D-pad moves focus, `A` confirms, `B` goes back, `Start` advances.<br>**Touch:** direct tap on cards, list rows and footer buttons. |

### 3.4 Handover to Editor Junior & Moy's Jump

Following `docs/junior_learning_2026-12.md` §1 (one unfinished starter cart,
`Moy's Jump`, whose Level 1 only walks right and whose Level 2 asks the child to
add a jump):

- **On a P4 Desk (and browser):** Tapping **Open in Editor Junior** dissolves
  the fullscreen setup directly into **Editor Junior** hosting `Moy's Jump`
  (via `Workstation.open_in_editor`), with Moy's first gentle picture hint ready
  once the player tries Level 1. Choosing **Not now** dissolves into the Desk
  with the newly chosen theme already applied.
- **On a 320×240 / 480×320 Handheld:** Per `docs/junior_learning_2026-12.md`
  §1 Q11 (handhelds play the unfinished cart and edit from a browser), the
  primary button reads **Play Moy's Jump** with a short note that connecting
  from a computer browser opens Editor Junior. Choosing **Not now** dissolves
  into the Console Home carousel.

---

## 4. Prototype & assets

All design assets live under `docs/design/boot_and_setup/`:

- `docs/design/boot_and_setup/prototype.html` — self-contained interactive
  prototype: real-time three.js (`0.170.0` pinned CDN) 3D Moy boot animation,
  WebAudio synthesis of all three chime candidates, live P4 (1024×600) /
  Handheld (320×240) viewport switcher, USB/Bluetooth peripheral simulator, and
  all 7 clickable setup steps.
- `docs/design/boot_and_setup/chime_a_moy_wake.wav` — Candidate A (*Moy Wake*,
  Fmaj9 → Cmaj9, recommended).
- `docs/design/boot_and_setup/chime_b_voxel_pluck.wav` — Candidate B (*Voxel
  Pluck*, A9sus4 → Dmaj9).
- `docs/design/boot_and_setup/chime_c_silicon_dawn.wav` — Candidate C (*Silicon
  Dawn*, Ebmaj7#11 → Bbmaj9).
- `docs/design/boot_and_setup/boot_storyboard.jpg` — 4-panel boot storyboard.
- `docs/design/boot_and_setup/setup_screens.jpg` — P4 & T-Deck setup screens.

## The chosen chime (owner, 2026-12-02)

`boot_and_setup/chime_moy_chosen.wav` replaces the three candidates above:
an original "da... do-do-do" on Cmaj7, after the chords that open hijaq's
"just turn it on and make something" (the owner's reference; nothing of the
recording is used). The C3 root, a breath of 0.36 s, then E3, G3 and B3 at
0.13 s apart, ringing out on the B. One voice: a sawtooth-like series of
harmonics (0, -7, -10.5, -12, -14, -16, -18.5, -20.5 dB for harmonics 1 to
8, then about 1.5 dB less each), the part under 330 Hz thinned, a 25 ms
attack and a 0.95 s decay, two voices detuned by 0.15% for width, and three
short room taps. Notes in the boot: the "da" on Moy's landing, the run under
the ripple.
