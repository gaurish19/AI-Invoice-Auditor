from config import load_persona
from llm import rag_llm
from logging_setup import get_logger
from services import cache
from state import RAGState

logger = get_logger(__name__)


def generation_node(state: RAGState) -> dict:
    logger.info("Generating answer")

    history = (state.get("conversation_history") or [])[-5:]
    history_block = ""
    if history:
        history_block = (
            "Previous conversation (for resolving follow-up references only; "
            "don't restate earlier answers unless asked):\n"
            + "\n".join(
                f"Q: {turn['question']}\nA: {turn['answer']}" for turn in history
            )
            + "\n\n"
        )

    prompt = f"""{load_persona("rag_assistant")}

Answer the question using only the context below. If the context is insufficient, say so plainly.

{history_block}Context:

{state.get('context', '')}

Question: {state['question']}

Answer:"""

    answer = cache.cached_llm_invoke(rag_llm, prompt)

    return {
        "answer": answer,
        "conversation_history": [{"question": state["question"], "answer": answer}],
    }
