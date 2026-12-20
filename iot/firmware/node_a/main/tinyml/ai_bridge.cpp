#include "ai_bridge.h"
#include "anomaly_detector.h"

namespace {
energy_ai::Detector detector;

energy_ai_status_t status_to_c(energy_ai::Status status)
{
    switch (status) {
    case energy_ai::Status::warming_up: return ENERGY_AI_WARMING_UP;
    case energy_ai::Status::ready: return ENERGY_AI_READY;
    case energy_ai::Status::invalid_sample: return ENERGY_AI_INVALID_SAMPLE;
    case energy_ai::Status::discontinuity: return ENERGY_AI_DISCONTINUITY;
    }
    return ENERGY_AI_INVALID_SAMPLE;
}
}

extern "C" {

void energy_ai_reset(void) { detector.reset(); }

energy_ai_result_t energy_ai_process(
    uint64_t timestamp_ms,
    uint32_t sequence,
    float power_w,
    bool valid)
{
    const energy_ai::Result source =
        detector.update({
            timestamp_ms,
            sequence,
            power_w,
            valid
        });

    energy_ai_result_t result{};

    result.status = status_to_c(source.status);

    result.ready = source.ready;

    result.mean_power_w = source.mean_power_w;

    result.load_class =
        energy_ai::load_class_name(source.load_class);

    result.high_power_limit_w =
        source.high_power_limit_w;

    result.transition_count =
        source.transition_count;

    result.alarm_active = source.alarm_active;

    result.alarm_started = source.alarm_started;

    result.alarm_cleared = source.alarm_cleared;

    return result;
}

const char *energy_ai_model_version(void) { return energy_ai::Detector::model_version(); }

const char *energy_ai_status_name(energy_ai_status_t status)
{
    switch (status) {
    case ENERGY_AI_WARMING_UP: return "warming_up";
    case ENERGY_AI_READY: return "ready";
    case ENERGY_AI_INVALID_SAMPLE: return "invalid_sample";
    case ENERGY_AI_DISCONTINUITY: return "discontinuity";
    }
    return "unknown";
}

size_t energy_ai_context_bytes(void) { return sizeof(detector); }

}
