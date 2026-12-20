#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>

#include "ai_state.h"
#include "ai_bridge.h"
#include "node_b_receiver.h"
#include "esp_now.h"
#include "nvs_flash.h"
#include "esp_netif.h"
#include "esp_event.h"
#include "esp_wifi.h"
#include "telemetry_json.h"
#include "rpc_handler.h"
#include "buzzer_control.h"
#include "local_web.h"

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"

#include "driver/uart.h"
#include "driver/gpio.h"
#include "esp_err.h"
#include "esp_timer.h"
#include "esp_log.h"
#include "esp_mac.h"

#include "pzem_sensor.h"
#include "energy_history.h"
#include "mock_sensor.h"

#define LED_GPIO GPIO_NUM_48
#define ENERGY_QUEUE_LENGTH 10
#define SAMPLE_PERIOD_MS    2000
#define ESPNOW_WIFI_CHANNEL 6

/* Add #include "ai_bridge.h" to main.c, then place this block above processing_task(). */

/* 0: actual PZEM watts; 1: simulated high 60 W; 2: simulated low 5 W. */
#ifndef AI_DEMO_MODE
#define AI_DEMO_MODE 0
#endif

#if AI_DEMO_MODE < 0 || AI_DEMO_MODE > 2
#error "AI_DEMO_MODE must be 0, 1 or 2"
#endif

static void process_ai_sample(const energy_sample_t *sample)
{
    float input_w = sample->power_w;
    const char *source = "PZEM_REAL";

#if AI_DEMO_MODE == 1
    input_w = 60.0f;
    source = "SIM_HIGH_60W";
#elif AI_DEMO_MODE == 2
    input_w = 5.0f;
    source = "SIM_LOW_5W";
#endif

    int64_t started_us = esp_timer_get_time();
    energy_ai_result_t r = energy_ai_process(
        sample->uptime_ms, sample->sequence, input_w, sample->valid
    );
    int64_t inference_us = esp_timer_get_time() - started_us;

    ai_state_record_t record = {
        .sample_ms = sample->uptime_ms,
        .sequence = sample->sequence,
        .source = (ai_source_t)AI_DEMO_MODE,
        .raw_power_w = sample->power_w,
        .input_power_w = input_w,
        .inference_us = inference_us,
        .result = r
    };
    ai_state_publish(&record);

    ai_state_snapshot_t view;

    if (ai_state_snapshot(&view)) {
        esp_err_t buzzer_err =
            buzzer_control_set_alarm(
                sample->valid &&
                view.decision_valid &&
                view.last.sequence == sample->sequence &&
                view.last.sample_ms == sample->uptime_ms &&
                view.last.source == AI_SOURCE_PZEM_REAL,

                view.last.result.alarm_active
            );

        if (buzzer_err != ESP_OK)
        {
            printf("[BUZZER] Control failed\n");
        }

        printf("[AI_STATE] sequence=%lu | fresh=%u"
               " | decision_valid=%u | alarm=%s\n",
               (unsigned long)view.last.sequence,
               view.fresh ? 1U : 0U,
               view.decision_valid ? 1U : 0U,
               view.decision_valid
                   ? (view.last.result.alarm_active ? "1" : "0")
                   : "UNKNOWN");
    }

    if (!r.ready) {
        printf("[AI] source=%s | sequence=%lu | status=%s"
               " | ready=0 | alarm=UNKNOWN | inference_us=%lld\n",
               source, (unsigned long)sample->sequence,
               energy_ai_status_name(r.status), (long long)inference_us);
        return;
    }

    printf(
        "[AI] model=%s | source=%s"
        " | sequence=%lu"
        " | raw_P=%.2f W"
        " | input_P=%.2f W"
        " | mean=%.3f W"
        " | load_class=%s"
        " | transition_count=%u"
        " | high_power_limit=%.2f W"
        " | alarm=%u"
        " | inference_us=%lld\n",

        energy_ai_model_version(),
        source,
        (unsigned long)sample->sequence,

        sample->power_w,
        input_w,
        r.mean_power_w,

        r.load_class,
        (unsigned)r.transition_count,
        r.high_power_limit_w,

        r.alarm_active ? 1U : 0U,
        (long long)inference_us
    );

    if (r.alarm_started) {
        printf("[AI_EVENT] START | source=%s | sequence=%lu\n",
               source, (unsigned long)sample->sequence);
    }
    if (r.alarm_cleared) {
        printf("[AI_EVENT] CLEAR | source=%s | sequence=%lu\n",
               source, (unsigned long)sample->sequence);
    }
}


