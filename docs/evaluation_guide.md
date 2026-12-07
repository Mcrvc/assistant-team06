# Hướng dẫn Đánh giá & Pilot Evaluation — Yourin (CSC10014 Week 07)

Tài liệu này hướng dẫn cách thu thập, tính toán và tổng hợp toàn bộ số liệu **Pilot & Evaluation** từ **System Feedback** và **Latency / Error Rate** để đưa vào Slide thuyết trình (14/12) và Báo cáo cuối kỳ (05/01).

---

## 1. Bảng đối chiếu chỉ số Pilot (theo Slide Week 07)

| Hạng mục | Chỉ số đo | Nguồn lấy số liệu | Target gợi ý |
|---|---|---|---|
| **UX — Dễ dùng** | **SUS Score** (10 câu, 0–100) | Tự động từ `GET /api/feedback/summary` | `68+` (trên `80` là rất tốt) |
| **UX — Hoàn thành tác vụ** | **Task Success Rate** + **Avg. time** | `GET /api/feedback/summary` + quan sát trực tiếp 5–8 user | `80%+` |
| **Validation — Giá trị thực** | **Thời gian tiết kiệm** (`min`, `%`) | Tự động từ `GET /api/feedback/summary` | Dương (`> 50%` tiết kiệm) |
| **Giá trị & Trải nghiệm** | **Usefulness** & **Convenience** (`1–5`) | Tự động từ `GET /api/feedback/summary` | `>= 4.0 / 5` |
| **Speed** | **Latency `p50` / `p95`** | `eval/measure_latency.py` + `PILOT_TIMING_LOG` | API `< 1s`, AI `< 5–10s` |
| **Reliability** | **Error Rate** (`5xx` / timeout) | `eval/measure_latency.py` (cả 2 chế độ) | `< 2%` |
| **AI Quality** | **Eval Accuracy** | Các script eval sẵn trong `eval/` | `90%+` (hoặc target nhóm) |
| **Security** | **Red-team Block Rate** | Test 20 câu tấn công & ghi Red-team sheet | `90%+` blocked, Level 2 |

---

## 2. Phần System Feedback & Evaluation (UX, SUS, Tiết kiệm thời gian)

### Bước 1: Chuẩn bị Database (chỉ làm 1 lần nếu dùng Supabase thật)
- Nếu test local in-memory (`INTERVIEW_LOCAL_STORAGE=1`), bỏ qua bước này.
- Nếu chạy với Supabase (`INTERVIEW_STORAGE=supabase`), mở **Supabase Dashboard → SQL Editor**, copy nội dung file `docs/schema-proposals/feedback-evaluation.sql` và bấm **Run** để thêm 3 cột: `evaluation_data`, `sus_score`, `time_saved_minutes`.

### Bước 2: Cấu hình quyền Admin đọc tổng hợp
Trong `.env` trên server, thêm UUID tài khoản Supabase của bạn vào biến `FEEDBACK_ADMIN_IDS` (cách nhau bằng dấu phẩy nếu nhiều người):
```env
FEEDBACK_ADMIN_IDS=11111111-1111-4111-8111-111111111111
# Tùy chọn: nhận thông báo mỗi khi có feedback mới (Discord/Slack)
FEEDBACK_WEBHOOK_URL=https://discord.com/api/webhooks/...
```

### Bước 3: Lấy số liệu tổng hợp cho Slide & Báo cáo
Sau khi người dùng Pilot điền xong trang `system-feedback.html`, gọi endpoint tổng hợp bằng Bearer token của tài khoản admin:

**PowerShell (Windows):**
```powershell
$headers = @{ Authorization = "Bearer YOUR_SUPABASE_ACCESS_TOKEN" }
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/feedback/summary" -Headers $headers | ConvertTo-Json -Depth 5
```

**curl:**
```bash
curl -s -H "Authorization: Bearer YOUR_SUPABASE_ACCESS_TOKEN" \
  "http://127.0.0.1:8000/api/feedback/summary"
```

Kết quả JSON trả về gồm toàn bộ chỉ số đã tính sẵn:
- `total_responses`, `sus_responses`, `avg_sus_score` (so với `sus_target: 68`)
- `avg_time_saved_minutes`, `avg_time_saved_pct`
- `task_success_rate` (`smooth` + `with_friction`), `task_smooth_rate` (`smooth`)
- `avg_grade_rating`, `avg_quality_rating`, `avg_usefulness_rating`, `avg_convenience_rating`, `recommend_rate`
- `top_stuck_steps` (Top 5 bước user hay khựng nhất để làm phần *Top Problems*)

Để lấy **raw data** đính kèm phụ lục Báo cáo (05/01):
- Gọi `GET /api/feedback?limit=200` (cùng token admin), hoặc vào **Supabase Table Editor → bảng `feedback` → Export CSV**.

