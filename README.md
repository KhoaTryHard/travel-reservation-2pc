# Track B · Đặt vé máy bay và phòng khách sạn bằng 2PC

Mỗi yêu cầu đặt một vé Airline và một phòng Hotel. TP Monitor điều phối để cả hai cùng xác nhận hoặc cùng hủy. Hai RM có DB riêng. DB thứ ba lưu quyết định và ACK của Coordinator.

<a id="module"></a>
## Đối chiếu yêu cầu với mã nguồn

| Phụ trách | Yêu cầu Track B | Mở khi trình bày |
|---|---|---|
| Nguyễn Đăng Khoa · SV1 | TP Monitor, BEGIN / END / ABORT_TRANSACTION, hai pha, ghi quyết định và phát lại | [Coordinator](travel2pc/coordinator/service.py) · [Recovery](travel2pc/coordinator/recovery.py) · [SQLite WAL](travel2pc/shared/database.py) |
| Trần Lê Quang Hữu · SV2 | Airline và Hotel, khóa độc quyền, ghi tạm, rollback và hỏi quyết định sau crash | [Participant](travel2pc/resources/participant.py) · [Inventory](travel2pc/resources/inventory.py) · [Vòng đời](travel2pc/lifecycle/manager.py) |
| Dương Quốc Khánh · SV3 | RPC client, đặt đồng thời, retry cùng token và mô phỏng lỗi | [CLI](travel2pc/client/cli.py) · [Booking](travel2pc/client/booking.py) · [Chaos](travel2pc/chaos/faults.py) · [Web](web/js/) |

## Chạy lab

