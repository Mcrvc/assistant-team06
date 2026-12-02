# Bối cảnh & Quy tắc làm việc Yourin (`AGENTS.md`)

Cập nhật: 02/12/2026 (đã gộp bối cảnh mới với các nguyên tắc còn hiệu lực từ `AGENTS.md` cũ).  
Người yêu cầu: **Trần Bảo Anh**, GitHub `Tba0407`, khác với thành viên **Trương Bảo Anh**. Trao đổi bằng tiếng Việt đơn giản, dễ hiểu.

## 1. Việc cần làm trong lượt tiếp theo

Hãy đọc bối cảnh và các file liên quan, rồi **lên kế hoạch kỹ thuật**, chưa triển khai. Mục tiêu là cải thiện đồ án theo góp ý của giảng viên ở mục 3. Giải thích bằng tiếng Việt dễ hiểu, nói rõ thay đổi nào cần backend, frontend, AI hoặc database và vì sao. Chỉ hỏi những chỗ ảnh hưởng đáng kể đến hành vi sản phẩm.

File này là tài liệu bối cảnh và quy tắc làm việc, không tự cấp quyền merge, deploy, thay database hay gửi tin nhắn cho nhóm. Nhận xét của giảng viên là đầu vào để lên kế hoạch; các lựa chọn chưa rõ cần được xác nhận trước khi triển khai.

## 2. Phiên bản làm căn cứ

- Repo: <https://github.com/Mcrvc/assistant-team06>.
- Thư mục trên máy: `C:\Users\Anh\Documents\ComputationalThinking\Team\assistant-team06`.
- Đã fetch và đọc `origin/main` ở commit **`be490ac`**, merge PR #73 từ `frontend`. File này được cập nhật trên nhánh tài liệu `docs/antigravity-planning-context` bắt đầu từ commit đó.
- Main đã chứa follow-up và bản sửa `f8ebd93`: báo cáo hai cột, bỏ mục “Evidence used for this score”, sửa callback giọng đọc cũ dừng lượt đọc mới.
- Main mới hơn đã **ẩn điểm số ở giao diện báo cáo và trạng thái câu hỏi**, đổi lời tổng kết để không nhắc điểm số. Backend/schema vẫn giữ điểm để tính toán nội bộ. Đừng vô tình đưa số `/10` trở lại UI từ tài liệu hay ảnh cũ.
- Remote của các nhánh `feat/interview-follow-up`, `fix/follow-up-report-layout` và playtest cũ đã bị xóa. Không dùng tên nhánh cũ như nguồn code còn đang chờ ghép.
- Trước khi thực hiện kế hoạch ở một ngày khác, fetch và đối chiếu lại main. Không tự ghép toàn bộ nhánh của thành viên để lấy một hàm.

`README.md` và `docs/team.md` còn chứa lịch sử starter/lab cũ (ví dụ “UI chưa tích hợp” và phân công setup ban đầu) nên không phản ánh đầy đủ main hiện tại. Các ghi chú lịch sử nhánh backend sạch tháng 11 trước đây trong `AGENTS.md` đã được lược bỏ, chỉ giữ lại các nguyên tắc kỹ thuật và phối hợp còn hiệu lực bên dưới. Dùng code tại commit đã kiểm tra để xác nhận tính năng; các con số test trong tài liệu cũ chỉ là kết quả của phiên bản được ghi ở đó.

## 3. Góp ý mới của giảng viên

Nội dung dưới đây được diễn đạt lại từ ảnh người dùng gửi; chưa phải thiết kế đã chốt:

1. **Đổi giọng Yori.** Chưa chỉ định giọng thay thế.
2. **Cho bỏ qua câu hỏi.** Cần xác định áp dụng cho câu chính, câu phụ hay cả hai và báo cáo câu bị bỏ qua như thế nào.
3. **Thời gian chờ lâu.**
   - Giới hạn thời gian research, ví dụ tìm thông tin công ty.
   - Sau mỗi câu chỉ kiểm tra có cần follow-up; chuyển phần grading sang sau.
   - Có thể hiện các mẹo phỏng vấn ngắn trong lúc loading. Đây là đề xuất phụ, không thay cho việc giảm thời gian chờ thật.
