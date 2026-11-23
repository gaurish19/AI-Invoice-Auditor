import os
import threading
import uuid
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from langgraph.checkpoint.postgres import PostgresSaver
from pydantic import BaseModel

from services import db, cache
from graph import build_graph
from llm import llm
from logging_setup import get_logger
from rag_graph import build_rag_graph
from file_manager import archive_processed_file

logger = get_logger(__name__)

INCOMING_DIR = Path(os.environ.get("INCOMING_DIR", "/app/data/incoming"))
PROCESSED_DIR = Path(
    os.environ.get("PROCESSED_DIR", str(INCOMING_DIR.parent / "processed"))
)
POLL_INTERVAL_SECONDS = 5
SUPPORTED_EXTENSIONS = (
    ".pdf", ".docx", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".gif"
)

app_graph = None
rag_app = None
_checkpointer_cm = None
_stop_monitor = threading.Event()
_in_flight: set[str] = set()
_failed_inputs: dict[str, str] = {}


def _conn_string() -> str:
    return (
        f"postgresql://{os.environ['POSTGRES_USER']}:{os.environ['POSTGRES_PASSWORD']}"
        f"@{os.environ['POSTGRES_HOST']}:{os.environ.get('POSTGRES_PORT', '5432')}"
        f"/{os.environ['POSTGRES_DB']}?options=-csearch_path%3Dlanggraph"
    )


