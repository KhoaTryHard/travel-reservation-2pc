# Tám kịch bản kiểm tra giao dịch 2PC

[Chạy chương trình](../README.md) · [Sơ đồ giao dịch](ARCHITECTURE.md) · [API](DASHBOARD_SPEC.md)

## Chuẩn bị

Từ thư mục gốc, chạy `python run_dashboard.py --fresh` và mở http://127.0.0.1:8080. Kiểm tra cả ba dịch vụ đều đang chạy, còn 5 vé và 5 phòng, chưa có giao dịch hoặc khóa nào.

Chạy lần lượt tám kịch bản trên cùng bộ dữ liệu. Chọn **Mã mới** trước mỗi lần đặt mới. Khi thử gửi lại, giữ nguyên mã và nội dung. Đợi đủ hai xác nhận và kiểm tra số lượng trước khi chuyển bước. Các số liệu dưới đây giả định không có yêu cầu khác xen vào.

## 1. Đặt vé và phòng thành công

Giữ Airline và Hotel ở `DEFAULT`, bấm **Đặt combo** rồi mở giao dịch vừa tạo.

**Kết quả mong đợi** — Cả hai dịch vụ ghi `PREPARED` trước khi nhận lệnh `commit`. Coordinator ghi `COMMITTED`, nhận `ACK 2/2`. Còn **4 vé, 4 phòng**.

## 2. Khách sạn từ chối

Đổi Hotel thành `MISSING` và đặt lại với mã mới. Xem lịch sử của Airline, sau đó đổi Hotel về `DEFAULT` cho các bước tiếp theo.

**Kết quả mong đợi** — Airline đã giữ vé nhưng Hotel trả lời NO vì không có loại phòng này. Coordinator ghi `ABORTED`, Airline nhả khóa. Vẫn còn **4 vé, 4 phòng**.

## 3. Hotel dừng sau khi giữ phòng

Chọn Hotel, điểm lỗi `after_prepare`, kiểu `crash`, bấm **Kích hoạt một lần** rồi đặt chỗ. Khi Hotel đã thoát, bấm **Chạy** trên thẻ Hotel.

**Kết quả mong đợi** — Hotel lưu khóa nhưng dừng trước khi trả phiếu. Coordinator quyết định hủy và còn thiếu xác nhận của Hotel. Khi chạy lại, Hotel đọc dữ liệu đã lưu và hoàn tất lệnh hủy. Giao dịch đạt `ABORTED`, `ACK 2/2`, không còn khóa. Vẫn còn **4 vé, 4 phòng**.

## 4. Gửi lại yêu cầu sau khi tải lại trang

Đặt thành công một lần, ghi lại mã giao dịch và số lượng còn lại. Tải lại trang rồi bấm **Gửi lại**.

**Kết quả mong đợi** — Cả hai lần trả về cùng mã giao dịch. Hệ thống chỉ trừ một lần, còn **3 vé, 3 phòng**. Mã yêu cầu nhận diện lần đặt chỗ, còn mã phiên dùng để xác thực thao tác trên giao diện.

## 5. Hotel trả lời quá hạn

Chọn Hotel, `before_prepare`, `delay` và nhập 3 giây. Bấm **Kích hoạt một lần**, đặt chỗ và đợi qua giây thứ ba.

**Kết quả mong đợi** — Coordinator chỉ chờ 2 giây nên quyết định hủy. Nếu lệnh `abort` tới trước khi Hotel xử lý `prepare`, bản ghi `ABORTED` ngăn lệnh đến muộn tạo lại khóa. Vẫn còn **3 vé, 3 phòng**.

## 6. Coordinator dừng trước khi ghi quyết định

Chọn Coordinator, `after_votes` và `crash`. Kích hoạt lỗi rồi đặt chỗ. Quan sát khóa của cả hai RM trước khi bấm **Chạy** trên thẻ Coordinator. Khi dịch vụ chạy lại, bấm **Kiểm tra**.

**Kết quả mong đợi** — Cả hai RM đã đồng ý nhưng phải giữ khóa ở `PREPARED`. Coordinator đọc được `PREPARING` khi khởi động lại nên ghi `ABORTED` và gửi lệnh hủy. Hai RM nhả khóa. Vẫn còn **3 vé, 3 phòng**.

## 7. Coordinator dừng sau khi ghi quyết định

Thực hiện lại bước 6 với điểm lỗi `after_decision` và mã yêu cầu mới. Giữ nguyên cơ sở dữ liệu khi khởi động lại.

**Kết quả mong đợi** — Máy khách cũng mất phản hồi như ở bước 6, nhưng lần này Coordinator đã lưu `COMMITTED`. Sau khi chạy lại, Coordinator gửi quyết định cho các bên chưa xác nhận. Khi đủ `ACK 2/2`, còn **2 vé, 2 phòng**.

## 8. Nhiều yêu cầu cùng đặt chỗ

Nhập 10 yêu cầu với 4 luồng xử lý, bấm **Chạy tải** và đợi đủ 10 kết quả. Nếu có kết quả chưa xác định, tra cứu bằng mã yêu cầu trước khi đối chiếu.

**Kết quả mong đợi** — Với hai chỗ còn lại ở mỗi bên, có 2 giao dịch `COMMITTED` và 8 giao dịch `ABORTED`. Còn **0 vé, 0 phòng**, không còn khóa.

## Kiểm tra bằng dòng lệnh

Khi giao diện mất kết nối, có thể đọc trạng thái từng dịch vụ từ cửa sổ dòng lệnh thứ hai. Các lệnh sau dùng cổng mặc định.

```powershell
python client.py snapshot
python client.py snapshot --url http://127.0.0.1:8001
python client.py snapshot --url http://127.0.0.1:8002
```

Để đọc cách xử lý sự cố trong mã nguồn, xem [quyết định của Coordinator](../travel2pc/coordinator/service.py), [gửi lại khi thiếu ACK](../travel2pc/coordinator/recovery.py) và [khôi phục chỗ đang giữ](../travel2pc/resources/participant.py). Nhấn Ctrl+C tại cửa sổ chạy bảng điều khiển khi kết thúc.
