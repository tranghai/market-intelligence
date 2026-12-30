# Demo 8 phút và phần hỏi đáp

## Trước khi bắt đầu

- Docker đang chạy, `python scripts/llm_check.py` báo OK, mở sẵn `python -m mi chat` và hỏi một câu để nạp model tìm kiếm.
- Che `.env`, chuỗi kết nối và tên tài khoản. Mở sẵn một trace LangSmith.
- Có bản quay dự phòng theo đúng kịch bản này. Quá 1 phút không có câu trả lời thì chuyển sang bản quay.
- Hỏi thử một câu, rồi để model nghỉ vài phút: máy chủ miễn phí chặn khi hỏi dồn (lỗi 429).
- Mở sẵn trong trình duyệt: biểu Hải quan tháng 11/2026 trang 21, Thông tư 02/2021/TT-BCT trang 19, và
  [trang Bộ Công Thương về Thông tư 14/2026](https://moit.gov.vn/tin-tuc/thong-tu-so-14-2026-tt-bct-ngay-25-thang-3-nam-2026-cua-bo-truong-bo-cong-thuong-quy-dinh-quy-tac-xuat-xu-hang-hoa-trong.html).

## Kịch bản

| Phút | Nói gì | Mở gì |
| --- | --- | --- |
| 0–1 | Ai dùng, khó ở đâu, đo bằng gì | [business.md](business.md) |
| 1–2 | Một câu hỏi đi qua những bước nào; năm tầng | sơ đồ trong [architecture.md](../architecture.md) |
| 2–6 | Năm câu hỏi ở bảng dưới | câu trả lời, dòng trong PostgreSQL, đoạn Qdrant tìm được |
| 6–7 | Lỗi "hỏi Nhật Bản, trả lời Mê-hi-cô": tìm bước sai đầu tiên trong trace, cách sửa, test | [operations.md](operations.md) |
| 7–8 | Điểm golden, chi phí, giới hạn, một cải tiến | [results.md](results.md), [cost.md](cost.md) |

### Năm câu hỏi, theo thứ tự

| Câu hỏi | Đúng khi có | Để thấy điều gì |
| --- | --- | --- |
| *5 thị trường xuất khẩu lớn nhất của Việt Nam năm 2025 và tỷ trọng trong tổng kim ngạch?* | Hoa Kỳ 32,2%, Trung Quốc 14,8%, Hàn Quốc 6,1%, Nhật Bản 5,6%, Hồng Kông 3,7% | xếp hạng và tỷ trọng do code tính |
| *Xuất khẩu cà phê sang Đức 11 tháng năm 2026 tăng hay giảm so với cùng kỳ, và quy tắc xuất xứ EVFTA vào tháng 12/2026 áp dụng theo thông tư nào?* | trị giá −6,4%, lượng +27,4%, giá bình quân −26,6%; Thông tư 14/2026/TT-BCT | một câu có hai phần, hai nguồn, hai nhánh chạy song song |
| *Chứng từ xuất xứ UKVFTA có thời hạn hiệu lực bao lâu và trường hợp nộp muộn có được xem xét không?* | 12 tháng; nộp muộn **có thể** được chấp nhận; Điều 26, trang 19 | mở nguồn ra là thấy đúng đoạn |
| *Doanh nghiệp hỏi quy tắc xuất xứ EVFTA hiện hành vào tháng 12/2026. Có thể chỉ dựa vào Thông tư 11/2020/TT-BCT không?* | không, Thông tư 14/2026 thay từ 10/05/2026 | văn bản hết hiệu lực không được dùng làm quy định hiện hành |
| *Quy tắc xuất xứ hàng hóa trong Hiệp định thương mại tự do Việt Nam – Israel (VIFTA) quy định thế nào?* | hệ thống chưa có văn bản về VIFTA | tìm được đoạn gần giống của hiệp định khác mà không dùng |

Mỗi câu thường mất 5 đến 30 giây, một lượt đã mất 64 giây: đặt câu hỏi trước, nói trong lúc chờ. Kết quả các lần chạy thử ở
[results.md](results.md), mục "Năm câu demo". Thiếu giờ thì bỏ câu thứ tư.

Khi trình bày, các câu này chạy bằng `run_demo.ps1 -Proof`, một script trên máy người trình bày, không nằm trong repo: nó
hỏi như `python -m mi ask`, in thêm phiếu model điền, dòng PostgreSQL và đoạn văn bản đã dùng, và đổi model khi bị chặn.

Ngày hiệu lực của Thông tư 14/2026 không nằm ở trang PDF được dẫn. Hệ thống lấy ngày từ danh mục văn bản
(`registry/legal_register.yaml`), nên khi được hỏi thì mở trang của Bộ Công Thương ở trên.

## Hai câu phải trả lời trôi chảy

### Làm sao hệ thống hiểu câu hỏi và lấy đúng số?

*Model không viết SQL. Nó điền một phiếu, code kiểm phiếu rồi mới tra số.*

1. Model phân loại câu hỏi: số liệu, văn bản, cả hai, ngoài phạm vi. Cả hai thì tách thành hai câu.
2. Code đổi tên thành mã: cà phê là `COFFEE`, Đức là `DEU`. Model chỉ được chọn trong các mã đó.
3. Model điền phiếu: xuất khẩu, mặt hàng, thị trường, 11 tháng 2026, so với 2025.
4. Code kiểm phiếu: mã lạ, năm sai thì từ chối; "3 tháng" và "tháng 3" được xem lại theo chữ trong câu hỏi.
5. Code chạy câu SQL viết sẵn, chọn đúng kỳ, tự tính phần trăm.
6. Model viết câu từ các ý code đã tính. Số nào không khớp thì phải viết lại; vẫn sai thì hiện câu do code viết.

Mở: `research/application/answer_question.py`, `research/domain/trade_question.py`,
`retrieval/infrastructure/postgres/metrics.py`.

### Làm sao lấy đúng đoạn văn bản và dẫn đúng nguồn?

*Mỗi đoạn có mã bằng chứng. Model phải ghi câu nào dùng đoạn nào, code kiểm lại rồi mới gắn nguồn.*

1. Lúc nạp: văn bản được cắt theo điều, phụ lục, lưu kèm số hiệu, trang và địa chỉ.
2. Lúc tìm: Qdrant tìm theo cả nghĩa và từ. Câu hỏi nêu hiệp định nào thì chỉ tìm trong văn bản của hiệp định đó.
3. Qdrant chỉ giữ vector và thông tin để lọc, trả về mã đoạn. Chữ, trang và hiệu lực đọc từ PostgreSQL theo mã đó.
4. Văn bản hết hiệu lực bị bỏ, trừ khi câu hỏi nêu đích danh.
5. Model chỉ đọc các đoạn đã đánh số và ghi số đoạn cho từng câu.
6. Code kiểm số hiệu, điều, phụ lục, ngày và con số của câu phải có trong đoạn đó, rồi tự gắn tên văn bản, trang, địa chỉ.

Mở: `retrieval/application/passages.py`, `research/application/checked_draft.py`, `research/domain/passages.py`.

**Có chắc luôn đúng không?** Không. Code chặn được số và điều khoản không có trong nguồn, chưa chặn được model diễn giải
sai ý. Tối 30/12 một lượt trả lời bỏ mất chữ "có thể" của Điều 26. Vì vậy câu trả lời luôn kèm nguồn để người dùng đọc lại.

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
| Sao một câu mất 5 đến 30 giây? | Vài lần gọi model nối tiếp trên máy chủ miễn phí. Lệnh `ask` còn nạp lại model tìm kiếm mỗi lần chạy; `chat` chỉ nạp một lần | trace, phần thứ tự chạy |
| Tra ra 22 dòng sao chỉ dùng một? | 11 dòng từng tháng, 11 dòng cộng dồn từ đầu năm; code chọn dòng cộng dồn 11 tháng | `trade_figures.py`, `asked_for()` |
| Điểm 1.000 của Qdrant là chắc chắn 100%? | Không. Đó là điểm gộp thứ hạng của hai cách tìm; 1.000 là đứng đầu ở cả hai | `vector_index.py` |
| Web search đúng tới đâu? | Chỉ năm trang chính thức, số phải có nguyên văn trong trang, hiện riêng và ghi "chưa kiểm duyệt" | `answer_from_web.py` |
| Bộ golden có thiên vị không? | Có: nhỏ, do người làm đề ra; cần thêm câu từ người dùng thật | [results.md](results.md) |
| Phần nào do AI viết? | Trả lời theo [team.md](team.md) | lịch sử commit |