4. **Kết quả chưa đủ hữu ích cho người luyện tập.**
   - Khó luyện lại sau khi đã thoát; tạo buổi mới tốn thời gian.
   - Chưa chỉ rõ năng lực đã đáp ứng hoặc còn thiếu so với JD.
   - Nhãn “Needs Improvement” chưa đi kèm hướng dẫn cụ thể để sửa.
   - Phần tổng kết cần bố cục rõ điểm mạnh, điểm yếu và việc cần luyện.
5. **Tổ chức lại retake.**
   - Có nút retake ngay trong danh sách “Your Interview”.
   - Mỗi lượt retake là một lần làm con của buổi gốc, xem qua danh sách xổ xuống thay vì các buổi rời rạc.
   - Retake dùng lại câu hỏi, không research/generate lại toàn bộ.
   - Có nhận xét tiến bộ so với lần trước.

Phân biệt: **Continue** mở lại lượt đang làm dở; **Retake** tạo lượt làm mới với đáp án và kết quả mới. Không đánh đồng hai hành vi hoặc xóa kết quả lượt trước.

## 4. Sản phẩm và phân công thực tế

Yourin là website luyện phỏng vấn theo mô tả công việc (JD), có thể kèm CV. Người dùng đăng nhập, tạo buổi, trả lời câu hỏi bằng gõ hoặc giọng nói, trả lời câu phụ khi cần, lưu/tiếp tục và xem nhận xét.

Các điểm phối hợp được dùng trong những lượt trước:

- Trần Bảo Anh: vòng đời phỏng vấn, lưu/tiếp tục, gọi AI, follow-up, kiểm tra bằng chứng và các sửa lỗi playtest đã được giao.
- Hiển: phần đăng nhập/Supabase Auth.
- Phúc Duy: module AI tạo câu hỏi, chấm và tổng kết.
- Huy: database/Supabase, schema và RPC.
- Khang: giao diện; main vừa nhận cập nhật giao diện từ nhánh frontend.
- Trương Bảo Anh: Profile/CV, lịch sử, báo cáo, khảo sát và các API liên quan.

Đây là điểm liên hệ theo lịch sử làm việc, không phải quyền tự sửa hoặc thay thế toàn bộ phần của người khác. Nếu kế hoạch cần thay contract chung, chỉ rõ phần cần thống nhất. Không tự gửi tin nhắn/comment cho thành viên.

## 5. Kiến trúc và nơi cần đọc

Backend dùng Python 3.10+, FastAPI/Uvicorn, Pydantic. Frontend là HTML/CSS/JavaScript thuần, không phải React. Website dùng Supabase Auth và Supabase Data API; SQLAlchemy/SQLite phục vụ chạy và kiểm thử cục bộ. Không tạo thêm hệ thống song song trong `backend/` hoặc `frontend/`.

| File/thư mục | Vai trò cần nắm |
|---|---|
| `ui/js/app.js` | Controller trang tạo buổi, phỏng vấn, lưu, follow-up, polling, report, retake, danh sách buổi; tìm theo `page === ...` |
| `ui/js/api.js`, `ui/js/auth-guard.js` | Gọi backend, lấy phiên Supabase, luồng khách/đăng nhập |
| `ui/js/voice.js`, `src/assistant/tts.py` | Yori đọc câu hỏi, Replay, nhận giọng nói và API TTS |
| `ui/js/ui.js` | Loading overlay, các dòng trạng thái và chờ server |
| `ui/interview.html`, `ui/storage.html`, `ui/report.html`, `ui/done-interview.html` | Các trang cần thay đổi cho skip/retake/report |
| `ui/css/styles.css` | Bố cục và responsive hiện có |
| `src/assistant/web.py` | REST endpoints, nối service và BackgroundTasks |
| `src/assistant/interviews.py` | `InterviewService`: tạo, lưu, nộp, chấm, follow-up, finalize |
| `src/assistant/interview_schemas.py` | Contract Pydantic; đang dùng `extra="forbid"`, thêm trường phải cập nhật schema |
| `src/assistant/interview_ai.py` | `TeamInterviewAI`, `SafeInterviewAI`, provider mẫu, nối code Duy |
| `src/assistant/aiworker.py` | Research, kế hoạch câu hỏi, tạo từng câu, chấm bằng rubric, tổng kết |
| `src/assistant/ai.py` | HTTP/model config, gọi NVIDIA và công cụ tìm kiếm |
| `src/assistant/interview_follow_up.py` | Quyết định hỏi thêm dựa trên phần thông tin thiếu |
| `src/assistant/question_bank.py` | Ngân hàng câu hỏi Supabase tùy chọn; không phải retake |
| `src/assistant/interview_runtime.py`, `interview_supabase.py`, `interview_store.py` | Chọn storage, RPC Supabase, repository SQLite và ghi có kiểm tra phiên bản |
| `src/assistant/auth.py`, `db.py`, `user_api.py` | Xác minh user, cấu hình Supabase, API CV/khảo sát và điểm nối khác |
| `docs/schema-proposals/LOCAL-09-supabase-api.sql` | Tài liệu RPC lưu buổi, không tự chạy lại trên Supabase chung |

