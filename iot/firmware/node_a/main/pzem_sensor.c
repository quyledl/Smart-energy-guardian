
#include "pzem_sensor.h"

#include <stdio.h>
#include <string.h>

#include "driver/uart.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define PZEM_UART UART_NUM_1
#define PZEM_ADDRESS 0xF8
#define PZEM_RESPONSE_LENGTH 25

static bool uart_ready = false;

// Tinh CRC-16 Modbus
static uint16_t pzem_crc16(
    const uint8_t *data,
    size_t length)
{
    uint16_t crc = 0xFFFF;

    for (size_t i = 0; i < length; i++)
    {
        crc ^= data[i];

        for (int bit = 0; bit < 8; bit++)
        {
            if (crc & 1)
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

// Lay gia tri 16 bit cua mot thanh ghi
static uint16_t get_register(
    const uint8_t *frame,
    size_t register_index)
{
    size_t pos = 3 + register_index * 2;

    return ((uint16_t)frame[pos] << 8)
           | frame[pos + 1];
}

// Giai ma phan hoi Modbus
bool pzem_parse_response(
    const uint8_t *frame,
    size_t length,
    energy_sample_t *sample)
{
    if (sample == NULL)
    {
        return false;
    }

    memset(sample, 0, sizeof(*sample));

    if (frame == NULL ||
        length != PZEM_RESPONSE_LENGTH)
    {
        return false;
    }

    // Kiem tra dia chi, lenh va so byte
    if (frame[0] == 0x00 ||
        frame[0] > 0xF8 ||
        frame[1] != 0x04 ||
        frame[2] != 0x14)
    {
        return false;
    }

    // Kiem tra CRC
    uint16_t crc = pzem_crc16(frame, 23);

    if (frame[23] != (uint8_t)(crc & 0xFF) ||
        frame[24] != (uint8_t)(crc >> 8))
    {
        return false;
    }

    // Giai ma cac thanh ghi
    uint32_t current_raw =
        ((uint32_t)get_register(frame, 2) << 16)
        | get_register(frame, 1);

    uint32_t power_raw =
        ((uint32_t)get_register(frame, 4) << 16)
        | get_register(frame, 3);

    uint32_t energy_raw =
        ((uint32_t)get_register(frame, 6) << 16)
        | get_register(frame, 5);

    sample->voltage_v =
        get_register(frame, 0) / 10.0f;

    sample->current_a =
        current_raw / 1000.0f;

    sample->power_w =
        power_raw / 10.0f;

    sample->energy_kwh =
        energy_raw / 1000.0f;

    sample->frequency_hz =
        get_register(frame, 7) / 10.0f;

    sample->power_factor =
        get_register(frame, 8) / 100.0f;

    sample->channel_id = 1;
    sample->valid = true;

    return true;
}

// Khoi tao UART
esp_err_t pzem_uart_init(int tx_gpio, int rx_gpio)
{
    uart_config_t config = {
        .baud_rate = 9600,
        .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
    };

    esp_err_t err =
        uart_param_config(PZEM_UART, &config);

    if (err != ESP_OK)
        return err;

    err = uart_set_pin(
        PZEM_UART,
        tx_gpio,
        rx_gpio,
        UART_PIN_NO_CHANGE,
        UART_PIN_NO_CHANGE
    );

    if (err != ESP_OK)
        return err;

    err = uart_driver_install(
        PZEM_UART,
        256,
        0,
        0,
        NULL,
        0
    );

    if (err == ESP_OK)
    {
        uart_ready = true;
    }

    return err;
}

// Doc du lieu PZEM that
bool pzem_read(energy_sample_t *sample)
{
    if (sample == NULL)
        return false;

    memset(sample, 0, sizeof(*sample));

    if (!uart_ready)
        return false;

    // Doc 10 thanh ghi tu dia chi 0x0000
    uint8_t request[8] = {
        PZEM_ADDRESS, 0x04,
        0x00, 0x00, 0x00, 0x0A,
        0x00, 0x00
    };

    uint16_t crc = pzem_crc16(request, 6);

    request[6] = (uint8_t)(crc & 0xFF);
    request[7] = (uint8_t)(crc >> 8);

    printf("[PZEM TX] ");

    for (size_t i = 0; i < sizeof(request); i++)
    {
        printf("%02X ", (unsigned)request[i]);
    }

    printf("\n");

    // Xoa du lieu cu trong RX
    if (uart_flush_input(PZEM_UART) != ESP_OK)
        return false;

    // Gui lenh
    int written = uart_write_bytes(
        PZEM_UART,
        request,
        sizeof(request)
    );

    if (written != sizeof(request))
        return false;

    uint8_t response[PZEM_RESPONSE_LENGTH] = {0};
    size_t received = 0;

    // Cho toi da 800 ms
    int64_t deadline =
        esp_timer_get_time() + 800000;

    while (received < sizeof(response) &&
           esp_timer_get_time() < deadline)
    {
        int n = uart_read_bytes(
            PZEM_UART,
            response + received,
            sizeof(response) - received,
            pdMS_TO_TICKS(50)
        );

        if (n < 0)
            return false;

        received += (size_t)n;
    }

    printf("[PZEM RX] %u bytes: ",
           (unsigned)received);

    for (size_t i = 0; i < received; i++)
    {
        printf("%02X ", (unsigned)response[i]);
    }

    printf("\n");

    if (received == 0)
    {
        printf("[PZEM] TIMEOUT\n");
        return false;
    }

    // Kiem tra va giai ma
    bool ok = pzem_parse_response(
        response,
        received,
        sample
    );

    if (ok)
    {
        sample->uptime_ms =
            esp_timer_get_time() / 1000;
    }

    return ok;
}
