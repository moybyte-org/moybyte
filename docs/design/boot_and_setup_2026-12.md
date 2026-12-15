# Boot animation, chime and first-time setup (2026-12)

Design specification for the three connected moments that open Moybyte:

1. **The 3D boot animation** — real-time 3D rendered on Core 0 while the OS
   loads on Core 1, adding zero seconds to boot time.
2. **The boot chime** — the chosen Cmaj7 "da… do-do-do" sonic signature
   (`docs/design/boot_and_setup/chime_moy_chosen.wav`), timed directly to Moy's
   landing, floor ripples and wordmark reveal.
3. **Fullscreen first-time setup** — a warm, skippable, one-thing-per-page
   onboarding flow in the Moybyte desktop's own look that handles USB/Bluetooth
   peripherals and hands over to Editor Junior (`Moy's Jump`).

Interactive browser prototype (real-time three.js 3D voxel Moy + WebAudio
`chime_moy_chosen.wav` sync + clickable 1024×600 and 320×240 setup):
`docs/design/boot_and_setup/prototype.html`.

## Decisions (owner, 2026-12-02)

- **Look — halfway between the first proposal and the real desktop:** The board
  is for adults and kids alike. Boot and setup stay refined and premium, while
  feeling warmer, more playful and unmistakably part of Moybyte's own desktop
  (`docs/theme_and_shell_2026-11.md`, `native/moy_ui/themes/moy.json`): Moy
  Day's `#eceef3` ground with its pastel backdrop circles (`#e5e3f1`,
  `#e2e5ee`), white 12 px rounded cards with soft indigo-tinted shadows, the
  3 px `#4c3fd6` top accent stripe, 4 px left vertical focus bars, 2 px hugging
  focus rings, keycap footer hints, and the theme font stack (IBM Plex Sans in
  Moy Day, Inter in Moy Night, Atkinson Hyperlegible Next in Blocks/Contrast,
  JetBrains Mono for hostnames/code).
- **No guardians:** This is the console's boot and first-time setup, not Moy
  Island. There are no guardian/parent gates or island framing.
- **The real canonical Moy:** The 3D Moy is extruded voxel for voxel from the
  canonical 16×16 `"moy"` in `runtime/shell/chrome.py` (matched by `MOY_ART` in
  `native/moy_gfx/moy_scr.c`), preserving the top-right notch, `#83769c`
  lavender body, `#c2c3c7` top-left sheen, `#fff1e8` eyes with black pupils,
  smile, and `#7e2553` dark-pink band and stubby feet.
- **The chime is chosen:** `docs/design/boot_and_setup/chime_moy_chosen.wav`
  ("da… do-do-do" on Cmaj7) replaces the three earlier candidates. The "da" (C3)
  lands on Moy's touchdown; the 0.36 s breath and E3 · G3 · B3 run drive the
  floor ripples and `moybyte` wordmark reveal.

---

## 1. The 3D boot animation

### 1.1 Concept — Voxel Moy Assembly

The boot extrudes the canonical 16×16 `"moy"` (`runtime/shell/chrome.py`)
voxel-for-voxel in its real MOY64 palette (`#83769c` lavender body, `#7e2553`
dark-pink band and feet, `#c2c3c7` sheen, `#fff1e8` eyes, `#000000` outline,
pupils and smile — with the top-right square notch intact). Voxels swirl in from
a constellation over the active theme's ground (`moy_kernel_splash_pal`,
defaulting to Moy Day `#eceef3` with its pastel backdrop circles, or Moy Night
`#0f1127`), assemble into a lit 3D Moy over a soft planar floor reflection, land
with a playful squash-bounce on the chime's "da", send concentric ripples across
the floor under the "do-do-do" run, and settle cleanly into the flat Moy mark
above lowercase `moybyte` (`moy_boot_logo_render`, `native/moy_kernel/moy_boot.h`).

![3D boot animation 4-panel storyboard rendered from three.js](boot_and_setup/boot_storyboard.jpg)

### 1.2 Second-by-second storyboard (4.0 s total, synced to `chime_moy_chosen.wav`)

