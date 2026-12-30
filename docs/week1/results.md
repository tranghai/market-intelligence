# Kết quả, giới hạn, cải tiến

## Đã đo

| Phép đo | Kết quả | Ngày |
| --- | --- | --- |
| Test tự động, chạy trong CI ở mỗi pull request | đạt | mỗi lần đẩy code |
| Đối chiếu số trong database với bộ golden | 72/72 | 27/12/2026 |
| Tìm văn bản cho 15 câu FTA | 13 đạt, 1 đạt một phần (thiếu Thông tư 41/2022/TT-BCT), 1 phải tự đọc | 27/12/2026; vẫn vậy sau khi nạp thêm bốn văn bản tối 30/12 |
| Văn bản trong Qdrant | 21 file, 2.479 đoạn, đủ so với PostgreSQL | 30/12/2026 |

Chạy thử với model thật, ngày 28/12/2026. Mỗi lượt sửa theo log của lượt trước; bộ câu của lượt đầu khác ba lượt sau.

| Lượt | Máy chấm đạt | Thời gian giữa | Lâu nhất |
| --- | --- | --- | --- |
| 21:12 | 16/17 | 51,9 giây | 261,5 giây |
| 22:47 | 9/12 | 131,9 giây | 169,4 giây |
| 23:21 | 9/12 | 44,4 giây | 75,0 giây |
| 23:37 | 11/12 | 67,5 giây | 121,8 giây |

Đọc tay lượt 23:37 thấy **hai câu máy chấm đạt nhưng thật ra sai** (xem [operations.md](operations.md)). Vì vậy con số
đúng của lượt đó là 9/12, và phép chấm đã được siết lại.

## Đủ 37 câu golden, bốn lượt ngày 30/12/2026

| | 08:45 `65a45cd` | 09:17 `aba1344` | 09:43 `3ceeb84`, vòng 1 | cùng code, vòng 2 |
| --- | --- | --- | --- | --- |
| Máy chấm đạt | 32/37 | 32/37 | 31/37 | 33/37 |
| **Đọc tay đạt** | **32/37** | **31/37** | **29/37** | **31/37** |
| Xuất khẩu, đọc tay | 14/17 | 14/17 | 14/17 | 14/17 |
| Nhập khẩu, đọc tay | 5/5 | 5/5 | 5/5 | 5/5 |
| Quy tắc xuất xứ, đọc tay | 13/15 | 12/15 | 10/15 | 12/15 |
| Thời gian giữa / lâu nhất, giây | 7,7 / 25,6 | 8,5 / 37,8 | 18,1 / 122,0 | 12,2 / 55,3 |

Vòng 3 dừng sau 24 câu trả lời được, vì máy chủ miễn phí chặn do gọi quá nhiều (`RateLimitError`); không tính điểm vòng này.

**Số liệu ổn định:** 20 trong 22 câu xuất, nhập khẩu cho cùng kết quả ở mọi lượt; hai câu thay đổi là EXP-02 và EXP-03,
do chính các lần sửa. **Câu về văn bản chưa ổn định:** cùng code, cùng câu hỏi mà vòng này đúng vòng kia sai.

| Câu sai khi đọc tay | Lượt sai | Vì sao | Trạng thái |
| --- | --- | --- | --- |
| EXP-03 | 1, 2 | "thị trường nhập khẩu cà phê của Việt Nam" bị hiểu là Việt Nam nhập khẩu | **đã đạt** ở cả ba vòng 09:43 |
| EXP-09, EXP-11 | mọi lượt | cần số do Đức ghi nhận; cần số nửa tháng | chưa hỗ trợ |
| EXP-02 | 3, 4 | model bỏ mất phần FDI sau khi lời dặn đổi một dòng không liên quan | code tự thêm khi câu hỏi nhắc FDI; đạt ở lượt 16:19 |
| FTA-004 | 2, 3, 4 | thiếu các quy tắc chung như cộng gộp; máy chấm cho đạt ở lượt 3, 4 | code tìm từng chương trong đúng thông tư; đạt ở lượt 16:19 |
| FTA-007 | 1, 3, 4 | thiếu De minimis | như trên; đạt ở lượt 16:19 |
| FTA-006 | 3 | hiểu "kiểm tra ở đâu" là cơ quan nào kiểm tra | sửa lời dặn; hết lỗi này ở lượt 16:19 nhưng có lỗi khác, xem dưới |
| FTA-009 | 2, 3 | thiếu tên mẫu EUR.1 hoặc thiếu ngưỡng 6.000 EUR | code tìm thẳng điều quy định cơ chế chứng nhận; đạt ở lượt 16:19 |
| FTA-011 | mọi lượt, máy chấm vẫn cho đạt | lần lượt: mẫu C/O đã bị thay; nói chỉ EVFTA có ngưỡng 6.000 EUR; "dưới" thay cho "không quá"; nói CPTPP không có tự chứng nhận | code cảnh báo lỗi đầu và từ chối hai kiểu câu cuối; model mới lách bằng chữ "chế độ", xem dưới |

