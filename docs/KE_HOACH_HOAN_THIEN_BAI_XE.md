# Kế hoạch hoàn thiện hệ thống bãi xe chung cư

**Quản lý camera đã làm đến Phần 1.** Trang **Quản lý Bãi xe → Quản lý camera giám sát** dùng để cấu hình và kiểm tra từng camera. Trang **Camera trực tiếp** đã có luồng nhận diện AI và thanh tua theo phiên. Bước tiếp theo là nối hai trang để bảo vệ có thể bật, theo dõi và xử lý lỗi của từng camera theo làn trong một ca.

## Tiến độ hiện tại

| Chức năng | Đã có | Còn cần hoàn thiện |
| --- | --- | --- |
| Quản lý camera giám sát | Thêm, sửa, xóa, tìm kiếm, lọc theo hướng làn, kiểm tra kết nối, xem ảnh chụp và lưu cấu hình kích hoạt | Xem trực tiếp và điều khiển từng luồng từ cấu hình. Hiển thị trạng thái thật của luồng |
| Camera trực tiếp | Xem nhiều nguồn, vẽ khung và số biển, lưu tùy chọn trình duyệt, tua từ khung hình đầu của phiên | Tự khôi phục sau mất tín hiệu hoặc khởi động lại. Nghiệm thu thời gian tua, tải CPU và dung lượng trong một ca |
| Truy vết biển số | Danh sách 12 biển mỗi trang, xem video đã ghi có nhãn AI và mở mốc nhận diện. Kho video camera có lối mở riêng với video tải lên | Tìm video theo cổng và thời điểm thực tế. Giữ liên kết với lượt xe khi chuyển ổ lưu, khởi động lại hoặc dọn video cũ |
| Ghi nhận xe ra/vào | Ghi nhận thủ công. AI tạo lượt vào cho làn được bật, ghép biển với lượt đang mở và đưa lượt ra vào hàng chờ bảo vệ xác nhận. Có ảnh và video để đối chiếu. Đã có hàng chờ ngoại lệ, sửa biển có lý do, camera hai chiều và bàn giao ca | Kiểm thử tại cổng thật với hai ca liên tiếp |
| Xe cư dân, phí và báo cáo | Quản lý xe cư dân, nhập và xuất danh sách, tính phí và xác nhận thu tiền, trang tổng quan và số liệu bãi xe | Đối soát từng ca, xuất báo cáo lượt xe và doanh thu, theo dõi thao tác điều chỉnh |
| Cấu hình hệ thống và thiết bị | Có cấu hình AI, thông báo mở barie và tải bản sao SQL | Phân quyền, thử khôi phục dữ liệu, tích hợp thiết bị barie và đối soát thanh toán |

## Quản lý camera · Phần 1 đã triển khai

- Lưu camera theo tên, vị trí và loại làn vào, làn ra hoặc hai chiều. Có thể kiểm tra tín hiệu và xem một ảnh chụp ngay trên thẻ camera. Công tắc hiện lưu trạng thái kích hoạt của cấu hình. [Trang Quản lý camera](../frontend/src/app/cameras/page.tsx)
- Tùy chọn **Ghi nhận xe vào/ra bằng AI** áp dụng cho camera làn vào hoặc làn ra đã kích hoạt. Khi nguồn tương ứng được bật tại **Camera trực tiếp**, backend đối chiếu cấu hình làn và ghi nhận lượt từ biển số đạt ngưỡng. Camera hai chiều hiện có thể cấu hình để quan sát. [Ghép nguồn với làn xe](../api/parking_lane.py) · [Kiểm thử lượt vào và ra](../tests/test_frontend_contract.py)
- Thanh tua thuộc **Camera trực tiếp**. Backend ghi từ khung hình đầu tiên, tạo các đoạn H.264 khoảng 2 giây và tự phát tiếp sau khi tua. Hai luồng giả lập đã được thử trên trình duyệt với 74 giây lịch sử sau khi tải lại trang. Dữ liệu tua nằm trong thư mục tạm của phiên, còn video MP4 được ghi để truy vết có luồng lưu riêng. [Kiểm thử video tua](../tests/test_camera_replay.py)

