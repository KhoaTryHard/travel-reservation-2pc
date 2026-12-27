# Dashboard 2PC · Hợp đồng và cách đọc kết quả

[Chạy lab](../README.md) · [Kiến trúc](ARCHITECTURE.md) · [Kịch bản bảo vệ](DEMO_SCRIPT.md)

## Kết nối

`python run_dashboard.py` phục vụ giao diện và API trên http://127.0.0.1:8080. Ba node nghiệp vụ là các tiến trình riêng. Dashboard khởi động Airline, Hotel rồi Coordinator, trừ khi dùng `--no-autostart`. Có thể đổi cổng bằng `--port` và `--base-port`, đổi thư mục bằng `--data-dir` và `--log-dir`.

[Máy chủ HTTP](../travel2pc/dashboard/http_server.py) chỉ chấp nhận Host localhost hoặc 127.0.0.1 kèm đúng cổng. Origin nếu có phải khớp. POST cần một header `X-Session-Token` từ phiên hiện tại, một Content-Length, nội dung là đối tượng JSON tối đa 64 KiB. Token phiên thay đổi khi khởi động lại dashboard. Mã yêu cầu đặt chỗ vẫn phải giữ nguyên khi retry.

## API web

| Phương thức và đường dẫn | Dữ liệu và kết quả |
|---|---|
| GET `/api/session` | Lấy `session_token` cho POST và `data_id` để chọn bản lưu theo thư mục DB. |
| GET `/api/overview` | Sức khỏe, vòng đời, snapshot theo từng node và `data_id`. Tab đang mở tự tải lại khi đổi thư mục DB. |
| GET `/api/transactions/{tx}` | Chi tiết một giao dịch, trạng thái từng RM, khóa và sự kiện. |
| POST `/api/bookings` | `token`, `airline`, `hotel`. Thực hiện begin và end với cùng hạn chờ 30 giây. |
| POST `/api/services/{name}/{action}` | Body `{}`. Node là `coordinator`, `airline` hoặc `hotel`. Lệnh là `start`, `stop` hoặc `restart`. |
| POST `/api/faults` | `service`, `point`, `mode` và `seconds` (0–30, mặc định 3). Chọn `crash` hoặc `delay`. Xem [các điểm lỗi](../travel2pc/shared/config.py). |
| POST `/api/load` | `count` từ 1–50, `workers` từ 1–8, mặc định 10 và 4. HTTP 202 trả `run_id`. Chỉ một đợt chạy tại một thời điểm. |
| GET `/api/load/{run_id}` | `running` hoặc `complete`, số đã xử lý và kết quả từng yêu cầu. Lưu tối đa 20 đợt gần nhất trong bộ nhớ. |

## Đối chiếu kết quả

- Mỗi tx đại diện cho một combo. Khi trả về `COMMITTED` hoặc `ABORTED`, Coordinator đã có quyết định cuối. `complete=true` nghĩa là cả hai RM đã xác nhận. HTTP 200 vẫn có thể đi cùng ABORTED.
- Khi mất phản hồi hoặc nhận `outcome_unknown=true`, tra lại tx hoặc gửi đúng token và payload. HTTP 409 `token_conflict` báo đã dùng mã cho payload khác. Chỉ dùng mã mới cho yêu cầu mới.
- Nếu `stale=true`, kiểm tra thời điểm đọc thành công cuối cùng. Không suy ra tồn bằng 0 từ node mất kết nối. Các snapshot được thu thập riêng.
- Kết thúc đợt tải chưa chứng minh mọi giao dịch thành công. Đợi đủ ACK, kiểm tra khóa đã nhả, rồi đối chiếu mức giảm tồn mỗi bên với số COMMITTED trong đợt khi không có giao dịch khác xen vào.
- [ProcessManager](../travel2pc/lifecycle/manager.py) chỉ điều khiển tiến trình do nó tạo. Cổng bận khi tự khởi động khiến dashboard thoát và dọn các node đã tạo. Cổng bận khi bấm **Chạy** trả HTTP 409. Ctrl+C dừng các tiến trình con, giữ lại DB. Nếu dashboard bị đóng đột ngột, các node do nó tạo nhận EOF từ pipe và tự thoát. Node bị crash cần được khởi động lại trên cùng DB để quan sát phục hồi.

## RPC nội bộ

Các node dùng POST JSON qua HTTP. Đọc trường `error` trong phản hồi, kể cả khi HTTP 200. Client gọi `begin`, `end`, `abort` và `status` trên Coordinator. Coordinator gọi `prepare`, `commit` và `abort` trên RM. RM khởi động lại có thể hỏi `status` của Coordinator. Các node hỗ trợ `health`, `snapshot` và `fault` (khi bật chaos). Chỉ dùng trong phòng lab trên loopback.
