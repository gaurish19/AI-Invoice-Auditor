import hashlib
import os
import uuid
from datetime import date
from decimal import Decimal


from sqlalchemy import create_engine, select, delete, or_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import sessionmaker


from services.db_models import (
    Discrepancy,
    HumanFeedback,
    InvoiceAudit,
    InvoiceLineItem,
    RevalidationHistory,
)

_NUMERIC_FEEDBACK_FIELDS = {"total_amount", "tax_amount"}
_DATE_FEEDBACK_FIELDS = {"invoice_date"}


def _cast_feedback_value(field_name: str, value):
    if value is None:
        return value
    if field_name in _NUMERIC_FEEDBACK_FIELDS:
        try:
            return float(str(value).replace(",", "").strip())
        except ValueError:
            return value
    if field_name in _DATE_FEEDBACK_FIELDS:
        try:
            return date.fromisoformat(str(value).strip())
        except ValueError:
            return value
    return value


def _coerce_decimals(obj):
    """Recursively convert decimal.Decimal to float.

    Postgres NUMERIC columns come back from SQLAlchemy as Decimal, but the
    normal extraction pipeline (nodes/extractor.py, LLM output) produces plain
    floats/ints. Revalidation feeds DB-sourced values into the same validator
    nodes (nodes/validator.py), so types must match or arithmetic like
    `line_sum + tax_amount` raises TypeError: Decimal + float.
    """
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, dict):
        return {k: _coerce_decimals(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_coerce_decimals(v) for v in obj]
    return obj


def _json_safe(obj):
    """Recursively convert date/datetime/Decimal values to JSON-serializable
    primitives.

    Discrepancy rows (main.py's revalidate loop) can carry raw date/datetime
    values straight through (e.g. an invoice_date mismatch), and psycopg2's
    JSON codec has no default converter for those - unlike _coerce_decimals,
    which only handles Decimal and is used to feed validator nodes, where
    real date objects (not strings) are still needed for comparisons.
    """
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_json_safe(v) for v in obj]
    return obj


def _build_engine():
    dsn = (
        f"postgresql+psycopg2://{os.environ['POSTGRES_USER']}:{os.environ['POSTGRES_PASSWORD']}"
        f"@{os.environ['POSTGRES_HOST']}:{os.environ.get('POSTGRES_PORT', '5432')}"
        f"/{os.environ['POSTGRES_DB']}"
    )
    return create_engine(dsn, pool_size=5, pool_pre_ping=True)


engine = _build_engine()
SessionLocal = sessionmaker(bind=engine)


def _row_to_dict(obj) -> dict:
    """Convert an ORM instance to a plain dict so callers keep using .get()/[] like before."""
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns}


