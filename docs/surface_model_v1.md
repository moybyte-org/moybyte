# Surface model v1 — the presentation contract for every backend

**State: settled (2026-10-27).** The amendments (§13–§16) are dated where
they land; §12 is the review ledger the contract was locked against.
**Tracks:** #73/#105 (windowed WM), #58 (P4 port), #175/#176 (web runner), #113
(scroll), #163 (grid kernels), #76/#153 (web deltas).
**Relation to prior docs:** this is the successor that
`docs/history/ui_damage_model_v1.md`'s §0 review outcome asks for — it builds the
§2.1 consolidation that survived that review (one invalidation mechanism instead
of six, at *surface* granularity) and refuses everything that review killed
(fine-grained damage, inferred static content). That doc was archived 2026-08-27
and its still-binding kernel folded in as **§14**, so live code cites this file.
It does not supersede `shell_ux_v1.md` (what the UI does) or
`theme_and_shell_2026-11.md` (how it looks); it governs **how pixels reach glass**.

**How to use this doc:** this is the contract. A new backend implements §4 and its
annex in §5; it does not invent a new invalidation mechanism (Law L10). A change
to the model is a change to THIS file first, reviewed the same way. §5.4 and §6
record the web transport §13 retired; the wasm head is an ordinary raster tier.
§8 is the
graveyard — approaches already tried and buried with evidence; re-proposing one
requires new evidence, not new enthusiasm. Performance statements in this doc are
labeled **MEASURED** (with the source), **ESTIMATED** (arithmetic shown), or
**PREDICTED** (with the falsifiable gate that settles them) — an unlabeled claim
is a doc bug.

---

## 1. The model in one page

The shell's rendering has three separable costs:

