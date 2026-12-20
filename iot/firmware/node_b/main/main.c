#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "node_b_sender.h"
#include "esp_now.h"
#include "nvs_flash.h"
#include "esp_netif.h"
#include "esp_event.h"
#include "esp_wifi.h"

#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "driver/uart.h"
#include "esp_err.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_mac.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "freertos/queue.h"
#include "node_b_sample.h"

#if !CONFIG_IDF_TARGET_ESP32C3
#error "Node B requires ESP32-C3. Run set-target esp32c3."
#endif

#define LD2410_OUT_GPIO GPIO_NUM_3
#define LD2410_RX_GPIO GPIO_NUM_6
#define LD2410_UART UART_NUM_1
#define LD2410_BAUD 256000
#define BH1750_SDA_GPIO GPIO_NUM_4
#define BH1750_SCL_GPIO GPIO_NUM_5
#define SAMPLE_PERIOD_MS 2000
#define STALE_AFTER_MS 6000
#define I2C_TIMEOUT_MS 100
#define RETRY_PERIOD_MS 5000
#define ESPNOW_WIFI_CHANNEL 6

static const uint8_t NODE_A_MAC[6] = {
    0x10, 0x20, 0xBA, 0x06, 0x16, 0xCC
};

static const char *TAG = "NODE_B";
static i2c_master_bus_handle_t light_bus;
static SemaphoreHandle_t cache_mutex;
static QueueHandle_t radar_uart_queue;

typedef struct {
    int presence_out;
    bool presence_seen;
    uint64_t presence_time_ms;
    float lux;
    bool lux_seen;
    bool lux_read_ok;
    uint64_t lux_time_ms;
    bool radar_seen;
    bool radar_transport_ok;
    uint64_t radar_time_ms;
    ld2410_report_t radar_report;
    uint32_t radar_frames;
    uint32_t radar_rejected;
    uint32_t radar_rx_bytes;
} sensor_cache_t;

static sensor_cache_t cache;

static uint64_t now_ms(void)
{
    return (uint64_t)(esp_timer_get_time() / 1000);
}

static void update_light(bool valid, float lux)
{
    xSemaphoreTake(cache_mutex, portMAX_DELAY);
    cache.lux_read_ok = valid;
    if (valid) {
        cache.lux_seen = true;
        cache.lux = lux;
        cache.lux_time_ms = now_ms();
    }
    xSemaphoreGive(cache_mutex);
}

static uint32_t age_ms(uint64_t now, uint64_t sampled, bool seen)
{
    if (!seen || sampled > now) {
        return UINT32_MAX;
    }
    uint64_t age = now - sampled;
    return age >= UINT32_MAX ? UINT32_MAX : (uint32_t)age;
}

