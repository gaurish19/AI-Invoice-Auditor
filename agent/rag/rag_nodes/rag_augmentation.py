from logging_setup import get_logger
from state import RAGState

logger = get_logger(__name__)


def augmentation_node(state: RAGState) -> dict:
    logger.info("Assembling context")

    context = "\n\n".join(
        f"[source={chunk.get('source_type') or 'unknown'}; invoice_number={chunk.get('invoice_number') or 'unknown'}; vendor={chunk.get('vendor') or 'unknown'}; language={chunk.get('language') or 'unknown'}]\n{chunk['chunk_text']}"
        for chunk in state.get("retrieved_chunks") or []
    )

    return {"context": context}
