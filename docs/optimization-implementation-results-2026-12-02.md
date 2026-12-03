# Kết quả triển khai tối ưu Yourin — 02/12/2026

Tài liệu bàn giao cho nhóm hoặc AI tiếp tục đọc code. Người yêu cầu: **Trần Bảo Anh**, GitHub `Tba0407`, khác Trương Bảo Anh.

Hoàn thiện tài liệu ngày **03/12/2026**, ghi lại lượt triển khai ngày 02/12/2026.

## 1. Phiên bản và trạng thái bàn giao

- Repo: <https://github.com/Mcrvc/assistant-team06>.
- Nhánh triển khai: **`feat/coaching-retakes`**.
- Căn cứ trước khi sửa: **`b49050c`**.
- Commit code mới nhất khi viết tài liệu: **`c055059`**.
- Kế hoạch: [optimization-plan-2026-12-02.md](optimization-plan-2026-12-02.md).
- Số liệu điều tra ban đầu: [codebase-investigation-results-2026-12-02.md](codebase-investigation-results-2026-12-02.md).
- Đã triển khai cả ba đợt trong kế hoạch, tạo ba commit checkpoint sau kiểm tra. Trong lượt triển khai, Codex chưa push các checkpoint mới, merge main hoặc deploy.
- Không thay SQL/RPC, quyền hoặc dữ liệu Supabase cloud; không sửa phần Auth để thay hệ thống đăng nhập của nhóm.
- Các phép thử dùng Auth/AI giả và dữ liệu tổng hợp. Có một phép thử giọng Edge thật bằng câu mẫu, không dùng CV hay tài khoản người dùng.

Ba checkpoint của phần tối ưu:

| Commit | Nội dung |
|---|---|
| `7ec48bc` | Poll tuần tự, nhịp chờ follow-up nhanh hơn, bỏ request tải trùng, tận dụng vị trí server, timeout và cooldown TTS |
| `c383079` | Draft nhỏ theo từng câu, debounce cache, flush khi cần, giữ nhóm lịch sử đang mở, bỏ render trùng, animation loading dùng transform |
| `c055059` | Tách prompt research, tái sử dụng summary khi CAS retry cùng dữ liệu, phục hồi chấm khi follow-up hết hạn, bổ sung tests/CI và đổi phiên bản asset |

Lịch sử giữa các checkpoint còn có **`d9c7a8f`**, dọn các tài liệu kế hoạch nội bộ cũ và thay nội dung `AGENTS.md`. Đây là commit riêng đã xuất hiện trong lúc làm việc, không phải một trong ba checkpoint tối ưu. Không khôi phục hoặc gộp ngược thay đổi đó trong lượt này.

`AGENTS.md` trên đĩa hiện chứa nhiều bối cảnh backend tháng 11. Khi tiếp tục, cần đối chiếu yêu cầu người dùng, kế hoạch tháng 12 và code hiện tại, không lấy các mô tả lịch sử trong đó làm hiện trạng của tính năng mới.

## 2. Đợt 1 — Chuyển câu, polling, tải trang và TTS

### 2.1. Poll không còn chồng request

File: [ui/js/app.js](../ui/js/app.js).

Trước đây `setInterval(async ...)` mở GET mới mỗi 1,5 giây dù GET cũ chưa kết thúc. Mạng chậm có thể tạo nhiều request cùng lúc.

Hiện tại:

- Dùng chuỗi `setTimeout`: lượt sau chỉ được lên lịch khi lượt hiện tại kết thúc.
- Có cờ request poll đang chạy để chặn việc khởi động thêm một lượt.
- Khi chờ quyết định follow-up, nhịp là **350 → 600 → 1.000 → 1.500 ms**; reset khi vừa nộp câu chính mới.
- Khi chỉ còn chấm nền, dùng nhịp 1.500 ms.
- Dừng lên lịch khi không còn việc pending/generating hoặc khi `pagehide`.
- Giữ kiểm tra draft, follow-up và mã tác vụ hiện có.

