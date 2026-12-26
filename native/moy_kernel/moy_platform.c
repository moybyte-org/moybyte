// moy_platform: a board's mutex (moy_platform.h has the rule).

#include "moy_platform.h"

#ifdef MOY_ON_BOARD
#include <stdlib.h>

#include "moy_kmem.h"

#ifdef MOY_HAS_PSRAM
// The control block is made here, outside any lock, and the first to publish
// its handle wins; a loser's is given back. The handle is the block.
static SemaphoreHandle_t made(moy_mutex_t *m) {
    SemaphoreHandle_t h = __atomic_load_n(&m->h, __ATOMIC_ACQUIRE);
    if (h != NULL) {
        return h;
    }
    StaticSemaphore_t *buf = moy_kalloc(sizeof *buf, MOY_LIFE_KEPT, MOY_KMEM_PSRAM | MOY_KMEM_INTERNAL_OK);
    if (buf == NULL) {
        abort();
    }
    SemaphoreHandle_t fresh = m->recursive ? xSemaphoreCreateRecursiveMutexStatic(buf)
        : xSemaphoreCreateMutexStatic(buf);
    if (!__atomic_compare_exchange_n(&m->h, &h, fresh, false, __ATOMIC_ACQ_REL,
                                     __ATOMIC_ACQUIRE)) {
        vSemaphoreDelete(fresh);
        moy_kfree(buf);
    }
    return __atomic_load_n(&m->h, __ATOMIC_ACQUIRE);
}
#else
static portMUX_TYPE s_made = portMUX_INITIALIZER_UNLOCKED;

static SemaphoreHandle_t made(moy_mutex_t *m) {
    if (m->h == NULL) {
        portENTER_CRITICAL(&s_made);
        if (m->h == NULL) {
            m->h = m->recursive ? xSemaphoreCreateRecursiveMutexStatic(&m->buf)
                : xSemaphoreCreateMutexStatic(&m->buf);
        }
        portEXIT_CRITICAL(&s_made);
    }
    return m->h;
}
#endif

void moy_mutex_init(moy_mutex_t *m, bool recursive) {
    m->h = NULL;
    m->recursive = recursive;
}

void moy_mutex_lock(moy_mutex_t *m) {
    if (m->recursive) {
        xSemaphoreTakeRecursive(made(m), portMAX_DELAY);
    } else {
        xSemaphoreTake(made(m), portMAX_DELAY);
    }
}

bool moy_mutex_trylock(moy_mutex_t *m) {
    return (m->recursive ? xSemaphoreTakeRecursive(made(m), 0)
            : xSemaphoreTake(made(m), 0)) == pdTRUE;
}

bool moy_mutex_lock_ms(moy_mutex_t *m, uint32_t ms) {
    return (m->recursive ? xSemaphoreTakeRecursive(made(m), moy_ticks_by(ms))
            : xSemaphoreTake(made(m), moy_ticks_by(ms))) == pdTRUE;
}

void moy_mutex_unlock(moy_mutex_t *m) {
    if (m->recursive) {
        xSemaphoreGiveRecursive(m->h);
    } else {
        xSemaphoreGive(m->h);
    }
}

void moy_mutex_destroy(moy_mutex_t *m) {
    if (m->h != NULL) {
        vSemaphoreDelete(m->h);
#ifdef MOY_HAS_PSRAM
        moy_kfree((void *)m->h);
#endif
        m->h = NULL;
    }
}
#endif