static void sample_task(void *parameters)
{
    (void)parameters;
    vTaskDelay(pdMS_TO_TICKS(1000));
    TickType_t last_wake = xTaskGetTickCount();
    uint32_t sequence = 0;
    while (1) {
        sensor_cache_t copy;
        uint64_t sampled_at;
        xSemaphoreTake(cache_mutex, portMAX_DELAY);
        copy = cache;
        sampled_at = now_ms();
        xSemaphoreGive(cache_mutex);

        node_b_sample_t sample = {
            .sequence = sequence++,
            .timestamp_ms = sampled_at,
            .presence_out = -1,
            .presence_age_ms = age_ms(sampled_at, copy.presence_time_ms, copy.presence_seen),
            .lux = copy.lux,
            .lux_age_ms = age_ms(sampled_at, copy.lux_time_ms, copy.lux_seen),
        };
        sample.presence_fresh = copy.presence_seen && sample.presence_age_ms <= STALE_AFTER_MS;
        if (sample.presence_fresh) {
            sample.presence_out = (int8_t)copy.presence_out;
        }
        sample.lux_valid = copy.lux_seen && copy.lux_read_ok && sample.lux_age_ms <= STALE_AFTER_MS;
        sample.radar_age_ms = age_ms(sampled_at, copy.radar_time_ms, copy.radar_seen);
        sample.radar_health = ld2410_link_state(sampled_at,
            copy.radar_seen && copy.radar_transport_ok, copy.radar_time_ms);
        sample.presence_valid = sample.radar_health == LD2410_LINK_ONLINE;
        sample.target_state = copy.radar_report.target_state;
        sample.presence = sample.target_state != 0;
        sample.radar_frames = copy.radar_frames;
        sample.radar_rejected = copy.radar_rejected;
        sample.radar_rx_bytes = copy.radar_rx_bytes;

        if (!node_b_sender_publish(&sample)) {
            ESP_LOGW("ESPNOW", "Cannot queue sample=%lu",
                    (unsigned long)sample.sequence);
        }

        char presence[8] = "null";
        char lux[24] = "null";
        char presence_age[16] = "null";
        char lux_age[16] = "null";
        char radar_age[16] = "null";
        char target_state[8] = "null";
        if (sample.presence_fresh) {
            snprintf(presence, sizeof(presence), "%d", (int)sample.presence_out);
        }
        if (sample.lux_valid) {
            snprintf(lux, sizeof(lux), "%.2f", (double)sample.lux);
        }
        if (sample.presence_age_ms != UINT32_MAX) {
            snprintf(presence_age, sizeof(presence_age), "%lu", (unsigned long)sample.presence_age_ms);
        }
        if (sample.lux_age_ms != UINT32_MAX) {
            snprintf(lux_age, sizeof(lux_age), "%lu", (unsigned long)sample.lux_age_ms);
        }
        if (sample.radar_age_ms != UINT32_MAX) {
            snprintf(radar_age, sizeof(radar_age), "%lu", (unsigned long)sample.radar_age_ms);
        }
        if (sample.presence_valid) {
            snprintf(target_state, sizeof(target_state), "%u", (unsigned)sample.target_state);
        }
        // One complete JSON record per printf. Snapshot of independently timed reads.
        printf("NODE_B_DATA,{\"schema_version\":2,\"node_id\":\"B\",\"timestamp_ms\":%llu,"
               "\"sequence\":%lu,\"presence_out\":%s,\"presence_fresh\":%s,"
               "\"presence_age_ms\":%s,\"radar_health\":\"%s\",\"radar_age_ms\":%s,"
               "\"radar_frames\":%lu,\"radar_rejected\":%lu,\"radar_rx_bytes\":%lu,"
               "\"target_state\":%s,\"presence\":%s,\"presence_valid\":%s,"
               "\"lux\":%s,\"lux_valid\":%s,\"lux_age_ms\":%s}\n",
               (unsigned long long)sample.timestamp_ms, (unsigned long)sample.sequence,
               presence, sample.presence_fresh ? "true" : "false", presence_age,
               ld2410_link_name(sample.radar_health), radar_age,
               (unsigned long)sample.radar_frames, (unsigned long)sample.radar_rejected,
               (unsigned long)sample.radar_rx_bytes, target_state,
               sample.presence_valid ? (sample.presence ? "true" : "false") : "null",
               sample.presence_valid ? "true" : "false",
               lux, sample.lux_valid ? "true" : "false", lux_age);
        fflush(stdout);
        xTaskDelayUntil(&last_wake, pdMS_TO_TICKS(SAMPLE_PERIOD_MS));
    }
}

static void radar_uart_task(void *parameters)
{
    (void)parameters;
    ld2410_parser_t parser;
    ld2410_parser_reset(&parser);
    uart_event_t event;
    uint8_t bytes[128];
    uint64_t last_error_log_ms = 0;
    uint64_t last_diag_log_ms = 0;
    while (1) {
        if (xQueueReceive(radar_uart_queue, &event, pdMS_TO_TICKS(100)) != pdTRUE) {
            continue;
        }
        if (event.type == UART_DATA) {
            size_t remaining = event.size;
            while (remaining > 0) {
                size_t wanted = remaining < sizeof(bytes) ? remaining : sizeof(bytes);
                int count = uart_read_bytes(LD2410_UART, bytes, wanted, pdMS_TO_TICKS(100));
                if (count <= 0) {
                    break;
                }
                remaining -= (size_t)count;
                uint32_t rejected_before = parser.rejected_frames;
                for (int i = 0; i < count; ++i) {
                    ld2410_report_t report;
                    if (ld2410_parser_feed(&parser, bytes[i], &report)) {
                        xSemaphoreTake(cache_mutex, portMAX_DELAY);
                        cache.radar_seen = true;
                        cache.radar_transport_ok = true;
                        cache.radar_report = report;
                        cache.radar_time_ms = now_ms();
                        bool first = ++cache.radar_frames == 1;
                        xSemaphoreGive(cache_mutex);
                        if (first) {
                            ESP_LOGI(TAG, "[LD2410_UART] First valid report | type=%u | target_state=%u",
                                     (unsigned)report.data_type, (unsigned)report.target_state);
                        }
                        uint64_t diag_ms = now_ms();

                        if (diag_ms - last_diag_log_ms >= 2000) {
                            last_diag_log_ms = diag_ms;

                            ESP_LOGI(TAG,
                                "[RADAR_DIAG] state=%u | moving=%u cm energy=%u"
                                " | stationary=%u cm energy=%u",
                                 (unsigned)report.target_state,
                                 (unsigned)report.moving_distance_cm,
                                 (unsigned)report.moving_energy,
                                 (unsigned)report.stationary_distance_cm,
                                 (unsigned)report.stationary_energy);
                        }
                    }
                }
                xSemaphoreTake(cache_mutex, portMAX_DELAY);
                cache.radar_rx_bytes += (uint32_t)count;
                cache.radar_rejected += parser.rejected_frames - rejected_before;
                xSemaphoreGive(cache_mutex);
            }
        } else if (event.type == UART_FIFO_OVF || event.type == UART_BUFFER_FULL ||
                   event.type == UART_FRAME_ERR || event.type == UART_PARITY_ERR ||
                   event.type == UART_BREAK) {
            ESP_ERROR_CHECK(uart_flush_input(LD2410_UART));
            xQueueReset(radar_uart_queue);
            ld2410_parser_reset(&parser);
            xSemaphoreTake(cache_mutex, portMAX_DELAY);
            cache.radar_transport_ok = false;
            xSemaphoreGive(cache_mutex);
            uint64_t time_ms = now_ms();
            if (time_ms - last_error_log_ms >= 1000) {
                ESP_LOGW(TAG, "[LD2410_UART] RX error event=%d; waiting for a new valid report",
                         (int)event.type);
                last_error_log_ms = time_ms;
            }
        }
    }
}

