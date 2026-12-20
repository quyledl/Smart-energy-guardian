#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    ENERGY_AI_WARMING_UP = 0,
    ENERGY_AI_READY,
    ENERGY_AI_INVALID_SAMPLE,
    ENERGY_AI_DISCONTINUITY
} energy_ai_status_t;

typedef struct {
    energy_ai_status_t status;
    bool ready;

    float mean_power_w;
    const char *load_class;
    float high_power_limit_w;
    uint8_t transition_count;

    bool alarm_active;
    bool alarm_started;
    bool alarm_cleared;
} energy_ai_result_t;

/* One PZEM fan/adapter stream. Reset before processing_task; only that task updates it. */
void energy_ai_reset(void);
energy_ai_result_t energy_ai_process(uint64_t timestamp_ms, uint32_t sequence,
                                     float power_w, bool valid);
const char *energy_ai_model_version(void);
const char *energy_ai_status_name(energy_ai_status_t status);
size_t energy_ai_context_bytes(void);

#ifdef __cplusplus
}
#endif
