# Triển khai TungLe Review — 02/12/2026

Nhánh làm việc: `feat/coaching-retakes`, bắt đầu từ main mới nhất đã fetch là
`be490ac`. Người dùng đã cho phép commit và push nhánh riêng để review;
chưa merge main hoặc deploy.
Kế hoạch làm căn cứ được lưu ở [implementation-plan-2026-12-02.md](implementation-plan-2026-12-02.md).

## Các phần đã triển khai

1. **Báo cáo huấn luyện bằng tiếng Anh.** Có JD Alignment, Strengths, Areas to
   Improve, Next Practice Steps, How to improve trên câu cần cải thiện, ghi rõ
   câu chưa được đánh giá. Giữ phần tổng kết cũ cho báo cáo cũ. Giao diện tiếp
   tục ẩn điểm số; evidence guard vẫn hoạt động.
2. **Retake theo nhóm.** Nút ở lịch sử và báo cáo, chỉ dùng cho buổi đã hoàn
   thành. Dùng lại snapshot JD/CV/câu hỏi/rubric; không parse, research hay tạo
   câu hỏi mới. Có Attempt 1/2/3 trong nhóm xổ xuống, Continue cho lượt đang
   dở và so sánh với lượt đã hoàn thành gần nhất có cùng câu hỏi.
3. **Skip không cần nhập.** Câu chính được ghi Skipped, không gọi AI, không
   tính như câu đã trả lời. Có thể quay lại nộp đáp án. Có thể bỏ qua câu phụ;
   lúc đó chấm đáp án chính. Bỏ qua toàn bộ vẫn tạo báo cáo Incomplete. Lịch sử
   và báo cáo hiển thị trạng thái bỏ qua riêng với Unanswered.
4. **Chấm nền sau khi chốt câu.** Nộp câu chính ưu tiên quyết định follow-up.
   Nếu cần hỏi thêm thì đợi xử lý câu phụ mới chấm chung một lần. Nếu không
   cần hỏi thêm thì chấm nền ngay. Có cơ chế claim tác vụ trước khi gọi AI,
   giữ CAS/revision/job ID và thử lại tác vụ bị ngắt bằng mã mới.
5. **Research budget và loading tips.** `AI_RESEARCH_BUDGET_S=15` mặc định,
   chia sẻ deadline giữa lập kế hoạch research, model, retrieval và retry.
   Giữ ghi chú đã thu được khi hết thời gian. Lưu research_seconds và
   research_truncated. Tips tiếng Anh là dữ liệu tĩnh, hiện sau một giây và
   đổi mỗi năm giây khi chờ tạo buổi/báo cáo; không gọi AI để tạo tips.

Đổi giọng Yori được hoãn theo quyết định trong kế hoạch. Budget research
không phải cam kết toàn bộ quá trình parse JD và tạo từng câu hỏi sẽ xong
trong 15 giây; từng bước còn có timeout riêng.

## Các điểm kỹ thuật để review

- `POST /api/interviews/{id}/retake` nhận `request_id` để thử lại mà không tạo
  hai lượt. Mã nhóm, lần làm, cha và counter được lưu trong JSON hiện có.
  Đặt chỗ số lần bằng CAS; nếu ghi tạo lượt thất bại, số thứ tự có thể có
  khoảng trống nhưng không trùng. Snapshot và lịch sử cũ được giữ nguyên.
- Không xóa một lượt đang được các lượt con tham chiếu; API yêu cầu xóa các
  lượt con trước để giữ quan hệ lịch sử.
- Thêm `/answers/{index}/skip` và `/answers/{index}/retry-grade`, cùng body
  `revision`. Endpoint retry follow-up cũ vẫn dùng được.
- Các trường schema bổ sung có default cho dữ liệu cũ. Không đổi RPC/SQL
  trên cloud hoặc chuyển sang kết nối database trực tiếp.