## 6. Luồng hiện tại đã xác nhận từ code

### Tạo buổi

Form JD nhận văn bản/HTML/link hoặc thông tin nhập tay. Backend parse JD rồi lấy câu hỏi từ ngân hàng nếu bật và đủ dữ liệu; nếu không thì gọi AI. AI có bước research, lập kế hoạch và tạo câu hỏi. Không được giả định mọi buổi luôn có ba câu: planner hỗ trợ số lượng biến đổi, giới hạn backend tối đa 15. Mock mặc định thường trả ba câu.

`InterviewService.create()` lưu một buổi mới gồm JD, CV, danh sách câu hỏi/tiêu chí, các đáp án rỗng và metadata tạo câu hỏi. Khi retake hiện tại gọi lại create thì vẫn đi qua quá trình tạo câu hỏi này.

### Trong buổi

- Nộp câu chính lưu đáp án, tạo `grading_id`, đặt pending và dành chỗ cho quyết định follow-up.
- Endpoint nộp câu trong `web.py` thêm tác vụ **generate_follow_up trước, grade_answer sau** vào BackgroundTasks. Chúng chạy sau phản hồi HTTP; thứ tự này không có nghĩa hệ thống đã chuyển hết grading về cuối buổi.
- Nộp câu phụ hiện cũng tạo tác vụ chấm lại câu gốc bằng cả đáp án gốc và đáp án phụ. Mỗi câu gốc chỉ có một kết quả cuối, không tính câu phụ như một câu độc lập vào trung bình.
- `finalize()` hiện chặn nếu còn tác vụ chấm pending hoặc câu phụ bắt buộc chưa trả lời. Đề xuất “chấm ở cuối” phải thay cả điều phối tác vụ và điều kiện finalize, không chỉ đổi màn hình chờ.
- BackgroundTasks chạy trong process web, không phải hàng đợi bền vững. Phải tính trường hợp server khởi động lại, retry và tác vụ đang chạy bị mất.

### Follow-up

- Chọn lọc tối đa hai câu phụ mỗi buổi, một câu phụ cho mỗi câu chính kể cả khi sửa lại đáp án đã từng được chọn.
- Xét ba loại thiếu: hành động cá nhân, lý do lựa chọn, cách xác nhận kết quả.
- Lượt AI đầu xét thông tin theo tiêu chí. Khi có khoảng thiếu, lượt thứ hai kiểm tra độc lập và viết câu phụ. Có JSON Schema và kiểm tra trích dẫn nguyên văn. Không phải câu nào cũng luôn gọi hai lượt.
- Câu phụ đã được chọn/hiện là bắt buộc theo contract hiện tại. API skip câu phụ đang `ready` và tự động sẽ trả `409 follow_up_required`.
- UI chờ chọn câu phụ tối đa 15 giây rồi bỏ lượt chọn còn đang chạy và đi tiếp; kết quả về muộn không được chen vào câu khác. Đây không phải nút skip câu chính và không phải giới hạn thời gian research tạo buổi.
- Câu phụ dùng chung khung Yori, ô nhập, microphone và Replay; dữ liệu vẫn gắn với câu gốc.

### Báo cáo, skip và retake