Kiểm thử giữ GET chưa trả trong 3,6 giây xác nhận chỉ có **một request poll đang chờ**, thay vì tiếp tục mở các lượt mới.

### 2.2. Không lưu lại vị trí mà server đã lưu đúng

`moveToNextMain(from)` kiểm tra `interview.currentQuestion` từ response server mới nhất:

- Nếu server đã ở `from + 1`, render câu tiếp theo ngay.
- Nếu chưa khớp, vẫn POST `/progress` và chờ lưu thành công.

Không bỏ endpoint hoặc bước xác nhận lưu trong trường hợp cần thiết. Previous và các đường chuyển khác vẫn dùng cơ chế lưu phù hợp.

### 2.3. Bỏ GET trùng khi mở trang

- Interview chưa có cache: dùng lại view vừa GET để khởi tạo, không GET cùng ID lần thứ hai.
- Report biết ID từ query `?id=...` hoặc cache/buổi đang chọn: GET thẳng detail.
- Report chỉ tải list nếu không xác định được ID từ URL hoặc cache.
- Report truy cập thất bại không tự đổi sang một report khác để che lỗi.

Tests xác nhận interview chưa cache chỉ GET detail **một lần**; report có ID không gọi GET danh sách `/api/interviews`.

### 2.4. TTS không treo vì audio body và không gọi lỗi liên tục

File: [ui/js/voice.js](../ui/js/voice.js).

- Timeout **8 giây** bao phủ cả fetch headers lẫn tải `blob()`.
- Dùng cuộc đua giữa tải audio và deadline; hết hạn thì abort và chuyển sang SpeechSynthesis. Cách này cũng xử lý được response giả có `blob()` không kết thúc.
- Gặp HTTP `502` hoặc `503`: đặt cooldown **60 giây**. Trong khoảng đó, nếu có SpeechSynthesis thì dùng ngay giọng dự phòng, không gọi lại endpoint cho từng câu.
- Hết cooldown sẽ thử lại Edge TTS.
- Giữ token/generation guard để callback hoặc response của lời đọc cũ không dừng lời đọc mới.
- Giọng mặc định vẫn là `en-US-AnaNeural`.

Dependency `edge-tts` đã có sẵn trong nhóm `web` của `pyproject.toml`, nên không sửa manifest. Đã cài **`edge-tts 7.4.2`** cùng các dependency cần thiết vào `.venv` trên máy này.

Thử Edge thật bằng câu mẫu `Welcome to your practice interview.` nhận được **18.576 bytes audio**. Đây là kiểm tra kết nối/khả năng tạo audio, không phải đánh giá cảm nhận chất lượng giọng bằng người nghe.

## 3. Đợt 2 — Giảm khựng khi gõ và render lịch sử

### 3.1. Draft nhỏ riêng cho từng câu

File: [ui/js/app.js](../ui/js/app.js).

Trước đây mỗi sự kiện nhập stringify cả lịch sử rồi ghi cả `localStorage` và `window.name`.

Hiện tại khi gõ:

1. Cập nhật đáp án trong RAM.
2. Lưu ngay draft câu chính vào key nhỏ theo user, interview và index:

   ```text
   yourin:draft:{USER_ID}:{interview.id}:{index}
   ```

3. Draft follow-up tiếp tục dùng key theo request ID hiện có.
4. Lên lịch ghi toàn bộ cache sau **300 ms** không có lần nhập mới.

Các key draft nằm trong `sessionStorage`, riêng theo tab, để một tab khác ghi cache dùng chung không làm mất draft của tab đang sửa.

Draft được đọc lại khi áp dụng view từ server. Nếu server đã lưu đúng nội dung draft, hoặc buổi đã finalize, key tương ứng được dọn. Khi người dùng chủ động Skip thành công, draft câu đó được bỏ để không xuất hiện lại sau reload.

### 3.2. Flush ở các điểm cần bảo toàn dữ liệu

