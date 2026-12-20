#pragma once
#include "seg_b_protocol.h"

/* Called for every accepted B packet under the receiver state mutex.
   This changes local history only, never the 44-byte ESP-NOW protocol. */
static inline bool node_b_update_absence(bool seen, bool was_absent,
    uint64_t previous_received_ms, const seg_b_data_t *previous,
    uint64_t received_ms, const seg_b_data_t *incoming, uint64_t *since_ms)
{
    bool absent = (incoming->flags & SEG_B_PRESENCE_VALID) && !(incoming->flags & SEG_B_PRESENT);
    uint64_t gap = received_ms >= previous_received_ms ? received_ms - previous_received_ms : UINT64_MAX;
    bool continuous = seen && was_absent && absent &&
        incoming->boot_id == previous->boot_id &&
        (uint32_t)(incoming->sequence - previous->sequence) == 1U &&
        seg_b_age_is_fresh(previous->radar_age_ms, gap, SEG_B_RADAR_STALE_MS);
    if (!continuous) *since_ms = received_ms;
    return absent;
}
