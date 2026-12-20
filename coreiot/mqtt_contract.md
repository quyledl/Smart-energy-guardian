# MQTT, USB và RPC · Smart Energy Guardian

## Phiên bản hiện tại: schema 2

Node A hiện dùng model `fan-adapter-v2`, scope `fan_adapter`, schema_version=2 từ
ZIP người dùng cung cấp. Gateway vẫn hỗ trợ schema 1 ở phần tham chiếu bên dưới.
Xem [bàn giao schema 2](SCHEMA2_MIGRATION.md) cho nhãn, kiểu dữ liệu và cách import
CoreIOT. `score_w`/`threshold_w` không thuộc v2; chúng được xuất UNKNOWN, không tính
giả. `load_class`, transition_count (0–7), mean_power_w, high_power_limit_w và alarm
được giữ từ kết quả model hợp lệ. `buzzer_active` là boolean/UNKNOWN mới.

Các tiền tố SEG_JSON/SEG_CMD/SEG_ACK và MQTT topic giữ nguyên. Node A mới bổ sung
bằng chứng vắng `node_b_absence_ms` và boot/sequence/age Node B; ESP-NOW vẫn 44 byte.

## Đường truyền và topic

Một device/token CoreIOT đại diện Node A. Dữ liệu Node B nằm trong cùng telemetry,
không dùng ThingsBoard Gateway API `v1/gateway/*`.

| Chặng | Topic / frame | QoS | Retain |
|---|---|---|---|
| Node A → USB bridge | `SEG_JSON,<JSON>\n` | USB | — |
| USB bridge → broker local | `seg/telemetry` | 1 | false |
| Gateway → Dashboard local | `seg/state` (đã chuẩn hóa + tính cảnh báo) | 1 | false |
| Gateway → cloud | `v1/devices/me/telemetry` | 1 | false |
| Cloud → Gateway | `v1/devices/me/rpc/request/+` | 1 | false |
| Gateway/Web → serial bridge | `seg/cmd` | 1 | false |
| Serial bridge → Node A | `SEG_CMD,<JSON>\n` | USB | — |
| Node A → serial bridge | `SEG_ACK,<JSON>\n` | USB | — |
| Serial bridge → Gateway/Web | `seg/ack` | 1 | false |
| Gateway → cloud | `v1/devices/me/rpc/response/<cloud-id>` | 1 | false |

Node B dùng binary schema 1, 44 byte (`seg_b_protocol.h`), ESP-NOW kênh 6, MAC
được kiểm tra tại Node A; không có firmware phát Node B trong workspace này.

## Tham chiếu tương thích Node A schema_version=1

Schema cũ vẫn được nhận. Trường mới thiếu được xuất UNKNOWN/false, không giữ giá
trị từ mẫu trước. Chỉ đọc dòng exporter `SEG_JSON`; không suy diễn từ log DATA/AI.
Giá trị telemetry là scalar hữu hạn; không dùng NaN, Infinity, null hay object.

