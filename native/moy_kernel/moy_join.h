// moy_join: a pthread joined once it has ended. Apart from moy_platform.h,
// because pthread.h brings unistd.h's names into every file that takes it.
//
// moy_join(t, &task) joins the pthread `t` once it has ended:
// `task` is the task the thread records as it starts (its first statement
// writes xTaskGetCurrentTaskHandle() there; NULL until then), and on a board
// the join waits until the pthread wrapper's exit has suspended it. ESP-IDF's
// pthread_join waits on its caller's task notification, which every notifier
// of that task gives as well (the kernel's queues wake the VM's task so,
// moy_sync.h), and then deletes the thread's task as it stands: a join woken
// early deleted a compiled run's thread mid-pass with its locks and its pool
// (the Guition S3, 2026-12-19). With threads, a plain pthread_join.
#ifndef MOY_JOIN_H
#define MOY_JOIN_H

#include "moy_platform.h"

#include <pthread.h>

static inline void moy_join(pthread_t t, void *volatile *task) {
#if defined(MOY_ON_BOARD)
    while (*task == NULL || eTaskGetState((TaskHandle_t)*task) != eSuspended) {
        vTaskDelay(1);
    }
#else
    (void)task;
#endif
    pthread_join(t, NULL);
}

#endif // MOY_JOIN_H
