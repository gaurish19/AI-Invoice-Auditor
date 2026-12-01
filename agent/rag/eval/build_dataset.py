"""Build a RAGAS evaluation dataset from processed invoices."""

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
    raw = json.loads(Path(path).read_text())
    with SessionLocal() as session:
        samples = []
        for item in raw:
            invoice_id = None
            if item.get("invoice_number"):
                obj = session.execute(
                    select(InvoiceAudit).where(
                        InvoiceAudit.invoice_number == item["invoice_number"]
                    )
                ).scalar_one_or_none()
                invoice_id = obj.invoice_id if obj else None
            samples.append({
                "invoice_id": invoice_id,
                "question": item["question"],
                "reference": item["reference"],
            })
    return samples
