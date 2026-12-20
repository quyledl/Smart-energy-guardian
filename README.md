# Smart Energy Guardian

Đã giữ kiến trúc gốc: Node B → ESP-NOW kênh 6 → Node A → USB → MQTT local →
Python Gateway → CoreIOT/ThingsBoard. Web local dùng FastAPI trên PC.

## Firmware và model hiện tại

Đã ghép source từ hai ZIP người dùng cung cấp. Node A dùng `fan-adapter-v2`,
telemetry schema 2; Node B đọc LD2410C UART/OUT và BH1750, gửi ESP-NOW 44 byte.
Nguồn/hash và vị trí backup trước ghép có trong `iot/firmware/SOURCE_IMPORT.json`.
Các ZIP gốc không bị sửa. Không nhập binary hay build cache từ ZIP.

Model v2 phân loại theo công suất trung bình 8 mẫu và trả `no_load`, `adapter`,
`unknown`, `fan`, `high_power`, `unnormal`; `unavailable` khi chưa đủ dữ liệu.
Giữ nguyên thuật toán và hằng số được cung cấp. Đây là profile cho dữ liệu/tải
thực nghiệm đã cung cấp, không phải bộ nhận diện mọi thiết bị từ công suất.
Không đổi `high_power` hay `unnormal` thành FAN.

`transition_count` nằm trong 0–7 của cửa sổ 8 mẫu. Code và model.json dùng ngưỡng
3 lần; đã sửa tài liệu ZIP ghi nhầm 4, không thay ngưỡng model.
Gateway nhận schema 1 cũ và schema 2 mới, không tự tạo score/threshold cho v2.
Node A bổ sung bằng chứng vắng liên tục, boot/sequence/tuổi packet Node B để
Gateway kiểm tra điều kiện quạt vắng người 30 giây.

## Chạy trên Windows

Từ thư mục gốc workspace:

```powershell
.\.venv\Scripts\python.exe -m pip install -r iot/gateway/requirements.txt
```

1. Chạy Mosquitto/broker MQTT tại `127.0.0.1:1883`.
2. Trong ESP-IDF terminal, build và flash Node A:

   ```powershell
   cd iot/firmware/node_a
   idf.py build
   idf.py -p COM5 flash
   ```

   Thay COM5 bằng USB Serial/JTAG của ESP32-S3. `sdkconfig` gốc dùng USB console;
   không đổi sang USB CDC/UART mà chưa cập nhật transport. Đóng IDF monitor trước
   khi chạy serial bridge. Không dùng hai tiến trình cùng mở một cổng.

   Node B dùng ESP-IDF terminal riêng, target ESP32-C3:

   ```powershell
   cd D:\smart_energy_guardian\iot\firmware\node_b
   idf.py build
   idf.py -p COM7 flash
   ```

   COM7 là ví dụ. Kiểm tra NODE_B_MAC trong main.c của A và NODE_A_MAC trong
   main.c của B khớp STA MAC thực của hai board; cả hai dùng kênh 6.

3. Từ gốc workspace, mở terminal serial bridge:

   ```powershell
   .\.venv\Scripts\python.exe iot/gateway/serial_publisher.py --port COM5
   ```

4. Terminal Gateway:

   ```powershell
   .\.venv\Scripts\python.exe iot/gateway/gateway.py
   ```

   Nhập device access token khi được hỏi. Có thể dùng biến `SEG_COREIOT_TOKEN`.
   Không đưa token vào JSON Dashboard, source code hay ảnh bàn giao.

5. Terminal Dashboard local:

   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn app:app --app-dir iot/backend --host 127.0.0.1 --port 8000
   ```

   Mở `http://127.0.0.1:8000`. Backend đọc `seg/state` do Gateway phát để dùng cùng
   trạng thái cảnh báo với cloud. Cả Gateway và serial bridge phải đang chạy.
   Đây là server trên PC, chưa phải HTTP server chạy trên ESP32. Giữ bind localhost.

