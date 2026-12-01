import operator
from typing import Any, Annotated, Dict, List, Optional, TypedDict

class State(TypedDict):
    file_path: str
    file_checksum: Optional[str]
    invoice_id: str
    skip: Optional[bool]
    extraction_method: Optional[str]
    raw_extracted_text: Optional[str]
    extracted_fields: Optional[Dict[str, Any]]
    line_items: Optional[List[Dict[str, Any]]]
    missing_fields: Optional[List[str]]
    source_language: Optional[str]
    translated_text: Optional[str]
    translation_confidence: Optional[float]
    discrepancies: Optional[List[Dict[str, Any]]]
    validation_status: Optional[str]
    recommendation: Optional[str]
    report_summary: Optional[str]
    revalidated: Optional[bool]

class RAGState(TypedDict):
    question: str
    invoice_id: Optional[str]
    retrieved_chunks: Optional[List[Dict[str, Any]]]
    context: Optional[str]
    answer: Optional[str]
    relevance: Optional[float]
    groundedness: Optional[float]
    context_relevance: Optional[float]
    average_score: Optional[float]
    retries: Optional[int]
    # Accumulates across turns within the same thread_id (operator.add appends
    # rather than overwriting) via the PostgresSaver checkpointer in main.py,
    # so follow-up questions in the same chat session have prior Q&A context.
    # Unlike the other fields above (freshly computed per-turn, so they use
    # ordinary last-write-wins channels), this one is specifically meant to
    # persist and grow across separate /query calls sharing a thread_id.
    conversation_history: Annotated[List[Dict[str, str]], operator.add]