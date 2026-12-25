# Quy trình GitHub

- Nhánh mặc định `develop` dùng để tích hợp. `main` chứa bản bàn giao ổn định.
- Tạo nhánh công việc từ `develop` theo dạng `type/issue-mo-ta` hoặc `type/mo-ta`. Dùng Conventional Commits cho commit và tiêu đề PR.
- Mở PR vào `develop`, cập nhật với nhánh đích và dùng **Squash and merge**. Giữ các nhánh `version/*` làm mốc đối chiếu.
- Phát hành bằng PR `develop → main` với **Create a merge commit**. Nếu có hotfix riêng trên `main`, đồng bộ qua PR `main → develop` bằng merge commit.
- Không push trực tiếp, force-push hay xóa nhánh chính. Không bỏ qua kiểm tra bảo vệ nhánh.

## Trước khi merge

1. Kiểm tra diff, cập nhật [hướng dẫn](../README.md), ghi rõ ảnh hưởng đến RPC, dữ liệu và lệnh demo. Không thêm dữ liệu cá nhân hoặc kết quả chạy cục bộ.
2. Ghi lệnh và kết quả thực tế vào PR. Dùng `Refs #N` khi chỉ liên quan một phần. Chỉ đóng issue khi đã đáp ứng đủ tiêu chí.
3. Xử lý thảo luận còn mở, chờ CI trên đúng commit đạt bốn job Python (Ubuntu và Windows, phiên bản 3.10 và 3.13) cùng job Chromium.
4. Với bản bàn giao, kiểm tra demo từ checkout sạch và đối chiếu commit trên GitHub sau khi merge.
