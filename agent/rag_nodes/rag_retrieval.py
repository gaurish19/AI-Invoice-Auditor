from llm import embedding_model
from logging_setup import get_logger
from services import db, qdrant_store
from state import RAGState

logger = get_logger(__name__)


def retrieval_node(state: RAGState) -> dict:
    logger.info("Retrieving chunks from Qdrant for question=%r", state["question"])

    chunks = qdrant_store.search(
        state["question"],
        embedding_model,
        invoice_id=state.get("invoice_id"),
        top_k=8,
    )

    question = state["question"].lower()
    latest_words = ("last", "latest", "most recent")
    if (
        "invoice" in question
        and any(word in question for word in latest_words)
        and any(word in question for word in ("process", "processed", "uploaded", "imported"))
    ):
        latest = db.get_latest_invoice(state.get("invoice_id") if state.get("invoice_id") else None)
        if latest:
            file_name = (latest.get("file_path") or "unknown").rsplit("/", 1)[-1]
            latest_chunk = (
                "Latest processed invoice from the audit database: "
                f"file={file_name}; invoice_number={latest.get('invoice_number') or 'not extracted'}; "
                f"vendor={latest.get('vendor_name') or 'unknown'}; po_number={latest.get('po_number') or 'not extracted'}; "
                f"validation_status={latest.get('validation_status') or 'unknown'}; "
                f"recommendation={latest.get('recommendation') or 'unknown'}; "
                f"processed_at={latest.get('processed_at') or 'unknown'}"
            )
            chunks.insert(0, {
                "chunk_text": latest_chunk,
                "source_type": "audit_metadata",
                "invoice_id": latest.get("invoice_id"),
            })

    logger.info("Retrieved %d chunk(s)", len(chunks))
    return {"retrieved_chunks": chunks}
