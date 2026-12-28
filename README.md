# Track B – Đặt vé máy bay và phòng khách sạn bằng 2PC

Một lần đặt gồm một vé máy bay và một phòng khách sạn. Nếu khách sạn từ chối, hệ thống phải hủy cả giao dịch để khách không mất vé. Nhóm dùng giao thức cam kết hai pha (Two-Phase Commit, 2PC) để hai dịch vụ thực hiện cùng một quyết định dù mỗi bên có cơ sở dữ liệu riêng.

## Chạy chương trình

Cần Python 3.10 trở lên. Ứng dụng chỉ dùng thư viện chuẩn. Tại thư mục gốc, chạy lệnh sau và mở [bảng điều khiển](http://127.0.0.1:8080).

```powershell
python run_dashboard.py --fresh
```

Trên Windows có thể thay `python` bằng `py -3.12`. Mỗi lần dùng `--fresh` (hoặc `--reset`), chương trình tạo một thư mục dữ liệu mới với 5 vé và 5 phòng. Các lượt trước vẫn được giữ lại.

1. Chọn **Mã mới**, giữ `DEFAULT` ở cả hai ô và bấm **Đặt combo**. Khi giao dịch đạt `COMMITTED` và `ACK 2/2`, cả hai bên còn 4 chỗ.
2. Bấm **Gửi lại**. Mã giao dịch và số chỗ còn lại phải giữ nguyên.
3. Chọn **Mã mới**, đổi Hotel thành `MISSING` rồi đặt. Giao dịch chuyển sang `ABORTED`. Sau khi cả hai bên xác nhận, mỗi bên vẫn còn 4 chỗ và không còn khóa.

Xem [tám kịch bản thực nghiệm](docs/DEMO_SCRIPT.md) để kiểm tra thêm lỗi tiến trình, mất phản hồi và tải đồng thời. Bắt đầu một lượt mới trước khi chạy đủ tám kịch bản.

### Dừng và chạy lại

- **Khôi phục một dịch vụ** bằng nút **Chạy** trên thẻ dịch vụ đó. Giữ nguyên dữ liệu để kiểm tra việc phục hồi giao dịch.
- **Dừng cả cụm** bằng Ctrl+C. Đợi chương trình thoát trước khi chạy lại. Muốn mở lại một lượt `--fresh`, truyền `--data-dir` và `--log-dir` với hai đường dẫn đã in lúc khởi động, bỏ `--fresh`. Lệnh `python run_dashboard.py` dùng thư mục mặc định `data/`.
- **Đổi cổng** nếu cổng mặc định đang bận. Ví dụ, `python run_dashboard.py --fresh --port 19380 --base-port 19300` dùng cổng 19380 cho giao diện và 19300–19302 cho ba dịch vụ.

<a id="module"></a>
## Phân công nhóm

| Thành viên | Phần phụ trách | Mã nguồn |
|---|---|---|
| Nguyễn Đăng Khoa (SV1) | Điều phối giao dịch, lưu quyết định, gửi lại lệnh khi thiếu xác nhận | [Coordinator](travel2pc/coordinator/service.py), [phục hồi](travel2pc/coordinator/recovery.py), [SQLite](travel2pc/shared/database.py) |
| Trần Lê Quang Hữu (SV2) | Quản lý vé và phòng, giữ chỗ, khóa tài nguyên, khôi phục dịch vụ | [Participant](travel2pc/resources/participant.py), [tồn kho](travel2pc/resources/inventory.py), [tiến trình](travel2pc/lifecycle/manager.py) |
| Dương Quốc Khánh (SV3) | Máy khách RPC, gửi lại yêu cầu, chạy tải, mô phỏng lỗi và giao diện | [CLI](travel2pc/client/cli.py), [đặt chỗ](travel2pc/client/booking.py), [mô phỏng lỗi](travel2pc/chaos/faults.py), [giao diện](web/js/) |

## Cách xử lý giao dịch

Bộ điều phối giao dịch (TP Monitor, gọi là Coordinator trong mã nguồn) chạy ở cổng 8000. Hai bộ quản lý tài nguyên (RM) là Airline ở cổng 8001 và Hotel ở cổng 8002. Mỗi tiến trình có một cơ sở dữ liệu SQLite riêng và dùng nhật ký ghi trước (WAL).

1. **Bắt đầu** — `begin` (BEGIN_TRANSACTION) gắn mã yêu cầu `token` với nội dung đặt chỗ và mã giao dịch `tx`. Gửi lại cùng mã và nội dung sẽ trả về cùng `tx`.
2. **Bỏ phiếu** — `end` (END_TRANSACTION) chuyển giao dịch sang `PREPARING` và gửi `prepare` cho hai RM. Mỗi RM lưu `PREPARED` và khóa tài nguyên trước khi trả lời YES.
3. **Quyết định** — Coordinator chỉ ghi `COMMITTED` khi nhận hai phiếu YES. Nếu có phiếu NO hoặc hết thời gian chờ, Coordinator ghi `ABORTED`. Sau khi lưu quyết định, Coordinator mới gửi `commit` hoặc `abort`. Mỗi RM nhả khóa và chỉ trừ số lượng khi xác nhận đặt thành công.
4. **Xác nhận** — `ACK 2/2` nghĩa là Coordinator đã nhận xác nhận từ cả hai RM. Khi thiếu ACK, Coordinator gửi lại quyết định. RM nhận cùng quyết định nhiều lần chỉ trừ số lượng một lần.

Máy khách cũng có thể gọi `abort` (ABORT_TRANSACTION) để hủy trước khi có quyết định cuối. Mất kết nối chưa cho biết giao dịch thành công hay thất bại. Hãy tra cứu hoặc gửi lại đúng yêu cầu cũ.

[Sơ đồ kiến trúc và năm luồng giao dịch](docs/ARCHITECTURE.md) · [API và cách đọc kết quả](docs/DASHBOARD_SPEC.md)

## Kiểm thử

Dừng bảng điều khiển trước khi dùng cổng mặc định cho chương trình minh họa. Hai lệnh đầu dùng cơ sở dữ liệu tạm và tự dừng cụm sau khi chạy.

```powershell
python demo_team.py
python demo_team.py --participant-only
python -m unittest discover -s tests -v
```

Để kiểm thử giao diện trên máy đã cài Chrome, chạy riêng hai lệnh sau.

```powershell
python -m pip install -r requirements-test.txt
python tests/browser_check.py --browser chrome
```

## Giới hạn

Ba dịch vụ chạy trên cùng máy. Máy khách có thể gửi nhiều yêu cầu đồng thời nhưng Coordinator dùng khóa loại trừ (mutex) để lần lượt xử lý `end`, `abort` và phục hồi. RM đã bỏ phiếu YES có thể phải chờ nếu mất liên lạc với Coordinator. Mô hình giả định dữ liệu trên đĩa còn nguyên và kết nối sẽ được khôi phục.

## Tài liệu tham khảo

- Bài giảng môn học, Lecture 01 trang 12 (TP Monitor), Lecture 05 trang 4–7, 14, 29–33 (WAL, khóa, 2PC và phục hồi), Lecture 11 trang 20, 42 (tính lũy đẳng).
- Tanenbaum & Van Steen, *Distributed Systems: Principles and Paradigms*, ấn bản 2, mục 1.3.2 và 8.5.