def compute_checksum(file_path: str) -> str:
    with open(file_path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def checksum_exists(checksum: str) -> bool:
    with SessionLocal() as session:
        result = session.execute(
            select(InvoiceAudit.invoice_id).where(InvoiceAudit.file_checksum == checksum)
        ).first()
        return result is not None


def insert_invoice_audit(state: dict, validation_status: str, recommendation: str) -> None:
    fields = state.get("extracted_fields") or {}
    values = {
        "invoice_id": state["invoice_id"],
        "file_path": state.get("file_path"),
        "file_checksum": state.get("file_checksum"),
        "extraction_method": state.get("extraction_method"),
        "raw_extracted_text": state.get("raw_extracted_text"),
        "translated_text": state.get("translated_text"),
        "source_language": state.get("source_language"),
        "translation_confidence": state.get("translation_confidence"),
        "invoice_number": fields.get("invoice_number"),
        "vendor_name": fields.get("vendor_name"),
        "po_number": fields.get("po_number"),
        "invoice_date": fields.get("invoice_date") or None,
        "currency": fields.get("currency"),
        "total_amount": fields.get("total_amount"),
        "validation_status": validation_status,
        "recommendation": recommendation,
        "extracted_raw": fields,
        "thread_id": state["invoice_id"],
    }

    stmt = pg_insert(InvoiceAudit.__table__).values(**values)
    stmt = stmt.on_conflict_do_update(
        index_elements=[InvoiceAudit.__table__.c.file_checksum],
        set_={
            "validation_status": stmt.excluded.validation_status,
            "recommendation": stmt.excluded.recommendation,
        },
    )
    with SessionLocal() as session:
        session.execute(stmt)
        session.commit()


def insert_line_items(invoice_id: str, line_items: list) -> None:
    if not line_items:
        return
    with SessionLocal() as session:
        session.execute(delete(InvoiceLineItem).where(InvoiceLineItem.invoice_id == invoice_id))
        session.add_all(
            [
                InvoiceLineItem(
                    invoice_id=invoice_id,
                    line_number=i,
                    item_code=item.get("item_code"),
                    description=item.get("description"),
                    quantity=item.get("quantity"),
                    unit_price=item.get("unit_price"),
                    line_total=item.get("line_total"),
                )
                for i, item in enumerate(line_items, start=1)
            ]
        )
        session.commit()


def insert_discrepancies(invoice_id: str, discrepancies: list) -> None:
    with SessionLocal() as session:
        session.execute(delete(Discrepancy).where(Discrepancy.invoice_id == invoice_id))
        session.add_all(
            [
                Discrepancy(
                    invoice_id=invoice_id,
                    field_name=d.get("field_name"),
                    invoice_value=d.get("invoice_value"),
                    erp_value=d.get("erp_value"),
                    deviation_pct=d.get("deviation_pct"),
                    severity=d.get("severity"),
                )
                for d in discrepancies
            ]
        )
        session.commit()


def get_discrepancies(invoice_id: str) -> list[dict]:
    with SessionLocal() as session:
        rows = session.execute(
            select(Discrepancy).where(Discrepancy.invoice_id == invoice_id)
        ).scalars().all()
        return [_row_to_dict(r) for r in rows]


def insert_revalidation_attempts(attempts: list[dict]) -> None:
    """Persist every loop iteration of a /revalidate run (main.py) so reviewers
    can see why an invoice was rejected initially and why it was accepted."""
    if not attempts:
        return
    with SessionLocal() as session:
        session.add_all([
            RevalidationHistory(**{
                **attempt,
                "discrepancies_before": _json_safe(attempt.get("discrepancies_before")),
                "discrepancies_after": _json_safe(attempt.get("discrepancies_after")),
            })
            for attempt in attempts
        ])
        session.commit()


def get_revalidation_history(invoice_id: str) -> list[dict]:
    with SessionLocal() as session:
        rows = session.execute(
            select(RevalidationHistory)
            .where(RevalidationHistory.invoice_id == invoice_id)
            .order_by(RevalidationHistory.created_at.desc(), RevalidationHistory.iteration.desc())
        ).scalars().all()
        return [_row_to_dict(r) for r in rows]


def insert_human_feedback(
    invoice_id: str, field_name: str, original_value: str | None, corrected_value: str, corrected_by: str
) -> None:
    with SessionLocal() as session:
        session.add(
            HumanFeedback(
                invoice_id=invoice_id,
                field_name=field_name,
                original_value=original_value,
                corrected_value=corrected_value,
                corrected_by=corrected_by,
            )
        )
        session.commit()


def insert_failed_invoice(file_path: str, checksum: str, error: str) -> None:
    """Record a file that failed processing so it isn't silently dropped or retried forever."""
    stmt = pg_insert(InvoiceAudit.__table__).values(
        invoice_id=str(uuid.uuid4()),
        file_path=file_path,
        file_checksum=checksum,
        validation_status="failed",
        recommendation="manual review",
        extracted_raw={"error": error},
    )
    stmt = stmt.on_conflict_do_nothing(index_elements=[InvoiceAudit.__table__.c.file_checksum])
    with SessionLocal() as session:
        session.execute(stmt)
        session.commit()


def update_invoice_file_path(invoice_id: str, file_path: str) -> None:
    """Points the audit record at the file's new location after it is archived
    out of the incoming folder."""
    with SessionLocal() as session:
        session.execute(
            update(InvoiceAudit).where(InvoiceAudit.invoice_id == invoice_id).values(file_path=file_path)
        )
        session.commit()


def get_invoice_by_number(invoice_number: str) -> dict | None:
    with SessionLocal() as session:
        obj = session.execute(
            select(InvoiceAudit).where(InvoiceAudit.invoice_number == invoice_number)
        ).scalar_one_or_none()
        return _row_to_dict(obj) if obj else None


def get_invoice_by_id(invoice_id: str) -> dict | None:
    with SessionLocal() as session:
        obj = session.get(InvoiceAudit, invoice_id)
        return _row_to_dict(obj) if obj else None


def find_invoices(term: str) -> list[dict]:
    """Case-insensitive lookup by invoice #, vendor, PO #, file name, or extracted text
    (so e.g. a country name in the invoice text still resolves). Newest first."""
    pattern = f"%{term}%"
    with SessionLocal() as session:
        objs = session.execute(
            select(InvoiceAudit)
            .where(or_(
                InvoiceAudit.invoice_number.ilike(pattern),
                InvoiceAudit.vendor_name.ilike(pattern),
                InvoiceAudit.po_number.ilike(pattern),
                InvoiceAudit.file_path.ilike(pattern),
                InvoiceAudit.raw_extracted_text.ilike(pattern),
                InvoiceAudit.translated_text.ilike(pattern),
            ))
            .order_by(InvoiceAudit.processed_at.desc())
        ).scalars().all()
        return [_row_to_dict(o) for o in objs]


def list_recent_invoices(limit: int = 5) -> list[dict]:
    with SessionLocal() as session:
        objs = session.execute(
            select(InvoiceAudit).order_by(InvoiceAudit.processed_at.desc()).limit(limit)
        ).scalars().all()
        return [_row_to_dict(o) for o in objs]


def load_state_for_revalidation(invoice_id: str) -> dict:
    with SessionLocal() as session:
        invoice_obj = session.get(InvoiceAudit, invoice_id)
        if invoice_obj is None:
            raise ValueError(f"Invoice {invoice_id} not found")
        invoice = _row_to_dict(invoice_obj)

        line_item_objs = session.execute(
            select(InvoiceLineItem)
            .where(InvoiceLineItem.invoice_id == invoice_id)
            .order_by(InvoiceLineItem.line_number)
        ).scalars().all()
        line_items = [_coerce_decimals(_row_to_dict(li)) for li in line_item_objs]

        feedback_objs = session.execute(
            select(HumanFeedback)
            .where(HumanFeedback.invoice_id == invoice_id)
            .order_by(HumanFeedback.corrected_at)
        ).scalars().all()
        feedback = [_row_to_dict(fb) for fb in feedback_objs]

    fields = dict(invoice.get("extracted_raw") or {})
    fields.setdefault("invoice_number", invoice["invoice_number"])
    fields.setdefault("vendor_name", invoice["vendor_name"])
    fields.setdefault("po_number", invoice["po_number"])
    fields.setdefault("currency", invoice["currency"])
    fields.setdefault("total_amount", invoice["total_amount"])

    for fb in feedback:
        fields[fb["field_name"]] = _cast_feedback_value(fb["field_name"], fb["corrected_value"])

    fields = _coerce_decimals(fields)

    return {
        "invoice_id": invoice_id,
        "file_path": invoice["file_path"],
        "file_checksum": invoice["file_checksum"],
        "skip": False,
        "extraction_method": invoice["extraction_method"],
        "extracted_fields": fields,
        "line_items": line_items,
        "missing_fields": [],
        "raw_extracted_text": invoice["raw_extracted_text"],
        "translated_text": invoice["translated_text"],
        "source_language": invoice["source_language"],
        "translation_confidence": _coerce_decimals(invoice["translation_confidence"]),
        "discrepancies": [],
        "validation_status": invoice["validation_status"],
        "recommendation": invoice["recommendation"],
        "report_summary": None,
    }