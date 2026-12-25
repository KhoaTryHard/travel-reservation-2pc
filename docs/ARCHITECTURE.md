# Đặt vé và phòng trong một giao dịch

[Đọc mã theo vai trò](../README.md#module) · [Diễn tập 14 phút](DEMO_SCRIPT.md)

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
    A -.->|status khi restart| C
    H -.->|status khi restart| C
    C --> DC[(SQLite giao dịch và ACK)]
    A --> DA[(SQLite vé và khóa)]
    H --> DH[(SQLite phòng và khóa)]
```

[run_dashboard.py](../run_dashboard.py) chạy HTTP và quản lý ba tiến trình [server.py](../server.py). Nét đứt biểu diễn đường quan sát, điều khiển hoặc truy vấn phục hồi. Khánh đặt [điểm lỗi](../travel2pc/chaos/faults.py) ngay tại node được chọn. Dashboard vẫn hoạt động khi Coordinator dừng. Mỗi snapshot phản ánh thời điểm một node trả lời, nên cần kiểm tra độ mới trước khi so sánh.

[Coordinator](../travel2pc/coordinator/service.py) ánh xạ token và payload sang tx ở `begin`. Mutex tuần tự hóa `end`, `abort` và `recover`. [Participant](../travel2pc/resources/participant.py) dùng [giao dịch SQLite](../travel2pc/shared/database.py) với WAL, FULL và `BEGIN IMMEDIATE`. Mỗi lần ghi chỉ có hiệu lực nguyên tử trong một DB. Khóa nghiệp vụ nằm trong bảng `locks` nên còn hiệu lực sau khi giao dịch SQLite kết thúc.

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

Nếu prepare bị timeout, Coordinator cũng tính phiếu đó là NO. Nếu abort tới trước prepare, RM lưu dấu ABORTED để từ chối prepare đến muộn.

## 3. Sập ở after_votes

```mermaid
sequenceDiagram
    participant C as Coordinator (Khoa)
    participant A as Airline (Hữu)
    participant H as Hotel (Hữu)
    C->>A: prepare
    A-->>C: YES
    C->>H: prepare
    H-->>C: YES
    Note over C: Sập khi DB còn PREPARING
    Note over A,H: PREPARED, giữ khóa và chờ
    C->>C: Khởi động lại cùng DB, ghi ABORTED
    C->>A: abort
    A-->>C: ABORTED
    C->>H: abort
    H-->>C: ABORTED
    Note over A,H: Khóa được giải phóng, tồn giữ nguyên
```

## 4. Sập ở after_decision khi cả hai đã đồng ý

```mermaid
sequenceDiagram
    participant C as Coordinator (Khoa)
    participant A as Airline (Hữu)
    participant H as Hotel (Hữu)
    Note over A,H: Đã gửi hai phiếu YES
    C->>C: Ghi bền COMMITTED
    Note over C: Sập trước khi gửi commit
    C->>C: Đọc lại quyết định và danh sách ACK
    C->>A: commit
    A-->>C: COMMITTED
    C->>H: commit
    H-->>C: COMMITTED
    Note over C,H: ACK 2/2, mỗi RM chỉ trừ một lần
```

[Recovery](../travel2pc/coordinator/recovery.py) chuyển ACTIVE/PREPARING sang ABORTED lúc khởi động. Vòng phục hồi nghỉ 0,5 giây giữa các lượt và chỉ gửi lại cho RM thiếu ACK. Nếu mất phản hồi sau khi RM đã ghi COMMITTED, RM trả lại trạng thái cũ khi nhận lệnh lặp. ACK cho biết mức độ hoàn tất pha hai. Quyết định có thể đã bền vững khi ACK vẫn là 0/2.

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

Coordinator vẫn gửi lại lệnh pha hai cho RM thiếu ACK. Nếu lệnh đến trước phản hồi `status`, hoặc ngược lại, cả hai đường gọi chung `commit` / `abort`. Bản ghi cuối ngăn trừ tồn lần hai. Coordinator chỉ ghi ACK khi nhận phản hồi đúng từ lệnh pha hai. [Test truy vấn độc lập](../tests/test_rm_recovery.py) dùng máy chủ chỉ trả lời `status` để phân biệt hai đường phục hồi.

**Giới hạn.** RM đã bỏ phiếu YES có thể bị chặn nếu Coordinator không phục hồi. Mô hình giả định giữ được DB của từng node, một Coordinator và môi trường loopback. Thử nghiệm không chứng minh khả năng chịu mất đĩa hoặc thông lượng trên mạng diện rộng.
