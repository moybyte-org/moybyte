---
name: release
description: Cut a Moybyte firmware release or reason about branches and OTA channels -- what dev and master mean, where each channel is published (R2, served at os.moybyte.com/releases/), and how `make release` merges, names, bumps, tags and publishes. Use before merging into master, publishing a channel, pushing master, or touching FIRMWARE_VERSION.
---

# Branches, channels, releases

**`dev` is where work lands; `master` is what users get.** A change reaches
master only after a human has tested it on the boards it touches, and nothing a
board can run is ever pushed straight to master.

**The two branches ARE the two OTA channels, and a release is a folder of
the R2 bucket `moybyte-releases`** (owner, 2026-11-28, when GitHub flagged
the org; they stayed on R2 when GitHub became the project's home again,
owner, 2026-12-15), served at
`https://os.moybyte.com/releases/<folder>/<file>` by the site's Pages
Function (`functions/releases/[[path]].js`, the bucket bound in
`wrangler.toml`; `tools/release_store.py` reads and writes it). `dev` is
published as the beta (channel `unstable` → `firmware-beta/`) with each
deploy of the dev site, by `tools/deploy_dev.py` (below); `master` as the stable
(→ `firmware-latest/`, which the site's flasher writes and the stable OTA
offers) by `make release`. Both build every board's image on this machine,
in the board image (`tools/ci_image/board.sh`, which every `build.sh` enters)
(`tools/release_publish.py`: preflight's firmware lane, the P4's C6, each
install image, the native modules, the publish). **Nothing on GitHub
publishes.** The remotes: `origin` is GitHub (`moybyte-org/moybyte`), the
source, issues and CI; `gitlab` (`moybyte-group/moybyte`) is the private
backup (CLAUDE.md's "push anything" row says what gates a push and what
Actions runs). The project site is two pages in one
deploy on os.moybyte.com, assembled here (`tools/site_local.sh`, which lists
the bucket with `cf` and reads the images and packs from
os.moybyte.com/releases/ over HTTPS) and deployed to Cloudflare Pages
(`tools/site_deploy_cf.sh`): master's tree at `/`, dev's at `/dev/` with
the dev channel's index at `/dev/official/` (dev's official carts, which a
dev build and the dev player read, signed with `MOYBYTE_OTA_SIGNING_KEY`:
`web_pack.dev_index`), My consoles and the console's packs at `/console/`,
moybyte-org/carts' shelf at `/carts/`. A release whose `API_LEVEL` is new goes
in `RELEASES` of that repository's `scripts/make_index.py`, or the shelf keeps
no version of a cart for the consoles that stop at it.

**Every deploy of `/dev/` publishes the beta from the same commit** (owner,
2026-12-03), so the dev site's flasher, its browser console and the beta
OTA are one build of dev. Right after dev is pushed:

```bash
export MOYBYTE_OTA_SIGNING_KEY=~/.moybyte-ota-signing-key.pem
export MOYBYTE_LUA_SIGNING_KEY=~/.moybyte-lua-signing-key.pem
tools/deploy_dev.py --carts ~/Documents/Work/carts/_site   # --dry-run: no upload, no deploy
```

