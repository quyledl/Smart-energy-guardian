#include "rpc_handler.h"

#include <stdio.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>

#include "buzzer_control.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "cJSON.h"
#include "driver/usb_serial_jtag.h"
#include "driver/usb_serial_jtag_vfs.h"

#define RPC_RX_CHUNK_SIZE 64
#define RPC_LINE_SIZE 512

static void rpc_send_ack(
    const char *request_id,
    bool result,
    const char *error)
{
    cJSON *ack = cJSON_CreateObject();

    if (ack == NULL)
    {
        return;
    }

    cJSON_AddStringToObject(
        ack,
        "request_id",
        request_id
    );

    if (error == NULL)
    {
        cJSON_AddBoolToObject(
            ack,
            "result",
            result
        );
    }
    else
    {
        cJSON *error_obj =
            cJSON_AddObjectToObject(
                ack,
                "result"
            );

        if (error_obj == NULL)
        {
            cJSON_Delete(ack);
            return;
        }

        cJSON_AddStringToObject(
            error_obj,
            "error",
            error
        );
    }

    char *json_text =
        cJSON_PrintUnformatted(ack);

    if (json_text != NULL)
    {
        printf("SEG_ACK,%s\n", json_text);

        cJSON_free(json_text);
    }

    cJSON_Delete(ack);
}

static void rpc_handle_json(
    const char *json_text)
{
    cJSON *root = cJSON_ParseWithOpts(
        json_text,
        NULL,
        1
    );

    if (root == NULL ||
        !cJSON_IsObject(root))
    {
        printf("[RPC] Invalid JSON\n");

        cJSON_Delete(root);

        return;
    }

    cJSON *id_item =
        cJSON_GetObjectItemCaseSensitive(
            root,
            "request_id"
        );

    cJSON *method_item =
        cJSON_GetObjectItemCaseSensitive(
            root,
            "method"
        );

    cJSON *params_item =
        cJSON_GetObjectItemCaseSensitive(
            root,
            "params"
        );

    if (!cJSON_IsString(id_item) ||
        id_item->valuestring == NULL ||
        id_item->valuestring[0] == '\0')
    {
        printf("[RPC] Invalid request ID\n");

        cJSON_Delete(root);

        return;
    }

    const char *request_id =
        id_item->valuestring;
    if (strlen(request_id) > 96) {
        rpc_send_ack(request_id, false, "request ID too long");
        cJSON_Delete(root);
        return;
    }

    if (!cJSON_IsString(method_item) ||
        method_item->valuestring == NULL)
    {
        rpc_send_ack(
            request_id,
            false,
            "invalid method"
        );

        cJSON_Delete(root);

        return;
    }

    const char *method =
        method_item->valuestring;

    if (strcmp(method, "getStateMUTE") == 0)
    {
        rpc_send_ack(
            request_id,
            buzzer_control_get_mute(),
            NULL
        );
    }
    else if (strcmp(method, "setStateMUTE") == 0)
    {
        if (!cJSON_IsBool(params_item))
        {
            rpc_send_ack(request_id,false,"params must be boolean");
        }
        else
        {
            bool muted = cJSON_IsTrue(params_item);
            esp_err_t err =buzzer_control_set_mute(muted);

            if (err == ESP_OK)
            {
                bool current_state =buzzer_control_get_mute();
                printf("[RPC] buzzer_muted=%d\n",current_state);

                rpc_send_ack(request_id,current_state, NULL);
            }
            else
            {
                rpc_send_ack(
                    request_id,
                    false,
                    "buzzer control failed"
                );
            }
        }
    }
    else
    {
        rpc_send_ack(
            request_id,
            false,
            "unsupported method"
        );
    }

    cJSON_Delete(root);
}

static void rpc_handle_line(const char *line)
{
    if (strcmp(line, "PING") == 0)
    {
        printf("[RPC_TX] PONG\n");

        return;
    }

    const char *prefix = "SEG_CMD,";

    size_t prefix_length = strlen(prefix);

    if (strncmp(
            line,
            prefix,
            prefix_length
        ) == 0)
    {
        rpc_handle_json(
            line + prefix_length
        );
    }
    else
    {
        printf("[RPC] Invalid command prefix\n");
    }
}

static void rpc_rx_task(void *pvParameters)
{
    (void)pvParameters;
    uint8_t rx_buffer[RPC_RX_CHUNK_SIZE];

    char line_buffer[RPC_LINE_SIZE];

    size_t line_length = 0;

    bool discard_line = false;

    printf("[RPC] RX task started\n");

    while (1)
    {
        int received = usb_serial_jtag_read_bytes(
            rx_buffer,
            sizeof(rx_buffer),
            pdMS_TO_TICKS(100)
        );

        if (received <= 0)
        {
            continue;
        }

        for (int i = 0; i < received; i++)
        {
            char ch = (char)rx_buffer[i];
            if (ch == '\0') {
                discard_line = true;
                continue;
            }

            if (ch == '\n' || ch == '\r')
            {
                if (!discard_line && line_length > 0)
                {
                    line_buffer[line_length] = '\0';

                    rpc_handle_line(line_buffer);
                }

                line_length = 0;
                discard_line = false;
            }
            else if (!discard_line)
            {
                if (line_length < sizeof(line_buffer) - 1)
                {
                    line_buffer[line_length++] = ch;
                }
                else
                {
                    discard_line = true;

                    printf("[RPC] Input too long\n");
                }
            }
        }
    }
}

esp_err_t rpc_handler_init(void)
{
    usb_serial_jtag_driver_config_t config =
    {
        .rx_buffer_size = 1024,
        .tx_buffer_size = 4096
    };

    esp_err_t err =
        usb_serial_jtag_driver_install(&config);

    if (err != ESP_OK)
    {
        return err;
    }

    usb_serial_jtag_vfs_use_driver();

    BaseType_t result = xTaskCreate(
        rpc_rx_task,
        "RPC_RX",
        4096,
        NULL,
        4,
        NULL
    );

    if (result != pdPASS)
    {
        usb_serial_jtag_vfs_use_nonblocking();

        usb_serial_jtag_driver_uninstall();

        return ESP_ERR_NO_MEM;
    }

    printf("[RPC] Initialized successfully\n");

    return ESP_OK;
}