The animation opens on the stored theme's ground colour so there is never a
black flash between first light, boot, and the shell.

| Window | Beat | Camera & 3D action | Chime sync & Core 1 work |
|---|---|---|---|
| **0.00 s – 0.90 s** | **Awake** | Panel lights immediately (`moy_boot_lit()`). Voxel cubes in Moy's lavender, dark-pink and ink palette plus 36 orbital mini-cube sparkles drift inward from a wide constellation ring. Camera opens at a warm 3/4 angle (`+3.6, +1.85, +9.2`). | Core 1 starts MicroPython (`mp_task`) and mounts LittleFS / SD. Thin `#4c3fd6` progress pill fades in (`0% → 25%`). |
| **0.90 s – 1.70 s** | **Assemble** | Voxels lock bottom-to-top with staggered cubic ease-out into the 3-layer extruded canonical 16×16 Moy (top-right notch, eyes, smile, sheen, dark-pink band & feet) while rotating into front-3/4 view over an inverted planar floor reflection. | Core 1 runs `DeviceBoot` (`runtime/boot/device_boot.py`), cart scan/seed (`runtime/boot/boot_carts.py`), and Lua/theme init (`25% → 50%`). |
| **1.70 s – 2.80 s** | **Chime & Reveal** | At `t = 1.70 s` (**"da"**, C3) Moy touches down with a playful damped squash-and-bounce and soft contact shadow. After the 0.36 s breath, three concentric floor ripples (`#4c3fd6`, `#83769c`, `#7e2553`) pulse outward on **E3** (`2.06 s`), **G3** (`2.19 s`) and **B3** (`2.32 s`), sparkles bloom outward, and lowercase `moybyte` rises beneath Moy as B3 rings out. | Core 0 triggers `chime_moy_chosen.wav` over I2S DMA (`native/moy_audio/moy_aud_out.c`). Core 1 builds the shell / Setup UI (`50% → 85%`). |
| **2.80 s – 4.00 s** | **Handover** | Camera eases front-on (`0, +1.75, +8.85`). 3D shading settles smoothly into the canonical front silhouette above `moybyte`. Progress pill hits `100%` (`Ready`) and fades into Setup or the Desk. | Core 1 signals `ready`. On a fast warm boot, the ease-out lands early (~3.1 s); on a slow SD scan, Moy idles with a subtle breathing float until Core 1 is ready. |

### 1.3 Zero-latency boot architecture

The owner chose **Concept 6, Kinetic Block Bridge**
(`docs/design/boot_concepts/06_kinetic_bridge.html`); §1.1 and §1.2 are the
first proposal it replaced, kept for the look they set. What runs on the
boards is `native/moy_kernel/moy_boot.h`'s THE BOOT ANIMATION, the authority:

- **Its own task, its own core.** On a START boot first light spawns the
  kernel's BOOT task (`moy_boot_play.c`, `MOY_TASK_BOOT`) on core 0 while the
  VM (`mp_task`) boots on core 1. The VM waits only for the first frame and
  the light; the task then plays `moy_boot_anim.c`'s 3.8 s at up to the board's
  `MOY_BOOT_PLAY_FPS`. The recovery floor, a SAFE or a REPL start and a VM's
  return never play it.
- **Portable C renderer:** `native/moy_kernel/moy_boot_anim.h` /
  `moy_boot_anim.c` (host tests in `tests/test_boot_anim.py`), no Python, no
  heap and no Z-buffer: flat-shaded triangles in painter's order, rastered
  per band to libmoy's integer pixels (`moy_circ`'s discs, `moy_tri`'s
  triangles) but walking only the band's rows of each shape.
