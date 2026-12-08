# Run ON THE CONSOLE (tools/board.py BOARD py --file this --timeout 120): the
# OS stages the image it is running, with its manifest, as the installer
# spike's PSRAM hand-off (main/stage.h), points the next boot at the factory
# partition. The names it reads are set first in the same namespace (`py
# --exec`): `manifest`, the board's published manifest of the image ota_0
# holds, `IMAGE_LEN`, its size, and `EVICT` (below); `STAGE_LEN`, when set, stages only that
# many bytes (the deflated size's stand-in). The restart is the caller's
# (`machine.reset()`).
import esp32
import gc
import hashlib
import struct

man = manifest.encode()
run = esp32.Partition(esp32.Partition.RUNNING)
img_len = globals().get("STAGE_LEN") or IMAGE_LEN
buf = mv = stage_buf = evict = None         # a run before this one's, let go
gc.collect()
buf = bytearray(4096 + ((img_len + 4095) & ~4095))
mv = memoryview(buf)
step = 65536
for off in range(0, len(buf) - 4096, step):
    n = min(step, len(buf) - 4096 - off)
    run.readblocks(off // 4096, mv[4096 + off:4096 + off + n])
buf[0:32] = struct.pack("<8sIII12s", b"MOYSTAGE", 1, len(man), img_len, b"")
buf[32:32 + len(man)] = man
stage_sha = hashlib.sha256(mv[4096:4096 + img_len]).digest()
stage_buf = buf
# The data cache holds the last lines written: push them out by touching more
# than its size elsewhere (`EVICT`, set beside the names above: the S3's data
# cache is at most 64 KB, the P4's L2 cache 256 KB). MicroPython has no cache
# write-back verb; the OS in C calls esp_cache_msync on the staged range.
evict = bytearray(EVICT)
for i in range(0, len(evict), 32):
    evict[i] = 1
del evict
esp32.Partition("factory").set_boot()
stage_ok = True
