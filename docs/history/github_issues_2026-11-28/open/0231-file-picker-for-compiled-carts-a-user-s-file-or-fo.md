# #231 — File picker for compiled carts: a user's file or folder, read or read-write, granted by the console

- **State:** OPEN
- **Labels:** maturity:spec, area:carts, build:device
- **Author:** nikola-j
- **Created:** 2026-10-03
- **Updated:** 2026-11-11
- **URL:** https://github.com/moybyte-org/moybyte/issues/231

## Description

A compiled cart reaches the user's own files (ROMs, books, music, documents) through a picker the console shows. The picker and the shared folders landed. What remains is a folder the user chooses, with its grant remembered and revocable, the spec side, and the first cart that needs it (an emulator).

**Landed:** the files model and picker (bd4d890a9): `moybyte.pick(mime, mode)` for one file at a time and `files:<folder>` grants over the shared folders, with WASI and ELF rows (540f6db1f, d01da6e5a). The pick is asynchronous (it reaches the app as `moy_open(h)`) and writes back with mode `"rw"`.

**Decision (owner, 2026-10-03):** the spec does not dictate where user files live: no `roms/<system>` layout, no named libraries. A console keeps its usual convention (a board's `sdcard/roms/nes`, a browser's own pickers) and the user chooses what a cart may touch. User files are deliberately not kept in a cart's own writable folders, which are removed with the cart (moy-spec 0.4's `"writable"` files): uninstalling an emulator must never take the ROMs or their saves with it.

**What's left:**
- [ ] **Folder picks.** The cart asks for a file, a folder or either; the console may grant less (a phone browser can pick files but not folders) and the result says what was granted. A folder fits an emulator: the user picks it once, the cart lists it and draws its own ROM grid. Today `pick` returns one item of a mime type, and `files:<folder>` names only the four fixed shared folders.
- [ ] **Read or read-write, shown in the prompt** ("... wants to read and write roms/nes"). Read-write lets an emulator write `game.sav` beside `game.nes` with the same atomic whole-file `write` / `erase` a cart's own files have, so saves stay the user's and another emulator can use them. A console that cannot write back to the user's storage keeps the writes in its own, and the cart cannot tell.
- [ ] **Remembered, revocable grants.** A pick lasts until the user revokes it in Settings; the cart can list its grants (`grants()`) and drop one (`forget(handle)`), so it opens the library at launch without asking again. The console runs none of the cart's hooks while its picker is up.
- [ ] **Handles are path prefixes** for the verbs a compiled cart already has: `read("@3/mario.nes")`, `list("@3/")`, and `write("@3/mario.sav")` on a read-write grant. A console with no picker answers `pick` as unsupported and the cart says so.
- [ ] **moy-spec:** a SPEC.md section 16 subsection and the import rows (SPEC.md has none for a picker today); the desktop player (an OS dialog) and the browser player (`<input type=file>`, and `showDirectoryPicker` where the browser has it); conformance with a scripted picker.
- [ ] **moybyte, per tier:** boards: a picker over the SD card and store, grants kept per cart and revocable in Settings; the browser console: the browser's pickers, with grants and written files in OPFS; the host simulator.
- [ ] **The driving cart:** e.g. a NES emulator in the carts repository, reading a picked ROM folder and writing `.sav` files beside the ROMs. The first cart that needs it confirms the design above before the spec freezes it.

**Done when:**
- A compiled cart picks a folder on a board and in the browser, lists and reads it, writes a save beside a ROM on a read-write grant, and finds its grant again after a reboot or reload without asking.
- A console that can only pick files is handled by the same cart.
- Revoking a grant in Settings removes the cart's access, and removing the cart leaves the user's files and saves untouched.

## Comments (1)

### nikola-j — 2026-10-03

0.4's writable files landed: moy-spec §16.12 (`db62230`), moybyte's compiled carts keeping files — writable paths, write, erase, list, on every tier (`79f804b8`). The picker's handles will reuse `read`/`list`/`write` on top of that.
