from llm import rag_llm
from logging_setup import get_logger
from services import cache
from state import RAGState

logger = get_logger(__name__)
MAX_RETRIES = 3


def reflection_node(state: RAGState) -> dict:
    logger.info("Reflecting on answer quality")

    prompt = f"""Score the answer below on three dimensions, each from 0.0 to 1.0:

- relevance: does the answer address the question?
- groundedness: is the answer supported by the context?
- context_relevance: is the retrieved context relevant to the question?

Respond in exactly this format, no other text:

RELEVANCE: <score>
GROUNDEDNESS: <score>
CONTEXT_RELEVANCE: <score>

Question: {state['question']}
Context: {state.get('context', '')}
Answer: {state.get('answer', '')}
"""

    content = cache.cached_llm_invoke(rag_llm, prompt)

    relevance = float(content.split("RELEVANCE:")[1].split("\n")[0].strip())
    groundedness = float(content.split("GROUNDEDNESS:")[1].split("\n")[0].strip())
    context_relevance = float(content.split("CONTEXT_RELEVANCE:")[1].split("\n")[0].strip())

    average = (relevance + groundedness + context_relevance) / 3

    logger.info(
        "Reflection scores: relevance=%.2f groundedness=%.2f context_relevance=%.2f average=%.2f",
        relevance,
        groundedness,
        context_relevance,
        average,
    )

    return {
        "relevance": relevance,
        "groundedness": groundedness,
        "context_relevance": context_relevance,
        "average_score": average,
        "retries": (state.get("retries") or 0) + 1,
    }


def route_reflection(state: RAGState) -> str:
    if state["average_score"] > 0.7:
        return "done"

    if (state.get("retries") or 0) >= MAX_RETRIES:
        return "done"

    return "retry"
