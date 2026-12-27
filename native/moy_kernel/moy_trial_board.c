// The trial's board half (moy_trial.h): its record in NVS, the boot data, the
// previous image on the card, and the clock's task.

#include "moy_trial.h"

#if MOY_TRIAL

#include <errno.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>

#include "esp_app_desc.h"
#include "esp_ota_ops.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "moy_fs.h"
#include "moy_kmem.h"
#include "moy_nvs.h"
#include "moy_ota.h"
#include "moy_sha256.h"
#include "moy_tasks.h"
#include "moy_vol.h"

#define PIECE 8192u                         // the card's read

static moy_trial_rec_t s_rec;
static atomic_int s_phase;                  // MOY_TRIAL_*
static atomic_bool s_held;
static uint8_t s_given;

static bool rec_write(void) {
    nvs_handle_t h;
    if (moy_nvs_open(MOY_INSTALLER_NVS, NVS_READWRITE, &h) != ESP_OK) {
        return false;
    }
    bool ok = nvs_set_blob(h, MOY_TRIAL_NVS, &s_rec, sizeof s_rec) == ESP_OK
        && nvs_commit(h) == ESP_OK;
    nvs_close(h);
    return ok;
}

// The previous image on the card, read whole: what the installer needs to write
// it back is there.
static bool old_reads(void) {
    int in = moy_vol_gate_enter(MOY_TRIAL_OLD_BIN);
    if (in < 0) {
        return false;
    }
    moy_vol_t v;
    const char *rest;
    moy_vol_file_t *f = NULL;
    uint8_t *buf = moy_kalloc(PIECE, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK);
    bool ok = buf != NULL && moy_fs_exists(MOY_TRIAL_OLD_JSON)
        && moy_vol_at(MOY_TRIAL_OLD_BIN, &v, &rest) == 0
        && moy_vol_open(&v, rest, MOY_VOL_READ, &f) == 0;
    if (ok) {
        moy_sha256_t sha;
        moy_sha256_init(&sha);
        uint32_t n = 0;
        size_t got = 0;
        while ((ok = moy_vol_read(f, buf, PIECE, &got) == 0) && got > 0) {
            moy_sha256_update(&sha, buf, got);
            n += (uint32_t)got;
        }
        uint8_t out[32];
        moy_sha256_final(&sha, out);
        ok = moy_vol_close(f) == 0 && ok && n == s_rec.old_size
            && memcmp(out, s_rec.old_sha, 32) == 0;
    }
    moy_kfree(buf);
    moy_vol_gate_leave(in);
    return ok;
}

// This image marked bad and the console restarted: the installer writes the
// previous one back. Returns only where the boot data would not take it.
static void go_back(void) {
    fflush(stdout);
    esp_err_t e = esp_ota_mark_app_invalid_rollback_and_reboot();
    printf("Moybyte trial: the boot data refused (%s)\n", esp_err_to_name(e));
}

int moy_trial_end(int why) {
    int on = MOY_TRIAL_ON;
    if (!atomic_compare_exchange_strong(&s_phase, &on, MOY_TRIAL_ENDING)) {
        return -EINVAL;                     // kept a moment ago, or no trial
    }
    int rc = -EIO;
    if (!old_reads()) {
        printf("Moybyte trial: over, and the card's previous image does not read: staying\n");
        rc = -ENOENT;
    } else {
        s_rec.why = (uint8_t)why;
        if (rec_write()) {
            printf("Moybyte trial: over (%d), going back\n", why);
            go_back();
        }
        s_rec.why = MOY_TRIAL_FELL;
        rec_write();
    }
    atomic_store(&s_held, true);
    atomic_store(&s_phase, MOY_TRIAL_ON);
    return rc;
}