## Quản lý camera · Phần 2 · Màn hình vận hành theo làn

**Ưu tiên làm tiếp.** Trong **Quản lý camera giám sát**, thêm mục **Giám sát trực tiếp** với nhóm **Cổng vào** và **Cổng ra**. Mỗi thẻ có nút **Xem trực tiếp** để mở đúng camera và thanh tua của phiên đó. Dùng mã camera trong cấu hình để lấy phiên và tái sử dụng luồng AI đang chạy.

- Tách rõ quyền kích hoạt trong cấu hình và thao tác **Bật luồng**, **Dừng luồng**. Bảo vệ có thể điều khiển từng camera theo tên và vị trí đã lưu.
- Hiển thị trạng thái **Chưa bật**, **Đang kết nối**, **Trực tuyến**, **Mất tín hiệu**, **Đang thử lại** hoặc **Đã dừng** dựa trên phiên và thời điểm nhận khung hình cuối. Số liệu tổng quan lấy từ trạng thái luồng thực tế.
- Dùng khung hình mới nhất của phiên để xem trước khi luồng đang chạy. Khi đổi cấu hình nguồn hoặc hướng làn, yêu cầu khởi động lại đúng phiên liên quan để áp dụng.
- **Nghiệm thu** bằng cách tạo một camera vào và một camera ra, mở đúng hai luồng từ trang quản lý, rồi dừng một luồng và xác minh luồng còn lại vẫn nhận diện và giữ lịch sử tua.

## Quản lý camera · Phần 3 · Vận hành qua mất tín hiệu và khởi động lại

- Lưu lựa chọn **Tự bật khi backend khởi động** theo camera. Khôi phục các luồng được chọn và lưu thao tác dừng chủ động để camera đang được bảo trì giữ trạng thái dừng.
- Thay chính sách thử lại tối đa 10 lần từ giao diện bằng chính sách thử lại có khoảng chờ tăng dần. Thao tác dừng phải được xử lý cả khi camera đang mất kết nối. [Cấu hình phiên hiện tại](../frontend/src/app/camera/page.tsx) · [Bộ đọc luồng](../src/pipeline/stream_reader.py)
- Hiển thị thời điểm nhận khung hình cuối. Ghi sự kiện mất tín hiệu, khôi phục tín hiệu, lỗi AI và lỗi ghi hình để bảo vệ biết cổng nào cần xử lý. Thể hiện khoảng mất tín hiệu trên lịch sử thay vì dùng khung cũ cho khoảng thời gian đó.
- **Nghiệm thu** với hai camera thật chạy trọn một ca. Ngắt mạng từng nguồn lâu hơn giới hạn thử lại hiện tại, khởi động lại backend và thử dừng chủ động trong lúc mất mạng.

## Quản lý camera · Phần 4 · Lưu video và đo hiệu năng

- Cho quản trị viên chọn ổ lưu, đặt giới hạn dung lượng và thời gian giữ các phiên đã kết thúc. Đánh chỉ mục video theo mã camera, mã phiên và thời gian thực để mở lại sau khi backend khởi động lại và liên kết đúng mốc vào/ra.
- Giữ các đoạn có nhãn AI và mốc tham chiếu của lượt xe khi dọn các phiên cũ. Kiểm tra tình huống ổ đĩa gần đầy và hiển thị rõ thời điểm video ngừng được lưu.
- Đo cấu hình hiện tại có cạnh dài tối đa 640 px, 20 FPS và giới hạn bitrate 650 kb/s, tương đương dự trù khoảng 300 MB mỗi giờ cho mỗi camera. Nếu CPU quá tải, thử hạ độ phân giải hoặc FPS của bản tua, dùng bộ mã hóa phần cứng khi thiết bị hỗ trợ và dùng chung video đã mã hóa cho bản tua và bản lưu nếu giữ được mốc nhận diện. [Bộ mã hóa video tua](../api/camera_replay.py)
- **Nghiệm thu** bằng cách tua đầu, giữa và cuối của một phiên dài trên máy triển khai. Đo thời gian bắt đầu phát, số khung hình bị rớt, mức sử dụng CPU, RAM và ổ đĩa khi hai camera vừa nhận diện vừa phát lại.

