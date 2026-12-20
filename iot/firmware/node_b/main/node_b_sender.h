#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "node_b_sample.h"

/* Call once after wifi_station_init(), before creating sample_task. */
void node_b_sender_init(const uint8_t node_a_mac[6], uint8_t channel);

/* Copies the sample. Queue length 1 deliberately retains the latest sample. */
bool node_b_sender_publish(const node_b_sample_t *sample);
