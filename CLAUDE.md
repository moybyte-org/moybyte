## START HERE — what are you about to touch?

This file is a MAP. Find your row, read the authority it names, then come back
for the rules.

| you are about to… | read FIRST | the thing that bites |
|---|---|---|
| drive, flash, test or screenshot a board | the `on-glass` skill (`tools/board.py`) | the boards' line-state rules are OPPOSITE (`[serial]` in board.toml is the authority); a port another process holds is somebody's session |
| chase a performance number | the `perf` skill, then `docs/perf/levers.md`, `docs/perf/ledger.md` and `docs/perf_native_gap_v1.md` (#77) | the ledger is GENERATED from board-pass records, never hand-edited; per-board verdicts do not transfer |
| change a draw verb / the raster | `docs/surface_model_v1.md` §4, then `device/device_canvas.py` | ONE canvas class runs on every tier. `tools/p4_conformance.py` is the only check that reaches the real C on real glass |
| add or port a board | `docs/board_port_guide.md` (`tools/new_board.py` makes the board from your answers; the walk, and its "What to take" list), then `docs/board_ports_2026-08.md` for the direction | shared bodies are taken, not copied; a lever a board lacks is ABSENCE, never 0; `git add` the board's modules BEFORE its first build or the stager prunes them |
| touch an ESP32-P4 board | that board's README, then `native/p4/` | the panel is a board DEFINE (`MOY_DSI_PANEL_*`); compositors `native/moy_glass/moy_present_*.c`, PPA canvas `device/p4_canvas.py`, P4 tier `device/p4_desktop.py` over `device/desktop_spine.py` — a fix lands once |
| touch a panel flush | `native/moy_flush/moy_flush.c`'s header | "every clause was a race once"; `tests/moy_flush_harness/` compiles it with no board |
| touch SD or the panel bus | that board dir's README | the two drivers share one SPI host; a per-op teardown hangs the board with no panic |
| change the shell / a WM / an app | `runtime/README.md`, `docs/app_api_v1.md`, `docs/theme_and_shell_2026-11.md` | pixel goldens are the net, and every row draws through the toolkit: a layout formula moves the T-Deck's 320×240 too. A surface scrolls and draws text through the public verbs (`ui.scroll`, `ui.text_view`) and gets its fast frames from the engine: a surface with its own scroll state or frame path is the duplication the owner chose to fold back (2026-10-29, after v0.15.1), never a pattern to copy |
| add or change a name a cart or app can use | `docs/api_reference.md` (its row and `docs/app_api_v1.md` §2's rule), `docs/moy_cart_api.md`, and SPEC.md in moy-spec | the verb table is a PUBLIC spec; Python and Lua must agree verbatim |
| touch a compiled (wasm) cart or the tier | `native/moy_wasm/README.md` (its "Decisions the tier rests on"), then `experiments/wasm_aot/README.md` | the ABI is moy-spec's (proposals/wasm-runtime.md), the measurements are **#158**, and how a host EXECUTES a module never enters the spec |
| touch `native/moy_wasm/` | its README | VENDORED from our WAMR fork (`make vendor-wamr`, pin in `native/moy_wasm/wamr_pin.h`): fix the fork and re-vendor, never edit the copy; a board TAKES or denies it in board.toml |
| change the PICO-8 importer or its Lua shim | `PICO8.md` and `p8_lua_port.py` in moy-spec | `tools/p8_lua_port.py` is VENDORED (`make vendor-p8-import`); the net is `make -C libmoy p8-carts`; a board-only failure is usually frame cadence (`run_cart --dt`) |
| touch audio | `native/moy_audio/libmoy/UPSTREAM.md` | VENDORED — fix it in moy-spec and re-vendor |
| touch multiplayer | `docs/netplay_v1.md` | the payload is INPUTS, never state; a missing input STALLS, never extrapolates |
| touch the browser build | `firmware/web_runner/`, `docs/moycore_direction.md` | two web modes, no crossover; where a page is SERVED from decides where its carts live |
| write anything a user reads (release notes, site, store, labels) | `.claude/rules/words.md` | short, and an agent that didn't write it reviews it for AI-sounding text before it lands |
| edit any document | `.claude/rules/docs.md` (loads with any `.md`) | `tools/check_docs.py` resolves paths and pins duplication, but cannot see a sentence go FALSE |
| open, close or comment on an issue | the `issues` skill | `make sync-issues` after every issue mutation |
| cut a release / publish a channel / push to master | the `release` skill | `make release` IS the release: it merges, tags, builds every image and publishes them to R2 (os.moybyte.com/releases/), the moment devices are offered them; never push to master anything a board can run |
| push anything | `tools/preflight.sh` | **`make test` is not the CI job**: preflight adds the steps that compare DERIVED artifacts (the browser console's pack and the digest each image names, moy-spec's `runner/`, `ports/p8`) to their sources, in CI's order, and runs the host suite in CI's OS (ubuntu 26.04, Python 3.11: `tools/ci_image/`; `--native` runs it here). moy-spec has its own, whose wasm half runs in a PINNED emscripten container (emcc is not byte-reproducible across versions). Preflight and CI both run pytest under xdist, then the tests marked `serial` (a test that needs the wall clock to itself) alone: a serial CI beside an xdist preflight let `test_notes_typing_allocates_nothing` pass in one and fail in the other, and v0.15 shipped with it red (fixed in b0d015bb). Preflight is the gate before every push, for dev and master alike, and its browser lane (`--web`) the only run of the browser suites; board images and board passes run here too. GitHub Actions is a second opinion on the host suite alone, nightly on dev and on each release tag (`.github/workflows/ci.yml`). GitHub is the home again, GitLab a private backup every push also goes to (owner, 2026-12-15; GitHub flagged the organisation on 2026-11-28 and restored it). A green preflight stamps the commit it checked, and the `pre-push` hook (`make hooks`) refuses a push of dev, next or master without that stamp (the `release` skill), and an agent's push of any other branch to origin but through `tools/ship.py` |

**Four rules that outrank anything below.** Host and device are ONE codebase, not
a port — a drawing change lands in the one canvas class or the "one cart, every
tier" contract breaks. A number that MEASURES the system belongs in a
generated ledger under `docs/perf/` or its issue, never in prose. A board that lacks a lever reports `None`, never `0`. And a mechanism
promoted into one body needs an executable guard, or it rots silently.

**Docs say what IS.** Decisions keep their dates and commit hashes; status
("pending", "not yet verified") goes to an issue, which has state. When you
change behaviour, grep the vocabulary you moved and correct every claim it
made false, in place. The rest is `.claude/rules/docs.md`.

| numbers about… | live in |
|---|---|
| per-cart fps and frame ms, the desk idle, heap and window drag, per board | `docs/perf/ledger.md`, GENERATED by `tools/perf_ledger.py` from the records of ONE protocol, never mixed (owner, 2026-11-15): `pass`, taken inside each board's on-glass suite (#351 P4) and gated against the board's own history (P5, `tools/perf_accept.py` for an intended move) |
| the frame budget model, shipped / reverted / open levers | `docs/perf/levers.md` |
| the story behind a cart number: a bisect, an A/B, a deep dive | comments on **#66** |
| the P4 port, its transitions and image cost | **#58** (its desk numbers are the ledger's) |
| cross-board strategy, A/B benches, ranked levers | `docs/perf_native_gap_v1.md` (**#77**) |
| the Lua/moycore tier | **#67** |
| the compiled tier | **#158** |
| a board's image, part by part, and its headroom | `docs/perf/image.md`, GENERATED by `tools/image_ledger.py` from the board builds' records; the build prints the current headroom |

## What this repo is

Moybyte is an operating system for ESP32 boards: a console whose software is
cartridges, running as firmware on the boards below, in a host simulator and in
a browser. **`.moy` is the only cart format** (the `.moyproj` SDK was deleted
2026-07-31; the block compiler is `runtime/editors/blocks.py`; do not reintroduce it).

- `runtime/` — the host reference of the console (launcher → Player → tabbed
  Editor), staged into every board image. `runtime/README.md` is the file map.
- `firmware/` — one dir per build target, each README the authority on its
  hardware: `lilygo_t_deck_plus_mainline/` (T-Deck, `tdeck`),
  `esp32_p4_wifi6_touch_lcd_7b/` (Waveshare P4, `p4`), `guition_jc3248w535/`
  (`guition_s3`), `guition_jc8012p4a1c/` (10.1″ P4, `guition_p4`),
  `elecrow_crowpanel_p4_10_1/` (Elecrow 10.1″ P4, `elecrow_p4`),
  `m5stack_cores3_se/` (M5Stack CoreS3 SE with a gamepad, `cores3`), the headless
  `seeed_xiao_esp32s3_zero/` (`xiao_zero`, #41) and its ESP32-C3 variant
  `esp32c3_zero/` (`c3_zero`), and `web_runner/`. The ids are
  each board.toml's `[board] ota`, the name every tool takes.
- `device/`, `native/` — the device tier and the C modules every board stages.
- `system_carts/*.moy` — the seed carts (manifest + main + config), which each
  release also publishes as its official carts, but for the test fixtures
  (`"moybyte": {"fixture": true}`), which only the host seeds and a board
  tool pushes for its run. An official cart marked `"seed": false` is
  published but seeded nowhere; all but `moy_seed.CORE` are
  removable (`.claude/rules/carts.md`).

**Where a piece belongs (owner, 2026-09-26).** What a cart author needs to make
a game for every moy host — the verb table, libmoy, the bindings, the CLI,
conformance, starter templates — goes to moy-spec. moybyte-org's installable
carts live in one repo, moybyte-org/carts, each under the licence in its own
folder (#230); user carts go through the planned store (#122–#124). How a console runs them
stays here: boards, shell, store, OTA, per-chip compiling and signing, and the
seed set (`system_carts/`: the shell's apps and wallpapers, Python-only games,
and the fixtures the perf ledger and parity harness use, which no image
carries). moy-spec is a game
console spec, not Moybyte's: an app feature goes in a Moybyte-side field
(`docs/moy_cart_api.md`).

The shipped shell is the **2026-07 shell** (everything-is-a-process; spec
`docs/shell_ux_v1.md`). **One version ladder**: the firmware's
(`moy_ota.FIRMWARE_VERSION`, cut by `make release`, shown by its `label`).
Docs, plans and shell generations are DATED, not numbered; archived plans keep
their `v0_N` names under `docs/history/`. Two format names stay on purpose: the
`.moy` format and the indexed-canvas contract (`v04`).

## Settled — reopening one means arguing with its doc

- `docs/surface_model_v1.md` is the presentation contract for every backend; its
  §8 graveyard is closed (a new backend implements §4, it does not invent an
  invalidation mechanism) and carries the why-not-LVGL decision. The
  fine-grained damage architecture was KILLED by its own review — its draw
  loops iterate the VIEWPORT, so its evidence had no power; §14's focused-window
  content freeze is what survived. One invalidation mechanism, not six.
- `docs/board_ports_2026-08.md` declines a driver registry/ABI and codegen.
- **A store format change goes through ONE door (owner, 2026-11-11; it
  replaced 2026-09-07's "no migrations until there are users").** The store
  carries a stamp (`store.ver`, `moy_seed.STORE_FORMAT`), and `sweep_store` is
  the door. A format change ships as a `FORMAT_STEPS` step with a test over
  `tests/fixtures/store_trial/`. The backup archive (`runtime/carts/moy_backup.py`)
  is written before any step, and no step runs if it can't be. The bar is the
  warm read of that one stamp. A legacy reader beside the door is still
  refused: the three one-shot passes deleted on 2026-09-07 stay deleted, and
  the picture pass that missed the warm bar cost a Guition a 196-second boot.
- The kernel is C and our apps stay Python (owner, 2026-10-06 and 2026-09-27):
  `native/moy_kernel/README.md` holds the kernel's decisions and why.
- `docs/os_2026-11.md` is the OS design (owner, 2026-11-01, tracker #246):
  the overview every agent reads (the principles, the trust ladder, the
  per-board table, the owner's answers and the six phases of work), with one
  area doc per phase group in `docs/os_2026-11/` (its §8 maps them). It carries
  what stands of `docs/history/moybyte_console_plan_2026-07.md` (positioning, the canvas
  contract, safety); the rest of that plan is historical. `docs/history/` is
  history, not direction.

## Working here

```bash
make setup                 # venv + pip install -e '.[dev,sim]' (hermetic)
make test                  # pytest; one file: .venv/bin/python -m pytest tests/x.py -k name
tools/preflight.sh         # what CI runs, in CI's order -- before pushing; builds every board image when the change reaches firmware
python tools/simulate_desktop.py [--cart system_carts/moybyte.star_catcher.moy]
tools/board.py ports       # which board is on which port, and who holds it
tools/board.py pass tdeck p4  # from a worktree: build, flash, boot, suite, perf -- one table
tools/repro_check.py tdeck    # a board built twice from clean, its images compared byte for byte
tools/worktree.py new NAME    # .claude/worktrees/NAME, builds and tests as is; `rm NAME` removes it
tools/worktree.py prune       # removes every worktree whose work is on dev and nobody works in
tools/prune_branches.py --dry-run  # the branches on origin, gitlab and here whose tip is on dev or master
tools/ship.py --body REPORT   # a work branch to origin, then gitlab, and its pull request to dev
```

- **A board's image builds in Docker** (the board stage of
  `tools/ci_image/Dockerfile`, which every `build.sh` enters itself), never
  silently on the machine's toolchain: `MOYBYTE_BUILD_NATIVE=1` chooses that.
- **Attached boards are test resources, not a permission gate**: drive, flash
  and measure without asking (the `on-glass` skill). Never open a port another
  process holds — `tools/board.py` refuses and names the holder.
- `dev` is where work lands; `master` is what users get. Commit by pathspec
  (`git add <files>`, never `-A`: the checkout is often shared), one commit per
  landed outcome. No model identifiers in commits or files.
- Comments and docs state what IS; the story of a change goes in its commit
  message.
- **A worktree goes once its work lands** (owner, 2026-11-15): each is ~700 MB
  before its board builds, and 35 left behind filled the disk. A push runs
  `tools/worktree.py prune` (`.claude/settings.json`'s hook); it keeps a tree
  with changes, unlanded commits, a process working in it or running a script
  that names it, or one used in the last four hours: made, committed to, an
  image built, a board driven (a worker between commands holds no process). A push of dev or master then runs `tools/prune_branches.py`,
  which deletes on origin, gitlab and here every branch whose tip is on
  origin/dev or origin/master, but master, dev, next and a branch a worktree
  has checked out.
- **Every turn re-reads the whole conversation**, so a session's cost is turns ×
  context. Find code with `grep -n`, then read the range you need; never read a
  file over ~20 KB whole, and never read session transcripts under `~/.claude`.
  Wait for a build or a suite by running it in the background and taking its
  completion notice, never a `sleep`/`until` polling loop.

## Where the rest lives

**Path-scoped rules** (`.claude/rules/`) load when you touch matching files;
**skills** (`.claude/skills/`) load by name or when a task matches them.

| rule | loads with | | skill | for |
|---|---|---|---|---|
| `boards.md` | `firmware/**`, `device/**`, `native/**`, board tools | | `on-glass` | ports, driving, flashing, pushing, screenshots, suites, recovery |
| `shell.md` | `runtime/**` | | `perf` | measuring fps, the meters, the settled levers |
| `rendering.md` | canvas, `ui`/`ui_draw`/`chrome`, `*_layer` | | `issues` | the issue mirror and the ledger bodies |
| `carts.md` | `system_carts/**`, cart API, Lua tier, audio | | `release` | branches, OTA channels, `make release` |
| `web.md` | `firmware/web_runner/**`, sync RPC, webhost | | | |
| `ota.md` | `device/moy_ota.py`, release and signing tools | | | |
| `netplay.md` | `native/moy_play/moy_match*`, `runtime/run/players.py` | | | |
| `testing.md` | `tests/**` | | | |
| `docs.md` | any `.md` | | | |
| `words.md` | release notes, site, carts, `runtime/**` | | | |
