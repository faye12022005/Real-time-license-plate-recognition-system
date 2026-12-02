# SMART ALPR 2.0

Hệ thống nhận diện và truy vết biển số từ camera hoặc video, ghi nhận lượt xe vào/ra và lưu bằng chứng AI. Backend dùng FastAPI, frontend dùng Next.js và dữ liệu nghiệp vụ lưu trong MySQL.

## Chức năng

- Phát hiện vùng biển số, đọc ký tự bằng OCR, theo dõi và xác nhận kết quả qua nhiều khung hình.
- Camera Webcam, HTTP, RTSP theo làn vào, ra hoặc hai chiều. Xem trực tiếp và tua từ khung hình đầu của phiên.
- Ghi nhận lượt vào, ghép lượt ra bằng biển số khớp chính xác, chờ bảo vệ xác nhận và thu phí khi cần.
- Hàng chờ ngoại lệ cho biển khó đọc, lệch biển, chưa xác định chiều và lượt ra thiếu lượt vào. Lưu lý do và người xử lý.
- Xử lý video tải lên, xem video có nhãn AI. Video ghi từ camera có kho riêng.
- Truy vết, báo cáo ca, xuất CSV, bàn giao, tài khoản và nhật ký thao tác.
- Cấu hình hệ thống gồm **AI & Barie** và **Lưu trữ**.

Dữ liệu lượt xe gồm biển số, thời gian, cổng, ảnh/video và trạng thái xử lý. Pipeline gồm bộ phát hiện biển số và OCR ký tự. Các model và cấu hình model theo cấu hình đang có trong dự án.

## Cài đặt và chạy

Cần Python phù hợp với các thư viện trong requirements.txt, Node.js cho Next.js và MySQL. Từ thư mục gốc, cài backend.

Runtime đọc đường dẫn bộ phát hiện biển số và OCR ký tự từ cấu hình model hiện có. Mặc định là `data/models/plate_detector.pt` và `data/models/plate_char_detector.pt`. Luồng huấn luyện lưu kết quả tại `models/plate_detector.pt`. Các tệp trọng số cần sẵn có tại đường dẫn được cấu hình trước khi chạy nhận diện.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Cài frontend trong terminal khác.

```powershell
cd frontend
npm.cmd install
```

Cấu hình MySQL và địa chỉ API trong .env.local ở gốc dự án. Dùng tài khoản MySQL của môi trường triển khai. Các biến được đọc tại [config/settings.py](config/settings.py).

```dotenv
ALPR_MYSQL_HOST=127.0.0.1
ALPR_MYSQL_PORT=3306
ALPR_MYSQL_DATABASE=alpr
ALPR_MYSQL_USER=your_mysql_user
ALPR_MYSQL_PASSWORD=your_mysql_password
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
```

Chạy backend bằng `python main.py` trong chế độ phát triển. Để vận hành camera qua ca làm việc, chạy một worker và tắt tự tải lại mã nguồn.

```powershell
python -m uvicorn api.app:app --host 0.0.0.0 --port 8000
```

Chạy `npm.cmd run dev` trong frontend. Giao diện ở http://localhost:3000, Swagger ở http://localhost:8000/docs. Khởi động lại frontend sau khi đổi biến môi trường.

## Giao diện và API

| Giao diện | Chức năng | API chính |
| --- | --- | --- |
| / | Tổng quan | /api/v1/analytics/kpis |
| /camera | Camera trực tiếp và tua theo phiên | /api/cameras/* |
| /cameras | Cấu hình camera theo làn | /api/v1/parking/cameras |
| /parking | Lượt xe vào/ra và đối chiếu | /api/v1/parking/sessions, check-in, check-out |
| /parking/exceptions | Hàng chờ ngoại lệ | /api/v1/parking/exceptions |
| /parking/shift | Báo cáo, bàn giao ca | /api/v1/parking/shifts/* |
| /upload | Xử lý video tải lên | /api/v1/videos/* |
| /trace | Truy vết biển số | /api/v1/plates/* |
| /settings | AI/barie và lưu trữ | /api/v1/settings |
| /login | Đăng nhập | /api/v1/auth/* |

API nghiệp vụ yêu cầu token Bearer theo quyền tài khoản. Danh sách đầy đủ tham số và quyền nằm trong Swagger và [các router](api/routes).

## Database

[connection.py](src/database/connection.py) định nghĩa schema và migration khi khởi động. [schema.sql](src/database/schema.sql) và [schema_mysql.sql](src/database/schema_mysql.sql) mô tả cùng schema MySQL để khởi tạo mới.

| Nhóm | Các bảng |
| --- | --- |
| Nhận diện | jobs, plate_records |
| Camera và lượt xe | cameras, parking_sessions, parking_camera_events |
| Vận hành | parking_exceptions, parking_shift_handovers |
| Tài khoản | users, audit_logs |
| Thanh toán và barie | barrier_devices, payment_methods, payment_transactions, barrier_events |

Migration loại bỏ trường phân loại vé và bảng đăng ký xe cũ. Phương thức thanh toán đã ngừng hỗ trợ được vô hiệu hóa, giữ liên kết lịch sử giao dịch. Mức phí hiện nằm trong calculate_parking_fee của repository.

## Camera và bằng chứng

Backend xử lý camera độc lập với trang đang mở. Biển số hợp lệ đã nhận diện được ghi lượt xe mà không lọc thêm theo độ tin cậy. Ngưỡng tự mở barie được cấu hình riêng; lượt ra cần được xác nhận.

Tua lại dùng HLS H.264 theo phiên. Backend lưu từ khung hình đầu trong thư mục tạm, trình duyệt tải đoạn cần phát. Lịch sử tua hiện thuộc phiên backend và cần được bổ sung đánh chỉ mục để khôi phục qua lần khởi động lại. Tốc độ khung hình mới phụ thuộc nguồn và khả năng chạy AI.

Bật ghi MP4 để lưu video AI lâu dài. Làn bật ghi nhận AI cũng ghi video bằng chứng. Video MP4 được mở lại sau khi phiên hoàn tất.

API thanh toán hỗ trợ CASH, QR_CODE, CARD, FREE. Kết nối cổng thanh toán và driver barie thực tế cần được triển khai, kiểm thử với nhà cung cấp. Các nhánh mô phỏng hiện phục vụ kiểm thử.

## Kiểm thử

Test tích hợp tạo database và media tạm. Tài khoản MySQL chạy test cần quyền tạo và xóa database kiểm thử.

```powershell
python -B -m pytest -p no:cacheprovider tests -q
cd frontend
node node_modules/typescript/bin/tsc --noEmit --incremental false
```

Xem [kết nối frontend và backend](docs/FRONTEND_BACKEND_CONNECTION.md) và [kế hoạch hoàn thiện](docs/KE_HOACH_HOAN_THIEN_BAI_XE.md).
