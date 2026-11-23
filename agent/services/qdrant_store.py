import os
import uuid

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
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
    """Remove previously indexed chunks for this invoice before reindexing.

    index_chunks() always upserts fresh points with new random ids rather than
    replacing by invoice_id, so repeatedly reindexing the same invoice (e.g.
    the bounded revalidation loop in main.py) would otherwise accumulate
    duplicate/stale embeddings in Qdrant on every pass.
    """
    ensure_collection()
    qdrant.delete(
        COLLECTION,
        points_selector=Filter(
            must=[FieldCondition(key="invoice_id", match=MatchValue(value=invoice_id))]
        ),
    )

def index_chunks(
    invoice_id: str,
    vendor: str,
    language: str,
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
                "invoice_id": invoice_id,
                "chunk_text": chunk,
                "source_type": source_type,
                "vendor": vendor,
                "language": language,
            },
        )
        for chunk, vector in zip(chunks, vectors)
    ]
    qdrant.upsert(COLLECTION, points=points)

def search(
    query: str,
    embedding_model,
    invoice_id: str | None = None,
    top_k: int = 8,
) -> list[dict]:
    ensure_collection()
    query_vector = embedding_model.embed_query(query)
    query_filter = None

    if invoice_id:
        query_filter = Filter(
            must=[
                FieldCondition(
                    key="invoice_id",
                    match=MatchValue(value=invoice_id),
                )
            ]
        )

    results = qdrant.search(
        COLLECTION,
        query_vector=query_vector,
        query_filter=query_filter,
        limit=top_k,
    )

    return [
        {
            "chunk_text": r.payload.get("chunk_text", ""),
            "source_type": r.payload.get("source_type"),
            "invoice_id": r.payload.get("invoice_id"),
        }
        for r in results
    ]