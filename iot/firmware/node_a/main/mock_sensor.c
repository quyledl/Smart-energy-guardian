#include "mock_sensor.h"
#include "esp_timer.h"

static uint32_t sequence = 0;
static uint64_t last_ms = 0;
static float total_energy = 0.0f;
static bool first_read = true;

energy_sample_t mock_sensor_read(void)
{
    energy_sample_t sample = {0};

    // Thoi gian tu luc ESP32 khoi dong
    sample.uptime_ms = esp_timer_get_time() / 1000;

    sample.sequence = sequence++;
    sample.channel_id = 1;

    // Du lieu gia lap
    sample.voltage_v = 220.0f;
    sample.current_a = 0.25f;
    sample.frequency_hz = 50.0f;
    sample.power_factor = 0.9f;

    // Tinh cong suat
    sample.power_w = sample.voltage_v
                   * sample.current_a
                   * sample.power_factor;

    // Tinh dien nang tich luy
    if (!first_read)
    {
        uint64_t elapsed_ms = sample.uptime_ms - last_ms;

        total_energy +=
            sample.power_w * elapsed_ms / 3600000000.0f;
    }

    first_read = false;
    last_ms = sample.uptime_ms;

    sample.energy_kwh = total_energy;
    sample.valid = true;

    return sample;
}