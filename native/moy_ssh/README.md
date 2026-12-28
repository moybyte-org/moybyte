# moy_ssh — the SSH server

`ssh <name>.local` into a console (`moybyte-XXXX.local` until Settings'
Name is set) (`docs/os_2026-11/system.md` §3):
Dropbear's server inside the kernel's process, its session's shell the C
`moy_sh` over the stream face the web terminal opens too
(`native/moy_tty/README.md`). How the server runs a session is `moy_ssh.h`'s
header, how the shell is reached `native/moy_tty/moy_tty.h`'s. The
console's side — when it serves, the password, the radio and the mDNS name —
is `runtime/system/ssh_service.py`.

| file | what it is |
|---|---|
| `moy_ssh.h`, `moy_ssh.c` | the server: setup (the host key read or made), the accept loop, a connection's sign-in read from the store, a session run to its end and its epoch freed, the counted PSRAM allocator, the POSIX names Dropbear asks for, its channel's command opened as a face (`moy_ssh_command` over `moy_tty_open`), the `sftp` subsystem as the face's SFTP server, `/etc` the server's system folder |
| `moy_ssh_run.c` | the run: the server's task, made at the first start and parked between a stop and the next, and its hold on the face task; the console's start and stop (`moy_ssh.h`'s THE RUN) |
| `modmoy_ssh.c` | the module `moy_ssh`: `start`, `stop`, `stats`, `hash`, over the run |
| `port/` | Dropbear's options (`localoptions.h`), its `config.h`, the names the port renames (`moy_ssh_port.h`, `moy_ssh_names.h`), and in `port/esp/` the headers ESP-IDF lacks |
| `moy_ssh_cli.c`, `port/moy_ssh_cli.h` | the client (#119, `moy_ssh.h`'s THE CLIENT): a session on its own task over Dropbear's client half (`cli-*.c`), and the hooks that half calls; built where the board has PSRAM (The client, below) |
| `dropbear/`, `patches/`, `dropbear_vendor.json` | the vendored Dropbear (`UPSTREAM.md`) |
| `host/ssh_main.c` | the host harness `tests/test_moy_ssh.py` builds, the client compiled in: the run, the face (`native/moy_tty`) and the board's shell over a folder, the console's task a thread, the face's socket pair a board's loopback (its bytes cross a thread, a little late, its sends counted), and a VM that answers `passwd` and the console's rows |

## SFTP

`sftp` and `scp` (`docs/os_2026-11/system.md` §4): Dropbear's `sftp`
subsystem is on (`port/localoptions.h`), its command the name
`SFTPSERVER_PATH` gives (`internal-sftp`), which `moy_ssh_command` opens as
the face's SFTP server (`native/moy_tty/moy_tty_sftp.c`) instead of a shell
command; an `exec` of that name does the same, as on OpenSSH. It signs in as
a shell does, counts as the one face (`native/moy_tty/README.md`), and
`tests/test_moy_sftp.py` drives it with OpenSSH's `sftp -b` and `scp -s`.

## Crypto

Dropbear brings its own: curve25519 key exchange, an ed25519 host key and
client keys, chacha20-poly1305, SHA-2, from its bundled libtomcrypt. The
image's mbedTLS has neither chacha20 nor ed25519, so the server uses none of
it (the mbedTLS Curve25519 a console image carries is the apps'
`moybyte.x25519`, `native/moy_net/moy_crypto.h`).

## What runs where

- **the server** (`moy_ssh`, priority 1, core 0, a 16 KB PSRAM stack, or
  10 KB of internal SRAM on a board without PSRAM) owns
  the network and the crypto, one session at a time (one that has not
  signed in is closed 30 s after it connects, `AUTH_TIMEOUT` in
  `port/localoptions.h`). A second connection signs in beside the session
  served, in turns of that session's loop, and once signed in it ends that
  session, whose client reads "another session signed in; this one is
  closing" (owner, 2026-11-25; `moy_ssh.c`, THE TAKEOVER); it reads a
  connection's sign-in files through the hop to the console's task;
- **the face** is `native/moy_tty`'s task, which the server holds while it
  serves: the session's shell, the hops and the gathered output are that
  module's (its README, What runs where).

The server's task is made at the first start and parks between a stop and
the next start, never deleted, for the face task's reason
(`native/moy_tty/README.md`, What runs where).
A stop ends the session served, whose terminal reads "the console closed
this session". One asked from a face's own command (`passwd -d` over SSH or the web
terminal) stands until that session ends, and a start in the same session
(`passwd`) withdraws it (`moy_ssh.h`, THE RUN). The console keeps the
radio and the mDNS name until `moy_ssh.parked()` says the server has parked
and its face has ended, so that session ends cleanly even where `ssh` is the
radio's only holder.

## Memory

Every Dropbear allocation is PSRAM and counted (`moy_ssh_stats`). Dropbear's
large globals (`ses`, `svr_ses`, `opts`, `svr_opts`), libtomcrypt's
descriptor tables and the algorithm lists (which a session writes) are PSRAM
too, taken at the first `start` (`moy_ssh_globals`): each global's name is
the object a pointer points at (`port/moy_ssh_port.h`). A second pair of
`ses` and `svr_ses` is taken with them, the one a connection signing in
beside a session runs on; a takeover retires the served pair to the spare
(`moy_ssh.c`, THE TAKEOVER'S PAIR), so no session's globals are made
mid-session. The run keeps one
pointer of internal SRAM, the server's state one more. A session's shell and
its arena are the face's (`native/moy_tty/README.md`, Memory); `stats()`'s
`arena_peak` reports it.

On a board without PSRAM (`MOY_HAS_PSRAM` unset,
`native/moy_kernel/moy_platform.h`) every one of these is internal SRAM, so
the server's stack and the face's are sized to what a session was measured to
use there, the packets it sends are at most 2 KB (`port/localoptions.h`: the
payload buffer a session holds, and the queue to the client), and the `sftp`
subsystem is refused (`moy_ssh_command`): an SFTP
face's buffers do not fit beside a session, and a refusal is what the client
reports. `firmware/esp32c3_zero/README.md` says how that board fits the rest.

## Sign-in

At every connection's start the server reads the store's system folder
(`moy_ssh.h`'s SIGN-IN): `password`, the record (`$moy2$ITER$SALT$W0$L`,
`native/moy_net/moy_seal.h`'s THE PASSWORD, checked by `moy_seal_pw_check`; no
record, no SSH), `ssh`'s `password_auth` and `from_outside`, and
`authorized_keys` (ed25519 keys; an option before one, `from=` or `command=`,
is not built and holds nobody back). A public address is refused unless
`from_outside` is `yes` (`moy_ssh.h`, FROM WHERE). The Dropbear patch tells
`moy_ssh.c` each sign-in, by the key's fingerprint or by the password
(`moy_ssh_signed_in`), which `moy_ssh.who()` answers while the session lasts. Any user name is the console's one
account. In the shell `/etc` is that folder, and `/etc/dropbear`, `/.ssh`
and the home's `.ssh` (a session's home is the user's files folder,
`docs/os_2026-11/system.md` §4) name it too: an older ssh-copy-id installs
a key on a Dropbear server in the first, a current one in the home's.

## The client

`moy_ssh_cli_start` opens one outgoing session (#119): Dropbear's client half,
vendored beside the server, on a task of its own made at the first start and
parked between sessions. One Dropbear serves both roles (`ses.isserver` says
whose session runs), and its allocator and globals are one set, so THE LOCK
(`moy_ssh.h`) lets one role in at a time: while a client session runs, a
connection to the server is closed unanswered, and a client does not start
while a session is served. No `ssh` out from inside an `ssh` in, then.

The client has its own options, session state and allocation epoch, and puts
back the server's exit and log functions and the algorithm lists, reset to
the build's tables (`moy_ssh_algos_reset`) so that neither role's strict-kex
mark reaches the other's next session. It asks nothing mid-session: the
password is given at the start, offered once (asked again, the host refused
it, and the session ends saying so), and an echoed keyboard-interactive
prompt gets no answer. The first key a host shows is kept in the system
folder's `known_hosts` (`host port SHA256:...`, read and written on the
console's task) and said on the session's screen; one that differs ends the
session before a password is sent. The channel's ends are a socket pair
whose other end is the console's, and the terminal it asks the remote for is
xterm-256color (`port/moy_ssh_cli.h`, `MOY_SSH_CLI_TERM`), what the console's
grid reads (`native/moy_sh/moy_term.h`).

The shell's `ssh [-p PORT] USER@HOST[:PORT]` is its face
(`native/moy_sh/moy_sh_ssh.c`): it asks the password unseen, holds the radio
and resolves the host as `ping` does, and opens the `ssh` app, which starts
the session and shows it full screen until a key after its end. A board
builds the client where it has PSRAM (`CONFIG_SPIRAM`, `micropython.cmake`);
elsewhere `cli-*.c` and `moy_ssh_cli.c` stay out, and the command says the
console has no SSH client. The harness's `webshell` drives the command
through a web face, as a terminal types it.

## Boards

Every board takes the module (each board.toml's `[native.shared]`) with
`native/moy_tty`; the image cost and the internal SRAM are in #246. On the
headless Zero SSH and the web terminal are the shell's faces, their hops
served by its poll loop and its door `device/zero_shell.py`;
it holds no `ssh` lease, its station and mDNS name being up while it serves
its webhost (`runtime/system/ssh_service.py`).
