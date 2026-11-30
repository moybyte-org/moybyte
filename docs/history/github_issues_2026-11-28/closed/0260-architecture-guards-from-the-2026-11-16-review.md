# #260 — Architecture guards from the 2026-11-16 review

- **State:** CLOSED
- **Labels:** tracker, maturity:spec, area:tooling, build:host-partial
- **Author:** nikola-j
- **Created:** 2026-11-16
- **Updated:** 2026-11-17
- **Closed:** 2026-11-17
- **URL:** https://github.com/moybyte-org/moybyte/issues/260

## Description

The 2026-11-16 architecture review's group (a): changes to make before the code grows, each with the guard that keeps its problem from coming back. The full review is in the first comment.

- [x] **A7.** The console stays Python: strike "the console may move to C" from `docs/refactor_2026-11.md` (it contradicts `native/moy_kernel/README.md`). Hot spots move to C one at a time when a measurement points at them (#249).
- [x] **A6.** One pin file for the MicroPython tag and the ESP-IDF version that every `build.sh` reads; hash pins for Lua and the DSI vendor drivers; CI runs `git apply --check` over `patches/*.patch` at the pinned tags.
- [x] **A3.** `tests/test_layers.py`: a declared import direction between runtime packages, with allowed edges named and their reasons. Fix `toolkit/iconsets.py:41`, `carts/pkg.py:57-58` and `cron.py:503`.
- [x] **A4.** A declared list of what an installed Python app may import, checked at install; correct `processes.md` §2; widen the facade guard to `runtime/apps/` and move `text_console` onto `AppContext`.
- [x] **A5.** A closed list of hand-written bindings: a new C module needs a generated binding or a stated reason.
- [x] **A2.** A minimum-console gate for Lua and Python carts (moy-spec's `format` field, checked at load), and one test comparing the Python, Lua and wasm verb names with the spec's table.
- [ ] **A1.** A generated image-space ledger from the link map, a spike moving the baked web blob out of the app slots into its own partition, and final partition tables with headroom floors before the trial ships.
- [x] `tools/check_docs.py` resolves paths by basename; `native/moy_wasm/README.md` carries four stale paths.

## Comments (9)

### nikola-j — 2026-11-16

# Moybyte architecture review and plan

Reviewed: `dev` at `cb68e7a74`, 2026-11-16. Read-only: no file changed, nothing
built, no board touched.

**How the evidence was taken.** Counts are from `git ls-files`, `grep`, `wc`
and Python `ast` walks over the tree at that commit. Perf numbers are from
`docs/perf/ledger.md` and `~/.cache/moybyte-perf/*.jsonl` (fresh protocol,
images `7f81a2d8` / `b909d0d9+`). Image composition is from the T-Deck link map
of the `final` worktree's build of `b909d0d96` (2026-11-16 11:16,
`.claude/worktrees/final/firmware/lilygo_t_deck_plus_mainline/.build/micropython/ports/esp32/build-MOYBYTE_TDECK/micropython.map`),
summed per archive by a script in the scratchpad (`mapsum.py`). Dead code is
from `vulture` (installed into the scratchpad) cross-checked against every
reference in the tree. Two sweep agents gathered counts; every load-bearing
count below was re-checked by hand, and where it was not, it says so.

**What I could not measure.** Stage splits inside a frame (the records hold
fps, frame ms, the desk and the heap, not stages). Whether any `.patch` still
applies to real upstream trees. Suite wall time. Anything on glass.

---

## 1. Where the architecture is weakest, ranked by cost over one to three years

### R1. The flash budget is the binding constraint, and nothing in the architecture owns it

**Evidence.**

- T-Deck app image: 7,205,664 bytes in a 0x700000 (7,340,032-byte) slot:
  134,368 bytes of headroom, 1.8% (the `micropython.bin` of the build above;
  the perf record's combined image is 7,336,848 bytes).
- The slot was grown twice in eleven days: to 6 MiB on 2026-10-15 and 7 MiB on
  2026-10-26 (`firmware/lilygo_t_deck_plus_mainline/board.toml:273-276`). The
  main checkout's stale build tree holds a 3,698,464-byte app image dated
  2026-10-01. The image roughly doubled in six weeks.
- The S3's 16 MB flash is fully allocated: two 7 MiB slots and a 1.75 MiB vfs
  that ends at 0x1000000
  (`boards/MOYBYTE_TDECK/partitions-moybyte-tdeck.csv`). There is no third
  regrow without deleting the cardless store.
- `headroom_floor_kib = 0` on every board (owner, 2026-11-07), and the
  board.toml comment states the consequence: "at the first release the choice
  is to reject a feature, shrink, or re-cut the slots by cable, which wipes
  the store."
- What the 7.2 MB is (link map, flash-loaded bytes per object):

  | part | bytes | share |
  |---|---:|---:|
  | `moy_web_blob.gen.c` (the browser console; `micropython.wasm.gz` alone is 1,830,434) | 1,887,531 | 24.5% |
  | `frozen_content.c` (the frozen Python console) | 1,732,466 | 22.5% |
  | merged C string literals (one `.rodata.*.str1.4` section, attributed by the linker to the first object) | 453,841 | 5.9% |
  | Wi-Fi, BT, lwIP, wpa, phy, pp (ESP-IDF blobs) | ~760,000 | ~10% |
  | mbedTLS (crypto + tls) | 144,286 | 1.9% |
  | `moy_sh` core, WAMR, `moy_ssh` core | 115,795 / 109,214 / 54,488 | 3.6% |

- Staging is a denylist: "A new shared module reaches every board by default"
  (`.claude/rules/boards.md`). The default direction of every feature is into
  the tightest image.
- Other boards, derived the same way from each record's image bytes minus the
  app offset: Guition S3 about 184 KB, Waveshare P4 about 546 KB, Guition P4
  about 344 KB. These three are derived, not printed by a build; treat them as
  an order of magnitude.

**Why it is the top risk.** The OS plan has six phases of features, the
store, and third-party apps ahead of it. The image grows by tens of kilobytes
per working day (T-Deck 7,277,024 to 7,338,288 between two records on
2026-11-15 and 2026-11-16). The partition table freezes when the first unit
leaves the bench, because OTA cannot re-cut it. So the first shipped unit
fixes the worst layout the project will ever have, on the board with the
least room, and the web console is stored twice in it (once per slot,
3.8 MB of 16 MB).

**Verdict: real long-term cost, and the only one with a hard deadline.** It is
not debt that can be paid later; it is a layout decision that becomes
permanent at the trial.

**Strongest argument against acting.** The owner already decided floor 0
"with no users the slots are still ours to resize". That is correct today.
The counter is only about timing: the decision has to be replaced before the
trial units, and the replacement needs a spike (a web blob outside the app
slot changes OTA), which is not a one-day job.

### R2. The Python tier has no declared surface, and it shares one failure domain with the shell

**Evidence.**

- One MicroPython VM for the shell and every Python app (owner, 2026-11-03,
  `docs/os_2026-11/processes.md` §3), with the costs written down there: no
  memory isolation, apps lengthen the shell's GC, a blocked callback is never
  aborted.
- A Python app can import every shell module: the threat model's Python row
  says "every shell module importable"
  (`docs/os_2026-11/threat_model.md:38`). The runtime is one flat namespace of
  206 staged modules.
- `processes.md:329-330` says "the import scanner rejecting illegal imports at
  install and at PLAY is a lint". I could not find that scanner: no match for
  `scanner`, `illegal import`, `ast.Import`, `check_imports` or an import
  refusal anywhere under `runtime/`, `device/` or `native/moy_app/`. Either it
  lives under a name I did not guess or the doc describes something that was
  never built or was removed.
- A Python app is store-eligible as a "trusted app" (owner, 2026-11-02).
- Idle desk heap (ledger): gc live 806 to 847 KiB, gc held 1024 KiB on the S3s
  and 2047 KiB on the P4s, before any third-party app loads.

**Why it costs.** The day the store lists one third-party Python app, every
module basename and every public attribute it touched becomes an API that a
rename breaks, with no version and no list. The Workstation alone exposes 326
distinct attribute names to its callers (R3). The isolation question is
settled and I do not reopen it; the surface question is not settled, it is
simply absent.

**Verdict: real cost, cheap now, expensive after the first store app.**

**Strongest argument against.** "Python is trusted; the prompt says so." True
for security, irrelevant for compatibility: trust does not stop a rename from
breaking an installed app.

### R3. The Workstation carve held at the app boundary and nowhere else

**Evidence (re-checked).**

- `runtime/shell/console.py` is 3,819 lines. `Workstation` (lines 555 to
  3765) has 136 methods and stores 204 distinct `self.` attributes. `frame` is
  428 lines (`:3166`), `_init_components` 302 (`:704`).
- The ten carved services each take the Workstation and keep it
  (`__init__(self, ws): self.ws = ws`, for example `console_home.py:62`). They
  bind `ws = self.ws` 162 times and reach back through it: 774 `ws.` reaches
  in total, 126 of them to private names. `console_input.py` alone has 172
  reaches and 62 lines touching `ws._private`.
- The guard passes because it defines the owner of `ws` as every
  `runtime/shell/console*.py`
  (`tests/test_console_facade.py:259-262`: `lambda f:
  f.startswith("runtime/shell/console")`). A service reading the façade's
  privates is legal by definition.
- From outside: 4,368 `ws.<attr>` sites in 121 modules, 326 distinct
  attribute names; the editors make about 1,020 of them (`editor_desk` 179,
  `editor_app` 175, `code_layer` 151). 100 sites in 27 files assign
  `ws.X = ...` from outside the console modules.
- What did hold: no file in `runtime/apps/` reaches `ws`, `wm` or a private
  name, with one exception. `runtime/apps/text_console.py:119` stores `ws`
  and reaches it 11 times; it is built at `console.py:923` and is outside the
  guard's walk (the walk starts from `app_decls.APPS`,
  `tests/test_console_facade.py:430`).

**Verdict: acceptable debt, with one condition.** The services are the
Workstation's methods moved to other files, sharing its state. That is a file
split, not a decomposition. It is still worth what it cost: the app boundary
is real, guarded, and the only one a third party will ever stand on. Routing
the console's own modules through roles was declined by the owner on
2026-11-15 and I agree: it would rewrite 4,000 sites to protect first-party
code from itself.

The condition is the sentence used to justify that boundary: "the console may
move to C" (`docs/refactor_2026-11.md:680` and `:1001`). The kernel README
says the opposite: sprint 7 is cancelled and the window managers and
`console.py` stay Python. A 326-name mutable surface cannot be moved
incrementally in any language. If the console may move, the carve was too
shallow; if it stays, the carve is enough. The project should hold one of the
two positions.

**Strongest argument against calling it acceptable.** A 428-line `frame` and
204 attributes is where every future shell bug will be found. True, but
splitting it buys reading comfort, not a property the system lacks.

### R4. Every C module is bound twice by hand, and the cost is linear in kernel features

**Evidence.**

- MicroPython side: 1,510 `MP_DEFINE_CONST_*_OBJ` function objects in 40
  registered modules (`moy_ui` 254, `moy_kernel` 181, `moy_input` 121,
  `moy_store` 113, `moy_net` 112, `moy_app` 102).
- Host side: `runtime/host/` is 74 Python files, 21,324 lines, of which 3,675
  are generated faces. About 17,600 hand-written lines of ctypes binding the
  same C: `moy_input.py` 1,342, `moy_play.py` 1,271, `glass_binding.py` 1,164,
  `moy_app_binding.py` 1,089 (one function, `binding`, is 735 lines),
  `gfx_binding.py` 877, `net_binding.py` 829.
- The generator exists and works for 29 `face.json` files; the rest
  (`moy_glass`, `moy_play`, `moy_wasm`, `moycore`) were deferred as "mostly
  object types and callbacks" (`docs/refactor_2026-11.md` §7, T1 rest).

**Verdict: real cost.** It is the price of decision 2 (host stays on CPython),
and that decision is right: 427 of 540 test files import the runtime
in-process. But the price is paid again for every row added below the verb
table, and the OS plan adds rows for years. A hand binding that drifts is
exactly the "host passes, board fails" class the project has already been
bitten by (`provisional_tline`, 2026-08-06).

**Strongest argument against.** The remaining hand bindings are the hard ones
(objects, callbacks, buffers); a generator for them is a small compiler. That
is why the plan below asks for a closed list first and conversion only when a
binding is next touched.

### R5. Public contracts are versioned unevenly: the compiled tiers are safe, the scripted tiers are not

**Evidence.**

| contract | version | guard | verdict |
|---|---|---|---|
| ELF OS table (`native/os_calls.json`, 297 rows, `"version": 127`) | append-only ordinals, retired rows keep an ENOSYS slot | `tests/test_os_table.py:72` holds rows to `tests/fixtures/os_table_frozen.txt` line for line; `:84` fails an append without a bump | sound |
| wasm imports | names checked at load: a module importing a name the table lacks is refused with "Needs a newer console." (`native/moy_wasm/README.md`, "A cart built for a newer console") | `moycore_glue.missing_imports` on every tier | sound |
| AOT format | `MOY_WASM_FORMAT_VERSION`, decoupled from the fork commit | `tests/test_wasm_format_version.py` | sound |
| store format | `STORE_FORMAT = 1`, `store.ver`, `FORMAT_STEPS = {}` (`runtime/carts/moy_seed.py:469-472`), backup before any step | fixture under `tests/fixtures/store_trial/` | sound; the door is Python above a C store (16,181 lines) and a C recovery floor |
| Lua and Python cart verbs | none. The manifest's `format` is copied, never compared (`runtime/carts/moy_carts.py:1000`; no other reader under `runtime/`). moy-spec is `0.x`: "anything may change" (SPEC.md §13) | `extensions` are refused if unsupported (`runtime/run/player.py:1057-1060`); nothing gates a newer verb | a Lua or Python cart built for a newer console fails at the first call, mid-game |
| the three verb bindings | Lua 47 + 21 layer verbs and wasm 60 are vendored from moy-spec; Python's is a hand-written 598-line closure (`runtime/run/cart_api.py:153`, `make_api`) | `tests/test_cart_api_unified.py:77` pins Python's keys as a literal set; no test diffs it against libmoy's table or `wasm-imports.json` | "Python and Lua must agree verbatim" is held by two separate literals |
| Python app surface | none (R2) | none | absent |

Also: `firmware/web_runner/moy-api.lua` differs from moy-spec's `moy-api.lua`
(reported by the sweep; I confirmed only that both files exist). If it is a
deliberate fork it should say so; if not it is drift in a file the spec owns.

**Verdict: real cost for the scripted tiers.** X7 (a minimum-firmware field)
is already listed "before a trial unit goes out". It belongs with the verb
table freeze: the first cart in the wild fixes both.

**Strongest argument against.** With zero users and a `0.x` spec, a version
field guards nothing. Correct until the day before the trial; the field and
the loader check have to exist in the firmware the trial units ship with, or
those units can never refuse a newer cart cleanly.

### R6. The runtime's folders are not layers, and nothing stops the graph tangling further

**Evidence (import statements, by subpackage).**

- 20 two-way pairs between the eleven subpackages, including shell and
  system (69 and 16), shell and editors (19 and 12), shell and wm, shell and
  run, carts and run, apps and system.
- Upward edges that a layer order would refuse:
  - `runtime/toolkit/iconsets.py:41`: `from editors_sheet import IconSheet,
    _SheetSprite` (the toolkit imports the Editor, and a private name).
  - `runtime/carts/pkg.py:57-58`: imports `app_perms` (shell) and
    `player_fit` (run).
  - `runtime/system/cron.py:503`: imports `terminal_app` inside a function.
  - `runtime/wm/wm_chrome.py:22,25`, `wm_desk.py:10,13`: the window managers
    import `chrome`, `bar_layer`, `layers` from the shell.
  - `device/desktop_spine.py:51`, `device/wire_input.py:14`: the device tier
    imports `console`.
- 190 imports inside functions, 108 of them crossing a subpackage (shell
  36 of 54, system 23 of 58). A lazy import across packages is usually a
  cycle being stepped around.
- 76 of 206 staged runtime modules sniff their platform: 179 `try/except
  ImportError` blocks (`boot/dev_channel.py` 18, `system/ssh_service.py` 9,
  `shell/console.py` 7).
- No test checks the subpackage graph. `tests/test_staging_closure.py` checks
  that a frozen set imports on its target, which is closure, not direction.

**Verdict: real cost, and the cheapest item in this review to stop.** Today
the tangle costs the Zero's allowlist and the web build's denials their
upkeep. In three years it decides whether a headless board, a new tier or a
slimmer image can take "the toolkit and the store without the Editor". Each
month adds edges; each edge is cheap to refuse on the day it is written and
expensive to remove later.

**Strongest argument against.** One flat namespace is a deliberate decision
(phase 2) and folders were never promised to be layers. Agreed; the guard
below does not need packages, only a declared order over basenames.

### R7. Upstream pins and patches have no rehearsal

**Evidence.**

- 8 `.patch` files (329 lines) against ESP-IDF v5.5.6 and the MicroPython
  port, 15 `tools/patch_*.py` text patchers (2,111 lines), 25
  `moybyte_patch_*` functions in `tools/esp32_build_lib.sh`.
- The patcher tests (`tests/test_esp32_build_lib.py:177-366`) run on
  synthetic fixtures. No test applies a patch to a real upstream tree; a
  build is the only check.
- `MPY_TAG` defaults to `v1.28.0` in six `build.sh` files and
  `Makefile:203`; no test holds the seven copies equal (sweep count, I
  confirmed the six `build.sh` lines).
- Vendored code is 230,517 lines against 201,814 of ours. Lua 5.4.7 and the
  DSI vendor drivers carry a `MODIFICATIONS.md` but no hash pin or drift test,
  unlike WAMR, Dropbear, dash, mbedTLS and monocypher.
- X2 (an upgrade rehearsal) is deferred, with the note that "the P4's later
  silicon may force" a bump.

**Verdict: real cost, bounded.** A forced IDF bump with 23 untested patch
sites is a week of surprises at a moment not of the owner's choosing. The pin
unification is hours; the rehearsal can wait for its trigger.

### R8. Code that only glass can exercise

**Evidence.** No host compile exists for `native/moy_sd` (452 lines),
`moy_usbdisk` (619), `moy_alloc` (247), `moy_prof` (376), `moy_serial` (180),
or `native/p4`'s `moy_dsi`, `moy_c6` and `moy_ppa`. `p4/moy_ppa/modmoy_ppa.c`
is 2,025 lines with 42 file-scope mutable statics, the most of any file in
the tree, and only two boards run it. `device/p4_canvas.py`'s
`present_frame` patch arithmetic "has no host test"
(`docs/refactor_2026-11.md` §7, K2 rest). By contrast `moy_flush`, equally
single-family, has `tests/moy_flush_harness/`.

**Verdict: acceptable debt today, real cost at a sixth board or a P4 silicon
revision.** The on-glass suites cover it while both P4s sit on the bench.

### R9. Test architecture: large, structural, and partly self-referential

**Evidence.**

- 561 test files, 8,863 test functions, 237,612 lines: 1.6 times the 148,394
  lines of `runtime/` plus `device/` Python.
- 131 of 561 test files read repository source text; 40 use `ast.parse`, the
  rest regexes. These are structure guards. They fail on a rename and pass on
  a behaviour change.
- 34 files carry a ratchet or pinned count (`test_chrome_literals.py:26`,
  `test_ui_strings.py:268`, `test_staging_closure.py:529`,
  `test_board_service_parity.py:423`).
- 248 `pytest.skip(` calls, 40 `skipif`, 27 module-level skip marks. A skip is
  a green that tested nothing; only `web-e2e.yml` asks "was it green over
  anything?" (`.github/workflows/web-e2e.yml:265`).
- 50 test files use clocks or sleeps; six assert on wall time
  (`tests/test_picture_deflate.py:84` `took < 0.25`,
  `tests/test_desktop_shell.py:649`).
- In the 31 days to 2026-11-16 there were 1,799 commits, and a grep of their
  subjects finds at least 15 that repair a test's timing, ordering or shared
  state (`cb68e7a74`, `95fc63c38`, `65f596c69`, `a2bddaf04`, `af2229d49`,
  `38308043f`, `80175abb9`, ...). CLAUDE.md records that v0.15 shipped with a
  timing pin red because preflight runs xdist and CI runs serially.
- Shell goldens are 44 hashes in `tests/shell_goldens/hashes.json`. A hash
  says "moved", not "wrong"; `tools/golden_diff.py` exists for the look.

**Verdict: the net is strong where it counts (real C through ctypes, twin
oracles, unix MicroPython parity, fuzzing) and that part is an asset. The
cost is the structural quarter.** A guard that greps source encodes the
current spelling of the design. The facade guard in R3 is the worked example:
it is green while a service makes 126 private reads, because the rule was
written around the code.

### R10. Smaller findings

- **Global mutable state.** Python: 120 module-level containers mutated after
  import outside `runtime/host` (`toolkit/ui_draw.py` 28, `shell/chrome.py` 9
  caches at `:872-875`, `system/moybyte.py` 8). C: 538 file-scope mutable
  statics in our code (`moy_kernel` 97, `native/p4` 68, `moy_ui` 46). The
  kernel README states one lock per kind of hold and has a guard; L3 found no
  second drawing task. *Acceptable debt*, with one watch item: toolkit globals
  are shared by every Python app in the one VM, safe only because apps are
  stepped one at a time.
- **The web tier is a third executor.** `worker.js` 2,479 lines runs compiled
  carts on the browser's engine, `moy_wasi_web.c` twins `moy_wasi.c`, and
  3,417 lines of Python are web-only. Listed as "two by design"; I agree.
  *Acceptable debt*; its real cost is R1 (it rides every image).
- **Board identity in the console.** Five `input_kind() == "tdeck"` compares
  in `editors/` and `shell/console_input.py`; 45 board or chip `#if`s in our C
  (21 of them the generated `MOY_HW_*`). Small. *Acceptable debt.*
- **The board layer is healthy.** 121 to 348 lines of `moy_runtime.py` per
  board, `main.py` identical on four, `boot.py` 92% identical. The
  2026-08 port work held. No finding.

---

## 2. What should move between layers, and what should not

Costs are judged against `docs/perf/levers.md`'s model (a logic-bound cart
pays the interpreter, a render-bound cart pays pixel fill; price a shell body
in its stage meter, not a bench), the kernel README, and the image numbers in
R1.