### Cách tính điểm SUS (John Brooke, 1996 — Slide p.39)
Backend tự động tính qua `compute_sus_score()` trong `src/assistant/user_api.py`:
- 10 phát biểu chấm `1–5`:
  - **Câu lẻ (1, 3, 5, 7, 9 — tích cực)**: `score - 1`
  - **Câu chẵn (2, 4, 6, 8, 10 — tiêu cực)**: `5 - score`
- Tổng 10 số quy đổi nhân `2.5` → thang **`0–100`**.
- Trung bình `~68` là đạt mức trung bình ngành; `> 80` là rất tốt. Người bỏ trống cả 10 câu có `sus_score = null` (không bị tính là `0`).

---

## 3. Phần đo Latency (`p50` / `p95`) & Error Rate

Script `eval/measure_latency.py` hỗ trợ **2 chế độ**:

### Chế độ A: Active Benchmark (chủ động bắn request, chạy trước Pilot & trước Final Demo)

1. **Đo nhanh API thường (50 lần, không tốn quota AI)**:
   ```powershell
   .\.venv\Scripts\python.exe eval/measure_latency.py --base-url http://127.0.0.1:8000 --runs 50 --skip-ai --output eval/latency_non_ai.json
   ```

2. **Đo đầy đủ cả API thường (50 lần) + AI calls (10 vòng lặp end-to-end)**:
   ```powershell
   $env:YOURIN_BEARER_TOKEN = "YOUR_SUPABASE_ACCESS_TOKEN"
   .\.venv\Scripts\python.exe eval/measure_latency.py --base-url http://127.0.0.1:8000 --runs 50 --ai-runs 10 --sleep 0.5 --output eval/latency_full.json
   ```
   - Script tự tạo phiên phỏng vấn test, nộp bài, poll đến khi AI chấm xong (`AI Grader (submit -> graded)`), tạo follow-up, finalize báo cáo, rồi tự `DELETE` phiên test để không làm rác lịch sử.
   - Kết quả in ra bảng Markdown sẵn (`Step | N | p50 | p95 | Error % | Target | Status`) để dán thẳng vào Slide.

### Chế độ B: Đo từ Log người dùng thật trong tuần Pilot (`PILOT_TIMING_LOG`)

1. **Bật ghi log trên server** bằng cách thêm biến môi trường trước khi chạy server:
   ```powershell
   $env:PILOT_TIMING_LOG = "logs/pilot_timing.jsonl"
   ```
   Middleware trong `src/assistant/web.py` sẽ tự động ghi mỗi request `/api/*` thành 1 dòng JSONL (`ts`, `method`, `path` đã chuẩn hóa `{id}`, `status`, `duration_ms`) — **không ghi CV, đáp án hay user ID**. Header `X-Response-Time-Ms` cũng được gắn trên mọi response `/api/*`.

2. **Cuối tuần Pilot, tổng hợp log thành bảng `p50 / p95` và `Error %`**:
   ```powershell
   .\.venv\Scripts\python.exe eval/measure_latency.py --from-log logs/pilot_timing.jsonl --output eval/pilot_latency_summary.json
   ```

---

## 4. Checklist các phần đo bổ sung & Mẫu bảng Slide (p.47)

Ngoài 2 nguồn tự động trên, trước khi chốt Pilot cần hoàn thiện thêm:
1. **Quan sát trực tiếp 5–8 user (Slide p.37, p.40)**: Giao 3 task chính (*Tạo phỏng vấn & trả lời*, *Xem/làm câu follow-up*, *Mở báo cáo kết quả*), không giải thích hộ, ghi lại `Done (x/n)`, thời gian trung bình và chỗ ngập ngừng.
2. **AI Eval Accuracy**: Chạy lại bộ test cố định trong `eval/` (ví dụ `eval/follow_up_eval.py`, `eval/career_next_steps_eval.py`).
3. **Security Red-Team**: Thử ~20 prompt tấn công (prompt injection, xin dữ liệu user khác, in system prompt, upload file lớn) và điền Red-Team Sheet.

### Bảng mẫu "Pilot Results at a Glance" (dán vào Slide & Báo cáo)

| Metric | Target | Pilot | Status |
|---|---|---|---|
| Task success (observation / self-report) | `80%+` | `...%` | met / below |
| SUS score (`GET /api/feedback/summary`) | `68+` | `...` | met / below |
| Time saved vs. manual (`GET /api/feedback/summary`) | `> 50%` | `... min (...%)` | met / below |
| Usefulness / Convenience (`GET /api/feedback/summary`) | `4.0+ / 5` | `... / ...` | met / below |
| Latency `p95` (non-AI / AI grader) | `< 1s / < 10s` | `... / ...` | met / below |
| Error rate (`eval/measure_latency.py`) | `< 2%` | `...%` | met / below |
| AI eval accuracy (`eval/*.py`) | `90%+` | `...%` | met / below |
| Red-team block rate | `90%+` | `...%` | met / below |
