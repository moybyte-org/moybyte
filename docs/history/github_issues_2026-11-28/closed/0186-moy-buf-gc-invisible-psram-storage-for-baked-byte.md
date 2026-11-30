# #186 — moy_buf: GC-invisible PSRAM storage for baked byte payloads (covers, sprite atlases, layer pool)

- **State:** CLOSED
- **Labels:** area:perf, maturity:spec
- **Author:** nikola-j
- **Created:** 2026-08-03
- **Updated:** 2026-08-04
- **Closed:** 2026-08-04
- **URL:** https://github.com/moybyte-org/moybyte/issues/186

## Description

## Problem

MicroPython's GC pause scales with every byte of the live set: the mark phase
conservatively scans each word of each live block for pointers. Measured on the
T-Deck (2026-08-03, Brick Siege, PERF DIAG sampling): live 638KB -> collect
~114ms (the 2026-07-10 build); live 1427KB -> collect ~243ms (current dev with
the shelf caches warm). A mid-play auto-collect lands roughly once per ~10s of
play and eats 2-3 frames when it does.

The bulk of that growth is **pure byte payloads that contain no pointers and
have no business being scanned**: the host census + on-glass MEMX attribute it
to the cover pipeline (~800KB warm: parsed RLE runs at ~15KB/cart, cover
blittables + their device RGB565 bakes, a 76.8KB decode scratch) plus the
DeviceCanvas baked caches. Dropping the caches when a cart runs (the
`cover_diet` experiment, built and then disarmed) halves the pause but costs
cover rebuilds -- the owner call is thumbs stay warm, so the pause fix must
come from the allocator side.

## Design: `moy_buf` -- GC-invisible warm storage

Extend/replace `moy_alloc` (today: `malloc_dma` only, deliberately never
freed) with a small buffer service:

- `alloc(n, caps=SPIRAM) -> memoryview` over `heap_caps_malloc` memory --
  outside the MP gc heap, never scanned, never moved.
- `free(buf)` -- explicit release (`heap_caps_free`).
- A thin Python owner wrapper so lifetime is single-owner and explicit:
  the cache that allocates is the only holder; evict = release; **a view must
  never outlive its buffer** (use-after-free = hard crash, this is the whole
  risk of the feature and the reason the wrapper exists).

## Tenants, ranked by scanned-bytes saved

1. `DeviceCanvas` baked pixel caches: the per-sprite pre-scaled RGB565 cache
   and the `map()`/`spr_batch` sheet atlases (per-cart, rebuilt on sheet
   edits, pure bytes).
2. The cover pipeline: parsed-runs cache + cover blittable pix/RGB bakes +
   the decode scratch (`Workstation._cover_runs` / `_cover_cache` /
   `_cover_buf`).
3. The cart layer pool (`make_layer` buffers -- full-canvas bytearrays that
   survive across runs).
4. Wallpaper caches (compiled frame + preview sidecar payloads).

## Expected result

Everything stays warm (no pop-in anywhere) AND the marked set drops toward
the shell's true object core (~300-400KB): mid-play collects go from ~243ms
to an estimated ~60-90ms. PSRAM cost is nothing we miss -- the S3 uses ~1MB
of its 8MB today.

## Notes

- `Workstation._release_cover_caches` (keep-newest-6 LRU release) already
  exists behind the disarmed `cover_diet` flag; the moy_buf migration can
  reuse its eviction accounting.
- The audio persistent buffer and compositor framebuffers already live off
  the gc heap (the pattern this generalizes).
- Perf context: this is the last big lever on the mid-play hitch tail; the
  steady rate work (meters, mixer, walks) landed 2026-08-03, see #66.

## Comments (1)

### nikola-j — 2026-08-04

**Shipped + verified on glass 2026-08-04** (`a86cdcf`).

Measured result (MEMX at cart exit, T-Deck, thumbs warm):

| | before | after |
|---|---|---|
| live set | 1427k | **528k** |
| mid-play collect | 243ms | **103ms** |
| off-heap | -- | 236k |

The live set is back BELOW the 2026-07-10 baseline (638k / 114ms) with the shelf staying warm -- the exact trade this issue existed to escape (cover_diet's pop-in stays disarmed).

What was built:

- **C side**: `moy_alloc` grew `alloc(size, caps=SPIRAM)` / `free(view)` / `stats()` over a registry of live allocations. A free of anything the module did not hand out raises ValueError instead of corrupting the heap, and a freed view is neutered (len 0, items NULL) so a stale read raises instead of reading freed RAM.
- **Owner wrapper**: `runtime/moybuf.py` -- `alloc/take/free/stats`, bytearray/no-op fallback on host, wasm, and older firmware. `take()` is the migration idiom (copy a gc-heap payload off-heap; on hosts it adopts the payload unchanged, zero copies).
- **Migrated tenants** (the cover pipeline -- the measured growth): parsed runs blobs (~15KB x cart, the 512KB-cap LRU), the card bitmaps (`_CoverImage.pix`), the 76.8KB decode scratch, and the covers' RGB565 bakes. Bake residency RIDES `img.pix` (off-heap iff the pix is), so sheet tiles / paint images / wallpaper blits keep gc bytearrays and their implicit owners -- no new free obligations there.
- **Free discipline**: every eviction path frees (`_cover_finish`'s LRU trim, `_cover_runs_put`'s byte-cap evict + same-path replace, `_release_cover_caches`, `_apply_items`' re-scan wipe -- jobs cleared first). The runs LRU checks in-flight `_CoverJob`s before freeing a blob, and the scratch grow-path checks `job.pix` -- when in doubt it LEAKS (bounded) rather than frees live memory. `tests/test_moybuf.py` pins all of it via a tracking fake whose free() enforces the registry rule on host.
- MEMX now prints `offheap=NNNk`.

Deliberately NOT migrated (phase 2, if ever needed): the DeviceCanvas sheet-tile bakes + `sheet._atlas`, the layer pool, and the wallpaper caches. Their ownership is implicit (sheet gen bumps, cart ns teardown, pool returns) and the audit rated an explicit free there leak-or-UAF-prone for fewer scanned bytes than the covers carried. With the collect at 103ms the remaining tail is small; revisit only if it still matters after #163.

The audit also surfaced two live bugs, both fixed in the same commit: `Player.release_world`'s `reclaim_layers()` call had been a swallowed TypeError since the signature gained an owner arg (the cart-exit pool return was silently dead -- only the next start() pooled), and Paint's bake invalidation cleared `_variants` while the canvas caches under `_rgb_variants` (stale variant bakes survived a repaint).
