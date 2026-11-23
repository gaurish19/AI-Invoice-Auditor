"""Builds a RAGAS evaluation dataset from invoices this deployment has
already processed, instead of fabricating examples that can't be verified
against real indexed content.

For every processed invoice that has a generated report, asks the exact kind
of open-ended question the RAG path (rag_graph.py) is meant to answer - "why
was this invoice flagged/approved?" - and uses that invoice's own persisted
report summary (nodes/reporter.py's LLM-written explanation, read from the
report JSON file) as the reference/ground-truth answer. That summary is the
system's own authoritative account of the outcome, which makes it a
reasonable proxy ground truth without requiring hand-authored test data.

A hand-written question set can be layered on top via --extra (see
run_ragas_eval.py) for more targeted coverage.
"""

import json
import os
from pathlib import Path

from sqlalchemy import select

from services.db import SessionLocal
from services.db_models import InvoiceAudit

REPORTS_DIR = Path(os.environ.get("REPORTS_DIR", "/app/data/reports"))


def _load_summary(invoice_id: str) -> str | None:
    path = REPORTS_DIR / f"{invoice_id}.json"
    if not path.exists():
        return None
    try:
        report = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    return report.get("summary") or None


def build_dataset(limit: int = 15, extra_path: str | None = None) -> list[dict]:
    """Returns a list of {"invoice_id", "question", "reference"} dicts."""
    with SessionLocal() as session:
        invoices = session.execute(
            select(InvoiceAudit)
            .where(InvoiceAudit.validation_status.isnot(None))
            .order_by(InvoiceAudit.processed_at.desc())
            .limit(limit)
        ).scalars().all()

    samples = []
    for inv in invoices:
        summary = _load_summary(inv.invoice_id)
        if not summary:
            continue
        label = inv.invoice_number or inv.invoice_id[:8]
        outcome = inv.recommendation or "processed"
        samples.append({
            "invoice_id": inv.invoice_id,
            "question": f"Why was invoice {label} {outcome} with the outcome it received?",
            "reference": summary,
        })

    if extra_path:
        samples.extend(_load_extra_questions(extra_path))

    return samples


def _load_extra_questions(path: str) -> list[dict]:
    """Optional hand-written questions: a JSON list of
    {"invoice_number": str, "question": str, "reference": str}. invoice_number
    is resolved to invoice_id so retrieval can still be scoped per-invoice."""
    raw = json.loads(Path(path).read_text())
    with SessionLocal() as session:
        samples = []
        for item in raw:
            invoice_id = None
            if item.get("invoice_number"):
                obj = session.execute(
                    select(InvoiceAudit).where(InvoiceAudit.invoice_number == item["invoice_number"])
                ).scalar_one_or_none()
                invoice_id = obj.invoice_id if obj else None
            samples.append({
                "invoice_id": invoice_id,
                "question": item["question"],
                "reference": item["reference"],
            })
    return samples
