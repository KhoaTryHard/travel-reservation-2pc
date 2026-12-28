# Đặt vé và phòng trong một giao dịch

[Phân công nhóm](../README.md#module) · [Tám kịch bản thực nghiệm](DEMO_SCRIPT.md)

## Thành phần và đường đi của yêu cầu

```mermaid
flowchart TD
    UI["Web · Khánh"] -->|HTTP cùng nguồn| API["Dashboard API · Khoa · 8080"]
    CLI["CLI · Khánh"] -->|begin, end| C["Coordinator · Khoa · 8000"]
    API -->|begin, end, snapshot| C
    API -.->|điều khiển| PM["ProcessManager · Hữu"]
    PM -.->|vòng đời| C
    PM -.->|vòng đời| A["Airline · Hữu · 8001"]
    PM -.->|vòng đời| H["Hotel · Hữu · 8002"]
    API -.->|snapshot, fault| A
    API -.->|snapshot, fault| H
    API -.->|fault| C
    C -->|prepare, commit, abort| A
    C -->|prepare, commit, abort| H
    A -.->|status khi chạy lại| C
    H -.->|status khi chạy lại| C
    C --> DC[(SQLite giao dịch và ACK)]
    A --> DA[(SQLite vé và khóa)]
    H --> DH[(SQLite phòng và khóa)]
```

[run_dashboard.py](../run_dashboard.py) chạy HTTP và quản lý ba tiến trình [server.py](../server.py). Nét đứt biểu diễn đường quan sát, điều khiển hoặc truy vấn phục hồi. Người dùng có thể [mô phỏng lỗi](../travel2pc/chaos/faults.py) tại dịch vụ đã chọn. Dashboard vẫn hoạt động khi Coordinator dừng. Mỗi dịch vụ trả về trạng thái ở thời điểm riêng. Trước khi so sánh, cần kiểm tra thời gian cập nhật.

[Coordinator](../travel2pc/coordinator/service.py) gắn mã yêu cầu với nội dung đặt chỗ và mã giao dịch khi xử lý `begin`. Một khóa loại trừ (mutex) điều phối lần lượt các lệnh `end`, `abort` và `recover`. [Participant](../travel2pc/resources/participant.py) dùng [giao dịch SQLite](../travel2pc/shared/database.py) với chế độ WAL, `synchronous=FULL` và `BEGIN IMMEDIATE`. SQLite bảo đảm tính nguyên tử trong từng cơ sở dữ liệu. Hai dịch vụ phối hợp qua 2PC. Khóa nghiệp vụ nằm trong bảng `locks` nên còn hiệu lực sau khi giao dịch SQLite kết thúc.

## 1. Hai phiếu YES và COMMIT

```mermaid
sequenceDiagram
    participant B as Client (Khánh)
    participant C as Coordinator (Khoa)
    participant A as Airline (Hữu)
    participant H as Hotel (Hữu)
    B->>C: begin(token, payload)
    C-->>B: tx
    B->>C: end(tx)
    C->>C: Ghi PREPARING
    C->>A: prepare
    A-->>C: YES sau khi lưu PREPARED và khóa
    C->>H: prepare
    H-->>C: YES sau khi lưu PREPARED và khóa
    C->>C: Ghi bền COMMITTED
    C->>A: commit
    A-->>C: COMMITTED sau khi trừ vé và nhả khóa
    C->>C: Lưu ACK Airline
    C->>H: commit
    H-->>C: COMMITTED sau khi trừ phòng và nhả khóa
    C->>C: Lưu ACK Hotel
    C-->>B: COMMITTED, ACK 2/2
```

## 2. Hotel từ chối phòng MISSING

```mermaid
sequenceDiagram
    participant C as Coordinator (Khoa)
    participant A as Airline (Hữu)
    participant H as Hotel (Hữu)
    C->>A: prepare DEFAULT
    A-->>C: YES, giữ khóa
    C->>H: prepare MISSING
    H-->>C: NO
    C->>C: Ghi bền ABORTED
    C->>A: abort
    A-->>C: ABORTED, nhả khóa
    C->>H: abort
    H-->>C: ABORTED
    Note over C,H: ACK 2/2, không trừ tồn
```

Khi chờ quá hạn, Coordinator coi như nhận phiếu NO. Nếu lệnh `abort` đến trước `prepare`, RM lưu `ABORTED` để từ chối yêu cầu giữ chỗ đến muộn.

## 3. Coordinator dừng trước khi ghi quyết định (`after_votes`)

```mermaid
sequenceDiagram
    participant C as Coordinator (Khoa)
    participant A as Airline (Hữu)
    participant H as Hotel (Hữu)
    C->>A: prepare
    A-->>C: YES
    C->>H: prepare
    H-->>C: YES
    Note over C: Dừng khi trạng thái vẫn là PREPARING
    Note over A,H: PREPARED, giữ khóa và chờ
    C->>C: Khởi động lại cùng DB, ghi ABORTED
    C->>A: abort
    A-->>C: ABORTED
    C->>H: abort
    H-->>C: ABORTED
    Note over A,H: Khóa được giải phóng, tồn giữ nguyên
```

## 4. Coordinator dừng sau khi ghi quyết định (`after_decision`)

```mermaid
sequenceDiagram
    participant C as Coordinator (Khoa)
    participant A as Airline (Hữu)
    participant H as Hotel (Hữu)
    Note over A,H: Đã gửi hai phiếu YES
    C->>C: Ghi bền COMMITTED
    Note over C: Dừng trước khi gửi commit
    C->>C: Đọc lại quyết định và danh sách ACK
    C->>A: commit
    A-->>C: COMMITTED
    C->>H: commit
    H-->>C: COMMITTED
    Note over C,H: ACK 2/2, mỗi RM chỉ trừ một lần
```

[Bộ phận phục hồi](../travel2pc/coordinator/recovery.py) chuyển ACTIVE/PREPARING sang ABORTED lúc khởi động. Vòng phục hồi nghỉ 0,5 giây giữa các lượt và chỉ gửi lại cho RM thiếu ACK. Nếu mất phản hồi sau khi RM đã ghi COMMITTED, RM trả lại trạng thái cũ khi nhận lệnh lặp. ACK cho biết mức độ hoàn tất pha hai. Quyết định có thể đã bền vững khi ACK vẫn là 0/2.

## 5. RM khởi động lại khi còn PREPARED

```mermaid
sequenceDiagram
    participant C as Coordinator (Khoa)
    participant H as Hotel (Hữu)
    Note over H: Đọc PREPARED và khóa từ SQLite trước khi nhận yêu cầu mới
    H->>C: status(tx)
    alt Chưa có quyết định hoặc không liên lạc được
        Note over H: Giữ khóa, thử lại sau 0,5 giây
    else COMMITTED
        C-->>H: COMMITTED
        H->>H: Trừ tồn một lần và nhả khóa
    else ABORTED
        C-->>H: ABORTED
        H->>H: Hủy đặt tạm và nhả khóa
    end
```

[Participant.recover](../travel2pc/resources/participant.py) chỉ hỏi về giao dịch còn PREPARED khi khởi động. Tác vụ chạy nền và không giữ giao dịch SQLite trong lúc gọi mạng. Nếu Coordinator chưa biết tx, RM tiếp tục chờ. Chỉ một quyết định cuối khớp tx mới cho phép kết thúc giao dịch.

Coordinator vẫn gửi lại lệnh pha hai cho RM thiếu ACK. Nếu lệnh đến trước phản hồi `status`, hoặc ngược lại, cả hai đường gọi chung `commit` / `abort`. Bản ghi cuối ngăn trừ tồn lần hai. Coordinator chỉ ghi ACK khi nhận phản hồi đúng từ lệnh pha hai. [Kiểm thử truy vấn độc lập](../tests/test_rm_recovery.py) dùng máy chủ chỉ trả lời `status` để phân biệt hai đường phục hồi.

**Giới hạn.** RM đã bỏ phiếu YES có thể bị chặn nếu Coordinator không phục hồi. Mô hình giả định có một Coordinator, các dịch vụ chạy trên cùng máy và dữ liệu trên đĩa còn nguyên. Thử nghiệm không chứng minh khả năng chịu mất đĩa hoặc thông lượng trên mạng diện rộng.
