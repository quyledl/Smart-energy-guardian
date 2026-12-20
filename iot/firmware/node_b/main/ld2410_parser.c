#include "ld2410_parser.h"
#include <string.h>

static const uint8_t head[] = {0xF4, 0xF3, 0xF2, 0xF1};
static const uint8_t tail[] = {0xF8, 0xF7, 0xF6, 0xF5};

static uint16_t le16(const uint8_t *p)
{
    return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}

static void discard(ld2410_parser_t *p, size_t count)
{
    memmove(p->buffer, p->buffer + count, p->used - count);
    p->used -= count;
}

void ld2410_parser_reset(ld2410_parser_t *p)
{
    memset(p, 0, sizeof(*p));
}

bool ld2410_parser_feed(ld2410_parser_t *p, uint8_t byte, ld2410_report_t *out)
{
    if (p->used == sizeof(p->buffer)) {
        discard(p, 1);
    }
    p->buffer[p->used++] = byte;
    while (p->used >= sizeof(head)) {
        if (memcmp(p->buffer, head, sizeof(head)) != 0) {
            discard(p, 1);
            continue;
        }
        if (p->used < 6) {
            return false;
        }
        const size_t body_length = le16(p->buffer + 4);
        // Common basic report and engineering variants (without/with light+OUT).
        if (body_length != 13 && body_length != 33 && body_length != 35) {
            ++p->rejected_frames;
            discard(p, 1);
            continue;
        }
        if (p->used >= 7) {
            const uint8_t type = p->buffer[6];
            if ((body_length == 13 && type != 0x02) ||
                (body_length != 13 && type != 0x01)) {
                ++p->rejected_frames;
                discard(p, 1);
                continue;
            }
        }
        if (p->used >= 8 && p->buffer[7] != 0xAA) {
            ++p->rejected_frames;
            discard(p, 1);
            continue;
        }
        const size_t total = body_length + 10;
        if (p->used < total) {
            return false;
        }
        const uint8_t *b = p->buffer + 6;
        bool valid = memcmp(p->buffer + 6 + body_length, tail, sizeof(tail)) == 0 &&
                     b[body_length - 2] == 0x55 && b[body_length - 1] == 0x00 &&
                     b[2] <= 3 && b[5] <= 100 && b[8] <= 100;
        if (body_length != 13) {
            // This version supports the common fixed nine-gate engineering layout.
            valid = valid && b[11] <= 8 && b[12] <= 8;
        }
        if (!valid) {
            ++p->rejected_frames;
            discard(p, 1);
            continue;
        }
        *out = (ld2410_report_t) {
            .data_type = b[0],
            .target_state = b[2],
            .moving_distance_cm = le16(b + 3),
            .moving_energy = b[5],
            .stationary_distance_cm = le16(b + 6),
            .stationary_energy = b[8],
            .detection_distance_cm = le16(b + 9),
        };
        discard(p, total);
        return true;
    }
    return false;
}

ld2410_link_state_t ld2410_link_state(uint64_t now, bool seen, uint64_t last)
{
    if (now < LD2410_STARTUP_MS) {
        return LD2410_LINK_STARTING;
    }
    if (!seen || last > now || now - last > LD2410_LINK_TIMEOUT_MS) {
        return LD2410_LINK_TIMEOUT;
    }
    return LD2410_LINK_ONLINE;
}

const char *ld2410_link_name(ld2410_link_state_t state)
{
    switch (state) {
    case LD2410_LINK_STARTING: return "STARTING";
    case LD2410_LINK_ONLINE: return "ONLINE";
    default: return "TIMEOUT";
    }
}
