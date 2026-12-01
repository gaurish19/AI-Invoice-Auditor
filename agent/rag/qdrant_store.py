import os
import uuid

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchAny,
    MatchValue,
    PointStruct,
    VectorParams,
)

qdrant = QdrantClient(
    host=os.environ.get("QDRANT_HOST", "qdrant"),
    port=int(os.environ.get("QDRANT_PORT", 6333)),
)

COLLECTION = "invoice_chunks"
VECTOR_SIZE = 1536

STATUS_LABELS = {
    "auto_approved": "auto-approved",
    "approved_after_revalidation": "approved after revalidation",
    "manual_review": "needs manual review",
    "rejected": "rejected",
    "unknown": "unknown status",
}


def ensure_collection() -> None:
    existing = [c.name for c in qdrant.get_collections().collections]
    if COLLECTION not in existing:
        qdrant.create_collection(
            COLLECTION,
            vectors_config=VectorParams(
                size=VECTOR_SIZE,
                distance=Distance.COSINE,
            ),
        )


def delete_invoice_chunks(invoice_id: str) -> None:
    ensure_collection()
    qdrant.delete(
        COLLECTION,
        points_selector=Filter(
            must=[FieldCondition(key="invoice_id", match=MatchValue(value=invoice_id))]
        ),
    )


def index_chunks(
    invoice_id: str,
    metadata: dict,
    chunks: list[str],
    source_type: str,
    embedding_model,
) -> None:
    if not chunks:
        return

    ensure_collection()
    vectors = embedding_model.embed_documents(chunks)

    points = [
        PointStruct(
            id=str(uuid.uuid4()),
            vector=vector,
            payload={
                **metadata,
                "invoice_id": invoice_id,
                "chunk_text": chunk,
                "source_type": source_type,
            },
        )
        for chunk, vector in zip(chunks, vectors)
    ]
    qdrant.upsert(COLLECTION, points=points)


def list_summaries(filters: dict | None = None) -> list[dict]:
    """Return one payload per invoice from its "summary" point, matching every filter.
    A list value matches any of its items. Metadata lookups go through Qdrant, not SQL."""
    ensure_collection()
    conditions = [FieldCondition(key="source_type", match=MatchValue(value="summary"))]
    for key, value in (filters or {}).items():
        if isinstance(value, list):
            conditions.append(FieldCondition(key=key, match=MatchAny(any=value)))
        else:
            conditions.append(FieldCondition(key=key, match=MatchValue(value=value)))

    summaries: dict[str, dict] = {}
    offset = None
    while True:
        points, offset = qdrant.scroll(
            COLLECTION,
            scroll_filter=Filter(must=conditions),
            limit=256,
            offset=offset,
            with_payload=True,
            with_vectors=False,
        )
        for point in points:
            summaries.setdefault(point.payload["invoice_id"], dict(point.payload))
        if offset is None:
            break
    return sorted(summaries.values(), key=lambda s: s.get("invoice_number") or "")


def search(
    query: str,
    embedding_model,
    invoice_id: str | None = None,
    top_k: int = 4,
) -> list[dict]:
    ensure_collection()
    query_vector = embedding_model.embed_query(query)
    query_filter = None

    if invoice_id:
        query_filter = Filter(
            must=[FieldCondition(key="invoice_id", match=MatchValue(value=invoice_id))]
        )

    results = qdrant.search(
        COLLECTION,
        query_vector=query_vector,
        query_filter=query_filter,
        limit=top_k,
    )

    return [
        {
            **r.payload,
            "chunk_text": r.payload.get("chunk_text", ""),
            "source_type": r.payload.get("source_type"),
            "invoice_id": r.payload.get("invoice_id"),
        }
        for r in results
    ]
