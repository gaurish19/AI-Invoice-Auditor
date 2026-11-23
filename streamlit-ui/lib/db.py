"""Central database access layer for the Streamlit UI.

All raw SQL lives here so the tab modules stay focused on presentation.
Read-heavy list/aggregate queries are wrapped with st.cache_data (short TTL)
so switching tabs/filters repeatedly doesn't hammer Postgres; any action that
mutates data (feedback, revalidate) must call st.cache_data.clear() so the
UI reflects the change immediately.
"""

import os
from datetime import date

import psycopg2
import streamlit as st
from psycopg2.extras import RealDictCursor

_CACHE_TTL = 15  # seconds


def get_conn():
    return psycopg2.connect(
        host=os.environ["POSTGRES_HOST"],
        port=os.environ.get("POSTGRES_PORT", "5432"),
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        dbname=os.environ["POSTGRES_DB"],
    )


def _query(sql: str, params: tuple = ()) -> list[dict]:
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def _query_one(sql: str, params: tuple = ()) -> dict | None:
    rows = _query(sql, params)
    return rows[0] if rows else None


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def list_invoices(
    status: str | None = None,
    vendor: str | None = None,
    search: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[dict]:
    clauses = []
    params: list = []

    if status and status != "All":
        clauses.append("validation_status = %s")
        params.append(status)
    if vendor and vendor != "All":
        clauses.append("vendor_name = %s")
        params.append(vendor)
    if search:
        clauses.append("(invoice_number ILIKE %s OR vendor_name ILIKE %s OR po_number ILIKE %s)")
        like = f"%{search}%"
        params.extend([like, like, like])
    if date_from:
        clauses.append("processed_at >= %s")
        params.append(date_from)
    if date_to:
        clauses.append("processed_at < (%s::date + interval '1 day')")
        params.append(date_to)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = (
        "SELECT invoice_id, invoice_number, vendor_name, po_number, invoice_date, "
        "currency, total_amount, recommendation, validation_status, processed_at "
        f"FROM audit.invoice_audit {where} ORDER BY processed_at DESC"
    )
    return _query(sql, tuple(params))


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def get_invoice_detail(invoice_id: str) -> dict | None:
    return _query_one("SELECT * FROM audit.invoice_audit WHERE invoice_id = %s", (invoice_id,))


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def get_line_items(invoice_id: str) -> list[dict]:
    return _query(
        "SELECT line_number, item_code, description, quantity, unit_price, line_total "
        "FROM audit.invoice_line_items WHERE invoice_id = %s ORDER BY line_number",
        (invoice_id,),
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def get_discrepancies(invoice_id: str) -> list[dict]:
    return _query(
        "SELECT field_name, invoice_value, erp_value, deviation_pct, severity, detected_at "
        "FROM audit.discrepancies WHERE invoice_id = %s ORDER BY detected_at DESC",
        (invoice_id,),
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def get_feedback_history(invoice_id: str) -> list[dict]:
    return _query(
        "SELECT field_name, original_value, corrected_value, corrected_by, corrected_at, revalidated "
        "FROM audit.human_feedback WHERE invoice_id = %s ORDER BY corrected_at DESC",
        (invoice_id,),
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def get_all_feedback(limit: int = 200) -> list[dict]:
    """Global audit trail feed: every correction ever recorded, across all invoices."""
    return _query(
        "SELECT hf.id, hf.invoice_id, ia.invoice_number, ia.vendor_name, hf.field_name, "
        "hf.original_value, hf.corrected_value, hf.corrected_by, hf.corrected_at, hf.revalidated "
        "FROM audit.human_feedback hf "
        "LEFT JOIN audit.invoice_audit ia ON ia.invoice_id = hf.invoice_id "
        "ORDER BY hf.corrected_at DESC LIMIT %s",
        (limit,),
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def get_all_discrepancies(limit: int = 200) -> list[dict]:
    return _query(
        "SELECT d.invoice_id, ia.invoice_number, ia.vendor_name, d.field_name, d.invoice_value, "
        "d.erp_value, d.deviation_pct, d.severity, d.detected_at "
        "FROM audit.discrepancies d "
        "LEFT JOIN audit.invoice_audit ia ON ia.invoice_id = d.invoice_id "
        "ORDER BY d.detected_at DESC LIMIT %s",
        (limit,),
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def get_kpis() -> dict:
    # recommendation ("approve"/"manual review"/"reject", set by nodes/reporter.py's
    # _recommend()) is the business-outcome field; validation_status ("clean"/
    # "flagged"/"failed") is the processing-outcome field. Only "failed" belongs
    # on validation_status - approve/review/reject must filter on recommendation.
    #
    # "Auto-approved" vs "manually approved" distinguishes invoices approved
    # purely by the initial automatic pipeline run from invoices that only
    # reached "approve" after a human-triggered correction/revalidation loop
    # (audit.revalidation_history has a row for that invoice_id). Both were
    # previously folded into a single "approved" count, hiding how much of
    # the "auto-approve" number actually required human intervention.
    row = _query_one(
        "SELECT COUNT(*) AS total, "
        "COUNT(*) FILTER (WHERE recommendation ILIKE '%%approve%%' AND NOT EXISTS ("
        "  SELECT 1 FROM audit.revalidation_history rh WHERE rh.invoice_id = ia.invoice_id"
        ")) AS auto_approved, "
        "COUNT(*) FILTER (WHERE recommendation ILIKE '%%approve%%' AND EXISTS ("
        "  SELECT 1 FROM audit.revalidation_history rh WHERE rh.invoice_id = ia.invoice_id"
        ")) AS manually_approved, "
        "COUNT(*) FILTER (WHERE recommendation ILIKE '%%manual%%' OR recommendation ILIKE '%%review%%') "
        "AS needs_review, "
        "COUNT(*) FILTER (WHERE recommendation ILIKE '%%reject%%') AS rejected, "
        "COUNT(*) FILTER (WHERE validation_status ILIKE '%%fail%%') AS failed, "
        "AVG(translation_confidence) AS avg_confidence "
        "FROM audit.invoice_audit ia"
    )
    return row or {}


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def get_status_distribution() -> list[dict]:
    """Processing-outcome breakdown (clean/flagged/failed) - see get_kpis() note."""
    return _query(
        "SELECT COALESCE(validation_status, 'unknown') AS validation_status, COUNT(*) AS count "
        "FROM audit.invoice_audit GROUP BY validation_status ORDER BY count DESC"
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def get_recommendation_distribution() -> list[dict]:
    """Business-outcome breakdown (approve/manual review/reject) - the more
    actionable pie chart for the dashboard, matching the KPI cards above."""
    return _query(
        "SELECT COALESCE(recommendation, 'unknown') AS recommendation, COUNT(*) AS count "
        "FROM audit.invoice_audit GROUP BY recommendation ORDER BY count DESC"
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def get_vendor_stats(limit: int = 10) -> list[dict]:
    return _query(
        "SELECT COALESCE(vendor_name, 'Unknown') AS vendor_name, COUNT(*) AS invoice_count, "
        "COUNT(*) FILTER (WHERE recommendation ILIKE '%%manual%%' OR recommendation ILIKE '%%reject%%') "
        "AS flagged_count, SUM(total_amount) AS total_spend "
        "FROM audit.invoice_audit GROUP BY vendor_name ORDER BY invoice_count DESC LIMIT %s",
        (limit,),
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def get_distinct_vendors() -> list[str]:
    rows = _query(
        "SELECT DISTINCT vendor_name FROM audit.invoice_audit "
        "WHERE vendor_name IS NOT NULL ORDER BY vendor_name"
    )
    return [r["vendor_name"] for r in rows]


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def get_distinct_statuses() -> list[str]:
    rows = _query(
        "SELECT DISTINCT validation_status FROM audit.invoice_audit "
        "WHERE validation_status IS NOT NULL ORDER BY validation_status"
    )
    return [r["validation_status"] for r in rows]


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def get_revalidation_history(invoice_id: str) -> list[dict]:
    """Per-invoice loop history from the bounded revalidation pipeline
    (agent/main.py), newest run first, newest iteration within a run first."""
    return _query(
        "SELECT run_id, iteration, triggered_by, previous_validation_status, previous_recommendation, "
        "new_validation_status, new_recommendation, reason_before, reason_after, auto_verified, created_at "
        "FROM audit.revalidation_history WHERE invoice_id = %s "
        "ORDER BY created_at DESC, iteration DESC",
        (invoice_id,),
    )


@st.cache_data(ttl=_CACHE_TTL, show_spinner=False)
def get_all_revalidation_attempts(limit: int = 300) -> list[dict]:
    """Global feed of every revalidation loop iteration across all invoices,
    for the Audit Trail tab."""
    return _query(
        "SELECT rh.invoice_id, ia.invoice_number, ia.vendor_name, rh.run_id, rh.iteration, "
        "rh.triggered_by, rh.previous_validation_status, rh.previous_recommendation, "
        "rh.new_validation_status, rh.new_recommendation, rh.reason_before, rh.reason_after, "
        "rh.auto_verified, rh.created_at "
        "FROM audit.revalidation_history rh "
        "LEFT JOIN audit.invoice_audit ia ON ia.invoice_id = rh.invoice_id "
        "ORDER BY rh.created_at DESC LIMIT %s",
        (limit,),
    )


def clear_cache() -> None:
    st.cache_data.clear()
