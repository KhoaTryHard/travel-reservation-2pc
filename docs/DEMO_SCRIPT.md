# Bảo vệ 2PC trong 14 phút

Mở sẵn [sơ đồ](ARCHITECTURE.md), [bảng phân vai](../README.md#module) và các hàm ở cuối trang. Mục tiêu là dùng cùng một giao dịch để giải thích được phiếu bầu, quyết định và ACK.

## Chuẩn bị trước giờ

Từ thư mục gốc, chạy PowerShell với thư mục dữ liệu mới cho mỗi lần diễn tập.

```powershell
$run = Get-Date -Format yyyyMMdd-HHmmss
py -3.12 run_dashboard.py --data-dir "data/$run" --log-dir "logs/$run"
```

Mở http://127.0.0.1:8080 trong cửa sổ riêng tư mới để tránh yêu cầu đã lưu từ buổi trước. Kiểm tra ba node đang chạy, tồn DEFAULT 5/5. Chỉ một người thao tác. Không chạy thêm `run_demo.py`. Giữ nguyên dashboard và DB giữa các lần sập. Cuối buổi dùng Ctrl+C ở terminal để dừng cụm.

## Trình tự và kết quả mong đợi

### 00–02 · Khoa mở bài

“Nếu đã trừ vé nhưng khách sạn hết phòng, hệ thống xử lý thế nào?” Chỉ vào ba DB trên sơ đồ. Đi theo đường web → API → Coordinator → hai RM. Giải thích một combo cần hai phiếu YES. Mời Khánh đặt thử và đọc mã giao dịch.

### 02–05 · Khánh đặt và gửi lại

1. Chọn **Mã mới**, giữ hai ô DEFAULT, nhấn **Đặt combo**. Đọc tx, COMMITTED, ACK 2/2 và tồn 4/4.
2. Tải lại trang, nhấn **Gửi lại**. So sánh tx và tồn với lần đầu. Token đặt chỗ được lưu cùng payload để thử lại khi mất phản hồi.
3. Chọn **Mã mới**, Hotel **MISSING**, đặt lại. Mở giao dịch ABORTED, chỉ ra tồn 4/4 và khóa đã nhả. Đổi Hotel về DEFAULT. Mời Hữu giải thích nếu cả hai đã đồng ý mà Coordinator biến mất.

### 05–08 · Hữu chứng minh khóa bền

Chọn Coordinator, `after_votes`, `crash`, **Kích hoạt một lần**. Dùng **Mã mới** đặt DEFAULT/DEFAULT. Chỉ vào hai RM còn PREPARED và khóa, tồn vẫn 4/4. Client chưa biết kết quả. Đợi Coordinator dừng rồi bấm **Khởi động lại** trên đúng thẻ này. Nhấn **Kiểm tra** khi node đã chạy. Đối chiếu ABORTED, ACK 2/2 và khóa đã nhả. Hỏi Khoa điều gì thay đổi nếu quyết định đã ghi xuống đĩa.

### 08–11 · Khoa phục hồi quyết định

Lặp lại với Coordinator, `after_decision`, `crash`, **Kích hoạt một lần** và **Mã mới**. Trước khi restart, chỉ ra client cũng mất phản hồi như ca trước. **Khởi động lại** Coordinator cùng DB. Đợi COMMITTED và ACK 2/2, tồn 3/3. **Gửi lại** cùng token, xác nhận tx giữ nguyên và tồn vẫn 3/3. Mở `deliver_decision` để chỉ chỗ bỏ qua RM đã xác nhận.

### 11–13 · Khánh chạy tải

Nhập 10 booking, 4 worker rồi nhấn **Chạy tải**. Đợi có đủ 10 kết quả. Với tồn đầu 3/3, gọi số COMMITTED là k. Kiểm tra k ≤ 3, tồn cuối mỗi bên bằng 3 − k và không còn khóa sau khi hoàn tất. Nếu còn yêu cầu chưa rõ kết quả, kiểm tra từng tx trước khi kết luận.

### 13–14 · Cả nhóm kết luận

Khánh nhắc lại cách xử lý mất phản hồi. Hữu nêu khả năng bị chặn khi RM đang PREPARED. Khoa chốt bằng hai mốc sập và giới hạn của mô hình một Coordinator trên máy cục bộ.

**Phương án dự phòng.** Nếu web mất kết nối, kiểm tra Coordinator bằng `py -3.12 client.py snapshot` và RM bằng cùng lệnh thêm `--url http://127.0.0.1:8001` hoặc `8002` thay cho `8001`. Khi cần gửi lại, dùng `py -3.12 client.py book --token MA_DA_LUU` với đúng mã và thêm `--hotel MISSING` nếu yêu cầu cũ dùng MISSING. Nếu cần diễn tập độc lập, chạy `py -3.12 demo_team.py --base-port 19200 --port 19280`. Demo này dùng cụm riêng.

## Mã nguồn và câu hỏi phản biện

### Khoa · W01–W04

Mở [begin_transaction, end_transaction, decision](../travel2pc/coordinator/service.py), [abort_undecided, deliver_decision](../travel2pc/coordinator/recovery.py) và [DashboardAPI](../travel2pc/dashboard/api.py). Đối chiếu [test crash và mất ACK](../tests/test_system.py) với [test API](../tests/test_dashboard_api.py).

1. **Vì sao phải ghi trước khi gửi commit?** Để khi khởi động lại, Coordinator tiếp tục đúng quyết định mà một RM có thể đã thi hành.
2. **Hai YES đã đủ kết luận thành công chưa?** Chưa. Nếu sập trước bản ghi quyết định thì khi khởi động lại, PREPARING chuyển thành ABORTED.
3. **ACK 1/2 nghĩa là gì?** Một RM đã xác nhận. RM còn lại có thể đã xử lý nhưng mất phản hồi.
4. **Nếu prepare timeout?** Coordinator tính NO, ghi ABORTED rồi gửi abort cho cả hai.
5. **Vì sao cần mutex?** Tránh end, abort và phục hồi đua nhau xử lý quyết định. Đổi lại, RPC chậm có thể làm giao dịch khác phải chờ.

### Hữu · W05–W08

Mở [prepare, _finalize](../travel2pc/resources/participant.py), [can_reserve, consume, release](../travel2pc/resources/inventory.py), [db](../travel2pc/shared/database.py) và [ProcessManager.control](../travel2pc/lifecycle/manager.py). Đối chiếu [test vòng đời](../tests/test_lifecycle.py) và [demo SV2](../demo_sv2.py).

1. **YES cam kết gì?** RM đã lưu PREPARED và khóa, đủ điều kiện thi hành commit sau này.
2. **Vì sao restart vẫn có khóa?** Khóa là dòng trong SQLite. Khởi động lại dùng đúng tệp dữ liệu.
3. **Hai commit có trừ hai lần?** RM kiểm tra trạng thái cuối trước khi cập nhật. Trừ tồn, đổi trạng thái và nhả khóa cùng một giao dịch cục bộ.
4. **Nếu abort tới trước prepare?** Dấu ABORTED chặn prepare muộn tạo khóa mới.
5. **RM tự hủy sau timeout được không?** Sau YES, Coordinator có thể đã ghi COMMITTED nên RM phải chờ quyết định.

### Khánh · W09–W11

Mở [sendBooking, onRetry](../web/js/booking.js), [reconcile](../web/js/load.js), [book](../travel2pc/client/booking.py) và [FaultInjector.trigger](../travel2pc/chaos/faults.py). Đối chiếu [test CLI](../tests/test_client.py) và [kịch bản Chrome](../tests/browser_check.py).

1. **Token phiên khác mã yêu cầu thế nào?** Token phiên dùng khi gọi API thay đổi trạng thái. Mã yêu cầu nhận diện lần đặt để retry.
2. **Đổi Hotel khi retry được không?** Cùng token phải cùng payload. Yêu cầu khác dùng mã mới.
3. **Mất phản hồi có nghĩa là ABORTED?** Chưa thể kết luận. Kiểm tra hoặc gửi lại đúng yêu cầu đã lưu.
4. **Vì sao tải 10 không nhất thiết đặt được 10?** Số combo thành công bị chặn bởi tồn nhỏ hơn giữa hai RM. So mức giảm từng bên với số commit.
5. **Node mất kết nối thì tồn bằng 0?** Dữ liệu có thể cũ hoặc chưa có. Chờ snapshot mới trước khi đối chiếu.
