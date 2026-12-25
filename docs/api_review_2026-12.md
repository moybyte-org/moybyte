# The API review (#414), 2026-12-25

Every name a cart or an app can be written against, with one mark each. The
review covers moy-spec's verbs at format level 6 and the console's tables at
API level 24 (`tools/api_level.py`): the game verbs Moybyte adds, the event
world, the manifest's Moybyte fields, the OS calls and the UI tree.

| mark | means |
|---|---|
| keep | it stays, and changes by the rule in `docs/app_api_v1.md` §2 |
| rename | the new name is given, and comes at a level |
| drop | it goes at a level |

A rename and a drop are the owner's to decide, and the row carries the date.
Decided on 2026-12-25 and done at API level 24, so in no table below:

| was | is |
|---|---|
| `list` in Lua and a compiled cart | `list_files`, Python's name for it |
| `world.later(s, fn)` | `world.after(s, fn)`, as `moybyte.after` and `ui.after` |
| `world.within(a, r, kind)` | `world.within(a, kind, r)`, as `world.nearest` |
| `net` `on_net` | gone: `players()` with `moybyte.lobby()`, and a port, `moybyte.dev_open("net", "port=7")` |
| `wifi`, Python's | gone: `moybyte.http` |
| `moybyte.menuitem` in Python and Lua | gone: `menuitem`. A compiled cart keeps it, its rows chosen by number |
| what Python's `pmem(slot, value)` answered | nothing, as in Lua and a compiled cart |
| `print`'s `scale` | in no document. Python still takes it and ignores it |

The classic actor verbs and `draw_scene` stay unchanged (owner, 2026-12-20).

A mark was given on three questions: who uses the name (the seed carts,
moybyte-org/carts, the SDK, the documents), whether Python, Lua and a compiled
cart agree on its name, arguments and answer, and whether somebody new would
guess it. `tests/test_api_review.py` holds this page to the tables: a new name
fails until it has a mark here.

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
| `read` `write` `erase` `list_files` | keep | |

## Moybyte's game verbs

`docs/moy_cart_api.md`. A verb named above has its mark there.

| entries | mark | why |
|---|---|---|
| `col` `image` `pin_read` `pin_write` | keep | |
| `scene` `load_scene` `actors` `touching` `move_actor` `move_actor_to` `remove_actor` `add_actor` `draw_scene` | keep | the owner's, 2026-12-20: published block carts call them |
| `Image` | keep | Python's alone, and no cart makes one: `image()` is the way in. `image(rows, mapping)`, a picture from text, is Python's alone too |
| `moybyte.scenes` `moybyte.images` `moybyte.prefs` | keep | the extensions a compiled cart imports the scenes, pictures and settings from, every row of each |

## The event world

`docs/moy_cart_api.md`, "The event world". All of it is kept: the verbs `on`,
`spawn`, `send`, `stage` and `world`, the `world` table's, the kinds' props,
the actors' fields, the events, the manifest's settings and the compiled
imports.

## The manifest

The fields under `"moybyte"` (`docs/app_api_v1.md` §2), and `format`, which is
moy-spec's and is kept.

| entries | mark | why |
|---|---|---|
| `type` `api` `permissions` `required` `handles` `receives` `achievements` `config` `edit` `assets` `entries` `animates` `native` `wasi` `editor` `junior` `service_kib` `targets` `read_only` | keep | |
| `world` | keep | the event world's |
| `modules` `modules.heap` `modules.match` `modules.memory` `modules.native` `modules.types` `modules.wasm` | keep | One cart's, Retro's, and it has grown with each kind of module |
| `audio_ring` | keep | a tuning number |
| `glass` `pictures` | keep | a wallpaper's, and the shipped ones do not use them |
| `system` `order` `app` `fixture` `seed` `graduated` | keep | not an author's: the seed carts' own, and what the Editor writes |

## The OS calls

`native/os_calls.json`. The first group is a native cart's libc and screen.