- Nộp đáp án và thao tác follow-up.
- Next/Previous/Skip.
- Mở Save and leave; thao tác xác nhận dùng luồng lưu server hiện có.
- Tab chuyển sang trạng thái ẩn.
- `beforeunload` và `pagehide`.

Flush này là lưu cache cục bộ; không thay thế việc chờ server xác nhận Save and leave. Không tự dùng async HTTP lúc đóng browser làm bằng chứng đã lưu server thành công.

`window.name` không còn nhận thêm một bản JSON nhiều MB mỗi lần cache được ghi thành công vào `localStorage`. Nó chỉ còn là đường dự phòng khi việc ghi `localStorage` thất bại. Việc đọc định dạng cũ vẫn được giữ để không bỏ dữ liệu cũ.

Nhận view từ poll cũng gom việc ghi cache thay vì ghi toàn bộ ngay sau mỗi response.

### 3.3. Lịch sử không dựng lại khi dữ liệu hiển thị không đổi

- Tạo chữ ký nhỏ từ ID, mốc cập nhật, revision, trạng thái, tên, lần làm, nhóm, progress và tình trạng có đáp án.
- Khi sync giống dữ liệu đang có: giữ các object/DOM hiện tại, không `replaceChildren()`.
- Khi cần dựng lại: lưu trạng thái mở/đóng của từng nhóm `<details>` theo group ID và khôi phục sau render.
- Dữ liệu frontend bổ sung `updatedAt` từ `view.updated_at` để phát hiện cập nhật server.
- Không render thêm lần thứ hai với cùng chữ ký sau sync thành công.

Giữ object hiện tại khi dữ liệu không đổi cũng tránh để event handler còn trỏ tới object cũ đã bị thay bằng một bản giống hệt.

### 3.4. Loading bar dùng transform

File: [ui/css/styles.css](../ui/css/styles.css).

Animation loading bar đổi từ thay `left` sang `transform: translateX(...)`. Giữ cấu hình reduced-motion hiện có. Không refactor diện rộng CSS hoặc toàn bộ hiệu ứng robot.

## 4. Đợt 3 — Planner, summary và follow-up hết hạn

### 4.1. Research planner dùng đúng prompt

File: [src/assistant/aiworker.py](../src/assistant/aiworker.py).

- Đổi prompt research thành **`RESEARCH_PLANNER_SYSTEM`**.
- `plan_research()` dùng biến này và tiếp tục đọc `RESEARCH:` hoặc `READY:`.
- Giữ tên `PLANNER_SYSTEM` cho interview architect để tương thích với điểm gọi/test cũ.
- Fixture tạo câu hỏi phân biệt lượt research và lượt interview planner.
- Thêm tests cho cả phản hồi có query và phản hồi không cần research.

Sửa này khắc phục research nhận nhầm prompt JSON của interview planner. Nó có thể làm research thực sự chạy trong các trường hợp trước đây bị bỏ qua vì lỗi; không khẳng định mọi buổi mới sẽ tạo nhanh hơn chỉ nhờ đổi tên prompt.

### 4.2. CAS retry không gọi summary lại nếu dữ liệu đánh giá không đổi

File: [src/assistant/interviews.py](../src/assistant/interviews.py).

Trong **một lời gọi finalize**, lưu kết quả summary theo fingerprint của snapshot:

- JD và danh sách câu hỏi.
- Đáp án cùng dữ liệu chấm.
- Follow-up.
- ID và dữ liệu đánh giá của lần trước dùng để so sánh.

Nếu lưu gặp `StoreConflict` nhưng snapshot giống nhau, dùng lại summary đã có. Nếu dữ liệu chấm thay đổi, fingerprint khác và phải tạo summary mới. Nếu có client edit làm thay revision, guard vẫn từ chối `409`; không ghi report lên đáp án mới bằng summary cũ.

Cache này chỉ tồn tại trong lời gọi finalize hiện tại, không phải cache toàn hệ thống hoặc dữ liệu ghi thêm vào database.

Tests đã xác nhận:

