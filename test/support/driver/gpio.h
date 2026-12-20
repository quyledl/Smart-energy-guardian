#pragma once
#include "esp_err.h"
#define GPIO_NUM_8 8
#define GPIO_MODE_OUTPUT 1
esp_err_t gpio_set_level(int pin, int value);
esp_err_t gpio_reset_pin(int pin);
esp_err_t gpio_set_direction(int pin, int mode);
