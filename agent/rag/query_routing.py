from services import db
from rag import qdrant_store
import re

_INVOICE_NUMBER_RE = r"(?<![A-Za-z])(?:INV|PO)[-_][A-Za-z0-9_-]*[A-Za-z0-9]\b"
_UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_LISTING_LIMIT = 50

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

_FIELD_LABELS = {
    "vendor_name": "vendor name",
    "total_amount": "total amount",
    "invoice_date": "invoice date",
    "currency": "currency",
    "recommendation": "recommendation",
    "validation_status": "status",
}


def looks_structured(question: str) -> bool:
    q = question.lower()
    return (
        any(keyword in q for keyword in STRUCTURED_KEYWORDS)
        and "why" not in q
        and "explain" not in q
    )


def _parse_structured_request(question: str) -> tuple[str | None, str | None, list[str]]:
    q = question.lower()

    fields = []
    if "total" in q or "amount" in q:
        fields.append("total_amount")
    if "invoice date" in q or "date" in q:
        fields.append("invoice_date")
    if "currency" in q:
        fields.append("currency")
    if "recommendation" in q:
        fields.append("recommendation")
    if "status" in q:
        fields.append("validation_status")
    if "vendor" in q:
        fields.append("vendor_name")

    invoice_match = re.search(_INVOICE_NUMBER_RE, question, re.I)
    invoice_number = invoice_match.group(0) if invoice_match else None

    return invoice_number, None, fields


def _describe(row: dict) -> str:
    return f"{row.get('invoice_number') or 'unnumbered invoice'} ({row.get('vendor_name') or 'unknown vendor'})"


def answer_structured_question(question: str, invoice_id: str | None = None) -> str | None:
    """Return None when the request cannot be resolved so the caller can use RAG."""
    invoice_number, search, fields = _parse_structured_request(question)
    if not fields:
        return None

    row = None
    if invoice_id:
        row = db.get_invoice_by_id(invoice_id)
    if row is None and invoice_number:
        row = db.get_invoice_by_number(invoice_number)
        if row is None:
            matches = db.find_invoices(invoice_number)
            row = matches[0] if len(matches) == 1 else None
    if row is None and search:
        matches = db.find_invoices(search)
        if len(matches) > 1:
            return (
                f"I found {len(matches)} invoices matching '{search}': "
                + ", ".join(_describe(match) for match in matches[:5])
                + ". Please tell me which one, or pick it in the Scope selector."
            )
        row = matches[0] if matches else None
    if row is None and not invoice_number and not search:
        recent = db.list_recent_invoices(5)
        if len(recent) == 1:
            row = recent[0]
        elif len(recent) > 1:
            return (
                "Which invoice do you mean? Mention its number or vendor, or pick it in the Scope selector. "
                "Recent invoices: " + ", ".join(_describe(recent_row) for recent_row in recent)
            )
    if row is None:
        return None

    parts = []
    for field in fields:
        value = row.get(field)
        if field == "total_amount" and value is not None:
            value = f"{float(value):,.2f}" + (f" {row['currency']}" if row.get("currency") else "")
        parts.append(f"{_FIELD_LABELS[field]}: {value if value is not None else 'not available'}")
    return f"For invoice {_describe(row)} — " + "; ".join(parts)


_LANGUAGE_NAMES = {
    "en": "English",
    "de": "German",
    "es": "Spanish",
    "fr": "French",
    "it": "Italian",
    "pt": "Portuguese",
    "nl": "Dutch",
}


def looks_language_question(question: str) -> bool:
    return "language" in question.lower()


def _language_label(code: str | None) -> str:
    if not code:
        return "unknown language"
    name = _LANGUAGE_NAMES.get(code.lower().split("-")[0])
    return f"{name} ({code})" if name else code


def _invoice_number_filter(question: str) -> dict:
    match = re.search(_INVOICE_NUMBER_RE, question, re.I)
    return {"invoice_number": match.group(0)} if match else {}


