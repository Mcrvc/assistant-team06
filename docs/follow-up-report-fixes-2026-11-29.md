# Sửa báo cáo follow-up và chuyển câu khi đang đọc — 29/11/2026

Nhánh: `fix/follow-up-report-layout`, tạo từ main `a1c3d13` sau khi nhóm merge follow-up và cập nhật giao diện.

## Báo cáo

- Đã bỏ phần mở rộng “Evidence used for this score” trên giao diện. Backend vẫn kiểm tra và lưu bằng chứng chấm điểm như trước.
- Cột trái chứa đáp án gốc và phần follow-up bên dưới. Cột phải chứa nhận xét và điểm chung. Câu phụ không còn tạo thêm một ô ở cấp cột, và không còn quy tắc CSS ép cả báo cáo về một cột khi có follow-up.
- Trên điện thoại, hai cột xếp dọc theo bố cục responsive hiện có của nhóm.

Để thử lại: tạo buổi mới, trả lời một câu được chọn hỏi thêm, trả lời câu phụ rồi hoàn thành buổi. Mở báo cáo ở chiều rộng 1280px: đáp án gốc và câu phụ phải ở bên trái, nhận xét ở bên phải. Đổi xuống 390px: các phần phải xếp dọc, không tràn ngang. Câu có và không có follow-up đều không hiện “Evidence used for this score”.

## Chuyển câu khi Yori đang đọc

Callback kết thúc của lượt đọc cũ có thể đến sau khi lượt mới bắt đầu, đặc biệt khi hủy giọng đọc của trình duyệt. Callback đó trước đây có thể dừng luôn lượt đọc mới.

Mỗi lượt đọc/hoạt ảnh giờ có mã riêng. Callback cũ không được dừng lượt đang đọc. Cả giọng trình duyệt và âm thanh tải từ API đều bỏ qua callback đã hết hiệu lực.

Để thử lại: khi Yori đang đọc, nhập đáp án và bấm Next; câu mới phải được đọc. Bấm Replay khi đang đọc rồi chuyển câu hoặc bấm Replay tiếp; lượt mới phải tiếp tục, hoạt ảnh không bị lượt cũ tắt.

## Kiểm tra

- Bộ mặc định: 310 bài.
- Bộ Chrome: 18 bài, bao gồm đo vị trí hai cột desktop, xếp dọc mobile, không tràn ngang và giả lập callback kết thúc/lỗi của giọng đọc cũ sau khi chuyển câu hoặc Replay.
- Các bài trình duyệt đã được cập nhật theo luồng đăng nhập mới trên main: khách mở trang được bảo vệ sẽ về trang chủ có lời nhắc đăng nhập.
- Dữ liệu kiểm tra hoàn toàn giả, lưu trên localhost. Chưa thử trên website triển khai hoặc ghi lên Supabase chung trong lượt sửa này.

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m pytest -m slow tests/test_interview_browser.py tests/test_follow_up_browser.py
```