static const uint8_t NODE_B_MAC[6] = {
    0x80, 0x53, 0xE0, 0x0A, 0x57, 0x9C
};

static QueueHandle_t energy_queue = NULL;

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

    ESP_ERROR_CHECK(
        esp_netif_create_default_wifi_ap() != NULL
            ? ESP_OK : ESP_FAIL
    );

    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_APSTA));

    wifi_config_t ap_config = {
        .ap = {
            .ssid = "SmartEnergyGuardian",
            .password = "SEGdemo2026",
            .channel = ESPNOW_WIFI_CHANNEL,
            .max_connection = 2,
            .authmode = WIFI_AUTH_WPA2_PSK
        }
    };

    ESP_ERROR_CHECK(
        esp_wifi_set_config(WIFI_IF_AP, &ap_config)
    );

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

static void sensor_task(void *pvParameters)
{
    TickType_t last_wake = xTaskGetTickCount();
    uint32_t sequence = 0;

    while (1)
    {
        energy_sample_t sample = {0};

        bool ok = pzem_read(&sample);

        // Gan sau pzem_read(), vi ham doc co xoa struct.
        sample.sequence = sequence++;
        sample.channel_id = 1;
        sample.uptime_ms =
            (uint64_t)(esp_timer_get_time() / 1000);
        sample.valid = ok && sample.valid;

        if (!sample.valid)
        {
            printf("[SENSOR] PZEM read failed | ID: %lu\n",
                   (unsigned long)sample.sequence);
        }

        // Gui ca mau loi de processing_task nhan biet.
        if (xQueueSend(energy_queue, &sample, 0) != pdPASS)
        {
            printf("[QUEUE] FULL! Dropped ID: %lu\n",
                   (unsigned long)sample.sequence);
        }

        xTaskDelayUntil(
            &last_wake,
            pdMS_TO_TICKS(SAMPLE_PERIOD_MS)
        );
    }
}

static void processing_task(void *pvParameters)
{
    energy_sample_t sample;

    while (1)
    {
        if (xQueueReceive(
                energy_queue,
                &sample,
                portMAX_DELAY) == pdPASS)
        {
            process_ai_sample(&sample);
            telemetry_json_print(&sample);
            printf(
            "DATA,%llu,%lu,%u,%.1f,%.3f,%.2f,%.6f,%.1f,%.2f,%u\n",
            (unsigned long long)sample.uptime_ms,
            (unsigned long)sample.sequence,
            (unsigned)sample.channel_id,
            sample.voltage_v,
            sample.current_a,
            sample.power_w,
            sample.energy_kwh,
            sample.frequency_hz,
            sample.power_factor,
            sample.valid ? 1U : 0U
            );

            // 1. Luu mau vao Ring Buffer
            if (!energy_history_add(&sample))
            {
                printf("[ERROR] Cannot save energy sample!\n");
            }

            // 2. Kiem tra Ring Buffer moi 5 mau
            // === THEM DOAN CODE CUA BAN O DAY ===
            if (sample.sequence % 5 == 4)
            {
                static energy_sample_t window[ENERGY_HISTORY_CAPACITY];

                size_t n = energy_history_snapshot(
                    window,
                    ENERGY_HISTORY_CAPACITY
                );

                if (n > 0)
                {
                    printf(
                        "[HISTORY] Count: %u/%u "
                        "| Oldest ID: %lu "
                        "| Newest ID: %lu\n",
                        (unsigned)n,
                        (unsigned)ENERGY_HISTORY_CAPACITY,
                        (unsigned long)window[0].sequence,
                        (unsigned long)window[n - 1].sequence
                    );
                }
            }
            // === KET THUC DOAN CODE THEM ===

            // 3. Kiem tra du lieu hop le
            if (!sample.valid)
            {
                printf("[PROCESS] Invalid sample!\n");
                continue;
            }

            // 4. Hien thi du lieu
            printf(
                "[PROCESS] ID: %lu | V: %.1f V "
                "| I: %.3f A | P: %.2f W "
                "| E: %.6f kWh\n",
                (unsigned long)sample.sequence,
                sample.voltage_v,
                sample.current_a,
                sample.power_w,
                sample.energy_kwh
            );
        }
    }
}