### Python to C

| candidate | verdict | what it buys | what it costs | evidence and risk |
|---|---|---|---|---|
| The console, the window managers, the home | **do not move** | nothing the user sees at rest: the desk idles at 0.0 drawn fps on every board, and a Lua or compiled play already runs with no console Python a frame | an unknown share of the 1.73 MB frozen image traded for C text, a rewrite of the 326-name surface, and the loss of "a Python edit needs no firmware build" | kernel README, decision of 2026-09-27; sprint 7 cancelled 2026-11-01. I found no new evidence that overturns it |
| `runtime/wm/wm_paint.py` and `wm_windowed.py` (the P4 drag path) | **measure first, probably no** | the one user-visible shell number: window drag is 35.0 fps (28.6 ms) on the Waveshare P4 and 26.0 fps (37.5 ms) on the Guition P4 | 3,777 lines of the most state-heavy Python in the tree, host parity for per-buffer state | the rules record that a 1:1 full-screen copy is about 26 ms and bandwidth-bound on a P4. If drag is that copy, C buys nothing. The ledger has no stage split for drag; take one with `ws.stage_meters` before anyone proposes this |
| The idle loop's Python (the three console upcalls) | **candidate, behind a measurement** | "desk idle loop" is 5.0 to 5.4 ms on the S3s and 1.8 to 1.9 ms on the P4s per loop pass while nothing is drawn. Skipping the upcalls in `moy_loop.c` when no upcall is due would give that time to background services and to sleep | a new "nothing is due" contract between the loop and the console; a missed wake is a frozen desk | I could not tell from the records how much of the 5 ms is Python and how much is input and pacing. It matters for the OS goal (background running), not for fps |
| `device/p4_canvas.py` `present_frame` and its patch arithmetic (K2 rest) | **move, on its next change** | host-testable code where today only two boards reach it; no console Python on a compiled cart's windowed frame | P4 image only, and both P4s have room (about 546 KB and 344 KB); a PPA ordering mistake is a hang with no panic | already half done: the kernel's front composites in C (`native/moy_glass/moy_present_game.c`) |
| `runtime/run/cart_api.py` verbs, `DeviceCanvas` verb groups (G7) | **do not move** | nothing: the draw verbs already land in C gates | a call on the path where call count is the cost | settled; the Python cart's cost is the interpreter. Brick Siege against its Lua twin, frame ms: T-Deck 20.1 vs 16.9, Guition S3 23.9 vs 12.8, P4 18.2 vs 9.8, Guition P4 17.4 vs 6.5. The lever for a slow Python cart is the Lua tier, which exists |
| `runtime/carts/moy_seed.py`'s format door | **do not move** | a C recovery floor that could migrate a store without a VM | a second implementation of every future step | `FORMAT_STEPS` is empty; the bar is one warm read. Revisit only if a step must run when the VM cannot start |
| `runtime/boot/dev_channel.py` (2,020 lines) | **do not move** | nothing a user sees | image on the T-Deck for test infrastructure | the kernel already owns the transport (`moy_devch.h`) |

