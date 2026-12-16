# The seed pack in the store (2026-12)

How the carts and apps that are not the OS leave the firmware images and
reach a console's store instead, and how Editor Junior becomes an app cart.
The owner asked on 2026-12-01 ("since more and more carts aren't a part of
the OS, do you want to do the flash memory fix?"); this plan answers it,
written at `4d3a2751` for the owner's review. Every decision below is
PROPOSED until it carries an owner's date; §12 holds the questions only the
owner can answer. The numbers this plan measured are in §11 and nowhere else.

## 0. The decisions, in one list

1. **The image keeps the OS and the core carts.** Every other official seed
   cart leaves `carts_data` (`[roster] image = "core"` on every board, the
   C3's shape today), and so does every app's code that only its app imports.
2. **The official carts travel as ONE file, the seed pack**: the packed roster
   `carts_data` freezes today, written as a file into the board's internal
   store. The image names the seed pack it was built with by digest, as it names
   the browser console page it fits. The boot's seed reads that file in
   place of the frozen module, by today's rules.
3. **Everything that writes an image writes its seed pack**: the website's
   install and a fresh cable flash put it in the store image, a cable flash
   onto a used store pushes it, an OTA downloads it beside the image before
   the swap, and a board that boots without the seed pack it names fetches it
   from its own release.
4. **A new or empty card is seeded offline** from the seed pack on internal
   flash, which never moves to the card.
5. **An official cart a child edited is never written over.** The seed
   records what it wrote; a newer version finds an edited cart and leaves
   it, and Get Carts offers the new one beside the child's copy. A removal
   holds as it does today (`system/removed`).
6. **Editor Junior is an app cart** (`moybyte.junior`) on the desk boards
   and the browser: precompiled `.mpy`, its pictures a file of the cart,
   loaded through a named host object the Editor hands it, refused with
   "Needs an update." when it was built for another host.
7. **The other apps follow Junior one at a time** (Calc first, a cart
   since 2026-12-08; then Paint, Storybook, Music, My Art, Terminal), each
   once its crossings into the shell are cut.
8. **One door step** (STORE_FORMAT 2) records what each store's official
   carts were seeded as, after the backup archive.

## 1. Why

The images are full. `docs/perf/image.md` holds each board's headroom; the
P4 build at `4d3a2751` had less than one cart's worth left (§11, row 1),
and the 10.1" P4s have little more. Two things in every console image are not
the OS:

- `carts_data`, the packed seed roster (`tools/gen_device_carts.py --packed`),
  every official cart but a fixture or an unseeded one, inflated into the
  store at boot by `moy_seed.seed_any`. The image carries it once per OTA
  slot, and the store carries every cart in it again, inflated.
- the code of the apps the shell registers from `runtime/shell/app_decls.py`
  whose modules nothing else imports, and on the desk boards Editor Junior's
  modules (§11, rows 4 and 5; `tests/test_staging_closure.py` is the net
  that derives each board's frozen set).

Removing both from the P4 and the T-Deck images, as a measurement build,
freed the bytes in §11 rows 2 and 3. That is room for the next features
without a partition change, and it ends the coupling that makes a fixed typo
in a game a firmware release.

## 2. What stays in the image

**The OS**: the kernel and its C modules, the boot, the shell and its window
managers, Settings and the update screen (the shell's own, no cart), the
store and its installer (`runtime/carts/cart_index.py`), the Player and the
three tiers, the toolkit, and the Editor: its tabs, the Blocks, Paint, Map,
Scene and Music editors (`console.py`'s lazy editor modules), and the text
editor Notes is a cart over. The Editor is the OS's tool for making carts;
Junior is one way of using it (§5).

**The core carts**, frozen as today's packed roster cut to `moy_seed.CORE`
(Achievements, Appearance, Files, Get Carts, the Wallpaper slot; §11 row 6
gives their packed size). CORE keeps its meaning, the official carts the
shell opens or names by id and a console never removes, and gains one: **the
roster the image itself carries**. `tests/test_official_carts.py` already
holds the set to the code; it also holds `[roster] image = "core"` on every
console board.

**The recovery floor** is what a board shows with no store it can write and
no seed pack:

| what is gone | what the board boots to |
|---|---|
| the card (dead, absent, unreadable) | the internal store, seeded from the seed pack there: the whole seed pack, offline (`boot_carts.load_carts`' `fallback_root`, unchanged) |
| the seed pack (a wiped internal store, a table change) | the core carts, seeded from the image; the seed pack is fetched from the board's release once a network is up (§3.5), and Get Carts lists the official carts meanwhile |
| the internal store itself (it will not open or read) | `moy_seed.embedded_floor`: the core carts read-only, Settings, and the update screen, the desk saying so once ("Changes won't be kept", `Notices.card_trouble` "builtins", with the store's failure exact); a cable flash or an update is the way back |
| room, while seeding (the store opened and read) | nothing: the store stays with the carts it holds, the core carts the shell needs written first where any is missing and fits (`moy_catalogue.seed_core`), the desk saying the store is full ("No room left: delete a cart first"); a built-in that did not fit leaves no folder and is written by a later boot that finds room (owner, 2026-12-16) |

Settings and Get Carts are always there, so a board with a network can always
put its seed pack back, and a board without one still has Wi-Fi setup and the
update screen.

## 3. The seed pack

### 3.1 What it is

One file, `system/seed-<12 hex>.pack` in the board's **internal** store
(beside the carts folder there, as `system/removed` is), the hex the first
twelve of its sha256. It holds exactly the entries `carts_data.CARTS_Z`
holds today, `(title, version, raw-deflate blob)` per cart, behind an index
of offsets, so `seed_packed` reads the titles and versions without inflating
anything and inflates one blob at a time from the file (the heap bound
`tests/test_seed_pack.py` holds stays). `tools/gen_device_carts.py --packed`
writes it as a file beside the module it writes for the core; the board's
build writes the seed pack's digest into the image (one constant, as
`moy_web.page_want` names the page). It is not called the shelf: that word
names the installed carts' record (`installed.json`, `moy_seed.keep_record`).

Packed, the whole roster is a fraction of what the store already spends on
the same carts inflated (§11 rows 6 and 7), so a seed pack costs a store about
two dozen blocks.

**Why one file, not the release's cart zips.** The release already publishes
every official cart as a zip in a signed index (`tools/web_pack.py`), and the
XIAO Zero brings its own to a new release that way (`web_addon.AddonStep` with
`carts`). For a console the file wins on every count that matters here: it
is the form the seed already reads, so the version rule, the kid's saves and
config, the removal record and the progress bar are unchanged; it is one
fetch with one hash, staged and swapped whole, so a cut download leaves the
old seed pack; and it sits on internal flash as a source for any new card. The
zips stay what Get Carts installs from, and what an unseeded official cart
(`"seed": false`) is updated by, as today.

**Why internal flash, even on a card board.** The seed pack is the firmware's,
not the card's: a card is swapped, reformatted or lost, and the next one is
seeded from what the board carries, with no network. The internal store is
on every console board and outlives a card.

### 3.2 A cable flash

- **The website's install and a fresh cable flash** write a store image
  (`tools/store_image.py`): today the browser console add-on and, on the C3,
  `[roster] install`; the seed pack joins them on every board. A store image
  replaces the internal store, so it is written where the store is new, as
  today.
- **A cable flash onto a used board** never writes a store image; it pushes
  the seed pack file through the same channel `tools/board_flash.py`'s
  `install_carts` uses, so a child's carts on internal flash stay. The C3's
  `[roster] install` list becomes its seed pack: one mechanism on every board.

### 3.3 The first boot with an empty or new card

The boot's seed (`moy_catalogue.seed` over `moy_seed.seed_any`) reads the
seed pack the image names from internal flash and seeds the store the carts live
in, card or internal, by today's rules: present unless removed, newer
versions written over unedited ones. A new card is a full seed pack on its first
boot, with no network.

### 3.4 An OTA

- **Fetched with the image.** The release publishes each board's seed pack
  beside its OTA payload, and `latest-<board>.json` names it with its size
  and sha256, so the signature that covers the manifest covers the seed pack
  (`device/moy_ota.py`). The update screen downloads the image into the
  inactive slot and then the seed pack into the internal store as
  `seed-<hex>.pack.part`, checked against the manifest and renamed. The
  update is ready to activate only when both are in.
- **Written before the swap, read after it.** The new image's first boot
  seeds from the seed pack it names, under the boot's "Setting up carts" bar,
  which is what every OTA already does with its frozen roster. The old seed pack
  stays until the new image confirms itself (`device/moy_ota_health.py`);
  the confirm deletes every seed pack the running image does not name.
- **A fetch that fails** fails the download, which the update screen retries
  as it retries the image. An image is never activated without its seed pack.
- **A rollback** boots the old image, which reads its own seed pack, still there
  because nothing was confirmed. Carts the new image already re-seeded stay
  at their newer versions (the seed never writes an older one); a cart whose
  API level is above the old image's waits as "Needs a newer firmware", as
  after today's rollbacks.
- **An update from the card** (the `.bin` in the update folder, `find_bin`)
  takes the seed pack from beside it, named as the manifest names it.
- **The first update into an image that reads a seed pack** comes from an image whose updater
  knows no seed pack. It boots on its core carts with no seed pack, and the step of
  §3.5 fetches the seed pack at once; the carts already in the store stay and
  play meanwhile, because a missing seed pack only means nothing new is seeded.

### 3.5 A board with no seed pack

A `PackStep` of its own: started at the confirm and on every boot whose
image's seed pack is missing, it fetches the seed pack the image names from
the board's own release, waits for a saved network, never runs while a cart
plays, backs off on failure, and on success runs the seed once, under the
radio's "update" hold. A firmware update already brings the browser console
add-on its new image names before the reboot (`runtime/carts/web_addon.py`'s
`fetch`, owner 2026-12-12), and could bring the image's seed pack the same
way, which would leave this step only a board that has none.

### 3.6 An edited official cart

A child edits official carts in place: Moy's Jump is Junior's starter and is
meant to be changed (`docs/junior_learning_2026-12.md`). Today a newer
version replaces the code and art of whatever the store holds, keeping only
`pmem.bin` and `config.json` (`moy_seed_room` in `native/moy_store/moy_seed.c`), so a release
that bumps Moy's Jump would take a child's rules away. This plan fixes that
before anything moves (§9, phase 1).

- **The seed records what it wrote**: `system/seeded`, one line a cart
  folder, the version and a digest of the folder's files as written (the
  manifest, the saves, the tuning and their backups left out). Absent, it
  means nothing is known.
- **A newer version is written only over an unedited cart**: one whose files
  still hash to the digest recorded for its version. The hash runs only when
  a newer version is about to be written, so a warm boot reads nothing more.
  An edited cart is left as it is; its manifest keeps its version, so the
  boot asks again after the next update and leaves it again.
- **Get Carts offers the newer version** of an edited official cart: taking
  it first copies the child's cart into their own namespace (`moy_carts.duplicate`),
  then installs the new one under the id. The
  child decides; the boot never does.
- **A removal holds**: `system/removed` is read by the seed whatever its
  source, unchanged (`native/moy_store/moy_removed.h`).

## 4. Junior and the apps: code in a cart

### 4.1 How an app's code loads from its cart

An app cart's modules live in its folder under `lib/`, and the shell's entry
import (`console_spine._resolve_app_entry`) puts that folder before the
frozen modules on the path for the import, then takes it off. A module name a
cart carries is one the image does not freeze (the frozen set is found
first): `tests/test_staging_closure.py` gains the check over every official
app cart. On the host the modules stay where they are, in `runtime/`, and
the host imports them as today; the cart's `lib/` is the release's and the
boards'.

**`.mpy`, compiled by the release, not source.** Measured on the Waveshare
P4 (§11 rows 8 to 11): source compiles at every first open, an order of
magnitude slower than `.mpy` and holding more than twice its heap after the
import; frozen is nearly free and stays the floor `.mpy` is measured
against. `.mpy` is bytecode, the same on every chip, and depends only on
the pinned MicroPython's `.mpy` version, which the boards and the browser
share (one pin, `tools/upstream_pins.env`). The release builds the cart's `lib/*.mpy` from the
modules in `runtime/` with that pin's `mpy-cross`; the repository holds no
`.mpy`.

**A first open is slower from internal flash than from a card** (§11 rows 9
and 11): the importer reads an `.mpy` in small pieces, and each costs more
through the internal LittleFS. Two levers, neither needed for Junior to land:
read each `.mpy` whole before the import, and the code area
(`native/moy_store/code_area.md`), where an installed cart's `.mpy` files lie in
mapped flash as a ROMFS image and their bytecode runs in place as frozen
code runs. It answers §12's question 5 with no table change.

**Trust.** An app cart's code runs with the shell's reach, so it is loaded
only when its folder's files hash to what the seed recorded for its version
(§3.6): the seed pack's, whose digest the signed manifest names. A copy edited,
planted on a card or carried from another board is not loaded as an app; the
launcher says why ("Needs an update." for another host, §4.4; "changed on
this console" for an edited one).

### 4.2 The host contract an app editor needs

Junior is a workspace of the Editor today (`runtime/editors/junior.py`,
`editor_desk.EditorDesk.junior_view`), built as `Junior(ws, desk)` and
reaching into the Workstation for what it needs. As an app it gets one
object, the Editor's host, and imports no shell module. The interface is
what Junior uses today, grouped by what it is for:

| for | today | the host's verb |
|---|---|---|
| the frame | `ws.request_frame`, `ws.mark_dirty`, `ws.defer` | `frame()`, `dirty()`, `later(fn)` |
| the program | `ws.block_ui` (the Blocks tab's editor, its undo and save), `ws.history`, `app.save_current`, `app.reload` | `blocks()`, `history()`, `save()`, `restart()` |
| the cart | `ws.cart`, `ws.run.project`, `ws.sheet`, `ws.carts_store.save_flags`, `ws.with_sd`, `editor_app._path` | `cart()`, `project()`, `sheet()`, `save_flags(f)`, `store(fn)`, `path()` |
| the playtest | `editor_app.playing`, `junior_run`, `junior_play`, `leave_junior`, `ws.run.audio`, `desk._game`, `desk._origin` | `playing()`, `run()`, `play()`, `leave(tab, block)`, `audio()`, `game_rect()` |
| input and focus | `ws.wm.input_holder`, `ws.wm.move_focus`, `ws.pointer.down`, `ws.tpad.row`, `ws.pause.open`, `touch_pad.letter` | `holds_keys()`, `focus(d)`, `pointer_down()`, `pad_row()`, `paused()`, `pad_letter(b)` |
| the look | `ws.look.live`, `ws.icon_spec`, `ws.draw_icon`, `ws.ns` | `look()`, `icon(...)`, `strings()` |
| the console | `ws.system.get/set`, `ws.ach.award` | `setting(k)`, `set_setting(k, v)`, `award(id)` |

And the other way, what the Editor calls on Junior: the class and
`minimum()`, `draw`, `handle_input`, `handle_pointer`, `step_tab`,
`start_level`, `commit` and `words`, plus three verbs of `junior_rules`
(`page_of`, `LEVEL`, `unreadable`) that `editor_app` uses for the band over
a cart taken out of Junior. Those go with the cart: the band asks the Junior
app, and where none is installed there is no band, because there is no
Junior to go back to.

Junior also imports modules of the Editor and the toolkit by name (the
editors' paint, map, scene and music models, `blocks`, `blocks_catalog`,
`audio`, `clip_record`, `view_host`, `iconsets`, `block_pictures`,
`ui_draw`, `ticks`, `moy_carts`). Those names and the names it takes from
them are part of the contract as much as the host's verbs are.

The interface lands first with Junior still frozen (§9, phase 5a), so the
refactor is tested where it is today and the move is a staging change.

### 4.3 Its pictures as a cart file

Junior's pictures are one mask font, `native/moy_ui/icons/junior-48.fnt`,
which the desk images freeze in their font data and `iconsets.junior` loads
through `ui_draw.font_load`, which takes bytes. The cart carries the file and
the host's `icon_file(name)` reads it from the cart's folder; nothing in the
loader changes, and the handhelds and the image lose the file. `block_pictures`
(the 16x16 block pictures the Blocks tab draws too) stays in the image.

### 4.4 A Junior built for another console

The image carries `HOST_LEVEL`, one integer for the Editor's host contract,
and the app cart names the level it was built for (`"moybyte": {"host": N}`,
a new Moybyte field beside `api`). A test fingerprints the contract (the
host's verbs and the names Junior imports, with the `.mpy` version) and fails
when it moves without a bump, as `tests/test_api_level.py` does for the API
level. The Editor opens Junior only at its own level:

- **an older Junior** (a card from an older board, a rollback, the first
  update before its seed pack lands): "Needs an update.", the compiled carts'
  notice (`native/moy_wasm/README.md`, "A cart built for a newer console")
  and the full Editor opens instead; the seed pack brings the matching Junior;
- **a newer Junior**: "Needs a newer firmware" (`moy_store_base.api_text`'s
  wording);
- **an `.mpy` the importer refuses** (another `.mpy` version) reads as the
  older case.

The release builds Junior with the image, so a board on one release never
holds a mismatched Junior from its own seed pack.

Junior is optional: a console without it opens a Junior cart in the full
Editor, as a handheld does today. It is official and seeded on the desk
boards and the browser (`targets`), and its removal holds like any other.

### 4.5 The other apps

Paint, Storybook, Music, My Art and Terminal are system apps whose
modules only they import on every console board (§11 row 5); Calc, the
sixth, became a built-in app cart on 2026-12-08 (#320). They follow
Junior the same way, one per landing, each with the host it needs (most need
nothing beyond the app API's contexts, `docs/app_api_v1.md`). Two crossings
come first: the shell's media status calls `music_app.follow`
(`runtime/shell/console.py`), and My Art shares `drawing_pages` with
Paint. Each is cut into the shell or the shared module before its app
leaves. Files, Get Carts and Appearance are core and stay.

## 5. The browser console

It already keeps its carts as files: a visit seeds its store from the
bundle's cart folders (`moy_seed.seed_folders`, `adopt_bundle`), which is its
seed pack. Two changes: the web runner's frozen set drops Junior's modules and
the apps' as the boards' does, and the bundle carries the Junior cart with
its `.mpy` (the web runner's MicroPython is the boards' pin, `tools/upstream_pins.env`). A board's own
page (the add-on) is the same pack and gains the same.

## 6. Each board's store

What a store holds beside its carts after this plan: the add-on where the
board keeps one, the seed pack, and during an update a second seed pack. §11 row 12
is `tools/store_image.py --check` at `4d3a2751`.

| board | carts live on | internal store with no card |
|---|---|---|
| T-Deck, CoreS3, Guition S3 | the card when one mounts, else internal flash | the add-on, the seeded carts and a seed pack fit, with room to spare; two seed packs during an update fit |
| Waveshare P4 | the TF card when one mounts, else internal flash | room for everything, many times over |
| Guition P4, Elecrow P4 | the TF card when one mounts, else internal flash | the add-on leaves too little for the seeded carts (true today); the seed pack fits beside the add-on, the inflated carts do not |
| XIAO Zero, C3 Zero | internal flash | as today: the XIAO's image roster and the C3's install list become their seed pack in the last phase |

**Where it does not fit** (the 10.1" P4s with no card): the seed stops while
the store keeps a reserve, as the Zero's does (`zero_host.SEED_RESERVE`,
`seed_packed`'s `room`), the boot says the store is full, and the desk says
to fit a card. Nothing is lost: the seed pack is there for the card. Making their
browser console online, as the C3's is (`docs/web_console_online_2026-11.md`),
would give back the add-on's blocks; it is §12's question 3.

Junior lives on the desk boards alone, whose stores (the cards, the Waveshare's
internal store) hold it.

## 7. Migration: one step through the door

The store's format is unchanged by the move itself: the official carts are
already folders in every store, and only where they are seeded from changes.
The seed pack is a new file on internal flash, read only by the seed. What does
change is §3.6's record, and filling it for a store seeded before it is a
one-shot pass over the store, which is the door's job (CLAUDE.md, "A store
format change goes through ONE door"):

- `STORE_FORMAT` 2, and `FORMAT_STEPS[1]` in `runtime/carts/moy_seed.py`:
  for each built-in folder whose manifest is at the seed pack's version, hash its
  files; equal to the seed pack's entry, it is recorded as unedited; different,
  it is recorded as edited. A folder at another version, or a store opened
  with no seed pack, records nothing, so a newer version is written over it by
  today's rule. The backup archive (`runtime/carts/moy_backup.py`) is
  written before the step, as for every step, so a child's edit that the
  step cannot see is in the archive; no archive, no step.
- Its test takes `tests/fixtures/store_trial/` through the step with one
  built-in edited and one not, and holds the record and the next seed to
  each (`tests/test_store_one_body.py` opens the fixture on every tree).
- A store ahead of the firmware is left alone, as the door leaves one today.

## 8. Risks, and what catches each

| risk | how it is caught |
|---|---|
| **an empty shelf after an update** (the launcher lists only the core: the pack did not come, or not the one the image names) | an image is never activated without its seed pack (§3.4); a missing one is fetched (§3.5); meanwhile the store's carts stay and play. A host test boots an image that reads a seed pack on a store with no seed pack, one with the old one and one with the new one; the board pass's suite checks the seed pack the image names is present after the flash and that the launcher lists the roster |
| **a lost child's cart** | the seed writes only over an unedited cart (§3.6), and the door step's archive comes first (§7). Tests: a seed over an edited folder leaves it byte for byte; the step's fixture test; Get Carts' "keep mine" copy test |
| **a slow first open of an app** | `.mpy`, not source (§11 rows 8 to 11); Junior is opened from the Editor, which shows the window while it imports. The perf pass's roster gains Junior's first open on the P4s, so a regression shows in `docs/perf/ledger.md` |
| **a card swapped between boards** | the seed pack stays on the board, so a card's carts are re-seeded by the board's own seed pack only where the board's version is newer; a cart above the board's API waits as "Needs a newer firmware"; an app cart is loaded only at the board's host level and at a digest the board's seed pack recorded (§4.1, §4.4); the board stamp (`moy_seed.stamp_board`) already drops the device's own rows |
| **a rollback with newer carts** | as today's: the seed never downgrades; the old image's API gate refuses what it cannot run |
| **a store too small** | §6: the seed's reserve, the full-store notice, and `tools/store_image.py --check` in preflight over the seed pack as well as the add-on |
| **an app module left frozen and in the cart** | the staging closure check over the official app carts (§4.1) |

## 9. Phases

Each lands alone, on `dev`, with its tests; each that changes an image takes
a board pass.

1. **The edited copy is kept.** The seed's record (`system/seeded`, in
   `native/moy_store/moy_seed.c` and its Python face), the rule, the door
   step and Get Carts' "keep mine". Fixes a hazard that exists today.
   Tests: `tests/test_seed_pack.py`, `tests/test_seed_carts.py`, a store
   trial step test, Get Carts' copy.
2. **The seed pack file.** `tools/gen_device_carts.py` writes it, the image names
   its digest, the boot seeds from it when it is there (the frozen roster
   still in the image as the fallback), `tools/store_image.py` and
   `tools/board_flash.py` write it. Tests: the seed pack's form and heap bound
   (`tests/test_seed_pack.py`), `tests/test_store_image.py`,
   `tests/test_device_boot.py`'s fake store with and without a seed pack.
3. **The release publishes the seed pack and the OTA brings it**: the manifest
   names it, the download writes it, the confirm prunes, `PackStep` fetches
   a missing one. Tests: `tests/test_ota_manifest.py`, `tests/test_moy_ota.py`,
   `tests/test_web_addon.py`'s pattern for the step, `tests/test_release_seed.py`.
   Released once before phase 4, so most boards carry a seed pack already.
4. **The images drop the non-core carts**: `[roster] image = "core"` on every
   console board, the frozen fallback gone. Tests:
   `tests/test_official_carts.py`, `tests/test_device_seed_parity.py`, and a
   board pass on every console board with an empty card and with none.
5. **Junior is an app cart.** (a) The host object, Junior still frozen; (b)
   `+system_carts/moybyte.junior.moy/` with its pictures, the release's
   `.mpy`, the `lib/` import, the host level and its notices, the desk
   boards' and the web runner's frozen sets without it. Tests:
   `tests/test_junior.py` through the host, `tests/test_junior_micropython.py`
   importing the cart's `.mpy` under the desktop MicroPython, the browser
   e2e of the Editor, and the P4s' board pass.
6. **The other apps**, one landing each, after their crossings (§4.5).
7. **The Zeros take the seed pack**, the XIAO's image roster and the C3's install
   list folded into it.

## 10. What this plan does not change

The `.moy` format, the cart index and Get Carts' installer, the unseeded
official carts (`"seed": false`) and their updates, the test fixtures (pushed
by the tools that run them), the browser console add-on's route, and the
store's layout. The seed's rules are today's; only their source moves.

## 11. Measured for this plan

Taken 2026-12-01 at `4d3a2751` (dev). Images built from the worktree with
`tools/board.py pass p4 tdeck --build-only` and read from the image
ledger's records (`tools/image_ledger.py`); the "without" builds were the
same tree with `carts_data` cut to the core and the app-only modules denied
in board.toml, a throwaway change never committed. Load times on the
Waveshare P4 (MicroPython 1.28, `.mpy` 6.3, carts on its TF card), from a
test cart holding a copy of Junior's seven modules, removed afterwards; each
row is the range of three runs (frozen: four), importing all seven after dropping them
from `sys.modules`.

| # | what | P4 | T-Deck |
|---:|---|---:|---:|
| 1 | image / slot, HEAD | 6,801,248 / 6,815,744 B (headroom 14,496 B) | 6,065,888 / 6,291,456 B (headroom 225,568 B) |
| 2 | image without the non-core carts and the app-only modules | 6,480,864 B (headroom 334,880 B) | 5,804,576 B (headroom 486,880 B) |
| 3 | bytes that leave the image (2 against 1) | 320,384 B (frozen Python 301,800, merged C strings 16,812) | 261,312 B (frozen Python 246,345, merged C strings 13,729) |
| 4 | frozen `.mpy`: `carts_data` / Junior's six modules that leave (`junior_rules` stays with the Editor until 5b) | 104,304 / 58,706 B | 104,303 B / not frozen |
| 5 | frozen `.mpy`: the app-only modules of Paint, Storybook, Music, My Art, Calc, Terminal (13 modules) | 120,383 B | 120,370 B |
| 6 | packed roster, every seeded official cart / the core alone | 22 carts, 103,711 B / 5 carts, 5,947 B | same |
| 7 | the store's blocks for the seeded carts inflated, beside the add-on's 616 (`store_image.py --check`) | 207 blocks of 4 KiB | 207 blocks |
| 8 | Junior's import, frozen | 10-12 ms; 14 KB allocated | - |
| 9 | Junior's import, `.mpy` from the TF card / from internal flash | 151-154 ms / 623-624 ms; 92 KB allocated, 26-27 KB held after | - |
| 10 | Junior's `.mpy` size, seven modules | 73,604 B | - |
| 11 | Junior's import, `.py` from the TF card / from internal flash | 1,078-1,105 ms / 1,521-1,528 ms; 148-150 KB allocated, 65-67 KB held after | - |
| 12 | internal store with no card, blocks free after the add-on and the seeded carts | 3,961 | 105 (CoreS3 and Guition S3 the same; the 10.1" P4s: the carts do not fit) |
| 13 | reading `junior-48.fnt` (19,495 B) from the TF card | 25 ms | - |

## 12. Questions for the owner

1. **The edited copy (§3.6).** Is "never written over, Get Carts offers the
   new one beside the child's copy" the rule, or should a newer Moy's Jump
   arrive as a second cart on its own?
2. **CORE as the image's roster (§2).** Five carts stay frozen. Should a
   first game (Brick Siege, say) stay in the image too, so a board with a
   wiped store and no network still has something to play?
3. **The 10.1" P4s with no card (§6).** Make their browser console online
   like the C3's, so their internal store holds the carts, or keep "fit a
   card"?
4. **Junior on the handhelds.** Junior opens on a desk only. As a cart it
   could reach a handheld later with a layout of its own; is that wanted, or
   does Junior stay a desk app?
5. **ROMFS (§4.1).** Answered (owner, 2026-12-04, #320): every tier runs its
   installed code in place; `native/moy_store/code_area.md` is the design.
6. **The other apps (§4.5).** The five left, or only the big three
   (Storybook, Paint, Music), leaving Terminal frozen? (Calc is a cart.)
