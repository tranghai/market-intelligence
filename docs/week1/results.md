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

## Chưa đo

| Phép đo | Lệnh | Kết quả |
| --- | --- | --- |
| 37 câu golden | `python -m mi agent-check --judge` | CHƯA ĐO |
| RAGAS: faithfulness, context recall | `python -m mi ragas <file>` | CHƯA ĐO |
| Ba cách tìm: theo nghĩa, theo từ, kết hợp | `python -m mi compare-search` | CHƯA ĐO |

Điểm RAGAS do một model chấm nên là ước lượng; giữ nguyên model chấm giữa các lần chạy thì mới so được. Bộ golden nhỏ và
do chính người làm đề ra, nên điểm cao không có nghĩa là mọi câu hỏi đều được trả lời đúng.

## Giới hạn

- Số 2026 là số sơ bộ. Chưa có số theo tỉnh, theo nửa tháng, riêng quý 2 đến 4.
- EXP-09 cần số nhập khẩu do phía Đức ghi nhận và EXP-11 cần số nửa tháng: dự kiến không đạt.
- Chưa có thuế suất. Quy tắc cho một mã HS cụ thể chưa có với ACFTA, AJCEP, VKFTA.
- Model miễn phí chậm: một câu mất khoảng một phút, có lúc máy chủ không trả lời.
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

Chọn sau khi có điểm golden: nhóm câu sai nhiều nhất được làm trước. **CHƯA CHỌN**
