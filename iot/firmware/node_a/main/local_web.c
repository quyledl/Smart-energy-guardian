
#include "local_web.h"
#include "esp_http_server.h"
#include "esp_timer.h"
#include "esp_log.h"
#include "energy_history.h"
#include "ai_state.h"
#include "node_b_receiver.h"
#include "buzzer_control.h"
#include "cJSON.h"
#include <math.h>

static const char PAGE[] =
"<!DOCTYPE html>"
"<html lang='vi'>"
"<head>"
"<meta charset='UTF-8'>"
"<meta name='viewport' content='width=device-width, initial-scale=1'>"
"<title>Smart Energy Guardian</title>"
"<style>"
"body{font-family:Arial;background:#eef3f2;margin:16px;color:#183333}"
"h2{color:#105950}"
".grid{display:grid;grid-template-columns:repeat(2,1fr);gap:12px}"
".card{background:white;padding:16px;border-radius:12px;"
"border:1px solid #dce5e3}"
".value{font-size:22px;font-weight:bold;margin-top:8px}"
"button{padding:14px;border:0;border-radius:8px;color:white;"
"font-size:15px;margin:8px 0;width:100%;cursor:pointer}"
".mute{background:#b45309}"
".enable{background:#105950}"
"</style>"
"</head>"
"<body>"
"<h2>Smart Energy Guardian</h2>"
"<p>ESP32-S3 Local Dashboard</p>"
"<p id='status'>Đang kết nối...</p>"
"<div class='grid' id='cards'></div>"
"<h3>Điều khiển còi cảnh báo</h3>"
"<button class='mute' onclick='control(\"mute\")'>Tắt tiếng còi</button>"
"<button class='enable' onclick='control(\"enable\")'>Cho phép phát còi</button>"
"<p id='message'></p>"
"<script>"
"const fields=["
"['voltage_v','Điện áp','V'],"
"['current_a','Dòng điện','A'],"
"['power_w','Công suất','W'],"
"['energy_kwh','Điện năng','kWh'],"
"['frequency_hz','Tần số','Hz'],"
"['power_factor','Hệ số công suất',''],"
"['alarm','Kết quả AI',''],"
"['load_class','Loại tải',''],"
"['presence','Hiện diện',''],"
"['lux','Ánh sáng','lux'],"
"['buzzer_muted','Chế độ còi',''],"
"['buzzer_active','Trạng thái còi','']"
"];"
"async function update(){"
"try{"
"const r=await fetch('/api/data',{cache:'no-store'});"
"if(!r.ok)throw new Error();"
"const d=await r.json();"
"document.getElementById('status').textContent="
"d.valid?'Dữ liệu điện: hợp lệ':'Dữ liệu điện: chưa hợp lệ';"
"const cards=document.getElementById('cards');"
"cards.replaceChildren();"
"for(const [key,label,unit] of fields){"
"const card=document.createElement('div');"
"card.className='card';"
"let v=(d[key] == null) ? 'UNKNOWN' : d[key];"
"let el=document.createElement('div');"
"el.textContent=label;"
"card.appendChild(el);"
"let val=document.createElement('div');"
"val.className='value';"
"val.textContent=(typeof v==='number'?v.toFixed(3):v)"
"+' '+unit;"
"card.appendChild(val);cards.appendChild(card);"
"}"
"}catch(e){"
"document.getElementById('status').textContent='Mất kết nối ESP32';"
"document.getElementById('cards').replaceChildren();"
"}"
"}"
"async function control(action){"
"try{"
"const r=await fetch('/api/'+action,{method:'POST'});"
"if(!r.ok)throw new Error();"
"document.getElementById('message').textContent='Đã thực hiện lệnh';"
"await update();"
"}catch(e){"
"document.getElementById('message').textContent='Điều khiển thất bại';"
"}"
"}"
"update();setInterval(update,2000);"
"</script>"
"</body></html>";

static esp_err_t page_handler(httpd_req_t *req)
{
    httpd_resp_set_type(req, "text/html; charset=utf-8");

    return httpd_resp_send(
        req, PAGE, HTTPD_RESP_USE_STRLEN
    );
}

static void add_measurement(
    cJSON *json,
    const char *key,
    double value,
    bool valid)
{
    if (valid && isfinite(value)) {
        cJSON_AddNumberToObject(json, key, value);
    } else {
        cJSON_AddStringToObject(json, key, "UNKNOWN");
    }
}

