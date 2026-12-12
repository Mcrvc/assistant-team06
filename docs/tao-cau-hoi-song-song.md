# Yourin viết hai câu hỏi cùng lúc như thế nào?

Bản thử ngày 13/12/2026 trên nhánh `fix/qa-api-feedback`. Chưa triển khai lên web. Với đề 8 câu, thời gian tạo đề trong thử nghiệm trên máy giảm từ 520 xuống 311 mili giây, khoảng 40%. Thử nghiệm dùng AI giả nên chưa thể nói người dùng trên web sẽ chờ ít hơn 40%.

## Điều gì thay đổi?

Trước đây, Yourin phải chờ viết xong câu 1 mới bắt đầu câu 2. Với đề 8 câu, nhóm phải đợi 8 lượt liên tiếp. Bây giờ Yourin viết theo 4 cặp.

| Lượt | Câu được viết cùng lúc | Những câu AI đã thấy khi bắt đầu viết |
| --- | --- | --- |
| 1 | 1 và 2 | Chưa có |
| 2 | 3 và 4 | 1 đến 2 |
| 3 | 5 và 6 | 1 đến 4 |
| 4 | 7 và 8 | 1 đến 6 |

Mỗi câu vẫn có một yêu cầu riêng gửi đến AI, gồm mục tiêu, độ khó và yêu cầu viết tiêu chí chấm. Ví dụ trên vẫn cần 8 lần gọi để viết 8 câu nếu tất cả đều đạt ngay. Lợi ích đến từ việc chờ hai câu cùng lúc. Không có cơ sở để nói chi phí AI giảm một nửa.

Việc đọc thông tin công việc, nghiên cứu và lập kế hoạch vẫn diễn ra trước khi viết. Người dùng vẫn nhận cả bộ đề sau khi hệ thống kiểm tra và lưu xong. Giao diện và cách chấm giữ nguyên.

## Nếu hai câu trùng nhau thì sao?

Giả sử câu 3 và câu 4 đều hỏi cách xử lý hai giao dịch trùng. Khi viết bản nháp, câu 4 chưa thấy câu 3. Dù câu 4 trả về trước, hệ thống vẫn kiểm tra câu 3 trước, rồi đối chiếu câu 4 với tất cả câu đã nhận.

- Nếu phát hiện trùng, hệ thống giữ câu 3 và yêu cầu AI viết lại câu 4. Lúc này AI đã thấy câu 3. Việc sửa dùng chung giới hạn thử lại hiện có.
- Nếu AI vẫn viết sai sau số lần cho phép, hệ thống bỏ câu đó. Nếu một lượt gọi bị lỗi, câu hợp lệ trong cùng cặp vẫn được giữ. Vì vậy số câu cuối cùng có thể ít hơn kế hoạch.
- Cách kiểm tra hiện tại phát hiện câu giống hệt hoặc có nhiều từ trùng nhau. Hai câu cùng ý nhưng diễn đạt rất khác vẫn có thể lọt qua. Khi nhóm thử thật, cần đọc cả bộ đề để kiểm tra điểm này.

## Kết quả đo trên máy

Mỗi trường hợp chạy 5 lần cho từng chế độ. Bảng lấy giá trị ở giữa sau khi xếp 5 kết quả theo thời gian. Mỗi lần gọi AI giả chờ 50 mili giây. Phép đo chạy hàm `generate_questions`, gồm bước quyết định không cần tra web, lập kế hoạch và viết câu kèm tiêu chí. Không tính thời gian mở trang, đăng nhập hay lưu dữ liệu.

| Đề thử | Từng câu | Theo cặp | Giảm thời gian |
| --- | ---: | ---: | ---: |
| 6 câu | 412 ms | 259 ms | 37% |
| 8 câu | 520 ms | 311 ms | 40% |
| 12 câu | 724 ms | 416 ms | 43% |
| 8 câu, câu 2 trùng câu 1 khi viết cùng lúc | 517 ms | 363 ms | 30% |

Trong cả 40 lượt, chương trình nhận đủ câu và đúng thứ tự. Ở hàng cuối, AI giả chỉ viết trùng khi chưa thấy câu 1. Chế độ theo cặp phải gọi thêm một lần để sửa. Bài thử này kiểm tra cách sắp xếp và xử lý lỗi, chưa đánh giá chất lượng nội dung của NVIDIA.