- Báo cáo hiện có nhận xét từng câu, nhãn đánh giá và một đoạn `overall_comment`. UI ẩn điểm số; backend vẫn giữ `score`/`overall_score` và hiện dùng ngưỡng Good từ 6/10 (quy tắc nội bộ tạm, không tự đổi `grades.level` hay ngân hàng rubrics).
- Đầu vào tổng kết trong `finalize()` hiện là question/verdict/score/feedback. Không có JD hoặc đối chiếu lần trước trong danh sách được gửi vào summary; muốn nhận xét rõ theo JD cần thiết kế thêm dữ liệu phù hợp.
- Summary hiện là một đoạn văn; prompt yêu cầu không bullet/heading/JSON. Chỉ đổi HTML sẽ không tạo ra các mục điểm mạnh/thiếu sót/hành động có cấu trúc.
- Câu chưa nộp có thể được báo `Unanswered`. UI hiện chặn Next với ô trống; chưa có thao tác skip câu chính riêng phân biệt “chủ động bỏ qua” với “chưa làm”.
- `bindRetakeButton()` trong `app.js` hiện nằm ở report, POST `/api/interviews` với JD/CV rồi chuyển sang buổi mới. Luồng này tạo lại câu hỏi, chưa liên kết cha–con hoặc so sánh lần làm.
- Model `InterviewView` hiện không có trường group/parent/attempt cho retake. Danh sách đang hiển thị các buổi, chưa có nhóm lần làm xổ xuống theo buổi gốc.

### Giọng Yori

Hiện dùng `edge-tts`, giọng mặc định `en-US-AnaNeural`, qua `/api/tts`, có cache trong bộ nhớ. `tts.py` cho phép Ana/Aria/Guy/Jenny. `voice.js` có cấu hình giọng mặc định riêng và fallback SpeechSynthesis của trình duyệt. Khi đổi giọng cần kiểm tra cả client, server, allowlist, cache và fallback; giọng đọc Yori khác với speech-to-text của microphone và khác NVIDIA tạo nội dung.

## 7. Lưu trữ và các điều kiện phải giữ

- Nhóm thống nhất dùng **Supabase API**, không cần chuyển sang kết nối PostgreSQL trực tiếp hoặc xin database connection string để làm tính năng này. API chỉ dùng secret phía server.
- `auth.py` chỉ xác minh user qua `/auth/v1/user` của Supabase Auth; không tự tạo mật khẩu, cookie hay JWT riêng. Resolver giả chỉ dùng khi tiêm trong bài kiểm tra.
- Thiếu profile FK khi tạo buổi trả `409 account_not_found`; không tự tạo user.
- RPC `yourin_interview_v1` lưu trạng thái JSON trong `sessions.interview_state`; get/list dùng phần interview trong JSON làm nguồn đọc chính. Khi ghi, RPC còn cập nhật các bảng/cột quan hệ phục vụ truy vấn và báo cáo.
- Các bảng liên quan: `sessions`, `questions`, `session_questions`, `answers`, `grades`, `rubrics`; user ứng dụng nối qua `accounts` với UUID từ Supabase Auth. Có trigger đồng bộ user do Huy quản lý. Không đọc hàng user, không ghi dữ liệu cloud để test, không tự chạy lại SQL hoặc thay quyền/trigger.
- JSON có ID/owner, JD/CV, câu hỏi, đáp án, follow-up, trạng thái buổi, vị trí hiện tại, report, `revision`, `version` và mốc thời gian.
- `revision` bảo vệ thay đổi từ client; `version` bảo vệ ghi cạnh tranh với tác vụ nền. Không bỏ kiểm tra này để hết lỗi 409. Gửi lại yêu cầu vừa được lưu không được gây 409 hay tạo thêm câu hỏi/tác vụ chấm trùng (chỉ enqueue khi có job mới).
- Kết quả AI chỉ ghi khi mã tác vụ và trạng thái còn khớp; kết quả cũ không được ghi đè đáp án đã sửa hoặc kết quả mới.
- Kiểm tra chủ sở hữu trên server; không tin user ID, điểm hoặc nhãn đánh giá do frontend gửi.
- Bằng chứng bịa (`EvidenceRejected`) phải bị từ chối và lưu trạng thái rejected / không có điểm, không thay bằng điểm mẫu. Việc đã bỏ mục xem evidence ở UI không có nghĩa bỏ kiểm tra/lưu evidence.
- Retake phải giữ nguyên lịch sử lần trước. Cần quyết định snapshot câu hỏi/rubric/JD, mã nhóm và lần làm; đừng chỉ đặt tên “Retake ...” rồi coi là đã có quan hệ dữ liệu.
- Thêm trường vào JSON không tự đảm bảo API/storage hỗ trợ: kiểm tra schema nghiêm ngặt, RPC, list/get, dữ liệu cũ và báo cáo cũ. Nếu cần SQL migration, soạn để Huy review, không tự chạy trên cloud.

