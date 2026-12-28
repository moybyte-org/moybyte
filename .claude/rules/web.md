---
paths:
  - "firmware/web_runner/**"
  - "runtime/carts/moy_sync.py"
  - "runtime/**/web_*.py"
  - "device/moy_web*.py"
  - "tools/*web*.py"
  - "site/os/**"
  - "tools/os_site.py"
---

<!-- The wasm console, the sync RPC, and the two web modes. -->

### Third target: the web runner + the moy-spec repo (#151/#170)

`firmware/web_runner/` is the MicroPython-WASM build of the same console. Its
build script and `docs/moycore_direction.md` say how it works;
`docs/history/moycore_plan_2026-08.md` is the walked plan. What neither the code
nor those docs will warn you about:

- **The wasm RASTERIZES — the browser is not the GPU** (moycore stage 4). No board
  lever is reimplemented here: bounce pump, DPI ping-pong, GDMA, PPA and PSRAM
  pooling are probe-guarded and simply absent. **`blit_cover` is NOT optional on a
  565 system canvas** — `wallpaper._backdrop_blit` probes for it and otherwise
  expands a palette-INDEX buffer that does not exist, drawing nothing: a black
  desk with correct chrome on top, which is exactly what the first build did.
- **A board serves the bundle from the browser console ADD-ON CART, or
  boots it through the LOADER, and only the pack its image names**
  (2026-11-17; `native/moy_net/moy_page.h` is the authority). Every board's
  build packs the bundle (`moybyte_web.pack`, `tools/gen_web_blob.py
  --pack`) and bakes into the image two sha256s of the pack, its body's
  (its identity) and the whole file's, and the loader page
  (`firmware/web_runner/loader.html`); the release publishes the cart beside
  the payload (`.claude/rules/ota.md`). A board whose board.toml declares its
  console online (`[web] console`: every board) keeps no
  add-on unless its owner chose Works offline, in the page's Settings or a
  console's own (`runtime/carts/console_copy.py`,
  `firmware/web_runner/offline_link.py`; a copy an older firmware left goes by
  its owner's answer on the page alone), and its `/` is the loader;
  every board's `/loader.html` is too. `docs/web_console_online_2026-11.md`
  §3 and §4 are how it picks a source; what bites is that it runs nothing
  whose sha256 is not the whole-file digest `GET /sync` names, a read from
  its own cache included, and that a local image's mirror is this
  machine's port 8321, where the `moybyte-packs` user unit serves every
  local build's pack from the machine's console store, or a `serve.py` that
  took the port does (`tools/packsrv/README.md`). A board whose board.toml says nothing HAS THE ADD-ON BY DEFAULT
  (owner, 2026-11-17): the website's install writes it into the board's internal
  store (`tools/store_image.py`; a board on a card moves it there on its
  first boot, `moy_seed.bring_addon`, which takes other pages' add-ons off
  both stores), and an update over the air installs the one its new image
  names before the reboot (owner, 2026-12-12: `runtime/carts/web_addon.py`'s
  `fetch`, from the update screen's download), unless its owner removed
  it; where the pack does not fit the store's free space beside the image
  and the room a console keeps for its owner's carts (`web_addon`'s
  `CONSOLE_RESERVE`: an internal store of a few MB, a board with no card or
  with Use SD card off) the update records that
  (`system/addon_room`) and installs the image alone, and Get Carts
  installs it once the room is there. A cable flash leaves the store
  alone. Any removal of it (Get Carts, the
  shelf, `pkg remove`, a page's delete) records the console as one line of
  `system/removed` (`moy_seed.ADDON_LINE`, `native/moy_store/moy_removed.c`),
  which installing one from Get Carts drops. Where the one that fits is
  there, every other add-on folder goes once the image confirms itself
  (`tidy`), housekeeping that records no removal, so a rolled-back image
  still finds its own. A Zero honours the record too,
  and its root links the way back (`device/zero_host.py`'s `way_back`). Any
  other pack is "needs its page updated", none is "install it from Get
  Carts", so "which console is this board serving?" is still answered by its
  firmware version alone. Changing a web build means
  `firmware/web_runner/build.sh`, then rebuild, reflash and install the add-on
  that fits (`tools/board.py BOARD addon`). The pack sits in the store beside
  the carts, so its size is the store's to pay: `tools/store_image.py --check`
  (preflight, after the browser console builds) holds it to every board's
  store, and a headless board's to its first boot's carts and the seed's
  reserve too. For that reason the page, the two worker
  modules and the VM's loader ship without their comments (build.sh re-prints
  their scripts with emsdk's terser, nothing renamed or compressed): read
  `page_core.html`, `page_tail.js`, `worker.js` and `moy_store.mjs` in the
  tree, not in `dist/`. The wasm's C is -Os, -O3 on the VM's loop and its
  collector as upstream sets them, and -Oz on the files no frame runs (the
  store, the theme parser, the two compilers; `variant/mpconfigvariant.mk`):
  -Oz over the rest is smaller still and could not be shown free of frame
  cost (2026-10-28). The C no browser reaches is not built at all, and its
  names are ABSENT from the modules, never stubs: `moy_glass`'s compositors
  and `front` (`MOY_GLASS_PRESENT=0`), `moy_net`'s webhost, web console,
  DNS, GPIO route, updater and HTTP client (`MOY_NET_SERVE=0`) and
  `moy_input`'s keyboard, touch, trackball and BLE drivers
  (`MOY_INPUT_DRIVERS=0`; its event rings and the contact set, the page's
  pointers', stay), all set in
  `variant/mpconfigvariant.mk`; Python probes for them (`getattr`).
- **The browser draws what its boards draw: each arrangement on its board's
  metric class, in the theme's fonts and icon set** (owner, 2026-10-20: the
  browser and the boards never diverge). The handheld 320x240 declares no
  glass, as the T-Deck declares none, and so does a pointer's page glass
  below the desk's room (a small window: `web_boot.glass_in`); a touch
  page's glass below it (a phone) declares the Guition S3's at the S3's
  pixel density (`board_values.TOUCH_GLASS`, `[panel] touch_glass`), the
  handheld at that board's tap floor; the desk declares
  the P4's at the P4's pixel density at any page size
  (`layout_base.desk_diagonal_in` over `board_values.DESK_GLASS`, which
  board.toml's `[panel] desk_glass` names), so it lays
  out on the desk's metrics and tap floor as that board does. `build.sh` generates `fonts_data` (`tools/make_font.py module`)
  for board.toml's `font_tier` -- both tiers -- and freezes it into the wasm,
  faces and icon masks together, so they ride the compressed
  `micropython.wasm` in the add-on's pack.
  **A class the image lacks the tier of falls back to petme128 and the
  shell's own icons with nothing failing**: `tests/test_web_look_parity.py`
  holds the image's sets and the desk's glass to the boards' and, under
  `MOYBYTE_WEB_E2E`, the wasm's frames to the host's in each arrangement,
  pixel for pixel; `tests/test_web_fonts.py` names the face a seed theme lost.
  A web-only tweak to what the console draws (web_boot) is a divergence that
  test reports: the page's own chrome is the only look the browser owns.
- **The console's clock is the browser's.** The wasm port's `time.localtime`
  is UTC, so the page says its offset from UTC in its word to the console
  (`tz`, minutes east, said again when summer time turns it) and
  `PageLink.keep_time` sets that as a fixed zone (`wallclock.fixed`), unless
  Settings chose a time zone, which wins and is the only one kept.
- **A touch page is a touch board: the page draws no control** (#466). A
  page whose pointer is a finger (`pointer:coarse`, or `?pad=1` on a laptop
  with a touch screen) declares the console's
  `touch` input (`web_boot.WEB_TOUCH_INPUTS`), so the console draws its own
  touch pad beside or under a game (`runtime/shell/touch_pad.py`), as the
  Guition S3 does, and the page sends its pointers. A phone's canvas is the room's shape
  (`glassPlan`: 240 tall held sideways, 320 wide upright), so an upright
  phone has the pad's room under a 4:3 game, and the one-cart player and
  `?handheld=1` take that shape there too. A held finger's Paste reads the
  browser's clipboard in the tap that lands on its row: the frame says
  where the row is drawn (`paste_at`), since a browser hands its clipboard
  over only inside a tap's own handler, and the row's ask (`PageLink.paste`)
  takes what that tap read, or the console's own clipboard.
- **A phone types on its own keyboard, and the console docks its room**
  (owner, 2026-12-22; `console_osk.py`, THE PHONE'S OWN KEYBOARD;
  `page_core.html`, THE PHONE'S KEYBOARD). The page focuses a hidden input
  when a frame's `keys` says a finger's typing begins, says what the
  keyboard covers in the glass's rows (`kb`, read off `visualViewport`: the
  one thing a page on plain http is told, which is why the viewport says
  `interactive-widget=resizes-visual` and not `overlays-content`; read again
  on every move of either viewport and four times a second while the
  keyboard is up, since Chrome lifts its address bar onto the keyboard
  after the keyboard's own resize and announces nothing), and sends
  what was typed as edits (`typed`). Nothing of the page resizes: `room`
  holds the glass while the keyboard is up. Where no keyboard comes (iOS
  outside a tap's own handler, a page nobody tapped) the page says so and
  Moybyte's keys dock, so there is never no keyboard; Settings' Phone
  keyboard switch chooses them for good. The console types ASCII: an
  accented letter goes as its letter, anything else is left out.
- **A gamepad held at the browser is a board's pad** (#254): the page polls
  the Gamepad API once a frame (`page_tail.js`, `GP_BTN`: the standard
  mapping by place, bottom A and right B) and holds buttons of its own
  source, `gamepad`, which joins the console's inputs as the `pad` kind
  while one is connected (`web_boot._gamepad`, `Workstation.input_joined`),
  so its focus and its hints show from the moment it connects. So the
  browser's table is the boards' eighteen-name `InputTable`, never the
  simulator's eight: X, Y, Select, Start and the shoulders `l` and `r`
  reach the shell as a board's do (the router makes the shoulders the tab
  keys outside a game). **A browser shows a pad only
  to a secure context**: Firefox's `getGamepads()` answers none over plain
  HTTP, so a board-served page may see no pad where the site (https) and
  localhost do.
- **The page keeps the screen on as a board's idle ladder keeps its light**
  (`page_core.html`, SCREEN WAKE LOCK): a screen wake lock from the user's
  last input (a tap, a key, a pointer move, a pad press) until the blank
  rung's seconds pass with none (`web_boot._blank_after`, the assets'
  `blank`), a running cart included, since a board blanks over a game too;
  asked for again when a hidden page shows and at the next tap after a
  refusal. **A board's plain-http page holds no lock** (owner, 2026-11-27:
  no silent-video fallback): `navigator.wakeLock` exists only in a secure
  context (https, localhost), so a phone stays awake on the site and its
  Home Screen app and not on a board's http page.
- **The page keeps no bar of its own** (owner, 2026-11-25): what its top
  bar and the cards under the canvas did is the console's
  (`firmware/web_runner/page_link.py`, `Workstation.page`). The system menu
  holds Full screen (where the browser has it) and Add a file, a cart's menu
  Download and, on a page a console serves, Play on the console; Settings'
  Carts row says where the page keeps them; an import's report, a lost link
  and a sign-in wait are the console's cards and notices. A row ASKS and the
  frame carries the ask to the page (`ask`, the worker's `{t:"ask"}`); a
  browser grants full screen and its file chooser only inside a user's
  gesture, so the page does those while the tap that chose the row is
  still active, else arms them for the next pointerup or keydown and the
  console says to tap. What stays HTML is the loader's card when no source answers, the
  pairing card before the console boots and a crash's text.
- **An iPhone's full screen is the page saved to its Home Screen** (owner,
  2026-11-25/26): its Safari has no element full screen, and where an
  iPhone's or an iPad's browser has one it keeps its domain strip and Close
  over the page's top, so there, and wherever the browser has none, the
  system menu offers Add to Home Screen, whose card has the steps, beside
  any Full screen, until the page runs as the app (`navigator.standalone`,
  `display-mode`), which shows neither. That strip is why an iPhone's
  element full screen takes a 50-pixel top inset (`html.iosfs`). The manifest and Moy's icons are `tools/web_app.py`'s,
  written beside the page by both builds and named in the webhost's ASSETS
  table, so a board serves them too; the page's head carries iOS's tags and
  `viewport-fit=cover`, and its layout keeps out of the safe-area insets
  (`room()` reads them back from the body's padding). No service worker:
  iOS makes a standalone app of a plain-http page on the LAN without one.
  What bites: the app's storage is not Safari's, so it pairs with a board
  once more, by the password, because a code scanned with the camera
  opens Safari, not the app; and a board's page saved at a number breaks
  when its lease moves, so the card says to save it from the board's
  .local name. The page never zooms: no pinch, no double tap, and the play
  surfaces take every touch (no selection or callout).
- **The emscripten is PINNED: `EMSDK_VERSION` in build.sh, held by
  `tools/emsdk_tree.sh` on every full build** (a tree at the pin is a silent
  no-op, another version is moved to it, one that cannot be had fails the
  build). emcc's output is not byte-reproducible across versions and every
  board image names its bundle by digest, so an emsdk cloned under `latest`
  made two machines' bundles differ. The pin is the version moy-spec's preflight builds
  its player in; bump the two together. A move shares its emsdk with every
  worktree (`tools/worktree.py` links it).
- **`worker.js` imports `micropython.mjs` and `moy_store.mjs` BY NAME**:
  from the loader's Blob URLs (init's `assets`, the wasm's URL too) where a
  loader booted the page, else beside itself, and it resolves its own
  requests against the page's address (init's `base`), because a Blob URL
  resolves no relative name. Both must be in the webhost's ASSETS table
  (`native/moy_net/moy_webhost.c`), which is also what the pack holds: a
  board that does not serve one serves a console that cannot boot.
- **THE LINK between the windows** (`docs/web_console_online_2026-11.md`
  §5): My consoles (`site/os/`, os.moybyte.com, built by
  `tools/os_site.py`) opens a board's origin in a window and hands its
  loader the pack by `postMessage`. What bites: the loader's listener dies
  with `document.open`, so `page_tail.js` takes it over from
  `window.moyLink`; the board's end hears only its OPENER at a MIRROR's
  origin, so a site that speaks the link must be one of the build's
  mirrors (serve.py `--loader --mirror`); a `Cross-Origin-Opener-Policy` on
  either page takes the opener, and the link with it; and the site runs no
  console, so it is in neither web mode. `tests/test_web_link_e2e.py`
  drives both ends across two origins.
- **TWO WEB MODES, TOTAL, NO CROSSOVER.** The ORIGIN a page runs under,
  never the host its bytes came from, says where its carts live — a page on a
  board's origin edits the BOARD's store (the loader's too, whatever source
  its pack came from), a page on a static host keeps them in the browser. **The mode is decided ONCE at boot,
  BEFORE the VFS is seeded, because it decides what the VFS is seeded FROM.**
  `GET /sync` is the marker a board serves, and a GET miss falls through to an
  EMPTY-batch POST — because a board running firmware older than that marker
  still ACCEPTS the batch, and reading it as "static host" would quietly strand a
  kid's edits in a browser.
- **The page's JavaScript does I/O; the console's rules are the VM's**
  (owner, 2026-11-08): what is seeded, skipped and named, the root registry
  and the `.moy` archive run in the VM (`moy_sync.seed_store`,
  `moy_sync.roots_json`, `moy_store.skip`, `moy_pack` through `web_boot`),
  and the VM is up before the store is seeded (the worker's `bindStore`). A rule that must
  run before it is exported from the wasm's C, never copied into JavaScript.
  The store holds no rule: what a path, a song, an install's name or a root
  is reaches it through `bind`. `tests/test_web_io_ratchet.py` holds its
  exports to a list that only shrinks, every string it holds to a filed word
  (no file, folder or suffix) and its patterns to the channel's one (the
  audit: `docs/moycore_direction.md` §3).
- **The substrate is OPFS's shape**: the ops ARE file writes at paths, so a
  cart folder stays a cart folder. OPFS is a secure context's, so a page on
  plain http (a dev server on the LAN) keeps the same folders in IndexedDB
  through OPFS's calls (`moy_store.idbNav`, `pageNav`); a page with neither
  (blocked site data, `file://`) runs in memory and **the page says so**,
  once, as a notice that times out; a quota failure requeues, and
  after three gives up ONCE and says that too. A returning browser's shelf is
  OPFS's, never the bundle's -- except the bundle's SYSTEM carts, which reach
  it as a board's built-ins reach its SD (#47), decided in the VM
  (`moy_seed.seed_folders`, the worker's `seedLocal` only moving the bytes):
  one the store has never had (a new app, a new seed game) is seeded whole,
  and one whose bundled manifest `version` is newer replaces the store's copy,
  its `pmem.bin` and `config.json` kept, by the board's own rule (the store's `seed_room`, `native/moy_store/moy_seed.h`). Without the first, nobody who had visited
  before a system cart shipped would ever see it; without the second, an app
  kept from an older console runs its old manifest on the new one (Notes'
  `files:docs` after the folders took their names: no `files`, a NameError).
- **A person's big file never enters the page's memory** (worker.js, THE BIG
  FILES): in a page that keeps its own files, a file of `moy_sync.BIG` or
  more under the shared folders stays in OPFS or IndexedDB, and the VFS holds
  its name, size and date over the store's File. What bites:
  - **Read it by stat and by the piece, never whole to look at it.** A
    `read()` in the console brings all of it into the VM's heap, which is what
    froze a page with a disc in its store. `StoreWatcher` passes one by its
    size (`keeps`).
  - **Its rename, move, copy and delete are the worker's to follow**
    (`bigPump`, from the VFS's nodes), not the sweep's: no batch names one. C
    that copies a file asks `moy_fs_clone` first, so the copy is the
    storage's too.
  - **A File dies with its path.** Whatever moves a file in the store gives
    the node its new File with the loop held (`still`); a write in place kills
    it too, so new bytes land through `moy_store.keepFile`, poured beside
    the stores and moved in. In a second tab a file the first one moved or
    deleted fails to read (EIO) until that tab loads again.
  - **IndexedDB holds a big file as a Blob, never as an array**
    (`moy_store.mjs`, `idbData`): a listing reads every row it lists. The
    first start over a store of arrays makes them Blobs (`idbBlobs`).
  - **A small file the wire cannot carry is kept by its bytes** by the same
    call (`StoreWatcher.take_kept`): a cartridge of 32 KB, a recording. The
    worker answers each (`sync_landed`), and a renamed one's old name goes
    only then: a full storage keeps the old file.
- **A page never writes over, nor deletes, what its board did not send it
  whole.** A pull answers null for such a file (`moy_webhost.c`, THE PULLS: not
  UTF-8 to its last byte, past `FILE_MAX`, a card error), perhaps after a value
  cut short under the same name, and the watcher keeps the name in `theirs`.
  A new way for a file's bytes to reach the page answers null the same way
  where they are not all there. A deletion that came in one sweep with a new
  file waits until that file has landed, and stays home if it was refused or
  no batch carries it (`moy_sync_watch.py`, NOTHING THE FAR SIDE HOLDS).
- **A channel's site keeps its own storage.** The stable site (`/`) and the
  dev site (`/dev/`, both from `tools/site_local.sh`) share the
  origin os.moybyte.com, so they share its OPFS. So does My consoles
  (`/console/`), which runs no console and touches none of it: its storage
  is its own names (`moy.consoles`, the `moy-packs` and `moy-app-*`
  caches) and a service worker scoped to `/console/`.
  `site/build.py --channel dev` stamps page_tail.js's `MOY_CHANNEL` into the
  dev player, and the worker opens every store through `moy_store.channelNav`,
  which roots it under `channel-dev/`, so a dev store format never touches the
  stable site's carts. A new store opens through the worker's `opfsNav`, never
  `navigator` (`tests/test_site_channel.py` holds the call sites), and a player
  the build cannot stamp is not published at all.
- **What an embedding page can ask of the console, all read at boot and absent
  from a plain visit** (the project site's hero passes them):
  `?scheme=dark|light` (else the browser's `prefers-color-scheme`) is the
  theme VARIANT of a first run, handed to `console.build_console(
  first_variant=)` -- the absent-row default of `load_system`, so a saved
  Settings choice always wins and booting on the scheme saves nothing; `?demo=1` keeps a storage-less page's "This tab keeps
  nothing" off the screen on arrival (`pzMode` in `page_tail.js`), leaving it to
  Settings' Carts row (In this tab only), while a page that stops keeping later
  still says so; `?handheld=1&size=WxH` is the full-screen tier on that glass,
  the Guition S3's arrangement (`web_boot.boot`: 480x320 fills a 3:2 frame),
  never the desk, where `?handheld=1` alone is the 320x240 console; `?edit=<cart>&tab=code` opens that cart in the Editor
  (`web_boot.start_edit`, without the First Steps badge) from whatever the
  browser's store holds, so a visitor's edits are kept, and on the desk as a
  window unless this browser left it full screen; `&play=1` presses its Play,
  which on the desk runs the cart in the Editor's Game pane; `&only=desk`
  applies them only where the console lands on the desk, so in console mode
  (a phone) the visit lands on the home (the site's one embedded console
  passes all four and lays itself out from its frame, the desk's aspect on
  a wide page and the upright handheld's 2:3 on a phone, with no tiers to pick). The framed player posts
  `{moyChrome}` and, at its first painted frame, `{moyLive}`; a page that
  played the boot animation before it framed the player hands its clock over
  in the address (`?startat=<epoch ms>`, the animation's moment 0 on the wall
  clock; `?start=<ms>` is the older form, read from the frame's time origin,
  which a browser may start late: page_core.html's THE START), so that frame
  is the picture the page was drawing.
  `tests/test_web_first_run_e2e.py` drives them. The hero's two stills (Night,
  Day) are CAPTURED by `site/build.py` from the player it ships, through
  `browsershot.mjs` (node 22 + Chrome), on a frame
  whose game is not mid catch-flash: a capture that fails fails the build. The
  site's scheme is one attribute, `<html data-scheme>` (the visitor's switch in
  the top bar, else the system's), which the page's colours, the still and the
  console's `?scheme=` all read; a flip restarts a running console.
- **The journal lives with the STORE OF RECORD** (owner call) — there is one
  durable journal per cart, where the cart durably lives, so a kid gets undo on
  both ends without a byte of history on the wire. **The wire predicate itself
  never moves**: `_skip` refuses journal paths and a board-mode batch is
  byte-identical to what it always was.
- **THE SIGN-IN GATES EVERYTHING** (owner call), reversing the earlier
  read-half-open design: handing any device on the WiFi a child's whole cart
  store for the asking was the thing being fixed. Only the boot assets, `GET
  /sync` and, on a board with the live socket, its probe and upgrade are
  open, by necessity. Since 2026-11-07 the gate is a paired
  browser's device key and a sealed session (`docs/os_2026-11/system.md` §3,
  the protocol `native/moy_net/moy_seal.h`): a request names its session and
  sequence number on the query, so the request parser (`moy_http_parse`) keeps
  the query string, and its body is AES-GCM opened in place before a route
  reads it. A route the VM answers (`/run`, `/update`, the system root's
  batches) parks with its body opened, and the C seals what the VM answers.
  **A page never downgrades**: one that holds a key or has signed in treats
  `{"open": true}`, a 404/405/501 from `/auth` and a 2xx in the clear as
  errors; only a keyless page believes a host that says it has no sign-in
  (the dev server). `firmware/web_runner/signin_test.mjs` holds the page's end.
- **The #108 user files ride the same protocol as a SECOND root**, stamped
  `{"v": 2, "root": "files"}` — the bump is what makes a board flashed before it
  REFUSE the batch instead of writing `Pictures/…` into its carts store. A files
  path must start with a shared folder (`moy_store_base.SHARED_FOLDERS`), which
  is the one rule keeping the files of `.history/` and `.Trash/` home in both
  directions.
- **The Trash is the store of record's** (`trash_link.py`, whose docstring has
  the ops). The files layer logs what each of its verbs did to the page's
  Trash (`moy_uf_trash_log`), and the same move is made on the board, or in
  the browser's storage, by name: no byte crosses. The page shows a board's
  Trash (`GET /trash.json`) by empty stand-ins, and a Restore of one pulls
  that file alone (`GET /files.json?f=`). Moves go before any other change and
  a move refused leaves the file where it was, on both sides.
  - **What cannot go into the Trash is asked about first** ("Delete for
    good?", the console's own confirm): a move the board refuses, and any on a
    board with no Trash (`null`: an image that denies `moy_app`, and the
    files layer with it; the Zeros take it).
    Firmware that answers 404 gets the plain delete, final there.
  - A cart has no Trash on any console, so the page's delete of one asks
    first and is final, as the board's own is.
- **The console's own documents are a THIRD root** (`moy_sync.SYSTEM_ROOT`,
  owner 2026-10-20): `system/settings` (the theme, every Setting and the
  apps' prefs, the achievements process's badges row among them), the edited
  bar icons and the shared sheet ride the same sweep into a site-mode page's
  OPFS, so a reload comes back on the same
  theme, Settings and badges. Each lands old-or-new (`moy_store.commitFile`),
  because a torn `system/settings` boots the console on its defaults. **On a
  board the root is the VM's, never the C's**: the page seeds from `GET
  /console.json` and pushes `{"v": 2, "root": "system"}` batches, which the C
  parks (its seal checked) for `console_webhost.ConsoleSystem` (a Zero's
  `StoreSystem` keeps them and applies nothing); the board is of record
  and takes a page's change KEY BY KEY (`moy_sync.SYSTEM_KEYS`: an unknown key
  is LOCAL, so a console never takes the consent records; the update channel is
  never sent and never taken, and the badges row crosses whole, the later
  writer's winning). A Zero, whose page is its only screen, keeps every key
  its page sets but its BOARD ones, the consent records and the carts' prefs
  among them (`moy_sync.key_class`'s `headless`; owner, 2026-12-07). Its directory is the carts folder's
  parent and proves nothing, so the page watches it only when the pull
  answered (the worker's `seeded` list); firmware without it 404s the pull and
  400s the batch, and that page keeps them in the tab. Cart paths in
  `favorites`/`plays` cross as folder names and land under each
  side's own carts root.
- **The apps' private folders are a FOURTH root** (`moy_sync.APPS_ROOT`), all
  bytes, with one writer per mode (`docs/os_2026-11/between_apps.md` §2): what
  bites is that `Root.site` is False, so the worker's `initStore` and
  `web_boot._build_watchers` both skip it in site mode, where the keeper owns
  OPFS `apps/`.
- **Get Carts installs in a page that keeps its own carts (#124); a page a
  board serves ASKS that board, which installs into its own store (owner,
  2026-11-24).** In site mode `carts_link.py` gives the console the page's
  fetch (`ws.cart_net`), an OPFS keeper (`ws.cart_keep`) and the page's file
  picker (`ws.cart_pick`). A board-served page gets `ws.cart_home`, and
  `ws.cart_board` (`carts_link.BoardCarts`) where the worker's probe of the
  sealed `/official` answered (`web_boot.official_enable`) -- keyed on that
  answer, never on the board's kind: every board's webhost answers it (a
  Zero's `zero_host.make_official`, a console's
  `console_webhost.console_official`, both `runtime/carts/web_addon.py`'s
  `OfficialCarts`), and an install or removal of a cart the console's own
  Editor holds open is refused (THE TWO WRITERS, below). Get Carts lists the carts
  of the board's indexes (its `system/sources`, else moybyte-org/carts, and
  its own release's): the board names them and the page fetches and reads
  each by the VM's rules (`carts_link.BoardCheck`): its release's from the
  mirror os.moybyte.com keeps of it (`cart_index.index_mirror`), checked
  with the keys the board names, and the board lists one the page cannot
  read or check. A licence, Get or Remove asks the board (a slice per poll
  like `/update`), which reads the one entry as its index streams
  (`cart_index.EntryRead`, so no index is ever whole in a board's heap) and
  fetches and writes its own store,
  the page answering the install prompt over the manifest the board
  checked; once it has, the worker pulls the board's carts again and
  replaces the page's copy of that one folder in one turn of its thread,
  and the watcher adopts it, so nothing the board wrote travels back as an
  edit. Only a board that answers no `/official` (an older image) leaves the
  page saying the board gets its own carts. A console's on-screen Get Carts
  installs as it always has. What bites:
  - **Nothing may wait for the network inside a step.** The VM has no
    ASYNCIFY and the worker delivers bytes only between frames, so every fetch
    is a `cart_index` job that gives the frame back; a Python loop waiting for
    `ready` is a hung tab. A body goes into a spool file in the VFS -- the
    page's memory -- and never through the 16 MB heap.
  - **A page cannot read a GitHub release download or Debian's archive**
    (neither sends a CORS header). It reads an asset's `mirror`, and an
    external file's, beside its carts repository's index first
    (moybyte-org/carts' scripts/make_index.py names them; that shelf is
    served at os.moybyte.com/carts/, copied in by `tools/site_local.sh`),
    and a firmware release's `carts-<board>.json` where the site keeps it
    with the official carts' files beside it (`tools/pack_store.py`), which
    is the release's only when its signature verifies. The firmware release
    itself (os.moybyte.com/releases/, `.claude/rules/ota.md`) sends CORS
    and answers ranges, so the copy is a static one of what a page could
    read there.
  - **The site's player lists its channel's release** (owner, 2026-11-25):
    its `indexes.json` (site/build.py) names the mirrored P4 index of
    firmware-latest on `/` and the dev channel's P4 index on `/dev/`
    (`moy_ota.DEV_INDEX`, dev's official carts, which the dev site's deploy
    publishes beside the player, owner 2026-12-01) as `own`, and the
    page takes it as its channel's, its official carts listed and installed
    from beside it, only when its signature verifies under the release keys
    the bundle bakes in (`release_keys`, `tools/ota_sign.py keys-module`,
    the keys every board trusts) -- never for the address it was read from. An external file it can read from neither is the player's
    own copy, chosen in the browser's file chooser, which a browser opens
    only inside a user's gesture: the page opens it at once while the tap
    that asked is still active (`navigator.userActivation`), else at the
    player's next tap or key (page_core.html, THE ASKS).
  - **The sweep cannot persist an install**: the wire carries text, covers
    and a cart's data and image pack (`moy_sync.BINARY_SUFFIXES`), never a
    module or a WAD. The keeper writes the folder and the record into
    OPFS behind one marker file (`moy_store.commitInstall`), boot rolls an
    interrupted one forward or away before the store is read
    (`recoverInstalls`), and the watcher ADOPTS the landed folder instead of
    shipping it. `store_test.mjs` interrupts an update at every change it
    makes.
  - **The shelves are the serving host's**: an `indexes.json` beside the page
    is read once at boot; its `indexes` replace the defaults, written as the
    console's `system/sources`, and its `own` names the release index
    (`ws.cart_own`, web_boot.site_sources).
  - **A page keeps no compiled module**, so a release asset is read by RANGE
    (`ranges` on the page's transport, `cart_unpack._Ranged`): the zip's
    directory, then the runs of members it keeps -- a cart's modules are most
    of its asset and never cross. Any first range not answered 206 (a host that
    ignores ranges, a refused preflight) reads the asset whole.
    `tests/test_web_wasm_e2e.py` installs a compiled cart this way and plays
    it; `tests/test_web_store_e2e.py` drives the Lua side.
- **A compiled cart runs on the BROWSER'S engine, behind the boards' session
  surface** (`native/moy_wasm_web`, its README). The cart's `main.wasm` is a
  sibling module the worker instantiates (`worker.js`'s cart engine, moy-spec's
  web-player adapters over libmoy's import table); moycore, `WasmRun`, the
  Player and the canvas are the boards'. What bites:
  - **Nothing on a board is reimplemented here, and nothing native applies**:
    no AOT module, key, signature or admission -- `moy_wasm.CHIP` is None,
    so WasmRun opens `main.wasm` and is never "slow" for it.
  - **A hook's catch rethrows anything that is not an `Error`**: the VM's own
    longjmp unwinds as a JavaScript exception through the cart's frames, and
    swallowing it would strand MicroPython's nlr.
  - **A page a board serves gets no `main.wasm`** (the wire carries text,
    covers and a cart's `*.bin` data and `*.moypak` images, never a module), so its scan leaves the board's compiled carts off its shelf
    (`moy_carts.load`: no main, no cart); they play on the board.
  - **The site-mode sweep must pass a file it cannot carry by stat**
    (`moy_sync_watch.StoreWatcher`, crc None): when it re-read every binary file on
    every sweep, an installed Doom drew a frame a second.
  - **The sweep re-reads the files of its newest second only for
    `moy_sync_watch.HOT_MS`** after it first saw that second: a browser seeds every
    file in one second, and a hot set with no end re-read and hashed the whole
    store every sweep for as long as nothing wrote a newer file.
- **The site's Terminal runs WASI commands on the BROWSER'S engine, through
  the boards' adapter**, compiled into the site's wasm alone; the README of
  `native/moy_wasm_web` says how ("A WASI command here"). What bites:
  - **A row's pointer is an offset in the module's memory, never one into
    the VM's.** A WASI row reaches it through `moy_wasi_web_reach`; a
    `moybyte.os` row, whose body dereferences what it is handed, gets copies
    of its `*~` spans because the C hands the page its signature. A new WAMR
    call in `moy_wasi.c` needs its twin in `moy_wasi_web.c`:
    `tests/test_wasi_web.py` names it before a `--site` build fails.
  - **Nothing waits inside a command**: the module runs inside the door's
    crossing on the one thread, so stdin from the grid is end of file, a
    `moybyte.os` row that hops (a console call, the door's Python half)
    answers NOSYS, and the first-run question is asked at the prompt and
    answered by the next line (`moy_sh_ask`), never read during the run.
  - The worker's command engine (about 1 KB of script gzipped) rides the
    bundle too; its C does not. `tests/test_web_term_e2e.py` runs
    wasi-sdk's modules in Chrome.
- **Music plays in the browser on the boards' decoder (#251)**: `moy_media`
  is in the wasm with no task and no HTTP client (`moy_media.h`, THE
  BROWSER): the frame's C job decodes, and what the VFS does not hold (a
  URL, a song) the C arms for the face, which feeds it from `ws.media_net`
  (`media_link.py`) in both modes, from the byte a seek asks for (`mget`'s
  `at`). What bites:
  - **A song never enters the VFS**, not by name either. A site-mode page's songs stay in OPFS
    (`moy_store.readAll` leaves `files/Music/*.mp3` out; a dropped MP3 is
    written there), a board-served page's on the board, read through its
    sealed `GET /media` 32 KiB a request; the worker lists either into
    `web_vfs.LISTING` at boot, which is what Music's folder shows.
  - **A stream's bytes go through spool SEGMENTS** the console removes as it
    reads them, and the worker stops reading while four wait, so a radio
    station costs the page a few segments however long it plays.
  - **The page's frame pulls the mix while a stream plays** (`web_boot`'s
    step ticks `_RunnerPump` when no Player did): a board's feeder task
    pulls it whatever runs, and on the web nothing else would.
  - **A station playing on behind a still desk allocates little a frame**:
    the step leaves the frame's samples as four numbers at `pcm_addr()`
    (`web_boot._PCM`) and returns "" unless it painted, the pull and the
    media face's feed reuse their buffers, and the page's reader finds a
    segment's growth by reading it, not by a stat. `?meter=1` counts the heap's
    allocation each frame (`__moyState().alloc`), and
    `tests/test_web_audio_stream_e2e.py` holds a station's frames and the
    loop around them to a stated bound.
  - **A station without CORS headers cannot be read**, and from the page
    that looks like no network; a `no-cors` fetch that answers tells them
    apart, and the face fails the entry with EACCES. A page on https asks
    for an `http://` station over https (mixed content), and a station whose
    https address redirects to http cannot play there. The fetch names no
    page (`referrerPolicy: "no-referrer"`): SomaFM answers a Referer naming a
    github.io or localhost page with an empty 403.
  - **A station is asked for its ICY metadata as a board asks
    (`Icy-MetaData: 1`), which makes the fetch PREFLIGHTED**, and its
    `icy-metaint` is readable only where the station exposes it
    (Access-Control-Expose-Headers). `media_link.py` decides: a refused
    asking fetch, or an answer with no readable `icy-metaint` (its bytes may
    carry metadata nothing can take out), is read again without asking, so
    a station that played before still plays, with no now-playing text. The
    head reaches the C through `moy_media_feed_icy`, and the feed takes the
    metadata out with the board's own demux. The worker only sends the
    headers it is given and reads back the ones it is named.
- **THE PAGE IS THE SERVING BOARD'S UPDATE SURFACE** (#41/#53, 2026-08-29), and
  what it does depends on whether that board has glass. Headless: the strip IS
  the update screen — two taps, then a polled progress read, because the board
  installs in its own loop. With glass: ONE tap stops the browser console (its
  switch kept for after the reboot) and the board's own update screen takes
  over, so the page installs nothing anywhere.
  Both go through `GET`/`POST /update` on the shared webhost, which is plain
  HTTP: the megabytes never cross this link (the board downloads its own
  firmware), and a persistent socket's idle reaper would have dropped a client
  through a flash write — which is exactly what the old streaming port hit.
  That verdict is why the transport's WebSocket half had no consumer left and
  was deleted in 2026-09 (below). **ONE disconnect surface,
  and the REASON is its point**: an update or a hand-back is "expected" and
  nothing is at risk; a board that vanished is "lost", and only that one carries
  the unsynced-work warning, because board mode keeps no local store. First
  reason wins, so an update nobody needs warning about cannot later be
  re-reported as a loss.
- **A page a board serves manages that board's Wi-Fi** (2026-11-25): its
  `ws.wifi` is the board's (`wifi_link.BoardWifi` over the sealed `/wifi`,
  `device/page_wifi.py`), probed before boot, so the bar, the Settings row and
  the one Wi-Fi panel are the board's, a console's with a screen over the
  store its own panel keeps (`console_webhost.ConsoleWifi`); anywhere else the page has none (#324).
  What bites: a join MOVES the board off the network the page reaches it
  over, so Settings asks first (`switch_says`), and from the board's answer
  the worker holds the sync's give-up through the board's two windows
  (worker.js, `wifiMove`); the board found again settles it, and silence to
  the end is a move that worked, said as EXPECTED with an Open to
  `<name>.local`, never as a loss. A cart is never handed this station
  (`CARTS`). `serve.py --wifi` is the twin, and
  `tests/test_web_zero_wifi_e2e.py` drives it.
- **A page a board serves keeps that board's backup, and sends one back**
  (#480): Settings' Backups page there is `backup_link.py`'s, over the sealed
  `/backup` (`device/page_backup.py`, on every board that serves; a console's
  is `console_webhost.ConsoleBackup`). The archive is made as the page takes
  it, a piece a request, and is `moy_backup.archive`'s byte for byte. One sent
  back lands whole in `Backups/` or not at all, and then the CONSOLE opens its
  own restore page and asks: the browser never confirms anything, so a board
  with no screen takes none back. What bites: on a Zero the backup's modules
  are loaded for a backup and dropped after it (`zero_host.Backup`), since the
  C3's heap has no room to keep them; the document's `size` once `done`, never
  an empty piece, says that the archive is whole. `serve.py --backup FREE` is
  the twin, and `tests/test_web_backup_e2e.py` drives it.
- **The console's HTTP server is the kernel's** (`native/moy_net/moy_webhost.c`
  over `moy_http.c` and `moy_net_port.c`): one-shot serving, the bundle, the
  pulls and the sync apply in C, and a soft reset leaves it serving. On a
  console its passes are its own task's (`moy_web`, THE SERVER'S TASK), so no
  frame waits on a page, a pairing or a slow client: a connection waits in
  the task's set until its bytes come, its head within `MOY_HTTP_RECV_MS`
  and its body within `MOY_HTTP_BODY_MS` of it. What the page writes is that
  task's too, on a card and on the internal flash alike (`moy_kvfs.c`, A
  WRITE NEEDS AN INTERNAL STACK). `device/moy_webhost.py`
  is its Settings contract and answers the routes the VM owns (`/run`,
  `/update`), which the C parks for the frame's poll to take; the Zero's `/gpio` is
  the C's own route over its pin table, and its setup form rides the same
  webhost with every path parked. The streaming web
  view — the frame push, `device_webview.py`, the recording `TeeCanvas`, stream
  mode, the Settings WEB VIEW row, `ws.web_hook`, the host `tools/web_console.py`
  and its VM recipe — was DELETED in the 2026-08 sunset (owner decision,
  `docs/history/moycore_plan_2026-08.md` §3.2; `tests/test_streaming_sunset.py`
  pins the absences), and the recording stack went at stage 4 (2026-08-12)
  because the wasm head rasterizes. Mirror-of-glass is an accepted loss: a
  screenshot verb on the sync RPC was its recorded successor and was DROPPED
  (owner, 2026-08-25) — the browser IS the console. The WebSocket half went in
  2026-09, because the §3.4 sync RPC shipped as plain HTTP and nothing else
  used it. What survives of the old view is `runtime/shell/web_input.py` (browser
  events → InputState/Pointer, which the sync RPC speaks). The recording-tier
  surface machinery in `wm_windowed` and the kernel's surface table were
  deleted on 2026-10-27 (`docs/surface_model_v1.md` §16).
- **The live socket is a board's page's, and the worker's to move** (#256,
  `native/moy_net/moy_live.h`): one sealed WebSocket to `GET /live` (seal slot
  1; seq 0 on a socket that signed in on itself), multiplexed by its frames'
  first byte, served on the board's own task. Its terminal channel ('t') is the
  page's Terminal (`native/moy_tty/moy_tty_live.c`): a board serves no `GET
  /term`. Its request channel (`moy_live.c`, THE REQUESTS) carries the page's
  sealed requests, the pulls, syncs, songs and probes, to the webhost's own
  routes and answers them there: each request is sealed as a sealed route's
  inside the socket's seal, so the board serves the page ONE connection (an
  https page holds one TLS connection's RAM, the reason: owner, 2026-11-26).
  The sign-in rides it too (`moy_live.c`, THE SIGN-IN): a page with no session
  opens the socket in the clear, signs in on it, and seals it under the session
  that made, and nothing else is served before. Such a board refuses `POST
  /auth` and every sealed route over HTTP (410); its HTTP is the bundle, the
  marker, the open probe and the upgrade, and the setup form's host.
  `worker.js`'s `boardFetch` and `authPost` are the one wrapper: the socket
  where the probe names `req`, HTTP on a board without the socket (the dev
  server). Its control channel's hints (`moy_live.c`, THE HINTS) say when what
  the page reads from those routes changed (the store, `/wifi`, `/update`,
  `/official`), and while the socket is open the worker asks them on a hint,
  never on its clocks. Its first channel relays a Zero's ESP-NOW (a board with
  a screen plays its own matches on its radio, `MOY_LIVE_RADIO`), so the page's
  link (`moy_link_web.c`, the kernel's Match over it) plays a console's match,
  a Python cart's as a Lua one's: the wasm computes floats as the boards' do
  (REPR_C over 32-bit words, single precision, `variant/mpconfigvariant.h`),
  which the lockstep contract requires (`docs/netplay_v1.md` §5). So a count,
  an address or a time the page and the VM exchange rides an integer, never a
  float, which keeps 22 bits: `web_boot._PCM` is 64-bit integers, and
  `time.time()` is whole seconds as on a board. Its device channel ('d') relays
  the board's device APIs that have a relay list
  (`native/moy_kernel/moy_dev_kinds.h`, THE RELAY; lora): the probe names them,
  and the page's handles of them are remote rows of its handle table
  (`moy_dev_web.c`) that never wait on the socket, served on the board under
  the page session's own process, which its end sweeps. A Python program holds
  faces, not handles, so a relayed device is absent to it
  (`app_perms._why_absent`). The worker moves its bytes between frames
  (`liveStep`, `web_boot.live_*`), never inside a step, and reopens a dropped
  socket itself; a host with no bridge 404s the probe.
- **THE BROWSER CONSOLE IS A BACKGROUND SERVICE, AS SSH IS** (owner,
  2026-11-10, #256; it replaced 2026-08-25's parked glass): Settings' Browser
  console switch (and Services' row) serves the page while the glass stays
  live, kept across a reboot and off until turned on (`web_console.SWITCH`;
  SSH's is off until turned on on a console too). Its connection screen is
  how a browser pairs, opened from the row and left back to Settings with
  the server serving. **THE TWO WRITERS** are the guard's
  (`runtime/system/open_guard.py`, over `moy_webhost.c`'s table; an image
  with no screen has neither the table nor `/open`): what one
  side holds open is read-only to the other. The board's Editor holds its
  cart (`moy_net.web_open`), and a page's write into it is refused "open on
  the board"; the page says what it holds (sealed `POST /open`, the
  worker's `holdsSay`, kept `MOY_WEB_OPEN_MS`), and the glass's Editor
  doors refuse those with a notice. A note, a drawing and a story are held
  the same way (`open_guard.hold`, by the app that opens it): the other
  side's Notes and Storybook refuse it with a notice, and its Paint shows it
  only to look at. The side that opened first keeps it.
  A page's save lands in the page first and reaches the console with the next
  push, so an app calls it by `open_guard.saved_word()`: "saving" until a
  sweep finds nothing left to send, NOT_KEPT once the console refused it, and
  the page asks before its tab closes meanwhile.
  The switch is the kernel's (`native/moy_net/moy_webconsole.c`)
  and **a start never waits**: it returns JOINING, the frame's poll binds once
  the WiFi driver's link has an address (the kernel dials the network it kept),
  and a join that outlives `MOY_WC_JOIN_MS` fails
  into the row's label. Only the dev word `web` waits for the outcome. The QR encoder is ours because there is no library on a board and
  the QR's pairing token is minted each time the screen draws it. **The sign-in's
  system folder is read at `start()`, never at construction** — boards build the
  webhost before the store is up.
- **Two Makefile patches are load-bearing and non-obvious.** `-Wno-unknown-pragmas`
  must be appended to the PORT's CFLAGS, not `CFLAGS_USERMOD`: py.mk folds usermod
  flags in at its include and the port adds `-Wall` afterwards, which re-enables
  the warning `-Werror` then makes fatal. And `HEAPU8` is patched INTO the port's
  `EXPORTED_RUNTIME_METHODS_EXTRA`, which is set with `+=` — a command-line
  assignment REPLACES it, dropping `getValue`/`setValue`, and the VM's JS wrapper
  dies at boot.
- **Reach for `node pageshot.mjs` FIRST on any "it looks wrong / it doesn't show
  up" report** — a screenshot is the right evidence for a placement or retention
  bug, and the misplaced FPS chip was invisible in a frame dump and obvious in a
  PNG. When a bug survives that (worker pump, transferable ping-pong, rAF),
  `browsershot.mjs` drives the shipped page in real headless Chrome. **The page
  shows its start (the boot animation, then the splash) until the console
  has drawn and the animation has ended, about four seconds; `?dev=1` skips
  the animation**, so a shot taken earlier shows the splash, not the console
  (`__moyShown.last` says which the canvas holds).
  For a one-off look at a page, `tools/web.py shot URL` prints the PNG's path
  and the page's errors (`shot /?dev=1` serves this tree's dist for the shot;
  `tools/web.py serve` serves it on a free port until stopped). It drives the
  SYSTEM Chrome through Playwright, the `web` extra: never `playwright install`.
- **A browser test presses on what the page's state shows, and the state
  shows a card once a key can answer it.** A card that opens by itself (a
  join's verdict, told at a frame's tail) has no button until its first
  frame, and a key that lands in that frame answers nothing: right for a
  person, who has not seen it, and a dropped step for a harness that
  pressed on first sight. So `__moyState()`'s `card` and the Wi-Fi panel's
  (`web_boot._card`) are None until that frame (`DeleteConfirm.drawn`), and
  a password is pasted once the panel's focus is its field
  (`test_web_zero_wifi_e2e._asking`): a paste one frame behind the pick has
  no field to land in. `_at_sight` acts in the turn the state first shows
  what it waits for, which is the test that the state does not lie. A walk
  whose every wait must come true runs strict (`browsershot`'s `strict`):
  a wait that runs out unnoticed lets every later key land one stop off,
  and the failure reads as the last step's.
- **The p8 import is UPSTREAM of us, BOTH halves.** SPEC.md says what a
  converted cart MEANS, so corrections are worked out in moy-spec and travel
  HERE — and once they did not: upstream fixed a pitch offset, our hand-copy
  never heard, and **every cart imported through this repo came out two octaves
  flat while `make test` stayed green**, because the tests had pinned the wrong
  model too. `make vendor-p8-import` carries `p8_import.py` (the assets) and,
  since 2026-08-29, `p8_lua_port.py` (the cart's CODE under a generated p8 shim,
  plus the `.moy` folder itself). **Editing either here is a red test.** What
  stays ours is `import_p8.py` (the CLI) and `p8_writer.py` (the input guards,
  the `os.path` shim, the compatibility report) — neither writes a byte of a
  cart. The `view(128, 120)` hint is `p8_writer.P8_CROP` now, passed on every
  tier, so `--zoom` is only the upstream CLI's spelling of it and cannot be
  forgotten here. `ports/celeste.moy` is gitignored on BOTH repos (CC BY-NC-SA)
  — never commit or ship it.
- **The BROWSER imports p8 carts too (#194), by running those same files, and
  the imported cart RUNS.** A dropped or chosen `.p8`/`.p8.png` is converted
  in a wasm VM of its own, a second worker that ends with the cart
  (`worker.js`, THE CONVERTER: a conversion takes an iPhone minutes), while the
  console goes on drawing and its notice says the stage; then the console's
  card shows the compatibility report, its Open playing the cart
  (`page_link.py`'s `offer`): `build.sh` stages `tools/p8_import.py`, `tools/p8_lua_port.py` (both
  hash-pinned) and `tools/p8_writer.py` into the frozen set, plus `shims/zlib.py`,
  four lines over MicroPython's `deflate`. **The browser could skip the inflate
  entirely** (`createImageBitmap` + `getImageData`, then read the low bits in JS)
  and that is exactly what was DECLINED: it would be a second reader of one
  format, the same shape as the hand-copied converter, and it does not generalise
  to a board. Rules the tests pin: the **zoom hint is
  unconditional** here (`p8_writer.P8_CROP`, canvas `128x128`) because on the web
  that footgun would fire on every import; the PNG validation is **explicit**
  because the frozen build is opt=3, which strips the converter's own asserts;
  and the browser and the CLI must write **byte-identical** carts, which is why
  the porter declares its manifest field order (MicroPython dicts are not
  insertion-ordered).
- **A file that only has to be "stdlib Python" is NOT known to run on
  MicroPython — RUN IT.** `p8_lua_port.py` was stdlib-only and did not: its
  `localization_lua` used a **lookbehind, a `(?:...)`, an inline `(?m)` and a
  lookahead**, all four of which MicroPython's `re` rejects at COMPILE time
  ("regex too complex"), so the browser's first import would have died on a line
  that reads fine. Three more followed — `str.isalnum` (absent), `json` with no
  `indent=`, and `os.makedirs`/`os.path.join`. All six were fixed UPSTREAM,
  because unlike `os.path.basename` a regex engine and a str method **cannot be
  injected from out here**. `tests/test_p8_micropython.py` is the lane that found
  them and `tests/test_p8_import_vendor.py` scans a re-vendored file for the six
  statically. **Memory is the other tier fact**: a real BBS cart needs several
  times the fixture's MicroPython heap to import; the browser gives the converter's VM 16MB to start,
  and that import is the bar a device leg has to clear.
- **Trust zepto8 for p8 semantics, not the wiki**: the pattern-length rule is the
  first non-looping channel, and all-looping means the SLOWEST channel — the
  wiki's "all-looping loops forever" is WRONG.
- **Web audio is FINISHED PCM at the page's AudioContext's rate, and the
  samples never ride the frame slot** (page_core.html, THE SINK). The context
  is made as the page loads, so its rate reaches the console before boot: the
  sessions mix at 22.05 kHz as on every board and the C upsamples that mix
  once to it (`moy_aud_render_out`), the MP3 decoder resampling to it too, so
  the page plays the samples one for one and its JS converts nothing (the
  one sound the page makes itself is the boot chime with its start, before
  any console runs: page_core.html's THE CHIME). The
  worker posts each frame's samples straight to the sink -- an AudioWorklet
  over a MessageChannel in a secure context, the page's own AudioBufferSource
  schedule on a board-served page over plain HTTP, which has no worklet --
  because the page keeps only the NEWEST frame: samples that rode a frame
  were dropped with every frame a newer one superseded, and the pull, steered
  by a depth that did not count them, drained a live stream faster than real
  time until the decoder starved (the owner's stutter on the P4-served desk,
  2026-11-10). The pull tops the sink's depth up by COUNT (`_RunnerPump`:
  samples sent against the sink's `played`), a station or a song deeper
  than a game's sounds (`_AUDIO_MEDIA_TARGET`, from its first chunk): the
  frames that start one are the console's heaviest, and a slow machine
  outlasted the game's depth over them; a dry sink plays silence and
  counts it (`__moyState().sink`: `under`, `dry`, `gap`, `dup`, `over`),
  and its longest wait between chunks (`lull`) stands beside the worker
  loop's longest frame, step, collect, sweep, send and count
  (`__moyState().loop`), each with the play time it ended at, so an
  underrun names the side that stalled; `tests/test_web_audio_stream_e2e.py`
  plays a live station a minute on both sinks. **The browser holds the
  context until a user's gesture** (a tap, a click or a key resumes it,
  `ensureAudio`; a gamepad's press is no gesture): a sound that starts while
  it is held has the console ask for a tap (the worker's `sounds`, a notice
  taken down once the context runs), and iOS plays it as `playback`, so its
  silent switch does not mute the console (`audioKind`);
  `tests/test_web_sound_e2e.py` holds both sinks to the ask and the tap. The loop's own collect waits
  for a stream to end (`worker.js`, IDLE_QUIET_FRAMES): what a playing frame
  allocates the VM's threshold collects, and a pause the worker added would
  come out of the sink's lead. Two URL flags take it apart on a phone, where
  there is no console to read: `?audio=0` makes no context (no sink, no
  samples sent), and `?hud=1` shows the HUD from the load (the page's rate,
  the worker's step report, the sink, http or https, and the page sink's
  calls a second and cost).