### Shell-in-process to services or processes

| candidate | verdict | reasoning |
|---|---|---|
| A MicroPython instance per Python app | **do not, until its named trigger** | decided 2026-11-03 with evidence in #246: every instance's collection lands in the foreground frame. The hardening path (variant A on the P4s) is already written in `docs/os_2026-11.md` §4. Nothing new overturns it |
| `runtime/apps/text_console.py` onto `AppContext` | **move now** | the last app-tier module holding `ws`, and outside the guard's walk. Small, and it closes the one hole in the only boundary a third party stands on |
| Editor and system modules through roles | **do not** | declined 2026-11-15; about 1,020 editor sites for no external reader |
| Long-running Python services (cron, achievements, media and MIDI device glue) | **leave** | they already sleep on kernel timers and rings (`moy_evq`), under the supervisor's strike ladder |

### Device-only to shared

| candidate | verdict | reasoning |
|---|---|---|
| A host compile for `native/p4/moy_ppa` (and `moy_sd`) | **at the trigger** | the `moy_flush` harness is the model: compile the C with no board against a stub HAL. It turns 2,025 glass-only lines into fuzzable ones. Worth it at a sixth board or a P4 silicon revision, not before |
| `device/desktop_spine.py` and `wire_input.py` importing `console` | **leave, but name it** | the device tier constructing the console is the boot spine's job. It becomes an allowed edge in the layer guard, with its reason |
| Merging `device/` into `runtime/` | **do not** | with one flat namespace the folder is only a staging rule (`device/*.py` is an allowlist). A move is churn for no property |