EXP-12 ở lượt đầu bị máy chấm trừ vì thiếu tốc độ cả nước, là điều câu không hỏi. Dấu hiệu đó đã bỏ, nên cột đọc tay tính
câu này đạt ở mọi lượt.

### Đổi model: nemotron-3-ultra-550b, 16:19 ngày 30/12/2026, code `8722610`

Từ 11:19 đến 16:19 máy chủ miễn phí chặn qwen4-35b (lỗi 429) trong mọi lần thử, nên phải tìm model khác trên cùng key.
Trong 12 model thử, hai model dùng được:

| | nemotron-3-ultra-550b-a55b | nemotron-3.5-super-vl-120b-a12b |
| --- | --- | --- |
| 6 câu thử, máy chấm | 6/6 | 4/6 |
| 37 câu, máy chấm | 30/37 | không chấm |
| **37 câu, đọc tay** | **29/37** | – |
| Xuất khẩu / nhập khẩu / quy tắc xuất xứ, đọc tay | 13/17, 4/5, 12/15 | – |
| Thời gian giữa / 95% dưới / lâu nhất, giây | 5,6 / 24,9 / 57,5 | – |

| Câu sai khi đọc tay | Vì sao | Trạng thái |
| --- | --- | --- |
| EXP-09, EXP-11 | chưa hỗ trợ, như qwen | giới hạn |
| EXP-18, IMP-01 | từ chối nhầm câu hỏi về năm chưa hết, và câu hỏi cùng lúc một tháng và cộng dồn | sửa lời dặn, **không hiệu quả**: vẫn từ chối ở lượt 17:06 |
| EXP-17 | nói "giảm" mà không nêu số | code đòi ít nhất một con số; đạt 2/2 vòng ở lượt 17:06 |
| FTA-002 | báo không đủ dù đoạn đầu có đủ danh mục phụ lục. Log không ghi lý do; một khả năng là phép kiểm cũ từ chối nhầm cách ghi "Phụ lục III", "điểm e" | code nhận hai cách ghi này; vẫn báo không đủ ở lượt 17:06, nên nguyên nhân là chuyện khác |
| FTA-006 | dẫn Phụ lục I; hàng dệt may phải tra Phụ lục VII. Model không được cho biết đoạn đó thuộc phụ lục nào | code ghi tên phụ lục vào từng đoạn; dẫn đúng Phụ lục VII ở lượt 17:06 (vòng 2 model không trả lời) |
| FTA-011 | viết CPTPP "không có chế độ tự chứng nhận" | code từ chối cách viết này; model lại đổi cách nói, xem dưới |

Trung bình 7.231 token vào và 468 token ra mỗi câu, nhiều hơn qwen (4.022 và 292), một phần vì PR 56 cho đọc thêm đoạn.
Lượt 16:19 chỉ chạy một vòng, nên các câu ghi "đạt" ở đây mới đúng một lần. Model chấm RAGAS cùng họ nemotron với model
này, nên điểm RAGAS của lượt dùng nemotron-ultra không còn độc lập như khi dùng qwen.

FTA-004 bị máy chấm trừ vì không có chữ "chứng nhận", nhưng câu nêu đủ cộng gộp, De minimis, hàng dệt may và C/O, nên đọc
tay tính là đạt. Dấu hiệu của FTA-006 trước đây nhận cả Phụ lục I nên đã bỏ sót lỗi trên; nay chỉ nhận Phụ lục VII.

### Kết quả với model đang dùng: nemotron-3-ultra, 17:06 ngày 30/12/2026, code `c50cbac`

| | Vòng 1 | Vòng 2 |
| --- | --- | --- |
| Câu model có trả lời | 37 | 33 (4 câu bị máy chủ chặn, lỗi 429) |
| Máy chấm đạt | 31/37 | 27/33 |
| **Đọc tay đạt** | **30/37** | **26/33** |
| Xuất khẩu, đọc tay | 14/17 | 13/17 |
| Nhập khẩu, đọc tay | 4/5 | 4/5 |
| Quy tắc xuất xứ, đọc tay | 12/15 | 9/11 |
| Thời gian giữa / lâu nhất, giây | 4,4 / 52,6 | 4,6 / 56,1 |