static esp_err_t data_handler(httpd_req_t *req)
{
    energy_sample_t sample = {0};

    bool seen =
        energy_history_snapshot(&sample, 1) == 1;

    uint64_t now =
        (uint64_t)(esp_timer_get_time() / 1000);

    bool valid = seen && sample.valid
        && now >= sample.uptime_ms
        && now - sample.uptime_ms <= 6000;

    ai_state_snapshot_t ai = {0};
    node_b_snapshot_t b = {0};

    bool ai_seen = ai_state_snapshot(&ai);
    bool b_seen = node_b_receiver_snapshot(&b);

    bool decision = valid && ai_seen
        && ai.decision_valid
        && ai.last.sequence == sample.sequence
        && ai.last.sample_ms == sample.uptime_ms
        && ai.last.source == AI_SOURCE_PZEM_REAL;

    bool muted, active;

    buzzer_control_snapshot(&muted, &active);

    cJSON *j = cJSON_CreateObject();

    if (j == NULL) {
        return httpd_resp_send_err(
            req, HTTPD_500_INTERNAL_SERVER_ERROR,
            "Memory error"
        );
    }

    cJSON_AddBoolToObject(j, "valid", valid);

    add_measurement(j, "voltage_v", sample.voltage_v, valid);
    add_measurement(j, "current_a", sample.current_a, valid);
    add_measurement(j, "power_w", sample.power_w, valid);
    add_measurement(j, "energy_kwh", sample.energy_kwh, valid);
    add_measurement(j, "frequency_hz", sample.frequency_hz, valid);
    add_measurement(j, "power_factor", sample.power_factor, valid);

    cJSON_AddStringToObject(
        j, "alarm",
        decision
            ? (ai.last.result.alarm_active
                ? "Bất thường" : "Bình thường")
            : "UNKNOWN"
    );

    cJSON_AddStringToObject(
        j, "load_class",
        decision ? ai.last.result.load_class : "UNKNOWN"
    );

    cJSON_AddStringToObject(
        j, "presence",
        b_seen && b.presence_valid_now
            ? ((b.last_sample.flags & SEG_B_PRESENT)
                ? "Có người" : "Vắng người")
            : "UNKNOWN"
    );

    add_measurement(
        j, "lux",
        (double)b.last_sample.lux_centi / 100.0,
        b_seen && b.lux_valid_now
    );

    cJSON_AddStringToObject(
        j, "buzzer_muted",
        muted ? "Đã tắt tiếng" : "Cho phép còi"
    );

    cJSON_AddStringToObject(
        j, "buzzer_active",
        active ? "Đang phát còi" : "Không phát còi"
    );

    char *data = cJSON_PrintUnformatted(j);

    cJSON_Delete(j);

    if (data == NULL) {
        return httpd_resp_send_err(
            req, HTTPD_500_INTERNAL_SERVER_ERROR,
            "JSON error"
        );
    }

    httpd_resp_set_type(req, "application/json");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");

    esp_err_t result = httpd_resp_send(
        req, data, HTTPD_RESP_USE_STRLEN
    );

    cJSON_free(data);

    return result;
}

static esp_err_t mute_handler(httpd_req_t *req)
{
    if (buzzer_control_set_mute(true) != ESP_OK) {
        return httpd_resp_send_err(
            req, HTTPD_500_INTERNAL_SERVER_ERROR,
            "Mute failed"
        );
    }

    return httpd_resp_sendstr(req, "OK");
}

static esp_err_t enable_handler(httpd_req_t *req)
{
    if (buzzer_control_set_mute(false) != ESP_OK) {
        return httpd_resp_send_err(
            req, HTTPD_500_INTERNAL_SERVER_ERROR,
            "Enable failed"
        );
    }

    return httpd_resp_sendstr(req, "OK");
}

esp_err_t local_web_start(void)
{
    httpd_handle_t server = NULL;

    httpd_config_t config = HTTPD_DEFAULT_CONFIG();

    config.stack_size = 8192;
    config.lru_purge_enable = true;

    esp_err_t err = httpd_start(&server, &config);

    if (err != ESP_OK) {
        return err;
    }

    const httpd_uri_t routes[] = {
        {
            .uri = "/",
            .method = HTTP_GET,
            .handler = page_handler
        },
        {
            .uri = "/api/data",
            .method = HTTP_GET,
            .handler = data_handler
        },
        {
            .uri = "/api/mute",
            .method = HTTP_POST,
            .handler = mute_handler
        },
        {
            .uri = "/api/enable",
            .method = HTTP_POST,
            .handler = enable_handler
        }
    };

    for (unsigned i = 0;
         i < sizeof(routes) / sizeof(routes[0]);
         i++) {

        err = httpd_register_uri_handler(
            server, &routes[i]
        );

        if (err != ESP_OK) {
            httpd_stop(server);
            return err;
        }
    }

    ESP_LOGI("LOCAL_WEB",
             "READY | http://192.168.4.1");

    return ESP_OK;
}
