import os
import shutil
import threading
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from langgraph.checkpoint.postgres import PostgresSaver
from pydantic import BaseModel

from services import db
from graph import build_graph
from logging_setup import get_logger
from rag.rag_graph import build_rag_graph
from rag.query_routing import (
    looks_structured,
    answer_structured_question,
    answer_invoice_audit_question,
    answer_language_question,
    answer_listing_question,
    redact_internal_ids,
)

logger = get_logger(__name__)

INCOMING_DIR = os.environ.get("INCOMING_DIR", "/app/data/incoming")
PROCESSED_DIR = os.environ.get("PROCESSED_DIR", "/app/data/processed")
POLL_INTERVAL_SECONDS = 5
SUPPORTED_EXTENSIONS = (".pdf", ".docx", ".png")

app_graph = None
rag_app = None
_checkpointer_cm = None
_stop_monitor = threading.Event()
_in_flight: set[str] = set()


def _conn_string() -> str:
    return (
        f"postgresql://{os.environ['POSTGRES_USER']}:{os.environ['POSTGRES_PASSWORD']}"
        f"@{os.environ['POSTGRES_HOST']}:{os.environ.get('POSTGRES_PORT', '5432')}"
        f"/{os.environ['POSTGRES_DB']}?options=-csearch_path%3Dlanggraph"
    )


def _archive_file(path: str) -> str:
    """Moves a handled file from INCOMING_DIR into PROCESSED_DIR so the incoming
    folder is left empty for new uploads. Name collisions get a short random
    suffix instead of overwriting an earlier archived copy. shutil.move is used
    because the two folders can be separate bind mounts (os.replace would fail
    across filesystems)."""
    os.makedirs(PROCESSED_DIR, exist_ok=True)
    name = os.path.basename(path)
    target = os.path.join(PROCESSED_DIR, name)
    if os.path.exists(target):
        stem, ext = os.path.splitext(name)
        target = os.path.join(PROCESSED_DIR, f"{stem}_{uuid.uuid4().hex[:6]}{ext}")
    shutil.move(path, target)
    return target


def _process_file(path: str) -> None:
    checksum = db.compute_checksum(path)
    if db.checksum_exists(checksum):
        logger.info("Duplicate file %s, deleting without archiving", path)
        os.remove(path)
        return

    invoice_id = str(uuid.uuid4())
    config = {"configurable": {"thread_id": invoice_id}}

    try:
        app_graph.invoke({"file_path": path, "invoice_id": invoice_id}, config)
    except Exception as exc:
        logger.exception("Failed to process %s", path)
        archived = _archive_file(path)
        db.insert_failed_invoice(archived, checksum, str(exc))
        return

    archived = _archive_file(path)
    db.update_invoice_file_path(invoice_id, archived)
    logger.info("Finished processing %s (invoice_id=%s) -> %s", path, invoice_id, archived)


def _monitor_loop():
    while not _stop_monitor.is_set():
        try:
            for name in os.listdir(INCOMING_DIR):
                path = os.path.join(INCOMING_DIR, name)

                if not os.path.isfile(path):
                    continue

                if name.lower().endswith(".json"):
                    try:
                        os.remove(path)
                        logger.info("Deleted JSON file %s from incoming", path)
                    except OSError:
                        logger.exception("Could not delete JSON file %s", path)
                    continue

                if not name.lower().endswith(SUPPORTED_EXTENSIONS):
                    continue

                if path in _in_flight:
                    continue

                _in_flight.add(path)
                logger.info("Processing %s", path)

                try:
                    _process_file(path)
                except Exception:
                    logger.exception("Failed to archive %s", path)

                finally:
                    _in_flight.discard(path)

        except Exception:
            logger.exception("Monitor loop error")

        time.sleep(POLL_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global app_graph, rag_app, _checkpointer_cm

    _checkpointer_cm = PostgresSaver.from_conn_string(_conn_string())
    checkpointer = _checkpointer_cm.__enter__()
    checkpointer.setup()

    app_graph = build_graph(checkpointer)
    rag_app = build_rag_graph(checkpointer)

    thread = threading.Thread(target=_monitor_loop, daemon=True)
    thread.start()

    yield

    _stop_monitor.set()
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
    from rag.indexer import indexing_node
    from rag import qdrant_store
    from nodes.reporter import reporting_node
    from nodes.validator import business_validation_node, data_validation_node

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
        state["revalidated"] = True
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


def _rag_chat_config(thread_id: str | None) -> dict:
    return {"configurable": {"thread_id": f"rag_chat:{thread_id or 'anonymous'}"}}


@app.post("/query")
def query(req: QueryRequest):
    # thread_id groups turns into one conversation so rag/rag_graph.py's
    # generation_node can see prior Q&A for follow-ups, and so
    # GET /chat/{thread_id}/history can rehydrate the UI after a refresh.
    config = _rag_chat_config(req.thread_id)

    language_answer = answer_language_question(req.question, req.invoice_id)
    if language_answer is not None:
        rag_app.update_state(config, {
            "conversation_history": [{"question": req.question, "answer": language_answer}]
        })
        return {"answer": language_answer, "mode": "qdrant"}

    listing_answer = answer_listing_question(req.question, req.invoice_id)
    if listing_answer is not None:
        rag_app.update_state(config, {
            "conversation_history": [{"question": req.question, "answer": listing_answer}]
        })
        return {"answer": listing_answer, "mode": "qdrant"}

    if looks_structured(req.question):
        answer = answer_structured_question(req.question, req.invoice_id)
    else:
        answer = None

    audit_answer = answer_invoice_audit_question(req.question, req.invoice_id)
    if audit_answer is not None:
        rag_app.update_state(config, {
            "conversation_history": [{"question": req.question, "answer": audit_answer}]
        })
        return {"answer": audit_answer, "mode": "sql"}

    if answer is not None:
        rag_app.update_state(config, {
            "conversation_history": [{"question": req.question, "answer": answer}]
        })
        return {"answer": answer, "mode": "sql"}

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
        "answer": redact_internal_ids(result["answer"]),
        "mode": "rag",
        "score": result["average_score"],
    }


@app.get("/chat/{thread_id}/history")
def get_chat_history(thread_id: str):
    """Returns this thread's persisted conversation_history (RAGState, via
    the PostgresSaver checkpointer) so the Streamlit UI can rebuild the
    visible transcript after a page refresh instead of appearing empty."""
    snapshot = rag_app.get_state({"configurable": {"thread_id": f"rag_chat:{thread_id}"}})
    history = (snapshot.values or {}).get("conversation_history") or []
    return {"conversation_history": history}