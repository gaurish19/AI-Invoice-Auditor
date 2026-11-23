from logging_setup import get_logger
from state import RAGState

logger = get_logger(__name__)


def augmentation_node(state: RAGState) -> dict:
    logger.info("Assembling context")

    context = "\n\n".join(c["chunk_text"] for c in state.get("retrieved_chunks") or [])
    return {"context": context}