static uint16_t modbus_crc16(
    const uint8_t *data,
    size_t length)
{
    uint16_t crc = 0xFFFF;

    for (size_t i = 0; i < length; i++)
    {
        crc ^= data[i];

        for (int bit = 0; bit < 8; bit++)
        {
            if (crc & 0x0001)
            {
                crc = (crc >> 1) ^ 0xA001;
            }
            else
            {
                crc >>= 1;
            }
        }
    }

    return crc;
}


static void test_pzem_parser(void)
{
    // Khung phan hoi Modbus mau 25 byte
    uint8_t response[] = {
        0x01, 0x04, 0x14,
        0x08, 0x98,
        0x00, 0xFA,
        0x00, 0x00,
        0x01, 0xEF,
        0x00, 0x00,
        0x00, 0x01,
        0x00, 0x00,
        0x01, 0xF4,
        0x00, 0x5A,
        0x00, 0x00,
        0xEE, 0x0D
    };

    energy_sample_t result = {0};

    bool ok = pzem_parse_response(
        response,
        sizeof(response),
        &result
    );

    if (ok)
    {
        printf(
            "[PZEM TEST] PASS | V=%.1f "
            "| I=%.3f | P=%.1f "
            "| E=%.3f | F=%.1f | PF=%.2f\n",
            result.voltage_v,
            result.current_a,
            result.power_w,
            result.energy_kwh,
            result.frequency_hz,
            result.power_factor
        );
    }
    else
    {
        printf("[PZEM TEST] FAIL\n");
    }

    // Co tinh lam sai mot byte de test CRC
    response[3] ^= 0x01;

    ok = pzem_parse_response(
        response,
        sizeof(response),
        &result
    );

    printf(
        "[CRC TEST] Corrupted response rejected: %s\n",
        !ok ? "PASS" : "FAIL"
    );
}


static void test_uart_loopback(void)
{
    ESP_ERROR_CHECK(pzem_uart_init(9, 10));

    const uint8_t tx_data[] = {
        0x53, 0x45, 0x47, 0x5F,
        0x4F, 0x4B, 0x55, 0xAA,
        0x00, 0xFF
    };

    int pass = 0;
    int fail = 0;

    vTaskDelay(pdMS_TO_TICKS(200));

    printf("\n===== UART STABILITY TEST =====\n");

    for (int i = 0; i < 100; i++)
    {
        uint8_t rx_data[sizeof(tx_data)] = {0};

        ESP_ERROR_CHECK(uart_flush_input(UART_NUM_1));

        int sent = uart_write_bytes(
            UART_NUM_1,
            tx_data,
            sizeof(tx_data)
        );

        ESP_ERROR_CHECK(
            uart_wait_tx_done(
                UART_NUM_1,
                pdMS_TO_TICKS(200)
            )
        );

        int received = uart_read_bytes(
            UART_NUM_1,
            rx_data,
            sizeof(rx_data),
            pdMS_TO_TICKS(200)
        );

        if (sent == sizeof(tx_data) &&
            received == sizeof(tx_data) &&
            memcmp(tx_data, rx_data,
                   sizeof(tx_data)) == 0)
        {
            pass++;
        }
        else
        {
            fail++;

            printf("[TEST %d] FAIL | RX: %d bytes | ",
                   i + 1, received);

            for (int j = 0; j < received; j++)
            {
                printf("%02X ", rx_data[j]);
            }

            printf("\n");
        }

        vTaskDelay(pdMS_TO_TICKS(50));
    }

    printf("\n[UART RESULT] PASS: %d/100\n", pass);
    printf("[UART RESULT] FAIL: %d/100\n", fail);
}