### Python and Lua

| candidate | verdict | reasoning |
|---|---|---|
| First-party apps to Lua | **do not** | owner decision 2026-09-27: their memory goes when the VM stops, and our apps on the table a kid's app uses is the test that table gets |
| Seed games that are logic-bound, Python to Lua | **case by case, already possible** | the twin carts show the gain per board above. This is a cart decision, not architecture |
| The Lua `moybyte` table and the Python `moybyte` module | **already one source** | both generated from `os_calls.json`; `tests/test_lua_seam_parity.py` holds the frame seam |

### Toward moy-spec, or away from it

| candidate | verdict | reasoning |
|---|---|---|
| The list of Python cart verb names | **derive from the spec, do not move the code** | the Python binding is Moybyte's alone, so its code stays here. Its key set should be checked against the vendored table (libmoy's `VERBS[]` or `wasm-imports.json`), not against a literal in a test |
| `firmware/web_runner/moy-api.lua` | **back to a vendored copy, or documented as a fork** | a spec-owned file that differs from the spec |
| The minimum-console field (X7) | **into moy-spec's format**, with the loader check here | SPEC.md §13 already says carts "declare the minimum they need via `format`"; nothing reads it |
| App features (`moybyte.*`, permissions, intents) | **stay here** | CLAUDE.md, owner 2026-09-26: moy-spec is a game console spec |

