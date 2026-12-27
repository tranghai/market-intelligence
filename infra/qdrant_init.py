"""Create the Qdrant collection for document chunks. Safe to run any number of times: it skips what exists.

One shared collection, filtered by tenant in the payload, instead of one collection for each tenant. For another
embedding model, create mi_chunks_v2 and move the alias. Points are written and searched by
src/mi/shared/infrastructure/qdrant/vector_index.py; their payload holds no text.

It talks to MI_QDRANT_URL (default http://localhost:6333, which is right inside the qdrant-init service, as it
shares Qdrant's network). Run on your own machine with QDRANT_HTTP_PORT set to another port, set MI_QDRANT_URL to
that port first, or it reaches whatever else listens on 6333.
"""
import os
import sys
import time

from qdrant_client import QdrantClient, models

URL = os.environ.get("MI_QDRANT_URL", "http://localhost:6333")
COLLECTION = "mi_chunks_v1"
ALIAS = "mi_chunks"

# Fields that searches filter by.
KEYWORDS = [
    "tenant_scope",        # "shared" or a tenant id
    "dataset_code",
    "source_code",
    "doc_type",
    "license_status",      # searches keep APPROVED only
    "content_retention",
    "injection_risk",      # searches leave out "high"
    "language",
    "geo_codes",           # lists: ["79", "01"]
    "industry_codes",      # ["VSIC2025:...", "HS2022:0901"]
    "sector_codes",        # ["EXPORT", "MARITIME", "ECOMMERCE", "FNB"]
    "facility_ids",
    "company_ids",
    "embedding_model",
]
OTHER_INDEXES = {
    "published_at": models.PayloadSchemaType.DATETIME,
    "credibility_score": models.PayloadSchemaType.FLOAT,
    "document_id": models.PayloadSchemaType.UUID,
    "version_id": models.PayloadSchemaType.UUID,
}


def wait_for_qdrant(client: QdrantClient, tries: int = 30) -> None:
    for i in range(tries):
        try:
            client.get_collections()
            return
        except Exception as exc:  # noqa: BLE001 - any error means it is still starting
            print(f"waiting for Qdrant ({i + 1}/{tries}): {exc.__class__.__name__}")
            time.sleep(2)
    sys.exit("Qdrant did not answer on " + URL)


def create_collection(client: QdrantClient) -> None:
    client.create_collection(
        collection_name=COLLECTION,
        # BGE-M3: dense vectors, and lexical weights that need no IDF because the model already weighs the words.
        vectors_config={"dense": models.VectorParams(size=1024, distance=models.Distance.COSINE, on_disk=True)},
        sparse_vectors_config={"sparse": models.SparseVectorParams(index=models.SparseIndexParams(on_disk=False))},
        hnsw_config=models.HnswConfigDiff(m=16, ef_construct=200, payload_m=16),
        quantization_config=models.ScalarQuantization(
            scalar=models.ScalarQuantizationConfig(type=models.ScalarType.INT8, quantile=0.99, always_ram=True)),
    )
    for name in KEYWORDS:
        client.create_payload_index(COLLECTION, name, models.KeywordIndexParams(
            type="keyword", is_tenant=name == "tenant_scope"))
    for name, kind in OTHER_INDEXES.items():
        client.create_payload_index(COLLECTION, name, kind)
    client.update_collection_aliases(change_aliases_operations=[models.CreateAliasOperation(
        create_alias=models.CreateAlias(collection_name=COLLECTION, alias_name=ALIAS))])


def main() -> None:
    client = QdrantClient(url=URL)
    print(f"Qdrant: {URL}")
    wait_for_qdrant(client)
    if client.collection_exists(COLLECTION):
        print(f"collection {COLLECTION} exists, nothing to do")
    else:
        create_collection(client)
        print(f"collection {COLLECTION} created")
    aliases = {a.alias_name: a.collection_name for a in client.get_aliases().aliases}
    if aliases.get(ALIAS) != COLLECTION:
        sys.exit(f"alias {ALIAS} does not point to {COLLECTION}: {aliases}")
    info = client.get_collection(COLLECTION)
    print(f"alias {ALIAS} -> {COLLECTION}; payload indexes: {len(info.payload_schema)}")


if __name__ == "__main__":
    main()
