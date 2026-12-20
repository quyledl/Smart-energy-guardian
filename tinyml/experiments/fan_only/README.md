# Thí nghiệm với quạt

Bốn notebook trình bày quá trình xây dựng mô hình ban đầu. Module [Quạt + Adapter V2](../../firmware/fan_adapter/README.md) dùng lại ngưỡng tải cao trong [firmware/model.json](firmware/model.json). Giữ file này khi chạy lại V2. Hai bản C++ có cùng tên lớp, chỉ biên dịch một bản cho mỗi chương trình.

| Chặng | Cách chạy | Kết quả |
|---|---|---|
| 1. Phân tích dữ liệu | [Notebook 01](notebooks/01_phan_tich_PZEM.ipynb) | [Phân bố và đồ thị](reports/stage1_results/) |
| 2. Lựa chọn mô hình | [Notebook 02](notebooks/02_lua_chon_mo_hinh.ipynb) | So sánh phương pháp ngay trong notebook |
| 3. Tạo đặc trưng | [Notebook 03](notebooks/03_feature_engineering.ipynb) | [Đặc trưng và cửa sổ](reports/stage3_results/) |
| 4. Huấn luyện | [Notebook 04](notebooks/04_huan_luyen_mo_hinh.ipynb) | [Tham số và điểm số](reports/stage4_results/) |
| 5. Đánh giá | `python -m pipeline.evaluate_models` | [Kết quả đánh giá](reports/stage5_results/) |

Trong Colab, tải lên bốn CSV từ [data/raw/fan/](../../data/raw/fan/) khi được hỏi. Với Jupyter, chạy từ gốc repo hoặc từ thư mục chứa notebook. Notebook 01 dùng thêm NumPy và Matplotlib.

## Tái tạo kết quả từ thư mục gốc

```sh
python -m pipeline.train_models
python -m pipeline.evaluate_models
python -m pipeline.export_firmware_model
```

Hai lệnh đầu chạy baseline và mô hình một lớp. Lệnh cuối hiệu chỉnh riêng ngưỡng tải cao từ dữ liệu quạt và xuất [bản C++ tham chiếu](firmware/README.md).

Để đánh giá hai phương pháp trên phiên độc lập, chỉ đặt CSV đo mới trong thư mục test. Tệp chú giải cần các cột `session_id,channel_id,start_ms,end_ms,label,scenario` với nhãn `normal` hoặc `abnormal` đã xác nhận.

```sh
python -m pipeline.evaluate_models --test-data path/to/test_data --truth path/to/reviewed_intervals.csv --out build/test_results
```
