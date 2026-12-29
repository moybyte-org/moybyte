# Memory lifetimes (2026-12)

**Planned 2026-12-20, tracker #456.** Every `moy_kalloc` states how long its
block lives; a block that lasts stays out of the general heap; three exact
on-glass assertions name, by call site, a block that breaks the rule in the
pass where it first appears. PSRAM's one owner, the ledger, is
`native/moy_kernel/memory_budget.md`; this document is the rule for *how
long* a block lives, which that one leaves to each site. The readings, each
phase's state and what is not yet verified are #456's.

## 1. Why

`moy_kalloc`'s flags say **where** a block goes and nothing about **how long
it lives**, so the general heap is the default for every lifetime, and each
long-lived block made late is found by a bisect and pinned by hand (#389,
#449, #455). ESP-IDF's TLSF serves a request from the head of the smallest
size class that fits and cuts it from the block's low end, with no notion of
lifetime: once the small classes are empty, a small late block takes the foot
of the big run. MicroPython's gc places first fit and frees an added area only
when it is wholly empty.

Every mechanism the fix needs is already in the tree, each built for one
site:

| needed | already there |
|---|---|
| a region for blocks that last | the kernel's small-block pool, a private `multi_heap` (`native/moy_kernel/moy_kernel.c`, `moy_kpool_*`) |
| the same for the blocks ESP-IDF makes, whose frees are not ours | the net's pool (`native/moy_kernel/moy_netpool.h`): a heap of ESP-IDF's with a capability of its own, for the Wi-Fi driver, lwIP and a connection's task (2026-12-29) |
| growth placed at the top of PSRAM | the high-end cut (`patches/esp_heap_aligned_alloc_top.patch`, `native/moy_pages/moy_pages_esp.c`): every block of pages, a gc area or a layer, is the top of a free block |
| a census that names who holds PSRAM, by call site | `tools/board.py BOARD psram` over the ledger's block table |
| "lasting Python state is made at boot", with a test | `zero_host.LASTING` (`device/zero_host.py`) and `tests/test_zero_heap.py` |

What is missing is the rule that joins them:

1. Every `moy_kalloc` states its lifetime (a required argument).
2. A block that lasts stays out of the general heap: board-life blocks of
   any size, and kept blocks of 1 KiB or less, go to the kernel's region,
   sized per board from a full suite's high water plus a fifth. Small kept
   blocks are in it because, left in the general heap, they scattered among
   the VM heap's areas and split PSRAM's free space: with board-life blocks
   alone in it (2026-12-20) the S3s' and the T-Deck's end psram room fell
   below their floors (#456).
3. Only one mechanism places at the top: the high-end cut, for blocks of pages. Runs do not
   take the high end, because the two fought (section 5).
4. Three exact on-glass assertions name a block that breaks the rules, by call
   site (section 6).

**What this does not fix.** Blocks we do not own (the Wi-Fi driver's,
lwIP's, which allocate from PSRAM on the S3s) cannot be tagged. The Python
gc heap has no placement control (section 7). A site still has to say what
it is; the change is that it says so when written and is checked on glass.

## 2. The lifetime model

Four lifetimes, all written at the call:

| lifetime | means | example |
|---|---|---|
| `MOY_LIFE_BOARD` | from first use until reboot | a sync table, the theme's slot, the serial ring, a settings file's view |
| `MOY_LIFE_KEPT` | outlives the call; ends at a later event that is not a run's end | a device's state from open to close, a store marker |
| `MOY_LIFE_RUN` | from a run's start to its end; an ssh, terminal or shell session is a run | a Lua run's state, a run's files table, a wasm run's blocks, dropbear's blocks |
| `MOY_LIFE_BRIEF` | freed before the function that made it returns | a parse buffer, a decode scratch |

**`KEPT` is what a site is unless someone shows otherwise.** About a third of
the sites are generic allocators (`return moy_kalloc(...)` bodies and
`*_ALLOC` macros) whose callers have mixed lifetimes. A wrapper is `KEPT`; a
caller that needs another lifetime gets it through the wrapper's own
argument. The argument is required at every direct call, so nothing is
implicit, but the safe class is the one a site lands in when nobody has
studied it. The only harmful mis-tag is a `BRIEF` or `RUN` block that is
really kept, and that has an exact check (section 6).

No frame allocator: nothing allocates per frame in C. No per-service class:
a service is `KEPT`.

### Where each lives

| | PSRAM boards | internal SRAM on those boards | C3 (one internal heap) |
|---|---|---|---|
| `BOARD` | the region, any size | the internal heap | the heap; a call after the mark is counted |
| `KEPT` | 1 KiB or less: the region; bigger: the general heap, where one that really lasts, made after boot, is a residue site by name and is retagged `BOARD` | the internal heap | the heap |
| `RUN` | the general heap (TLSF's low end) | the internal heap | the heap |
| `BRIEF` | the general heap | the internal heap | the heap |
| gc areas, layers (blocks of pages) | the top, by the high-end cut | none | the fixed gc heap |
| BUFS (Python's off-heap buffers) | the general heap; one a shell keeps is a residue site | | |
| caches | where their bytes stand; droppable, bounded | | |

Internal SRAM gets no region: it is the tightest heap and no gate fails for
want of one. Its residue is recorded the same way, as information. One model
on every board; the region's size is each board's, measured over a full suite in phase 1b. The
C3 has no region and reports `None`.

## 3. The API

```c
typedef enum {
    MOY_LIFE_BOARD = 1, MOY_LIFE_KEPT, MOY_LIFE_RUN, MOY_LIFE_BRIEF,
} moy_life_t;

void *moy_kalloc(size_t n, moy_life_t life, unsigned place);
void *moy_krealloc(void *p, size_t n, moy_life_t life, unsigned place);
```

- A two-argument call does not compile. A lifetime of 0 is refused (NULL).
- `place` is the flags, less `MOY_KMEM_SMALL`: the region follows from the
  lifetime and the size (`moy_kmem_route`, `native/moy_kernel/moy_kmem.h`'s
  THE REGION). #449's `MOY_KMEM_LASTING` is the same thing as `MOY_LIFE_BOARD`
  and converts to it.
- `MOY_KMEM_LIBC` stays; its sites take the lifetime like any other.
- Ledger takes are unchanged: `moy_mem_take(row, ...)` keeps its signature,
  and a row's kind is its owner, not a lifetime. A take is `KEPT` to the
  region's rule: a row's block outlives the call that took it.
- The installer app and the web build take the argument and ignore it; the
  host build places every block in the C library's heap and holds a late
  `BOARD` block to THE LATE CHECK (G5, section 6).
- The boot mark is `moy_kmem_mark()`, called at the end of every board's
  start: a console's first frame (`moy_kernel_boot_ok`), a Zero's serving
  line (`device/zero_host.py`). It starts THE MARK's table
  (`native/moy_kernel/moy_kmem_late.h`), whose 16 KB the kernel makes at its
  own start (`moy_kmem_reserve`): the `RUN`, `BRIEF` and `BOARD`
  blocks made after it that are alive, by call, read as
  `moy_kernel.kalloc_late()`.

## 4. A run's memory

**Decided: no per-run area freed wholesale.** A run's memory is freed by its
owners, and the desk check proves it is gone.

- Every run shares the standing PROCS row; `moy_mem_give_row` frees without
  telling owners, so on a run's own row a mis-tagged block would be a
  use-after-free.
- A physical arena has no knowable size (a Lua heap grows by chunks, wasm
  grows its memory, a Python cart lives in the shell's gc heap), and an 8 MB
  board cannot set a peak aside (`memory_budget.md` section 9).
- If nothing that lasts is placed in the general heap after boot, a run's own
  frees return the heap to its state before the run.
- What replaces "given back whole": with no run alive at a quiescent desk,
  the PROCS, ELF and LANES kinds hold 0 bytes and no `RUN` or `BRIEF` block is
  alive (section 6).

What splits the heap around a run, and the answer:

| blocker | answer |
|---|---|
| a gc area grown while a run holds the high end lands just under the run, which leaves a hole above it when it ends | runs stop taking the high end (phase 2) |
| a kernel table first made during a run | `BOARD`: the region |
| a kept block made during a run | the residue list names it; one that lasts is retagged `BOARD` |
| the fold's snapshot, made fresh after the VM grew | no fixed home; measured again after phase 2 |
| glass layers the pool keeps where they stand | unchanged until the residue list names them |
| WAMR's own blocks | the fork's allocator hook takes them from `moy_kalloc` as `RUN` (phase 3b, `native/moy_wasm/moy_wasm_mem.c`) |
| the ELF loader's own blocks | unbooked (its adapter's two `heap_caps` calls, `tests/test_mem_ratchet.py`'s `VENDORED`); the residue list names one that outlives its run |
| unowned blocks made during a run (Wi-Fi, lwIP) | not solved; phase 2 is tested with Wi-Fi up for this reason |

Per-run rows are worth building only if the Editor's memory meter needs one
run's exact bytes; that is a phase of its own.

## 5. Placing at the top

Every block of pages is cut from the high end of the smallest free block that
takes it (`heap_caps_aligned_alloc_top`, a patch to ESP-IDF's heap on TLSF's
`block_trim_free_leading`, `patches/esp_heap_aligned_alloc_top.patch`), under
the heap's lock and holding nothing but the block. It replaced the pads
(2026-12-24), which took the free space under a run for a few allocations: left
to the ledger's floor they lifted nothing where PSRAM was one block, as after
every boot, and held past it they were PSRAM's low mark and another core's
refusal. A compiled run's blocks are made the plain way. THE HIGH END, which
cut them from the same top, went in phase 2 (2026-12-20): together the two left
a gc area grown during a run just under the run, and a hole above it at the
run's end. Phase 2 was judged with Wi-Fi up and a service running, since the
high end was the one shield against unowned blocks made during a run.

## 6. The guards

**G1, the compiler.** The signature.

**G2, static, in `tests/test_mem_ratchet.py`:**
- every direct `moy_kalloc` and `moy_krealloc` call passes a literal
  `MOY_LIFE_*`, or its enclosing function's own `life` parameter;
- a pinned count per file of `MOY_LIFE_BRIEF` and `MOY_LIFE_RUN` claims, so a
  new one is a reviewed line;
- a down-only pin per file on the C library's `malloc`, `calloc`, `realloc`
  and `strdup` in `native/`, outside vendored, host-only and fuzz files.

**G3, on glass: three exact assertions, no band** (`tests/glass/test_perf.py`;
the Zeros' in `tests/glass/test_web.py`):

1. **The region takes every block**: `moy_kernel.kpool()`'s misses are 0, and
   its high water less the cable's ring (`native/moy_kernel/moy_kernel.h`)
   leaves a fifth to spare; the net's pool missed none (`moy_kernel.netpool()`).
2. **Nothing of a run survives it**: at a quiescent desk with no run alive,
   PROCS, ELF and LANES hold 0 bytes; from phase 1b, no `RUN` or `BRIEF` block
   made after the mark is alive either, listed by site.
3. **The residue sites only shrink**: the PSRAM census by call site at the
   start probe, taken again at the end probe; a site that grew is residue,
   compared with a pinned list per board (`tests/glass/residue_pins.py`). A
   site not on the list fails; a listed site that no longer appears warns,
   naming itself, and its pin is removed by hand, so a list only shrinks by
   an edit (owner, 2026-12-20). The pins are written from a landing pass's
   whole suite, never a `-k` run's session.

The census sees blocks of `MOY_MEM_ROW_MIN` and up, and an unowned block has
no site. The gc heap's areas are no residue: the gc grows, frees and grows them
again by its own rule, and their drift is `heap gc held`'s (`tools/perf_drift.py`;
`tools/perf_pass.py`'s `RESIDUE_RULED`). The region is one ledger entry and its blocks are its own: the
residue census reads PSRAM outside it (`moy_kernel.kalloc_sites(2)`,
`memory_budget.md` decision 1), since a lasting block in the region is where
it belongs. Assertion 2's lifetimes half reads THE MARK's table, which a board
without PSRAM does not keep: the C3's one internal heap had no room for even
a 32-row one (it cost 1.7 KB at a claim, and SSH was refused for want of it),
so the C3 has no view of what a session made.

**G4, host.** `tests/test_mem_ledger.py` over the fake heap: the routing of
section 2.

**G5, host: THE LATE CHECK** (`native/moy_kernel/moy_kmem.h`). In a host
build, after the mark (a console's first frame: `device_boot.boot_ok` calls
`moy_mem.mark()` where no kernel module is), a `MOY_LIFE_BOARD` block from a
function that THE LATE SITES (`native/moy_kernel/moy_kmem_late.h`) do not list
stops the process, naming its file and function. Every console the host
suite boots on the desktop MicroPython runs under it;
`tests/test_mem_ledger.py` holds the check itself.

**G6, host: the lasting-state test** (`tests/test_lasting_state.py`, section
7's guard). A scripted session on the boards' object model, on both tiers of
console: the T-Deck's fullscreen one and the P4s' windowed desk, where each
app, Settings and cart is a window moved, minimised, restored, put full
screen and closed. Rounds of every app, Settings page, popover and a cart of
each tier, read after each round by
the gc walk built into the host (`native/moy_kernel/moy_gcwalk.c`): from the
second round to the last the live blocks and bytes do not grow, the largest
free run does not shrink, and what the later rounds make again and keep stays
within a pinned, reasoned list that only shrinks. A failure names each new
survivor by type and the path that holds it.

**G7, what a driver makes: THE SPLITTERS** (`native/moy_kernel/moy_kmem.h`).
The ledger and G1 to G6 see our own blocks. ESP-IDF's and FreeRTOS's -- a
semaphore, a timer, a task, a driver's tables -- are internal SRAM no
`moy_kalloc` makes, and one made after the boot and kept lands wherever the
heap has room at that moment: under a run's or a radio's memory it halves the
largest free block until the next boot, with next to nothing lost.

- **Static, `tests/test_mem_ratchet.py`'s `MAKERS`**: each file that calls a
  maker of such a block says when it is made (at the boot, or a test's word) or
  names the call that gives it back, which must be in the file. A lasting
  semaphore takes static memory (`xSemaphoreCreateMutexStatic`), a lasting
  timer is made at the boot. It reads our own C, not what ESP-IDF makes inside
  a call, nor whether a line's word is true.
- **On glass, `tests/glass/test_split.py`**: each thing that starts late is
  started with the main heap squeezed, let go, stopped and started again, and
  the largest free block may end short by no more than the row still holds.
  The rows share one boot. The session's own boot is read first, once every
  other check has run: a block made since the boot between two large free
  pieces fails, unless its call is pinned there with its reason. A failure
  names each block by size, time, task and call, read from the heap's own hooks
  (`moy_kmem_who.c`), so a driver's block is named as ours is.

## 7. The Python gc heap

A diagnosis track, not a mechanism. The lifetimes are the same, but nothing
in section 2 reaches inside MicroPython's first fit.

1. A heap walk that names roots by path becomes a board tool; its named
   splitters are the input to step 2. No gc patch. It is
   `tools/board.py BOARD gcwalk`: each live run with free space on both
   sides, its blocks, and each block's holders climbed to a module (named by
   attribute, key and place) or a VM root (`moy_kernel.gc_islands`,
   `gc_objs`, `gc_refs`).
2. Lasting Python state is made before the desk is idle, the C3's rule
   (`zero_host.LASTING`, `tests/test_zero_heap.py`), applied per finding and
   measured: it costs boot time and idle heap. On a console what the shell
   keeps but makes at a first use is made by `desktop_spine._lasting`; what
   a host, a canvas or a run keeps is written in place where it stands (a
   ui host's context, the touch pad's rects, a canvas's stock palette); a
   surface made again per visit, an Editor part or a popover, takes the
   console's one host for it (`ui_host.kept_host`), and an app with a
   declared service, Paint, stays built and is reset in place at each open
   (`Spine.release_closed`); and what a run bound goes at its end. A launch starts on a collected heap,
   so what the run and the shell keep from it is made at the foot of the free
   space, and no run starts around the last one's world. A person waits
   through neither collect (`Workstation.heap_tidy`, 2026-12-25): the idle
   branch makes it once the screen has stood still and more than HEAP_STALE
   was given out (`gc.since`), or a run's end owes one
   (`Player.release_world(later=True)`), and the launch or the run's start
   makes the one still due. It waits for a game whose clock runs, never for an
   open app (`Procs.ticking`), so a desk with its apps open has it too. Collecting more often under a frame is no lever: a
   collect stalls the frame it falls in, and a `gc.threshold` step cost the
   P4's Python carts and window drag their rate (#456).
3. `memory_budget.md` decision 8 moves big buffers off the gc heap; each lands
   in PSRAM as BUFS, so each move is checked against assertion 3.
4. A big request the shell does not move off the heap, a cart's or a
   transient's, is a solo area (`tools/patch_gc_solo.py`, its docstring the
   rule; `tests/test_gc_solo.py`): the one gc patch on this track, keyed on
   a size, not a lifetime.

If a structural gc change is ever spiked, "a lasting scope sends allocations
to a dedicated area" fits the split heap better than a downward search
(CircuitPython placed long-lived objects at its heap's end in 8.x and dropped
it with the split heap in 9.0).

## 8. Cart creators

No change. No verb changes; no lifetime appears in the cart API or in Python.
A cart cannot fragment the console in a way its creator controls; it can only
run out, which the launch's verdict says. A memory meter in the Editor (the
running cart's peak beside the smallest console's cart floor) is a later,
optional piece; one fixed budget for every board is a spec question.

## 9. What happens to each existing mechanism

| mechanism | fate |
|---|---|
| the kpool | stays; it is the region, one size define per board |
| `MOY_KMEM_SMALL` | deleted in 1b; `BOARD` routes there |
| #449's `MOY_KMEM_LASTING` and its `*_lasting` allocators | `MOY_LIFE_BOARD` on the same sites |
| THE LANDING (`moy_kmem_landing`, a board without PSRAM) | stays; a Zero cuts it right after the mark's table is made |
| the pads | replaced by the high-end cut (2026-12-24), which holds nothing while it places: the one top mechanism |
| THE HIGH END | deleted in phase 2, with `heapwalk run` |
| the glass pool | stays, a bounded cache |
| `MOY_PAGES_MIN`, `MOY_KMEM_PAGES`, `MOY_KMEM_SPILL` | unchanged |
| `zero_host.LASTING` | stays |

## 10. Phases

Each is one outcome. No band is widened; a number meant to move is accepted
once with `tools/perf_accept.py` and its reason. #456 carries the checklist.

- **0. Measure and assert what can be asserted today.** Tools and tests, no
  image change: G3's assertion 1, the kinds half of assertion 2, assertion 3
  with its first pins, and each board's region readings (pool size, high
  water, the largest table) in #456.
- **1a. The lifetime argument.** Routing unchanged: the signature, G1, G2.
  Every board builds; every on-glass result and phase 0's assertions are
  unchanged, because nothing routes differently.
- **1b. The routing and the region's size.** `BOARD` and small `KEPT` to
  the region (section 1); `MOY_KMEM_SMALL` deleted; `moy_kmem_mark()` on every board and
  its table of the `RUN`, `BRIEF` and `BOARD` blocks made after it on every
  PSRAM board; G4; each measured board's region define (`MOY_KPOOL_REGION`:
  a full suite's high water plus a fifth). Done when, on every PSRAM board, the region misses nothing, no `RUN`
  or `BRIEF` block is alive at the quiescent desk, the residue list is no
  longer than phase 0's and `memory_cycle` holds; on the C3, the suite is green
  and its static DRAM pin unchanged.
- **2. Runs stop taking the high end.** Done when the S3s' `end psram largest`
  holds its history, a compiled run leaves the largest free block as it found
  it with Wi-Fi up and a service running, and the P4s' AOT load needs no
  retry.
- **3a.** The snapshot and pad faces, if phase 2 leaves them as residue sites.
  **3b.** The WAMR fork's hook books its blocks (`make vendor-wamr`).
- **4. The gc heap** (section 7), on `runtime/`, gated by
  `tests/test_lasting_state.py`; the P4s' `end heap gc largest` is a record,
  not a gate (`tools/perf_pass.py`, THE GC HEAP'S LONGEST RUN).
