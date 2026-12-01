from config import load_persona
from llm import rag_llm
from logging_setup import get_logger
from rag.cache import cached_llm_invoke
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
                f"Q: {turn['question']}\nA: {turn['answer']}"
                for turn in history
            )
            + "\n\n"
        )

    prompt = f"""{load_persona("rag_assistant")}

Rules:
1. Answer only from the Context below.
2. Never invent invoice numbers, PO numbers, vendors, dates, amounts, statuses, discrepancies, or revalidation history.
3. If multiple invoices appear in context, identify the one the Question refers to. Do not combine them.
4. If required evidence is absent, return: "Insufficient context: <specific missing evidence>."
5. Refer to invoices only by invoice number. Never mention internal IDs or UUIDs.
6. Keep the answer concise and factual.

{history_block}Context:

{state.get('context', '')}

Question: {state['question']}

Answer:"""

    answer = cached_llm_invoke(rag_llm, prompt)

    return {
        "answer": answer,
        "conversation_history": [{"question": state["question"], "answer": answer}],
    }
