# Bàn giao schema 2 từ hai ZIP firmware

## Source và phạm vi

- Node A: `iot/firmware/node_a`, ESP32-S3, model `fan-adapter-v2`.
- Node B: `iot/firmware/node_b`, ESP32-C3, LD2410C UART/OUT + BH1750 + ESP-NOW.
- Hash ZIP, danh sách source đã nhập và backup có trong `iot/firmware/SOURCE_IMPORT.json`.
- Chỉ ghép source/config/dataset; không nhập build, binary flash, main.zip lồng,
  managed_components hay file key không được code sử dụng. Không sửa ZIP gốc.

Giữ nguyên detector, model_data.h, header detector và model.json từ ZIP (chỉ chuẩn
hóa xuống dòng source). Chín CSV dữ liệu giữ nguyên byte và khớp chín hash trong
model.json. Không train lại, không nâng ngưỡng, không dựng kết quả AI ở Gateway.

## Telemetry schema 2

Gateway nhận cả schema 1 và 2. Model v2 phải đi kèm `model_scope=fan_adapter`,
kênh 1, `valid=true`, `decision_valid=true`, `ai_status=ready` để dùng kết luận AI.
Các trường điện, presence/lux và nguồn có semantics như [MQTT contract](mqtt_contract.md).

| Trường v2 | Xử lý |
|---|---|
| load_class | Giữ đúng nhãn firmware, không tự phân loại từ công suất |
| transition_count | Số nguyên 0–7 trong cửa sổ 8 mẫu; không phải đếm tích lũy |
| mean_power_w | Công suất trung bình của model, W |
| high_power_limit_w | Ngưỡng công suất từ model, khoảng 41,95 W |
| alarm | 0/1 từ state machine model; không suy ra lại từ nhãn |
| buzzer_muted | Flag mute thật trên Node A |
| buzzer_active | Trạng thái phần mềm điều khiển GPIO còi; không đo âm thanh |
| score_w, threshold_w | Không có trong model v2; Gateway xuất UNKNOWN để ghi đè dữ liệu v1 cũ |

Nhãn model: `no_load`, `adapter`, `unknown`, `fan`, `high_power`, `unnormal`,
`unavailable`. Exporter dùng UNKNOWN khi kết luận chưa dùng được.
`high_power` và `unnormal` là trạng thái bất thường, không xác nhận loại thiết bị.
`unknown` là kết quả phân vùng chưa xác định, khác với mất dữ liệu UNKNOWN.

Gateway bổ sung `classification_valid` chỉ khi v2 ready và nhãn là fan/adapter/
no_load, `classifier_model=fan-adapter-v2` khi có kết quả v2 hợp lệ. V2 gốc không có
hai trường này vẫn được nhận; nếu gửi classification_valid=false thì Gateway tôn
trọng. Nhãn high_power/unnormal và transition_count vẫn hiển thị khi decision_valid
hợp lệ dù classification_valid=false. Không che kết quả bất thường thành UNKNOWN.

Firmware mới thêm `node_b_absence_ms`, `node_b_boot_id`, `node_b_sequence`,
`node_b_uptime_ms`, `node_b_receive_age_ms`, `node_b_radar_status`. Bộ receiver theo
dõi từng packet B; presence edge, reboot, sequence gap hay hết freshness reset
bằng chứng vắng. Wire protocol ESP-NOW vẫn 44 byte, không cần đổi bộ phát B.

V2 nguyên gốc không có absence_ms vẫn lên cloud được, nhưng không đủ bằng chứng
để kích hoạt cảnh báo fan vắng 30 giây. Flash bản Node A đã ghép để có extension này.

## Hai cảnh báo

- `ABNORMAL_CONSUMPTION` (MAJOR): alarm=1 hợp lệ từ model, nguồn PZEM_REAL; clear
  khi alarm=0 hợp lệ. Bao gồm tải cao và chuyển trạng thái bất thường theo model.
- `FAN_ENERGY_WASTE` (WARNING): nhãn chính xác fan + hiện diện hợp lệ false liên
  tục ≥30 giây. Gateway lấy min thời gian monotonic, uptime A và absence_ms từ A.
  Cần mẫu mới ở/sau 30 giây. Mất dữ liệu hoặc đổi model/kênh reset bộ đếm.
- Có người hợp lệ: CLEAR dù loại tải đang unknown/high_power. Adapter/no_load
  hợp lệ cũng CLEAR. high_power/unnormal/unknown khi vắng: UNKNOWN, không giả định FAN.
