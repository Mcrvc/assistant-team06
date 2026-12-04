# Hướng dẫn tự chạy Web App trên máy (Local)

## 1. Mở Terminal tại thư mục dự án
Mở **PowerShell** hoặc **Terminal** (trong VS Code / Antigravity) tại thư mục:
```text
d:\assistant-team06
```

## 2. Khởi động server
Chạy lệnh sau:
```powershell
.\.venv\Scripts\python.exe -m assistant --ui --port 8002
```

*(Nếu bạn đã kích hoạt sẵn môi trường ảo bằng `.\.venv\Scripts\Activate.ps1`, có thể chạy ngắn gọn là `python -m assistant --ui --port 8002`.)*

## 3. Mở trình duyệt để xem giao diện
- **Giao diện web (UI):** `http://127.0.0.1:8002`
- **Trang thử API (Swagger `/docs`):** `http://127.0.0.1:8002/docs`

## 4. Một số lưu ý nhanh
- **Tắt server:** Bấm vào cửa sổ terminal đang chạy server rồi nhấn **`Ctrl + C`**.
- **Đổi cổng (port):** Nếu cổng `8002` đang bận, đổi sang cổng khác, ví dụ `--port 8003`.
- **Cập nhật sau khi sửa HTML/CSS:** Nhấn **`Ctrl + F5`** trên trình duyệt để xóa cache và tải lại giao diện mới nhất.
