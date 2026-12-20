#pragma once
#include "energy_types.h"

/* Task context, immediately after process_ai_sample(). One JSON line per sample. */
void telemetry_json_print(const energy_sample_t *s);
