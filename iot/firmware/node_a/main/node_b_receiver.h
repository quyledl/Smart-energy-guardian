#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "seg_b_protocol.h"

typedef struct {
    bool seen;
    bool link_fresh;
    bool presence_valid_now;
    bool lux_valid_now;
    bool out_fresh_now;
    uint64_t receive_age_ms;
    bool absence_valid_now;
    uint64_t absence_ms;
    /* Historical snapshot; use *_now flags before presenting its values as current. */
    seg_b_data_t last_sample;
} node_b_snapshot_t;

/* Call once after wifi_station_init(). Creates its own queue, mutex and task. */
void node_b_receiver_init(const uint8_t node_b_mac[6]);

/* Each caller obtains its own copy; this does not consume a queue message. */
bool node_b_receiver_snapshot(node_b_snapshot_t *out);
