#pragma once
#include "esp_err.h"
#include <stdint.h>
#include <stddef.h>
typedef struct {unsigned rx_buffer_size, tx_buffer_size;} usb_serial_jtag_driver_config_t;
esp_err_t usb_serial_jtag_driver_install(const usb_serial_jtag_driver_config_t *config);
esp_err_t usb_serial_jtag_driver_uninstall(void);
int usb_serial_jtag_read_bytes(void *buffer, size_t length, uint32_t ticks);
