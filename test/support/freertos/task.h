#pragma once
#include "FreeRTOS.h"
#include <stddef.h>
BaseType_t xTaskCreate(void (*function)(void *), const char *name, unsigned stack,
                     void *parameters, unsigned priority, void *handle);
void vTaskDelay(uint32_t ticks);
