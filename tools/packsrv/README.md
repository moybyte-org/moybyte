# tools/packsrv — the console packs of local board builds

A board whose browser console is online (board.toml's `[web] console =
"online"`) fetches its console pack from the mirrors its build baked in
(`tools/gen_web_blob.py`, THE MIRRORS). A local build names
`http://<this machine's LAN address>:8321/console/` first. This directory
keeps that mirror answering whether or not anyone runs a server:

- **The store.** Every local board build (not CI) puts its pack in
  `~/.cache/moybyte/console/<body digest>.pack` (`$MOYBYTE_CONSOLE_STORE`
  overrides), written atomically; the store keeps the 40 most recently put.
- **The server.** `packsrv.py serve` answers `GET /console/<body digest>.pack`
  from the store on port 8321: `Access-Control-Allow-Origin: *`,
  `application/octet-stream`, read-only, 404 for every other path. A digest
  missing from the store is looked up in the builds of the checkout it was
  given (`dist/*/` and `.claude/worktrees/*/dist/*/`) and put in the store.
- **The port.** `firmware/web_runner/serve.py` keeps 8321 as its default
  and answers the same path from the same store. When the port is held it
  asks this server to yield (a POST from this machine); this server frees the
  port and binds it again once serve.py is gone. Whichever holds the port, a
  local build's pack is served.

Install (a systemd user unit, no root), from any checkout:

    python3 tools/packsrv/packsrv.py install

It copies `packsrv.py` to `~/.local/share/moybyte/` (the unit outlives the
worktree that installed it), writes `~/.config/systemd/user/moybyte-packs.service`
from `moybyte-packs.service` with that checkout as `--repo`, and enables and
starts it. Run `install` again after changing `packsrv.py`. Status and log:
`systemctl --user status moybyte-packs`, `journalctl --user -u moybyte-packs`.

`packsrv.py seed PACK...` puts packs built elsewhere in the store.
