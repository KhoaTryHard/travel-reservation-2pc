# Nghiệm thu Track B — 2026-12-21

Phạm vi: một Coordinator, Airline RM và Hotel RM; mỗi node có SQLite riêng. Hai pha, quyết định bền vững, replay và retry cùng token là trọng tâm của phiên bản này.

## Kết quả local trước commit

- `python -m unittest discover -s tests -v`: 68/68 PASS, 188.925 giây, Windows/Python 3.11.15.
- Chrome: 19/19 PASS, bao gồm restart RM đang chạy và restart dashboard rồi retry với session mới.
- `git diff --check`: không có lỗi whitespace.
- Demo nhóm với cổng 19200/19280: PASS.

Biên bản Chrome: [report.md](evidence/acceptance-20261221/chrome/report.md). Đây là kết quả trên working tree trước commit; dòng commit trong biên bản là base, không phải SHA của phiên bản hoàn thiện. CI trên PR là bằng chứng kiểm thử gắn với commit được merge: ma trận Ubuntu/Windows, Python 3.10/3.13 và Chromium.

## Nội dung được kiểm chứng

| Hạng mục | Thực hiện / bằng chứng |
|---|---|
| Coordinator và recovery | Quyết định bền vững trước pha 2, replay bên thiếu ACK; tests/test_system.py |
| Resource Manager | PREPARED và khóa bền vững, commit idempotent, abort tombstone; tests/test_system.py |
| CLI | Bắt buộc token khi book/begin, giữ danh tính retry khi mất phản hồi, manifest load trước RPC; tests/test_client.py |
| Lifecycle | Dùng interpreter thực trên Windows, restart giữ DB, dọn child/log, từ chối start khi shutdown; tests/test_lifecycle.py |
| Dashboard | URL theo cấu hình, session/retry, trạng thái tồn và giao dịch; tests/test_dashboard_api.py và tests/browser_check.py |
| Demo | Kiểm tra quyết định, ACK, tồn và khóa trước khi báo PASS; demo_checks.py |
| Đóng gói | Archive từ commit, smoke-test bản giải nén; tools/package_release.py |
| Tài liệu | README, ba handoff, kế hoạch và báo cáo Word cập nhật hợp đồng hiện tại |

## Giới hạn

Một coordinator, ba tiến trình loopback, không HA. RM PREPARED giữ khóa và chờ coordinator replay; chưa có participant-query/peer termination. Snapshot các node không phải distributed snapshot nguyên tử. Giả định đĩa không mất/hỏng và kết nối cuối cùng được phục hồi. Không có thanh toán hoặc lịch lưu trú thực tế.

Thông tin lớp/giảng viên và phân công trình bày cần nhóm xác nhận trước khi nộp. Không có xác nhận đồng bộ Google Drive. PDF bài giảng và DB/log demo cá nhân không thuộc bản phát hành.
