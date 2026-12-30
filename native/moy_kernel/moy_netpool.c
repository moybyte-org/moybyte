// moy_netpool: the Wi-Fi driver's and lwIP's small blocks from the net's pool
// (moy_netpool.h has the rule, moy_kmem.c the pool).

#include "moy_netpool.h"

#if defined(MOY_ON_BOARD) && CONFIG_SPIRAM_TRY_ALLOCATE_WIFI_LWIP

#include <string.h>

#include "esp_private/wifi_os_adapter.h"
#include "lwip/mem.h"

#include "moy_log.h"
#include "moy_nvs.h"

// The driver mallocs its frames and callocs its state (up to 4.5 KB).
#define SMALL 1024u
#define STATE 5120u

#ifdef MOY_NETPOOL

static void *(*s_malloc)(size_t), *(*s_calloc)(size_t, size_t);

static void *wifi_small(size_t n) {
    void *p = n <= SMALL ? moy_netpool_take(n, false) : NULL;
    return p != NULL ? p : s_malloc(n);
}

static void *wifi_state(size_t k, size_t n) {
    size_t all;
    if (__builtin_mul_overflow(k, n, &all)) {
        return NULL;
    }
    void *p = all <= STATE ? moy_netpool_take(all, true) : NULL;
    return p != NULL ? p : s_calloc(k, n);
}

static void *wifi_zeroed(size_t n) {
    return wifi_state(1, n);
}

// The driver's NVS handles, each a small PSRAM block inside ESP-IDF's NVS, are
// opened once, at the boot's first initialising (moy_wifi.c's radio_locks),
// and kept for every later one.
#define HANDLES 4u

static struct {
    char ns[NVS_NS_NAME_MAX_SIZE];
    unsigned mode;
    uint32_t h;
} s_nvs[HANDLES];

static int kept_open(const char *ns, unsigned mode, uint32_t *out) {
    unsigned i = 0;
    while (i < HANDLES && s_nvs[i].h != 0u && (s_nvs[i].mode != mode || strcmp(s_nvs[i].ns, ns) != 0)) {
        i++;
    }
    if (i < HANDLES && s_nvs[i].h != 0u) {
        *out = s_nvs[i].h;
        return ESP_OK;
    }
    int e = moy_nvs_open(ns, (nvs_open_mode_t)mode, out);
    if (e == ESP_OK && i < HANDLES && strlen(ns) < sizeof(s_nvs[i].ns)) {
        strcpy(s_nvs[i].ns, ns);
        s_nvs[i].mode = mode;
        s_nvs[i].h = *out;
    }
    return e;
}

static void kept_close(uint32_t h) {
    for (unsigned i = 0; i < HANDLES; i++) {
        if (s_nvs[i].h == h) {
            return;
        }
    }
    nvs_close(h);
}

void moy_netpool_wifi(void) {
    if (s_malloc != NULL) {
        return;
    }
    s_malloc = g_wifi_osi_funcs._wifi_malloc;
    s_calloc = g_wifi_osi_funcs._wifi_calloc;
    g_wifi_osi_funcs._wifi_malloc = wifi_small;
    g_wifi_osi_funcs._wifi_calloc = wifi_state;
    g_wifi_osi_funcs._wifi_zalloc = wifi_zeroed;
    g_wifi_osi_funcs._nvs_open = kept_open;
    g_wifi_osi_funcs._nvs_close = kept_close;
}

void moy_netpool_frame(void) {
    static bool said;
    size_t size, used, high;
    uint32_t misses;
    if (said || !moy_netpool_stats(&size, &used, &high, &misses) || misses == 0u) {
        return;
    }
    said = true;
    moy_log_say(MOY_LOG_WARNING, MOY_LOG_KERNEL,
                "the net's pool is full (%u of %u bytes): the next small blocks lie in PSRAM's own heap",
                (unsigned)high, (unsigned)size);
}
#endif

// micropython.cmake wraps it wherever lwIP's blocks are PSRAM's.
void *__real_mem_malloc(mem_size_t n);

void *__wrap_mem_malloc(mem_size_t n) {
    #ifdef MOY_NETPOOL
    void *p = n <= SMALL ? moy_netpool_take(n, false) : NULL;
    if (p != NULL) {
        return p;
    }
    #endif
    return __real_mem_malloc(n);
}

#endif