def _monitor_loop():
    while not _stop_monitor.is_set():
        try:
            # Create both folders on startup, including when using a custom
            # INCOMING_DIR/PROCESSED_DIR outside Docker.
            INCOMING_DIR.mkdir(parents=True, exist_ok=True)
            PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

            for input_file in INCOMING_DIR.iterdir():
                if not input_file.is_file() or input_file.suffix.lower() not in SUPPORTED_EXTENSIONS:
                    continue

                path = str(input_file)
                if path in _in_flight:
                    continue

                # A runtime failure is recorded in the audit table. Avoid
                # re-running the same bytes on every poll, but allow a corrected
                # or replaced file at the same path to be processed again.
                failed_checksum = _failed_inputs.get(path)
                if failed_checksum:
                    current_checksum = db.compute_checksum(path)
                    if current_checksum == failed_checksum:
                        continue
                    _failed_inputs.pop(path, None)

                _in_flight.add(path)
                logger.info("Processing %s", path)

                try:
                    invoice_id = str(uuid.uuid4())
                    config = {"configurable": {"thread_id": invoice_id}}
                    result = app_graph.invoke(
                        {"file_path": path, "invoice_id": invoice_id}, config
                    )

                    # A checksum duplicate intentionally exits the graph early.
                    # Every new invoice must reach the reporting node before it
                    # is considered complete and moved out of incoming/.
                    if not result or (
                        not result.get("skip") and not result.get("validation_status")
                    ):
                        raise RuntimeError(
                            "Invoice graph ended without a completed validation/report result"
                        )

                    # Failed attempts are also stored in invoice_audit for the
                    # UI. They count as duplicates at the graph's checksum
                    # node, but must never be archived as successful work.
                    result_checksum = result.get("file_checksum")
                    is_previous_failure = bool(
                        result.get("skip")
                        and result_checksum
                        and db.checksum_is_failed(result_checksum)
                    )
                    if is_previous_failure:
                        _failed_inputs[path] = result_checksum
                        logger.warning(
                            "Leaving previously failed file in %s: %s",
                            INCOMING_DIR,
                            path,
                        )

                except Exception as exc:
                    # Processing failures remain in incoming/. Their checksum
                    # is remembered so the same bytes are not retried on every
                    # poll; replacing the file content makes it eligible again.
                    try:
                        if input_file.is_file():
                            checksum = db.compute_checksum(path)
                            _failed_inputs[path] = checksum
                            db.insert_failed_invoice(path, checksum, str(exc))
                    except Exception:
                        logger.exception("Could not record failed processing for %s", path)
                    logger.exception("Failed to process %s", path)

                else:
                    if not is_previous_failure:
                        # Archive separately from graph execution: an archive
                        # permission/disk error must not be recorded as a failed
                        # invoice when its audit report was already generated.
                        try:
                            archived_path = archive_processed_file(path, PROCESSED_DIR)
                            logger.info(
                                "Finished processing %s (invoice_id=%s); moved to %s",
                                path,
                                invoice_id,
                                archived_path,
                            )
                        except Exception:
                            logger.exception(
                                "Pipeline completed for %s, but archiving to %s failed; "
                                "the file remains available for retry",
                                path,
                                PROCESSED_DIR,
                            )

                finally:
                    _in_flight.discard(path)

        except Exception:
            logger.exception("Monitor loop error")

        _stop_monitor.wait(POLL_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global app_graph, rag_app, _checkpointer_cm

    _checkpointer_cm = PostgresSaver.from_conn_string(_conn_string())
    checkpointer = _checkpointer_cm.__enter__()
    checkpointer.setup()

    app_graph = build_graph(checkpointer)
    rag_app = build_rag_graph(checkpointer)

    _stop_monitor.clear()
    thread = threading.Thread(target=_monitor_loop, daemon=True)
    thread.start()

    try:
        yield
    finally:
        _stop_monitor.set()
        thread.join(timeout=POLL_INTERVAL_SECONDS + 1)
        _checkpointer_cm.__exit__(None, None, None)


app = FastAPI(title="Invoice Auditor Agent", lifespan=lifespan)


@app.get("/health")
def health():
    db.checksum_exists("health-check-noop")
    return {"status": "ok"}


MAX_REVALIDATION_ITERATIONS = int(os.environ.get("MAX_REVALIDATION_ITERATIONS", "5"))

# Mirrors streamlit-ui/tabs/review.py's EDITABLE_FIELDS - the only header
# fields a reviewer can actually correct via /feedback. Line items and other
# extracted-only fields (e.g. tax_amount) aren't editable, so re-flagging
# discrepancies against them on every /revalidate call would keep an invoice
# stuck in "manual review" forever even after the reviewer fixes everything
# they're able to.
EDITABLE_VALIDATION_FIELDS = {
    "invoice_number",
    "vendor_name",
    "po_number",
    "invoice_date",
    "currency",
    "total_amount",
}


def _is_editable_field_discrepancy(field_name: str | None) -> bool:
    """True if a discrepancy's field_name refers to a header field the
    reviewer can edit. Per-line-item checks are tagged "<check>:<item_code>"
    (e.g. "quantity:SKU123", "unit_price:SKU123", "unknown_sku:SKU123") and
    are always excluded since line items are extracted, not user-editable.
    Compound check names (e.g. "total_amount_arithmetic",
    "currency_not_accepted") are matched by prefix against the editable
    field they validate."""
    if not field_name or ":" in field_name:
        return False
    return field_name in EDITABLE_VALIDATION_FIELDS or any(
        field_name.startswith(f"{key}_") for key in EDITABLE_VALIDATION_FIELDS
    )


def _filter_to_editable_fields(discrepancies: list[dict] | None) -> list[dict]:
    return [d for d in (discrepancies or []) if _is_editable_field_discrepancy(d.get("field_name"))]


def _is_auto_verified(recommendation: str | None) -> bool:
    """Classify whether the recommendation counts as fully auto-approved by the
    LLM-driven business validation, vs. still needing manual review/rejection.

    Keyword-based because nodes/reporter.py (which produces `recommendation`)
    is excluded from this assistant's read access; this mirrors the same
    keyword classification already used by the Streamlit UI's badge styling.
    """
    if not recommendation:
        return False
    r = recommendation.lower()
    return "approve" in r and "manual" not in r


def _summarize_discrepancies(discrepancies: list[dict] | None, missing_fields: list[str] | None = None) -> str:
    """Human-readable "why" summary for the audit trail and the Review tab's
    change panel, built from structured discrepancy rows already produced by
    the validation nodes rather than guessing at their internal reasoning."""
    parts = [
        f"{d.get('field_name')}: invoice={d.get('invoice_value')!r} vs erp={d.get('erp_value')!r} "
        f"(deviation={d.get('deviation_pct')}, severity={d.get('severity')})"
        for d in (discrepancies or [])
    ]
    if missing_fields:
        parts.append(f"missing fields: {', '.join(missing_fields)}")
    return "; ".join(parts) if parts else "No discrepancies detected."


@app.post("/invoices/{invoice_id}/revalidate")
def revalidate(invoice_id: str, triggered_by: str = "manual_revalidate"):
    """Re-run the downstream ingestion pipeline (data validation, business
    validation, reporting, and vector re-indexing/"rechunking") and keep
    looping, bounded by MAX_REVALIDATION_ITERATIONS, until the LLM-driven
    recommendation is auto-approved or the cap is hit.

    Deliberately does NOT re-run extraction/translation/field-parsing: those
    nodes derive extracted_fields fresh from the raw document text and would
    silently overwrite any human corrections already applied via /feedback.
    """
    from nodes.indexer import indexing_node
    from nodes.reporter import reporting_node
    from nodes.validator import business_validation_node, data_validation_node
    from services import qdrant_store

    try:
        state = db.load_state_for_revalidation(invoice_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    reason_rejected_initially = _summarize_discrepancies(
        db.get_discrepancies(invoice_id), state.get("missing_fields")
    )

    run_id = str(uuid.uuid4())
    attempts: list[dict] = []
    previous_status = state.get("validation_status")
    previous_recommendation = state.get("recommendation")
    previous_discrepancies = db.get_discrepancies(invoice_id)

    for iteration in range(1, MAX_REVALIDATION_ITERATIONS + 1):
        pre_iteration_status = state.get("validation_status")
        pre_iteration_recommendation = state.get("recommendation")
        pre_iteration_discrepancies = previous_discrepancies

        state.update(data_validation_node(state))
        state.update(business_validation_node(state))

        # Re-validation only rechecks what the reviewer could have just
        # corrected (header fields). Drop discrepancies tied to fields they
        # can't edit (line items, tax_amount, ...) before reporting_node
        # derives validation_status/recommendation from them, so a fix to
        # every editable field can actually reach "approve".
        state["discrepancies"] = _filter_to_editable_fields(state.get("discrepancies"))

        state.update(reporting_node(state))

        # index_chunks() upserts rather than replacing by invoice_id, so clear
        # the invoice's prior chunks before each reindex to avoid accumulating
        # stale/duplicate embeddings across loop iterations.
        qdrant_store.delete_invoice_chunks(invoice_id)
        state.update(indexing_node(state))

        new_discrepancies = state.get("discrepancies") or []
        auto_verified = _is_auto_verified(state.get("recommendation"))

        attempts.append({
            "invoice_id": invoice_id,
            "run_id": run_id,
            "iteration": iteration,
            "triggered_by": triggered_by,
            "previous_validation_status": previous_status,
            "previous_recommendation": previous_recommendation,
            "new_validation_status": state.get("validation_status"),
            "new_recommendation": state.get("recommendation"),
            "discrepancies_before": previous_discrepancies,
            "discrepancies_after": new_discrepancies,
            "reason_before": _summarize_discrepancies(previous_discrepancies),
            "reason_after": _summarize_discrepancies(new_discrepancies),
            "auto_verified": auto_verified,
        })

        # The validation/business-validation nodes appear to be deterministic
        # rule checks against rules.yaml tolerances, not LLM sampling - so if an
        # iteration produces the exact same outcome as the one before it,
        # further iterations would just repeat the same (expensive: each one
        # re-embeds text via indexing_node) work for no benefit. Stop early.
        unchanged_from_previous_iteration = (
            iteration > 1
            and state.get("validation_status") == pre_iteration_status
            and state.get("recommendation") == pre_iteration_recommendation
            and new_discrepancies == pre_iteration_discrepancies
        )

        previous_status = state.get("validation_status")
        previous_recommendation = state.get("recommendation")
        previous_discrepancies = new_discrepancies

        if auto_verified or unchanged_from_previous_iteration:
            break

    db.insert_revalidation_attempts(attempts)

    return {
        "validation_status": state["validation_status"],
        "recommendation": state["recommendation"],
        "iterations_run": len(attempts),
        "auto_verified": attempts[-1]["auto_verified"] if attempts else False,
        "reason_rejected_initially": reason_rejected_initially,
        "reason_now": attempts[-1]["reason_after"] if attempts else "No validation performed.",
        "attempts": attempts,
    }


class FeedbackRequest(BaseModel):
    invoice_id: str
    field_name: str
    original_value: str | None = None
    corrected_value: str
    corrected_by: str


@app.post("/feedback")
def feedback(req: FeedbackRequest):
    db.insert_human_feedback(
        req.invoice_id,
        req.field_name,
        req.original_value,
        req.corrected_value,
        req.corrected_by,
    )
    return {"status": "recorded"}


class QueryRequest(BaseModel):
    question: str
    invoice_id: str | None = None
    thread_id: str | None = None


STRUCTURED_KEYWORDS = [
    "total",
    "amount",
    "date",
    "status",
    "recommendation",
    "currency",
    "vendor",
]

ALLOWED_STRUCTURED_FIELDS = {
    "total_amount",
    "invoice_date",
    "currency",
    "recommendation",
    "validation_status",
    "vendor_name",
}


def _looks_structured(question: str) -> bool:
    q = question.lower()
    return (
        any(k in q for k in STRUCTURED_KEYWORDS)
        and "invoice" in q
        and "why" not in q
        and "explain" not in q
        and not any(k in q for k in ("which", "appears", "spanish", "german", "english", "describe", "summarize"))
    )


def _answer_structured_question(question: str) -> str:
    prompt = f"""Extract the invoice number and the single field being asked about from the question.

Respond in exactly this format:

INVOICE: <invoice number>
FIELD: <one of: total_amount, invoice_date, currency, recommendation, validation_status, vendor_name>

Question: {question}
"""

    content = cache.cached_llm_invoke(llm, prompt)
    invoice_number = content.split("INVOICE:")[1].split("\n")[0].strip()
    field = content.split("FIELD:")[1].strip().splitlines()[0].strip()

    if field not in ALLOWED_STRUCTURED_FIELDS:
        return (
            "I can only answer questions about total amount, date, currency, "
            "recommendation, status, or vendor."
        )

    row = db.get_invoice_by_number(invoice_number)

    if row is None:
        return f"No invoice found matching {invoice_number}."

    return f"{field.replace('_', ' ')} for {invoice_number} is {row.get(field)}"


def _rag_chat_config(thread_id: str | None) -> dict:
    """Builds the LangGraph config for a RAG chat session.

    Namespaced via a thread_id prefix, not checkpoint_ns: checkpoint_ns is
    LangGraph's subgraph-path mechanism, not a free-form namespace string -
    passing a non-empty checkpoint_ns to get_state()/update_state() makes it
    look for a subgraph node by that name and raise "Subgraph rag_chat not
    found" (rag_app has no such subgraph). Prefixing thread_id itself is a
    plain string and achieves the same goal: these threads never collide
    with the ingestion graph's invoice_id-keyed ones in the same shared
    PostgresSaver checkpointer/langgraph schema.
    """
    return {"configurable": {"thread_id": f"rag_chat:{thread_id or 'anonymous'}"}}


@app.post("/query")
def query(req: QueryRequest):
    # thread_id groups turns into one conversation so rag_graph.py's
    # generation_node can see prior Q&A for follow-ups, and so
    # GET /chat/{thread_id}/history can rehydrate the UI after a refresh.
    config = _rag_chat_config(req.thread_id)

    aggregate_answer = _answer_invoice_list(req.question, req.invoice_id)
    if aggregate_answer is not None:
        rag_app.update_state(config, {"conversation_history": [{"question": req.question, "answer": aggregate_answer}]})
        return {"answer": aggregate_answer, "mode": "sql"}

    if _looks_structured(req.question):
        answer = _answer_structured_question(req.question)
        # This path never runs the graph, so conversation_history wouldn't
        # otherwise capture it - update_state pushes it through the same
        # accumulating channel (RAGState.conversation_history) as RAG turns,
        # so a page refresh rehydrates the full transcript regardless of
        # which path answered a given question.
        rag_app.update_state(config, {"conversation_history": [{"question": req.question, "answer": answer}]})
        return {
            "answer": answer,
            "mode": "sql",
        }

    result = rag_app.invoke({
        "question": req.question,
        "invoice_id": req.invoice_id,
        "retries": 0,
    }, config)

    if result["average_score"] <= 0.7:
        return {
            "answer": None,
            "mode": "rag",
            "message": "Could not produce a sufficiently grounded answer after 3 retries.",
        }

    return {
        "answer": result["answer"],
        "mode": "rag",
        "score": result["average_score"],
    }


@app.get("/chat/{thread_id}/history")
def get_chat_history(thread_id: str):
    """Returns this thread's persisted conversation_history (RAGState, via
    the PostgresSaver checkpointer) so the Streamlit UI can rebuild the
    visible transcript after a page refresh instead of appearing empty."""
    snapshot = rag_app.get_state(_rag_chat_config(thread_id))
    history = (snapshot.values or {}).get("conversation_history") or []
    return {"conversation_history": history}


def _looks_latest_invoice_question(question: str) -> bool:
    q = question.lower()
    return (
        ("last" in q or "latest" in q or "most recent" in q)
        and "invoice" in q
        and any(word in q for word in ("process", "processed", "uploaded", "imported"))
    )


def _answer_latest_invoice(invoice_id: str | None = None) -> str:
    row = db.get_latest_invoice(invoice_id)
    if row is None:
        return "No processed invoice was found."

    file_path = row.get("file_path") or "unknown file"
    file_name = file_path.rsplit("/", 1)[-1]
    invoice_number = row.get("invoice_number") or "not extracted"
    vendor_name = row.get("vendor_name") or "unknown vendor"
    po_number = row.get("po_number") or "not extracted"
    status = row.get("validation_status") or "unknown"
    recommendation = row.get("recommendation") or "unknown"
    processed_at = row.get("processed_at") or "unknown time"

    return (
        f"The last processed invoice is {file_name} "
        f"(invoice number: {invoice_number}, vendor: {vendor_name}, "
        f"PO: {po_number}). Status: {status}; recommendation: {recommendation}; "
        f"processed at: {processed_at}."
    )


def _answer_invoice_list(question: str, invoice_id: str | None) -> str | None:
    q = question.lower()

    if "auto" in q and ("approved" in q or "approve" in q):
        rows = db.list_auto_approved_invoices(invoice_id)
        if not rows:
            return "No invoices are currently marked as auto-approved."
        names = [(row.get("file_path") or "unknown").rsplit("/", 1)[-1] for row in rows]
        return "Auto-approved invoices:\n" + "\n".join(f"- {name}" for name in names)

    wants_ids = "invoice id" in q or "invoice ids" in q
    wants_vendors = "vendor" in q and ("all" in q or "names" in q or "every" in q)

    if wants_ids or wants_vendors or "all invoices" in q or q.strip().startswith("give me all"):
        rows = db.list_processed_invoices(invoice_id)
        if not rows:
            return "No processed invoices were found."

        if wants_ids:
            return "Processed invoice IDs:\n" + "\n".join(f"- {row['invoice_id']}" for row in rows)

        if wants_vendors:
            lines = []
            for row in rows:
                file_name = (row.get("file_path") or "unknown").rsplit("/", 1)[-1]
                vendor = row.get("vendor_name") or "unknown vendor"
                lines.append(f"- {file_name}: {vendor}")
            return "Vendor names for all processed invoices:\n" + "\n".join(lines)

        lines = []
        for row in rows:
            file_name = (row.get("file_path") or "unknown").rsplit("/", 1)[-1]
            lines.append(
                f"- {file_name}: ID {row['invoice_id']}, vendor {row.get('vendor_name') or 'unknown'}, "
                f"PO {row.get('po_number') or 'not extracted'}, status {row.get('validation_status') or 'unknown'}"
            )
        return "Processed invoices:\n" + "\n".join(lines)

    return None