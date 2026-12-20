#include "node_b_sender.h"
#include "seg_b_protocol.h"

#include <math.h>
#include <string.h>
#include "esp_err.h"
#include "esp_log.h"
#include "esp_now.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"

static QueueHandle_t tx_queue;
static TaskHandle_t tx_task_handle;
static uint8_t destination_mac[6];
static uint64_t boot_id;

static uint64_t sender_now_ms(void)
{
    return (uint64_t)(esp_timer_get_time() / 1000);
}

static uint32_t sender_aged(uint32_t age, uint64_t elapsed)
{
    if (age == UINT32_MAX || elapsed >= UINT32_MAX ||
        elapsed >= (uint64_t)UINT32_MAX - age) return UINT32_MAX;
    return age + (uint32_t)elapsed;
}

static bool sender_make_data(const node_b_sample_t *s, seg_b_data_t *out)
{
    uint64_t now = sender_now_ms();
    if (s->timestamp_ms > now) return false;
    uint64_t elapsed = now - s->timestamp_ms;
    seg_b_data_t data = {
        .boot_id = boot_id, .sequence = s->sequence, .timestamp_ms = now,
        .target_state = SEG_B_UNKNOWN_U8, .presence_out = SEG_B_UNKNOWN_U8,
        .presence_age_ms = sender_aged(s->presence_age_ms, elapsed),
        .radar_age_ms = sender_aged(s->radar_age_ms, elapsed),
        .lux_age_ms = sender_aged(s->lux_age_ms, elapsed)
    };
    switch (s->radar_health) {
    case LD2410_LINK_STARTING: data.radar_health = SEG_B_RADAR_STARTING; break;
    case LD2410_LINK_ONLINE: data.radar_health = SEG_B_RADAR_ONLINE; break;
    default: data.radar_health = SEG_B_RADAR_TIMEOUT; break;
    }
    if (data.radar_health == SEG_B_RADAR_ONLINE &&
        (!s->presence_valid ||
         !seg_b_age_is_fresh(data.radar_age_ms, 0, SEG_B_RADAR_STALE_MS)))
        data.radar_health = SEG_B_RADAR_TIMEOUT;
    if (data.radar_health == SEG_B_RADAR_ONLINE) {
        data.flags |= SEG_B_PRESENCE_VALID;
        data.target_state = s->target_state;
        if (s->presence) data.flags |= SEG_B_PRESENT;
    }
    if (s->presence_fresh && s->presence_out >= 0 && s->presence_out <= 1 &&
        seg_b_age_is_fresh(data.presence_age_ms, 0, SEG_B_SENSOR_STALE_MS)) {
        data.flags |= SEG_B_OUT_FRESH;
        data.presence_out = (uint8_t)s->presence_out;
    }
    if (s->lux_valid && isfinite(s->lux) && s->lux >= 0.0f && s->lux <= 60000.0f &&
        seg_b_age_is_fresh(data.lux_age_ms, 0, SEG_B_SENSOR_STALE_MS)) {
        data.flags |= SEG_B_LUX_VALID;
        data.lux_centi = (uint32_t)(s->lux * 100.0f + 0.5f);
    }
    if (!seg_b_data_valid(&data)) return false;
    *out = data;
    return true;
}

static void sender_callback(const esp_now_send_info_t *info, esp_now_send_status_t status)
{
    (void)info;
    xTaskNotify(tx_task_handle, status == ESP_NOW_SEND_SUCCESS ? 1U : 2U,
                eSetValueWithOverwrite);
}

static void sender_task(void *parameters)
{
    (void)parameters;
    node_b_sample_t sample;
    while (1) {
        if (xQueueReceive(tx_queue, &sample, portMAX_DELAY) != pdPASS) continue;
        seg_b_data_t data;
        uint8_t packet[SEG_B_PACKET_SIZE];
        if (!sender_make_data(&sample, &data) ||
            !seg_b_encode(packet, sizeof(packet), &data)) {
            ESP_LOGW("ESPNOW", "[TX_B] Cannot encode sequence=%lu",
                     (unsigned long)sample.sequence);
            continue;
        }
        esp_err_t err = esp_now_send(destination_mac, packet, sizeof(packet));
        if (err != ESP_OK) {
            ESP_LOGW("ESPNOW", "[TX_B] sequence=%lu | request=%s",
                     (unsigned long)sample.sequence, esp_err_to_name(err));
            continue;
        }
        uint32_t result = 0;
        /* One send at a time. A late callback is not assigned to a newer packet. */
        while (xTaskNotifyWait(0, UINT32_MAX, &result, pdMS_TO_TICKS(5000)) != pdTRUE)
            ESP_LOGW("ESPNOW", "[TX_B] Still waiting for send callback; no new send started");
        ESP_LOGI("ESPNOW", "[TX_B] boot=%016llx | sequence=%lu | %s",
                 (unsigned long long)data.boot_id, (unsigned long)data.sequence,
                 result == 1U ? "MAC_SUCCESS" : "MAC_FAIL");
    }
}

void node_b_sender_init(const uint8_t node_a_mac[6], uint8_t channel)
{
    ESP_ERROR_CHECK(node_a_mac != NULL && tx_queue == NULL ? ESP_OK : ESP_ERR_INVALID_STATE);
    memcpy(destination_mac, node_a_mac, sizeof(destination_mac));
    /* Wi-Fi is already started, so esp_fill_random has a hardware entropy source. */
    esp_fill_random(&boot_id, sizeof(boot_id));
    tx_queue = xQueueCreate(1, sizeof(node_b_sample_t));
    ESP_ERROR_CHECK(tx_queue != NULL ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_ERROR_CHECK(esp_now_init());
    esp_now_peer_info_t peer = {0};
    memcpy(peer.peer_addr, destination_mac, sizeof(destination_mac));
    peer.channel = channel;
    peer.ifidx = WIFI_IF_STA;
    peer.encrypt = false;
    ESP_ERROR_CHECK(esp_now_add_peer(&peer));
    ESP_ERROR_CHECK(esp_now_register_send_cb(sender_callback));
    ESP_ERROR_CHECK(xTaskCreate(sender_task, "node_b_tx", 4096, NULL, 4,
                               &tx_task_handle) == pdPASS ? ESP_OK : ESP_ERR_NO_MEM);
    ESP_LOGI("ESPNOW", "TX_B_READY | bytes=%u | encrypted=0 | boot=%016llx",
             (unsigned)SEG_B_PACKET_SIZE, (unsigned long long)boot_id);
}

bool node_b_sender_publish(const node_b_sample_t *sample)
{
    return tx_queue != NULL && sample != NULL &&
           xQueueOverwrite(tx_queue, sample) == pdPASS;
}
