# Data Foundation: DDL đề xuất (migration 0001)

> Trong repo này các file đã chuyển chỗ: `schema.sql` → `db/migrations/0001_schema.sql`, `migration_0002_multi_sector.sql` → `db/migrations/0002_multi_sector.sql`, các seed → `db/seeds/`, `golden_set_draft.yaml` → `evals/golden/pilot_draft.yaml`, `qdrant_collections.py` → `infra/`. Cách build đầy đủ: `docs/RUN.md`.

Bản đề xuất của Claude để chủ dự án review, ngày 2026-12-16. Chưa phải quyết định đã chốt.
Giải thích chi tiết nằm trong Claude Doc "Data Foundation Market Intelligence: review, thiết kế thu thập dữ liệu, database và plan khởi động".

| File | Nội dung |
| --- | --- |
| `schema.sql` | PostgreSQL 16: 10 schema, 65 bảng/partition/view, RLS theo tenant, evidence bất biến |
| `seed_reference.sql` | Đơn vị, hệ phân ngành VSIC 2018/2025, HS 0901/2101, quốc gia + 2 thành phố mẫu, license |
| `migration_0002_multi_sector.sql` | Pilot đa ngành: nguồn vào grain (sửa lỗi 0001), `ref.facilities` cho cảng, quan sát theo cảng/công ty, taxonomy `MI_SECTOR`, trade_flows nhận số Hải quan, view so sánh nhiều nguồn |
| `seed_sectors.sql` | 4 ngành pilot, nhóm hàng Hải quan mẫu, đơn vị TEU, 12 chỉ tiêu ngành |
| `golden_set_draft.yaml` | 24 câu hỏi nháp: 6 xuất khẩu, 5 hàng hải, 5 TMĐT, 4 F&B, 4 liên ngành |
| `qdrant_collections.py` | Collection `mi_chunks_v1` (BGE-M3 dense 1024 + sparse), payload index, alias, hàm hybrid RRF |

Đã kiểm tra: `schema.sql`, `seed_reference.sql`, `migration_0002_multi_sector.sql` và `seed_sectors.sql` chạy sạch theo thứ tự đó trên PostgreSQL 16.15; smoke test xác nhận
hai nguồn cùng chỉ tiêu cùng tồn tại và hiện trong `obs.v_multi_source_observations`,
evidence không UPDATE được và quan sát trùng grain + revision bị chặn. `qdrant_collections.py` mới kiểm tra cú pháp
và tên API với qdrant-client 1.12.1, chưa chạy với Qdrant thật.

## Sơ đồ quan hệ chính

```mermaid
erDiagram
  data_sources ||--o{ source_datasets : publishes
  source_datasets ||--o{ ingestion_jobs : scheduled_as
  ingestion_jobs ||--o{ ingestion_runs : runs
  source_datasets ||--o{ raw_assets : lands
  ingestion_runs ||--o{ raw_assets : first_fetched
  source_datasets ||--o{ dataset_releases : releases
  dataset_releases ||--o{ indicator_observations : contains
  indicators ||--o{ indicator_observations : measures
  geographies ||--o{ indicator_observations : located
  raw_assets ||--o{ indicator_observations : provenance
  raw_assets ||--o{ document_versions : parsed_into
  documents ||--o{ document_versions : has
  document_versions ||--o{ document_chunks : split_into
  companies ||--o{ company_financials : reports
  companies ||--o{ company_events : has
  raw_assets ||--o{ evidence_items : backs
  evidence_items }o--o{ claims : claim_evidence
  research_runs ||--o{ research_plans : plans
  research_runs ||--o{ research_tasks : executes
  research_tasks ||--o{ agent_steps : steps
  agent_steps ||--o{ tool_calls : calls
  research_runs ||--o{ claims : asserts
  research_runs ||--o{ report_versions : produces
  research_runs ||--o{ research_run_data_pins : pins
  research_runs ||--o{ llm_usage : costs
```

## Chạy thử

```bash
createdb mi && psql -d mi -v ON_ERROR_STOP=1 -f schema.sql -f seed_reference.sql \
  -f migration_0002_multi_sector.sql -f seed_sectors.sql
```
