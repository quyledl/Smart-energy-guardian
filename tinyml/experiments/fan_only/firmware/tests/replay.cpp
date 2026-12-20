#include "anomaly_detector.h"

#ifdef NDEBUG
#undef NDEBUG
#endif
#include <cassert>
#include <fstream>
#include <iostream>
#include <limits>
#include <sstream>
#include <string>

using energy_ai::Detector;
using energy_ai::Status;

void check_transitions() {
    Detector a, other;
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
        unsigned reset, sequence, ready, active, started, cleared;
        uint64_t timestamp;
        float power, mean, score;
        std::getline(row, session, ',');
        std::getline(row, split, ',');
        assert(row >> reset >> comma >> timestamp >> comma >> sequence >> comma >> power >> comma
                   >> ready >> comma >> mean >> comma >> score >> comma >> active >> comma
                   >> started >> comma >> cleared);
        if (reset) detector.reset();
        const auto result = detector.update({timestamp, sequence, power, true});
        if (result.ready != bool(ready) || result.mean_power_w != mean || result.score_w != score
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