static void led_task(void *pvParameters)
{
    while (1)
    {
        gpio_set_level(LED_GPIO, 1);
        vTaskDelay(pdMS_TO_TICKS(1000));

        gpio_set_level(LED_GPIO, 0);
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}

static void test_txs_gpio(void)
{
    gpio_config_t rx_cfg = {
        .pin_bit_mask = (1ULL << GPIO_NUM_10),
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE
    };

    ESP_ERROR_CHECK(gpio_config(&rx_cfg));

    gpio_config_t tx_cfg = {
        .pin_bit_mask = (1ULL << GPIO_NUM_9),
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE
    };

    ESP_ERROR_CHECK(gpio_config(&tx_cfg));

    const int pattern[] = {
        1, 0, 1, 0, 0, 1, 1, 0,
        1, 1, 0, 0, 1, 0, 1, 1
    };

    int total = 0;
    int correct = 0;

    printf("\n===== TXS CHANNEL TEST =====\n");

    for (int round = 0; round < 3; round++)
    {
        for (int i = 0; i < 16; i++)
        {
            ESP_ERROR_CHECK(
                gpio_set_level(GPIO_NUM_9, pattern[i])
            );

            vTaskDelay(pdMS_TO_TICKS(100));

            int received = gpio_get_level(GPIO_NUM_10);

            total++;

            if (received == pattern[i])
            {
                correct++;
            }

            printf(
                "[TXS] TX=%d | RX=%d | %s\n",
                pattern[i],
                received,
                received == pattern[i] ? "OK" : "ERROR"
            );
        }
    }

    printf("\n[TXS RESULT] %d/%d bits correct\n",
           correct, total);

    if (correct == total)
    {
        printf("[TXS RESULT] PASS\n");
    }
    else
    {
        printf("[TXS RESULT] FAIL\n");
    }

    // Tro ve trang thai input sau khi test
    ESP_ERROR_CHECK(
        gpio_set_direction(GPIO_NUM_9, GPIO_MODE_INPUT)
    );
}


static void test_pzem_real(void)
{
    printf("\n===== PZEM REAL SENSOR TEST =====\n");

    // 1. Khoi tao UART1
    esp_err_t err = pzem_uart_init(9, 10);

    if (err != ESP_OK)
    {
        printf("[PZEM] UART Init FAIL: %s\n",
               esp_err_to_name(err));
        return;
    }

    printf("[PZEM] UART Init PASS\n");

    // 2. Cho mach on dinh
    vTaskDelay(pdMS_TO_TICKS(1000));

    int pass = 0;
    int fail = 0;

    // 3. Doc cam bien 10 lan
    for (int i = 0; i < 10; i++)
    {
        energy_sample_t sample = {0};

        printf("\n[PZEM TEST] Attempt %d/10\n", i + 1);

        bool ok = pzem_read(&sample);

        // 4. Kiem tra tinh hop le
        if (ok && sample.valid)
        {
            pass++;

            printf("[PZEM REAL] READ PASS\n");

            printf("Voltage:      %.1f V\n",
                   sample.voltage_v);

            printf("Current:      %.3f A\n",
                   sample.current_a);

            printf("Power:        %.1f W\n",
                   sample.power_w);

            printf("Energy:       %.3f kWh\n",
                   sample.energy_kwh);

            printf("Frequency:    %.1f Hz\n",
                   sample.frequency_hz);

            printf("Power factor: %.2f\n",
                   sample.power_factor);
        }
        else
        {
            fail++;
            printf("[PZEM REAL] READ FAIL\n");
        }

        // 5. Cho truoc lan doc tiep theo
        vTaskDelay(pdMS_TO_TICKS(2000));
    }

    // 6. Thong ke ket qua
    printf("\n===== PZEM TEST RESULT =====\n");
    printf("PASS: %d/10\n", pass);
    printf("FAIL: %d/10\n", fail);
}

static void print_station_mac(const char *node_name)
{
    uint8_t mac[6];

    ESP_ERROR_CHECK(esp_read_mac(mac, ESP_MAC_WIFI_STA));

    ESP_LOGI("ESPNOW",
             "NODE_%s_STA_MAC=" MACSTR,
             node_name, MAC2STR(mac));
}

// Chuong trinh chinh
void app_main(void)
{
    ESP_ERROR_CHECK(buzzer_control_init());
    ESP_ERROR_CHECK(rpc_handler_init());
    print_station_mac("A");
    wifi_station_init();
    node_b_receiver_init(NODE_B_MAC);

    printf("Smart Energy Guardian Started!\n");
    // test_txs_gpio();       // Kiem tra muc logic truoc
    // test_uart_loopback();  // Sau do moi khoi tao UART1
    // test_pzem_parser();
    // test_pzem_real();
    ESP_ERROR_CHECK(pzem_uart_init(9, 10));

    const uint8_t request[] = {
        0x01, 0x04, 0x00,
        0x00, 0x00, 0x0A
    };

    uint16_t crc = modbus_crc16(
        request,
        sizeof(request)
    );

    printf(
        "[MODBUS] Request: 01 04 00 00 00 0A %02X %02X\n",
        (unsigned)(crc & 0xFF),
        (unsigned)((crc >> 8) & 0xFF)
    );

    energy_queue = xQueueCreate(
    ENERGY_QUEUE_LENGTH,
    sizeof(energy_sample_t)
    );

    if (energy_queue == NULL)
    {
        printf("[ERROR] Cannot create energy queue!\n");
        abort();
    }

    if (!energy_history_init())
    {
        printf("[ERROR] Cannot initialize history!\n");
        abort();
    }

    printf("[INIT] Energy history ready!\n");

    printf("[INIT] Energy queue created!\n");
    // Khoi tao GPIO
    ESP_ERROR_CHECK(gpio_reset_pin(LED_GPIO));

    ESP_ERROR_CHECK(
        gpio_set_direction(LED_GPIO, GPIO_MODE_OUTPUT)
    );

    ESP_ERROR_CHECK(gpio_set_level(LED_GPIO, 0));

    ESP_ERROR_CHECK(ai_state_init() ? ESP_OK : ESP_ERR_NO_MEM);
    printf("[AI_STATE] READY\n");
    energy_ai_reset();

    esp_err_t web_err = local_web_start();

    if (web_err != ESP_OK)
    {
        ESP_LOGE("LOCAL_WEB",
             "Start failed: %s",
             esp_err_to_name(web_err));
    }

    printf("[AI_INIT] model=%s | context_bytes=%u | demo_mode=%d\n",
           energy_ai_model_version(),
        (unsigned)energy_ai_context_bytes(),
        AI_DEMO_MODE);
    
    if (xTaskCreate(
        processing_task,
        "ProcessingTask",
        4096,
        NULL,
        4,
        NULL) != pdPASS)
    {
        abort();
    }

    // Tao Sensor Task
    if (xTaskCreate(
            sensor_task,
            "SensorTask",
            4096,
            NULL,
            5,
            NULL) != pdPASS)
    {
        abort();
    }

    // Tao LED Task
    if (xTaskCreate(
            led_task,
            "LEDTask",
            2048,
            NULL,
            3,
            NULL) != pdPASS)
    {
        abort();
    }

}