| Trường | Kiểu | Ý nghĩa |
|---|---|---|
| schema_version | int | 1 |
| uptime_ms, sequence, channel_id | int ≥0 | Uptime ms, thứ tự mẫu uint32, kênh 1 |
| valid | bool | Mẫu PZEM hợp lệ |
| voltage_v, current_a, power_w, energy_kwh | number/UNKNOWN | V, A, W, kWh |
| frequency_hz, power_factor | number/UNKNOWN | Hz và hệ số công suất |
| raw_P, input_P | number/UNKNOWN | Công suất gốc và đầu vào AI; nguồn thật phải bằng nhau |
| source | string | PZEM_REAL hoặc SIM_HIGH_60W/SIM_LOW_5W; replay dùng REPLAY_LOG, mock cũ dùng SIM_LEGACY |
| model, model_scope | string | fan-high-power-v1, fan; scope không phải nhận diện FAN |
| decision_valid | bool | Kết luận bất thường sẵn sàng và đúng mẫu/kênh/model |
| ai_status | string | ready, warming_up, invalid_sample, discontinuity, UNKNOWN, STALE |
| alarm | int 0/1 hoặc UNKNOWN | 1 bất thường; 0 không bất thường theo model |
| mean_power_w | number/UNKNOWN | Trung bình cửa sổ 8 mẫu, W |
| score_w, threshold_w | number/UNKNOWN | Score và ngưỡng score, đơn vị W |
| high_power_limit_w | number/UNKNOWN | reference_upper_w + threshold_w từ model, khoảng 41,95 W; không phải threshold_w riêng |
| load_class | enum | FAN, ADAPTER, OFF, OTHER, UNKNOWN; chỉ từ classifier thật |
| classification_valid | bool | Kết luận phân loại hiện tại hợp lệ |
| classifier_model | string | Phiên bản classifier thực; UNKNOWN khi chưa có |
| transition_count | int ≥0/UNKNOWN | Đếm chuyển trạng thái do module AI nguồn cung cấp; không có feature này trong model hiện tại |
| buzzer_muted | bool/UNKNOWN | Mute thực trên board; stale → UNKNOWN |
| node_b_status | string | ONLINE, WAITING, STALE |
| presence_valid, lux_valid | bool | Tính hợp lệ riêng từng cảm biến, kèm tuổi dữ liệu |
| presence | bool/UNKNOWN | true có người, false vắng người; UNKNOWN không được ép thành false |
| lux | number/UNKNOWN | lux |
| node_b_absence_ms | number/UNKNOWN | Thời gian vắng liên tục do receiver Node A xác nhận qua mọi packet Node B |
| node_b_boot_id | string hex | ID phiên Node B 64 bit, tránh mất chính xác JSON number |
| node_b_sequence, node_b_uptime_ms | number | Sequence/uptime của Node B; chỉ có sau khi nhận packet |
| node_b_receive_age_ms | number | Tuổi packet Node B tại Node A |
| node_b_radar_status | string | STARTING, ONLINE, TIMEOUT do Node B báo cáo; kiểm tra presence_valid trước khi dùng |

Firmware schema 1 cũ xuất UNKNOWN cho load_class/transition_count, false cho
classification_valid. `ai_status=ready` chỉ nói model phát hiện bất thường đã đủ
mẫu, không có nghĩa classifier đã sẵn sàng. Gateway không tự tính feature AI thiếu.
Nếu tích hợp classifier mới, lấy kết quả cùng mẫu/kênh; xuất phiên bản model thực,
classification_valid=true khi kết quả hợp lệ và reset khi invalid/discontinuity.
Với schema 2, transition_count đã được định nghĩa 0–7 trong 8 mẫu; xem bàn giao v2.

Node B link stale sau >6000 ms; radar stale sau >3000 ms tính cả tuổi do B báo cáo
và thời gian truyền/giữ ở A. Lux stale sau >6000 ms. Bộ đếm vắng reset khi có người,
radar không hợp lệ, B reboot, mất sequence hoặc gián đoạn freshness. Không lấy
trạng thái chân OUT thay kết luận radar nếu radar invalid.

## Trường Gateway bổ sung

| Trường | Ý nghĩa |
|---|---|
| node_a_status | ONLINE / STALE |
| gateway_rx_ts_ms | Unix ms USB bridge nhận telemetry; Gateway giữ nguyên để không làm mới packet bị MQTT giữ lại. Khi nguồn trực tiếp thiếu trường này, Gateway ghi thời gian nhận; không phải uptime board |
| abnormal_consumption_state | ACTIVE / CLEAR / UNKNOWN từ alarm model hợp lệ, nguồn thật |
| fan_waste_state | ACTIVE / CLEAR / UNKNOWN; FAN thật + presence false liên tục ≥30 s |
| fan_absence_seconds | Min thời gian monotonic Gateway, uptime A và xác nhận Node B; 0 khi reset |

`seg/state` và telemetry cloud mang cùng payload đã xử lý. Không publish seg/state
trở lại seg/telemetry. Gói MQTT retained không làm mới dữ liệu. Gói trùng
uptime/sequence không làm mới timestamp hay bộ đếm. Gateway có watchdog 6 giây;
packet có timestamp quá 6 giây hoặc đi trước quá 1 giây được invalid thành STALE.
Dashboard vẫn phải tự kiểm tra freshness khi PC/process bị tắt đột ngột.

