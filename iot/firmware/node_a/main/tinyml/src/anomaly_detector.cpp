#include "anomaly_detector.h"
#include "model_data.h"

#include <cmath>

namespace energy_ai {

const char* Detector::model_version() {
    static_assert(kWindow == model::kWindowSamples, "Model and detector window sizes differ");
    static_assert(model::kStrideSamples == 1, "Detector requires stride 1");
    return model::kVersion;
}

const char* load_class_name(LoadClass value) {
    switch (value) {
        case LoadClass::no_load: return "no_load";
        case LoadClass::adapter: return "adapter";
        case LoadClass::unknown: return "unknown";
        case LoadClass::fan: return "fan";
        case LoadClass::high_power: return "high_power";
        case LoadClass::unnormal: return "unnormal";
        default: return "unavailable";
    }
}

static LoadClass classify(float mean) {
    if (mean <= model::kNoLoadMaxW) return LoadClass::no_load;
    if (mean <= model::kAdapterMaxW) return LoadClass::adapter;
    if (mean < model::kFanMinW) return LoadClass::unknown;
    if (mean <= model::kHighPowerLimitW) return LoadClass::fan;
    return LoadClass::high_power;
}

void Detector::reset() {
    count_ = next_ = streak_ = 0;
    alarm_ = false;
}

Result Detector::update(const Sample& sample) {
    Result result{};
    result.status = Status::warming_up;
    result.high_power_limit_w = model::kHighPowerLimitW;
    if (!sample.valid || !std::isfinite(sample.power_w) || sample.power_w < 0.0f) {
        reset();
        result.status = Status::invalid_sample;
        return result;
    }
    if (count_) {
        if (sample.timestamp_ms <= last_ms_ || sample.sequence == last_sequence_) {
            reset();
            result.status = Status::discontinuity;
            return result;
        }
        const uint32_t advance = sample.sequence - last_sequence_;
        if (advance >= (uint32_t{1} << 31)) {
            reset();
            result.status = Status::discontinuity;
            return result;
        }
        const uint64_t elapsed = sample.timestamp_ms - last_ms_;
        if (advance != 1 || elapsed < model::kMinDtMs || elapsed > model::kMaxDtMs) {
            reset();
            result.status = Status::discontinuity;
        }
    }
    last_ms_ = sample.timestamp_ms;
    last_sequence_ = sample.sequence;
    powers_[next_] = sample.power_w;
    next_ = (next_ + 1) % kWindow;
    if (count_ < kWindow) ++count_;
    if (count_ < kWindow) return result;

    double sum = 0.0;
    // Start with no prior state so an edge outside this window cannot be counted.
    bool has_state = false;
    bool was_on = false;
    for (uint8_t i = 0; i < kWindow; ++i) {
        const float watts = powers_[(next_ + i) % kWindow];
        sum += watts;
        if (watts >= model::kTransitionLowW && watts <= model::kTransitionHighW) continue;
        const bool is_on = watts > model::kTransitionHighW;
        if (has_state && is_on != was_on) ++result.transition_count;
        was_on = is_on;
        has_state = true;
    }
    result.ready = true;
    result.status = Status::ready;
    result.mean_power_w = static_cast<float>(sum / kWindow);
    const bool switching = result.transition_count >= model::kMinTransitions;
    result.load_class = switching ? LoadClass::unnormal : classify(result.mean_power_w);
    const bool abnormal = switching || result.load_class == LoadClass::high_power;
    if (abnormal == alarm_) {
        streak_ = 0;
    } else if (switching || ++streak_ == (abnormal ? model::kEnterWindows : model::kClearWindows)) {
        alarm_ = abnormal;
        streak_ = 0;
        result.alarm_started = alarm_;
        result.alarm_cleared = !alarm_;
    }
    result.alarm_active = alarm_;
    return result;
}

} // namespace energy_ai