- **Each panel's own path.** Every frame is drawn through two bands of
  internal SRAM, one drawn while the other goes out, so its overdraw never
  reaches the PSRAM the VM boots in. Of a band only the columns where the
  frame can differ from what its target holds are drawn and sent: what the
  moving parts cover now and covered in the target's last frame
  (`moy_boot_anim_frame_kept`).
  On an S3 the bands are the flush engine's own bounce slots, idle while the
  engine is lent, and the task's stack is PSRAM, so the play takes no
  internal SRAM beside the booting VM; no frame is ever whole in memory:
  each band is queued to the
  panel as it is drawn, under the store's lock until it has landed so the
  card the VM reads takes the shared bus between two bands
  (`MOY_KERNEL_PANEL(band)`, `native/moy_lcd`), the flush engine lent to the
  task meanwhile (`moy_flush.h`'s THE LEND); a P4's bands are copied into its
  DSI scan buffers, a whole one by DMA and a block of one by the PPA,
  switched zero-copy (`native/p4/moy_dsi`) and paced by the glass's refresh,
  and the Guition P4's landscape bands turned onto its portrait glass by the
  PPA as they are copied.
- **The boot goes on beside it.** The console draws no boot screen while
  the animation plays (`runtime/boot/device_boot.py`), a picture nobody
  would see; a frame it presents is kept as the one owed to the glass. The
  animation always finishes, ending on the splash to the pixel, and then the
  console's owed frame or its next boot screen takes the glass with no cut.
- **The chime starts in C.** The task plays `moy_chime.c` through the mix's
  background stream (`native/moy_audio/moy_aud.h`) so its "da" reaches the
  speaker at 800 ms, at the console's level as kept for the kernel in NVS
  (`moy_kernel_volume_kept`); no level kept, or 0, is silence. While it
  plays, the animation's clock is the speaker's (`moy_aud_out_clock`), each
  frame drawn for when it will be seen, so the frame on the glass is the one
  for the note heard; the figures say how late each note's frame was.
- **Settings → Boot animation** turns it off (the still logo), kept beside
  the volume in NVS (`moy_kernel_boot_anim_kept`). The row is on every
  console, the host's drawn as a board's, which keeps it in its settings
  alone.
- **The browser page plays it too, from its first paint** (owner,
  2026-12-03, #354): while the console downloads and boots unseen, the page
  plays the animation through a port of this C
  (`firmware/web_runner/boot_anim.js`, held to the C's frames pixel for pixel
  by `tests/test_web_boot_anim_js.py`), and hands the canvas to the console
  once the animation has ended and the console has drawn a frame; a console
  not ready by then leaves the splash with its progress bar filling under the
  wordmark (`page_core.html`'s THE START, the loader's too). The port was the
  smaller over the wire: the C compiled alone to a wasm was not. Its chime
  plays with it (owner, 2026-12-12: the console is started by a tap), from the
  image's own bytes (`firmware/web_runner/chime.js`, its data written in by
  `tools/gen_chime.py --page`), wherever the browser lets the page's audio
  run: a page opened by a click on the same site carries that click, and a
  page nobody's click opened hears none, never a late one (page_core.html's
  THE CHIME). The loader plays the animation alone: its gzipped budget has
  no room for the chime's bytes. Nothing
  paints before it, no words either (owner, 2026-12-05): until a page's
  script draws the first frame the page is the ground of the splash its
  scheme picks, and the project site holds its still under no loader until
  the player's first frame. The same
  Settings row turns it off, kept in the page's storage with the console's
  splash palette, as a board keeps both in NVS.

### 1.4 Per-tier rendering, performance budget & hardware reality

Demoscene and open-source ESP32 software rasterizers demonstrate that dual-core
Xtensa ESP32-S3 (240 MHz) reliably pushes 650–1,300 flat/Gouraud triangles at
30–60 fps at 320×240, while dual-core RISC-V ESP32-P4 (400 MHz with 128-bit PIE
vector extensions and MIPI-DSI) pushes 4,500+ triangles at 30–55 fps. The
greedy-meshed canonical Moy sculpture stays well under those ceilings, leaving
generous headroom for full-panel fill and clean 60 fps motion.