static void presence_test_task(void *parameters)
{
    (void)parameters;
    vTaskDelay(pdMS_TO_TICKS(3000));
    TickType_t last_wake = xTaskGetTickCount();
    while (1) {
        int raw = gpio_get_level(LD2410_OUT_GPIO);
        xSemaphoreTake(cache_mutex, portMAX_DELAY);
        cache.presence_out = raw;
        cache.presence_time_ms = now_ms();
        cache.presence_seen = true;
        xSemaphoreGive(cache_mutex);
        xTaskDelayUntil(&last_wake, pdMS_TO_TICKS(SAMPLE_PERIOD_MS));
    }
}

static esp_err_t bh1750_start(i2c_master_dev_handle_t *device)
{
    *device = NULL;
    const uint8_t addresses[] = {0x23, 0x5C};
    esp_err_t result = ESP_ERR_NOT_FOUND;
    uint8_t address = 0;
    for (unsigned i = 0; i < sizeof(addresses) / sizeof(addresses[0]); ++i) {
        result = i2c_master_probe(light_bus, addresses[i], I2C_TIMEOUT_MS);
        if (result == ESP_OK) {
            address = addresses[i];
            break;
        }
        if (result != ESP_ERR_NOT_FOUND) {
            return result;
        }
    }
    if (result != ESP_OK) {
        return result;
    }
    i2c_device_config_t config = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = address,
        .scl_speed_hz = 100000,
    };
    result = i2c_master_bus_add_device(light_bus, &config, device);
    if (result != ESP_OK) {
        return result;
    }
    // Power on; reset data; MTreg=69; continuous high-resolution mode.
    // Each command is a separate I2C write, as specified by ROHM.
    const uint8_t commands[] = {0x01, 0x07, 0x42, 0x65, 0x10};
    for (unsigned i = 0; i < sizeof(commands) / sizeof(commands[0]); ++i) {
        result = i2c_master_transmit(*device, &commands[i], 1, I2C_TIMEOUT_MS);
        if (result != ESP_OK) {
            ESP_ERROR_CHECK(i2c_master_bus_rm_device(*device));
            *device = NULL;
            return result;
        }
    }
    // First conversion can take 180 ms at MTreg=69; wait 200 ms.
    vTaskDelay(pdMS_TO_TICKS(200));
    ESP_LOGI(TAG, "[BH1750] READY | address=0x%02X | SDA=IO4 | SCL=IO5", (unsigned)address);
    return ESP_OK;
}

static void light_test_task(void *parameters)
{
    (void)parameters;
    i2c_master_dev_handle_t device = NULL;
    while (1) {
        esp_err_t result;
        if (device == NULL) {
            result = bh1750_start(&device);
            if (result != ESP_OK) {
                update_light(false, 0.0f);
                ESP_LOGW(TAG, "[LIGHT_TEST] LUX=UNKNOWN | LUX_VALID=0 | init=%s | retry in 5s",
                         esp_err_to_name(result));
                vTaskDelay(pdMS_TO_TICKS(RETRY_PERIOD_MS));
                continue;
            }
        }
        uint8_t bytes[2];
        result = i2c_master_receive(device, bytes, sizeof(bytes), I2C_TIMEOUT_MS);
        if (result == ESP_OK) {
            uint16_t raw = ((uint16_t)bytes[0] << 8) | bytes[1];
            if (raw == UINT16_MAX) {
                update_light(false, 0.0f);
                ESP_LOGW(TAG, "[BH1750] SATURATED=1; lux marked invalid");
            } else {
                // H-resolution mode, MTreg=69: illuminance = raw / 1.2.
                float lux = raw / 1.2f;
                update_light(true, lux);
            }
            vTaskDelay(pdMS_TO_TICKS(SAMPLE_PERIOD_MS));
        } else {
            update_light(false, 0.0f);
            ESP_LOGW(TAG, "[BH1750] read=%s; lux invalid, retry in 5s", esp_err_to_name(result));
            ESP_ERROR_CHECK(i2c_master_bus_rm_device(device));
            device = NULL;
            vTaskDelay(pdMS_TO_TICKS(RETRY_PERIOD_MS));
        }
    }
}

