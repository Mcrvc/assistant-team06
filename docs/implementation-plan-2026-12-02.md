# Kế hoạch kỹ thuật cuối cùng — Cải thiện Yourin (TungLe Review)

- **Trạng thái:** **Đã chốt quyết định sản phẩm — Sẵn sàng để AI triển khai.**
- **Căn cứ phiên bản:** `origin/main` commit `be490ac`. (Trước khi bắt đầu code, luôn `git fetch origin` và kiểm tra lại `origin/main`.)
- **Mục tiêu:** Xử lý đầy đủ các góp ý trong ảnh **TungLe Review** (trừ mục đổi giọng Yori tạm hoãn), đặt **Báo cáo huấn luyện hữu ích hơn** làm trọng tâm theo đặc tả `25C11 - Project`.

---

## 0. Các quyết định sản phẩm đã chốt

| Hạng mục | Quyết định đã chốt |
|---|---|
| **Ngôn ngữ báo cáo mới** | **Tiếng Anh** (đồng bộ toàn bộ UI và câu hỏi hiện tại). |
| **Skip câu hỏi** | Cho phép bỏ qua mà **không cần nhập gì** (không bị chặn ô trống, không gọi AI/follow-up). Phân biệt rõ `Skipped` (chủ động bỏ qua) với `Unanswered` (chưa làm / thoát sớm). |
| **Retake** | Luyện lại **toàn bộ buổi** (chỉ áp dụng cho buổi đã `finalized`), dùng lại nguyên bộ câu hỏi & rubric gốc (không research/generate lại). Gom nhóm dạng **xổ xuống (dropdown)** trong *Your Interviews*. Từ lần 3 trở đi so sánh tiến bộ với **lần gần nhất**. |
| **Tối ưu Grading & Chờ lâu** | **Chấm nền ngay sau khi chốt xong từng câu:** khi nộp câu chính chỉ chạy `generate_follow_up` trước; chỉ khi câu đó chốt xong (không cần follow-up, hoặc đã trả lời/skip follow-up) và người dùng sang câu tiếp theo thì mới chạy `grade_answer` nền đúng **1 lần duy nhất**. Kết hợp giới hạn tổng thời gian research (`AI_RESEARCH_BUDGET_S`) và xoay vòng mẹo phỏng vấn tĩnh lúc loading. |
| **Đổi giọng Yori** | **Tạm thời bỏ qua** trong đợt này. |

### Nguyên tắc bất biến phải giữ khi triển khai
- Giao diện **ẩn điểm số `/10`** (backend vẫn giữ điểm nội bộ để phân loại `Good >= 6/10` và tổng hợp).
- Giữ **Fabrication Guard**: `EvidenceRejected` → lưu trạng thái `rejected`, không gán điểm, không bịa trích dẫn.
- Giữ cơ chế bảo vệ ghi **`revision` (client, replay-safe)** và **`version` (background task)**.
- Dùng **Supabase Data API** qua RPC `yourin_interview_v1`; mọi trường JSON mới phải **optional có default** (vì `interview_schemas.py` bật `extra="forbid"`) để buổi cũ và báo cáo cũ vẫn mở được bình thường. Không tự chạy SQL hay ghi dữ liệu thử lên Supabase cloud.
- Không gửi CV thô vào bước tổng kết (`summarize_interview`) và không để lộ PII vào báo cáo; cập nhật `docs/ai-cv-policy.md` để ghi rõ chỉ gửi **tóm tắt JD** (tiêu đề, lĩnh vực, kỹ năng/mô tả công việc).

---

## 1. Lộ trình triển khai (4 giai đoạn)

```mermaid
flowchart LR
    P1["GĐ 1 (Trọng tâm): Báo cáo huấn luyện bám sát JD"] --> P2["GĐ 2: Retake cha-con & So sánh tiến bộ"]
    P1 --> P3["GĐ 3: Skip câu hỏi (không cần nhập gì)"]
    P3 --> P4["GĐ 4: Research time-budget + Chấm nền sau khi chốt câu + Loading tips"]
```

---

### Giai đoạn 1 (Trọng tâm): Báo cáo huấn luyện hữu ích hơn (Tiếng Anh)