static void trial_task(void *arg) {
    (void)arg;
    while (atomic_load(&s_phase) == MOY_TRIAL_ON && !atomic_load(&s_held)
           && !moy_trial_due((uint32_t)(esp_timer_get_time() / 1000000))) {
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
    if (!atomic_load(&s_held)) {
        moy_trial_end(MOY_TRIAL_TIME);
    }
    moy_task_delete(MOY_TASK_TRIAL, NULL);
}

void moy_trial_begin(void) {
    nvs_handle_t h;
    if (moy_nvs_open(MOY_INSTALLER_NVS, NVS_READONLY, &h) != ESP_OK) {
        return;                             // no installer ever wrote here
    }
    size_t n = sizeof s_rec;
    uint32_t restored = 0;
    bool have = nvs_get_blob(h, MOY_TRIAL_NVS, &s_rec, &n) == ESP_OK && n == sizeof s_rec;
    nvs_get_u32(h, MOY_INSTALLER_RESTORED, &restored);
    nvs_get_u8(h, MOY_INSTALLER_GIVEN, &s_given);
    nvs_close(h);
    if (!have) {
        return;
    }
    moy_trial_rec_t was = s_rec;
    int phase = moy_trial_boot(&s_rec, esp_app_get_description()->app_elf_sha256, restored != 0);
    if (memcmp(&was, &s_rec, sizeof was) != 0) {
        rec_write();
    }
    if (phase == MOY_TRIAL_ENDING) {
        go_back();
        phase = MOY_TRIAL_ON;               // the clock tries again
    }
    atomic_store(&s_phase, phase);
    if (phase == MOY_TRIAL_ON) {
        printf("Moybyte trial: start %d, %u s to be kept\n", s_rec.starts, (unsigned)MOY_TRIAL_S);
        if (!moy_task_spawn(MOY_TASK_TRIAL, trial_task, NULL, NULL)) {
            go_back();                      // a trial with no clock would never end
        }
    }
}

bool moy_trial_on(void) {
    int p = atomic_load(&s_phase);
    return p == MOY_TRIAL_ON || p == MOY_TRIAL_ENDING;
}

void moy_trial_info(moy_trial_info_t *out) {
    *out = (moy_trial_info_t){
        .phase = moy_trial_on() ? MOY_TRIAL_ON : atomic_load(&s_phase),
        .why = s_rec.why,
        .starts = s_rec.starts,
        .s = (uint32_t)(esp_timer_get_time() / 1000000),
        .given = s_given,
        .held = atomic_load(&s_held),
    };
}

int moy_trial_arm(const uint8_t new_elf[32], const uint8_t old_sha[32], uint32_t old_size) {
    if (moy_trial_on()) {
        return -EBUSY;
    }
    // The tag of the last image written back goes: this trial may need it again.
    nvs_handle_t h;
    if (moy_nvs_open(MOY_INSTALLER_NVS, NVS_READWRITE, &h) != ESP_OK) {
        return -EIO;
    }
    esp_err_t e = nvs_erase_key(h, MOY_INSTALLER_RESTORED);
    nvs_close(h);
    if (e != ESP_OK && e != ESP_ERR_NVS_NOT_FOUND) {
        return -EIO;
    }
    s_rec = (moy_trial_rec_t){.ver = MOY_TRIAL_VER, .phase = MOY_TRIAL_ARMED, .old_size = old_size};
    memcpy(s_rec.old_elf, esp_app_get_description()->app_elf_sha256, 32);
    memcpy(s_rec.new_elf, new_elf, 32);
    memcpy(s_rec.old_sha, old_sha, 32);
    if (!rec_write()) {
        return -EIO;
    }
    atomic_store(&s_phase, MOY_TRIAL_ARMED);
    return 0;
}

int moy_trial_disarm(void) {
    if (moy_trial_on()) {
        return -EBUSY;
    }
    memset(&s_rec, 0, sizeof s_rec);
    atomic_store(&s_phase, MOY_TRIAL_NONE);
    return rec_write() ? 0 : -EIO;
}

int moy_trial_keep(void) {
    int on = MOY_TRIAL_ON;
    if (!atomic_compare_exchange_strong(&s_phase, &on, MOY_TRIAL_KEPT)) {
        return -EINVAL;
    }
    // The record first: a power cut before the boot data is written leaves an
    // image that confirms itself at its next start.
    s_rec.phase = MOY_TRIAL_KEPT;
    if (!rec_write()) {
        s_rec.phase = MOY_TRIAL_ARMED;
        atomic_store(&s_phase, MOY_TRIAL_ON);
        return -EIO;
    }
    atomic_store(&s_held, false);
    return esp_ota_mark_app_valid_cancel_rollback() == ESP_OK ? 0 : -EIO;
}

#endif // MOY_TRIAL
