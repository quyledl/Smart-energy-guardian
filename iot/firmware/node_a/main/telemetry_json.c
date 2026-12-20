#include "telemetry_json.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include "cJSON.h"
#include "ai_state.h"
#include "node_b_receiver.h"
#include "buzzer_control.h"
#include <string.h>

static void measurement(cJSON *json, const char *key, double value, bool valid)
{
    if (valid && isfinite(value)) cJSON_AddNumberToObject(json, key, value);
    else cJSON_AddStringToObject(json, key, "UNKNOWN");
}

void telemetry_json_print(const energy_sample_t *s)
{
    ai_state_snapshot_t ai = {0};
    node_b_snapshot_t b = {0};
    bool ai_seen = ai_state_snapshot(&ai);
    bool b_seen = node_b_receiver_snapshot(&b);
    bool same_sample = ai_seen && ai.last.sequence == s->sequence &&
                       ai.last.sample_ms == s->uptime_ms;
    /* One PZEM stream, with the supplied fan/adapter v2 model on channel 1. */
    bool decision = s->valid && s->channel_id == 1 && same_sample && ai.decision_valid;
    cJSON *j = cJSON_CreateObject();
    if (!j) return;
    bool muted, active;
    buzzer_control_snapshot(&muted, &active);
    cJSON_AddBoolToObject(j, "buzzer_muted", muted);
    cJSON_AddBoolToObject(j, "buzzer_active", active);
    cJSON_AddNumberToObject(j, "schema_version", 2);
    cJSON_AddNumberToObject(j, "uptime_ms", (double)s->uptime_ms);
    cJSON_AddNumberToObject(j, "sequence", s->sequence);
    cJSON_AddNumberToObject(j, "channel_id", s->channel_id);
    cJSON_AddBoolToObject(j, "valid", s->valid);
    measurement(j, "voltage_v", s->voltage_v, s->valid);
    measurement(j, "current_a", s->current_a, s->valid);
    measurement(j, "power_w", s->power_w, s->valid);
    measurement(j, "energy_kwh", s->energy_kwh, s->valid);
    measurement(j, "frequency_hz", s->frequency_hz, s->valid);
    measurement(j, "power_factor", s->power_factor, s->valid);
    measurement(j, "raw_P", s->power_w, s->valid);
    measurement(j, "input_P", ai.last.input_power_w, same_sample && s->valid);
    const char *source = "UNKNOWN";
    if (same_sample) {
        switch (ai.last.source) {
        case AI_SOURCE_PZEM_REAL: source = "PZEM_REAL"; break;
        case AI_SOURCE_SIM_HIGH_60W: source = "SIM_HIGH_60W"; break;
        case AI_SOURCE_SIM_LOW_5W: source = "SIM_LOW_5W"; break;
        }
    }
    cJSON_AddStringToObject(j, "source", source);
    cJSON_AddStringToObject(j, "model", energy_ai_model_version());
    cJSON_AddStringToObject(j, "model_scope", "fan_adapter");
    cJSON_AddBoolToObject(j, "decision_valid", decision);
    if (decision) cJSON_AddNumberToObject(j, "alarm", ai.last.result.alarm_active ? 1 : 0);
    else cJSON_AddStringToObject(j, "alarm", "UNKNOWN");
    measurement(j, "mean_power_w", ai.last.result.mean_power_w, decision);
    cJSON_AddStringToObject(j, "load_class", decision? ai.last.result.load_class: "UNKNOWN");
    bool classified = decision &&
        (strcmp(ai.last.result.load_class, "fan") == 0 ||
         strcmp(ai.last.result.load_class, "adapter") == 0 ||
         strcmp(ai.last.result.load_class, "no_load") == 0);
    cJSON_AddBoolToObject(j, "classification_valid", classified);
    cJSON_AddStringToObject(j, "classifier_model", decision ? energy_ai_model_version() : "UNKNOWN");
    measurement(j, "transition_count", ai.last.result.transition_count, decision);
    measurement(j,"high_power_limit_w",ai.last.result.high_power_limit_w,decision);
    cJSON_AddStringToObject(j, "ai_status", ai_seen && same_sample ? energy_ai_status_name(ai.last.result.status): "UNKNOWN");
    cJSON_AddStringToObject(j, "node_b_status", !b_seen ? "WAITING" :
                            (b.link_fresh ? "ONLINE" : "STALE"));
    cJSON_AddBoolToObject(j, "presence_valid", b_seen && b.presence_valid_now);
    if (b_seen && b.presence_valid_now)
        cJSON_AddBoolToObject(j, "presence", (b.last_sample.flags & SEG_B_PRESENT) != 0);
    else cJSON_AddStringToObject(j, "presence", "UNKNOWN");
    cJSON_AddBoolToObject(j, "lux_valid", b_seen && b.lux_valid_now);
    measurement(j, "lux", (double)b.last_sample.lux_centi / 100.0,
                b_seen && b.lux_valid_now);
    measurement(j, "node_b_absence_ms", (double)b.absence_ms, b_seen && b.absence_valid_now);
    if (b_seen) {
        char boot[17];
        snprintf(boot, sizeof(boot), "%016llx", (unsigned long long)b.last_sample.boot_id);
        cJSON_AddStringToObject(j, "node_b_boot_id", boot);
        cJSON_AddNumberToObject(j, "node_b_sequence", b.last_sample.sequence);
        cJSON_AddNumberToObject(j, "node_b_uptime_ms", (double)b.last_sample.timestamp_ms);
        cJSON_AddNumberToObject(j, "node_b_receive_age_ms", (double)b.receive_age_ms);
        cJSON_AddStringToObject(j, "node_b_radar_status", seg_b_radar_name(b.last_sample.radar_health));
    }
    char *line = cJSON_PrintUnformatted(j);
    if (line) {
        /* Single stdio call prevents other task logs splitting this JSON line. */
        printf("SEG_JSON,%s\n", line);
        cJSON_free(line);
    }
    cJSON_Delete(j);
}
