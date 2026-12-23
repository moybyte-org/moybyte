# Moycore: the living direction (2026-08)

**The full record is `docs/history/moycore_plan_2026-08.md`** — 1,273 lines of
staging, arithmetic, measurements and superseded premises, archived 2026-08-27
because its ladder is walked and an agent reading it inherits a month of dead
sequencing. **The tracker is #192.** This file is what is still binding: the
contract a future crossing must honour, the decisions that outlive the stages,
the rows still open, and the gates that can still kill a claim. Numbers live in
`docs/perf/ledger.md` (generated from the board pass's records) and the
stories behind them in **#66** (and **#58** for the P4); the ledger wins on
conflict, always.

## 1. What the engine IS now

A Lua cart's whole frame runs inside libmoy: moycore's frame calls `_update`
and `_draw` back to back with no return to Python, and the kernel's Player
(`native/moy_play/moy_play.c`) is what calls it. MicroPython is neither the
engine nor the cart's loop: a VM-free Lua run (`native/moy_play/moy_play.h`)
is the kernel loop's foreground on the boards — its input, ticks, chrome and
present in C, no upcall from launch to exit — and the VM stays up only
for the shell around it. A compiled cart's run is too, on a board whose
compositor shows its frames from the cart's memory (`moy_glass.front`). There is exactly **one** Lua runtime on every tier —
boards, browser, host — and `import moy_lua` is meant to fail.

The ladder that got there, one line each, because none of it is direction any
more: stage 0 host-embedded audio `ff69071` (2026-08-11) · the cheap M0 levers
`87164a5` (2026-08-11) · the pal() gate-table fix `a791c33` (2026-08-12) · stage
4, the wasm head re-rasters and the streaming stack dies (2026-08-12) · the
second Lua runtime deleted, −1,907 lines (2026-08-13) · both boards flashed and
measured on glass (2026-08-13; the S3 is where it paid, celeste p50 30 → 43) ·
`spr_batch`/`rect_batch`/`spans` deleted from the cart API (2026-08-14) · lupa
deleted (2026-08-14) · the host raster binds libmoy — runtime/canvas.py deleted,
`runtime/host/host_canvas.py` over `runtime/host/gfx_binding.py` (2026-08-15) · the §3.4
sync RPC ships as `runtime/carts/moy_sync.py` (2026-08-25).

## 2. The trace-vocabulary contract — the one rule that gates the next crossing

`tests/test_semantic_traces.py` is the pin (paid `6fd3d29`, 2026-08-11). Pixel
conformance sees the raster and cannot see semantics: btnp edges, pmem sign
wrap, the pal() reset form, the order the audio backend hears its verbs. The
harness replays one scripted trace down both cart paths — the real moycore glue
against the real `device_api.make_api` closures — under the unix dual-usermod
MicroPython, and compares per-frame canvas hashes, the observation log, the
audio command order and the final pmem image.

**The rule: a crossing extends the vocabulary BEFORE it crosses, not after.**
The harness gates only what its traces exercise, so a verb moved outside the
vocabulary is a verb moved without a pin. In practice that means: add the twin
cart lines (both languages, line-faithful), mutation-test them — change the
thing the trace claims to observe and watch the suite go red — and only then
move the implementation. A trace that observes a value which does not depend on
the thing being tested passes for the wrong reason; two of the 2026-08-12
extensions failed that test first.

**Known gaps, so nobody mistakes the pin for wider than it is.** Covered today:
cls default form, map with colorkey and scale, clip clamped both directions,
camera's return value read back, pal past index 63 and a repeated tint, palt
un-setting, the 2-arg `pix` read, btn/btnp edges, pmem wrap, audio order, and
drawing INTO a layer — its own camera (set and read back), clip, pal and the
shape, text, sprite, map and textured-line verbs, read across their edges. NOT
covered: `key`/`keyp`, `touch`/`mouse`, `textmode`/`quit`/`view`, the
player-slot form `btn(name, p)`, scenes, the exit-time state
read-back, and non-draw-lane **liveness guards** — the draw lanes assert they
ran through C, and an input or audio crossing needs the analogous proof or it
can pass vacuously.

**Input MAPPING is a separate net and stays one** (`tests/test_moy_button_order.py`,
2026-08-14): the bit order is libmoy's ABI, read out of `moy.h` rather than
restated, and checked behaviourally against both tiers' InputState. A frame
hash cannot see a rotated d-pad — the bug that shipped to both boards for a day
was invisible to every other net in the tree, this harness included, because it
builds the host InputState.

**The pin has teeth in CI since 2026-08-17.** Every suite that drives the real
native modules resolves the binary through `tests/unix_mp.py`, which warns
locally and FAILS under `CI`/`MOYBYTE_REQUIRE_UNIX_MP`. The plan's accepted
caveat — "teeth on the dev machine and none in bare CI" — is closed; keeping
`make unix-micropython` alive is still part of the pin.

## 3. Decisions that outlive the stages

- **Zero duplication** (owner, 2026-08-12 late): everything that can be moycore
  is moycore. The one accepted exception is Python carts' `make_api` verb
  surface, kept because blocks graduate to Python (owner, 2026-08-12, the
  MakeCode model, #111) — and kept honest by the semantic traces, not by
  discipline. Blocks→Lua is declined, not open.
- **A de-duplication is only safe when the two things are the same thing**
  (2026-08-14, learned from the button-order bug). Folding two lists into one
  because they look alike is how a protocol property becomes silently wrong.
  The cure shape: make the differing thing a *required* argument, so forgetting
  is a `TypeError` — `lua_ext.button_masks(order)` is the model.
- **Whatever routes work to moycore, assert that something ARRIVES** — per cart,
  by name. Two gate bugs cost this lesson twice: a substring scan that
  disqualified every cart in the tree, and a regex lookbehind CPython accepts
  and MicroPython's `re` raises on, which shipped green and made moycore
  unreachable on glass while everything looked healthy. An untaken path is the
  failure mode this class of change is most likely to have, and a fallback is a
  *successful* start — so assert on the run's TYPE.
- **The superset rides moycore; there is no split gate.** The 2026-08-13
  layers/images call ("they stay Python-side") was correct about the
  implementation and wrong about the consequence: routing superset carts to a
  second runtime left two engines implementing the spec verbs. Every Lua cart
  runs `MoycoreRun` now; moybyte's non-spec verbs are REGISTERED on top of
  libmoy's table as trampolines to the same closures, and the object-valued
  three (`make_layer`/`draw_layer`/`image`) ride int handles plus a Lua prelude
  because a trampoline marshals scalars and tuples. A cart needing a
  Python-backed verb does not need a second engine.
  **What a cart DRAWS into a layer is libmoy's (#225, 2026-10-04).** Each
  layer method is the screen's libmoy verb with the console's canvas pointed
  at the layer's buffer for one call (`native/moycore/moycore_layers.h`, the
  shape of libmoy's own layer method and of the wasm binding's `target`).
  That gives a layer SPEC.md 6's whole verb set with no trampoline per verb,
  which could not have carried `sspr` and `tline` anyway (more arguments than
  either bridge passes). It was forced by conformance — moy-spec `403680a`'s
  five `layer_*` scenes — not by a hot cart, and it is not a second console in
  C: the canvas is the screen's `moy_canvas`, the verbs are the screen's. On
  the boards and in the browser the layer's pixels, its `draw_layer` blit and
  a paint image are the run's own C (#224, `bc88eb2`), so a layer cart makes
  no crossing; the host keeps the console's layer object behind a trampoline.
- **Registration is a DENY list, not an allow list** — what is stable and
  enumerable is what libmoy OWNS. One definition, `runtime/run/lua_ext.py`, imported
  by every runtime including the host's; an allow list silently drops any verb
  nobody remembered to add, and did.
- **The spec-surface core grows UPSTREAM.** Raster, audio, VM and loop are
  libmoy's, in the moy-spec repo; `native/moycore` vendors it and owns only what
  is NOT spec — scenes glue, pmem, net, textmode/quit/view. That is
  audio's shipped shape. Fixes belong upstream and come back through the vendor
  target; editing a vendored file in place is a red test.
- **Presentation stays per-board and outside moycore.** Moycore renders the cart
  canvas and is, in `docs/surface_model_v1.md` terms, the game surface's
  *producer* — Class B while running, composited by each backend's own shipped
  strategy (fold on the S3, PPA on the P4, framebuffer blit in the browser,
  plain blit on the host). It owns no glass and adds no invalidation mechanism.
  Live-edit beside a windowed run is snapshot-shaped: moycore watches
  `sheet.gen` at the tick boundary and re-pulls the blob on change.
- **Perf guardrails.** The boards build libmoy `MOY_PIXEL_RGB565`; the
  indexed-vs-565 A/B was settled on P4 glass 2026-08-05 and moycore does not
  reopen it. The `lua_Alloc` internal-SRAM-first policy and the `-O2` pins on
  the VM carry.

- **The browser's JavaScript does I/O; the decisions are the VM's** (owner,
  2026-11-08). A rule copied into JavaScript drifts from its Python or C twin:
  Notes' NameError came from the page's own re-seed rule. The VM is loaded
  before the store is seeded (only the web MODE is decided first, by the
  `GET /sync` probe), so a rule that seems to run "before the console" runs in
  the VM anyway, and one that truly cannot is exported from the wasm's C,
  never copied. `moy_store.mjs` holds no rule of its own: the worker's
  `bind` hands it every one, and `tests/test_web_io_ratchet.py` holds its
  exports to a list that only shrinks and its strings to a filed vocabulary.
  The audit (2026-11-09, 2026-11-10):

  | JavaScript rule | twin | divergence | now |
  |---|---|---|---|
  | `systemSeeds`, `cartVersion`, `RESEED_PRESERVE` | `moy_seed.seed_builtins` (`moy_seed.c`) | a torn local copy was diffed as version 0, where a board rewrites it whole | the VM's: `moy_seed.seed_folders` over the board's `seed_room` (`moy_seed.c`; the host's seed too); the worker's `seedLocal` moves bytes |
  | `zipStore`, `crc32`, `walkVfs` | `moy_pack.pack` (`moy_pack.c`) | none | the VM's: export runs `web_boot.export_cart` |
  | `unzip`, `inflateRaw`, `zipTopDir` | `moy_pack.unpack` (`moy_pack.c`) | the C refused a member over `MOY_SEED_MAX`, the page had no cap; the C streams each member now | the VM's: `web_boot.import_archive_json` |
  | `cartBase`, `uniqueCartDir`, `p8Base` | `moy_pack.import_archive` | Python named an import `Hop.moy`, the page `local.hop.moy` | the VM's: `moy_pack.import_base`/`import_target`, the page's rule kept |
  | `themeOf`, `uniqueThemeDir`, `landedTheme`, `renamedTheme` | `moy_pack._theme_of` | a fallback name's runs of other characters | the VM's: `import_archive` |
  | `SKIP_*`, `skipName`; `SITE_SKIP_*`, `skipLocal` | `moy_sync._skip` and its site list, C `moy_store_skip` | none | the VM's: the worker hands the store the wasm's `moy_store.skip` |
  | `BINARY_*`, `isBinary` | `moy_sync.BINARY_*` | none | gone: `readAll` hands text or bytes, and the ops are the VM's own sweep |
  | `ROOTS`, `rootById` | `moy_sync.SYNC_ROOTS` | the delete arity lived only in the page and the C | the VM's: `moy_sync.roots_json`, `Root.dc` held to the C |
  | `safeSegments`, `localParts` | `moy_sync_apply.c`'s path rule | the page counted a path's length in UTF-16 units, and took an app's key the skip rule keeps home | the VM's: `moy_sync.local_segs` over the C's `moy_sync_path` |
  | `plainName`, `writtenName` | `cart_index.plain_name`; the apps root's shape in `moy_sync_apply.c` | none | the VM's: `plain_name`, `local_segs("apps", ..)` |
  | `isSong`, `MUSIC_DIR` | `moy_webhost.c`'s song rule and music folder | none | the C's: `moy_sync_song` and `MOY_SYNC_MUSIC` (the webhost's too), by `moy_sync.local_song` and `MUSIC` |
  | `RECORD_NAME`, `STAGE_DIR`, `WRITTEN_ROOT` | `cart_index.RECORD_NAME`/`STAGE_DIR`, the apps root | none | the VM's: `bind`'s `record`/`stage` from `cart_index`, the registry's apps root |
  | `walk`'s depth (`depth > 6`) and "a top-level file is no cart file" | `StoreWatcher._walk_dir`'s depth; `local_segs`' shape | the page read files 7 segments deep at most where the sweep ships them 8 deep, so a deepest file went out and never came back | the VM's: `rules.folder` (`moy_sync.local_folder`, `WALK_DEPTH`, the sweep's own) and `rules.path` |
  | `isEmpty` (roots other than carts) | `seed_folders`' `first` | none | the VM's: `moy_sync.seed_store` (`moy_seed.adopt_bundle`) |
  | `probeMode` | the boards' `GET /sync` | none | JavaScript's: it decides what the VFS is seeded from |

  And in `worker.js`:

  | JavaScript rule | twin | divergence | now |
  |---|---|---|---|
  | a site batch's root (`doc.v === 2 && doc.root`) | the watcher that took it; `moy_sync_batch` | none | the VM's: `web_boot.sync_root` |
  | `isP8Drop`, the `.mp3` test | `p8_writer.looks_like_png`, `moy_sync_song` | the page read 4 bytes of the PNG signature's 8 | the VM's: `web_boot.drop_kind` |
  | the pulls' and the reload's endpoints, written out | `Root.endpoint` | none | the registry's: `roots_json`'s `endpoint` |
  | which roots a boot seeds | none | -- | the VM's: `moy_sync.seeds` |
  | `system/sources` from `indexes.json` | `cart_index.save_sources` | the page wrote it in place, the console through its atomic write | the VM's: `web_boot.site_sources` |
  | the export picker's cart folders | `moy_sync._skip`, the store walk | none | the VM's: `moy_sync_watch.folders_json` |
  | tier select, the one-cart default, the kiosk, `?edit=` | none | -- | the VM's: `web_boot.page_boot`, `page_start` |
  | the spool's names (a fetch's, a pick's, Music's segments and listing) | `carts_link.SPOOL`, `media_link`'s | none | the VM's: each job names its file (`path`, `spool`), the listing is `web_vfs.LISTING` |
  | the carts folder, the seed's staging, a drop's and an export's file | `web_boot.boot`'s default carts folder | the VM named a drop folder of its own, which nothing used | `web_vfs` |
  | the roots a reload pulls again | none | -- | the VM's: `moy_sync.reload_json` |

  What stays JavaScript decides nothing a console has a rule for: the mode
  probe and the sync link's reading of a board's answers (requeue, off,
  refused, closing; the heartbeat), the sign-in (its crypto is
  `moy_seal_web.c`), the OPFS keeper's crash-safety (`~part`/`~done` and the
  install's `.commit` marker: OPFS renames no folder, and the keeper is its
  one reader), the big files' reads and copies (`worker.js`, THE BIG FILES;
  which file is big is `moy_sync.local_big`'s), the install's room check (twice the bytes, the keeper's own
  staging cost), a station's fetch (the https upgrade, the CORS probe), the
  channel's word and the page's own sentences. `web_boot.py` holds no copy:
  it reads `moy_sync`'s registry and rules.

## 4. Open rows

- **The exit-time state read-back is unpinned.** camera/clip/pal ownership moves
  to moycore for the duration of a run and the shell reads back at exit; the
  traces reset state per frame and never observe that read. Extend before
  anything touches it.
- **How a two-sided sync collision PRESENTS to a kid is undesigned.** The rule
  is settled — per-file last-writer-wins plus the journal, and the journal lives
  with the store of record (owner, 2026-08-25), so an overwritten version is one
  UNDO away on the glass it was made on. That turns the worst case from silent
  loss into a recoverable surprise, which is not the same as designing the
  surprise away. The two-writer guard shrinks the window further — a cart
  open on one side is read-only on the other (`runtime/system/open_guard.py`)
  — but PLAY ON DEVICE still writes pmem under a live browser copy. Pinned for convergence, not for UX, by
  `tests/test_sync_convergence.py`.
- **The S3's biggest remaining lever is not the engine.** Chrome and internal
  SRAM are, and both want a re-measure under the microsecond brackets that
  landed 2026-08-14 — the figure the plan quoted was taken with the old
  millisecond ones. Numbers and the re-measure belong in #66.

## 5. What can still kill a claim

- **The pin surface not keeping up.** If a crossing lands outside the trace
  vocabulary, moycore recreates the parallel-implementation disease at the
  semantic layer while deleting it at the mechanical one — a net loss the whole
  staging rule exists to forbid. No crossing lands without its pin. That is the
  line, and it is the only one the walked ladder did not retire.
- **A measured regression.** Every crossing to date measured fps-null on the S3
  and held the P4 cap. A change that measures worse stops there until explained;
  per-board verdicts do not transfer, and a unix microbench is not a board.
- **Closed gates, recorded so they are not re-run:** M0's attribution and
  celeste re-read (2026-08-12) — the deletable-by-moycore share measured
  ~2–4ms against a predicted 4–8, so the fps case shrank to its floor and §4.2
  maintainability carried the build alone; stage 4's feasibility spike
  (2026-08-12) — libmoy via emcc priced ~500–1,000× the interpreted host raster,
  closing the gate in the sunset's favour; the screenshot verb on the sync RPC
  (DROPPED, owner, 2026-08-25) — the wasm head covers the show-and-tell jobs
  because the browser IS the console, and the capture job dies with the mirror
  as the sunset priced in.
