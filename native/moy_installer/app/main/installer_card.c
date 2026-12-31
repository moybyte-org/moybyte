// The installer's card: native/moy_sd's bring-up on the board's own bus (the
// OS's, from the board's profile), under ESP-IDF's FatFS with exFAT on. The
// staged pair is update/new.bin and its manifest update/new.json; an
// installed image and its manifest become update/cur.*, and the one before it
// update/old.*, the previous image the installer writes back when the slot
// fails (moy_install.h, THE BOOT LADDER). A console that keeps Use SD card
// off (moy_boot.h) has its card left alone here as well: no source, no
// saved networks, no previous image from it.

#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "diskio_impl.h"
#include "ff.h"
#include "nvs.h"

#include "installer.h"
#include "moy_board.h"
#include "moy_boot.h"
#include "moy_install.h"
#include "moy_sd.h"

#define SECTOR 512

static FATFS *s_fs;
static BYTE s_pdrv = 0xFF;
static char s_drv[3];
static FIL s_bin;
static bool s_open;
static FILINFO s_info;

static DSTATUS d_init(BYTE pdrv) {
    (void)pdrv;
    return 0;
}

static DSTATUS d_status(BYTE pdrv) {
    (void)pdrv;
    return 0;
}

static DRESULT d_read(BYTE pdrv, BYTE *buf, uint32_t sector, unsigned count) {
    (void)pdrv;
    return moy_sd_card_io(sector, buf, count, 0) == 0 ? RES_OK : RES_ERROR;
}

static DRESULT d_write(BYTE pdrv, const BYTE *buf, uint32_t sector, unsigned count) {
    (void)pdrv;
    return moy_sd_card_io(sector, (uint8_t *)buf, count, 1) == 0 ? RES_OK : RES_ERROR;
}

static DRESULT d_ioctl(BYTE pdrv, BYTE cmd, void *buf) {
    (void)pdrv;
    switch (cmd) {
    case CTRL_SYNC:
        return RES_OK;
    case GET_SECTOR_COUNT:
        *(LBA_t *)buf = moy_sd_card_sectors();
        return RES_OK;
    case GET_SECTOR_SIZE:
        *(WORD *)buf = SECTOR;
        return RES_OK;
    case GET_BLOCK_SIZE:
        *(DWORD *)buf = 1;
        return RES_OK;
    }
    return RES_PARERR;
}

static const ff_diskio_impl_t DISK = {
    .init = d_init, .status = d_status, .read = d_read, .write = d_write, .ioctl = d_ioctl,
};

static void path(char *out, size_t cap, const char *name) {
    snprintf(out, cap, "%s/update/%s", s_drv, name);
}

// A switch the console keeps in the kernel's NVS, `none` where it kept none.
static bool kept(const char *key, uint8_t none) {
    nvs_handle_t h;
    uint8_t b = none;
    if (nvs_open(MOY_KERNEL_NVS, NVS_READONLY, &h) == ESP_OK) {
        if (nvs_get_u8(h, key, &b) != ESP_OK) {
            b = none;
        }
        nvs_close(h);
    }
    return b != 0;
}

// The console's Use SD card, as moy_kernel_card_kept reads it.
static bool card_on(void) {
    return kept(MOY_KERNEL_NVS_CARD, 1);
}

bool screen_flipped(void) {
    return moy_board()->flips && kept(MOY_KERNEL_NVS_FLIP, 0);
}

static int card_up(const char **why) {
    if (s_fs != NULL) {
        return 0;
    }
    if (!card_on()) {
        *why = "turned off in Settings";
        return -1;
    }
    uint32_t sectors;
    const char *what = "";
    if (moy_sd_card_up(&sectors, &what) != 0) {
        *why = "no card";
        return -1;
    }
    if (s_pdrv == 0xFF && (ff_diskio_get_drive(&s_pdrv) != ESP_OK || s_pdrv == 0xFF)) {
        *why = "no FatFS drive";
        return -1;
    }
    ff_diskio_register(s_pdrv, &DISK);
    s_drv[0] = (char)('0' + s_pdrv);
    s_drv[1] = ':';
    s_drv[2] = 0;
    s_fs = moy_kalloc(sizeof(FATFS), MOY_LIFE_KEPT, MOY_KMEM_ZERO);
    if (s_fs == NULL || f_mount(s_fs, s_drv, 1) != FR_OK) {
        moy_kfree(s_fs);
        s_fs = NULL;
        ff_diskio_unregister(s_pdrv);
        moy_sd_card_release();
        *why = "no filesystem the installer reads";
        return -1;
    }
    return 0;
}