## Các chức năng bãi xe còn thiếu

| Thứ tự | Việc cần làm | Điều kiện nghiệm thu |
| --- | --- | --- |
| P1 · Xử lý ngoại lệ | Thêm hàng chờ cho biển số đọc sai, nhiều lượt cùng khớp, lượt ra không tìm được lượt vào và mất vé. Cho bảo vệ sửa biển hoặc ghi nhận thủ công kèm lý do | Xử lý được từng tình huống và truy ngược người thao tác, dữ liệu trước sửa và ảnh/video đối chiếu |
| P1 · Bộ dữ liệu thử | Chuẩn bị cặp video cùng xe đi qua cổng vào và cổng ra, gồm xe cư dân, xe khách, biển khó đọc và tình huống nhận diện lặp | Chạy thử được quy trình vào, ra, đối chiếu phí và mở bằng chứng mà không cần quay lại mỗi lần kiểm thử |
| P1 · Camera hai chiều khi có cổng dùng chung | Xác định hướng xe bằng quỹ đạo đi qua vạch theo dõi. Chuyển trường hợp chưa xác định được hướng vào hàng chờ bảo vệ | Phân biệt xe cùng đi hai hướng và tránh đếm lại khi xe dừng hoặc quay đầu ở cổng |
| P1 · Bàn giao ca | Đưa màn hình hai cổng cạnh hàng chờ xe ra, thêm danh sách lượt còn mở và xuất báo cáo lượt xe, phí đã thu, miễn phí, chênh lệch | Hai ca bàn giao và đối soát được cùng một bộ số liệu |
| P2 · Tài khoản và khôi phục | Phân quyền bảo vệ, quản trị và nhật ký thao tác. Kiểm soát quyền truy cập video, biển số và thông tin kết nối. Thử sao lưu, khôi phục MySQL và tệp bằng chứng | Quyền được kiểm tra ở API. Bản khôi phục thử giữ đúng lượt xe và liên kết ảnh/video |
| P2 · Thanh toán và barie | Tích hợp theo thiết bị và phương thức thanh toán được chọn. Lưu xác nhận từ thiết bị và từ bên thanh toán. Chống gửi lệnh hoặc ghi nhận tiền lặp, giữ thao tác thủ công | Thử giao dịch lặp, timeout, mất mạng và đối soát kết quả với lịch sử lượt xe |

### Đã hoàn thiện trong đợt P1

- **Xử lý ngoại lệ:** bảng `parking_exceptions`, API `/parking/exceptions` (tạo, lọc, thống kê, sửa biển kèm lý do, xóa) và trang [Hàng chờ ngoại lệ](../frontend/src/app/parking/exceptions/page.tsx). AI tự đưa lượt ra không ghép được phiên và lượt không đọc được biển vào hàng chờ; mọi thao tác lưu biển gốc, biển sửa, lý do, người xử lý, thời điểm và ảnh bằng chứng. [Kiểm thử](../tests/test_parking_exceptions.py)
- **Bộ dữ liệu thử:** [script sinh dữ liệu](../scripts/generate_test_dataset.py) tạo 9 video có cặp vào/ra cho cư dân, khách, lệch biển, biển khó đọc, lượt ra không có lượt vào và nhận diện lặp, kèm `manifest.json`. [Kiểm thử chạy lại toàn bộ kịch bản](../tests/test_parking_test_dataset.py) không cần quay video mới.
- **Camera hai chiều:** quỹ đạo tâm biển số được ghi trong pipeline; [bộ phân giải chiều](../api/parking_lane.py) so với hướng xe vào cấu hình trên camera. Xe dừng/quay đầu hoặc đi lệch trục được đưa vào ngoại lệ `DIRECTION_UNKNOWN` thay vì đoán. [Kiểm thử](../tests/test_two_way_direction.py)
- **Bàn giao ca:** API `/parking/shifts/report`, `/parking/shifts/handover` và trang [Bàn giao ca](../frontend/src/app/parking/shift/page.tsx) hiển thị hai cổng cạnh danh sách lượt còn mở, doanh thu đã thu, lượt miễn phí, chênh lệch và xuất CSV. Biên bản lưu ảnh chụp số liệu tại thời điểm chốt ca. [Kiểm thử](../tests/test_parking_shift_handover.py)

