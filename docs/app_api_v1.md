# Writing an app for Moybyte

The one guide to Moybyte's app and OS surface: read it top to bottom and you
can build an app, a background service or a command on any tier. It is the
authority for what makes a cart an APP: the manifest's `moybyte` fields,
permissions, the UI tree an app draws with, files, prefs, intents, services,
messages, alarms, notifications, achievements and what each tier can call.

What it is not: the GAME verbs (drawing, sprites, maps, sound, `btn`) are
moy-spec's (SPEC.md, the console spec any moy host runs) and Moybyte's guide
to them is `docs/moy_cart_api.md`; an app calls them too. Where a truth is
generated or held by code, this guide points at it rather than copying it:

| what | its authority |
|---|---|
| every call an app reaches, on every tier, every UI kind and every permission | [`api_reference.md`](api_reference.md), its facts written from `native/os_calls.json` and the UI tree's contract |
| what the UI tree's engine holds a page to | `native/moy_uitree/contract.json` (§3) |
| the immediate `ui` verbs | `docs/history/ui_api_2026-10.md` (§3, "The immediate API") |
| a Python app's globals per permission | `runtime/shell/system_api.py` |
| how the OS runs processes, and why | `docs/os_2026-11/processes.md`, `tiers.md`, `between_apps.md` |
| an app's own service: its `entries` and the calls that start it | §7, `runtime/system/scheduler.py` (AN APP'S OWN SERVICE) |
| which board runs which tier | `docs/os_2026-11.md` §5 |

