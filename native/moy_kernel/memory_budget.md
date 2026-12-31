# One owner for PSRAM (2026-12)

**Decided (owner, 2026-12-13): PSRAM has one owner, a ledger in the kernel,
on every board that shares it between the Python heap and the C side.** It
reverses the 2026-09-27 decision not to build an interim memory mechanism
(`native/moy_kernel/README.md`, Decisions): that decision held that the VM
stop undoes such work, which is true only while a compiled game runs in front.
The shell, the Editor and every app run with the VM up, and the P4s have no
stop at all (`MOY_PLAY_KEEP_LEVER`, `native/moy_play/moy_play.h`). This
document is the design; #386 holds the readings and the phases' state.
How long each `moy_kalloc` block lives, and where that sends it, is
`native/moy_kernel/memory_lifetimes_2026-12.md` (#456).

## 1. The problem

PSRAM has many accountants and no owner. Each keeps part of the picture and
answers a shortage its own way:

| accountant | what it knows | its answer to a shortage |
|---|---|---|
| the split reserve (`moybyte_patch_gc_split_reserve`, `tools/esp32_build_lib.sh`) and its loan (`native/moy_wasm/modmoy_wasm.c`, THE LOAN) | PSRAM free and the largest block against a figure a boolean lowers | the heap does not grow; Python raises MemoryError |
| THE SHARES (`native/moy_play/moy_play.h`, `native/moy_play/moy_shares.c`) | a cap and a count per kind, lockless, VM task only | the taker refuses; the count is kept apart from the allocation |
| the glass's buffer table (`native/moy_glass/moy_buf.h`) | every off-heap pixel buffer, its role, owner and liveness, and the pool | the pool is evicted and the allocation tried once more; then a gc-heap buffer |
| `moy_kmem` (`native/moy_kernel/moy_kmem.h`) | placement, the sites table of large blocks | NULL |
| the `moybuf` registry (`native/moy_alloc/`, the Python `moybuf` over it until phase 3) | Python's off-heap payloads | a `bytearray` on the gc heap instead |
| the WMs (`release_cache` in `runtime/wm/wm.py` and `runtime/wm/wm_windowed.py`) | their caches, in a fixed order | released by whichever caller caught the error |

The week of 2026-12-08 showed the gaps (#386 has the readings). The S3
journey's save and deferred open failed on small requests with free room
inside the gc heap: its free bytes lay in holes, PSRAM free sat under the
reserve so the heap could not grow, and WM caches (two hold layers and the
home's retained frame) held the difference. `Workstation.with_room` gives the
caches back and runs the work again, but the next modal makes them again
wherever PSRAM stands, inside the reserve included, so a long session drifts
down: the pause card check failed back to back, and the Code tab ran out after
long sessions. A compiled run's frame scratch took PSRAM's largest block before
native Doom's zone asked for it. On a P4 a run's high-end hold starved its own
AOT load, answered by a retry without the hold. The P4s' drift allowances
(`tools/perf_drift.py`) were raised twice. Each was fixed at its own site, and
`runtime/` and `device/` carry dozens of MemoryError handlers. (The C3's
failure of the same week, an ESP-IDF setting that split its one heap, is
outside any ledger: section 3.)

## 2. Decisions

1. **One ledger, folded from what exists** (`native/moy_kernel/moy_mem.h`:
   the portable ledger `moy_mem.c` over a heap's operations, which
   `moy_kmem.c` gives a board and `moy_mem_host.c` the host and the browser).
   `moy_kalloc`'s sites table is the ledger's block table, and every PSRAM
   block of `MOY_MEM_ROW_MIN` (4 KiB) or more is an entry of it, so nothing
   bypasses it. The kernel's region (`native/moy_kernel/moy_kmem.h`, THE
   REGION) is one such entry: the blocks it gives are its own, not the
   table's, so a residue census (`moy_kernel.kalloc_sites(2)`) reads PSRAM
   outside it. The glass's cache and pool rows are
   its view of ledger entries, THE SHARES' lines are its caps, and the split
   reserve is its rule for the heap. Section 4.5 lists what each loses. Every
   app, WM and editor stays Python (`native/moy_kernel/README.md`): Python asks
   the ledger, it does not keep one.
2. **Two classes.** A *required* row is memory something cannot run without: a
   gc heap area, a run (its blocks, window, frame scratch and load), a native
   module's memory, a Lua heap, the media service, a ring, ELF text, a lane's
   stack, the system and game canvases, the compositors' buffers, a C-owned
   byte buffer. A *cache* row is memory whose loss costs a repaint or a
   re-read. One table in `moy_mem.h` gives every glass role its class
   (section 4.4).
3. **A cache is made only from headroom.** A cache of `n` bytes is made only
   where PSRAM free, less `n`, stays at or above the reserve plus one growth
   step (`MOYBYTE_GC_GROW_MAX`). Within two steps of that line the largest
   free block must also stay a step; further from it the block is not asked,
   since asking walks the heap with interrupts off. A refused cache is a
   cache that is not live (4.3), and its holder draws without it. Caches
   cannot crowd out the heap's growth, so a session cannot drift down
   through them.
4. **One eviction path.** When a required take would fail, the ledger drops
   caches in a declared order until the allocation succeeds, and the
   allocation attempt is the fit test. It stops when the caches left cannot
   help: when they hold less than the shortfall, or when only contiguity is
   short and every cache left is pages, whose drop gives back scattered runs.
   This replaces every per-site retry (section 6).
5. **Only the VM's task drops**, by task identity, with or without a VM on it
   (the kernel's frames during a stop and the VM's restart run on that task).
   A take on any other task never drops: a run reserves its need first (6),
   and a shortfall nobody declared is posted to the VM's task (4.2). A
   service that runs short has priority over a compiled game's frame (owner,
   2026-12-13): with the VM's task blocked in that frame, its post waits for
   the frame to return and is served before the next, and an uncommon
   one-frame stutter is the price. The drops stay the VM's task's: the
   glass's buffer table, which a cache's drop edits, has no lock because
   only that task touches it.
6. **A run's need is a reservation.** `moy_mem_need` drops caches until the
   need fits, then holds it as the run's row: the run's takes draw it down,
   and what is left goes back once its load is answered, since the blocks a
   runtime makes past the ledger (WAMR's own) draw nothing down; the row
   reserves until the run's end. While it stands, neither the heap nor a
   cache may grow into it.
7. **The reserve is the desk's figure plus what a declared run has still to
   take** (section 4.2). No holder lends it; the boolean loan goes.
8. **Big byte buffers leave the gc heap,** after the heap's areas are pages
   (section 9). A `bytes`, `bytearray` or `array` of `MOY_MEM_GC_BIG` (8 KiB)
   or more that the shell keeps (a sprite sheet, a map's cells, Paint's
   temporaries, a cover's decode, the PICO-8 machine's memory) is a required
   ledger row reached as a memoryview; the code that fills and reads it stays
   Python.
9. **Nothing degrades silently.** A refused required take raises MemoryError
   naming the row, the bytes, PSRAM's free and largest, what was dropped and
   the fix. `moybuf`'s gc-heap fallback and the glass's HEAP-origin buffers
   go: their callers get that error once the caches are gone, and the
   launch's verdict says it (section 6). The PICO-8 pair's slower port stays
   (owner, 2026-12-14: "lets keep it"): a refused pair runs it and says so on
   the console's log, which is not silent. Cache
   refusals and drops are gated pass metrics (section 7).
10. **No fixed region for the Python heap** (section 9).

## 3. Per board

| boards | PSRAM | the ledger there |
|---|---|---|
| `tdeck`, `guition_s3`, `cores3` | 8 MB shared by the heap and the C side; the VM stop exists | the whole design |
| `p4`, `guition_p4`, `elecrow_p4` | 32 MB; no VM stop | the whole design; no desk reserve (section 4.2), so a growth's room is what PSRAM has until a run reserves |
| `xiao_zero` | 8 MB; headless, no shares line, no WM | rows counted, no caches, no reserve rule |
| `c3_zero` | none: one internal heap | an ABSENCE: no table (`moy_kmem.h`), no caches, no rows but the standing ones (static, never a heap block); a take and a give pass to the heap uncounted. Its mechanism stays `zero_host.LASTING` and `tests/test_zero_heap.py`; an ESP-IDF block that splits its heap is no ledger's |
| host, browser | none | the same C over fake heap ops; a test stands in for a board's line and its heap, as `moy_share_use` and `tests/test_moy_pages.py` do |

## 4. The ledger

### 4.1 Rows and blocks

A **row** is an owner: the heap, a run, a service, the media service, a
lane, the glass's kernel buffers, a cache. It holds its kind (HEAP, PROCS,
MEDIA, RINGS, ELF, LANES, GLASS, BUFS, KERNEL, CACHE, UI), its class, its bytes,
what it is charged beyond its blocks (a pthread stack, a declared figure),
and for a run its reservation. Each kind has a standing row, made with the
ledger (`moy_mem_kind_row`); a run or a service makes its own and ends it
once it holds nothing. Required rows aggregate: a Lua heap's chunks or a
run's blocks add bytes to one row. A cache row is one block, with its order,
its hold count and its owner's drop function.

A **block** is a table entry: address, bytes, row, the caller's return
address. The table is an open-addressed hash on the address, so a give is
O(1); it is sized at boot for PSRAM's size over `MOY_MEM_ROW_MIN`, plus
`MOY_MEM_TABLE_EXTRA` entries for `moy_kalloc`'s internal blocks (the
`sram` census's sites) and takes under that size, so it cannot fill while
PSRAM has room, and its high-water mark is a stat. A take is booked whatever
its size, and a `moy_kalloc` PSRAM block of `MOY_MEM_ROW_MIN` or more is the
KERNEL row's, but for the UI engine's, which it moves to the UI row
(`native/moy_uitree/moy_uitree.c`, the engine's memory), charging it with its
smaller ones (which may lie in the kernel's small-block pool, itself one
KERNEL block). The UI kind has no cap: it is counted, and `moy_uitree.mem()[3]`
is the most it held since the boot. Every other smaller `moy_kalloc` block, and
ESP-IDF's and lwIP's own, belong to no row: the reserve keeps room for them.

### 4.2 The C face

```c
uint32_t moy_mem_row(uint8_t kind, const char *tag);              // an owner; 0 refused
uint32_t moy_mem_kind_row(uint8_t kind);                          // the kind's standing row
int moy_mem_end(uint32_t row);                                    // refused while it holds bytes
void *moy_mem_take(uint32_t row, size_t n, size_t align, unsigned kmem_flags);
void *moy_mem_resize(void *p, size_t n);                          // in place, or NULL
int moy_mem_give(void *p);                                        // its row from the table
int moy_mem_charge(uint32_t row, size_t n);                       // bytes beyond its blocks
void moy_mem_uncharge(uint32_t row, size_t n);
int moy_mem_book(uint32_t row, void *p, size_t n, uint32_t ra);   // moy_kalloc's, moy_pages'
uint32_t moy_mem_unbook(void *p);
int moy_mem_move(void *p, uint32_t row);                          // a pooled buffer lent again
void *moy_mem_cache(uint8_t order, size_t n, unsigned kmem_flags,
                    void (*drop)(void *ctx), void *ctx);          // NULL: no headroom
int moy_mem_cache_of(void *p, uint8_t order, void (*drop)(void *ctx), void *ctx);
int moy_mem_uncache(void *p, uint32_t row);                       // a cache made required again
void moy_mem_hold(void *cache);                                   // a held cache is never dropped
void moy_mem_unhold(void *cache);
uint32_t moy_mem_epoch(void);                                     // moved by every drop
bool moy_mem_room(size_t total, size_t block);                    // the drops a fit check asks
bool moy_mem_drop(size_t total, bool pages);                      // one of them, for a fit that reads its own room
void moy_mem_chaos(int mode);                                     // the guards (7)
void moy_mem_vm(void);                                            // the task that drops (2.5)
int moy_mem_need(uint32_t row, size_t total, size_t block);       // the reservation (2.6); 0: met
void moy_mem_need_end(uint32_t row);                              // the run is over
bool moy_mem_post(size_t total, size_t block);                    // the shortfall (4.2)
bool moy_mem_post_pages(size_t total);                            // the same, in whole pages
void moy_mem_poster(bool (*post)(void (*fn)(void *), void *));    // the kernel's way to the VM
void *moy_mem_heap_grow(size_t needed, size_t want, size_t *got); // the gc's growth (4.2)
const char *moy_mem_why(void);  // the last refusal, with its fix
void moy_mem_stats(moy_mem_stats_t *out);
```

**The lock.** One FreeRTOS mutex, a leaf: nothing else is taken while it is
held and nothing allocates under it. A take checks and reserves its bytes in
its row under the lock, allocates outside it, and commits or undoes them
under it. Drops are chosen under the lock and run after it is released. A
drop function is C, allocates nothing and takes no lock: it marks its owner's
row not live and neuters its views, and the ledger frees the block. Takes,
gives and drops never run from an ISR or a timer callback; an ISR's ring is
internal and made at start. A drop of a glass row fences the compositor
first (every fence is a synchronous wait on the calling task), so no present
reads freed bytes and no present pins anything.

**The shortfall.** A take on another task drops nothing. Growth nobody
declared (a compiled run's `memory.grow` past its reservation and the memory
of a run that declares none, `native/moy_wasm/moy_wasm_mem.c`; a Lua chunk
or big block, `native/moycore/moycore_lua.c`, on a service's own task as on
the VM's) asks `moy_mem_post` when the heap refuses it, then tries once
more; a memory made of pages asks `moy_mem_post_pages`, whose room is the
whole pages the free blocks hold, fewer than their bytes where the heap is
in pieces. On the VM's task the drops are made in place; elsewhere the shortfall
goes to the VM's task through the poster the kernel gives the ledger at the
VM task's start (`moy_kernel.c`): a compiled run's thread through its
session's `vm_fn` handshake, and `moy_vmq`'s hop for the rest, which the VM's
task serves before its next frame. While the VM's task is blocked in another
session's call (a compiled game's frame, which nothing else can reach:
`moy_wasm_on_vm`'s -2), the poster waits for that call to return and then
hops (`moy_wasm_vm_wait`). It holds nothing while it waits, and the wait is
bounded by the runaway watch's longest budget and a poll either side
(`native/moy_play/moy_play.h`), which ends a stuck frame; a frame that waits
on the posting service itself ends the wait at that bound, as does a post
from one of that session's lanes at once, since its frame waits on the lane.
With no way to the VM's task, or past the bound, the post is refused with its
reason. A native module's maps post nothing: its frame can
hold the VM's task.

**The heap.** The gc patch (`tools/patch_gc_ledger.py`, which replaces
`moybyte_patch_gc_split_reserve` on every board with PSRAM) keeps
`gc_get_max_new_split` a pure query (`moy_mem_heap_room`: the smaller of the
largest free block and free less the reserve), since `gc_info` and
`gc.mem_free()` call it under the gc mutex. The growth happens in
`gc_try_add_heap`, which runs after `GC_EXIT`: it calls
`moy_mem_heap_grow(needed, step, &got)`, which takes as much of the growth
step as the reserve leaves, as pages (section 9), then one block of PSRAM's
largest, then `needed` alone, and refuses a growth that cannot have `needed`
instead of adding an area that cannot hold the request. The drops join it
there, on the VM's task: a growth the reserve or PSRAM refuses drops caches
and asks again. An area is a HEAP row's block, taken and given
through `MP_PLAT_ALLOC_HEAP` and its free; the lent areas' tail cut
(`moybyte_patch_gc_shrink_tail`) goes through `moy_mem_resize`, which cuts
pages where they stand (`moy_pages_cut`) and trims a heap block in place. The
VM's restart takes its first area the same way, so it can drop the pool
before `moy_kernel_recovery(MOY_WHY_HEAP)`.

**The reserve.** It is the board's desk figure (`MOYBYTE_GC_SPLIT_KEEP`)
while no run holds a reservation, and `MOYBYTE_GC_SPLIT_LENT` plus what the
runs' reservations have still to take while one does. A service declares no
need and never lowers it. The other candidate, a reserve derived from the
shares' unheld caps plus a floor, was rejected: PROCS is admission
arithmetic that counts a Python world living in the VM heap
(`runtime/run/player_fit.py`), so it would count that twice; on a P4 at an
empty desk it is the whole PROCS cap; and on an S3 desk it is larger than
today's reserve, tightening the heap exactly where the failures were.
Each board's two figures are its `mpconfigboard.h`'s, which the kernel
hands the ledger at boot (`moy_mem_heap_reserve`); the P4s keep no desk
reserve (decided 2026-12-13), so their reserve is their runs' reservations
alone. The run in front reserves on the PROCS row. On
a board with the VM stop the kernel's verdict that a cart fits counts what the
run takes ahead of its load too, the audio session and the frame's scratch
(two bytes a pixel, or one for a module that imports no `blit565`), and reserves it with the footprint as it is given
(`moy_play_stop_hold`), so the heap cannot grow into it before the load, and the run's end gives it back however far the run got; a
load that finds no room all the same has the verdict asked again
(`moy_play_stop_again`) and plays with the VM down. The Player asks
`moy_mem.need` with the load's footprint before a compiled or native cart
loads (`runtime/run/player.py`: a compiled cart's is the footprint its fit
check reads, `moy_wasm_footprint.h`; a native module's its own sizes from the
file, `runtime/run/elf_run.py`), meets it once the load is answered and ends
it at the run's end; the VM's end ends it too, since the run's Player goes
with the VM (`moy_kernel.c`). A Lua cart reserves nothing: its chunks are
undeclared growth, and a Python cart's is the heap's growth rule. A service
on the Zeros keeps its `service_kib`.

**The S3s' desk figure is 1 MB, their lent figure too (decided 2026-12-15,
`ffacf74fa`; #320 has the readings).** Each size from 3 MB down to none was
measured on the T-Deck and the CoreS3 over Doom, Jet Teapot, the Editor with
Paint and Notes, Moy Mesh beside music, the switching check and the memory
checks. At the desk the heap never reached the reserve at any size, so 3 MB
guarded nothing those reach; while a compiled cart plays in the kernel's
front no run's reservation stands, so the desk figure is the reserve then,
and at 3 MB the console's heap could not grow beside Doom. None was not taken:
the reserve is the one floor for what the C side grows past its declared
needs (a Lua cart's VM, a service's state, the media's blocks), which no
reservation covers. A gc heap that gives pages back stays declined (section
9): the heap the session grew held one area over the desk's, which a VM stop
gives back.

### 4.3 The Python face

The kernel's face (`native/moy_kernel/face.json`) gains `moy_mem`:

- `moy_mem.buf(n)`: a required buffer, a `moy_mem.Buf` handle on a zeroed
  block of the VM's BUFS row, one heap block where PSRAM has one and pages
  where only the window has room (`MOY_KMEM_SPILL`). The handle owns the
  block: it is made with a finaliser, so the block goes back when the
  collector frees the last reference, with no explicit free and no view to
  outlive it (it reads and writes as a fixed-length bytearray, a slice read
  being a copy). A finaliser runs at a collection, so a dropped buffer holds
  PSRAM until the next one; a refused take collects once and asks again
  before it raises. `moy_mem.free(buf)` gives the block back now, for an
  owner that wants it back now, and the handle is dead after (a read raises
  naming the fix); the VM's end gives back whatever its sweep left
  (`moy_mem_give_row`). `moy_mem.bufs()` lists them for the memory census.
  It replaced `moybuf.alloc` and `moybuf.take`, with no gc-heap fallback.
- `canvas.new_cache(w, h, order)` and `moy_mem.cache(n, order)`: always an
  object, with one flag, `live`, which is false when it was refused or has
  been dropped. The drop neuters its views as a released layer's are, so a
  kept view cannot reach freed bytes: a draw into or from a canvas cache
  that is not live draws nothing, a C verb handed a `moy_mem.cache` that is
  not live gets no bytes, and an index into one raises MemoryError naming
  its fix (make it again). Its holder tests `live` and draws without it or
  makes it again, and the drop's epoch repaints whatever a frame drew while
  it went. A C verb reads a cache's bytes after its last gc allocation, so
  no drop lands inside one; no Python pin exists.
  A dropped canvas cache draws nothing rather than raising MemoryError
  (2026-12-13): a raise would need a handler at every reader of every cache
  (the ratchet counts them down), where a draw of nothing costs one frame
  that the moved epoch repaints whole. The guard is the chaos goldens
  (`tests/test_shell_goldens.py`, `test_the_goldens_hold_under_the_chaos_lever`):
  every shell surface, with every unheld cache dropped at each take or every
  cache refused (against a reference whose covers alone are refused: a
  cover is content), draws the same pixels as with its caches, so a frame that
  showed a dropped cache's nothing, or a cache's stale pixels, fails it.
- `layer.keep(order)` makes a layer a cache where it stands (a parked
  window's stamp; no headroom is asked of what exists), and `keep(-1)`
  makes it required again, false where it was dropped meanwhile.
- `c.hold()` keeps a cache from the drops until `c.unhold()`, frames at a
  time (a drag, a resize, a live modal); `with c.hold():` for a block.
- `moy_mem.epoch()`: bumped by every drop; the frame gate reads a moved epoch
  as dirty, as it reads the kernel's (`moy_glass_kernel_epoch`), and the WM
  forgets every capture taken before it.
- `moy_mem.room(total, block)`: the drops a load's own takes would make, made
  before it, for an admission's fit check. A fit check that reads its own
  room (a compiled load's usable PSRAM, which counts whole pages) drops one
  cache a step with `moy_mem_drop` until it fits: the kernel's VM-stop
  verdict (native/moy_play/moy_play_stop.c) and the Player's refit after its
  reservation (`moy_wasm.fit(..., room=True)`), so a session's caches never
  stop the VM or refuse a cart that fits once they are gone (#389).
- `moy_mem.need(total, block)`: the run in front reserves its need on the
  PROCS row (4.2), false with the reason in `moy_mem.why()`; `need(0, 0)`
  once its load is answered, `moy_mem.need_end()` at its end.
- `moy_mem.stats()` (its `posts`, `reserved` and `runs` among them, and
  the `reserve` and growth `step` a cache leaves above it),
  `moy_mem.chaos(mode)` (7).

### 4.4 Classes and the drop order

| glass role (`moy_buf.h`) | class |
|---|---|
| LAYER | required; a cache when made by `new_cache` |
| BAKE | required for a run's picture; a cache for the wallpaper's |
| SCRATCH | required; a run's frame scratch is inside its reservation |
| CACHE | cache; no buffer is made with it (the bar's strip is a LAYER made by `new_cache`, and no map cache exists) |
| PAINT | required |
| POOL | the pool: exempt from the headroom rule up to its bound, so a drifted session keeps it; dropped first, as today's NOMEM eviction does. A layer released past the bound is freed |

The drop order keeps the order the WMs' `release_cache` gave back in before
it (2026-12-13): the pool, parked stamps oldest first, the overlays'
snapshots, the home's retained frame (the band's backdrop and the cards'
faces with it), held pages, the drag backdrop; then what was never given
back before: the bar's strips, the wallpaper's bake, the shelf's covers.
That release's conditions are holds (`WindowedWM.hold_caches`,
`ui_host.Hold`): the snapshots while a popover rides, the backdrop through
a drag or a resize, the frame under a modal while it is up; a screen
slide holds its two frames while it runs. The bar keeps a strip that is no
cache where the ledger refuses one, since the bar draws every frame. The
order is one table in `moy_mem.h`.

**The covers go after the retained frame (decided 2026-12-14).** A dropped
retained frame costs the home one repaint, from covers still decoded. A
dropped cover is decoded again from its file over frames, its card drawn
without it meanwhile, and its landing moves the covers' `gen`, which
the retained frame's keys pin (`runtime/shell/cover_cache.py`), so the band
repaints as well: a cover's drop costs the repaint the frame's does and more.
A cover's picture is also a fraction of the frame's bytes, so a shortfall the
frame's drop meets would take several covers (#386 has the readings).

### 4.5 What the fold deletes

- `moy_kmem.c`'s sites: `s_spill`, the linear scan, the portMUX and the walk
  that drops a row freed past `moy_kfree`; `moy_mem_give` refuses a block it
  has no entry for.
- THE SHARES: `moy_shares.c`'s held counts and `moy_share_take`/`give`; the
  lines stay as caps, and `moy_share_held` (which `moy_share_kill_below` and
  the Player's `given_back` read) answers from the ledger for the refused
  kinds (MEDIA, RINGS, ELF, LANES) only: the standing rows' bookings move
  neither figure before phase 5's reservations.
- `moy_buf.h`: `moy_buf_row_t`'s `cls` and the stats' `kernel_bytes`,
  `cart_bytes` and `evictions`, which the ledger answers (the pixel
  allocator books each buffer under its use, and the pool's eviction is a
  drop); `MOY_ORIGIN_HEAP` and the stats' `heap_rows` and `heap_bytes` go
  with the gc-heap fallback (phase 3). `pool_bytes` stays: it is the pool's
  bound, which the glass keeps.
- THE LOAN: `reserve_loan` and the ledger's `moy_mem_heap_lend` (phase 5).

## 5. How each holder moves

| holder | today | in the ledger |
|---|---|---|
| gc heap areas | `MP_PLAT_ALLOC_HEAP` under the split reserve | HEAP blocks, pages (section 9) |
| a compiled run's blocks, window, frame scratch and AOT load | `moy_kalloc`, the loan, a high glass buffer made before the run | the PROCS row's reservation of the load's footprint (`moy_mem.need`); the frame scratch is made inside the reserved room. The run's blocks are made the plain way: a run cut from the high end of PSRAM's largest free block left the Python heap's areas grown under it mid-heap at its end (the high end went in phase 2 of `native/moy_kernel/memory_lifetimes_2026-12.md`, #456) |
| a native module's memory and stack | `heap_caps_aligned_alloc` (`native/moy_elf/moy_os.c`, `moy_os_proc.c`) | the PROCS row's blocks (`moy_mem_take`), drawing its reservation down; on a P4 its data, stacks and maps, made of pages where no free block holds one (`moy_os_u_take`); its text the ELF loader's |
| a Lua game's heap | `heap_caps_aligned_alloc` chunks (`native/moycore/moycore_lua.c`) | the PROCS row's blocks, the chunks adding bytes; a chunk or big block PSRAM refuses posts its shortfall |
| a Lua service's heap | the same, on its own task | the same, posted from its own task |
| the media service, rings, lanes | the rings take from the RINGS row; the media service's figure and the lanes' pthread stacks (`stack_alloc_caps`, `native/moy_wasm/moy_wasm_thread.c`) are charged to their rows, their blocks `moy_kalloc`'s | takes; a pthread stack moved to a static task over a ledger block |
| the code area | flash, mapped in place (`native/moy_store/code_area.md`) | no row: it is not PSRAM |
| canvases, compositor buffers, scan buffers | glass rows, `moy_alloc.malloc_dma` | GLASS rows |
| a put-aside game's last picture, where a handheld's games draw on one canvas (the panel's buffers, or the Guition S3's beside them) and it adds to its picture (`run_keep`, `device/device_canvas.py`) | none | a GLASS row, LAYER: 153,600 bytes until the game is back or ends, required, since nothing draws it again: caches give way for it, it goes before anything else put aside where a launch finds no room (`Procs.make_room`), and where PSRAM has it only out of the reserve it is not kept and the game goes on from a black one |
| WM hold layers, retained frame, stamps, snapshots, backdrop | glass layers, released by `release_cache` | caches through `new_cache` |
| the shelf's covers | `moy_mem.buf` payloads, decoded in place (`runtime/shell/cover_cache.py`) | caches through `moy_mem.cache` |
| the shell's fonts and icon masks | file copies in PSRAM (`native/moy_gfx/moy_text.c`), sixteen at most | `BOARD` blocks in the kernel's region, no row: the look's, its icon set's and the pointer's from the start and with each look put on (on a P4 desk a note's 15 px face, 11 KB, and the 20 px masks, 15 KB, among them), Editor Junior's 9 KB from its opening |
| sprite sheets, map cells | `moy_mem.buf` handles (`runtime/carts/editors_sheet.py`), given back when the run, the Editor's parts and a desk window's project have all let them go | BUFS rows |
| Paint's pages and the map editor's temporaries | `moy_mem.buf` (`runtime/toolkit/paint_doc.py`, `runtime/editors/editors_paint_map.py`) | BUFS rows |
| the PICO-8 machine | a BUFS pair (`device/moycore_glue.py`, `_p8_pair`) | the run's PROCS row |
| WAMR's own allocations | the vendored platform's `heap_caps` calls; its maps already through `moy_pages` (`native/moy_wasm/moy_wasm_mem.c`'s wraps) | through the fork's platform hook, re-vendored, the copy never edited |

## 6. What it deletes, and what stays

Deleted: `Workstation.with_room` and its callers; `desktop_spine.console_frame`'s
MemoryError release; `release_cache` in both WMs, `WindowedWM._mint`'s loop and
the Player's fit-check loop (`runtime/run/player.py`), which asks
`moy_mem.room` once instead; `sess_open`'s retry
without the hold and `glass_buf`'s (`native/moy_glass/modmoy_glass.c`); the
glass's NOMEM eviction; the take, allocate, give-back-on-failure pattern in
the media service, the input rings, the audio ring and the lanes; the
handlers that make a cache and catch its failure (`runtime/wm/wm_overlays.py`,
`runtime/wm/wm_paint.py`, `runtime/shell/screens.py`,
`runtime/system/wallpaper.py`), which test `live` instead; `moybuf`'s fallback.

Stays, as a verdict once the caches are gone: the Editor's "too large" on
open, the idle autosave's "not now", the fit notice, and `_p8_pair` in
`device/moycore_glue.py`, whose refusal runs the slower port and says so on
the console's log.

When `release_cache` goes, `docs/theme_and_shell_2026-11.md` §8.1
(Memory) is corrected to the drop order and holds in the same commit.

## 7. The guards

A mechanism promoted into one body needs a test, or it rots.

- `tests/test_mem_ledger.py` builds the ledger on the host over a fake heap
  of each board's line: a cache refused inside the reserve plus a step; drops
  in the table's order, no further than needed, never of a held cache, and
  stopping when the rest cannot help; a reservation drawn down and its rest
  given back; a take on another task drops nothing and posts its shortfall;
  no drop runs under the lock, and a drop function allocates nothing; a
  refusal's text names the row, the bytes and the fix.
- `test_a_posted_shortfall_is_served_on_the_vms_task`
  (`tests/glass/test_compiled.py`) takes the shortfall's cross-task path on
  glass through `moy_wasm.post_probe`, a thread of moy_wasm's own: a
  shortfall a cache's drop makes is served on the VM's task, one the caches
  cannot make is refused at once, and one posted while the VM's task is
  blocked in a stuck compiled cart's frame is refused (the -2) rather than
  waited on; then a WASI command's `memory.grow`, with PSRAM filled to its
  last 128 KB beside a cache, runs short on its own thread and succeeds once
  the VM's task dropped the cache.
- **The chaos lever** (`moy_mem.chaos`): one mode drops every unheld cache
  at each growth and take, the other refuses every cache. The pixel goldens
  and the journey (`tests/test_first_ten_minutes.py`) run under both. On
  glass the dev channel's `chaos drop|refuse|off` throws it, and the board
  pass's chaos stage (`tools/board_pass.py`) runs the suite's checks marked
  `chaos` under both modes on every board whose set has `caches`.
- `tests/test_big_alloc.py` runs the shell's paths (home frames, a modal
  open and closed, a game's frames, the pause card, the Editor's tabs, a save,
  Paint open) on the boards' model of desktop MicroPython (`tests/unix_mp.py`),
  whose build takes the counting patch (`tools/patch_gc_big.py`, `gc.big`),
  and fails a `bytes`, `bytearray` or `array` of `MOY_MEM_GC_BIG` or more
  that its `_allowed` does not name with a reason; other big gc allocations
  are metered, not failed.
- **A ratchet, from phase 1** (`tests/test_mem_ratchet.py`): a pinned count
  per file, which only goes down, of MemoryError handlers in `runtime/` and
  `device/` outside the verdict sites, and of PSRAM allocations and frees in
  `native/` outside `moy_kmem.c`, `moy_mem.c` and `moy_pages` (any
  `heap_caps_*` allocation or free, a pthread `stack_alloc_caps`), with the
  vendored trees' reasoned allowances (WAMR's until the fork's hook lands);
  and a pinned count of the C library's `free()` in a native file that takes
  from `moy_kalloc` (Lua's own libc pairs), since such a free leaves the
  block's entry stale.
- **Pass metrics, gated LOWER:** the ledger's refusals, cache refusals,
  drops, strays and stale entries (a booked block freed past `moy_kfree`,
  its address made again) per session from `moy_mem.stats()` (the dev channel's
  `ledger` word, `tools/perf_pass.py`'s `LEDGER_SPEC`, held by
  `test_perf_drift_ledger`), less what a check makes on purpose
  (`perf.forcing` in `tests/glass/perf.py`: the posted-shortfall check's
  probes drop the desk's caches and their own, as many as the session left
  PSRAM short of them; the record keeps them as its `forced`). Beside them as
  information: the growth stall, `gc.grows()` (the time `gc_try_add_heap`
  takes, which phase 2's drops and fences join, in all and the longest) in
  `tools/patch_gc_meters.py`, the block table's high-water mark and the
  bytes the caches hold (`ledger caches`). A
  modal's first frame (`modal open`) and a window drag are timed at the end
  of the drift session, each a `session ` metric `test_perf_drift_felt`
  gates against the board's history. The drift counts the caches as free
  room (`tools/perf_drift.py`). `guition_s3` joins the perf ledger's boards.

The on-glass memory checks gate every phase on each board it touches:
`test_perf_memory_cycle`, `test_perf_start_probe`, `test_perf_drift_gc_heap`
and `test_perf_drift_internal_sram` (under `tools/perf_drift.py`'s
allowances, which this work tightens and never raises),
`test_wasi_commands_run_in_the_shell`, the radio's and the USB host's starts
under a grown Lua heap (`tests/glass/test_sram.py`),
`test_compiled_code_runs_in_place_from_the_code_area`, and
`test_the_pause_menu_holds_the_heap` (`tests/glass/test_carts.py`), which
reads the card's caches from `moy_mem.stats()` and the Python heap's areas
from `gc.areas()`, and counts both out of the card's PSRAM.

## 8. Phases

Each lands green on its own: the host suite, the gating checks above, and
the P4s' drag fps and a big Python cart on `p4` and `guition_p4`.

1. **Count.** The fold (4.5) with THE SHARES' lines as caps, its host test,
   `moy_mem.stats()`, the ratchet and the pass metrics. Where a refusal would
   move behaviour, the ledger counts and does not refuse for one pass cycle:
   the lanes' pthread stacks and the media service's mixed figure are charged
   to their rows (the caps refuse them exactly as THE SHARES' takes did),
   PROCS is counted past its cap (`over`) and never refused, and
   `moy_share_held`, which `player_fit` and `moy_share_kill_below` read,
   answers for the refused kinds only (4.5).
2. **The heap.** The gc patch over the ledger (4.2) and its areas as pages
   (section 9). If the pages spike fails its gates, phase 3 waits.
3. **Big buffers.** `moy_mem.buf`, the counting patch and its test; the
   sheets, cells, Paint's temporaries, the covers' decode and the PICO-8 pair
   move; `moybuf`'s fallback goes.
4. **Caches.** `new_cache`, holds, drops, the epoch and the chaos lever; the
   WM's caches, the pool, the bar's strip, the map cache, the wallpaper's bake
   and the covers move; every release path in section 6 goes in the same
   phase, since each is the other half of one.
5. **Runs.** Reservations for compiled, native and Lua runs, the shortfall
   post, the reserve rule (4.2); the loan and both retries without the hold
   go.

## 9. The heap's areas: no fixed region, pages that stay mapped

**For.** One contiguous region made at boot keeps C blocks out of the heap
and the heap out of C's way: no reserve arithmetic, no area that one survivor
keeps among C blocks, and a VM stop gives back one block whole.

**Against.** A fixed region is sized for the heap's peak (the Editor's
compile, the first-run scan) for the whole session, and on an 8 MB S3 that is
PSRAM a compiled game with the VM up cannot have; the heap's room must move
both ways. It does not touch the journey's failure, which was holes inside
the gc heap and caches holding PSRAM. Raising the reserve, the cheap form of
the same idea, was declined on 2026-09-26 (#158).

**Decision: areas, as pages, before big buffers move.** Moving big buffers
off the heap (phase 3) puts C blocks under `MOY_PAGES_MIN` among the heap's
areas, where TLSF places them, and a growth step needs one contiguous block.
A gc area taken as pages (`native/moy_pages/moy_pages.h`) needs only free
64 KB-aligned runs, which such blocks break far less often; a heap cut finer
than 64 KB still refuses them, so pages are a better odds, not immunity. So
phase 2 takes areas as pages, and big buffers move only after it passes.

**Decision: a page a sweep finds empty inside an area stays mapped
(2026-12-14).** An area of pages is one run while PSRAM has one (as many runs
as blocks in `moy_pages.stats()` on the S3s), one block of ESP-IDF's heap,
which frees a block whole and trims one only at its end (`moy_pages_cut`, the
lent areas' cut). A page inside an area therefore has no way back to the
heap: unmapped, it could only be lent to another block of pages, which takes
an allocator of pages beside the heap's and a gc that keeps holes in an area
(an allocation that skips them, a mark that never reads through one, a growth
that maps them again) on its three hottest paths. What it would win is small:
a session grows the heap by one area, which a sweep frees once it is empty,
and the blocks that outlive a session in
that area lie across its pages, so few of them are empty (#386 has the
readings). A compiled cart's room beside the heap is the reserve's to keep
(4.2), and one that does not fit beside it on an S3 stops the VM, which
gives every area back (`moy_play_stop_gives`).