**Mục tiêu:** Báo cáo cuối buổi phải trả lời được 3 điều: *(1) Ứng viên đã đáp ứng / còn thiếu gì so với JD*, *(2) Điểm mạnh, điểm yếu và việc cần luyện tiếp*, *(3) Câu nào `Needs Improvement` thì sửa cụ thể ra sao*.

#### 1.1 AI (`src/assistant/aiworker.py`, `src/assistant/interview_ai.py`)
- **Chấm từng câu (`grade_answer_with_evidence`):**
  - Thêm trường tùy chọn `improvement_tip: str | None` (hoặc `improve: str | None`) vào kết quả chấm: bắt buộc có khi `score < 6` (`Needs Improvement`), đưa ra **1–2 gợi ý cụ thể dựa trên chính câu trả lời và tiêu chí còn thiếu** (không viết câu trả lời mẫu chung chung).
  - Giữ nguyên kiểm tra trích dẫn nguyên văn `evidence`.
- **Tổng kết toàn buổi (`summarize_interview`):**
  - Mở rộng đầu vào nhận thêm tham số tùy chọn:
    - `job_profile` (chỉ truyền `title`, `company`, `domain`, `level`, tóm tắt `description` — **tuyệt đối không truyền CV**).
    - `items` gồm `question`, `criteria`, `verdict`/`label`, `score`, `feedback`, `improvement_tip`, kèm thông tin số câu `skipped` / `unanswered` / `rejected`.
  - Đổi prompt & parser để trả về **JSON có cấu trúc bằng tiếng Anh** (không nhắc điểm số `/10`), kèm **rule-based fallback** khi AI lỗi để không bao giờ chặn `finalize()`:
    ```json
    {
      "summary": "One concise paragraph overview (backward compatibility, no numeric scores).",
      "jd_alignment": {
        "met": [{"requirement": "...", "basis": "Q1 / ..."}],
        "gaps": [{"requirement": "...", "gap_detail": "..."}]
      },
      "strengths": ["..."],
      "weaknesses": ["..."],
      "practice_plan": ["..."],
      "unassessed_note": "Optional note if questions were skipped, unanswered, or rejected.",
      "model": "...",
      "used_fallback": false
    }
    ```
  - Cập nhật `docs/ai-cv-policy.md` ghi rõ tóm tắt JD được dùng ở bước tổng kết (còn CV thô vẫn không bao giờ được gửi).

#### 1.2 Backend & Schema (`src/assistant/interview_schemas.py`, `src/assistant/interviews.py`)
- Thêm trường optional (mặc định `None` / `[]`) để tương thích ngược với `extra="forbid"`:
  - `Grade`: `improvement_tip: str | None = None`
  - `ReportItem`: `improvement_tip: str | None = None`
  - `Report`:
    - `jd_alignment: JDAlignment | None = None` (`met`, `gaps`)
    - `strengths: list[str] = Field(default_factory=list)`
    - `weaknesses: list[str] = Field(default_factory=list)`
    - `practice_plan: list[str] = Field(default_factory=list)`
    - `unassessed_note: str | None = None`
- Trong `InterviewService.finalize()`:
  - Truyền `interview["job_profile"]` và danh sách `items` (bao gồm thông tin câu `skipped`/`unanswered`/`rejected`) vào `self.ai.summarize_interview(...)`.
  - Lưu các trường cấu trúc mới vào `report`, đồng thời vẫn điền `overall_comment = summary["summary"]`.

#### 1.3 Frontend (`ui/report.html`, `ui/js/app.js`, `ui/css/styles.css`)
- Bố cục đầu trang báo cáo (vẫn ẩn điểm số `/10`):
  - Khối **JD Alignment**: 2 cột *Demonstrated vs. JD* (`met`) và *Gaps vs. JD* (`gaps`).
  - Khối **Coaching Summary**: 3 mục rõ ràng *Strengths*, *Areas to Improve* (`weaknesses`), *Next Practice Steps* (`practice_plan`), kèm `unassessed_note` nếu có.
- Trên từng thẻ câu hỏi: nếu nhãn là `Needs Improvement` và có `improvement_tip`, hiển thị hộp **How to improve** ngay dưới phần feedback.
- **Tương thích ngược:** Nếu báo cáo cũ không có các trường cấu trúc mới, tự động hiển thị khối `overall_comment` như cũ.

---

### Giai đoạn 2: Tổ chức lại Retake cha–con & So sánh tiến bộ