def answer_language_question(question: str, invoice_id: str | None = None) -> str | None:
    """Answer language questions from the per-invoice summaries stored in Qdrant."""
    if not looks_language_question(question):
        return None

    filters = {"invoice_id": invoice_id} if invoice_id else _invoice_number_filter(question)
    summaries = qdrant_store.list_summaries(filters)
    if not summaries:
        if filters:
            return "That invoice is not indexed, so its language can't be reported."
        return "No processed invoices are indexed yet, so no invoice language can be reported."

    if filters:
        summary = summaries[0]
        return (
            f"Invoice {summary.get('invoice_number') or 'without an invoice number'} "
            f"is written in {_language_label(summary.get('language'))}."
        )

    by_language: dict[str, list[str]] = {}
    for summary in summaries:
        by_language.setdefault(summary.get("language"), []).append(
            summary.get("invoice_number") or "without an invoice number"
        )
    groups = sorted(by_language.items(), key=lambda item: -len(item[1]))
    return (
        f"The {len(summaries)} indexed invoices are written in {len(groups)} "
        f"language{'s' if len(groups) != 1 else ''}. "
        + "; ".join(f"{_language_label(code)}: {', '.join(numbers)}" for code, numbers in groups)
        + "."
    )


_STATUS_FILTERS = [
    (("auto", "approv"), ["auto_approved"]),
    (("manual",), ["manual_review"]),
    (("needs review",), ["manual_review"]),
    (("reject",), ["rejected"]),
    (("approv",), ["auto_approved", "approved_after_revalidation"]),
]

_LISTING_CUES = (
    "give me", "list", "show", "which invoice", "what are the invoices", "all invoices",
    "all the invoices", "invoice numbers", "vendor", "how many invoices",
)


def looks_listing_question(question: str) -> bool:
    q = question.lower()
    return "invoice" in q and any(cue in q for cue in _LISTING_CUES)


def _status_bucket_filter(question: str) -> list[str] | None:
    q = question.lower()
    for keywords, buckets in _STATUS_FILTERS:
        if all(keyword in q for keyword in keywords):
            return buckets
    return None


def answer_listing_question(question: str, invoice_id: str | None = None) -> str | None:
    """List invoices (number, vendor, status, language, total) from Qdrant summaries.
    Single-invoice questions are left to the other handlers."""
    if invoice_id or not looks_listing_question(question) or _invoice_number_filter(question):
        return None

    filters: dict = {}
    buckets = _status_bucket_filter(question)
    if buckets:
        filters["status_bucket"] = buckets

    summaries = qdrant_store.list_summaries(filters)
    if not summaries:
        return "No matching invoices are indexed."

    lines = []
    for summary in summaries[:_LISTING_LIMIT]:
        total = summary.get("total_amount")
        total_text = f"{total} {summary.get('currency') or ''}".strip() if total else "not available"
        lines.append(
            f"- {summary.get('invoice_number') or 'without an invoice number'} — "
            f"vendor {summary.get('vendor') or 'unknown'}; "
            f"status {qdrant_store.STATUS_LABELS.get(summary.get('status_bucket'), 'unknown status')}; "
            f"language {summary.get('language') or 'unknown'}; total {total_text}"
        )
    header = f"Found {len(summaries)} invoice{'s' if len(summaries) != 1 else ''}"
    if len(summaries) > _LISTING_LIMIT:
        header += f" (showing the first {_LISTING_LIMIT})"
    return header + ":\n" + "\n".join(lines)


def redact_internal_ids(text: str) -> str:
    return _UUID_RE.sub("[internal id hidden]", text)


