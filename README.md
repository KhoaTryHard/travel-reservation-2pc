# HTPT — Đặt chuyến du lịch với Two-Phase Commit

Bản học thuật Track B: mỗi giao dịch đặt một chỗ máy bay và một phòng khách sạn. Coordinator và hai Resource Manager chạy trong ba tiến trình, có ba SQLite DB riêng. Dashboard tiếng Việt điều khiển và quan sát hệ thống qua RPC thật. Runtime dùng Python 3.10+ và thư viện chuẩn.

[Sơ đồ hệ thống và 4 luồng 2PC](docs/ARCHITECTURE.md) · [Kịch bản bảo vệ 14 phút và 15 câu hỏi](docs/DEMO_SCRIPT.md)

<a id="module"></a>
## Mở mã nguồn theo vai trò

| Thành viên | Phần trình bày | Điểm bắt đầu đọc |
|---|---|---|
| Nguyễn Đăng Khoa · W01–W04 | Điều phối, quyết định, API và tích hợp | [Coordinator](travel2pc/coordinator/service.py) → [Recovery](travel2pc/coordinator/recovery.py) · [DashboardAPI](travel2pc/dashboard/api.py) |
| Trần Lê Quang Hữu · W05–W08 | Hai RM, tồn kho, khóa, SQLite và tiến trình | [Participant](travel2pc/resources/participant.py) → [Inventory](travel2pc/resources/inventory.py) · [ProcessManager](travel2pc/lifecycle/manager.py) |
| Dương Quốc Khánh · W09–W11 | CLI, web, mô phỏng lỗi và đóng gói | [Booking](travel2pc/client/booking.py) · [Web](web/js/booking.js) · [FaultInjector](travel2pc/chaos/faults.py) · [Release](tools/package_release.py) |

```text
travel2pc/
  coordinator/   service.py, recovery.py
  resources/     participant.py, inventory.py
  lifecycle/     manager.py
  dashboard/     api.py, http_server.py, load.py
  client/        cli.py, booking.py
  chaos/         faults.py
  shared/        config.py, contracts.py, database.py, rpc.py
web/
  app.js         khởi tạo, gắn sự kiện và cập nhật màn hình
  js/            state, dom, api, booking, services, transactions, load
```

**Đối chiếu với báo cáo cũ.** Khi đọc import nội bộ, đổi `coordinator.py`, `participant.py` và `lifecycle.py` sang ba tệp tương ứng trong bảng trên. `dashboard_api.py` tách thành [dashboard/](travel2pc/dashboard/), `common.py` tách thành [shared/](travel2pc/shared/). Dùng import đầy đủ như `from travel2pc.coordinator.service import Coordinator`. `server.py` và `client.py` vẫn là điểm chạy lệnh. `web/app.js` nạp [các ES module](web/js/) qua HTTP.

## Chạy dashboard

```powershell
python run_dashboard.py
```

Mở http://127.0.0.1:8080. Dashboard tự chạy Airline, Hotel, Coordinator; Ctrl+C dừng các child sở hữu và giữ DB. Nếu dùng Python Launcher, thay `python` bằng `py -3`.

```powershell
python run_dashboard.py --port 18080 --base-port 18200 --data-dir data-demo --log-dir logs-demo
```

`--base-port` đặt cổng Coordinator; Airline và Hotel dùng +1/+2. `--no-autostart` mở web trước rồi khởi động từng node. Cổng bận trả lỗi, không dừng chương trình ngoài. Không chạy `run_demo.py` cùng cụm; script cũ này dừng toàn bộ cụm khi một child chết.

## CLI và retry an toàn

```powershell
python client.py book --token booking-001
python client.py book --token booking-001
python client.py book --token booking-002 --hotel MISSING
python client.py load --count 10 --workers 4 2> load-requests.json
python client.py snapshot
python client.py snapshot --url http://127.0.0.1:8001
```

