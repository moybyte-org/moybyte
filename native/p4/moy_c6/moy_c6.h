// moy_c6 -- a P4's ESP-NOW over ESP-Hosted (modmoy_c6.c): what the rest of
// the kernel may ask it.
#ifndef MOYBYTE_MOY_C6_H
#define MOYBYTE_MOY_C6_H

#include <stdbool.h>
#include <stdint.h>

// The longest ESP-NOW frame the C6's slave carries: 1470 from shim 4 (v2
// frames), otherwise 250. native/moy_net/moy_link.c reaches it weakly.
uint32_t moy_c6_frame_max(void);

// Whether every frame esp_now_send queued has been handed to the slave (the
// link's flush before a channel or rate move waits for it, weakly too).
bool moy_c6_tx_idle(void);

// The slave's messages listened for, at the boot (moy_wifi_reserve, weakly
// too): ESP-Hosted makes that list's lock at the first listener and keeps it,
// and a session's first ESP-NOW start left it in the internal heap's middle.
void moy_c6_reserve(void);

#endif