- UNKNOWN không tự clear alarm server đang mở. Sau restart, khoảng chờ CLEAR của
  telemetry không tự clear alarm cũ nếu chưa có bằng chứng có người/đổi tải hợp lệ.

Bản tin người dùng 205,8 W, high_power, alarm=1, presence=true cho trạng thái
abnormal ACTIVE và fan waste CLEAR. Đây là diễn giải bản tin cung cấp, không phải
kết quả đo hay nhận diện mới do Gateway tạo.

## RPC Serial và còi

Mỗi frame kết thúc bằng newline, 115200 baud theo console USB Serial/JTAG Node A:

```text
SEG_CMD,{"request_id":"test-001","method":"setStateMUTE","params":true}
SEG_ACK,{"request_id":"test-001","result":true}
SEG_CMD,{"request_id":"test-002","method":"getStateMUTE","params":null}
```

Node A dùng rpc_handler.c từ ZIP, một task sở hữu USB RX; không biên dịch handler
serial_rpc.c cũ nữa. Gateway/serial bridge giữ UUID, boolean params, ACK thật,
timeout và bỏ retained như hợp đồng cũ. Không mở test_buzzer_rpc.py/IDF monitor
cùng lúc serial_publisher đang sở hữu cổng.

Còi GPIO 8 active-low, bật liên tục khi alarm model hợp lệ trên nguồn thật, theo
hành vi v2 đã cung cấp. Mute=true tắt còi. Unmute không tự ép còi kêu. Mẫu invalid
tắt còi; quá 6 giây không có cập nhật AI hợp lệ, watchdog tắt còi. Snapshot hai
flag buzzer đọc trong cùng mutex. RPC ACK lỗi GPIO không được coi là thành công.
Cảnh báo lãng phí vẫn tính ở Gateway/cloud; chưa gửi ngược xuống A để kích còi.

## CoreIOT sau cập nhật

1. Import/cập nhật `dashboard/seg_widgets_bundle.json`.
2. Import `dashboard/smart_energy_guardian_dashboard.json`. Alias `SEG Node A`
   mặc định tìm device `SMART_ENERGY_DEMO`; đổi sang Single entity đúng device/token.
3. Import/cập nhật `coreiot/smart_energy_guardian_rule_chain.json`.
4. Root: chuyển Post telemetry vào chain `SEG AI anomaly and fan waste` bằng node
   Rule Chain. Chain này đã Save telemetry; ngắt nhánh Save/High Power cũ để tránh
   lưu trùng/cảnh báo trùng. Giữ RPC Request to Device → Send RPC to device.
5. Vô hiệu hóa rule HIGH_POWER/OVER_POWER dựa trên 1000 W nếu còn trên server/profile.
6. Bảng Alarms trỏ cùng alias/device, lọc hai type mới. Mute target cùng alias,
   two-way 15000 ms; Gateway mặc định chờ ACK 10 giây.

Không cần tạo key telemetry thủ công hay đặt thêm timer 30 giây trên CoreIOT.
JSON đã sinh lại nhưng chưa import thử trên tenant thực tế; kiểm tra FQN widget,
quyền tài khoản và phiên bản server khi import. Chỉ thay file local không cập nhật
các JSON đã import từ trước trên server.

## Kiểm chứng và giới hạn

Các lệnh chạy/build/flash ở [README gốc](../README.md). Kiểm thử host:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s iot/gateway -p "test_*.py"
.\.venv\Scripts\python.exe -m unittest discover -s iot/backend -p "test_*.py"
.\.venv\Scripts\python.exe -m pip install -r test/requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s test -p "test_*.py"
.\.venv\Scripts\python.exe tools/check_firmware_host.py
```

check_firmware_host.py dùng gcc và cJSON gốc trong ZIP tại D:\ mặc định; có thể
chỉ định --node-a-zip. Nó chạy parser RPC và logic còi thật với GPIO/RTOS/clock giả
trên host, cùng kiểm tra lịch sử presence. Không phải build ESP-IDF hay thử phần cứng.

Model smoke test và legacy fan replay có source tại test/detector_smoke.cpp và
test/model_replay.cpp. CSV golden trong ZIP chỉ có 1.200 dòng kiểu cũ, chưa có nhãn
v2; không có bộ 2.522 dòng/replay.cpp như README ZIP từng mô tả. Chỉ đối chiếu được
mean/alarm của fan cũ; chưa có oracle đầy đủ cho mọi nhãn v2. Không sửa golden để
làm khớp kết quả. Cần build/flash ESP-IDF hai board, thử tải/radar/lux thật, mất USB,
reboot và import/RPC qua tenant thực tế trước khi khẳng định hoạt động toàn tuyến.