### Attractive moves that are not worth it

- **Moving first-party apps out of the frozen image and onto the store as
  carts** to save flash. It looks like the obvious answer to R1. Frozen
  bytecode executes in place from flash; a cart loads onto the Python heap.
  It trades flash the T-Deck lacks for PSRAM and GC time the S3s lack more.
- **Running the host on unix MicroPython** to delete the ctypes bindings
  (R4). Declined with numbers (427 of 540 test files in-process on CPython,
  172 using `monkeypatch`). Still right.
- **A retained widget tree or a third-party UI library** to shrink the
  toolkit (`native/moy_ui` is 35,782 lines, the largest directory of ours).
  `docs/surface_model_v1.md` §8 is closed with measurements (47 to 90 fps on
  leaving LVGL) and a structural reason: C with bindings cannot run the host
  simulator, so it forks the shell in two.
- **Rust for new kernel parts.** The README's six-point bar stands; nothing
  in this review meets it.

---

## 3. The target architecture

```
  +--------------------------------------------------------------------+
  | L7  APPS and CARTS                                                  |
  |     system_carts/*.moy, runtime/apps/, store carts, user carts      |
  |     hold: an AppContext's roles, or the cart verb table. Nothing    |
  |     else.                                                           |
  +------------------------------+-------------------------------------+
  | L6  CONSOLE (process 1)      |  THE TWO PUBLIC TABLES              |
  |     runtime/shell, wm, home, |  cart verbs: moy-spec (Lua, wasm,   |
  |     system, editors          |    Python bindings)                 |
  |     Python, first-party,     |  OS calls: native/os_calls.json     |
  |     one failure domain       |    (ELF, wasm, WASI, Lua, Python)   |
  +------------------------------+-------------------------------------+
  | L5  TOOLKIT          runtime/toolkit (ui, ui_draw) over native/     |
  |                      moy_ui; style is data (style.json)             |
  +--------------------------------------------------------------------+
  | L4  RUNTIMES         MicroPython VM | moycore (Lua) | moy_wasm      |
  |                      (WAMR) | moy_elf        hold handles, never    |
  |                      pointers                                       |
  +--------------------------------------------------------------------+
  | L3  KERNEL           moy_kernel (loop, procs, evq, leases, log),    |
  |                      moy_store, moy_input, moy_glass, moy_gfx,      |
  |                      moy_play, moy_net, moy_audio, moy_media,       |
  |                      moy_spine, moy_sh, moy_app (grants)            |
  +--------------------------------------------------------------------+
  | L2  PLATFORM         moy_platform.h, moy_kmem.h, moy_tasks.h        |
  |     and SILICON      native/p4 (dsi, ppa, c6), moy_flush, moy_sd    |
  +--------------------------------------------------------------------+
  | L1  BOARD            firmware/<board>/: board.toml, sdkconfig.board,|
  |                      partitions, panel driver, moy_runtime.py       |
  +--------------------------------------------------------------------+

  beside the stack, never inside an image's logic:
    HOST   runtime/host (generated faces + simulators)  -> binds L3..L5
    WEB    firmware/web_runner                          -> a board at L1
    TOOLS  tools/, tests/                               -> read everything
```

| layer | owns | public contract | may depend on it | guard | matches today? |
|---|---|---|---|---|---|
| L1 board | pins, panel, partitions, what is staged, the image budget | `board.toml` (data), `MOY_HW_*` defines | the build only | `tests/test_staging_closure.py`, the size guard in `tools/esp32_build_lib.sh` | **yes**, except the budget: the floor is 0 and no ledger exists (R1) |
| L2 platform and silicon | clock, mutex, allocation placement, task table; the P4 engines; the band engine | the three platform headers; each silicon module's header | L3 | `tests/test_native_platform.py`, `tests/moy_flush_harness/` | **mostly**: `moy_ppa`, `moy_dsi`, `moy_sd` have no host compile (R8) |
| L3 kernel | the frame loop, processes, events, leases, store, input, glass, radios | each module's header; upward only through the OS call table and the generated faces | L4, L5, L6 through faces | `tools/native_check.py` (ASan, UBSan, fuzz), `tests/test_moy_loop.py`, the lock guard | **yes** |
| the two tables | what an app or cart may call | `os_calls.json` (versioned, append-only); the verb table (moy-spec) | L4 to L7 | `tests/test_os_table.py` and its frozen fixture; spec conformance | **OS table yes; verb table no**: no minimum-console gate for Lua and Python, Python's key set held by a literal (R5) |
| L4 runtimes | executing a tier, mapping handles | "a missing runtime is an absent key"; refusal before load | L6, L7 | `tests/test_wasm_format_version.py`, missing-imports check, `tests/unix_mp.py` lanes | **yes** |
| L5 toolkit | every pixel of system UI, style resolution | `runtime/toolkit/ui.py` (`docs/ui_api_2026-10.md`) | L6, L7 | `tests/test_ui_public.py`, `tests/test_ui_twin.py`, the goldens | **mostly**: `toolkit/iconsets.py:41` imports the Editor (R6) |
| L6 console | focus, windows, the bar, Settings, the Editor | none outward except `AppContext` | L7, through roles only | `tests/test_console_facade.py` | **at the app boundary yes; internally one object in eleven files** (R3), and no direction guard among its subpackages (R6) |
| L7 apps | their own state | manifest and permissions | nothing | `tests/test_app_registry.py`, `tests/test_user_apps.py` | **yes for declared apps; `text_console` is the exception; a Python app's import surface is undeclared** (R2) |
| host | CPython faces of L3 to L5 | generated from `face.json` | tests and the simulator | the generator's drift test | **partly**: about 17,600 hand-written lines remain (R4) |

The target differs from today in six places only, and each is an item in
group (a) below. Nothing in it asks for a new mechanism, a registry, a second
VM or a language change.

---

## 4. The plan

Sizes: S is up to two days, M up to a week, L up to two weeks, for one worker.

### (a) Before the code grows further

These get dearer every month, or have a deadline the calendar sets.

**A1. Give the image a budget and the flash a layout that survives the trial.** Size M to L.
- Generate an image ledger per board from the link map (the breakdown in R1),
  beside `docs/perf/ledger.md` and under the same rule: a program writes it,
  nobody edits it.
- Spike the web console as one copy outside the app slots: its own partition,
  keyed by a content hash the firmware names, updated by OTA as a second
  step, with a plain "this console needs its page updated" answer when the
  hashes disagree. It is 1.89 MB of each 7 MiB slot on the T-Deck.
