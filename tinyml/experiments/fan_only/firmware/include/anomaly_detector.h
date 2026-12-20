#pragma once

#include <cstdint>

namespace energy_ai {

enum class Status : uint8_t { warming_up, ready, invalid_sample, discontinuity };

struct Sample {
    uint64_t timestamp_ms;
    uint32_t sequence;
    float power_w;
    bool valid;
};

struct Result {
    Status status;
    bool ready;
    float mean_power_w;
    float score_w;
    float threshold_w;
    bool alarm_active;
    bool alarm_started;
    bool alarm_cleared;
};

// One instance per PZEM stream. Call from one task.
class Detector {
public:
    Result update(const Sample& sample);
    void reset();
    static const char* model_version();

private:
    static constexpr uint8_t kWindow = 8;
    float powers_[kWindow]{};
    uint64_t last_ms_ = 0;
    uint32_t last_sequence_ = 0;
    uint8_t next_ = 0;
    uint8_t count_ = 0;
    uint8_t streak_ = 0;
    bool alarm_ = false;
};

} // namespace energy_ai
