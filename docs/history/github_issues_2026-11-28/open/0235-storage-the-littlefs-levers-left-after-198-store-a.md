# #235 — Storage: the littlefs levers left after #198 — store aging, a sharded /moy/carts, FAT for regenerable data, QIO flash

- **State:** OPEN
- **Labels:** area:perf, maturity:idea, area:hardware, build:device
- **Author:** nikola-j
- **Created:** 2026-10-03
- **Updated:** 2026-10-03
- **URL:** https://github.com/moybyte-org/moybyte/issues/235

## Description

Split from #198, which settled its question:
- **FAT for carts is rejected.** FAT's writes measured 4.4x slower on flash.
- **The levers taken:** the littlefs size patch (`tools/patch_lfs_sizes.py`, applied on both P4 builds) and fewer operations per path (one publish marker per store, one `ilistdir` per directory, streaming: 5b244b6c, 53c7bbff).

Still open. #198's comments measure or motivate each one:
- **Aging.** An aged store is about 1.6x slower than a fresh one at the same entry count (`stat` and `listdir` alike). The console really does get slower the longer it is used. MicroPython exposes no online littlefs compaction, so the realistic forms are a periodic rewrite of the store or knowing that a reflash restores it.
- **A sharded `/moy/carts`.** The store keeps every cart in one directory, so the cost of opening any cart grows with the number of carts (a second, separate ~1.5x). A level of nesting bounds it. This is a store-format change, so it ships as strict readers plus a seed version bump. There are no migrations until there are users (CLAUDE.md, 2026-09-07).
- **A FAT partition on internal flash for regenerable, read-mostly data only**: thumbs, caches, the web bundle. These are written once and read often, which is FAT's shape, and corrupting them costs nothing. Carts stay on littlefs.
- **Flash QIO at 80 MHz.** The boot banner reports `SPI mode:DIO, clock div:2`. This helps bytes moved, not operation counts.
