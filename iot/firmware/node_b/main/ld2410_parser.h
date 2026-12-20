#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define LD2410_STARTUP_MS 3000U
#define LD2410_LINK_TIMEOUT_MS 3000U

typedef struct {
    uint8_t data_type;
    uint8_t target_state;
    uint16_t moving_distance_cm;
    uint8_t moving_energy;
    uint16_t stationary_distance_cm;
    uint8_t stationary_energy;
    uint16_t detection_distance_cm;
} ld2410_report_t;

typedef struct {
    uint8_t buffer[64];
    size_t used;
    uint32_t rejected_frames;
} ld2410_parser_t;

typedef enum {
    LD2410_LINK_STARTING,
    LD2410_LINK_ONLINE,
    LD2410_LINK_TIMEOUT,
} ld2410_link_state_t;

void ld2410_parser_reset(ld2410_parser_t *parser);
bool ld2410_parser_feed(ld2410_parser_t *parser, uint8_t byte, ld2410_report_t *report);
ld2410_link_state_t ld2410_link_state(uint64_t uptime_ms, bool seen, uint64_t last_report_ms);
const char *ld2410_link_name(ld2410_link_state_t state);