Two worked examples run in the host suite, `tests/test_app_examples.py`: a
Python app on the UI tree with a list longer than the screen and prefs
(`tests/fixtures/apps/shopping.moy`)
and a Lua service answering a message (`tests/fixtures/apps/echo_lua.moy`).
`system_carts/moybyte.notes.moy` is the full-size app. Moy Mesh, an
installable app in moybyte-org/carts (`carts/moymesh/`, `pkg install
moymesh`), is the whole app in Lua: a UI tree window over a service that holds the
LoRa radio by handle and wakes on it, a Meshtastic node of its own (the
channels and presets a Meshtastic setup names, its NodeInfo under the
console's name from `moybyte.name()`, direct messages under the nodes' X25519
keys, its own pair the console's, `moybyte.key_make`); its copy
`tests/fixtures/apps/moymesh.moy` runs in `tests/test_moymesh_app.py`.

---

## 1. Your first app

An app is a `.moy` folder: `manifest.json` and a main script. No build, no
registration, no firmware. Its interface is a UI tree (§3): it declares its
state and its actions, describes its page once, and the console's engine
draws the page, moves focus and runs an action when a person takes it.

**Python** (`counter.moy/`):

```json
{
  "format": "moy-1",
  "title": "Counter",
  "runtime": "python",
  "main": "main.py",
  "extensions": ["moybyte.uitree"],
  "moybyte": {"type": "app", "permissions": []}
}
```

```python
s = ui.state(count=0, loud=False)
ui.app("Counter", icon="calc")


def add():
    s.count += 1


def reset():
    s.count = 0


ui.action("add", "Add one", add)
ui.action("reset", "Reset", reset, when="count", off="grey")


def build():
    with ui.page("Counter"):
        with ui.group("Count"):
            ui.info("Count", "{count}")
            ui.toggle("Loud", "loud")
            ui.link("add")
            ui.link("reset")
            ui.label("{count|plural press,presses} so far, {loud?loud:quiet}")
```

Read it top down:

- `ui.state` declares the app's state, typed by its first values: an int and
  a bool. Only a handler writes it.
- `ui.app` names the app: its title and its icon.
- `ui.action` names what a person can do: a name, the words every node
  shows for it, and its handler. `when="count"` makes Reset unavailable
  while the count is 0, and `off="grey"` says it stays on the page, dimmed,
  meanwhile.
- `build` is the root page. It runs once, at the open, and reads no state:
  `"{count}"` is a template the engine fills in, and `"loud"` names the
  state the toggle writes. A link fires its action on Enter, A or a tap.

The app defines no `_init`, `_update` or `_draw`: the engine runs the page.

**Lua** is the same app with `"runtime": "lua"` and `"main": "main.lua"`. A
page is a named function, and a node's props go in a table:

```lua
ui.app("Counter", { icon = "calc" })
local s = ui.state { count = 0, loud = false }

ui.action("add", "Add one", function() s.count = s.count + 1 end)
ui.action("reset", "Reset", function() s.count = 0 end, { when = "count", off = "grey" })

ui.page("counter", function()
  ui.group("Count", function()
    ui.info("Count", { value = "{count}" })
    ui.toggle("loud", { label = "Loud" })
    ui.link("add")
    ui.link("reset")
    ui.label("{count|plural press,presses} so far, {loud?loud:quiet}")
  end)
end, { title = "Counter" })
```

Both halves are one conformance fixture (`tests/uitree_conformance/counter/`),
held to one trace and one picture, and its compiled half is §3's C example.

**Start from a template:** `moy app new Counter` writes this folder, its
manifest with an `id` (§2). `--tier lua|wasm|wasi|c` writes the other tiers'
(the Lua app above, §3's compiled counter, a WASI or C command) and
`--service <tier>` an app's own service. `moy app check counter.moy` says
what the console would refuse and which permissions the code uses that the
manifest does not ask for (or asks for and never uses), `moy app build
counter.moy` compiles a wasm or C program from its `src/` for every chip, or for those
`--chip esp32s3|esp32p4|host` names (Python and Lua have nothing to build), and `moy app stubs counter.moy` gives an editor the
tier's names. `moy app` is moy-spec's `moy` running Moybyte's plugin,
`moy-app`, which `make setup` installs (`sdk/README.md`). The UI tree's own
checks are `tools/uitree_check.py counter.moy` (Python) and
`tools/uitree_lua_check.py counter.moy` (Lua): every page built once with
nothing drawn, every mistake reported with its code (§3, Errors).

**Run it in the simulator:** `python tools/simulate_desktop.py --cart counter.moy`
(`--windowed --size 1024x600 --font-scale 2` for a P4's desk). The simulator
copies the folder into its store, `~/.moybyte/projects`, over the copy there
at every launch, so each run is the folder as it is; `moy app push counter.moy`
copies it there without a launch.

**Run it on a board:** `tools/board.py tdeck push counter.moy` (or `moy app
push counter.moy --board tdeck`) copies the folder into the board's store, then
`tools/board.py tdeck run Counter` opens it (any board id from
`tools/board.py ports`; the `on-glass` skill has the rest).
On the console itself, the home's Make tab makes and edits carts, apps
included.

**Start here, per tier.** The same six steps in every tier; the rest of
this guide is each step in full.

| step | Python | Lua | wasm app | WASI program | C program |
|---|---|---|---|---|---|
| the manifest (§2) | `"runtime": "python"` | `"runtime": "lua"` | `"runtime": "wasm"`, `"extensions": ["moybyte.app"]` | `"runtime": "wasm"`, `type` `command` or `service` | `"native": [chips]`, `type` `command` or `service` |
| permissions (§6) | its list; the prompt calls it trusted | its list, enforced | its list, enforced at load | its list | `full_access` and its list |
| entry points (§7, §11) | an app's state, actions and `build` (§3); a service's `moy_start`; a command's `main(argv)` | an app's state, actions and pages (§3); `moy_start` | the exports `_init`, `_update`, `_draw`, an app's `_draw` running `ut_frame()` (§3) | `_start` | `main` |
| messages and timers (§8, §9) | `moybyte.on`, `send`, `every`, `after`, `at` | the same | `moybyte_on`, `moybyte_recv`, `moybyte_every` | `poll_oneoff` on `MOY_EVQ_FD`, `moybyte.os` | `poll` on `MOY_EVQ_FD`, `moy_on` |
| files (§5) | `files` | `files`, `io`, `os` | `files_*` imports | WASI's own and `moybyte.os` `files_*`, in the granted folder | POSIX, in the granted folder |
| build and test on the host (§12) | `tools/simulate_desktop.py --cart`; `tests/test_app_examples.py` | the same | `moy app build`, then the simulator | `moy app build`; the terminal | `moy app build --chip host`; the terminal |
| example | `tests/fixtures/apps/shopping.moy` | `tests/fixtures/apps/echo_lua.moy` | `tests/fixtures/wasm/app_talk.moy` | `tests/fixtures/wasm/wasi_svc.moy` | `tests/fixtures/elf/elf_svc.moy` |

Badges (`award`, `progress`, §9) are a call in every tier and may be called
freely, every frame if need be.

**Which tier for which work.** Every tier reaches the same calls (§10), so
choose by cost and reach, not by what is available:

| the work | the tier | why |
|---|---|---|
| an app with a window, most apps | Python or Lua | the fastest to write and change, and the console's own apps are Python; Lua is sealed to its permissions, Python is trusted (§6) |
| light background work: a reminder, a sync, an alarm, a reply to messages | a Lua service | a small state of its own on its own task, sealed like a Lua app |
| a game, or one binary for every board and the browser | a wasm app | compiled once for every chip, sealed by its imports |
| a command, or heavy work that is portable: a codec, a protocol, a compressor | a WASI program | the same portability, with POSIX-style I/O; each running instance holds its own linear memory, in 64 KiB pages, which a P4 affords and an S3 feels, so prefer a Lua service for light work there |
| work near the hardware, or one chip's full speed | a C program (ELF) | built per chip, and unsealed on the S3s (`full_access`, §6) |

**What a service survives.** A service outlives its app's window on every
tier. On the S3s a game that needs the whole board stops the VM. Python
services pause: they are stopped before it and started again after it, a new
process with fresh timers. Every Lua, wasm or C service keeps running: its pid
and timers carry on and its messages to other services arrive, while a call
that needs the console (a notification, a role the shell serves) waits until
the game ends (`docs/os_2026-11/processes.md` §5). The P4s have no VM stop.

## 2. The manifest

moy-spec's fields sit at the top level (SPEC.md §3.1 is their authority):
`format`, `title`, `id` (`<author>.<name>`, #162: what your grant, prefs,
consent and crash strikes are keyed by; without it, the folder's name less
`.moy`, which is also its name where another folder is named for that id:
the folder `<id>.moy` owns it, `moy_store_base.id_in_folder`), `version` (an integer; bump it when a seed cart changes, #47),
`runtime` (`python`, `lua`, `wasm`), `main`, `canvas` (`320x240`, the default,
`160x120` or `128x128`), `fps`, `extensions`, `input` and `palette`
(`docs/moy_cart_api.md` has how a Moybyte cart reads each).

Moybyte's fields go in ONE object, `"moybyte"`; at the top level they read as
absent (`runtime/carts/moy_store_base.py`, `VENDOR_KEY`):

| field | is | more in |
|---|---|---|
| `type` | `game` (the default), `app`, `service` or `command` | §3, §7, §10 |
| `permissions` | what the app may reach: §6's names | §6 |
| `required` | permissions it cannot run without: absent, its launch is refused by name | §6 |
| `animates` | `true`: draw every frame (a clock, a meter); an app draws on change otherwise. In a picture wallpaper that moves: its code draws sprites over the picture | §3; `docs/theme_and_shell_2026-11.md` §3.9 |
| `start_page` | `true`: an app that can be the console's front page: Settings' "Start in" offers it, and a console set to it opens it by itself at full screen, over its own home, and brings it back when nobody touched the console for a while (Settings, "Go back to it after"): the app counts nothing. It is for an app of `type: "app"`, and it promises nothing: the person picks | `docs/theme_and_shell_2026-11.md` §8.14 |
| `handles` | the MIME types it opens (`"text/markdown"`, `"image/*"`) | §5 |
| `receives` | the message names another app may send it | §8 |
| `entries` | the cart's entry points beside `main`: `{"service": file}`, its own service's program | §7 |
| `restart` | `"on-crash"` or `"always"`: its service starts again after an end nobody asked for, unless the person set another policy | §7 |
| `service_kib` | the RAM its own service needs to run, in KB: where a board runs the service (a Zero), the start checks it against the board's budget | §7 |
| `achievements` | the badges a game declares | §9 |
| `native` | the chips a C cart carries a module for (`["esp32s3", "esp32p4"]`); one that uses an ESP32-P4's vector unit asks `cfg("vectors")` first, 1 where the console keeps its registers for a module's threads (`native/moy_elf/moy_umode.h`, THE VECTOR UNIT), and one whose picture is larger than its screen asks `cfg("wide_frames")`, 1 where the console scales such a frame (`moy_present_size`) onto the glass by itself; one that writes as it runs asks `cfg("on_card")`, 1 where its files lie on a card and not in the chip's flash | §10 |
| `modules` | a compiled cart's module for each file type it opens, run in place of its main when it is opened with such a file (`{"gbc": {"types": [...], "native": [...], "memory": 64}}`, `runtime/system/cart_modules.py`), which it reads as its own `open.<ext>` and whose name is its `cfg("opened")`, and `cfg("restarted")` is 1 where the pause card's Restart began the run; the run ends at that main, run again, where the main itself opened the file; `"wasm": "browser"` keeps its wasm module to the browser, so a board whose chip `native` leaves out refuses it before it loads; `"match": "<8 hex digits>"` is the module's number, equal for all its builds, and two consoles play a match only where theirs agree (`docs/netplay_v1.md` §2); `"heap": [KB, KB]` is what its native build takes beside its file once it runs, in all and its largest block (a third number: the most of the opened file it holds; a fourth, where it plays with less of it, the least, its run then told how much there is room for as `cfg("opened_kib")`; a fifth, what more it plays better with, which its run reads as `cfg("room_kib")` where the console holds it, else 0), and a console with less free refuses the start with both amounts; `"heaps": {"esp32s3": [KB, KB]}` is a chip's own, in place of `heap` there; `"start": "own"` asks for a start of its own, with no console beside it and a P4's whole L2 cache (`native/moy_kernel/README.md`, A game's start), given where the console has one and nobody plays along, and the module reads and does the same either way; `"buttons"`, the buttons this module reads in place of the cart's, and `"faces"`, what the touch pad prints on A, B, X and Y (`docs/moy_cart_api.md`, Input) | §5 |
| `wasi` | `true`: an app that is a WASI command the Player runs, drawing its screen whole (`moy_present`) | `runtime/run/wasi_run.py` |
| `audio_ring` | a compiled cart's audio ring depth in frames | `docs/os_2026-11/hardware.md` §2 |
| `world` | the 2D event world's settings, an object: a game that requires the extension `moybyte.world` | `docs/moy_cart_api.md`, The event world |
| `pause` | where a game played by touch wants the console's pause button when it lies over the picture: `top_right`, `top_left`, `bottom_left`, `bottom_right`, or `own`, for a game with a way out of its own (`quit()`); with none it lies a little under the top right corner | `docs/moy_cart_api.md`, `"input"` |
| `config`, `edit` | the "Make it mine" values `cfg(key)` reads and the Editor's rows that change them | `runtime/carts/moy_carts.py`, `NEW_TEMPLATE` |
| `assets` | a cart's scenes, in order | `docs/moy_cart_api.md`, Scenes |
| `glass`, `pictures` | a wallpaper drawn per glass, a picture wallpaper | `docs/theme_and_shell_2026-11.md` §3.9 |
| `min_screen` | the least screen the cart is for, `[1024, 600]`, held either way up: a console with a smaller one lists it in Get Carts with the reason and no Get (`pkg.cant_run`), its Theme and wallpaper does not list it, and an install or a launch is refused in words (`moy_store_base.screen_why`) | `docs/moy_cart_api.md` |
| `saver` | a wallpaper's pictures as a screensaver, `{"320x240": "gorge_saver"}`: a console whose screen is exactly that size and too small for the desk picture (`min_screen`) is offered the cart all the same, and Use makes it the screensaver (`moy_store_base.screen_why`) | `docs/moy_cart_api.md` |
| `graduated` | written by the Editor when blocks become code; never by hand | `runtime/editors/blocks.py` |
| `editor` | `"junior"`: the Editor opens the cart in Editor Junior; Grow writes `"grown"`, whose full Editor offers Back to Junior in any session, and Back to Junior writes `"junior"` again; a cart that opens read-only opens in the full Editor | `docs/media/editor_2026-12/README.md`, "Editor Junior" |
| `junior` | Editor Junior's field: the hero (the thing the player steers), the first open's card picture and the cart's challenges, a level each, which pick Moy's hints and earn the stars | `docs/junior_learning_2026-12.md` §8.3 |
| `api` | the console API level the cart needs (an integer); none is the lowest | "The API level", below |
| `read_only` | `true`: a shipped cart the Editor opens read-only, from every door (the home's Look inside, See why, a project file's return): an edit is taken back and offers Make my own, the user's own copy, which carries no flag (owner, 2026-12-20, #452). The shell's apps carry it, the games do not | `Workstation.looks_inside` |
| `system`, `order`, `targets`, `app`, `fixture`, `seed` | the seed carts' (`system_carts/`): a system cart, its place, the targets it ships to, a shipped app's declaration, `true` for a test fixture, which only the host seeds: no console image or browser bundle carries it and no release publishes it as an official cart; and `seed: false` for an official cart no store is seeded with: the release publishes it, Get Carts installs it, and no image, browser bundle or host store carries it | §13 |

### The API level

The console API level is ONE integer, `API_LEVEL` in
`runtime/carts/moy_store_base.py`, that goes up whenever anything an app can
reach grows or changes: a row, role, permission or error code of
`native/os_calls.json` (and with it every tier's names: Python, Lua, `ui`, the
compiled and WASI imports, the ELF table), a manifest field
(`moy_store_base.VENDOR_FIELDS`), the moy-spec format level the console runs
(`runtime/run/player_fit.py`'s `FORMAT_LEVEL`), or the UI tree's contract
(`native/moy_uitree/contract.json`, §3: a kind, prop, word, verb, role,
`takes=` value, retired name or error code, and whether each is built; its
prose is left out), or the game verbs Moybyte adds to moy-spec's (the cart
verbs' names, a layer's methods, the verbs that also draw an Image and each
`moybyte.*` extension a compiled cart imports, `tools/api_level.py`'s
`game_table`), or the names reserved for a later level (its
`reserved_table`), or the 2D event world's (its `world_table`: a world
cart's names, a kind's props, an actor's fields and the events), or the names
of Python and Lua alone (its `own_table`, read from the reference's rows), or
the words no other table has (its `words_table`: a label's tones, a drawing's
records, the `cfg()` keys the console answers, a device's messages). `tools/api_level.py` pins a
fingerprint of those tables on the line below the level, and
`tests/test_api_level.py` fails a table that changes while the level stands; the
fix it names is to bump `API_LEVEL` and re-pin with `tools/api_level.py`.

A name's level is beside it in [the reference](api_reference.md), whose
generator gives a new one the console's.

**A new name (owner, 2026-12-30): no new row without a review.** Before it is
built, whoever wants it writes down what it does, who but the app that asks for
it would use it, what already does nearly that, what a person is told where it
needs a permission, and what it is called and answers in Python, Lua and C. The
owner agrees, and then its line goes into `tools/api_reviewed.txt`, by hand,
with the date. `tests/test_api_level.py` compares that list with the tables, so
a call, argument, prop, word, manifest field or permission without a line is
red, and so is a line whose name is gone. A name only one cart of ours may use
is no way around it: there are none.

**The rule (owner, 2026-12-25).** There are no users yet, so a name nobody's
cart uses is renamed or removed outright: no cart in `system_carts/`, in
moybyte-org/carts or in a published release. Where one does, the old name
works until that cart is published again. Every change bumps the level
(`API_FROZEN` beside it), so an older console refuses a cart that needs a
newer one, and a cart that says a name that is gone is told what to use
instead, by the console as it stops and by `moy app check`
(`gone_names.GONE`). Level 1 is the API as it was
before the image verbs. What came later and is no name of the reference's: a
pad's other buttons, the manifest's `"buttons"` (level 13, moy-spec's SPEC.md
7.3); the manifest's `read_only` (9), its `modules` (12) and their `wasm` (16),
`match` (19), `heap` (20) and `heaps` (23); its `world` (21); and at level 24
`cfg("wide_frames")` and what went: `net`, `on_net`, Python's `wifi`, `moybyte.menuitem` in a script, and
the native rows retired before it; a module's `start` (26); `moybyte.http`'s `request`, `moybyte.secret_set`
with its `secret`, `moybyte.socket`, `open_app` on an installed game, and the manifest's `pause` (29); an app's sign-in and the manifest's `saver` (30);
`cfg("on_card")` and `cfg("restarted")`, the manifest's `restart` and a module's `buttons` and `faces` (31);
a drawing's `move` records (32) and its `ease` records (33). `moybyte.mic.read` answers bytes in Python
since 25, samples before. Level 34 is what the review of 25 to 33 changed (owner, 2026-12-30): the manifest's
`start_page` (was `front`) and `min_screen` (was `screen`); `moybyte.screen_light` under its own permission
`screen` (was `moybyte.screen` under `house`), `moybyte.house.pair` and `on` (were `moybyte.pair_home` and the message
`"house"`), its `set`'s `on=` and `level=` (were `lit=`, `light=`), a socket's `on` (was the message `"socket"`) and `login=`, its
`secret=` for any server; `moybyte.picture.hour` and `.depth` (were `moybyte.hour` and `.depth`); `moybyte.sun` with
both times at once, `moybyte.installed` in rows, `moybyte.idle` whatever plays, `announce_err` (was `say_err`); True or
False from `lit`, `secret_has`, `sign_in`, `front`, `open_app`, `open_with`, `share` and `pick`; `theme.home` and
`cards cols=` beside a `look=` gone, and the UI words §3 lists. Level 35 is a
drawing's colour runs. A console
built before a level reads a cart that needs it as needing a newer firmware.

A cart names the level it needs as `"moybyte": {"api": N}`, the lowest level
that has everything it uses; a cart that names none needs the lowest, 1. A
console at that level or above runs it and lists it. Below it:

- the launch is refused before any of the cart's code runs, on the "Needs a
  newer console." notice a newer `format` gets (the Player), or with the
  refusal a service, command or install reads (`runtime/shell/app_perms.py`);
- Get Carts still lists it, as "Needs update", saying which level it needs
  and which this console has (`cart_index.newer_why`), and will not get it.

An official cart (a seed cart its release publishes, `tools/web_pack.py`) is
published at the level it needs: the higher of the level its manifest names
and the one its files show it uses (`tools/api_level.py`'s `cart_level`: a
compiled cart's imports, a source cart's image draws), so a console of an
earlier level still lists and gets every official cart that uses nothing newer.
Only the browser console add-on is matched to the image's own page (#271).

## 3. The UI tree: drawing an app

An app's interface is a UI tree. The app declares typed state and named
actions, and describes each page once; one C engine (`native/moy_uitree`,
the one the console's own apps run on) lays the page out, draws it in the
console's theme, moves focus, routes keys and taps to the actions and
answers the host's Back. Python, Lua and compiled apps share it, each in its
own spelling:

| tier | the API | the manifest |
|---|---|---|
| Python | `ui` is the UI tree (`runtime/uitree/uitree.py`; `runtime/run/player_tree.py` runs a cart) | `"extensions": ["moybyte.uitree"]` |
| Lua | `ui` is the UI tree (`runtime/run/uitree.lua`) | `"extensions": ["moybyte.uitree"]` |
| compiled (wasm) | `ut_*` over the `uitree_*` imports (`sdk/include/moybyte/uitree.h`) | `"extensions": ["moybyte.app"]` |

`native/moy_uitree/contract.json` is the authority on every kind, prop,
verb and error code below; `tests/uitree_contract/known.json` lists where a
tier lacks one, and this guide names only what the Python tier builds.

### The model

**State.** `s = ui.state(...)` declares the app's state once, at the top
level. Each name is typed by its first value, and a write of another type is
an error (S02):

| declared as | holds |
|---|---|
| `0`, `1.5`, `""`, `False` | an int, a number, a text, a bool |
| `ui.enum("a", "b", init="a")` | one of named values |
| `ui.opt(0)` | a value that may be absent: it draws as nothing and is false in a condition |
| `ui.record(field=initial, ...)` | a fixed set of typed fields, written whole (`s.r.set(field=...)` in Python) |
| `ui.model(key="id", id="", name="")` | rows keyed by one field: a list, a table, cards |
| `ui.row_of("items")` | a row of `items`, held by its key: a list's cursor, the row a page shows |
| `ui.doc("", "markdown")` | a text document the engine owns (Documents, below) |

A handler reads `s.count` and writes `s.count = 3`. A model is written whole
(`s.items = [{...}, ...]`, Lua `s.items:set({...})`) or by its verbs
(`put(row)`, `update(key, field=...)`, `remove(key)`, `get(key)`; Lua's
`s.items:put(row)` and kin), never by index. A row a handler is handed is
read-only.

**The app.** `ui.app(title, icon=...)` declares the app once, at the top
level (D04 without it): its title is a template (the bar's zone, the desk
window's strip and chip), `size=(w, h)` its window in desk units or
fractions of the glass (`"7/8"`), `min=(w, h)` the least a window shrinks to,
and `back=` an action Back runs where no page is left to pop (`"pages"`, the
default, leaves the app). Where a window stands is the console's (D01).

**Actions and hooks.** `ui.action(name, label, handler, ...)` is something a
person can do: the label names it on every node and in the hints band. A
node names an action by its name (`ui.button("add")`). `ui.hook(name,
handler)` is a handler no person sees, named by a node's `on=` or
`changed=`, a timer or a post. Their props:

| prop | does |
|---|---|
| `takes=` | what every site hands the handler: `"none"`, `"row"` (the model row the action came from), `"arg"` (a site's `arg=`), `"char"` (a typed character, with `chars=`), `"pointer"` (a canvas's event), `"cells"` (two cells, from and to: a game's `ui.items` drop, `runtime/run/player_tree.py`) |
| `when=`, `off=` | a condition under which the action is available; `off="hide"` removes its nodes meanwhile, `off="grey"` dims them and takes them out of focus |
| `row=` | the `row_of` whose row the handler gets wherever it is taken (a list's verbs in a band or a menu) |
| `keys=` | key shortcuts: a letter, `","` or `"."`, `"ctrl+d"`, or a role, `"role:search"` (§4) |
| `hint=` | the hints band's words for it (`""` keeps it out of the band) |
| `icon=` | the icon a button or tool shows for it |
| `push=` | a page function the action opens, with no handler |
| `unit=` | the unit it belongs to: live only while a switch case of that unit shows (Python's case `(body, "code")`, Lua's `{ body, unit = "code" }`), so two units may share a key; a key that reaches two shown units is U08. A hook takes it too |

The commands a handler gives: `ui.push(page)` opens a page over this one,
`ui.pop()` closes it, `ui.focus(key)` moves focus to a node,
`ui.after(ms, name)` runs an action or hook later (`ui.cancel(name)` drops
it), and what no handler hears (a service's message, a callback) goes to a
hook by `ui.post(name, value)`, which runs it before the next frame. The hook named `opened` runs as the app opens: where an app fills its
models and reads its prefs. The one named `themed` (level 34) runs before the
first frame in another theme: where an app draws anew what it draws itself.

A work is a step the engine runs once a frame while its condition holds,
after the frame's input and paint, as a handler: Python's
`ui.work("index", step, "busy", budget=4)`, Lua's
`ui.work("index", step, "busy", { budget = 4 })`. The step takes nothing
and reads state; `budget=` is the milliseconds a step should take (an int of
1 to 16, W02), and a step past it is counted in the trace's line for the
run, one line where it falls due and one where it ends, with what it wrote.
A work with `unit=` steps only while its unit shows.

A page that shows one row takes it as its argument: it declares `arg=` (a
`row_of`) and is pushed with its row, Python's `ui.page("Thread", arg="sel")`
by `ui.push(thread, row)`, Lua's by `ui.push("thread", row)`, a compiled one
by `ut_push_row`. The push writes the row into that state (Python's once the
pushed page is built, since only its build names its `arg=`), and each page
on the stack keeps the row it was pushed with: when the page over it pops,
the state holds that row again (where it still stands), so a page pushed
over itself on another row steps back to its own. A push that hands a page
no row, a row of another model or a key no row has, or a row to a page with
no `arg=`, is P04 at the push.

A page's `shown=` names an action or hook that takes nothing, which runs
each time the page becomes the top page: at its push, and at the Back
that pops the page over it (after its `arg=` holds its row again), before
the frame that draws it; the first page at the open runs `opened` instead.
It is where a page shapes what it shows from its argument, as Moy Mesh's
thread does its messages and draft. Python and Lua pass it with the page
(`ui.page(title, shown="name")`, Lua's `{ shown = "name" }`), a compiled
page as its first prop (`ut_p_shown("name")` after `ut_page`).

**The pages' slide.** A page may name the pages at its two sides, `beside=`
(level 29): Python's page functions, `ui.page("Home", beside=(apps, house))`
with `None` for a side that has none, Lua's page names, `ui.page("home",
build, { beside = { "apps", "house" } })` with `""`. A compiled page has none:
its next page has no name before it is built. A console that can show
two pages at once then moves them: a finger across the page takes it along
where an action of the page's answers that way (`role:swipe_left` brings the
right one in, `role:swipe_right` the left), and letting go runs that action,
or lets the page spring back; a handler that pushes or pops to a page beside
the shown one slides to it by the clock. The page that comes in is its picture
as it last stood until it has landed, then itself; for a Lua app's page that
nobody saw yet the console has one made while the shown page rests, its build
run and its `shown=` not. A page with no picture comes in as the outlines of
one. A page that names none, and every page on a console that shows no two,
changes at once, and the actions are the same (`native/moy_ui/moy_ui_api.h`, THE PAGES' SLIDE; the consoles'
word is board.toml `[canvas] page_slide`).

**Places.** `ui.go(page)` (level 34) shows a page as the app's place: the only
page open. Going from place to place never piles pages up; Back from one leads
to the app's first page, and from there out. `ui.push` opens a page over the
place, `ui.close(page)` closes one wherever it lies and answers whether it was
open, and `ui.pages()` tells what is open, the place first.

**Left alone.** A console whose start page the app is brings it back to its
first page once nobody touched it for as long as Settings' "Go back to it after" says.
`ui.page(title, stay="timing")` (level 34) holds that while the condition does:
a page somebody is in the middle of, a timer that runs. `stay=True` always does.

**A page without the bar.** `ui.page(title, bar=False)` (Lua's `{ bar = false }`,
level 29) takes the console's bar off an app that has the whole glass while the
page is the top one: no title, no buttons, and the bar's rows in the colour of
the page's own top left corner. The page lies where it does under a bar
(`content_rect()` is the same), so nothing of it moves. The bar is back with
the page under it, or with one that opens over it, and an app in a desk window
keeps its title. The page says itself how a person leaves it, since the bar's
own way is not in sight.

**A front page.** An app a console can stand showing, a home panel or a clock,
says so in its manifest: `"moybyte": {"start_page": true}` (level 34). At full screen
each of its places then has the whole glass
(`content_rect()` is the canvas), and the console's bar comes over them with a
swipe down from the top edge (`docs/shell_ux_v1.md` §5). A page pushed over them
is laid out under the bar. The person can keep the bar in Settings, so a page
reads its room and never assumes it.

**A page's room.** A build that shapes itself by its room asks `ui.room()`
(level 34): the page's width and height, and what a pixel of spacing is, all in
the unit a split's `sizes=` take. It is the room the page will have, the
console's bar in or away, before the bar has moved. The build runs again before
the frame its room is another: a window made larger, a turned glass, the bar
kept. `ui.text_size("20:48", face="display", scale=4)` (level 34; Lua's
`ui.text_size("20:48", { face = "display", scale = 4 })`) answers the width and
height a text takes as a label, in the same unit, with `w=` its words wrapped in
that: so a page breaks a name or chooses a large line's `scale=` for its room.
`reads=` names the states a page is built from (`ui.page("Home",
reads=["layout"])`, Lua's `{ reads = { "layout" } }`): the build may read
those, and runs again before the frame after one of them moved. Focus and
scroll stay by their nodes' keys. What a page only shows is a template's.

**Pages built once.** A page is a function that describes nodes and reads
no state but those of its `reads=`. Python's root page is the function named `build`, and a page opens
`with ui.page(title):`, its containers `with` blocks. Lua registers each
page by name, `ui.page(name, build, { title = ... })`, the first registered
opening, and a container takes its body as its last argument. A page builds
at the open (or at its push), and from then on the engine evaluates its
templates and conditions each frame: a node never rebuilds because a value
changed.

**Templates and conditions.** A text prop is a template: literal text with
`{...}` pieces the engine fills in.

| piece | shows |
|---|---|
| `{count}` | a state's value; `{rec.field}` a record's field, `{doc.line}` a document's |
| `{.name}` | the field of the row a node stands in (a list's body, a card, a column) |
| `{count\|plural press,presses}` | the number and the word that agrees with it |
| `{x\|fmt %.1f}` | a printf spec over an int or a number |
| `{mode\|map MODES}` | an enum's word from a label table, `ui.labels("MODES", {"a": "Apple", ...})` |
| `{items\|count}`, `{n\|bytes}` | a model's row count; an int as a size in bytes |
| `{loud?on:off}` | one of two texts by a condition (a `:` inside a branch is `\:`) |
| `{@desk?28:20}` | a system value: `@desk`, `@handheld`, `@wide`, `@tall`, `@touch`, `@input`, `@focus`, `@current` |

A prop that is a condition (`shown=`, `when=`, `focus=`, `marked=`) is a
name (true where a bool is true, a number non-zero, a text non-empty, a
model holds rows; an enum is compared, `mode=a`), `!name`,
`name=value` or `name!=value`, joined by `&&` or by `||` but never both.
`ui.derive("ok", cond="a && (b || c)")` names a longer one, and
`ui.derive("line", text="...")` a template. A derive may read one declared
below it, and derives that read each other are a cycle (G01). Every node
takes `shown=`, which hides it while its condition is false.

**Strict errors.** Every mistake is an error with a code, the app's file and
line, what was expected, what was found and the fix, in one line:
`error[A01] main.py:12: ...; fix: ...`. There are no warnings. A mistake
raises at the call that makes it, a declaration's as the app loads and a
page's as it builds, and the run stops on the stop card (§11). The rules
are the engine's, one body on every front: a declaration's and a build's
(an enum's values, a state's and a model's types, an action's options,
keys and handler, an app's fields, a switch's cases, a label table's words:
`uit_check_decl`) and a node's props (`uit_check_prop`), both in
`native/moy_uitree/moy_uitree_check.c`, which a front hands what the app
declared at the call that declares it, raising the engine's code and text
at that call's line. Where a node may stand (two siblings with one key,
N02; an item outside a menu or a list's row, a card outside a cards, N03;
the one growing child of `ui.panes`, N07) and the state a site names (S01,
T03: a `bind=`, a `switch`, a list's `cur=`, `current=` and `filter=`, a
pane's `size=` and `start=`, the panes' `focused=` and `grown=`, a text
editor's `find=` and `marks=`), a popover's `anchor=` (N06) and a control
bound to its row's `.field` (T02, T03, T05) the engine checks as the page
lowers, at the node's line. The run rules are the engine's too (`uit_check_run`): the app's
store keeps what runs (a handler, a build, a canvas's draw, a compiled
app's too) and answers each write, read and command as it happens (S06,
S09, B01, B02, R01, A10; a picture's `put` and `drop` outside a handler is
S06); a front's state proxy hands the write over before it keeps it and
raises the refusal. A front refuses alone what it cannot hand over at all:
its own calling convention (a Lua verb's head that is no text, a body that
is no function) and its own values, which the engine never sees: the shape
of a record or a row written (S02–S05: a field's type, an unknown field, a
write into a row, a row of the wrong shape), and a push's argument and the
first page's pop (P04, P05), whose page stack is the front's. Templates, conditions and derives have one compiler, the
engine's (`native/moy_uitree/moy_uitree_lang.c`): its mistakes are raised as
the page lowers into the engine, at the line of the call that holds the
source, with the engine's text, which names what it found and the fix
(`uit_error_fix`). The checkers find them with nothing drawn:
`tools/uitree_check.py` imports a Python app (a cart by its folder) and
builds every page for every size class, and `tools/uitree_lua_check.py` runs
a Lua app's scripts and builds its pages; each lowers every page into the
engine's store. The codes are in the table below.

### The kinds

Each kind is `ui.<kind>(...)`, a container's body a `with` block, in Lua a
function given last. Lua passes the props in a table after the head
(`ui.toggle("loud", { label = "Loud" })`, §1). Every node takes `shown=`; a
row's child takes `grow=`, a grid's `span=`. A kind marked "no Lua" is
Python's alone: `slot`, `lent` and a `tools` row's `lend=` are the shell's,
and every Lua page is an app's (N09), so a Lua app never meets L03 either;
`tests/uitree_contract/known.json` lists each gap a layer has. The text
editor and its document are the C engine's on every front
(`native/moy_uitree/moy_uitree_doc.h`), as pictures are, a compiled app's
too (Pictures, below).

Panes take their head, then their props and body:
`ui.panes("row", "ws", { focused = "cur" }, function() ... end)` (the key
optional), `ui.pane("side", { size = "side_w", start = 280, title = "Files" },
function() ... end)`, a pane's `min=` `{ 224, 48 }` or by tab
`{ code = { 224, 48 }, _ = { 64, 48 } }`, and `ui.tools("t", function() ...
end)`. The engine lays them out and draws and drags their dividers; the
front end keeps the pane the keys reach, which a press in a pane or a focus
moved into one gives it, and writes its key to `focused=`. The workspace's
keys are the front end's on both tiers, traced alike: F6 and Shift+F6 step
the pane, Ctrl+Shift+Enter grows it into `grown=` (Back or the chord again
puts it back), Ctrl+0 puts every divider back, Ctrl+Alt+arrows move the
pane's right or bottom divider 8 desk units.

[The reference](api_reference.md#the-ui-tree) has every kind, what it is, its
props and an example.

### Layout

**A flowing page** stacks its nodes down its room. A page whose rows run
past its room scrolls and draws its scrollbar's thumb, as a `ui.scroll`
region does; the engine moves focus into view and keeps each region's
offset. A list, a table, a `scroll` region and a `text_view` scroll on the
engine's one scroll model and get their fast frames from it (shift frames,
`docs/surface_model_v1.md` §14.7): an app keeps no scroll offset or frame
path of its own (owner, 2026-10-29). A long document is a `text_view` or a
`text_editor`; a long list is one `rows` or `table`.

**Rows.** A `row` sets its children side by side on one line of the stack:

- a button at its natural width unless `grow=True`, a field growing, a
  picture beside a `group` column of labels, a `rule()` a line down the row
  between its neighbours, a label after the row's filler at its end; the
  filler is a `grow=True` button, else the first other child but a
  `size="text"` label, which keeps its text's width (Blocks' "Add:" before
  its scope chip); children all at their own widths are centred; what they draw ends at
  the page's view, as a stacked row's does;
- `wrap=True` packs its children from its start at their natural widths (a
  group as wide as its widest child), one that does not fit starting a line
  under them (the desk home's buttons); in a group's column the row stands
  at its cell; on a placed page each line is a row tall and the stack gives
  the row its lines (Notes' tools in a narrow window);
- a row of buttons wider than its room closes its gaps, then stands its
  labelled icon buttons as their icons alone, from the end, until it fits;
  a row from a model's cells (`ui.rows(dir="row")`) keep their labels and
  are cut, the widest first, to one width, and dropped from the end where
  even that does not fit;
- `ui.row(key, grow=True)` on a flowing page fills its stack, so the rows
  after it stand at the page's foot and the page fits its room.

**The foot.** `ui.foot()` (the end look) docks its buttons at their natural
widths at the page's end, a status label before them, under what scrolls;
`look="share"` shares its width among them. `ui.toast(text, icon=)` is a
pill over the page above its foot (`look="flat"` in flat fills, filling the
page's room), and with `sub=` a banner: a card at the top centre of the
page, `text` over the `sub` line, `burst=` (0..255) its confetti;
`look="badge"` is an achievement's banner instead, at the foot of the
page's room, ringed in the accent, `burst=` its shine crossing it, and
`look="secret"` the badge's with the confetti too. A dialog lies over the
page.
`ui.page(title, status=)` leads the hints band with its words (a page laid
out in a split, its own or one in a switch's shown case, has the band cut
from its room). A split among a page's other rows, or in a group or a
scroll, stands where they flow instead, as tall as its tallest cell (a
column split its cells' sum), each cell a column. A cell that is a switch
whose shown case holds one node is laid out as that node.

**Groups and splits.** `ui.group("", look="card")` lays its rows on a card
(as a split's cell, the cell is the card), and `look="rules"` parts its rows
with a rule as a captioned group's are (a `row` among them one of its rows);
`gap=` sets its children that far apart wherever it stands: among a page's
rows, captioned or not, on its card, in a split's cell and down a row's column.
An open group (captioned, a card or ruled) keeps the group gap (style.json's
group `gap`, at the scale) under it, and a card under the page's rows keeps
it above as well. `ui.split(..., rule=True)`
draws a rule between its cells; a row split's fixed sizes that its width
cannot hold share it by their sizes, and a cell that is a row, a group or a
seg widens to what it needs, its neighbours giving up at most half theirs
and never their least (a group's least is its links' labels and icons: a
link's value gives way to its label).
Groups in a `row` stand side by side, each a column of its rows (no
caption), on a flowing page and a placed one.

**Spacing is pixels at 1x (owner, 2026-11-24).** Every `gap=` and `pad=`
(a group's, a row's, a split's, a grid's, cells', cards', panes') is a plain
int, literal or bound, meaning pixels at scale 1. The engine multiplies it by
the chrome scale in force (`layout_base.scale`): a handheld's font scale, its
tap floor's where that stands over it, and the desk's unit, 2 at chrome size
1. A page never scales a spacing itself: `tests/test_uitree_spacing.py`
refuses one multiplied by a scale. Hairlines, borders and rules take no
scale.

A column split's cells that run past its height take the overrun from its
palettes (`ui.cells`), whose cells fit the room left them down to a third
of their side (8 px at least); past that the column scrolls, its cells at
their spans.

**A placed page** gives each region a rect by the engine's one layout rule:
a container gives each shown child its rect, fixed rows their height and
the fills sharing the rest, a text editor whole lines; a one-line label
lies centred down its rect, level with its row's buttons. A `rows` list
standing in a placed stack (no `scroll` round it) is a fill that scrolls
its rows, as a table is; with `dir="col"` its rows' cells stand down the
stack instead, as `dir="row"` stands them along a placed row: a button its
`w=` down the stack, else a square of the stack's width, and a labelled bar
item its own width, centred across. A Python app whose
state holds a `ui.doc` runs on the Editor's kinds (`text_editor`, `panes`),
and its pages are placed; a Lua app's page that holds `panes`, a `pane`,
`tools` or a `text_editor` is placed; `split` and `grid` place their cells on any page.

**How the kinds look.** What the tables above leave out:

- `label(..., scale=)` draws its face at that whole scale (a display line,
  never under the page's), and `w=` keeps its text that wide at most (a
  measure of prose); `text_view(..., look="well")` lays its prose on a well,
  and `gutter=True` numbers its lines in a gutter before them.
- A button `alone=` with an icon draws the icon alone, and its label (else
  its action's word) is the tooltip a mouse resting on it shows on the
  desk, greyed (`off="grey"`) or not. `button(..., kind="bar")` alone is a
  flat icon, narrower than a button's, the largest its row holds (in the
  shell's bar every icon alone draws at its zone's size, 16 units at the
  page's scale, centred in its cell), and a button's `kind=` may be a
  template;
  `look="hero"` is the page's lead verb (the desk home's), half again a
  row's height with twice the pads, on a flowing page; `look="menu"` is a
  button that opens a choice (Blocks' "Inside if"): a down chevron after
  its label, in its icon's place. On the desk a
  popover anchored at a button or a link hangs under it.
- A link with `sub=` is a list's two-line row (a conversation, a contact):
  its `icon=` leads it (`"@NAME"`: the name's initials on a disc), its value
  sits at the right of its label, `sub=` is the line under them with
  `count=` a badge at its right and `tone=` the ink it takes, and `tag=` (a pill) or
  `mark=` (an icon) follows the label; each a template, empty for none.
- A link's `swatch="#RRGGBB"` (a template, empty for none) draws a chip of
  that colour before its value; a swatches row whose label its dots would
  cut moves them into its right pad where that makes it whole, else shrinks
  them, as far apart, until it is.
- A slider's `look="blocks"` is a meter, its steps' blocks across the whole
  row (with no label, 10 units a step and 12 more wide in a row).
- A slider's `look="seek"` is a seek bar: its track across the whole row
  and no number, on a row 24 units tall. Its label is two texts with a tab
  between (`"{played}\t{length}"`), the first at the track's start and the
  second at its end, each end keeping the wider one's room.
- A field's, a toggle's or a slider's `when=` (a condition) comes with
  `off=`, as an action's does: while the condition fails, `off="grey"` dims
  the control and it is no stop, `off="hide"` takes it off the page; one
  without the other is O01 or O02.
- `stepper(value, prev, next)` is "‹ value ›", the bar's chevrons firing the
  two actions and greyed while either is off (its `when=`), one stop whose
  left and right step it, at its own width (centred where it is stacked) or
  with `grow=True` a fill whose chevrons stand at its ends.
- `seg(..., look="cycle")` is "‹ value ›" at its row's right: a tap on its
  left half takes the value before, one anywhere else on the row the next.
- `seg(label, ".FIELD", text=...)` in a rows' body binds an int field of the
  row, the index of its item, its items the lines `text=` renders over the
  row. A seg's `look="pictures"` shows each item as the picture its word
  names (`own:KEY`) in a tile at the row's right, the current one's on the
  selection plate, left and right wrapping and activation taking the next,
  its label on a line of its own over the tiles where they would cut it;
  `ui.pictures.put(key, render=..., clear=True)` leaves a drawn picture's
  corner colour out, the tile showing there.
- `tabs(name, text=)` bound to a `row_of` is a tab a row of its model, each
  worded by the row template `text=`, and with `icons=` (a row template too)
  each row's icon before its word: an icon's name, or an image's text
  (`own:KEY`) the engine draws in the icon's box, empty none (the Editor's
  Blocks objects, each with its sprite); a picture with no word (`text=""`)
  stands alone, 24 across.
- A button's and a toggle's `icon=` takes an image's text too
  (`icon="own:hero"`): in the icon's box beside a word, 24 across before a
  toggle's label, and with `alone=True` the picture is the button's whole
  face, 3 in from its edges. A bar's buttons take icons only.
- `cells(name, ..., clear=N)` shows colour N as clear, transparency's grey
  checker under a white stroke corner to corner (the sprite editor's
  colour 0). `colors="11 3 12"` names the cells' colours, in their order, in
  place of `first=` and `count=` (a literal: 0 to 63, each once; anything
  else, or the two together, is N01), and `h=` makes a cell that tall, `side=`
  across.
- `hints(MODEL, keys=, label=, tail=, drop=, on=)`: one keycap hint a row,
  no stop; the rows `tail=` holds stand at the row's end, the rest from its
  start in order, and where they run into the end the rows `drop=` holds go
  first, then the others, the last first each time; a press on one fires
  `on=` with its row.
- `dialog(..., look="keys")` draws no buttons on the T-Deck, whose band's
  Enter and Esc are its buttons, and a dialog of more than one field names
  the arrows that move between them; its `labels=` (one template a button,
  in the buttons' order) names its buttons where their actions' labels
  would not (one dialog whose verb reads Keep or Replace).
- A card's `badge=` marks its picture and its `label_icon=` stands an icon
  before its label. `cards(..., pad=)` sets the gap its columns are counted
  at, `cols=` (cards with no `look=`) lays that many to a row, each as wide as the room leaves (and
  where no card has a word, its picture alone), `current=` marks the card whose key a state holds, and `flow=True`
  lays the cards in the page's flow (in a group, between its caption and
  its rows), where they scroll with the page, not in a region of their own
  that takes the rest of it.
- `picture(..., look="tile")` draws the picture as a carousel's tile of its
  own at its place, `side=` across, its shadow round it and its corners
  those of a carousel's centre card (the desk home's hero); `on=` makes a
  picture a stop that a tap or Enter fires.

**The home's bands: `cards` looks.** The engine moves each of them (the
toolkit's table of parts); `tone=` (a theme role or `#RRGGBB`, a template,
empty for the theme's ink) inks their words over a black shadow, and `cur=`
follows the card at rest (a value the app writes there moves the band to
it).

- `look="carousel"`, on a handheld: from where the stack stands to the
  page's foot, one row of tiles at most `w=` a side (the largest that shows
  a whole cover at a clean scale and leaves its words their room), the
  centre card twice that and each tile's size a function of its distance
  from the centre alone. Left and right (the wheel's notches too) glide it a
  card, a drag carries it and a fling or a let-go settles on the nearest
  card; the centre card is lifted by the focus mark at rest, its `label=` in
  the hero face and its `sub=`'s tab-separated items, a dot between each
  two, under the row. Enter or a tap on the centre card at rest fires its
  card's action, and a tap on another card glides it to the centre.
- `look="carousel"`, on the desk: the desk home's shelf, one row of cards
  all `w=` a side (glass pixels), captioned over them with its `label=` (a
  template) and the count of its cards, apart by a dot. The arrows (the
  wheel's notches too) make the next card current in the frame they are
  pressed and the shelf glides to show it with two cards before it; a tap
  on a card makes it current, and a tap on the current card at rest or
  Enter fires its action. The current card wears the focus mark while the
  cards hold the keys and a current mark otherwise, and the cards scrolled
  past the shelf's margin are cut there.
- `look="shelf"`: the cards in the rows its room holds, in columns that
  scroll across (cards of the clean side a carousel's neighbour takes, the
  desk's a whole cover, the columns spaced so the last on the glass stands
  cut by a third or more), each card's `label=` under it.
- `look="icons"`: tiles in the columns its room holds, in rows that scroll
  down, each named under it on the desk and, on the handheld, the current
  card named with its `sub=`'s items in a caption band along the foot.
  `most=` N lays N tiles as big as the room holds them: in N columns, or
  fewer where that grows them by an eighth or more (a tall room), the tiles
  that big (a cover's clean multiple where that keeps three quarters of
  it), the whole rows the room holds centred down it; never smaller than
  without it (the kids desk's home). `cols=` is refused beside any `look=`.

- `look="column"`: tiles `w=` a side on rows `h=` apart (in pixels; the
  class's desk tile where unset) down the room's left edge, column after
  column, each named under it, the columns as wide as the widest name and
  the tiles shrinking an eighth at a time until every card shows (the
  windowed desk's apps). A card's `fill=` (a theme role or `#RRGGBB`, a
  template; empty for the theme's) is its tile's colour, its picture stands
  on the tile, 24 of its 44 across, and its name is in the theme's desk
  label ink over the theme's label shadow (with `tone=`, over a black one).

In a shelf, icons or column grid the arrows step the current card across it and the
view lands where it shows that card with its margin, the wheel's notches
step it down (Shift's across), a drag scrolls the view and a release flings
it, a tap on a card makes it current and fires its action as Enter does, the
current card grows and wears the focus mark flat while the cards hold the
keys, its label bold, and up from the top row leaves the grid.

**The bar is the host's.** The console draws the bar (its back chevron, your
title, the status) over your app and routes its taps; your app draws none.
The page lays out in the content rect the bar leaves, `content_rect()` (`x,
y, w, h`), wherever the bar sits; `bar_h()` is that rect's `y`. A UI tree
app is responsive with no code of its own: it draws on the whole surface (a
desk window's on the desk) in the shell's faces and theme, and its size
classes (`@desk`, `@wide`, ...) and `ui.app(size=, min=)` say how it fits.

**Drawn on change.** An app paints a frame only when something changed: its
input, a message, a timer, a state a handler wrote. One that moves on its
own says `"animates": true` beside its `type` and is drawn every frame; an
app that lists `audio` is too, since its sound is pulled in the frame. What
a canvas shows lives in the app's states, then: a write to one is what draws
it again. The engine has one rule for it in every language (`uit_still`,
native/moy_uitree/moy_uitree.h).

**Five names with no permission**, because they are how an app draws: `ui`,
`screen()` (the canvas), `theme()` (the live colour tokens),
`content_rect()` and `bar_h()`. Lua holds `ui`, `content_rect()`, which
answers four values, and `bar_h()`; its state holds `theme` in C.

**The canvas: fixed by default, responsive by opt-in** (a game, and an app
on the immediate API). The manifest's `canvas` is the raster, which the
console centres and integer-scales. A cart that defines `_layout(w, h, fs)`
opts into the whole surface: it draws on the system canvas, is called
before `_init` and again whenever the size or font scale changes, and gets
the responsive bar; a cart that also declares a small `canvas` keeps the
fixed raster and is told so through `_layout`'s arguments. On the desk the
cart gets a window surface of its own, `_layout` and `content_rect()` being
the window's content (`Workstation.app_window_canvas`), and played from the
desk Editor that window is the Run slot's, so it lays out at the slot
(`EditorDesk._game`). A UI tree app is
responsive by its extension (`player_tree.wants`, `lua_ext.wants_layout`).
Each tier defines the callback its own way, and the console finds it before
the cart runs (`Player._wants_layout`):

| tier | `_layout` is | how the console finds it | how it hears a change |
|---|---|---|---|
| Python | a top-level `def _layout(w, h, fs)` | the source, at column 0 (`system_api.wants_layout`) | called by the Player |
| Lua | a global `function _layout(w, h, fs)` (or `_layout = function`) | the scripts, at column 0 (`lua_ext.wants_layout`); called only where the global is a function, as `_init` is | called by the Player (moycore's `layout`) |
| compiled (wasm) | an export `_layout` of three i32 and no result | the module's export section (`moycore_glue.wasm_exports`) | called by the Player (moycore's `layout`, the host's `hw_layout`) |
| WASI and native apps | an exported `void _layout(int32_t w, int32_t h, int32_t fs)` | the module's exports (WASI) or dynamic symbols (`elf_run.elf_defines`) | the frame message's layout words (`MOY_FRAME_LAYOUT_*`), which its frame loop reads (`moybyte/frame.h`) |

A Python, Lua or compiled app hears `_layout` before `_init`; a WASI or
native app, which has no `_init`, before the first frame its loop reads.

### Canvases

What no kind draws, an app draws in a `ui.canvas`. Its draw paints the rect
the engine laid out, inside the frame, and writes no state:

- **Python:** `draw(cv, x, y, w, h)`, `cv` the canvas; `ui.colors()`
  answers the theme's colours there and `ui.text_size(text, scale)` the
  size a text covers through the canvas's `print` at `scale`.
- **Lua:** `draw = function(x, y, w, h) ... end` in the props, drawing with
  the cart's own verbs (`rect`, `print`).
- **C:** `ut_canvas(key, draw, pointer)`, `draw(x, y, w, h)`.

A canvas in a rows' body, or a table's child that draws the table's rows
`row=` tall, is handed the row it stands in: `draw(cv, x, y, w, h, row)`
(Lua `draw(x, y, w, h, row)`, C `ut_canvas_row()`). Its other props:

| prop | does |
|---|---|
| `reads=` | the states its draw reads; the page's shift frames count them, and a read of another state is R01. A canvas that names none draws the frame after it whole |
| `pointer=` | an action or hook `takes="pointer"`, handed a press and its drag and release in the canvas's own coordinates (`ev.kind` `"down"`, `"drag"`, `"up"`; `ev.x`, `ev.y`; `ev.row`), and on the system tier `"menu"` where a right click or a finger's long press asks for the menu of what is under it (a handler that has none ignores it); while a popover or a dialog is open only a canvas inside it takes a press. C reads `ut_point()` |
| `keys=` | handed the frame's keys while the canvas holds focus, run as a handler, and answers true for keys it took, which the page then never sees; a canvas with no `keys=` is no stop. Python: `keys(i)` (`keys(i, row)` in a list's body), `i` the input; Lua: `keys = function() ... end` (`function(row)` in a list's body), reading `btnp()`, `keyp()` and `ui.key()` (Keys, §4); C: `ut_canvas_keys(keys)` after `ut_canvas`, `keys()` answering non-zero (its row `ut_canvas_row()`), the module's export `_uitree_keys` |
| `hint=` | the band's confirm word while it holds focus |
| `h=`, `w=` | its size (a template); `ground=` the theme role painted under it |

A foot of `look="band"` lies edge to edge under a rule, its rows as tall as
their tallest canvas: `runtime/apps/music_app.py` draws what plays this way.

### Pictures

An image value names a picture the engine finds, decodes, keeps and draws,
your app running no code for it: `image.store("KIND/NAME")` a drawing in the
console's store (`"drawings/Cat"`), `image.own("KEY")` one your app puts,
`image.cart(PATH)` a cart's cover. An image state or model field
(`ui.IMAGE`) holds one or none, and a card's `image=` names it (`".pic"`),
as `picture(image)`'s head does. Your own pictures are
`ui.pictures.put(KEY, ...)`: its bytes (`data=`, a cover PNG, a JPEG, a
`.moyimg` or a drawing), an indexed drawing in the console's 64 colours (`w=`,
`h=`, `pixels=`), or a drawer the engine calls at the card's size (`render=`, a
function of `(w, h)` answering a layer that size, `None` where it cannot);
`ui.pictures.drop(KEY)` takes one back, and `ui.pictures.changed("KIND/NAME")`
says a store file was written. A put or a drop runs in a handler (S06).
A drawing (level 29) is a file of shapes, `"MSHP"` then the records
`native/moy_gfx/moy_backdrop.h` lays out, smooth at any size and dithered
where the glass has fewer colours.
A shape's paint can be a colour run (level 35), across it at any angle or round its middle, each of its stops
with an alpha of its own: a glow or a lit ball is one shape. A console below that level draws nothing of a
drawing that holds one.
Its `move` records (level 32) carry the shapes after them along, drift, fall or sway, and
in a Lua app they go on by themselves while the drawing shows, 30 times a
second at most, drawn in their places alone: not under a finger or while pages
slide, nor on a dark screen.
Its `ease` records (level 33) take the shapes after them from where they stand to where they
are said to go, evenly in a time of their own, colours too, or round a middle by an angle; what is to jump
stands outside them. They go on as the moves do, from when the drawing first shows, and end there: a
picture put each time the last one ends goes on without a stop.
A picture put over one the page shows stands until the new one is decoded, one a
frame; a page on which nothing else moved then draws that picture's place alone,
and of a drawing the box where the two differ.

- **Python:** `ui.image.own("KEY")`, `pic=ui.IMAGE` in a model,
  `ui.pictures.put("KEY", render=draw)`, `render(w, h)` answering a canvas
  layer.
- **Lua:** `ui.image.own("KEY")`, `pic = ui.IMAGE` in a model (nil, no
  picture, until written), `ui.picture("cover", { side = 64 })`,
  `ui.pictures.put("KEY", { render = function(w, h) local l = make_layer(w, h)
  ... return l end })`, `{ data = BYTES }`, `{ w = 4, h = 2, pixels = TEXT }`.
- **C:** an image is a text state or field holding its text (`"own:KEY"`,
  `"store:drawings/Cat"`), named by `ut_p_image(".pic")` on a card or a
  picture; `ut_picture_put(KEY, data, n)` (bytes) or
  `ut_picture_pixels(KEY, w, h, pixels)` (indices), each copied at the call,
  `ut_picture_drop(KEY)`, `ut_picture_changed("KIND/NAME")`: the
  `uitree.pictures_*` imports. A compiled app draws into its canvases, so
  it has no `render=`.

A card shows its icon tile until its picture lands, one decoded a frame
before the frame paints, and keeps it while the page is in view; a picture
that does not decode fails, traced once, until its source moves. A drawing
stands whole in its tile at its own aspect; a cover PNG and a drawn picture
fill it, and so does a JPEG (level 29), its middle decoded at the tile's size:
a baseline one of 8 to 1600 pixels a side, any other fails. The engine copies a
drawn picture's pixels and gives the layer back at once. The decisions, owner/main session 2026-12-05:

1. **One picture body, in C, for every front**
   (`native/moy_uitree/moy_uitree_pics.c`, moy_uitree.h's THE PICTURE BODY):
   the owed pictures, the decoding (`native/moy_png` for a cover PNG,
   native/moy_store's moy_img for a drawing), the budget (two glasses of
   RGB565, the least recently drawn picture out of view let go first) and
   the drawing into the card's tile. A front keeps only the sources:
   `runtime/uitree/uitree_pics.py` on Python, `runtime/run/uitree_engine.lua`
   on Lua, `native/moy_uitree/moy_uitree_wasm.c` for a compiled app.
2. **Colour depth follows the canvas.** Every canvas a page draws into is
   RGB565 (the RUN sink asserts it, `native/moy_ui/moy_ui_run.c`): a cover
   draws as it is, in the canvas's wire order, and a drawing's MOY64 indices
   resolve through the console palette. A canvas that holds indices takes a
   cover's nearest palette entry, the mapping `native/moy_png`'s
   `MOY_PNG_INDEX` makes, never a second quantiser.
3. **A Lua app reads the pictures a Python app may, under the same
   permissions.** Its own folder freely: read a file of its cart and put
   its bytes. The console's store (`image.store`) only through the files it
   holds, the kind of its granted folder alone (`files:pictures` reads
   `drawings/`; Lua's `files.kind` names it). A cart's cover (`image.cart`)
   is the shell's cover cache, which the shell's own `carts` role carries
   and no Lua app holds: its card shows its icon. `render=` follows Python's
   rule: a layer of exactly the size asked, else the picture fails.
   A compiled app is held to the same: its own puts, and a store drawing
   read by its run's `files.load` row under its run's grant
   (`moy_app_wasm_files_load`), which reaches its folder's kinds alone.

### Documents and the text editor

A state that holds `ui.doc(text, lang)` (`lang` one of `plain`, `python`,
`lua`, `json`, `markdown`) is a document the engine owns: its buffer, caret,
selection, undo and view. `ui.text_editor(name)` shows it and takes typed
keys into it with no app code: the arrows, Home, End, PgUp and PgDn move its
caret, Ctrl+Left and Ctrl+Right a word, Shift selecting, and Ctrl+Backspace
and Ctrl+Delete delete a word back and on (the T-Deck has no Ctrl). A handler changes it through its verbs
(`set_text`, `insert`, `go(line, col)`, `place`, `select`, `select_all`,
`find`, `undo`, `redo`, `copy`, `cut` (the caret's line where nothing is
selected), `paste`, `duplicate` (the line or the selection's lines again
below), `indent`, `outdent`, `complete`) and reads `text`, `lines`, `line`, `col`, `sel`, `word`,
`edits`; a template shows `{note.line}`, `{note.can_undo}` and the rest of
its fields. A long press on its text, or a right click, takes the word there
(a selection it lands in stays) and offers Cut, Copy and Paste at the
pointer, each the page's action of that name where it declares one; a held
finger that moves pans the text. Lua calls the verbs as methods
(`s.note:go(2, 1)`) and reads the fields as Python does (`s.note.line`);
`defs()`, `completions(names)` and `count()` are calls on both.

**The editor handle (#112).** `open_editor` hands the cart the console's own
text editor over one document, and the page shows it: `s.note.adopt(ed)`
makes the text editor type into the handle's document and draw it in its
mode, while the handle keeps the text, the caret, the selection, wrap,
undo, the clipboard, the Markdown rendering and the saving. There is no
Save button to build: it writes on an idle pause and again when the cart
exits.

| call | does |
|---|---|
| `open_editor(name)` | an editor over the document `name` in the kind your `files` permission granted. Never a path and never another kind |
| `open_editor()` | the document the console was asked to open (a file tapped in Files, a project's own file on the Editor's Config tab), or `None`. Call it once, in the `opened` hook |

A document holds at most an eighth of the heap free when it opens
(`editor_handle.limit`), so a board with less heap opens and types less. A
larger one is not opened: the console says so in a notice ("Too big to
open", its size and this console's most) and `open_editor` answers `None`.

The kind that arrives with `open_editor()` may be one you were never granted:
a person chose that file, not your cart. One of them is a whole project,
`project:<folder>.moy`, a `.moy` folder's own files, reached only through the
Config tab's Files so the cart loader re-reads the folder afterwards. Every
other verb is the handle's:

| call | does |
|---|---|
| `ed.undo()` / `ed.redo()` / `ed.can_undo()` / `ed.can_redo()` | one step, and whether there is one |
| `ed.select_all()` / `ed.copy()` / `ed.cut()` / `ed.paste()` | the console's clipboard with the `clipboard` permission, the document's own otherwise |
| `ed.select_mode(on)` / `ed.selecting()` | SELECT mode: a drag and the trackball extend the selection, the way to mark a range with no shift-arrow |
| `ed.has_selection()` / `ed.can_paste()` | for dimming those buttons |
| `ed.wraps()` | whether the mode soft-wraps (`md`, `text`) or pans sideways (`code`, `json`) |
| `ed.save()` / `ed.save(soft=True)` | write now; the soft one refuses a document its mode cannot parse and badges it |
| `ed.badge()` / `ed.dirty()` | why the last save was refused (`""`: fine); edits no save has taken |
| `ed.can_run()` / `ed.run()` | run a `.py`/`.lua` document on the console's script screen, saved first and, in any app but Notes, asked about before it runs ("Run <name>?", once until the file changes); your cart opens again on it after, `open_editor()` handing it back |
| `ed.text()` / `ed.set_text(s)` / `ed.caret()` / `ed.scroll(rows, cols)` | the whole text, the caret's `(row, col)`, a pan without moving the caret |
| `ed.name()` / `ed.mode()` / `ed.close()` | the document's name, its mode (`md`, `code`, `json`, `text`), save and let it go |
| `ed.follow()` | what the caret's line holds in a note: a `- [ ]` box it ticked, `("check", row)`; else the `[[link]]` at the caret or the line's first, `("link", name)`; `None` |

A note is Markdown, rendered by the handle: `#` headings, `- [ ]` checkboxes
ticked by a tap, `[[note]]` links and `![[a drawing]]`, one of Paint's
pictures inline by name. Prose wraps; code and JSON pan. In Lua the handle
is a table with the same verbs as methods (`ed:undo()`).
`system_carts/moybyte.notes.moy` is the example: a vault of notes beside the
open one on the desk, one at a time on a handheld, its text editor adopting
the handle.

### Errors

Each code, what it means and its fix (Python's; Lua's or C's where Python
has none), as `native/moy_uitree/contract.json` holds them
(`tests/test_app_guide.py` fails a row that differs).
`tests/test_uitree_mistakes.py` makes each mistake both layers raise once in
Python and once in Lua.

| code | the mistake | the fix |
|---|---|---|
| A01 | a site names no action (the message says when the text given is an action's label) | `ui.action("add", "Add one", add)`, then `ui.button("add")` |
| A02 | a site hands what the action's `takes=` does not take (an `arg=`, a row, a typed char, a timer's or a post's key) | `takes="arg"` on the action, or no `arg=` at the site |
| A03 | a handler's parameter count against its `takes=` | `def choose(row):` for `takes="row"` |
| A07 | a row action reached from rows of another model | a second action, or `row=` naming a `row_of` of this model |
| A08 | an action with an empty label | `ui.hook("scanned", scanned)` |
| A09 | a bad value in an action's declaration: `off`, `takes`, a `row` naming no `row_of`, a name or label not a text, a handler not a function | pass the function: `add`, not `add()` |
| A10 | `after` called outside a handler | call it from a handler or the `opened` hook |
| B01 | a build reads state, a derive, a document's field or a system value, or asks the engine anything | a template `"{count}"`, a condition `shown="busy"`, a switch or rows |
| B02 | a build writes state or issues a command (`push`, `pop`, `focus`, `after`, `post`, `damage`) | name an action the node fires: `on="add"` |
| B03 | a declaration inside a page's or a case's function, or a node outside one | declare at the module's top level; make nodes in a page function, under `with ui.page(TITLE):` |
| C01 | a condition that is a template, neither a text nor a bool, or joined with a single `&` or `\|` (and is `&&`, or is `\|\|`) | `shown="pick"`, not `shown="{pick}"`; `"a && b"`, not `"a & b"` |
| C02 | `&&` and `\|\|` mixed at one bracket level (inline: at all) | `ui.derive("ok", cond="a && (b \|\| c)")` and `shown="ok"` |
| C03 | brackets in an inline condition | a derive, as for C02 |
| D01 | the `app` declaration: an unknown or placement field (`x`, `place`, `tools`...), or a second one | drop `place=`: the shell places windows |
| D02 | `size=` or `min=` not `(w, h)` of desk units or fractions `"a/b"` with `0 < a ≤ b` | `size=("7/8", "9/10")` |
| D04 | an app with no `app` declaration | `ui.app("Counter", icon="calc")` |
| E00 | a kind, a prop or a form the C engine does not draw yet, by name (`uitree_c.EngineGap`), never drawn wrong | run the app on the reference (`uitree`), or build it from what the C engine draws |
| E01 | an enum with no `init=` | `ui.enum("a", "b", init="a")` |
| E02 | `init=` is not one of the enum's values | name one of them |
| E03 | an enum with fewer than two distinct non-empty values | a bool, or a second value |
| G01 | a derive cycle | compute one of them in a handler |
| H01 | a hook where an action belongs (a button, link, tool, item, card, a dialog's `buttons=`) | `ui.action(NAME, "Label", fn)` |
| H03 | a hook with a label, an icon, keys or `when=` | an action, if a person sees it |
| I02 | an action's `icon=` is a template | a site's `icon="{...}"`, or a name |
| K01 | an app names a shell role (`home`, `full`, `system`) | a role of the app's (§4) |
| K02 | two actions on one key live together in one unit, or an app action beside a unit action | one key, one action |
| K03 | a bad key: not a letter, `,` or `.`, a chord other than `ctrl+LETTER`, an unknown role | `keys=["ctrl+f", "role:search"]` |
| K04 | an app's letter on a key the console keeps: Q, E, M, N, and the T-Deck's W A S D, L, K | a role (`"role:menu"`, `"role:new"`) or another letter |
| L03 | two shown lenders on one site | lend to two sites |
| M01 | C: a node's handle used in another build than the one that made it, or once its build ended | the node `ut_node` answered in this build |
| N01 | an unknown kind or prop, a bad prop value, a missing required prop (`progress` with no `max=`; a `derive` with neither or both of `cond=` and `text=`), a wrong count of arguments, a function given where its result belongs or the reverse | the near name the message offers |
| N02 | two siblings with one key | a key of its own: `ui.row("find_strip")` |
| N03 | a node or declaration where it may not stand (a `tools` in a `group`, a node after the page's `scroll` outside the `foot`, a label table declared on a unit) | move it: the message names where it may stand |
| N04 | a retired name, with its replacement | the replacement |
| N06 | an anchor naming no node (beside a list it may be a row's key, so none is refused there), a part the node lacks, or a tab its enum lacks | `anchor="msgs.cur"` |
| N07 | `split`: no weight, or a bare `0`; `panes`: not exactly one child grows | `sizes=[112, "1*"]` |
| N08 | `focus(KEY)` names no node, or more than one, in the handler's unit | a key the unit's nodes have |
| N09 | an app names a kind, prop, word or app field the contract marks the shell's (`slot`, `lent`, `tools lend=`, `card fill=`, `cards look="column"`, `ui.app slots=`) | an app's own: `cards look="icons"` |
| N10 | a page shows more parts that keep state (tables, scrolls, splits, an open field) than the 64 a page holds, or the console has no room to keep them | fewer shown at a time: a page of their own, or one table for many |
| O01 | an action or a control that can be off (`when=` or `row=`) with no `off=` | `off="hide"` |
| O02 | `off=` with neither `when=` nor `row=` | drop `off=` |
| O04 | `when=` or `off=` on a node that is neither an action's site nor a two-way control | `when=` on the action |
| P01 | a push names no page | push the page function: `ui.push(about)`, where `about` opens `with ui.page("About"):` |
| P02 | a `push=` action declares `takes=` | drop `takes=` |
| P03 | a `push=` action has a handler | `ui.action("about_open", "About", None, push=about)` |
| P04 | a push's argument does not fit the page's `arg=`, or `arg=` names no state | `arg=` naming a `row_of` of the pushed row's model |
| P05 | `ui.pop()` on the app's first page (a page its host shows is closed by its host instead) | Back leaves the app; `ui.pop()` closes a page `ui.push()` opened |
| Q01 | Lua: a global name nothing declares | `local` it, or declare it |
| R01 | a canvas draw reads state its `reads=` does not list | `reads=["tape", "fresh"]` |
| S01 | no state with that name | declare it in `ui.state(...)` |
| S02 | a write of the wrong type, of None or nil to a non-optional, or of a key no row has; C: a bool not 0 or 1, an enum index out of range | write the declared type, or declare it `ui.opt(...)` |
| S03 | a write into what is written whole or by verbs: a handed row, a record's field, a document, an event, a model by index, an engine-written field | `s.pick.set(state="failed")`, or the whole record |
| S04 | a read of a field the row or record does not have | a declared field |
| S05 | a row of the wrong shape written to a model: a missing non-optional field, an unknown field, two rows with one key, no row with that key, `order` not a permutation | every declared field, keys unique |
| S06 | a state write outside a handler: in a draw, from a service | `ui.post("indexed", data)` from the service's callback |
| S07 | a model with no key field, a key field not text or int, or a field named `key` | `ui.model(key="id", id="", ...)` |
| S08 | Python: a typed name compared with None | `if s.pick:` |
| S09 | a write to a derive | write the names it reads |
| S11 | a `row_of` naming no model | `ui.row_of("nets")` after `nets=ui.model(...)` |
| S12 | a `doc` with an unknown `lang` | `lang="python"` |
| S13 | a declaration whose initial value has no type: `None` or `nil`, a list, a function | `ui.opt(0)` for a value that may be absent |
| T01 | template syntax (§3, The model) | the message shows the column; `\:` for a colon in a branch |
| T02 | a name, field, system value or label table that does not exist, with the near one | the near name |
| T03 | a name of the wrong type at a site | the message names the type the site takes |
| T04 | exhaustiveness: a label table, a switch, rows by kind, a `tabs` or `seg` table | a case or label per value, or `_` |
| T05 | `{.field}` or `@current` outside a row | `{sel.field}` |
| T06 | Python: an enum used as a truth value | `if s.op != "none":` |
| U02 | a name declared twice in one key space (two states; a state and an action; a unit and a document; two pages) | rename one |
| U08 | two units answering one key that some size class shows together | give the key to one of them |
| W01 | a two-way control's `on=` names an action or hook that does not take what the control hands (`none` for a state, `row` for a `.field`) | `takes="none"`, reading the state |
| W02 | a `work` step's `budget=` is not an int of 1 to 16 ms | `budget=4` |
| X01 | an internal assertion: the layer missed a check at build | report it: the layer missed a check |

### One app per tier

**Python**: `tests/fixtures/apps/shopping.moy`, a list longer than the
screen and the row last picked kept in prefs (its manifest asks for
`prefs`), which `tests/test_app_examples.py` drives:

```python
s = ui.state(items=ui.model(key="name", name=""), cur=ui.row_of("items"))
ui.app("Shopping", icon="list")


def opened():
    s.items = [{"name": "Item %d" % n} for n in range(1, 41)]
    s.cur = prefs.get("cur") or "Item 1"    # saved across runs and reboots


def pick(row):
    prefs.set("cur", row.name)


ui.hook("opened", opened)
ui.action("pick", "Pick", pick, takes="row")


def build():
    with ui.page("Shopping"):
        with ui.rows("items", cur="cur"):
            ui.link("pick", label="{.name}")
```

**Lua**: a model filled at the open, rows with a cursor and a row action
(`tests/uitree_conformance/list/list.moy`):

```lua
ui.app("Shopping", { icon = "list" })
local s = ui.state { items = ui.model { key = "id", id = "", name = "" }, sel = ui.row_of("items"), msg = "" }

ui.hook("opened", function()
  s.items:set({ { id = "a", name = "Apples" }, { id = "b", name = "Bread" }, { id = "c", name = "Cheese" } })
end)
ui.action("pick", "Pick", function(row) s.msg = "Picked " .. row.name end, { takes = "row" })

ui.page("shopping", function()
  ui.group("Things", function()
    ui.rows("items", { cur = "sel" }, function()
      ui.link("pick", { label = "{.name}" })
    end)
    ui.label("{msg}")
  end)
end, { title = "Shopping" })
```

**C**, a compiled app built by `moy app build` (§10): the counter of §1
(`tests/uitree_conformance/counter/counter_wasm.moy`). `_init` declares the
state and the actions with their handlers and builds the page;
`uitree_open()` opens it, and `_draw` runs `ut_frame()`, which draws the
page and runs the handler of each action taken:

```c
#include "moybyte/uitree.h"

#define EXPORT(name) __attribute__((export_name(#name)))

static int32_t s_count;

static void add(int32_t row) { uitree_set_int(s_count, uitree_get_int(s_count) + 1); }
static void reset(int32_t row) { uitree_set_int(s_count, 0); }

EXPORT(_init) void _init(void) {
    s_count = ut_int("count", 0);
    ut_bool("loud", 0);
    ut_action("add", "Add one", add);
    ut_action_when("reset", "Reset", "count", UT_OFF_GREY, reset);
    ut_page("counter", "Counter") {
        ut_group("Count") {
            ut_info("Count", "{count}");
            ut_toggle("loud", "Loud");
            ut_link("add", NULL);
            ut_link("reset", NULL);
            ut_label("{count|plural press,presses} so far, {loud?loud:quiet}");
        }
    }
    uitree_open();
}

// A responsive app: it draws in the shell's look on its window's surface.
EXPORT(_layout) void _layout(int32_t w, int32_t h, int32_t fs) {}
EXPORT(_update) void _update(float dt) {}
EXPORT(_draw) void _draw(void) { ut_frame(); }
```

### A game's pages

A game (Python or Lua) that declares `moybyte.uitree` keeps its `_update` and
`_draw` and opens pages over them. It has the kinds, state and actions an app
has, no `ui.app`, and what the contract marks a game's own. With no page open
the tree draws nothing and takes no input.

```python
s = ui.state(bag=ui.model(key="id", id="", tile=0, count=0))
ui.skin(panel=32, button=41, focus=35, item=38, ink=7, dim=6, focus_ink=10, key=14)
ui.action("move", "Move", move, takes="cells")

def bag():
    with ui.page("Bag"):                    # holds the game; B closes it
        with ui.popover("card", w=120):
            ui.items("bag", cols=4, rows=2, move="move")

def _update(dt):
    if btnp("a"):
        ui.push(bag)
```

- **`ui.push(page)`** from the game's code opens a page, over the one shown
  where there is one; **`ui.pop()`** there closes every page. In a page's
  handler they are an app's, and a pop on the first page closes it.
- **A page pauses the game** (`world="pause"`, the default): no `_update`, no
  `_draw`, the game's last frame kept under it, and the page takes the keys, the
  gamepad and the pointer first: what it takes is no `btnp` and no `press` of
  the game's. An event world (`moybyte.world`) stands still with the game, its
  timers too, and a handler of it may open the page. B closes it, unless
  `back=False`.
- **`world="run"`** leaves the game running. The page paints into its
  `rect=(x, y, w, h)` where a state it shows moves, over the skin's `ground`,
  is drawn over every frame of the game and takes no input. It does not
  scroll, so one shorter than a row (22 px) that holds a row is refused (N01).
- **`ui.skin(...)`**, once at the top level, is the game's look: `panel`,
  `button`, `focus` and `item`, each the top-left tile of a 3x3 block of 8 px
  tiles on the game's own sheet, drawn as a 9-slice; the inks `ink`, `dim` and
  `focus_ink` and the `ground`, palette indices; and `key`, the sheet's
  transparent index.
- **`ui.items(MODEL, cols=, rows=, move=)`** is a grid of 24 px cells, a cell a
  row of the model in order: its int fields `tile` (-1 an empty cell) and
  `count`. It is one stop: the arrows walk its cells and go on past its edge, A
  lifts the item and A again drops it, in this grid or another of the page, B
  puts it back, and a finger drags. The drop runs `move=`, an action that
  `takes="cells"`, with the two cells, from and to, each the model's name and
  the row's index (from 0 in Python, from 1 in Lua); the model is the game's
  to write.
- **`ui.after(ms, ACTION)`** counts the time of the game's ticks, whether a
  page is open or not: it fires at the first tick that reaches it.
- **In a match a page is both players'** ([the page in a match](netplay_v1.md)):
  whoever opens it, both see it and either one's buttons work it.

A Lua game writes `ui.skin { panel = 32, ... }`,
`ui.page("bag", build, { world = "run", rect = { 0, 0, 320, 24 } })` and
`ui.items("bag", { cols = 4, rows = 2, move = "move" })`. A compiled game hosts
no pages.

### No immediate verbs

An app's interface is a UI tree page on every tier: the immediate verbs
(`ui.page`, `ui.list`, `ui.button` and the rest, called in `_draw()` every
frame) are gone from Python, Lua, compiled, WASI and native apps alike, and
`docs/history/ui_api_2026-10.md` keeps what they were. A Python or Lua app
declares the extension `moybyte.uitree` and is handed the tree as `ui`; a
compiled app imports the `uitree_*` rows.

A responsive app's page draws in the theme's faces, colours, row styles and
selection marks, as a built-in app's does, at the font scale of the canvas
it draws on: a Python app's frame by its Player (`ui_draw.CART_APP`, the
boundary keeping only its `print` and its own colours), a Lua or compiled
run's by the run's context over the word its snapshot carries
(`AppFace.ui_face`, `moy_ui_run.h`'s `MOYCORE_UI_FACE_*`). A fixed app's
page draws as a cart's. Back steps out of its views first there too (§4): a
focused field's open edit, then a popover the last frame drew.

Write an app on the UI tree: the immediate verbs go at the clean cut of
the OS work (#246).

### Stability: what the freeze pins

The UI tree API freezes with the rest of the console API (`API_FROZEN`, §2):
`tools/api_level.py` fingerprints its contract,
`native/moy_uitree/contract.json`, and from the freeze on a kind, prop,
word, verb, role, `takes=` value, retired name or error code that changes
without a bump of the API level is red (`tests/test_api_level.py`). The contract's
every name is in [the reference](api_reference.md#the-ui-tree), and what a tier
lacks of it in `tests/uitree_contract/known.json`.

## 4. Input

**Keyboard first; never keyboard only.** The keyboard is the primary input on
every board, and every surface must also work with a gamepad alone and with
touch alone (#242, #239). The engine gives a UI tree page all three: arrows
(the T-Deck's WASD and trackball, a pad's d-pad) move focus between stops,
Enter, A or a tap fires the focused stop's action, a drag scrolls. A tap
counts as the finger lifts, in an app and on a game's page alike. The app
writes no focus code: the engine moves focus into view, keeps it across
frames and puts it back on the node that pushed a page when the page pops;
a handler moves it with `ui.focus(key)`. Nothing sets the keyboard's mode
by hand: the console's input policy (`runtime/shell/input_policy.py`)
derives it from what the surface holding the keys has focused, and a menu
over it is game mode. So every action is a stop (a button, a link, a list
row, a menu item), and a key shortcut only ever doubles one. A field's open edit on
a console that takes touch or a pad and has no keyboard in hand docks the
on-screen keyboard under the page (#239, `runtime/shell/console_osk.py`): the
page lays out above it and its focused field scrolls into view there, a
`secret` field gets a Show key, a `keys="number"` field opens it on its
numbers (focus moving on to another field opens it as that one's keys
say), and the keys arrive as any keyboard's: Backspace and the desk's caret
keys repeat while held, as a held key does. The app does nothing for it.

**A list of things to open picks on a click (`pick=True`).** A `rows` or
`cards` list whose rows are things the user opens -- files, notes,
drawings -- declares `pick=True`, and every such list answers one rule:
a mouse's click makes the row current and opens nothing, a double click
(its second click within the console's double-click time, near the first)
or Enter opens it, and under touch a tap opens it. The rule is the
engine's (the tap count `moy_ui_api_taps`, the input in use): the app
writes the open action once and never times a click. A row that is an
action and no thing -- a list's create item, New note, New drawing --
says so with its link's or card's `acts=` (a cond, `acts=".new"` over a
model field) and acts on one click under every input. A list without
`pick` acts on one click, as a menu or a list of places does.

**A field is edited only after Enter (owner, 2026-11-24).** A focused
`ui.field` is a stop like any other: the arrows, WASD and the trackball move
past it, typing nothing, and its hint is Enter's Edit in the input's own
key. Enter, a tap, a click or a pad's A opens its edit, and while it is
open the field takes the keyboard as text: every key types at its caret,
WASD included, and the directions (the arrows, the trackball, a pad's
d-pad, never WASD) move the caret, left and right a character, up and down
to the line's start and end (a field is one line; `text_editor` is the many
lines, with keys of its own). A click or a tap in it places the caret there.
Backspace deletes the character before the caret and Delete the one after
it. Shift with a direction, Home or End (or with a click) selects from
where the caret was, Ctrl+A selects the whole text, and a typed key, a
paste, Backspace or Delete takes the selection's place; an arrow alone ends
it at its end that way. The T-Deck has no Delete, Shift-arrows or Ctrl: its
Backspace and the trackball are its edit, and a tap its caret. Enter, or the trackball's press, ends the edit
and commits it (`on=` runs, a `commit=True` draft is written); Esc, B or
the T-Deck's Mic+Backspace end it and give back the text it began from. Focus stays
on the field either way, and focus leaving it ends the edit too. A field
with `edit="open"` is for a page that exists for typing (a search box a
search key opens, the Terminal's line, a dialog that asks a name): focus
coming onto it opens its edit, and so does `ui.focus` naming it; Enter
commits with the edit going on (the Terminal's next line, the next find, a
name the dialog refused); Esc gives back what was typed and ends the edit,
and on one with nothing to give back it is its page's Back (the dialog,
the popover, the strip closes).

**Shortcuts are an action's `keys=`.** `ui.action("star", "Star", star,
takes="row", row="cur", keys=("f",), ...)` fires on F wherever the
keys do not type into a field, on the row the cursor holds, and the hints
band names it. A key is a letter, `","` or `"."`, `"ctrl+LETTER"` or a role, `"role:NAME"`
([the names](api_reference.md#the-ui-tree)), each the input's own keys for it (`menu`: the menu of the row or card a right
click or a long press lands on, which the host makes current first, or the focused one's on
a gamepad's X and M on every keyboard; `more`: a gamepad's Y, and M where nothing focused
has a menu; `rename` F2, `new` N and Ctrl+N, `duplicate` Ctrl+D, `delete` Del and `search`
/ and Ctrl+F on a desk keyboard, the T-Deck reaching rename, duplicate and delete in the
row's menu; Shift+F10 and the Menu key are M; `swipe_left` and `swipe_right` a finger or a
pointer pressed and let go well to that side, which then taps nothing under it: the page
beside this one, `moy_ui_api_swipes`; level 29). A verb is a role, never a letter, so every
app's F2 is Rename (docs/history/input_review_2026-12.md §5.2). One engine rule runs these keys on
every tier (`native/moy_uitree/moy_uitree.h`'s `uit_role_keys`): on the focused row where
the action hangs from a list's node, else on the page, never into a field's open edit or
under a dialog; the system menu offers `menu` and `more` as rows, for a pad with no X or Y
(`Layer.pad_roles`). Where a board's pad reaches `menu` only by a chord (the CoreS3's
Select+A: its `MOY_UI_MENU_TWIN`), the row or card focus is on draws a menu button, the
chord's twin, and a tap on it runs `menu` there as the chord does (the toolkit's
`moy_ui_twin`, the engine's `twin_on`). The band names each by the input's key (M for `menu` on a keyboard,
X and Y under a gamepad, which types no letter; `hint=""` leaves one out), and a label's
key after a tab is not shown. `home`, `full` and `system` are the
shell's (K01), two actions on one key is K02, and a letter the console keeps on every
surface (Q and E the tabs, M the menu, N new, the T-Deck's W A S D its directions and L
and K its A and B) is K04, the checkers' (`tools/uitree_check.py`,
`tools/uitree_lua_check.py`): a run drops such a letter, the console's meaning
standing, so an app made before the rule still runs. A canvas that takes keys of its own does so in its `keys=`
(§3, Canvases).

**Back is the host's, and steps out of your views first.** Esc, B, the
T-Deck's K (its B) and its Backspace wherever no text is typed (its
Mic+Backspace inside text; a page whose action's `chars=` holds `"\b"` takes
Backspace instead, as Calc's does), the bar's back chevron and a desk window's
are the console's way back; a page never reads them. Back steps out of the app's own
views before it leaves the app, in this order:

1. a focused field's open edit ends and gives back the text it began from
   (a `commit=True` field's draft is dropped, the state keeping its text);
2. else a shown dialog takes its first button, and a shown popover its
   `close=`;
3. else, on a placed page (§3, Layout), a shown row or group with `close=`
   runs it (a find strip's close);
4. else a page `ui.push` opened pops, and focus returns to the node that
   pushed it;
5. else the action with `keys=("role:back",)`, or the one `ui.app(back=)`
   names, runs;
6. else Back leaves the app.

Esc is the same key everywhere, the host's included: a board's keyboard
sends it as `stop` (the console's back) and, on a text surface, as the byte
27, which over a view of the app's own (a field's edit, a dialog) is that
same back and anywhere else the surface's own byte.

A second page is a page function, which a handler opens with
`ui.push(details)` (Lua `ui.push("details")`); the bar shows the back
chevron while it is open, and its title is the bar's (a desk window "Moy
Mesh · Radio"). From `tests/uitree_conformance/pages/`:

```python
def details():
    with ui.page("Details"):
        with ui.group("Now"):
            ui.info("Count", "{count}")
```

A shell app built into the console answers the same back through its
AppHost, then its `back()` and `has_page()` (`InputPolicy.back`, one cascade
for Esc, B and both chevrons); a running app cart's are the Player's, over
its engine. The console's own key (the T-Deck's Mic) opens the system menu
and is never yours.

**Tabs switch themselves.** `ui.tabs("view", "VIEWS")` over an enum takes
the `tabs` keys (Q and E on a keyboard) wherever the keys do not type into
a field's edit, left and right while it holds focus, and a tap; a `ui.switch` on
the same name is its body. The app reads no key for it.

**Hints name actions, not keys.** The band under the page names the focused
stop's action and the page's shortcuts, and the engine shows each input's
own keys for them (`native/moy_ui/moy_ui_parts.c`, `ACT_KEYS`); an action's
`hint=` gives its words, `""` keeps it out. The T-Deck has Enter, K, WASD
and the trackball, Q E, Mic, F V, R, Del, M and Sym G, and no arrows, Tab,
Esc, Ctrl or brackets: a hint or a shortcut naming those does not exist
there.

**A finger's rows come by themselves.** On a board whose tap floor stands
(the Guition S3's 3.5-inch glass), a list row, a menu's row and an info,
link, toggle, slider, seg or tabs row are 36 px tall, a button, a stepper and a
field 30 with a placed row grown to hold them, and a bubble takes larger pads and
faces; the app's code is the same on every board (`docs/history/ui_api_2026-10.md`,
the tap floor).

**Paste is the console's.** The console's Paste (the desk's Ctrl+V) puts its
clipboard into the focused field's open edit, at its caret, as many whole characters as its `max`
leaves room for: the app reads no clipboard and needs no `clipboard`
permission for it, on every tier.

**Reading input yourself.** A game, and a canvas's draw, read the cart API's
`btn`, `btnp`, `key`, `keyp` and `touch` (`docs/moy_cart_api.md`, Input),
`textmode(True)` for typing. A Python process reads raw input records,
timestamped, with `moybyte.on("keys" | "touch" | "pad", fn)` and
`moybyte.events(into)`.

**Keys.** The frame's key event is the key and the modifiers held with it
(`native/moy_input/moy_input.h`, A KEY EVENT): its code is the byte the key
types with Shift applied and Ctrl not (`z` for Ctrl+Z, `!` for Shift+1), or
a code above the bytes for a key that types none (F1 to F12, PgUp, PgDn,
Home, End, and an arrow pressed with Ctrl, Alt or Super; an arrow alone is
the d-pad's button). A Python app reads it off the input its `keys(i)` is
handed: `i.key_event`, the code in the low 16 bits and the modifiers above
(Ctrl 1, Shift 2, Alt 4, Super 8, shifted 16), a press where it differs
from the frame before's, and `i.mods`, the modifiers held now. A Lua app
reads the same from `ui.key()`, which answers the code (0 none), its
modifiers and whether this frame is its press, and `ui.mods()`, with
`ui.CTRL`, `ui.SHIFT`, `ui.ALT`, `ui.SUPER` and the codes `ui.F1` (F6 is
`ui.F1 + 5`), `ui.LEFT`, `ui.RIGHT`, `ui.UP`, `ui.DOWN`, `ui.PGUP`,
`ui.PGDN`, `ui.HOME` and `ui.END`. A page's build reads neither (B01).
Every tier hands a Lua run the same three words (the run's snapshot,
`native/moycore/moycore_run.h`'s `SNAP_KEY_EVENT`, `SNAP_KEY_PRESS`,
`SNAP_MODS`), and none in a linked match.

## 5. Storage, files and other apps

**Prefs** (`prefs`): any value JSON carries, each a row of your app's own
prefs file in its private folder (`apps/<id>/`, never the console's
settings: `docs/os_2026-11/between_apps.md` §2), saved as it is written; `None`
(Lua `nil`) for a key never set. What a program saves is what it reads back,
`bytes` and a Lua string that is no text included, by the rule messages have
(§8, A string arrives as it was sent). Your app and its service share them, and
removing the app removes them. Games
hold the same `prefs` (owner, 2026-11-18, #261) and ask for no permission:
a game's run's grant carries the prefs role alone, under the game's `id`, so a game
that becomes an app keeps its rows, and beside it a Lua game's granted device
permissions, which its handles answer under (Devices by handle, §10) as a
Python game's device faces answer under its run's; a compiled game imports them from
`"moybyte.prefs"` (`docs/moy_cart_api.md`, "A compiled cart's Moybyte verbs").

**Secrets.** A token or a password for a server is no pref: prefs cross to
the browser console and go into backups. `moybyte.secret_set("home",
"http://192.168.1.5:8123", "Authorization: Bearer ...")` gives the console
one header line under a name, for one address, and from then on
`moybyte.http.request(url, "GET", "", "", 16384, "home")` sends it, as a
`moybyte.socket` does with its handshake. A secret a person types is asked for
by `moybyte.secret_ask` (level 34), on a page of the console's own
(`runtime/system/secret_page.py`): the app hears that one is kept and never
holds it. To a Home Assistant's socket, asked
for by `login="home-assistant"`, the console writes the sign-in message itself
and keeps to itself what the server says until it is taken: a server quotes one
it does not like, token and all. No call reads it back, but the one server it
goes to can: one that repeats a request's headers in its answer shows your app
the secret. A request or a socket to any other scheme, host or port is refused.
The console holds 8, each at most 512 bytes, in the board's own flash and not on
its card; they go when the cart is removed from the console.
What it does not stop: the flash is not encrypted, so who has the board and a
USB cable can read it; a Python app, which is trusted, can reach
it; over plain `http` it crosses your network in the clear, as any header
does; and an app you gave it to can do with that server what the
token allows. Ask for a token that may do little. The host simulator keeps
secrets until it closes, the browser console keeps none.

**The console in the house.** Under the `house` permission a program, a
service most of all, makes the console a device in the person's Home
Assistant: a speaker, a screen, a place for a message (`moybyte.house`).
`open()` says which of them it takes care of, `moybyte.house.pair()` brings up
the console's page with the key to type in Home Assistant, once. The pairing is
your app's: another app finds the console unpaired, and it goes when your app is
removed. After that the
console connects by itself whenever your program holds it open, and what the
house wants comes to `read()`: play this address, louder, screen off, say
this. Your program does it with the permissions it has (`media` and
`media:url`, `notify`), and tells the house with `set` what is so now. A sound
that announces something goes to `moybyte.media.announce`. The console talks to
Home Assistant 2026.10 or newer.

**A sign-in.** A Lua app that talks to a Home Assistant needs no typed token:
under the `signin` permission `moybyte.sign_in("home", "http://192.168.1.5:8123")`
asks the console to sign it in. A page of the console's own takes the glass:
the person scans a code, signs in on their phone, and says yes on the console.
From then on `"home"` is the name a request or a socket gives as its secret, as
above, and `moybyte.signed_in("home")` says how it stands; the app never sees a
token, a password or an account. Ask `signed_in` every few seconds while you
use it, since the console renews the access only for an app that does, and
show your own words for 0 (offer to sign in), 2 (wait) and 3 (sign in again).
A new `sign_in` under the same name replaces the last once the person has
signed in on their phone. The console takes no administrator's account.

It belongs to the app's bytes. A version Get Carts installed from a signed
index may use it, and an update keeps it. One the console can't check, its
scripts changed or the console's flash new under an old card, is offered Get
again in Get Carts, which keeps what it saved. Any other app, one you made too,
needs Developer access, and the page then says that nobody checked it; the yes
holds for exactly the scripts running then and your own service's script as it
stands, so a changed one asks anew. A service has the sign-in while it may work in
the background (`autostart`, or its switch in Settings, Running in the background); in one that has
none `signed_in` answers 0, so let it say so to your window and end. Load
nothing that is not a script of your cart. What it does not stop is
`docs/os_2026-11/threat_model.md` §6's.

**A cart's own files** need no permission either: any cart, app or game,
reads its own folder and writes the paths its manifest declares `writable`
(`read`, `write`, `erase`, `list_files`; moy-spec SPEC.md §9.1,
`docs/moy_cart_api.md`, Files). They are the cart's private files, never the
user's folders below.

**Files** (`files` / `files:<folder>`): one of the user's shared folders,
the ones the Files app shows: `files:documents` (the default),
`files:pictures`, `files:music`, `files:recordings`, `files:roms`; asking for two is a
manifest error, and one the console has none of refuses the launch. The
verbs are `files.list`, `load_text`/`save_text`, `load`/`save`, `rename`,
`delete` (to the trash, answering the name the trash holds it as;
`(None, None)`, as `load`, where the name names nothing), `restore(name)`
(that name back out of the trash: an undo of the delete), `duplicate`, `new_name(title)` (what a typed name
may be stored as) and `badge(name)` (the row's short label, `MD`, `TXT`,
`JSON`, `PY`, `LUA`); `files.kind` names the kind its folder holds
(`files:pictures` holds `drawings`). Storage answers `(value, err)` and never raises (Lua:
two results), `err` being `None` or why. In Lua the standard `io` and `os`
libraries work in that one folder: `"notes.txt"` is a document there, a path
that climbs, starts at `/` or names a folder is refused with
`Permission denied`, a file is saved whole at its `flush` or `close`, and
`os.remove` sends it to the trash. A game's own state is `pmem`
(`docs/moy_cart_api.md`). `docs/os_2026-11/between_apps.md` §2 is the files
model.

**Python is trusted, not sandboxed.** A Python app runs in the shell's one VM
with the real builtins, so `open()`, `os` and `socket` reach the whole tree
with or without a grant; the manifest is what the install prompt tells the
user (`docs/os_2026-11/processes.md` §2). What it imports is the app API,
`moybyte` and `ui`, and the language's own library
(`runtime/carts/app_imports.py`): the installer refuses a cart that imports
any other of the console's modules, and names it. Lua and wasm have no names
past their grants.

**A frame that does not come back is stopped**, a Python cart's as a Lua or a
compiled one's: after 4 seconds (120 frames of a slower paced cart, 10 seconds
at most), and a start after 13, with the line it was on
(`native/moy_play/moy_play.h`, THE RUNAWAY WATCH). `except Exception` does not
catch the stop, and what an `except:` catches is stopped a second later with no
`finally` run. Python's `socket` and `requests` wait for the network inside the
frame, so a slow server stops the cart: `moybyte.http` fetches beside it. A
service's callback has its own, shorter limit
(`docs/os_2026-11/processes.md` §3).

**Opening with another app.** Your manifest says what your app opens
(`"handles": ["text/markdown", "image/*"]`), and a file is named by its path
in the shared folders, as Files shows it:

```python
import moybyte

moybyte.open_with("Documents/todo.md")            # in the app that opens Markdown
moybyte.open_with("https://moybyte.org", True)    # always ask which app
moybyte.share("a line of text", "text/plain")

def moy_open(h):            # an item routed to this app
    text = h.read()         # h.name, h.mime, h.url, h.mode ("r" or "rw")
    h.write(text + "!")     # a file opened with open_with is "rw"
```

Where several apps open the type, the console asks once with its "open with"
menu and keeps the answer; `True` as the second argument asks again. The
handle reaches one item and ends with your run. `moybyte.pick("image/*")`
asks the user for one of their files of that type in the console's picker,
with no `files` permission; the one picked reaches `moy_open(h)` the same way
(`moybyte.pick(mime, "rw")` to write it back), `None` reaching it on a
cancel, and it answers `False` where no file has the type. A Lua service
holds `open_with` and `share`. `docs/os_2026-11/between_apps.md` §1 has the
routing.

**What is installed** is the `installed` permission ("See what is
installed"): `moybyte.installed()` answers a row for each app and game the
home shows but your own, its `id`, its `kind`, `"app"` or `"game"` (an app that
names a `genre` is a game, `docs/moy_cart_api.md`), and its
`name` (a compiled program's: a line each, tabs between them), all apps before any game and what a finger plays before what
needs buttons; `moybyte.cover(id)` is its cover, for `ui.pictures.put`. `open_app(id)`, the `launch`
permission's, opens any of them; your app is put aside and kept, as another
app's is when you open a second, and shows again when what it opened has
ended. On a handheld a game that needs your app's memory ends it first (its
edits written), and it opens anew after the game. The list has no other cart's files, settings
or records in it.

**From the background** (a service, or an app the player left) these verbs
and `open_app` ask first: the player gets a notification ("Wants to open
todo.md in Notes") that does it when opened, and the call answers `False`:
nothing opened yet. `True` is said only of what goes through. A `False` needs no
second try, since the player has been asked already or there is nothing to
open. The `front` permission lets them straight through
(`runtime/system/front.py`). A request that goes through is carried out at
the start of the console's next frame, after your call returns, so one made
from your load or `_init` is safe; the call answers `True` for it, and your
run ends there when the app opened takes its place. `moybyte.front()` brings
your own run up again: what is in front is put aside as it is, and the call
answers no (`False`, Lua's `false`, 0 in C) and does nothing where that could
not be picked up later (a match, a compiled game). Without `front` it answers
no as well: the player is asked, once over the same app, so say what matters
with `moybyte.notify`. `moybyte.idle()` tells you when: the seconds nobody touched
the console. An app that is not to come over music asks `moybyte.media.now()`.

**The clipboard** is the `clipboard` permission: the console's own, at most
4 KiB of text, the global `clipboard` (`put_text(text)`, False for a text
too long; `text()`; `kind()`, "text" or none; `seq()`, which moves at every
put), and what the editor handle's `cut`/`copy`/`paste` use (a compiled app
imports its rows, §10). In a browser the page's clipboard meets it: a paste
there (Ctrl/Cmd+V) is put on the console's clipboard and pressed as its Paste
(the Terminal types it whole), and a copy here goes on the browser's
clipboard where the browser lets a page write it
(`firmware/web_runner/web_boot.py`'s `_paste` and `_clip_out`).

## 6. Permissions and consent

[The permissions](api_reference.md#the-permissions), each with what it hands an
app and the tiers that may hold it, are `native/os_calls.json`'s, written into
the reference and into `runtime/shell/app_perms.py`'s `TABLE` (which the
install prompt, the launch check and Settings read) by
`tools/gen_os_table.py`. A permission's tiers are the tiers that serve what it
hands an app; a cart with its own service (§7) is asked for what its own tier
or its service's serves (`app_perms.tiers_of`): one consent covers both.

**Not asked for, not there.** An ungranted capability has no name: touching
it is a `NameError` (Lua: `nil`), like a typo. A permission the user turned
off in Settings (About → App permissions) has its names bound to `None`
(`nil`), so `if prefs is None:` is how an app copes. A permission naming what
this console lacks (`pins` on a board without them) leaves no name. A
permission none of the cart's tiers serves (its own, and its service's) is the
cart's mistake: the install and the launch refuse it, naming it, and `moy app
check` reports it as an error. `network` is the one an author meets: it is a
native module's sockets, and the way every tier reaches the internet is `http`
(`moybyte.http`, `moy_http_get` in C). Only a
`required` one refuses the launch, naming what is missing, at install and
again at launch; an app requiring a device the console lacks shows no run
tile (the home's Games, Mine and Apps, the desk), while Files and Make still
list it to edit. Never grantable, whatever a manifest says: the shell's own
roles (`carts`, `install`, `wallpaper`, `artwork`, `damage`, `surface`,
`notify`, `shell`); `tests/test_user_apps.py` pins it.

**Consent.** A cart installed from Get Carts (or `pkg install`) shows what it
asks for first and installs only on the user's yes, all or nothing; an update
that adds a permission asks again. Any other cart brought in as files (a
card, SFTP, USB, a browser's push) shows those lines when it is first opened,
and runs only on a yes. Your own carts, written on the console, and the
built-ins are never asked about. The record is kept per app id (`runtime/shell/app_perms.py`,
`Consent`); `docs/os_2026-11/processes.md`
§2 has the rules. What a permission, a tier and a signature protect
against, and what they do not (a Python app is trusted, a C module on an S3
is the whole console), is `docs/os_2026-11/threat_model.md`. A Python cart
is trusted only from a reviewed index (moybyte-org/carts, signed under its
review key, or the console's own release); from any other store its prompt
warns that nobody checked it and it can do anything on the console, and
where the console has a password (`passwd`) the yes takes it. An index can
revoke a version: it is refused at install, and an installed copy will not
launch until it is updated or removed (`runtime/carts/cart_index.py`).

**Notifications** (`notifications`):
[`moybyte.notify`](api_reference.md#the-console-and-other-apps) answers the
notification's id, or `None` without the permission.

```python
import moybyte

nid = moybyte.notify("Ana: are you coming?", "We start at eight.", "heart",
                     ("default", "Open", "reply", "Reply"), 1)

def moy_action(nid, key):       # the player opened it: "default", or "reply"
    ...
```

The summary is a single line of at most 47 characters and the body at most
200; the icon names one of the console's icons (`None` draws a bubble); the
actions alternate keys and labels, `"default"` meaning a tap on the
notification itself; urgency 0 lists it quietly, 1 shows a banner for 5 s
and 2 for 10 s; `replaces_id` updates a notification you posted before. The
banner draws over whatever is on screen; opening it (the banner, or the task
manager's Notifications tab) brings your app to the front and calls
`moy_action(id, key)`. `docs/os_2026-11/processes.md` §7 has the rules.

**A status item.** `moybyte.status(icon, section, order=0)` puts an item in
the bar for your process, its section's rows listed in the item's menu on the
desk and in the control centre on a handheld; your process's end takes it out
(`runtime/system/status_items.py`). A section is a page or rows. A page is a
small `uitree` page you build with your usual API, a canvas included: the
section's `page` is its build function and `height(desk)` the pixels it
asks at font scale 1 (at most `SECTION_H_MAX`); the shell gives it a slot,
drawn by its own engine and clipped to it, its taps and keys run as your
process, and its module's `changed` hook runs on each `item.changed()`.
Rows are described in the text a Lua or a compiled program gives (§10, a
status item) from `panel()`, read again on each `item.changed()`, and a
row's press is heard as `press(id, value)`, run as your process; a Lua or a
compiled program's section is always rows. An item with no section, or no
rows and no page, has no menu: a tap on it opens your app.

## 7. Services: background work and the one wait

A **service** (`"type": "service"`) has no window: it starts, sleeps on its
wake sources and runs a callback when one fires, whatever is on screen. On
every tier a background program waits in the same single kernel wait, on
its own event queue; Python's wakes, Lua's callbacks and a compiled loop's
poll are three faces of it
(`docs/os_2026-11/processes.md` §1, the service model):

| tier | its shape | its example |
|---|---|---|
| Python | the script runs, then `moy_start()`; wakes are `moybyte.every(ms, fn)`, `after(ms, fn)`, `on(name, fn)`, `at(t, fn)`, or asyncio (`asyncio.run(main())`, `runtime/system/aio.py`) on the shell's one loop; `moy_stop()` on a stop | `system_carts/moybyte.achievements.moy` |
| Lua | `moy_start()` and `moy_stop()`; the `moybyte` table a Lua app holds (§10), and `exit` | `tests/fixtures/apps/echo_lua.moy` |
| wasm (WASI) | `_start` loops in `poll_oneoff` on the event descriptor, `MOY_EVQ_FD` (31), its nearest deadline the timeout; `moybyte.os` imports `send`, `on`, `notify`, `award`, `progress` and `log` | `tests/fixtures/wasm/wasi_svc.moy` |
| C (ELF) | `main` loops in `poll` on `MOY_EVQ_FD`; `moy_send`, `moy_on` | `tests/fixtures/elf/elf_svc.moy` |

A compiled service reads one record per event (its sender's pid and app id,
the name, the arguments as JSON, `moy_evq_ev_t` in `sdk/include/moybyte/os.h`)
and returns when the descriptor reads end of file, its stop. A timer is a
deadline, never a per-frame tick: **no background process gets a frame**.
A Python service with no wakes left has exited (0).

**An app's own service: one cart, one id.** An app (`"type": "app"`) names
its service's program beside its `main`, and the service is the cart's own:
its id, its permissions and its one install prompt, its storage, its
`receives`, its row under the cart's title in the task manager and under its
id in `service` and `ps`; a notification it posts, tapped, opens the app as
well as reaching its `moy_action`, and the app's window hears that
`moy_action(id, key)` too:

```json
"moybyte": {"type": "app", "permissions": ["prefs", "autostart"],
            "entries": {"service": "service.lua"}}
```

`entries` is the smallest shape every tier fits: one key, `service`, and a
file in the cart's folder whose extension is its tier, whatever the app's
own: `.py` Python, `.lua` Lua, `.wasm` a WASI program (its `_start` is the
loop, and a board runs its compiled form, `<stem>.<chip>.f<format>.aot`, as
it does a cart's `main.wasm`), `.elf` a native module, which a board runs
as `<stem>.<chip>.elf`, the chips those the folder carries. The app's own
entry is `main`. A Lua app's Lua entry runs after the app's SHARED scripts:
the ones its manifest's `sources` (`docs/moy_cart_api.md`) lists before
`main`, in that order, each its own chunk, as the window runs them. So the
two halves keep one copy of what they share (Moy Mesh's `mesh.lua`: its id,
its regions and presets, the radio's setup and its channel links); what `sources` lists after `main` is the window's alone,
and the entry never runs as a shared script, even where `sources` names it.
A Lua `"type": "service"` cart runs its `sources` in order, as a window
does. An entry that does not read (another key, an absolute or
`..` path, another extension) is absent. A `"type": "service"` cart is still
a service of its own, with its own id. `tools/wasm_cart.py` builds a `.wasm`
entry from `src/<stem>.wat`, `.c` or `.rs`, and `tools/elf_cart.py` an `.elf`
one from `src/<stem>/*.c`, each with its per-chip modules signed as a main's
are; a native entry asks for `full_access`, as a native cart does.

**On the board that serves the page** (a Zero, `device/zero_svc.py`,
#256): an installed Lua app's service runs on the board while its window
runs in the browser, and the two exchange their messages over the live
socket's channel `m` (`native/moy_net/moy_live_svc.c`); the page starts
no service of an app whose service runs on its board
(`scheduler.on_board`), so a device the service holds (Moy Mesh's `lora`)
is held once. The board starts one at boot where its switch in the
page's Settings, Running in the background, is on, or, with none kept, where its app asks
for `autostart` (the console's rule; the switch crosses to the board,
`moy_sync.HEADLESS_KEYS`, and starts or stops it at once), and only where it fits the RAM the board gives its services
(board.toml's `[services] ram_kib`, every service's state summed): what
the app needs is its manifest's `service_kib`, else a service's start
(40 KB); a board without PSRAM also keeps a page's share of its internal
heap free (`[services] floor_kib`, `native/moycore/moycore_svc.h`'s THE
FLOOR). One that does not fit is refused, "Can't start <app>: not enough
memory", and runs in the page while a window has it open, as on a board
that runs none; the page tells the person once, opening Settings,
Running in the background, where each service and the board's SSH server show the RAM they
take and the person chooses what to turn off (`scheduler.board_reason`,
`tell_refused`; owner, 2026-12-09). The app's prefs rows cross between the
board's store of them and the page's both ways (`native/moy_net/moy_svc_prefs.c`),
each row ahead of the messages sent after it, so a window reads what its
service wrote; at a session's start the board's rows win. A service that
ends unasked restarts by the console's restart policy (`device/zero_svc.py`,
RESTARTS; the board's shell `service policy` sets it), and the board runs
its services in the setup access point too.

`moybyte.service_start()`, `service_stop()` and `service_running()`
([the reference](api_reference.md#the-console-and-other-apps)) are any process of the
app's, on every tier. A start resumes a service the rungs suspended, and a
suspended one is not running.
A start or a stop is ASKED: the console runs it at its next tick, as the
shell, never inside the caller's call, and the last one asked wins. A
compiled program's stop of a Lua, ELF or WASI service is the kernel's: the
service is hung up (its TERM) on the caller's task, with or without the VM,
and the console ends it as a stop asked (`docs/os_2026-11/processes.md`
§5); a compiled program's start during an S3's VM stop waits for the VM. Each
answers `ABSENT` (`moybyte.ABSENT`, -8) where the caller's app declares no
service: the calls name no app, so no app reaches another's, and a
`"type": "service"` cart's own process is answered ABSENT too. They need no
permission beyond the cart's. A compiled app imports them as
`moybyte_service_start` (`moybyte.app`), a WASI program as
`moybyte.os.service_start`, a C program calls `moy_service_start`
(`sdk/include/moybyte/os.h`), which answers -1 with `errno` `ENOENT` where
the others answer ABSENT, a WASI program and a native module alike.

**Its storage is its app's.** A service holds the roles its permissions
grant, as a foreground run of the same app does: the same files folder, the
same prefs namespace. Each write lands whole or not at all; ordering two
writers is the app's own business.

**Budgets and strikes.** Every tier's callbacks are charged to one
supervisor (`native/moy_kernel/moy_super.h`): a callback over its slice
(`MOY_BG_CALLBACK_US`, 20 ms) is an overrun, the first a warning and every
later one a strike, and `MOY_BG_STRIKES` (3) strikes suspend the process. Each minute without an
overrun (`MOY_SUPER_HEAL_US`) takes one rung back, a strike before the
warning, so rare spikes never add up. A suspension is a pause: the console
serves the process again after a minute, then after five, then after every
thirty, a calm hour in between starting afresh; its app's `service_start()`
or the task manager ends it at once. Meanwhile its app's `service_running()`
answers 0, its messages wait, and the person is told once that it was paused,
with Settings, Running in the background, saying why. Python aborts a callback still running after
`MOY_BG_ABORT_US` (300 ms) and counts a strike; Lua yields a runaway
callback with a count hook; a watchdog strikes and kills a compiled wake
that stops polling. `runtime/system/sched_python.py`'s header is the ladder.

**Start, stop, restart.** A service runs from its start until it is stopped,
exits, crashes, or strikes out. It starts by `autostart` (the permission: at
the console's first drawn frame, which the user can turn off), by its app's
`service_start()`, from the terminal (`service start NAME`, `stop`, `restart`, `status`) or the task
manager. A stop runs `moy_stop()` (a compiled service: end of file) and
kills what is still running after `MOY_SERVICE_STOP_MS` (2 s). What follows
an end nobody asked for is its restart policy, `never` (the default),
`on-crash` or `always`: the manifest may ask for one (`"moybyte":
{"restart": "on-crash"}`, for an app whose person counts on its service),
and what the person set with `service policy NAME POLICY` stands before it.
It starts again after a second, then a minute, five, and every half hour
(`docs/os_2026-11/processes.md` §5).

**With its window.** `service_start()` is explicit: the console starts no
service because a window opened, for one that owns a radio or a paid
connection is the app's to start. An app whose window reads everything from
its service calls it as the window opens, each time. A person who turned the
service off in Settings, Running in the background meant the time nobody is looking: the call
still starts it, and it ends with the app's last window. The switch stays off
meanwhile and its line says that it runs while the app is open
(`Scheduler.lent`). With no window open the call is refused.

**Up and down.** The console tells the app's processes that listen,
`moybyte.on("service", fn)` with `fn("system", "up")` once the service has run
its scripts (a compiled one: as it starts) and `fn("system", "down")` when it
ended, crashed or was paused, each on a change alone, so no window asks for it
over and over. A window opened later hears nothing until the next change: its
first message to the service answers 0 where none is there. On a page of a
board that runs the service, up and down are that board's and its connection's.

**Which boards.** Python services run on every console board, in the
shell's VM; on the S3s they are stopped before a VM stop (a game that needs
the whole board) and started again after it. Lua and WASI services run on
every console board and the host, ELF services on both chips, on core 1 on
the S3s, and they run on through a VM stop: their timers go off and their
messages to other services arrive, and `notify`, `award`, `clock`, `name`,
`key_public`, `key_shared` and their prefs answer, while a call that needs
the console (`key_make`, `status_panel`, a role the shell serves) waits until
the game ends. The browser's VM has no asyncio. The per-board table is
`docs/os_2026-11.md` §5.

## 8. Messages

Every process has an event queue (`native/moy_kernel/moy_evq.h`), and a
message is a name and arguments, any values JSON carries. The same two names
on every tier:

```python
import moybyte

def pong(sender, score):        # sender: the app id the OS stamped
    print(sender, "says", score)

moybyte.on("pong", pong)                    # listen
moybyte.send("local.pinger", "ping", 42)    # every process of that app that listens
```

`send` answers how many processes took it, the sender apart. Who hears whom
is the kernel's rule (`moy_evq.h`, THE RULE; the table is
`docs/os_2026-11/processes.md` §1): a process of the same app always; another
app only on a name the receiver's manifest lists under `receives`
(`"receives": ["ping"]`), so an app chooses what the world may tell it; the
console, as `"system"`, always. The sender is stamped by the kernel, never
taken from the sender's word. The rule holds both ways: an app that waits
for another app's answer lists the answer's name under its own `receives`
too (`"receives": ["pong"]` beside a `send` of `"ping"`). The tier does not matter: a Lua service
hears a Python app's `send`, and the app hears the service's answer. A process that
does not listen on a name does not take it.

A string arrives as it was sent. Text is UTF-8 in every language. What is no
text, a picture's or a sound's bytes, crosses as its bytes:

- Python: `bytes` sent arrives as `bytes`, `str` as `str`.
- Lua has one kind of string. To another Lua program it is the same string,
  byte for byte. To Python it is a `str` where it is valid UTF-8, else `bytes`;
  who sends data from Lua to Python takes both (a piece of a file may happen to
  be text). A Python `bytes` or `str` reaches Lua as its bytes.
- A compiled program reads it in the JSON: a string that begins with the escape
  `\udc00`, which no text holds, is bytes, and those from 0x20 on but the quote
  and the backslash stand as they are (`native/moy_spine/moy_json.h`,
  `MOY_JSON_BYTES`).

A message has no size of its own but what memory allows: send a file in pieces
of a few KB, the next when the last was answered, so no frame is held up. To a
page of the console in a browser a long one crosses in parts; from the page to
the board one is at most 1,400 bytes of JSON, and a longer one is dropped.

A queue pushes back (`moy_evq.h`, BACKPRESSURE): it holds `MOY_EVQ_SENDER`
(16) unread messages of one sender at most, `MOY_EVQ_DEPTH` (64) in all, and
past that `send` answers FULL (`moybyte.FULL`, `-2`) and queues nothing, so
a flood stops at its sender, which sends again later; the system is never
refused. The receiver takes its senders' messages in turn, each sender's in
its order, `MOY_EVQ_BATCH` (4) a step: a frame's start for a Python process,
a run for a Lua service, a `poll` for a WASI or C service. A second app's
message is served behind a flood's oldest, never behind the whole flood.

A compiled program reads its messages: a WASI or C service from its event
descriptor (§7), a compiled app with `moybyte_recv(buf, cap)`, which it calls
in its `_update` as it reads its buttons. Each read takes the next message
(its senders in turn) as one record: `moy_evq_ev_t` (`sdk/include/moybyte/os.h`: the sender's pid,
the arguments' length, its app id, the name), then the arguments as a JSON
array, then a NUL. A compiled app's read answers the record's length, the NUL
counted, 0 when nothing waits, and FULL (`-2`) where the buffer is short,
the message kept for the next read. `tests/fixtures/wasm/app_talk.moy` is a
C app that pings a service and reads the answer.

## 9. Alarms, connectivity and achievements

**Alarms** (`alarms`): `moybyte.at(t, fn)` calls `fn()` once, no
earlier than `t` in Unix seconds on the wall clock (`moybyte.clock()`, on
every tier: a board's `time.time()` and Lua's `os.time()` count from 2000,
a compiled program's `time()` from 1970 as the clock does;
`moybyte.clock_synced()` says whether NTP has set it), answers
an id `moybyte.cancel` takes, refuses without the permission (Python's
`OSError`, a Lua error), and lights the screen if the console had gone dark,
so a background app can wake its player
(`docs/os_2026-11/between_apps.md` §3). A Lua program's alarm is the
kernel's, heard as the system's message `"moybyte.at"` and handed to its
function (`native/moycore/moycore_moybyte.h`), and so is a compiled program's
on every tier (a wasm app's `moybyte_at(t)`, a WASI program's and a C
program's `moy_at`): the call answers the alarm's id on the program's own
task, with or without the VM (`native/moy_kernel/moy_evq.h`, `moy_evq_at`,
under the `alarms` the process's event queue was opened with), and the
program reads `"moybyte.at"` from `"system"` with that id as its one
argument. An alarm keeps its wall time when the clock steps (an NTP answer,
the first one too), on every tier. A compiled program reads the clock as
`moybyte_clock(local)` (a wasm app) and `moy_clock(local)` (a WASI or C
program), a 32-bit number like `moybyte_at`'s `t`: the Unix seconds on the
program's own task with or without the VM (`native/moy_app/moy_app.c`,
`clock_row`), and with `local` 1 the console's local time from the zone the
Python half holds, ABSENT (a WASI or C program's `ENOENT`) while NTP has not
answered.

**Timers** need no permission. Every program's timers and alarms are the
kernel's (`native/moy_kernel/moy_evq.h`, TIMERS), one table and one id
space for every tier. A Python and a Lua program pass a function
(`moybyte.every(ms, fn)`, `moybyte.after(ms, fn)`, §7); a compiled program
asks for the timer (`moybyte_every(ms)` and `moybyte_after(ms)` in a wasm
app, `moy_every` and `moy_after` in a WASI or C program), which answers its
id, and hears each time it goes off as the system's message
`"moybyte.timer"` carrying that id. `cancel` (`moybyte_cancel(id)`,
`moy_cancel(id)`) ends a timer or an alarm of the program's own, answering 1,
or 0 where it has none of that id. A compiled program's and a Lua service's
go off, and are set and cancelled, with no console, so a service's run on
through an S3's VM stop. One that went off stays due until the program
takes it, however long it stands still (`moy_evq.h`, TIMERS); ticks it
missed meanwhile are one. A program holds 16 timers and alarms at once
(`moybyte.TIMERS_MAX`): one more answers FULL (`-2` to a wasm app, `ERANGE`
to a WASI or C program, as a short buffer reads; an OSError in Python, an
error in Lua). Each is its process's, and the process's end cancels what it
left.

A Python cart's own `machine.Timer` and `machine.Pin.irq` are the port's, not
the kernel's; those whose callback is a function, a method, a lambda, a
closure or an object's `__call__` written in the cart or in a module of its
folder end as the run closes (`Player._close_irqs`). One the console cannot
tell for the cart's goes on: a built-in, or a function or class of another
module. A
`_thread` is not ended either: it stops with a `NameError` on the serial line
at the first global it looks up, and one that looks up none runs until the
console restarts.

```python
import moybyte, time

def ring():
    moybyte.notify("Tea is ready", urgency=2)

moybyte.at(time.time() + 4 * 60, ring)
```

**Connectivity.** The radios are messages from `"system"`:
`moybyte.on("net", fn)` hears WiFi come and go as `fn("system", up, why)`,
and `"ble"` the BLE host, `why` what took it down (0 when it was put down
or came up). A Python service and a Lua service hear them alike
(`docs/os_2026-11/between_apps.md` §4), and so does a compiled app that
listens with `moybyte_on("net", 1)`: its record's arguments are `[up, why]`.

**Achievements.** A game declares its badges and tells the console when it
earns one; the console keeps them, shows the unlock banner ("Harpoon Pop:
badge found!") and lists them in Settings → About → Achievements under the
game's name, where they stay after the game is deleted.

```json
"moybyte": {"achievements": [
  {"id": "first_clear", "title": "Bubble Buster", "icon": "star", "hint": "Clear level 1"},
  {"id": "high_tide", "title": "High Tide", "icon": "run", "hint": "Reach level 5", "goal": 5},
  {"id": "untouchable", "title": "Untouchable", "icon": "heart",
   "hint": "Clear a level without losing a life", "secret": true}]}
```

`id`, `title`, `icon` (a name of the console's icon set) and `hint` are
text, the id at most 32 bytes and unique; `goal` is a whole number of 1 or
more; `secret` keeps the badge "Secret" until it is found. The list is read
strictly: one entry that breaks a rule, or a key it does not know, and the
game declares no badges.

```python
import moybyte

moybyte.award("first_clear")          # found
moybyte.progress("high_tide", level)  # the goal's current value: found once it reaches 5
```

`progress` reports the game's own count, a whole number, which the console
stores as told (the last value, not the best); a fraction counts down to the
whole below it (`2.9` is `2`), as the compiled tiers' `int32` value cannot
carry one. A best or a total is the game's to keep, in `pmem`. Both may be
called freely, every frame or on every kill: the kernel coalesces them per
process and badge, every tier's alike (`native/moy_kernel/moy_notes.h`,
BADGES), so a compiled game's answer on its own task with no VM; a send the
achievements process is not there to take (through a VM stop) waits and
goes in its turn. An `award` of a badge it found already sends
nothing; `progress` keeps each badge's newest value and sends it once a
quarter second (`MOY_NOTES_EVERY_MS`) at most, at once when it reaches the goal the
manifest declares, and at the game's end; an unchanged value sends nothing.
Each answers what its badge's last send answered. Each is a message to the achievements process
(`moybyte.send("moybyte.achievements", "award", id)`), which takes those two
names from every app. Because the kernel stamps the sender, a game unlocks
only its own manifest's badges; the process refuses any other id and logs
the refusal. A Lua
game, app and service hold `moybyte.award` and `moybyte.progress` too, a
compiled app imports `moybyte_award` and `moybyte_progress`, and so does a
compiled game that declares the `moybyte.app` extension (its run then holds
a grant of its own, as an app's does, which its device handles answer under
too: `docs/moy_cart_api.md`, "A compiled cart's Moybyte verbs"), a WASI program
`moybyte.os`'s `award` and `progress`, and a C program calls `moy_award`
and `moy_progress`.
`system_carts/moybyte.harpoon_pop.moy` uses all three kinds;
`docs/os_2026-11/processes.md` §8 is the process.

## 10. Tiers: what each can call

| tier | an app | a service | a command | sealed by |
|---|---|---|---|---|
| Python | yes | yes | yes | nothing: trusted (§5) |
| Lua | yes | yes | — | its state's names |
| wasm | yes (`moybyte.app`) | yes, WASI | yes, WASI | its imports |
| C (ELF) | — | yes | yes | U-mode and PMP on the P4s; nothing on the S3s |

Every call, with the languages that have it, is in
[the reference](api_reference.md#for-an-app). A Lua service holds the names a
Lua app holds, each under the permission a Python app's is under
(`tests/test_app_examples.py` drives `tests/fixtures/apps/pinger_lua.moy`).
In a Lua app the console calls (`notify`, `open_with`, `share`, `send`,
`award`, `progress`, `pick`, `status_panel`) are the moybyte module's own functions run as
the app's process, their arguments any values JSON carries; a wake
(`on`, `every`, `after`, `at`) is the kernel's under the app's process and
calls its function in the app's state as each of its frames starts, and
`moybyte.log(level, text)` writes the OS log with `moybyte.ERR`, `WARNING`
and `INFO`: the one C table a Lua service holds too
(`native/moycore/moycore_moybyte.h`). The theme's reads (`theme.token(role)`, `gen`, `light`,
`name`, `variant`) are every Lua app's, as Python's `theme()` is; a Lua app
hears `_minimise`, `_restore`, `moy_action(id, key)`, `moy_menu(index)` (a
row a compiled game put on the pause card) and `moy_open(item)`,
the item a table whose `read()` answers its text and whose `write(text)`
writes it back under an `"rw"` grant. Python holds the leases, the device
APIs and a status item as objects (`moybyte.lease`, `moybyte.http` and the
others, `moybyte.status`: `runtime/system/moybyte.py`), so their rows have
no Python name: Lua and the compiled tiers hold the leases and devices by
handle (Devices by handle, below) and a status item as an icon in a state
with a panel the shell draws (`status_show` to `status_remove`, §10, a
status item). The rows with only wasm and C names (`moybyte.recv`,
`item_read`, `item_write`) are what a compiled app or a native module reads
where a Python or a Lua one is called back or handed an object: its
messages (§8; a native module reads them from its event descriptor) and an
item handed to it. Standard names come first on every tier: Python's
`open`, `os`, `time`, `socket`, `requests`, `asyncio` and `logging`; POSIX
in C; WASI preview1 in wasm; Lua's `io` and `os`.

**Crypto** (`docs/os_2026-11/between_apps.md` §5;
[the calls](api_reference.md#crypto-and-keys)) is every program's, with no
permission, one C body on every tier (`native/moy_net/moy_crypto.h`; Ed25519
is the vendored Monocypher's). Bytes in and bytes out (a Python `str` is its
UTF-8). An open that does not authenticate answers `None` in Python, `nil` in
Lua, FORGED (10) negated to a compiled app and `EBADMSG` to a native or WASI
program. `aes_ctr` and `aes_ccm_*` are for wire formats that fix their own
nonce (Meshtastic's), which is the caller's to keep unique; a CCM has no
associated data. Ed25519 is RFC 8032's, its signatures deterministic, and a
key or a signature that does not decode does not verify. A buffer too small
is FULL (`ERANGE`), a length refused BAD (`EINVAL`; a `ValueError` in Python).

**An app's own key pairs** are console calls a Python or a Lua program holds:
X25519 pairs the console keeps for the app, each under a name of 1 to 32 of
a-z, 0-9, `_` and `-`. Keys and secrets cross as 64 hex digits, and the pairs
go when the app is removed.

**A compiled app (#224)** is `"runtime": "wasm"` with `"extensions":
["moybyte.app"]`. It reaches its roles through imports from module
`"moybyte.app"` (SPEC.md §16.2's vendor-extension rule), each named
`<role>_<verb>` at the types its row's parameters give
(`native/moy_app/moy_app_wasm.h` is the adapter's contract): a number answers
as an `i32`, text or a blob is written into the caller's buffer and answers
its length, and a negative answer is `moy_app.h`'s code negated. The theme's
reads are every app's; an import from a role its permissions do not name is
refused at load, the import named. Its page is the UI tree's `uitree_*`
rows (`native/moy_uitree/moy_uitree_wasm.h`; `sdk/include/moybyte/uitree.h`
is its header, §3), the engine a Python and a Lua app draw with, every
compiled app's. The console calls
(`moybyte_notify`, `open_with`, `share`, `pick`, `send`, `award`,
`progress`, `on`, `at`, `every`, `after`, `cancel`, `log`) are every
compiled app's to import, each
answered as the app's process under the permission the call names, as a
Python app's is (`notifications`, `alarms`, the front's gate): a refused
`notify` or `at` answers DENIED (`-4`), and `open_with`, `share` and
`pick` answer 0 where Python's answer False. It hears what a Python app is called back for as
messages from `"system"`: `_minimise`, `_restore`, `moy_action` (id, key),
`moy_menu` (index) and `moy_open`, which it listens on with `moybyte_on`, and its wakes,
`moybyte.at` and `moybyte.timer` (the wake's id, §9), which it listens on
by asking for one. `moy_open` carries the item's handle, its type, its
mode and its name (a cancelled pick's handle 0), the item read and written by its handle with
`moybyte_item_read(h, buf, cap)` and `moybyte_item_write(h, data)`, on
the app's own task under the store's lock where the item is a user file
(the kernel's table of the items handed, `native/moy_kernel/moy_items.h`)
and through the console otherwise. Each console call runs on the VM's task,
a hop from a board's session thread. The app is
cart-shaped: fullscreen, its loop the cart's, and on the desk a fixed canvas
in its player window, which the WM scales. `tools/wasm_cart.py` builds the
folder (`src/main.wat`, or C or Rust through wasi-sdk or `wasm32-wasip1`; a
C app as a reactor, its memory the manifest's `memory` pages,
`tests/fixtures/wasm/app_talk.moy`), `--chip` adding a board's signed AOT
module; `native/moy_wasm/README.md` is the tier.

**A compiled game** (any `type` but `app`) that declares `"extensions":
["moybyte.app"]` imports from the same module: its run holds a grant of its
own, made from its permissions and their consent as an app's is, so
`moybyte_award`, `moybyte_progress`, `moybyte_notify` and the device
handles below answer it as they answer an app, and an import its
permissions do not grant is refused at load. A game that declares none
holds no grant. Its scenes, paint images and mouse are Moybyte's other
extensions (`docs/moy_cart_api.md`, "A compiled cart's Moybyte verbs").
A game that is native alone (`"native": [chips]` and no wasm main) has no
extension to declare: its run always holds that grant, its module calls the
same rows by their C names (`moy_award`, `moy_lobby`, `moybyte/os.h`), and
one its permissions do not grant answers -1 with `EACCES`; its sound, its
pmem and its files are the `moy_game_*` rows' (`sdk/README.md`). It names
`"api": 24` or above, the first level whose consoles hand it the grant.

**Devices by name.** The microphone, the LoRa radio, Bluetooth LE, USB, MIDI,
the lights, the web and the music player are one set of calls in every
language (2026-12-25): `moybyte.mic.read` in Python and in Lua,
`moy_mic_read` in C from `moybyte/devices.h`. `docs/api_reference.md`, Device
objects, lists them, and `native/os_calls.json`'s `devices` is where they are
written down. Lua's and C's run over the handles below and no second driver,
so a device has one holder whichever way it was taken. Lua's objects are made
as a program first names one: a program that names none pays nothing for
them.

**Devices by handle.** Under those calls is the general door, and the only
one to the pins, a UART, SPI, I²C, PWM and an ADC outside Python, which
leases them as objects and opens the `net` port alone by handle
(`native/moy_kernel/moy_dev.h` is the
authority on the leases' names, keys and answers,
`runtime/system/dev_handles.py` on the device APIs'). `dev_open(name, cfg)` answers the handle:
`name` a lease row (`"gpio<n>"`, `"uart<n>"`, `"spi<n>"`, `"pwm<n>"`,
`"adc<n>"`, `"i2c"`) or a device (`"http"`, `"lora"`, `"mic"`, `"ble"`, `"usb"`, `"midi"`, `"camera"`, `"media"`, `"leds"`), the `pins` permission's
pins (`"pins"`) or a port of the console-to-console radio link (`"net"`), `cfg` words
`key=value` (`"mode=out value=1"`, `"baudrate=9600"`, `"scl=20 sda=21
addr=0x48"`, `"url=http://example.com/ cap=4096"`). On the handle,
`dev_read(h, buf, cap)` takes what waits (0 when nothing does),
`dev_write(h, data, len)` sends, `dev_xfer(h, data, len, buf, cap)` writes
then reads as one transfer (SPI's full duplex, an I²C register read),
`dev_set(h, cfg)` configures it again and `dev_get(h, what, &value, sizeof value)`
reads one number (`"value"`, `"any"`, `"status"`, `"rssi"`, ...) into an
`int32_t`, so one below 0 is no refusal (the call's answer is); `dev_close(h)` gives
it back, and the process's end closes what it left open. A ring's records
are read through the handle on every tier, never posted as messages: a
pin's edges (`dev_set(h, "edges=both")`, then 8 bytes an edge from
`dev_read`), a packet the radio heard, the microphone's samples, the BLE
face's events. A program polls its handles where it polls its messages: on
a timer (`moybyte.every`), or in a compiled app's `_update`. The radio also says when it has something: the
holder of a `lora` handle that listens on `"lora"` (`moybyte.on("lora",
fn)`, a compiled program's `moy_on`) is posted the system's message
`"lora"` with the event (1 a packet heard, 2 one sent, then LoRaWAN's
joined, join failed, downlink and uplink done) and a length for each, so a
service sleeps until a packet comes; the packet is still read through the
handle. `"ble"`, `"usb"`, `"midi"` and `"http"` say the same with no
argument, when there is something to read or a request has ended: one such
message waits at a time, and none is posted to a program that does not
listen. Lua's `on(fn)` and `on_done` listen for you.

Lua holds the rows as `moybyte.dev_open(name[, cfg])`,
`dev_close(h)`, `dev_read(h[, cap])`, `dev_write(h, bytes)`,
`dev_xfer(h, bytes[, cap])`, `dev_set(h, cfg)` and `dev_get(h, what)`
(`native/moy_app/moy_app_lua.c`): a read answers the bytes as a string (at
most `cap`, 4096 by default), an error is nil and its name (`"BUSY"`,
`"DENIED"`, `"BAD"`, `"ABSENT"`, `"FULL"`, ...), as every console call's
refusal is. A Lua service calls them on its own task, so its
radio, its pins and its other kernel handles keep working through an S3's
VM stop.

The radios act by `dev_set` words, one action a set, and `dev_write`
carries the bytes to where a word pointed it. A `ble` handle scans
(`"scan=3000"`), connects (`"connect=aa:bb:cc:dd:ee:ff"`, `"connect=off"`),
finds a characteristic (`"find=2a19"`, or the 128-bit UUID), reads it
(`"read=0x20"`), subscribes (`"subscribe=0x10"`, `"unsubscribe=0x10"`) and
advertises (`"advertise=name data=ffff0102"`, `"advertise=off"`);
`"write=0x30"` makes each `dev_write` a write to that characteristic. What
each did comes back from `dev_read` as records, Python's `ble.on` events
with their bytes: a 12-byte head (the event, the bytes after it, `a`,
`b`) then those bytes, an advertisement's address and name, a read's
value, a notification's. A `lora` handle joins a LoRaWAN network with
`"join=otaa dev_eui=... join_eui=... app_key=..."` (the keys in hex as a
network console prints them) and `"send=2"` makes each `dev_write` an
uplink on port 2 (`"send=raw"` a raw packet again); a downlink is read as
a packet is, `dev_get(h, "port")` its port, and `"joined"` and `"busy"`
say where the join stands.

A `usb` handle holds the USB host. Its `dev_read` records have the same
12-byte head, its `a` a device's bus address: the open reads as an ATTACH
for each device already plugged in (its class, kind, vendor and product
ids, then its name), then ATTACH and DETACH as devices come and go, a HID
device's REPORT with the report, a serial device's DATA with the bytes it
sent, SENT once a write went. `"serial=2 baud=9600"` opens a CDC-ACM
device's line and `"write=2"` makes each `dev_write` a write to it (a
serial or a USB-MIDI device).

A `midi` handle is one MIDI port, named when it opens: `"uart=uart1"`
(`"baud=31250"` by default, the row's `lease:uart1` too), `"usb=3"` (a
USB-MIDI device) or `"ble=aa:bb:cc:dd:ee:ff"` (a BLE-MIDI peripheral,
connected, found and subscribed for you; `dev_get(h, "state")` is 1 once
its messages flow). `dev_write` sends whole MIDI messages and `dev_read`
takes the port's messages, 3 bytes each (status, data1, data2). A process
opens as many ports as it needs, and holds the MIDI API from its first to
its last. A `camera` handle's `dev_read` is the latest frame, whole
(`dev_get(h, "w")` by `"h"` RGB565 pixels, big-endian), nothing before the
first.

A `media` handle makes the process a client of the media service's one
stream, the system's (`docs/os_2026-11/hardware.md` §3): `dev_write` plays
the source its bytes name in place of what plays, whoever played it (a file
or a playlist under `media`, an `http://` or `https://` URL under
`media:url` and `http`), and the person is told when it takes over another
app's list. A file plays only from the cart's
own folder and the folder its `files:<folder>` permission names (owner,
2026-11-09), a relative path being the cart folder's: any other, or a
playlist naming one, is DENIED whether it is
there or not, so a refusal tells nothing of what a folder holds, and
`dev_xfer`'s probe refuses the same files. `dev_set` controls it
(`"volume=60"`, `"pause=1"`, `"pause=0"`, `"seek=30"`, `"skip=next"`,
`"skip=prev"`, `"stop=1"`), and `"announce=<source> volume=80"` plays a
short sound over what plays, under `dev_write`'s rules, a byte a word cannot
hold written `%xx`; `dev_get` reads its numbers (`"state"`,
`"paused"`, `"at"`, `"len"`, `"volume"`, `"stamp"`, which moves when they
do, `"mine"`, 1 where this process's write set what plays, ...), `dev_read`
its now-playing text as four lines (title, artist, station, source) and
`dev_xfer` probes a file without playing it (its length in seconds as 4
bytes, then its title and artist on two lines). Closing the handle, or the
process's end, leaves the stream playing: it ends with its list, or a
client's `"stop=1"`.

A `pins` handle is Python's `pin_write` and `pin_read`: `dev_set(h,
"gpio6=1 gpio20=0")` drives each pin it names, `dev_get(h, "gpio5")` reads
one (an input where it was not driven). It takes each pin of the board's
gpio row for the process at its first use, under `pins` alone (no
`lease:gpio`), and its close gives them back, left safe.

A `net` handle is one port of the radio link other consoles hear
(`docs/netplay_v1.md`, Ports), the way a socket is: any process opens it,
whatever runs in front, and each port's messages reach only its holder.
In Python too the verbs are `moybyte.dev_open` and its kin, `dev_read(h)`
answering bytes and a refusal raising OSError.
`dev_open("net", "port=7")` takes port 7 (1 to 65535, one holder a
port), `dev_write` sends
one message of at most 240 bytes to every console in range on that port,
and `dev_read` takes the messages heard on it as records: the sender's MAC
(6 bytes), the port and the length (2 bytes each), then the bytes. Radio
input is untrusted, so the sender is in every record for the program to
judge; `"from=match"` narrows a port to the live match's peer and hears
nothing outside a match. A port keeps four messages unread (`dev_get(h,
"drops")` counts what it dropped while full); a process holds four ports and
the console eight, FULL past either. A port's sends are budgeted so they
cannot crowd a match's inputs off the air (`docs/netplay_v1.md`, Ports): a
write past the budget is BUSY and sends nothing, and `"sent"` and
`"refused"` count both. The radio stays up while any port is
open, and a match's inputs never reach a port. A port opens taking players:
`dev_set(h, "gather=0")` says its game takes no more (a game under way) and
`"gather=1"` that it takes them again (its lobby), and `dev_get(h, "gather")`
reads it. While a port takes players its console looks, in short glances
off its channel, for consoles another Wi-Fi network holds on another
channel (`docs/netplay_v1.md`, Three consoles or more); a game under way
glances no more, so a port says `gather=0` the moment its game starts.

Each name needs what Python's needs: `lease:<row>` (`lease:gpio` for
anything on the pins: a pin, a PWM, an ADC, an I²C bus), `http`, `lora`,
`mic`, `ble`, `usb`, `midi`, `camera`, `media` (or `media:url`), `leds`,
`pins`, `multiplayer` (`net`). One holder a lease or a device, whatever the tiers: a
resource a Python program's object holds is BUSY to a handle and the
reverse (`-11` to a compiled app, `EBUSY` to a native or WASI program), and
a process opens a radio, the microphone, the USB host, the camera, the
media service, the LEDs or its pins once. A refused permission is
DENIED (`EACCES`), a name, key or value the console does not take BAD
(`EINVAL`), a handle not open, or a radio verb that needs a connection or a
join, ABSENT (`ENOENT`), a buffer that cannot hold one record FULL
(`ERANGE`).

**A status item** (owner, 2026-11-09, on #246). A compiled program, and a
Lua program (an app or a service), puts an
item in the bar as a Python program does (§6), but it never draws there: its
item is an icon in a state, and its menu is a panel of rows it describes,
which the shell draws (in the item's menu on the desk, in its card of the
control centre on a handheld). `status_show(icon, state, order)` answers
the item's handle (FULL, `ERANGE`, while the bar holds its four), `icon`
a name of the console's icon set and `state` `MOY_STATUS_ON` (0, the
accent), `MOY_STATUS_PAUSED` (1) or `MOY_STATUS_ERROR` (2, the bar's own ink: a
failure is never the danger ink, `docs/os_voice_v1.md` §5);
`status_state(h, state)` changes it, `status_remove(h)` takes it out, and
the process's end takes out what it left. `status_panel(h, rows)`
describes the panel, one row a line, eight at most:

```
text <label>[TAB<value>]               a row that shows, no stop
button <id> <label>                    a row that acts
toggle <id> <label> <0|1>              a two-state row
slider <id> <label> <min> <max> <v>    a value from min to max
```

An id is the program's own word, at most 16 bytes; a label runs to the
numbers that end its line. A text row's value stands beside its label in
the desk's menu, and on a line of its own under it in a handheld's control
centre (`runtime/system/cc_ui.py`). A press, a toggle's change or a slider's step
reaches the program as the system's message `moybyte.status`,
`[item, id, value]` (a button's value 1), which it hears without asking:
its first panel listens on the name for it, one of the eight names a
process listens on (`MOY_EVQ_LISTEN`). A row keeps the value it moved to
until the program describes the panel again, as it does whenever what the
rows say changes. An item with no panel, or an empty description, has no
menu: a tap on it opens the app (its run comes to the front, or its cart
opens). A description no kind reads is BAD (`EINVAL`), a handle not the
process's ABSENT (`ENOENT`). In Lua, `moybyte.status_show(icon[, state[,
order]])`, `status_state`, `status_panel(h[, rows])` and `status_remove`
answer the handle or 0, a refusal nil and its name (`"FULL"`, `"BAD"`,
`"ABSENT"`), and the press is `moybyte.on("moybyte.status", fn)`'s
`fn(from, item, id, value)`, `from` being `"system"`.
`runtime/system/status_items.py` is the authority (`parse`, `Panel`).

**A command** (`"type": "command"`) is a program the terminal runs by
its id's name (`local.hello` is `hello`): in Python its `main(argv)`, with
`print` and `input` on the session's streams, answering the exit code; in
wasm a WASI program's `_start`; in C an ELF module's `main`
(`runtime/shell/sh_door.py`, `docs/os_2026-11/system.md` §1).

**A WASI program** (a command or a service) is any program wasi-sdk, Rust's
`wasm32-wasip1` or Zig builds: files under its permissions, clocks, args, env,
stdio; it imports `moybyte.os` for its messages (`send`, `on`), its
notifications, badges and log lines (`notify`, `award`, `progress`, `log`),
its wakes (`every`, `after`, `at`, `cancel`, §9), the front's calls
(`open_with`, `share`, `pick`, `nav_open_app`) and a picked item's
(`item_read`, `item_write`), its prefs and the clipboard (`prefs_get`,
`prefs_set`, `prefs_clear`, `clipboard_put_text`, `clipboard_text`,
`clipboard_kind`, `clipboard_seq`), the files role's documents
(`files_list` to `files_new_name`), its leases and devices by handle
(`dev_open` to `dev_get`, above) and its status item (`status_show` to
`status_remove`, above), and `sdk/include/moybyte/os.h` declares
each under its C name, `moy_notify`, `moy_prefs_get` and the rest. A console call waits for
the console's answer: a service's at the scheduler's next poll, a
foreground command's at its job's next step; a background command's answers
AGAIN after 5 s, its door serving nothing while it runs. The files, nav,
prefs, clipboard, device and item rows, and `share`, are the role table's
for a grant its start makes, over the roles its granted permissions name
(`runtime/system/sched_compiled.py`, `compiled_run`), as a C program's are: a
permission it lacks answers ACCES and a buffer too small RANGE. The files
rows reach the store's documents in the folder its `files` permission
names, the folder its WASI files (§5) are rooted at. A WASI program has no
window: its pick reaches it as the message `moy_open` (handle, mime, mode,
name) on its event descriptor, which it listens on, as a C program's does
(below), and the handle is its own process's.

**A C program** is an ELF module built against the OS function table by
`tools/elf_cart.py` with the SDK (`sdk/README.md`): a command's
`main(argc, argv)`, or a service's loop. Its manifest names its chips
(`"native": ["esp32s3", "esp32p4"]`) and asks for `full_access`;
`native/moy_elf/README.md` is the tier and `tests/fixtures/elf/elf_app.moy`
calls the app rows. `moy_pick(mime, mode)` puts the console's picker up for
it as a compiled app's `pick` does (a command holds no `front` unless it asks,
so its pick waits as a notification); the item picked reaches it as the
message `moy_open` on its event descriptor, which it listens on with
`moy_on`: its arguments the handle, the type, the mode and the name (a
cancelled pick's handle 0), the handle what `moy_item_read(h, buf, cap)` and
`moy_item_write(h, data, len)` take until the process ends
(`runtime/system/moybyte.py`, `hand_item`, which hands an item to any
process that is not the app on screen). Its leases and devices are
`moy_dev_open` to `moy_dev_get` (above), each under the `lease:<row>` or
device permission its manifest asks beside `full_access`, and its status
item `moy_status_show` to `moy_status_remove` (above).

## 11. Lifecycle

A UI tree app (§3) declares at its top level, its `opened` hook runs as it
opens, and the engine runs its frames. A game, and an app on the immediate
API, has `_init()` once, then `_update(dt)` and `_draw()` (a game's three, in
`docs/moy_cart_api.md`) and `_layout(w, h, fs)` where it is responsive
(§3). `quit()` leaves. Several apps run at once: an app the user minimises, or
that a full-screen window or a page of the console's covers, keeps its `_update` every frame with no
`_draw` (a player, a download), hearing
`_minimise()` going in and `_restore()` coming out; a minimised game is
paused (`docs/os_2026-11/processes.md` §1). An app opened again while
its window is open comes forward as it was. Closing the app ends its
process, its sound and its wakes.

**On a handheld, going home ends an app's run** (owner, 2026-12-09): Home,
the bar's back and the home key end it, as closing does, and only services
run on in the background. An app stays alive there only by the user's
explicit Minimise (the system menu's, which the console key opens over an
app; a game's is its pause card's), or by switching away from it in the task
manager or the screens; it then runs minimised as above and comes back as it
was. So an app's state (`ui.state`, its module's names) lasts while its run
does: what it should remember across home, it saves itself, in `prefs` or
its files (§5).

**Three strikes (#160).** An exception opens the stop card, whose See why
opens your code at the line. What the Player cannot catch (a hang, an
out-of-memory, a native fault) is caught by the crash guard
(`runtime/shell/crash_guard.py`): it marks the app before its code runs and
clears the mark after three painted frames; three opens that never healed
and the console stops running it, the next tap landing on the stop card. The
cart stays on Make, where editing it is how it gets fixed. It arms for
`type: "app"` carts only.

## 12. Debugging

- **The OS log** (`native/moy_kernel/moy_log.h`): every start, exit, crash
  (a Python traceback, a Lua or wasm panel), strike, refusal and service
  line, under its process id. Read it in Settings → About → System log, with
  the terminal's `log`, or over the dev channel's `log [level] [+seq] [name]`
  word (`tools/board.py tdeck tail 3 --send "log err"`). A Python app writes
  to it with `logging`; a cart's `print` draws on the screen, and a service's
  goes to the log.
- **A crash** shows its stop card's See why; a background app's crash posts
  a notification, and the task manager's row offers its details.
- **Services**: `service status` in the terminal, or on a board
  `tools/board.py p4 sh "service status"`.
- **On a board**: `tools/board.py <board> state`, `shot`, `py "..."` (an
  expression against the live console) and `tail`; the `on-glass` skill.
- **On the host**: the console is the same code; `tests/test_app_examples.py`
  drives an app with keys and a service with messages through
  `tests/ws_helpers.py`'s `build_ws`, the way to pin an app's behaviour.

## 13. Shipped apps: the console's own

Everything above is a USER app: a cart, editable on Make. A SHIPPED app
(Settings, Files, Paint, the Handbook) is a Layer class
in `runtime/`, frozen into the firmware and registered from a manifest; only
the console's own apps take this path. **Files** (`runtime/apps/files_app.py`,
`system_carts/moybyte.files.moy`) is the reference: its screen is a
`uitree` page, and `uitree_app.app_layer(id, title, build)` makes
the Layer class below from it, which its manifest's `entry` names. Calc
(`system_carts/moybyte.calc.moy`) is a built-in app cart instead, the
same page as a cart's `build` with its window floor in `ui.app(min=)`: it
runs from the store's code area like any installed app (#320), and keeps
the `calc` marker so an older console still opens the Calc it froze.

**The two files.** An identity cart, `system_carts/moybyte.<slug>.moy`,
gives the app its tile, title and re-seed, and its manifest declares the
app. A built-in is known by where it came from: a folder the firmware's seed
wrote (`moy_store_base.builtin_name`, against the roster the seed records
for its store, `seeded`). Only the seed writes the built-ins' namespace,
and the console's own release index, which publishes the seed carts but
the test fixtures as its official carts, those no store is seeded with
(`seed: false`) among them (a carts index naming a `moybyte.` folder or id is refused
unless it is that index with its signature verified,
`.claude/rules/carts.md`; a cart made under an author of that name is made as
`local.`'s), and an id of that namespace
names a cart only in its own folder (any other id, only where no folder is
named for it, §2), so a cart that copies a built-in's
manifest, its id, title, marker and `"system": true` (which only
`tools/gen_device_carts.py` reads, to pick the seed carts), is an ordinary
user cart with its own grant key (`tests/test_user_apps.py`):

```json
"moybyte": { "app": { "id": "myapp", "entry": "myapp_app:MyAppLayer",
                      "order": 80, "needs": ["surface", "theme", "damage"],
                      "marker": "myapp", "min_size": [200, 120] } }
```

then `python tools/gen_device_carts.py --app-decls` regenerates the frozen
copy (`runtime/shell/app_decls.py`, whose header names every key). The
declaration is what a boot reads: the console registers each app from it
(`app_slot.AppSlot`) and imports the app's module, makes its context
with the roles `needs` names (under `prefs_ns`, else its id) and constructs
it when the app first runs, so a boot holds no app. Once nothing shows it
(off the back-stack, not parked, not the return an app jump noted) and it
holds no work, the frame after the back-stack shortened puts it back to its
slot and, on a board and in the browser, takes the modules its build imported
out of `sys.modules` (`Spine.release_closed`): its next open builds it again. It claims the identity
cart by its title, the `marker` permission and its folder; its window title
is `name`, else the cart's title; `min_size` is its resize floor; a
`service` (`"module:Class"`) is built at boot over the app's context and
handed to the app as its constructor's third argument (Paint's
`ArtworkService`, the console's `ws.artwork`); an app with one stays built
once built, put away (`Layer.put_away`) where another is put back to its
slot, and reset in place at its next open. The Layer:

```python
class MyAppLayer(AppLayer):      # from layers import AppLayer
    id = "myapp"          # process kind: router, back-stack, window key
    domain = "system"     # draws on the responsive system canvas
    TITLE = "MY APP"      # the windowed WM's title strip: the declaration's `name`

    def __init__(self, ctx, names): ...   # ctx: its AppContext
    def open(self): ...           # (re)enter on every launch
    def relayout(self, w, h, fs): ...
    def close(self): ...          # optional: it is leaving the screen
    def draw(self, dt): ...
    def handle_input(self, i): ...
    def handle_pointer(self, px, py, click): ...
```

That is the whole list: the console registers it from the declaration
(`app_slot.AppSlot`, built at its first run by `ws.spine.built`), and the launcher's claim, the router, the back-stack,
the window and its chip, the resize floor (`min_size`), text mode (what its page has focused) and the exitable
bar all follow; a new `runtime/`
module reaches every board unless a `board.toml` denies it (#161). The shell's
own two, Settings and the task manager, register through the same call with
no cart as their identity: they join the router, the app table and
`ws.app(id)`, not the launcher's claims, and what the frame asks of them is the
`Layer` protocol's (`moved`, `leave`, ...), never their id.
`tests/test_app_registry.py` fails a hand-written app name anywhere else, and
`tests/test_app_api.py` holds the registry's set, and Calc's as a cart.

**The AppContext** (`runtime/shell/app_context.py`) carries only the roles
a declaration's `needs` names (a shell surface's, its class's `NEEDS`):

[The roles](api_reference.md#the-roles-of-a-shipped-app), each with its verbs,
are in the reference.

Every context holds a grant, a row of `native/moy_app`'s grant table keyed by
the app's id, and every role is that module's role object over it: a C row
reads the kernel's state, a shell row checks the grant and calls the server
the console registers for the role (`runtime/shell/shell_servers.py`).
`notify`'s rows are the achievements process's (`runtime/system/achievements.py`).
A user app's globals (§6) are a filter over the same contexts
(`make_system_api`, `runtime/shell/system_api.py`). Four rules hold:

- **`needs` is a filter.** Reaching an undeclared role raises;
  `tests/test_app_context.py` fails a role named and not declared, and one
  declared and not named.
- **Roles expose methods, never properties**: a descriptor was measured far
  dearer than a plain call on the P4 (`docs/history/ui_refactor_2026-08.md`
  §2.4), and a test asserts there is none.
- **Hoist.** Bind the roles used every frame once in `__init__` and read the
  live values once at the top of `draw()`; `tests/test_roles.py` budgets it.
- **Storage answers `(value, err)` and never raises**; `begin()`/`end()`
  bracket a session for readiness and hold no gate.

No role hands out the console: `tests/test_app_context.py` fails an app
module that names the Workstation.

**What it draws with.** Its UI tree page (§3; `uitree_app.app_layer`, as
Files' above), into the frame its host, `ctx.ui` (`ui_host.AppHost`),
begins, with `UI = True`; its handlers hand the host the input (`keys`,
`point`). The engine under it, `runtime/toolkit/ui_draw.py`, is the
chrome's.

**The bar contract is the router's** (`runtime/shell/console.py`, `_app_bar_route`):
it paints the strip after `draw()` and routes a tap in its band before
`handle_pointer()`, so an app lays out in its content rect
(`layout_base.content_of`) and never draws a bar. The optional hooks:

- `close()`: leaving the screen, by any route. Change-gated and cheap: a
  write costs more than a frame (#154).
- `unsaved()`: whether an edit waits for its save (the browser console asks
  before its tab closes over one).
- `keep()`: the console restarts or its screen goes out: write what is
  unsaved and stay open, False when the storage refused it. The console then
  names the app and asks, or says so on waking (`Workstation.go_away`).
- `holds_work()`: True while it has work that outlives its screen (Music's
  stream, a host Terminal's session): a closed app holding none is let go.
  `release()`: it is let go, so what outside it refers back to it drops it.
- `commit()`: just before the bar's back or the window's X, for an app that
  persists on an idle debounce (#111).
- `back()`: one page back, answering True, or False on the first page, when
  the host leaves the app; the AppHost's step (a field's edit, a popover)
  comes first.
- `idle_step()` while `idle_owed`: work that must not land in a draw (a
  file read, a decode), run once on a frame with nothing to paint.
- `page_title()`: the open page's name, after the back chevron or as the
  window's title.
- `glass` (true while it holds the whole glass: no strip, its own back),
  `leave_asked` (its own way out, taken as the bar's back), `BACK_MINIMISES`
  (a back on the first page minimises on the desk), `typing()` (True
  where the app types outside a `ui.field`, as the Terminal does; by
  default a field whose edit is open on its `ctx.ui` page),
  `DESK_TILE` (False: off the desk's column; an app no cart in the store
  carries is off it too, as on the home). `layers.AppLayer` defaults
  each; the console asks them through its input policy and nowhere else.

**Between apps.** `ctx.nav.open_app(id)` opens another app by its registered
id (a build without it degrades to a status line); the Files router's verbs
are `nav.projects()`, `nav.edit(cart, tab)`, `nav.open_text(name, kind,
mode)` and `nav.open_image(name, kind, cart)`, each "open that, pointed
here". `projects()` is on `nav`, not `ctx.carts`: a list of places to go is
navigation, not the right to author carts.

**Opened on a page by the console.** The Handbook
(`runtime/apps/handbook_app.py`, `system_carts/moybyte.handbook.moy`) is
opened by the Editor rather than by another app: its Layer's `show(page,
deep, back)` and `lookup(word)` are what the Editor's Help and F1 call
(`EditorApp.help`). Opened so on a handheld, Back past the page runs the
`back` the Editor handed it (`Layer.leave`), landing on the tab it left; on
the desk the Editor docks the app's window beside its panes
(`EditorDesk.open_book`, over `WindowedWM.dock`), a window docked so drawing
no frame and no strip. Its pages are generated at build time
(`tools/handbook_build.py`) from `docs/api_reference.md` and `docs/handbook/`,
the console's pictures on Start here with them (`tools/handbook_pictures.py`).

## Non-goals

- Several instances of one app.
- IPC beyond messages (§8) and "open that, pointed here" (§5).
