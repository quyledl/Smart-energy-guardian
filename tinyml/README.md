# Smart Energy Guardian · TinyML

Nhận diện tải và phát hiện bất thường trên Yolo UNO ESP32-S3 từ công suất tác dụng do PZEM-004T đo. Module C++11 nhận một mẫu mỗi 2 giây và trả kết quả cho firmware qua `Detector::update()`.

**Bản tích hợp hiện tại · `fan-adapter-v2`**

[Hướng dẫn cho M1](firmware/fan_adapter/README.md) · [Phân tích dữ liệu](docs/dataset_review/README.md) · [Kết quả V2](artifacts/fan_adapter/README.md) · [Thí nghiệm với quạt](experiments/fan_only/README.md)

## Chạy nhanh

Dùng Python 3.10 trở lên và g++ hỗ trợ C++11. Pipeline và các bài kiểm thử Python chỉ dùng thư viện chuẩn. Chạy từ thư mục gốc của repo.

```sh
python -m unittest discover -s tests -v
python -m pipeline.train_fan_adapter
python -m pipeline.export_fan_adapter_firmware
```

Lệnh cuối cập nhật tham số C++, tạo bộ dữ liệu đối chiếu và đóng gói `dist/firmware_handoff_fan_adapter_v2.zip`. Gửi ZIP này cho M1. [Hướng dẫn đóng gói và bàn giao](docs/firmware_handoff.md)

Để kiểm tra trên máy tính, chạy tiếp các lệnh sau. Trên Windows PowerShell, dùng `.\replay.exe` ở dòng cuối.

```sh
cd firmware/fan_adapter
g++ -std=c++11 -O2 -Wall -Wextra -Werror -pedantic -fno-fast-math -Iinclude src/anomaly_detector.cpp tests/replay.cpp -o replay.exe
./replay.exe tests/golden_replay.csv
```

Kết quả đối chiếu dự kiến gồm **2.522 mẫu, 2.417 cửa sổ hợp lệ, 1 lần mở và 1 lần đóng cảnh báo**.

## Cách ra quyết định

Mỗi cửa sổ gồm 8 mẫu liên tiếp, trượt thêm 1 mẫu sau mỗi lần đọc. Module xét đồng thời công suất trung bình và số lần chuyển trạng thái trong cửa sổ.

| Đầu ra | Điều kiện |
|---|---|
| `no_load`, `adapter`, `unknown`, `fan` | Phân loại theo [các dải công suất](artifacts/fan_adapter/README.md) học từ phiên tham chiếu. |
| `high_power` | Trung bình vượt khoảng 41,95 W. Hai cửa sổ liên tiếp mở cảnh báo. |
| `unnormal` | Ít nhất 4 lần chuyển giữa dưới 2 W và trên 5 W. Nhãn này được ưu tiên và mở cảnh báo ngay. |

## Kết quả và giới hạn

| Kịch bản đối chiếu | Số cửa sổ đúng / tổng |
|---|---:|
| Adapter đang cấp tải | 158 / 158 |
| Không tải | 143 / 143 |
| Quạt | 425 / 429 |

Bốn cửa sổ quạt ở tốc độ 3 tạo một đợt báo nhầm tải cao. Phiên ngắt sạc thật có tối đa 3 lần chuyển trong một cửa sổ. Điều kiện `unnormal` đã qua kiểm thử logic và còn cần [đo lại khi demo](firmware/fan_adapter/README.md#demo-ngắt-sạc). Các kết quả trên đến từ replay trên máy tính. Tải kết hợp, RAM, Flash và độ trễ trên Yolo UNO còn chờ đo.

## Tìm file trong repo

| Thư mục | Nội dung |
|---|---|
| [firmware/fan_adapter/](firmware/fan_adapter/) | Module C++ cho M1, API, tham số và kiểm thử replay |
| [pipeline/](pipeline/) | Xử lý dữ liệu, huấn luyện, đánh giá và xuất firmware |
| [data/](data/README.md) | CSV đo thực, dữ liệu dẫn xuất và chú giải |
| [artifacts/fan_adapter/](artifacts/fan_adapter/) | Tham số mô hình V2, dự đoán từng cửa sổ và bảng tổng hợp |
| [tests/](tests/) | Kiểm thử Python |
| [docs/](docs/) | Phân tích tập dữ liệu và tài liệu bàn giao |
| [experiments/fan_only/](experiments/fan_only/) | Notebook, báo cáo và firmware quạt dùng để hiệu chỉnh ngưỡng tải cao |

Thư mục `dist/`, bản biên dịch và môi trường Python cục bộ được Git bỏ qua. CSV trong `data/raw/` và `data/derived/` được giữ nguyên từng byte để đối chiếu SHA-256.