Các biến tùy chọn: `SEG_LOCAL_HOST`, `SEG_LOCAL_PORT`, `SEG_CLOUD_HOST`,
`SEG_CLOUD_PORT`, `SEG_RPC_TIMEOUT` (mặc định 10 giây, tối đa 300).
Dashboard RPC mặc định đợi 15 giây; nếu tăng timeout Gateway phải tăng ở widget
`dashboard/mute_control.js`/generator tương ứng rồi export lại. Web local đợi ACK 10 giây.

## Dashboard và Rule Chain JSON

Các bản sinh ra được lưu trực tiếp trong workspace, không cần chạy generator
khi import:

- [Dashboard](dashboard/smart_energy_guardian_dashboard.json).
- [Widget bundle](dashboard/seg_widgets_bundle.json), gồm telemetry và Mute có ACK.
- [Rule Chain](coreiot/smart_energy_guardian_rule_chain.json).
- [Danh mục telemetry](dashboard/telemetry_fields.json).

Thứ tự import trên CoreIOT/ThingsBoard:

1. Widgets Library → Import widgets bundle → chọn `seg_widgets_bundle.json`.
   Bundle alias là `seg_guardian`. Có thêm hai file `*_widget.json` để import riêng
   trong bundle nếu phiên bản server yêu cầu.
2. Dashboards → Import → chọn `smart_energy_guardian_dashboard.json`.
3. Edit Dashboard → Entity aliases → `SEG Node A` → chọn **đúng một device Node A**
   mà token Gateway đang dùng. Alias mặc định tìm theo tên `SMART_ENERGY_DEMO`;
   đổi filter sang Single entity nếu tên thiết bị khác. Kiểm tra target device của
   widget RPC cũng là alias này. Nếu phiên bản CoreIOT đổi FQN widget khi import,
   chọn lại hai widget từ bundle vừa import.
4. Rule Chains → Import → chọn `smart_energy_guardian_rule_chain.json`.
   Chain này `root=false`, chỉ xử lý `POST_TELEMETRY_REQUEST`. Nối nhánh telemetry
   của Root hiện có vào chain mới. Giữ các nhánh RPC/attributes hiện có.
   Chain mới có Save telemetry; tránh nối thêm nhánh Save gây lưu trùng.
5. Ngắt/xóa nhánh cảnh báo `OVER_POWER`/điều kiện công suất vượt **1000 W** trong
   Root, chain con hoặc device profile cũ nếu đã cấu hình trên server. Workspace
   gốc không có export Rule Chain nên không thể sửa cấu hình server từ file cũ.
   JSON mới không chứa phép so sánh này. Sau khi vô hiệu hóa rule cũ, xử lý alarm
   OVER_POWER đang tồn tại bằng giao diện server nếu cần.
6. Kiểm tra hai alarm type độc lập `ABNORMAL_CONSUMPTION` (MAJOR) và
   `FAN_ENERGY_WASTE` (WARNING) trong trang Alarms. Có thể lọc bảng Alarms theo
   originator Node A và từng type. Dashboard hiển thị hai trạng thái riêng.

JSON được tạo theo schema ThingsBoard, **chưa được import trên tenant CoreIOT
thực tế**. Cần kiểm chứng tương thích đúng phiên bản server và quyền tài khoản.
Không đặt chain telemetry này làm Root thay thế toàn bộ vì nó không định tuyến RPC.

Để sinh lại JSON và HTML sau khi sửa source:

```powershell
.\.venv\Scripts\python.exe tools/export_coreiot.py
```

## Logic cảnh báo

- `ABNORMAL_CONSUMPTION`: dữ liệu thật `source=PZEM_REAL`, mẫu hợp lệ, model v1/v2
  đúng schema/scope và kênh 1, `ai_status=ready`, `decision_valid=true`, `alarm=1`. Clear khi model trả
  `alarm=0` hợp lệ. Không dùng threshold 1000 W, không coi score là xác suất.
- `FAN_ENERGY_WASTE`: classifier hợp lệ nhận `fan` (schema 2) hoặc FAN (schema 1), Node B ONLINE, presence hợp lệ
  và false liên tục ít nhất 30 giây. Gateway kiểm tra thời gian monotonic, uptime
  Node A và `node_b_absence_ms` theo mọi packet Node B, rồi lấy khoảng nhỏ nhất.
  Chỉ mẫu mới ở/sau mốc 30 giây được kích hoạt; không tự bật alarm từ timer im lặng.