`book` và `begin` bắt buộc `--token` (1–128 ký tự). Cùng token/payload trả cùng tx, không trừ tồn lần hai. Cùng token khác payload bị từ chối. Khi mất phản hồi, JSON lỗi giữ token, payload, tx nếu đã biết và `outcome_unknown`; retry đúng yêu cầu cũ, không đổi token. Một yêu cầu đã ABORTED muốn đặt mới phải dùng token mới.

Load giới hạn 1–50 yêu cầu/1–8 worker. Danh sách token/payload được xuất ra stderr **trước RPC**; stdout là mảng kết quả đủ từng yêu cầu, kể cả khi có lỗi. Lưu stderr như ví dụ để tra cứu/retry riêng. Exit code: 0 nếu không có lỗi RPC (ABORTED là quyết định hợp lệ), 1 nếu có lỗi RPC, 2 nếu tham số CLI sai.

## Demo có kiểm chứng

```powershell
python demo_sv2.py
python demo_team.py
```

Hai demo mặc định dùng DB/log tạm sạch, tự dọn các child; không sửa `data/` của dashboard. Chạy khi cổng 8000–8002/8080 trống, hoặc truyền `--base-port 19200 --port 19280`. `--data-dir` tùy chọn giữ DB để đối chiếu. Script chỉ in PASS sau khi kiểm tra tx, ACK, tồn/khóa; lỗi trả exit code khác 0.

## Kịch bản bảo vệ trên web

1. DB mới có tồn 5/5. Đặt combo: COMMITTED, ACK 2/2, tồn 4/4.
2. Reload và Gửi lại: cùng tx, tồn giữ 4/4.
3. Hotel MISSING với token mới: ABORTED, tồn không giảm, khóa được giải phóng.
4. Coordinator `after_votes`/crash: client chưa xác định, hai RM giữ PREPARED. Restart cùng DB: ABORTED.
5. Coordinator `after_decision`/crash: restart phát lại COMMIT, đủ ACK, trừ tồn đúng một lần.
6. Hotel `after_prepare`/crash hoặc `after_commit`/crash: restart cùng DB để hoàn tất abort hoặc nhận lại ACK.
7. Hotel `before_prepare`/delay 3 giây: RPC timeout 2 giây; tombstone ABORTED chặn prepare đến muộn.
8. Load 10/4: số commit không vượt tồn; tồn giảm khớp số giao dịch commit.

Không reset/xóa DB giữa crash và recovery. Trước buổi demo sạch, dừng dịch vụ và dùng `--data-dir` mới hoặc lưu trữ thư mục cũ.

## Hợp đồng RPC và API

RPC nghiệp vụ là JSON-over-HTTP: POST `/action`, HTTP 200 với kết quả hoặc `{"error":"..."}`. Đây không phải JSON-RPC 2.0 hoặc REST đầy đủ. Hàm `rpc()` kiểm tra lỗi trong body.

| Nơi nhận | Action | Đầu vào |
|---|---|---|
| Coordinator | begin | token, airline, hotel |
| Coordinator | end / abort / status | tx |
| Participant | prepare | tx, resource |
| Participant | commit / abort / status | tx |
| Cả hai | health / snapshot | {} |
| Cả hai | fault | point, mode, seconds; cần `--enable-chaos` |

`begin/end/abort` tương ứng BEGIN_TRANSACTION/END_TRANSACTION/ABORT_TRANSACTION. `prepare` là VOTE_REQUEST; vote true/false là VOTE_COMMIT/VOTE_ABORT; `commit/abort` là GLOBAL_COMMIT/GLOBAL_ABORT.

API dashboard có GET `/api/session`, `/api/overview`, `/api/transactions/{tx}`, `/api/load/{run_id}`; POST `/api/bookings`, `/api/faults`, `/api/load`, `/api/services/{name}/{action}`. POST cần `X-Session-Token` lấy từ session. Overview trả `url` cấu hình thật của từng node. Xem [đặc tả](docs/DASHBOARD_SPEC.md).

`run_dashboard_api.py` chỉ chạy API với các RPC server đã khởi động riêng; không sở hữu chúng. `run_dashboard.py` là entry chính có đầy đủ UI/lifecycle.

