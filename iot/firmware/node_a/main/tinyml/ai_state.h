#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "ai_bridge.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    AI_SOURCE_PZEM_REAL = 0,
    AI_SOURCE_SIM_HIGH_60W = 1,
    AI_SOURCE_SIM_LOW_5W = 2
} ai_source_t;

typedef struct {
    uint64_t sample_ms;
    uint32_t sequence;
    ai_source_t source;
    float raw_power_w;
    float input_power_w;
    int64_t inference_us;
    energy_ai_result_t result;
} ai_state_record_t;

typedef struct {
    bool seen;
    bool fresh;
    bool decision_valid;
    uint64_t age_ms;
    ai_state_record_t last;
} ai_state_snapshot_t;

/* Call once from app_main, before creating processing_task or any readers. */
bool ai_state_init(void);
/* Call from processing_task after EVERY update, including non-ready results. */
void ai_state_publish(const ai_state_record_t *record);
/* Copies state; does not remove it. Task context only, never ISR/callback. */
bool ai_state_snapshot(ai_state_snapshot_t *out);

#ifdef __cplusplus
}
#endif