def _get_selected_invoice(invoice_id: str | None = None, question: str | None = None) -> dict | None:
    if invoice_id:
        row = db.get_invoice_by_id(invoice_id)
        if row:
            return row

    if question:
        match = re.search(_INVOICE_NUMBER_RE, question, re.I)
        if match:
            row = db.get_invoice_by_number(match.group(0))
            if row:
                return row
            matches = db.find_invoices(match.group(0))
            if len(matches) == 1:
                return matches[0]

    recent = db.list_recent_invoices(5)
    if len(recent) == 1:
        return recent[0]
    return None


def answer_invoice_audit_question(question: str, invoice_id: str | None = None) -> str | None:
    """Answer status, discrepancy, revalidation, and invoice-detail questions from PostgreSQL."""
    q = question.lower()
    audit_keywords = (
        "manual review", "why", "status", "approved", "approve", "rejected", "reject",
        "discrepancy", "discrepancies", "revalidat", "line item", "items", "po number",
        "invoice details", "invoice data", "give me the data", "full details",
    )
    if not any(keyword in q for keyword in audit_keywords):
        return None

    row = _get_selected_invoice(invoice_id, question)
    if row is None:
        return None

    invoice_number = row.get("invoice_number") or "unnumbered invoice"
    vendor = row.get("vendor_name") or "unknown vendor"
    po_number = row.get("po_number")

    discrepancies = db.get_discrepancies(row["invoice_id"])
    revalidation_history = db.get_revalidation_history(row["invoice_id"])

    try:
        state = db.load_state_for_revalidation(row["invoice_id"])
        line_items = state.get("line_items") or []
    except (ValueError, Exception):
        line_items = []

    wants_details = any(word in q for word in (
        "details", "data", "items", "line item", "po number", "vendor", "invoice number"
    ))

    if wants_details:
        lines = [
            f"Invoice {invoice_number} — vendor: {vendor}; PO: {po_number or 'not available'};",
            f"invoice date: {row.get('invoice_date') or 'not available'};",
            f"currency: {row.get('currency') or 'not available'};",
            f"total amount: {row.get('total_amount') if row.get('total_amount') is not None else 'not available'};",
            f"status: {row.get('validation_status') or 'not available'};",
            f"recommendation: {row.get('recommendation') or 'not available'}.",
        ]
        if line_items:
            lines.append("Line items:")
            for index, item in enumerate(line_items, start=1):
                lines.append(
                    f"{index}. {item.get('description') or item.get('item_code') or 'item'} — "
                    f"quantity {item.get('quantity') or 0}, unit price {item.get('unit_price') or 0}, "
                    f"line total {item.get('line_total') or 0}."
                )
        else:
            lines.append("No line items are stored for this invoice.")
        return " ".join(lines)

    header = (
        f"Invoice {invoice_number} ({vendor}) has status '{row.get('validation_status') or 'unknown'}' "
        f"and recommendation '{row.get('recommendation') or 'unknown'}'."
    )

    if discrepancies:
        issues = []
        for discrepancy in discrepancies:
            field = discrepancy.get("field_name")
            severity = discrepancy.get("severity")
            invoice_value = discrepancy.get("invoice_value")
            erp_value = discrepancy.get("erp_value")
            if field == "po_number" and not invoice_value:
                issues.append(
                    f"a {severity or 'unknown'}-severity PO-number discrepancy: no PO number was extracted or matched"
                )
            else:
                issues.append(
                    f"a {severity or 'unknown'}-severity discrepancy for {field}: "
                    f"invoice value '{invoice_value}', ERP value '{erp_value}'"
                )
        return header + " The reason is " + "; ".join(issues) + "."

    if revalidation_history:
        latest = revalidation_history[0]
        before_status = latest.get("previous_recommendation") or latest.get("previous_validation_status")
        after_status = latest.get("new_recommendation") or latest.get("new_validation_status")
        reason_after = latest.get("reason_after")
        if before_status and after_status:
            return (
                header + f" It was revalidated from '{before_status}' to '{after_status}'. "
                f"The latest result is: {reason_after or 'no discrepancy remained'}."
            )

    return header + " No active discrepancy or revalidation issue is recorded."