| entries | mark | why |
|---|---|---|
| `open` `close` `read` `write` `lseek` `stat` `fstat` `isatty` `unlink` `mkdir` `rmdir` `rename` `opendir` `readdir` `closedir` `getcwd` `getenv` `exit` `_exit` `__errno` `time` `clock_gettime` `gettimeofday` `nanosleep` `usleep` `sleep` | keep | POSIX's |
| `pthread_create` `pthread_join` `pthread_detach` `pthread_self` `pthread_exit` `pthread_mutex_init` `pthread_mutex_destroy` `pthread_mutex_lock` `pthread_mutex_trylock` `pthread_mutex_unlock` `mmap` `munmap` | keep | POSIX's |
| `socket` `bind` `listen` `accept` `connect` `send` `recv` `sendto` `recvfrom` `shutdown` `setsockopt` `getsockopt` `getsockname` `getpeername` `getaddrinfo` `freeaddrinfo` `poll` `select` `fcntl` | keep | POSIX's |
| `moy_term_size` `moy_code_publish` `moy_screen` `moy_present` `moy_present_lut` `moy_present_size` | keep | |
| `moy_game_data` `moy_game_sound` `moy_game_sfx` `moy_game_snd` `moy_game_pmem` `moy_game_read` `moy_game_write` `moy_game_erase` `moy_game_list` | keep | |
| `pins` `console` | keep | |

The roles, which an app reaches under its permissions:

| entries | mark | why |
|---|---|---|
| `files.ready` `files.list` `files.load` `files.save` `files.delete` `files.duplicate` `files.rename` `files.new_name` `files.restore` `files.readable` `files.count` | keep | |
| `files.begin` `files.end` `files.trash_list` `files.move` `files.empty_trash` `files.history` `files.history_ops` `files.history_commit` | keep | the shell's alone: no app's front has them |
| `files.encode_*` `files.decode_*` `files.sig` `files.stamp` `files.provenance` | keep | Python objects, the shell's |
| `prefs.get` `prefs.set` `prefs.clear` | keep | |
| `clipboard.put_text` `clipboard.text` `clipboard.kind` `clipboard.seq` | keep | |
| `nav.open_app` | keep | |
| `nav.is_system_app` `nav.projects` `nav.edit` `nav.open_image` `nav.open_text` `nav.edit_file` `nav.play` `nav.run_script` `nav.cover` `nav.cover_gen` | keep | the shell's alone |
| `theme.token` `theme.gen` `theme.light` `theme.name` `theme.variant` `theme.set` | keep | |
| `theme.set_variant` `theme.edit_file` | keep | a compiled app's alone: Python's and Lua's `set_theme` takes no light or dark |
| `theme.colors` `theme.change` `theme.choices` `theme.set_chrome_scale` `theme.name_custom` `theme.name_check` `theme.set_pointer` | keep | the shell's alone |
| `damage.*` `surface.*` `carts.*` `notify.*` `wallpaper.*` `artwork.*` `install.*` `wifi.*` `bt.*` `usb.*` | keep | the shell's roles: no permission grants one |
| `uitree.*` | keep | what the compiled UI library calls. An app is written against the UI tree below, which is kept |

The `moybyte` module:

