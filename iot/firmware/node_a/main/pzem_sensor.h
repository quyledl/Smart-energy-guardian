
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"
#include "energy_types.h"

// Khoi tao UART khi da xac nhan chan ket noi
esp_err_t pzem_uart_init(int tx_gpio, int rx_gpio);

// Giai ma khung Modbus 25 byte
bool pzem_parse_response(
    const uint8_t *frame,
    size_t length,
    energy_sample_t *sample
);

// Doc du lieu that tu PZEM qua UART
bool pzem_read(energy_sample_t *sample);
