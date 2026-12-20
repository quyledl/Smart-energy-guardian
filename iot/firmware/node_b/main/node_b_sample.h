#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "ld2410_parser.h"

typedef struct {
    uint32_t sequence;
    uint64_t timestamp_ms;

    int8_t presence_out;
    bool presence_fresh;
    uint32_t presence_age_ms;

    bool presence;
    bool presence_valid;
    uint8_t target_state;

    ld2410_link_state_t radar_health;
    uint32_t radar_age_ms;
    uint32_t radar_frames;
    uint32_t radar_rejected;
    uint32_t radar_rx_bytes;

    float lux;
    bool lux_valid;
    uint32_t lux_age_ms;
} node_b_sample_t;