## Đo trên máy với NVIDIA thật ngày 13/12/2026

Cùng mô tả vị trí Python Backend Intern tại GitLab và CV giả về dự án quản lý thư viện. Mỗi lượt tạo một buổi mới, tắt ngân hàng câu hỏi. Đồng hồ chạy từ lúc gửi yêu cầu tạo buổi đến khi đọc lại được buổi vừa lưu. Phép đo dùng FastAPI trên máy, đăng nhập giả và SQLite riêng. Thời gian dưới đây tính bằng giây, chưa gồm thời gian mở trang, đăng nhập thật, khởi động Render hay truy cập Supabase.

| Lượt | Cách viết | Tra cứu | Lập kế hoạch | Viết và sửa | Tổng |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 | Từng câu | 9,13 | 1,94 | 17,34 | 28,46 |
| 2 | Theo cặp | 8,68 | 1,79 | 9,31 | 19,81 |
| 3 | Theo cặp | 9,05 | 2,42 | 9,07 | 20,57 |
| 4 | Từng câu | 8,98 | 2,27 | 12,88 | 24,16 |

Cả bốn lượt đều tạo và đọc lại thành công 6 câu, không dùng câu mẫu. Lượt 3 đã tính cả 1,87 giây sửa một bản nháp. Tổng cộng có 57 lần gọi NVIDIA thành công, không ghi nhận lần gọi lỗi.

Trung bình, viết theo cặp giảm thời gian chờ từ 26,31 xuống 20,19 giây, tiết kiệm 6,12 giây (23%). Riêng phần viết giảm từ 15,11 xuống 9,19 giây (39%). Tra cứu vẫn mất khoảng 9 giây. Đây là phép thử nhỏ trên một hồ sơ với hai lượt mỗi chế độ. Chưa đánh giá chất lượng nội dung hay tốc độ trên web công khai.

## Cách nhóm kiểm tra trên bản chạy thật

1. Trên cùng bản backend thử nghiệm, đặt `AI_QUESTION_WORKERS=1` để viết tuần tự hoặc `AI_QUESTION_WORKERS=2` để viết theo cặp. Khởi động lại backend sau mỗi lần đổi. Bản này mặc định là 2, tối đa hai câu cùng lúc **cho mỗi buổi**. Nhiều người cùng tạo đề vẫn có thể làm nhà cung cấp giới hạn lượt gọi.
2. Dùng cùng một mô tả công việc và CV giả. Tạo buổi mới, không chọn Retake vì Retake dùng lại đề cũ. Kiểm tra nguồn đề để loại lượt dùng ngân hàng câu hỏi hoặc câu mẫu khỏi phép so tốc độ AI. Ghi riêng số lần phải dùng mẫu.
3. Đo từ lúc bấm tạo đến khi thấy câu đầu tiên. Ghi riêng lượt đầu sau khi máy chủ nghỉ. Chạy ít nhất 5 lượt mỗi chế độ, so các bộ có cùng số câu và ghi lại câu trùng, câu thiếu, lỗi hoặc thời gian chờ quá lâu.
4. Nếu đã bật `PILOT_TIMING_LOG`, xem `stages_ms.writing_total` của dòng `POST /api/interviews` để biết riêng phần viết mất bao lâu. Không cộng thời gian từng câu vì hai câu có thể chạy cùng lúc. `repair_question` ghi thời gian mỗi lần sửa bản nháp nếu có.
5. Nếu thời gian chờ không giảm, lỗi giới hạn lượt gọi tăng hoặc chất lượng đề giảm, đặt lại `AI_QUESTION_WORKERS=1` và khởi động lại backend. Không cần thay đổi database.

Lần đo trước trên web đang chạy, riêng yêu cầu kiểm tra máy chủ mất 22,64 giây ở lượt đầu và 0,09–0,24 giây ở ba lượt sau. Yêu cầu đó không tạo câu hỏi. Viết theo cặp không giải quyết khoảng chờ khi máy chủ khởi động.
