#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* Wire schema 1 for Node B sensor DATA. Not the old SEG test packet. */
#define SEG_B_PACKET_SIZE 44U
#define SEG_B_LINK_STALE_MS 6000U
#define SEG_B_RADAR_STALE_MS 3000U
#define SEG_B_SENSOR_STALE_MS 6000U
#define SEG_B_UNKNOWN_U8 UINT8_MAX
#define SEG_B_UNKNOWN_AGE UINT32_MAX

#define SEG_B_PRESENCE_VALID 0x01U
#define SEG_B_PRESENT        0x02U
#define SEG_B_OUT_FRESH      0x04U
#define SEG_B_LUX_VALID      0x08U

enum {
    SEG_B_RADAR_STARTING = 0,
    SEG_B_RADAR_ONLINE = 1,
    SEG_B_RADAR_TIMEOUT = 2
};

/* Ordinary RAM struct. Its sizeof is NOT the on-air packet size. */
typedef struct {
    uint64_t boot_id;
    uint32_t sequence;
    uint64_t timestamp_ms;
    uint8_t flags;
    uint8_t radar_health;
    uint8_t target_state;
    uint8_t presence_out;
    uint32_t lux_centi;
    uint32_t presence_age_ms;
    uint32_t radar_age_ms;
    uint32_t lux_age_ms;
} seg_b_data_t;

static inline void seg_b_put_u32(uint8_t *p, uint32_t value)
{
    for (unsigned i = 0; i < 4; ++i) p[i] = (uint8_t)(value >> (8U * i));
}

static inline uint32_t seg_b_get_u32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static inline void seg_b_put_u64(uint8_t *p, uint64_t value)
{
    for (unsigned i = 0; i < 8; ++i) p[i] = (uint8_t)(value >> (8U * i));
}

static inline uint64_t seg_b_get_u64(const uint8_t *p)
{
    uint64_t value = 0;
    for (unsigned i = 0; i < 8; ++i) value |= (uint64_t)p[i] << (8U * i);
    return value;
}

static inline bool seg_b_age_is_fresh(uint32_t age, uint64_t elapsed, uint32_t limit)
{
    /* Subtraction avoids overflow when elapsed is very large. */
    return age != SEG_B_UNKNOWN_AGE && elapsed <= limit && age <= limit - elapsed;
}

static inline bool seg_b_sequence_is_newer(uint32_t incoming, uint32_t previous)
{
    uint32_t delta = incoming - previous;
    return delta != 0 && delta < UINT32_C(0x80000000);
}

static inline bool seg_b_data_valid(const seg_b_data_t *s)
{
    if (s == NULL || (s->flags & 0xF0U) || s->radar_health > SEG_B_RADAR_TIMEOUT)
        return false;
    bool presence_valid = (s->flags & SEG_B_PRESENCE_VALID) != 0;
    bool present = (s->flags & SEG_B_PRESENT) != 0;
    if (presence_valid != (s->radar_health == SEG_B_RADAR_ONLINE)) return false;
    if (presence_valid) {
        if (s->target_state > 3 || present != (s->target_state != 0) ||
            !seg_b_age_is_fresh(s->radar_age_ms, 0, SEG_B_RADAR_STALE_MS)) return false;
    } else if (present || s->target_state != SEG_B_UNKNOWN_U8) return false;
    if (s->flags & SEG_B_OUT_FRESH) {
        if (s->presence_out > 1 ||
            !seg_b_age_is_fresh(s->presence_age_ms, 0, SEG_B_SENSOR_STALE_MS)) return false;
    } else if (s->presence_out != SEG_B_UNKNOWN_U8) return false;
    if (s->flags & SEG_B_LUX_VALID) {
        if (s->lux_centi > 6000000U ||
            !seg_b_age_is_fresh(s->lux_age_ms, 0, SEG_B_SENSOR_STALE_MS)) return false;
    } else if (s->lux_centi != 0) return false;
    const uint32_t ages[] = {s->presence_age_ms, s->radar_age_ms, s->lux_age_ms};
    for (unsigned i = 0; i < 3; ++i)
        if (ages[i] != SEG_B_UNKNOWN_AGE && ages[i] > s->timestamp_ms) return false;
    return true;
}

static inline bool seg_b_encode(uint8_t *p, size_t capacity, const seg_b_data_t *s)
{
    if (p == NULL || capacity < SEG_B_PACKET_SIZE || !seg_b_data_valid(s)) return false;
    p[0] = 'S'; p[1] = 'E'; p[2] = 'B'; p[3] = 1;
    seg_b_put_u64(p + 4, s->boot_id);
    seg_b_put_u32(p + 12, s->sequence);
    seg_b_put_u64(p + 16, s->timestamp_ms);
    p[24] = s->flags; p[25] = s->radar_health;
    p[26] = s->target_state; p[27] = s->presence_out;
    seg_b_put_u32(p + 28, s->lux_centi);
    seg_b_put_u32(p + 32, s->presence_age_ms);
    seg_b_put_u32(p + 36, s->radar_age_ms);
    seg_b_put_u32(p + 40, s->lux_age_ms);
    return true;
}

static inline bool seg_b_decode(const uint8_t *p, size_t length, seg_b_data_t *s)
{
    if (p == NULL || s == NULL || length != SEG_B_PACKET_SIZE ||
        p[0] != 'S' || p[1] != 'E' || p[2] != 'B' || p[3] != 1) return false;
    seg_b_data_t value = {
        .boot_id = seg_b_get_u64(p + 4),
        .sequence = seg_b_get_u32(p + 12),
        .timestamp_ms = seg_b_get_u64(p + 16),
        .flags = p[24], .radar_health = p[25],
        .target_state = p[26], .presence_out = p[27],
        .lux_centi = seg_b_get_u32(p + 28),
        .presence_age_ms = seg_b_get_u32(p + 32),
        .radar_age_ms = seg_b_get_u32(p + 36),
        .lux_age_ms = seg_b_get_u32(p + 40)
    };
    if (!seg_b_data_valid(&value)) return false;
    *s = value;
    return true;
}

static inline const char *seg_b_radar_name(uint8_t health)
{
    switch (health) {
    case SEG_B_RADAR_STARTING: return "STARTING";
    case SEG_B_RADAR_ONLINE: return "ONLINE";
    case SEG_B_RADAR_TIMEOUT: return "TIMEOUT";
    default: return "UNKNOWN";
    }
}