**Mục tiêu:** Bấm Retake ngay trong *Your Interviews* hoặc *Report* → tạo ngay lượt làm con dùng lại nguyên bộ câu hỏi gốc (tức thì, không research/generate lại), gom gọn dạng dropdown, và so sánh tiến bộ với **lần gần nhất**.

#### 2.1 Backend & Schema (`interview_schemas.py`, `interviews.py`, `web.py`)
- Thêm metadata tùy chọn vào `InterviewView` (mặc định cho buổi cũ):
  - `root_interview_id: str | None = None` (`None` với buổi gốc, chứa ID của buổi gốc đầu tiên với mọi lượt retake)
  - `parent_interview_id: str | None = None` (ID của lượt ngay trước đó)
  - `attempt_number: int = 1`
- Thêm endpoint **`POST /api/interviews/{interview_id}/retake`** (trả `201 Created`, `CreatedInterview` hoặc `InterviewView`):
  - Kiểm tra quyền sở hữu (`owner_id` → `404` nếu không thuộc user).
  - Yêu cầu buổi nguồn đã `finalized` (nếu chưa xong → `409 not_finalized`, nhắc dùng **Continue**).
  - Xác định `root_id = source.get("root_interview_id") or source["id"]`; tính `attempt_number = max(attempt trong nhóm) + 1`.
  - Copy nguyên snapshot `job_profile`, `cv`, `questions` (kèm `criteria`, `rubric`, `reference`) từ buổi nguồn.
  - Khởi tạo `answers` rỗng, `follow_ups = []` (follow-up mới sẽ chọn lại theo câu trả lời mới), `status = "in_progress"`, `revision = 0`, `version = 0`, đặt tên mặc định `"<base_name> (Attempt N)"` để không đụng `duplicate_name`.
  - **Không gọi `parse_job_profile`, không research, không gọi `generate_questions`**.
- **So sánh tiến bộ khi `finalize()` lượt retake:**
  - Nếu buổi có `parent_interview_id` và buổi cha đã `finalized` với cùng bộ câu hỏi:
    - Với mỗi câu `i`, gắn thông tin lượt gần nhất vào `ReportItem.previous_attempt` (`{"label": ..., "feedback_summary": ...}`, không hiện điểm số trên UI).
    - Truyền cặp dữ liệu `(lần trước, lần này)` của từng câu vào `summarize_interview` để sinh `Report.retake_comparison`:
      - `compared_to_interview_id: str`
      - `compared_to_attempt: int`
      - `summary: str` (nhận xét tiến bộ tổng quan bằng tiếng Anh)
      - `improved_areas: list[str]` (những điểm đã cải thiện, có căn cứ từ câu hỏi/nhận xét)
      - `remaining_gaps: list[str]` (những điểm vẫn cần khắc phục)
- **Lưu trữ Supabase:** Metadata nằm trong JSON `sessions.interview_state`, không bắt buộc sửa bảng SQL ngay; kiểm tra kỹ `list` / `get` / `delete` giữ toàn vẹn dữ liệu cũ.

#### 2.2 Frontend (`ui/storage.html`, `ui/report.html`, `ui/js/app.js`, `ui/css/styles.css`)
- Trang **Your Interviews** (`storage.html`):
  - Gom các buổi cùng nhóm (`root_interview_id || id`) thành 1 mục cha, có **danh sách xổ xuống (dropdown/accordion)** hiển thị các lượt `Attempt 1`, `Attempt 2`, ... (mới nhất ở trên).
  - Phân biệt rõ 2 nút: **Continue** (cho lượt đang `in_progress`/`interrupted`) và **Retake** (cho buổi đã `finalized`, gọi `POST /api/interviews/{id}/retake` rồi chuyển thẳng vào `interview.html`).
- Trang **Report** (`report.html`):
  - Hiển thị khối **Progress vs. Previous Attempt** nếu `report.retake_comparison` tồn tại (và nhãn so sánh `Previous → Current` trên từng câu nếu có).
  - Đổi nút **Retake interview** sang gọi `POST /api/interviews/{id}/retake` thay vì `POST /api/interviews`.

---

### Giai đoạn 3: Cho phép bỏ qua câu hỏi (Skip — không cần nhập gì)

**Mục tiêu:** Người dùng có thể bỏ qua câu hỏi mà không cần điền gì, không bị chặn ô trống, không tốn AI, và báo cáo phân biệt rõ `Skipped` với `Unanswered`.

