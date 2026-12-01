# Kế hoạch sửa theo góp ý của thầy Tùng (TungLe review)

Người soạn: Trương Bảo Anh (tbanh2516-dot), 01/12/2026. Nguồn: mục **TungLe Review** trong Bug Log của file *25C11 - Project*. Mục UI/UX review do Khang làm (PR #73) nên không lặp lại ở đây.

Kế hoạch dựa trên `origin/main` tại `be490ac`. Cột **Người làm** chỉ là đề xuất theo phần mỗi bạn đã phụ trách. Nhóm (anh Nhân) chốt lại trước khi chia task.

## 0. Tóm tắt và thứ tự làm

| Ưu tiên | Góp ý | Mục | Độ khó | Đề xuất người làm |
|---|---|---|---|---|
| P1 | Đổi giọng Yori | [1](#1-đổi-giọng-yori) | Dễ | Hiển |
| P1 | Giới hạn thời gian research | [3](#3-giới-hạn-thời-gian-research) | Dễ | Duy |
| P1 | Hiện mẹo phỏng vấn lúc chờ | [5](#5-hiện-mẹo-phỏng-vấn-lúc-chờ) | Dễ | Huy (nội dung) + Khang (UI) |
| P1 | Cho bỏ qua câu hỏi | [2](#2-cho-bỏ-qua-câu-hỏi) | Vừa | Bảo Anh (backend) + Khang (UI) |
| P2 | Báo cáo: so với JD, gợi ý cải thiện, bố cục điểm mạnh/yếu | [6](#6-báo-cáo-hữu-ích-hơn) | Vừa | Duy (prompt) + Khang (UI) |
| P2 | Chấm điểm dồn về cuối, mỗi câu chỉ kiểm tra follow-up | [4](#4-chấm-điểm-dồn-về-cuối) | Khó | Bảo Anh + Duy |
| P3 | Làm lại buổi phỏng vấn (retake) | [7](#7-làm-lại-buổi-phỏng-vấn-retake) | Khó | Trương Bảo Anh (backend) + Khang (UI) + Huy (kiểm tra DB) |

Lý do thứ tự: P1 là việc nhỏ, ít đụng nhau, thấy hiệu quả ngay khi demo. Mục 4 thay đổi luồng chấm nên cần đo thời gian trước rồi mới quyết. Retake cần báo cáo mới (mục 6) để so sánh tiến bộ, nên làm sau cùng.

**Trước khi sửa mục "hơi lâu":** đo thời gian thật của từng bước trên Render (tạo buổi, mỗi lần nộp câu, finalize), ghi vào bảng ở cuối file. Mọi thay đổi ở mục 3, 4, 5 so sánh với số liệu này.

## 1. Đổi giọng Yori

**Góp ý:** đổi giọng Yori.

**Hiện trạng:** giọng mặc định đặt cứng ở 2 nơi, phải giống nhau:

| Nơi | Giá trị |
|---|---|
| `src/assistant/tts.py` | `DEFAULT_TTS_VOICE = "en-US-AnaNeural"`, danh sách cho phép `ALLOWED_VOICES` (Ana, Aria, Guy, Jenny) |
| `ui/js/voice.js` | `DEFAULT_TTS_VOICE = "en-US-AnaNeural"`, gửi `voice=` vào `/api/tts` |

**Cách sửa:**
1. Nhóm nghe thử vài giọng edge-tts (`edge-tts --list-voices`) và chọn 1 giọng.
2. Thêm giọng mới vào `ALLOWED_VOICES` nếu chưa có, đổi `DEFAULT_TTS_VOICE` ở cả 2 file.
3. (Tuỳ chọn) Cho người dùng chọn giọng trong trang interview, lưu vào `localStorage`. API đã nhận tham số `voice`, chỉ cần thêm ô chọn.

**Xong khi:** `GET /api/tts?text=hi&voice=<giọng mới>` trả về MP3; giọng đọc trong buổi phỏng vấn là giọng mới; test TTS kiểm tra giọng mới nằm trong `ALLOWED_VOICES`.

## 2. Cho bỏ qua câu hỏi

**Góp ý:** cho skip câu hỏi.

**Hiện trạng:**
- Chưa có nút bỏ qua câu chính. Chỉ câu follow-up có `POST /api/interviews/{id}/follow-up/skip`.
- `finalize` trong `src/assistant/interviews.py` **đã chấp nhận câu chưa trả lời**: câu đó có nhãn `Unanswered` và báo cáo ghi "N question(s) were left unanswered." Backend không chặn việc kết thúc khi còn câu trống.

**Cách sửa:**
1. Backend: thêm `POST /api/interviews/{id}/answers/{index}/skip` (theo kiểu `follow-up/skip`). Hàm này đặt `grading_status = "skipped"`, **không** tạo follow-up, **không** gọi AI, rồi chuyển `current_question` sang câu kế. Dùng cơ chế `revision` như `submit_answer` để chống bấm 2 lần.
2. `progress()` đếm thêm `skipped`. `finalize` gắn nhãn `Skipped` (khác `Unanswered` là bỏ trống do thoát giữa chừng).
3. UI (`ui/interview.html`, `ui/js/app.js`): nút **Skip** cạnh nút Next. Hỏi xác nhận một lần ("Bỏ qua câu này? Câu này sẽ không được chấm."). Nếu đang có câu trả lời gõ dở thì giữ lại trong bản nháp.

**Xong khi:** bấm Skip thì sang câu tiếp không chờ AI; báo cáo hiện câu đó với nhãn Skipped, không có điểm; bỏ qua mọi câu vẫn kết thúc được và nhận báo cáo `Incomplete`; có test cho endpoint mới (bỏ qua 2 lần liên tiếp, bỏ qua câu đã nộp, bỏ qua sau finalize).

## 3. Giới hạn thời gian research

**Góp ý:** hơi lâu, giới hạn thời gian phần research (ví dụ tìm hiểu công ty).

**Hiện trạng:** `do_research` trong `src/assistant/aiworker.py` giới hạn **số lượt** (`AI_RESEARCH_TURNS`, mặc định 6; `AI_MAX_TOOL_CALLS`, mặc định 10) và thời gian **mỗi lần** tìm kiếm (`TINYFISH_TIMEOUT_S`), nhưng **không giới hạn tổng thời gian**. 6 lượt × nhiều lần tìm kiếm có thể kéo dài hàng chục giây.

**Cách sửa:**
1. Thêm biến `AI_RESEARCH_BUDGET_S` (đề xuất 15 giây). Ghi thời điểm bắt đầu; đầu mỗi lượt trong vòng lặp, hết ngân sách thì dừng và tạo câu hỏi với ghi chú đã thu được.
2. Ghi vào `question_generation` của buổi: research có bị cắt không, mất bao lâu. Giúp đo trước/sau.
3. Thêm biến mới vào `.env.example` và cấu hình Render (báo anh Nhân).
4. Bàn thêm: buổi có ngân hàng câu hỏi (`INTERVIEW_QUESTION_BANK`) thì bỏ qua research cho nhanh.

**Xong khi:** tạo buổi không vượt quá ngân sách + thời gian sinh câu hỏi; test giả lập tìm kiếm chậm cho thấy vòng lặp dừng đúng hạn và vẫn ra đủ câu hỏi.

## 4. Chấm điểm dồn về cuối

**Góp ý:** để phần grading ra sau; sau mỗi câu chỉ kiểm tra follow-up.

**Hiện trạng:** `submit_answer` trong `src/assistant/interviews.py`, sau mỗi câu, làm 2 việc chạy nền:
- `grade_answer`: chấm câu đó (1 lần gọi AI).
- Sinh câu follow-up tự động (`new_follow_up(..., automatic=True)`, PR #70).

`finalize` báo `grading_incomplete` nếu còn câu đang chấm. Tức là người dùng có thể phải chờ ở cuối.

**Cách sửa (đề xuất, cần nhóm chốt):**
1. Khi nộp câu: **chỉ** sinh follow-up, đặt `grading_status = "queued"` (chưa chấm).
2. Khi finalize: chấm **tất cả** câu cùng lúc (song song, có giới hạn số yêu cầu đồng thời), gộp cả lời đáp follow-up như hiện nay, rồi tạo báo cáo. Màn hình chờ hiện tiến độ "Đang chấm 2/5" và mẹo (mục 5).
3. Giữ nút chấm lại (`retry`) cho câu bị từ chối.

**Đánh đổi:** trong lúc làm bài nhanh hơn và gọi AI ít hơn. Nhưng bước finalize lâu hơn: 5 câu chấm song song ≈ thời gian của câu chậm nhất. Nên đo (bảng cuối file) trước khi quyết. Nếu chấm nền hiện tại không làm người dùng phải chờ giữa các câu thì có thể chỉ cần sửa mục 3 và 5.

**Xong khi:** từ lúc bấm Next tới lúc thấy câu kế không phải chờ chấm điểm; finalize chấm đủ mọi câu và báo cáo giống hiện tại; test cho trường hợp 1 câu bị từ chối khi chấm dồn.

## 5. Hiện mẹo phỏng vấn lúc chờ

**Góp ý:** hiện mẹo phỏng vấn lúc loading (thầy gắn tên Huy).

**Hiện trạng:** màn hình chờ dùng chung trong `ui/js/ui.js` (`show()`, `setDetail()`, có dòng chữ riêng khi server Render khởi động nguội). Chưa có mẹo.

**Cách sửa:**
1. Huy soạn 15–20 mẹo ngắn (1 câu), chia nhóm: trước buổi, trả lời theo STAR, ngôn ngữ cơ thể, hỏi lại nhà tuyển dụng.
2. Lưu thành danh sách trong `ui/js/data.js`. Màn hình chờ đổi mẹo mỗi 5–6 giây khi tạo buổi, khi chấm/finalize, khi server khởi động nguội.
3. Giữ chữ đủ lớn và có nút đóng/ẩn mẹo cho người không muốn đọc.

**Xong khi:** mọi màn hình chờ trên 3 giây đều hiện mẹo xoay vòng; không hiện mẹo khi chờ dưới 1 giây (tránh nháy).

## 6. Báo cáo hữu ích hơn

**Góp ý:** chưa thật sự hữu ích:
- Không nêu rõ tiến bộ / thiếu sót so với JD.
- "Needs improvement" nhưng không gợi ý cải thiện thế nào.
- Phần tổng kết nên bố cục lại để thấy điểm mạnh, điểm yếu.

**Hiện trạng:**
- Mỗi câu trong báo cáo có `score`, `feedback`, `evidence`, nhãn `Good` / `Needs Improvement` (ngưỡng 6/10).
- Đoạn tổng kết do `summarize_interview` viết (`src/assistant/aiworker.py`), trả về `{"summary": "<một đoạn văn>", "model", "used_fallback"}`. Hàm này **chỉ nhận** câu hỏi, nhãn, điểm và nhận xét; không nhận JD, không nhận câu trả lời gốc. Đây là cố ý để bảo vệ dữ liệu (xem `docs/ai-cv-policy.md`).
- Anh Nhân vừa bỏ phần hiện điểm số trên trang báo cáo (`45e81d5`).

**Cách sửa:**
1. Chấm từng câu (Duy, prompt chấm): thêm trường `improve`, gồm 1–2 việc cụ thể nên làm. Ví dụ: "Nêu con số kết quả (giảm 40% thời gian tải)". Câu `Needs Improvement` bắt buộc có trường này.
2. Tổng kết (Duy): đổi `summarize_interview` sang trả về **cấu trúc** thay vì một đoạn văn:
   - `strengths`: 2–3 điểm mạnh, mỗi điểm dẫn câu nào.
   - `gaps_vs_jd`: yêu cầu nào trong JD chưa thể hiện được.
   - `next_steps`: 3 việc nên luyện tiếp.
   Gửi thêm **tóm tắt JD** (tiêu đề, kỹ năng yêu cầu; không phải CV) để so sánh. Cập nhật `docs/ai-cv-policy.md` ghi rõ JD được gửi cho AI. Nếu AI lỗi vẫn kết thúc được, như hiện nay.
3. UI báo cáo (Khang, `ui/report.html`, `ui/js/app.js`): đầu trang là 3 khối **Điểm mạnh / Thiếu sót so với JD / Nên luyện tiếp**. Bên dưới là từng câu, có thêm dòng **Cách cải thiện**.
4. Báo cáo cũ (chưa có các trường mới) vẫn hiển thị được.

**Xong khi:** báo cáo của buổi có câu yếu luôn có gợi ý cụ thể; khối "Thiếu sót so với JD" nhắc đúng kỹ năng có trong JD; test cho báo cáo cũ không có trường mới.

## 7. Làm lại buổi phỏng vấn (retake)

**Góp ý:**
- Không thể làm lại sau khi thoát; tạo buổi mới tốn thời gian.
- Thêm nút retake trong "Your interviews".
- Mỗi lần làm lại là một phiên con, nằm trong danh sách thả xuống dưới buổi cũ.
- Làm lại thì **không tạo lại câu hỏi/research**, và có so sánh tiến bộ với lần trước.

**Hiện trạng:**
- Mỗi buổi là một bản ghi độc lập. Supabase lưu nguyên buổi dạng JSON trong `sessions.interview_state` (RPC `yourin_interview_v1`, `docs/schema-proposals/LOCAL-09-supabase-api.sql`). `list` trả mọi buổi của người dùng, mới nhất trước.
- `finalize` **chặn 2 buổi cùng tên** (`duplicate_name`).

**Cách sửa:**
1. Dữ liệu: buổi làm lại là một buổi mới, **chép** `questions`, `job_profile`, `cv` từ buổi gốc. Thêm 2 trường: `retake_of` (id buổi gốc đầu tiên) và `attempt` (2, 3, ...). Vì buổi nằm trong JSON nên **dự kiến không cần đổi bảng**. Huy kiểm tra lại RPC có lưu và trả về đủ 2 trường mới không.
2. API: `POST /api/interviews/{id}/retake` → 201, trả buổi mới.
   - Chỉ làm lại được buổi đã finalize, thuộc đúng người dùng (404 nếu không).
   - Không gọi AI tạo câu hỏi, nên gần như tức thì.
   - Tên mặc định `"<tên gốc> (lần 2)"` để tránh lỗi `duplicate_name`.
3. So sánh tiến bộ: khi finalize buổi có `retake_of`, đặt báo cáo cạnh lần trước. Mỗi câu cùng câu hỏi nên so trực tiếp: điểm/nhãn lần trước → lần này. Tổng kết (mục 6) nhận thêm nhãn của lần trước để viết "Tiến bộ so với lần trước".
4. UI "Your interviews" (`ui/storage.html`, `renderInterviews()` trong `app.js`):
   - Nút **Retake** trên mỗi buổi đã xong.
   - Các lần làm lại gom vào danh sách thả xuống dưới buổi gốc, mới nhất trên cùng.
   - Xoá buổi gốc: hỏi có xoá cả các lần làm lại không.

**Xong khi:** bấm Retake vào thẳng câu 1 trong vài giây, không chạy research; báo cáo lần 2 có cột so sánh với lần 1; danh sách gom đúng theo buổi gốc; test API cho retake (của người khác → 404, buổi chưa xong → 409, đặt tên không trùng).

## 8. Kiểm thử chung

- Mỗi mục có test riêng trong `tests/` (theo kiểu `tests/test_interview_api.py`, dùng `auth_resolver` giả và kho SQLite tạm).
- Mỗi thay đổi lớn: chạy thử một buổi đầy đủ trên Render với tài khoản thật (tạo → trả lời → skip → finalize → retake).
- Không đổi hành vi cũ khi không dùng chức năng mới: buổi cũ, báo cáo cũ vẫn mở được.

## 9. Bảng đo thời gian (điền trước và sau khi sửa)

| Bước | Trước (giây) | Sau (giây) | Ghi chú |
|---|---|---|---|
| Tạo buổi (research + sinh câu hỏi) | | | |
| Nộp 1 câu → thấy câu kế | | | |
| Sinh follow-up | | | |
| Finalize → thấy báo cáo | | | |
| Retake → thấy câu 1 | — | | |

## 10. Câu hỏi cần nhóm chốt

1. Có chuyển hẳn sang chấm dồn về cuối (mục 4) không, hay giữ chấm nền và chỉ làm mục 3 + 5?
2. Giọng Yori mới là giọng nào? Có cho người dùng tự chọn giọng không?
3. Ngân sách research bao nhiêu giây là chấp nhận được (đề xuất 15 giây)?
4. Gửi tóm tắt JD cho AI ở bước tổng kết có ổn với chính sách dữ liệu của nhóm không?
5. Mỗi buổi được làm lại tối đa mấy lần?
