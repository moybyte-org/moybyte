---
name: release
description: Cut a Moybyte firmware release or reason about branches and OTA channels -- what dev and master mean, what a push to each builds, and how `make release` merges, names, bumps and tags. Use before merging into master, pushing master, or touching FIRMWARE_VERSION.
---

# Branches, channels, releases

**`dev` is where work lands; `master` is what users get.** A change reaches
master only after a human has tested it on the boards it touches, and nothing a
board can run is ever pushed straight to master.

**The two branches ARE the two OTA channels.** A push to `master` (a release)
runs every workflow at once: host CI, the browser suites, the firmware build
and its publish to `firmware-latest` (which the site's flasher writes and the
stable OTA offers), and the site. **A push to `dev` runs no workflow** (owner,
2026-11-28): `tools/preflight.sh` is its gate. Dev gets one night a day: the
firmware workflow's `schedule` (on master's copy of the file) asks
`tools/nightly.py` what dev's night runs and dispatches it on dev. When dev
moved a file an image is built from since the beta's last publish (the newest
`<board>-source.json`'s commit, through the workflow's own path filter), that
is the firmware workflow, whose run calls `ci.yml` (Python 3.10 and 3.11) and
`web-e2e.yml` as its gate and publishes the beta (channel `unstable` → the
`firmware-beta` release) only when they and the builds pass; when dev moved
anything else, `ci.yml` and `web-e2e.yml` alone; and nothing for a head a
dispatched run already tested. Every workflow takes a dispatch
(`gh workflow run ci.yml --ref dev`), and a dispatch of the firmware workflow
on dev is a beta by hand, behind the same gate. The project site is two pages
in one deploy (`.github/workflows/pages.yml`) on os.moybyte.com: master's tree
at `/`, dev's at `/dev/`, My consoles and the console's packs at `/console/`.
Every deploy rebuilds all three, after a push to master, a firmware run that
published (so each beta) or a dispatch.

**Each rolling release carries, per board, the flashable image, the OTA
payload and `latest-<board>.json`, and the browser console add-on its image
names**: the cart `moybyte_web-<digest>.moy.zip`, its licence and the index
`carts-<board>.json`, which lists the add-ons published for the board, one
entry per digest, newest first (`tools/web_pack.py`), or none where the
board's console is online (the C3's, `web_pack.console_online`), whose cart
is there for the pack store alone. The publisher replaces
only what a run built and writes each index over the one already published,
keeping its add-on entries: on the stable
release every one, on the beta those whose cart is younger than the pack
store's 30 days (`addon_keep`), and on both only as many as
`web_pack.INDEX_BUDGET` holds, the oldest going first. After the upload
`prune_carts` deletes an official cart's zip or cover that no index on the
release references now or referenced before the publish, and on the beta an
add-on cart no index references now that is older than those 30 days; the
stable release keeps every add-on cart. A board whose
artifacts carry no page its image names is refused (its published manifest
stays) and the publish job fails. `make ota-publish-unstable` and
`tools/gen_ota_manifest.py` write the same add-on beside a LAN mirror's
payload.

**The merge into master IS the release**:

```bash
make release NAME=0.7                 # merge dev -> master, name it, bump, commit, tag; stops
make release NAME=0.7 NOTES="..."     # ...with why, beside the constant
make release NAME=0.7 PUSH=1          # ...and push master + the tag
```

`tools/release.py` checks the tree is clean and both branches are level with
origin, runs `tools/preflight.sh`, merges `--no-ff dev`, bumps
`FIRMWARE_VERSION` and sets `FIRMWARE_NAME`, commits `release: v<NAME>`, tags
`v<NAME>`, and stops, printing the push command. Pushing master is the moment a
device somewhere is offered the build, so it stays a separate, deliberate
keystroke.

**Master can carry commits dev lacks** (a fix made there, a Pages change),
and then the merge conflicts and `tools/release.py` stops mid-merge. v0.15
(2026-10-28) hit this with two such commits that dev already carried in a
newer form: the resolution was dev's side of each file, after which the
merged tree must equal dev's but for `device/moy_ota.py`. Check that with
`git diff dev` before finishing. Cut from a worktree on master
(`tools/worktree.py new rel`, then check out master there), never in the
shared checkout. After the push, watch the CI run on master: preflight is
not the whole of it (CLAUDE.md, "push anything").

**`NAME` is the release** (`MAJOR.MINOR`; a third component only for a pure fix
release): the tag, the manifest `label`, the string on the kid's update screen.
`FIRMWARE_VERSION` is an opaque monotonic counter the device compares with `>`
— signed as an int, and betas stamp a build epoch into it, labelled
`beta <date>`. **Never bump it by hand**: a hand bump desynchronises the stamp
CI reads back out of the artifact. Re-cutting a name already tagged is refused,
which is the prompt to pick a fix release.

The OTA install machine, the signature policy and the channel stamp are
`.claude/rules/ota.md`.