#### 3.1 Backend & Schema (`interview_schemas.py`, `interviews.py`, `web.py`)
- Mở rộng schema:
  - `AnswerState.grading_status` thêm `"skipped"`.
  - `ReportItem.label` thêm `"Skipped"`.
  - `Progress` thêm `skipped: int = 0`.
  - Cập nhật `progress()` để `answered` **không đếm nhầm** câu `skipped` (kể cả nếu giữ draft text).
- Thêm endpoint **`POST /api/interviews/{interview_id}/answers/{index}/skip`** (body `VersionedRequest` gồm `revision`, replay-safe):
  - Nếu câu đang có follow-up `ready` + `automatic` ở câu khác → `409 follow_up_required` (hoặc nếu chốt cho phép skip cả câu phụ thì nới `finish_follow_up(..., skip=True)` luôn).
  - Đặt `answers[index]` thành `grading_status = "skipped"`, `grading_id = None`, `grade = None`, `error_code = None`; invalidate follow-up của câu `index` (nếu có); tăng `current_question` sang câu tiếp theo.
  - **Không enqueue `generate_follow_up` và không enqueue `grade_answer`**.
  - Nếu người dùng quay lại câu đã skip và nộp câu trả lời, `submit_answer` ghi đè bình thường sang luồng nộp câu.
- Trong `finalize()`:
  - Câu `skipped` có `label = "Skipped"`, `score = None`, `feedback = "Question was skipped by the candidate."`, không tính vào trung bình điểm, được ghi nhận trong `notice` và `unassessed_note`.
  - Bỏ qua tất cả các câu vẫn finalize được và trả báo cáo `Incomplete`.

#### 3.2 Frontend (`ui/interview.html`, `ui/js/app.js`)
- Thêm nút **Skip** cạnh nút Next/Submit (cho phép bấm ngay cả khi ô trả lời đang trống).
- Hỏi xác nhận nhẹ (1 bước) hoặc bấm là chuyển thẳng sang câu tiếp theo theo `current_question` server trả về; cập nhật thanh tiến độ hiển thị trạng thái đã bỏ qua.
- Trên `report.html`: hiển thị badge `Skipped` riêng biệt với `Unanswered`.

---

### Giai đoạn 4: Giảm thời gian chờ (Research Time-Budget + Chấm nền sau khi chốt câu + Loading Tips)

**Mục tiêu:** Rút ngắn thời gian chờ tạo buổi, bỏ hoàn toàn tình trạng chấm thừa 2 lần, giữ tốc độ mở Report ở cuối buổi cực nhanh.

#### 4.1 Giới hạn tổng thời gian Research (`src/assistant/aiworker.py`, `.env.example`)
- Thêm biến môi trường `AI_RESEARCH_BUDGET_S` (ví dụ mặc định `15` giây).
- Trong `do_research()`: lưu `deadline = time.monotonic() + budget_s`; trước mỗi lượt vòng lặp và mỗi lượt gọi TinyFish kiểm tra thời gian còn lại, co `timeout_s = min(default_timeout, remaining)`.
- Khi hết ngân sách thời gian: **dừng research ngay**, dùng các ghi chú đã thu được (hoặc tạo câu hỏi thẳng từ JD nếu chưa có ghi chú), ghi thêm `research_seconds` và `research_truncated` vào `question_generation` (nhớ cho phép kiểu `float`/`int`/`bool`/`str` trong `InterviewView.question_generation`).

