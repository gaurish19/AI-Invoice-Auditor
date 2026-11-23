import json
import os
from pathlib import Path

REPORTS_DIR = Path(os.environ.get("REPORTS_DIR", "/app/data/reports"))


def get_report(invoice_id: str) -> dict | None:
    """Returns {"html": str, "summary": str, "missing_fields": list, ...report JSON}
    or None if no report has been generated yet for this invoice (e.g. a file
    that failed before reaching reporting_node)."""
    json_path = REPORTS_DIR / f"{invoice_id}.json"
    html_path = REPORTS_DIR / f"{invoice_id}.html"

    if not json_path.exists():
        return None

    try:
        report = json.loads(json_path.read_text())
    except (OSError, json.JSONDecodeError):
        return None

    report["html"] = html_path.read_text() if html_path.exists() else None
    return report


def get_missing_values(report: dict | None) -> list[str]:
    """Unified "what's missing" list for the UI.

    report["missing_fields"] only covers rules.yaml's required_fields (invoice_
    number, vendor_name, invoice_date, currency, total_amount). But nodes/
    validator.py's business_validation_node also flags other genuinely-absent
    values as plain discrepancy rows - e.g. a missing po_number produces a
    discrepancy with invoice_value=None, rather than appearing in
    missing_fields, since po_number isn't a required_field. Without this, such
    invoices look like they have no "missing" data at all, when they do - it's
    just filed under discrepancies instead.

    We detect that case generically: any discrepancy whose invoice_value is
    falsy means the invoice simply didn't have a value for that field (as
    opposed to a mismatch, where both invoice_value and erp_value are present
    but disagree).
    """
    if not report:
        return []

    required_missing = list(report.get("missing_fields") or [])
    discrepancy_missing = [
        d.get("field_name")
        for d in (report.get("discrepancies") or [])
        if not d.get("invoice_value") and d.get("field_name") not in required_missing
    ]
    return required_missing + discrepancy_missing


def list_reports(invoices: list[dict]) -> list[dict]:
    """Bulk variant for list/table views (Invoices tab, Audit Trail tab):
    attaches missing_fields/summary from each invoice's report file to its
    invoice_number/vendor_name, skipping invoices with no report yet."""
    rows = []
    for inv in invoices:
        report = get_report(inv["invoice_id"])
        if report is None:
            continue
        rows.append({
            "invoice_id": inv["invoice_id"],
            "invoice_number": inv.get("invoice_number"),
            "vendor_name": inv.get("vendor_name"),
            "missing_fields": get_missing_values(report),
            "summary": report.get("summary"),
        })
    return rows


def to_json_bytes(report: dict) -> bytes:
    """Downloadable JSON bytes for a report, excluding the "html" key that
    get_report() injects in-memory (the original {invoice_id}.json file never
    contained it)."""
    exportable = {k: v for k, v in report.items() if k != "html"}
    return json.dumps(exportable, indent=2, default=str).encode("utf-8")


def to_html_bytes(report: dict) -> bytes | None:
    """Downloadable HTML bytes, or None if the .html file wasn't found."""
    html = report.get("html")
    return html.encode("utf-8") if html else None