Cần Python 3.10 trở lên. Trong thư mục gốc, chạy một lệnh rồi mở [dashboard](http://127.0.0.1:8080).

```powershell
py -3.12 run_dashboard.py
```

Có thể thay `py -3.12` bằng `python`. Ba node tự khởi động trên cổng 8000–8002. Dashboard dùng cổng 8080. Lệnh trên dùng lại dữ liệu trong `data/`.

### Bắt đầu lượt demo mới

Dừng lượt đang chạy bằng **Ctrl+C**, đợi PowerShell hiện lại dấu nhắc rồi chạy lệnh sau cho mỗi lượt.

```powershell
py -3.12 run_dashboard.py --fresh
```

- `--fresh` (cũng có thể viết `--reset`) tạo ba DB mới, tồn 5 vé và 5 phòng, không có giao dịch hay khóa. Mỗi lượt có thư mục riêng trong `data/` và `logs/`. Terminal in đường dẫn để mở lại khi cần. Nếu chỉ định `--data-dir` hoặc `--log-dir` kèm `--fresh`, thư mục đó là thư mục cha.
- **Phục hồi trong cùng lượt** bằng nút **Chạy** trên thẻ node. Nếu đã tắt cả dashboard, dùng `--data-dir` và `--log-dir` với đúng hai đường dẫn đã in, bỏ `--fresh`. Các bản lưu trình duyệt được tách theo thư mục DB.
- Khi tự khởi động, dashboard kiểm tra cả ba cổng trước khi chạy dịch vụ. Nếu cổng bận, dashboard báo lỗi và thoát để tránh ghép hai lượt khác nhau. Không tự dừng tiến trình ngoài. Muốn chạy song song, dùng `py -3.12 run_dashboard.py --fresh --base-port 19300 --port 19380` và mở http://127.0.0.1:19380.

**Thử ngay trên DB mới.** Chọn **Mã mới**, để hai ô DEFAULT rồi **Đặt combo**. Mở giao dịch và kiểm tra COMMITTED, ACK 2/2, tồn 5/5 → 4/4. **Gửi lại** phải giữ nguyên mã giao dịch và tồn. Chọn **Mã mới**, đổi Hotel thành MISSING để kiểm tra ABORTED và không còn khóa.

[Diễn tập 14 phút và 15 câu hỏi](docs/DEMO_SCRIPT.md) · [Sơ đồ hệ thống và năm luồng 2PC](docs/ARCHITECTURE.md)

## Kiến trúc

```mermaid
flowchart LR
    Web["Dashboard · 8080"] --> C["TP Monitor · 8000"]
    CLI["RPC Client"] --> C
    C --> D[(Quyết định và ACK)]
    C -->|2PC| A["Airline · 8001"]
    C -->|2PC| H["Hotel · 8002"]
    A --> V[(Vé)]
    H --> P[(Phòng)]
```

## Đọc một giao dịch

1. **BEGIN_TRANSACTION** — `begin` ghi ACTIVE và trả tx. Cùng token và payload trả cùng tx. Đổi payload với token cũ bị từ chối.
2. **END_TRANSACTION, pha 1** — `end` ghi PREPARING (START_2PC), gửi `prepare` (VOTE_REQUEST) cho cả hai RM. RM ghi PREPARED và khóa trước khi trả YES (VOTE_COMMIT). Hết chỗ, thiếu tài nguyên hoặc xung đột khóa dẫn đến NO (VOTE_ABORT).
3. **Pha 2** — chỉ hai YES mới dẫn đến GLOBAL_COMMIT. NO hoặc timeout dẫn đến GLOBAL_ABORT. Coordinator ghi quyết định bền vững trước khi gửi `commit` hoặc `abort`. Mỗi RM cập nhật trạng thái, nhả khóa và chỉ trừ tồn khi commit. ACK 2/2 xác nhận cả hai đã hoàn tất.
4. **ABORT_TRANSACTION** — gọi `abort` trên Coordinator để hủy giao dịch chưa có quyết định. Lệnh lặp không đảo ngược quyết định cuối.

SQLite dùng WAL và `synchronous=FULL` trên từng node. `events` ghi lịch sử logic. Khi khởi động lại, Coordinator hủy ACTIVE/PREPARING và phát lại quyết định còn thiếu ACK. RM còn PREPARED hỏi `status` của Coordinator, giữ khóa khi chưa có câu trả lời cuối. Hai đường phục hồi dùng chung thao tác idempotent.

## Tám kịch bản trình diễn

Mỗi lần đặt mới dùng **Mã mới**. Riêng khi thử lại, giữ nguyên token và dữ liệu. Bảng mô tả kết quả mong đợi khi chạy tuần tự trên DB mới, không có yêu cầu khác.

| Ca | Người trình bày | Thao tác trên dashboard | Kết quả sau khi đủ ACK | Tồn vé/phòng |
|---|---|---|---|---|
| 1 | Khoa | Đặt DEFAULT/DEFAULT | COMMITTED | 4/4 |
| 2 | Hữu | Chọn Hotel MISSING | ABORTED, nhả khóa | 4/4 |
| 3 | Hữu | Hotel `after_prepare`, crash, đặt rồi khởi động lại | ABORTED, phục hồi khóa tạm rồi nhả khóa | 4/4 |
| 4 | Khánh | Đặt mới, tải lại trang và gửi lại cùng token | Cùng tx, trừ tồn một lần | 3/3 |
| 5 | Khánh | Hotel `before_prepare`, delay 3 giây | Timeout, ABORTED, không tạo lại khóa | 3/3 |
| 6 | Khoa | Coordinator `after_votes`, crash rồi restart | Hai RM giữ khóa trước restart, sau đó ABORTED | 3/3 |
| 7 | Khoa | Coordinator `after_decision`, crash rồi restart | Phát lại COMMITTED | 2/2 |
| 8 | Khánh | Chạy tải 10 booking, 4 worker | 2 COMMITTED, 8 ABORTED | 0/0 |

## Demo tự động và kiểm thử

Chạy từng lệnh ở thư mục gốc. Demo dùng DB tạm, tự dừng cụm sau khi kiểm tra. Dừng dashboard trước khi dùng cổng mặc định hoặc thêm `--base-port 19300 --port 19380`.

```powershell
python demo_team.py
python demo_team.py --participant-only
python -m unittest discover -s tests -v
```

Demo nhóm kiểm tra đặt chỗ, retry, restart, crash Hotel, timeout và tải 3/2. Chế độ `--participant-only` kiểm tra đặt chỗ, retry và restart Hotel. Các ca sập Coordinator được kiểm tra trong [test hệ thống](tests/test_system.py). [Test phục hồi RM](tests/test_rm_recovery.py) kiểm chứng truy vấn quyết định khi không có lệnh phát lại.

Để kiểm thử giao diện với Chrome đã cài, chạy `python -m pip install -r requirements-test.txt` rồi `python tests/browser_check.py --browser chrome`. Chạy ứng dụng chỉ cần thư viện chuẩn Python.

<details>
<summary>CLI, cấu hình và tài liệu kỹ thuật</summary>

Để thử riêng ba primitive, mở PowerShell thứ hai khi dashboard đang chạy. Thay `abort` bằng `end` với token mới nếu muốn hoàn tất giao dịch.

```powershell
$tx = (py -3.12 client.py begin --token "lab-$([guid]::NewGuid())" | ConvertFrom-Json).tx
py -3.12 client.py abort --tx $tx
py -3.12 client.py status --tx $tx
```

### CLI và retry an toàn

```powershell
python client.py book --token booking-001
python client.py book --token booking-001
python client.py book --token booking-002 --hotel MISSING
python client.py load --count 10 --workers 4 2> load-requests.json
python client.py snapshot
python client.py snapshot --url http://127.0.0.1:8001
```

`book` và `begin` bắt buộc `--token` (1–128 ký tự). Cùng token/payload trả cùng tx, không trừ tồn lần hai. Cùng token khác payload bị từ chối. Khi mất phản hồi, JSON lỗi giữ token, payload, tx nếu đã biết và `outcome_unknown`. Retry đúng yêu cầu cũ, không đổi token. Một yêu cầu đã ABORTED muốn đặt mới phải dùng token mới.

Load giới hạn 1–50 yêu cầu/1–8 worker. Danh sách token/payload được xuất ra stderr **trước RPC**. stdout là mảng kết quả đủ từng yêu cầu, kể cả khi có lỗi. Lưu stderr như ví dụ để tra cứu/retry riêng. Mã thoát là 0 nếu không có lỗi RPC (ABORTED là quyết định hợp lệ), 1 nếu có lỗi RPC, 2 nếu tham số CLI sai.

Mặc định RPC dùng JSON qua HTTP POST trên loopback. Khi đổi cổng, `--base-port` đặt Coordinator, Airline và Hotel dùng +1 và +2. Dashboard truyền URL tương ứng cho hai RM. Nếu chạy `server.py participant` riêng, truyền `--coordinator http://127.0.0.1:8000` với đúng cổng cụm. `--enable-chaos` cho phép đặt lỗi một lần.

[Đặc tả API](docs/DASHBOARD_SPEC.md) · [Kiểm thử Chrome](tests/browser_check.py)

**Đối chiếu báo cáo.** Lệnh `python demo_sv2.py` được thay bằng `python demo_team.py --participant-only`. Các hàm kiểm tra trong `demo_checks.py` đã gộp vào [demo nhóm](demo_team.py). `common.py` chuyển vào [shared](travel2pc/shared/), `dashboard_api.py` chuyển vào [dashboard](travel2pc/dashboard/). Dùng bảng phân công trên để tìm các module Coordinator, Participant và vòng đời.

</details>

## Giới hạn và nguồn môn học

Client gửi đồng thời, Coordinator tuần tự hóa end, abort và recovery bằng mutex. 2PC có thể bị chặn khi Coordinator mất liên lạc. Các snapshot được đọc riêng ở từng node. Lab giả định đĩa còn nguyên, ba tiến trình chạy trên cùng máy và kết nối sẽ phục hồi. Không mô phỏng thanh toán ngân hàng.

Lecture 01 trang 12 (TP Monitor), Lecture 05 trang 4–7, 14, 29–33 (WAL, khóa, 2PC và phục hồi), Lecture 11 trang 20, 42 (idempotency). Tanenbaum & Van Steen, *Distributed Systems: Principles and Paradigms*, ấn bản 2, mục 1.3.2 và mục 8.5.
