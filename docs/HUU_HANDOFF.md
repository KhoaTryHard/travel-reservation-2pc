# Bàn giao phần của Hữu (SV2) — Resource Manager, Dữ liệu/Khóa, Lifecycle & Vận hành

> Bản module hiện tại · [Sơ đồ 2PC](ARCHITECTURE.md) · [Phân vai và hỏi đáp](DEMO_SCRIPT.md) · [Đối chiếu đường dẫn](../README.md#module). Các mốc bàn giao bên dưới ghi nhận từng phiên bản.

**Học phần:** Hệ thống Phân tán (INT1405) — Học viện Công nghệ Bưu chính Viễn thông (PTIT)
**Đề tài (Track B):** Hệ thống Đặt chỗ Du lịch Phân tán với Two-Phase Commit (2PC)
**Sinh viên 2 (SV2):** **Trần Lê Quang Hữu** (MSSV: `N23DCCN024`, GitHub: `@codebangcontim`, trước đây `@n23dccn024-commits`)
**Nhánh tích hợp:** `develop` (đã merge qua [PR #38](https://github.com/KhoaTryHard/travel-reservation-2pc/pull/38), [PR #40](https://github.com/KhoaTryHard/travel-reservation-2pc/pull/40), [PR #43](https://github.com/KhoaTryHard/travel-reservation-2pc/pull/43))
**Phạm vi công việc:** `W05` (#12), `W06a` (#13), `W06b` (#14), `W06c` (#15), `W07a` (#16), `W07b` (#17), `W08` (#18)

---

## Cập nhật phiên hoàn thiện (21/12/2026 & lượt rà soát 24/12/2026)

- **Lifecycle Windows & Shutdown an toàn ([lifecycle/manager.py](../travel2pc/lifecycle/manager.py)):**
  - `server_python()` tự phân giải Python executable thực cùng phiên bản trên Windows, tránh giữ nhầm PID của venv redirector launcher.
  - `stop()` / `restart()` chờ tiến trình con thoát và cổng mạng thực sự được giải phóng; nếu cổng vẫn kẹt sau `stop_timeout` trả `409 port_busy`.
  - `close_all()` đặt cờ `_closing`, ngắt sớm mọi vòng chờ `_start()` đang chạy dở với `503 manager_closed`, từ chối `start` mới sau khi đã đóng, và tổng hợp lỗi dọn dẹp qua `503 cleanup_failed` thay vì bỏ qua.
  - `_log_tail()` chỉ đọc phần log phát sinh sau vị trí `offset` của lần khởi động hiện tại, tránh dòng `WinError 10048` / `Address already in use` cũ trong file log làm nhận diện sai lỗi mới thành `409 port_busy`.
  - `ProcessManager.__init__()` kiểm tra chặt danh sách cổng (nguyên dương `1..65535`, không trùng lặp giữa 3 node).
- **Kiểm tra đầu vào tại Participant ([resources/participant.py](../travel2pc/resources/participant.py)):**
  - `prepare` kiểm tra chặt `resource` là chuỗi không rỗng độ dài `1..128` (khớp với `coordinator.py` và [docs/DASHBOARD_SPEC.md](DASHBOARD_SPEC.md)), ngăn việc tạo nhầm bản ghi `resource = NULL` (tombstone giả) khi nhận RPC trực tiếp không hợp lệ.
- **Demo & Kiểm thử:**
  - `demo_sv2.py` mặc định chạy trên thư mục DB/log tạm sạch (`htpt-verified-demo-*`); truyền `--data-dir` nếu cần giữ lại DB. Không dùng script demo để ghi đè DB của Dashboard đang chạy.
  - Kết quả nghiệm thu tổng hợp của cả nhóm xem tại [ACCEPTANCE.md](ACCEPTANCE.md).

---

## 1. Khởi chạy Nhanh & Kiểm thử (Quick Start)

### 1.1. Chạy bản demo có kiểm chứng phần SV2 (`demo_sv2.py`)
Từ thư mục gốc của kho mã nguồn (`travel-reservation-2pc`):
```powershell
python demo_sv2.py
```

Kịch bản [demo_sv2.py](../demo_sv2.py) (gọi [demo_checks.py](../demo_checks.py)) tự động khởi chạy 3 tiến trình thật qua [lifecycle/manager.py](../travel2pc/lifecycle/manager.py) trên thư mục DB/log tạm sạch (tránh ảnh hưởng `data/` của Dashboard; dùng `--base-port` nếu cổng `8000–8002` đang bận, hoặc `--data-dir` nếu muốn giữ lại DB):
- **Coordinator:** mặc định `127.0.0.1:8000` (`coordinator.db`)
- **Airline RM:** mặc định `127.0.0.1:8001` (`airline.db`)
- **Hotel RM:** mặc định `127.0.0.1:8002` (`hotel.db`)

### 1.2. Chạy bộ kiểm thử Lifecycle, Recovery & RM ([tests/test_lifecycle.py](../tests/test_lifecycle.py))
```powershell
python -m unittest discover -s tests -p "test_lifecycle.py" -v
```

### 1.3. Chạy toàn bộ bộ kiểm thử của dự án
```powershell
python -m unittest discover -s tests -v
```

---

## 2. Kiến trúc Module của SV2 & Phân công Nhóm

```mermaid
flowchart TD
    Client["Client / Web Dashboard (SV3 Khánh)"] -->|HTTP REST / Session Token| API["DashboardAPI (SV1 Khoa)"]
    API -->|begin / end / status / fault| Coord["Coordinator :8000 (SV1 Khoa)"]
    Coord -->|Pha 1: prepare| Airline["Airline RM :8001 (SV2 Hữu)"]
    Coord -->|Pha 1: prepare| Hotel["Hotel RM :8002 (SV2 Hữu)"]
    Coord -->|Pha 2: commit / abort| Airline
    Coord -->|Pha 2: commit / abort| Hotel

    API -->|snapshot / control| PM["ProcessManager (SV2 Hữu)"]
    PM -.->|start / stop / restart / poll| Coord
    PM -.->|start / stop / restart / poll| Airline
    PM -.->|start / stop / restart / poll| Hotel
```

- **SV1 (Nguyễn Đăng Khoa — `@KhoaTryHard`):** Coordinator 2PC ([coordinator/service.py](../travel2pc/coordinator/service.py)), Dashboard Backend API & HTTP boundary ([dashboard/api.py](../travel2pc/dashboard/api.py), [run_dashboard_api.py](../run_dashboard_api.py)), điều phối tích hợp và báo cáo.
- **SV2 (Trần Lê Quang Hữu — `@codebangcontim`):**
  - **Resource Managers ([resources/participant.py](../travel2pc/resources/participant.py), [shared/database.py](../travel2pc/shared/database.py)):** Quản lý dữ liệu SQLite WAL cho `airline` và `hotel`, khóa giao dịch (`locks`), bản ghi tạm ứng (`PREPARED`), idempotent commit/abort, tombstone chống gói tin `PREPARE` đến muộn.
  - **Process Manager ([lifecycle/manager.py](../travel2pc/lifecycle/manager.py)):** Quản lý vòng đời tiến trình con (`start`, `stop`, `restart`, `snapshot`, `close_all`) theo giao thức `LifecycleManager` trong [docs/DASHBOARD_SPEC.md](DASHBOARD_SPEC.md).
- **SV3 (Dương Quốc Khánh — `@Khanh0338`):** Giao diện Web Dashboard tiếng Việt, CLI/chaos injector, kiểm thử trình duyệt và đóng gói bản demo.

---

## 3. Thiết kế Cơ sở Dữ liệu, Khóa Giao dịch & Phục hồi (`W05`, `W07a`, `W08`)

### 3.1. Sơ đồ Cơ sở Dữ liệu SQLite tại Participant ([resources/participant.py](../travel2pc/resources/participant.py))

Mỗi Resource Manager (`airline` và `hotel`) sử dụng một tệp SQLite độc lập ở chế độ **WAL (`PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;`)** với `BEGIN IMMEDIATE` gồm 4 bảng:

| Bảng | Cột & Ràng buộc chính | Vai trò trong 2PC |
|---|---|---|
| `inventory` | `resource TEXT PRIMARY KEY`, `available INTEGER CHECK(available >= 0)` | Lưu tồn kho thực tế (mặc định `DEFAULT = 5`). **Chỉ trừ 1 khi nhận quyết định `COMMIT`**; không bao giờ âm (`available >= 0`). |
| `locks` | `resource TEXT PRIMARY KEY`, `tx TEXT UNIQUE` | Khóa độc quyền trên từng `resource` trong pha `PREPARE`. Ngăn hai giao dịch đồng thời giữ cùng một tài nguyên. |
| `reservations` | `tx TEXT PRIMARY KEY`, `resource TEXT`, `state TEXT` | Lưu trạng thái giao dịch tại RM: `PREPARED`, `COMMITTED`, hoặc `ABORTED`. Khi ghi tombstone cho giao dịch chưa từng `PREPARE`, cột `resource` mang giá trị `NULL` và `state = 'ABORTED'`. |
| `events` | `seq INTEGER PRIMARY KEY`, `tx TEXT`, `state TEXT`, `at TEXT DEFAULT CURRENT_TIMESTAMP` | Nhật ký sự kiện bền vững theo thứ tự thời gian cục bộ phục vụ đối chiếu trên Dashboard. |

### 3.2. Quy tắc Đối chiếu Tồn kho, Khóa và Trạng thái Giao dịch (`W05`)
1. **Pha 1 (`prepare`):**
   - Kiểm tra hợp lệ `tx` và `resource` (chuỗi không rỗng, tối đa 128 ký tự).
   - Nếu `tx` đã tồn tại trong `reservations`:
     - Nếu `old['resource']` khác `None` và khác `resource` gửi lên → từ chối (`ValueError('tx reused with different resource')`).
     - Trả `vote = True` nếu `state IN ('PREPARED', 'COMMITTED')` (idempotent).
     - Trả `vote = False` nếu `state == 'ABORTED'` (bao gồm cả trường hợp **tombstone** do Coordinator đã hủy vì timeout trước khi gói tin `PREPARE` đến).
   - Nếu `tx` mới: Kiểm tra `locks` trên `resource` trống và `inventory.available > 0`. Nếu thỏa mãn, ghi nguyên tử vào `locks` và `reservations(tx, resource, 'PREPARED')` trong cùng một giao dịch SQLite (`with db(self.path) as c:`). **Chưa trừ `inventory.available` ở pha 1.**
2. **Pha 2 (`commit` / `abort`):**
   - **`commit(tx)`:**
     - Nếu `state == 'COMMITTED'`: trả kết quả thành công ngay lập tức (**idempotent commit** — tuyệt đối không trừ `inventory.available` lần thứ hai khi Coordinator phát lại lệnh `COMMIT` do mất ACK).
     - Nếu `state == 'ABORTED'`: từ chối (`ValueError('Conflicting final decision')`) — không bao giờ đảo quyết định.
     - Nếu `state == 'PREPARED'`: cập nhật `UPDATE inventory SET available = available - 1`, chuyển `reservations.state = 'COMMITTED'`, và xóa bản ghi trong `locks`.
   - **`abort(tx)`:**
     - Nếu `state == 'ABORTED'`: trả kết quả ngay (idempotent).
     - Nếu `state == 'COMMITTED'`: từ chối (`ValueError('Conflicting final decision')`).
     - Nếu `state == 'PREPARED'`: chuyển `reservations.state = 'ABORTED'`, xóa bản ghi trong `locks`, giữ nguyên `inventory.available`.
     - Nếu `tx` chưa có trong `reservations`: chèn bản ghi **tombstone** `(tx, NULL, 'ABORTED')` để chặn mọi gói tin `PREPARE` đến muộn không thể hồi sinh khóa.
3. **Cách UI/API đọc dữ liệu:**
   - Số chỗ hiển thị trên thẻ node lấy từ `inventory.available` qua RPC `snapshot`, kèm danh sách khóa đang giữ trong `locks` (`PREPARED`).
   - Ngay cả khi `available > 0`, một yêu cầu đặt chỗ mới vẫn sẽ trả `VOTE_NO` nếu tài nguyên `DEFAULT` đang bị giữ bởi một khóa trong bảng `locks`.

---

## 4. Thiết kế ProcessManager & Quy tắc Vận hành An toàn (`W06a`, `W06b`, `W06c`, `W08`)

[lifecycle/manager.py](../travel2pc/lifecycle/manager.py) hiện thực lớp `ProcessManager` tuân thủ đầy đủ giao thức `LifecycleManager` trong [shared/contracts.py](../travel2pc/shared/contracts.py):

| Thuộc tính / Phương thức | Chi tiết kỹ thuật |
|---|---|
| **Bản đồ dịch vụ cố định (`SERVICES`)** | `coordinator` (`127.0.0.1:8000`, `data/coordinator.db`), `airline` (`127.0.0.1:8001`, `data/airline.db`), `hotel` (`127.0.0.1:8002`, `data/hotel.db`). Kiểm tra cổng hợp lệ (`1..65535`, không trùng nhau). Không nhận đường dẫn thực thi, shell hay tham số dòng lệnh từ trình duyệt. |
| **Phân giải Interpreter (`server_python`)** | Trên Windows tự phân giải về Python executable gốc (`sys._base_executable`) đúng phiên bản được chọn để `Popen` nắm PID tiến trình server thật thay vì PID của venv redirector launcher. |
| **`snapshot()`** | Đọc trạng thái phi chặn (non-blocking) cho `/api/overview`. Tự động gọi `proc.poll()` để phát hiện tiến trình con tự thoát (ví dụ chaos hook `os._exit(86)`) và chuyển `state` sang `'failed'` kèm mã thoát, không tự động khởi động lại để người vận hành quan sát sự cố. |
| **`control(name, action)`** | Hỗ trợ `start`, `stop`, `restart` cho 3 dịch vụ cố định. Dịch vụ hoặc hành động lạ bị từ chối với `LifecycleError(404, 'not_found', ...)`. Tuần tự hóa thao tác trên từng node bằng khóa riêng `_control_locks[name]`. Sau khi `close_all()` chạy, mọi lệnh khác `stop` bị từ chối với `503 manager_closed`. |
| **Quyền sở hữu & Cổng bận (`409 port_busy`)** | Chỉ điều khiển hoặc dừng tiến trình con do chính `ProcessManager` sinh ra qua `subprocess.Popen(..., shell=False)`. Khi `start`, nếu cổng đã có tiến trình ngoài lắng nghe (`_port_busy`), trả ngay `LifecycleError(409, 'port_busy', ...)` và không nhận quyền sở hữu hay tắt tiến trình ngoài. Khi đọc đuôi log sau lỗi khởi động, chỉ đọc phần ghi từ `log_offset` hiện tại để tránh log cũ gây nhận nhầm `409 port_busy`. |
| **Bảo toàn DB, Log riêng & Giải phóng cổng** | `restart` và `start` luôn dùng lại đúng tệp SQLite hiện có trong `data/`. Đầu ra `stdout`/`stderr` của từng tiến trình con được ghi trực tiếp vào `logs/<name>.log`, tránh đầy pipe. `_stop()` đóng handle log và chờ cổng mạng thực sự được giải phóng trước khi trả về. |
| **Dọn dẹp an toàn (`close_all`)** | Khi tắt Dashboard (`Ctrl+C` / `finally`), `close_all()` đặt `_closing = True` để ngắt sớm tiến trình đang `starting`, dừng toàn bộ child sở hữu (chờ `terminate()` tối đa `5s` trước khi `kill()`), giữ nguyên tệp `.db`, và báo `503 cleanup_failed` nếu bất kỳ node nào dọn dẹp lỗi. |

### Hướng dẫn Vận hành & Xử lý Sự cố (`W08`)
1. **Xử lý lỗi cổng bận (`409 port_busy`):**
   - Nếu cổng `8000`, `8001`, hoặc `8002` đang bị một tiến trình cũ bên ngoài chiếm giữ, Dashboard sẽ báo lỗi `port_busy` (`409`).
   - Cách xử lý: Đóng terminal đang chạy tiến trình cũ hoặc truyền cổng tùy chỉnh qua tham số `--base-port` (Coordinator; Airline = +1, Hotel = +2) khi khởi chạy Dashboard.
2. **Xem nhật ký tiến trình (`logs/`):**
   - Nhật ký chi tiết của từng node nằm tại `logs/coordinator.log`, `logs/airline.log`, `logs/hotel.log`.
3. **Chuẩn bị dữ liệu sạch trước buổi Demo & Quy tắc khi Demo Crash/Recovery:**
   - **Trước buổi demo:** Khi toàn bộ dịch vụ đã dừng (`stopped`), có thể đổi tên/xóa thư mục `data/` (hoặc dùng thư mục `--data-dir` mới) để khởi tạo lại tồn kho mặc định `DEFAULT = 5` cho cả Airline và Hotel.
   - **Trong lúc demo kịch bản Crash / Recovery:** **Tuyệt đối không xóa hay reset thư mục `data/`** giữa lúc node sập và lúc bấm `Start` / `Restart`. Việc giữ nguyên tệp `.db` giúp chứng minh khóa `PREPARED` sống sót qua sự cố sập nguồn và Coordinator phát lại (replay) quyết định `COMMIT`/`ABORT` chính xác sau khi khởi động lại.

---

## 5. Bằng chứng Kiểm thử & Đối chiếu Tiêu chí Nghiệm thu (`#12` – `#18`)

### 5.1. Danh sách 18 bài kiểm thử tự động trong [tests/test_lifecycle.py](../tests/test_lifecycle.py)

| STT | Tên bài kiểm thử (`LifecycleTests`) | Issue đối chiếu | Kết quả | Nội dung kiểm chứng thực tế |
|---|---|---|---|---|
| 1 | `test_start_is_idempotent_and_stop_is_harmless` | `#13`, `#14` | PASS | `start` lặp lại trả cùng PID, không nhân đôi tiến trình; `stop` khi đã dừng là thao tác an toàn. |
| 2 | `test_restart_keeps_the_same_database` | `#13`, `#18` | PASS | Đặt chỗ trừ tồn kho `5 -> 4`, gọi `restart` sinh PID mới nhưng giữ nguyên tệp DB và tồn kho `4`. |
| 3 | `test_repeated_restart_from_explicit_venv_releases_port_and_logs` | `#13`, `#15`, `#17` | PASS | Restart 5 lần liên tiếp từ venv thật trên Windows/Linux, giữ tồn `4`, giải phóng cổng và cho phép đổi tên/xóa file log sau `close_all()`. |
| 4 | `test_shutdown_rejects_late_autostart` | `#15`, `#17` | PASS | Manager sau khi `close_all()` từ chối yêu cầu `start` mới với mã `503 manager_closed`. |
| 5 | `test_cleanup_reports_failure_after_attempting_every_node` | `#15`, `#17` | PASS | `close_all()` vẫn cố dừng hết cả 3 node ngay cả khi 1 node lỗi và ném `503 cleanup_failed`. |
| 6 | `test_busy_port_is_reported_and_external_process_is_untouched` | `#15`, `#17` | PASS | Cổng bị chiếm bởi socket ngoài trả `409 port_busy`; gọi `stop` không làm đứt kết nối của tiến trình ngoài. |
| 7 | `test_crash_is_isolated_not_auto_restarted_and_prepared_survives` | `#14`, `#16` | PASS | `hotel` crash bằng mã `86` sau `prepare` chuyển sang `failed`, không tự restart, 2 node kia vẫn sống, khi bật lại `hotel` khóa `PREPARED` và tồn kho `5` còn nguyên. |
| 8 | `test_concurrent_start_creates_exactly_one_child` | `#14`, `#17` | PASS | 4 luồng gọi `start('coordinator')` đồng thời chỉ tạo đúng 1 tiến trình con duy nhất. |
| 9 | `test_snapshot_lists_three_nodes_even_when_nothing_runs` | `#13`, `#14` | PASS | `snapshot()` luôn trả đủ 3 khóa `coordinator`, `airline`, `hotel` ở trạng thái `stopped` khi mới khởi tạo. |
| 10 | `test_close_all_stops_owned_children_and_keeps_data` | `#15`, `#17` | PASS | `close_all()` dừng toàn bộ tiến trình con sở hữu và giữ nguyên tệp SQLite trên đĩa. |
| 11 | `test_unknown_service_or_action_is_rejected` | `#15` | PASS | Dịch vụ lạ (`payments`, `../x`) hoặc hành động lạ (`delete`) bị từ chối với mã HTTP `404` (`not_found`). |
| 12 | `test_http_lifecycle_boundary_and_web_survives_node_crash` | `#14`, `#15`, `#17` | PASS | Kiểm tra qua `DashboardHTTPServer` thật: chặn thiếu `X-Session-Token` (`403`), trả `409 port_busy` qua HTTP, ghi file `logs/<name>.log`, và xác nhận `GET /api/overview` vẫn sống (`200 OK`) khi `hotel` crash. |
| 13 | `test_coordinator_crash_before_and_after_decision_via_manager` | `#16`, `#17` | PASS | Qua `ProcessManager` + `DashboardAPI`: Coordinator sập trước quyết định (`after_votes`) giữ `PREPARED` rồi `ABORTED` khi bật lại (tồn `5`); sập sau quyết định (`after_decision`) phát lại `COMMIT` đúng 1 lần khi bật lại, retry cùng token không trừ tồn lần 2 (`5 -> 4`). |
| 14 | `test_lost_ack_after_commit_and_late_prepare_tombstone_via_manager` | `#16`, `#17` | PASS | Qua `ProcessManager` + `DashboardAPI`: `hotel` sập sau `commit` mất ACK (`complete=False`), khi bật lại hoàn tất ACK mà không trừ tồn 2 lần (`5 -> 4`); delay `before_prepare` quá hạn bị ghi tombstone `ABORTED`, gói `prepare` muộn không hồi sinh khóa (`locks = []`). |
| 15 | `test_invalid_ports_config_is_rejected` | `#13`, `#15` | PASS | Từ chối cấu hình cổng trùng nhau, ngoài dải `1..65535` hoặc kiểu `bool`. |
| 16 | `test_stale_port_busy_log_does_not_mask_subsequent_start_failure` | `#14`, `#15` | PASS | Dòng `Address already in use` cũ trong file log không làm lỗi khởi động mới bị nhận nhầm thành `409 port_busy` (phải trả `502 child_failed`). |
| 17 | `test_close_all_interrupts_in_flight_start_promptly` | `#14`, `#15` | PASS | Gọi `close_all()` trong lúc một node đang chờ `/health` sẽ hủy tiến trình con ngay lập tức (`503 manager_closed`) thay vì treo đủ `10s`. |
| 18 | `test_participant_prepare_rejects_invalid_resource` | `#12`, `#16` | PASS | `Participant.handle('prepare', ...)` từ chối `resource` là `None`, rỗng, không phải chuỗi hoặc dài quá 128 ký tự mà không tạo tombstone giả hay giữ khóa. |

### 5.2. Bảng Mapping Công việc SV2 (`W05` – `W08`)

| Issue / WBS | Đầu việc | Tệp nguồn & Bài kiểm thử chứng minh |
|---|---|---|
| **#12 (`W05`)** | Chốt RM, dữ liệu/khóa và contract lifecycle | [resources/participant.py](../travel2pc/resources/participant.py), [lifecycle/manager.py](../travel2pc/lifecycle/manager.py), Test 18, Mục 3 & 4 của tài liệu này. |
| **#13 (`W06a`)** | Process manager: start/stop/restart giữ DB | [lifecycle/manager.py](../travel2pc/lifecycle/manager.py) (`_start`, `_stop`, `control`, `server_python`), Test 1, 2, 3, 9, 15 trong [tests/test_lifecycle.py](../tests/test_lifecycle.py). |
| **#14 (`W06b`)** | Lifecycle lặp, phát hiện crash và log | [lifecycle/manager.py](../travel2pc/lifecycle/manager.py) (`_refresh`, `_control_locks`, `_log_path`, `_log_tail`), Test 1, 7, 8, 9, 12, 16, 17. |
| **#15 (`W06c`)** | Ownership, cổng bận và cleanup an toàn | [lifecycle/manager.py](../travel2pc/lifecycle/manager.py) (`_port_busy`, `close_all`, `control`), Test 3, 4, 5, 6, 10, 11, 12, 15, 16, 17. |
| **#16 (`W07a`)** | Kiểm thử crash/recovery, PREPARED và tombstone | Test 7, 13, 14, 18 trong [tests/test_lifecycle.py](../tests/test_lifecycle.py) kết hợp [tests/test_system.py](../tests/test_system.py). |
| **#17 (`W07b`)** | Hồi quy lifecycle/cổng và bàn giao bằng chứng | Toàn bộ 18/18 test trong [tests/test_lifecycle.py](../tests/test_lifecycle.py) và toàn bộ suite CI 5 job (xem [ACCEPTANCE.md](ACCEPTANCE.md)). |
| **#18 (`W08`)** | Tài liệu dữ liệu, lifecycle và vận hành | Tài liệu [docs/HUU_HANDOFF.md](HUU_HANDOFF.md) này (sơ đồ DB, khóa, lifecycle, vận hành và kịch bản bảo vệ Mục 6). |

---

## 6. Kịch bản Trình bày & Câu hỏi Phản biện Nhanh cho SV2 (Diễn tập D13 / Bảo vệ)

### 6.1. Phần trình bày 3–4 phút của SV2 khi demo cùng nhóm
1. **Khi Khánh đặt combo thành công & chạy tải `10/4`:**
   - Giải thích 2 RM (`Airline :8001` và `Hotel :8002`) dùng 2 tệp SQLite WAL độc lập (`PRAGMA journal_mode=WAL; synchronous=FULL; BEGIN IMMEDIATE`).
   - Nhấn mạnh: ở Pha 1 (`prepare`), RM **chưa trừ tồn kho** mà chỉ ghi `PREPARED` vào `reservations` và khóa độc quyền vào `locks`. Chỉ ở Pha 2 (`commit`) mới trừ `inventory.available = available - 1` và xóa `locks` trong cùng 1 local transaction, nên không bao giờ bán vượt (`available >= 0`).
2. **Khi Khánh demo Coordinator sập trước quyết định (`after_votes`):**
   - Chỉ trực tiếp vào mục Tồn kho đang hiện `Đang giữ: 1` và khóa `Tạm khóa — chờ quyết định`: đây là trạng thái **blocking** của 2PC. Kể cả khi khởi động lại `Hotel RM` lúc Coordinator đang chết, khóa `PREPARED` trong SQLite vẫn sống sót trên đĩa và RM tuyệt đối không tự hủy cho tới khi Coordinator sống lại gửi `ABORT`.
3. **Khi Khánh demo bấm `Dừng` / `Khởi động lại` node trên Web:**
   - Giải thích `ProcessManager` trong `lifecycle.py` điều khiển đúng tiến trình con mình tạo (`Popen(shell=False)`), dùng Python thực (`server_python`) trên Windows, giữ nguyên đường dẫn `.db`, chặn chiếm quyền/kill tiến trình ngoài khi cổng bận (`409 port_busy`) và ghi log riêng ra `logs/<name>.log`.

### 6.2. 5 câu hỏi giảng viên hay hỏi nhất về phần SV2 & cách trả lời ngắn gọn
1. **Hỏi: Vì sao RM không tự timeout để mở khóa `PREPARED` khi Coordinator chết?**
   - *Trả lời:* Vì sau khi RM đã bỏ phiếu `VOTE_YES` (`PREPARED`), Coordinator có thể đã ghi quyết định `COMMITTED` xuống đĩa rồi mới sập. Nếu RM tự ý hủy trong khi bên còn lại commit, hệ thống sẽ mất tính nguyên tử (atomicity). RM giữ khóa bền vững. Khi khởi động lại, RM hỏi quyết định qua `status` và vẫn có thể nhận lệnh phát lại từ Coordinator.
2. **Hỏi: Nếu gói `COMMIT` đã chạy xong ở Hotel nhưng Hotel sập trước khi gửi `ACK` về Coordinator thì khi Coordinator gửi lại `COMMIT`, tồn kho có bị trừ 2 lần không?**
   - *Trả lời:* Không. `commit` trong `participant.py` có tính **idempotent**: kiểm tra bảng `reservations`, nếu `state == 'COMMITTED'` thì trả về `{'state': 'COMMITTED'}` ngay mà không chạy lại câu lệnh `UPDATE inventory SET available = available - 1`.
3. **Hỏi: Gói `PREPARE` bị trễ mạng (delay 3s > RPC timeout 2s) đến sau khi Coordinator đã quyết định `ABORT` thì chuyện gì xảy ra?**
   - *Trả lời:* Khi nhận lệnh `abort` cho một `tx` chưa từng `prepare`, `participant.py` ghi một bản ghi **tombstone** `(tx, NULL, 'ABORTED')` vào `reservations`. Khi gói `prepare` trễ đến sau, RM thấy `old['state'] == 'ABORTED'` nên trả `vote = False` ngay, không tạo khóa và không hồi sinh giao dịch.
4. **Hỏi: Vì sao thấy `Chưa giữ > 0` mà giao dịch đồng thời vẫn có thể bị `ABORTED`?**
   - *Trả lời:* Vì khóa trong bảng `locks` là khóa độc quyền theo `resource` (`DEFAULT`). Trong lúc một giao dịch đang ở trạng thái `PREPARED` chờ quyết định từ Coordinator, mọi giao dịch khác cùng nhắm tới `DEFAULT` sẽ thấy `locks` đang bận và nhận `VOTE_NO` ngay lập tức (fail-fast tránh deadlock).
5. **Hỏi: Nếu trên máy đã có một tiến trình ngoài chạy ở cổng `8002`, `ProcessManager` có kill tiến trình đó không?**
   - *Trả lời:* Không. `ProcessManager` tuân thủ nguyên tắc quyền sở hữu (`ownership`): trước khi `Popen`, hàm `_port_busy()` phát hiện cổng đã có tiến trình ngoài lắng nghe và trả về mã lỗi `409 port_busy`, tuyệt đối không nhận quyền sở hữu hay tắt tiến trình ngoài.
