# LangChain và các mẫu multi-agent

Nguyên tắc: bước nào biết trước quy tắc thì để code làm; chỉ giao cho agent việc phải đọc kết quả rồi mới biết làm gì tiếp.

| Mẫu | Dùng ở đâu | Vì sao |
| --- | --- | --- |
| Chain (lời nhắc → model → mẫu dữ liệu) | định tuyến, lập phiếu tra số, viết câu: `question_model.py` | một lượt gọi, đầu ra kiểm được bằng Pydantic |
| Router | `route()` trong `question_graph.py`: số liệu, văn bản, cả hai, ngoài phạm vi | hai miền dữ liệu tách nhau, chạy song song được |
| Custom workflow | khung chính và cả nhánh số liệu, bằng LangGraph | phép tính và quy tắc so cùng kỳ đã biết trước |
| Agent | chuyên gia văn bản FTA: `create_agent` trong `document_specialist.py` | phải đọc đoạn tìm được mới biết cần tìm gì thêm |
| Subagent | chưa dùng đúng nghĩa: hai chuyên gia do router và code gọi, không do một agent chính gọi như công cụ | router đủ dùng, bớt một lượt gọi model |
| Handoff | không dùng | xem dưới |
| Skill | không dùng trong sản phẩm | lời nhắc của mỗi bước còn ngắn, chưa cần nạp thêm theo loại câu |

Hệ thống có **một agent thật sự**, là chuyên gia văn bản. Phần còn lại là quy trình có model ở vài bước. Nói đúng như vậy
khi được hỏi "có bao nhiêu agent".

## Vì sao chưa cần handoff

Handoff chuyển quyền nói chuyện cho một agent khác, và agent đó giữ cuộc trò chuyện qua nhiều lượt. Ở đây:

- Một câu có thể cần cả số liệu lẫn văn bản cùng lúc. Handoff chạy lần lượt, router chạy song song.
- Câu trả lời cuối luôn phải qua bước ghép và kiểm chung, nên không chuyên gia nào nên giữ quyền trả lời.

Sẽ cần khi có việc kéo dài nhiều lượt, ví dụ hỏi dần thông tin để soạn hồ sơ C/O. Lúc đó chuyên gia xuất xứ nên giữ cuộc
trò chuyện cho tới khi xong.

## Câu nào đi đường nào

| Câu hỏi | Đường đi |
| --- | --- |
| Xuất khẩu cà phê 11 tháng năm 2026 tăng hay giảm so với cùng kỳ? | số liệu |
| Quy tắc xuất xứ EVFTA vào tháng 12/2026 có thể chỉ dựa vào Thông tư 11/2020 không? | văn bản |
| Xuất khẩu dệt may sang Nhật Bản tăng hay giảm, và theo CPTPP thì áp dụng quy định nào? | cả hai, song song |
| Quy tắc xuất xứ trong hiệp định VIFTA quy định thế nào? | văn bản → không có → web, nếu nguồn web đã duyệt |
| Thời tiết ở Hà Nội ngày mai thế nào? | ngoài phạm vi, không gọi công cụ nào |

## Các lựa chọn khác

**Vì sao số liệu ở PostgreSQL, không embed?** Câu hỏi về số cần đúng dòng, đúng kỳ và phép tính. Tìm theo vector trả về
đoạn *giống nhất*, không phải dòng *đúng*, và không cộng trừ được. Một bài đo 13 model embedding trên chi tiết là con số
cho độ chính xác trung bình 0,54, trong khi đoán bừa được 0,5 ([arXiv 2509.05691](https://arxiv.org/abs/2509.05691)).

**Vì sao tìm kết hợp nghĩa và từ?** Tìm theo nghĩa bắt được câu hỏi diễn đạt khác văn bản. Tìm theo từ bắt được "C/O",
"Chương 61", số thông tư. Lệnh `python -m mi compare-search` đo ba cách trên bộ golden; kết quả ở [results.md](results.md).

**Vì sao Qdrant?**

| Cần | Qdrant | Chroma | Pinecone |
| --- | --- | --- | --- |
| Tìm kết hợp và gộp hạng trong một truy vấn, trên máy mình | có | tài liệu ghi Search API chỉ có ở Chroma Cloud | dịch vụ đám mây |
| Demo không phụ thuộc mạng | có, Docker | có | không |
| Điểm yếu | tự lo sao lưu, vận hành | tự làm phần tìm theo từ | phụ thuộc mạng và bên thứ ba |

Khi có nhiều người dùng và không có người vận hành, Pinecone hợp hơn. Đổi được bằng một lớp mới sau cổng `VectorIndex`.
