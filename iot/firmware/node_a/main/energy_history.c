
#include "energy_history.h"

#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

// Mang luu 30 mau
static energy_sample_t history[ENERGY_HISTORY_CAPACITY];

// Vi tri ghi tiep theo
static size_t head = 0;

// So mau hien dang luu
static size_t count = 0;

// Mutex bao ve bo dem
static SemaphoreHandle_t history_mutex = NULL;

bool energy_history_init(void)
{
    if (history_mutex != NULL)
    {
        return true;
    }

    history_mutex = xSemaphoreCreateMutex();

    return history_mutex != NULL;
}

bool energy_history_add(const energy_sample_t *sample)
{
    if (sample == NULL || history_mutex == NULL)
    {
        return false;
    }

    if (xSemaphoreTake(history_mutex, portMAX_DELAY) != pdTRUE)
    {
        return false;
    }

    // Ghi du lieu vao vi tri hien tai
    history[head] = *sample;

    // Chuyen sang vi tri tiep theo
    head = (head + 1) % ENERGY_HISTORY_CAPACITY;

    // Tang so mau cho den khi day
    if (count < ENERGY_HISTORY_CAPACITY)
    {
        count++;
    }

    xSemaphoreGive(history_mutex);
    return true;
}

size_t energy_history_snapshot(
    energy_sample_t *output,
    size_t max_items
)
{
    if (output == NULL ||
        max_items == 0 ||
        history_mutex == NULL)
    {
        return 0;
    }

    if (xSemaphoreTake(history_mutex, portMAX_DELAY) != pdTRUE)
    {
        return 0;
    }

    // Chi sao chep toi da max_items mau
    size_t n = count < max_items ? count : max_items;

    // Vi tri mau cu nhat trong n mau can lay
    size_t start =
        (head + ENERGY_HISTORY_CAPACITY - n)
        % ENERGY_HISTORY_CAPACITY;

    for (size_t i = 0; i < n; i++)
    {
        size_t index =
            (start + i) % ENERGY_HISTORY_CAPACITY;

        output[i] = history[index];
    }

    xSemaphoreGive(history_mutex);

    return n;
}
