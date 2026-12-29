# Người làm và phần đóng góp

Một người thực hiện: Louis. Vì vậy phải giải thích được mọi phần.

| Phần | Louis | Claude (AI) |
| --- | --- | --- |
| Đề bài, phạm vi, nguồn dữ liệu | quyết định | đề xuất |
| Bộ golden | viết 12 câu FTA đầu, duyệt toàn bộ câu và đáp án | thêm câu, đối chiếu đáp án với văn bản |
| Kiến trúc | chọn và duyệt | đề xuất, viết quy tắc |
| Code, test, tài liệu | đọc và merge từng pull request | viết phần lớn |
| Chạy và kiểm | chạy trên máy với dữ liệu, khóa và model thật; gửi log | đọc log, sửa |
| Duyệt điều khoản của nguồn dữ liệu | duyệt | nêu điều khoản |

Commit do AI viết có tác giả `Claude` hoặc dòng `Co-Authored-By: Claude`. Ai mở lịch sử Git cũng thấy.

## Nhật ký

| Ngày | Việc | Pull request |
| --- | --- | --- |
| 17–19/12 | Database, sổ nguồn dữ liệu, chạy trên Windows | 1–9 |
| 20–22/12 | Nạp World Bank, Comtrade, Hải quan, văn bản FTA; gateway; bộ golden | 10–28 |
| 23–25/12 | Nhập khẩu 2024–2026, số chính thức và điều chỉnh, so cùng kỳ | 29–37 |
| 26–27/12 | Kiến trúc theo tầng, bộ quy tắc cho AI, so sánh số có kiểm chứng | 38–42 |
| 28/12 | Agent với model thật, chuyên gia FTA, tìm web | 43–48 |
| 29/12 | Xếp hạng, chat, chấm golden, chi phí, thêm 7 hiệp định, hồ sơ này | 49–53 |

## Tự kiểm trước review

- [ ] Vẽ lại được luồng một câu hỏi mà không nhìn tài liệu.
- [ ] Mở được chỗ kiểm số và giải thích vì sao một số sai bị chặn.
- [ ] Kể được lỗi Mê-hi-cô: thấy ở đâu, sai từ bước nào, sửa ra sao.
- [ ] Nói được ba giới hạn và một cải tiến.
