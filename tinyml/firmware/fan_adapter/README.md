# Bàn giao M1 · Smart Energy Guardian

**Phiên bản `fan-adapter-v2`** nhận diện tải trên Node A, báo tải cao và phát hiện đóng/ngắt lặp lại. Thay đồng bộ ba file `include/anomaly_detector.h`, `src/anomaly_detector.cpp` và `src/model_data.h`, rồi build lại. Thêm `include/` vào include path, biên dịch file `.cpp` bằng C++11 trở lên và giữ `model_data.h` cùng thư mục. Mỗi kênh đo dùng một Detector.

## Điểm gọi trong firmware

```cpp
#include "anomaly_detector.h"

static energy_ai::Detector detector;  // Một instance cho mỗi kênh.

void on_pzem_read(uint64_t timestamp_ms, uint32_t sequence,
                  float active_power_w, bool valid) {
    const auto result = detector.update({timestamp_ms, sequence, active_power_w, valid});
    if (!result.ready) {
        // Dùng result.status để hiển thị đang chờ mẫu hoặc gián đoạn.
        return;
    }
    const char* label = energy_ai::load_class_name(result.load_class);
    // Gửi label, result.mean_power_w, result.transition_count và result.alarm_active.
    // Phát sự kiện mở/đóng theo result.alarm_started và result.alarm_cleared.
    (void)label;
}
```

Dùng timestamp đơn điệu tính bằng ms, công suất tác dụng tính bằng W và sequence riêng cho từng PZEM. Gọi sau mỗi lần đọc, kể cả lần đọc lỗi với `valid=false`. Chu kỳ danh định là 2 giây, khoảng chấp nhận 1,5–2,5 giây. Một task FreeRTOS sở hữu mỗi instance. Gọi `reset()` khi đổi phiên hoặc bộ đo khởi động lại. Module trả `unavailable` khi chưa đủ dữ liệu. Mẫu invalid hoặc mất liên tục làm reset bộ đệm và cảnh báo. Giữ PZEM hoạt động xuyên suốt demo. Một mẫu hợp lệ 0 W phải đi vào `update()` với `valid=true`.

| Nhãn trả về | Ý nghĩa trên dashboard |
|---|---|
| `no_load` | Không tải, đến khoảng 2,84 W. Adapter cắm điện nhưng chưa cấp tải có thể nằm ở đây. |
| `adapter` | Adapter, trên 2,84 đến khoảng 24,84 W. |
| `unknown` | Tải chưa xác định, giữa vùng Adapter và Quạt. |
| `fan` | Quạt, khoảng 29,44–41,95 W. |
| `high_power` | Cửa sổ có tải cao, trên khoảng 41,95 W. |
| `unnormal` | Có ít nhất 4 lần chuyển N ↔ A trong cửa sổ. Ưu tiên nhãn này khi đồng thời vượt ngưỡng công suất. |

## Demo ngắt sạc

Sau mẫu đầu cần khoảng 14 giây để có cửa sổ 8 mẫu. Cập nhật mỗi 2 giây. Trong mỗi cửa sổ, duyệt từ cũ đến mới. Mẫu dưới 2 W là N, mẫu trên 5 W là A. Mẫu trong [2, 5] W giữ trạng thái rõ gần nhất trong cửa sổ, bỏ qua nếu chưa có trạng thái rõ. Đếm mỗi lần đổi theo cả hai hướng. Giá trị `transition_count` nằm trong 0–7. Các mẫu nằm ngoài cửa sổ hết hiệu lực.

- Khi đếm đủ 4, trả `LoadClass::unnormal` và mở cảnh báo ngay nếu chưa bật. Một cửa sổ đủ điều kiện đã có ít nhất bốn lần chuyển. Tải cao riêng vẫn cần hai cửa sổ liên tiếp để mở.
- Khi đã mở, hai cửa sổ liên tiếp cùng hết cả hai điều kiện sẽ đóng cảnh báo. Dùng `alarm_active` cho trạng thái và `alarm_started` / `alarm_cleared` cho sự kiện một lần. Nhãn tức thời có thể trở lại `adapter` trước khi cảnh báo đóng. Nếu cảnh báo đã bật và nguyên nhân thay đổi, theo dõi `load_class` ở mỗi lần cập nhật.
- Khi quay, hiển thị W tức thời, `transition_count`, nhãn và trạng thái. Thao tác ở đầu USB. Quan sát để PZEM thực sự ghi được chuỗi như `A N N A A N N A` trong tám mẫu. Đây là ví dụ logic có 4 lần chuyển. Thao tác quá nhanh có thể lọt giữa hai lần đọc. Nếu điện thoại cần thời gian đàm phán sạc, hãy kiểm tra log trước khi quay.
- Quy tắc phát hiện chuyển tải trên cả kênh đo. Các tải khác bật tắt lặp lại cũng có thể kích hoạt. Một lần rút và cắm lại thông thường tạo hai lần chuyển.

## Chạy replay từ thư mục đã giải nén

```powershell
g++ -std=c++11 -O2 -Wall -Wextra -Werror -pedantic -fno-fast-math -Iinclude src/anomaly_detector.cpp tests/replay.cpp -o replay.exe
.\replay.exe tests/golden_replay.csv
```

Replay dùng 2.522 mẫu PZEM thật, gồm 2.417 cửa sổ hợp lệ. Từng nhãn và cờ cảnh báo phải khớp Python. Các ca kiểm tra trạng thái như 54 W dùng giá trị dựng để kiểm tra logic. Tập đối chiếu Python nhận đúng Adapter ở 158/158 cửa sổ và Quạt ở 425/429. Bốn cửa sổ quạt còn lại tạo một lần báo nhầm ở tốc độ 3. Gói đã được kiểm thử trên máy tính. Chạy demo Quạt → Adapter → Cả hai → Tắt một thiết bị trên Yolo UNO. Cần đo thực tế bước chạy cả hai, thời gian phản ứng và tài nguyên trên board.

`model.json` ghi ngưỡng, phiên train/đối chiếu và hash dữ liệu. Để tái tạo từ workspace AI, chạy `python -B -m pipeline.train_fan_adapter`, rồi `python -B -m pipeline.export_fan_adapter_firmware` và chạy lại replay.