#### 4.2 Chấm nền ngay sau khi chốt xong từng câu (`src/assistant/web.py`, `src/assistant/interviews.py`)
- **Thay đổi điều phối so với hiện tại:**
  1. **`POST /api/interviews/{id}/answers/{index}` (`submit_answer`):**
     - Nếu câu này cần kiểm tra follow-up (`follow["status"] == "generating"`): **CHỈ enqueue `service.generate_follow_up(...)`**, **KHÔNG enqueue `service.grade_answer(...)` ngay**.
     - Nếu câu này không cần kiểm tra follow-up nữa (ví dụ đã đạt giới hạn 2 câu phụ trong buổi → `follow["status"] == "not_needed"`): người dùng sang câu tiếp theo ngay và **enqueue `service.grade_answer(...)` luôn** ở chế độ nền.
  2. **Bên trong `service.generate_follow_up(...)`:**
     - Nếu kết quả kiểm tra là **`not_needed` hoặc `unavailable`** (không hỏi thêm): sau khi lưu trạng thái và chuyển `current_question` sang câu kế tiếp, **lập tức chạy `self.grade_answer(...)` ngay trong cùng tác vụ nền đó** trong lúc người dùng đang làm câu tiếp theo!
     - Nếu kết quả là **`ready`** (có câu phụ): **chưa chấm**; đợi người dùng trả lời (hoặc skip/hết hạn) câu phụ.
  3. **`POST /api/interviews/{id}/follow-up/answer` và `/follow-up/skip`:**
     - Khi người dùng nộp đáp án phụ (hoặc skip câu phụ): người dùng chuyển sang câu kế tiếp và **lúc này mới enqueue `service.grade_answer(...)` đúng 1 lần duy nhất** (gộp cả đáp án chính + đáp án phụ nếu có).
- **Lợi ích đạt được:**
  - Sau mỗi câu chính chỉ ưu tiên kiểm tra follow-up → không tốn AI chấm thừa 2 lần.
  - Câu cũ được chấm âm thầm trong 30–60 giây người dùng đang làm câu mới → tới lúc kết thúc buổi hầu hết câu đã chấm xong, chỉ chờ nốt câu cuối.
  - Giữ nguyên cơ chế `version` CAS, `grading_id` guard, và `retry_follow_up_grade` / re-submit nếu server restart giữa chừng.

#### 4.3 Mẹo phỏng vấn lúc loading (`ui/js/data.js`, `ui/js/ui.js`, `ui/css/styles.css`)
- Thêm mảng tĩnh `INTERVIEW_TIPS` (15–20 mẹo ngắn tiếng Anh: STAR, lượng hóa kết quả, cách xử lý câu khó, hỏi ngược nhà tuyển dụng) vào `ui/js/data.js`.
- Trong `ui/js/ui.js`: chỉ hiện mẹo khi loading kéo dài quá 1 giây, xoay vòng mỗi 5 giây trên các màn hình chờ tạo buổi và chờ finalize. **Không gọi thêm AI.**

---

## 2. Checklist kiểm thử bắt buộc trước khi merge

- **GĐ 1 (Báo cáo mới):**
  - `test_interview_ai_summary.py`, `test_aiworker_grading.py`, `test_interviews.py`: kiểm tra đủ `jd_alignment`, `strengths`, `weaknesses`, `practice_plan`, `improvement_tip` cho `Needs Improvement`; không hiển thị số `/10` trên UI; fallback hoạt động khi AI lỗi; nạp JSON báo cáo cũ (không có trường mới) vẫn qua `InterviewView.model_validate()`.
- **GĐ 2 (Retake cha–con):**
  - `test_interview_api.py`, `test_interviews.py`: `POST /retake` trả `201`, **không gọi `generate_questions`**, buổi người khác → `404`, buổi chưa `finalized` → `409`, retake từ lượt retake vẫn trỏ đúng `root_interview_id`, tăng `attempt_number`, không lỗi `duplicate_name`, finalize sinh `retake_comparison` so với lượt gần nhất. Browser test kiểm tra dropdown ở `storage.html`.
- **GĐ 3 (Skip):**
  - Test skip khi ô trống, skip 2 lần liên tiếp (replay-safe), skip câu đã nộp, skip sau finalize (`409`), quay lại trả lời câu đã skip, bỏ qua toàn bộ câu vẫn finalize ra `Incomplete` với nhãn `Skipped`, và `progress().answered` không đếm nhầm câu `skipped`.
- **GĐ 4 (Thời gian chờ & Chấm nền chốt câu):**
  - Test `do_research` dừng đúng khi hết `AI_RESEARCH_BUDGET_S` và vẫn tạo đủ câu hỏi.
  - Test `submit_answer` khi cần check follow-up **không** gọi `grade_answer` ngay; nếu follow-up `not_needed` thì gọi `grade_answer` đúng 1 lần; nếu follow-up `ready` thì chỉ gọi `grade_answer` 1 lần duy nhất sau khi trả lời/skip follow-up.
- **Hồi quy toàn bộ:** Chạy xanh `.\.venv\Scripts\python.exe -m pytest` và 2 bộ browser test (`tests/test_interview_browser.py`, `tests/test_follow_up_browser.py`).