| Câu sai khi đọc tay | Vòng | Sai thế nào |
| --- | --- | --- |
| EXP-09, EXP-11 | cả hai | chưa hỗ trợ |
| EXP-18, IMP-01 | cả hai | từ chối dù có số. Hai câu gần giống ngoài bộ golden thì trả lời đúng, nên chưa rõ model vướng ở chữ nào |
| FTA-002 | cả hai | báo không đủ dù đoạn đầu có đủ bảy phụ lục |
| EXP-14 | 2 | chỉ liệt kê 2 trong 5 nhóm, nên thiếu nhóm gần như không tăng |
| FTA-009 | 1 | chỉ nói chứng từ phía Anh, thiếu phía Việt Nam và ngưỡng 6.000 EUR |
| FTA-011 | cả hai, máy chấm vẫn cho đạt | nói CPTPP không quy định tự chứng nhận, là điều các đoạn không ghi; vòng 1 còn tự mâu thuẫn |

Một câu hỏi thêm ngoài bộ golden cũng sai mà máy chấm cho đạt: hỏi Thông tư 14/2026 kèm những phụ lục nào thì trả lời "4 phụ
lục", trong khi Điều 4 ghi bảy (I, II, IIIa, IIIb, IV, V, VI).

**Đọc kết quả này:** phần lớn câu sai là từ chối hoặc trả lời thiếu. FTA-011 và câu "4 phụ lục" thì nặng hơn: khẳng định sai mà
nghe chắc chắn. Chặn từng cách nói bằng mẫu chữ không theo kịp model, nên câu so sánh nhiều hiệp định vẫn cần người đọc lại.

Model chấm thứ hai (nemotron) cho đúng 19/37 và 18/36. Đọc tay những câu nó chê thì phần lớn là nó nhầm: coi 14/2026 là văn
bản của tương lai, coi số 11 tháng là số cả năm, nói Thông tư 05/2022 không có Điều 8. Vì vậy điểm báo cáo là điểm đọc tay.

Máy chủ model miễn phí là điểm yếu nhất: tối 29/12 có 28 câu liền hết 3 phút; sáng 30/12 lúc 09:43 có 3 trong 5 câu hỏi
thử hết 3 phút. Lệnh chấm nay nghỉ một phút sau mỗi câu không có trả lời và dừng sau 3 câu liền.

### Năm câu demo, tối 30/12/2026

Chạy từng câu với model thật, đọc tay từng câu trả lời và so với dòng trong database, đoạn trong văn bản.

| Câu | Số lần chạy | Đúng | Thời gian, giây | Sai thế nào |
| --- | --- | --- | --- | --- |
| 5 thị trường lớn nhất năm 2025 | 3 | 3 | 5,0–5,3 | |
| Cà phê sang Đức và EVFTA | 5 | 4 | 12,4–20,5 | một lượt viết quy tắc áp dụng "từ" thay vì "vào" tháng 12/2026 |
| Thời hạn chứng từ UKVFTA | 4 | 3 | 19,2–30,5 | một lượt bỏ chữ "có thể" và thêm hạn 02 năm của hàng nhập khẩu vào Việt Nam mà không nói rõ |
| EVFTA, chỉ dựa vào Thông tư 11/2020? | 4 | 4 | 17,1–63,9 | |
| VIFTA | 3 | 3 | 9,8–20,3 | |

Hai lượt sai đều do qwen4-35b viết, sau khi nemotron-ultra bị chặn; số lần chạy quá ít để kết luận model nào tốt hơn. Phép kiểm
bằng từ khóa đã cho đạt cả hai lượt này, đọc tay mới thấy sai.

Câu về dệt may sang Nhật Bản và CPTPP bị bỏ khỏi demo. Chạy lại tối 30/12, một lượt mất hẳn phần văn bản vì lỗi 429; một lượt
dẫn đúng Phụ lục VII nhưng gộp quy tắc của nhiều chương thành một "quy tắc chung", trong khi mỗi mã HS có quy tắc riêng.

### Ba cách tìm văn bản (`python -m mi compare-search`)

| Cách tìm | Đủ văn bản | Đúng điều | Điều đúng đứng đầu |
| --- | --- | --- | --- |
| Theo nghĩa | 13/14 | 4/6 | 2/6 |
| Theo từ | 13/14 | 6/6 | 3/6 |
| **Kết hợp** (đang dùng) | 13/14 | 6/6 | 4/6 |

Chỉ 6 câu có ghi điều cần tìm, nên đây là dấu hiệu, chưa phải bằng chứng chắc. Đo trước khi nạp thêm bốn văn bản tối 30/12.

### RAGAS (`python -m mi ragas <file>`), ngày 30/12/2026

| Câu | faithfulness, ba lượt | context recall, ba lượt |
| --- | --- | --- |
| FTA-005 | 0,80 / 0,12 / 0,83 | 0,50 / 1,00 / 1,00 |
| FTA-009 | lỗi / 1,00 / 0,67 | lỗi / 1,00 / 1,00 |
| FTA-010 | 1,00 / 1,00 / 1,00 | 1,00 / 1,00 / 1,00 |
| FTA-012 | lỗi / 0,50 / 0,40 | lỗi / 1,00 / 1,00 |
| FTA-014 | 0,60 / 1,00 / 1,00 | 1,00 / 1,00 / 0,67 |
| Trung bình đủ 5 câu | – / 0,72 / 0,78 | – / 1,00 / 0,93 |

