# Dataset quạt và adapter

Danh mục [file_manifest.csv](file_manifest.csv) phân nhóm nguồn đo, bản dẫn xuất và dữ liệu đối chiếu. [session_summary.csv](session_summary.csv) sắp các phiên theo UTC, có dải công suất từng mẫu và dải trung bình cửa sổ 8 mẫu, stride 1. Các đường dẫn dữ liệu trong hai bảng tính từ thư mục gốc dự án. Dùng ID phiên và kênh làm khóa khi chia train/validation/test. Danh mục đã cập nhật theo vị trí dữ liệu trong repo.

| Nhóm | Vị trí | Vai trò |
|---|---|---|
| Quạt OFF và ba tốc độ | [data/raw/fan/](../../data/raw/fan/) | 1.200 mẫu, 8 phiên, giữ phân chia cũ. SHA-256 cả bốn CSV khớp mô hình chặng 4. |
| Adapter chạy riêng | [data/raw/adapter/](../../data/raw/adapter/) | Nguồn chính, 1.172 mẫu, 6 phiên. Phone active và powerbank có nhãn nguồn `unlabeled`. |
| Bản chuẩn hóa nhãn adapter | [data/derived/adapter_normalized/](../../data/derived/adapter_normalized/) | Cùng 1.172 bản đo. Hai tệp giống bản gốc theo nội dung bảng. Hai tệp phone active và powerbank chỉ đổi 600 nhãn `unlabeled` thành `normal`. Chọn một bộ, giữ nguồn nhãn và xác nhận kịch bản trước khi fit. |
| Thử gián đoạn sạc | [charging_interruption_01.csv](../../data/raw/interruption/charging_interruption_01.csv) | 150 mẫu, 1 phiên. Replay thăm dò riêng, nhãn nguồn `unlabeled`. |
| Mốc gián đoạn ứng viên | [candidate_intervals.csv](../../data/annotations/candidate_intervals.csv) | 5 cụm gồm 40 mẫu 0 W. Mốc đầu/cuối là thời gian quan sát được. Cần đối chiếu thao tác với người thu để xác nhận sự kiện. |

Tổng cộng 2.522 bản ghi nguồn từ 15 phiên, tạo được 2.417 cửa sổ liên tục. Kiểm tra không phát hiện ô trống, số đo không hữu hạn, mẫu có cờ invalid, khóa mẫu trùng hoặc mất sequence trong từng phiên. Khoảng cách mẫu 1.987–2.014 ms. Mẫu OFF 0,4 W ở dữ liệu quạt cũ vẫn cần lưu ý. Các tệp hiện có chứa cả sáu đại lượng PZEM, nhưng độ tách dưới đây dựa trên công suất tác dụng và kiểm tra thêm PF.

| Kịch bản | Mẫu / phiên | P từng mẫu (W) | Mean P cửa sổ 8 mẫu (W) |
|---|---:|---:|---:|
| Quạt OFF | 300 / 2 | 0–0,4 | 0–0,05 |
| Quạt tốc độ 1 | 300 / 2 | 31,0–32,4 | 31,125–32,3125 |
| Quạt tốc độ 2 | 300 / 2 | 34,0–35,2 | 34,05–35,0875 |
| Quạt tốc độ 3 | 300 / 2 | 40,8–42,1 | 40,875–41,9625 |
| Adapter không tải | 272 / 1 | 0 | 0 |
| Adapter sạc điện thoại idle | 300 / 1 | 21,8–22,6 | 21,9875–22,5375 |
| Adapter sạc điện thoại active | 300 / 2 | 7,8–22,5 | 8,1–22,45 |
| Adapter sạc powerbank | 300 / 2 | 5,5–17,7 | 5,625–16,1 |
| Thử gián đoạn sạc | 150 / 1 | 0–21,3 | 0–21,2125 |

## Hệ quả cho bản demo

- **Nhận diện tải đơn.** Cửa sổ quạt đang chạy bắt đầu ở 31,125 W, còn cửa sổ adapter đang cấp tải cao nhất là 22,5375 W. Khoảng trống quan sát là 8,5875 W. Dải PF từng mẫu khi tải có công suất và dòng dương là 0,90–1,00 cho quạt và 0,47–0,55 cho adapter. P là feature hợp lý để thử trước, PF có thể đánh giá trên phiên mới nếu cần. Điện thoại idle và active chồng dải P nên gộp vào nhãn Adapter cho demo.
- **OFF và adapter không tải.** Hai trạng thái cùng có đầu vào 0 W. Với số đo hiện có, hiển thị chung `Không tải` hoặc `OFF / standby`.
- Khi quạt và adapter chạy cùng lúc, PZEM đo tổng công suất. Chưa có phiên đo cho trường hợp này. Powerbank ở mức 5,5–8,8 W cộng với quạt tốc độ 1 có thể gần vùng của quạt chạy tốc độ cao hơn. [Firmware V2](../../firmware/fan_adapter/README.md) trả một nhãn cho mỗi cửa sổ trên một kênh đo.
- **Gián đoạn sạc.** Sự kiện ở tệp test là giảm xuống 0 W, thuộc kịch bản khác với tải tăng. Cần biết đang có phiên sạc dự kiến nếu muốn phân biệt gián đoạn với tắt tải có chủ đích. Giữ test này ngoài train tải đơn và ngoài phép đánh giá tải kết hợp. Bản thống kê cũ khớp SHA-256 CSV gốc và đủ 5 cụm ứng viên.

Hiện điện thoại idle và adapter không tải đều chỉ có một phiên. Phiên thứ hai của phone active chỉ có 10 mẫu, tạo được 3 cửa sổ. Hai phiên powerbank còn có dải công suất khác nhau rõ rệt. Vì vậy, khoảng cách 8,5875 W là kết quả mô tả trên dữ liệu đã đọc. Để kiểm chứng demo, giữ phiên adapter idle mới và các lần bật, tắt tải kết hợp cho replay độc lập. Nếu còn bộ quạt chuyển trạng thái hay kịch bản tải kết hợp, đưa CSV nguồn vào workspace và giữ `session_id` để bổ sung danh mục.