- Ép một conflict: hai lần thử lưu nhưng summary chỉ được gọi **một lần**.
- Kết quả chấm thay đổi giữa hai lần lưu: summary được tạo lại từ đánh giá mới.
- Đáp án bị sửa đồng thời: không finalize đè lên draft mới.
- Gọi lại finalize của buổi đã hoàn thành không tạo summary mới.

### 4.3. Phục hồi câu chính khi quyết định follow-up hết hạn

File: [src/assistant/interviews.py](../src/assistant/interviews.py).

Thêm `_grade_after_expired_follow_up()` trong đường chạy `generate_follow_up()`:

- Kiểm tra cả lúc bắt đầu lẫn sau khi selector trả về.
- Nếu follow-up đã thành `unavailable`, câu chính còn pending, grading ID vẫn khớp và chưa có claim chấm: gọi chấm câu chính bằng job hiện có.
- Dùng lại claim và kiểm tra kết quả về muộn, không bỏ bảo vệ chống chấm trùng.
- Không hiện câu phụ về muộn sau khi quyết định đã hết hạn.
- Không ghi vào buổi đã finalized hoặc áp kết quả cho một grading ID đã bị thay.

Tests thử hết hạn trước và trong lúc selector chạy, rồi gọi lại cùng tác vụ: câu chính được chấm một lần và câu phụ muộn không xuất hiện.

**Giới hạn:** đây chưa phải hàng đợi bền vững. Nếu process đã mất hoàn toàn tác vụ và không gọi lại `generate_follow_up()`, người dùng vẫn có thể cần Retry grading theo cơ chế hiện có. Không khẳng định mọi pending sau mọi kiểu restart đều tự phục hồi.

## 5. Kiểm thử và số liệu

### 5.1. So với trước khi sửa

| Chỉ số | Trước | Sau | Điều kiện đo |
|---|---:|---:|---|
| Next khi selector trả không cần hỏi thêm ngay | Khoảng 1.897 ms | Khoảng 375 ms; một lượt ghi nhận 374,9 ms | Chrome, localhost, AI/Auth giả; không phải thời gian NVIDIA thật |
| POST progress khi server đã ở câu kế tiếp | Có thêm POST | Không có POST thừa | Browser regression |
| Poll đang chờ trên mạng chậm | Tối đa 3 trong probe cũ | 1 trong bài giữ request 3,6 giây | Cùng cơ chế làm chậm GET, không đo tải production |
| GET detail lúc mở interview chưa cache | 2 | 1 | Browser context không có cache |
| GET list khi mở report có ID | 1 | 0 | URL report có `?id=...` |
| Ghi cache đầy đủ khi chạy 40 input | 40 | 1 sau debounce | Cache giả 50 buổi, khoảng 3 MB |
| Chi phí input với lịch sử lớn | Trung vị 21,25 ms; P95 23,7 ms | P95 khoảng 0,2 ms; lớn nhất 1,2 ms | Hai mẫu dữ liệu tổng hợp có kích thước gần nhau, không phải so sánh trên production |
| Audio body không kết thúc | Chưa fallback sau 9 giây | Fallback khi vượt deadline 8 giây | Response và clock giả trong test |
| Summary khi ép một CAS conflict, dữ liệu không đổi | 2 lượt | 1 lượt | Repository/AI giả |

Phép đo input sau sửa xác nhận **50 buổi**, cache **3.034.564 bytes**, 40 input. Đồng hồ đo thời gian handler là `performance.now` gốc; clock giả chỉ điều khiển debounce. Giá trị trung vị ở độ phân giải đồng hồ là 0 ms, không hiểu là thao tác không có chi phí.

Input timing chỉ bao gồm xử lý đồng bộ của handler, không phải đo INP chính thức hoặc toàn bộ thời gian đến khi màn hình vẽ xong. Các số đo cục bộ không cam kết thời gian trên website triển khai.

### 5.2. Kết quả cuối trên code đã sửa

