# One owner for PSRAM (2026-12)

**Decided (owner, 2026-12-13): PSRAM has one owner, a ledger in the kernel,
on every board that shares it between the Python heap and the C side.** It
reverses the 2026-09-27 decision not to build an interim memory mechanism
(`native/moy_kernel/README.md`, Decisions): that decision held that the VM
stop undoes such work, which is true only while a compiled game runs in front.
The shell, the Editor and every app run with the VM up, and the P4s have no
stop at all (`MOY_PLAY_KEEP_LEVER`, `native/moy_play/moy_play.h`). This
document is the design; #112 holds the readings and the phases' state.

## 1. The problem

PSRAM has many accountants and no owner. Each keeps part of the picture and
answers a shortage its own way:

| accountant | what it knows | its answer to a shortage |
|---|---|---|
| the split reserve (`moybyte_patch_gc_split_reserve`, `tools/esp32_build_lib.sh`) and its loan (`native/moy_wasm/modmoy_wasm.c`, THE LOAN) | PSRAM free against a fixed figure | the heap does not grow; Python raises MemoryError |
| THE SHARES (`native/moy_play/moy_play.h`, `native/moy_play/moy_shares.c`) | a cap and a count per kind (PROCS, MEDIA, RINGS, ELF, LANES) | the taker refuses; the count is kept apart from the allocation |
| the glass's buffer table (`native/moy_glass/moy_buf.h`) | every off-heap pixel buffer, its role and owner, and the pool | the pool is evicted and the allocation tried once more |
| `moy_kmem` (`native/moy_kernel/moy_kmem.h`) | placement, the sites table, THE HIGH END | NULL |
| the `moybuf` registry (`native/moy_alloc/`, `runtime/toolkit/moybuf.py`) | Python's off-heap payloads | a `bytearray` on the gc heap instead |
| the WM (`release_cache` in `runtime/wm/wm.py` and `runtime/wm/wm_windowed.py`) | its caches, in a fixed order | released by whichever caller caught the error |

