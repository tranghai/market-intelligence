# Năm tầng harness

Mỗi tầng có một chỗ trong code. Hai cột cuối là test có thật, chạy bằng `python scripts/check.py`; các test trong
`tests/integration` cần một database thử.

| Tầng | Trả lời câu hỏi | Ở đâu | Ca đạt | Ca bị chặn |
| --- | --- | --- | --- | --- |
| Điều phối | Bước nào chạy tiếp? | `research/infrastructure/orchestration/question_graph.py` | `test_question_for_both_gets_the_figures_then_the_rules` | `test_no_data_is_read_for_a_question_out_of_scope` |
| Ngữ cảnh | Model được biết những gì? | `research/infrastructure/llm/prompts.py`, `question_model.py`, `domain/follow_up.py` | `test_follow_up_is_read_with_the_turns_before_it` | `test_a_question_cannot_close_its_tag` |
| Công cụ | Lấy dữ liệu bằng cách nào? | `retrieval/application/tools.py`, `entrypoints/mcp_server/` | `test_mcp_round_trip` | `test_it_cannot_search_for_ever_or_use_another_tool` |
| Kiểm chứng | Điều gì luôn phải đúng? | `research/domain/claims.py`, `domain/passages.py`, quyền trong PostgreSQL | `test_rounded_number_is_backed` | `test_wrong_number_or_unit_is_not`, `test_another_tenant_sees_nothing` |
| Vận hành | Chuyện gì đã xảy ra? | `research/infrastructure/tracing.py`, `step_log.py`, `postgres/runs.py`, `ops.audit_events` | `test_answer_is_kept_with_its_evidence_and_read_again` | `test_private_text_is_covered` |

## Ba điều cần nói khi trình bày

1. **Quyền không nằm trong lời nhắc.** Nguồn chưa duyệt thì gateway không đọc được, vì database kiểm
   `catalog.can_fetch`. Tenant do code đặt; câu hỏi không đổi được.
2. **Model không được giữ số.** Code đọc số bằng SQL và tính. Model chỉ viết câu, rồi code so lại từng số, đơn vị, chiều
   tăng giảm với số đã đọc. Hai lần viết đều sai thì hiện câu do code viết.
3. **Ghi nhật ký không thay cho kiểm quyền.** Mất LangSmith thì nhật ký trong database vẫn đủ, và quyền vẫn được kiểm.

## Giới hạn cứng cho một câu hỏi

| Giới hạn | Mức | Khi chạm |
| --- | --- | --- |
| Thời gian | 3 phút | hiện phần đã xong, nói phần thiếu; chưa có gì thì báo lỗi |
| Lần gọi công cụ | 60 | gateway từ chối |
| Tìm thêm văn bản | 2 lượt model, 3 lần tìm | viết từ những đoạn đã có |
| Viết lại | 1 lần | số liệu: câu do code viết; văn bản: bỏ câu còn sai |
| Tìm web | 1 lần cho mỗi phần thiếu, 40 lần một ngày | nói là không tìm được |
