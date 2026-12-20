idf_component_register(
    SRCS "main.c" "ld2410_parser.c" "node_b_sender.c"
    INCLUDE_DIRS "."
    REQUIRES
        freertos
        esp_driver_gpio
        esp_driver_i2c
        esp_driver_uart
        esp_timer
        log
        esp_hw_support
        nvs_flash
        esp_netif
        esp_event
        esp_wifi
)