The week of 2026-12-08 showed the gaps (#112 has the readings). The S3
journey's save and deferred open failed on small requests with free room
inside the gc heap: the heap's free bytes lay in holes, PSRAM free sat under
the reserve so the heap could not grow, and WM caches (two hold layers and
the home's retained frame) held the difference. `Workstation.with_room` gives
the caches back and runs the work again, but the next modal makes them again
wherever PSRAM stands, inside the reserve included, so a long session drifts
down: the pause card check failed back to back, and the Code tab ran out after
long sessions. A compiled run's frame scratch took PSRAM's largest block before
native Doom's zone asked for it. On a P4 a run's high-end hold starved its own
AOT load, answered by a retry without the hold. On the C3 a WiFi setting
split the one heap's largest block and was reverted. The P4s' drift allowances
(`tools/perf_drift.py`) were raised twice. Every one of these was fixed at its
own site, and `runtime/` and `device/` carry dozens of MemoryError handlers.

## 2. Decisions

1. **One ledger, in C, in the kernel** (`+native/moy_kernel/moy_mem.h`,
   `+native/moy_kernel/moy_mem.c`), over `moy_kalloc` and `moy_pages`. Every
   PSRAM block of `MOY_MEM_ROW_MIN` (2 KiB, the sites table's line) or more
   is a row of it. THE SHARES' lines become its caps and the split reserve
   becomes its rule for the Python heap (section 4.3); `moy_shares.c` and the
   loan's counter fold into it. The logic of every app, WM and editor stays
   Python (`native/moy_kernel/README.md`): Python asks the ledger, it does not
   keep one.
2. **Two classes.** A *required* row is memory something cannot run without: a
   gc heap area, a compiled run's blocks and window, a native module's memory,
   a Lua game's heap, the media service's buffers, a ring, ELF text, a lane's
   stack, the system and game canvases, a C-owned byte buffer. A *cache* row
   is memory whose loss costs a repaint or a re-read: the glass pool's free
   rows, the WM's hold layers (`ws.held_pages`), the home's retained frame,
   parked window stamps, the overlays' snapshots, the drag backdrop, the
   shelf's covers.
3. **A cache is made only from headroom.** A cache of `n` bytes is made only
   where PSRAM free, less `n`, stays at or above the reserve plus one growth
   step (`MOYBYTE_GC_GROW_MAX`), and the largest free block after it is still
   a step. Otherwise it is refused and the holder draws without it. A cache is
   never made inside the reserve, so caches cannot crowd out the heap's growth
   and a session cannot drift down through them.
4. **One eviction path.** When a required take would fail, the ledger gives
   back caches by their declared priority, one at a time, until the take fits
   or no cache is left, then answers. The order is one table in `moy_mem.h`;
   it is the WM's order today with the pool first and the covers last:
   the pool's free rows, the drag backdrop, the overlays' snapshots, parked
   stamps oldest first, held pages, the home's retained frame, covers. This
   replaces every per-site retry (section 6).
5. **Big byte buffers leave the gc heap.** A byte buffer of `MOY_MEM_GC_BIG`
   (8 KiB) or more that the shell keeps (a sprite sheet, a map's cells, a
   pixel buffer, a page copy, the PICO-8 machine's memory) is a required
   ledger row in C, reached from Python as a memoryview; the code that fills
   and reads it stays Python. A collect cannot place a big request among a
   long session's holes, and that request is what forces a growth. A gc patch
   counts big gc allocations, and a check fails one on the shell's paths
   (section 7).
6. **Errors say their fix.** A refused required take raises MemoryError
   naming the row, the bytes, PSRAM's free and largest, and what was given
   back. Nothing degrades silently: `moybuf`'s gc-heap fallback and the
   glass's HEAP-origin buffers go.
7. **No fixed arena for the Python heap** (section 9 argues it): the heap
   keeps growing in areas, and its areas become ledger rows.

## 3. Per board

| boards | PSRAM | the ledger there |
|---|---|---|
| `tdeck`, `guition_s3`, `cores3` | 8 MB shared by the heap and the C side; the VM stop exists | the full design: reserve and loan, caches, eviction, the PROCS need before a run |
| `p4`, `guition_p4`, `elecrow_p4` | 32 MB; no split reserve (each `build.sh` declines it); no VM stop | the same rows and rules; the heap's reserve is the board's PROCS row, what its desk keeps free beside the heap's room to grow |
| `c3_zero` | none: one internal heap; the Python heap is one block that never grows | the same API over the internal heap (`MOY_KMEM_PSRAM` serves it, `moy_platform.h`); no caches; rows marked lasting are refused after the host's start is sealed (section 4.4) |
| `xiao_zero` | 8 MB; headless, no shares line | rows counted, no caches, the lasting rule as on the C3 |
| host, browser | none | the same C with fake heap ops; a test stands in for a board's line and its heap size, as `moy_share_use` and `tests/test_moy_pages.py` do |

## 4. The ledger

### 4.1 A row

A row is a block, its bytes, its row kind (HEAP, PROCS, MEDIA, RINGS, ELF,
LANES, GLASS, BUFS, CACHE), its class, a cache's priority and pin count, and a
cache's drop function, which its owner gives (the glass's marks its buffer
row lost). The table lives in the kernel's PSRAM, sized at boot; a full table
is a loud error. PSRAM in blocks under `MOY_MEM_ROW_MIN`, and ESP-IDF's,
lwIP's and the kernel pool's own blocks, belong to no row: they are what the
reserve keeps room for.

### 4.2 The C face

```c
void *moy_mem_take(uint8_t row, size_t n, unsigned kmem_flags);  // required; NULL: moy_mem_why()
void *moy_mem_cache(uint8_t kind, size_t n, unsigned kmem_flags,
                    void (*drop)(void *ctx), void *ctx);         // NULL: no headroom
void moy_mem_give(void *p);
void moy_mem_pin(void *p);      // a pinned cache is never dropped
void moy_mem_unpin(void *p);
int moy_mem_need(uint8_t row, size_t total, size_t block);       // a run's fit: drops caches until it fits
size_t moy_mem_heap_room(size_t want);                           // the gc's growth ask (4.3)
const char *moy_mem_why(void);  // the last refusal, with its fix
void moy_mem_stats(moy_mem_stats_t *out);  // per row held and capped, caches by kind, drops, refusals
```

`moy_mem_take` and `moy_mem_cache` place through `moy_kalloc`'s flags, and a
block of `MOY_PAGES_MIN` or more is pages, as today. A row's cap is checked in
the same call that allocates, so a take and its count cannot part (today
`moy_media.c`, `moy_input.c` and the timed lanes take a share, allocate, and
give it back on failure by hand).

Caches are dropped only by a caller that holds the VM's lock: the gc's growth
and a take made from Python. A C task with no VM (a compiled run's thread, a
native module's task, the flush feeder) never drops one: its need is declared
on the VM's task first, through `moy_mem_need` (section 5's PROCS row). A
cache is pinned while anything reads or writes its bytes: the glass pins a
cache row it resolves for a verb until the verb returns, a present pins the
rows it reads until its fence, and Python reaches a cache's bytes only
inside its pin (4.4).

### 4.3 The Python heap

The gc patch (`+tools/patch_gc_ledger.py`, replacing
`moybyte_patch_gc_split_reserve`) points the port's two hooks at the ledger:
`gc_get_max_new_split` answers `moy_mem_heap_room(needed)`, and an area is
taken and given as a HEAP row (`MP_PLAT_ALLOC_HEAP` and its free).
`moy_mem_heap_room` allows a growth while PSRAM free less the growth stays at
the reserve; short of that it drops caches first. The reserve is the ledger's
and stays configuration: `MOYBYTE_GC_SPLIT_KEEP` at the desk,
`MOYBYTE_GC_SPLIT_LENT` while a PROCS row is held by any tier (today only a
compiled session lends it); a board that declines the reserve (the P4s) keeps
its PROCS row's room instead. The growth step (`moybyte_patch_gc_grow_step`)
and the lent areas' tail cut (`moybyte_patch_gc_shrink_tail`) stay as they
are.

### 4.4 The Python face

The kernel's face (`native/moy_kernel/face.json`) gains `moy_mem`:

- `moy_mem.buf(n, row)`: a required C-owned buffer as a memoryview, freed by
  `moy_mem.free(view)`. It replaces `moybuf.alloc` and `moybuf.take`.
- `moy_mem.cache(n, kind)` and `canvas.new_cache(w, h, kind)`: a cache
  buffer or layer, or None where there is no headroom. Its bytes are
  reachable only inside `with c.pin():`; outside, a layer draws into
  nothing, as a released layer does, and a buffer has no view. `c.lost` is
  true once the ledger dropped it, and its holder makes it again from the
  source. A write outside the pin raises, naming `pin()`.
- `moy_mem.need(total, block)`: the Player's fit check, dropping caches.
- `moy_mem.stats()`: what the census, the drift checks and the suites read.
- `moy_mem.big()`: the big gc allocations counted since the last call (7).
- `moy_mem.lasting(row, n)` and `moy_mem.seal()`: on the Zeros a block that
  lives for good is taken before the host's start seals the ledger, and one
  asked after it is refused (`.claude/rules/boards.md`, the C3 paragraph).

## 5. How each holder moves

| holder | today | in the ledger |
|---|---|---|
| gc heap areas | `MP_PLAT_ALLOC_HEAP` under the split reserve | HEAP rows (4.3) |
| a compiled run's blocks, window and frame scratch | `moy_kmem_high_hold`, the loan, a high glass buffer made before the run | PROCS rows; the whole need, scratch and load included, through `moy_mem_need` on the VM's task before the hold |
| a native module's memory and stack | `heap_caps_aligned_alloc` in `native/moy_elf/moy_os.c` and `moy_os_proc.c` | PROCS rows (ELF for its text) |
| a Lua game's heap chunks | `heap_caps_aligned_alloc` in `native/moycore/moycore_lua.c` | PROCS rows, one per chunk |
| the media service, rings, lanes | `moy_share_take` beside `moy_kalloc` | MEDIA, RINGS, LANES takes |
| the code area | flash, mapped in place (`native/moy_store/code_area.md`) | no row: it is not PSRAM; a module the area does not hold is read into a PROCS row |
| the system and game canvases, paint buffers, scan buffers | glass rows and `moy_alloc.malloc_dma` | GLASS rows |
| WM hold layers, retained frame, stamps, snapshots, backdrop | glass layers, released by `release_cache` | caches, through `new_cache` |
| the shelf's covers | `moybuf` payloads, each decoded into a gc `bytearray` and copied out (`runtime/shell/cover_cache.py`) | caches through `moy_mem.cache`, decoded in place |
| the glass pool | free BUF rows, evicted on NOMEM | the first caches dropped |
| sprite sheets, map cells, Paint pages, the PICO-8 machine | `bytearray` on the gc heap (`runtime/carts/editors_sheet.py`, `runtime/toolkit/paint_doc.py`, `device/moycore_glue.py`) | BUFS rows through `moy_mem.buf` |

Moving a site means deleting its own accounting: the take is the count.

## 6. What it deletes

- `Workstation.with_room` and its callers (`runtime/shell/console.py`,
  `console_home.py`, `console_saves.py`, `runtime/editors/project_store.py`,
  `runtime/editors/block_editor_ui.py`): growth drops caches itself.
- `desktop_spine.console_frame`'s MemoryError release (`device/desktop_spine.py`).
- `release_cache` in both WMs, `WindowedWM._mint`'s release loop, the
  Player's fit-check release loop (`runtime/run/player.py`), and
  `release_retained` and `release_held` as release verbs.
- `sess_open`'s retry without the hold (`native/moy_wasm/modmoy_wasm.c`) and
  `glass_buf`'s retry without the high hold (`native/moy_glass/modmoy_glass.c`).
- The glass's own NOMEM eviction (`native/moy_glass/moy_glass.c`).
- `moybuf`'s `bytearray` fallback and the p8 buffers' gc-heap pair.
- THE LOAN's counter, `moy_shares.c`'s separate count, and the take, allocate,
  give-on-failure pattern in the media service, the input rings and the lanes.
- The MemoryError handlers that make a cache and fall back to drawing without
  it (`runtime/wm/wm_overlays.py`, `runtime/wm/wm_paint.py`,
  `runtime/shell/screens.py`, `runtime/system/wallpaper.py`): `new_cache`
  answers None, which is the same branch without an exception.

What stays: a handler that turns a refused required take into a verdict the
person sees (the Editor's "too large" on open, a compile check that answers
"not now" in the idle autosave, the fit notice). A refusal is a real answer
once the caches are gone.

## 7. The guards

A mechanism promoted into one body needs a test, or it rots.

- `+tests/test_mem_ledger.py` compiles `moy_mem.c` on the host over a fake
  heap of each board's line, as `tests/test_shares.py` does: a cache is
  refused inside the reserve plus one step; a required take drops caches in
  the table's order and no further than it needs; a pinned cache is never
  dropped; a take from a task without the VM drops nothing; a row's cap and
  its count cannot part; a refusal's text names the row, the bytes and the
  fix; on the C3's line a lasting take after the seal is refused.
- `+tests/test_big_alloc.py` runs the shell's paths (a frame, a modal open
  and closed, the pause card, an Editor tab switch, a save, Paint open) on
  the boards' model of desktop MicroPython (`tests/unix_mp.py`), which takes
  the gc patch's counter too, and fails a gc allocation of `MOY_MEM_GC_BIG`
  or more on them. Its allowance list names each exception and why (the
  source text a compile reads is one Python string).
- A source check fails a `MemoryError` handler in `runtime/` or `device/`
  that is not on its list of verdict sites, and a direct `heap_caps_*alloc`
  of PSRAM in `native/` outside `moy_kmem.c`, `moy_mem.c` and `moy_pages`.
- The journey (`tests/test_first_ten_minutes.py`) runs with the caches
  forced full, so a save and a deferred open meet a held reserve.

The on-glass memory checks gate every phase on each board the phase touches:
`test_perf_memory_cycle` (each runtime opened and closed returns the heaps,
the buffer registry and the code area), `test_perf_start_probe` (the idle
desk's heaps against the board's history), `test_perf_drift_gc_heap` and
`test_perf_drift_internal_sram` (a session's end against its start, under
`tools/perf_drift.py`'s allowances, which this work tightens and never
raises), `test_wasi_commands_run_in_the_shell`, the radio's and the USB
host's starts under a grown Lua heap (`tests/glass/test_sram.py`),
`test_compiled_code_runs_in_place_from_the_code_area`, and
`test_the_pause_menu_holds_the_heap` (`tests/glass/test_carts.py`), which
reads the card's caches from `moy_mem.stats()` instead of PSRAM free.

## 8. Phases

Each lands green on its own, host suite and the gating checks above.

1. **The ledger beside what exists.** `moy_mem.c` with THE SHARES' lines
   folded in, its host test, and `moy_mem.stats()`; every `moy_share_take`
   site becomes a take. No behaviour moves but the takes' counting.
2. **The heap's rows.** The gc patch over the ledger (4.3), the reserve and
   its loan in the ledger, the loan for every PROCS holder.
3. **Caches.** `new_cache`, pins and drops in the glass; the WM's caches,
   the pool and the covers move to it; `with_room`, `console_frame`'s release,
   `release_cache`, `_mint`'s loop, the fit check's loop and the glass's
   NOMEM eviction go in the same phase, since each is the other half of one.
4. **Runs.** `moy_mem_need` before a compiled, native or Lua run; their blocks
   as PROCS rows; the hold and the frame scratch inside the need; the two
   retries without the hold go.
5. **Big buffers.** `moy_mem.buf`, the counter patch and its check; sheets,
   cells, Paint, the PICO-8 pair and `moybuf` move; the source check of
   handlers and direct `heap_caps` calls lands last, once its lists are short.
6. **The Zeros.** The lasting rows and the seal on the C3 and the XIAO.

## 9. Open: a fixed region for the Python heap

**For.** One contiguous region made at boot keeps C blocks out of the heap
and the heap out of C's way: no reserve arithmetic, no area that one
survivor keeps among C blocks, and a VM stop gives back one block whole. The
C3 already lives this way, by necessity.

**Against.** A fixed region is sized for the heap's peak (the Editor's
compile, the first-run scan) for the whole session, and on an 8 MB S3 that
is PSRAM a compiled game with the VM up cannot have; the loan exists because
the heap's room must move both ways. It does not touch the failure that
started this: the journey's requests failed on holes inside the gc heap and
on caches holding PSRAM, not on C blocks inside the heap. Big C blocks are
already pages (`native/moy_pages/moy_pages.h`), which no amount of
interleaving fragments. Raising the reserve, the cheap form of the same
idea, was declined on 2026-09-26 (#158).

**Recommendation.** Keep the areas, as ledger rows, and take the cheap half
of the region's benefit: after phase 5, spike gc areas taken as page blocks,
so a growth needs PSRAM free and not a contiguous block. Revisit a fixed
region only if `test_perf_drift_gc_heap` still fails on areas pinned among C
blocks once caches and big buffers are the ledger's.

Left open with it: whether a dropped page in the middle of an area should be
unmapped as well; whether the shares' kill threshold
(`moy_share_kill_below`) should read the ledger's rows once a background
process holds memory outside the VM's heap; and the order of the cover cache
against the home's retained frame, which the first sessions under phase 3
decide.
