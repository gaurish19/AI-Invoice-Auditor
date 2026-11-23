from langchain_text_splitters import RecursiveCharacterTextSplitter
from services import qdrant_store
from llm import embedding_model
from logging_setup import get_logger
from state import State

logger = get_logger(__name__)

_splitter = RecursiveCharacterTextSplitter(
    chunk_size=800,
    chunk_overlap=150,
    separators=["\n\n", "\n", " ", ""],
)

def _chunk(text: str) -> list[str]:
    if not text or not text.strip():
        return []
    return [c for c in _splitter.split_text(text) if c.strip()]

def indexing_node(state: State) -> dict:
    fields = state.get("extracted_fields") or {}
    vendor = fields.get("vendor_name", "")
    language = state.get("source_language") or "en"

    invoice_text = state.get("translated_text") or state.get("raw_extracted_text") or ""
    qdrant_store.index_chunks(state["invoice_id"], vendor, language, _chunk(invoice_text), "invoice", embedding_model)
    report_summary = state.get("report_summary")

    if report_summary:
        file_name = (state.get("file_path") or "unknown").rsplit("/", 1)[-1]
        report_context = (
            f"Invoice audit record: file={file_name}; invoice_number={fields.get('invoice_number') or 'not extracted'}; "
            f"vendor={vendor or 'unknown'}; po_number={fields.get('po_number') or 'not extracted'}; "
            f"currency={fields.get('currency') or 'unknown'}; total_amount={fields.get('total_amount') or 'not extracted'}; "
            f"validation_status={state.get('validation_status') or 'unknown'}; "
            f"recommendation={state.get('recommendation') or 'unknown'}; "
            f"summary={report_summary}"
        )
        qdrant_store.index_chunks(state["invoice_id"], vendor, language, _chunk(report_context), "report", embedding_model)

    logger.info("Indexed invoice %s in Qdrant", state["invoice_id"])
    return {}