static void print_station_mac(const char *node_name)
{
    uint8_t mac[6];

    ESP_ERROR_CHECK(esp_read_mac(mac, ESP_MAC_WIFI_STA));

    ESP_LOGI("ESPNOW",
             "NODE_%s_STA_MAC=" MACSTR,
             node_name, MAC2STR(mac));
}

static void wifi_station_init(void)
{
    // 1. Khoi tao vung luu cau hinh tren flash.
    esp_err_t err = nvs_flash_init();

    if (err == ESP_ERR_NVS_NO_FREE_PAGES ||
        err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }

    ESP_ERROR_CHECK(err);

    // 2. Chuan bi he thong mang va vong lap su kien.
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());

    // 3. Khoi tao driver Wi-Fi.
    wifi_init_config_t config = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&config));

    // 4. Cau hinh trong RAM, chon Station va bat Wi-Fi.
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_start());

    // 5. Tat tiet kiem dien khi thu nghiem va chon kenh.
    ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_NONE));
    ESP_ERROR_CHECK(esp_wifi_set_channel(
        ESPNOW_WIFI_CHANNEL,
        WIFI_SECOND_CHAN_NONE
    ));

    // 6. Doc lai cau hinh thuc te de kiem tra.
    uint8_t primary_channel = 0;
    wifi_second_chan_t secondary_channel = WIFI_SECOND_CHAN_NONE;
    uint8_t mac[6];

    ESP_ERROR_CHECK(esp_wifi_get_channel(
        &primary_channel,
        &secondary_channel
    ));

    ESP_ERROR_CHECK(esp_wifi_get_mac(WIFI_IF_STA, mac));

    ESP_LOGI("ESPNOW",
             "WIFI_READY | mode=STA | channel=%u | STA_MAC=" MACSTR,
             (unsigned)primary_channel,
             MAC2STR(mac));
}




void app_main(void)
{
    print_station_mac("B");
    wifi_station_init();
    node_b_sender_init(NODE_A_MAC, ESPNOW_WIFI_CHANNEL);

    ESP_LOGI(TAG, "Smart Energy Guardian - Node B: Step 4, LD2410C UART + OUT + BH1750");
    cache_mutex = xSemaphoreCreateMutex();
    ESP_ERROR_CHECK(cache_mutex != NULL ? ESP_OK : ESP_ERR_NO_MEM);
    gpio_config_t presence_config = {
        .pin_bit_mask = (1ULL << LD2410_OUT_GPIO),
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_ENABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_ERROR_CHECK(gpio_config(&presence_config));

    uart_config_t radar_uart_config = {
        .baud_rate = LD2410_BAUD,
        .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    };
    ESP_ERROR_CHECK(uart_driver_install(LD2410_UART, 4096, 0, 16, &radar_uart_queue, 0));
    ESP_ERROR_CHECK(uart_param_config(LD2410_UART, &radar_uart_config));
    ESP_ERROR_CHECK(uart_set_pin(LD2410_UART, UART_PIN_NO_CHANGE, LD2410_RX_GPIO,
                                UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));
    ESP_ERROR_CHECK(gpio_pullup_en(LD2410_RX_GPIO));
    ESP_ERROR_CHECK(uart_flush_input(LD2410_UART));
    ESP_LOGI(TAG, "[LD2410_UART] UART1 RX=IO6 | 256000 baud, 8N1 | receive only");

    i2c_master_bus_config_t bus_config = {
        .i2c_port = I2C_NUM_0,
        .sda_io_num = BH1750_SDA_GPIO,
        .scl_io_num = BH1750_SCL_GPIO,
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = true,
    };
    ESP_ERROR_CHECK(i2c_new_master_bus(&bus_config, &light_bus));
    ESP_ERROR_CHECK(xTaskCreate(presence_test_task, "presence_test", 3072, NULL, 5, NULL)
                    == pdPASS ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(xTaskCreate(light_test_task, "light_test", 4096, NULL, 5, NULL)
                    == pdPASS ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(xTaskCreate(sample_task, "sample_output", 4096, NULL, 4, NULL)
                    == pdPASS ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(xTaskCreate(radar_uart_task, "radar_uart", 4096, NULL, 6, NULL)
                    == pdPASS ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_LOGW(TAG, "ONLINE means recent valid UART reports, not a complete radar self-test.");
}