| Hardware tier | Panel & bus | Rendering pipeline | Target FPS | Triangle budget | RAM budget (SRAM / PSRAM) | Existing native pieces reused |
|---|---|---|---|---|---|---|
| **ESP32-P4 Desk** (`p4` 1024×600, `guition_p4` / `elecrow_p4` 1280×800) | MIPI-DSI, triple-buffered (`device/p4_canvas.py`) | **P4 PPA** (`moy_ppa`) clears the full framebuffer, draws the theme's pastel backdrop circles and composites the translucent reflection floor in DMA hardware; Core 0 software-rasterizes flat-lit + rim-lit triangles directly into a centred 512×384 viewport (or 2× PPA-scaled to full glass) using integer span loops (aligned with `docs/future/engine3d_2026-10.md` §3.1). 36 sparkle sprites + anti-aliased `moybyte` wordmark (`moy_path_text`). | **60 fps** (16.6 ms budget; ~6–8 ms estimated render) | **~480 visible tris** (greedy-meshed voxel quads + reflection pass) | **< 24 KB** internal SRAM (vertex/face scratch); **0 B** extra PSRAM (uses existing DSI back buffer) | `moy_ppa`, `moy_scr.c`, `moy_path.c`, `moy_gfx_kernels.c`, `moy_aud_out.c` |
| **ESP32-S3 Handhelds** (`tdeck` 320×240, `cores3` 320×240, `guition_s3` 480×320) | SPI / QSPI panel (`native/moy_flush`) | Scanline-banded software triangle rasterizer on Core 0 writing into the existing flush band buffer; greedy-meshed 3D Moy (outer shell only) + 18-particle ring + dithered floor shadow/reflection strip. Shares SPI bus cleanly with SD via existing bus gate (`native/moy_sd/moy_sd.c`): animation pauses frame-flush only during active SD read bursts. | **30–40 fps** (25–33 ms budget; SPI flush-bound) | **~220 visible tris** | **< 12 KB** internal SRAM; **0 B** extra PSRAM | `moy_scr.c` banded draw (`moy_scr_draw`), `moy_gfx_kernels.c` (`tri`), `moy_flush.c` |
| **Weakest / Headless boards** (`xiao_zero`, `c3_zero`, or low-PSRAM fallback) | Headless or small SPI | Headless boards skip graphics and play only the chime (if speaker attached) or serial banner. Low-memory panel fallback renders the 2D scaling Moy + smooth expanding ring from `moy_scr.c` (no 3D transform). | **20–30 fps** (2D fallback) | **0 tris** (2D vector/rect) | **< 4 KB** SRAM | `moy_boot_logo_render`, `moy_scr.c` |

*Measured per-board frame rates belong in `docs/perf/ledger.md` once
implemented; the figures above are design budgets.*

---

## 2. The chosen boot chime (owner, 2026-12-02)

`docs/design/boot_and_setup/chime_moy_chosen.wav` (3.0 s, 44.1 kHz 16-bit
stereo) is the boot chime: an original **"da… do-do-do"** on **Cmaj7**, after
the chords that open hijaq's "just turn it on and make something" (the owner's
reference; nothing of the recording is used).

### 2.1 Musical & synthesis recipe

- **Notes & timing:** **C3** root (`0.00 s`, "da"), a breath of **0.36 s**, then
  **E3** (`0.36 s`), **G3** (`0.49 s`) and **B3** (`0.62 s`) at **0.13 s**
  apart, ringing out on the B.
- **Voice:** One sawtooth-like harmonic series (`0, -7, -10.5, -12, -14, -16,
  -18.5, -20.5 dB` for harmonics 1 to 8, then about `1.5 dB` less each), thinned
  below **330 Hz** so small 1 W–2 W board speakers stay clean without sub-bass
  mud, with a **25 ms** attack and **0.95 s** decay.
- **Space:** Two voices detuned by **0.15%** for stereo width, plus three short
  room taps.
- **Boot sync:** The "da" (C3) lands on Moy's landing on the bridge's
  keyframe block (`MOY_BOOT_ANIM_CHIME_MS`, 800 ms into the animation); the
  E3 · G3 · B3 run re-stacks the towers, drops the capstones and lifts Moy
  into its twirl as `moybyte` enters (`native/moy_kernel/moy_boot_anim.h`).

### 2.2 Device playback footprint

