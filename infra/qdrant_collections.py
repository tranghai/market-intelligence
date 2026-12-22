"""Tạo Qdrant collection cho Market Intelligence (đề xuất của Claude, chưa chốt).

Một collection dùng chung `mi_chunks_v1` + lọc payload theo tenant, thay vì một
collection cho mỗi tenant. Đổi model embedding thì tạo `mi_chunks_v2` và chuyển alias.
Chạy: python qdrant_collections.py  (cần qdrant-client >= 1.12, Qdrant đang chạy)
"""
import os

from qdrant_client import QdrantClient, models

COLLECTION = "mi_chunks_v1"
ALIAS = "mi_chunks"

client = QdrantClient(url=os.environ.get("MI_QDRANT_URL", "http://localhost:6333"))

client.create_collection(
    collection_name=COLLECTION,
    vectors_config={
        # BGE-M3 dense, 1024 chiều, cosine
        "dense": models.VectorParams(
            size=1024,
            distance=models.Distance.COSINE,
            on_disk=True,
        ),
    },
    sparse_vectors_config={
        # BGE-M3 lexical weights; IDF modifier không cần vì trọng số đã do model sinh
        "sparse": models.SparseVectorParams(
            index=models.SparseIndexParams(on_disk=False),
        ),
    },
    hnsw_config=models.HnswConfigDiff(m=16, ef_construct=200, payload_m=16),
    quantization_config=models.ScalarQuantization(
        scalar=models.ScalarQuantizationConfig(
            type=models.ScalarType.INT8, quantile=0.99, always_ram=True
        )
    ),
)

# Index payload: các trường dùng để lọc ở mọi truy vấn
KEYWORD = [
    "tenant_scope",      # "shared" hoặc tenant_id
    "dataset_code",
    "source_code",
    "doc_type",
    "license_status",    # chỉ APPROVED được retrieval mặc định
    "content_retention",
    "injection_risk",    # loại "high" mặc định
    "language",
    "geo_codes",         # mảng: ["79","01"]
    "industry_codes",    # mảng: ["VSIC2025:...", "HS2022:0901"]
    "sector_codes",      # mảng: ["EXPORT","MARITIME","ECOMMERCE","FNB"] (migration 0002)
    "facility_ids",      # mảng uuid cảng/bến (migration 0002)
    "company_ids",       # mảng uuid
    "embedding_model",
]
for f in KEYWORD:
    is_tenant = f == "tenant_scope"
    client.create_payload_index(
        COLLECTION,
        field_name=f,
        field_schema=models.KeywordIndexParams(type="keyword", is_tenant=is_tenant),
    )

client.create_payload_index(COLLECTION, "published_at", models.PayloadSchemaType.DATETIME)
client.create_payload_index(COLLECTION, "credibility_score", models.PayloadSchemaType.FLOAT)
client.create_payload_index(COLLECTION, "document_id", models.PayloadSchemaType.UUID)
client.create_payload_index(COLLECTION, "version_id", models.PayloadSchemaType.UUID)

client.update_collection_aliases(
    change_aliases_operations=[
        models.CreateAliasOperation(
            create_alias=models.CreateAlias(collection_name=COLLECTION, alias_name=ALIAS)
        )
    ]
)

# Payload mẫu của một point (point id = doc.document_chunks.chunk_id):
EXAMPLE_PAYLOAD = {
    "chunk_id": "uuid",
    "document_id": "uuid",
    "version_id": "uuid",
    "tenant_scope": "shared",
    "dataset_code": "VN_NSO_SOCIOECON_MONTHLY",
    "source_code": "VN_NSO",
    "doc_type": "press_release",
    "title": "Tình hình kinh tế - xã hội tháng 11 năm 2026",
    "canonical_url": "https://...",
    "published_at": "2026-12-06T00:00:00+07:00",
    "language": "vi",
    "geo_codes": ["VNM", "79"],
    "industry_codes": [],
    "sector_codes": ["EXPORT"],
    "facility_ids": [],
    "company_ids": [],
    "page_from": 4,
    "page_to": 4,
    "section_path": ["Thương mại, dịch vụ"],
    "license_status": "APPROVED",
    "content_retention": "full_text",
    "injection_risk": "none",
    "credibility_score": 0.86,
    "embedding_model": "BAAI/bge-m3",
    # Không lưu toàn văn trong payload: text lấy từ Postgres theo chunk_id,
    # để xóa/thu hồi license chỉ cần làm ở một nơi.
}


def hybrid_search(dense_vec, sparse_vec, tenant_id: str, geo: list[str] | None = None,
                  sectors: list[str] | None = None, limit: int = 40):
    """Hybrid dense + sparse, gộp RRF; reranker bge-reranker-v2-m3 chạy sau, ngoài Qdrant."""
    must = [
        models.FieldCondition(key="license_status", match=models.MatchValue(value="APPROVED")),
        models.FieldCondition(key="tenant_scope", match=models.MatchAny(any=["shared", tenant_id])),
    ]
    must_not = [models.FieldCondition(key="injection_risk", match=models.MatchValue(value="high"))]
    if geo:
        must.append(models.FieldCondition(key="geo_codes", match=models.MatchAny(any=geo)))
    if sectors:
        must.append(models.FieldCondition(key="sector_codes", match=models.MatchAny(any=sectors)))
    flt = models.Filter(must=must, must_not=must_not)
    return client.query_points(
        collection_name=ALIAS,
        prefetch=[
            models.Prefetch(query=dense_vec, using="dense", filter=flt, limit=limit),
            models.Prefetch(query=models.SparseVector(**sparse_vec), using="sparse", filter=flt, limit=limit),
        ],
        query=models.FusionQuery(fusion=models.Fusion.RRF),
        limit=limit,
        with_payload=True,
    )
