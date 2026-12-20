#pragma once

#include <stdint.h>
#include <stdbool.h>

typedef struct
{
    uint64_t uptime_ms;
    uint32_t sequence;
    uint8_t channel_id;

    float voltage_v;
    float current_a;
    float power_w;
    float energy_kwh;
    float frequency_hz;
    float power_factor;

    bool valid;

} energy_sample_t;