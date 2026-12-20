#include "node_b_receiver.h"
#include "node_b_absence.h"

#include <stdio.h>
#include <string.h>
#include "esp_err.h"
#include "esp_log.h"
#include "esp_now.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

typedef struct {
    uint64_t received_ms;
    uint8_t payload[SEG_B_PACKET_SIZE];
} receiver_event_t;

static QueueHandle_t rx_queue;
static SemaphoreHandle_t state_mutex;
static TaskHandle_t rx_task_handle;
static uint8_t expected_mac[6];
static bool state_seen;
static seg_b_data_t state_data;
static uint64_t state_received_ms;
static bool state_absent;
static uint64_t state_absent_since_ms;

static uint64_t receiver_now_ms(void)
{
    return (uint64_t)(esp_timer_get_time() / 1000);
}

bool node_b_receiver_snapshot(node_b_snapshot_t *out)
{
    if (out == NULL) return false;
    memset(out, 0, sizeof(*out));
    if (state_mutex == NULL) return false;
    uint64_t received_ms;
    bool absent;
    uint64_t absent_since_ms;
    xSemaphoreTake(state_mutex, portMAX_DELAY);
    out->seen = state_seen;
    out->last_sample = state_data;
    received_ms = state_received_ms;
    absent = state_absent;
    absent_since_ms = state_absent_since_ms;
    xSemaphoreGive(state_mutex);
    if (!out->seen) return false;
    uint64_t now = receiver_now_ms();
    out->receive_age_ms = now >= received_ms ? now - received_ms : UINT64_MAX;
    out->link_fresh = out->receive_age_ms <= SEG_B_LINK_STALE_MS;
    const seg_b_data_t *s = &out->last_sample;
    out->presence_valid_now = out->link_fresh && (s->flags & SEG_B_PRESENCE_VALID) &&
        seg_b_age_is_fresh(s->radar_age_ms, out->receive_age_ms, SEG_B_RADAR_STALE_MS);
    out->lux_valid_now = out->link_fresh && (s->flags & SEG_B_LUX_VALID) &&
        seg_b_age_is_fresh(s->lux_age_ms, out->receive_age_ms, SEG_B_SENSOR_STALE_MS);
    out->out_fresh_now = out->link_fresh && (s->flags & SEG_B_OUT_FRESH) &&
        seg_b_age_is_fresh(s->presence_age_ms, out->receive_age_ms, SEG_B_SENSOR_STALE_MS);
    out->absence_valid_now = out->presence_valid_now && absent && !(s->flags & SEG_B_PRESENT);
    if (out->absence_valid_now && now >= absent_since_ms) out->absence_ms = now - absent_since_ms;
    return true;
}

static void receiver_callback(const esp_now_recv_info_t *info, const uint8_t *data, int length)
{
    if (info == NULL || data == NULL || length != (int)SEG_B_PACKET_SIZE ||
        memcmp(info->src_addr, expected_mac, sizeof(expected_mac)) != 0) return;
    receiver_event_t event = {.received_ms = receiver_now_ms()};
    memcpy(event.payload, data, sizeof(event.payload));
    if (xQueueSend(rx_queue, &event, 0) != pdPASS) xTaskNotifyGive(rx_task_handle);
}

