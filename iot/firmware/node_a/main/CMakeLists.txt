idf_component_register(
    SRCS
        "main.c"
        "mock_sensor.c"
        "energy_history.c"
        "pzem_sensor.c"
        "node_b_receiver.c"
        "tinyml/src/anomaly_detector.cpp"
        "tinyml/ai_bridge.cpp"
        "tinyml/ai_state.c"
        "telemetry_json.c"
        "rpc_handler.c"
        "buzzer_control.c"
        "local_web.c"

    INCLUDE_DIRS
        "."
        "tinyml"
        "tinyml/include"

    REQUIRES
        freertos
        esp_timer
        esp_driver_gpio
        esp_driver_uart
        esp_hw_support
        nvs_flash
        esp_netif
        esp_event
        esp_wifi
        esp_driver_usb_serial_jtag
        esp_http_server
)
target_compile_options(${COMPONENT_LIB} PRIVATE -fno-fast-math)