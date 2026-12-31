# Hồ sơ Weekly Review 1

Trợ lý trả lời câu hỏi về xuất nhập khẩu Việt Nam từ 2024 đến tháng 11/2026 và quy tắc xuất xứ trong các hiệp định thương mại tự do
(FTA). Mỗi con số có nguồn; thiếu dữ liệu thì nói là thiếu. Review ngày 01/01/2027, một người thực hiện.

Đường dẫn file trong thư mục này là của bản nộp 01/01/2027 (nhánh `main` hôm đó). Sau đó `research` được tách thành
`harness`, `agents` và `evaluation`: xem [architecture.md](../architecture.md).

Chỗ nào ghi **CHƯA ĐO** là chưa có kết quả thật, không phải kết quả bằng 0.

| Mục trong checklist | Xem ở | Cho xem khi trình bày |
| --- | --- | --- |
| 1. Vấn đề, người dùng, giá trị | [business.md](business.md) | bảng chỉ số |
| 2.1 Quy trình và kiến trúc | [architecture.md](../architecture.md), mục "A question, step by step" | sơ đồ luồng một câu hỏi |
| 2.2 Forward Deployed Engineering | [business.md](business.md), mục "Áp dụng FDE" | phiếu phỏng vấn |
| 2.2 Năm tầng harness | [harness.md](harness.md) | một ca đạt và một ca bị chặn của mỗi tầng |
| 2.2 Chain, agent, router, subagent, handoff, skill, custom workflow | [patterns.md](patterns.md) | `question_graph.py` |
| 2.2 Vận hành với LangSmith | [operations.md](operations.md) | trace của một câu, lỗi thật đã sửa |
| 2.2 Chi phí và ROI | [cost.md](cost.md) | `python -m mi cost` |
| 2.3 Demo | [demo.md](demo.md) | năm câu hỏi, bản quay dự phòng |
| 2.4 Kiểm thử, giới hạn, rủi ro, cải tiến | [results.md](results.md) | bảng kết quả |
| 3. Giải thích code | [demo.md](demo.md), mục "Đọc code theo thứ tự này" | code trên GitHub |
| 3.4 Phần đóng góp | [team.md](team.md) | lịch sử pull request |
| Tài liệu chính thức đã đọc | [research-notes.md](research-notes.md) | |
