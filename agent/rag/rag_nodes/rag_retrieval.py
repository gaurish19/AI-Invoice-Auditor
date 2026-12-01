from logging_setup import get_logger
from llm import embedding_model
from rag import qdrant_store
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

    logger.info("Retrieved %d chunk(s)", len(chunks))
    return {"retrieved_chunks": chunks}
