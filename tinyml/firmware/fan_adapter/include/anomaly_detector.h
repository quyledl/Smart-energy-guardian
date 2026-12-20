#pragma once

#include <cstdint>

namespace energy_ai {

enum class Status : uint8_t { warming_up, ready, invalid_sample, discontinuity };

enum class LoadClass : uint8_t { unavailable, no_load, adapter, unknown, fan, high_power, unnormal };

const char* load_class_name(LoadClass value);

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
    LoadClass load_class;
    float high_power_limit_w;
    bool alarm_active;
    bool alarm_started;
    bool alarm_cleared;
    uint8_t transition_count;  // N <-> A changes within the last 8 samples, range 0..7.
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
