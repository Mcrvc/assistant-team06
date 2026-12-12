# Project Documentation

## Hướng dẫn kiểm tra nhánh `fix/qa-api-feedback` ngày 13/12/2026

Nhánh dựa trên `main` tại `01ef010`. Nhóm chỉ cần lấy nhánh này để thử toàn bộ thay đổi trong đợt sửa lỗi và tối ưu tạo câu hỏi.

- API công khai đã bỏ `POST /api/answer` cũ và hàm gọi tương ứng trên giao diện. `/api/health` chỉ báo trạng thái. `/api/config` chỉ trả thông tin đăng nhập công khai cần cho trình duyệt.
- Form phản hồi chặn ký tự NUL trước khi lưu. Thông báo Discord hạn chế định dạng, tránh gọi tên người dùng và đánh dấu phần xem trước bị cắt. Bản lưu giữ đủ nội dung hợp lệ.
- Phần tra cứu tránh lặp truy vấn, giới hạn tổng số lần tìm và mở trang bằng `AI_MAX_TOOL_CALLS` (mặc định 10), kể cả khi gọi lỗi. Phần gọi AI tránh thử lại các lỗi yêu cầu không hợp lệ.
- AI viết tối đa hai câu cùng lúc rồi kiểm tra theo thứ tự. Xem [cách xử lý câu trùng, bảng đo NVIDIA và cách chuyển lại từng câu](tao-cau-hoi-song-song.md).

### Chạy ở thư mục gốc bằng PowerShell

Dùng Python 3.10 trở lên. Nếu đã có môi trường của dự án thì bỏ qua bước tạo lại.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -e ".[web,dev]"
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe scripts/measure_questions.py
```

Lệnh cuối chạy bốn lượt với câu mẫu để kiểm tra cài đặt. Để đo tốc độ thật, dùng máy đã cấu hình NVIDIA của nhóm và chạy lệnh dưới. Lệnh tiêu tốn hạn mức AI, dùng CV giả, tài khoản giả và SQLite tạm. Không cần mở web hay kết nối tài khoản Supabase.

```powershell
.\.venv\Scripts\python.exe scripts/measure_questions.py --live
```

So sánh các dòng có cùng số câu và `fallback=false`. Lượt 1 và 4 viết từng câu, lượt 2 và 3 viết theo cặp. `seconds` là tổng thời gian tạo và đọc lại. `stages_ms.writing_total` là thời gian viết tính bằng mili giây. Nếu gặp lỗi, ghi lại lượt đó riêng.

### Kết quả kiểm tra trước khi đẩy nhánh

Bộ mặc định có 566 bài đạt, 74 bài kiểm thử chậm được loại theo cấu hình và 6 bài lỗi trong `tests/test_career_resources.py` về liên kết việc làm và thông tin lương. Chạy riêng tệp này trên bản gốc `01ef010` cũng gặp đúng 6 lỗi đó. Các lỗi này vẫn cần xử lý riêng. Đợt đo NVIDIA trên máy giảm trung bình 6,12 giây cho đề 6 câu. Chưa triển khai lên web.

## Project references

This directory contains documentation related to the Smart Virtual Assistant project:
- `team.md`: Team members' information and assigned tasks.
- `ai-interface.md`: Contract and function signature for `src/assistant/ai.py` (`answer()`, input/output dataclasses, error hierarchy, and rule-based fallback).
- `ai-or-not.md`: Classification of 20 user questions (10 requiring AI vs. 10 deterministic rule/data lookups).
- `security-check.md`: Summary of manual and automated security audits.
- `ui-transitions.md`: Prototype screen-to-screen transition map for the Yourin Web UI (`ui/`).
