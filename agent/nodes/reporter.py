import json
import os
from pathlib import Path

from services import db
import config as persona
from llm import llm
from config import load_rules
from logging_setup import get_logger
from state import State

logger = get_logger(__name__)

REPORTS_DIR = Path(os.environ.get("REPORTS_DIR", "/app/data/reports"))

def _recommend(discrepancies: list, missing_fields: list, translation_confidence, rules: dict) -> str:
    policies = rules.get("validation_policies", {})
    if any(d["severity"] == "high" for d in discrepancies):
        return "reject"

    if missing_fields:
        missing_action = policies.get("missing_field_action", "flag")
        if missing_action == "reject":
            return "reject"
        if missing_action == "manual_review":
            return "manual review"

    if any(d["severity"] == "medium" for d in discrepancies):
        total_action = policies.get("total_mismatch_action", "manual_review")
        if total_action == "reject":
            return "reject"
        return "manual review"

    threshold = policies.get("auto_approve_confidence_threshold", 0.95)
    if translation_confidence is not None and translation_confidence < threshold:
        return "manual review"
    return "approve"

def _render_html(report: dict) -> str:
    rows = "".join(
        f"<tr><td>{d['field_name']}</td><td>{d['invoice_value']}</td>"
        f"<td>{d['erp_value']}</td><td>{d['deviation_pct']}</td><td>{d['severity']}</td></tr>"
        for d in report["discrepancies"]
    )

    return f"""<html><body>
        <h1>Invoice Audit Report: {report['invoice_number']}</h1>

        <p><b>Vendor:</b> {report['vendor_name']}</p>

        <p><b>Recommendation:</b> {report['recommendation']}</p>

        <p><b>Translation confidence:</b> {report['translation_confidence']}</p>

        <p><b>Summary:</b> {report['summary']}</p>

        <h2>Missing fields</h2><p>{', '.join(report['missing_fields']) or 'None'}</p>

        <h2>Discrepancies</h2>

        <table border="1"><tr><th>Field</th><th>Invoice value</th><th>ERP value</th><th>Deviation</th><th>Severity</th></tr>
        {rows}
        </table>
        </body></html>"""

def reporting_node(state: State) -> dict:
    rules = load_rules()
    discrepancies = state.get("discrepancies") or []
    missing_fields = state.get("missing_fields") or []
    fields = state.get("extracted_fields") or {}
    translation_confidence = state.get("translation_confidence")
    recommendation = _recommend(discrepancies, missing_fields, translation_confidence, rules)
    validation_status = "flagged" if (discrepancies or missing_fields) else "clean"
    high_severity = [d["field_name"] for d in discrepancies if d.get("severity") == "high"]
    must_mention = (
        f"You MUST explicitly name every one of these high-severity issues in your summary, "
        f"using plain language (e.g. field 'currency_not_accepted' -> say 'incorrect currency'): "
        f"{high_severity}."
        if high_severity
        else ""
    )

    summary_prompt = f"""{persona.load_persona("auditor")}
    Summarize the following invoice audit result in 2-3 sentences for a non-technical auditor.
    {must_mention}

    Missing fields: {missing_fields}

    Discrepancies: {discrepancies}

    Recommendation: {recommendation}

    Return only the summary text."""

    summary = llm.invoke(summary_prompt).content.strip()
    report = {
        "invoice_id": state["invoice_id"],
        "invoice_number": fields.get("invoice_number"),
        "vendor_name": fields.get("vendor_name"),
        "translation_confidence": state.get("translation_confidence"),
        "missing_fields": missing_fields,
        "discrepancies": discrepancies,
        "recommendation": recommendation,
        "summary": summary,
    }

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    (REPORTS_DIR / f"{state['invoice_id']}.json").write_text(json.dumps(report, indent=2, default=str))
    (REPORTS_DIR / f"{state['invoice_id']}.html").write_text(_render_html(report))

    db.insert_invoice_audit(state, validation_status, recommendation)
    db.insert_line_items(state["invoice_id"], state.get("line_items") or [])
    db.insert_discrepancies(state["invoice_id"], discrepancies)

    logger.info(
        "Invoice %s: status=%s recommendation=%s", state["invoice_id"], validation_status, recommendation
    )

    return {"validation_status": validation_status, "recommendation": recommendation, "report_summary": summary}