- `coaching.py` kiểm tra cấu trúc, giới hạn nội dung và gắn tiêu chí với câu
  đã đánh giá. Thiếu/lỗi JSON thì dùng báo cáo dự phòng có cấu trúc. Không
  suy diễn câu bị skip/rejected là thiếu năng lực. So sánh là nhận xét về
  cùng bộ câu hỏi, không phải khẳng định năng lực toàn diện tăng lên.
- Đầu vào tổng kết chỉ chọn trường JD, câu hỏi, tiêu chí, nhãn, feedback và
  gợi ý đã che thông tin liên hệ. Không truyền CV hoặc toàn bộ đáp án; phần
  so sánh dùng dữ liệu đánh giá tương tự của lần trước.
- Các file HTML được đổi phiên bản URL asset để tránh dùng controller/CSS
  cũ sau khi tích hợp. `AGENTS.md` là thay đổi có sẵn của người dùng, không
  được sửa trong lượt triển khai này.
- Khi triển khai thật, cần giữ bản sao dữ liệu và schema tương thích để
  rollback. Code cũ dùng `extra="forbid"` có thể từ chối JSON chứa các trường
  mới; không coi việc quay lại code cũ là đủ để mở dữ liệu đã tạo bởi bản mới.
  Trong lượt này chỉ có dữ liệu thử cục bộ, chưa có thay đổi dữ liệu cloud.

## Kiểm tra và giới hạn thực tế

- Bộ mặc định: 328 bài kiểm tra, bao gồm các bài mới về retake không gọi AI
  tạo câu, replay, quyền sở hữu, skip, dữ liệu cũ, claim tác vụ và retry sau
  khi bị ngắt, deadline research, chống bịa tiêu chí và che thông tin liên hệ.
- Bộ trình duyệt: 22 bài đã qua; đã thử lại riêng bốn luồng coaching sau
  khi hoàn thiện nhãn Attempt. Có lưu/tiếp tục lượt con, nhóm lịch sử,
  bỏ qua câu chính/câu phụ và tips loading.
- Đã xem ảnh desktop/mobile với dữ liệu giả, kiểm tra không tràn ngang.
- NVIDIA thật với dữ liệu hoàn toàn giả đã trả grade có improvement_tip,
  evidence khớp đáp án, tổng kết JSON có cấu trúc và so sánh hai lần làm.
  Có phát hiện phản hồi thiếu mã Q trong căn cứ; parser hiện gắn mã từ tiêu
  chí trùng khớp và nhãn đã lưu, không tự chấp nhận tiêu chí lạ.
- **10 bài RPC PostgreSQL chưa chạy:** Docker Desktop engine trên máy chưa
  bật và chưa có `INTERVIEW_TEST_POSTGRES_URL` trỏ tới PostgreSQL localhost.
  Bộ RPC đã báo skipped; không được coi là passed. Đã thêm bài round-trip
  metadata retake/skip/coaching để chạy khi có môi trường.
- Chưa thử website triển khai và chưa ghi dữ liệu Supabase chung. Workflow
  đã bổ sung bộ browser coaching để chạy cùng bộ mặc định và RPC PostgreSQL
  khi push nhánh. Xem kết quả theo commit trong GitHub Actions trước khi merge.

## Cách thử trên máy

Khởi động một server riêng với `.env` đã cấu hình phù hợp, giữ server cũ nếu
đang dùng. Để thử hoàn toàn offline, các browser test có Auth/AI giả riêng.
AI mock trong ứng dụng không thay thế tài khoản đăng nhập thật.

```powershell
.\.venv\Scripts\python.exe -m assistant --ui --port 8002
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m pytest -m slow tests/test_interview_browser.py tests/test_follow_up_browser.py tests/test_coaching_browser.py
```

Tạo buổi, thử Skip khi ô trống, hoàn thành buổi để xem coaching. Từ Your
Interviews chọn Retake, kiểm tra câu hỏi được dùng lại, lưu rồi Continue và
hoàn thành lần hai để xem Progress vs. Previous Attempt. Báo cáo đã finalize
từ phiên bản cũ vẫn giữ kết quả lịch sử và giao diện dự phòng.
