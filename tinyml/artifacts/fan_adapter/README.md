# Fan + Adapter · fan-adapter-v2

Bản này học dải công suất từ cửa sổ 8 mẫu của **quạt, adapter đang cấp tải và trạng thái không tải**. Cột `base_class` lưu nhãn theo trung bình. Bộ đếm xét riêng từng mẫu dưới 2 W (N) hoặc trên 5 W (A), bỏ qua vùng giữa kể cả hai biên khi đếm. Khi có từ 4 chuyển tiếp N ↔ A trong cửa sổ, `predicted_class` ưu tiên `unnormal` và mở cảnh báo ngay. Tải cao riêng cần hai cửa sổ liên tiếp. Cảnh báo đóng sau hai cửa sổ liên tiếp hết cả hai điều kiện. Chạy từ thư mục gốc dự án.

```powershell
python -B -m pipeline.train_fan_adapter
```

| Công suất trung bình 8 mẫu | Nhãn |
|---|---|
| Đến khoảng 2,84 W | Không tải |
| Trên 2,84 đến khoảng 24,84 W | Adapter |
| Trên 24,84 và dưới khoảng 29,44 W | Chưa xác định |
| Khoảng 29,44 đến 41,95 W | Quạt |
| Trên khoảng 41,95 W | Tải cao |

Các cận phân loại học từ cực trị của các phiên reference. Biên không tải lấy trung điểm của khoảng trống giữa hai dải. Một phần tư khoảng trống giữa dải quạt và adapter được cộng vào cận trên của adapter và trừ ở cận dưới của quạt. Vùng giữa hai cận được trả `unknown`. Giữ cận tải cao từ bản quạt v1 vì adapter riêng nằm dưới vùng quạt. Các số trong bảng đã làm tròn. Dùng giá trị đầy đủ trong [model.json](model.json) khi lập trình.

## Phiên dùng để học và đối chiếu

Giữ phân vai quạt của chặng 4. Học từ phiên adapter không tải, phone idle, phiên phone active 290 mẫu và phiên powerbank công suất thấp. Giữ riêng phiên phone active 10 mẫu và phiên powerbank công suất cao để đối chiếu. Nhãn nhận diện Adapter dựa trên kịch bản thu `scenario_id`. Trường nhãn nguồn `unlabeled` ở các phiên phone active và powerbank vẫn được ghi trong artifact. Hai bản dẫn xuất và các khoảng tụt tải chưa được xác nhận nằm ngoài tập fit.

| Kết quả trên phiên để đối chiếu | Số cửa sổ |
|---|---:|
| Adapter → Adapter | 158/158 |
| Không tải → Không tải | 143/143 |
| Quạt → Quạt | 425/429 |
| Quạt → Tải cao | 4/429 |

Bốn cửa sổ quạt vượt ngưỡng tạo một đợt cảnh báo trong phiên tốc độ 3. Đây là sai báo trên bộ dữ liệu phát triển, cũng gặp trong firmware quạt v1. Hai phiên đối chiếu Adapter gồm 155 cửa sổ powerbank và 3 cửa sổ phone active. Phone idle mới có một phiên và đã dùng để học. Bộ dữ liệu chưa có phiên quạt và adapter chạy đồng thời, nên chưa đo được khả năng phát hiện cả hai hoặc độ trễ trên phần cứng.

[Bảng phân bố kết quả](summary.csv) và [replay từng cửa sổ](predictions.csv) cho phép truy vết theo phiên, sequence, nhãn và sự kiện. Cả 2.274 cửa sổ reference và validation đều có `transition_count=0`. Phiên gián đoạn sạc có 71 cửa sổ với 0 lần đổi, 51 với 1, 14 với 2 và 7 với 3. Không cửa sổ nào đạt 4. Bản ghi này chưa có mốc sự kiện được xác nhận. Bảy cửa sổ đạt 3 là kết quả quan sát dùng để xem xét độ nhạy, chưa đủ để kết luận recall.

Mã C++ của mô hình nằm trong [firmware/fan_adapter](../../firmware/fan_adapter/README.md). Replay C++ được tạo từ cùng dữ liệu đầu vào và kết quả Python.
