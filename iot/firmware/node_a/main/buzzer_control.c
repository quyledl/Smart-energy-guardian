#include "buzzer_control.h"
#include <stdint.h>

#include "driver/gpio.h"

#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "esp_timer.h"

#define BUZZER_GPIO GPIO_NUM_8

#define BUZZER_ON  0
#define BUZZER_OFF 1

static bool alarm_active = false;

static bool buzzer_muted = false;

static bool buzzer_active = false;

static SemaphoreHandle_t buzzer_mutex = NULL;
static bool alarm_valid;
static int64_t alarm_updated_us;
#define ALARM_STALE_US INT64_C(6000000)

static bool fresh_alarm(void)
{
    int64_t age = esp_timer_get_time() - alarm_updated_us;
    return alarm_valid && age >= 0 && age <= ALARM_STALE_US;
}

static esp_err_t buzzer_apply_state(void)
{
    bool requested_state =
        fresh_alarm() && alarm_active && !buzzer_muted;

    esp_err_t err = gpio_set_level(
        BUZZER_GPIO,
        requested_state
            ? BUZZER_ON
            : BUZZER_OFF
    );

    if (err == ESP_OK)
    {
        buzzer_active = requested_state;
    }

    return err;
}

static void buzzer_watchdog(void *parameters)
{
    (void)parameters;
    while (1) {
        xSemaphoreTake(buzzer_mutex, portMAX_DELAY);
        buzzer_apply_state();
        xSemaphoreGive(buzzer_mutex);
        vTaskDelay(pdMS_TO_TICKS(100));
    }
}

esp_err_t buzzer_control_init(void)
{
    buzzer_mutex = xSemaphoreCreateMutex();

    if (buzzer_mutex == NULL)
    {
        return ESP_ERR_NO_MEM;
    }

    esp_err_t err = gpio_reset_pin(
        BUZZER_GPIO
    );

    if (err != ESP_OK)
    {
        return err;
    }

    err = gpio_set_level(
        BUZZER_GPIO,
        BUZZER_OFF
    );

    if (err != ESP_OK)
    {
        return err;
    }

    err = gpio_set_direction(
        BUZZER_GPIO,
        GPIO_MODE_OUTPUT
    );

    if (err != ESP_OK)
    {
        return err;
    }

    alarm_active = false;
    buzzer_muted = false;
    buzzer_active = false;

    err = buzzer_apply_state();
    if (err != ESP_OK) return err;
    return xTaskCreate(buzzer_watchdog, "buzzer_watchdog", 2048, NULL, 3, NULL) == pdPASS
        ? ESP_OK : ESP_ERR_NO_MEM;
}

esp_err_t buzzer_control_set_alarm(
    bool decision_valid,
    bool active)
{
    if (buzzer_mutex == NULL)
    {
        return ESP_ERR_INVALID_STATE;
    }

    if (xSemaphoreTake(
            buzzer_mutex,
            portMAX_DELAY
        ) != pdTRUE)
    {
        return ESP_FAIL;
    }

    bool previous_alarm = alarm_active;
    bool previous_valid = alarm_valid;
    int64_t previous_updated = alarm_updated_us;

    alarm_valid = decision_valid;
    alarm_updated_us = esp_timer_get_time();
    alarm_active = decision_valid && active;

    esp_err_t err = buzzer_apply_state();

    if (err != ESP_OK)
    {
        alarm_active = previous_alarm;
        alarm_valid = previous_valid;
        alarm_updated_us = previous_updated;
    }

    xSemaphoreGive(buzzer_mutex);

    return err;
}

esp_err_t buzzer_control_set_mute(bool muted)
{
    if (buzzer_mutex == NULL)
    {
        return ESP_ERR_INVALID_STATE;
    }

    if (xSemaphoreTake(
            buzzer_mutex,
            portMAX_DELAY
        ) != pdTRUE)
    {
        return ESP_FAIL;
    }

    bool previous_mute = buzzer_muted;

    buzzer_muted = muted;

    esp_err_t err = buzzer_apply_state();

    if (err != ESP_OK)
    {
        buzzer_muted = previous_mute;
    }

    xSemaphoreGive(buzzer_mutex);

    return err;
}

bool buzzer_control_get_mute(void)
{
    xSemaphoreTake(
        buzzer_mutex,
        portMAX_DELAY
    );

    bool result = buzzer_muted;

    xSemaphoreGive(buzzer_mutex);

    return result;
}

bool buzzer_control_get_active(void)
{
    xSemaphoreTake(
        buzzer_mutex,
        portMAX_DELAY
    );

    buzzer_apply_state();
    bool result = buzzer_active;

    xSemaphoreGive(buzzer_mutex);

    return result;
}

void buzzer_control_snapshot(bool *muted, bool *active)
{
    xSemaphoreTake(buzzer_mutex, portMAX_DELAY);
    buzzer_apply_state();
    *muted = buzzer_muted;
    *active = buzzer_active;
    xSemaphoreGive(buzzer_mutex);
}
