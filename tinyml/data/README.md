# Dữ liệu PZEM

| Đường dẫn | Vai trò |
|---|---|
| `raw/fan/` | Bốn tệp quạt OFF và tốc độ 1–3. |
| `raw/adapter/` | Adapter không tải, sạc điện thoại và sạc powerbank. |
| `raw/interruption/` | Phiên thử gián đoạn sạc để replay thăm dò. |
| `derived/adapter_normalized/` | Bản chuẩn hóa nhãn adapter lưu để truy vết. Dữ liệu đo trùng với bộ raw. |
| `annotations/` | Tóm tắt phiên thử và các khoảng gián đoạn ứng viên. |

Giữ nguyên byte của CSV trong `raw/` và `derived/` để kiểm tra SHA-256. Pipeline chỉ đọc `raw/`, chia tập theo phiên và kênh trước khi tạo cửa sổ. Dữ liệu công khai trong repo có mã phiên, kênh và thời điểm đo UTC.

[Phân tích dữ liệu](../docs/dataset_review/README.md) · [Danh mục tệp](../docs/dataset_review/file_manifest.csv) · [Thống kê từng phiên](../docs/dataset_review/session_summary.csv)