- **337 bài kiểm thử mặc định passed**, 40 slow cases bị deselect theo cấu hình suite.
- **29 browser tests passed**, gồm ba bộ cũ và bộ tối ưu mới; lượt cuối mất khoảng 129,67 giây.
- **122 tests liên quan AI worker, coaching/retake và follow-up passed** ở lượt kiểm tra riêng trước suite đầy đủ.
- `pip check`: **No broken requirements found**.
- `git diff --check` không báo lỗi whitespace; có cảnh báo Git về chuyển LF/CRLF ở test Python trên Windows.
- Còn một cảnh báo TestClient/Starlette cũ về `httpx`; không đổi hệ dependency test trong nhiệm vụ này.

Các file kiểm thử:

| File | Phần đã kiểm tra hoặc bổ sung |
|---|---|
| [tests/test_optimization_browser.py](../tests/test_optimization_browser.py) | 7 cases: Next/request thừa, poll chậm, tải interview/report, timeout/cooldown TTS, typing cache lớn/reload, lịch sử sync giống/khác dữ liệu |
| [tests/test_aiworker_grading.py](../tests/test_aiworker_grading.py) | Phân biệt prompt research và planner, parse query/READY |
| [tests/test_coaching_retakes.py](../tests/test_coaching_retakes.py) | Summary một lần khi CAS retry, snapshot thay đổi, client edit cạnh tranh, expiry trước/trong selector |
| [tests/test_interview_browser.py](../tests/test_interview_browser.py) | Các luồng cũ: lỗi lưu, Next, Save and leave, sign out, nhiều tab, reload, viewport nhỏ |
| [tests/test_follow_up_browser.py](../tests/test_follow_up_browser.py) | Follow-up, timeout, response mất, retry và dữ liệu đổi từ tab khác |
| [tests/test_coaching_browser.py](../tests/test_coaching_browser.py) | Coaching, retake theo nhóm, skip và loading tips |

Workflow [.github/workflows/interview-backend.yml](../.github/workflows/interview-backend.yml) đã bổ sung `test_optimization_browser.py` vào bước browser để CI chạy lại khi có push phù hợp.

### 5.3. Phần chưa kiểm chứng ở lượt triển khai

- **Chưa chạy lại RPC PostgreSQL localhost**: Docker executable có nhưng Docker Desktop Linux engine chưa bật. Không tính các bài đó là passed.
- Chưa chạy CI cho các checkpoint mới trong lượt này vì chưa push.
- Chưa kiểm thử website deployment, xác minh Auth thật hoặc ghi buổi vào Supabase chung.
- Chưa đo NVIDIA thật, tổng thời gian tạo buổi thật, tỷ lệ fallback summary hoặc nhiều user đồng thời.
- Không gọi sản phẩm là bug-free chỉ vì các suite này đã qua.

## 6. File sản phẩm và cấu hình đã thay đổi

- `ui/js/app.js`: poll, chuyển câu, tải interview/report, draft/cache, lịch sử.
- `ui/js/voice.js`: deadline tải audio và cooldown lỗi.
- `ui/css/styles.css`: loading bar dùng transform.
- `src/assistant/aiworker.py`: tách prompt research.
- `src/assistant/interviews.py`: summary cache theo snapshot và chấm sau expiry.
- Các test và workflow nêu ở mục 5.
- 13 file HTML trong `ui/`: đổi query phiên bản asset liên quan thành **`20261202opt1`** để lấy app/CSS/voice mới; không thay bố cục các trang trong lượt đổi asset này.

Không đưa key, mật khẩu, `.env` hoặc CV thật vào code/tài liệu/commit. Package TTS cài ở `.venv` là thay đổi môi trường máy, không phải file được commit.

Các tài liệu chưa track đã có từ trước vẫn được giữ riêng: báo cáo điều tra, kế hoạch tối ưu và `docs/playtest-main-bug-report.md`. Không sửa nội dung bug report đó. Artifact test nằm dưới `data/private/` được Git ignore; việc dọn một số thư mục test cũ bị ACL Windows chặn, không ảnh hưởng kết quả test hoặc file được commit.

