# #277 — Shell: moyterm's commands in Moybyte — text tools as C built-ins, network as service faces, hardware over leases

- **State:** OPEN
- **Labels:** maturity:spec, area:hardware, area:tooling
- **Author:** nikola-j
- **Created:** 2026-11-24
- **Updated:** 2026-11-26
- **URL:** https://github.com/moybyte-org/moybyte/issues/277

## Description

**Relates to:** PR #274 (the shell from moyterm), #41 (the Zeros), #276 (C3 memory).

moyterm, the kernel-and-terminal spin-off on a bare ESP32-C3, has more commands than the console's shell. This issue says where each group goes in Moybyte, so each can come over as its own PR.

## The rule

`docs/os_2026-11/system.md` ("Built-ins are views of OS services" and "The line between C and the console", owner 2026-11-05) says the terminal is mostly C. Each built-in is one face of one OS service, never a second copy. The core commands are C built-ins over the kernel's tables. A command for a Python-side service calls it through the C-owned role table (the ROLE door, `native/moy_app`). A device command is served in C over its driver and lease.

So a C command:

- works while the Python VM is stopped (the recovery console, the serial face);
- costs no Python heap, which matters most on the C3 (#276);
- runs in the browser console's shell build too.

## The groups

### 1. Text tools: C built-ins (`native/moy_sh/`)

`sort`, `uniq`, `cut`, `tr`, `xxd`, `find`, `du`, `md5sum`, `sha256sum`, `tee`.

- They go beside `head`, `tail` and `grep` (PR #274), and stream line by line where they can, as those do.
- `sort` needs its input in memory. Bound it by the session arena and say `out of memory` past it, as the text apps now do.
- `md5sum` and `sha256sum` use the mbedTLS the image already carries, never a second hash implementation.
- `du` and `find` walk the store through `native/moy_store/moy_fs.h`, like the file commands.
- Tests go in `tests/moy_sh/serial/`, one `.sh` per command, in the style of `app_vi.sh`.
- `help`'s listing and `pkg.SHELL_NAMES` gain each name. The Terminal goldens that show `help` move with them.

This group is the best first PR: it has no service behind it and no lease.

### 2. Network: faces of the services that exist

`wifi`, `ifconfig`, `ping`, `nslookup`, `hostname`, `uptime`.

- `uptime` and `hostname` are one-liners over the kernel: C built-ins.
- `ifconfig`, `ping` and `nslookup` read the kernel's WiFi link and lwIP, the same state the console's Settings and `neofetch` read. They are served in C.
- `wifi` reaches the saved networks and the join flow. Those are the console's, so `wifi` crosses the ROLE door to the Python service that Settings uses. With the VM stopped it answers "needs the console".
- Never a second WiFi implementation, and never a second store of saved networks.

### 3. Hardware: C, over the lease system

moyterm's `gpio`, `adc`, `pwm`, `i2cdetect`, `i2cget`, `i2cset`, `sensor`.

- Every pin of a board is one row in its `board.toml`: `os`, `class`, `lease`, `never` or `unused` (`docs/os_2026-11/hardware.md` §1). A command never touches a pin directly. It takes a **lease**, as `mic`, `lora` and `ble` do in C (`native/moy_sh/moy_sh_board.c`'s `C_ROLES`), and a board refuses a pin it does not lease out. Raw pin access would let a typo drive a display's or a flash chip's pins.
- `system.md` names these commands `pins`, `i2c` and `uart`. moyterm's names can be accepted as aliases, but there is one implementation per service.
- The I2C bus a board shares with its own peripherals (a touch controller, a keyboard) is the OS's. `i2cdetect` lists only the devices a lease allows.

### 4. The USB shell on the Zero (owner, 2026-11-24: wanted)

moyterm's shell over the Zero's USB, so you can plug the board into a PC and get a terminal.

- **It is never on at boot. It is turned on by command** (for example `usb shell on` and `usb shell off`, a face of the `usb` role that exists today). That USB port is also the board's dev channel and flashing port: `tools/board.py` speaks a line protocol on it (`runtime/boot/dev_channel.py`), and a shell answering there would collide with it.
- It hosts the shell the same way the serial face does (`native/moy_sh/`), with one implementation and another face. It is not a second shell.
- When the shell is turned off, or the cable is pulled, the port goes back to the dev channel.
- Tests: a host test of the switch, and that the dev channel's words are refused while the shell holds the port.

### Already in Moybyte: do not port

`cron`, `at`, `service` and `python` are commands today (`runtime/shell/sh_roles.py`).

## Per PR

- One group, or one part of a group, per PR, based on current `dev` (the PR template's checklist).
- The memory a command takes on the C3 is measured on the C3 under an SSH session and posted here or on #276.

## Comments (5)

### jovan-vuceljic — 2026-11-24

I'm taking group 1, the text tools as C built-ins (`sort uniq cut tr xxd find du md5sum sha256sum tee`), as laid out here: streaming where possible, `sort` bounded by the session's memory, the hashes over the image's mbedTLS, and `find`/`du` through the store. It'll come as its own PR on top of dev.

### nikola-j — 2026-11-24

Thanks! Keep in mind we will merge your last three commits and the C3's RAM improvements with it soon (if preflight goes well) so please base it on that dev. 


<img width="1175" height="250" alt="image" src="https://github.com/user-attachments/assets/79e2bd0f-2a86-4c5e-ba1e-11cc7bdb0088" />

### jovan-vuceljic — 2026-11-24

Thanks! #286 (the text tools) is already on that dev: it includes land3, with `c3ram` and #274's last three commits, and its CI is green. The editor's block buffer for #276 will be based on the same dev.

### jovan-vuceljic — 2026-11-26

I'm taking group 2, the network commands (`wifi`, `ifconfig`, `ping`, `nslookup`, `hostname`, `uptime`), as laid out here:

- `uptime` and `hostname` as C built-ins over the kernel.
- `ifconfig`, `ping` and `nslookup` in C, over the kernel's WiFi link and lwIP: the same state Settings and `neofetch` read. While they run they hold the radio as a network consumer does, and let it go on every way out.
- `wifi` crosses the ROLE door to the WiFi service Settings uses. With the VM stopped it says "needs the console". On a Zero it uses the store host's saved networks. There is no second WiFi implementation and no second store of networks.

It'll come as its own PR on current dev. The memory each command takes will be measured on the C3 under an SSH session and posted here.

### nikola-j — 2026-11-26

#334 landed on dev (97759a7e6): a Zero now says plainly which commands it doesn't serve, and SSH says why it can't open a shell while the browser's Terminal holds it. The commands themselves are still this issue's work.
