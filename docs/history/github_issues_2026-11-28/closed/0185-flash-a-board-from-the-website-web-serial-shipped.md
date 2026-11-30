# #185 — Flash a board from the website (Web Serial) — shipped for the P4, T-Deck path unexercised

- **State:** CLOSED
- **Labels:** maturity:hardened, area:tooling, area:p4, area:ota, area:tdeck, build:device
- **Author:** nikola-j
- **Created:** 2026-08-01
- **Updated:** 2026-08-02
- **Closed:** 2026-08-02
- **URL:** https://github.com/moybyte-org/moybyte/issues/185

## Description

The project site can now write current firmware to a board over USB from the browser: pick a board, plug it in, click. No toolchain, no checkout.

**Live:** https://moybyte-org.github.io/moybyte/#flash

## Why the delivery path looks like that

A browser cannot fetch a firmware image from either place GitHub keeps build output. Actions artifacts need an authenticated API call and arrive as a zip; release assets are public but their download responses carry **no `access-control-allow-origin`**, so a cross-origin `fetch()` is blocked outright (verified with curl against a real release asset). The images therefore have to be served from the page's own origin, and something server-side has to carry them there.

- `tools/publish_firmware_release.py` — each board's image onto the rolling `firmware-latest` release (durable, and free of the ~7.4 MB per build that committing them would add to every clone of a 6 MB repo).
- `tools/fetch_ci_firmware.py` — pulls them back for the Pages build, falling back **per board** to a live run artifact.
- Pages watches the firmware workflow, so a new build republishes the site around it.

`site/build.py`'s `BOARDS` table is the single place the page and the Makefile must agree; a test reads the Makefile and fails if an offset or image name drifts, because that disagreement ends in a board that will not boot. The flasher refuses a chip that is not the one the image is for, and checks the download against the manifest's sha256 before writing. esptool-js is vendored, not CDN-loaded — what writes to hardware should be a pinned file in this repo.

## Verified

Owner flashed a **P4** from the page, full erase included, and it booted. Also driven end to end in headless Chrome against real hardware: 3,130,608 bytes at `0x2000` in 31s.

## Open tail

1. **The T-Deck browser path has never been exercised.** Its card is built and its constraints encoded (connects `no_reset`, attempts no reset afterwards, tells you to press RST — nothing can drive that board's reset line over its own USB), but nobody has clicked the button with one attached.
2. **Host-side trap, documented but unfixable from the page**: after any pyserial tool touches the port (`esptool`, `miniterm`, `mpremote`, `p4_autotest.py`), Chrome fails with *"The device has been lost"*. The port is still enumerated and udev reports no remove event — pyserial leaves `VMIN=0/VTIME=0` on the tty, that outlives the process, and Chrome maps the resulting zero-byte read to a disconnect. Confirmed by opening an idle port from Chrome: `min = 0` errors instantly at 0 bytes, `min = 1` holds it open. Replugging clears it; the page now says so when it sees that error. Recorded in the P4 README.
3. **First boot after an erase is ~25s of dark screen** on a board whose firmware predates the boot splash (#58) — the site warns about it, and any board flashed with a current image shows the loading screen instead.

## Comments (1)

### nikola-j — 2026-08-02

### Both boards now flashed from the page — owner-verified (2026-08-02)

The T-Deck was the last untested leg: its card was built from its hardware constraints (connect `no_reset`, attempt no reset afterwards, tell the user to press RST — nothing can drive that board's reset line over its own USB) but nobody had clicked the button with one attached. Owner has now flashed a T-Deck from the site and it works.

That closes the loop on both targets:

| board | browser flash | verified |
|---|---|---|
| Waveshare ESP32-P4 7B | `default_reset` → write at `0x2000` → `hard_reset` | full erase + reflash, boots |
| LilyGO T-Deck Plus | trackball-hold → `no_reset` → write at `0x0` → press RST | owner-verified |

**The remaining two items are not open work:**

- The `VMIN` trap (Chrome reporting *"The device has been lost"* on a port a pyserial tool has touched) is a host-environment interaction we cannot fix from the page. It is documented in the P4 README with the evidence and both remedies, and the flasher recognises the error and tells the user to replug. Recorded rather than tracked — deliberately, so it does not sit open forever as something nobody can action.
- The slow dark first boot after an erase only affected firmware predating the boot splash (#58). The `firmware-latest` release the site now serves contains the splash on both boards, so a board flashed from the page today shows a logo and a progress bar instead.

Shipped and live: https://moybyte-org.github.io/moybyte/#flash
