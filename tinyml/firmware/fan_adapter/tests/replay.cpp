#include "anomaly_detector.h"

#ifdef NDEBUG
#undef NDEBUG
#endif
#include <cassert>
#include <cmath>
#include <fstream>
#include <iostream>
#include <limits>
#include <sstream>
#include <string>

using energy_ai::Detector;
using energy_ai::LoadClass;
using energy_ai::Status;

void check_switching() {
    // Logic tests only. The measured CSV replay is verified separately.
    Detector demo;
    const float demo_watts[] = {20, 0, 0, 20, 20, 0, 0, 20};
    for (uint32_t i = 0; i < 8; ++i) {
        const auto step = demo.update({i * 2000u, i, demo_watts[i], true});
        if (i == 7) {
            assert(step.mean_power_w == 10.0f && step.transition_count == 4);
            assert(step.load_class == LoadClass::unnormal && step.alarm_started);
        }
    }
    Detector detector;
    const float samples[] = {20, 0, 2, 5, 20, 0, 0, 20, 20, 20};
    energy_ai::Result result{};
    for (uint32_t i = 0; i < 8; ++i) {
        result = detector.update({i * 2000u, i, samples[i], true});
        if (i < 7) assert(!result.ready && !result.alarm_active);
    }
    assert(result.transition_count == 4 && result.load_class == LoadClass::unnormal);
    assert(result.alarm_started && result.alarm_active);
    assert(std::string(energy_ai::load_class_name(result.load_class)) == "unnormal");
    result = detector.update({16000, 8, samples[8], true});
    assert(result.transition_count == 3 && result.load_class == LoadClass::adapter);
    assert(result.alarm_active && !result.alarm_started);
    result = detector.update({18000, 9, samples[9], true});
    assert(result.transition_count == 2 && result.alarm_cleared && !result.alarm_active);

    detector.reset();
    for (uint32_t i = 0; i < 20; ++i) {
        result = detector.update({i * 2000u, i, i % 2 ? 100.0f : 0.0f, true});
        if (i >= 7) {
            assert(result.transition_count == 7 && result.load_class == LoadClass::unnormal);
            assert(result.alarm_active && result.alarm_started == (i == 7));
        }
    }
    result = detector.update({42000, 21, 0.0f, true});
    assert(!result.ready && !result.alarm_active && result.transition_count == 0);
    for (uint32_t i = 22; i <= 28; ++i) {
        result = detector.update({i * 2000u, i, 5.0f, true});
    }
    assert(result.ready && result.transition_count == 0 && !result.alarm_active);
}

void check_transitions() {
    Detector a, other;
    const float powers[] = {0.0f, 22.4f, 27.0f, 34.0f, 54.0f};
    const char* labels[] = {"no_load", "adapter", "unknown", "fan", "high_power"};
    for (unsigned j = 0; j < 5; ++j) {
        Detector probe;
        for (uint32_t i = 0; i < 7; ++i)
            assert(!probe.update({uint64_t{i} * 2000, i, powers[j], true}).ready);
        const auto result = probe.update({14000, 7, powers[j], true});
        assert(result.ready && std::string(energy_ai::load_class_name(result.load_class)) == labels[j]);
    }
    // Constructed inputs test control flow only.
    for (uint32_t i = 0; i < 8; ++i) {
        const auto r = a.update({uint64_t{i} * 2000, i, 60.0f, true});
        assert(r.ready == (i == 7) && !r.alarm_active);
    }
    assert(a.update({16000, 8, 60.0f, true}).alarm_started);
    assert(!other.update({16000, 8, 60.0f, true}).ready);
    assert(a.update({18000, 9, 60.0f, true}).alarm_active);
    assert(a.update({20000, 10, 0.0f, true}).alarm_active);
    assert(a.update({22000, 11, 0.0f, true}).alarm_active);
    assert(a.update({24000, 12, 0.0f, true}).alarm_active);
    assert(a.update({26000, 13, 0.0f, true}).alarm_cleared);
    assert(a.update({30000, 15, 0.0f, true}).status == Status::discontinuity);
    assert(a.update({32000, 16, std::numeric_limits<float>::quiet_NaN(), true}).status == Status::invalid_sample);
    assert(a.update({34000, 17, -1.0f, true}).status == Status::invalid_sample);
    assert(a.update({36000, 18, 0.0f, false}).status == Status::invalid_sample);
    assert(a.update({38000, 19, 0.0f, true}).status == Status::warming_up);
    assert(a.update({40000, 19, 0.0f, true}).status == Status::discontinuity);
    a.reset();
    assert(a.update({2000, 0xffffffffu, 0.0f, true}).status == Status::warming_up);
    assert(a.update({4000, 0, 0.0f, true}).status == Status::warming_up);
    assert(a.update({6000, 0xffffffffu, 0.0f, true}).status == Status::discontinuity);
    assert(a.update({12000, 3, 0.0f, true}).status == Status::warming_up);
    assert(a.update({15000, 4, 0.0f, true}).status == Status::discontinuity);
    assert(a.update({14000, 5, 0.0f, true}).status == Status::discontinuity);
}

int main(int argc, char** argv) {
    check_switching();
    check_transitions();
    std::ifstream input(argc > 1 ? argv[1] : "tests/golden_replay.csv");
    assert(input);
    Detector detector;
    unsigned count = 0, ready_count = 0, starts = 0, clears = 0;
    std::string line;
    std::getline(input, line);
    while (std::getline(input, line)) {
        std::istringstream row(line);
        std::string session, split;
        char comma;
        unsigned reset, sequence, ready, transitions, active, started, cleared;
        uint64_t timestamp;
        float power, mean;
        std::string expected_class;
        std::getline(row, session, ',');
        std::getline(row, split, ',');
        assert(row >> reset >> comma >> timestamp >> comma >> sequence >> comma >> power >> comma
                   >> ready >> comma >> mean >> comma);
        std::getline(row, expected_class, ',');
        assert(row >> transitions >> comma >> active >> comma >> started >> comma >> cleared);
        if (reset) detector.reset();
        const auto result = detector.update({timestamp, sequence, power, true});
        if (result.ready != bool(ready) || std::fabs(result.mean_power_w - mean) > 0.000005f
            || energy_ai::load_class_name(result.load_class) != expected_class
            || result.transition_count != transitions
            || result.alarm_active != bool(active) || result.alarm_started != bool(started)
            || result.alarm_cleared != bool(cleared)) {
            std::cerr << "Replay mismatch " << session << " seq " << sequence << '\n';
            return 1;
        }
        ++count;
        ready_count += result.ready;
        starts += result.alarm_started;
        clears += result.alarm_cleared;
    }
    assert(count > 0 && ready_count > 0);
    std::cout << Detector::model_version() << ": " << count << " samples, " << ready_count
              << " ready windows, " << starts << " start(s), " << clears << " clear(s), "
              << sizeof(Detector) << " context bytes on this host\n";
}
