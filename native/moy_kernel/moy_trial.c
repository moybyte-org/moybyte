// The trial's decisions (moy_trial.h), with no board in them.

#include "moy_trial.h"

#include <string.h>

int moy_trial_boot(moy_trial_rec_t *rec, const uint8_t elf[32], bool restored) {
    if (rec == NULL || rec->ver != MOY_TRIAL_VER) {
        return MOY_TRIAL_NONE;
    }
    if (rec->phase != MOY_TRIAL_ARMED) {
        return rec->phase;
    }
    if (memcmp(elf, rec->new_elf, 32) == 0) {
        if (rec->why != MOY_TRIAL_FELL) {
            return MOY_TRIAL_ENDING;
        }
        if (rec->starts < 255) {
            rec->starts++;
        }
        return MOY_TRIAL_ON;
    }
    if (memcmp(elf, rec->old_elf, 32) != 0) {
        rec->phase = MOY_TRIAL_OTHER;
        return rec->phase;
    }
    if (rec->starts == 0 && !restored) {
        rec->why = MOY_TRIAL_UNINSTALLED;
    }
    rec->phase = MOY_TRIAL_BACK;
    return rec->phase;
}

bool moy_trial_due(uint32_t s) {
    return s >= MOY_TRIAL_S;
}