- Decide the partition tables and set a non-zero `headroom_floor_kib` on
  every board before the first trial unit.
- *Prerequisite:* none. *Guard:* the existing size guard with a real floor;
  the ledger's `--check`; a test that the baked page's hash is the one the
  firmware asks for.
- *Strongest argument against:* a split blob breaks OTA's one-image
  atomicity, and A/B rollback can strand a page that does not match its
  firmware. That is why it is a spike with a mismatch path, and why the
  fallback (keep it baked, deny it on the T-Deck, or drop the cardless vfs)
  must be priced in the same spike. If the spike fails, the budget and the
  floor still land.

**A2. A minimum-console gate for scripted carts, and one source for the verb names.** Size M, across moy-spec and here.
- The manifest's minimum (SPEC.md §13's `format`, or X7's field) is read by
  the loader, and a cart that asks for more gets the same NOTICE a wasm cart
  gets ("Needs a newer console.").
- Python's verb key set is tested against the vendored table, not a literal.
- `firmware/web_runner/moy-api.lua` is re-vendored or documented as a fork.
- *Prerequisite:* a moy-spec decision on the field. *Guard:* one test that
  diffs the three bindings' names against the vendored table; a loader test
  with a cart from the future.
- *Against:* the spec is `0.x` and may change the field. A field that changes
  once before 1.0 is cheaper than trial units that cannot refuse a newer
  cart.

**A3. A direction guard over the runtime's modules.** Size S.
- Declare the order (toolkit, carts, run, wm, shell, system, home, editors,
  apps; boot and device construct the console) as data, and list each
  crossing that stays with its reason.
- Fix the edges that have no reason: `iconsets.py:41`, `pkg.py:57-58`,
  `cron.py:503`.
- *Guard:* `tests/test_layers.py`, an AST walk, a rule and an explicit
  allowed-edge list, not a count.
- *Against:* it may enshrine today's tangle as the allowed list. It will, for
  the shell and system pair. It still refuses the next toolkit-to-editor
  import on the day it is written, which is the point.

**A4. Declare what a Python app may import.** Size S.
- One generated list: the `py` rows of `os_calls.json`, the public toolkit
  module, and the standard names the OS doc promises (`machine`, `asyncio`).
- An install-time lint that exists in code, and `processes.md` §2 corrected
  to describe it.
- Move `text_console.py` onto `AppContext` and widen the facade guard's walk
  to every module under `runtime/apps/`.
- *Guard:* every `type: "app"` seed cart imports only from the list; the
  facade guard's rule 6 with no module outside its walk.
- *Against:* Python is unsealed, so a lint is theatre. For security, yes. For
  compatibility it is the only statement of what will not be renamed.

**A5. Close the list of hand-written bindings.** Size S for the rule; conversion is group (b).
- A native directory that registers a MicroPython module has a `face.json`
  or sits on a named list with its reason (objects, callbacks).
- *Guard:* a test over `MP_REGISTER_MODULE` sites. A new module cannot join
  the hand-written list without an edit to the test that says why.
- *Against:* it changes nothing today. It changes the default for every
  module added during the six OS phases.

**A6. One pin, and patches that are tried.** Size S.
- `MPY_TAG` and the IDF version in one file every `build.sh` and the Makefile
  read.
- Lua and the DSI vendor drivers get a hash pin like the other vendored
  trees.
- CI runs `git apply --check` for `patches/*.patch` against the pinned tags
  from its existing caches.
- *Guard:* a test that no `build.sh` spells a tag; the apply check.
- *Against:* builds already catch a broken patch. They catch it on the day
  of the bump, per board, an hour in.

