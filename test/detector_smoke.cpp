#include "anomaly_detector.h"
#include "ai_bridge.h"
#include <cassert>
#include <cstdio>
#include <cstring>

int main() {
    energy_ai::Detector model;
    energy_ai::Result result{};
    for (unsigned i = 0; i < 7; ++i) {
        result = model.update({i * 2000ULL, i, 60.0f, true});
        assert(!result.ready);
    }
    result = model.update({14000, 7, 60.0f, true});
    assert(result.ready && !result.alarm_active);
    result = model.update({16000, 8, 60.0f, true});
    assert(result.alarm_active && result.alarm_started);
    for (unsigned i = 9; i < 25; ++i) result = model.update({i * 2000ULL, i, 5.0f, true});
    assert(result.ready && !result.alarm_active);
    result = model.update({50000, 25, 5.0f, false});
    assert(!result.ready && result.status == energy_ai::Status::invalid_sample);
    const float levels[] = {0.0f, 10.0f, 27.0f, 35.0f, 205.8f};
    const char *labels[] = {"no_load", "adapter", "unknown", "fan", "high_power"};
    for (unsigned j = 0; j < 5; ++j) {
        model.reset();
        for (unsigned i = 0; i < 9; ++i) result = model.update({i * 2000ULL, i, levels[j], true});
        assert(result.ready && std::strcmp(energy_ai::load_class_name(result.load_class), labels[j]) == 0);
        assert(result.alarm_active == (j == 4));
        assert(result.transition_count == 0);
    }
    model.reset();
    const float switching[] = {10, 0, 10, 0, 0, 0, 0, 0};
    for (unsigned i = 0; i < 8; ++i) result = model.update({i * 2000ULL, i, switching[i], true});
    assert(result.transition_count == 3);
    assert(result.load_class == energy_ai::LoadClass::unnormal && result.alarm_started);
    assert(std::strcmp(model.model_version(), "fan-adapter-v2") == 0);
    energy_ai_reset();
    energy_ai_result_t bridge{};
    for (unsigned i = 0; i < 8; ++i) bridge = energy_ai_process(i * 2000ULL, i, 35.0f, true);
    assert(bridge.ready && bridge.status == ENERGY_AI_READY && std::strcmp(bridge.load_class, "fan") == 0);
    assert(bridge.transition_count == 0 && !bridge.alarm_active && bridge.high_power_limit_w > 41.9f);
    bridge = energy_ai_process(16000, 8, 35.0f, false);
    assert(!bridge.ready && bridge.status == ENERGY_AI_INVALID_SAMPLE);
    std::puts("V2 detector smoke passed: labels, high power, 3 transitions, warmup and invalidation (synthetic cases).");
}
