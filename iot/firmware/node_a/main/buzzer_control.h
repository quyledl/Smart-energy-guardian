#ifndef BUZZER_CONTROL_H
#define BUZZER_CONTROL_H

#include <stdbool.h>
#include "esp_err.h"

esp_err_t buzzer_control_init(void);

esp_err_t buzzer_control_set_alarm(
    bool decision_valid,
    bool active
);

esp_err_t buzzer_control_set_mute(bool muted);

bool buzzer_control_get_mute(void);

bool buzzer_control_get_active(void);
/* Atomic software state; does not measure physical sound. */
void buzzer_control_snapshot(bool *muted, bool *active);

#endif
