# Vận hành với LangSmith

## Một câu hỏi để lại gì

| Ở đâu | Gồm | Ai xem được |
| --- | --- | --- |
| LangSmith | cây trace: từng bước, từng lần gọi model, công cụ, token, thời gian | người có tài khoản dự án |
| `research.research_runs`, `agent_steps`, `tool_calls`, `claims`, `claim_evidence` | câu hỏi, từng bước, từng câu trả lời với bằng chứng | đúng tenant |
| `ops.audit_events`, `ops.llm_usage` | mỗi lần gọi công cụ, token của mỗi model | người vận hành |

Khóa API, mật khẩu, email và số điện thoại bị che trước khi gửi trace (`cover_private_text` trong `tracing.py`). Nội dung
trang web cũng bị che, vì chưa xác nhận được phép lưu.

## Một lỗi thật: hỏi Nhật Bản, trả lời Mê-hi-cô

Lượt chạy 28/12/2026 lúc 23:37. Câu hỏi: *Xuất khẩu dệt may sang Nhật Bản 11 tháng năm 2026 tăng hay giảm, và muốn hưởng
ưu đãi CPTPP thì theo quy định riêng nào?*

| Bước đọc trace | Thấy gì |
| --- | --- |
| Câu trả lời | số liệu Nhật Bản đúng (giảm 5,3%), nhưng phần quy tắc nói về hàng sang **Mê-hi-cô** |
| Bước `route`: **bước sai đầu tiên** | câu bị tách làm hai; phần gửi cho chuyên gia văn bản không còn chữ "Nhật Bản" |
| Bước `search_documents` | trả về Thông tư 07/2019/TT-BCT, văn bản chỉ dành cho hàng sang Mê-hi-cô |
| Bước viết và kiểm | đạt, vì câu viết khớp với đoạn văn bản được đưa |

- **Nguyên nhân:** tách câu làm rơi tên nước, và sau đó không bước nào kiểm văn bản nói về nước nào. Bước kiểm chỉ biết
  câu có khớp đoạn hay không, không biết đoạn có đúng câu hỏi hay không.
- **Sửa** ([PR 47](https://github.com/tranghai/market-intelligence/pull/47)): nước lấy từ cả câu hỏi gốc, và
  `_is_about_elsewhere` trong `retrieval/application/passages.py` bỏ văn bản mà tiêu đề chỉ nói về nước khác.
- **Ca hồi quy:** `test_text_about_another_country_is_left_out` và
  `test_markets_come_from_the_whole_question_even_when_the_part_leaves_them_out`.
- **Bài học:** máy chấm lần chạy thứ hai là ĐẠT vì thấy đủ "03/2019". Phải đọc tay mới thấy sai, nên phép chấm đã thêm
  mẫu *không được có*.
- **Chạy lại với model thật sau khi sửa** (30/12/2026 lúc 09:17): không còn nhắc tới Mê-hi-cô, dẫn đúng Thông tư 03/2019.
  Đọc tay lại thấy một lỗi khác: câu trả lời chỉ tới mẫu C/O ở Phụ lục IV của 03/2019, đã được thay bằng Phụ lục II của
  06/2020. Nay code so phụ lục được dẫn với điều khoản thay thế và ghi cảnh báo dưới câu trả lời
  (`replaced_annexes` trong `research/domain/passages.py`).

## Khi có sự cố

| Dấu hiệu | Làm gì |
| --- | --- |
| Model không trả lời hoặc quá chậm | hết 3 phút hệ thống tự dừng; `python scripts/llm_check.py` xem model nào còn sống; đổi model trong `.env` |
| Lỗi 429, máy chủ chặn | dừng mọi lệnh chấm; đổi `NIM_AGENT_MODEL` và `NIM_WORKER_MODEL` sang model còn lại (`qwen/qwen4-35b-a3b` hoặc `nvidia/nemotron-3-ultra-550b-a55b`), thử lại bằng `python scripts/llm_check.py` |
| Không thấy trace | câu trả lời vẫn có; xem `/lichsu` trong chat |
| Câu trả lời sai | mở trace, tìm bước sai đầu tiên, viết test tái hiện, rồi mới sửa |