## 8. Những điểm cần kế hoạch giải quyết hoặc hỏi lại

Đây là danh sách đầu vào để Antigravity lập kế hoạch, không phải lựa chọn triển khai bắt buộc:

1. Giọng mới là giọng nào, ngôn ngữ nào? Cần người dùng nghe thử các lựa chọn trước khi chốt không?
2. Skip câu chính hay cả follow-up? Có thể quay lại trả lời không? Câu skip ảnh hưởng tỷ lệ hoàn thành, nhận xét và so sánh tiến bộ thế nào?
3. “Grading ra sau” là sau toàn bộ buổi hay một giai đoạn người dùng bấm xem báo cáo? Làm sao vẫn hỏi thêm nhanh và chỉ chấm kết quả cuối cùng một lần?
4. Giới hạn thời gian nào cho research, tạo câu hỏi và follow-up? Đo từng bước trước. Timeout mỗi HTTP call và giới hạn số vòng/tool call hiện có không tự đảm bảo tổng thời gian chờ của toàn bộ buổi. Cần fallback rõ ràng khi hết ngân sách thời gian.
5. Loading tips lấy từ nội dung duyệt sẵn hay AI? Không nên thêm một lời gọi AI chỉ để làm loading chậm hơn.
6. Retake cả buổi hay chỉ câu yếu? Có áp dụng cho buổi đang dở không? JD/CV thay đổi thì còn được coi là cùng nhóm để so sánh không?
7. Tái sử dụng câu hỏi và rubric gốc thế nào để không research lại? Follow-up của lần làm mới được chọn lại theo đáp án mới hay dùng lại câu phụ cũ?
8. So sánh với lần đầu hay lần gần nhất? Dùng cùng tiêu chí và ví dụ từ đáp án để chỉ rõ cải thiện/còn thiếu; đừng suy ra tiến bộ chỉ từ điểm số hoặc so hai bộ câu hỏi khác nhau.
9. Cấu trúc summary/report mới cần những trường gì để nêu yêu cầu JD, điểm đã thể hiện, khoảng thiếu, gợi ý sửa cụ thể và việc nên luyện tiếp? Nội dung nào phải có căn cứ từ đáp án?
10. Đưa buổi cũ chưa có metadata retake vào danh sách mới thế nào? Phân trang/list có cần đổi không? Tách migration/triển khai backend và frontend để dữ liệu cũ vẫn mở được.

Kế hoạch mong đợi có: hiện trạng đã kiểm chứng; phạm vi từng giai đoạn; file/API/schema dự kiến; thứ tự và phụ thuộc giữa các việc; lựa chọn cần chốt; tiêu chí hoàn thành có thể thử lại; rủi ro dữ liệu/độ trễ và cách quay lại phiên bản trước. Không tự đặt deadline sản phẩm hoặc ngưỡng chất lượng như thể nhóm đã thống nhất.

## 9. Cấu hình, chạy và kiểm tra

Không có khóa hoặc mật khẩu trong tài liệu này. Tên biến tham khảo trong `.env.example`; không đọc/in toàn bộ `.env`, đưa khóa vào prompt, log hay commit.

- Supabase: `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, `SUPABASE_JWKS_URL`.
- AI: `NVIDIA_API_KEY` hoặc đường cấu hình `LLM_API_KEY`, `NVIDIA_MODEL`, `INTERVIEW_AI_PROVIDER`, `INTERVIEW_AI_TIMEOUT_S`, `AI_TIMEOUT_S`, `AI_MAX_TOKENS`.
- Research: `TINYFISH_API_KEY`, `TINYFISH_TIMEOUT_S`, `AI_RESEARCH_TURNS`, `AI_MAX_TOOL_CALLS`, cùng retry/delay trong code. Đọc code để xác nhận biến nào được sử dụng tại bước nào.
- CV: `INTERVIEW_ALLOW_CV_TO_AI`; module có che dữ liệu cá nhân nhưng không được tự dùng CV thật để thử.
- Storage: `INTERVIEW_STORAGE=auto` hoặc `supabase`; để chạy local chọn `INTERVIEW_LOCAL_STORAGE=1`, `INTERVIEW_DB_PATH` là file SQLite. AI offline dùng `INTERVIEW_AI_PROVIDER=mock`.
- Ngân hàng câu hỏi: `INTERVIEW_QUESTION_BANK`, `INTERVIEW_BANK_DOMAIN`, `INTERVIEW_BANK_LIMIT`. Dùng bank không thay thế việc lưu lại đúng bộ câu hỏi của buổi gốc khi retake.

Lệnh PowerShell từ repo, sau khi cấu hình môi trường phù hợp:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[web,dev,browser-test]"
.\.venv\Scripts\python.exe -m assistant --ui --port 8002
# Website: http://127.0.0.1:8002/ ; API thử: http://127.0.0.1:8002/docs

.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m pytest -m slow tests/test_interview_browser.py tests/test_follow_up_browser.py
```

