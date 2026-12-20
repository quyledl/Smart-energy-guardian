# T05 - Công cụ bổ sung để nghiệm thu
Đây là pipeline **được xây bổ sung** từ dữ liệu và firmware đã bàn giao, không phải mã huấn luyện nguyên gốc của Mem2. Tách riêng để không thay đổi project đang chạy. Mô hình là phân loại bằng vùng công suất tham chiếu, không phải mạng neuron.

## Đặt thư mục T05 ở thư mục gốc project
Từ PowerShell tại C:\Projects\smart_energy_guardian_review:
```powershell
.\.venv\Scripts\python.exe .\T05\pipeline.py train --datasets .\iot\firmware\node_a\datasets --model .\iot\firmware\node_a\main\tinyml\model.json --out .\T05\run_01
```
Không cần cài thêm thư viện để chạy train. Thư mục output phải chưa tồn tại. Dùng run_02 nếu chạy lại. Script kiểm tra SHA-256 chín CSV gốc, chia theo session reference/validation đã ghi trong model, không trộn session để tạo cửa sổ. Học min/max của trung bình 8 mẫu reference, lấy trung điểm giữa no_load và adapter, chừa khoảng unknown bằng hai biên cách đầu mút 1/4 khoảng trống giữa adapter/fan. Giữ nguyên high-power limit, ngưỡng chuyển 2/5 W, 3 lần chuyển và hysteresis của model cung cấp — chưa tái lập phương pháp chọn các hyperparameter này. Dữ liệu sạc gián đoạn là replay chưa được gắn nhãn chuẩn từng cửa sổ; chỉ báo cáo nhãn dự đoán, không tính là accuracy.
Kết quả: model.json, model_data.h và calibration_report.json. Phiên bản export là fan-adapter-reconstructed-v1 để tránh nhầm với bản đã triển khai; **không copy vào firmware**, Gateway hiện tại có thể không chấp nhận model ID mới. Minh chứng này không cần flash lại board.

## Thu thập dữ liệu mới
Dừng serial_publisher và IDF monitor trước khi mở cùng COM; không đổi dây điện AC. Lệnh dưới chỉ đọc USB Serial từ Node A có firmware hiện tại, không gửi RPC. Chọn đúng COM từ Device Manager.
```powershell
.\.venv\Scripts\python.exe .\T05\pipeline.py collect --port COM14 --scenario FAN_SPEED_1 --load-state ON_SPEED_1 --label normal --samples 30 --out .\T05\capture_fan_01.csv
```
Khoảng 60 giây cho 30 mẫu. Ctrl+C để kết thúc sớm. Dùng filename mới khi thu thập lại. Sau đó khởi động lại serial_publisher theo README dự án. Script chỉ chấp nhận SEG_JSON schema 2 nguồn PZEM_REAL, bỏ dòng lỗi JSON. Mẫu invalid được lưu cờ valid=0 nếu đủ trường. Bộ collect tạo dataset mới; lệnh train ở trên cố ý giới hạn bộ dữ liệu gốc có manifest và split đã xác nhận. Muốn huấn luyện trên dữ liệu mới cần ánh xạ session reference/validation và cập nhật manifest một cách có chủ đích, không trộn dữ liệu mới vào kết quả nghiệm thu cũ.

## Kiểm tra mà không dùng board
```powershell
.\.venv\Scripts\python.exe .\T05\pipeline.py collect --log .\test\node_a_schema2_sample.log --scenario REPLAY_TEST --samples 1 --out .\T05\capture_replay_01.csv
```
Replay được đánh dấu REPLAY_ trong session id, không phải mẫu đo mới. Không nhập nó vào tập huấn luyện.
verified_output là kết quả chạy thật từ chín CSV gốc; replay_capture.csv là kiểm thử đọc log, không phải đo mới. 726/730 cửa sổ validation có nhãn khớp ba lớp thông thường; 4 cửa sổ quạt được phân loại high_power. Các cửa sổ chồng lấn và nhãn session không tạo thành đánh giá độc lập cho toàn bộ thiết bị hay cho phát hiện bất thường. Cần Mem2 xác nhận phương pháp gốc và nếu có thì bàn giao pipeline nguyên bản; không mô tả công cụ bổ sung như mã training ban đầu.
