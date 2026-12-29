---
paths:
  - "device/moy_ota.py"
  - "device/moy_ota_health.py"
  - "native/moy_net/moy_ota.*"
  - "runtime/system/update_ui.py"
  - "tools/ota_*.py"
  - "tools/release.py"
  - "tools/publish_firmware_release.py"
  - "tools/gen_ota_manifest.py"
  - "tools/web_pack.py"
  - "tools/release_store.py"
  - "tools/release_publish.py"
  - "functions/**"
  - "wrangler.toml"
---

<!-- Firmware updates: install machine, channels, signature policy. -->

- **OTA and firmware updates (#53)** — verified end to end on the T-Deck and the
  P4 (2026-08-02: real WiFi, on-device signature check, streamed install, boot
  into the new slot, rollback self-heal). **Timings, sizes and rates live in
  #53**, not here.
  - **The Guition S3, the Guition P4, the T-Deck and the CoreS3 are ONE SLOT
    and the installer**
    (#385, `native/moy_installer/README.md`): the OS runs
    from `ota_0` and the installer from `factory`. The OS stages an update
    on the card (`moy_ota.h`, THE INSTALLER: `update/new.bin` and its
    manifest, written last) or, with no card and an installer that speaks
    the network, hands the installer the manifest it judged; "Restart to
    install" makes the installer the next boot's, and the installer writes
    the slot, verifies it and boots it. The OS writes the installer itself
    from a manifest's signed `installer` block before the update it rides
    with (the README's section 5), the one write with nothing beneath it,
    and a partition that holds none is mended the same way at the next
    check, not left to the cable. The other boards with OTA are
    dual-OTA (`otadata + ota_0 + ota_1 + vfs`). The C3 Zero is one factory
    slot and the store (owner, 2026-11-17: no OTA): its updater's
    `available()` is False, a new image goes on by cable (the cable flash, or
    the website's update download, which keeps its carts), and its browser
    console is online, with no add-on (`.claude/rules/web.md`). Its manifest and app
    image are published all the same, and the board answers an offer with
    the cable notice below, whose address is the install page with this
    board's image picked (`update_ui.install_page`). The slot sizes differ per board and are NOT
    repeated here: each board's partition CSV is the only thing that decides
    whether an image fits, and the build prints the headroom against it (#168).
    **The Zero's is the one authored under a real constraint** — 8MB of flash,
    where the console layout does not fit and the bootloader REJECTS the table
    into a silent boot loop. Its CSV carries the arithmetic and the measured
    image it is sized against.
  - **The updater is the kernel's** (`native/moy_net/moy_ota.c`, 2026-10-07):
    the streaming HTTP(S) client with redirects (Get Carts fetches through it
    too), the manifest's signature, the stream into the inactive slot, a
    card's file (one slot) or the C6, and the image checked whole
    (`esp_image_verify`) before anything can boot it. A download whose
    connection breaks goes on from its next byte (`moy_ota.h`, GOING ON).
    `device/moy_ota.py` is
    its Settings face and the identity. The recovery floor's `update` word
    drives it with no VM (`update` checks, `update install` installs and
    restarts, or on one slot hands the installer the manifest) over the
    network the WiFi driver keeps in NVS from its last address.
  - **An image OTA cannot carry is a CABLE INSTALL, said, never attempted**
    (owner, 2026-12-04, #354 step 6). An OTA writes an app slot and nothing
    else, so a changed partition table (a slot resized, the store moved), a
    code area on a store made without one (owner, 2026-12-08,
    `native/moy_store/code_area.md`) or a board with no slot has no
    migration: the board is reflashed by cable. The build stamps the table
    it built, and whether its board declares an area, into `ota_build.json`
    (`layout`, `tools/ota_layout.py`), the publisher and the LAN mirror
    carry it into the manifest, unsigned (it can only refuse), and the
    kernel's check compares it with the table the board runs and its
    store's area (`moy_ota_needs`): another layout is `MOY_OTA_FRESH` (a
    cable install, the store starts fresh), no
    slot `MOY_OTA_CABLE` (a cable install that keeps the store). A manifest
    without the field, or a board that cannot read its table, compares
    nothing. The offer is then a notice, never a download: the update screen's
    `cable` phase on a console and, through the `/update` document's
    `cable`, on a Zero's page, naming the installer (`update_ui.install_address`,
    and in a browser a link to the install page with the board's image
    picked, `update_ui.install_page`); the floor's `update` word prints the
    same address and installs nothing.
  - **The OTA payload is the APP-PARTITION image, never the merged one.**
    `…_app.bin` is the payload; `…​.bin` is bootloader+table+app for a cable flash.
    The merged one is refused at close: it does not verify as an app image.
  - **The browser console is an add-on cart, published beside every payload**
    (owner, 2026-11-17). Every board's build packs the console
    (`moybyte_web.pack`, `tools/gen_web_blob.py --pack`) and its image carries
    only the sha256 of the pack's body. The release and the LAN mirror
    (`tools/publish_firmware_release.py`, `tools/gen_ota_manifest.py`, both
    through `tools/web_pack.py`) put beside the payload the cart
    `moybyte_web-<digest>.moy.zip`, its licence, and `carts-<board>.json`: an
    index in the store's format (version 1, signed as a carts index is) with
    one entry per add-on published for the board, newest first (none for a
    board whose console is online, the C3's: `web_pack.console_online`; the
    pack store reads its cart by name). An
    index lists an id once, so an entry's id is `web_console_<12 hex of the
    digest>` and its `moybyte.fits` the whole digest; a console installs the
    entry that fits its running image, through the ordinary Install, which
    holds the cart to the index's size and sha256. That happens on both
    channels for every board, whether or not any console has the add-on, and
    the manifest names the cart (`cart`, unsigned). Each index keeps the
    entries of the one it replaces, so a console a step behind its channel, rolled back or
    installed by hand still finds its own, within the retention the
    `release` skill states (`publish_firmware_release.addon_keep`,
    `web_pack.INDEX_BUDGET`). The official carts' zips and covers (the seed carts but the test fixtures,
    `.claude/rules/carts.md`), and the beta's old add-on carts no index
    lists, are what a publish deletes: every changed cart adds two files,
    so after the upload one that no index on the release references, now or
    before this publish, goes (`publish_firmware_release.prune_carts`; a dry
    run names them). A board whose run carries no page its image names keeps
    the manifest already published and fails the publish. On the console,
    the update installs the add-on the new image names (the manifest's
    `cart`) BEFORE the reboot, beside the one the old image serves, and a
    failed one fails the update (`runtime/carts/web_addon.py`'s `fetch`);
    the old one goes only once the new image confirms itself (`tidy`), so a
    rollback finds the add-on its old image serves still on the shelf, and
    the recovery floor never touches the add-on (`.claude/rules/web.md`).
  - **The website's download is an INSTALL, not an update** (owner,
    2026-11-17): each board's is its merged image followed, at the internal
    store's offset, by a store holding the add-on that fits
    (`tools/store_image.py`, which `tools/release_publish.py` runs after the
    board builds; site/build.py's `downloads`), so it erases the internal store and an SD card is not
    touched. A board updates over the air; the C3, with no OTA, also offers
    its merged image as it is, an update that keeps its carts.
  - **`step()` returns True WHILE MORE REMAINS** (`update_ui` drives it as
    `more = u.step()`). Inverting it writes a truncated image, whose `set_boot` is
    then correctly refused with `ESP_ERR_OTA_VALIDATE_FAILED`.
  - **A cable flash must erase otadata FIRST**, or a board that has taken an OTA
    writes ota_0 and boots the stale ota_1 — indistinguishable from a flash that
    did nothing. `tools/board_flash.py` does it, from `[flash]` data. On a
    one-slot board the blank otadata makes the first boot the installer's,
    which finds nothing to install and boots the slot the flash wrote.
  - **A cable flash that moves the store must erase its first blocks.** The
    store is wherever the image's table puts it (a listed `vfs`, else the tail
    after the last partition); a filesystem does not mount at another offset or
    size, and `inisetup` formats only a first sector that reads all 0xFF, else
    "filesystem appears to be corrupted" on every boot. `board_flash.py` reads
    the board's table first and does this when the store moved.
  - **The rollback confirm fires from the FRAME LOOP**, not the boot path
    (`device/moy_ota_health.py`, the updater's base class):
    `confirm_when_healthy(ws.frame_state.frames_drawn)` needs `HEALTHY_PAINTS` frames on the
    glass AND `HEALTHY_LOOPS` iterations survived. Confirming where the desktop is
    merely CONSTRUCTED certifies an image that never drew a pixel (#56). **The
    paint threshold cannot be raised** — the console repaints only on change, so
    a quiet desktop sits at ONE painted frame indefinitely and a paint-based gate
    would roll back every update nobody was touching. The loop counter carries the
    wait.
  - **A HEADLESS board confirms on different evidence, through the same body**
    (the Zero, 2026-08-29). The frame gate is unreachable there in BOTH
    directions: a made-up frame count certifies every image, a zero rolls every
    image back. `confirm_when_serving(serving)` counts `HEALTHY_SERVES` poll
    iterations of a live store host, and a host that falls over RESETS the count
    rather than pausing it. Both gates end in one `_confirm()`, so the marker's
    lifetime below is not re-implemented. **Do NOT merge them behind a flag** —
    the argument list is where the claim about the hardware lives.
  - **THE UPDATE ROUTES ARE SHARED; THE BACKEND BEHIND THEM IS NOT**
    (`device/moy_webhost.py`, 2026-08-29). `GET`/`POST /update` are sealed on
    BOTH methods (the browser sign-in, `docs/os_2026-11/system.md` §3): the VM
    answers them and the C seals the answer. The POST queues and answers; the work runs in
    `WebHost.poll()`. Two backends, deliberately not one behind a flag (the same
    argument as the two confirm gates above): a HEADLESS board drives the
    install slice by slice (`zero_host.ZeroUpdate`), and a board WITH GLASS
    HANDS THE GLASS BACK (`console_webhost.ConsoleUpdate` — wasm mode off, then
    `update_ui.open_update_online()`), so no browser-driven install exists, no
    chunk work reaches the webhost's poll, and the T-Deck's frame-tail SD gate is
    never in the picture. `screen` in the status document is that hardware
    claim, said to the page. The Zero's README states the trigger decision.
  - **`finish()` writes `pending.json` naming the slot it pointed the bootloader
    at**; `boot_check()` compares it against the running slot next boot. **The
    marker is cleared at the CONFIRM, not at the read**, so an image that boots,
    reports and then dies still carries its evidence into the boot after the
    rollback. The verdict surfaces as a notice banner and again on Settings →
    UPDATE.
  - **A release is a folder of the R2 bucket `moybyte-releases`, served at
    `https://os.moybyte.com/releases/<folder>/<file>`** (owner, 2026-11-28,
    when GitHub flagged the org and its release downloads went 404): the
    site's Pages Function `functions/releases/[[path]].js` reads the bucket
    bound in `wrangler.toml` and answers GET and HEAD with CORS, the ETag,
    a 206 for a Range and a 304 for a matching If-None-Match.
    `device/moy_ota.py`'s `DEFAULT_CHANNEL_RELEASES` and the recovery
    floor's `K_RELEASES` bake it; `tools/release_store.py` is the bucket's
    one reader and writer, and the `release` skill says who publishes what.
    An image built before that bakes GitHub's release URL, which nothing can
    redirect: such a console moves over by one install from the website (or
    a card `ota.json` naming the new manifest).
  - **Two channels, and the channel is a BUILD choice**: STABLE from master
    (published by `make release`), UNSTABLE/BETA from dev (published with
    each deploy of /dev/ by `tools/deploy_dev.py`, from this machine: the
    `release` skill), stamped
    into a gitignored `modules/_ota_build.py` from
    `MOYBYTE_OTA_CHANNEL` — clean across merges, never a per-branch source edit.
    An install is offered when the manifest's channel DIFFERS from the running one
    (a switch, including beta→stable rollback) **or** is higher WITHIN the channel.
    A build that chooses no channel (a worktree's, a board pass's) is a
    DEV build (`moy_ota.FIRMWARE_DEV`): its OTA follows its stamp as any
    image's does, and its own index is the dev channel's (owner, 2026-12-01:
    a dev console lists dev's official carts), `moy_ota.DEV_INDEX`, which
    the dev site's deploy publishes from dev's tree (`tools/site_local.sh`,
    `web_pack.dev_index`), never a release's,
    and the publisher refuses its image (`publish_firmware_release.refuse_dev`).
    A card's `ota.json` always WINS over the baked url, which is how a LAN or
    offline host overrides it — so **delete a leftover one before testing the
    real path**, or it silently reroutes every check.
  - **The manifest is SIGNED, and the BOARD is inside the signature** (scheme
    `moybyte-ota-v2`): an OTA payload is an app-partition image, so another
    board's is a valid image that cannot boot, and a manifest naming one is
    refused BY NAME before the signature is even checked. The updater's TLS
    verifies no certificate (`MOY_HTTPC_SIGNED`, the one request that skips
    the CA bundle), which is *why* the manifest is signed rather than trusted
    for arriving over TLS.
  - **RSA, not Ed25519**: the verifier is seventeen Montgomery
    multiplications in `moy_ota.c`, and `moy_ota.verify_sig` is the same
    arithmetic in Python for the host's tools and the wasm tier. **Signing
    needs the `release` extra; verifying needs nothing**, which is what lets the
    security-critical half be tested in ordinary CI (`tests/test_ota_signing.py`,
    `tests/test_moy_ota.py`).
  - **The url and label are deliberately UNSIGNED** so a classroom can mirror the
    official manifest to a LAN host and rewrite the url — the bytes stay pinned
    by the signed hash. **Policy:** a manifest from a BAKED channel url must be
    signed; one reached because the owner put an `ota.json` on the card need not
    be (writing to the card is a physical act of consent, and it keeps the
    key-free LAN dev loop working) — but a signature that IS present is always
    checked, so a tampered official manifest cannot be laundered through a local
    host. A build with no baked key cannot require one.
  - **`OTA_PUBLIC_KEYS` is a TUPLE so a key can be ROTATED** — publish an image
    trusted by the old key and signed by the new. The kernel's copy is
    `moy_ota.c`'s `KEYS_HEX`; `tests/test_ota_signing.py` holds the two equal.
  - **No path waits on the radio in the frame.** Autoconnect only asks the
    station for the last-joined network and returns, and a P4's association
    can take more than 20 s, so a caller POLLS the link (`moy_ota.poll_online`, a
    `DIAL_MS` budget): the update screen's CHECKING asks `check_online` again
    each frame while `joining`, Get Carts and pkg poll `CartNet.ready()`,
    Settings polls its scan and join, the web console's switch binds from its
    poll, and an http request or a stream `dial()`s and lets its worker's
    task wait (`moy_net_dialing`). The headless Zero's `connect()` is the one
    blocking wait: it has no frame. The updater's own requests do not wait
    on a worker, so a check or a download's start that the network's gate
    refuses after the link polled up (`moy_ota.NET_REFUSED`: the link went in
    between, #354) dials and polls the link again, once, before it fails.
  - **Bump `moy_ota.FIRMWARE_VERSION` only via `make release`** — a hand bump
    desynchronises the stamp CI reads back out of the artifact, and a manifest
    advertising a version the image does not carry offers the same install
    forever.