### Đã hoàn thiện trong đợt P2-1 (Phân quyền & Nhật ký)

- **Bảng `users` & `audit_logs`** trong [schema](../src/database/connection.py): users (ADMIN/GUARD/VIEWER), audit_logs (action, entity_type, entity_id, details_json, ip, user_agent, created_at).
- **JWT Auth** ([src/auth/jwt.py](../src/auth/jwt.py)): bcrypt password hash, HS256 token, 8h expiry.
- **FastAPI dependencies** ([src/auth/dependencies.py](../src/auth/dependencies.py)): `get_current_user`, `require_admin`, `require_guard_or_admin`.
- **API Auth** ([api/routes/auth.py](../api/routes/auth.py)): `POST /auth/login`, `GET /auth/me`, CRUD users (ADMIN), audit logs (ADMIN).
- **Bảo vệ parking API**: tất cả endpoints `/parking/*` yêu cầu đăng nhập; ghi nhận, cấu hình, ngoại lệ, bàn giao ca yêu cầu GUARD/ADMIN.
- **Frontend Auth**: [AuthContext](../frontend/src/context/AuthContext.tsx), [Login page](../frontend/src/app/login/page.tsx), [ProtectedApp](../frontend/src/app/ProtectedApp.tsx), Sidebar logout button.
- **Kiểm thử**: toàn bộ suite **66 passed, 1 skipped** với client có token ADMIN; frontend `tsc --noEmit` + `npm run build` thành công.

### Đã hoàn thiện trong đợt P2-2 (Thanh toán & Barie)

- **Bảng mới**: `barrier_devices`, `payment_methods`, `payment_transactions`, `barrier_events` trong [schema](../src/database/connection.py).
- **Barrier Control**: API `/payment/barriers/*` (CRUD thiết bị, mở/đóng/kiểm tra trạng thái, nhật ký sự kiện). Hỗ trợ thiết bị MOCK/SERIAL/TCP/HTTP.
- **Payment Methods**: API `/payment/methods` quản lý CASH/QR_CODE/CARD/RFID/MONTHLY_PASS/FREE.
- **Payment Processing**: `POST /payment/pay` xử lý thanh toán theo phiên, tự động mở barie khi thanh toán thành công. Service layer mock sẵn sàng tích hợp VNPay/MoMo/POS/RFID.
- **Reconciliation**: `POST /payment/reconcile` đối soát doanh thu kỳ, phát hiện chênh lệch session vs transaction.
- **Kiểm thử**: toàn bộ suite **72 passed, 1 skipped** (kể cả 6 test payment/barrier mới); schema migration tự động khi init DB.

### Đã hoàn thiện trong đợt P2-3 (Kiểm thử UI - Playwright)

- **Playwright config** (`frontend/playwright.config.ts`): baseURL `http://localhost:3000`, webServer chạy `npm run dev`, Chromium project.
- **Login tests**: hiển thị form, lỗi sai mật khẩu, đăng nhập thành công chuyển hướng `/parking`.
- **Protected routes tests**: truy cập `/parking`, `/parking/exceptions`, `/parking/shift` khi chưa đăng nhập → chuyển về `/login?redirect=...`.
- **Authenticated pages tests**: sau khi login truy cập thành công `/parking/exceptions` (hàng chờ ngoại lệ), `/parking/shift` (bàn giao ca), `/cameras` (quản lý camera), `/residents` (xe cư dân), đăng xuất chuyển về login.
- **Toàn bộ 11 test Playwright passed**, backend & frontend build pass, `tsc --noEmit` pass.