Có thể dùng port khác nếu server cũ đang chạy. Không tự tắt/thay thế server 8001. Local mode vẫn cần hiểu phần cấu hình Auth; AI mock không tự tạo tài khoản đăng nhập giả cho ứng dụng. Các browser test tự dùng Auth/AI giả và SQLite tạm, không cần tạo tài khoản cloud để chạy chúng.

Tests quan trọng: `test_interviews.py`, `test_interview_api.py`, `test_interview_retries.py`, `test_interview_follow_up.py`, `test_interview_ai_summary.py`, `test_aiworker_grading.py`, `test_tts.py`, `test_parsing.py`, `test_question_bank.py`, hai bộ browser và `test_supabase_interview_storage.py`.

PostgreSQL RPC tests chỉ dùng localhost với DB tên `yourin_interview_test*` và biến `INTERVIEW_TEST_POSTGRES_URL`. Không trỏ bài test này vào Supabase chung. Workflow `.github/workflows/interview-backend.yml` chạy bộ mặc định, RPC trên PostgreSQL thử và browser bằng Chromium.

Trong lần sửa `f8ebd93`, đã qua 310 bài mặc định, 18 bài Chrome và CI. **Không xem đó là số liệu kiểm thử lại main `be490ac` ngày 02/12**: lượt hiện tại chỉ đọc code và viết tài liệu.

## 10. Lưu ý phối hợp và tài liệu đọc tiếp

- Giữ các thay đổi trong nhánh riêng, commit checkpoint sau từng phần đã kiểm tra. Cho phép push nhánh riêng để review, nhưng không tự merge `main`/`backend`, force-push, deploy, thay quyền/trigger hoặc ghi dữ liệu cloud để thử.
- Khi cần thay phần của Duy/Hiển/Huy/Khang/Trương, ghi rõ điểm nối cần sửa và tác động để review; tránh tự xây một bản Auth/AI/DB khác thay phần hiện có.
- Từng có sự cố merge cả nhánh thành viên làm mang theo code chưa sẵn sàng và thư mục sai cấu trúc. Tạo nhánh từ main mới nhất; đọc diff trước khi chia sẻ.
- Giữ tài liệu/lịch sử của người dùng đang có. Lúc bắt đầu viết file này có `docs/playtest-main-bug-report.md` chưa được track; không xóa hoặc gộp nhầm nó.

Đọc thêm theo nhu cầu:

- `docs/follow-up-report-fixes-2026-11-29.md`: sửa layout và callback giọng đọc.
- `docs/follow-up-ui-and-grading-2026-11-29.md`, `docs/interview-follow-up-handoff.md`: vòng đời và cách chấm chung câu phụ.
- `docs/follow-up-coverage-fix-stress-test.md`: chất lượng chọn follow-up còn có hỏi thừa/bỏ sót và lỗi provider; không gọi AI “bug-free” vì một lượt thử đã qua.
- `docs/ai-interface.md`, `docs/ai-cv-policy.md`: điểm nối AI và xử lý CV.
- `docs/interview-handoff.md`, `docs/schema-proposals/LOCAL-09-supabase-api.sql`: API/storage và bối cảnh phối hợp cũ, cần đối chiếu với code hiện tại.

Yêu cầu đầu ra tiếp theo: **đề xuất một kế hoạch thực tế cho đồ án môn học dựa trên main hiện tại và feedback giảng viên; chưa tự code**.