| entries | mark | why |
|---|---|---|
| `moybyte.notify` `moybyte.open_with` `moybyte.share` `moybyte.pick` `moybyte.send` `moybyte.recv` `moybyte.on` `moybyte.item_read` `moybyte.item_write` | keep | |
| `moybyte.every` `moybyte.after` `moybyte.at` `moybyte.cancel` `moybyte.log` `moybyte.name` `moybyte.clock` `moybyte.random` | keep | |
| `moybyte.award` `moybyte.progress` `moybyte.lobby` `moybyte.match_digest` | keep | |
| `moybyte.service_start` `moybyte.service_stop` `moybyte.service_running` | keep | |
| `moybyte.menuitem` | keep | a compiled cart's, whose rows are chosen by number |
| `moybyte.sha256` `moybyte.hmac_sha256` `moybyte.aes_gcm_seal` `moybyte.aes_gcm_open` `moybyte.aes_ctr` `moybyte.aes_ccm_seal` `moybyte.aes_ccm_open` `moybyte.x25519` `moybyte.ed25519_public` `moybyte.ed25519_sign` `moybyte.ed25519_verify` | keep | |
| `moybyte.key_make` `moybyte.key_public` `moybyte.key_shared` | keep | Python's and Lua's; a published app holds its keys by them. A compiled app has `moybyte.x25519` |
| `moybyte.http` `moybyte.mic` `moybyte.lora` `moybyte.ble` `moybyte.usb` `moybyte.midi` `moybyte.camera` `moybyte.leds` `moybyte.media` `moybyte.lease` | keep | Python's objects over the devices |
| `moybyte.dev_open` `moybyte.dev_close` `moybyte.dev_read` `moybyte.dev_write` `moybyte.dev_xfer` `moybyte.dev_set` `moybyte.dev_get` | keep | the same devices by handle, for Lua and compiled code; Python opens a `net` port |
| `moybyte.status_show` `moybyte.status_state` `moybyte.status_panel` `moybyte.status_remove` | keep | no Python name, and no published app uses them |

The permissions:

| entries | mark | why |
|---|---|---|
| `graphics` `input` `audio` `files` `prefs` `appearance` `launch` `clipboard` `multiplayer` `pins` `console` `notifications` `front` `autostart` `lease` `full_access` | keep | |
| `http` `mic` `lora` `ble` `usb` `midi` `camera` `media` `media:url` `leds` `alarms` | keep | |
| `network` | keep | a native cart's sockets |
| `editor` `calc` `terminal` `getcarts` `storybook` `myart` `artwork` `music` | keep | the shipped apps' own markers, which grant nothing |

The error codes and the event queue's codes are kept, every one.

## The UI tree

`docs/app_api_v1.md` §3, "The declarations". A kind's props have its mark, but
for those named here.

| entries | mark | why |
|---|---|---|
| `bubble` `button` `canvas` `case` `dialog` `empty` `field` `foot` `grid` `group` `info` `label` `link` `note` `page` `panel` `popover` `row` `rows` `rule` `scroll` `slider` `split` `switch` `toggle` | keep | |
| `card` `cards` `cells` `col` `hints` `item` `menu` `month` `pane` `panes` `picture` `progress` `seg` `status` `stepper` `table` `tabs` `text_editor` `text_view` `toast` `tools` | keep | |
| `lent` `slot` | keep | the shell's, refused in an app |
| `items` `page.world` `page.back` `page.rect` | keep | a game's own pages, of the event world's time |
| `action` `after` `app` `cancel` `derive` `enum` `focus` `hook` `labels` `model` `opt` `pop` `post` `push` `record` `row_of` `state` `sys` | keep | the verbs, with the page's |
| `doc` | keep | what a `text_editor` edits |
| `image` `work` `pictures` | keep | no cart of ours uses them, so nothing has tried their shape |
| `skin` | keep | a game's own pages, as above |
| `about` `colors` `fade` `text_size` | keep | the queries |
| `takes.none` `takes.row` `takes.arg` `takes.char` | keep | |
| `takes.pointer` `takes.cells` | keep | the shell's canvases use them, and no cart |
| `back` `complete` `confirm` `delete` `down` `duplicate` `goto` `left` `more` `new` `play` `redo` `rename` `right` `search` `undo` `up` | keep | an action's roles, `tools` and `menu` with the kinds of those names |
| `home` `full` `system` | keep | the shell's roles |
| `icon` `size` `min` | keep | `ui.app`'s fields, `back` with the role |
| `glass` `slots` | keep | an app without the bar, and the shell's slots |
| `current` `desk` `handheld` `input` `tall` `touch` `wide` | keep | the system values, `focus` with the verb |
| `hide` `grey` | keep | |

The findings' codes are kept, every one, and the names retired before this
review stay retired.
