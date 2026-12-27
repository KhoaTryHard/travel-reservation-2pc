# Bảo vệ 2PC trong 14 phút

Mở sẵn [sơ đồ](ARCHITECTURE.md), [bảng phân vai](../README.md#module) và các hàm ở cuối trang. Mục tiêu là dùng cùng một giao dịch để giải thích được phiếu bầu, quyết định và ACK.

## Chuẩn bị trước giờ

Từ thư mục gốc, chạy lệnh sau trong PowerShell cho mỗi lần diễn tập. Nếu đang có lượt cũ, nhấn Ctrl+C và đợi trả về dấu nhắc trước khi chạy lại.

```powershell
py -3.12 run_dashboard.py --fresh
```

Mở http://127.0.0.1:8080. Kiểm tra ba node đang chạy, tồn DEFAULT 5/5, không có khóa và danh sách giao dịch trống. Chỉ một người thao tác. Giữ nguyên dashboard và DB giữa các lần sập. Dùng **Chạy** trên thẻ node để phục hồi. Chỉ dùng `--fresh` khi bắt đầu lượt mới. Cuối buổi nhấn Ctrl+C ở terminal để dừng cụm. Đường dẫn DB và log của từng lượt được in khi khởi động.

## Trình tự và kết quả mong đợi

### 00–01 · Khoa giới thiệu TP Monitor

“Nếu khách sạn hết phòng, làm sao tránh mất vé máy bay?” Chỉ vào hai DB nghiệp vụ và DB nhật ký trên sơ đồ. Giải thích một token nhận một tx. Chạy ví dụ `begin → abort → status` trong [README](../README.md) ở terminal thứ hai để minh họa hủy chủ động. Tồn vẫn là 5/5.

### 01–02 · Khoa thực hiện hai pha

Chọn **Mã mới**, để DEFAULT/DEFAULT và **Đặt combo**. Mở tx, chỉ vào PREPARING, hai bản ghi PREPARED trong lịch sử RM, quyết định COMMITTED và ACK 2/2. Tồn 5/5 → 4/4. Mở `end_transaction`, chỉ dòng ghi quyết định trước `deliver`. Nhắc rằng ACK là xác nhận đã thực hiện, phiếu YES thể hiện RM sẵn sàng.

### 02–03 · Hữu minh họa rollback

Chọn **Mã mới**, Hotel **MISSING**, đặt combo. Airline có thể giữ chỗ tạm, Hotel bỏ phiếu NO. Mở tx ABORTED, chỉ lịch sử Airline từ PREPARED sang ABORTED, khóa đã nhả và tồn 4/4. Đổi Hotel về DEFAULT.

### 03–05 · Hữu phục hồi Hotel

Chọn Hotel, `after_prepare`, `crash`, nhấn **Kích hoạt một lần**. Dùng **Mã mới** đặt DEFAULT/DEFAULT. Hotel vừa lưu khóa thì sập trước khi trả phiếu. Coordinator ghi ABORTED, thiếu ACK của Hotel. Chờ Hotel báo đã thoát, bấm **Chạy** trên thẻ Hotel. Kiểm tra ACK 2/2, không còn khóa và tồn 4/4.

Mở `Participant.recover` để giải thích hai đường hoàn tất có thể chạy đồng thời. RM hỏi `status` khi còn PREPARED và Coordinator phát lại quyết định. Không suy ra đường nào chạy trước từ riêng màn hình ACK.

### 05–06 · Khánh chứng minh retry an toàn

Dùng **Mã mới** đặt combo DEFAULT/DEFAULT thành công, ghi lại tx và tồn 3/3. Tải lại trang, nhấn **Gửi lại**. So sánh tx và tồn với lần đầu. Giải thích token đặt chỗ khác token phiên web. Cùng token với payload khác sẽ bị từ chối.

### 06–08 · Khánh mô phỏng timeout

Chọn Hotel, `before_prepare`, `delay`, nhập **3 giây**, nhấn **Kích hoạt một lần**, đặt combo bằng **Mã mới**. RPC hết hạn sau 2 giây. Đợi qua giây thứ 3, kiểm tra ABORTED, ACK 2/2, không có khóa mới và tồn 3/3. Bản ghi ABORTED chặn prepare đến muộn.

### 08–10 · Khoa cho thấy vì sao 2PC có thể bị chặn

Chọn Coordinator, `after_votes`, `crash`, nhấn **Kích hoạt một lần** và đặt DEFAULT/DEFAULT bằng **Mã mới**. Sau khi Coordinator dừng, chỉ vào hai RM còn PREPARED và khóa. Cả hai đã bỏ phiếu YES nhưng chưa thể tự cam kết. Bấm **Chạy** trên thẻ Coordinator, giữ nguyên DB. Chờ node chạy, bấm **Kiểm tra** và đối chiếu ABORTED, ACK 2/2, không còn khóa và tồn 3/3.

### 10–12 · Khoa đối chiếu với thời điểm sau quyết định

Lặp lại với Coordinator, `after_decision`, `crash` và một token mới. Client cũng mất phản hồi. Sau khi khởi động lại, kiểm tra COMMITTED, ACK 2/2 và tồn 2/2. Mở `end_transaction`, chỉ dòng ghi quyết định nằm giữa hai điểm lỗi. Đây là lý do hai ca có kết quả khác nhau.

### 12–14 · Khánh chạy tải và cả nhóm kết luận

Nhập 10 booking, 4 worker, nhấn **Chạy tải**. Chờ đủ 10 kết quả. Khi còn 2 vé và 2 phòng, kỳ vọng 2 COMMITTED và 8 ABORTED. Kiểm tra tồn về 0/0 và không còn khóa. Nếu còn giao dịch chưa rõ kết quả, tra từng tx trước khi kết luận. Client gửi đồng thời, Coordinator tuần tự hóa việc xử lý hai pha.

**Phương án dự phòng.** Nếu web mất kết nối, kiểm tra Coordinator bằng `py -3.12 client.py snapshot` và RM bằng cùng lệnh thêm `--url http://127.0.0.1:8001` hoặc `8002` thay cho `8001`. Khi cần gửi lại, dùng `py -3.12 client.py book --token MA_DA_LUU` với đúng mã và thêm `--hotel MISSING` nếu yêu cầu cũ dùng MISSING. Nếu cần diễn tập độc lập, chạy `py -3.12 demo_team.py --base-port 19200 --port 19280`. Demo này dùng cụm riêng.

## Mã nguồn và câu hỏi phản biện

### Khoa

Mở [begin_transaction, end_transaction, decision](../travel2pc/coordinator/service.py), [abort_undecided, deliver_decision](../travel2pc/coordinator/recovery.py) và [DashboardAPI](../travel2pc/dashboard/api.py). Đối chiếu [test crash và mất ACK](../tests/test_system.py) với [test API](../tests/test_dashboard_api.py).

1. **Vì sao phải ghi trước khi gửi commit?** Để khi khởi động lại, Coordinator tiếp tục đúng quyết định mà một RM có thể đã thi hành.
2. **Hai YES đã đủ kết luận thành công chưa?** Chưa. Nếu sập trước bản ghi quyết định thì khi khởi động lại, PREPARING chuyển thành ABORTED.
3. **ACK 1/2 nghĩa là gì?** Một RM đã xác nhận. RM còn lại có thể đã xử lý nhưng mất phản hồi.
4. **Nếu prepare timeout?** Coordinator tính NO, ghi ABORTED rồi gửi abort cho cả hai.
5. **Vì sao cần mutex?** Tránh end, abort và phục hồi đua nhau xử lý quyết định. Đổi lại, RPC chậm có thể làm giao dịch khác phải chờ.

### Hữu

Mở [prepare, recover, _finalize](../travel2pc/resources/participant.py), [can_reserve, consume, release](../travel2pc/resources/inventory.py), [db](../travel2pc/shared/database.py) và [ProcessManager.control](../travel2pc/lifecycle/manager.py). Đối chiếu [test phục hồi](../tests/test_rm_recovery.py), [test vòng đời](../tests/test_lifecycle.py) và [demo nhóm](../demo_team.py) với tùy chọn `--participant-only`.

1. **YES cam kết gì?** RM đã lưu PREPARED và khóa, đủ điều kiện thi hành commit sau này.
2. **Vì sao restart vẫn có khóa?** Khóa là dòng trong SQLite. Khởi động lại dùng đúng tệp dữ liệu.
3. **Hai commit có trừ hai lần?** RM kiểm tra trạng thái cuối trước khi cập nhật. Trừ tồn, đổi trạng thái và nhả khóa cùng một giao dịch cục bộ.
4. **Nếu abort tới trước prepare?** Dấu ABORTED chặn prepare muộn tạo khóa mới.
5. **RM tự hủy sau timeout được không?** Sau YES, Coordinator có thể đã ghi COMMITTED nên RM phải chờ quyết định.

### Khánh

Mở [sendBooking, onRetry](../web/js/booking.js), [reconcile](../web/js/load.js), [book](../travel2pc/client/booking.py) và [FaultInjector.trigger](../travel2pc/chaos/faults.py). Đối chiếu [test CLI](../tests/test_client.py) và [kịch bản Chrome](../tests/browser_check.py).

1. **Token phiên khác mã yêu cầu thế nào?** Token phiên dùng khi gọi API thay đổi trạng thái. Mã yêu cầu nhận diện lần đặt để retry.
2. **Đổi Hotel khi retry được không?** Cùng token phải cùng payload. Yêu cầu khác dùng mã mới.
3. **Mất phản hồi có nghĩa là ABORTED?** Chưa thể kết luận. Kiểm tra hoặc gửi lại đúng yêu cầu đã lưu.
4. **Vì sao tải 10 không nhất thiết đặt được 10?** Số combo thành công bị chặn bởi tồn nhỏ hơn giữa hai RM. So mức giảm từng bên với số commit.
5. **Node mất kết nối thì tồn bằng 0?** Dữ liệu có thể cũ hoặc chưa có. Chờ snapshot mới trước khi đối chiếu.