1. **Deciding what to draw** — walking the UI, issuing draw verbs. Python
   dispatch. Attacked by kernels/batching (#163, `spr_batch`, `fill_rects`) —
   NOT by this spec.
2. **Rasterizing the commands** — attacked by the native verbs, the PPA, and
   record-only elision. NOT by this spec.
3. **Re-doing 1+2 when nothing relevant changed** — THIS spec.

The verdict, from the evidence accumulated across every target:

| layer | model | why |
|---|---|---|
| widget logic | **immediate mode** — every surface repaint re-runs its layout/draw code | one codebase reflows from 320×240 to any window size (#39); `draw(dt)` stays a pure function, which the whole golden/deterministic test harness depends on; the shell stays small |
| surfaces | **retained** — every WM surface has identity, local content, and placement, with an explicit change signal | drags/resizes change *placement*, not *content*; every target independently converged on this (P4 backdrop+stamp, web deflayer+delta, wasm view bracket) |
| dirty tracking | **explicit signals owned by producers** — generation counters + a declared `animating` class + the pointer leg (§3: today's gate has THREE legs, and all three survive) | inference of "static" lost twice here (Fold-2 revert; scroll-as-blit over web); booleans cleared by consumers is where the six ad-hoc mechanisms diverged |
| compositing | **per-backend strategy** behind one contract | the browser compositor is delegated-to on the GPU (validated per-device, §5.4 — not assumed free); the P4 must stamp in place (a 1:1 full-screen copy is ~26ms, PSRAM-bandwidth-bound, MEASURED #58); the S3 full-repaints 320×240 and must pay ~nothing for this model (§5.1 shows the arithmetic) |
| widget tree | **none, ever** | the `ui_damage_model_v1` §0 review killed the perf case; LVGL left the draw path at 47→90fps and has no P4 port; half our surfaces are free-form cart output no tree can model |

## 2. The Surface object

The Surface is the model's vocabulary, not an object in code: §14's mechanisms
and the backends' per-buffer state follow the record below, and no tier holds
one (§16, 2026-10-27: nothing ever read a gen, so the kernel's table went).

    sid          # stable identity: the WM's key for the window
    domain       # "system" | "game"
    w, h         # CONTENT size — the surface's local coordinate space
    x, y, scale, z   # PLACEMENT — WM-owned; content code never reads or writes it
    content_gen  # stamped from ONE monotonic counter when content changes
    place_gen    # stamped from the same counter on move/resize/restack/show/hide
    animating    # this surface repaints without any bump while true (§3 class B)


**sid rules (the make-group lesson).** A sid is the WM's key for its window,
**never a content kind** — the `key == win.kind` comparison
silently never matched for the shared "make" group (window key `"make"`,
content kind `"picker"`), which disabled its drag content-freeze everywhere
(`wm_windowed.py`, the identity-resolution fix). sids are world-qualified: the
fullscreen Library layer and the windowed desk backdrop both carry the layer
id `"launcher"` today (`launcher_layer.py` vs `wm_windowed.py`) — one sid,
two contents across a mode switch is exactly the aliasing §3 forbids.

**Gen minting (no per-object counters, ever).** Both gens are stamped from
**one monotonic counter** — the `atlas_gen` pattern (from the since-deleted `web_view.py`:
increments, never restarts), which §2's L3 cites as prior art and which this
rule generalizes; one counter per console, whichever WM is up. Rationale: surfaces are destroyed wholesale in the real code
(`on_relayout` does `_wins.clear()`; console mode drops every window's surface while the windows wait parked)
while per-client caches (`SurfaceDelta._last`) persist per connection. A
per-object counter restarting at 0 can collide with a client's stored gen and
alias into a wrong `{"same":1}` — the browser would replay a **dead window's**
content. A monotonic mint makes recreation safe for free: a reborn surface
carries a fresh, higher gen, so every consumer sees it as changed. Comparisons
are always `!=`, never `>`.

### The laws

- **L1 — content/placement separation.** A move or restack touches
  `place_gen` only. **Resize is the stated exception:** it reflows content
  (`_resize_window` rebuilds the buffer and layout context), so resize =
  `place_gen` + a WM-sanctioned `content_gen` bump — the one place the WM
  writes a content gen, and it is doing so as the owner of the reflow.
- **L2 — dirty is explicit, in three producer classes (§3).** Only producers
  signal change: gen bumps, the declared `animating` class, and the pointer
  leg. Inferring "static" from draw streams is FORBIDDEN (§8: Fold-2, web
  scroll-as-blit). A draw-stream comparison may ASSERT, never license: the
  shift frame's record audit (§14.7) is a test's net, not the frame's rule.
- **L3 — gens come from one monotonic mint** (§2 above),
  compared `!=` per consumer against its own last-seen. Never a boolean a
  consumer clears: N consumers (the kernel's compositors, the L8 harness) must
  not coordinate. Prior art: `atlas_gen`, `ws._cover_gen`, `sheet.gen`.
- **L4 — surfaces record and draw in LOCAL space.** The WM owns the transform
  to the root canvas / the wire (#175's `view` bracket, generalized). Content
  code positioned in desktop coordinates is a bug. The wire-compat
  consequence of this law is owned honestly in §6 (it is a protocol break,
  versioned — not silently compatible).
- **L5 — compositing strategy is backend-owned.** The shared layer decides
  *whether* a surface changed; the backend decides *how* the glass catches up.
- **L6 — the degenerate tier pays ~nothing, and here is the arithmetic.** On
  the S3 the **existing** `ws.mark_dirty()` calls stay as they are (§3), and the
  frame gate reads the kernel's own epoch once a frame (§15's leg): one C
  call per frame, ≈ single-digit µs, and no new per-draw work.
- **L7 — no retained widget tree, no per-widget damage.** Litigated; §8.
- **L8 — staleness AND silent disablement must both be testable.** Two
  directions, per tier:
  - *Correctness (hash ⇒ gen):* content changed without a bump is a loud
    failure. Host: pixel-hash per surface, **harness mode only, excluded from
    default CI** (the golden suites are already fragile — #166; ESTIMATED
    ~1.5-3ms/frame). Recording tiers (web/wasm) have **no pixels**
    (`ViewCanvas` has no `buf`; layers are `RECORD_ONLY`): the assertion is
    over the **command stream** — "surface cmds changed ⇒ `content_gen`
    moved" — run in the web test suites. Residual the stream-hash cannot
    see: replay-state leaks in the page (the `dfl` save/restore class),
    covered by the page-side replayer tests.
  - *Perf (the silent-disable direction):* on a placement-only gesture frame
    the harness asserts **zero content gens moved and zero surface streams
    shipped**; every backend exposes ship/skip counters via the existing
    `ws.perf.note_cost` convention. This is the direction the recurring real
    defects lived in — the 72ms bar-strip rebuild that "produced no signal"
    (ui_damage §2.1) and the make-group freeze that never engaged — and a
    hash assertion cannot catch either.
- **L9 — cart output is opaque.** A game surface's content is free-form; the
  shell never parses or diffs it. A running cart's surface is content-dirty
  **on frames it renders** — under the tick model (#217) logic ticks at the
  cart's rate while render runs on a divisor of it, and the gen moves only
  with renders, or web clients would re-ship at 60 while glass draws 30.
- **L10 — new backends implement §4; they do not add invalidation
  mechanisms.** This is the "we don't redesign this again" law.

## 3. The dirty protocol — three producer classes, all owned

**The #44 gate has three legs**, and the model absorbs all three —
`_needs_redraw` is `frame_state.dirty OR _animating(dt) OR ptr_state != _last_ptr`
(`console.py`) plus the kernel-frame epoch (§15) and the WM's owed-repaint
legs, and the windowed content-freeze (`_content_static`, `wm_paint.py`)
re-derives the three conditions per window. A model
that absorbed only the dirty leg would freeze live wallpapers, the music
playhead, OTA progress, and every paint stroke — the review's top finding.

**Class A — explicit gen bumps.** The signal rides the **existing**
`ws.mark_dirty()` calls, *observed, not rewritten*: an un-attributed dirty
is a **global** change — the whole frame repaints — safe, never wrong, merely
unprofitable. Per-surface attribution is **opt-in
per site**, added only where audited, so shared `*_layer.py` code stays
S3-safe. Attribution is never mechanical: there were about 135 raw
dirty-marking sites across 31 files on 2026-10-07, several firing from
async contexts (wifi scan, bluetooth, OTA `download_step`) where "the active
surface" would mis-attribute. An un-audited site stays a global epoch and is
correct.

**Class B — declared animating surfaces.** Sources that repaint although
nothing marks dirty, today enumerated by the `_animating` predicate and
excluded **by name** in `_content_static`: the live wallpaper, the music
preview's playhead, the bluetooth panel's async scan/pair states, the update
screen's progress, splash/confetti/toast/egg overlays, and the running cart.
An animating surface needs no bumps and is never skipped; the by-name lists
are the declaration (no Surface object holds a flag, §16). A verbs page
moving on its own -- a fling's coast, a glide to a step's target -- declares
itself through the engine (`moy_ui_api_moving`, `ws.ui_moving` for the gate).
The live wallpaper declares itself only while no gesture is live: under a
drag or fling of the home's cards, a window's drag, move or resize, a
window's content scrolled or flung, or a coasting page, it holds its frame
(`Wallpaper.held`) and is a still picture to every cache, the desk's drag
cache included; a desk that renders live because it moves takes no
snapshot of itself (`wm._capture_backdrop`), which its next frame would
render over (owner, 2026-11-18).

**Class C — pointer-armed mutators (the pre-#44 debt).** Paint strokes, map
pans, block drags and kinetic scrolls mutate content **without marking
dirty** — they predate the gate and rely on the pointer-state leg arming the
repaint (`_content_static`'s own docstring). **The pointer leg survives the
consolidation**: any frame with a pointer DOWN or CLICK (this frame or last)
renders live, exactly as shipped. Migrating these handlers to Class A bumps
is a stated obligation with a bounded audit, verified by L8 — and until a
handler is migrated, the DOWN-guard caps the model's win on gesture frames
(owned honestly in §5.4's predictions). The moving cursor itself is
position-only and inert to content (audited 2026-07-27 in the code) — it is
a tiny surface whose motion is pure `place_gen`, i.e. this model's cheapest
advertisement.

| owner | signal |
|---|---|
| running game (Player) | Class B while running; gen moves on frames it renders (L9) |
| app windows (Editor tabs, Settings, Desk-Lab apps) | Class A via the existing `mark_dirty()` calls (global epoch until attributed); Class C during gestures |
| self-animating panels (music preview, bluetooth, OTA, live wallpaper, overlays) | Class B declaration |
| wallpaper (static: a cart with no `_update`) | nothing — idles free *by construction* |
| bar | Class A: the clock's minute, where the glass shows one (`shows_clock`; its strip draws the clock's cell alone), status change, lent-zone redraw request from the app |
| desk icon column | Class A on selection/label change (own surface — not the wallpaper's, §11) |
| window chrome | its own WM-owned chrome band per window (§5 preamble), bumped by the WM on focus/title change |

The #44 frame gate survives as the aggregate: "any Class A/B/C signal since
this backend's last **presented buffer**" — see §4 for why "last frame" is
not enough on multi-buffer hardware.

## 4. The compositor contract

```python
def composite(surfaces):
    """surfaces: z-ordered. The backend compares each surface's gens against
    its own last-seen state and brings glass/wire to agreement. Strategy is
    the backend's (L5)."""

def end_frame():
    """The frame-tail hook. Runs AFTER every surface write; the one legal
    place for deferred/async work that must be the frame's LAST write."""
```

**Last-seen is per PHYSICAL BUFFER, N-deep.** A backend that presents from N
rotating buffers (host 1; P4 2-3, `RETAINED_FRAMES`-shaped) keeps last-seen
gens **per buffer**: a surface may only be skipped when no signal moved
within the last N *presented* frames — a gen that moved one frame ago still
owes a paint into the other buffer. This is the ping-pong-flicker rule the P4
learned on glass; the shipped streak counters (`_stamp_streak`,
`_chrome_streak`, `_chip_streak`, `_desk_streak`, `_bezel_paints` and their
sig twins) ARE hand-rolled per-buffer last-seens, and §7 retires them by name.
A **game** drawing straight into those buffers (the 320×240 boards) is not asked
to know this: the compositor keeps its last picture under its next frame, and
puts what the shell draws over it on a copy (`native/moy_glass/moy_present.h`,
THE RUN'S GROUND). The shell's own frames there are per buffer, as above.
`end_frame()` exists because the P4's deferred stamp has a hard
ordering constraint (an async copy must be the frame's LAST write, with dst
cache-writeback before submit — #58): that rule needs a verb to hang on, or
the contract cannot express the shipped fast path.

| backend | content changed | placement changed | nothing changed (N-deep) |
|---|---|---|---|
| S3 / T-Deck | full repaint under the #44 gate (today's `FullscreenStackWM.draw_stack`) | n/a (fullscreen stack) | skip frame |
| P4 | in-place repaint of that surface (today's `WindowedWM.draw_stack` full/partial) | backdrop dirty-union restore + retained-content stamp — **today's drag path, renamed** | skip |
| host sim | re-run the surface's immediate draw into its buffer; blit by z | blit by z | skip |
| web page | re-ship that surface's stream; page replays into **that surface's canvas** | ship placement metadata; page moves the canvas — zero replay | ship `{"same":1}` / nothing; page doesn't touch it |

The "content changed → re-run the immediate draw" cells are the
**skip-draw generalization**: a backend may skip *calling* a gen-clean,
non-animating, pointer-quiet surface's draw entirely — the shipped
`_content_static` freeze promoted from one special case to the contract
(**§14.1** is that slice as built, and what its code cites).
It inherits Class C's caps until the producer audit lands (§3).

## 5. Backend annexes (normative)

**Window chrome, everywhere:** chrome (title strip, border, shadow, grip) is
a **WM-owned chrome band per window** with its own gen — NOT part of the
content surface. The shadow draws *outside* `content_rect` (so
chrome-in-surface would break §2's bounds), a focus flip recolors chrome on
two windows (chrome-in-surface would re-ship two full contents per click on
the web), and the resize rubber-band outline is compositor-drawn. Surfaces
remain opaque rects; chrome bands may exceed them.

### 5.1 S3 / T-Deck — fullscreen tier

`FullscreenStackWM` only. Surfaces degenerate to: one app surface + bar + the
game composite (`composite_game`/`viewport`). Strategy: memoized stack (#66)
+ full repaint under the gate. **No Python Surface object exists here**: the
rows are the kernel's (§15), producer signals ride the unmodified dirty flag
writes folded once per painted frame, and L6 shows the ≤single-digit-µs
arithmetic. Hardware constraints bounding any future change: the banded
flush fed from core 0 (`native/moy_flush/moy_flush.h`); the SD/display shared
SPI host on the T-Deck; the I2C poller (#69). This annex exists mostly to
say: **do nothing here.** The per-frame executed path gains the kernel's
epoch read (L6) and nothing else, and the gate for this tier is each S3's
on-glass suite and the perf roster within noise, not file bytes — the frozen
*source* of shared files may still drift textually (comments, unrelated
edits). This contract is the presentation's, not the shell's pixels: the
shell's own draws on this tier change when a restyle changes them, once and
named, gated by the suite, the roster and `tools/p4_bench.py --board tdeck
--repaint` within its thresholds (amended 2026-10-11 for theming's phase 2b,
which moved the T-Deck editors' frozen dark literals onto the theme's tokens;
`docs/history/theming_2026-09.md` §9).

**A compiled cart's frame reaches the flush from the cart's own memory and
adds nothing to the contract.** The game composite on a banded board is a
data path, not a dirty signal: a running cart is still content-dirty on the
frames it draws (L9), and the composite at the game→system boundary hands the
flush the cart's frame to fold (`native/moy_flush/moy_fold.h`) where it would
have handed it the game canvas to snapshot — the #190 fold, fed from a second
source. Nothing decides what changed. An overlay above disarms the fold as it
does over any game canvas; a painter that draws on the game canvas over the
frame has the frame written there first; and the two opaque rects the shell
draws over every play frame, the FPS chip and the perf HUD line, are DECLARED
by the painter that draws them (`patch_cart_frame`) — a producer's statement,
never inferred from the draw stream (L2, §8).

### 5.2 P4 — windowed on-glass

`WindowedWM`. Surfaces: wallpaper/desk, each `_Win` + its chrome band, bar,
overlays, the game viewport; the cursor is the compositor's plane (§14.1). Strategy: **in-place stamps, never full
recomposite** — a 1024×600 1:1 copy is ~26ms PSRAM-bandwidth-bound (MEASURED
#58), which is why this backend's placement-dirty handler is the shipped drag
machinery: `_BackdropLayer` retained cache, dirty-union restore
(`blit_strip_rect`), body-subtract, and the deferred stamp expressed
through §4's `end_frame()`. Its last-seen state is per-buffer N-deep (§4) —
the streak/sig fields are absorbed and deleted (§7). **Buffer ownership:**
`moy_alloc` has no `free()`, and resize/relayout rebuild window
buffers today — Surface buffers are minted with an owner, reused per slot,
never evict-and-reallocate. A change to this backend's mechanisms is gated
on "drag fps not regressed" on the #156 on-glass suite, **naming the
make-group window's drag explicitly** (the last silent-disable bug lived
exactly there).
Games: fullscreen in console mode; windowed via the PPA upscale composite
(PPA is upscale-only — §8).

**A rotated P4 desk (the Guition 10.1″'s landscape one, 2026-09-08) adds nothing to the contract
and one verb to the backend.** Its paint target is ONE persistent landscape
buffer, presented by rotating it onto portrait scan buffers, so the
placement-changed cell above is *the same* backdrop restore followed by a
rect rotate instead of a full one — provided the compositor knows the rect.
`WindowedWM._hand_damage` hands it the gesture union and the extents of the
windows it rendered live (`note_damage` on the root canvas, absent on every
other backend), the same set the union restore already trusts; the
fullscreen home's shelf drag hands its band the same way
(`hand_content_damage`), and the bar says when it painted new pixels into
one of the compositor's strips (`strip_moved`), so a still bar is not
rotated; a frame nobody describes is a full rotate. This is not a second
invalidation mechanism: no new dirty state, no new producer class — the
backdrop layer, the window loop, the shelf and the bar say what they
painted, once, on the frame they painted it. `end_frame()`'s ordering rule holds there too: the quiet game frame's
rotate is queued at flush and fenced at the next present, before the cart's
tick can write the canvas it was copied from.

**A compiled cart's direct-colour frame adds nothing here either**
(`device/p4_canvas.py`'s `present_frame`): the composite at the game
boundary -- console mode's and the player window's -- hands the PPA the
cart's frame, or the DMA snapshot of it, where it would have handed it the
game canvas, and the opaque rects the shell draws over it are declared as in
§5.1. Nothing decides what changed.

### 5.3 Host sim — reference implementation

pygame; buffers are cheap, so this backend implements the contract in its
plainest form and serves as the test bed: golden pixel-parity across a
change to the model **including windowed-size goldens** (the 320×240 goldens
structurally cannot catch windowed-tier staleness — ui_damage §0.2.4), and
both L8 directions live here (pixel-hash harness mode; the
placement-only-frame zero-ship assertion).

### 5.4 Web — one page protocol, three transports

*(**RETIRED — see §13.** All three transports named below are gone: the device
webserver's frame push and the host web console died in the 2026-08 streaming
sunset (moycore plan §3.2), and the wasm runner stopped serving a command
stream at stage 4 when it started rasterizing. The page protocol, the
per-surface streams, the delta and the keyframe verb went with them. Text below
kept as written, because the reasoning it records — especially the GC cliff
measurement — outlived the transport.)*

The device webserver (`moy_webserver.py`, WS push), the host web console
(the deleted `web_console` tool), and the wasm runner (`firmware/web_runner/`,
worker-owned VM per #176) serve the same page protocol (the page generator that
used to live beside `web_view` + `page_tail.js`).

- **Content** = the surface's command stream, recorded in local space (L4),
  shipped when its gen moves. Deflayer (#54/#43) is the content half for
  window surfaces: ship-once, referenced after (its cart-level uses are NOT
  absorbed — §7). `SurfaceDelta`'s deep byte-compare is **kept as the
  shipping safety net** until the L8 stream assertion has caught at least one
  real bug in CI, then demoted; the gen-compare's win is ESTIMATED, not
  "free" — only the deep `==` is removed, `_slice_surfaces` and the gen
  plumbing remain (netting per the perf review F10).
- **Placement** = metadata per surface entry (§6), applied as a canvas
  position/transform. The page gives each surface **its own canvas**;
  compositing is **delegated to the browser compositor** — not assumed free.
  ESTIMATED page memory: ~5.4MB per full-screen surface (idx array +
  ImageData + canvas backing at 1024×600), ~15-25MB for a populated desk +
  a GPU texture upload per changed-surface `putImageData`; fine on desktop,
  **validated on one phone-class device as part of the Phase B gate** (the
  page explicitly engineers for iPhone-class clients). Banked win the flat
  page cannot have: the changed-surface blit shrinks ~8× (today every frame
  replays the cache into one buffer and blits all 614K pixels; per-surface,
  a play frame touches only the 76.8K-pixel game canvas).
- **PREDICTED, with gates (the review's F1):** a *window-move* drag ships
  N×(30-60)B of stubs + placement per frame and replays nothing. NOTE the
  only measured wasm drag is **25.8ms record-only for a content scroll**
  (`RecordingLayer.RECORD_ONLY`) — a different frame class that placement
  metadata cannot help *by design* (its content gen legitimately moves every
  frame; its lever is §4's skip-draw for the *other* surfaces + Class C
  migration). Phase B therefore **measures the wasm window-move baseline
  first**; the 60fps gate is falsified if that baseline is already
  worker-bound. The page-side win ceiling without skip-draw is the ~2ms
  replay+blit half (the worker split already absorbed the ~7ms console half).
- **GC: the recorded contradiction, RESOLVED (Phase B gate 0, 2026-07-30).**
  `web_boot.py` justified the delta by "less garbage → fewer threshold-driven
  sweeps"; #176 said the sweep is **heap-size-bound**, "reducing per-frame
  allocation is not a lever." Measurement found both half-right, at different
  scales: the port hardcodes `gc_alloc_threshold` to **16KB**
  (`ports/webassembly/main.c`), so any frame allocating past it schedules a
  **full mark+sweep at the next JS→Python boundary**, whose cost scales with
  the LIVE SET — ~2ms on the handheld tier (#176's number), **~67ms on the
  desktop tier** (bigger live set: backdrop caches, cover runs). Under-16KB
  frames skip it entirely — the whole 0.2ms-vs-70ms idle/drag cliff.
  Allocation is a lever only ACROSS the 16KB cliff, not gradually — which is
  exactly what §4 skip-draw provides (a drag frame ships only the moving
  window). Shipped policy: `web_boot` raises the threshold to megabytes, the
  worker lands collects on idle (3 quiet frames, none while a stream plays),
  and through sustained activity the threshold's own collect bounds the heap
  (`worker.js`, IDLE_QUIET_FRAMES). Measured on the wasm desktop: window drag 70.15 → **0.54ms/frame**
  (p95 0.63, no collects in 120 drag frames); content drag 137 → 8ms mean.
- **Drop-recovery (the review's A7/F2):** the push transports drop frames by
  design (bandwidth cap on device; the page keeps only the newest frame on
  the wasm). Once unchanged surfaces stop being re-recorded, a change that
  rode a dropped push has no stream anywhere to ship late. The transport
  therefore gets a **keyframe-production verb** — force-record all surfaces
  for one frame — generalizing the shipped `WsClientState` first-frame
  keyframe latch; invoked on connect, reconnect, and detected drop.
- **Device webserver (rewritten for the tier it actually ships on):** the
  device transport runs on the **fullscreen** tier — no windows, so the
  placement lever does not exist there. Its win is the delta's recorded
  case — a live wallpaper or running cart over a static grid+bar — plus the
  bar stub; PREDICTED drag saving ≤10% of frame bytes (the app surface
  re-ships in full during a scroll). The device-side CPU of
  `begin_surface` marks + `_slice_surfaces` + per-surface compare is
  **UNMEASURED** (the code's "negligible on-device" is asserted, and the
  deep-== is most expensive on exactly the unchanged surfaces it elides).
  Gate before flipping `surfaces_on` on device: an S3 on-glass A/B measuring
  **bytes/frame AND ms/frame**, on the live-wallpaper launcher and on a
  scroll drag.
- Root `RETAINED_FRAMES` stays **0** on web transports (§8). Per-surface
  scroll retention is Phase D, under §6's two `scr` invariants.
- The wasm runner keeps `RECORD_ONLY` (orthogonal: raster-half elision) and
  the worker split (#176). The `view` bracket (#175) remains the wire
  encoding for a cart span inside a window until placement metadata carries
  it (it is L4 for the game surface, invented first).

## 6. Wire protocol delta (web)

*(**RETIRED — see §13.** There is no wire protocol: the wasm head blits a
framebuffer. The `scr` invariants below were the sharpest thinking in this
section and are preserved as reasoning about retained surfaces generally, not
as a shipped wire.)*

**Current shape (corrected):** `frame_payload.surfaces` entries are dicts —
`{"id", "domain", "cmds"}` or `{"id", "domain", "same": 1}` (the deleted `web_view.py`
serve path; the `[sid, domain, cmds]` triple is the recorder-internal
`frame_surfaces()` shape only).

**Added at Phase B:** per entry `place: [x, y, scale, z]`, `gen`, `pgen`; and
a top-level protocol **version field**. **This is a versioned break, not a
silent extension** (the review's A4): L4 makes streams position-free, so a
page that ignored `place` would stack every window at the origin — the old
"ignore-and-it-works" claim is retracted. The real compat mechanism is that
page and server ship from the same build on every transport and the page is
served per-GET (never long-cached); the version field exists so a stale page
fails loudly instead of rendering garbage. ESTIMATED wire cost of the new
fields: N×~30-60B/frame ≈ 2-5% of the device's ~72KB/s budget at 30fps × 5
surfaces — accounted against §5.4's device arithmetic.

**`scr` invariants:** the root-level `scr` op remains forbidden
(RETAINED_FRAMES=0). Inside a Phase D retained surface it is allowed only
under BOTH: (a) a `scr`-carrying surface entry is **never** collapsed to
`{"same":1}` (already true in code — promoted to spec), and (b) a frame
carrying `scr` for a retained surface is **undroppable, or a detected drop
forces that surface's next ship to be a §5.4 keyframe** — without (b), frame
drops reproduce the marching-into-black failure §8 buries, through a
different hole than the quiet-gate one.

**Delivery is NOT guaranteed — the client must detect drops and ask
(normative, added 2026-07-31 from a shipped defect).** The clause above scoped
drop-handling to `scr` under Phase D. That was too narrow: `{"same":1}` means
"replay the stream I sent you earlier", so **every** delta-encoded frame is
already undroppable, and one lost frame strands every surface it carried in
full — permanently, because the server keeps saying "same" and the client keeps
replaying stale pixels. A transport that drops frames is legitimate (the web
runner's rAF loop deliberately keeps only the newest frame so a slow main
thread never queues up); what is NOT legitimate is dropping one silently. So:

- a client that discards a frame it did not replay MUST report it, and
- the server MUST answer with a §5.4 keyframe: forget the per-client cache
  (`SurfaceDelta.reset`), re-arm the WM's full draw, and re-open the redraw
  gate so the frame is actually produced.

Recovery is exactly one full frame; delta encoding resumes immediately after.
**How this presented** (owner, 2026-07-31): on a *tablet* — never the desktop —
tapping PLAY appeared to do nothing, and a later drag brought the Library up
with the desktop still visible around it. The desktop was masking it by
accident: a moving mouse dirties the console constantly, so a stranded surface
gets re-shipped within a few frames. A touch device has no hover, so nothing
repairs it. **The lesson is a general one for this spec: any invariant that
depends on the client's cache matching the server's belief needs a repair
path, not just a correct steady state.**

## 7. The consolidation ledger

The mechanisms the model found, and where each stands. No row waits on a
deletion: web compositing retired with the web annex (§13), the P4
consolidation is cancelled (§9), and the surface table the rows would have
folded into is gone (§16).

| mechanism | where it stands |
|---|---|
| #44 `frame_state.dirty` frame gate (three legs: dirty / `_animating` / pointer) | §3's three producer classes: the `mark_dirty()` calls are the Class A epoch signal; the predicate is Python (`runtime/shell/console.py`), with the kernel epoch as one more leg (§15) |
| the bar strip cache keyed on canvas identity (ui_damage §2.1's flagship bug) | the identity key behind the silent rebuild is gone; `tests/test_top_bar.py` pins the strip's rebuild budget |
| `_content_static` by-name freeze + its exclusion lists | the windowed WM's own, under §14.1's focused-window content freeze |
| streak/sig family (`_win_sig`/`_stamp_streak`, `_chrome_sig/_streak`, `_chip_sig/_streak`, `_desk_sig/_streak`, `_bezel_key/_paints`) | the windowed WM's per-buffer state, beside §14.3's shown ring |
| `FullscreenStackWM.draw_stack` memoized stack (#66) | unchanged — it IS the S3 compositor |
| P4 `_BackdropLayer` + dirty-union + stamp-defer (#58) | the windowed WM's, in Python; §14.4 holds the desk home's backdrop |
| deflayer ship-once + `blit_layer_*` (#54/#43) | cart-level layers (scroll layers, terrain, bar strip) kept as-is; the window path's shipping retired with the web transport (§13) |
| `SurfaceDelta`, `WsClientState`, `RecordingLayer.RECORD_ONLY`, `ViewCanvas` (#76, #175) | deleted with the web transport (§13) |
| scroll-as-blit `RETAINED_FRAMES` (#113) | **per-backend**, and its ring is one body (§14.7): a content's frames are vouched for by ONE ring per region -- a window's by the windowed WM's shown ring (`_shown`, §14.3), a full-screen content's by its own `PaintRing` (`ui_draw`) -- never both |
| `atlas_gen`, `sheet.gen` | unchanged — the L3 prior art |
| `assets_json` memo key (wasm) | unchanged — serialization concern |

## 8. The graveyard — do not re-try without new evidence

- **LVGL / any third-party retained UI.** We shipped it and we left it, and
  the numbers are here so this is not re-litigated. On the T-Deck LVGL only
  ever brought up the panel and the SPI bus — nothing drew the UI with it —
  and replacing the drawing path with our own native blitter measured
  **47 → 90 FPS**, its CPU-bound rotation being the wall. The fork went with
  it on **2026-08-17**: the T-Deck ships mainline + `native/moy_lcd` and no
  LVGL exists anywhere in the tree. The P4 never had any, and no DSI port
  exists — so on the one board where these costs hurt, "just use the library"
  is first a port of LVGL. It also reaches only the device targets of the
  set we render the same pixels on: it is C with bindings and cannot run the
  host sim, so adopting it forks the shell into two UI implementations. What we took is the
  ALGORITHM — an invalid-area list, a merge, a clip discipline — not the
  dependency. This flips only if the P4 becomes the only target, with no host
  simulator; full analysis in `docs/history/ui_damage_model_v1.md` §4.
- **Per-widget / fine-grained damage.** The `ui_damage_model_v1` §0 review
  killed the perf case; the maintainability case is served at surface
  granularity by this spec. What a kept canvas draws of its own page (§14.7:
  the pressed stops, the cells whose state moved) is no exception to it: one
  box a frame, worked out from the frame before at that frame's begin, no
  record a widget and nothing the compositor is told, and any doubt draws the
  page whole.
- **Inferred static-content caching.** Fold-2 auto map cache: built, measured,
  reverted (`perf_native_gap_v1.md`) — inferring "static" under a free-form
  draw API cost more than it saved.
- **A retained ROOT framebuffer across web frames.** The #44 gate ships
  nothing on quiet frames while the frame counter advances — and frame DROPS
  (designed into both push transports) lose shifts the same way — so a shift
  can target a buffer that never received the paint it is relative to.
  Root `RETAINED_FRAMES=0` is the law; retention is per-surface (Phase D,
  §6's two invariants) or nothing.
- **Pure-Python cart rasterization in wasm.** ~85ms/f + ~102KB/f for one
  320×240 frame (#175). Commands ship; the page draws.
- **Tee-rasterizing for pixel-less consumers.** 246.7ms → 25.8ms on a windowed
  picker drag frame when the raster half was skipped (`RECORD_ONLY`).
- **PPA for 1:1 copies; PPA sprite batching.** Upscale-only wins; a 1:1
  full-screen copy is CPU≈PPA (~26ms, bandwidth-bound); 64×16×16 queued =
  4.57ms vs 0.70ms CPU (#58). Constrains every P4 compositing strategy.
- **The frame-level damage architecture (`ui_damage_model_v1` §5 phases 1–3).**
  Reviewed and downgraded in that doc itself; the P4's real costs were
  dispatch + overdraw → kernels (#163).
- **Per-object generation counters on destructible surfaces.** Never shipped
  — designed out at review (§2): recreation aliases against persistent
  client caches into wrong `{"same":1}` replays.

## 9. How the phases ended

The surface table was built (`runtime/surface.py`, then the kernel's SURF
table, §15) and deleted when nothing had read a gen (§16, 2026-10-27); the
producer classes and the kernel epoch are what stays. Web compositing and
per-surface scroll retention on web retired with the web annex (§13,
2026-08-12). The P4 consolidation would have been the kernel's sprint 7, which
is cancelled (owner, 2026-11-01, #246): the windowed WM's per-buffer state is
Python, and §14's mechanisms are the desk's.

## 10. Non-goals

The cart-facing API (SPEC.md's verb table) — untouched, forever the spec's
domain. A retained widget tree (L7). S3 presentation changes (L6). Editor tab
*content* draw cost — that is #163's kernel; the two compose. Audio, input,
transport liveness — other specs.

## 11. Open questions (bounded)

Resolved at review: chrome is a WM-owned band, not content (§5 preamble,
was Q3); gen lifetime is the monotonic mint (§2, was Q4).

1. Bar granularity (one surface or zones) and 2. the desk icon column's
   surface closed with the registry (§16): there is no surface to split.
3. The Phase B GC A/B's outcome — RESOLVED in §5.4: both rationales were
   half-right (the 16KB trigger cliff vs the live-set-bound collect cost);
   neither is buried, the synthesis is the shipped policy.
4. Phone-class N-canvas compositing — RESOLVED: skip-draw and the GC policy
   met the wasm drag gate with the flat-buffer page, so per-surface canvases
   are not a wasm-tier lever, and the device transport they were left for
   retired with §13.

## 12. Review ledger (traceability)

Moved to `docs/history/surface_model_v1_review_ledger.md`: the two reviews of the draft (architecture: LOCK AFTER FIXES, performance: STANDS WITH FIXES) and where each finding was folded in.

## 13. Amendment: the web annex retires (2026-08-12, moycore stage 4)

This doc is LOCKED, so its web half is retired by an explicit versioned
amendment rather than by editing §5.4 and §6 into a shape the code never had.
The tracker is #192; the reasoning is `docs/history/moycore_plan_2026-08.md` §3.2/§6.

**What changed underneath.** §5.4 opened "the device webserver, the host web
console, and the wasm runner serve the same page protocol". The first two were
deleted in the 2026-08 streaming sunset. The third stopped needing a protocol
at all: the wasm head now compiles the same `moy_gfx` + libmoy kernel the
boards run, draws into its own RGB565 framebuffer, and hands the finished bytes
to the page. The page expands 565 to RGBA through a lookup table and calls
`putImageData`. There is no command stream, no replayer, no atlas, no
per-surface slicing, no `{"same":1}` stub, no keyframe verb, no `/assets` pixel
payload.

**Therefore, retired:** §5.4 in full; §6 in full (protocol version, `place`/
`gen`/`pgen` entries, the `scr` invariants as a *wire* rule); Phase B and
Phase D of §9; and the delete-phases in §7 that named `SurfaceDelta`'s
deep-compare and `WsClientState`'s latch as things to demote later — they are
deleted, not demoted. `RETAINED_FRAMES = 0` as a web-tier rule retires with
them: the runner's canvas holds one persistent buffer and declares 1, like any
other raster surface.

**Unchanged and still binding:** §1–§4 (the model, the laws, the compositor
contract), §5.1–§5.3 (S3, P4, host), §8 (the graveyard), and the §2/L6 leaf
discipline. A backend still implements §4 and invents no new invalidation
mechanism; the wasm head complies as an ordinary raster tier, which is the
point — it stopped being a special case.

**This amendment kept `runtime/surface.py` (2026-08-12)** as Phase A/C
groundwork for the raster tiers. It was reached only through `wm_windowed`'s
`if not self._recording: return` guards, and nothing set `_recording` any more,
so the registry was inert on every shipping tier; §15 moved it into the kernel
and §16 deleted it.

**What replaced the L8 stream-hash gate.** §5.4's accounting proved "every
surface stream that changed was covered by a moved gen" — a pixel-less
substitute for L8 that only the recording tier could run. The wasm head has
pixels now, so it takes the same gate every other raster tier takes, and its
screenshots are directly comparable to the host's (`pageshot.mjs`, which no
longer reconstructs a replayer to produce them).

## 14. Amendment: the predecessor folds in (2026-08-27)

`docs/history/ui_damage_model_v1.md` — the doc this one succeeds — is archived,
and three things in it were still load-bearing. The why-not-LVGL numbers are
inlined in §8. The other two are here: the design source the shipped content
freeze cites by section, and the evidence for having exactly one mechanism.
**Nothing in the model changes** — §14.1 is §4's skip-draw cell as BUILT, and
§14.2 is why §7 exists. What that doc's own §0 review walked or killed (the
frame-level damage architecture, its §5 phases 1–3, the retained-mode
primitives) stays there and is not carried forward; §8 keeps the verdicts.

### 14.1 The shipped first slice: the focused-window content freeze

`wm_paint.WindowPaint._content_static` is §4's skip-draw generalization as built: on a
PAINTED frame that provably did not change the focused window's content, the
content draw is skipped and the retained `win.buf` stamp presents it instead.
"Provably" is five checkable facts, all of them required.

- **`ws.frame_state.dirty` is false, or the WM's own mode-switch mark.** It is still
  readable during the draw — `frame()` clears it after — so false means no
  input or state handler reported a visible change this frame. The home's X
  bringing the desk back marks `MODE_MARK`, which no window's content moved
  with; any handler's mark after it is `True`.
- **The buffer holds the focus mark this frame draws** (`win._marked`, set
  where the buffer is drawn, against `_marks_for`): one a screen, so a
  window under a menu that holds the keys draws without it.
- **No pointer DOWN or CLICK, this frame or last — unless the press is the
  WM's.** Class C (§3) mutates content without marking dirty, so any button
  activity renders live. The check reads BOTH frames because handlers consume
  `p.click` in place — a tap that opens a prompt zeroes it before the draw sees
  it, and the previous frame's edge is still in `ws.last_ptr`. A press that
  lands on chrome — a strip, its buttons, a resize zone, a full-screen
  window's row head — is the WM's (`_grab`): no content is handed it, its
  drag or its release, so it waives the check. A position/visibility-only change is inert:
  no content surface draws hover feedback (audited 2026-07-27), and anything
  that appears without input is a Class B source or it could never paint under
  the #44 gate at all.
- **The content is not a Class B animating surface.** The `_animating` sources
  that draw INSIDE an app window — the music preview's playhead, the bluetooth
  panel's async scan/pair, the update screen's progress — are excluded by name
  until §3's registration replaces the list. Sources outside app windows draw
  on other layers and need no exclusion.
- **`win.buf` is not stale.** A rebuilt buffer, or `_direct_render` painting
  past the buffer straight into the framebuffer, leaves it behind the truth.
  Where the shown ring (§14.3) says the last frame's buffer held the window's
  page where it lies now, it is refilled from that buffer
  (`copy_last_into`, §14.7: `WindowedWM._refill`), on a frame with nothing
  to paint and before any other reader stamps it (a focus loss, a move, a
  resize, this freeze); else the next paint renders live to refill it (only
  its lag, where the content speaks §14.3's protocol). An app on the verbs
  renders that paint straight into the glass on a quiet frame (a moving
  cursor's included), and its buffer waits for the next refill; a page
  nothing changed whose buffer holds it is never rendered there: the stamp
  presents it.

Pinned by `tests/test_wm_content_freeze.py` — a frozen-vs-live pixel-equality
check plus a case per leg of the gate.

**The caret invariant this gate is designed around.** The one way a
surface-granularity freeze breaks is a surface that animates without
signalling: it silently stops moving. The 2026-07-27 audit found the feared
case does not exist here — **both carets, the code editor's and the editor
handle's, are deliberately SOLID** (both are `ui.text_view`'s `caret`, drawn
unconditionally). A blinking caret added later without a Class B declaration is
exactly how this freeze breaks.

**MEASURED on P4 glass, 2026-07-27** (before the #159 L2-cache flag, which
moved every surface median; #58 carries the post-flag sweep):

| the focused editor window, per painted frame | cost |
|---|---|
| re-running the content draw (map tab) | 70.7ms |
| stamping the retained `win.buf` 1:1 | 13.7ms |
| stamping nothing, because nothing moved | ~0 |

**The on-glass verdict is humbler than that table, and it is the honest one.**
Most of the frame classes it promises were already covered on the P4: a game
beside a focused editor takes `draw_stack`'s quiet partial stack, which
bypasses every window draw (A/B: 32.2 vs 32.4ms — no change, correctly), and
an open Editor freezes a live wallpaper anyway. Where animation-armed full
paints DO happen — Settings over a live-wallpaper desk — the freeze measured
**123.1 → 109.2ms per frame**, with `tools/p4_clicks.py`'s transitions
unchanged within noise, all dirty-armed by design. The 70ms class is real on
tap-settle frames on the P4. **On the DSI compositors (the three P4s) the
cursor is the compositor's plane, not a surface** (`native/moy_glass/moy_cursor.h`):
the compositor stamps the kernel's pointer into the scan buffer it shows,
puts the stamp back where a buffer is claimed for the next frame, scrubs
it from every copy out of a shown buffer, and its follower stamps the
scanned buffer again when the pointer moved between shows: a task each
mouse's motion wakes (and the kernel's loop after each frame), under a lock
the shows, claims and copies hold, at the place the mice have moved the
pointer to since the frame last took them, so the pointer moves at the
mouse's rate however long a frame takes. It is an
overlay outside this model, not a seventh invalidation mechanism: nothing
the console paints ever holds it, so a hover's move is no change to any
surface, no frame and no damage, and a run in the kernel's front shows it
too. The touch pad's stick held on top of a game (`native/moy_glass/moy_ring.h`,
`runtime/shell/touch_pad.py`'s ON TOP) is stamped by the same rules, its two
outlines alone kept and put back; on a banded panel the game's fold draws it
into each band (`native/moy_flush/moy_fold.h`, THE STICK). A HELD pointer's move is still the pointer leg's (Class C above): a
touch contact sets no mouse button, so its place while held
(`Workstation.ptr_state`) is the only thing that asks for a window drag's
or a stroke's frame. The console only binds the plane and hands it the
shape (`_plane_frame`).
Where the console draws the cursor itself (the S3s, the host), a visible
cursor's move keeps the desk's quiet path: the cursor puts back what lay
under its own stamp in each retained buffer (`pointers.Under`), so the
desk restores nothing for it (2026-11-30), and a window's frame stays
quiet under it too (`_frame_is_quiet`), so a still window's buffer copies
nothing onto the glass. A hover owes a page a pass
only where what it marks moves (`moy_ui_api_hover_same`: the stop under it,
a list's row, a table's row or ground, a
greyed control's tooltip), asked by
`AppHost.point`, a run's `still` and the engine's settled rule alike
(2026-12-01). A cards table (the desk's column, a shelf, a carousel)
draws no card a hover is over, so a hover over it marks nothing, and the
cursor's shape there is answered from the cards as its pass laid them out
(`moy_ui_deck_t`): a mouse across the cards paints nothing (2026-12-02).

**The WM's press waives the DOWN-guard (2026-10-22).** It is the widening
this slice named: a press the WM captured — a drag or resize of any window, a
strip button, a full-screen row's head — reaches no content, so the focused
content stays frozen under it. A further widening goes one trigger source at
a time, behind the two gates this slice used — `tools/p4_clicks.py`
transitions must not regress, `tools/p4_surface_sweep.py` drag medians must
move.

### 14.2 Why one mechanism — the evidence, kept

§7's ledger says what becomes of the six hand-rolled invalidation mechanisms;
this is why there are six and why that is a defect rather than an aesthetic
complaint. Two of them produced the SAME bug and it cost a day to find
(2026-07-26):

- the **bar strip cache** keyed on canvas IDENTITY while the windowed WM
  alternates destinations for the same bar (root canvas through a viewport on a
  quiet frame, window buffer otherwise), so every switch read as a canvas swap
  and rebuilt: **72ms of an 86ms Settings frame, twice per gesture**;
- **`new_layer`'s pre-collect**, sized for a cart's ~384KB world, was charged
  to the bar's 36KB strip. A collect on the P4 desk is **55ms**, 113ms with the
  picker open (mark scales with the live set) — the sole source of GC pauses
  during a gesture.

**Neither produced any signal.** Nothing broke; two frames in thirty-one were
five times slower, which shows up only if you happen to measure the exact
frame, and four wrong models died before the real one (`tools/p4_alloc.py`'s
header). A cache whose key silently stops describing reality is the recurring
defect of this architecture, not an accident — which is why L3 forbids
consumer-cleared booleans, L8 demands the silent-disable direction be
testable, and §7 deletes each absorbed field with a grep-test instead of
leaving it beside the model as a seventh mechanism.

### 14.3 The shown ring: what each buffer holds of the focused window (2026-10-23)

§14.1 skips a window's content draw when nothing changed; it says nothing
about a content that changes a small part of itself every frame. Paint's
stroke is that content, and on a desk it paid twice: a held-key stroke
stamped the whole window buffer every frame, and a pointer stroke, which
direct render draws into the root, began and ended on whole frames — the
content's own record of its buffers saw a new canvas at the press, and the
window buffer it went back to at the release was the stroke's whole length
behind. #66 has the numbers.

**The WM keeps §4's per-buffer last-seen for the focused window's content
rect** (`WindowedWM._shown`, one entry a painted frame). An entry says the
frame left that buffer's content rect holding the window's page with
nothing over it — the window focused and on top, the chrome quiet, no
overlay, popover, scrim or cursor, no window under it drawing into it — and
the part of the page the frame changed: what the content says its draw
changed, nothing on a frozen frame, unknown otherwise. When the
RETAINED_FRAMES frames before this one all have entries, the buffer this
frame paints holds the page but for the changes of all but the oldest, and:

- **the stamp copies only those and this frame's**, nothing on a frame that
  changed nothing;
- **a direct render tells the content what lags** before it draws, and the
  content repaints that and its own change. A buffer the ring cannot vouch
  for is seeded by stamping the window buffer into it, when that buffer's
  own lag is known. A content that speaks the protocol renders straight
  into the root on every frame that changes its page (a key's, a press's,
  not only a gesture's) where the chrome is quiet, its window on top (a
  window docked in its slot, the desk Editor's playtest, counts as part of
  it: `WindowPaint._dock_host`) and the ring vouches for that buffer; a full-screen row over it is painted
  again only where the lag or the draw reached the row;
- **the window buffer direct render left behind keeps the content's
  changes as its lag**, which the first frame after the release repaints
  instead of the whole page;
- **a frame whose next buffer the ring cannot vouch for asks for it** while
  the board is idle, as Paint's own `settle` does for its canvas, so the
  next press finds every buffer known. A frame asked for that changed
  nothing known stops asking.

**The protocol is three names on the content's Layer**: `HELD = True`;
`retained(known, x0, y0, x1, y1)`, before each draw the WM makes of it in
its window — whether the target holds its page as of its last draw, and the
part that lags; `changed()`, after it — the part of the page the draw
changed, or None. Two more are optional: `vouched(v)`, before the draw, the
WM's word for the buffer `shift_last` reads (2: it holds the page as the
last draw left it; 3: and the ring vouches for the buffer this frame
paints, so a text view moves out of the last buffer only the bands its rows
frames since drew); and `takes_lag(lag)`, whether this frame's draw
repaints `lag`, what a direct render's target lags -- where it answers
False the frame is not rendered straight into the root (the desk Editor's
prompts copy a lag inside their pane from the buffer the last frame drew
into before they draw their rows, and its Code, Blocks, Settings, Map and
Sound panes repaint a lag inside the focused pane alone: a lag beyond the
pane would draw the desk whole and leave the next buffer as far behind; a
whole frame of the desk, a workspace switch's, renders straight into the
root where its target lags nothing). The WM asks `HELD` and `takes_lag` before it installs the
window's layout; a content whose answer depends on its layout answers in
the one it drew in last (`EditorDesk._drew_in`). A content counts the
WM's word only when its previous draw was one the WM spoke of too. A
content without the names draws whole, as every content did before, and its
stamps stay whole. Paint is the first to speak it.

**This is not a second invalidation mechanism.** Nothing here decides
whether a surface draws: the gate, the gens and §14.1's freeze still do. It
is §4's last-seen per physical buffer, kept below surface granularity for
one rect, from what the content says it painted on the frame it painted it —
the trust `note_damage` already places in the WM (§5.2). On the rotated
compositor the window's damage is that change rect, not the window.

**An app on the verbs draws every frame it draws straight into the glass**
(`WindowedWM._speaks`: its pages' frames say what they change, docs/history/scroll_and_text_2026-10.md §8)
when its window is focused and on top with nothing over it: its press,
drag, coast, key and glide frames, each with no desk restore and no
chrome, since a page moving on its own (`ws.ui_moving`) changes its
window's content alone (`_frame_is_quiet`). Its entry in the ring is its
page's rect, changed or not (`_still_shown`: a frame whose page did not
change and whose buffer holds it draws nothing), and the ring is the
voucher its pages shift by (§14.7). Each entry also says where the page
lay and whether the frame changed anything on the glass outside it (no
other window, clock, tile or chip drew), which is what a buffer's debt is
made of (§14.6).

Pinned by `tests/test_wm_shown.py`: pointer and held-key strokes on one, two
and three buffers presented in turn, every presented frame byte-equal to
full repaints, every frame from the press through the release a stroke
frame, and the stamps' bytes bounded; and by `tests/test_wm_records.py`
for the apps on the verbs (below and §14.7).

### 14.4 The desk home's still backdrop (2026-10-26)

The desk's console home is a still backdrop under three parts that change:
the hero with its details pane (the selection), the shelf's band and the
bar. A full paint draws the backdrop whole; on the P4 that is a third of the
frame, and a key press on the shelf, a tab switch or a fling's last frame
paid it because the selection or the tab sat in the statics key the band
frame gates on. #66 has the numbers.

**The home keeps §4's per-buffer last-seen for its parts** in the
engine's kept ring, a slot a paint of the band's host (`ui.held`): each
painted frame whose pixels were the home's alone (`content_alone`: no
overlay, splash, cursor or owed pill over it, the home on top, nothing
animating) names the backdrop's key, the selection's, the shelf's, the
bar's `shown_gen` and the hint strip's there (`_note_still`). Where the
buffer this frame paints holds this frame's backdrop (the paint
RETAINED_FRAMES back named it, the paints between the home's, one a
frame), a part it holds under another key lags: it alone is put back over
the backdrop and drawn, or copied out of the buffer the last frame painted
where that frame named it as this one does (`ui.held_last`); the bar's
strip, outside every such rect, is drawn where the buffer's was drawn
under another key or a part put back meets it. A frame that paints the
home otherwise names what it holds the same way (a full paint, the
retained frame's stamp) or names nothing of it (the band frame, the
menu's washed frame), and nothing it did not name is held.
Where it can be had, the backdrop's pixels come from the wallpaper itself
(`Wallpaper.restore_key`: the picture, the theme's baked backdrop or the
plain fill); a cart wallpaper keeps the band frame, which draws the shelf's
band as an engine table of parts over the band's own ground.

**A change leaves the other buffers lagging, and the home asks for the frames
that bring them to it** while nothing moves and no press waits (as the
windowed WM's `debt_owed` does), until every buffer holds every part the
frame named (`ui.held_all`). The retained re-entry frame is captured once
every buffer holds the frame, and copies only the parts that moved since the
frame it holds (`_moved_rects`).

**This is not a second invalidation mechanism.** Whether the home paints is
still the gate's; the kept ring only says which of its parts the buffer lacks.
Pinned by `tests/test_home_still.py`: a session of key presses, tab switches,
a drag and a fling, and the buttons' focus, on one, two and three buffers
presented in turn, the glass's every picture byte-equal to full repaints'.

### 14.5 The page held under a dialog (2026-10-26)

A dialog takes the keys and the pointer, so the page under it does not
change while it stays up; a frame that types into it or moves its focus
paid the page and its wash anyway, and on the T-Deck the two were most of
the frame. #66 has the numbers.

**A modal keeps the page under it washed** (`ui_host.Hold`, one per modal):
the first frame draws the page and washes it (`Hold.wash` over
`ui_host.wash_page`, the toolkit's own rule: the surface less the page's
hint band at its foot), the wash storing each pixel to the held layer as
it lands (`moy_shape_shadow_io`) and the rest of the page's rect copied
there after it; each frame after puts the copy back and draws the dialog
over it with `{"wash": False}`, the override that tells a dialog its page
is washed already. The copy is held under a key of what the page is a
function of while the dialog is up — the dialog itself, the canvas, the
page's rect, the font scale and the look — and only from a frame whose page
was still (its context owed no frame), with nothing animating, on a canvas
that retains its pixels and draws into its whole buffer: a pane's viewport
(the desk Editor's) draws the page every frame. A modal that can draw
inside its card's band alone (`Hold.under`'s `left`: the sprite pickers)
leaves the page and the card's edges as they lie where the buffer holds
them as the frames before drew them under its key (`HOLD_LEFT`): each of
the RETAINED_FRAMES painted frames before, alone on the glass, or the
frame before at least where the canvas copies the page's rect out of the
buffer it painted (`copy_last`), or in a window the WM's word
(`window_frame` 2 and up), a pane's included. One modal is up at a time,
so the holds share one layer of the canvas's size, kept across dialogs
and freed by the Player's fit check after the home's retained frame
(`docs/theme_and_shell_2026-11.md` §8.1). The Editor's Cart info
dialog and Blocks' entry prompts hold their page (`Hold.under`); the pause
and stop cards hold the run's frame washed beside the frame the same hold
keeps as the game left it for the resumed game (`Hold.snap`), in a second
shared layer kept across cards and freed by the fit check the same way
(`ui_host.held_layer`); where the game's frame is the system canvas (the
handheld) an idle frame mints both, so no card's first frame does.

**A dialog's first frame takes the page from the last frame where it can**
(`Hold.shown`, `opened`, `last`): where the frame before drew the page
with no dialog up, still and alone on the glass (no banner, overlay,
cursor or pill over it, nothing animating), and the input that opened the
dialog changed nothing else in the page -- A on a Blocks slot with no move
among its keys, A on Cart info's door -- with no change reported since
that frame (the console's `_dirty_in`, taken before the input's own), the
first frame washes that page out of the buffer the frame drew into
(`last_buffer`, the compositor's face of §14.6's buffer; `copy_last` where
a compositor names no such buffer; one persistent buffer holds it already)
instead of drawing it, and holds it as above. A dialog a page's own draw
opens (a tap on its link) draws the page, which drew this frame anyway.
The sprite pickers open over the page the same way (a tap on the Size
caption), copying it into the frame's buffer (`last`'s `copy`: they wash
nothing) and drawing again only the hint strip, which names their keys.
A popover shows its card on the frame that opens it
(`docs/history/ui_api_2026-10.md`, `ui.popover`), and the hold's key is taken again
after the draw (`Hold.drew`): it names the card's place, which a card
learns by drawing, so the frame after leaves the page and the card as that
frame drew them (`HOLD_LEFT`). The system menu
holds the handheld home the same way (`SystemMenuUI.put_home`): where the
fullscreen WM draws the home and the menu's card alone, the whole frame
under the card -- the bars, the washed content and the hint strip naming
the menu's keys -- is held under the home's retained key and the scrim's
rects, the scrim storing to the held layer as it lands, and kept across
opens while that key holds. The home captures no retained frame under the
hold, so the menu's close stamps the one from before it.

**A frame that only types into the dialog or moves its focus puts nothing
back** (a dialog's rows frame, §14.7): the Editor's dialogs begin their
frame ahead of the page (`Hold.rows_frame`), and where the engine
licenses one and every buffer holds the page as the frames before left
it -- each of the RETAINED_FRAMES painted frames before drew the same
dialog over the hold, alone on the glass (`Hold.note`, `rows`) -- the
dialog draws its changed rows and the page stays as it is. On the desk the
window's buffer is the hold: the desk Editor speaks §14.3's protocol on
every frame of its workspaces (`EditorDesk.HELD`, `retained`, `changed`;
a frame that is no pane's own changed the desk whole), and while a pane's
tab has a prompt up a frame whose buffer holds the desk as its last draw left it, with no
input the desk took itself (a press, a chord) and no look, size, layout or
bar key moved, is the prompt pane's split frame
(`docs/history/ui_api_2026-10.md` §5a) and draws the prompt's rows alone; the
stamp copies them, and the full-screen row over the band stays as the
buffer holds it (`WindowedWM._row_over`). An edit in a Blocks pane is its
split frame too, reaching past the pane to what the edit moved: the part
panes beside it whose page shows the program (`EditorDesk._BESIDE`: the
code the blocks make, the palette's My Blocks) and the Editor's strip where
its undo and redo moved, each drawn and said changed; the rest (the
palette, the Scene, the headers) stays as the buffer holds it.

**This is not a second invalidation mechanism.** Whether a frame paints is
still the gate's; the copy only says what the page already is. Pinned by
`tests/test_held_page.py`: the dialogs typed into and moved, on the handheld
and the desk, the dialogs the keys open (after a move no frame painted, with
a move among their keys, under the trackball's cursor), and the cards over
a run, on one and two buffers presented in turn, every presented frame
byte-equal to frames that draw the page and let the dialog wash it, the
hold put back on most of them and the last frame's page taken on the first
frames that may.

### 14.6 A frame the last one painted: the copy out of its buffer (2026-10-26)

§14.3, §14.4 and the windowed WM's debts (`_full_debt`, the popover's and
the scrim's owed paints) bring a lagging buffer to the glass by drawing
again what it lacks: a change is painted once per buffer. Where nothing
changed since the last painted frame, the buffer that frame presented holds
this frame's picture, and copying it out is cheaper than drawing it again.
#66 has the numbers.

**The backend verb is `copy_last(x, y, w, h)` on the root canvas**, bound
from its compositor where that compositor names the buffer the last
presented frame drew into (the P4s' DSI and rotated compositors, the S3s'
banded one) and by the one-buffer compositor (the host's and the
browser's root, `runtime/toolkit/one_buffer.py`), whose one buffer is the
last frame's. It copies the rect, in buffer coordinates, from that buffer
into the one this frame draws into: on a P4 after fencing any queued op
still writing it (`moy_dsi_last`), whole rows through the AXI GDMA
(`moy_ppa.copy`) and any other rect a row copy on the CPU; on an S3 a row
copy on the CPU, the panel's feeder reading the same buffer alongside
(`moy_banded_last`). One persistent buffer copies nothing; no frame yet
answers False and the caller draws. `last_buffer()`, bound the same way where the
compositor has it (the S3s' banded one, the host's but on the windowed
desk, whose `DeskCompositor` lacks it as the P4s' do), answers that buffer
itself where it is not the drawn-into one, None otherwise: for a pass that
reads it instead of copying it out (a wash over the last frame, §14.5). It is the frame's first
write to what it copies. The host compositor's `last` is a test's ring of
buffers presented in turn.

**A ring that knows the last frame held this one copies instead of
drawing**, the lag it copies being the ring's own:

- **the windowed WM's debt frame of a still desk** with no popover and no
  playtest (`_RepeatLayer`): the rows the frames since its buffer was
  painted changed, where each changed nothing outside the focused window's
  page (`_debt_rows`, from the shown ring's entries, §14.3), else the whole
  glass. It copies whatever the focused window's buffer holds, so a buffer
  direct render left behind never holds a debt up (`debt_owed`). Its shown
  ring entry is the last frame's, the page unchanged;
- **a playtest's debt frame** -- the quiet one after a whole frame, and
  the frame the system menu's scrim comes over the game on, which washes
  the copy once: the whole glass
  (whole rows are the GDMA's; round the game's rect they would not be), then
  the quiet stack over it (`_lead_quiet_stack`,
  `_lead_pop_stack`), the game's fresh frame composited (and washed) and the
  popover's debts paid out of the copy;
- **a popover's ride** while the popover is as the last frame left it
  (`_pop_seq` counts its changes, `_repeating` is the frame's verdict): the
  scrim's rect, the card's, the pause menu's over its paused playtest
  and a stopped run's card over its stopped one;
- **the desk home's still frame** whose ring's last entry holds this
  frame's parts and bar: the rows its lagging parts span, whole. Its
  retained re-entry frame, which every buffer then holds, is captured on
  the next idle frame (`capture_due`) and dropped by a painted one, so
  neither a held key's glide nor a run of taps pays it.

"The last frame held this one" is checkable: the last painted frame is the
one before (`_painted_f`, the ring's entry for it), and nothing reported a
change since -- the desk settled and calm (§14.1's terms), no popover
change, no playtest window but a held one (paused, or stopped under its
card), nothing animating; or, beside a running playtest, nothing changed
but its game (the quiet frame's terms). Nothing animating NOW is not
enough: where the last painted frame showed something moving on its own
outside the windows (`desk_moves`: an unlock's banner, a notice, a live
wallpaper) and it is still now, that frame does not hold this one -- the
banner it showed has gone -- so this frame is a change (`_moved_f`): the
desk renders whole and is cached again, and its repeats follow it. The
banners' part of `desk_moves` is read off the frame's overlay signature,
the one read of their deadlines the stack was built from, so a banner whose
time runs out mid-frame is drawn and moves the desk in the same frame, or
neither. A
repeat counts as its frame painted once more for every per-buffer streak
it stands in for, the desk's, each window's stamp and chrome, and the
chips' (`_repeat_note`), so a tap after it draws no chrome and restores no
desk.

**This is not a second invalidation mechanism.** Whether a surface paints
and what a buffer lacks are still the gate's and the rings'; the copy only
replaces the drawing of what they name. Pinned by
`tests/test_p4_display.py` (the verb: the buffer it names, its fence, the
GDMA and CPU halves), `tests/test_wm_windowed.py` (debt frames and the
scrim's ride copying, every buffer then byte-equal to whole repaints) and
`tests/test_home_still.py`.

### 14.7 A frame that moves the last one: the shift frame (2026-10-27)

§14.3 to §14.6 bring a lagging buffer to the glass by drawing what it lacks
or copying what the last frame painted. A scrolling page moves: frame n
draws the same rows as frame n-1, moved, plus a band. The shift frame is that
change spoken as a record (`docs/history/scroll_and_text_2026-10.md` §3 is the
design; this is the contract): what a frame changed is ROWS (rects the draw
repainted), or one region R TRANSLATED by Δ -- the pixels moved, the |Δ|
rows the move uncovered drawn, and rows beside them.

**The two Δ rules.** Inside R a shift is always n-1 → n by this frame's Δ,
out of the buffer frame n-1 drew, licensed only when frame n-1 painted R
whole with nothing over it, whatever the ring's depth: translations never
compose. Outside R, what a buffer lacks is every frame's rows since that
buffer last took a paint, and those are drawn. A rows frame's rows are its
floor inside its R and all that lies outside R, so a rows frame whose R
reaches past an earlier one's (a page pushed or switched between) moves R
whole out of the last frame's buffer (`moy_ui_api_lag`). Where a canvas has a single
persistent buffer (the host's and the browser's root, window buffers,
layers), that buffer held the frame before, and the move happens in place.

**The backend verbs.** A canvas's `shift_last` moves the rect of the buffer the last presented frame drew into, by (dx, dy), into
the buffer this frame draws into, and answers False where it cannot (the
caller draws); `shift_fence()` makes the rows it wrote the CPU's to draw
over. `copy_last_into(layer, ...)` copies a rect of that buffer into a
layer, and `copy_into(layer)` the whole buffer this frame drew, once every
engine write into it landed. Per canvas: the P4s' 2D-DMA, the S3s' row copy beside the feeder, in
place on one buffer (`device/device_canvas.py`, the compositors in
`native/moy_glass`). A canvas whose copy costs about what the raster it
saves does declares it (`SHIFT_COST`, per mille of a row's raster a row it
copies costs; a board's layers take its `LAYER_SHIFT_COST`, which each P4
board's board.toml `[canvas]` states: a layer moves in place through
the 2D-DMA (`moy_ppa.shift_in`), and on a screen turned onto its glass, whose
rotate holds that engine, on the CPU at `TURNED_SHIFT_COST`,
`device/p4_desktop.py`). A frame whose move leaves too
little of R undrawn to pay for the copy draws whole, and a text view moving
inside a still R whose copy costs more than its rows draws its rows instead
(`host_pays`, `view_pays` in `native/moy_ui/moy_ui_api_host.c`); a rows frame
moves nothing and pays. None, unmeasured, shifts.

**One voucher per region.** Who says frame n-1 painted R whole: under the
windowed WM the shown ring (`_shown`) for a window's content, never the
content (`WindowedWM._vouches`, handed to the page's host for the draw:
`ui_draw.window_frame`); on the full-screen tier the content's own `PaintRing`
(`ui_scroll.PaintRing`, the slots `ScrollRegion`'s #113 ring also keeps),
because the stack draws everything around R every frame. The WM says which
(`CONTENT_RING`), and the console tells each painted frame whether the
content is alone on the glass (`ui_draw.paint_frame`: no overlay, splash,
cursor or owed pill over it, `content_alone`).

**A canvas only its page draws.** A run's canvas on the windowed desk is one
buffer the page alone draws and the composite reads, so it holds outside R what
the last frame drew, and nothing there has to be drawn again. The composite is a copy
of what moved out of it, and on the P4s a deferred stamp: it flies on the
2D-DMA while the console gets to the run's next frame, which waits for it
before its first pixel and shows it (`WindowPaint._page_onto`; `run_begin`'s
`moy_glass_page_land`, the tick's `land` for a front that draws elsewhere).
Anything that draws over the page, or over the desk's chrome, that frame has
it copied in the frame instead. Its front says so
(`moy_ui_api_host_kept`: `moy_ui_run_holds` for a Lua or a compiled app,
`AppFace.may_stand` for a Python one), and the UI tree, which knows whether its
page still shows what the last frame drew, answers with less than a frame:
nothing where the input moved nothing (`uit_still`), and R alone where a scroll
is all that moved (`uit_frame`, clipped to `moy_ui_api_scrolled`'s box). A
press, a drag on a control and a state that moved draw one box too (`part_of`):
the stops the input marks (`moy_ui_api_marked`) and the split or grid cells
whose nodes read a state moved since the last frame began (`uit_moved_box`). A
state read outside every cell, a key, a popover, hints that changed or a box of
most of the page draw it whole, and a cell the change resized has the frame's
pass run again, whole (`moy_ui_api_page_again`). A full screen's
buffers take turns, and a page alone on them has R drawn alone too, once each
buffer was drawn since anything outside R moved (`moy_ui_api_scrolled` counts
those frames). A Lua or a compiled app's page there, on whose frame nothing
but a picture moved, draws that place and what its buffer lacks: the ring keeps
what each paint changed, and joins those since the buffer's own
(`moy_ui_api_host_lacks`; `uit_frame`'s `turn_cut`). Where another page or an overlay was painted between, or the
stack draws round the page, the rule above stands: what lies outside R is
drawn on every frame.

**The verbs engine's floor.** What licenses a shift frame of a verbs page is
known at the engine's begin: the input it applied (a drag, a coast's or a
glide's step, a focus move, a key typed into a field, a placed table's row
step) and the generation every page, placed table and picture inside R
carries (`gen` in the override block, the app's word that what it draws
there is a function of it). A page with no gen (an app of more than 512
states, too), a stop `ui.at` placed on R itself (one placed in a row of R's
flow moves with the row), a table's or a part's picture with no gen, a press, an activation, a stepped value, a
hover, a dialog, a popover, a tooltip: the frame draws whole; so does the
frame after a pass whose answer changed what it had already drawn
(`AppHost.again`), whose page is not the app's. The pass then draws the FLOOR -- the band, the fades,
the rows whose marks moved, the track of a thumb that moved or that a part drew over
outside the floor (a canvas draws its whole rect) -- and every draw goes once through each piece
of the frame's region it reaches (outside R, and the floor's rects), so a
floor pixel takes every draw over it in a whole frame's order; the floor only
widens during the pass (a stop unlike the last frame's takes R from its top
down, but for a placed stop that moved where the floor holds both its
boxes; a picture whose gen moved, and a card's with none -- one the app
still owes -- its box, while one out of view draws nothing). What a stop outside R draws
into R -- a box reaching in, a mark's reach -- is floor where R moved or
its marks changed, and a stop drawn before R opens makes the floor the
pass's from its start, so its part of R draws through it (Get Carts' Check
on the desk reaches four rows into its shelf). A stop or a view drawn
before R opens where the last frame drew none of its id at its box (the
layout moved one into R, or showed one again there) takes all of R into
the floor, its ground first, before it draws (`mua_floor_late`). A key typed into a field joins
the floor as the field's row, and a field whose text changed with no key
typed (the app's own) takes its row during the pass: its stop keeps its
text's hash. A dialog over a held page (`wash` false) whose app gives it a
`gen` has rows frames of its own: R is its card and the drop under it as
the last frame drew them, the floor the rows of the stops whose marks move
and of the field typed into, all inside the card's rows its rounded
corners leave whole (a corner drawn again would blend over itself), and
the dialog draws through its floor alone -- what lies outside R is the
page under it, its host's to keep. A dialog that comes up otherwise than
planned (its card, title, buttons or gen) draws nothing that frame and
owes the next. `moy_ui_api.h` is the authority.

**This is not a second invalidation mechanism.** Whether a surface paints is
still the gate's, the gens', §14.1's freeze's and the Class B declaration's
(a moving page is `api_moving`); the record only says, for a frame that IS
painting, what its buffer lacks, and `shift_last` replaces the drawing of
what it moved, as `copy_last` does a whole frame. The one ring body is a
grep. Pinned by `tests/test_shift_apps.py` (Settings and its pages, My Art, Get Carts,
Files, Storybook and Appearance on the full-screen console, a declared copy
cost, and a change to what a page shows made with no mark of the app's),
`tests/test_wm_records.py` (every app on the verbs in a desk window, the
Waveshare P4's desk, windows overlapping, a focus change and a move
mid-coast, a popover and the system menu's scrim over a glide, and each
change Files, Storybook and Appearance must move their gens for),
and `tests/test_home_band.py` (the home's band: grid, icons and carousel,
handheld and desk, on plain, backdrop and picture themes), each
presented frame, with up to three buffers taking
turns, byte-equal to whole repaints, the share of shift frames held above a floor,
and the engine's record audit failing any shift frame whose stops moved
outside its floor or reached into R outside it.

**A frame no surface painted: the slide between two screens (2026-12-06).**
The slide (`runtime/shell/screens.py`) holds the outgoing frame
(`copy_last_into`) and the incoming screen's first frame (`copy_into`) in two
layers and presents frames of its own made of the two, which no surface
draws. They count as painted frames, so every ring sees frames that are not
its paints (a gap: `PaintRing.held`, the shown ring, the WM's `follows`), and
the streaks that count consecutive paints restart (`glass_void`: the desk's,
the chrome's, the chips', the composite's bands), as a system modal's scrim
restarts them: the frame after the slide draws every buffer whole. It is a
frame owner, like the saver, not an invalidation mechanism; pinned by
`tests/test_screens.py` (each buffer after a slide, one to three of them,
byte-equal to a cut's).

### 14.8 A picture whose colours move: the desk's strokes (2026-12-28)

A moving wallpaper is one still picture of 256 colours and a table that
moves (`runtime/system/living.py`, #482). It declares no animation: to every
rule above the desk under the windows is as still as a plain one, its cache
stands, windows skip and freeze over it, and no app's frame draws, stamps or
waits for it. Each move of the table is a PICTURE with a number, and
`runtime/wm/desk_surface.py` lays it.

**Each buffer remembers its picture.** A frame that goes out in a buffer
behind the picture that stands lays that picture first, as the frame's last
write, only where the desk shows it: the desk's rect less the windows, cut
into blocks once per window shape. A desk with nothing else to draw paints a
frame for a picture whose time has come (`WM.picture_due`); one that draws for
anything else begins none, and only brings its buffer to the picture that
stands. Beside a window at rest the picture's own frame and the idle ones after
it bring the other buffers level (`DeskSurface.refill`): the first frames of a gesture owe the
glass nothing. On a frame that paints a running game's window alone nothing
that could hold a stroke has changed, and none of it is asked again
(`WM.quiet_paint`).

**It is never waited for.** A picture is begun only where the strokes of the
last have landed; where they have not, the one that stands stays. On the
Waveshare P4 the strokes go to the PPA's blend engine, which reads 8-bit
pixels through a table of its own, beside the scaler the windows use and
counted apart from it (`moy_ppa.strokes`, `table_sync`): the DSI compositor
kicks them at its flush behind the frame's own copies
(`_strokes_pending`), and the frame shows once they have landed, as one with
a stamp does. The CPU's cache gives up the rows they write once, for all of a
frame's blocks, and the pixels they read when those are written
(`table_source`): the driver's own sync, over whole rows for each block, is
left out (`patches/p4_ppa_blend_l8.patch`).

**What lies over the picture is a plane.** The icon column with its labels,
and the windows' shadows with their outlines' partly covered pixels, are laid
in the same pass, each an ARGB plane read out of the shell's own drawing: the
same draws over black and over white, whose difference is what shows through
(`moy_table.h`, `mg_plane_take`). The shell has no second way to draw either.
A plane is made again when what it shows moved. It is a ledger
cache, held while a stroke may read it, so a run that needs its memory takes
it; where there is no room for one the picture stands still, and asks again a
few seconds on.

**It stands still** beside anything that draws, a running game first: each
buffer the game draws in would need every picture, which the game's frames
pay for, laid whole or a band a frame (`docs/perf/levers.md`). And it stands
under a finger, while a window is dragged or a page coasts, while anything but
windows is on the desk, and under a full screen. A
drag's restores read the desk's cache (§14.4), so the cache takes the picture
that stands before the first of them, and a buffer behind it takes the cache
whole. A menu's coming and going restores from it the same way.

**Small lights are part of the picture.** A `living.json` with a `swarm`
(`living.Swarm`, `native/moy_gfx/moy_swarm.h`) writes its lights into the
picture's own pixels, over what they cover, and names the places a step
changed. A buffer a few pictures behind owes those places alone, cut by the
same blocks, and the CPU lays them as the frame goes: no buffer is prepared
ahead for them, and everything that lays the picture whole finds the lights
where they are. A new light on the picture (its hour) is owed by every buffer
whole, once.

**So are the sprites a cart draws over it** (`living_sprites.Sprites`,
`native/moy_gfx/moy_stamp.h`): one C body lays a light or a sprite, keeps what
it covers and puts it back, and names the places that changed. The picture's
256 colours are ordered by depth, the farthest first, so that a sprite stands
behind what is nearer by one comparison a pixel and no mask. Where the
picture's colours move too, the next one is laid whole as it is without them.

A canvas says how it takes a moving picture (`PICTURES_MOVE`): behind its
frame on an engine, at once on the CPU (the host's and the browser's), or not at all, where the
picture stands still.

## 15. Amendment: the Surface's home is the kernel (2026-10-07)

`docs/history/native_kernel_2026-09.md` §8 asked for this before its sprint 3, and
`docs/history/kernel_survival_2026-10.md` §3.3 executed it. The model did not change:
the registry moved into the kernel as a handle table of kind SURF, as inert as
it had been in Python, and §16 deleted it (2026-10-27). What this amendment
added, and what stays, is the KERNEL EPOCH. From sprint 3 the kernel draws
frames of its own under a Python window manager (the idle wake, the screensaver, the
parked screen, the floor's text), which needs a signal to the console:

    uint32_t moy_glass_kernel_epoch(void);   // moved by every frame the kernel drew itself

The frame gate reads it as one more leg — the kernel epoch moved since this
console's last painted frame counts as dirty for `RETAINED_FRAMES` frames, so
every retained buffer is repainted — which keeps the idle wake's rule (the
panel never holds a stale frame after a wake) with no change to the WMs'
caches.

**What does not change.** §1's model and §2's laws, L1 to L10; the three
producer classes of §3; the compositor contract of §4, `end_frame` included;
the annexes; and §8's graveyard, LVGL included — the kernel is code of our
own, built for the host as much as for the boards, and carries no widget tree
(L7); a backend still implements §4 and invents no invalidation mechanism
(L10). The §8 ruling against per-object
generation counters stands. L6's arithmetic holds on the S3 because the
`mark_dirty()` calls are untouched and the frame gate reads the epoch once per
painted frame.

`runtime/shell/console.py`'s frame gate and the windowed WM's content freeze (§14.1)
are Python, as the window managers are (sprint 7 does not run,
`docs/history/kernel_toolkit_2026-10.md`).

## 16. Amendment: the surface table is removed (2026-10-27)

§13 kept the registry for groundwork and §15 moved it into the kernel, and in
both states nothing read a gen: no canvas defined `begin_surface` or
`skip_surface`, `WindowedWM._recording` was never set, and the retained
caches, streaks, §14's freeze and ring are the window manager's own
per-buffer state. The registry is deleted with everything that fed or probed
it: the WM's gesture and window signals, the console's and the launcher's
`begin_surface` probes, the kernel's SURF table (`moy_surface_*`; the id
`MOY_KIND_SURF` stays reserved) and the glass bindings that reached it. The
sid, gen and skip-draw vocabulary of §2 to §4 names a model with no code
behind it; a backend that wants one needs the evidence L10 asks for.

What stays is the KERNEL EPOCH (`moy_glass_kernel_epoch` / `_bump`, the
bindings' `kernel_epoch` / `kernel_bump`): the frame gate's leg for the
kernel's own draws (§15).