static void receiver_task(void *parameters)
{
    (void)parameters;
    bool seen = false;
    bool was_fresh = false;
    seg_b_data_t current = {0};
    /* Bounded session history, retained in RAM until A restarts. */
    uint64_t retired_boots[8] = {0};
    unsigned retired_count = 0, retired_next = 0;
    while (1) {
        uint32_t dropped = ulTaskNotifyTake(pdTRUE, 0);
        if (dropped) ESP_LOGW("ESPNOW", "[RX_B] Queue full; dropped=%lu", (unsigned long)dropped);
        receiver_event_t event;
        if (xQueueReceive(rx_queue, &event, pdMS_TO_TICKS(500)) == pdPASS) {
            seg_b_data_t incoming;
            uint64_t now = receiver_now_ms();
            bool acceptable = seg_b_decode(event.payload, sizeof(event.payload), &incoming);
            if (!acceptable) {
                ESP_LOGW("ESPNOW", "[RX_B] Rejected invalid packet");
            } else if (event.received_ms > now || now - event.received_ms > SEG_B_LINK_STALE_MS) {
                acceptable = false;
                ESP_LOGW("ESPNOW", "[RX_B] Rejected packet delayed in local queue");
            } else if (seen && incoming.boot_id == current.boot_id) {
                acceptable = seg_b_sequence_is_newer(incoming.sequence, current.sequence);
                if (!acceptable) ESP_LOGW("ESPNOW", "[RX_B] Duplicate/old sequence ignored");
            } else if (seen) {
                for (unsigned i = 0; i < retired_count; ++i)
                    if (incoming.boot_id == retired_boots[i]) acceptable = false;
                if (!acceptable) ESP_LOGW("ESPNOW", "[RX_B] Retired boot ignored");
            }
            if (acceptable) {
                if (seen && incoming.boot_id != current.boot_id) {
                    retired_boots[retired_next] = current.boot_id;
                    retired_next = (retired_next + 1U) % 8U;
                    if (retired_count < 8U) ++retired_count;
                    ESP_LOGI("ESPNOW", "[RX_B] New boot session");
                }
                current = incoming;
                seen = true;
                xSemaphoreTake(state_mutex, portMAX_DELAY);
                /* Observe every accepted B packet, including edges between A
                   telemetry samples. Loss, reboot or radar gaps restart proof. */
                state_absent = node_b_update_absence(state_seen, state_absent, state_received_ms,
                    &state_data, event.received_ms, &incoming, &state_absent_since_ms);
                state_data = incoming;
                state_received_ms = event.received_ms;
                state_seen = true;
                xSemaphoreGive(state_mutex);
                node_b_snapshot_t snapshot;
                node_b_receiver_snapshot(&snapshot);
                char lux[24] = "UNKNOWN";
                if (snapshot.lux_valid_now)
                    snprintf(lux, sizeof(lux), "%.2f", (double)incoming.lux_centi / 100.0);
                const char *presence = snapshot.presence_valid_now ?
                    ((incoming.flags & SEG_B_PRESENT) ? "true" : "false") : "UNKNOWN";
                ESP_LOGI("ESPNOW", "[RX_B] boot=%016llx | sequence=%lu | radar_reported=%s"
                         " | presence=%s | lux=%s",
                         (unsigned long long)incoming.boot_id, (unsigned long)incoming.sequence,
                         seg_b_radar_name(incoming.radar_health), presence, lux);
            }
        }
        node_b_snapshot_t snapshot;
        if (node_b_receiver_snapshot(&snapshot)) {
            if (was_fresh && !snapshot.link_fresh)
                ESP_LOGW("ESPNOW", "[NODE_B_LINK] STALE | presence=UNKNOWN | lux=UNKNOWN");
            else if (!was_fresh && snapshot.link_fresh)
                ESP_LOGI("ESPNOW", "[NODE_B_LINK] ONLINE");
            was_fresh = snapshot.link_fresh;
        }
    }
}

void node_b_receiver_init(const uint8_t node_b_mac[6])
{
    ESP_ERROR_CHECK(node_b_mac != NULL && rx_queue == NULL ? ESP_OK : ESP_ERR_INVALID_STATE);
    memcpy(expected_mac, node_b_mac, sizeof(expected_mac));
    state_mutex = xSemaphoreCreateMutex();
    rx_queue = xQueueCreate(10, sizeof(receiver_event_t));
    ESP_ERROR_CHECK(state_mutex != NULL && rx_queue != NULL ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(xTaskCreate(receiver_task, "node_b_rx", 4096, NULL, 4,
                               &rx_task_handle) == pdPASS ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(esp_now_init());
    ESP_ERROR_CHECK(esp_now_register_recv_cb(receiver_callback));
    ESP_LOGI("ESPNOW", "RX_B_READY | bytes=%u | encrypted=0", (unsigned)SEG_B_PACKET_SIZE);
    ESP_LOGI("ESPNOW", "[NODE_B_LINK] WAITING | presence=UNKNOWN | lux=UNKNOWN");
}
