// moy_usb_keep.h: the USB host library's blocks kept across a stop.
#include "moy_platform.h"

#if defined(MOY_USB_KEEP_TEST) || defined(CONFIG_IDF_TARGET_ESP32P4)
#include "moy_usb_keep.h"

#include <string.h>

#include "esp_heap_caps.h"
#include "freertos/FreeRTOS.h"
#include "moy_kmem.h"

// A parked block's first words, so a parked one costs nothing beside itself.
typedef struct parked {
    struct parked *next;
    size_t size;
} parked_t;

// How much larger than what is asked a block may be: what the heap leaves on
// one, no room for a block of its own, so no small ask takes another's larger.
#define SLACK 16u

static parked_t *s_parked;
static bool s_on;
static portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;

void *moy_usb_keep_take(size_t size) {
    size = size > sizeof(parked_t) ? size : sizeof(parked_t);
    parked_t **best = NULL;
    portENTER_CRITICAL(&s_mux);
    for (parked_t **at = &s_parked; *at != NULL; at = &(*at)->next) {
        size_t has = (*at)->size;
        if (has >= size && has - size <= SLACK && (best == NULL || has < (*best)->size)) {
            best = at;
        }
    }
    parked_t *p = best != NULL ? *best : NULL;
    if (p != NULL) {
        *best = p->next;
    }
    portEXIT_CRITICAL(&s_mux);
    if (p != NULL) {
        return memset(p, 0, size);
    }
    // Where the library's own calloc puts it. MOY_KMEM_INTERNAL would ask a
    // P4 for DMA memory, whose every block is whole cache lines: 128 bytes for
    // a semaphore's 84.
    return moy_kalloc(size, MOY_LIFE_KEPT, MOY_KMEM_LIBC | MOY_KMEM_ZERO);
}

void moy_usb_keep_give(void *p) {
    if (p == NULL) {
        return;
    }
    size_t size = heap_caps_get_allocated_size(p);
    portENTER_CRITICAL(&s_mux);
    bool on = s_on;
    if (on) {
        parked_t *b = p;
        b->size = size;
        b->next = s_parked;
        s_parked = b;
    }
    portEXIT_CRITICAL(&s_mux);
    if (!on) {
        moy_kfree(p);
    }
}

static intr_handle_t s_intr;
static int s_intr_source;
static intr_handler_t s_intr_fn;
static void *s_intr_arg;

static void intr_main(void *arg) {
    (void)arg;
    s_intr_fn(s_intr_arg);
}

esp_err_t moy_usb_keep_intr(int source, int flags, intr_handler_t fn, void *arg, intr_handle_t *out) {
    if (s_intr != NULL && s_intr_source != source) {
        return esp_intr_alloc(source, flags, fn, arg, out);
    }
    s_intr_fn = fn;
    s_intr_arg = arg;
    s_intr_source = source;
    esp_err_t err = s_intr != NULL ? ESP_OK : esp_intr_alloc(source, flags, intr_main, NULL, &s_intr);
    *out = s_intr;
    return err;
}

esp_err_t moy_usb_keep_intr_end(intr_handle_t h) {
    if (h == s_intr && h != NULL) {
        if (s_on) {
            return esp_intr_disable(h);
        }
        s_intr = NULL;
    }
    return esp_intr_free(h);
}

void moy_usb_keep(bool on) {
    portENTER_CRITICAL(&s_mux);
    parked_t *left = on && !s_on ? s_parked : NULL;
    if (left != NULL) {
        s_parked = NULL;
    }
    s_on = on;
    portEXIT_CRITICAL(&s_mux);
    while (left != NULL) {
        parked_t *next = left->next;
        moy_kfree(left);
        left = next;
    }
}
#endif