## 7. Cách chạy lại và thử bằng tay

Từ thư mục gốc repo, PowerShell:

```powershell
# Tạo thư mục cha vì pytest basetemp không tự tạo mọi cấp cha.
New-Item -ItemType Directory -Path data/private/optimization-tests -Force | Out-Null

.\.venv\Scripts\python.exe -B -m pytest `
  --basetemp data/private/optimization-tests/recheck-backend `
  -p no:cacheprovider

.\.venv\Scripts\python.exe -B -m pytest -m slow `
  tests/test_interview_browser.py tests/test_follow_up_browser.py `
  tests/test_coaching_browser.py tests/test_optimization_browser.py `
  --basetemp data/private/optimization-tests/recheck-browser `
  -p no:cacheprovider

# Hiện số đo của các bài tối ưu.
.\.venv\Scripts\python.exe -B -m pytest -m slow `
  tests/test_optimization_browser.py -s `
  --basetemp data/private/optimization-tests/recheck-metrics `
  -p no:cacheprovider
```

Nếu một thư mục test cũ có quyền truy cập khác, dùng tên basetemp mới trong workspace. Không đổi quyền cả ổ đĩa hoặc trỏ bài RPC vào Supabase chung để bỏ qua lỗi môi trường.

Để thử thủ công trên server riêng, dùng cấu hình local hoặc môi trường đã được nhóm cho phép; không tự tắt/thay server 8001:

```powershell
.\.venv\Scripts\python.exe -m assistant --ui --port 8002
```

Các thao tác đáng thử lại:

1. Nộp một câu, quan sát Next và follow-up; thử mạng chậm, lỗi lưu rồi bấm lại.
2. Gõ draft rồi reload ngay; thử mở hai tab, sửa các đáp án khác nhau và quay lại.
3. Save and leave rồi Continue; thử Skip để bảo đảm draft cũ không quay lại.
4. Mở một nhóm retake trong lịch sử, cho server sync, kiểm tra nhóm vẫn mở.
5. Mở report bằng ID; dùng Network để kiểm tra không tải cả list nếu đã biết ID.
6. Replay/đổi câu nhanh trong lúc Yori đang đọc; khi TTS lỗi vẫn có giọng dự phòng và sau cooldown có thể thử dịch vụ lại.

Các browser tests có Auth giả riêng. Bật AI mock trong ứng dụng thủ công không tự tạo tài khoản đăng nhập giả.

## 8. Các giới hạn và hướng còn lại

Các phần sau thuộc hướng tối ưu tiếp theo của báo cáo điều tra, chưa được triển khai trong ba đợt này:

- Poll vẫn tải nguyên `InterviewView`; chưa có response trạng thái nhẹ hoặc RPC list tóm tắt/phân trang.
- Mỗi trang vẫn có config và kiểm tra Auth; chưa tối ưu số lần xác minh user chung với phần của Hiển.
- Chưa đặt deadline tổng cho toàn quá trình tạo buổi, chưa tạo câu song song hoặc streaming câu đầu.
- Grading vẫn chấm nền sau khi chốt xử lý follow-up của từng câu; không chuyển toàn bộ grading sang cuối buổi.
- BackgroundTasks chưa trở thành hàng đợi bền vững. Retry sau restart vẫn là phần cần tiếp tục kiểm tra theo tình huống cụ thể.
- Nút Retry của banner lỗi chung vẫn có đường reload trang; chưa viết lại toàn bộ xử lý `409/503`.
- Chưa tách `app.js`/AI worker thành nhiều module, chưa loại mọi nhánh demo cũ.
- Chưa đổi giọng Yori, viết lại bằng React, đổi storage hoặc thay schema cloud.

Khi sửa tiếp, giữ chủ sở hữu phía server, revision/version, grading ID/claim, chống gửi trùng, evidence guard, điểm số ẩn trên UI và lịch sử retake. Đối chiếu code/commit mới trước khi dùng lại số dòng hoặc số test của tài liệu này.
