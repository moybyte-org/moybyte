# #331 — A Zero with no password tells the browser to "pair by cable" instead of saying it has no password

- **State:** CLOSED
- **Labels:** —
- **Author:** jovan-vuceljic
- **Created:** 2026-11-25
- **Updated:** 2026-11-27
- **Closed:** 2026-11-27
- **URL:** https://github.com/moybyte-org/moybyte/issues/331

## Description

## What happens

A C3 Zero, freshly flashed by cable, joins the WiFi and serves its page (seen 2026-11-26 at 192.168.77.7: `GET /sync` answered `{"sync":1,"page":"217101ca…","pack":"c07539c5…","local":0}`). Two things go wrong:

- **The browser** shows only "Pair this board by cable: plug it in and choose Manage by cable in My consoles."
- **SSH** to the board is refused.

Neither says the real cause: the board has no password yet.

## Why

- **The board's hello** (`native/moy_net/moy_webauth.c`, `hello`) answers `"pw":false` and `"cable":true`. A Zero sets the cable flag at boot (`device/zero_host.py`, `moy_net.web_cable(1)`).
- **The page** (`firmware/web_runner/page_tail.js`, `pinAsk`) offers "choose a password" only when it holds the board's claim. The claim arrives only in the URL that Improv's answers carry (`#id=…&claim=…`, `device/zero_improv.py`).
- **Any other way in** gets the cable sentence. That includes the address typed by hand, the `.local` name, a bookmark, or a flash that never opened the setup link: esptool, `tools/board_flash.py`, or the site's setup left before its last step (flow 1 in `docs/web_console_online_2026-11.md`).
- **SSH** is served only while a password is set (`runtime/system/ssh_service.py`), so port 22 is refused with no hint why.

From the user's side, the board looks set up and the page asks them to pair, but not why.

## What should happen

When the board has no password (`pw:false`) and the page holds no claim, the page should:
- say plainly that this console has no password yet;
- ask the user to flash it again, so the setup runs to its end and sets one.

**Open question:** My consoles' "Manage by cable" also mints a fresh claim with no reflash (Improv `0xF0`). Should the message offer that route as well, or only the reflash?

## Related, on the same path

After a browser sets the first password through a claim, the SSH server only starts at the next boot:
- `zero_shell.start` calls `ssh_service.boot` once;
- the claim (`moy_webauth.c`, `claim`) writes `system/password` and nothing tells `ssh_service`.

So SSH stays refused until the board is replugged. This comes from reading the code and has not been checked on a board.

## Comments (2)

### nikola-j — 2026-11-26

Fixed in PR #342 (98717df34), which lands on dev in the next batch, before 2026-11-30. A Zero with no password now says so: no browser can pair and SSH is off until a password is set, and Manage by cable in My consoles sets one. Still open: SSH starts only at the next boot after the first password is set. Please don't pick this up; it's in flight.

### nikola-j — 2026-11-27

Landed on dev in batch 27 (648ac49f8, #342). When a Zero has no password, the page now shows the no-password card instead of telling you to pair by cable. On-glass: the C3 suite passed 31/0 and the XIAO's checks are green.
