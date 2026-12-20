#pragma once

#include <stdbool.h>
#include <stddef.h>

#include "energy_types.h"

#define ENERGY_HISTORY_CAPACITY 30

// Khoi tao bo dem va Mutex
bool energy_history_init(void);

// Them mot mau vao bo dem
bool energy_history_add(const energy_sample_t *sample);

// Sao chep cac mau moi nhat, theo thu tu cu -> moi
size_t energy_history_snapshot(
    energy_sample_t *output,
    size_t max_items
);
