# Bài toán

## Vấn đề

Muốn trả lời đúng một câu về xuất nhập khẩu, người làm phải ghép nhiều nguồn, và nguồn thay đổi theo thời gian:

- Số liệu Hải quan nằm trong nhiều biểu PDF của từng tháng. Cùng một tháng có bản sơ bộ, bản chính thức và bản điều
  chỉnh, số trong đó khác nhau.
- Quy tắc xuất xứ nằm ở nhiều thông tư sửa đổi, thay thế nhau. Thông tư 11/2020/TT-BCT về EVFTA đã bị Thông tư
  14/2026/TT-BCT thay từ 10/05/2026. Dùng nhầm bản cũ là làm sai hồ sơ.

## Người dùng

Người phụ trách xuất khẩu hoặc phân tích thị trường ở một công ty có bán hàng ra nước ngoài. Ví dụ dùng để trình bày:
dệt may và cà phê. Họ cần biết hai việc:

1. Thị trường đang tăng hay giảm, so cùng kỳ, theo lượng và theo giá trị.
2. Hàng phải đạt quy tắc xuất xứ nào, theo văn bản nào còn hiệu lực, để hưởng thuế ưu đãi.

Hôm nay họ mở từng file, tự tính, rồi tự tra văn bản còn hiệu lực hay không. **Đây là giả định, chờ phỏng vấn xác nhận.**

## Giá trị

Một câu trả lời ngắn, mở lại được nguồn của từng số, và nói rõ khi không có dữ liệu.

| Chỉ số | Mức cần đạt | Đo bằng | Kết quả |
| --- | --- | --- | --- |
| Câu có số đối chiếu trả lời đúng | 17/19 | `agent-check`, nhóm EXP và IMP | 16/19 ở cả bốn lượt, đọc tay (30/12/2026) |
| Câu FTA dẫn đúng văn bản còn hiệu lực | 12/14 | `agent-check`, nhóm FTA | 9 đến 12/14 qua bốn lượt, đọc tay (30/12/2026): **chưa đạt ổn định** |
| Từ chối khi không có dữ liệu | mọi câu | EXP-06, FTA-015 | 2/2 (30/12/2026) |
| Thời gian làm tay một câu | chốt sau phỏng vấn | phỏng vấn | CHƯA ĐO |

## Ngoài phạm vi

Số liệu riêng của từng công ty, giá mua trong nước, dự báo, thuế suất, và quy tắc cho một mã HS cụ thể của các hiệp định
chưa nạp bảng này. Các ngành hàng hải, thương mại điện tử, F&B là việc của các tuần sau.

## Áp dụng FDE

Đây là tập làm theo cách của Forward Deployed Engineer, chưa phải triển khai cho khách hàng.

| Nguyên tắc | Đã làm | Còn thiếu |
| --- | --- | --- |
| Làm cùng người dùng | Người đặt đề bài duyệt từng câu trong bộ golden | Phỏng vấn một người làm xuất khẩu |
| Lát cắt nhỏ chạy được, lặp nhanh | Mỗi pull request chạy thử được; ngày 28/12 chạy nhiều vòng với model thật, mỗi vòng sửa theo log | Cho người dùng thật thử |
| Chịu trách nhiệm về kết quả | Chỉ số ở bảng trên đặt trước khi đo | Số đo |

### Phiếu phỏng vấn (15 phút)

| Câu hỏi | Trả lời |
| --- | --- |
| Lần gần nhất anh/chị phải tìm một số liệu hoặc một thông tư là khi nào? Làm từng bước ra sao? | |
| Mỗi lần như vậy mất bao nhiêu phút? Một tháng khoảng bao nhiêu lần? | |
| Đã bao giờ dùng nhầm số cũ hoặc văn bản hết hiệu lực chưa? Hậu quả là gì? | |
| Nếu có câu trả lời kèm nguồn, anh/chị mất bao lâu để kiểm lại trước khi dùng? | |

Người trả lời, vị trí, ngày: *(ghi vị trí, không ghi tên hay công ty vì repo công khai)*
