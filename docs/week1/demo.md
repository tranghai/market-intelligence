# Demo 8 phút và phần hỏi đáp

## Trước khi bắt đầu

- Docker đang chạy, `python scripts/llm_check.py` báo OK, mở sẵn `python -m mi chat` và hỏi một câu để nạp model tìm kiếm.
- Che `.env`, chuỗi kết nối và tên tài khoản. Mở sẵn một trace LangSmith.
- Có bản quay dự phòng theo đúng kịch bản này. Quá 2 phút không có câu trả lời thì chuyển sang bản quay.

## Kịch bản

| Phút | Nói gì | Mở gì |
| --- | --- | --- |
| 0–1 | Ai dùng, khó ở đâu, đo bằng gì | [business.md](business.md) |
| 1–2 | Một câu hỏi đi qua những bước nào; năm tầng | sơ đồ trong [architecture.md](../architecture.md) |
| 2–3 | *Xuất khẩu cà phê 11 tháng năm 2026 tăng hay giảm so với cùng kỳ năm 2025, xét cả lượng và giá trị?* | lượng tăng 18,5%, giá trị giảm 5,3%; mở nguồn Hải quan |
| 3–4 | *Quy tắc xuất xứ EVFTA vào tháng 12/2026 có thể chỉ dựa vào Thông tư 11/2020 không?* | bị Thông tư 14/2026 thay từ 10/05/2026 |
| 4–5 | *Xuất khẩu dệt may sang Nhật Bản 11 tháng năm 2026 tăng hay giảm so với cùng kỳ, và muốn hưởng ưu đãi CPTPP thì hàng dệt may theo quy định riêng nào?* | trace có hai nhánh song song |
| 5–6 | *Quy tắc xuất xứ trong hiệp định VIFTA quy định thế nào?* | nói là chưa có, không bịa |
| 6–7 | Lỗi "hỏi Nhật Bản, trả lời Mê-hi-cô": tìm bước sai đầu tiên trong trace, cách sửa, test | [operations.md](operations.md) |
| 7–8 | Điểm golden, chi phí, giới hạn, một cải tiến | [results.md](results.md), [cost.md](cost.md) |

Mỗi câu mất khoảng một phút: đặt câu hỏi trước, nói trong lúc chờ.

## Đọc code theo thứ tự này

1. `src/mi/entrypoints/cli/ask.py`: điểm vào ngắn nhất.
2. `src/mi/entrypoints/bootstrap.py`, `question_graph()`: ghép các phần, chọn model, mở trace.
3. `src/mi/research/infrastructure/orchestration/question_graph.py`: toàn bộ luồng, đọc `_whole()` rồi `_figures()`.
4. `src/mi/research/application/answer_question.py` và `domain/claims.py`: từ số đến câu, và phép kiểm từng số.
5. `src/mi/research/application/answer_from_documents.py` và `domain/passages.py`: nhánh văn bản.
6. `src/mi/entrypoints/mcp_server/gateway.py` và `src/mi/retrieval/application/tools.py`: mọi dữ liệu đi qua đây.
7. `src/mi/retrieval/application/passages.py`: tìm văn bản, lọc theo ngày hiệu lực và theo nước.

Với mỗi file, tự trả lời: nhận gì, trả gì, ai gọi, sai thì sao.

## Câu trainer có thể hỏi

| Câu hỏi | Ý chính | Chỉ vào |
| --- | --- | --- |
| Có bao nhiêu agent? | Một agent thật, trong một quy trình có router | [patterns.md](patterns.md) |
| Sao không để một agent lớn làm hết? | Bước đã biết quy tắc thì code làm rẻ hơn, kiểm được; agent chỉ ở chỗ phải tìm thêm | `question_graph.py` |
| Làm sao biết số không bịa? | Code đọc và tính; mọi số trong câu phải khớp bằng chứng | `domain/claims.py`, `unbacked()` |
| Sao không embed số liệu? | Vector tìm đoạn giống nhất, không phải dòng đúng, và không tính được | [patterns.md](patterns.md) |
| Sao chọn Qdrant? | Tìm kết hợp trên máy mình; đổi được sau cổng `VectorIndex` | [patterns.md](patterns.md) |
| Sao không dùng handoff? | Hai chuyên gia chạy song song, câu trả lời luôn qua bước ghép chung | [patterns.md](patterns.md) |
| Clean architecture có thừa không? | Cái giá là nhiều file hơn; đổi lại thử được cả luồng với model giả, đổi model bằng `.env` | `application/ports.py` |
| Sao mất cả phút một câu? | Ít nhất ba lần gọi model nối tiếp trên máy chủ miễn phí; gọi công cụ chỉ chiếm phần nhỏ | trace |
| Web search đúng tới đâu? | Chỉ năm trang chính thức, số phải có nguyên văn trong trang, hiện riêng và ghi "chưa kiểm duyệt" | `answer_from_web.py` |
| Bộ golden có thiên vị không? | Có: nhỏ, do người làm đề ra; cần thêm câu từ người dùng thật | [results.md](results.md) |
| Phần nào do AI viết? | Trả lời theo [team.md](team.md) | lịch sử commit |
