# Chi phí và ROI

Lệnh tính: `python -m mi cost logs\<file agent-check>.jsonl`. Giá và giả định ở `evals/costs.yaml`.

## Chi phí model của một câu

Token **đo được** trong lượt chạy 28/12/2026 lúc 23:37; giá là **giá công bố**, đọc ngày 29/12/2026. NVIDIA đang cho dùng
thử miễn phí, nên giá của qwen là giá tham khảo ở nhà cung cấp khác.

| Câu | Token vào / ra | qwen4-35b-a3b | gpt-6-luna | gpt-6.1-sol |
| --- | --- | --- | --- | --- |
| Cả số liệu và văn bản | 8.908 / 642 | 0,00077 USD | 0,00121 USD | 0,02424 USD |
| So bốn hiệp định (FTA-011) | 24.085 / 1.095 | 0,00184 USD | 0,00296 USD | 0,05912 USD |
| Từ chối ngay (FTA-015) | 388 / 20 | 0,00003 USD | 0,00005 USD | 0,00098 USD |

Trung bình trên 37 câu golden, đo ngày 30/12/2026 lúc 08:45. Hai lượt sau là 4.422 / 307 và 4.345 / 277:

| Nhóm câu | Token vào / ra | qwen4-35b-a3b | gpt-6-luna | gpt-6.1-sol |
| --- | --- | --- | --- | --- |
| Số liệu | 1.446 / 327 | 0,00020 USD | 0,00031 USD | 0,00616 USD |
| Quy tắc xuất xứ | 7.801 / 241 | 0,00055 USD | 0,00090 USD | 0,01801 USD |
| **Trung bình** | **4.022 / 292** | 0,00035 USD | 0,00055 USD | 0,01097 USD |

Hai chuyên gia chạy song song làm câu trả lời nhanh hơn, nhưng vẫn trả đủ tiền cả hai.

## ROI phụ thuộc vào gì

Với 300 câu một tháng, tiền model là 0,23 USD (qwen) đến 7,27 USD (gpt-6.1-sol) nếu câu nào cũng như dòng đầu bảng trên.
Vậy model không quyết định ROI. Ba thứ quyết định là: số câu mỗi tháng, tỷ lệ câu dùng được, và thời gian làm tay.

Bảng dưới trả lời: **làm tay một câu phải tốn ít nhất bao nhiêu phút thì năm đầu hòa vốn?** Tính với giả định trong
`evals/costs.yaml`: 100.000 đồng một giờ công, 5 phút đọc lại mỗi câu, 60 USD máy chủ một tháng, 160 giờ xây dựng tính
gấp đôi giá giờ công.

| Tỷ lệ câu dùng được | 150 câu một tháng | 300 câu | 600 câu |
| --- | --- | --- | --- |
| 60% | 36,7 phút | 22,5 | 15,4 |
| 70% | 31,4 | 19,3 | 13,2 |
| 80% | 27,5 | 16,9 | 11,6 |
| 90% | 24,4 | 15,0 | 10,3 |

Đọc bảng: nếu 80% câu dùng được và một phòng hỏi 300 câu một tháng, hệ thống chỉ đáng làm khi mỗi câu làm tay tốn trên
17 phút.

## Đo được gì, giả định gì

| Số | Trạng thái |
| --- | --- |
| Token trung bình | **đo được**, bảng trên |
| Tỷ lệ câu dùng được | **đo được**: 84% đến 89% theo máy chấm, 78% đến 86% khi đọc tay (29 đến 32/37) |
| Số phút làm tay, số câu mỗi tháng | **giả định** 25 phút và 300 câu; thay bằng số phỏng vấn |
| Giá giờ công, máy chủ, giờ xây dựng | **giả định** |

Với các giả định đó và model qwen, ROI năm đầu là 72% khi 78% câu dùng được và 96% khi 86% câu dùng được; hòa vốn khi một
câu làm tay tốn 17,2 hay 15,6 phút. ROI đứng trên giả định 25 phút, nên khi trình bày hãy nói mức hòa vốn trước.