## Tính đúng đắn và giới hạn

- Coordinator ghi quyết định bằng local transaction trước khi gửi pha 2. Quyết định cuối không bị đổi ngược.
- RM ghi PREPARED, reservation và khóa cùng local transaction trước vote YES; COMMIT trừ tồn, đổi trạng thái và giải phóng khóa nguyên tử; replay không trừ thêm.
- ABORT tạo tombstone kể cả chưa thấy PREPARE. PREPARED không tự hết hạn.
- SQLite WAL với `synchronous=FULL` đảm nhiệm nhật ký vật lý; `events` là nhật ký logic. Mỗi thay đổi trạng thái/ACK dùng local transaction, không phải một transaction SQLite chung cho toàn bộ giao dịch phân tán.
- `state=COMMITTED` là quyết định bền vững; `complete=true` xác nhận đủ hai ACK. Snapshot các node không phải distributed snapshot nhất quán.
- Recovery coordinator chạy mỗi 0,5 giây, phát lại cho bên thiếu ACK. RM restart giữ khóa và chờ replay; chưa có participant-query/peer termination.
- Client gửi đồng thời, nhưng coordinator tuần tự hóa end/abort/recovery bằng mutex. Khóa độc quyền theo resource từ chối ngay khi xung đột.
- Ba tiến trình trên một máy, loopback; một coordinator, không HA. Giả định crash/recovery, đĩa không mất/hỏng và cuối cùng liên lạc lại được. Không có lịch bay, ngày ở hoặc thanh toán ngân hàng; chống trùng được minh họa bằng đặt chỗ/trừ tồn.
- Trên Windows, lifecycle dùng Python executable thực cùng phiên bản với interpreter đã chọn để quản lý đúng PID, tránh venv launcher. Runtime server không cần package ngoài.

## Kiểm thử và đóng gói

```powershell
python -m unittest discover -s tests -v
python -m pip install -r requirements-test.txt
python tests/browser_check.py --browser chrome --out browser_evidence/chrome
python tests/browser_check.py --browser msedge --out browser_evidence/edge
python tools/package_release.py --verify
```

Browser test cần Playwright; runtime ứng dụng không cần. CI chạy Ubuntu/Windows, Python 3.10/3.13 và Chromium. [Hồ sơ nghiệm thu](docs/ACCEPTANCE.md) liên kết log/ảnh của phiên bản được kiểm chứng. ZIP nằm trong `output/`, lấy từ commit hiện tại, không chứa DB/log demo hoặc PDF bài giảng chưa tracked.

## Phân công và tài liệu

| Vai trò | Module | Hồ sơ |
|---|---|---|
| SV1 — Nguyễn Đăng Khoa | Coordinator/API, tích hợp, báo cáo | [Khoa](docs/KHOA_HANDOFF.md) |
| SV2 — Trần Lê Quang Hữu | RM, persistence, lifecycle | [Hữu](docs/HUU_HANDOFF.md) |
| SV3 — Dương Quốc Khánh | CLI, dashboard, chaos/demo, browser | [Khánh](docs/KHANH_HANDOFF.md) |

[Kế hoạch W01–W11](docs/plan.md), [quy trình GitHub](docs/GITHUB_WORKFLOW.md), [báo cáo Word](docs/Bao_cao_HTPT_2PC_Ke_hoach_14_ngay.docx).

## Nguồn môn học

Đề Track B là chuẩn phạm vi: hai RM Airline/Hotel. Lect01 trang PDF 12: TP Monitor; Lect05 trang 4–7, 14, 29–33: ACID, primitives, khóa, WAL, 2PC/recovery; Lect11 trang 16, 20, 24, 42: giao dịch qua dịch vụ và idempotency. Giáo trình Tanenbaum & Van Steen, *Distributed Systems: Principles and Paradigms*, 2nd ed., §1.3.2 và §8.5.1. Lab ba participant trong Lect05 hoặc lab REST/OpenAPI/JWT trong Lect11 là bài riêng, không tự động mở rộng đề B.
