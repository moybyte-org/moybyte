// The hand-off of a verified image from the OS to the installer in PSRAM
// across a software restart (#111). The OS writes this header, the signed
// manifest after it and the app image at MOY_STAGE_IMAGE, anywhere in PSRAM on
// a MOY_STAGE_ALIGN boundary of PHYSICAL address, physically contiguous, writes
// its cache back, points the next boot at the factory partition and restarts.
// The installer scans the physical PSRAM for the magic and trusts nothing it
// finds: the manifest is judged again under the baked keys, and the image's
// sha256 must be the manifest's.
#pragma once
#include <stdint.h>

#define MOY_STAGE_MAGIC "MOYSTAGE"
#define MOY_STAGE_VERSION 1
#define MOY_STAGE_ALIGN 16          // a MicroPython bytearray's alignment
#define MOY_STAGE_IMAGE 4096        // the image's offset from the header
#define MOY_STAGE_MANIFEST_MAX (MOY_STAGE_IMAGE - sizeof(moy_stage_t))

typedef struct {
    char magic[8];
    uint32_t version;
    uint32_t manifest_len;          // the manifest's JSON follows the header
    uint32_t image_len;
    uint32_t reserved[3];
} moy_stage_t;