void card_down(void) {
    if (s_open) {
        f_close(&s_bin);
        s_open = false;
    }
    if (s_fs != NULL) {
        f_mount(NULL, s_drv, 0);
        moy_kfree(s_fs);
        s_fs = NULL;
        ff_diskio_unregister(s_pdrv);
    }
    moy_sd_card_release();
}

int card_find(const char *stem, char *manifest, size_t cap, size_t *mn, uint32_t *bin_len,
              const char **why) {
    if (card_up(why) != 0) {
        return 0;
    }
    static char said[48];
    char p[40], name[16];
    FIL f;
    UINT got = 0;
    snprintf(name, sizeof(name), "%s.json", stem);
    path(p, sizeof(p), name);
    FRESULT r = f_open(&f, p, FA_READ);
    if (r != FR_OK) {
        snprintf(said, sizeof(said), "no update/%s", name);
        *why = said;
        if (r != FR_NO_FILE && r != FR_NO_PATH) {
            card_down();            // not an answer from a card: pulled, or failing
            *why = "the card does not read";
        }
        return 0;
    }
    r = f_read(&f, manifest, cap, &got);
    f_close(&f);
    if (r != FR_OK) {
        *why = "a manifest on the card does not read";
        return 0;
    }
    *mn = got;
    snprintf(name, sizeof(name), "%s.bin", stem);
    path(p, sizeof(p), name);
    if (f_stat(p, &s_info) != FR_OK) {
        snprintf(said, sizeof(said), "no update/%s", name);
        *why = said;
        return 0;
    }
    if (s_open) {
        f_close(&s_bin);
        s_open = false;
    }
    if (f_open(&s_bin, p, FA_READ) != FR_OK) {
        *why = "an image on the card does not open";
        return 0;
    }
    s_open = true;
    *bin_len = (uint32_t)s_info.fsize;
    return 1;
}

int card_file(const char *name, char *buf, size_t cap, size_t *n) {
    const char *why;
    if (card_up(&why) != 0) {
        return -1;
    }
    char p[64];
    snprintf(p, sizeof(p), "%s/%s", s_drv, name);
    FIL f;
    UINT got = 0;
    if (f_open(&f, p, FA_READ) != FR_OK) {
        return -1;
    }
    FRESULT r = f_read(&f, buf, cap, &got);
    f_close(&f);
    if (r != FR_OK) {
        return -1;
    }
    *n = got;
    return 0;
}

uint32_t card_tag(void) {
    return ((uint32_t)s_info.fdate << 16 | s_info.ftime) ^ (uint32_t)s_info.fsize ^ 1u;
}

int card_read(uint32_t off, uint8_t *buf, size_t n) {
    UINT got = 0;
    if (!s_open || f_lseek(&s_bin, off) != FR_OK || f_read(&s_bin, buf, n, &got) != FR_OK
        || got != n) {
        return -1;
    }
    return 0;
}

// The update folder, as moy_install_consume asks for it.
static int c_has(void *ctx, const char *name) {
    (void)ctx;
    char p[40];
    FILINFO i;
    path(p, sizeof(p), name);
    return f_stat(p, &i) == FR_OK;
}

static int c_drop(void *ctx, const char *name) {
    (void)ctx;
    char p[40];
    path(p, sizeof(p), name);
    return f_unlink(p) == FR_OK ? 0 : -1;
}

static int c_rename(void *ctx, const char *from, const char *to) {
    (void)ctx;
    char a[40], b[40];
    path(a, sizeof(a), from);
    path(b, sizeof(b), to);
    return f_rename(a, b) == FR_OK ? 0 : -1;
}

void card_consume(bool previous) {
    static const moy_inst_card_t ops = {.has = c_has, .drop = c_drop, .rename = c_rename};
    if (s_open) {
        f_close(&s_bin);
        s_open = false;
    }
    if (previous) {
        moy_install_restored(&ops);
    } else {
        moy_install_consume(&ops);
    }
}

void card_disown(void) {
    c_drop(NULL, "cur.json");
}
