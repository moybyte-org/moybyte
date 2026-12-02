#ifndef H_STUB_FREERTOS_TASK_H
#define H_STUB_FREERTOS_TASK_H

#include "freertos/FreeRTOS.h"

typedef void *TaskHandle_t;
typedef void (*TaskFunction_t)(void *);

uint32_t ulTaskNotifyTake(BaseType_t xClearCountOnExit, TickType_t xTicksToWait);
void vTaskNotifyGiveFromISR(TaskHandle_t xTaskToNotify,
                            BaseType_t *pxHigherPriorityTaskWoken);
void vTaskDelete(TaskHandle_t xTaskToDelete);
void xTaskNotifyGive(TaskHandle_t xTaskToNotify);
void vTaskDelay(TickType_t xTicksToDelay);
// The task a scenario plays (h_be_task), NULL until one is named.
TaskHandle_t xTaskGetCurrentTaskHandle(void);

#endif // H_STUB_FREERTOS_TASK_H
