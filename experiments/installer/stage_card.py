# Run ON THE CONSOLE (tools/board.py BOARD py --file this --timeout 300): the
# OS stages the image it runs on the card as the installer reads it,
# /sd/update/new.bin and its manifest /sd/update/new.json. `manifest` (the
# board's published manifest of that image) and `IMAGE_LEN` are set above
# this snippet, as stage_from_os.py's are.
import esp32
import os

try:
    os.mkdir("/sd/update")
except OSError:
    pass
run = esp32.Partition(esp32.Partition.RUNNING)
chunk = bytearray(65536)
mv = memoryview(chunk)
with open("/sd/update/new.bin", "wb") as f:
    for off in range(0, IMAGE_LEN, 65536):
        n = min(65536, IMAGE_LEN - off)
        if n < 65536:
            run.readblocks(off // 4096, mv[:(n + 4095) & ~4095])
        else:
            run.readblocks(off // 4096, mv)
        f.write(mv[:n])
with open("/sd/update/new.json", "w") as f:
    f.write(manifest)
card_ok = os.stat("/sd/update/new.bin")[6] == IMAGE_LEN