**A cart for beta consoles alone** has `"channel": "beta"` in its `cart.json`
in the carts repository, and is on no open shelf until the line goes. Listing
it, a new version of it, and taking it off are one command, before the deploy
above (consoles read the site's copy of the index):

```bash
tools/beta_shelf.py ~/Documents/Work/carts             # what each board's index gains and loses
tools/beta_shelf.py ~/Documents/Work/carts --publish   # signs with MOYBYTE_OTA_SIGNING_KEY and uploads
```

It runs under the `.venv` python (another python runs it again under it;
`tools/venv_guard.py`), asks origin for dev's and master's tips (`git
ls-remote`), and refuses, before building anything, a master checkout that
is off master, has a tracked change or has diverged from origin's master,
an unset key of the two, and a tree that is the
main checkout, is not at dev's tip, or has a tracked change. Without
`--from` it builds in its own worktree, `deploy-<sha9>` made by
`tools/worktree.py` at that tip (a later run for the same commit takes the
same tree, so `--skip-build` publishes the dry run's images), and leaves it
for `prune`. It fast-forwards the master checkout to origin's master, then
runs `make publish-beta COMMIT=<sha>` in the tree
(`tools/release_publish.py --commit`: the tree must be that commit, clean,
every board built, and the publisher refuses any image whose
`ota_build.json` names another commit or a `+`), moves the master
checkout's `_dev` to the same commit, runs that checkout's
`tools/site_local.sh --dev _dev` (no `--pull`) and `web_pack.py dev-index`,
refuses the deploy unless every beta image the dev flasher carries
(`source.json`) is that commit's, and runs `tools/site_deploy_cf.sh`. The
images preflight or a board pass left in the tree are DEV builds (no
`MOYBYTE_OTA_CHANNEL`), which the publisher refuses and whose frozen
identity differs from the beta's, so the publish rebuilds them in that tree
with the beta's stamp, an incremental build there. A `--dry-run` builds and
stages them; `--skip-build` after it publishes those same images. Publishing takes the `cf` CLI's login (it lists the bucket)
and wrangler's (`wrangler login` or `CLOUDFLARE_API_TOKEN`: it writes and
deletes objects), and `MOYBYTE_OTA_SIGNING_KEY` to sign; every read of the
bucket is an HTTPS GET of its public address (`tools/release_store.py`).

**Each rolling release carries, per board, the flashable image (on a
one-slot board it carries the installer in `factory` too, which no OTA
payload replaces: #385), the OTA payload and `latest-<board>.json`, and the
browser console add-on its image names**: the cart `moybyte_web-<digest>.moy.zip`, its licence and the index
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
stays) and the publish fails. The indexes and the manifests are uploaded
last, so none names a file the release does not hold yet; `notes.md` beside
them says what each board's image is. `make ota-publish-unstable` and
`tools/gen_ota_manifest.py` write the same add-on beside a LAN mirror's
payload.

**The merge into master IS the release, and `make release` publishes it**:

```bash
make release NAME=0.7                 # merge dev -> master, name it, bump, commit, tag, publish
make release NAME=0.7 NOTES="..."     # ...with why beside the constant (else the notes' lead)
make release NAME=0.7 PUSH=1          # ...and push master + the tag (origin, then GitLab)
make release NAME=0.7 NO_PUBLISH=1    # cut and tag only; tools/release_publish.py --channel stable publishes
```

**A release has its notes before it is cut**: `docs/releases/<NAME>.md`,
a dated list of what a family or a maker notices (the shape, and the pictures
`tools/release_shots.py` takes, are in `tools/release_notes.py`'s header).
A video of a feature is on YouTube, uploaded by the owner; its line and its
still are in that header too, `tools/video.py` makes both the file to upload
and the still of a phone's video, `tools/release_videos.py` records
clips from the host's console, `tools/video_cut.py` makes one video of several
clips with the phone's laid over it (`docs/releases/next.cut`), and `make release-notes` refuses one that has no link yet.
**They are written as the work lands**, in the draft `docs/releases/next.md`,
and stay short: only what a family would tell a friend, under
`.claude/rules/words.md`, with the boards to try it on. `make release-notes`
refuses a longer one. The rest belongs in the commit or the issue. A deploy
of `/dev/` ends with a question, what was added to the draft, which boxes were
ticked in which issues, and which measurements and decisions were logged where;
**the report to the owner answers it**. The owner reads the draft before a
release; `make release-notes NAME=x` on dev then makes the release's file of it
and empties it. `make release` refuses a NAME whose notes
dev lacks, and the stable site's build refuses a FIRMWARE_NAME without them:
the site's "What's new" and its `whats-new/` page are rendered from them.

`tools/release.py` runs in a worktree (`tools/worktree.py new rel`), never
the main checkout, under that tree's `.venv` python (another python runs
it again under it; a tree with no venv, such as the site's master
checkout, is refused up front, `tools/venv_guard.py`). It releases the
REMOTE branches: it fetches origin (GitHub, the source's home) and gitlab
(the backup; unreachable: compared at its last fetch), refuses when
gitlab's dev or master, or a local master, has commits origin's lacks,
detaches HEAD at `origin/master` and merges `origin/dev` into it with `--no-ff -X theirs`,
runs `tools/preflight.sh --no-firmware` on the merge, bumps
`FIRMWARE_VERSION` past master's and sets `FIRMWARE_NAME`, commits
`release: v<NAME>`, tags `v<NAME>`, then builds every board's image from
the tagged tree and publishes them to `firmware-latest/`: that publish is
the moment a device somewhere is offered the build. The site's flasher
takes the new images at the next site deploy (`tools/deploy_dev.py`
fast-forwards the master checkout to origin's master first). PUSH=1 pushes
`HEAD:refs/heads/master` and the tag to origin, then to GitLab, where a
failure is a warning; no local branch moves. The tag's push starts CI's run
on it.

**Master can carry commits dev lacks** (a fix made there, a Pages change).
When dev carries them in a newer form (v0.15 on 2026-10-28, v0.22), dev's
side of each conflict wins (`-X theirs`), and the merged tree must then
equal dev's but for `device/moy_ota.py`, the last release's version and
name, which master alone carries: `tools/release.py` checks that and stops,
naming the files, when any other differs, which means master holds work dev
does not. Bring it to dev and cut again.

**A push of `dev` or `master` to origin or GitLab carries a green
preflight** (`tools/preflight_stamp.py`, the `pre-push` hook `make hooks`
installs). A green preflight on a tree with no tracked change stamps the
commit it checked, under the git common dir so every worktree shares it;
the hook refuses a push of one of those branches whose commit has no stamp
and names the command. The release's merge is stamped by its gate, and the
release commit carries that stamp (it changes `device/moy_ota.py` alone).
A stamp is said on GitHub too, as the commit's `preflight` status: the stamp
posts it when GitHub has the commit, and a push to origin leaves a poster
behind that posts it once the push lands (best-effort, a warning when `gh` or
the network fails). `MOYBYTE_PUSH_UNCHECKED="why"` lets one push through, logged in
`overrides.log` beside the stamps. The same hook refuses an agent's push of
any other branch to origin but through `tools/ship.py`, which opens its pull
request to dev (`MOYBYTE_PUSH_UNSHIPPED="why"`, logged there too), and the
hooks refuse to move a branch
checked out in another worktree (`git branch -f dev X` from a worktree left
the main checkout's ~900 files staged on 2026-12-07): move it where it is
checked out (`git -C <that tree> merge --ff-only X`).

**`NAME` is the release** (`MAJOR.MINOR`; a third component only for a pure fix
release): the tag, the manifest `label`, the string on the kid's update screen.
`FIRMWARE_VERSION` is an opaque monotonic counter the device compares with `>`
— signed as an int, and betas stamp the build epoch into it (the commit's
time, or the build's own when the tree has changed: `moybyte_build_epoch`),
labelled `beta <date>` in UTC. **Never bump it by hand**: a hand bump desynchronises the stamp
the publisher reads back out of the build (`ota_build.json`). Re-cutting a name already tagged is refused,
which is the prompt to pick a fix release.

The OTA install machine, the signature policy and the channel stamp are
`.claude/rules/ota.md`.