The boards play the recording itself: `tools/gen_chime.py` averages its two
channels, halves it to 22,050 Hz and IMA-ADPCM codes it into
`native/moy_kernel/moy_chime_data.h` (33 KB of flash, generated, never
edited; `tests/test_boot_anim.py` fails a header that differs from the
recording). `moy_chime.c` decodes it as it plays, at the speaker's rate and
channels (`native/moy_audio/moy_aud_out.c`: 22,050 Hz mono on the S3s,
44,100 Hz stereo on the P4s).

---

## 3. Fullscreen first-time setup

### 3.1 Desktop-aligned look & behaviour

Today `runtime/system/setup_ui.py` runs inside `SettingsLayer` as a windowed
sub-page on the P4 desk. The redesign elevates it to a **dedicated fullscreen
first-run layer** (`+runtime/system/setup_layer.py` over the existing `uitree`
engine) that shares the real desktop's visual grammar (`docs/theme_and_shell_2026-11.md`,
`native/moy_ui/themes/moy.json`):

- **Fullscreen, zero desk chrome, 100% Moybyte:** No top bar, no window buttons,
  no desktop icons behind it — the glass shows the active theme's ground and
  pastel backdrop circles (`#eceef3` + `#e5e3f1` / `#e2e5ee` in Moy Day), with
  one centred elevated white card (`12 px` radius, soft `#1b2040` 18% shadow,
  and the desktop's signature **3 px `#4c3fd6` top accent stripe**).
- **Real desktop marks & hints:** Grouped lists use Moy's **4 px left vertical
  accent bar** for focus, soft `accent` tint for selection, **2 px hugging
  rings** on focused cards/pills, and crisp `1 px` `#c0c3ce` keycap hints at the
  bottom left of the card (`↵`, `Esc`, `← →`).
- **One thing per page, every step skippable:** A quiet `Skip setup` action sits
  top-right on every step; each step's primary footer button reads **Skip** while
  unfilled and switches to **Next** as soon as the user picks or types
  something. `Back` (or `Esc` / `B` / handheld `HOME`) steps backward without
  losing entered values.
- **No guardians:** Straightforward, warm copy for kids and adults alike, with
  no parent/guardian gates.
- **Ask once, reopen anytime:** Keeps the existing `moy_docs.mark_setup` rule —
  cleared when setup opens so a power cut never traps the console, and
  re-runnable anytime from Settings → *Set up again*.

![Fullscreen first-time setup on P4 Desk 1024x600](boot_and_setup/setup_1024x600.jpg)

![Fullscreen first-time setup on Handheld 320x240](boot_and_setup/setup_320x240.jpg)

### 3.2 Step-by-step flow

| # | Step | Goal | Primary control & live behaviour | Skip / Escape |
|---|---|---|---|---|
| **1** | **Hello & Language** | Warm welcome; pick UI language. | Canonical pixel Moy on a soft tile above a cycling multilingual greeting (*hello · hola · bonjour · hallo · ciao · こんにちは · zdravo*) and language selector pills. | `Skip setup` (top right) ends setup immediately; `Start` advances. |
| **2** | **Pick a Look** | Make the console feel yours immediately. | Mini-window theme cards matching Settings → Appearance (**Moy**, **Blocks**, **Contrast**) plus a **Day / Night** segmented toggle where supported. Selecting any card or mode **restyles the entire fullscreen setup live** (`ws.look.set_theme`). | `Next` keeps default (Moy Day). |
| **3** | **Keyboard & pointer** *(new)* | Ensure the user can type and point comfortably before Wi-Fi / Name / Password. | **Auto-detects USB HID** (`moy_usb_hidin_source()`, `moy_usb_hidin_mice()` in `native/moy_input/modmoy_input.c`) in a Settings-style *Connected* group (`Keyboard`, `Mouse`).<br>• **If both USB keyboard & mouse are present** (or on a T-Deck with built-in keyboard + trackball), shows green `Ready` pills and advances with one tap/Enter.<br>• **If either is missing**, automatically starts BLE HID scanning (`SettingsLayer._bt_service()`) and lists nearby keyboards, mice and gamepads in a *Bluetooth nearby* group for one-tap **Pair**.<br>• **Touch-only path:** A clear **Use touch only** action advances without requiring a keyboard; subsequent text steps automatically show the on-screen touch keyboard or offer one-tap Skip. | `Skip` or `Use touch only`. |
| **4** | **Wi-Fi** *(where radio exists)* | Enable clock sync, OTA updates and browser editing. | Grouped *Nearby networks* list (SSID + lock icon). Tapping a secured network opens an inline password sheet; joining turns the footer button to `Next`. | `Skip` (console works fully offline). |
| **5** | **Name this console** | Friendly mDNS hostname (`<name>.local`). | Single `#8f94a3`-bordered input field pre-hinted with `_ssh.default_name()` (e.g. `moybyte-desk`) and live JetBrains Mono `http://<name>.local` badge. | `Skip` keeps default name. |
| **6** | **Console password** | Protect SSH and browser-editor access over Wi-Fi. | Plain-language explanation (`password_ui.SAYS`) + single password field; clearly optional. | `Skip` leaves remote login unconfigured until set in Settings. |
| **7** | **Make your first game** | Signature Moybyte handover (*See it. Play it. Open it. Change it.*). | Introduces **Moy's Jump** (`system_carts/moybyte.moys_jump.moy`) as an unfinished starter cart ("Moy's Jump is almost finished — Level 2 just needs a jump rule."). | `Not now` goes straight to the Desk (P4) or Home (handheld). |

### 3.3 Responsive layout & input across hardware tiers

| Hardware tier | Layout geometry | Input & navigation |
|---|---|---|
| **P4 Desk (1024×600 & 1280×800)** | Centred elevated white card (`max-width: 700 px`, `12 px` radius, `3 px` top accent stripe, soft indigo-tinted shadow) over the theme's pastel-circled ground. Top progress dots + `Skip setup`; footer carries keycap hints (left) and `Back` / `Next` (right). | **Mouse:** hover + click.<br>**Touch:** 44 px+ tap targets.<br>**Keyboard:** `Tab` / `Arrow` moves focus, `Enter` activates, `Esc` goes back. |
| **T-Deck (320×240, keyboard + trackball)** | Full-bleed compact card (`10 px` inset, `2 px` top accent stripe, compact 3-column theme previews, 4 single-row language pills). Step 3 detects built-in keyboard + trackball and shows both `Ready`. | **Trackball:** moves focus ring/bar; click activates.<br>**Keyboard:** direct typing on Name/Password, `Enter` = Next, `Esc` = Back. |
| **CoreS3 (320×240, gamepad + touch) & Guition S3 (480×320, touch)** | Compact fullscreen card; 480×320 uses wider cards and larger type. On CoreS3, Step 3 acknowledges the built-in gamepad and offers BLE keyboard pairing or touch-only. | **Gamepad:** D-pad moves focus, `A` confirms, `B` goes back, `Start` advances.<br>**Touch:** direct tap on cards, list rows and footer buttons. |

### 3.4 Handover to Editor Junior & Moy's Jump

Following `docs/junior_learning_2026-12.md` §1 (one unfinished starter cart,
`Moy's Jump`, whose Level 1 only walks right and whose Level 2 asks the user to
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
  prototype: real-time three.js (`0.170.0` pinned CDN) voxel extrusion of
  canonical 16×16 Moy synced via WebAudio to `chime_moy_chosen.wav`, live P4
  (1024×600) / Handheld (320×240) viewport switcher, USB/Bluetooth peripheral
  simulator, live Moy / Blocks / Contrast theme switcher, and all 7 clickable
  setup steps.
- `docs/design/boot_and_setup/chime_moy_chosen.wav` — the chosen Cmaj7
  "da… do-do-do" boot chime (44.1 kHz 16-bit stereo, 3.0 s).
- `docs/design/boot_and_setup/boot_storyboard.jpg` — 4-panel boot storyboard
  rendered directly from the prototype's three.js scene.
- `docs/design/boot_and_setup/setup_1024x600.jpg` — P4 Desk (1024×600) setup
  plate (Hello, Keyboard & Pointer, Pick a Look, Make Your First Game).
- `docs/design/boot_and_setup/setup_320x240.jpg` — Handheld (320×240) setup
  plate (Hello, Keyboard & Trackball, Pick a Look, Play Moy's Jump).