UNKNOWN ghi đè giá trị cũ. Không đổi UNKNOWN thành 0, false hoặc trạng thái bình
thường. Rule Chain không tự clear alarm đang mở khi UNKNOWN hoặc mất kết nối.
Xem README về cách clear cảnh báo lãng phí sau khi dữ liệu phục hồi.

## RPC

Cloud gửi two-way RPC:

```json
{"method":"setStateMUTE","params":true}
```

```json
{"method":"getStateMUTE","params":null}
```

true = tắt tiếng còi, false = cho phép logic cảnh báo điều khiển còi.
set chỉ chấp nhận JSON boolean, không chấp nhận 0/1/chuỗi. set là idempotent,
không phải toggle. Không dùng one-way RPC cho nút cần xác nhận trạng thái.

Gateway đổi cloud-id sang UUID `cloud-...`; Web dùng `web-...`:

```json
{"request_id":"cloud-<uuid>","method":"setStateMUTE","params":true}
```

Serial bridge ghi nguyên object với prefix `SEG_CMD,` và newline. Node A kiểm tra
method/params, áp dụng mute/GPIO rồi xuất `SEG_ACK,` và object:

```json
{"request_id":"cloud-<uuid>","result":true}
```

get và set đều trả trạng thái mute thực dạng boolean. Lỗi:

```json
{"request_id":"cloud-<uuid>","result":{"error":"cannot apply mute state"}}
```

Serial bridge chỉ tạo ACK lỗi transport, không tự tạo ACK boolean thành công.
Gateway chỉ trả boolean khi nhận ACK đúng ID; phản hồi cloud là boolean **trần**
`true`/`false` hoặc object lỗi `{"error":"..."}`, trên đúng cloud request ID ban đầu.
Nút Dashboard kiểm tra kiểu phản hồi, không coi object lỗi là thành công.

Giới hạn: request_id 1–96 ký tự; USB command tối đa 511 byte gồm newline;
queue USB 128, lệnh chờ chưa ghi quá 2 giây bị bỏ kèm lỗi; mỗi vòng ghi tối đa 8
lệnh. Serial có write timeout 1 giây và ghép dòng telemetry bị chia giữa nhiều lần đọc.
Không dùng log replay hoặc stdout làm thiết bị ACK. USB port chỉ có một owner.

Gateway chờ ACK 10 giây (`SEG_RPC_TIMEOUT`); Dashboard đợi 15000 ms. Pending tối
đa 128; cache kết quả cloud 120 giây/tối đa 256 entry. ACK trùng, sai ID, đến muộn,
retained hoặc sai kiểu bị bỏ. Mất local broker hoàn tất pending với lỗi UNKNOWN.
State/cache lưu RAM; restart mất request đang chờ và Node A reset mute=false.
ACK không bảo đảm cô lập thứ tự giữa nhiều người điều khiển đồng thời; đọc lại
getStateMUTE để biết trạng thái mới nhất. Timeout có thể xảy ra sau khi lệnh đã áp
dụng nhưng ACK bị mất; tuyệt đối không hiển thị thành công suy đoán.

## HTTP local

GET `/api/energy`: snapshot seg/state. GET `/api/health`: trạng thái MQTT backend.
POST `/api/rpc` nhận object method/params như cloud, trả
`{"request_id":"web-...","result":true}` sau ACK. HTTP 422 sai tham số, 503 chưa
kết nối/busy/publish lỗi, 504 ACK timeout, 502 lỗi thiết bị/transport.
HTTP server chỉ bind 127.0.0.1 theo hướng dẫn; chưa có xác thực để đưa ra mạng ngoài.

## Tham chiếu định dạng

- [ThingsBoard custom widgets](https://thingsboard.io/docs/user-guide/contribution/widgets-development/).
- [Two-way RPC control API](https://thingsboard.io/docs/user-guide/contribution/widgets-development/rpc-control/).
- [Create Alarm](https://thingsboard.io/docs/reference/rule-engine/nodes/action/create-alarm/).
- [ESP32-S3 USB console](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-guides/usb-serial-jtag-console.html).

Import/runtime CoreIOT cụ thể vẫn cần kiểm chứng trên tenant thực tế.
