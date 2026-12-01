from langchain_text_splitters import RecursiveCharacterTextSplitter

from rag import qdrant_store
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
    return [chunk for chunk in _splitter.split_text(text) if chunk.strip()]


def _status_bucket(recommendation: str | None, revalidated: bool) -> str:
    rec = (recommendation or "").lower()
    if "approve" in rec:
        return "approved_after_revalidation" if revalidated else "auto_approved"
    if "reject" in rec:
        return "rejected"
    if "review" in rec or "manual" in rec:
        return "manual_review"
    return "unknown"


def indexing_node(state: State) -> dict:
    fields = state.get("extracted_fields") or {}
    vendor = fields.get("vendor_name") or ""
    invoice_number = fields.get("invoice_number") or ""
    language = state.get("source_language") or "en"
    recommendation = state.get("recommendation") or ""
    status_bucket = _status_bucket(recommendation, bool(state.get("revalidated")))
    metadata = {
        "invoice_number": invoice_number,
        "vendor": vendor,
        "language": language,
        "recommendation": recommendation,
        "status_bucket": status_bucket,
        "invoice_date": str(fields.get("invoice_date") or ""),
        "total_amount": str(fields.get("total_amount") or ""),
        "currency": fields.get("currency") or "",
    }

    invoice_text = state.get("translated_text") or state.get("raw_extracted_text") or ""
    qdrant_store.index_chunks(
        state["invoice_id"],
        metadata,
        _chunk(invoice_text),
        "invoice",
        embedding_model,
    )

    summary = (
        f"Invoice {invoice_number or 'without an invoice number'} from vendor {vendor or 'unknown vendor'}. "
        f"Written in language {language}. Status: {qdrant_store.STATUS_LABELS[status_bucket]} "
        f"(recommendation: {recommendation or 'none'}). "
        f"Invoice date: {metadata['invoice_date'] or 'unknown'}. "
        f"Total: {metadata['total_amount'] or 'unknown'} {metadata['currency']}."
    )
    qdrant_store.index_chunks(state["invoice_id"], metadata, [summary], "summary", embedding_model)

    report_summary = state.get("report_summary")
    if report_summary:
        qdrant_store.index_chunks(
            state["invoice_id"],
            metadata,
            _chunk(report_summary),
            "report",
            embedding_model,
        )

    logger.info("Indexed invoice %s in Qdrant", state["invoice_id"])
    return {}

