#include "ai_state.h"

#include <math.h>
#include <string.h>
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

#define AI_STATE_MAX_AGE_MS UINT64_C(6000)

static SemaphoreHandle_t s_mutex;
static bool s_seen;
static ai_state_record_t s_last;

bool ai_state_init(void)
{
    if (s_mutex != NULL) return true;
    s_mutex = xSemaphoreCreateMutex();
    return s_mutex != NULL;
}

void ai_state_publish(const ai_state_record_t *record)
{
    configASSERT(s_mutex != NULL);
    configASSERT(record != NULL);
    if (xSemaphoreTake(s_mutex, portMAX_DELAY) != pdTRUE) return;
    s_last = *record;
    s_seen = true;
    xSemaphoreGive(s_mutex);
}

bool ai_state_snapshot(ai_state_snapshot_t *out)
{
    if (out == NULL) return false;
    memset(out, 0, sizeof(*out));
    if (s_mutex == NULL) return false;
    if (xSemaphoreTake(s_mutex, portMAX_DELAY) != pdTRUE) return false;
    out->seen = s_seen;
    out->last = s_last;
    xSemaphoreGive(s_mutex);

    if (!out->seen) return false;
    uint64_t now_ms = (uint64_t)(esp_timer_get_time() / 1000);
    if (now_ms < out->last.sample_ms) return true;
    out->age_ms = now_ms - out->last.sample_ms;
    out->fresh = out->age_ms <= AI_STATE_MAX_AGE_MS;
    const energy_ai_result_t *r = &out->last.result;
    out->decision_valid =
    out->fresh &&
        r->ready &&
        r->status == ENERGY_AI_READY &&
        isfinite(r->mean_power_w) &&
        isfinite(r->high_power_limit_w) &&
        r->load_class != NULL &&
        r->transition_count <= 7;
    return true;
}
