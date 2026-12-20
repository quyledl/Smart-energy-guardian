#pragma once
// Supplementary reproducible export; not original M2 script.
namespace energy_ai { namespace model {
constexpr char kVersion[] = "fan-adapter-reconstructed-v1";
constexpr float kNoLoadMaxW = 2.8375000953674316f;
constexpr float kAdapterMaxW = 24.837499618530273f;
constexpr float kFanMinW = 29.4375f;
constexpr float kHighPowerLimitW = 41.95000076293945f;
constexpr float kTransitionLowW = 2.0f;
constexpr float kTransitionHighW = 5.0f;
constexpr unsigned kWindowSamples = 8;
constexpr unsigned kStrideSamples = 1;
constexpr unsigned kEnterWindows = 2;
constexpr unsigned kClearWindows = 2;
constexpr unsigned kMinTransitions = 3;
constexpr unsigned kMinDtMs = 1500;
constexpr unsigned kMaxDtMs = 2500;
} }
