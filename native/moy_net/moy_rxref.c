// THE PACKET REFERENCES. Each packet the station receives waits in lwIP as a
// 28-byte reference to the driver's buffer (ESP-IDF's esp_pbuf_allocate) for as
// long as its reader leaves it there: a paused reader, a stream buffered
// ahead, holds dozens. From the general heap they landed between the caches,
// and kept the pieces apart once a launch had dropped those: 40 of them,
// 1.2 KB, cost Doom 7 to 10 of the 64 KB pages it launches into (#389,
// experiments/psram_census). So they have a pool of their own, made at the
// boot; past it a reference comes from the heap as ESP-IDF makes it, and no
// packet is refused for the pool's sake.
//
// The call is wrapped at the link (micropython.cmake), for the radio on the
// chip and a companion's alike. A Zero (MOY_NET_WIFI_OWN) launches into no such
// pages and keeps ESP-IDF's own.

#include "moy_cold.h"
#include "moy_rxref.h"

#include "moy_kmem.h"
#include "moy_net.h"
#include "moy_platform.h"

#include "esp_netif.h"
#include "esp_netif_net_stack.h"
#include "freertos/FreeRTOS.h"
#include "lwip/pbuf.h"

struct pbuf *__real_esp_pbuf_allocate(esp_netif_t *netif, void *buffer, size_t len, void *l2);

#if MOY_HAS_PSRAM && !(defined(MOY_NET_WIFI_OWN) && MOY_NET_WIFI_OWN)

typedef struct {
    struct pbuf_custom p;               // first: lwIP hands this back
    esp_netif_t *netif;
    void *l2;
} ref_t;

static ref_t *s_refs;
static uint32_t s_free[MOY_RXREF_WORDS];
static portMUX_TYPE s_lock = portMUX_INITIALIZER_UNLOCKED;

void moy_rxref_reserve(void) {
    if (s_refs == NULL) {
        moy_rxref_init(s_free);
        s_refs = moy_kalloc(sizeof(ref_t) * MOY_RXREF_N, MOY_LIFE_BOARD, MOY_KMEM_PSRAM);
    }
}

static void ref_free(struct pbuf *p) {
    ref_t *r = (ref_t *)p;
    esp_netif_free_rx_buffer(r->netif, r->l2);
    portENTER_CRITICAL(&s_lock);
    moy_rxref_give(s_free, (int)(r - s_refs));
    portEXIT_CRITICAL(&s_lock);
}

struct pbuf *__wrap_esp_pbuf_allocate(esp_netif_t *netif, void *buffer, size_t len, void *l2) {
    int slot = -1;
    if (s_refs != NULL) {
        portENTER_CRITICAL(&s_lock);
        slot = moy_rxref_take(s_free);
        portEXIT_CRITICAL(&s_lock);
    }
    if (slot < 0) {
        return __real_esp_pbuf_allocate(netif, buffer, len, l2);
    }
    ref_t *r = &s_refs[slot];
    r->p.custom_free_function = ref_free;
    r->netif = netif;
    r->l2 = l2;
    // Refused only for a payload shorter than `len`, and the two are one here.
    return pbuf_alloced_custom(PBUF_RAW, len, PBUF_REF, &r->p, buffer, len);
}

#else

void moy_rxref_reserve(void) {
}

struct pbuf *__wrap_esp_pbuf_allocate(esp_netif_t *netif, void *buffer, size_t len, void *l2) {
    return __real_esp_pbuf_allocate(netif, buffer, len, l2);
}

#endif