**A7. One sentence about the console's language.** Size: an owner decision, no code.
- Either "the console stays Python" (and `docs/refactor_2026-11.md`'s "may
  move to C" is struck), or it may move, in which case R3 is not acceptable
  debt and needs its own plan. My recommendation is the first.

Order: A7 and A6 first (hours). A3, A4 and A5 side by side (different
files). A2 when moy-spec's field is settled. A1 runs through all of them
because it needs a build and a board, and nothing else here does.

### (b) Changes that wait for a named trigger

| trigger | change | size | guard |
|---|---|---|---|
| a binding under `runtime/host/` is next edited | convert it to a generated face | S to M each | the generator's drift test |
| `device/p4_canvas.py`'s present path is next changed, or #58 shows it in a frame | K2 rest: `present_frame` in C under `moy_glass` | M | a host op script like `tests/test_gfx_binding.py`'s |
| a sixth board, or a P4 silicon revision | a host compile for `moy_ppa` and `moy_sd`; `input_kind() == "tdeck"` becomes capability flags | M | harnesses like `tests/moy_flush_harness/` |
| an ESP-IDF or MicroPython bump is scheduled | X2, the rehearsal on a branch | M to L | A6's apply check |
| the store lists its first third-party Python app | the import list enforced at listing; signature revocation; X3's advisory check as a gate | M | store-side |
| a Python app's leak or crash takes the shell down in the field | the variant-A instance on the P4s, as `docs/os_2026-11.md` §4 already orders | L | #246's evidence |
| a drag or scroll number is complained about | a stage split of the windowed drag frame first; C only if it is not the bandwidth wall | S to measure | the ledger |
| background services ship in numbers (phase 5) | measure what the idle loop's 5 ms is; skip console upcalls in C when none is due | S to measure, M to build | `tests/test_moy_loop.py`, the loop trace |
| moy-spec reaches 1.0 | freeze the verb table; the conformance suite becomes the compatibility promise | S here | spec conformance |
| the suite's wall time blocks a day's work, or a release ships with a red pin again | a skip report in CI ("green over what?"), wall-time asserts moved to counted work, regex guards moved to AST | M | CI |
| the frame method is next restructured for a feature | split `Workstation.frame` along `moy_loop.c`'s stage list | S | `tests/test_frame_alloc.py`, goldens unchanged |

### (c) Changes the owner should decide not to do

| change | why not |
|---|---|
| A second Workstation carve, or retiring the big six forwards (S9) | about 1,370 sites, most of them tests, for first-party callers only. The app boundary is the one that matters and it holds |
| The console, the window managers or the Editor in C | no measured user-facing gain (the desk idles at 0 fps; play paths are already C), the loss of the no-build edit loop, and a decision already taken twice |
| A MicroPython instance per app now | decided with evidence; its trigger is written down |
| The host on unix MicroPython | the test suite and the simulator live on CPython |
| Splitting `DeviceCanvas` (3,028 lines) into helpers | one canvas class is a rule, and a hop costs on the path where call count is the cost |
| First-party apps as store carts to save flash | trades flash for PSRAM and GC on the boards with the least of both |
| A driver registry, a board scaffold generator, sdkconfig codegen | declined with reasons in `docs/board_ports_2026-08.md`; the board layer measured healthy here |
| A retained widget tree, LVGL, per-widget damage | `docs/surface_model_v1.md` §8, closed with numbers |
| Rust in the kernel | the README's six-point bar is unmet |
| Deleting structural tests to shrink the suite | the count is not the problem; what each guard encodes is. Fix guards when they are touched |
| Ratcheting the Workstation's attribute count down | the sprint's own rule was final rules, not counts; a count here would be a ratchet nobody finishes |

---

## 5. Code quality

**Dead code: effectively none.** `vulture` at 60% confidence reports 382
unused functions or methods in `runtime/` and `device/`. Cross-checked
against every reference in `runtime`, `device`, `native`, `tools`, `tests`,
`firmware`, `system_carts`, `sdk` and `ports`, 14 have no reference beyond
their own definition, and all 14 are dispatch by name prefix
(`runtime/shell/sh_door.py` `v_*`, `runtime/shell/sh_roles.py` `r_*`) or
standard-library compatibility (`runtime/system/moy_logging.py`
`addLevelName`, `getLevelName`). No `TODO`, `FIXME`, `XXX` or `HACK` in
`runtime/`, `device/` or `tools/`. On the `inspect.getsource` caution: there
is no `getsource` consumer left in `tools/`, `firmware/`, `runtime/` or
`device/` (the only hits are in the vendored `firmware/reference_tulipcc`);
the web build stages through `tools/board_config.py`. The caution can be
retired from the working rules.

**Files over size.** Twenty-three Python files exceed 1,500 lines. The ones
that are one object: `runtime/shell/console.py` 3,819,
`device/device_canvas.py` 3,028 (settled as one class),
`runtime/shell/bar_layer.py` 2,239, `runtime/wm/wm_windowed.py` 2,091,
`runtime/run/player.py` 2,076, `runtime/system/settings_layer.py` 2,007. In
C: `native/moy_ui/moy_theme.c` 4,575 and `moy_ui_api.c` 4,534. Sixteen
functions exceed 200 lines; the worst hand-written ones are the host binding
installers (808, 735, 509, 482 lines) and `cart_api.make_api` (598). The
installers are R4; `make_api` is one closure by design (a cart's namespace)
and its length is the verb table's.

**Naming.** One flat namespace of about 280 basenames with no enforced
scheme: `moy_*`, `moybyte_*` (`moybyte_sd`, `moybyte_diag`,
`system/moybyte.py`), `console_*`, both `editor_*` and `editors_*`,
`dev_*` meaning both "device API" (`dev_media`) and "developer"
(`dev_channel`). Not worth a rename pass. Worth a one-line rule for new
modules, because the basename is the import name on every board and, after
A4, part of what an app may see.

**Comment rot.** Of 148,394 Python lines in `runtime/` and `device/`
(generated faces excluded), 38,502 are comments or docstrings: 26%. Within
them, 119 comment lines use history voice ("used to", "no longer", "phase
N", "sprint N"), led by `console.py` 12, `editors/project.py` 9,
`run/player.py` 8, `device/device_canvas.py` 8; 35 more in our C. There are
204 dated notes and 1,757 issue references in Python comments. The rule is
that comments state what is; about one comment line in a hundred does not,
which is good for a tree this size. The larger rot is in documents:

- `docs/os_2026-11/processes.md:329` describes an import scanner I could not
  find in code (R2).
- `native/moy_wasm/README.md` names `runtime/moycore.py`,
  `runtime/cart_index.py`, `runtime/player_fit.py` and
  `runtime/cart_files.py`; none exists at that path since the folders
  (they are under `runtime/host/`, `runtime/carts/`, `runtime/run/`).
  `tools/check_docs.py` resolves a path by basename (`:190-195`), so it
  passes them.
- `tests/test_lua_seam_parity.py:4` cites `runtime/lua_host.py`, which is
  not in the tree.
- `docs/refactor_2026-11.md:680,1001` ("the console may move to C") against
  the kernel README's cancelled sprint 7 (A7).

**Where the tests give false confidence.**

1. `tests/test_console_facade.py` is green while ten services make 126
   private reads of the Workstation, because the rule's owner set is every
   `console*.py` file (`:259-262`), and green while `text_console.py` holds
   `ws`, because the walk starts from declared apps (`:430`).
2. `tests/test_cart_api_unified.py:77` asserts the Python verb names equal a
   set typed into the test. It cannot notice the spec's table gaining a verb.
3. The patcher tests exercise synthetic trees. They prove the patchers
   parse; they do not prove a patch applies.
4. 248 `pytest.skip` sites: outside `web-e2e.yml`, nothing reports what a
   green run did not run.
5. The shell goldens render through the host's ctypes binding of the real C,
   which is right, but only `tools/p4_conformance.py` reaches the C on glass
   and it is not in CI. A green `make test` after a raster change still means
   "the host agrees with itself".
6. Preflight runs under xdist and CI serially; six tests assert wall time.
   The combination has already shipped a red pin (CLAUDE.md, v0.15).
7. 131 test files read source text. They hold the spelling of a design. When
   one fails after a rename, the cheap repair is to edit the guard, and a
   guard edited to match the code has stopped guarding.

### nikola-j — 2026-11-17

Landed on dev (cb68e7a7..96ccfcc8), preflight green:
- c2bd93206 **A7**: the refactor doc states the console stays Python.
- 20183e5df **A3**: `tests/test_layers.py` holds the import order host < carts < toolkit < system < run < editors < shell < {wm, home, apps} < device < boot, with each declared crossing given a reason. A crossing no longer used fails the test. `editors_sheet` moved to `carts/`, `pkg` to `shell/`, and `session_root` to `moy_store_base`.
- 3f7485cee **A4**: `runtime/carts/app_imports.py`. An installed Python app may import `moybyte`, `ui` and the standard library, checked at install. `processes.md` §2 is corrected. The facade guard walks `runtime/apps/`, and `TextConsole` takes an AppContext.
- 524e423f2 **A6**: `tools/upstream_pins.env` is the one pin. Lua and the two DSI vendor drivers have hash pins. `tools/patch_check.py` runs in each board job; 8 of 8 patches apply.
- 96ccfcc82 **A5**: `tests/test_hand_bindings.py` holds 33 hand-written modules with their reasons, and 9 modules are generated. 178 `hand: true` rows remain inside the generated faces, with no reason required yet.

The review was wrong on three points. The real import order has `carts` below `toolkit` and `wm` above `shell`. Every native folder already has a face.json, so A5 checks for generated rows. `os_calls.json` names functions, not modules, so the app import list is declared by hand.

### nikola-j — 2026-11-17

A2 landed:
- moy-spec 09b8c93: SPEC.md §13. `format` names the minimum console as an integer level (`moy-N`). A host refuses a higher level before any of the cart's code runs. The cases are in `conformance/format.json`.
- Moybyte 3ab737d6f 5e4fdb119 a088ea50a :
  - The Player refuses a newer cart with the same notice as a wasm cart.
  - `moy_cat.c` accepts `moy-` at any level.
  - The verb names of Python, Lua and wasm are tested against the vendored table. Python gained `srand`, the one spec verb it lacked.
  - `moy-api.lua` is vendored from moy-spec again.
- Still open: the browser player's check in moy-spec's `runner/` (in progress).

### nikola-j — 2026-11-17

**A1, part 1 landed** (8dfcab259, 56fb8bd99, 14163862a). Every board build records its image by part. `tools/image_ledger.py` writes `docs/perf/image.md` from those records, and `--check` says when it is stale. The non-zero `headroom_floor_kib` commit was held back: the floors stay 0 until the first release, by the owner's rule of 2026-11-07, which the review's "before the first trial unit" agrees with.

**The spike: the web console in its own partition** (branch `imgbudget-spike`, 2 commits, not landed). Proven on the T-Deck:
- The pack is keyed by sha256 and served only when it matches the digest the image names. Otherwise the webhost answers 503 "this console needs its page updated".
- The page sink in `moy_ota.c` writes the head last, after the body hashes correctly. A corrupted stream was refused. A watchdog reset in the middle of a write left the 503 answer, never a wrong page.
- T-Deck headroom goes from 134,288 B to 970,272 B, with a 6 MiB slot. The store shrinks from 1.75 MiB to 1.5 MiB.

Costed alternatives for the T-Deck:
- keep it baked: 134 KB of headroom;
- deny the web console on the T-Deck: about 2.0 MB;
- drop the cardless vfs: about 0.9 MB.

Still to build before it can land:
- the automatic page step after the update confirms;
- release tooling that publishes `moybyte_web-<digest>.pack`;
- the LAN mirror;
- the recovery floor's `update install` fetching the page.

The adoption decision and the final tables per board belong to the owner.

Separate finding: after a long session the T-Deck had 21 KB of internal SRAM free (largest block 7 KB), and WiFi failed to start (`OSError 257`). A reboot restored 74 KB.

### nikola-j — 2026-11-17

74bde284d: in `check_docs`, a path with a directory part must now exist there. Two loopholes are closed: the `docs/history/` basename fallback, and pre-move paths excused for every doc. That repointed 25 stale paths, 10 of them in `native/moy_wasm/README.md`. The four-board pass at 14163862 is green: 110/102/120/111 passed, 0 failed. Only the web-partition decision (A1, branch `imgbudget-spike`) remains.

### nikola-j — 2026-11-17

The browser console is an add-on cart, landed on dev (c8abcbaf4..f0f00de09).

- Images carry only the digest of the console's pack; every release publishes the cart `moybyte_web-<digest>.moy.zip` and a signed `carts-<board>.json` beside the payload (the C3's too, with no OTA manifest). Get Carts lists the entry that fits; after an update confirms, the fitting add-on installs and the old one goes.
- Slots: T-Deck and Guition S3 2×6 MiB, both P4s 2×6.5 MiB, XIAO Zero 2×2 MiB, C3 one factory slot of 0x1D0000; the stores grew by what the slots gave (`docs/perf/image.md`). Floors stay 0.
- The Guition P4 boot-looped on the re-cut image: ESP-IDF v5.5.6 inlines the startup CPU clock switch into flash-resident `esp_clk_init` with the cache suspended, and this layout put a resume call across a cache line (MCAUSE 25 before app_main, then the bootloader's RTC watchdog). Fixed by `patches/p4_clk_switch_out_of_line.patch`, with a build guard on both P4s. A panic with the cache off now also seals the kernel's crash record.
- Get Carts' `install.own` row was missing from the C role type on every board and in the browser; added, with a guard that holds each role's Python-served rows to its C methods.

Board pass on the branch before the last two fixes: tdeck 107/3/1 (the idle-SRAM check read a desk the add-on push had not rebooted; the pass now reboots after the push, and a fresh boot reads 125,627 B), guition_s3 100/6/0, p4 118/4/0, guition_p4 109/3/0. The next four-board pass runs after the store work below.

Open:
- The add-on on the shelf costs the T-Deck's idle desk about 244 B of internal SRAM and splits its largest block 86,016 to 81,920. A second small cart moves neither; the allocation is not found yet. The baseline counts it as `ADDON_SRAM`.
- The XIAO Zero is not on the new table: a flash wipes its WiFi and password, so it waits for `provision.sh`.
- The Guition P4's after-suite heap read 2 MiB GC held against 1 MiB on the run before; not looked into.

Next (owner, 2026-11-17): every seed cart goes into the release index as an official store; consoles ship the same carts with optional ones removable and the removal remembered; the Zeros' images carry only the core set and install the rest from the index.

### nikola-j — 2026-11-17

The seed carts are an official store, landed on dev (8ea3b2d2b; owner, 2026-11-17).

- Every release publishes every `system_carts/` cart (apps, games, wallpapers) in its signed `carts-<board>.json`, one content-named zip a cart; a console lists only the entries of its own build (`moybyte.fits`, the page digest) and trusts official entries only from its own signed index.
- Core, never removable (`moy_seed.CORE`, each reason pinned by `tests/test_official_carts.py`): Get Carts, Files, Appearance, Achievements, the Wallpaper slot, Moy Night.
- Consoles ship and seed every cart as before; an optional one can be removed, recorded in `system/removed` so the seed never brings it back, and Get Carts reinstalls it. No format step: the record is a sidecar.
- Zeros carry only the core in the image; a cable flash or `provision.sh` installs the default set (`[roster] install`), and the XIAO brings its installed official carts to a new image after an OTA. Headroom: `docs/perf/image.md`.
- The board pass puts back any perf fixture a removal took off a dev board, and says so.

Board pass on 7531cd29 (same images): tdeck 108/3/0, guition_s3 100/6/0, p4 118/4/0, guition_p4 109/3/0. One perf flag, Sky Run on the Guition S3 (-6.3%), not on a path this touches.

In progress: removal records from the browser page's delete and the C shell's `pkg remove`, pruning old cart assets on a release, Zero users installing official carts from the browser page, and the Guition P4's after-suite heap and the T-Deck's add-on SRAM.

### nikola-j — 2026-11-17

Landed on dev since the last note:

- 7c0bda073: the XIAO's image carries core plus the apps and five games, seeded as a console does (`zero_host.seed_carts`; a removal in `system/removed` holds, `system/seeded` keeps a warm boot cheap). The cable install gives every mpremote call a deadline.
- cd74ae020: the C3 Zero's image carries the core carts alone (`[roster] image = "core"`, install nothing).
- 205ab0540: a board pass mutes the Waveshare P4 too.

On the XIAO's glass, 2026-11-17:
- `/official` install, remove and the core refusal all persist across a reboot.
- After a cable flash the store seeded 19 entries, kept a removed cart out and replaced the old add-on.
- With its console deleted and pointed at a signed LAN mirror, the Zero fetched `moybyte_web-7cf64a….moy.zip` 9 s after boot and served `/p/7cf64a67b406/` again.

### nikola-j — 2026-11-17

A1's last piece is settled by the browser console add-on (f0f00de09, 156b5cf0e, 2026-11-17): the web bundle left the image for a cart in the store, published per release, which answers the question the web-partition spike asked, so the `imgbudget-spike` branch is superseded. The image ledger (`docs/perf/image.md`) is in place; the headroom floors stay 0 by the owner's 2026-11-07 rule, and the four-board pass at 2b45a22bf shows 800–970 KB of headroom on every console board. Closing.
