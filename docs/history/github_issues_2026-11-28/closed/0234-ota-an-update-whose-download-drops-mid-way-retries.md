# #234 — OTA: an update whose download drops mid-way retries and resumes instead of starting over

- **State:** CLOSED
- **Labels:** maturity:idea, area:ota, build:device
- **Author:** nikola-j
- **Created:** 2026-10-03
- **Updated:** 2026-10-03
- **Closed:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/234

## Description

Split from the OTA tracker #101, which is now closed. The update chain is hardened on every board: signed manifests, a streamed download into the inactive slot (7ac70c2b), rollback self-heal, and a visible verdict after the reboot.

A failed download is already **safe**. `_slot_failed()` in `device/moy_ota.py` drops the partition handle, so a partial image can never be activated, and the error is shown. What is missing is **recovery**: a network drop in the middle of a multi-megabyte download ends the update, and the kid starts over from zero.

Wanted:
1. What a drop looks like on the update screen. Right now it is a plain failure.
2. A retry.
3. A resume from the byte already reached, most likely an HTTP `Range:` request against the release asset. The signature is still verified over the whole image before `finish()` activates the slot.
