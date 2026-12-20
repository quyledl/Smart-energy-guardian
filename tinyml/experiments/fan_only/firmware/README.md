# Bản tham chiếu quạt · fan-high-power-v1

M1 dùng [firmware Quạt + Adapter V2](../../../firmware/fan_adapter/README.md) để tích hợp. Bản quạt này lưu ngưỡng tải cao phục vụ huấn luyện V2.

Build `src/anomaly_detector.cpp`, thêm `include/` vào include path và giữ `src/model_data.h` cạnh file C++. Hỗ trợ C++11 trở lên, chỉ dùng thư viện chuẩn. Gói demo dùng mô hình thống kê một phía dạng float32.

## Gọi trong task FreeRTOS của M1

```cpp
#include "anomaly_detector.h"

// Một instance riêng cho mỗi kênh đo quạt.
static energy_ai::Detector fan;

void on_fan_sample(uint64_t monotonic_ms, uint32_t seq, float watts, bool valid) {
    const auto r = fan.update({monotonic_ms, seq, watts, valid});
    if (!r.ready) {
        // Báo đang chờ đủ mẫu hoặc mất dữ liệu theo r.status.
        return;
    }
    // Telemetry: r.mean_power_w, r.score_w, r.threshold_w và r.alarm_active.
    // Phát event mở/đóng theo r.alarm_started và r.alarm_cleared.
    // Version: fan.model_version().
}
```

Gọi sau mỗi lần đọc PZEM, kể cả lần đọc lỗi với `valid=false`. Dùng thời gian đơn điệu 64 bit và sequence 32 bit tăng theo từng lần đọc. Sequence được phép tràn từ `UINT32_MAX` tới 0. Task sở hữu luồng PZEM gọi `update()` và `reset()`. Nếu cần xử lý từ task khác, gửi mẫu qua queue vào task sở hữu. Module cấp phát tĩnh khi M1 khai báo instance tĩnh.

| Trạng thái | Hành vi |
|---|---|
| `warming_up` | Đã nhận mẫu hợp lệ, còn thiếu dữ liệu để tính cửa sổ. |
| `ready` | Có đúng 8 mẫu liên tiếp. Score mới mỗi mẫu. |
| `invalid_sample` | Mẫu invalid, vô hạn, NaN hoặc âm. Bỏ mẫu và reset. |
| `discontinuity` | Mất mẫu, sai cadence 1.500–2.500 ms, trùng hoặc đi lùi. Reset. Mẫu hợp lệ đến sau gap tiến mở đoạn mới. |

Khi đổi phiên, thay kênh gắn với instance hoặc thiết bị đo khởi động lại, gọi `reset()`. Mọi trường số ngoài `threshold_w` chỉ dùng khi `ready=true`. Khi nhận trạng thái invalid hoặc discontinuity, firmware có thể báo mất dữ liệu và xóa trạng thái cảnh báo cũ ở UI. `alarm_cleared` chỉ xuất khi hai cửa sổ có score thấp hoặc bằng ngưỡng liên tiếp trong lúc alarm đang bật.

## Score và ngưỡng

`score_w = max(0, mean_power_w - reference_upper_w)`. Cận reference học từ công suất trung bình lớn nhất của bốn phiên đầu, **41,212502 W**. Phân vị 99% của score ở bốn phiên validation cho ngưỡng **0,737499 W**. Điều kiện mỗi cửa sổ là `score_w > threshold_w`, tương đương trung bình cửa sổ phải vượt khoảng **41,95 W**. Cần hai cửa sổ liên tiếp vượt để mở cảnh báo. Bản demo luyện theo quạt trên một kênh, nên chỉ áp dụng profile đó cho kênh có tải nền tương ứng.

## Kiểm tra trên máy tính

Chạy từ thư mục `experiments/fan_only/firmware` với g++.

```powershell
g++ -std=c++11 -O2 -Wall -Wextra -Werror -pedantic -fno-fast-math -Iinclude src/anomaly_detector.cpp tests/replay.cpp -o replay.exe
.\replay.exe tests/golden_replay.csv
```

Kỳ vọng 1.200 mẫu khớp Python, 1.144 cửa sổ sẵn sàng, một lần mở và một lần đóng cảnh báo. Replay dùng dữ liệu thu thật. Kiểm thử dựng riêng tải 60 W, mất mẫu, invalid, trùng, đi lùi và tràn sequence để kiểm tra logic. Kích thước context trên host build đã chạy là 48 byte. RAM, Flash, latency và kịch bản tải cao thật trên Yolo UNO cần đo khi M1 tích hợp.

Để tạo lại trường hợp demo từ bốn CSV hiện tại, ở thư mục gốc repo chạy `python -B -m pipeline.export_firmware_model`. Lệnh tái tạo `model.json`, `src/model_data.h` và `tests/golden_replay.csv`. Khi thay đổi dữ liệu hoặc score, chạy lại replay và cập nhật version trước khi gửi firmware.