FTA-005 cho thấy điểm này chưa đáng tin: ba lượt đọc cùng các đoạn, viết gần như giống nhau và đều có trong thông tư, mà
điểm là 0,80, rồi 0,12, rồi 0,83. Dùng RAGAS để tìm câu cần đọc lại, không dùng làm điểm chất lượng.

Điểm RAGAS do một model chấm nên là ước lượng; giữ nguyên model chấm giữa các lần chạy thì mới so được. Bộ golden nhỏ và
do chính người làm đề ra, nên điểm cao không có nghĩa là mọi câu hỏi đều được trả lời đúng.

## Giới hạn

- Phạm vi dữ liệu chốt ở năm 2025 đến hết tháng 11/2026; số 2024 giữ làm gốc so sánh. Số 2026 là số sơ bộ. Chưa có số theo
  tỉnh, theo nửa tháng, riêng quý 2 đến 4.
- EXP-09 cần số nhập khẩu do phía Đức ghi nhận và EXP-11 cần số nửa tháng: dự kiến không đạt.
- Câu so sánh nhiều hiệp định (FTA-011) và câu liệt kê đủ phụ lục của một thông tư chưa đáng tin; phải mở nguồn đọc lại.
- Chưa có thuế suất. Quy tắc cho một mã HS cụ thể chưa có với ACFTA, AJCEP.
- Với hàng dệt may theo CPTPP, câu trả lời chỉ đúng văn bản cần tra; điều kiện phải tra theo mã HS trong Phụ lục VII.
- Phép kiểm so số, điều khoản, ngày, không so ý. Model có thể bỏ chữ "có thể" hay gộp nhiều quy tắc làm một mà vẫn qua.
- Nguồn dưới câu trả lời là trang có nội dung được dẫn. Ngày hiệu lực lấy từ danh mục văn bản, chưa kèm địa chỉ của danh mục.
- Máy chủ miễn phí chặn khi gọi nhiều: qwen từ 11:19 ngày 30/12, nemotron-ultra ở cuối vòng chấm thứ hai.
- Tốc độ phụ thuộc máy chủ model miễn phí: 7,7 đến 18,1 giây một câu trong buổi sáng 30/12, 67,5 giây
  ngày 28/12, không trả lời tối 29/12. Buổi trình bày cần video dự phòng hoặc một model trả phí.
- Đã nạp thêm tối 30/12: AKFTA (49/2025), CEPA Việt Nam – UAE (24/2026), quy tắc mặt hàng VKFTA (09/2022), Nghị định 31/2018.
  Chưa nạp: ATIGA, AANZFTA, phụ lục VJEPA, Thông tư 26/2026 sửa đổi CEPA, Nghị định 449/2026 (thay 31/2018 từ 01/07/2027).
- Bốn file vừa nạp còn dính phần "Bài viết liên quan" của trang web ở đoạn cuối: 4 trong 2.479 đoạn.
- Danh mục hiệu lực văn bản do người cập nhật tay; có thông tư mới mà chưa thêm vào thì hệ thống không biết.

## Rủi ro

| Rủi ro | Đang chặn bằng | Còn lại |
| --- | --- | --- |
| Model bịa số | so từng số với bằng chứng trước khi hiện | câu về văn bản có thể đúng chữ mà sai ý |
| Dùng văn bản hết hiệu lực | danh mục hiệu lực theo ngày hỏi | danh mục cập nhật chậm |
| Trang web hoặc văn bản chứa câu lệnh | nội dung chỉ là dữ liệu; chuyên gia văn bản chỉ có một công cụ, chỉ đọc | |
| Lộ khóa, dữ liệu riêng qua trace | che trước khi gửi | mẫu che chưa chắc đủ khi có dữ liệu khách hàng |
| Quyền lưu kết quả Tavily | chỉ lưu địa chỉ, tiêu đề, giờ xem, mã băm | chờ xác nhận; nguồn web tắt cho tới khi duyệt |

## Một cải tiến ưu tiên cho tuần sau

Đề xuất, chờ người làm chốt: tự chuyển sang model dự phòng khi model chính bị chặn (429) hay hết giờ. Ngày 30/12 việc này
làm mất gần cả ngày. Tiếp theo là cho hỏi số do nước đối tác ghi nhận (EXP-09): số UN Comtrade đã có trong database, chỉ
thiếu bước đọc và lời giải thích vì sao hai nguồn lệch nhau (FOB và CIF, mã hàng, thời điểm).
