# Kế hoạch hoàn thiện hệ thống nhận diện biển số

Phạm vi hiện tại gồm nhận diện, truy vết biển số, camera theo làn, lượt xe vào/ra, ngoại lệ, báo cáo ca và phân quyền. Model cùng cấu hình model theo cấu hình hiện có của dự án.

## Đã triển khai

- Camera theo làn, kiểm tra kết nối, nhận diện trực tiếp, vẽ khung và số biển. Camera hai chiều dùng quỹ đạo tâm biển số và hướng vào được cấu hình.
- Quản lý camera và Camera trực tiếp dùng chung nguồn, tên, làn và phiên AI. Bật/dừng riêng từng camera, mở đúng camera qua nút Xem trực tiếp và dùng khung AI hiện có để xem trước. Đổi nguồn, làn hoặc trạng thái kích hoạt sẽ dừng phiên liên quan để áp dụng cấu hình ở lần bật tiếp theo.
- Tua HLS từ đầu phiên, tự phát tiếp sau khi đổi mốc và quay về trực tiếp. Video camera lưu riêng với video tải lên.
- Ghi lượt vào, ghép lượt ra chính xác, chờ xác nhận và đối chiếu ảnh/video.
- Hàng chờ ngoại lệ, sửa biển kèm lý do, báo cáo, bàn giao ca và CSV.
- Đăng nhập, quyền ADMIN/GUARD/VIEWER và nhật ký thao tác.
- Cấu hình AI & Barie, lưu trữ, kiểm tra giá trị trước khi lưu. Camera trực tiếp và chụp ảnh ghi nhận biển số không qua ngưỡng độ tin cậy bổ sung; ngưỡng tự mở barie được áp dụng riêng.
- API thiết bị barie, thanh toán và đối soát có nền tảng mô phỏng.

## Việc tiếp theo

| Ưu tiên | Phần cần hoàn thiện | Điều kiện nghiệm thu |
| --- | --- | --- |
| P0 | Tự phục hồi camera mất tín hiệu, tự bật camera được chọn khi khởi động lại, tôn trọng dừng chủ động | Hai camera thật chạy trọn ca, phục hồi sau ngắt mạng và khởi động lại |
| P0 | Giữ video qua khởi động lại, cấu hình ổ lưu, hạn mức và dọn theo phiên | Lượt xe mở đúng bằng chứng sau khôi phục và dọn video cũ |
| P1 | Đo hiệu năng camera và tua trên máy triển khai | Đo FPS, khung rớt, thời gian phát, CPU/RAM và dung lượng qua một ca |
| P1 | Thử ngoại lệ và bàn giao ca với dữ liệu thực | Đối chiếu số lượt, thu phí, lý do sửa và bằng chứng giữa hai ca |
| P2 | Driver barie và cổng thanh toán theo thiết bị được chọn | Xác nhận thiết bị, xử lý timeout, chống thao tác lặp và đối soát |
| P2 | Quyền trên toàn bộ API/media và thử khôi phục | Đúng phạm vi truy cập, khôi phục đúng liên kết dữ liệu |

Test mô phỏng kiểm tra hợp đồng API, trạng thái lượt xe và thao tác trình phát. Độ mượt và độ bền cần được đo trên máy triển khai với camera thật.
