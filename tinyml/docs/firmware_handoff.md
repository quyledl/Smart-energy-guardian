# Bàn giao firmware cho M1

Bản demo hiện tại là `fan-adapter-v2`. Gọi Detector trên Node A sau mỗi lần đọc PZEM. Mỗi kênh có một instance riêng. Khi `ready=true`, gửi `transition_count`, `load_class` (có thêm `unnormal`) và `alarm_active` vào telemetry. Dùng `alarm_started` / `alarm_cleared` để phát sự kiện. [Hướng dẫn tích hợp FreeRTOS, demo ngắt sạc và build C++](../firmware/fan_adapter/README.md)

Từ thư mục gốc, tạo lại ZIP bằng lệnh sau.

```powershell
python -m pipeline.export_fan_adapter_firmware
```

Gửi `dist/firmware_handoff_fan_adapter_v2.zip` cho M1 hoặc đính kèm vào GitHub Release. ZIP chứa ba file tích hợp, tham số mô hình, hướng dẫn và replay độc lập. [Tham số và kết quả Python](../artifacts/fan_adapter/README.md)

Bản demo dùng mô hình theo dải công suất dạng float32. Nếu tiêu chí F03 của đồ án yêu cầu Autoencoder INT8/TensorFlow Lite Micro thì nhóm cần xác nhận hạng mục đó riêng. Bước nghiệm thu còn lại là build cùng firmware thực, chạy Kịch bản Quạt → Adapter → Cả hai → Tắt một thiết bị và ghi nhận RAM, Flash, latency trên Yolo UNO.
