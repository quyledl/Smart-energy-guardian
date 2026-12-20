#include "anomaly_detector.h"
#include "model_data.h"

#include <cmath>

namespace energy_ai {

const char* Detector::model_version() { return model::kVersion; }

void Detector::reset() {
    count_ = next_ = streak_ = 0;
    alarm_ = false;
}

Result Detector::update(const Sample& sample) {
    Result result{};
    result.status = Status::warming_up;
    result.threshold_w = model::kScoreThresholdW;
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
        if (advance != 1 || elapsed < 1500 || elapsed > 2500) {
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
    for (uint8_t i = 0; i < kWindow; ++i) sum += powers_[(next_ + i) % kWindow];
    result.ready = true;
    result.status = Status::ready;
    result.mean_power_w = static_cast<float>(sum / kWindow);
    result.score_w = std::fmax(0.0f, result.mean_power_w - model::kReferenceUpperW);
    const bool high = result.score_w > result.threshold_w;
    if (high == alarm_) {
        streak_ = 0;
    } else if (++streak_ == 2) {
        alarm_ = high;
        streak_ = 0;
        result.alarm_started = alarm_;
        result.alarm_cleared = !alarm_;
    }
    result.alarm_active = alarm_;
    return result;
}

} // namespace energy_ai
