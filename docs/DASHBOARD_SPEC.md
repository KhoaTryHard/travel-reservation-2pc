# API của bảng điều khiển 2PC

[Chạy chương trình](../README.md) · [Kiến trúc](ARCHITECTURE.md) · [Tám kịch bản thực nghiệm](DEMO_SCRIPT.md)

## Kết nối

`python run_dashboard.py` phục vụ giao diện và API trên http://127.0.0.1:8080. Ba dịch vụ chạy trong ba tiến trình riêng. Dashboard khởi động Airline, Hotel rồi Coordinator, trừ khi dùng `--no-autostart`. Có thể đổi cổng bằng `--port` và `--base-port`, đổi thư mục bằng `--data-dir` và `--log-dir`.

[Máy chủ HTTP](../travel2pc/dashboard/http_server.py) chỉ chấp nhận Host localhost hoặc 127.0.0.1 kèm đúng cổng. Origin nếu có phải khớp. POST cần một header `X-Session-Token` từ phiên hiện tại, một Content-Length, nội dung là đối tượng JSON tối đa 64 KiB. Mã phiên thay đổi khi khởi động lại bảng điều khiển. Khi gửi lại một yêu cầu đặt chỗ, máy khách phải giữ nguyên mã yêu cầu.

## API web

| Phương thức và đường dẫn | Dữ liệu và kết quả |
|---|---|
| GET `/api/session` | Lấy `session_token` cho POST và `data_id` để chọn bản lưu theo thư mục DB. |
| GET `/api/overview` | Trạng thái kết nối, tiến trình, dữ liệu mới nhất của từng dịch vụ và `data_id`. Tab đang mở tự tải lại khi đổi thư mục DB. |
| GET `/api/transactions/{tx}` | Chi tiết một giao dịch, trạng thái từng RM, khóa và sự kiện. |
| POST `/api/bookings` | `token`, `airline`, `hotel`. Thực hiện begin và end với cùng hạn chờ 30 giây. |
| POST `/api/services/{name}/{action}` | Gửi `{}`. Tên dịch vụ là `coordinator`, `airline` hoặc `hotel`. Lệnh là `start`, `stop` hoặc `restart`. |
| POST `/api/faults` | `service`, `point`, `mode` và `seconds` (0–30, mặc định 3). Chọn `crash` hoặc `delay`. Xem [các điểm lỗi](../travel2pc/shared/config.py). |
| POST `/api/load` | `count` từ 1–50, `workers` từ 1–8, mặc định 10 và 4. HTTP 202 trả `run_id`. Chỉ một đợt chạy tại một thời điểm. |
| GET `/api/load/{run_id}` | `running` hoặc `complete`, số đã xử lý và kết quả từng yêu cầu. Lưu tối đa 20 đợt gần nhất trong bộ nhớ. |

## Đối chiếu kết quả

- Mỗi mã giao dịch `tx` đại diện cho một lần đặt vé và phòng. Khi trả về `COMMITTED` hoặc `ABORTED`, Coordinator đã có quyết định cuối. `complete=true` nghĩa là cả hai RM đã xác nhận. HTTP 200 vẫn có thể đi cùng ABORTED.
- Khi mất phản hồi hoặc nhận `outcome_unknown=true`, tra cứu theo `tx` hoặc gửi lại đúng mã yêu cầu và nội dung cũ. HTTP 409 `token_conflict` báo đã dùng mã cho nội dung khác. Chỉ dùng mã mới cho yêu cầu mới.
- Nếu `stale=true`, kiểm tra thời điểm đọc thành công cuối cùng. Khi một dịch vụ mất kết nối, số lượng hiển thị có thể là dữ liệu của lần đọc trước.
- Sau khi chạy tải, đợi đủ ACK và kiểm tra khóa đã nhả. Mức giảm số vé và phòng phải bằng tổng số giao dịch `COMMITTED` kể từ lúc bắt đầu tải, kể cả các lần đặt riêng ngoài đợt tải.
- [ProcessManager](../travel2pc/lifecycle/manager.py) chỉ điều khiển tiến trình do nó tạo. Cổng bận khi tự khởi động khiến dashboard thoát và dọn các dịch vụ đã khởi động. Cổng bận khi bấm **Chạy** trả HTTP 409. Ctrl+C dừng các tiến trình con, giữ lại DB. Nếu dashboard bị đóng đột ngột, các tiến trình con nhận tín hiệu kết thúc đường ống (EOF) và tự thoát. Khi một dịch vụ gặp sự cố, hãy chạy lại với cùng cơ sở dữ liệu để kiểm tra phục hồi.

## RPC nội bộ

Các dịch vụ gửi JSON bằng POST qua HTTP. Đọc trường `error` trong phản hồi, kể cả khi HTTP 200. Client gọi `begin`, `end`, `abort` và `status` trên Coordinator. Coordinator gọi `prepare`, `commit` và `abort` trên RM. RM khởi động lại có thể hỏi `status` của Coordinator. Các dịch vụ hỗ trợ `health`, `snapshot` và `fault` (khi bật `--enable-chaos`). Các dịch vụ chỉ lắng nghe trên máy cục bộ.

## Thao tác từ dòng lệnh

Mở PowerShell thứ hai khi bảng điều khiển đang chạy ở các cổng mặc định. Ví dụ sau tạo một giao dịch, chủ động hủy rồi đọc kết quả. Muốn hoàn tất đặt chỗ, tạo giao dịch mới và dùng `end` thay cho `abort`.

```powershell
$tx = (py -3.12 client.py begin --token "lab-$([guid]::NewGuid())" | ConvertFrom-Json).tx
py -3.12 client.py abort --tx $tx
py -3.12 client.py status --tx $tx
```

Để kiểm tra việc gửi lại yêu cầu, chạy hai lệnh đầu với cùng mã. Lệnh thứ ba dùng mã mới để kiểm tra trường hợp Hotel từ chối.

```powershell
python client.py book --token booking-001
python client.py book --token booking-001
python client.py book --token booking-002 --hotel MISSING
python client.py load --count 10 --workers 4 2> load-requests.json
python client.py snapshot
python client.py snapshot --url http://127.0.0.1:8001
```

- `begin` và `book` cần `--token` dài 1–128 ký tự. Nếu mất phản hồi, giữ lại mã, nội dung và mã giao dịch (nếu có). Muốn đặt mới sau khi giao dịch đã hủy, dùng mã khác.
- `load` nhận 1–50 yêu cầu và 1–8 luồng. Máy khách in danh sách yêu cầu ra `stderr` trước khi gọi RPC. Lệnh trên lưu danh sách vào `load-requests.json`. Kết quả từng yêu cầu được ghi vào `stdout`.
- Mã thoát 0 nghĩa là không có lỗi RPC, kể cả khi giao dịch bị hủy hợp lệ. Mã 1 báo lỗi RPC, mã 2 báo sai tham số.
- Với `--base-port N`, Coordinator dùng cổng N, Airline dùng N+1 và Hotel dùng N+2. Nếu chạy riêng `server.py participant`, truyền `--coordinator` với đúng địa chỉ của Coordinator.
