# Kết quả, giới hạn, cải tiến

## Đã đo

| Phép đo | Kết quả | Ngày |
| --- | --- | --- |
| Test tự động, chạy trong CI ở mỗi pull request | đạt | mỗi lần đẩy code |
| Đối chiếu số trong database với bộ golden | 72/72 | 27/12/2026 |
| Tìm văn bản cho 15 câu FTA | 13 đạt, 1 đạt một phần (thiếu Thông tư 41/2022/TT-BCT), 1 phải tự đọc | 27/12/2026 |

Chạy thử với model thật, ngày 28/12/2026. Mỗi lượt sửa theo log của lượt trước; bộ câu của lượt đầu khác ba lượt sau.

| Lượt | Máy chấm đạt | Thời gian giữa | Lâu nhất |
| --- | --- | --- | --- |
| 21:12 | 16/17 | 51,9 giây | 261,5 giây |
| 22:47 | 9/12 | 131,9 giây | 169,4 giây |
| 23:21 | 9/12 | 44,4 giây | 75,0 giây |
| 23:37 | 11/12 | 67,5 giây | 121,8 giây |

Đọc tay lượt 23:37 thấy **hai câu máy chấm đạt nhưng thật ra sai** (xem [operations.md](operations.md)). Vì vậy con số
đúng của lượt đó là 9/12, và phép chấm đã được siết lại.

## Đủ 37 câu golden, ngày 30/12/2026, code `65a45cd`

| Nhóm | Máy chấm đạt | Đọc tay đạt |
| --- | --- | --- |
| Xuất khẩu | 13/17 | 13/17 |
| Nhập khẩu | 5/5 | 5/5 |
| Quy tắc xuất xứ | 14/15 | 13/15 |
| **Cộng** | **32/37** | **31/37** |

Thời gian: giữa 7,7 giây, 95% dưới 17,3 giây, lâu nhất 25,6 giây.

| Câu chưa đạt | Vì sao | Trạng thái |
| --- | --- | --- |
| EXP-03 | "thị trường nhập khẩu cà phê của Việt Nam" bị hiểu là Việt Nam nhập khẩu | đã sửa lời dặn, CHƯA ĐO LẠI |
| EXP-09 | cần số do phía Đức ghi nhận | chưa hỗ trợ |
| EXP-11 | cần số nửa tháng | chưa hỗ trợ |
| EXP-12 | hai tốc độ được hỏi đều đúng; máy chấm đòi thêm tốc độ cả nước, là điều câu không hỏi | bỏ đòi hỏi này, CHƯA ĐO LẠI |
| FTA-007 | chỉ nêu tiêu chí xuất xứ, thiếu cộng gộp và De minimis | đã sửa lời dặn, CHƯA ĐO LẠI |
| FTA-011 | máy chấm đạt, nhưng câu dẫn Phụ lục III của Thông tư 05/2022, đã bị Thông tư 32/2022 thay | máy chấm nay bắt lỗi này; chưa sửa cách trả lời |

Model chấm thứ hai (nemotron) chỉ cho đúng 19/37. Đọc tay 13 câu nó chê mà máy chấm cho đạt: chỉ FTA-011 sai thật. Ví dụ
nó coi 14/2026 là văn bản của tương lai, và coi số 11 tháng là số cả năm. Vì vậy điểm báo cáo là điểm đọc tay, không
phải điểm của model chấm.

Tối 29/12 máy chủ model miễn phí không trả lời: 28 câu liền đều hết 3 phút. Nay lệnh dừng sau 3 câu liền không có trả lời.

### Ba cách tìm văn bản (`python -m mi compare-search`)

| Cách tìm | Đủ văn bản | Đúng điều | Điều đúng đứng đầu |
| --- | --- | --- | --- |
| Theo nghĩa | 13/14 | 4/6 | 2/6 |
| Theo từ | 13/14 | 6/6 | 3/6 |
| **Kết hợp** (đang dùng) | 13/14 | 6/6 | 4/6 |

Chỉ 6 câu có ghi điều cần tìm, nên đây là dấu hiệu, chưa phải bằng chứng chắc.

### RAGAS (`python -m mi ragas <file>`)

| Câu | faithfulness | context recall |
| --- | --- | --- |
| FTA-005 | 0,80 | 0,50 |
| FTA-010 | 1,00 | 1,00 |
| FTA-014 | 0,60 | 1,00 |
| FTA-009, FTA-012 | CHƯA ĐO | CHƯA ĐO |

Hai câu cuối hỏng vì lỗi trong code gọi RAGAS, đã sửa. Điểm RAGAS do một model chấm nên là ước lượng; giữ nguyên model chấm giữa các lần chạy thì mới so được. Bộ golden nhỏ và
do chính người làm đề ra, nên điểm cao không có nghĩa là mọi câu hỏi đều được trả lời đúng.

## Giới hạn

- Số 2026 là số sơ bộ. Chưa có số theo tỉnh, theo nửa tháng, riêng quý 2 đến 4.
- EXP-09 cần số nhập khẩu do phía Đức ghi nhận và EXP-11 cần số nửa tháng: dự kiến không đạt.
- Chưa có thuế suất. Quy tắc cho một mã HS cụ thể chưa có với ACFTA, AJCEP, VKFTA.
- Tốc độ phụ thuộc máy chủ model miễn phí: 7,7 giây một câu sáng 30/12, 67,5 giây ngày 28/12, không trả lời tối 29/12.
- ATIGA, AKFTA, CEPA Việt Nam – UAE: file tải được là bản quét, không có chữ, nên chưa nạp được.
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

Đề xuất, chờ người làm chốt: nhận biết điều, phụ lục đã bị văn bản sau thay, để không dẫn bản cũ (FTA-011). Đây là lỗi
duy nhất mà máy chấm bỏ sót, và dẫn nhầm mẫu C/O cũ có thể làm hồ sơ bị trả lại.
