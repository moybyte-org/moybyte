# The API review (#414), 2026-12-25

Every name a cart or an app can be written against, with one mark each. The
review covers moy-spec's verbs at format level 5 and the console's tables at
API level 22 (`tools/api_level.py`): the game verbs Moybyte adds, the event
world, the manifest's Moybyte fields, the OS calls and the UI tree.

| mark | means |
|---|---|
| keep | stable. It changes only by addition, by a rename that leaves the old name an alias, or by a retirement |
| rename | keep under the new name given. The new name comes at a level, and the old one stays an alias the docs mark retired |
| drop | retire at a level: the docs stop teaching it, carts that use it keep working, and it is removed only at a declared break |
| preview | may change between levels. A cart that uses it may need an edit |

A rename and a drop are the owner's to decide. The row carries the owner's
date once decided; with none, it is this review's proposal and the name stands
as it is. The marks of 2026-12-20 (#414, #461) are the owner's: the classic
actor verbs and `draw_scene` stay unchanged, and the event world is a preview.

A mark was given on three questions: who uses the name (the seed carts,
moybyte-org/carts, the SDK, the documents), whether Python, Lua and a compiled
cart agree on its name, arguments and answer, and whether somebody new would
guess it. `tests/test_api_review.py` holds this page to the tables: a new name
fails until it has a mark here, and a pattern (`files.encode_*`) may only be a
preview, so nothing becomes stable by being new.

Whether the fronts agree is run, not read: `tests/test_verb_fronts.py` (the
game verbs: answers, pixels and sound), `tests/test_every_row.py` (the OS
calls), `tests/test_uitree_contract.py` (the UI tree), and
`tests/test_world2d_compiled.py` (the event world).

## moy-spec's verbs

SPEC.md §6 to §9. Lua and a compiled cart have them all but `menuitem`, which
takes a function and so is no wasm import; Python has them all.

| entries | mark | why |
|---|---|---|
| `cls` `background` `view` `pix` `line` `rect` `rectb` `circ` `circb` `oval` `ovalb` `tri` `trib` `tline` `print` `camera` `clip` `pal` `palt` `fillp` | keep | |
| `make_layer` `draw_layer` | keep | |
| `spr` `sspr` `sget` `sset` `fget` `fset` `map` `mget` `mset` | keep | |
| `btn` `btnp` `players` `touch` `key` `keyp` `textmode` | keep | |
| `sfx` `beep` `music` `music_stop` `sound_stop` `volume` | keep | |
| `time` `pmem` `cfg` `rnd` `srand` `flr` `quit` `menuitem` `W` `H` | keep | |
| `read` `write` `erase` | keep | |
| `list` | rename to `list_files` | Python's name for it, where `list` is the language's own. One name on every front, and it says what is listed |

## Moybyte's game verbs

`docs/moy_cart_api.md`. A verb named above has its mark there.

| entries | mark | why |
|---|---|---|
| `col` `image` `list_files` `pin_read` `pin_write` | keep | |
| `scene` `load_scene` `actors` `touching` `move_actor` `move_actor_to` `remove_actor` `add_actor` `draw_scene` | keep | the owner's, 2026-12-20: published block carts call them |
| `Image` | preview | Python's alone, and no cart makes one: `image()` is the way in. `image(rows, mapping)`, a picture from text, is Python's alone too |
| `net` `on_net` | drop | They send a game's state, which `docs/netplay_v1.md` rules out: a match sends buttons. `players()` with `moybyte.lobby()` is the way to a second player, and `dev_open("net")` the way to talk to other programs. No cart calls them |
| `wifi` | drop | Python's older door. `moybyte.http` is every front's, and a Lua or compiled cart is refused this one |
| `moybyte.scenes` `moybyte.images` `moybyte.prefs` | keep | the extensions a compiled cart imports the scenes, pictures and settings from, every row of each |

Arguments that part from their verb's mark:

| entries | mark | why |
|---|---|---|
| `print(scale=)` | drop | It is taken and ignored, in Python alone, so a call reads as if it scaled |
| `pmem(i, v)`'s answer | drop | Python answers the value written; Lua and a compiled cart answer nothing, and no document says it |

## The event world

`docs/moy_cart_api.md`, "The event world". All of it is a preview: the verbs
`on`, `spawn`, `send`, `stage` and `world`, the `world` table's, the kinds'
props, the actors' fields, the events, the manifest's settings and the
compiled imports. Two names are worth changing while it is one:

| entries | mark | why |
|---|---|---|
| `world.later` | rename to `world.after` | `moybyte.after` and `ui.after` are the same thing on the clock |
| `world.within(a, r, kind)` | rename to `world.within(a, kind, r)` | `world.nearest(a, kind, r)` beside it takes the kind first |

## The manifest

The fields under `"moybyte"` (`docs/app_api_v1.md` §2), and `format`, which is
moy-spec's and is kept.

| entries | mark | why |
|---|---|---|
| `type` `api` `permissions` `required` `handles` `receives` `achievements` `config` `edit` `assets` `entries` `animates` `native` `wasi` `editor` `junior` `service_kib` `targets` `read_only` | keep | |
| `world` | preview | the event world's |
| `modules` `modules.heap` `modules.match` `modules.memory` `modules.native` `modules.types` `modules.wasm` | preview | One cart's, Retro's, and it has grown with each kind of module |
| `audio_ring` | preview | a tuning number the console may come to choose itself |
| `glass` `pictures` | preview | a wallpaper's, and the shipped ones do not use them |
| `system` `order` `app` `fixture` `seed` `graduated` | preview | not an author's: the seed carts' own, and what the Editor writes |

## The OS calls

`native/os_calls.json`. The first group is a native cart's libc and screen.

| entries | mark | why |
|---|---|---|
| `open` `close` `read` `write` `lseek` `stat` `fstat` `isatty` `unlink` `mkdir` `rmdir` `rename` `opendir` `readdir` `closedir` `getcwd` `getenv` `exit` `_exit` `__errno` `time` `clock_gettime` `gettimeofday` `nanosleep` `usleep` `sleep` | keep | POSIX's |
| `pthread_create` `pthread_join` `pthread_detach` `pthread_self` `pthread_exit` `pthread_mutex_init` `pthread_mutex_destroy` `pthread_mutex_lock` `pthread_mutex_trylock` `pthread_mutex_unlock` `mmap` `munmap` | keep | POSIX's |
| `socket` `bind` `listen` `accept` `connect` `send` `recv` `sendto` `recvfrom` `shutdown` `setsockopt` `getsockopt` `getsockname` `getpeername` `getaddrinfo` `freeaddrinfo` `poll` `select` `fcntl` | keep | POSIX's |
| `moy_term_size` `moy_code_publish` `moy_screen` `moy_present` `moy_present_lut` `moy_present_size` `moy_ui_pull` `moy_ui_font_pull` `moy_ui_tell` | keep | |
| `moy_game_data` `moy_game_sound` `moy_game_sfx` `moy_game_snd` `moy_game_pmem` `moy_game_read` `moy_game_write` `moy_game_erase` `moy_game_list` | keep | |
| `moy_timer_every` `moy_timer_cancel` `moy_events` | drop | retired before this review; the rows keep their places in the native table |
| `pins` `console` | keep | |
| `net` `wifi` | drop | as the game verbs of the same names |

The roles, which an app reaches under its permissions:

| entries | mark | why |
|---|---|---|
| `files.ready` `files.list` `files.load` `files.save` `files.delete` `files.duplicate` `files.rename` `files.new_name` `files.restore` `files.readable` `files.count` | keep | |
| `files.begin` `files.end` `files.trash_list` `files.move` `files.empty_trash` `files.history` `files.history_ops` `files.history_commit` | preview | the shell's alone: no app's front has them |
| `files.encode_*` `files.decode_*` `files.sig` `files.stamp` `files.provenance` | preview | Python objects, the shell's |
| `prefs.get` `prefs.set` `prefs.clear` | keep | |
| `clipboard.put_text` `clipboard.text` `clipboard.kind` `clipboard.seq` | keep | |
| `nav.open_app` | keep | |
| `nav.is_system_app` `nav.projects` `nav.edit` `nav.open_image` `nav.open_text` `nav.edit_file` `nav.play` `nav.run_script` `nav.cover` `nav.cover_gen` | preview | the shell's alone |
| `theme.token` `theme.gen` `theme.light` `theme.name` `theme.variant` `theme.set` | keep | |
| `theme.set_variant` `theme.edit_file` | preview | a compiled app's alone: Python's and Lua's `set_theme` takes no light or dark |
| `theme.colors` `theme.change` `theme.choices` `theme.set_chrome_scale` `theme.name_custom` `theme.name_check` `theme.set_pointer` | preview | the shell's alone |
| `damage.*` `surface.*` `carts.*` `notify.*` `wallpaper.*` `artwork.*` `install.*` `wifi.*` `bt.*` `usb.*` | preview | the shell's roles: no permission grants one, and pinning them would pin the shell's insides |
| `uitree.*` | preview | what the compiled UI library calls. An app is written against the UI tree below, which is kept |

The `moybyte` module:

| entries | mark | why |
|---|---|---|
| `moybyte.notify` `moybyte.open_with` `moybyte.share` `moybyte.pick` `moybyte.send` `moybyte.recv` `moybyte.on` `moybyte.item_read` `moybyte.item_write` | keep | |
| `moybyte.every` `moybyte.after` `moybyte.at` `moybyte.cancel` `moybyte.log` `moybyte.name` `moybyte.clock` `moybyte.random` | keep | |
| `moybyte.award` `moybyte.progress` `moybyte.lobby` `moybyte.match_digest` | keep | |
| `moybyte.service_start` `moybyte.service_stop` `moybyte.service_running` | keep | |
| `moybyte.menuitem` | keep | a compiled cart's, whose rows are chosen by number. Its Python and Lua names: drop, for `menuitem` does more there and is guessed first |
| `moybyte.sha256` `moybyte.hmac_sha256` `moybyte.aes_gcm_seal` `moybyte.aes_gcm_open` `moybyte.aes_ctr` `moybyte.aes_ccm_seal` `moybyte.aes_ccm_open` `moybyte.x25519` `moybyte.ed25519_public` `moybyte.ed25519_sign` `moybyte.ed25519_verify` | keep | |
| `moybyte.key_make` `moybyte.key_public` `moybyte.key_shared` | keep | Python's and Lua's; a published app holds its keys by them. A compiled app has `moybyte.x25519` |
| `moybyte.http` `moybyte.mic` `moybyte.lora` `moybyte.ble` `moybyte.usb` `moybyte.midi` `moybyte.camera` `moybyte.leds` `moybyte.media` `moybyte.lease` | keep | Python's objects over the devices |
| `moybyte.dev_open` `moybyte.dev_close` `moybyte.dev_read` `moybyte.dev_write` `moybyte.dev_xfer` `moybyte.dev_set` `moybyte.dev_get` | keep | the same devices by handle, for Lua and compiled code |
| `moybyte.status_show` `moybyte.status_state` `moybyte.status_panel` `moybyte.status_remove` | preview | no Python name, and no published app uses them |

The permissions:

| entries | mark | why |
|---|---|---|
| `graphics` `input` `audio` `files` `prefs` `appearance` `launch` `clipboard` `multiplayer` `pins` `console` `notifications` `front` `autostart` `lease` `full_access` | keep | |
| `http` `mic` `lora` `ble` `usb` `midi` `camera` `media` `media:url` `leds` `alarms` | keep | |
| `network` | keep | a native cart's sockets. What it gives a Python cart is `wifi`, above |
| `editor` `calc` `terminal` `getcarts` `storybook` `myart` `artwork` `music` | preview | the shipped apps' own markers, which grant nothing |

The error codes and the event queue's codes are kept, every one.

## The UI tree

`docs/app_api_v1.md` §3, "The declarations". A kind's props have its mark, but
for those named here.

| entries | mark | why |
|---|---|---|
| `bubble` `button` `canvas` `case` `dialog` `empty` `field` `foot` `grid` `group` `info` `label` `link` `note` `page` `panel` `popover` `row` `rows` `rule` `scroll` `slider` `split` `switch` `toggle` | keep | |
| `card` `cards` `cells` `col` `hints` `item` `menu` `month` `pane` `panes` `picture` `progress` `seg` `status` `stepper` `table` `tabs` `text_editor` `text_view` `toast` `tools` | keep | |
| `lent` `slot` | preview | the shell's, refused in an app |
| `items` `page.world` `page.back` `page.rect` | preview | a game's own pages, of the event world's time |
| `action` `after` `app` `cancel` `derive` `enum` `focus` `hook` `labels` `model` `opt` `pop` `post` `push` `record` `row_of` `state` `sys` | keep | the verbs, with the page's |
| `doc` | keep | what a `text_editor` edits |
| `image` `work` `pictures` | preview | no cart of ours uses them, so nothing has tried their shape |
| `skin` | preview | a game's own pages, as above |
| `about` `colors` `fade` `text_size` | keep | the queries |
| `takes.none` `takes.row` `takes.arg` `takes.char` | keep | |
| `takes.pointer` `takes.cells` | preview | the shell's canvases use them, and no cart |
| `back` `complete` `confirm` `delete` `down` `duplicate` `goto` `left` `more` `new` `play` `redo` `rename` `right` `search` `undo` `up` | keep | an action's roles, `tools` and `menu` with the kinds of those names |
| `home` `full` `system` | preview | the shell's roles |
| `icon` `size` `min` | keep | `ui.app`'s fields, `back` with the role |
| `glass` `slots` | preview | an app without the bar, and the shell's slots |
| `current` `desk` `handheld` `input` `tall` `touch` `wide` | keep | the system values, `focus` with the verb |
| `hide` `grey` | keep | |

The findings' codes are kept, every one, and the names retired before this
review stay retired.
