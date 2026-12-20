// The supplied CSV is the 1,200-row legacy fan replay, not a full v2 label oracle.
#include "anomaly_detector.h"
#include <cmath>
#include <cstdio>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

static std::vector<std::string> columns(const std::string& line) {
    std::vector<std::string> values;
    std::stringstream stream(line);
    std::string value;
    while (std::getline(stream, value, ',')) values.push_back(value);
    return values;
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    std::ifstream file(argv[1]);
    std::string line;
    if (!std::getline(file, line)) return 2;
    const auto header = columns(line);
    if (header.size() != 12 || header[8] != "score_w") return 2;
    energy_ai::Detector detector;
    unsigned rows = 0, ready = 0;
    while (std::getline(file, line)) {
        const auto row = columns(line);
        if (row.size() != 12) return 2;
        if (row[2] == "1") detector.reset();
        const auto result = detector.update({std::stoull(row[3]),
            static_cast<uint32_t>(std::stoul(row[4])), std::stof(row[5]), true});
        ++rows;
        if (result.ready) ++ready;
        if (result.ready != (row[6] == "1") ||
            (result.ready && std::fabs(result.mean_power_w - std::stof(row[7])) > 0.0001f) ||
            result.alarm_active != (row[9] == "1") ||
            result.alarm_started != (row[10] == "1") ||
            result.alarm_cleared != (std::stoi(row[11]) == 1)) {
            std::fprintf(stderr, "Legacy replay mismatch at row %u\n", rows);
            return 1;
        }
    }
    std::printf("Legacy fan replay passed: %u rows, %u ready windows (no v2 label references in supplied CSV).\n", rows, ready);
    return rows == 1200 ? 0 : 2;
}