- Có người, đổi tải hợp lệ khỏi FAN: CLEAR. Chưa đủ 30 giây: trạng thái telemetry
  CLEAR trong thời gian chờ; Rule Chain chỉ đóng alarm lãng phí đang mở khi có
  bằng chứng có người hoặc loại tải đã đổi, tránh tự đóng sau restart/mất dữ liệu.
- Mất dữ liệu >6 giây, gap/sequence không liên tục, Node B reboot, radar invalid,
  classifier unknown hoặc nguồn giả lập: hủy bộ đếm. UNKNOWN không tự clear alarm
  đang tồn tại trên server. Dashboard kiểm tra tuổi dữ liệu mỗi giây, kể cả khi
  Gateway/PC tắt đột ngột và không gửi được bản tin STALE.

## RPC Mute Buzzer

Cloud Dashboard → two-way RPC → Gateway → `seg/cmd` → serial bridge → `SEG_CMD`
→ Node A áp dụng mute → `SEG_ACK` → serial bridge → `seg/ack` → Gateway → cloud.
Web local gọi `/api/rpc` và dùng chung `seg/cmd`/`seg/ack`, request ID có prefix
`web-` riêng. Cả hai chỉ báo thành công sau ACK boolean từ Node A.

`setStateMUTE` nhận boolean `true`/`false`; `getStateMUTE` trả trạng thái thật.
Không gửi chuỗi `"true"`. Mute không clear alarm. Unmute chỉ cho phép logic cảnh
báo điều khiển còi. Firmware dùng GPIO 8 active-low theo code gốc, bật còi
liên tục khi model bất thường hợp lệ trên dữ liệu thật, theo firmware v2 trong ZIP.
Mẫu invalid tắt còi; watchdog tắt khi quá 6 giây không cập nhật AI. Mute luôn ưu tiên.
Cảnh báo lãng phí hiện được tính ở Gateway/cloud, chưa điều khiển còi ở Node A.
Mute lưu RAM và trở về false khi Node A reboot. ACK xác nhận phần mềm/GPIO đã áp
dụng, không phải cảm biến đo âm thanh xác nhận còi đã im.

Nếu timeout/mất kết nối, hiển thị UNKNOWN; gọi `getStateMUTE` sau khi nối lại.
Lệnh có thể đã được board áp dụng trước khi ACK bị mất. Không chạy mock cùng board
thật, vì mock có thể trả ACK thay board. Retained commands/ACK/telemetry bị bỏ qua.

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s iot/gateway -p "test_*.py" -v
.\.venv\Scripts\python.exe -m unittest discover -s iot/backend -p "test_*.py" -v
.\.venv\Scripts\python.exe -m pip install -r test/requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s test -p "test_*.py" -v
.\.venv\Scripts\python.exe iot/gateway/serial_publisher.py --log test/node_a_sample.log --stdout
.\.venv\Scripts\python.exe iot/gateway/serial_publisher.py --log test/node_a_schema2_sample.log --stdout
.\.venv\Scripts\python.exe tools/check_firmware_host.py
```

`test/node_a_sample.log` là fixture tổng hợp schema 1. `test/node_a_schema2_sample.log`
là dòng schema 2 do người dùng cung cấp; các biến thể trong tests là dữ liệu kiểm thử.
`--log` chỉ replay/validate, không nhận lệnh RPC; nguồn được đổi thành REPLAY_LOG
để không kích hoạt cảnh báo production. `--stdout` không kết nối MQTT.
Mock chỉ dùng để thử transport/RPC, không tạo kết luận AI.

Xem [bàn giao schema 2 và checklist CoreIOT](coreiot/SCHEMA2_MIGRATION.md),
[báo cáo kiểm chứng](coreiot/IMPLEMENTATION_REPORT.md) và
[hợp đồng MQTT/RPC](coreiot/mqtt_contract.md) cho trường dữ liệu và giới hạn.
